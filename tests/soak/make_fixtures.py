#!/usr/bin/env python3
"""Deterministic generator for the v1.0.6 soak fixtures.

Stage C1a contributes the CSV-shape fixtures; stage C1b adds the batterystats
history (H1) text fixtures, the matching H2 header and the ``history-pass`` pull
CSV; stage C1c adds the four EXP-S1 leg-boundary/history pairs.  Every value is a literal
or is derived from the fixed ``T0`` epoch below -- there is no random source and
no wall clock -- so re-running this script reproduces byte-identical files.

Privacy: fixtures may only contain the analyzer's allow-listed fictional
identifiers (``home-net``, ``aa:bb:cc:dd:ee:ff``, ``02:00:00:00:00:00``,
``<device>``, ``<device-hostname>``).  The two deliberately contaminated
fixtures (``privacy-csv.csv`` and ``history-contaminated.txt``) plant
documentation-range values that the lint must reject.

Usage:
    python3 tests/soak/make_fixtures.py
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
SIDECARS = FIXTURES / "observe-sidecars"

# Fixed local zone (-0600) so fixtures never depend on the host's clock/zone.
ZONE = timezone(timedelta(hours=-6))
T0 = datetime(2026, 12, 2, 0, 0, 0, tzinfo=ZONE)
T0_EPOCH = int(T0.timestamp())
SOAK_S = 172800

V2_HEADER = [
    "ts_iso", "ts_epoch", "level_pct", "voltage_mv", "status", "temp_c",
    "batt_realtime_s", "batt_uptime_s", "wifi_supplicant", "wifi_rssi_dbm",
    "avg_current_raw", "inst_volt_raw", "sampler_connect_s", "sampler_note",
]
LEGACY8_HEADER = [
    "ts_iso", "ts_epoch", "uptime_s", "level_pct", "voltage_mv", "status",
    "temp_c", "wifi",
]
LEGACY9_HEADER = LEGACY8_HEADER + ["time_on_battery"]

# The only legacy-shape wifi string the task permits (allow-listed tokens).
LEGACY_WIFI = (
    "mWifiInfo SSID: home-net; BSSID: aa:bb:cc:dd:ee:ff; "
    "MAC: 02:00:00:00:00:00; Supplicant state: COMPLETED; RSSI: -51"
)


def _iso(epoch: float) -> str:
    """Epoch seconds -> the fixture's local ISO-8601 ``-0600`` spelling."""
    return datetime.fromtimestamp(epoch, tz=ZONE).strftime("%Y-%m-%dT%H:%M:%S%z")


def _v2_row(offset_s: int, level: int, voltage: int, status: int, *,
            temp: str = "31.5", realtime: int | None = None,
            note: str = "") -> list[str]:
    """One v2 sample; ``realtime`` is the on-battery clock (None while charging)."""
    epoch = T0_EPOCH + offset_s
    return [
        _iso(epoch), str(epoch), str(level), str(voltage), str(status), temp,
        "" if realtime is None else str(realtime), "", "COMPLETED", "-51",
        "", "", "", note,
    ]


def _legacy_row(offset_s: int, uptime_s: int, level: int, voltage: int,
                status: int, wifi: str = LEGACY_WIFI, *,
                columns: int = 8, time_on_battery: str = "00:00:00") -> list[str]:
    epoch = T0_EPOCH + offset_s
    row = [
        _iso(epoch), str(epoch), str(uptime_s), str(level), str(voltage),
        str(status), "31.0", wifi,
    ]
    if columns == 9:
        row.append(time_on_battery)
    return row


