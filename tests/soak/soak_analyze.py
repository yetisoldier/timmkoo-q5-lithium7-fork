#!/usr/bin/env python3
"""Soak verdict analyzer -- legacy CSV path plus the batterystats history channel
(v1.0.6 stage B2).

Legacy-CSV subset of the 48-hour soak gate (`.specs/bob-v1.0.6-power-soak-spec.md`):
A-START validity (4.1/4.3), P1/P2/P3 and the legacy OFFLINE death bracket (4.3),
STALL/CLIFF annotations (4.3 M-GAUGE) and the hard privacy lint (N1).

Stage B2 adds the zero-contact soak record: `dumpsys batterystats --history`
(H1). The parser reconstructs awake windows from `+running`/`-running`, the
per-wall-hour awake/level/volt tables, and the `+wake_lock=<uid>:"<tag>"` tag
attribution; the history-sourced metrics (M-SLEEP/M-AWAKE/M-DRAIN/M-WL/
M-GAUGE/M-SLEEPCUR) and tripwires T-K1/T-K1b/T-W1/T-HW/T-G1 live alongside the
B1 CSV verdict. `--history` may be combined with `--csv` or used alone
(history-only mode).

Stage B3 adds the three remaining channels:

* `--sidecar-dir DIR` reads the per-pull `<epoch>.txt` sidecars plus the
  optional `run-header.json`, resolves t0 (header, else first discharging CSV
  row, else the history reset) and applies rule **A-SILENCE** (spec 5.5):
  any CSV row, sidecar filename epoch or sampler-log timestamp strictly inside
  `(t0, t0 + 172800 s)` reclassifies the run `OBSERVE`, annuls P1/P2/P3 and
  retains metrics/tripwires. Sidecar bodies and the header share the privacy
  lint.
* A v2 CSV (header carries `batt_realtime_s`, spec 4.2) is evaluated with the
  end-window P1/P2/P3 rules of spec 4.3: P1 needs the S-START-2 clock
  cross-check, P2 the +30/+60 min grace pulls with advancing realtime.
* `--exp-s1 --legs <boundary-csv> [--history H1]` slices the parsed history
  into the A1/B/A2 legs and emits the pre-registered EXP-S1 verdict (spec 11.3).

Stage B4 adds `--h2 PATH`, the full `dumpsys batterystats` header from the
end-window pull. Its `Time on battery:` line yields the whole-run realtime and
uptime totals; the analyzer cross-checks H1's awake sum against H2 `uptime`
(annotative: a mismatch only adds a reason line) and, for a legacy CSV shape
without `batt_realtime_s`, spends the H2 realtime as the P1 span. H2 shares the
privacy lint.

Stage v1.0.7 (soak-gate tooling repair after run 2, spec
`.specs/bob-v1.0.7-run2-tooling-spec.md`, ADR-v107-A/B/C/D): the `Time on
battery` duration grammar becomes one shared public function
(`parse_time_on_battery`, also imported by the canonical sampler
`tests/soak/pull_v2.py`), the clause separator tolerates both `,` (this ROM,
run 2) and `;` (older AOSP), and the awake semantics are corrected:
**uptime is the awake clock** (Android uptime excludes deep sleep), so
`h2_awake_s = uptime` and `h2_asleep_s = realtime - uptime`; the H1 cross-check
compares against H2 uptime. v2 P1/P2 candidacy is restricted to on-battery
rows, and a revival mode (`--revival` + `--death-procedure`/`--late-contact`)
classifies gate §9 death cases from the revived H1 tail, H2 header and revival
battery dump. All legacy paths (`evaluate`, EXP-S1, A-SILENCE, the privacy
lint) are untouched.

Exit codes: 0 verdict produced (PASS/FAIL/OBSERVE/...), 2 REDACT_REQUIRED,
1 unreadable input or invalid CLI use.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Iterable, Optional

SOAK_REQUIRED_S = 172800  # 48 h00m; spec 4.3 P1
ASTART_MIN_LEVEL_PCT = 99  # A-START; spec 4.1 / N1
P3_MIN_LEVEL_PCT = 90  # spec 4.3 P3 post-soak cell health
GRACE_SAMPLES_REQUIRED = 2  # spec 4.3 P2
STALL_MIN_SAMPLES = 4  # spec 4.3 M-GAUGE: flat >= 4 samples
CLIFF_MIN_DROP_PT = 15  # spec 4.3 M-GAUGE: level run >= 15 pt
CLIFF_MAX_VOLT_DELTA_MV = 50  # ... against <= 50 mV of volt movement

# android.os.BatteryManager EXTRA_STATUS values used by the sampler
STATUS_CHARGING = 2
STATUS_DISCHARGING = 3
STATUS_NOT_CHARGING = 4
DISCHARGE_STATUSES = frozenset({STATUS_DISCHARGING, STATUS_NOT_CHARGING})

TRIPWIRE_IDS = ("T-G1", "T-K1", "T-K1b", "T-HW", "T-W1")
TRIPWIRE_UNEVALUATED = "insufficient-data"

METRIC_IDS = ("M-AWAKE", "M-DRAIN", "M-GAUGE", "M-SAMPLER", "M-SLEEP",
              "M-SLEEPCUR", "M-WL")

EXIT_OK, EXIT_REDACT, EXIT_IO = 0, 2, 1

# ---------------------------------------------------------------------------
# Stage-B3 constants (spec 4.1 S-START-2, 4.3, 5.5, 11.3).
# ---------------------------------------------------------------------------
CLOCK_TOLERANCE_S = 300  # S-START-2: |wall delta - realtime| <= 5 min
GRACE_OFFSET_S = 1800  # P2: +30 min and +60 min after first success
GRACE_TOLERANCE_S = 600  # P2: +/- 10 min
SILENCE_WINDOW_S = SOAK_REQUIRED_S  # A-SILENCE: (t0, t0 + 172800)
SILENCE_NOT_EVALUATED = "not-evaluated"
SILENCE_CLEAR = "clear"
SILENCE_VIOLATED = "violated"
SIDECAR_HEADER_NAME = "run-header.json"
_SIDECAR_NAME_RE = re.compile(r"^(\d{9,13}(?:\.\d+)?)\.txt$")
_LOG_ISO_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
_LOG_EPOCH_RE = re.compile(r"(?<![\d.])(1\d{9})(?![\d.])")
_EXP_LEG_ORDER = ("A1", "B", "A2")
_EXP_TOLERANCE_FRACTION = 0.05  # "+5 pt" on the fraction*100 scale
EXP_CONVICTED = "sampler_convicted_transient"
EXP_EXONERATED = "sampler_exonerated"
EXP_PERSISTENT = "sampler_persistent_contamination"
EXP_INCONCLUSIVE = "inconclusive"

# ---------------------------------------------------------------------------
# Stage-B4 constants (spec 4.2 H2, 4.3 M-SLEEP cross-check).
# ---------------------------------------------------------------------------
H2_CROSSCHECK_ABS_S = 120.0  # |H1 awake - H2 uptime (awake)| <= 2 min
H2_CROSSCHECK_FRACTION = 0.05  # ... or <= 5 % of the H2 awake total
# "  Time on battery: 1d 11h 1m 24s 839ms (97.4%) realtime; 6h 4m 13s 669ms
#   (16.9%) uptime" -- the colon directly after "battery" excludes the separate
# "Time on battery screen off:" line.
_H2_TIME_ON_BATTERY_RE = re.compile(
    r"^\s*Time\s+on\s+battery:\s*(?P<clauses>.+?)\s*$", re.IGNORECASE
)
# Clause separator: this ROM prints "realtime, uptime"; older AOSP prints
# "realtime; uptime". Both split cleanly; percent parentheses are stripped
# downstream. The keyword search, not the separator, assigns semantics
# (spec 5.1; run-2 defect 2).
_H2_CLAUSE_SPLIT_RE = re.compile(r"[;,]")
# "ms" must precede "m" or "839ms" would parse as 839 minutes (run-2 defect 1;
# the single shared grammar owner -- the canonical sampler imports it).
_H2_DURATION_PART_RE = re.compile(r"(\d+)\s*(ms|d|h|m|s)\b", re.IGNORECASE)
_H2_PAREN_RE = re.compile(r"\([^)]*\)")
_H2_UNIT_SECONDS = {"d": 86400.0, "h": 3600.0, "m": 60.0, "s": 1.0,
                    "ms": 0.001}

# ---------------------------------------------------------------------------
# History thresholds (spec 4.3 / 5.1 as amended 2026-12-18, section 11).
# ---------------------------------------------------------------------------
DEFAULT_UTC_OFFSET = "-0600"  # spec: history reset is local time; assume CST
AWAKE_WARN_PCT = 11.0  # M-AWAKE
SLEEP_WARN_PCT = 85.0  # M-SLEEP
DRAIN_MIN_LEVEL_STEPS = 3  # M-DRAIN: >= 3 level steps per wall-hour
DRAIN_MIN_VOLT_SLOPE_MV_PER_H = 75.0  # ... confirmed by >= 75 mV/h
STALL_MIN_DURATION_S = 4 * 3600  # M-GAUGE STALL: level flat >= 4 h
STALL_MIN_VOLT_DROP_MV = 30.0  # ... while volt decays >= 30 mV
GAUGE_CLIFF_MIN_DROP_PT = 15  # M-GAUGE CLIFF: level run >= 15 pt
GAUGE_CLIFF_MAX_VOLT_MV = 50.0  # ... against <= 50 mV of movement
GAUGE_CLIFF_MAX_STEP_GAP_S = 15 * 60  # steps farther apart are separate runs
SLEEPCUR_MIN_SLEEP_S = 30 * 60  # M-SLEEPCUR: slept interval >= 30 min
# RK-9: a `volt=` reading only counts for an interval endpoint when it is a
# real measurement, not a stale token carried over from an earlier event. The
# sampler emits volt on selected event lines, so a reading within 5 min of the
# endpoint (before or after) is fresh enough to bound a >= 30 min sleep gap.
VOLT_FRESHNESS_S = 300
# Fewer fresh intervals than this cannot support a median: report
# insufficient-data rather than a number (spec 4.3 / RK-9).
SLEEPCUR_MIN_FRESH_INTERVALS = 3
SLEEPCUR_NOMINAL_MAH = 2400.0  # spec 4.3: nominal 2400 mAh ...
SLEEPCUR_VOLT_SPAN_MV = 800.0  # ... over an 800 mV span
T_HW_MAX_MA = 15.0  # spec 5.1 T-HW
TK1_MAX_HELD_S_PER_H = 60.0  # spec 5.1 T-K1
TK1_MAX_WAKEUPS_PER_H = 600  # spec 5.1 T-K1
# Spec 5 preamble: "sustained" means >= 6 h unless a row states otherwise.
# Spec 5.1's T-K1/T-W1 rows say "sustained", so a short burst must not fire a
# firmware-arming tripwire. A 48 h run may flag non-consecutive hours, so the
# reading used here is ">= 6 flagged hours inside any <= 8 h window"
# (see _sustained_hours()).
TK1_SUSTAINED_HOURS = 6
TK1_SUSTAINED_WINDOW_HOURS = 8
TW1_WLAN_MAX_HELD_S_PER_H = 4 * 60.0  # spec 5.1 T-W1
TW1_MT662X_MAX_HELD_S_PER_H = 10 * 60.0  # spec 5.1 T-W1

_AWAKE_BUCKETS = ("<1m", "1-5m", "5-15m", "15-30m", ">30m")
_AWAKE_BUCKET_LIMITS_S = (60.0, 300.0, 900.0, 1800.0)

# Fictional placeholders the privacy lint permits (spec N1/N3).
ALLOWED_PRIVACY_TOKENS = frozenset(
    {"home-net", "aa:bb:cc:dd:ee:ff", "02:00:00:00:00:00", "<device>", "<device-hostname>"}
)
# Boundary guards stop a longer hex run from yielding a truncated six-octet hit.
_MAC_RE = re.compile(r"(?<![0-9a-fA-F:])(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}(?![0-9a-fA-F:])")
_IPV4_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
# A word-boundary lookbehind keeps "BSSID:" from yielding a bogus "SSID" hit.
_SSID_RE = re.compile(r"(?<![A-Za-z0-9])SSID:\s*([^;,\r\n]+)", re.IGNORECASE)

# Spec 4.2 "never captured: account/app identifiers". A third-party package
# name (`com.example.podcast`) and a per-app uid form (`u0a34`) must not reach
# the committed verdict JSON. AOSP framework names (`android.*`,
# `com.android.*`) are structural, not app identifiers, and are kept verbatim.
_APP_PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+){2,}")
_UID_RE = re.compile(r"u0a\d+")
_FRAMEWORK_PACKAGE_PREFIXES = ("android.", "com.android.")
# N1: the committed H1, sidecars and CSVs must not carry third-party package
# names either. The lint rejects any package-shaped token outside these
# documented framework/fixture prefixes; the analyzer's verdict sanitizer keeps
# only the narrower structural set above. ``com.example.`` is reserved for
# synthetic fixtures, never a real package.
_LINT_APP_ID_ALLOWLIST_PREFIXES = (
    "android.", "com.android.", "androidx.", "java.", "javax.",
    "dalvik.", "kotlin.", "kotlinx.", "com.example.",
)

# Both legacy shapes share this leading order; the 9-column shape appends
# ``time_on_battery`` (ignored). Look-up is by name with positional fallback.
_EXPECTED_COLUMNS = (
    "ts_iso", "ts_epoch", "uptime_s", "level_pct",
    "voltage_mv", "status", "temp_c", "wifi",
)
# v2 columns (spec 4.2) that the legacy path does not use; presence of
# ``batt_realtime_s`` is what marks the file as v2.
_OPTIONAL_COLUMNS = (
    "batt_realtime_s", "batt_uptime_s", "wifi_supplicant",
    "wifi_rssi_dbm", "avg_current_raw", "inst_volt_raw",
    "sampler_connect_s", "sampler_note",
)
_ISO_FMT = "%Y-%m-%dT%H:%M:%S%z"

# ---------------------------------------------------------------------------
# History text grammar.
#
#   Battery History (...):
#                       0 (10) RESET:TIME: 2026-12-15-17-15-40
#                       0 (2) 100 status=not-charging ... +running +wake_lock
#             +1s701ms (1) 100 wifi_signal_strength=3
#    +1d03h23m55s178ms (4) 083 +running +wake_lock=1000:"*walarm*:..."
#
# Each offset is absolute from the reset (the d/h/m/s/ms parts sum); the
# three-digit field after ``(n)`` is the battery level, the remainder is a
# whitespace-separated token list where quoted tags may contain spaces.
# ---------------------------------------------------------------------------
_HISTORY_EVENT_RE = re.compile(r"^\s*(\S+)\s+\((\d+)\)\s+(\d{1,3})(?:\s+(.*))?$")
_HISTORY_RESET_RE = re.compile(r"RESET:TIME:\s*(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})")
_HISTORY_OFFSET_RE = re.compile(
    r"^(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?(?:(\d+)ms)?$"
)
# v1.0.7 (spec 5.4): control records the event regex silently skips -- the
# history carries its own death boundary. Offsets use the same history offset
# grammar. A `TIME:` record carries the wall clock of the boot it starts:
# batterystats clocks freeze while the device is powered off, so the frozen
# offset and the wall time disagree across a power-off by construction.
_HISTORY_SHUTDOWN_RE = re.compile(r"^\s*(\S+)\s+\(8\)\s+SHUTDOWN\b")
_HISTORY_START_RE = re.compile(r"^\s*(\S+)\s+\(8\)\s+START\b")
_HISTORY_TIME_MARK_RE = re.compile(
    r"^\s*(\S+)\s+\(10\)\s+TIME:\s*(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})")
# Spec 5.4 extension (v1.0.7 validation round 2, L1): the event-stream token
# that records the shutdown when the control record above does not exist on
# an alternate ROM shape.
_HISTORY_SHUTDOWN_EVENT_TOKEN = 'stats=0:"shutdown"'
_EVENT_FAMILY_RE = re.compile(r"event\d+", re.IGNORECASE)
_STATS_VALUE_RE = re.compile(r'^stats=[^:]*:\"(.*)\"$')


@dataclass(slots=True)
class Sample:
    line_no: int
    ts_iso: Optional[str]
    ts_epoch: Optional[float]
    level_pct: Optional[float]
    voltage_mv: Optional[float]
    status: Optional[int]
    wifi: str
    online: bool
    bad: bool
    # v2 only: on-battery realtime parsed from ``batt_realtime_s``.
    batt_realtime_s: Optional[float] = None
    # v2 only: free-text sampler note (``reset-performed`` marks a reset).
    sampler_note: Optional[str] = None


@dataclass(slots=True)
class HistoryEvent:
    offset_s: float
    level: Optional[int]
    volt: Optional[float]
    tokens: list[str]
    # True when the line itself carries a ``+running`` / ``-running`` token.
    running_tokens: list[str]


# ---------------------------------------------------------------------------
# Legacy CSV path (stage B1) -- unchanged semantics.
# ---------------------------------------------------------------------------
def _clean(cell: Optional[str]) -> Optional[str]:
    """Trim a cell; empty and ``NA`` (any case) become ``None``."""
    value = cell.strip() if cell is not None else ""
    return None if not value or value.upper() == "NA" else value


def _number(cell: Optional[str]) -> Optional[float]:
    """NA/empty -> None; garbled or non-finite -> ValueError."""
    raw = _clean(cell)
    if raw is None:
        return None
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"non-finite numeric {raw!r}")
    return value


def _status(cell: Optional[str]) -> Optional[int]:
    value = _number(cell)
    if value is None:
        return None
    rounded = int(round(value))
    if not math.isclose(value, rounded, abs_tol=1e-9):
        raise ValueError(f"non-integral status {value!r}")
    return rounded


def _csv_header(text: str) -> list[str]:
    """Lower-cased header names of a CSV artifact ([] when it has no header)."""
    reader = csv.reader(io.StringIO(text))
    try:
        return [name.strip().lower() for name in next(reader)]
    except StopIteration:
        return []


def csv_is_v2(text: str) -> bool:
    """True when the header carries ``batt_realtime_s`` (spec 4.2 v2 shape)."""
    return "batt_realtime_s" in _csv_header(text)


def parse_csv(text: str) -> list[Sample]:
    """Parse both legacy shapes and the v2 shape. OFFLINE/``NA`` rows are valid;
    a row with a garbled or non-finite numeric is flagged ``bad`` and excluded,
    never raised."""
    reader = csv.reader(io.StringIO(text))
    try:
        lowered = [name.strip().lower() for name in next(reader)]
    except StopIteration:
        return []
    # Look-up is by name; a column absent from the header maps to None so a
    # positional fallback can never read a neighbouring column (v2 has no
    # ``uptime_s`` between ``ts_epoch`` and ``level_pct``).
    index = {name: (lowered.index(name) if name in lowered else None)
             for name in _EXPECTED_COLUMNS + _OPTIONAL_COLUMNS}
    v2 = "batt_realtime_s" in lowered

    samples: list[Sample] = []
    for line_no, cells in enumerate(reader, start=2):
        if not any(cell.strip() for cell in cells):
            continue  # blank line, not a data record

        def cell(name: str, cells=cells) -> Optional[str]:
            position = index.get(name)
            if position is None or position >= len(cells):
                return None
            return cells[position]

        ts_iso = _clean(cell("ts_iso"))
        wifi = (cell("wifi") or cell("wifi_supplicant") or "").strip()
        offline = wifi.upper() == "OFFLINE" or _clean(cell("level_pct")) is None
        ts_epoch = level_pct = voltage_mv = status = None
        batt_realtime_s = None
        sampler_note = _clean(cell("sampler_note"))
        bad = False

        if offline:
            # The timestamp is still useful for the death bracket and A-SILENCE.
            try:
                ts_epoch = _number(cell("ts_epoch"))
            except ValueError:
                ts_epoch = None
        else:
            try:
                ts_epoch = _number(cell("ts_epoch"))
                level_pct = _number(cell("level_pct"))
                voltage_mv = _number(cell("voltage_mv"))
                status = _status(cell("status"))
                # Validate every numeric column so a garbled temp/uptime is
                # reported rather than silently ignored.
                _number(cell("uptime_s"))
                _number(cell("temp_c"))
                if v2:
                    batt_realtime_s = _number(cell("batt_realtime_s"))
            except ValueError:
                bad = True
            if not bad and any(
                v is None for v in (ts_epoch, level_pct, voltage_mv, status)
            ):
                bad = True  # non-OFFLINE row missing a core field

        samples.append(Sample(
            line_no=line_no, ts_iso=ts_iso, ts_epoch=ts_epoch,
            level_pct=level_pct, voltage_mv=voltage_mv, status=status,
            wifi=wifi, online=not offline and not bad, bad=bad,
            batt_realtime_s=batt_realtime_s, sampler_note=sampler_note,
        ))
    return samples


def _csv_utc_offset(samples: list[Sample]) -> str:
    """The CSV's UTC offset (``-0600``) for the history reset local time."""
    for sample in samples:
        if not sample.ts_iso:
            continue
        try:
            return datetime.strptime(sample.ts_iso, _ISO_FMT).strftime("%z")
        except ValueError:
            continue
    return DEFAULT_UTC_OFFSET


