# Forge task — v1.0.6 stage B1: analyzer, legacy CSV path only (`tests/soak/soak_analyze.py`)

ONE new file, Python 3 stdlib only, about 250–450 lines. Do not write long planning prose and do
not read the whole spec: read ONLY these line ranges of `.specs/bob-v1.0.6-power-soak-spec.md`:
- lines 327–348 (§4.1 S-START rules)
- lines 399–441 (§4.3 P1–P3 numerics)
- lines 559–568 (N1 contract summary) and 587–611 (§6 self-verification)
Then write the file. `--history`, `--sidecar-dir`, `--exp-s1`, `--legs` may be declared in argparse
but if supplied must exit with a clear "not implemented in this stage (stage B2)" message.

## Contract

1. CLI: `--csv PATH` (required), `--run-id ID`, `--out PATH` (print JSON to stdout if omitted).
2. Ingests both shapes: run-1 8-column (`ts_iso,ts_epoch,uptime_s,level_pct,voltage_mv,status,
   temp_c,wifi`) and the 9-column shape (extra `time_on_battery`). `NA`/OFFLINE rows are valid
   rows. Garbled or non-finite numerics are counted in `rows_bad`, never crash.
3. Privacy lint over the raw CSV text BEFORE verdicting: MAC-shaped (`([0-9a-fA-F]{2}:){5}
   [0-9a-fA-F]{2}`), IPv4-shaped (`\b\d{1,3}(\.\d{1,3}){3}\b`), and `SSID: <name>` tokens.
   Documented placeholders allowed: `home-net`, `aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`,
   `<device>`, `<device-hostname>`. Any other hit ⇒ `run_class = "REDACT_REQUIRED"`, exit code 2,
   no further evaluation.
4. Rules:
   - Discharging sample = status 4 (NOT_CHARGING) or 3 (DISCHARGING); charging = 2; full = 5.
   - A-START: first discharging sample must have `level >= 99`, else `INVALID_START`.
   - Anchor: the first discharging sample (legacy files have no `reset-performed` note) and
     `no_reset = true`.
   - STALL annotation: a plateau of >= 4 consecutive online samples with identical
     (`level_pct`, `voltage_mv`) -> `stall_plateaus`: list of {start_ts, end_ts, n_samples,
     level_pct, voltage_mv}.
   - CLIFF annotation: a level drop between consecutive online samples of >= 15 pt where the
     voltage change is <= 50 mV (absolute) -> `cliff_events`: {from_ts, to_ts, level_from,
     level_to, drop_pt, volt_delta_mv}. Use the delta sign voltage_to - voltage_from.
   - OFFLINE bracket: first row whose wifi field is `OFFLINE` (or level is NA). cadence = median
     of the ts_epoch differences between consecutive online samples. death_estimate_ts =
     offline_start_ts - cadence/2; death_window = [offline_start_ts - cadence,
     offline_start_ts].
   - P1 (legacy): last online ts - anchor >= 172800 s.
   - P2 (legacy): two online samples at or after anchor + 172800 s.
   - P3: a post-soak row with level >= 90 while charging (status 2). Missing => "not-evaluated".
   - `run_classes` list + primary `run_class`: REDACT_REQUIRED > INVALID_START > FAIL-exhaustion
     (P1 false / death before 48 h) > FAIL-stability > PASS. Run 1 must carry BOTH
     "INVALID_START" and "FAIL-exhaustion" in `run_classes`.
   - `tripwires`: {"T-K1","T-K1b","T-W1","T-HW","T-G1"} all "insufficient-data" on the legacy
     CSV path (they need the history channel).
5. Verdict JSON (deterministic, sort_keys): run_id, artifact {path, rows, rows_online,
   rows_offline, rows_bad}, privacy_lint, start {anchor_ts, anchor_level_pct, no_reset, a_start},
   p1, p2, p3, annotations {stall_plateaus, cliff_events, offline_start_ts, death_estimate_ts,
   death_window}, run_class, run_classes, reasons [..], tripwires.

## Self-check (run and paste the output in the report)

```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id run1-replay --out /tmp/run1-verdict.json; echo rc=$?
cat /tmp/run1-verdict.json
```
Expected on the run-1 file: rows 41, rows_online 14, rows_offline 27, rows_bad 0; privacy_lint
clean; one stall plateau of 8… check the data (rows 1–7 are 72 %/3589 mV and row 8 differs —
the plateau is the run of identical samples, report its true length); cliff 63→40 with
volt_delta -26 mV; offline_start_ts 2026-12-17T04:29:48-0600; death estimate inside 04:10–04:25;
run_classes contains INVALID_START and FAIL-exhaustion; no_reset true.

Write `.specs/forge-v1.0.6-stageB1-report.md` (files, command output, line count, deviations,
unverified). Touch no other file.