def _write_csv(name: str, header: list[str], rows: list[list[str]]) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    (FIXTURES / name).write_text(buffer.getvalue(), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _pass_rows() -> list[list[str]]:
    """Shared healthy v2 run: charge to 100 %, unplug at T0, zero rows until the
    end window, two advancing grace pulls, then a recharge."""
    return [
        _v2_row(-7200, 96, 4100, 2, temp="31.0"),
        _v2_row(-5400, 98, 4150, 2, temp="31.2"),
        _v2_row(-3600, 99, 4200, 2, temp="31.4"),
        # Final charging poll: reset + header, then unplug (t0 = next row).
        _v2_row(-1800, 100, 4210, 5, temp="31.5",
                note="reset-performed;header-written"),
        _v2_row(0, 100, 4205, 3, temp="31.5"),  # t0: first discharging row
        # End-window pull at t0+48 h; wall delta and realtime agree exactly.
        _v2_row(SOAK_S, 62, 3650, 3, temp="27.0", realtime=SOAK_S),
        # P2 grace pulls at first-success +30/+60 min, realtime advancing.
        _v2_row(SOAK_S + 1800, 62, 3648, 3, temp="27.0",
                realtime=SOAK_S + 1800),
        _v2_row(SOAK_S + 3600, 62, 3646, 3, temp="27.0",
                realtime=SOAK_S + 3600),
        # Post-soak recharge (P3).
        _v2_row(SOAK_S + 7200, 96, 4100, 2, temp="29.0"),
    ]


def write_pass() -> None:
    _write_csv("pass-48h.csv", V2_HEADER, _pass_rows())


def write_invalid_start() -> None:
    rows = [
        # Charging never reaches 99 %, so the charging-phase maximum is 87 %.
        _v2_row(-7200, 80, 3950, 2, temp="31.0"),
        _v2_row(-5400, 83, 3990, 2, temp="31.2"),
        _v2_row(-3600, 85, 4010, 2, temp="31.4"),
        _v2_row(-1800, 87, 4020, 2, temp="31.5",
                note="reset-performed;header-written"),
        _v2_row(0, 87, 4015, 3, temp="31.5"),  # first discharging row at 87 %
        _v2_row(SOAK_S, 55, 3600, 3, temp="27.0", realtime=SOAK_S),
        _v2_row(SOAK_S + 1800, 55, 3598, 3, temp="27.0",
                realtime=SOAK_S + 1800),
        _v2_row(SOAK_S + 3600, 55, 3596, 3, temp="27.0",
                realtime=SOAK_S + 3600),
        _v2_row(SOAK_S + 7200, 96, 4100, 2, temp="29.0"),
    ]
    _write_csv("invalid-start-87.csv", V2_HEADER, rows)


def write_missing_grace() -> None:
    rows = [row for row in _pass_rows() if row[1] not in {
        str(T0_EPOCH + SOAK_S + 1800), str(T0_EPOCH + SOAK_S + 3600),
    }]
    _write_csv("missing-grace.csv", V2_HEADER, rows)


def write_clock_diverge() -> None:
    # The analyzer classifies a *behind-wall* realtime without a spanning history
    # as the death signature, so the fixture exercises INVALID-CLOCK with the
    # clock ahead of wall by 15 min (still growing: the non-death divergence).
    offset = 900
    rows = [
        _v2_row(-7200, 96, 4100, 2, temp="31.0"),
        _v2_row(-5400, 98, 4150, 2, temp="31.2"),
        _v2_row(-3600, 99, 4200, 2, temp="31.4"),
        _v2_row(-1800, 100, 4210, 5, temp="31.5",
                note="reset-performed;header-written"),
        _v2_row(0, 100, 4205, 3, temp="31.5"),
        _v2_row(SOAK_S, 62, 3650, 3, temp="27.0",
                realtime=SOAK_S + offset),
        _v2_row(SOAK_S + 1800, 62, 3648, 3, temp="27.0",
                realtime=SOAK_S + 1800 + offset),
        _v2_row(SOAK_S + 3600, 62, 3646, 3, temp="27.0",
                realtime=SOAK_S + 3600 + offset),
        _v2_row(SOAK_S + 7200, 96, 4100, 2, temp="29.0"),
    ]
    _write_csv("clock-diverge.csv", V2_HEADER, rows)


def write_privacy() -> None:
    contaminated = (
        "mWifiInfo SSID: home-net; BSSID: aa:bb:cc:dd:ee:ff; "
        "MAC: de:ad:be:ef:12:34; Supplicant state: COMPLETED; "
        "RSSI: -51; ip: 203.0.113.9"
    )
    rows = [
        _legacy_row(0, 0, 100, 4200, 3, contaminated),
        _legacy_row(1800, 1800, 99, 4180, 3, contaminated),
        _legacy_row(3600, 3600, 98, 4160, 3, contaminated),
    ]
    _write_csv("privacy-csv.csv", LEGACY8_HEADER, rows)


def write_legacy9() -> None:
    levels = [100, 94, 89, 84, 79, 74, 69, 64, 59, 58, 57]
    volts = [4200, 4080, 4010, 3940, 3880, 3820, 3760, 3700, 3650, 3645, 3640]
    offsets = [0, 21600, 43200, 64800, 86400, 108000, 129600, 151200, SOAK_S,
               SOAK_S + 1800, SOAK_S + 3600]
    rows: list[list[str]] = []
    for level, volt, offset in zip(levels, volts, offsets):
        rows.append(_legacy_row(offset, offset, level, volt, 3,
                                columns=9, time_on_battery=f"{offset}s"))
    # Recharge at the end (P3).
    rows.append(_legacy_row(SOAK_S + 7200, SOAK_S + 7200, 96, 4100, 2,
                            columns=9, time_on_battery=f"{SOAK_S + 7200}s"))
    _write_csv("legacy9.csv", LEGACY9_HEADER, rows)


def write_observe() -> None:
    # Healthy v2 run plus exactly one row strictly inside the silent window.
    rows = _pass_rows()
    rows.append(_v2_row(86400, 78, 3820, 3, temp="28.0"))
    rows.sort(key=lambda row: int(row[1]))
    _write_csv("observe-soak-row.csv", V2_HEADER, rows)

    SIDECARS.mkdir(parents=True, exist_ok=True)
    header = {
        "t0_unplug_ts": _iso(T0_EPOCH),
        "run_id": "observe-fixture",
        "policy": 0,
        "notes": "fixture",
    }
    _write_text(SIDECARS / "run-header.json", json.dumps(header) + "\n")
    _write_text(
        SIDECARS / f"{T0_EPOCH + SOAK_S}.txt",
        "Battery History (0% used, 0KB used of 256KB, 0 strings using 0)\n"
        "Statistics since last charge:\n"
        "  System starts: 0, currently on battery: true\n"
        "  Time on battery: 2d 0h 0m 0s 0ms (100.0%) realtime\n",
    )


# ---------------------------------------------------------------------------
# Stage C1b -- batterystats history (H1) fixtures.
#
# The text grammar mirrors ``dumpsys batterystats --history``: every event line
# is ``<offset> (<n>) <level> <tokens...>`` where the offset is cumulative from
# the reset.  Each fixture is deterministic and below 400 lines.
# ---------------------------------------------------------------------------
HISTORY_HEADER = (
    "Battery History (1% used, 3KB used of 256KB, 20 strings using 900):"
)
PASS_RESET = "2026-12-15-17-15-40"
# Window lengths repeat in groups of four and sum to 10368 s (exactly 6.0 % of
# the 172800 s span) across the 72 pass windows.
PASS_WINDOW_LENGTHS = (130, 140, 150, 156)
PASS_WINDOW_SPACING_S = 2400
PASS_WINDOW_COUNT = 72
STATUS_CHARGING_FIXTURE = 2


def _offset_token(seconds: int) -> str:
    """Seconds from reset -> the history line's ``+1d03h23m55s178ms`` spelling."""
    if seconds == 0:
        return "0"
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    if days:
        return f"+{days}d{hours:02d}h{minutes:02d}m{secs:02d}s000ms"
    if hours:
        return f"+{hours}h{minutes:02d}m{secs:02d}s000ms"
    if minutes:
        return f"+{minutes}m{secs:02d}s000ms"
    return f"+{secs}s000ms"


def _history_line(offset_s: int, level: int, tokens: list[str],
                  *, count: int = 2) -> str:
    body = " ".join(tokens)
    return (f"{_offset_token(offset_s):>10} ({count}) {level:03d}"
            + (f" {body}" if body else ""))


def _history_text(events: list[tuple[int, int, list[str]]]) -> str:
    """Header, reset line and the supplied (offset, level, tokens) events."""
    lines = [HISTORY_HEADER,
             f"{'0':>10} (10) RESET:TIME: {PASS_RESET}"]
    for offset_s, level, tokens in events:
        lines.append(_history_line(offset_s, level, tokens))
    return "\n".join(lines) + "\n"


def _pass_events(include_volt: bool = True, *,
                 synthetic_app_tag: bool = False,
                 sparse_volt: bool = False
                 ) -> list[tuple[int, int, list[str]]]:
    """Healthy 48 h run: 72 short wake windows (6.0 % awake), 1 pt/1.5 h level
    decay and a 1 mV voltage step on two of every three windows.

    The voltage step is put on the window's ``-running`` line so it lands at the
    start of the following sleep gap.  A 1 mV step over a ~37 min sleep interval
    implies ~1.6 mV/h, i.e. ~4.8 mA (``implied_mA = slope * 2400 / 800``), which
    keeps M-SLEEPCUR well below the 15 mA T-HW threshold -- the fixture must be
    a clean PASS on the numeric branch, not a fired tripwire.

    ``synthetic_app_tag`` plants one third-party wake-lock tag so the privacy
    sanitizer can be tested; ``sparse_volt`` writes a single ``volt=`` token in
    the whole trace, which must degrade M-SLEEPCUR/T-HW to ``insufficient-data``.
    """
    if sparse_volt:
        include_volt = False
    events: list[tuple[int, int, list[str]]] = []
    emitted_volt = 4180
    for index in range(PASS_WINDOW_COUNT):
        start_s = index * PASS_WINDOW_SPACING_S
        length_s = PASS_WINDOW_LENGTHS[index % len(PASS_WINDOW_LENGTHS)]
        end_s = start_s + length_s
        level = 100 - min(32, start_s // 5400)  # 1 pt per 1.5 h, 100 -> 68
        if index == 0:
            start_tokens = [
                "status=not-charging", "health=good", "plug=none", "temp=240",
                "charge=0", "+running", "+wake_lock",
            ]
            if include_volt:
                start_tokens.insert(4, f"volt={emitted_volt}")
        else:
            start_tokens = ["+running"]
            if index % 6 == 1:
                # Fictional but allow-listed shape; held for one short window.
                start_tokens.append('+wake_lock=1000:"WifiSuspend"')
            if synthetic_app_tag and index == 7:
                # Third-party package + uid shape the sanitizer must alias.
                start_tokens.append(
                    '+wake_lock=u0a58:"*job*/com.example.podcast/'
                    'androidx.work.Job"')
        events.append((start_s, level, start_tokens))

        end_tokens = ["-running"]
        if index == 0 or index % 6 == 1:
            end_tokens.append("-wake_lock")
        if include_volt and index % 3 != 2:
            emitted_volt -= 1
            end_tokens.append(f"volt={emitted_volt}")
        events.append((end_s, level, end_tokens))

    if sparse_volt:
        # Exactly one volt token in the whole trace: no interval can be bounded
        # by two fresh readings, so the sleep current is insufficient-data.
        events[0][2].append(f"volt={emitted_volt}")

    events.append((SOAK_S, 100 - min(32, SOAK_S // 5400),
                   ['stats=0:"battery-level"']))
    return events


def write_history_pass() -> None:
    _write_text(
        FIXTURES / "history-pass.txt",
        _history_text(_pass_events(synthetic_app_tag=True)),
    )
    # v1.0.7 (ADR-v107-B): the H2 line uses this ROM's comma separator and the
    # corrected awake convention -- uptime (2h 52m 48s = 10368 s = 6.0 %) IS
    # the awake clock, matching the H1 awake sum exactly. The pre-v1.0.7 line
    # encoded the inverted convention ("1d 21h 7m 12s (94.0%) uptime") so the
    # buggy `realtime - uptime` cross-check happened to pass.
    _write_text(
        FIXTURES / "history-pass-h2.txt",
        "Statistics since last charge:\n"
        "  System starts: 0, currently on battery: true\n"
        "  Time on battery: 2d 0h 0m 0s 0ms (100.0%) realtime, "
        "2h 52m 48s 0ms (6.0%) uptime\n"
        "  Time on battery screen off: 2d 0h 0m 0s 0ms (100.0%) realtime, "
        "2h 52m 48s 600ms (6.0%) uptime\n",
    )


def write_history_sparse_volt() -> None:
    _write_text(FIXTURES / "history-sparse-volt.txt",
                _history_text(_pass_events(sparse_volt=True)))


def write_history_pass_pulls() -> None:
    """v2 pull record paired with ``history-pass.txt`` (t0 = T0)."""
    rows = [
        # One charging row at 100 % that records the reset/header write.
        _v2_row(-1800, 100, 4210, STATUS_CHARGING_FIXTURE, temp="31.5",
                note="reset-performed;header-written"),
        _v2_row(0, 100, 4205, 3, temp="31.5"),  # t0: first discharging row
        # End window: wall delta and realtime agree exactly.
        _v2_row(SOAK_S, 68, 3700, 3, temp="27.0", realtime=SOAK_S),
        _v2_row(SOAK_S + 1800, 68, 3698, 3, temp="27.0",
                realtime=SOAK_S + 1800),
        _v2_row(SOAK_S + 3600, 68, 3696, 3, temp="27.0",
                realtime=SOAK_S + 3600),
        # Post-soak recharge (P3).
        _v2_row(SOAK_S + 7200, 96, 4100, 2, temp="29.0"),
    ]
    _write_csv("history-pass-pulls.csv", V2_HEADER, rows)


def _storm_events() -> list[tuple[int, int, list[str]]]:
    """48 h storm: 192 awake windows (20 % awake) with event-family locks held
    180 s each; the first two hours drain >3 pt/h against 180 mV/h so M-DRAIN
    warns.  WLAN/MT662x tags appear once every 12 h, under their T-W1 limit.
    """
    events: list[tuple[int, int, list[str]]] = []
    emitted_volt = 4200
    for index in range(192):
        start_s = index * 900
        length_s = 180
        end_s = start_s + length_s
        if start_s < 7200:
            level = 100 - start_s // 600
            volt_end = 4200 - (end_s * 5) // 100
        else:
            level = 88 - (start_s - 7200) // 5400
            volt_end = 3840 - ((end_s - 7200) // 2400) * 10

        if index == 0:
            start_tokens = [
                "status=not-charging", "health=good", "plug=none", "temp=240",
                f"volt={emitted_volt}", "+running",
                '+wake_lock=1000:"event0-1234"',
            ]
        else:
            if index % 48 == 0:
                tag = '1000:"WLAN AHB ISR"'
            elif index % 48 == 1:
                tag = '1000:"MT662x"'
            else:
                tag = '1000:"event0-1234"'
            start_tokens = ["+running", f"+wake_lock={tag}"]
        events.append((start_s, level, start_tokens))

        end_tokens = ["-running", "-wake_lock"]
        if volt_end != emitted_volt:
            emitted_volt = volt_end
            end_tokens.append(f"volt={emitted_volt}")
        events.append((end_s, level, end_tokens))

    events.append((SOAK_S, 58, ['stats=0:"battery-level"']))
    return events


def write_history_storm() -> None:
    _write_text(FIXTURES / "history-storm.txt", _history_text(_storm_events()))


def _wlan_storm_events() -> list[tuple[int, int, list[str]]]:
    """48 h trace whose first 8 h hold a WLAN AHB ISR lock 300 s every hour.

    T-W1 fires when a WLAN AHB ISR tag exceeds 4 min per wall-hour, sustained as
    >= 6 flagged hours inside any <= 8 h window (TK1_SUSTAINED_HOURS).  Eight
    consecutive flagged hours satisfy it inside one 8 h span; the final event at
    the 48 h mark keeps the history span P1-valid (a TRIPWIRE run, not a short
    exhaustion trace).
    """
    events: list[tuple[int, int, list[str]]] = []
    for hour in range(8):
        start_s = hour * 3600 + 100
        end_s = start_s + 300  # 5 min > the 4 min/hour WLAN limit
        level = 100 - hour
        events.append((start_s, level, [
            "+running", '+wake_lock=1000:"WLAN AHB ISR"',
        ]))
        events.append((end_s, level, ["-running", "-wake_lock"]))
    events.append((SOAK_S, 60, ['stats=0:"battery-level"']))
    return events


def write_history_wlan_storm() -> None:
    _write_text(FIXTURES / "history-wlan-storm.txt",
                _history_text(_wlan_storm_events()))


def _gauge_events() -> list[tuple[int, int, list[str]]]:
    """One >=4.5 h flat level with 36 mV of decay, then three separate 15 pt
    cliffs (each against <= 2 mV of voltage movement) and a slow tail.
    """
    events: list[tuple[int, int, list[str]]] = []
    for step in range(10):  # 0 .. 16200 s, level flat at 100
        events.append((step * 1800, 100, [f"volt={4200 - 4 * step}"]))
    for offset_s, level, volt in (
        (18000, 95, 4162), (18600, 90, 4161), (19200, 85, 4160),
    ):
        events.append((offset_s, level, [f"volt={volt}"]))
    for index, offset_s in enumerate(range(21000, 28800, 1800)):
        events.append((offset_s, 85, [f"volt={4159 - index}"]))
    for offset_s, level, volt in (
        (28800, 80, 4154), (29400, 75, 4153), (30000, 70, 4152),
    ):
        events.append((offset_s, level, [f"volt={volt}"]))
    for index, offset_s in enumerate(range(31200, 43200, 1800)):
        events.append((offset_s, 70, [f"volt={4151 - index}"]))
    for offset_s, level, volt in (
        (43200, 65, 4144), (43800, 60, 4143), (44400, 55, 4142),
    ):
        events.append((offset_s, level, [f"volt={volt}"]))
    for step in range(1, 21):  # 55 -> 35, one point every 1.5 h
        events.append((44400 + step * 5400, 55 - step,
                       [f"volt={4142 - step * 7}"]))
    events.append((SOAK_S, 35, ["volt=4000"]))
    return events


def write_gauge() -> None:
    _write_text(FIXTURES / "gauge-stall-cliff.txt",
                _history_text(_gauge_events()))


def write_history_no_volt() -> None:
    _write_text(FIXTURES / "history-no-volt.txt",
                _history_text(_pass_events(include_volt=False)))


def write_history_contaminated() -> None:
    lines = [
        HISTORY_HEADER,
        f"{'0':>10} (10) RESET:TIME: {PASS_RESET}",
        _history_line(0, 100, [
            "status=not-charging", "wifi=SSID: cafe-guest; "
            "BSSID: de:ad:be:ef:12:34", "+running",
        ]),
        _history_line(12625, 99, ["-running"]),
    ]
    _write_text(FIXTURES / "history-contaminated.txt", "\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Stage C1c -- EXP-S1 leg-boundary/history pairs.
#
# Each boundary CSV spans three 2 h legs (A1, B, A2) starting at the history
# reset.  ``_leg_metrics`` in the analyzer clips the paired history's
# ``+running``/``-running`` windows to those legs, so the awake fraction of a
# leg is the sum of the window lengths that fall inside it divided by 7200 s.
# The window sets below choose those lengths so each pair lands in exactly one
# pre-registered verdict band (spec 11.3).
# ---------------------------------------------------------------------------
EXP_LEG_ORDER = ("A1", "B", "A2")
EXP_LEG_S = 7200
EXP_RESET_DT = datetime(2026, 12, 15, 17, 15, 40, tzinfo=ZONE)
EXP_LEG_BASE_S = {"A1": 0, "B": EXP_LEG_S, "A2": 2 * EXP_LEG_S}


def _exp_windows(leg: str, count: int, length_s: int, pad_s: int,
                 spacing_s: int) -> list[tuple[int, int]]:
    """``count`` non-overlapping (start, length) windows inside one leg."""
    base = EXP_LEG_BASE_S[leg]
    return [(base + pad_s + index * spacing_s, length_s)
            for index in range(count)]


def _exp_window_sets() -> dict[str, dict[str, list[tuple[int, int]]]]:
    """Per-case awake windows: A1/B/A2 fractions drive the four verdicts."""
    def four_short(leg: str) -> list[tuple[int, int]]:
        return _exp_windows(leg, 4, 90, 600, 1800)      # 360 s = 5.0 %

    def eight_short(leg: str) -> list[tuple[int, int]]:
        return _exp_windows(leg, 8, 90, 400, 800)       # 720 s = 10.0 %

    def twelve_short(leg: str) -> list[tuple[int, int]]:
        return _exp_windows(leg, 12, 63, 500, 550)      # 756 s = 10.5 %

    def twenty_mid(leg: str) -> list[tuple[int, int]]:
        return _exp_windows(leg, 20, 180, 180, 350)     # 3600 s = 50.0 %

    return {
        # A1 5 %, B 50 %, A2 5 % -> transient sampler effect.
        "transient": {"A1": four_short("A1"), "B": twenty_mid("B"),
                      "A2": four_short("A2")},
        # 10 % throughout -> no sampler effect.
        "exonerated": {"A1": eight_short("A1"), "B": eight_short("B"),
                       "A2": eight_short("A2")},
        # A1 5 %, B 50 %, A2 50 % -> contamination persists after the probe.
        "persistent": {"A1": four_short("A1"), "B": twenty_mid("B"),
                       "A2": twenty_mid("A2")},
        # A1 5 %, B 10.5 %, A2 10.5 %: B is above A1 + 5 pt but below 3x A1.
        "inconclusive": {"A1": four_short("A1"), "B": twelve_short("B"),
                         "A2": twelve_short("A2")},
    }


def _exp_events(windows_by_leg: dict[str, list[tuple[int, int]]]
                ) -> list[tuple[int, int, list[str]]]:
    """Running windows for the three legs, as history events."""
    events: list[tuple[int, int, list[str]]] = []
    first = True
    for leg in EXP_LEG_ORDER:
        for start_s, length_s in windows_by_leg[leg]:
            level = max(40, 100 - start_s // 1800)
            if first:
                start_tokens = [
                    "status=not-charging", "health=good", "plug=none",
                    "temp=240", "volt=4200", "+running",
                ]
                first = False
            else:
                start_tokens = ["+running"]
            events.append((start_s, level, start_tokens))
            events.append((start_s + length_s, level, ["-running"]))
    events.append((3 * EXP_LEG_S, 40, ['stats=0:"battery-level"']))
    return events


def _exp_leg_rows() -> list[list[str]]:
    """``leg,start_ts,end_ts`` rows anchored at the history reset."""
    rows: list[list[str]] = []
    cursor = EXP_RESET_DT
    for leg in EXP_LEG_ORDER:
        end = cursor + timedelta(seconds=EXP_LEG_S)
        rows.append([leg, _iso(cursor.timestamp()), _iso(end.timestamp())])
        cursor = end
    return rows


EXP_CASES = {
    "transient": ("exp-s1-transient.csv", "history-exp-flip.txt"),
    "exonerated": ("exp-s1-exonerated.csv", "history-exp-exon.txt"),
    "persistent": ("exp-s1-persistent.csv", "history-exp-persist.txt"),
    "inconclusive": ("exp-s1-inconclusive.csv", "history-exp-incon.txt"),
}


def write_exp_s1() -> None:
    leg_rows = _exp_leg_rows()
    for case, windows in _exp_window_sets().items():
        csv_name, history_name = EXP_CASES[case]
        _write_csv(csv_name, ["leg", "start_ts", "end_ts"], leg_rows)
        # _history_text writes the same reset (PASS_RESET) EXP_RESET_DT names.
        _write_text(FIXTURES / history_name,
                    _history_text(_exp_events(windows)))


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    write_pass()
    write_invalid_start()
    write_missing_grace()
    write_clock_diverge()
    write_privacy()
    write_legacy9()
    write_observe()
    write_history_pass()
    write_history_pass_pulls()
    write_history_storm()
    write_history_wlan_storm()
    write_gauge()
    write_history_no_volt()
    write_history_sparse_volt()
    write_history_contaminated()
    write_exp_s1()
    write_death_revival_pack()
    write_late_contact_pack()
    write_readme()


# ---------------------------------------------------------------------------
# Stage v1.0.7 -- death/revival and late-contact fixture packs (spec 5.4-5.6,
# 9.1 file 6). They mirror the real run-2 shapes: the death pack ends in a
# level-000 collapse with (8) SHUTDOWN / (8) START / (10) TIME control records
# and a post-revival charging tail the soak metrics must slice off; the
# late-contact pack keeps the device alive with the on-battery clock frozen
# from plug-in onward. Every value is a literal; no identifiers beyond the
# documented alias forms.
# ---------------------------------------------------------------------------
DEATH_RESET_DT = datetime(2026, 12, 15, 17, 15, 40, tzinfo=ZONE)
DEATH_RESET_EPOCH = int(DEATH_RESET_DT.timestamp())
DEATH_PLUG_OFFSET_S = 10  # unplug 10 s after the reset, like run 2
# Wall instant of the revival boot (the (10) TIME record literal). The
# batterystats offsets between SHUTDOWN and the post-revival rows advance by
# fractions of a second only -- clocks are frozen while the device is off --
# so the wall time comes from the record, by construction.
DEATH_REVIVAL_WALL = "2026-12-17-19-20-00"
# Frozen on-battery totals the revived rows carry (batterystats realtime/
# uptime stop at the death boundary until a charge reset).
DEATH_REALTIME_S = 180000.9
DEATH_UPTIME_S = 10368.6

DEATH_TAIL_LINES = [
    "+2d02h00m00s300ms (3) 000 +running",
    '+2d02h00m00s339ms (2) 000 stats=0:"battery-level"',
    '+2d02h00m00s936ms (2) 000 stats=0:"shutdown"',
]
DEATH_CONTROL_LINES = [
    "+2d02h00m00s944ms (8) SHUTDOWN",
    "+2d02h00m00s975ms (8) START",
    f"+2d02h00m00s975ms (10) TIME: {DEATH_REVIVAL_WALL}",
]
DEATH_POST_REVIVAL_LINES = [
    "+2d02h00m06s925ms (3) 001 status=charging health=good plug=ac temp=240"
    " volt=3535 charge=0 +running +plugged +charging",
    "+2d02h00m19s681ms (2) 001 +audio",
    '+2d02h00m20s708ms (3) 001 +wake_lock=-1:"screen" +screen brightness=bright',
    "+2d02h00m22s693ms (2) 001 -audio",
    '+2d02h00m25s307ms (2) 001 +wifi_running +wifi wifi_suppl=disconn'
    ' stats=0:"wifi-running"',
    '+2d02h00m48s488ms (3) 002 stats=0:"battery-level"',
    "+2d02h00m53s421ms (1) 002 wifi_suppl=associated",
    "+2d02h00m55s281ms (2) 002 wifi_suppl=completed",
    '+2d02h01m31s671ms (2) 002 stats=0:"dump"',
]

LATE_CONTACT_TAIL_LINES = [
    # Two short wake windows after the 48 h mark, then the last event before
    # the plug-in freeze at 176400 s (t0+49 h): H1 awake stays 10618 s.
    "+2d00h15m00s000ms (2) 067 +running",
    "+2d00h17m10s000ms (2) 067 -running",
    "+2d00h40m00s000ms (2) 066 volt=3620 +running",
    "+2d00h42m00s000ms (2) 066 -running",
    '+2d01h00m00s000ms (2) 066 stats=0:"write"',
]


def _battery_dump(level: int, voltage: int, *, status: int = 2) -> str:
    """A synthetic `dumpsys battery` capture (the revival-evidence shape)."""
    return (
        "Current Battery Service state:\n"
        "  AC powered: true\n"
        "  USB powered: false\n"
        "  Wireless powered: false\n"
        "  Max charging current: 0\n"
        "  Max charging voltage: 0\n"
        "  Charge counter: 0\n"
        f"  status: {status}\n"
        "  health: 2\n"
        "  present: true\n"
        f"  level: {level}\n"
        "  scale: 100\n"
        f"  voltage: {voltage}\n"
        "  temperature: 240\n"
        "  technology: Li-ion\n"
    )


def _pack_v2_row(base_epoch: int, offset_s: int, level: int, voltage: int,
                 status: int, *, realtime: float, uptime: float,
                 note: str = "") -> list[str]:
    """One v2 CSV row for a fixture pack (same 14-column contract)."""
    epoch = base_epoch + offset_s
    return [
        _iso(epoch), str(epoch), str(level), str(voltage), str(status),
        "24.0", f"{realtime:.1f}", f"{uptime:.1f}", "COMPLETED", "-51",
        "751", "4225", "0.25", note,
    ]


def _pack_charging_rows() -> list[list[str]]:
    """Pre-run charging phase shared by both packs (A-START evidence)."""
    base = DEATH_RESET_EPOCH + DEATH_PLUG_OFFSET_S
    return [
        _pack_v2_row(base, -7200, 96, 4100, 5, realtime=55580.0,
                     uptime=4033.0, note="charging-phase;policy=0"),
        _pack_v2_row(base, -5400, 98, 4150, 5, realtime=55580.0,
                     uptime=4033.0, note="pre-reset-check;policy=0"),
        _pack_v2_row(base, -3600, 99, 4200, 5, realtime=55580.0,
                     uptime=4033.0, note="header-written;policy=0"),
        _pack_v2_row(base, -1800, 100, 4210, 5, realtime=0.0, uptime=0.0,
                     note="reset-performed;policy=0"),
    ]


def _pack_sidecars(name: str, run_id: str, extra: str = "") -> None:
    directory = FIXTURES / f"{name}-sidecars"
    directory.mkdir(parents=True, exist_ok=True)
    header = {
        "t0_unplug_ts": _iso(DEATH_RESET_EPOCH + DEATH_PLUG_OFFSET_S),
        "run_id": run_id,
        "policy": 0,
        "notes": "soak gate synthetic fixture pack; no identifiers" + extra,
    }
    _write_text(directory / "run-header.json", json.dumps(header) + "\n")


def write_death_revival_pack() -> None:
    """death-revival-*: soak 48 h + collapse to 000 + SHUTDOWN/START/TIME +
    a post-revival charging tail (spec 5.4-5.6)."""
    lines = [HISTORY_HEADER, f"{'0':>10} (10) RESET:TIME: {PASS_RESET}"]
    for offset_s, level, tokens in _pass_events():
        lines.append(_history_line(offset_s, level, tokens))
    lines.extend(DEATH_TAIL_LINES)
    lines.extend(DEATH_CONTROL_LINES)
    lines.extend(DEATH_POST_REVIVAL_LINES)
    _write_text(FIXTURES / "death-revival-history.txt", "\n".join(lines) + "\n")
    # H2: the revived header. uptime (2h 52m 48.6 s = 10368.6 s) equals the
    # sliced H1 awake sum exactly; the 944/24 ms realtime pair proves a
    # screen-off line is never consumed. Comma clauses, like run 2.
    _write_text(
        FIXTURES / "death-revival-h2.txt",
        "Statistics since last charge:\n"
        "  System starts: 1, currently on battery: true\n"
        "  Time on battery: 2d 2h 0m 0s 944ms (100.0%) realtime, "
        "2h 52m 48s 600ms (5.8%) uptime\n"
        "  Time on battery screen off: 2d 2h 0m 0s 24ms (100.0%) realtime, "
        "2h 52m 48s 600ms (5.8%) uptime\n",
    )
    _write_text(FIXTURES / "death-revival-battery.txt",
                _battery_dump(2, 3556))
    _write_csv("death-revival-charging.csv", V2_HEADER, _pack_charging_rows())
    # Final post-recharge file (with the >= 90 % P3 row) and the pending shape
    # (sampling still below the threshold). Rows are wall-timestamped from the
    # revival wall (reset + 2d 2h 4m 20 s); the on-battery total stays frozen.
    revival_epoch = DEATH_RESET_EPOCH + 180260
    post_rows = [
        _pack_v2_row(revival_epoch, 600, 3, 3603, 2, realtime=DEATH_REALTIME_S,
                     uptime=DEATH_UPTIME_S, note="p3-recharge"),
        _pack_v2_row(revival_epoch, 780, 5, 3656, 2, realtime=DEATH_REALTIME_S,
                     uptime=DEATH_UPTIME_S, note="p3-recharge"),
    ]
    _write_csv("death-revival-post-recharge-pending.csv", V2_HEADER, post_rows)
    post_rows.append(
        _pack_v2_row(revival_epoch, 7200, 96, 4100, 2, realtime=DEATH_REALTIME_S,
                     uptime=DEATH_UPTIME_S, note="p3-recharge"))
    _write_csv("death-revival-post-recharge.csv", V2_HEADER, post_rows)
    _pack_sidecars("death-revival", "death-revival-fixture")


def write_late_contact_pack() -> None:
    """late-contact-*: the device was alive at the operator's return; the
    on-battery clock froze at plug-in and the +30/+60 min pulls still answer."""
    lines = [HISTORY_HEADER, f"{'0':>10} (10) RESET:TIME: {PASS_RESET}"]
    for offset_s, level, tokens in _pass_events():
        lines.append(_history_line(offset_s, level, tokens))
    lines.extend(LATE_CONTACT_TAIL_LINES)
    _write_text(FIXTURES / "late-contact-history.txt", "\n".join(lines) + "\n")
    # H2: the plugged-in pull freezes realtime at 176400 s (t0+49 h); uptime
    # 10618 s = the H1 awake sum exactly (10368 + 130 + 120).
    _write_text(
        FIXTURES / "late-contact-h2.txt",
        "Statistics since last charge:\n"
        "  System starts: 0, currently on battery: false\n"
        "  Time on battery: 2d 1h 0m 0s 0ms (100.0%) realtime, "
        "2h 56m 58s 0ms (6.0%) uptime\n",
    )
    _write_text(FIXTURES / "late-contact-battery.txt", _battery_dump(15, 3720))
    _write_csv("late-contact-charging.csv", V2_HEADER, _pack_charging_rows())
    base = DEATH_RESET_EPOCH + DEATH_PLUG_OFFSET_S
    # Post-soak contact: plug-in row, two grace pulls (realtime frozen --
    # non-decreasing within the 60 s slack), then the P3 recharge row.
    rows = [
        _pack_v2_row(base, 176400, 15, 3720, 2, realtime=176400.0,
                     uptime=10618.0, note="plug-in;frozen-realtime"),
        _pack_v2_row(base, 178200, 15, 3718, 2, realtime=176400.0,
                     uptime=10618.0, note="grace-1;frozen"),
        _pack_v2_row(base, 180000, 14, 3716, 2, realtime=176400.0,
                     uptime=10618.0, note="grace-2;frozen"),
        _pack_v2_row(base, 183600, 96, 4100, 2, realtime=176400.0,
                     uptime=10618.0, note="p3-recharge"),
    ]
    _write_csv("late-contact-post-recharge.csv", V2_HEADER, rows)
    _pack_sidecars("late-contact", "late-contact-fixture")



README_TEXT = """# Soak analyzer fixtures -- CSV shapes, history text and EXP-S1 (v1.0.6 stages C1a/C1b/C1c)

Generated by `python3 tests/soak/make_fixtures.py`; do not edit by hand.
Every fixture is deterministic: the fixed base `t0` is
`2026-12-02T00:00:00-0600`, there is no randomness and no wall clock. Stage C1a
provides the CSV shapes; stage C1b adds the batterystats history fixtures, the
H2 header and the `history-pass` pull CSV; stage C1c adds the four EXP-S1
leg-boundary/history pairs. The privacy allow-list is `home-net`,
`aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`, `<device>`, `<device-hostname>`; only
`privacy-csv.csv` and `history-contaminated.txt` are deliberately contaminated.
Package-shaped tokens are linted as `app_id` (N1): the documented framework
prefixes `android.`, `com.android.`, `androidx.`, `java.`, `javax.`, `dalvik.`,
`kotlin.`, `kotlinx.` and the synthetic `com.example.` prefix are allowed, every
other package name is a finding.

The verdicts below are the analyzer's actual output of:

```
python3 tests/soak/soak_analyze.py --csv tests/soak/fixtures/<file> \\
    --run-id <stem> --out /tmp/<stem>.json
# add --sidecar-dir tests/soak/fixtures/observe-sidecars for observe-soak-row

python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/<file> \\
    --run-id <stem> --out /tmp/<stem>.json
# history-pass also takes --h2 tests/soak/fixtures/history-pass-h2.txt
```

CSV-only runs report every tripwire as `insufficient-data` (no history
channel); history-only runs report P2/P3 as `not-evaluated` (no pull records).
The two privacy fixtures exit 2.

| fixture | purpose | run_class / run_classes | P1 | P2 | P3 | tripwires | N2 test |
|---|---|---|---|---|---|---|---|
| `pass-48h.csv` | Healthy v2 run: charge to 100 % (status 5, `sampler_note=reset-performed;header-written` on the last charging row), unplug at t0, zero soak rows, end pull at t0+172800 s with wall/realtime match, +30/+60 min grace pulls, recharge 96 %. | `PASS` / `[PASS]` | pass, span 172800 s, wall 172800 s, clock pass | pass, 2 pulls (174600/176400 s realtime) | pass, 96 % | all `insufficient-data` | N2 (2) synthetic full PASS |
| `invalid-start-87.csv` | Charging phase tops out at 87 % and the first discharging row is 87 % (A-START needs charging max >= 99 %). Rest of the run is healthy. | `INVALID_START` / `[INVALID_START]` | pass (172800 s) | pass (2 pulls) | pass (96 %) | all `insufficient-data` | N2 (3) invalid-start |
| `missing-grace.csv` | `pass-48h` shape with the two +30/+60 min grace pulls removed. | `FAIL-stability` / `[FAIL-stability]` | pass (172800 s) | fail, 0 of 2 pulls | pass (96 %) | all `insufficient-data` | N2 (3) missing grace |
| `clock-diverge.csv` | `pass-48h` shape whose pull row reads realtime 900 s **ahead** of wall (still growing, so not the death shape) => S-START-2 divergence. A behind-wall realtime without a spanning history is the analyzer's death signature, so the fixture uses the ahead-of-wall non-death divergence to reach INVALID-CLOCK. | `INVALID-CLOCK` / `[INVALID-CLOCK]` | invalid, `clock_check=invalid`, divergence -900 s (span 173700 s, wall 172800 s) | not-evaluated | pass (96 %) | all `insufficient-data` | N2 (3) clock divergence |
| `privacy-csv.csv` | Small legacy 8-column CSV with a planted MAC `de:ad:be:ef:12:34` and IPv4 `203.0.113.9` in the wifi field. | `REDACT_REQUIRED` / `[REDACT_REQUIRED]` (exit 2) | not evaluated | not evaluated | not evaluated | all `insufficient-data`; no rules run | N2 (6) privacy lint |
| `legacy9.csv` | 9-column shape (`...,wifi,time_on_battery`), 100 % discharging start, sparse 6-hourly rows to 48 h, two grace samples at >= 172800 s, recharge 96 % at the end. Exercises the legacy anchor-to-last span P1 rule (no `batt_realtime_s`). | `PASS` / `[PASS]` | pass, span 180000 s | pass, 4 online samples at/after 48 h | pass, 96 % | all `insufficient-data` | N2 (7) 9-column ingestion |
| `observe-soak-row.csv` | Healthy v2 run plus exactly one CSV row at t0+86400 s, strictly inside the silent window. Paired with `observe-sidecars/run-header.json` (t0 from the header) and one end-window `<epoch>.txt` sidecar. | `OBSERVE` / `[OBSERVE]`; P1-P3 annulled; silence `violated` by 1 `csv_row` at `2026-12-03T00:00:00-0600` | annulled | annulled | annulled | all `insufficient-data` | N2 (9) OBSERVE / A-SILENCE |
| `history-pass.txt` + `history-pass-h2.txt` | 48 h healthy history: 72 short wake windows, exactly 6.0 % awake, 1 pt/1.5 h level decay (100 -> 68), 1 mV voltage steps, and one synthetic third-party app/uid wake-lock tag for the sanitizer pin. H2 reads realtime `2d 0h 0m 0s 0ms` and uptime `2h 52m 48s 0ms` (6.0 %) with the ROM's comma separator (amended 2026-12-20, v1.0.7); uptime (2h 52m 48s = 10368 s) IS the awake clock and equals the H1 awake sum (cross-check pass). A `screen off` line with differently-shaped totals sits under the first line and must never be consumed. | `PASS` / `[PASS]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-AWAKE 6.0 % (no warn); M-SLEEP 94.0 %; M-SLEEPCUR 4.79 mA (numeric); T-K1 `insufficient-data` (no event-family tag), T-K1b `insufficient-data`, T-W1 `insufficient-data`, T-HW **clear**, T-G1 clear | C1b history pass / FX2 sanitizer / FX3 numeric-clear |
| `history-pass-pulls.csv` | v2 pull record paired with `history-pass.txt`: one 100 % charging row with `sampler_note=reset-performed;header-written`, t0 discharging row, end pull at t0+172800 s (`batt_realtime_s=172800`, wall match), two grace pulls, recharge 96 %. | `PASS` / `[PASS]` | pass, span 172800 s, wall 172800 s, clock pass | pass, 2 pulls (174600/176400 s realtime) | pass, 96 % | all `insufficient-data` (no history channel) | C1b pull record |
| `history-storm.txt` | 48 h dense awake: 192 windows, 20.0 % awake; `event0-1234` locks held 180 s per window for essentially the whole run, far beyond the >= 6 h sustained window; the first 2 h drain 3 level pt/h against 180 mV/h; WLAN AHB ISR and MT662x tags sit under their limits. | `TRIPWIRE` / `[TRIPWIRE]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-AWAKE 20.0 % (warn); M-DRAIN warn; M-GAUGE clear; T-K1 **fired**; T-W1 clear (evaluated); T-G1 clear; T-HW/T-K1b `insufficient-data` | C1b event storm / FX1 sustained rule |
| `history-wlan-storm.txt` | 48 h trace whose first 8 h hold a `WLAN AHB ISR` lock 300 s (5 min) in each hour: 8 flagged hours inside one 8 h span, above the 4 min/hour T-W1 limit. The final event at the 48 h mark keeps P1 valid. | `TRIPWIRE` / `[TRIPWIRE]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-AWAKE 1.4 %; T-W1 **fired** (8 flagged hours); T-K1/T-K1b/T-HW `insufficient-data`; T-G1 clear | FX3 N4 T-W1-fired |
| `gauge-stall-cliff.txt` | 48 h with one 4.5 h flat level against 36 mV of decay and three separate 15 pt cliffs, each against 2 mV of voltage movement. The sparse event set forms one long slept interval and only one fresh `volt=` interval, below RK-9's minimum. | `TRIPWIRE` / `[TRIPWIRE]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-GAUGE warn (1 STALL, 3 CLIFF); T-G1 **fired**; M-SLEEPCUR/T-HW `insufficient-data` (1 fresh interval of 3 needed); T-K1/T-W1/T-K1b `insufficient-data` | C1b gauge stall/cliff |
| `history-no-volt.txt` | `history-pass.txt` with every `volt=` token removed; the sleep-current and T-HW inputs are absent while the awake/level shape is unchanged. | `PASS` / `[PASS]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-AWAKE 6.0 % (no warn); M-SLEEPCUR/T-HW `insufficient-data`; T-K1 `insufficient-data` (no event tag), T-W1/T-K1b `insufficient-data`, T-G1 clear; none fired | C1b no voltage channel |
| `history-sparse-volt.txt` | `history-pass.txt` shape with exactly one `volt=` token in the whole trace; the awake/level shape is unchanged. | `PASS` / `[PASS]` | pass, span 172800 s | not-evaluated (history-only) | not-evaluated | M-AWAKE 6.0 % (no warn); M-SLEEPCUR/T-HW `insufficient-data` (0 fresh intervals); T-K1 `insufficient-data`, T-W1/T-K1b `insufficient-data`, T-G1 clear; none fired | FX2 sparse-volt test |
| `history-contaminated.txt` | Short history embedding a MAC `de:ad:be:ef:12:34` and `SSID: cafe-guest`. | `REDACT_REQUIRED` / `[REDACT_REQUIRED]` (exit 2) | not evaluated | not evaluated | not evaluated | all `insufficient-data`; no rules run | C1b privacy lint |

## Sidecars for `observe-soak-row.csv`

* `observe-sidecars/run-header.json` -- t0 unplug time, run id `observe-fixture`,
  `policy=0`, fixture note.
* `observe-sidecars/<epoch>.txt` -- one dummy batterystats header at the
  end-window pull epoch (outside the silent window); no identifiers.

The planted soak row itself is the A-SILENCE evidence; the end-window sidecar
does not add any.

## History-fixture notes (stage C1b)

* Every history file resets at `2026-12-15-17-15-40-0600` and stays below
  400 lines. Wake-lock tags use only fictional identifiers.
* The pass H2 line was rewritten (amended 2026-12-20, v1.0.7): this ROM prints
  the clauses comma-separated and its `(perc%)` on the `uptime` clause is
  uptime/realtime, so uptime IS the awake clock. The pre-v1.0.7 line encoded
  the inverted convention (`1d 21h 7m 12s (94.0%) uptime`, semicolon) so the
  analyzer's buggy `realtime - uptime` cross-check happened to pass. The
  generated line now reads `2h 52m 48s 0ms (6.0%) uptime`, comma-separated,
  so the H1 awake total (10368 s) matches H2 uptime (10368 s) exactly under
  the corrected semantics, and the `screen off` line below it is never
  consumed by the colon-anchored parse.
* `history-storm.txt` and `gauge-stall-cliff.txt` are history-only, so their
  P2/P3 cells stay `not-evaluated`; the fired tripwire is the assertion.
* FX1 requires an event-family tag before T-K1 can be `clear`; a fixture with
  wake locks but no `eventN` tag therefore reports `insufficient-data`.
* FX1's RK-9 freshness rule needs at least three slept intervals with a fresh
  `volt=` reading near both ends. `gauge-stall-cliff.txt` has only one and
  `history-sparse-volt.txt` has none, so both report M-SLEEPCUR/T-HW
  `insufficient-data`.
* FX3 (N4) tuned the pass fixture's voltage step to 1 mV per awake window. The
  slept intervals then imply 4.79 mA (slope ~1.6 mV/h x 2400/800), so
  `history-pass` is a clean PASS with a numeric M-SLEEPCUR and T-HW `clear`,
  while the awake fraction stays 6.0 % and the H2 cross-check stays exact.
* `history-wlan-storm.txt` holds a `WLAN AHB ISR` lock for 5 min in each of 8
  consecutive hours; the >= 6 flagged hours inside 8 h fire T-W1.

## EXP-S1 fixtures (stage C1c)

Each boundary CSV is `leg,start_ts,end_ts` with the legs `A1`, `B`, `A2` in
order, each 7200 s long, starting at the paired history's reset
(`2026-12-15T17:15:40-0600`). The history files use the C1b event grammar and
carry `+running`/`-running` windows wholly inside the legs. The analyzer clips
those windows to each leg, so the awake fraction is the clipped awake seconds
divided by 7200 s:

```
python3 tests/soak/soak_analyze.py --exp-s1 \\
    --legs tests/soak/fixtures/<boundary.csv> \\
    --history tests/soak/fixtures/<history.txt> --out /tmp/<stem>.json
```

| boundary CSV | history | awake A1 / B / A2 | verdict | rule |
|---|---|---|---|---|
| `exp-s1-transient.csv` | `history-exp-flip.txt` | 5.0 % / 50.0 % / 5.0 % | `sampler_convicted_transient` | B >= 3x A1 and A2 <= A1 + 5 pt |
| `exp-s1-exonerated.csv` | `history-exp-exon.txt` | 10.0 % / 10.0 % / 10.0 % | `sampler_exonerated` | B <= A1 + 5 pt |
| `exp-s1-persistent.csv` | `history-exp-persist.txt` | 5.0 % / 50.0 % / 50.0 % | `sampler_persistent_contamination` | B >= 3x A1 but A2 > A1 + 5 pt |
| `exp-s1-inconclusive.csv` | `history-exp-incon.txt` | 5.0 % / 10.5 % / 10.5 % | `inconclusive` | A1 + 5 pt < B < 3x A1 |

The inconclusive pair deliberately sits in the narrow band between the
exoneration limit (10.0 %) and 3x A1 (15.0 %): 10.5 % awake in B.
"""


def write_readme() -> None:
    _write_text(FIXTURES / "README.md", README_TEXT)


if __name__ == "__main__":
    main()