def merge_samples(per_file: list[list[Sample]]) -> list[Sample]:
    """Merge parsed CSVs into one row set sorted by ``ts_epoch``.

    Rows without a timestamp sort last. ``line_no`` is reassigned to the merged
    order so downstream code keeps a single stable sequence. ``--csv`` may be
    repeated to supply the charging-phase and end-window files separately.
    """
    ordered = []
    for file_index, samples in enumerate(per_file):
        for sample in samples:
            ordered.append((
                sample.ts_epoch is None,
                sample.ts_epoch if sample.ts_epoch is not None else 0.0,
                file_index,
                sample.line_no,
                sample,
            ))
    ordered.sort(key=lambda item: item[:4])
    merged: list[Sample] = []
    for new_line, item in enumerate(ordered, start=2):
        sample = item[4]
        sample.line_no = new_line
        merged.append(sample)
    return merged


def sampler_connect_values(text: str) -> list[float]:
    """Values of an optional ``sampler_connect_s`` CSV column (M-SAMPLER)."""
    reader = csv.reader(io.StringIO(text))
    try:
        header = [name.strip().lower() for name in next(reader)]
    except StopIteration:
        return []
    if "sampler_connect_s" not in header:
        return []
    position = header.index("sampler_connect_s")
    values: list[float] = []
    for cells in reader:
        if position >= len(cells):
            continue
        raw = _clean(cells[position])
        if raw is None:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value):
            values.append(value)
    return values


def privacy_lint(text: str) -> dict:
    """Scan raw text for identifiers; findings are de-duplicated and sorted.

    The gate covers the committed artifacts, not only the verdict JSON, so a
    package-shaped token (``de.danoeh.antennapod``) is a finding even though it
    is not a network identifier. Framework prefixes stay allow-listed because
    they are structural, not app identifiers (N1).
    """
    findings: set[tuple[str, str]] = set()
    for kind, pattern in (("mac", _MAC_RE), ("ipv4", _IPV4_RE)):
        findings.update(
            (kind, m.group(0)) for m in pattern.finditer(text)
            if m.group(0).lower() not in ALLOWED_PRIVACY_TOKENS
        )
    findings.update(
        ("ssid", m.group(1).strip().strip("\"'")) for m in _SSID_RE.finditer(text)
        if m.group(1).strip().strip("\"'").lower() not in ALLOWED_PRIVACY_TOKENS
    )
    findings.update(
        ("app_id", m.group(0)) for m in _APP_PACKAGE_RE.finditer(text)
        if not m.group(0).lower().startswith(_LINT_APP_ID_ALLOWLIST_PREFIXES)
    )
    return {"ok": not findings,
            "findings": [{"kind": k, "token": t} for k, t in sorted(findings)]}


def _shift_iso(base_iso: Optional[str], delta_s: Optional[float]) -> Optional[str]:
    """Offset an ISO timestamp by ``delta_s`` seconds, preserving its zone."""
    if not base_iso or delta_s is None:
        return None
    try:
        base = datetime.strptime(base_iso, _ISO_FMT)
    except ValueError:
        return None
    return (base + timedelta(seconds=delta_s)).strftime(_ISO_FMT)


def _out_number(value: Optional[float]):
    """Integral floats render as ints so the JSON stays readable."""
    if value is None:
        return None
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _round(value: Optional[float], digits: int = 1) -> Optional[float]:
    return None if value is None else round(value, digits)


def find_stall_plateaus(online: list[Sample]) -> list[dict]:
    """Runs of >= STALL_MIN_SAMPLES consecutive online samples with identical
    (level_pct, voltage_mv) (spec 4.3 M-GAUGE STALL)."""
    plateaus: list[dict] = []
    start = 0
    for i in range(1, len(online) + 1):
        same = i < len(online) and (
            online[i].level_pct, online[i].voltage_mv
        ) == (online[start].level_pct, online[start].voltage_mv)
        if not same:
            if i - start >= STALL_MIN_SAMPLES:
                run = online[start]
                plateaus.append({
                    "start_ts": run.ts_iso, "end_ts": online[i - 1].ts_iso,
                    "n_samples": i - start, "level_pct": _out_number(run.level_pct),
                    "voltage_mv": _out_number(run.voltage_mv),
                })
            start = i
    return plateaus


def find_cliff_events(online: list[Sample]) -> list[dict]:
    """Level drops >= 15 pt with |volt delta| <= 50 mV (spec 4.3 M-GAUGE CLIFF)."""
    events: list[dict] = []
    for previous, current in zip(online, online[1:]):
        drop = previous.level_pct - current.level_pct
        volt_delta = current.voltage_mv - previous.voltage_mv
        if drop >= CLIFF_MIN_DROP_PT and abs(volt_delta) <= CLIFF_MAX_VOLT_DELTA_MV:
            events.append({
                "from_ts": previous.ts_iso, "to_ts": current.ts_iso,
                "level_from": _out_number(previous.level_pct),
                "level_to": _out_number(current.level_pct),
                "drop_pt": _out_number(drop),
                "volt_delta_mv": _out_number(volt_delta),
            })
    return events


def offline_bracket(offline: list[Sample], online: list[Sample]) -> dict:
    """Legacy death estimate: first OFFLINE ts minus half the online cadence."""
    if not offline:
        return {"offline_start_ts": None, "death_estimate_ts": None, "death_window": None}
    start = min(offline, key=lambda sample: sample.line_no)
    deltas = [
        current.ts_epoch - previous.ts_epoch
        for previous, current in zip(online, online[1:])
        if current.ts_epoch is not None and previous.ts_epoch is not None
        and current.ts_epoch > previous.ts_epoch
    ]
    cadence = median(deltas) if deltas else None
    if cadence is None:
        return {"offline_start_ts": start.ts_iso,
                "death_estimate_ts": None, "death_window": None}
    return {
        "offline_start_ts": start.ts_iso,
        "death_estimate_ts": _shift_iso(start.ts_iso, -cadence / 2.0),
        "death_window": [_shift_iso(start.ts_iso, -cadence), start.ts_iso],
    }


def _artifact(csv_path: Path, samples: list[Sample]) -> dict:
    return {
        "path": str(csv_path), "rows": len(samples),
        "rows_online": sum(1 for s in samples if s.online),
        "rows_offline": sum(1 for s in samples if not s.online and not s.bad),
        "rows_bad": sum(1 for s in samples if s.bad),
    }


def _insufficient_metrics() -> dict:
    return {metric: {"status": "insufficient-data"} for metric in METRIC_IDS}


def _unevaluated_verdict(
    run_id: str,
    csv_path: Optional[Path],
    samples: list[Sample],
    lint: dict,
    history_path: Optional[Path] = None,
    reset_ts: Optional[str] = None,
) -> dict:
    """REDACT_REQUIRED skeleton: counts only, no rules evaluated."""
    verdict = {
        "run_id": run_id,
        "artifact": (_artifact(csv_path, samples) if csv_path is not None else
                     {"path": None, "rows": 0, "rows_online": 0,
                      "rows_offline": 0, "rows_bad": 0}),
        "privacy_lint": lint,
        "start": {"anchor_ts": None, "anchor_level_pct": None,
                  "no_reset": True, "a_start": None},
        "p1": {"ok": None, "span_s": None, "required_s": SOAK_REQUIRED_S},
        "p2": {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
               "window_start_ts": None},
        "p3": {"status": "not-evaluated", "level_pct": None},
        "annotations": {"stall_plateaus": [], "cliff_events": [],
                        "offline_start_ts": None, "death_estimate_ts": None,
                        "death_window": None},
        "run_class": "REDACT_REQUIRED", "run_classes": ["REDACT_REQUIRED"],
        "reasons": ["privacy lint: redaction required; no rules evaluated"],
        "tripwires": {tw: TRIPWIRE_UNEVALUATED for tw in TRIPWIRE_IDS},
        "metrics": _insufficient_metrics(),
        "silence_check": SILENCE_NOT_EVALUATED,
        "t0_ts": None,
        "t0_epoch": None,
        "t0_source": None,
    }
    if history_path is not None:
        # Metadata only: no parsed event content leaves a contaminated artifact.
        verdict["history"] = {
            "path": str(history_path), "reset_ts": reset_ts, "span_s": None,
            "events": 0, "awake": None, "per_hour": [],
            "wake_windows_count": 0, "wake_lock_tags": {},
        }
    return verdict


def evaluate(run_id: str, csv_path: Path, samples: list[Sample], lint: dict,
             h2_realtime_s: Optional[float] = None) -> dict:
    online = sorted(
        (sample for sample in samples if sample.online),
        key=lambda sample: sample.line_no,
    )
    offline = sorted(
        (sample for sample in samples if not sample.online and not sample.bad),
        key=lambda sample: sample.line_no,
    )
    reasons: list[str] = []

    # Start state / anchor: first discharging sample (legacy has no reset note).
    anchor = next(
        (sample for sample in online if sample.status in DISCHARGE_STATUSES), None
    )
    a_start = anchor is not None and anchor.level_pct >= ASTART_MIN_LEVEL_PCT
    if anchor is None:
        reasons.append("A-START: no discharging sample found (INVALID_START)")
    elif not a_start:
        reasons.append(
            "A-START: first discharging sample at level "
            f"{_out_number(anchor.level_pct)} % < {ASTART_MIN_LEVEL_PCT} % "
            "(INVALID_START)"
        )
    start = {
        "anchor_ts": anchor.ts_iso if anchor else None,
        "anchor_level_pct": _out_number(anchor.level_pct) if anchor else None,
        "no_reset": True,  # legacy CSV-era files carry no reset-performed note
        "a_start": a_start,
    }

    # P1: on-battery span from the anchor to the last online sample. A legacy
    # CSV shape carries no ``batt_realtime_s``; when H2 supplies the header
    # total, that realtime is authoritative and is spent here instead.
    p1 = {"ok": None, "span_s": None, "required_s": SOAK_REQUIRED_S}
    if h2_realtime_s is not None:
        span = float(h2_realtime_s)
        p1 = {
            "ok": span >= SOAK_REQUIRED_S,
            "span_s": _out_number(span),
            "required_s": SOAK_REQUIRED_S,
            "detail": ("P1: span from H2 realtime (CSV carries no "
                       "batt_realtime_s)"),
        }
        if not p1["ok"]:
            reasons.append(f"P1: on-battery span {_out_number(span)} s "
                           f"< {SOAK_REQUIRED_S} s (H2 realtime)")
    elif anchor is not None and anchor.ts_epoch is not None and online:
        span = online[-1].ts_epoch - anchor.ts_epoch
        p1 = {"ok": span >= SOAK_REQUIRED_S, "span_s": _out_number(span),
              "required_s": SOAK_REQUIRED_S}
        if not p1["ok"]:
            reasons.append(f"P1: on-battery span {_out_number(span)} s "
                           f"< {SOAK_REQUIRED_S} s")

    # P2: two online samples at or after anchor + 48 h.
    p2 = {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
          "window_start_ts": None}
    if anchor is not None and anchor.ts_epoch is not None:
        grace_start = anchor.ts_epoch + SOAK_REQUIRED_S
        count = sum(
            1 for sample in online
            if sample.ts_epoch is not None and sample.ts_epoch >= grace_start
        )
        p2 = {"ok": count >= GRACE_SAMPLES_REQUIRED, "count": count,
              "required": GRACE_SAMPLES_REQUIRED,
              "window_start_ts": _shift_iso(anchor.ts_iso, SOAK_REQUIRED_S)}
        if not p2["ok"]:
            reasons.append(
                f"P2: {count} online sample(s) after anchor+{SOAK_REQUIRED_S} s "
                f"(need {GRACE_SAMPLES_REQUIRED})"
            )

    # P3: a post-soak charging row reaching >= 90 %.
    bracket = offline_bracket(offline, online)
    offline_start_epoch = offline[0].ts_epoch if offline else None
    charging_rows = [
        s for s in online if s.status == STATUS_CHARGING
        and (offline_start_epoch is None or s.ts_epoch is None
             or s.ts_epoch > offline_start_epoch)
    ]
    if charging_rows:
        best = max(charging_rows, key=lambda sample: sample.level_pct)
        ok = best.level_pct >= P3_MIN_LEVEL_PCT
        p3 = {"status": "pass" if ok else "fail",
              "level_pct": _out_number(best.level_pct)}
        if not ok:
            reasons.append(
                f"P3: post-soak charging level {_out_number(best.level_pct)} % "
                f"< {P3_MIN_LEVEL_PCT} %"
            )
    else:
        p3 = {"status": "not-evaluated", "level_pct": None}
        reasons.append("P3: no post-soak charging sample (not-evaluated)")
    annotations = {
        "stall_plateaus": find_stall_plateaus(online),
        "cliff_events": find_cliff_events(online),
        **bracket,
    }
    # Classification: severity order REDACT > INVALID_START > exhaustion >
    # stability > PASS (contract / spec 4.3).
    run_classes: list[str] = [] if a_start else ["INVALID_START"]
    if p1["ok"] is False:
        run_classes.append("FAIL-exhaustion")
        window = annotations["death_window"]
        if window:
            reasons.append(
                f"death bracketed {window[0]} .. {window[1]}, before 48 h "
                "(FAIL-exhaustion)"
            )
        else:
            reasons.append("on-battery duration short of 48 h (FAIL-exhaustion)")
    elif not run_classes:
        if p2["ok"] is False or p3["status"] == "fail":
            run_classes.append("FAIL-stability")
        else:
            run_classes.append("PASS")
            reasons.append("all legacy P1-P3 criteria pass")

    return {
        "run_id": run_id, "artifact": _artifact(csv_path, samples),
        "privacy_lint": lint, "start": start, "p1": p1, "p2": p2, "p3": p3,
        "annotations": annotations, "run_class": run_classes[0],
        "run_classes": run_classes, "reasons": reasons,
        "tripwires": {tw: TRIPWIRE_UNEVALUATED for tw in TRIPWIRE_IDS},
        "metrics": _insufficient_metrics(),
    }


