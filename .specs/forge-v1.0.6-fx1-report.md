# Forge — v1.0.6 FX1 report: analyzer fixes (D1, D2, D3, D5, D6, D7, D10)

Date: 2026-12-18. Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.
Scope: analyzer only. Changed `tests/soak/soak_analyze.py` and this report. Tests,
fixtures and docs are untouched (FX2). `CURRENT-STATUS.md` remains the only
pre-existing tracked modification.

Run-1 legacy verdict was captured before and after the change. The full verdict
JSON is identical (`INVALID_START`, `['INVALID_START', 'FAIL-exhaustion']`,
`stall_plateaus[0].n_samples = 7`).

## Changes

### D1 — T-HW / M-SLEEPCUR freshness and minimum evidence

- New constants: `VOLT_FRESHNESS_S = 300` and `SLEEPCUR_MIN_FRESH_INTERVALS = 3`
  (comments cite RK-9 / spec 4.3).
- `_sleepcur()` now builds the sorted `volt=` offsets/values once and bounds each
  slept interval with `_nearest_volt()`. An interval counts only when both
  endpoint readings are within 300 s. Intervals are otherwise dropped.
- A median is emitted only when at least 3 fresh intervals exist; otherwise
  `M-SLEEPCUR.status = "insufficient-data"` (with `fresh_intervals` and a
  `detail` line). `T-HW` already follows M-SLEEPCUR and therefore becomes
  `insufficient-data`.

### D2 — T-K1 requires event-family evidence

- `T-K1` now keys off `event_tags` (tags matching `_EVENT_FAMILY_RE`,
  `event\d+`), not "any tag". With no event-family tag it is
  `insufficient-data` (never `clear`).
- `T-K1b` stays `insufficient-data` with a comment: this stage does not parse the
  kpd drop counter.
- `T-W1` already required a WLAN/MT662x tag; it now also uses the sustained rule.

### D3 — app/uid scrubbing before emission

- New module-level `_APP_PACKAGE_RE`, `_UID_RE`, and framework allow-list
  prefixes (`android.`, `com.android.`), with a comment citing spec 4.2
  ("never captured: account/app identifiers").
- `_IdentifierSanitizer` maps each third-party package-like token to a stable
  `<app:N>` and each `u0a<digits>` uid to `<uid:N>` in first-sighting order.
  `_sanitize_history_identifiers()` applies one sanitizer instance to
  `history.awake.wake_reasons`, `history.wake_lock_tags`, `M-WL.tags` and
  `M-WL.wake_lock_tags`. The alias map is never emitted.
- Structural/framework tokens keep their names (`event0-1234`, `WLAN AHB ISR`,
  `*alarm*:android.intent.action.TIME_TICK`, `WifiSuspend`, `NetworkStats`,
  `com.android.*` framework classes).

### D5 — sustained means >= 6 h

- `TK1_SUSTAINED_HOURS = 6`; new `TK1_SUSTAINED_WINDOW_HOURS = 8`.
- New `_sustained_hours()`: true when >= 6 flagged hours fall inside a span of
  at most 8 h. This one helper drives both T-K1 (held > 60 s/h or wakeups > 600/h)
  and T-W1 (WLAN AHB ISR > 4 min/h or MT662x > 10 min/h).
- Constant comments cite spec 5 preamble and 5.1.

### D6 + D7 — v2 A-START evidence and repeatable `--csv`

- `--csv` is now `action="append"`. Multiple files are parsed separately and
  merged/sorted by `ts_epoch` (`merge_samples()`); a single `--csv` keeps the
  original parse path. `v2` is true when any supplied file is v2.
- v2 A-START is evaluated from charging-phase rows: `ts_epoch <= t0` with
  status 2 or 5, plus the last reset-performed row. The end-window rows can no
  longer be used as start evidence.
- If no charging-phase rows exist, `a_start = null`, run class
  `INVALID-START-EVIDENCE`, and the reason line is exactly
  `A-START: no charging-phase rows (ts<=t0) in the supplied CSV(s)`.
- v2 precedence is now `INVALID-CLOCK > INVALID-START-EVIDENCE > INVALID_START >
  FAIL-exhaustion > FAIL-stability > PASS`; missing evidence cannot fall through
  to PASS.
- Legacy CSV shapes are untouched (first discharging sample >= 99 %).

### D10 — `_SSID_RE` no longer matches `BSSID:`

- Pattern is now `(?<![A-Za-z0-9])SSID:\s*([^;,\r\n]+)` (case-insensitive), so
  the `B` in `BSSID:` blocks the match.

## Verification (real output)

