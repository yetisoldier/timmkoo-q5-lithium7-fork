# Forge task — v1.0.6 stage B3: sidecars, A-SILENCE/OBSERVE, end-window P1/P2, EXP-S1 mode

Extend `tests/soak/soak_analyze.py` (stage B2: 1317 lines, `--history` works — keep it working;
`--csv` legacy verdict on run 1 must stay identical). Read ONLY: `.specs/bob-v1.0.6-power-soak-spec.md`
lines 327–360 (§4.1 S-START), 399–468 (§4.3 P1–P3, death procedure, §4.4), 531–553 (§5.5
R-INSTR/OBSERVE), 771–905 (§11 addendum incl. §11.3 EXP-S1 table and §11.4 protocol).
Keep planning minimal; write code.

## 1. `--sidecar-dir DIR` + rule A-SILENCE (⇒ OBSERVE)

- Sidecars are files named `<epoch_ts>.txt` (the pull timestamp) plus optional `run-header.json`
  with keys: `t0_unplug_ts` (ISO or epoch), `run_id`, `policy` (wifi_sleep_policy), `notes`.
- Determine `t0`: run-header `t0_unplug_ts` if present; else the first discharging CSV sample;
  else the history reset timestamp; else `t0 = null` (then A-SILENCE cannot be evaluated ⇒
  `silence_check: "not-evaluated"`).
- **A-SILENCE**: any CSV row (`ts_epoch`), any sidecar filename epoch, or a timestamp inside a
  sampler-log file if present, falling strictly inside `(t0, t0 + 172800 s)` ⇒ the run is
  classified `OBSERVE`. When OBSERVE: `run_class = "OBSERVE"`, `run_classes` gets `"OBSERVE"`,
  `p1`, `p2`, `p3` are set to `{"status": "annulled"}` (keep measured numbers under a separate
  `p1_measured` key if you computed them), `observe_evidence` lists each offending item
  `{kind: "csv_row"|"sidecar"|"log", ts, file}`, and `reasons` explains. Evidence is retained —
  metrics and tripwires are still computed and reported.
- Privacy lint extends to every sidecar file body and `run-header.json` text (same patterns).
- Add `silence_check` and `t0_ts` to the verdict JSON.

## 2. End-window P1/P2/P3 (v2 runs: CSV carries `batt_realtime_s`, `sampler_note`)

- v2 CSV columns per §4.2: `ts_iso,ts_epoch,level_pct,voltage_mv,status,temp_c,batt_realtime_s,
  batt_uptime_s,wifi_supplicant,wifi_rssi_dbm,avg_current_raw,inst_volt_raw,sampler_connect_s,
  sampler_note`. Detect this shape (header contains `batt_realtime_s`).
- P1: first row with `ts_epoch >= t0 + 172800` whose `batt_realtime_s >= 172800` AND the clock
  cross-check passes: `|(ts_epoch − t0) − batt_realtime_s| <= 300 s` ⇒ PASS; cross-check fails
  with realtime << wall and history truncated ⇒ this is the death signature ⇒ FAIL-exhaustion
  (not INVALID-CLOCK); other divergence > 300 s ⇒ `INVALID-CLOCK`.
- P2: two further rows at first-success + 30 min and + 60 min (tolerance ±10 min) whose
  `batt_realtime_s` is strictly greater than the previous ⇒ ok.
- P3: after the last row, any row with `level_pct >= 90` and `status == 2` ⇒ ok; else
  `not-evaluated`.
- run_class precedence (v2): REDACT_REQUIRED > OBSERVE > INVALID-CLOCK > INVALID_START >
  FAIL-exhaustion > PASS.

## 3. `--exp-s1 --legs <boundary-csv> [--history <file>]`

- Boundary CSV header: `leg,start_ts,end_ts` (ISO timestamps), legs named `A1`, `B`, `A2` in
  order; also accept optional numeric epoch columns if ISO is empty.
- Slice the parsed history events to each leg window [start_ts, end_ts): compute awake_s,
  fraction_pct, windows count, mean/median/max window length, length histogram for each leg.
- Verdict from §11.3 table (use A1 as baseline, percentages in absolute points):
  - `sampler_convicted_transient` : B >= 3×A1 awake AND A2 <= A1 + 5 pt
  - `sampler_exonerated`          : B <= A1 + 5 pt
  - `sampler_persistent_contamination` : B >= 3×A1 AND A2 > A1 + 5 pt
  - `inconclusive`                : otherwise
  (compare fractions as fractions, "pt" = percentage points on the fraction*100 scale.)
- Output JSON: `{"mode": "exp-s1", "legs": {"A1": {...}, "B": {...}, "A2": {...}},
  "verdict": "<one of the four>", "rule": "one-line why"}` to `--out` (or stdout).
- Privacy lint the history + boundary CSV here too.

## 4. Keep deterministic `sort_keys` JSON; exit codes: 0 ok, 2 REDACT_REQUIRED, 3 only for
`--sidecar-dir`? no — `--sidecar-dir` and `--exp-s1` must now WORK. Remove the stage-B2 exit-3
stubs for them.

## Self-check (paste real output)

```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id run1-replay --out /tmp/v1.json && python3 -c "import json;d=json.load(open('/tmp/v1.json'));print(d['run_class'],d['run_classes'])"
# OBSERVE smoke: copy the run-1 CSV to /tmp, add one synthetic row inside the would-be silent
# window, run with --sidecar-dir pointing at a temp dir with a run-header.json t0, confirm OBSERVE
# EXP-S1 smoke: build a tiny /tmp boundary CSV around the existing history file's reset+0..6h
python3 tests/soak/soak_analyze.py --exp-s1 --legs /tmp/legs.csv --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --out /tmp/exp.json; echo rc=$?; cat /tmp/exp.json
```
(Do not commit the scratch history file. If the smoke OBSERVE/EXP-S1 setup needs files in /tmp,
use /tmp only.)

Write `.specs/forge-v1.0.6-stageB3-report.md` with what you added, real outputs, deviations,
unverified. Touch only `tests/soak/soak_analyze.py` and the report.