# ---------------------------------------------------------------------------
# History channel (stage B2)
# ---------------------------------------------------------------------------
def _parse_offset(token: str) -> Optional[float]:
    """``0`` / ``+12s625ms`` / ``+1d03h23m55s178ms`` -> seconds from reset."""
    if token == "0":
        return 0.0
    if not token.startswith("+"):
        return None
    match = _HISTORY_OFFSET_RE.match(token[1:])
    if not match:
        return None
    days, hours, minutes, seconds, millis = match.groups()
    if not any((days, hours, minutes, seconds, millis)):
        return None
    return (int(days or 0) * 86400.0 + int(hours or 0) * 3600.0
            + int(minutes or 0) * 60.0 + int(seconds or 0) * 1.0
            + int(millis or 0) / 1000.0)


def _split_tokens(text: str) -> list[str]:
    """Split on whitespace, keeping quoted spans (tags contain spaces) intact."""
    tokens: list[str] = []
    buffer: list[str] = []
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
            buffer.append(char)
        elif char.isspace() and not quoted:
            if buffer:
                tokens.append("".join(buffer))
                buffer.clear()
        else:
            buffer.append(char)
    if buffer:
        tokens.append("".join(buffer))
    return tokens


def _parse_reset(raw: str, utc_offset: str) -> Optional[datetime]:
    try:
        local = datetime.strptime(raw, "%Y-%m-%d-%H-%M-%S")
        return local.replace(tzinfo=_zone(utc_offset))
    except (ValueError, IndexError):
        return None


def parse_history(text: str, utc_offset: str) -> dict:
    """Parse the H1 history text into reset metadata plus sorted events.

    Returns ``{"reset_dt", "reset_ts", "events", "span_s", "control",
    "notes"}``. A missing or malformed reset is reported as a note; offsets
    then stand alone. ``control`` (v1.0.7, spec 5.4) surfaces the SHUTDOWN /
    START / ``TIME:`` control records the event regex skips: ordered offset
    lists plus ``(offset_s, wall_iso)`` for each ``TIME:`` mark. Multi-boot
    histories are real; every list is offset-ordered.
    """
    reset_raw: Optional[str] = None
    events: list[HistoryEvent] = []
    shutdowns: list[float] = []
    starts: list[float] = []
    time_marks: list[tuple[float, str]] = []
    notes: list[str] = []

    for line in text.splitlines():
        if "RESET:TIME:" in line:
            match = _HISTORY_RESET_RE.search(line)
            if match:
                reset_raw = match.group(1)  # the newest reset wins
            continue
        match = _HISTORY_EVENT_RE.match(line)
        if not match:
            shutdown_match = _HISTORY_SHUTDOWN_RE.match(line)
            if shutdown_match is not None:
                offset = _parse_offset(shutdown_match.group(1))
                if offset is not None:
                    shutdowns.append(offset)
                continue
            start_match = _HISTORY_START_RE.match(line)
            if start_match is not None:
                offset = _parse_offset(start_match.group(1))
                if offset is not None:
                    starts.append(offset)
                continue
            time_match = _HISTORY_TIME_MARK_RE.match(line)
            if time_match is not None:
                offset = _parse_offset(time_match.group(1))
                mark = _parse_reset(time_match.group(2), utc_offset)
                if offset is not None and mark is not None:
                    # The wall time comes from the record's own literal, not
                    # from reset + offset: batterystats clocks freeze while
                    # the device is off (spec 2.1).
                    time_marks.append((offset, mark.strftime(_ISO_FMT)))
            continue
        offset = _parse_offset(match.group(1))
        if offset is None:
            continue
        level = int(match.group(3))
        tokens = _split_tokens(match.group(4) or "")
        volt = None
        for token in tokens:
            if token.startswith("volt="):
                try:
                    volt = float(token.split("=", 1)[1])
                except ValueError:
                    volt = None
        running = [token for token in tokens
                   if token in ("+running", "-running")]
        events.append(HistoryEvent(offset_s=offset, level=level, volt=volt,
                                   tokens=tokens, running_tokens=running))

    # Stable sort: equal offsets keep file order.
    events.sort(key=lambda event: event.offset_s)
    span = events[-1].offset_s if events else 0.0
    reset_dt = _parse_reset(reset_raw, utc_offset) if reset_raw else None
    if reset_dt is None:
        notes.append("history: RESET:TIME missing or malformed; offsets are "
                     "relative to an unknown reset (insufficient-data)")
    return {
        "reset_dt": reset_dt,
        "reset_ts": reset_dt.strftime(_ISO_FMT) if reset_dt else None,
        "events": events,
        "span_s": span,
        "control": {
            "shutdown_offsets_s": sorted(shutdowns),
            "start_offsets_s": sorted(starts),
            "time_marks": sorted(time_marks, key=lambda mark: mark[0]),
        },
        "notes": notes,
    }


def _iso_at(reset_dt: Optional[datetime], offset_s: float) -> Optional[str]:
    if reset_dt is None:
        return None
    return (reset_dt + timedelta(seconds=offset_s)).strftime(_ISO_FMT)


def _last_value(events: list[HistoryEvent], offset_s: float, attr: str):
    value = None
    for event in events:
        if event.offset_s > offset_s:
            break
        candidate = getattr(event, attr)
        if candidate is not None:
            value = candidate
    return value


def _overlap_total(windows: list[dict], start: float, end: float) -> float:
    total = 0.0
    for window in windows:
        left = max(start, window["start_s"])
        right = min(end, window["end_s"])
        if right > left:
            total += right - left
    return total


def _running_windows(events: list[HistoryEvent], span: float,
                     notes: list[str]) -> tuple[list[dict], bool]:
    """Pair ``+running`` / ``-running``; return windows and pairing health.

    This build re-emits ``+running`` on event lines while the device is
    already awake (a state marker, not a transition); a repeated start is
    therefore a no-op rather than a new window.
    """
    windows: list[dict] = []
    open_event: Optional[HistoryEvent] = None
    balanced = True
    for event in events:
        for token in event.running_tokens:
            if token == "+running":
                if open_event is None:
                    open_event = event
            else:  # -running
                if open_event is None:
                    balanced = False  # stray stop; nothing to close
                else:
                    windows.append(_make_window(open_event, event, notes))
                    open_event = None
    if open_event is not None:
        # Close the dangling window at the end of the history span.
        windows.append(_make_window(open_event, None, notes, span=span))
        balanced = False
    if not balanced:
        notes.append("history: unbalanced +running/-running pairing; open "
                     "window closed at span end (insufficient-data)")
    return windows, balanced


def _make_window(start_event: HistoryEvent, end_event: Optional[HistoryEvent],
                 notes: list[str], span: Optional[float] = None) -> dict:
    end_s = end_event.offset_s if end_event is not None else (span or start_event.offset_s)
    if end_s < start_event.offset_s:
        end_s = start_event.offset_s
    return {
        "start_s": start_event.offset_s,
        "end_s": end_s,
        "length_s": end_s - start_event.offset_s,
        "reason": _wake_reason(start_event.tokens),
    }


def _wake_reason(tokens: list[str]) -> str:
    """Wake reason: a tagged wake lock in the same line, else the event's
    ``stats=0:"..."`` reason (``battery-level``, ``write``), else ``unknown``."""
    for token in tokens:
        if token.startswith("+wake_lock="):
            return token.split("=", 1)[1]
    for token in tokens:
        match = _STATS_VALUE_RE.match(token)
        if match:
            return match.group(1)
    return "unknown"


class _IdentifierSanitizer:
    """Map app packages and per-app uids to stable per-run aliases.

    Spec 4.2 says account/app identifiers are never captured; the verdict JSON
    is a committed run record, so tag and wake-reason strings are scrubbed
    before emission. Aliases are numbered in first-sighting order and the
    mapping itself is never emitted, keeping the output anonymous and
    deterministic. Framework names (``android.*`` / ``com.android.*``) are
    structural and left alone.
    """

    def __init__(self) -> None:
        self._app_aliases: dict[str, str] = {}
        self._uid_aliases: dict[str, str] = {}

    @staticmethod
    def _alias(mapping: dict[str, str], prefix: str, value: str) -> str:
        alias = mapping.get(value)
        if alias is None:
            alias = f"<{prefix}:{len(mapping) + 1}>"
            mapping[value] = alias
        return alias

    def sanitize(self, text: str) -> str:
        def uid(match: re.Match[str]) -> str:
            return self._alias(self._uid_aliases, "uid", match.group(0))

        def package(match: re.Match[str]) -> str:
            token = match.group(0)
            if token.lower().startswith(_FRAMEWORK_PACKAGE_PREFIXES):
                return token
            return self._alias(self._app_aliases, "app", token)

        return _APP_PACKAGE_RE.sub(package, _UID_RE.sub(uid, text))


def _sanitize_history_identifiers(history_object: dict, metrics: dict,
                                  sanitizer: _IdentifierSanitizer) -> None:
    """Scrub app/uid identifiers from every emitted tag and wake-reason map."""
    awake = history_object.get("awake")
    if isinstance(awake, dict):
        reasons = awake.get("wake_reasons")
        if isinstance(reasons, dict):
            merged: dict[str, int] = {}
            for reason, count in reasons.items():
                key = sanitizer.sanitize(reason)
                merged[key] = merged.get(key, 0) + count
            awake["wake_reasons"] = dict(sorted(merged.items()))

    mwl = metrics.get("M-WL")
    for container, key in (
        (history_object, "wake_lock_tags"),
        (mwl, "wake_lock_tags"),
        (mwl, "tags"),
    ):
        if not isinstance(container, dict):
            continue
        mapping = container.get(key)
        if isinstance(mapping, dict):
            container[key] = {
                sanitizer.sanitize(tag): stats for tag, stats in mapping.items()
            }


def _awake_summary(windows: list[dict], span: float) -> dict:
    lengths = [window["length_s"] for window in windows]
    histogram = {bucket: 0 for bucket in _AWAKE_BUCKETS}
    for length in lengths:
        for bucket, limit in zip(_AWAKE_BUCKETS, _AWAKE_BUCKET_LIMITS_S):
            if length < limit:
                histogram[bucket] += 1
                break
        else:
            histogram[">30m"] += 1
    reasons: dict[str, int] = {}
    for window in windows:
        reasons[window["reason"]] = reasons.get(window["reason"], 0) + 1
    total = sum(lengths)
    return {
        "total_s": _round(total, 1),
        "fraction_pct": _round(100.0 * total / span, 2) if span > 0 else 0.0,
        "windows": len(windows),
        "mean_s": _round(total / len(lengths), 1) if lengths else 0.0,
        "median_s": _round(float(median(lengths)), 1) if lengths else 0.0,
        "max_s": _round(max(lengths), 1) if lengths else 0.0,
        "histogram": histogram,
        "wake_reasons": dict(sorted(reasons.items())),
    }