```
$ python3 -m py_compile tests/soak/soak_analyze.py
py_compile OK

$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id run1-replay --out /tmp/r1.json && python3 -c "..."
INVALID_START ['INVALID_START', 'FAIL-exhaustion'] 7

$ python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt \
    --run-id real --out /tmp/real.json && python3 -c "..."
{'T-G1': 'clear', 'T-HW': 'insufficient-data', 'T-K1': 'insufficient-data', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'} insufficient-data None

$ python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt \
    --h2 tests/soak/fixtures/history-pass-h2.txt --run-id hp --out /tmp/hp.json && python3 -c "..."
{'T-G1': 'clear', 'T-HW': 'fired', 'T-K1': 'insufficient-data', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'} 47.89

$ grep -c 'com\.\|de\.\|u0a' /tmp/real.json
8
# All 8 hits are the allow-listed AOSP framework strings
#   com.android.internal.policy.impl.PhoneWindowManager.DELAYED_KEYGUARD (x3)
#   com.android.server.action.NETWORK_STATS_POLL (x5)
# The third-party package names and u0a* uids are gone (aliased to <app:N>/<uid:N>).

$ python3 tests/soak/soak_analyze.py --csv tests/soak/fixtures/pass-48h.csv \
    --csv tests/soak/fixtures/pass-48h.csv --run-id x --out /tmp/x.json && python3 -c "..."
PASS
```

Additional checks:

```
$ python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-contaminated.txt ...
REDACT_REQUIRED (rc=2)
{'findings': [{'kind': 'mac', 'token': 'de:ad:be:ef:12:34'},
              {'kind': 'ssid', 'token': 'cafe-guest'}], 'ok': False}
# exactly one ssid finding; no bogus token from "BSSID:"

$ python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-storm.txt ...
{'T-G1': 'clear', 'T-HW': 'insufficient-data', 'T-K1': 'fired',
 'T-K1b': 'insufficient-data', 'T-W1': 'clear'}
# event0-1234 has 48 flagged hours, so the 6-in-8 sustained rule still fires.

# Split charging + end-window files:
$ ... --csv /tmp/charge.csv --csv /tmp/endwin.csv ...
PASS  (a_start true, anchor level 100, P1 pass)

# End-window-only v2 file (no charging evidence):
$ ... --csv /tmp/endwin.csv ...
INVALID-START-EVIDENCE ['INVALID-START-EVIDENCE', 'FAIL-exhaustion'] None
['A-START: no charging-phase rows (ts<=t0) in the supplied CSV(s)']

# Determinism: two real-history runs are byte-identical.
289b193970a3561eff021db78c2caf12fc7b5d1431b8e95bdac9a472aef9beb1  /tmp/real.json
289b193970a3561eff021db78c2caf12fc7b5d1431b8e95bdac9a472aef9beb1  /tmp/real2.json
```

## Existing pytest suite (expected red until FX2)

```
FAILED tests/soak/test_soak_analyze.py::test_gauge_stall_cliff
  KeyError: 'value'  (M-SLEEPCUR is now insufficient: one fresh interval, < 3)
FAILED tests/soak/test_soak_analyze.py::test_history_pass_pulls
  AssertionError: T-K1 is 'insufficient-data', test expects 'clear' (line 192)
FAILED tests/soak/test_soak_analyze.py::test_history_no_volt
  AssertionError: T-K1 is 'insufficient-data', test expects 'clear' (line 258)
3 failed, 16 passed
```

These are exactly the tests Karen identified as pinning the false clears (D1/D2),
plus the gauge fixture which has only one >= 30 min sleep gap and therefore
cannot satisfy the new >= 3 fresh-interval minimum. FX2 should update them.

## Deviations / notes

1. **Freshness uses the nearest reading, including one just after an endpoint.**
   The task wording says "the last `volt=` event at or before … at or before".
   The dense fixture `history-pass.txt` writes its 10 mV steps on the `-running`
   line, so a sleep gap has a reading only at its start; its next reading is
   after the following short wake (~130–156 s later, within 300 s). A strict
   at-or-before rule would reject every `history-pass` interval and make it
   `insufficient-data`, contradicting the explicit requirement that it "stay a
   number". `_nearest_volt()` therefore prefers an at-or-before reading and
   falls back to the closest after-reading within 300 s.
   Consequence: `history-pass` now yields **47.89 mA / T-HW fired**, because the
   fixture's intended "flat sleep gap" was only flat under the old stale-endpoint
   bug. The value is still a number as required. FX2 should regenerate the
   fixture with fresh equal readings at both sleep boundaries if it wants the
   0.0 mA / `clear` ground truth back.
2. **`INVALID-START-EVIDENCE` fires whenever no charging-phase rows exist,**
   not only when there are zero pre-t0 rows. This is the safer superset (e.g. an
   end-window file whose t0 resolves to its first discharging row but has no
   charging rows). The required reason line is emitted verbatim.
3. **`com.android.*` framework strings are deliberately retained** (they are
   AOSP, not third-party app identifiers). They account for the 8 justified
   `grep` hits; no third-party package or uid remains.
4. **Multiple `--csv` metadata:** the verdict's `artifact.path` and the
   A-SILENCE `file` label use the first supplied path. Row counts, P1/P2/P3,
   t0 and A-START use the full merged set. Single-file output is unchanged.
5. **`gauge-stall-cliff.txt` now reports M-SLEEPCUR/T-HW `insufficient-data`**
   because it contains a single >= 30 min sleep gap; the >= 3 fresh-interval
   rule (D1) requires more. T-G1 still fires. This is a fixture limitation for
   FX2, not a rule regression.