def _tag_attribution(events: list[HistoryEvent], running: list[dict],
                     span: float) -> tuple[dict, dict, dict]:
    """Attribute each ``+wake_lock=<uid>:"<tag>"`` window to its tag.

    Attribution is a heuristic: this build only removes locks with a bare
    ``-wake_lock`` (no tagged removal), so a tagged open is closed at the next
    bare removal, or at the end of the enclosing running window when that comes
    first. Overlapping opens therefore share the next removal. The tag string
    is kept un-stripped (e.g. ``1000:"WifiSuspend"``) to sidestep the RK-6
    rollup.
    """
    removals = sorted(event.offset_s for event in events if "-wake_lock" in event.tokens)
    per_tag: dict[str, dict] = {}
    hour_held: dict[tuple[str, int], float] = {}
    hour_wakeups: dict[tuple[str, int], int] = {}

    for event in events:
        for token in event.tokens:
            if not token.startswith("+wake_lock="):
                continue
            tag = token.split("=", 1)[1]
            open_s = event.offset_s
            candidates: list[float] = []
            position = bisect_left(removals, open_s)
            if position < len(removals):
                candidates.append(removals[position])
            for window in running:
                if window["start_s"] <= open_s <= window["end_s"]:
                    candidates.append(window["end_s"])
                    break
            close_s = min(candidates) if candidates else span
            close_s = max(close_s, open_s)

            stats = per_tag.setdefault(tag, {"held_s": 0.0, "wakeups": 0})
            stats["held_s"] += close_s - open_s
            stats["wakeups"] += 1

            first_hour = int(open_s // 3600)
            last_hour = int(close_s // 3600)
            for hour in range(first_hour, last_hour + 1):
                left = max(open_s, hour * 3600.0)
                right = min(close_s, (hour + 1) * 3600.0)
                if right > left:
                    key = (tag, hour)
                    hour_held[key] = hour_held.get(key, 0.0) + (right - left)
            key = (tag, first_hour)
            hour_wakeups[key] = hour_wakeups.get(key, 0) + 1

    for stats in per_tag.values():
        stats["held_s"] = _round(stats["held_s"], 1)
    return per_tag, hour_held, hour_wakeups


def _per_hour(events: list[HistoryEvent], running: list[dict],
              reset_dt: Optional[datetime], span: float) -> tuple[list[dict], list[dict]]:
    """One entry per wall-clock hour from the reset, plus level transitions."""
    transitions: list[tuple[float, int, int]] = []
    for previous, current in zip(events, events[1:]):
        if current.level is not None and current.level != previous.level:
            transitions.append((current.offset_s, previous.level, current.level))

    step_counts: dict[int, int] = {}
    for offset_s, _, _ in transitions:
        hour = int(offset_s // 3600)
        step_counts[hour] = step_counts.get(hour, 0) + 1

    hours: list[dict] = []
    count = math.ceil(span / 3600.0) if span > 0 else 0
    for index in range(count):
        start_s = index * 3600.0
        end_s = min(span, (index + 1) * 3600.0)
        duration_s = end_s - start_s
        awake_s = _overlap_total(running, start_s, end_s)
        level_start = _last_value(events, start_s, "level")
        level_end = _last_value(events, end_s, "level")
        volt_start = _last_value(events, start_s, "volt")
        volt_end = _last_value(events, end_s, "volt")
        slope = None
        if (volt_start is not None and volt_end is not None and duration_s > 0):
            slope = (volt_end - volt_start) / (duration_s / 3600.0)
        hours.append({
            "hour_start_ts": _iso_at(reset_dt, start_s),
            "awake_s": _round(awake_s, 1),
            "awake_pct": _round(100.0 * awake_s / duration_s, 2) if duration_s > 0 else 0.0,
            "level_start": level_start,
            "level_end": level_end,
            "level_steps": step_counts.get(index, 0),
            "volt_start_mv": _out_number(volt_start),
            "volt_end_mv": _out_number(volt_end),
            "volt_slope_mv_per_h": _round(slope, 2),
        })
    return hours, transitions


def _history_stall_events(events: list[HistoryEvent], reset_dt: Optional[datetime]) -> list[dict]:
    """Level flat >= 4 h while the volt trace decays >= 30 mV (M-GAUGE STALL)."""
    if not events:
        return []
    stalls: list[dict] = []
    start_event = events[0]
    last_same = events[0]
    for event in events[1:] + [None]:
        if event is not None and event.level == start_event.level:
            last_same = event
            continue
        duration_s = last_same.offset_s - start_event.offset_s
        if duration_s >= STALL_MIN_DURATION_S:
            volt_start = _last_value(events, start_event.offset_s, "volt")
            volt_end = _last_value(events, last_same.offset_s, "volt")
            if volt_start is not None and volt_end is not None:
                drop = volt_start - volt_end
                if drop >= STALL_MIN_VOLT_DROP_MV:
                    stalls.append({
                        "start_ts": _iso_at(reset_dt, start_event.offset_s),
                        "end_ts": _iso_at(reset_dt, last_same.offset_s),
                        "duration_s": _round(duration_s, 1),
                        "level_pct": start_event.level,
                        "volt_drop_mv": _round(drop, 1),
                    })
        if event is None:
            break
        start_event = event
        last_same = event
    return stalls


def _history_cliff_events(events: list[HistoryEvent],
                          reset_dt: Optional[datetime]) -> list[dict]:
    """A run of consecutive level steps with sum drop >= 15 pt against <= 50 mV
    of voltage movement (M-GAUGE CLIFF, history-derived)."""
    transitions: list[tuple[float, int, int]] = []
    for previous, current in zip(events, events[1:]):
        if current.level is not None and current.level != previous.level:
            transitions.append((current.offset_s, previous.level, current.level))

    cliffs: list[dict] = []
    run: Optional[dict] = None
    for offset_s, previous_level, level in transitions:
        if (run is not None
                and offset_s - run["end_s"] > GAUGE_CLIFF_MAX_STEP_GAP_S):
            # Steps an hour apart are separate drain episodes, not one run.
            run = _emit_cliff(run, events, reset_dt, cliffs)
        drop = previous_level - level
        if drop > 0:
            if run is None:
                run = {
                    "start_s": offset_s, "end_s": offset_s,
                    "level_from": previous_level, "level_to": level,
                    "drop_pt": 0,
                }
            run["end_s"] = offset_s
            run["level_to"] = level
            run["drop_pt"] += drop
        else:
            run = _emit_cliff(run, events, reset_dt, cliffs)
    _emit_cliff(run, events, reset_dt, cliffs)
    return cliffs


def _emit_cliff(run: Optional[dict], events: list[HistoryEvent],
                reset_dt: Optional[datetime], cliffs: list[dict]) -> None:
    if run is None:
        return
    if run["drop_pt"] >= GAUGE_CLIFF_MIN_DROP_PT:
        volt_start = _last_value(events, run["start_s"], "volt")
        volt_end = _last_value(events, run["end_s"], "volt")
        movement = None
        if volt_start is not None and volt_end is not None:
            movement = abs(volt_end - volt_start)
        if movement is not None and movement <= GAUGE_CLIFF_MAX_VOLT_MV:
            cliffs.append({
                "from_ts": _iso_at(reset_dt, run["start_s"]),
                "to_ts": _iso_at(reset_dt, run["end_s"]),
                "level_from": run["level_from"],
                "level_to": run["level_to"],
                "drop_pt": run["drop_pt"],
                "volt_movement_mv": _round(movement, 1),
            })
    return None


def _sleep_intervals(windows: list[dict], span: float) -> list[tuple[float, float]]:
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for window in windows:
        if window["start_s"] > cursor:
            gaps.append((cursor, window["start_s"]))
        cursor = max(cursor, window["end_s"])
    if cursor < span:
        gaps.append((cursor, span))
    return [(start, end) for start, end in gaps
            if end - start >= SLEEPCUR_MIN_SLEEP_S]


def _nearest_volt(volt_offsets: list[float], volt_values: list[float],
                  offset_s: float) -> Optional[tuple[float, float]]:
    """Closest ``volt=`` reading to ``offset_s`` as ``(distance_s, value_mv)``.

    The sampler only logs volt on selected event lines, so a reading just
    after a sleep-gap endpoint (the next wake) is a better bound than a stale
    reading from the gap start. ``bisect_left`` gives the two candidates; ties
    prefer the earlier reading.
    """
    position = bisect_left(volt_offsets, offset_s)
    best: Optional[tuple[float, float]] = None
    for index in (position - 1, position):
        if 0 <= index < len(volt_offsets):
            distance = abs(volt_offsets[index] - offset_s)
            if best is None or distance < best[0]:
                best = (distance, volt_values[index])
    return best


def _sleepcur(events: list[HistoryEvent], windows: list[dict],
              reset_dt: Optional[datetime], span: float) -> dict:
    volt_offsets = [event.offset_s for event in events if event.volt is not None]
    volt_values = [event.volt for event in events if event.volt is not None]
    if not volt_offsets:
        return {"status": "insufficient-data"}
    intervals: list[dict] = []
    implied: list[float] = []
    for start_s, end_s in _sleep_intervals(windows, span):
        if end_s <= start_s:
            continue
        start = _nearest_volt(volt_offsets, volt_values, start_s)
        end = _nearest_volt(volt_offsets, volt_values, end_s)
        if start is None or end is None:
            continue
        # RK-9: a stale reading is not an endpoint measurement. Both bounds
        # must be fresh, otherwise the interval contributes no current.
        if start[0] > VOLT_FRESHNESS_S or end[0] > VOLT_FRESHNESS_S:
            continue
        volt_start, volt_end = start[1], end[1]
        hours = (end_s - start_s) / 3600.0
        slope = (volt_end - volt_start) / hours
        # Spec 4.3: implied mA = slope x 2400 mAh / 800 mV. The magnitude is the
        # current drawn while the (falling) voltage decays; keep the signed
        # slope in the per-interval record and report the positive equivalent.
        milliamps = abs(slope) * SLEEPCUR_NOMINAL_MAH / SLEEPCUR_VOLT_SPAN_MV
        implied.append(milliamps)
        intervals.append({
            "start_ts": _iso_at(reset_dt, start_s),
            "end_ts": _iso_at(reset_dt, end_s),
            "duration_s": _round(end_s - start_s, 1),
            "volt_start_mv": _out_number(volt_start),
            "volt_end_mv": _out_number(volt_end),
            "slope_mv_per_h": _round(slope, 2),
            "implied_ma": _round(milliamps, 2),
        })
    if len(implied) < SLEEPCUR_MIN_FRESH_INTERVALS:
        return {
            "status": "insufficient-data",
            "fresh_intervals": len(implied),
            "intervals": intervals,
            "detail": (f"{len(implied)} fresh volt interval(s) (need "
                       f"{SLEEPCUR_MIN_FRESH_INTERVALS}); stale or missing "
                       "volt= readings cannot yield a sleep current (RK-9)"),
        }
    value = round(float(median(implied)), 2)
    return {
        "value": value,
        "intervals": intervals,
        "warn": value > T_HW_MAX_MA,
        "detail": (f"voltage-slope back-out over {len(intervals)} slept interval(s) "
                   f">= 30 min; median implied {value} mA (RK-9)"),
    }


def _sampler_metric(values: list[float]) -> dict:
    if not values:
        return {"status": "insufficient-data"}
    value = round(float(median(values)), 1)
    return {
        "value": value,
        "samples": len(values),
        "warn": value > 20.0,
        "detail": f"median sampler_connect_s {value} s over {len(values)} row(s)",
    }


def _sustained_hours(bad_hours: Iterable[int],
                     need: int = TK1_SUSTAINED_HOURS,
                     window: int = TK1_SUSTAINED_WINDOW_HOURS) -> bool:
    """True when >= ``need`` flagged hours fall inside any ``window`` hours.

    Spec 5 preamble: a threshold is "sustained" when it holds for >= 6 h. On a
    48 h run the flagged hours need not be consecutive, so this is the single
    deterministic reading of "sustained" used by T-K1 and T-W1: at least six
    distinct flagged hours within a span of at most eight hours.
    """
    hours = sorted(set(bad_hours))
    if len(hours) < need:
        return False
    return any(hours[index + need - 1] - hours[index] <= window
               for index in range(len(hours) - need + 1))


def _tripwires(tags: dict, hour_held: dict, hour_wakeups: dict, span: float,
               gauge: dict, sleepcur: dict) -> dict:
    hours = math.ceil(span / 3600.0) if span > 0 else 0
    tripwires: dict[str, str] = {}

    # T-K1: event-family tags over the held/wakeup thresholds, sustained per
    # spec 5 preamble. A missing event-family channel is not evidence of
    # absence (the known event0 defect may simply not be logged): never clear.
    event_tags = [tag for tag in tags if _EVENT_FAMILY_RE.search(tag)]
    if not event_tags:
        tripwires["T-K1"] = "insufficient-data"
    else:
        fired = False
        for tag in event_tags:
            bad_hours = [
                hour for hour in range(hours)
                if (hour_held.get((tag, hour), 0.0) > TK1_MAX_HELD_S_PER_H
                    or hour_wakeups.get((tag, hour), 0) > TK1_MAX_WAKEUPS_PER_H)
            ]
            if _sustained_hours(bad_hours):
                fired = True
        tripwires["T-K1"] = "fired" if fired else "clear"

    # T-K1b needs the pre/post kpd drop counter from the stage-B3 sidecars.
    # This stage does not parse kpd counters, so it stays insufficient-data
    # (never clear) to avoid arming D48 without the corroborating evidence.
    tripwires["T-K1b"] = "insufficient-data"

    # T-W1: WLAN AHB ISR > 4 min/h or any MT662x tag > 10 min/h, sustained with
    # the same >= 6 h reading as T-K1 (spec 5.1 + 5 preamble).
    watched = [tag for tag in tags
               if "wlan ahb isr" in tag.lower() or "mt662x" in tag.lower()]
    if not watched:
        tripwires["T-W1"] = "insufficient-data"
    else:
        fired = False
        for tag in watched:
            limit = (TW1_WLAN_MAX_HELD_S_PER_H if "wlan ahb isr" in tag.lower()
                     else TW1_MT662X_MAX_HELD_S_PER_H)
            bad_hours = [
                hour for hour in range(hours)
                if hour_held.get((tag, hour), 0.0) > limit
            ]
            if _sustained_hours(bad_hours):
                fired = True
        tripwires["T-W1"] = "fired" if fired else "clear"

    # T-HW: sleep-current median above 15 mA; insufficient if M-SLEEPCUR is.
    if sleepcur.get("status") == "insufficient-data":
        tripwires["T-HW"] = "insufficient-data"
    else:
        tripwires["T-HW"] = "fired" if sleepcur["value"] > T_HW_MAX_MA else "clear"

    # T-G1: >= 3 history-derived CLIFF events.
    tripwires["T-G1"] = "fired" if len(gauge["cliff_events"]) >= 3 else "clear"
    return tripwires


def analyze_history(text: str, history_path: Path, utc_offset: str,
                    slice_at_s: Optional[float] = None,
                    slice_source: str = "the SHUTDOWN record"
                    ) -> tuple[dict, dict, dict, list[str], Optional[int]]:
    """Parse and evaluate H1. Returns the verdict ``history`` object, metrics,
    tripwires, notes and the first observed level (for history-only start).

    ``slice_at_s`` (v1.0.7, spec 5.4): in revival mode the caller passes the
    SHUTDOWN control record's offset (or, after the v1.0.7 validation-round-2
    L1 extension, the ``stats=0:"shutdown"`` event's offset when the control
    record is absent); events at offsets strictly beyond it are dropped
    **before** window pairing, so post-revival charging/operator rows cannot
    pollute the soak metrics, tripwires or the H2 cross-check (F5/ADR-v107-C).
    ``slice_source`` names that boundary in the slice note. ``span_s``
    becomes the last kept event offset. When control records exist the
    verdict gains a ``termination`` object naming the shutdown, the slice,
    the revival START and the revival wall time (the wall literal of the
    revival boot's ``TIME:`` record).
    """
    parsed = parse_history(text, utc_offset)
    control: dict = parsed["control"]
    events: list[HistoryEvent] = parsed["events"]
    span: float = parsed["span_s"]
    reset_dt: Optional[datetime] = parsed["reset_dt"]
    notes: list[str] = list(parsed["notes"])

    termination: Optional[dict] = None
    if slice_at_s is not None:
        dropped = [event for event in events if event.offset_s > slice_at_s]
        if dropped:
            events = [event for event in events if event.offset_s <= slice_at_s]
            span = events[-1].offset_s if events else 0.0
            notes.append(
                "history: sliced at +"
                f"{_out_number(round(slice_at_s, 1))} s on "
                f"{slice_source}; {len(dropped)} post-revival event(s) "
                "excluded from soak metrics")
        else:
            span = min(span, slice_at_s) if events else 0.0
    if control["shutdown_offsets_s"]:
        shutdown_offset = control["shutdown_offsets_s"][-1]
        revival_start_offset: Optional[float] = next(
            (start for start in control["start_offsets_s"]
             if start > shutdown_offset), None)
        revival_wall: Optional[str] = next(
            (wall for mark_offset, wall in control["time_marks"]
             if revival_start_offset is not None
             and mark_offset >= revival_start_offset), None)
        termination = {
            "shutdown_offset_s": _out_number(shutdown_offset),
            "sliced_at_s": _out_number(slice_at_s),
            "revival_start_offset_s": _out_number(revival_start_offset),
            "revival_wall_ts": revival_wall,
        }

    running, _ = _running_windows(events, span, notes)
    awake = _awake_summary(running, span)
    per_hour, _ = _per_hour(events, running, reset_dt, span)
    tags, hour_held, hour_wakeups = _tag_attribution(events, running, span)
    gauge = {
        "stall_events": _history_stall_events(events, reset_dt),
        "cliff_events": _history_cliff_events(events, reset_dt),
    }
    sleepcur = _sleepcur(events, running, reset_dt, span)
    first_level = events[0].level if events else None

    awake_pct = awake["fraction_pct"]
    sleep_pct = round(100.0 - awake_pct, 2)
    metrics: dict[str, dict] = {
        "M-SLEEP": {
            "value": sleep_pct,
            "warn": sleep_pct < SLEEP_WARN_PCT,
            "detail": (f"deep-sleep share {sleep_pct} % of a {_round(span / 3600.0, 1)} h "
                       f"history span (warn < {SLEEP_WARN_PCT} %)"),
        },
        "M-AWAKE": {
            "value": awake_pct,
            "warn": awake_pct > AWAKE_WARN_PCT,
            "awake_windows": awake,
            "detail": (f"awake {awake_pct} % over {awake['windows']} window(s) "
                       f"(warn > {AWAKE_WARN_PCT} %)"),
        },
        "M-DRAIN": {
            "hours": [
                {"hour_start_ts": hour["hour_start_ts"],
                 "level_steps": hour["level_steps"],
                 "volt_slope_mv_per_h": hour["volt_slope_mv_per_h"]}
                for hour in per_hour
            ],
            "warn": any(
                hour["level_steps"] >= DRAIN_MIN_LEVEL_STEPS
                and hour["volt_slope_mv_per_h"] is not None
                and abs(hour["volt_slope_mv_per_h"]) >= DRAIN_MIN_VOLT_SLOPE_MV_PER_H
                for hour in per_hour
            ),
            "detail": ("per-hour level steps and volt slope; warn on >= 3 steps "
                       "with |slope| >= 75 mV/h"),
        },
        "M-WL": {
            "tags": {
                tag: {
                    "held_s": stats["held_s"],
                    "wakeups": stats["wakeups"],
                    "max_held_s_per_hour": _round(max(
                        (hour_held.get((tag, hour), 0.0)
                         for hour in range(math.ceil(span / 3600.0) if span > 0 else 0)),
                        default=0.0), 1),
                }
                for tag, stats in tags.items()
            },
            "wake_lock_tags": tags,
            "warn": False,
            "detail": ("wakelock-held seconds per tag; tagged-removal attribution "
                       "is a heuristic on this build"),
        },
        "M-GAUGE": {
            "stall_events": gauge["stall_events"],
            "cliff_events": gauge["cliff_events"],
            "warn": (len(gauge["stall_events"]) >= 1
                     or len(gauge["cliff_events"]) >= 3),
            "detail": ("STALL = flat >= 4 h with >= 30 mV decay; CLIFF = >= 15 pt "
                       "run against <= 50 mV; warn on >= 1 STALL or >= 3 CLIFF"),
        },
        "M-SLEEPCUR": sleepcur,
        # M-SAMPLER is CSV-sourced; the caller substitutes the real value.
        "M-SAMPLER": {"status": "insufficient-data"},
    }
    tripwires = _tripwires(tags, hour_held, hour_wakeups, span, gauge, sleepcur)

    history_object = {
        "path": str(history_path),
        "reset_ts": parsed["reset_ts"],
        "span_s": _out_number(span),
        "events": len(events),
        "awake": awake,
        "per_hour": per_hour,
        "wake_windows_count": len(running),
        "wake_lock_tags": tags,
        "termination": termination,
    }
    # Spec 4.2: the verdict is a committed record; scrub app/uid identifiers
    # from tag names and wake reasons after the rules have used the raw tags.
    _sanitize_history_identifiers(history_object, metrics, _IdentifierSanitizer())
    return history_object, metrics, tripwires, notes, first_level


def evaluate_history_only(
    run_id: str,
    history_path: Path,
    history_object: dict,
    metrics: dict,
    tripwires: dict,
    lint: dict,
    notes: list[str],
    first_level: Optional[int],
) -> dict:
    """History-only verdict: P1 from the history span, P2 deferred (no pulls)."""
    span = float(history_object["span_s"] or 0.0)
    reasons = list(notes)
    p1_ok = span >= SOAK_REQUIRED_S
    if not p1_ok:
        reasons.append(f"P1: history span {_out_number(span)} s < {SOAK_REQUIRED_S} s")
    p2 = {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
          "window_start_ts": None, "status": "not-evaluated"}
    reasons.append("P2: no pull records in history-only mode (not-evaluated)")
    fired = sorted(key for key, value in tripwires.items() if value == "fired")
    if fired:
        reasons.append("tripwire(s) fired: " + ", ".join(fired))
    if not p1_ok:
        run_class = "FAIL-exhaustion"
    elif fired:
        # Tripwires are annotative in the B1 contract; the PASS condition the
        # stage-B2 task states is "span ok, clean lint, no tripwire fired".
        run_class = "TRIPWIRE"
        reasons.append("history span passes P1 but an armed tripwire fired")
    else:
        run_class = "PASS"
        reasons.append("history span >= 48 h, privacy clean, no tripwire fired")

    gauge = metrics["M-GAUGE"]
    return {
        "run_id": run_id,
        "artifact": {"path": None, "rows": 0, "rows_online": 0,
                     "rows_offline": 0, "rows_bad": 0},
        "privacy_lint": lint,
        "start": {
            "anchor_ts": history_object["reset_ts"],
            "anchor_level_pct": first_level,
            "no_reset": False,
            "a_start": None,
        },
        "p1": {"ok": p1_ok, "span_s": _out_number(span),
               "required_s": SOAK_REQUIRED_S},
        "p2": p2,
        "p3": {"status": "not-evaluated", "level_pct": None},
        "annotations": {
            "stall_plateaus": [],
            "cliff_events": gauge["cliff_events"],
            "offline_start_ts": None,
            "death_estimate_ts": None,
            "death_window": None,
        },
        "run_class": run_class,
        "run_classes": [run_class],
        "reasons": reasons,
        "tripwires": tripwires,
        "metrics": metrics,
        "history": history_object,
    }


def _merge_lint(*lints: dict) -> dict:
    findings: list[dict] = []
    for lint in lints:
        findings.extend(lint["findings"])
    findings.sort(key=lambda item: (item["kind"], item["token"]))
    return {"ok": not findings, "findings": findings}


# ---------------------------------------------------------------------------
# Stage B4 -- H2 header cross-check (spec 4.2 H2, 4.3 M-SLEEP).
# ---------------------------------------------------------------------------
def _parse_h2_duration(text: str) -> Optional[float]:
    """``1d 11h 1m 24s 839ms`` (any subset, any spacing) -> seconds."""
    parts = _H2_DURATION_PART_RE.findall(_H2_PAREN_RE.sub(" ", text))
    if not parts:
        return None
    return sum(int(number) * _H2_UNIT_SECONDS[unit.lower()]
               for number, unit in parts)


def parse_time_on_battery(text: str) -> tuple[Optional[float], Optional[float]]:
    """First ``Time on battery:`` line in a batterystats dump/header ->
    ``(realtime_s, uptime_s)``.

    The single shared implementation of the soak duration grammar; the
    analyzer's H2 channel and the v2 sampler both consume it (ADR-v107-A).
    ``uptime`` is the awake clock (Android uptime excludes deep sleep); a
    missing clause is ``None``. The colon-anchored match never selects the
    ``Time on battery screen off:`` line.
    """
    for raw in text.splitlines():
        match = _H2_TIME_ON_BATTERY_RE.match(raw)
        if match is None:
            continue
        realtime: Optional[float] = None
        uptime: Optional[float] = None
        for clause in _H2_CLAUSE_SPLIT_RE.split(match.group("clauses")):
            lowered = clause.lower()
            for keyword in ("realtime", "uptime"):
                position = lowered.find(keyword)
                if position < 0:
                    continue
                value = _parse_h2_duration(clause[:position])
                if keyword == "realtime":
                    realtime = value
                else:
                    uptime = value
        return realtime, uptime  # the key line is unique; a second copy is not expected
    return None, None


def parse_h2(text: str) -> dict:
    """Extract ``h2_realtime_s`` / ``h2_uptime_s`` from H2's header.

    Thin wrapper over the shared grammar (:func:`parse_time_on_battery`); the
    wrapped shape is what the H2 verdict block and the gate tests consume.
    """
    realtime, uptime = parse_time_on_battery(text)
    return {"h2_realtime_s": realtime, "h2_uptime_s": uptime}


def h2_report(path: Path, parsed: dict,
              h1_awake_s: Optional[float]) -> dict:
    """Assemble the top-level ``h2`` verdict object.

    Semantics (ADR-v107-B): ``uptime`` IS the awake clock (Android uptime
    excludes deep sleep -- the v1.0.6 spec's own run-1 arithmetic and the gate
    doc's §12 warning box already treat it so); ``realtime - uptime`` is the
    deep-sleep share, reported as ``h2_asleep_s``. ``crosscheck_ok`` compares
    H1's awake sum against H2 **uptime**; it is ``None`` when either side is
    unavailable; the caller only appends a reason line on an explicit
    ``False``.
    """
    realtime = parsed["h2_realtime_s"]
    uptime = parsed["h2_uptime_s"]
    # Float subtraction below would surface noise as "…40299999998"; the
    # 3-decimal rounding keeps the emitted number clean (as ``h2_awake_s``
    # has always done).
    awake = uptime
    asleep = (realtime - uptime
              if realtime is not None and uptime is not None else None)
    report = {
        "path": str(path),
        "h2_realtime_s": _out_number(realtime),
        "h2_uptime_s": _out_number(uptime),
        "h2_awake_s": _round(awake, 3),
        "h2_asleep_s": _round(asleep, 3),
        "h1_awake_s": _out_number(h1_awake_s),
        "delta_s": None,
        "crosscheck_ok": None,
    }
    if awake is not None and h1_awake_s is not None:
        delta = h1_awake_s - awake
        rounded = _round(delta, 1)
        # Float subtraction noise must not surface as "-0.0".
        report["delta_s"] = 0.0 if rounded == 0 else rounded
        report["crosscheck_ok"] = (
            abs(delta) <= H2_CROSSCHECK_ABS_S
            or abs(delta) <= H2_CROSSCHECK_FRACTION * abs(awake)
        )
    return report


# ---------------------------------------------------------------------------
# Stage B3 -- t0, sidecars, A-SILENCE (spec 4.1 S-START-2, 5.5).
# ---------------------------------------------------------------------------
def _zone(utc_offset: str) -> timezone:
    """``-0600`` -> a fixed-offset timezone."""
    sign = 1 if utc_offset[0] == "+" else -1
    return timezone(sign * timedelta(
        hours=int(utc_offset[1:3]), minutes=int(utc_offset[3:5])))


def _parse_timestamp(value) -> Optional[float]:
    """ISO (with offset, ``Z``, or naive local) or numeric epoch -> epoch seconds."""
    raw = str(value).strip() if value is not None else ""
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    candidate = raw.replace("Z", "+00:00")
    for parse in (lambda text: datetime.strptime(text, _ISO_FMT),
                  datetime.fromisoformat):
        try:
            parsed = parse(candidate)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_zone(DEFAULT_UTC_OFFSET))
        return parsed.timestamp()
    return None


def _format_epoch(epoch: Optional[float],
                  utc_offset: str = DEFAULT_UTC_OFFSET) -> Optional[str]:
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, tz=_zone(utc_offset)).strftime(_ISO_FMT)


@dataclass(slots=True)
class SidecarBundle:
    directory: Path
    files: list[str]
    header: dict
    header_text: str
    # (name, text) pairs for the privacy lint; every file in the directory.
    texts: list[tuple[str, str]]
    # (epoch, name) for each ``<epoch_ts>.txt`` sidecar.
    epochs: list[tuple[float, str]]
    # (name, text) for sampler-log files (anything else that is text-like).
    logs: list[tuple[str, str]]
    notes: list[str]


def _is_sampler_log(name: str) -> bool:
    lowered = name.lower()
    if lowered == SIDECAR_HEADER_NAME:
        return False
    return (lowered.endswith((".log", ".txt", ".out"))
            or "sampler" in lowered or "log" in lowered)


def load_sidecars(directory: Path) -> SidecarBundle:
    """Read a sidecar directory: ``<epoch_ts>.txt`` pulls and run-header.json.

    Unreadable files are recorded as notes, never fatal: sidecars are best-effort
    by permission (spec 4.2).
    """
    bundle = SidecarBundle(directory=directory, files=[], header={},
                           header_text="", texts=[], epochs=[], logs=[],
                           notes=[])
    try:
        entries = sorted(path for path in directory.iterdir() if path.is_file())
    except OSError as error:
        bundle.notes.append(f"sidecar: cannot list {directory}: {error}")
        return bundle
    for path in entries:
        name = path.name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            bundle.notes.append(f"sidecar: cannot read {name}: {error}")
            continue
        bundle.files.append(name)
        bundle.texts.append((name, text))
        match = _SIDECAR_NAME_RE.match(name)
        if name == SIDECAR_HEADER_NAME:
            bundle.header_text = text
            try:
                loaded = json.loads(text)
            except json.JSONDecodeError:
                loaded = None
                bundle.notes.append("sidecar: run-header.json is not valid JSON")
            if isinstance(loaded, dict):
                bundle.header = loaded
        elif match:
            bundle.epochs.append((float(match.group(1)), name))
        elif _is_sampler_log(name):
            bundle.logs.append((name, text))
    return bundle


def resolve_t0(header: dict, samples: list[Sample],
               history_reset_dt: Optional[datetime],
               utc_offset: str = DEFAULT_UTC_OFFSET) -> dict:
    """t0 = run-header unplug time > first discharging CSV row > history reset.

    Returns ``{"epoch", "iso", "source"}``; ``source`` is ``"none"`` when no
    anchor exists (A-SILENCE and v2 P1 are then not evaluable).
    """
    epoch = _parse_timestamp(header.get("t0_unplug_ts")) if header else None
    if epoch is not None:
        return {"epoch": epoch, "iso": _format_epoch(epoch, utc_offset),
                "source": "run-header"}
    for sample in samples:
        if (sample.online and sample.ts_epoch is not None
                and sample.status in DISCHARGE_STATUSES):
            return {"epoch": sample.ts_epoch,
                    "iso": sample.ts_iso or _format_epoch(sample.ts_epoch, utc_offset),
                    "source": "csv-first-discharging"}
    if history_reset_dt is not None:
        return {"epoch": history_reset_dt.timestamp(),
                "iso": history_reset_dt.strftime(_ISO_FMT),
                "source": "history-reset"}
    return {"epoch": None, "iso": None, "source": "none"}


def _log_timestamps(text: str) -> list[float]:
    """Every ISO or 10-digit epoch timestamp in a sampler log (naive = local)."""
    values: set[float] = set()
    for match in _LOG_ISO_RE.finditer(text):
        epoch = _parse_timestamp(match.group(0))
        if epoch is not None:
            values.add(epoch)
    for match in _LOG_EPOCH_RE.finditer(text):
        values.add(float(match.group(1)))
    return sorted(values)


def evaluate_silence(t0: dict, samples: list[Sample],
                     bundle: Optional[SidecarBundle],
                     csv_path: Optional[Path],
                     utc_offset: str = DEFAULT_UTC_OFFSET) -> dict:
    """Rule A-SILENCE: any host-contact timestamp strictly inside
    ``(t0, t0 + 172800 s)`` reclassifies the run OBSERVE (spec 5.5)."""
    if bundle is None:
        return {"check": SILENCE_NOT_EVALUATED, "evidence": [],
                "detail": "no --sidecar-dir given; A-SILENCE not evaluated"}
    if t0.get("epoch") is None:
        return {"check": SILENCE_NOT_EVALUATED, "evidence": [],
                "detail": "t0 unknown; A-SILENCE cannot be evaluated"}

    start = t0["epoch"]
    end = start + SILENCE_WINDOW_S
    evidence: list[dict] = []
    csv_label = str(csv_path) if csv_path is not None else None
    for sample in samples:
        if sample.ts_epoch is not None and start < sample.ts_epoch < end:
            evidence.append({
                "kind": "csv_row",
                "ts": _out_number(sample.ts_epoch),
                "ts_iso": sample.ts_iso or _format_epoch(sample.ts_epoch, utc_offset),
                "file": csv_label,
            })
    for epoch, name in bundle.epochs:
        if start < epoch < end:
            evidence.append({
                "kind": "sidecar", "ts": _out_number(epoch),
                "ts_iso": _format_epoch(epoch, utc_offset),
                "file": str(bundle.directory / name),
            })
    for name, text in bundle.logs:
        for epoch in _log_timestamps(text):
            if start < epoch < end:
                evidence.append({
                    "kind": "log", "ts": _out_number(epoch),
                    "ts_iso": _format_epoch(epoch, utc_offset),
                    "file": str(bundle.directory / name),
                })
    evidence.sort(key=lambda item: (item["ts"], item["kind"], str(item["file"])))
    return {
        "check": SILENCE_VIOLATED if evidence else SILENCE_CLEAR,
        "evidence": evidence,
        "detail": (f"{len(evidence)} host-contact artifact(s) inside "
                   f"({t0['iso']}, +{SILENCE_WINDOW_S} s)"
                   if evidence else
                   "no host-contact artifact inside the silent window"),
    }


def _apply_observe(verdict: dict, silence: dict) -> None:
    """OBSERVE semantics: annul P1/P2/P3, keep measured numbers, keep the rest."""
    for key in ("p1", "p2", "p3"):
        current = verdict.get(key)
        if isinstance(current, dict) and current.get("status") != "annulled":
            verdict[f"{key}_measured"] = current
        verdict[key] = {"status": "annulled"}
    classes = [name for name in verdict.get("run_classes", [])
               if name not in ("OBSERVE", "PASS")]
    verdict["run_classes"] = ["OBSERVE"] + classes
    verdict["run_class"] = "OBSERVE"
    verdict["observe_evidence"] = silence["evidence"]
    verdict.setdefault("reasons", []).append(
        "OBSERVE: A-SILENCE violated by "
        f"{len(silence['evidence'])} host-contact artifact(s) inside "
        f"(t0, t0+{SILENCE_WINDOW_S} s); evidence retained, metrics and "
        "tripwires evaluated, P1-P3 annulled (spec 5.5)")


# ---------------------------------------------------------------------------
# Stage B3 -- v2 end-window P1/P2/P3 (spec 4.2/4.3, S-START-2 cross-check).
# ---------------------------------------------------------------------------
# A v2 P1/P2 candidate must have been captured on battery. Charging rows are
# P3 evidence; their batt_realtime_s is frozen at plug-in and stops advancing
# entirely across a power-off, so they can never carry the S-START-2 clock
# comparison (run-2 defect 4's structural half, ADR-v107-C / spec 5.3).
_ON_BATTERY_STATUSES = DISCHARGE_STATUSES  # {3 discharging, 4 not charging}


def _on_battery_row(sample: Sample) -> bool:
    """True when a v2 end-window/grace candidate was captured on battery."""
    return sample.status in _ON_BATTERY_STATUSES


def _v2_grace_row(rows: list[Sample], target_ts: float, after_ts: float,
                  previous_realtime: float) -> Optional[Sample]:
    """Closest row within the +/-10 min grace window with advancing realtime."""
    best: Optional[Sample] = None
    for row in rows:
        if not _on_battery_row(row):
            continue  # charging rows are P3 evidence, never grace candidates
        if row.ts_epoch is None or row.batt_realtime_s is None:
            continue
        if row.ts_epoch <= after_ts:
            continue
        if abs(row.ts_epoch - target_ts) > GRACE_TOLERANCE_S:
            continue
        if row.batt_realtime_s <= previous_realtime:
            continue
        if (best is None
                or abs(row.ts_epoch - target_ts) < abs(best.ts_epoch - target_ts)):
            best = row
    return best


def _v2_start_evidence(pre_rows: list[Sample], t0: dict) -> tuple[
        Optional[str], Optional[float], Optional[bool], list[str]]:
    """A-START from the charging phase (spec 4.1/4.3, v2): rows at or before
    t0 whose status is charging/full, plus the last ``reset-performed`` row.

    The end-window rows are expected to sit at a low level, so they must never
    be used as start evidence. Shared by ``evaluate_v2`` and ``evaluate_revival``
    (spec 5.6 / ADR-v107-C); extracted verbatim from ``evaluate_v2`` so its
    behaviour does not change. Returns ``(anchor_ts, anchor_level, a_start,
    reasons)``.
    """
    reasons: list[str] = []
    charging_phase = [
        sample for sample in pre_rows
        if sample.status in (STATUS_CHARGING, 5)  # 5 = BATTERY_STATUS_FULL
    ]
    reset_rows = [
        sample for sample in pre_rows
        if sample.sampler_note and "reset-performed" in sample.sampler_note
    ]
    if reset_rows and reset_rows[-1] not in charging_phase:
        charging_phase.append(reset_rows[-1])
    if charging_phase:
        best = max(charging_phase,
                   key=lambda sample: (sample.level_pct, -sample.ts_epoch))
        anchor_ts, anchor_level = best.ts_iso, best.level_pct
        a_start = best.level_pct >= ASTART_MIN_LEVEL_PCT
        if not a_start:
            reasons.append(
                f"A-START: charging-phase maximum level "
                f"{_out_number(best.level_pct)} % < {ASTART_MIN_LEVEL_PCT} % "
                "(INVALID_START)")
    else:
        anchor_ts, anchor_level, a_start = t0.get("iso"), None, None
        reasons.append(
            "A-START: no charging-phase rows (ts<=t0) in the supplied CSV(s)")
    return anchor_ts, anchor_level, a_start, reasons


def _v2_p3(online: list[Sample],
           t0_epoch: Optional[float]) -> tuple[dict, list[str]]:
    """P3: a post-soak charging row reaches >= 90 % after t0+48 h (spec 4.3).

    Shared by ``evaluate_v2`` and ``evaluate_revival`` (spec 5.6); identical
    semantics and reason strings. Returns ``(p3, reasons)``.
    """
    reasons: list[str] = []
    p3: dict = {"status": SILENCE_NOT_EVALUATED, "level_pct": None, "ts": None}
    if t0_epoch is None:
        reasons.append("P3: t0 unknown (not-evaluated)")
        return p3, reasons
    post = [
        sample for sample in online
        if sample.ts_epoch > t0_epoch + SOAK_REQUIRED_S
        and sample.status == STATUS_CHARGING
        and sample.level_pct is not None
    ]
    qualifying = [sample for sample in post
                  if sample.level_pct >= P3_MIN_LEVEL_PCT]
    if qualifying:
        best = max(qualifying, key=lambda sample: sample.level_pct)
        p3 = {"status": "pass", "level_pct": _out_number(best.level_pct),
              "ts": best.ts_iso}
    else:
        reasons.append("P3: no post-soak charging row at >= 90 % (not-evaluated)")
    return p3, reasons


def evaluate_v2(run_id: str, csv_path: Path, samples: list[Sample], lint: dict,
                t0: dict, history_span_s: Optional[float] = None,
                history_reset_ts: Optional[str] = None) -> dict:
    """End-window verdict for a v2 CSV (header carries ``batt_realtime_s``)."""
    online = sorted(
        (sample for sample in samples if sample.online and sample.ts_epoch is not None),
        key=lambda sample: (sample.ts_epoch, sample.line_no),
    )
    reasons: list[str] = []
    t0_epoch = t0.get("epoch")

    # A-START is decided on the charging phase; see _v2_start_evidence.
    pre = ([sample for sample in online if sample.ts_epoch <= t0_epoch]
           if t0_epoch is not None else [])
    anchor_ts, anchor_level, a_start, start_reasons = _v2_start_evidence(pre, t0)
    reasons.extend(start_reasons)
    start = {
        "anchor_ts": anchor_ts,
        "anchor_level_pct": _out_number(anchor_level),
        "no_reset": history_reset_ts is None,
        "a_start": a_start,
    }

    # P1: wall >= t0+48 h, realtime >= 48 h, |wall delta - realtime| <= 300 s.
    p1 = {"ok": None, "status": SILENCE_NOT_EVALUATED, "span_s": None,
          "wall_s": None, "required_s": SOAK_REQUIRED_S, "clock_check": None,
          "pull_ts": None}
    first: Optional[Sample] = None
    if t0_epoch is None:
        p1["detail"] = ("t0 unknown (no run-header t0, no discharging CSV row, "
                        "no history reset)")
        reasons.append("P1: t0 unknown; end-window duration not evaluated "
                       "(not-evaluated)")
    else:
        candidates = sorted(
            (sample for sample in online
             if sample.ts_epoch - t0_epoch >= SOAK_REQUIRED_S
             and _on_battery_row(sample)),
            key=lambda sample: (sample.ts_epoch, sample.line_no),
        )
        for row in candidates:
            if row.batt_realtime_s is None:
                continue
            wall = row.ts_epoch - t0_epoch
            if (row.batt_realtime_s >= SOAK_REQUIRED_S
                    and abs(wall - row.batt_realtime_s) <= CLOCK_TOLERANCE_S):
                first = row
                p1 = {"ok": True, "status": "pass",
                      "span_s": _out_number(row.batt_realtime_s),
                      "wall_s": _out_number(wall),
                      "required_s": SOAK_REQUIRED_S, "clock_check": "pass",
                      "pull_ts": row.ts_iso}
                reasons.append(
                    f"P1: first end-window pull at wall +{_out_number(wall)} s "
                    f"reads realtime {_out_number(row.batt_realtime_s)} s "
                    "(PASS)")
                break
        if first is None:
            probe = next(
                (sample for sample in candidates
                 if sample.batt_realtime_s is not None),
                candidates[0] if candidates else None,
            )
            if probe is None:
                p1.update({"ok": False, "status": "fail", "clock_check": "no-pull"})
                reasons.append("P1: no end-window row at or after t0+48 h "
                               "(FAIL-exhaustion)")
            elif probe.batt_realtime_s is None:
                p1.update({"status": SILENCE_NOT_EVALUATED,
                           "pull_ts": probe.ts_iso})
                reasons.append("P1: end-window row carries no batt_realtime_s; "
                               "clock cross-check impossible (not-evaluated)")
            else:
                wall = probe.ts_epoch - t0_epoch
                realtime = probe.batt_realtime_s
                divergence = wall - realtime
                p1.update({"span_s": _out_number(realtime),
                           "wall_s": _out_number(wall),
                           "pull_ts": probe.ts_iso})
                if abs(divergence) <= CLOCK_TOLERANCE_S:
                    p1.update({"ok": False, "status": "fail",
                               "clock_check": "pass"})
                    reasons.append(
                        f"P1: realtime {_out_number(realtime)} s < "
                        f"{SOAK_REQUIRED_S} s at wall +{_out_number(wall)} s "
                        "(FAIL-exhaustion)")
                elif divergence > CLOCK_TOLERANCE_S:
                    # Death signature: realtime behind wall with the history
                    # tail ending early (or no history to bound the run). Any
                    # other divergence is a host clock/tooling bug (S-START-2).
                    truncated = (history_span_s is None
                                 or history_span_s < wall - CLOCK_TOLERANCE_S)
                    p1.update({"ok": False, "status": "fail",
                               "clock_check": "death-signature",
                               "divergence_s": _out_number(divergence)})
                    if truncated:
                        reasons.append(
                            f"P1: realtime {_out_number(realtime)} s is "
                            f"{_out_number(divergence)} s behind wall and the "
                            "history tail ends early: death signature "
                            "(FAIL-exhaustion)")
                    else:
                        p1.update({"status": "invalid", "clock_check": "invalid"})
                        reasons.append(
                            f"P1: realtime {_out_number(realtime)} s is "
                            f"{_out_number(divergence)} s behind wall but the "
                            "history spans the run: host clock divergence "
                            "(INVALID-CLOCK)")
                else:
                    p1.update({"ok": False, "status": "invalid",
                               "clock_check": "invalid",
                               "divergence_s": _out_number(divergence)})
                    reasons.append(
                        f"P1: realtime {_out_number(realtime)} s is ahead of "
                        f"wall by {_out_number(-divergence)} s (INVALID-CLOCK)")

    # P2: grace pulls at first success +30/+60 min with advancing realtime.
    p2 = {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
          "window_start_ts": None, "status": SILENCE_NOT_EVALUATED,
          "pulls": []}
    if first is not None and first.batt_realtime_s is not None:
        grace1 = _v2_grace_row(
            online, first.ts_epoch + GRACE_OFFSET_S, first.ts_epoch,
            first.batt_realtime_s)
        grace2 = None
        if grace1 is not None:
            grace2 = _v2_grace_row(
                online, first.ts_epoch + 2 * GRACE_OFFSET_S, grace1.ts_epoch,
                grace1.batt_realtime_s)
        pulls = [row for row in (grace1, grace2) if row is not None]
        ok = len(pulls) == GRACE_SAMPLES_REQUIRED
        p2 = {
            "ok": ok, "count": len(pulls),
            "required": GRACE_SAMPLES_REQUIRED,
            "window_start_ts": _format_epoch(first.ts_epoch + GRACE_OFFSET_S),
            "status": "pass" if ok else "fail",
            "pulls": [{"ts": row.ts_iso,
                       "batt_realtime_s": _out_number(row.batt_realtime_s)}
                      for row in pulls],
        }
        if not ok:
            reasons.append(
                f"P2: {len(pulls)} of {GRACE_SAMPLES_REQUIRED} grace pulls "
                "advancing at +30/+60 min (FAIL-stability)")

    # P3: post-soak recharge reaches >= 90 % while charging (shared block).
    p3, p3_reasons = _v2_p3(online, t0_epoch)
    reasons.extend(p3_reasons)

    # Precedence (v2): INVALID-CLOCK > INVALID-START-EVIDENCE > INVALID_START >
    # FAIL-exhaustion > FAIL-stability > PASS; INCOMPLETE only when P1 lacks
    # data. Missing start evidence must never fall through to PASS.
    run_classes: list[str] = []
    if p1.get("clock_check") == "invalid":
        run_classes.append("INVALID-CLOCK")
    if a_start is None:
        run_classes.append("INVALID-START-EVIDENCE")
    elif a_start is False:
        run_classes.append("INVALID_START")
    if p1["ok"] is False and "INVALID-CLOCK" not in run_classes:
        run_classes.append("FAIL-exhaustion")
    if p1["ok"] is True and p2["ok"] is False:
        run_classes.append("FAIL-stability")
    if not run_classes:
        if p1["ok"] is True:
            run_classes.append("PASS")
            reasons.append("end-window P1/P2 pass; P3 " + p3["status"]
                           + " (spec 4.3)")
        else:
            run_classes.append("INCOMPLETE")
            reasons.append("P1 could not be evaluated (missing data)")

    soak_rows = ([sample for sample in online
                  if sample.ts_epoch >= t0_epoch + SOAK_REQUIRED_S]
                 if t0_epoch is not None else [])
    annotations = {
        "stall_plateaus": find_stall_plateaus(soak_rows),
        "cliff_events": find_cliff_events(soak_rows),
        "offline_start_ts": None,
        "death_estimate_ts": None,
        "death_window": None,
    }
    return {
        "run_id": run_id, "artifact": _artifact(csv_path, samples),
        "privacy_lint": lint, "start": start, "p1": p1, "p2": p2, "p3": p3,
        "annotations": annotations, "run_class": run_classes[0],
        "run_classes": run_classes, "reasons": reasons,
        "tripwires": {tw: TRIPWIRE_UNEVALUATED for tw in TRIPWIRE_IDS},
        "metrics": _insufficient_metrics(),
    }


# ---------------------------------------------------------------------------
# Stage v1.0.7 -- revival evidence and the §9 classification (spec 5.5/5.6,
# ADR-v107-C). A death case classifies from the revived history tail, H2
# header and revival battery dump; a late-contact case from the frozen
# plug-in realtime and the +30/+60 min answered pulls.
# ---------------------------------------------------------------------------
EXHAUSTION_BAND_MAX_PCT = 5      # spec 5.6/9.3: revival at ~0-5 % => exhaustion
STABILITY_BAND_MIN_PCT = 20      # spec 5.6/9.3: revival > 20 % (+ discontinuity) => stability

# The auto-reset detection band: a realtime drop beyond this (the on-battery
# clock can only freeze, not fall, while charging) is a charge-full auto-reset
# between pulls (spec 5.6).
CHARGE_RESET_DROP_S = 600.0
# The non-decreasing tolerance for late-contact grace pulls: strict
# advancement cannot be required while charging, so equal-or-better reads
# (frozen clock) count as advancing within this slack (spec 5.6).
LATE_CONTACT_SLACK_S = 60.0

_REVIVAL_INT_FIELDS = {  # subsets of `dumpsys battery` (spec 5.5)
    "level_pct":  re.compile(r"^\s*level:\s*(\d+)\s*$", re.MULTILINE),
    "voltage_mv": re.compile(r"^\s*voltage:\s*(\d+)\s*$", re.MULTILINE),
    "status":     re.compile(r"^\s*status:\s*(\d+)\s*$", re.MULTILINE),
    "health":     re.compile(r"^\s*health:\s*(\d+)\s*$", re.MULTILINE),
}


def parse_revival(text: str) -> dict:
    """``dumpsys battery`` capture at first revived contact ->
    ``{"level_pct": int|None, "voltage_mv": …, "status": …, "health": …}``.
    Missing fields stay ``None``; the classification documents the fallback
    (spec 5.5, D1e)."""
    result: dict[str, Optional[int]] = {}
    for key, pattern in _REVIVAL_INT_FIELDS.items():
        match = pattern.search(text)
        result[key] = int(match.group(1)) if match is not None else None
    return result


def _death_tail(history_object: dict) -> tuple[
        Optional[float], Optional[int], Optional[str]]:
    """``(tail_offset_s, tail_level_pct, tail_wall_ts)`` from a sliced history.

    ``tail_offset_s`` is the last kept event offset (the history object's
    ``span_s``), the tail level is the level at that hour-end readout and the
    wall time is ``reset + tail offset`` (history reset is local time,
    DEFAULT_UTC_OFFSET fallback as ever). The revival wall itself comes from
    the history's ``TIME:`` record, not from this clock (it freezes while off).
    """
    tail_offset = history_object.get("span_s")
    level: Optional[int] = None
    per_hour = history_object.get("per_hour") or []
    if per_hour and isinstance(per_hour[-1], dict):
        level = per_hour[-1].get("level_end")
    wall: Optional[str] = None
    reset_ts = history_object.get("reset_ts")
    if reset_ts is not None and tail_offset is not None:
        try:
            reset_dt = datetime.strptime(reset_ts, _ISO_FMT)
        except ValueError:
            reset_dt = None
        if reset_dt is not None:
            wall = (reset_dt
                    + timedelta(seconds=tail_offset)).strftime(_ISO_FMT)
    return tail_offset, level, wall


def _boot_discontinuity(control: dict) -> bool:
    """A START record with no earlier SHUTDOWN in the control list (spec 5.6
    D1c): a reviving boot not preceded by a recorded clean shutdown."""
    shutdowns = control.get("shutdown_offsets_s") or []
    starts = control.get("start_offsets_s") or []
    return any(
        not any(shutdown < start for shutdown in shutdowns)
        for start in starts)


def _shutdown_token_offset(events: list[HistoryEvent]) -> Optional[float]:
    """Last event carrying the ``stats=0:"shutdown"`` token, else ``None``.

    Spec 5.4 extension (v1.0.7 validation round 2, L1): an alternate ROM
    shape can drop the ``(8) SHUTDOWN`` control record while the event
    stream still records the shutdown; the death slice then bounds at this
    event's offset instead of leaving post-revival rows in the soak metrics.
    """
    for event in reversed(events):
        if _HISTORY_SHUTDOWN_EVENT_TOKEN in event.tokens:
            return event.offset_s
    return None


def _answered_grace_row(rows: list[Sample], target_ts: float, after_ts: float,
                        previous_realtime: float,
                        advancement_annulled: bool
                        ) -> tuple[Optional[Sample], bool]:
    """Closest answered row within the +/-10 min grace window (late-contact).

    "Answered" = the sampler produced the row. The realtime-advancement
    criterion is relaxed to non-decreasing with
    :data:`LATE_CONTACT_SLACK_S` (the on-battery clock is frozen while
    charging, spec 5.6/9.5); a realtime drop beyond
    :data:`CHARGE_RESET_DROP_S` is a charge-full auto-reset between pulls --
    the row still counts as answered and the drop annuls the advancement
    criterion for the remaining pulls (answerability still required)."""
    best: Optional[Sample] = None
    auto_reset = advancement_annulled
    for row in rows:
        if row.ts_epoch is None or row.batt_realtime_s is None:
            continue
        if row.ts_epoch <= after_ts:
            continue
        if abs(row.ts_epoch - target_ts) > GRACE_TOLERANCE_S:
            continue
        if (best is None
                or abs(row.ts_epoch - target_ts) < abs(best.ts_epoch - target_ts)):
            best = row
    if best is not None and not auto_reset:
        if best.batt_realtime_s < previous_realtime - CHARGE_RESET_DROP_S:
            auto_reset = True  # charge-full auto-reset between pulls
    return best, auto_reset


def evaluate_revival(
    run_id: str,
    csv_path: Optional[Path],
    samples: list[Sample],
    lint: dict,
    t0: dict,
    *,
    kind: str,                      # "death" | "late-contact"
    revival: dict,                  # parse_revival output
    history_object: dict,           # already sliced when kind == "death"
    metrics: dict,
    tripwires: dict,
    parsed_h2: Optional[dict],
    notes: list[str],
) -> dict:
    """``--death-procedure`` / ``--late-contact`` verdict: gate §9 coded
    (spec 5.6, ADR-v107-C).

    A death case classifies from the revived history tail, H2 header and
    revival battery dump -- never from a v2 row's clock comparison. A
    live CSV row cannot reach the P1 comparison because ``clock_check`` is
    ``not-evaluated`` by construction; the caller slices the history at the
    SHUTDOWN boundary in death mode so post-revival CSV content cannot
    pollute the metrics (F5). Precedence follows gate §5.2 as far as it
    applies: REDACT_REQUIRED (caller) > OBSERVE (caller) > INVALID_START /
    INVALID-START-EVIDENCE > FAIL-exhaustion > FAIL-stability > PASS;
    INVALID-CLOCK cannot occur.
    """
    online = sorted(
        (sample for sample in samples if sample.online and sample.ts_epoch is not None),
        key=lambda sample: (sample.ts_epoch, sample.line_no),
    )
    t0_epoch = t0.get("epoch")
    reasons: list[str] = list(notes)

    # A-START: the shared charging-phase evidence, identical to the v2 path.
    pre = ([sample for sample in online if sample.ts_epoch <= t0_epoch]
           if t0_epoch is not None else [])
    anchor_ts, anchor_level, a_start, start_reasons = _v2_start_evidence(pre, t0)
    reasons.extend(start_reasons)
    start = {
        "anchor_ts": anchor_ts,
        "anchor_level_pct": _out_number(anchor_level),
        "no_reset": history_object.get("reset_ts") is None,
        "a_start": a_start,
    }

    # Duration evidence (spec 5.6): the H2 realtime total when --h2 is
    # supplied (the same role the legacy path assigns to --h2), else the
    # sliced history tail offset. No wall cross-check is possible across a
    # power-off: the batterystats clocks stop while the device is off.
    if parsed_h2 is not None and parsed_h2.get("h2_realtime_s") is not None:
        span = float(parsed_h2["h2_realtime_s"])
        evidence = "revived-h2-realtime"
    else:
        span = float(history_object.get("span_s") or 0.0)
        evidence = "history-tail-offset"
    span_ok = span >= SOAK_REQUIRED_S
    p1 = {
        "ok": span_ok, "status": "pass" if span_ok else "fail",
        "span_s": _out_number(span), "required_s": SOAK_REQUIRED_S,
        "evidence": evidence, "clock_check": "not-evaluated",
        "pull_ts": None,
        "detail": ("no wall cross-check: batterystats clocks stop while the "
                   "device is powered off, so any row captured after a "
                   "power-off carries a frozen on-battery realtime and "
                   "wall-vs-realtime is meaningless (spec 2.1 / 5.6)"),
    }
    reasons.append(
        f"P1: on-battery span {_out_number(span)} s from {evidence} "
        f"({'within' if span_ok else 'short of'} {SOAK_REQUIRED_S} s; clock "
        "cross-check not-evaluated)")

    control = history_object.get("control") or {}
    death: Optional[dict] = None
    death_window: Optional[list[str]] = None
    p2: dict
    kind_class: str
    if kind == "death":
        # No live pulls can exist in a death case (spec 5.6).
        p2 = {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
              "status": "not-evaluated"}
        reasons.append(
            "P2: no live pulls can exist in a death case (not-evaluated)")
        level = revival.get("level_pct")
        termination = history_object.get("termination") or {}
        tail_offset, tail_level, tail_wall = _death_tail(history_object)
        terminal = {
            "tail_offset_s": _out_number(tail_offset),
            "tail_level_pct": _out_number(tail_level),
            "tail_wall_ts": tail_wall,
            "shutdown_offset_s": termination.get("shutdown_offset_s"),
            "revival_start_offset_s": termination.get("revival_start_offset_s"),
            "revival_wall_ts": termination.get("revival_wall_ts"),
        }
        if tail_wall is not None and terminal["revival_wall_ts"] is not None:
            # §9.3's death window: [last on-battery history event, revival].
            death_window = [tail_wall, terminal["revival_wall_ts"]]
        if level is None:
            # D1e -- evidence-degraded fallback, explicit in reasons.
            if tail_level == 0 or terminal["shutdown_offset_s"] is not None:
                kind_class, band = "FAIL-exhaustion", "unknown"
                reasons.append(
                    "death classification degraded: revival battery dump "
                    "unreadable, but the H1 tail shows level 000 or a "
                    "SHUTDOWN record (FAIL-exhaustion)")
            else:
                kind_class, band = "INCOMPLETE", "unknown"
                reasons.append(
                    "death classification: the revival battery dump is "
                    "unreadable and the history tail shows neither level 000 "
                    "nor a SHUTDOWN record (INCOMPLETE)")
        elif level <= EXHAUSTION_BAND_MAX_PCT:
            # D1a -- run 2 (2 %) lands here.
            kind_class, band = "FAIL-exhaustion", "0-5"
            reasons.append(
                f"revival level {level} % within the 0-"
                f"{EXHAUSTION_BAND_MAX_PCT} % exhaustion band "
                "(FAIL-exhaustion)")
        elif level <= STABILITY_BAND_MIN_PCT:
            # D1b -- §9.3's gap band, closed conservatively (spec 9.3).
            kind_class, band = "FAIL-exhaustion", "5-20"
            reasons.append(
                f"revival level {level} % in the "
                f"{EXHAUSTION_BAND_MAX_PCT}-{STABILITY_BAND_MIN_PCT} % gap "
                "band: died before evidence contact; conservative exhaustion "
                "reading, routed to operator/Bob review (escalation)")
        else:
            band = f"{STABILITY_BAND_MIN_PCT}-100"
            if _boot_discontinuity(control):
                # D1c -- §9.3's crash-shaped case.
                kind_class = "FAIL-stability"
                reasons.append(
                    f"revival level {level} % > {STABILITY_BAND_MIN_PCT} % "
                    "with a boot discontinuity (START with no earlier "
                    "SHUTDOWN): crash-shaped revival is FAIL-stability; "
                    "collect expdb/last-kmsg evidence (operator work)")
            else:
                # D1d -- the contradiction case; escalate.
                kind_class = "FAIL-stability"
                reasons.append(
                    f"revival level {level} % > {STABILITY_BAND_MIN_PCT} % "
                    "without a discontinuity while the device died before "
                    "contact: contradicts the exhaustion narrative "
                    "(FAIL-stability; escalate)")
        death = {
            "revival_level_pct": _out_number(level),
            "revival_voltage_mv": _out_number(revival.get("voltage_mv")),
            "band": band,
            "classification": kind_class,
            # Annotative (gate §5.1): death before P1 -- before evidence
            # contact -- classifies FAIL-exhaustion regardless of the
            # distance travelled. This preserves the truth that run 2
            # outlasted 48 h while still failing the gate: it died and could
            # never be observed alive.
            "survived_required_s": span_ok,
            "duration_evidence_s": _out_number(span),
            "terminal": terminal,
        }
    else:  # late-contact
        anchor = next(
            (sample for sample in online
             if t0_epoch is not None and sample.ts_epoch >= t0_epoch + SOAK_REQUIRED_S),
            None)
        pulls: list[Sample] = []
        advancement_annulled = False
        if anchor is None:
            p2 = {"ok": None, "count": 0, "required": GRACE_SAMPLES_REQUIRED,
                  "window_start_ts": None, "status": "not-evaluated"}
            reasons.append(
                "P2: no post-soak contact row to anchor the grace pulls "
                "(not-evaluated)")
        else:
            previous = (anchor.batt_realtime_s
                        if anchor.batt_realtime_s is not None else 0.0)
            pull1, advancement_annulled = _answered_grace_row(
                online, anchor.ts_epoch + GRACE_OFFSET_S, anchor.ts_epoch,
                previous, advancement_annulled)
            if pull1 is not None:
                pull2, advancement_annulled = _answered_grace_row(
                    online, pull1.ts_epoch + GRACE_OFFSET_S, pull1.ts_epoch,
                    pull1.batt_realtime_s, advancement_annulled)
            else:
                pull2 = None
            pulls = [row for row in (pull1, pull2) if row is not None]
            ok = len(pulls) == GRACE_SAMPLES_REQUIRED
            p2 = {
                "ok": ok, "count": len(pulls),
                "required": GRACE_SAMPLES_REQUIRED,
                "window_start_ts": _format_epoch(
                    anchor.ts_epoch + GRACE_OFFSET_S),
                "status": "pass" if ok else "fail",
                "pulls": [{"ts": row.ts_iso,
                           "batt_realtime_s": _out_number(row.batt_realtime_s)}
                          for row in pulls],
            }
            if advancement_annulled:
                reasons.append(
                    "P2: a charge-full auto-reset was seen between pulls; "
                    "the realtime-advancement criterion is annulled and only "
                    "answerability is required (spec 5.6)")
            if not ok:
                reasons.append(
                    f"P2: {len(pulls)} of {GRACE_SAMPLES_REQUIRED} grace "
                    "pulls answered with non-decreasing realtime at "
                    "first-contact +30/+60 min (FAIL-stability)")
        if not span_ok:
            # Plugged before 48 h -- not a 48 h run (spec 5.6 late-contact).
            kind_class = "FAIL-exhaustion"
        elif p2.get("ok") is True:
            kind_class = "PASS"
        elif p2.get("ok") is None:
            kind_class = "INCOMPLETE"
            reasons.append("P2 could not be evaluated (missing data)")
        else:
            kind_class = "FAIL-stability"

    # P3 keeps the evaluate_v2 semantics (charging row >= 90 % after t0+48 h).
    p3, p3_reasons = _v2_p3(online, t0_epoch)
    reasons.extend(p3_reasons)

    # Precedence: INVALID_START / INVALID-START-EVIDENCE above the §9 class,
    # and PASS only when nothing invalidates the run (evaluate_v2 pattern).
    run_classes: list[str] = []
    if a_start is None:
        run_classes.append("INVALID-START-EVIDENCE")
    elif a_start is False:
        run_classes.append("INVALID_START")
    if kind_class == "PASS":
        if not run_classes:
            run_classes.append("PASS")
            reasons.append(
                "late-contact P1/P2 pass; P3 " + p3["status"]
                + " (spec 4.3, gate §9.5)")
        else:  # a PASS was earned but the run is INVALID: the process verdict stands
            kind_class = run_classes[0]
    else:
        run_classes.append(kind_class)

    soak_rows = ([sample for sample in online
                  if sample.ts_epoch >= t0_epoch + SOAK_REQUIRED_S]
                 if t0_epoch is not None else [])
    annotations = {
        "stall_plateaus": find_stall_plateaus(soak_rows),
        "cliff_events": find_cliff_events(soak_rows),
        "offline_start_ts": None,
        "death_estimate_ts": None,
        "death_window": death_window,
    }
    payload = {
        "run_id": run_id,
        "artifact": (_artifact(csv_path, samples) if csv_path is not None else
                     {"path": None, "rows": len(samples),
                      "rows_online": sum(1 for s in samples if s.online),
                      "rows_offline": sum(1 for s in samples
                                          if not s.online and not s.bad),
                      "rows_bad": sum(1 for s in samples if s.bad)}),
        "privacy_lint": lint, "start": start, "p1": p1, "p2": p2, "p3": p3,
        "annotations": annotations, "run_class": run_classes[0],
        "run_classes": run_classes, "reasons": reasons,
        "tripwires": tripwires, "metrics": metrics,
    }
    if death is not None:
        payload["death"] = death
    return payload


# ---------------------------------------------------------------------------
# Stage B3 -- EXP-S1 leg slicing and the pre-registered verdict (spec 11.3).
# ---------------------------------------------------------------------------
def parse_leg_boundaries(text: str) -> tuple[list[dict], list[str]]:
    """Parse ``leg,start_ts,end_ts`` (ISO) with optional ``*_epoch`` columns."""
    reader = csv.reader(io.StringIO(text))
    try:
        header = [name.strip().lower() for name in next(reader)]
    except StopIteration:
        return [], ["legs: empty boundary CSV"]
    missing = [name for name in ("leg", "start_ts", "end_ts")
               if name not in header]
    if missing:
        return [], [f"legs: boundary header lacks {', '.join(missing)}"]
    start_epoch_column = next(
        (name for name in ("start_epoch", "start_ts_epoch") if name in header), None)
    end_epoch_column = next(
        (name for name in ("end_epoch", "end_ts_epoch") if name in header), None)

    def cell(cells: list[str], name: Optional[str]) -> str:
        if name is None:
            return ""
        position = header.index(name)
        return cells[position].strip() if position < len(cells) else ""

    legs: list[dict] = []
    notes: list[str] = []
    for line_no, cells in enumerate(reader, start=2):
        if not any(value.strip() for value in cells):
            continue
        raw_name = cell(cells, "leg").upper()
        name = raw_name or (
            _EXP_LEG_ORDER[line_no - 2]
            if 0 <= line_no - 2 < len(_EXP_LEG_ORDER) else "")
        start_raw = cell(cells, "start_ts")
        end_raw = cell(cells, "end_ts")
        start_epoch = _parse_timestamp(start_raw)
        if start_epoch is None:
            start_epoch = _parse_timestamp(cell(cells, start_epoch_column))
        end_epoch = _parse_timestamp(end_raw)
        if end_epoch is None:
            end_epoch = _parse_timestamp(cell(cells, end_epoch_column))
        if start_epoch is None or end_epoch is None:
            notes.append(f"legs: row {line_no} has no usable start/end timestamp")
            continue
        if end_epoch <= start_epoch:
            notes.append(f"legs: row {line_no} ends before it starts")
            continue
        legs.append({
            "leg": name,
            "start_epoch": start_epoch,
            "end_epoch": end_epoch,
            "start_ts": start_raw or _format_epoch(start_epoch),
            "end_ts": end_raw or _format_epoch(end_epoch),
            "start_raw": start_raw,
        })

    names = [leg["leg"] for leg in legs]
    if len(set(names)) != len(names):
        notes.append("legs: duplicate leg name")
    elif sorted(names) != sorted(_EXP_LEG_ORDER):
        notes.append(
            "legs: need exactly the legs A1, B, A2 in order (found "
            + (", ".join(names) if names else "none") + ")")
    else:
        order = {name: position for position, name in enumerate(_EXP_LEG_ORDER)}
        legs.sort(key=lambda leg: order[leg["leg"]])
    return legs, notes


def _length_histogram(lengths: list[float]) -> dict:
    histogram = {bucket: 0 for bucket in _AWAKE_BUCKETS}
    for length in lengths:
        for bucket, limit in zip(_AWAKE_BUCKETS, _AWAKE_BUCKET_LIMITS_S):
            if length < limit:
                histogram[bucket] += 1
                break
        else:
            histogram[">30m"] += 1
    return histogram


def _leg_metrics(leg: dict, running: list[dict],
                 reset_epoch: float) -> tuple[dict, float]:
    """Clip running windows to one leg; return its record and awake fraction."""
    start_s = leg["start_epoch"] - reset_epoch
    end_s = leg["end_epoch"] - reset_epoch
    duration_s = end_s - start_s
    lengths: list[float] = []
    for window in running:
        left = max(start_s, window["start_s"])
        right = min(end_s, window["end_s"])
        if right > left:
            lengths.append(right - left)
    awake_s = sum(lengths)
    fraction = awake_s / duration_s if duration_s > 0 else 0.0
    record = {
        "start_ts": leg["start_ts"],
        "end_ts": leg["end_ts"],
        "duration_s": _out_number(duration_s),
        "awake_s": _round(awake_s, 1),
        "fraction_pct": _round(100.0 * fraction, 2),
        "windows": len(lengths),
        "mean_s": _round(awake_s / len(lengths), 1) if lengths else 0.0,
        "median_s": _round(float(median(lengths)), 1) if lengths else 0.0,
        "max_s": _round(max(lengths), 1) if lengths else 0.0,
        "histogram": _length_histogram(lengths),
    }
    return record, fraction


def _exp_verdict(fractions: dict[str, float]) -> tuple[str, str]:
    """Apply the spec 11.3 bands; A1 is the baseline, pt = fraction * 100."""
    baseline = fractions["A1"]
    leg_b = fractions["B"]
    recovery = fractions["A2"]
    limit = baseline + _EXP_TOLERANCE_FRACTION
    # Exoneration is checked first: when A1 is very small, "B >= 3 x A1" is a
    # weaker band than "B <= A1 + 5 pt" and both can hold; a B that did not
    # rise is not evidence of a transient sampler effect.
    if leg_b <= limit:
        return (EXP_EXONERATED,
                f"B {leg_b * 100:.1f} % <= A1 {baseline * 100:.1f} % + 5 pt: "
                "no sampler effect detected")
    if leg_b >= 3.0 * baseline:
        ratio = "n/a" if baseline <= 0 else f"{leg_b / baseline:.1f}x"
        if recovery <= limit:
            return (EXP_CONVICTED,
                    f"B {leg_b * 100:.1f} % >= 3x A1 {baseline * 100:.1f} % "
                    f"({ratio}) and A2 {recovery * 100:.1f} % <= A1 + 5 pt: "
                    "transient sampler effect")
        return (EXP_PERSISTENT,
                f"B {leg_b * 100:.1f} % >= 3x A1 {baseline * 100:.1f} % "
                f"({ratio}) but A2 {recovery * 100:.1f} % > A1 + 5 pt: "
                "persistent contamination")
    return (EXP_INCONCLUSIVE,
            f"B {leg_b * 100:.1f} % is between A1 + 5 pt "
            f"({limit * 100:.1f} %) and 3x A1: inconclusive")


def _write_payload(payload: dict, out: Optional[Path]) -> None:
    text = json.dumps(payload, sort_keys=True, indent=2) + "\n"
    if out is not None:
        out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def run_exp_s1(args: argparse.Namespace) -> int:
    """``--exp-s1`` mode: slice H1 into the A1/B/A2 legs and emit the verdict."""
    if args.legs is None:
        sys.stderr.write("soak_analyze: --exp-s1 requires --legs <boundary-csv>\n")
        return EXIT_IO
    if args.history is None:
        # The usage makes --history optional; without H1 there is nothing to
        # slice, so the pre-registered verdict is inconclusive, not an error.
        _write_payload({
            "mode": "exp-s1", "legs": {}, "verdict": EXP_INCONCLUSIVE,
            "rule": "no --history artifact supplied: legs cannot be sliced",
        }, args.out)
        return EXIT_OK
    try:
        legs_text = args.legs.read_text(encoding="utf-8", errors="replace")
        history_text = args.history.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        sys.stderr.write(f"soak_analyze: cannot read EXP-S1 input: {error}\n")
        return EXIT_IO

    lint = _merge_lint(privacy_lint(legs_text), privacy_lint(history_text))
    if not lint["ok"]:
        _write_payload({"mode": "exp-s1", "verdict": "REDACT_REQUIRED",
                        "privacy_lint": lint}, args.out)
        return EXIT_REDACT

    legs, notes = parse_leg_boundaries(legs_text)
    if notes:
        _write_payload({"mode": "exp-s1", "legs": {}, "verdict": EXP_INCONCLUSIVE,
                        "rule": "; ".join(notes)}, args.out)
        return EXIT_IO

    # The reset is local wall time; leg ISO timestamps carry the host offset.
    utc_offset = DEFAULT_UTC_OFFSET
    for leg in legs:
        if leg["start_raw"]:
            try:
                utc_offset = datetime.strptime(
                    leg["start_raw"], _ISO_FMT).strftime("%z")
                break
            except ValueError:
                continue
    parsed = parse_history(history_text, utc_offset)
    reset_dt = parsed["reset_dt"]
    if reset_dt is None:
        _write_payload({
            "mode": "exp-s1", "legs": {}, "verdict": EXP_INCONCLUSIVE,
            "rule": "history RESET:TIME missing or malformed: legs cannot be "
                    "mapped to history offsets (insufficient-data)",
        }, args.out)
        return EXIT_OK

    events: list[HistoryEvent] = parsed["events"]
    running, _ = _running_windows(events, parsed["span_s"], list(parsed["notes"]))
    reset_epoch = reset_dt.timestamp()
    records: dict[str, dict] = {}
    fractions: dict[str, float] = {}
    for leg in legs:
        record, fraction = _leg_metrics(leg, running, reset_epoch)
        records[leg["leg"]] = record
        fractions[leg["leg"]] = fraction

    verdict, rule = _exp_verdict(fractions)
    _write_payload({"mode": "exp-s1", "legs": records, "verdict": verdict,
                    "rule": rule}, args.out)
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Soak verdict analyzer (CSV + batterystats history); "
                    "exit 2 = REDACT_REQUIRED.")
    parser.add_argument(
        "--csv", type=Path, action="append",
        help="sampler CSV artifact; repeat to merge a charging-phase file and "
             "an end-window file (rows are merged and sorted by ts_epoch)")
    parser.add_argument("--history", type=Path,
                        help="batterystats --history artifact (H1)")
    parser.add_argument(
        "--h2", type=Path,
        help="full dumpsys batterystats header from the end-window pull (H2): "
             "cross-checks H1 awake against H2 uptime (the awake clock; deep "
             "sleep is realtime minus uptime) and supplies P1 realtime for a "
             "legacy CSV shape")
    parser.add_argument("--run-id", help="run identifier (default: input file stem)")
    parser.add_argument("--out", type=Path, help="verdict JSON path (default: stdout)")
    parser.add_argument(
        "--sidecar-dir", type=Path,
        help="per-pull sidecars: <epoch_ts>.txt files plus optional "
             "run-header.json (enables rule A-SILENCE)")
    parser.add_argument(
        "--exp-s1", action="store_true",
        help="EXP-S1 mode: slice --history into the A1/B/A2 legs given by --legs")
    parser.add_argument(
        "--legs", type=Path,
        help="EXP-S1 leg-boundary CSV: leg,start_ts,end_ts (ISO; optional "
             "start_epoch/end_epoch columns)")
    parser.add_argument(
        "--revival", type=Path,
        help="dumpsys battery capture from the first revived contact "
             "(privacy-linted like every other artifact)")
    parser.add_argument(
        "--death-procedure", action="store_true",
        help="gate §9 death case: classify from the revived H1 tail + "
             "revival level (requires --revival and --history)")
    parser.add_argument(
        "--late-contact", action="store_true",
        help="gate §9 alive case: the device never died; pulls answer only "
             "after plug-in, with the on-battery clock frozen during charge "
             "(requires --revival and --history)")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    # v1.0.7 CLI validation (spec 5.5): --death-procedure/--late-contact are
    # mutually exclusive and each requires --revival and --history;
    # --revival without a mode flag is an error (explicit beats inferred --
    # the operator is attesting to the §9 state).
    #
    # D7 (v1.0.7 validation round 2, Karen M1): EXP-S1 and the §9 revival
    # modes are both dispatch-first evaluation shapes; the originally
    # committed build let a complete revival arg set reach the EXP-S1
    # dispatch with exit 0 and a wrong-shape verdict (the revival mode was
    # silently dropped). One guard, one shape per invocation: a reused shell
    # history that mixes the flag families errors instead.
    if args.exp_s1 and (args.death_procedure or args.late_contact
                        or args.revival is not None):
        sys.stderr.write(
            "soak_analyze: --exp-s1 cannot be combined with --death-procedure,"
            " --late-contact or --revival (one evaluation mode per run)\n")
        return EXIT_IO
    if args.death_procedure and args.late_contact:
        sys.stderr.write(
            "soak_analyze: --death-procedure and --late-contact are mutually "
            "exclusive (spec 5.5)\n")
        return EXIT_IO
    revival_mode = ("death" if args.death_procedure
                    else "late-contact" if args.late_contact else None)
    if revival_mode is not None:
        if args.revival is None:
            sys.stderr.write(
                "soak_analyze: --death-procedure/--late-contact requires "
                "--revival <dumpsys battery capture>\n")
            return EXIT_IO
        if args.history is None:
            sys.stderr.write(
                "soak_analyze: --death-procedure/--late-contact requires "
                "--history (the classification reads the revived H1 tail)\n")
            return EXIT_IO
    elif args.revival is not None:
        sys.stderr.write(
            "soak_analyze: --revival requires --death-procedure or "
            "--late-contact (explicit beats inferred)\n")
        return EXIT_IO

    if args.exp_s1:
        return run_exp_s1(args)
    if args.legs is not None:
        sys.stderr.write("soak_analyze: --legs requires --exp-s1\n")
        return EXIT_IO

    if args.csv is None and args.history is None:
        sys.stderr.write("soak_analyze: one of --csv or --history is required\n")
        return EXIT_IO

    csv_paths: list[Path] = args.csv or []
    csv_texts: list[str] = []
    history_text: Optional[str] = None
    h2_text: Optional[str] = None
    revival_text: Optional[str] = None
    for path in csv_paths:
        try:
            csv_texts.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError as error:
            sys.stderr.write(f"soak_analyze: cannot read {path}: {error}\n")
            return EXIT_IO
    if args.history is not None:
        try:
            history_text = args.history.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            sys.stderr.write(f"soak_analyze: cannot read {args.history}: {error}\n")
            return EXIT_IO
    if args.revival is not None:
        try:
            revival_text = args.revival.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            sys.stderr.write(f"soak_analyze: cannot read {args.revival}: {error}\n")
            return EXIT_IO
    if args.h2 is not None:
        try:
            h2_text = args.h2.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            sys.stderr.write(f"soak_analyze: cannot read {args.h2}: {error}\n")
            return EXIT_IO

    sidecars: Optional[SidecarBundle] = None
    if args.sidecar_dir is not None:
        if not args.sidecar_dir.is_dir():
            sys.stderr.write(
                f"soak_analyze: --sidecar-dir {args.sidecar_dir} is not a "
                "directory\n")
            return EXIT_IO
        sidecars = load_sidecars(args.sidecar_dir)

    # Lint every raw artifact -- CSV, history, H2, revival and every sidecar
    # body/header -- before any evaluation; contamination short-circuits.
    lint_inputs = [privacy_lint(text) for text in csv_texts]
    if history_text is not None:
        lint_inputs.append(privacy_lint(history_text))
    if h2_text is not None:
        lint_inputs.append(privacy_lint(h2_text))
    if revival_text is not None:
        lint_inputs.append(privacy_lint(revival_text))
    if sidecars is not None:
        lint_inputs.extend(privacy_lint(text) for _, text in sidecars.texts)
    lint = _merge_lint(*lint_inputs)

    if len(csv_texts) == 1:
        samples = parse_csv(csv_texts[0])
    elif csv_texts:
        samples = merge_samples([parse_csv(text) for text in csv_texts])
    else:
        samples = []
    v2 = any(csv_is_v2(text) for text in csv_texts)
    csv_path = csv_paths[0] if csv_paths else None
    parsed_h2 = parse_h2(h2_text) if h2_text is not None else None
    h2_realtime_s = parsed_h2["h2_realtime_s"] if parsed_h2 is not None else None
    utc_offset = _csv_utc_offset(samples) if samples else DEFAULT_UTC_OFFSET
    parsed_history = (parse_history(history_text, utc_offset)
                      if history_text is not None else None)
    reset_dt = parsed_history["reset_dt"] if parsed_history is not None else None
    reset_ts = parsed_history["reset_ts"] if parsed_history is not None else None
    t0 = resolve_t0(sidecars.header if sidecars is not None else {},
                    samples, reset_dt, utc_offset)
    silence = evaluate_silence(t0, samples, sidecars, csv_path, utc_offset)

    header_run_id = sidecars.header.get("run_id") if sidecars is not None else None
    run_id = (args.run_id
              or (str(header_run_id) if header_run_id else None)
              or (csv_path.stem if csv_path is not None else args.history.stem))

    if not lint["ok"]:
        verdict = _unevaluated_verdict(
            run_id, csv_path, samples, lint, args.history, reset_ts)
    elif revival_mode is not None:
        # v1.0.7 revival mode (spec 5.6): the §9 evaluation. The history is
        # sliced at the SHUTDOWN boundary in death mode so post-revival
        # content cannot pollute the soak metrics (F5/ADR-v107-C).
        control = parsed_history["control"]
        kind = revival_mode
        slice_at: Optional[float] = None
        slice_source = "the SHUTDOWN record"
        if kind == "death":
            if control["shutdown_offsets_s"]:
                # Multi-boot histories are real: the LAST shutdown bounds the slice.
                slice_at = control["shutdown_offsets_s"][-1]
            else:
                # Spec 5.4 extension (v1.0.7 validation round 2, L1): no
                # control record, but the event stream may still carry the
                # shutdown token; without the fallback the post-revival rows
                # pollute the soak metrics. With neither shape the history
                # is left whole (the honest degenerate case).
                token_offset = _shutdown_token_offset(parsed_history["events"])
                if token_offset is not None:
                    slice_at = token_offset
                    slice_source = "the stats=0:\"shutdown\" event"
        history_object, metrics, tripwires, notes, first_level = analyze_history(
            history_text, args.history, utc_offset, slice_at_s=slice_at,
            slice_source=slice_source)
        metrics["M-SAMPLER"] = _sampler_metric([
            value for text in csv_texts
            for value in sampler_connect_values(text)
        ])
        # The D1 rules need the control-record state; compact lists are
        # exposed on the verdict (the offsets also appear in ``termination``).
        history_object["control"] = {
            "shutdown_offsets_s": [_out_number(value) for value
                                   in control["shutdown_offsets_s"]],
            "start_offsets_s": [_out_number(value) for value
                                in control["start_offsets_s"]],
            "time_mark_count": len(control["time_marks"]),
        }
        parsed_revival = parse_revival(revival_text) if revival_text is not None else {}
        verdict = evaluate_revival(
            run_id, csv_path, samples, lint, t0,
            kind=kind, revival=parsed_revival, history_object=history_object,
            metrics=metrics, tripwires=tripwires, parsed_h2=parsed_h2,
            notes=notes)
        verdict["history"] = history_object
        verdict["revival"] = {
            "mode": kind,
            "level_pct": _out_number(parsed_revival.get("level_pct")),
            "voltage_mv": _out_number(parsed_revival.get("voltage_mv")),
            "status": _out_number(parsed_revival.get("status")),
            "health": _out_number(parsed_revival.get("health")),
            "path": str(args.revival),
        }
        fired = sorted(key for key, value in tripwires.items() if value == "fired")
        if fired:
            verdict["reasons"].append("tripwire(s) fired: " + ", ".join(fired))
    elif history_text is not None:
        history_object, metrics, tripwires, notes, first_level = analyze_history(
            history_text, args.history, utc_offset)
        metrics["M-SAMPLER"] = _sampler_metric([
            value for text in csv_texts
            for value in sampler_connect_values(text)
        ])
        if csv_texts:
            if v2:
                verdict = evaluate_v2(
                    run_id, csv_path, samples, lint, t0,
                    history_span_s=history_object["span_s"],
                    history_reset_ts=history_object["reset_ts"])
            else:
                verdict = evaluate(run_id, csv_path, samples, lint,
                                   h2_realtime_s=h2_realtime_s)
            verdict["history"] = history_object
            verdict["metrics"] = metrics
            verdict["tripwires"] = tripwires
            verdict["reasons"].extend(notes)
            fired = sorted(key for key, value in tripwires.items() if value == "fired")
            if fired:
                verdict["reasons"].append("tripwire(s) fired: " + ", ".join(fired))
        else:
            verdict = evaluate_history_only(
                run_id, args.history, history_object, metrics, tripwires,
                lint, notes, first_level)
    else:  # CSV-only (legacy B1 or v2 end-window shape)
        sampler_values = [
            value for text in csv_texts
            for value in sampler_connect_values(text)
        ]
        if v2:
            verdict = evaluate_v2(run_id, csv_path, samples, lint, t0)
            verdict["metrics"]["M-SAMPLER"] = _sampler_metric(sampler_values)
        else:
            verdict = evaluate(run_id, csv_path, samples, lint,
                               h2_realtime_s=h2_realtime_s)
            verdict["metrics"]["M-SAMPLER"] = _sampler_metric(sampler_values)

    # H2 annotates: a failed cross-check adds a reason line but never moves the
    # run class. On a contaminated H2 only its path leaves the analyzer.
    if parsed_h2 is not None:
        if lint["ok"]:
            history_report = verdict.get("history")
            h1_awake_s: Optional[float] = None
            if isinstance(history_report, dict):
                awake = history_report.get("awake")
                if isinstance(awake, dict):
                    h1_awake_s = awake.get("total_s")
            report = h2_report(args.h2, parsed_h2, h1_awake_s)
            verdict["h2"] = report
            if report["crosscheck_ok"] is False:
                verdict["reasons"].append(
                    "H2 cross-check: H1 awake "
                    f"{_out_number(report['h1_awake_s'])} s vs H2 "
                    f"uptime (awake) {_out_number(report['h2_awake_s'])} s "
                    f"(delta {_out_number(report['delta_s'])} s; tolerance "
                    f"{H2_CROSSCHECK_ABS_S:.0f} s or "
                    f"{H2_CROSSCHECK_FRACTION * 100:.0f} % of H2 awake)")
        else:
            verdict["h2"] = {
                "path": str(args.h2),
                "h2_realtime_s": None,
                "h2_uptime_s": None,
                "h2_awake_s": None,
                "h2_asleep_s": None,
                "h1_awake_s": None,
                "delta_s": None,
                "crosscheck_ok": None,
            }

    # t0 and A-SILENCE are reported on every verdict shape.
    verdict["t0_ts"] = t0["iso"]
    verdict["t0_epoch"] = _out_number(t0["epoch"])
    verdict["t0_source"] = t0["source"]
    verdict["silence_check"] = (silence["check"] if lint["ok"]
                                else SILENCE_NOT_EVALUATED)
    if sidecars is not None:
        verdict["sidecars"] = {
            "dir": str(args.sidecar_dir),
            "files": len(sidecars.files),
            "header": bool(sidecars.header),
            "sidecar_pulls": len(sidecars.epochs),
            "log_files": len(sidecars.logs),
            "notes": sidecars.notes,
        }
        verdict["silence_detail"] = silence["detail"]
        verdict["silence_window"] = ([_format_epoch(t0["epoch"], utc_offset),
                                      _format_epoch(t0["epoch"] + SILENCE_WINDOW_S,
                                                    utc_offset)]
                                     if t0["epoch"] is not None else None)
    if lint["ok"] and silence["check"] == SILENCE_VIOLATED:
        _apply_observe(verdict, silence)

    _write_payload(verdict, args.out)
    return EXIT_OK if lint["ok"] else EXIT_REDACT


if __name__ == "__main__":
    raise SystemExit(main())
