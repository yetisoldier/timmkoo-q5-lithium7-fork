# Forge — v1.0.6 stage B3 report: sidecars / A-SILENCE / end-window / EXP-S1

Scope: `tests/soak/soak_analyze.py` (1317 → 2105 lines) plus this report. No
other file was touched (the pre-existing `CURRENT-STATUS.md` modification was
already in the worktree and is not mine). The stage-B2 `--history` channel and
the legacy `--csv` verdict are preserved; the two stage-B2 exit-3 stubs are
gone and both flags now work.

Spec read: `.specs/bob-v1.0.6-power-soak-spec.md` §4.1 S-START (327–360),
§4.3/§4.4 (399–468), §5.5 R-INSTR/OBSERVE (531–553), §11 incl. §11.3/§11.4
(771–905).

## What was added

### CLI and exit codes

- `--sidecar-dir DIR` works; `--exp-s1 --legs FILE [--history FILE]` works.
- Exit codes: `0` verdict produced (PASS / FAIL-* / INVALID-* / OBSERVE /
  EXP-S1 outcome), `2` `REDACT_REQUIRED`, `1` unreadable input or invalid CLI
  use (`--legs` without `--exp-s1`; `--sidecar-dir` not a directory).
- Everything still emits deterministic `sort_keys=True` JSON to `--out` or
  stdout.

### 1. Sidecars and rule A-SILENCE (⇒ OBSERVE)

- `load_sidecars()` reads every file in the directory:
  - `run-header.json` → JSON object (`t0_unplug_ts`, `run_id`, `policy`, `notes`;
    a malformed file is a note, not a failure);
  - `<epoch_ts>.txt` (9–13 digit epoch stem) → a pull sidecar, keyed by its
    filename epoch;
  - any other text-like file (`.log`/`.txt`/`.out`, or a name containing
    `sampler`/`log`) → a sampler log, scanned for ISO and 10-digit epoch
    timestamps.
- `t0` resolution order: run-header `t0_unplug_ts` (ISO with offset, ISO
  without offset → assumed `-0600`, `Z`, or numeric epoch) → first discharging
  CSV row (`status` 3/4) → history `RESET:TIME` → `null`. The verdict reports
  `t0_ts`, `t0_epoch` and `t0_source`
  (`run-header` / `csv-first-discharging` / `history-reset` / `none`).
- `evaluate_silence()` applies A-SILENCE only when `--sidecar-dir` is given:
  any CSV row `ts_epoch`, any sidecar filename epoch, or any sampler-log
  timestamp **strictly** inside `(t0, t0 + 172800 s)` is evidence. Each item is
  `{kind: "csv_row"|"sidecar"|"log", ts: <epoch>, ts_iso, file}`; the list is
  sorted by `(ts, kind, file)`.
- `silence_check` is one of `not-evaluated` (no directory, or t0 unknown),
  `clear`, `violated`; `silence_detail` and `silence_window` are added when a
  directory is supplied.
- On `violated`, `_apply_observe()`:
  - copies `p1`/`p2`/`p3` to `p1_measured`/`p2_measured`/`p3_measured` and sets
    each of `p1`/`p2`/`p3` to `{"status": "annulled"}`;
  - sets `run_class = "OBSERVE"` and prepends `OBSERVE` to `run_classes`
    (dropping `PASS`), so the surviving precedence is
    `OBSERVE > INVALID-CLOCK > INVALID_START > FAIL-exhaustion …`;
  - attaches `observe_evidence` and a `reasons` line; metrics and tripwires are
    untouched and remain reported.
- Privacy lint now covers the CSV, the history, and the body of **every** file
  in the sidecar directory (including `run-header.json` and logs). A hit still
  short-circuits with `REDACT_REQUIRED` and exit `2`.

### 2. v2 end-window P1/P2/P3

- Detection: the CSV header contains `batt_realtime_s` (`csv_is_v2`). The v2
  row parser reads `batt_realtime_s` (NA allowed) and no longer applies the old
  positional column fallback, so a v2 file with no `uptime_s` cannot silently
  validate the wrong column.
- `evaluate_v2()`:
  - **A-START** is decided on the charging phase (rows before `t0`): max level
    ≥ 99 % ⇒ `a_start: true`; otherwise `INVALID_START` (v2 rows are otherwise
    end-window rows at a low level).
  - **P1**: scan rows with `ts_epoch ≥ t0 + 172800` for the first one with
    `batt_realtime_s ≥ 172800` and `|(ts_epoch − t0) − realtime| ≤ 300 s` ⇒
    `p1.status = pass`. If none passes, the first candidate carrying realtime
    is diagnosed:
    - no candidate row at all ⇒ `FAIL-exhaustion`;
    - realtime None ⇒ `not-evaluated` (no clock check possible);
    - divergence ≤ 300 s with realtime < 172800 ⇒ `FAIL-exhaustion`;
    - realtime behind wall by > 300 s and the history tail ends early (history
      span < wallΔ − 300 s), or no history supplied ⇒ `clock_check =
      death-signature`, `FAIL-exhaustion`;
    - realtime behind wall but the history spans the run, or realtime ahead of
      wall ⇒ `INVALID-CLOCK`.
  - **P2**: one row within ±10 min of first-success +30 min and one within
    ±10 min of first-success +60 min, each with realtime strictly greater than
    the previous ⇒ `p2.ok`. Rows are taken in timestamp order.
  - **P3**: any post-soak (`ts_epoch > t0 + 172800`) charging row
    (`status == 2`) with `level_pct ≥ 90` ⇒ `pass`; else `not-evaluated`.
  - **Class precedence**: `INVALID-CLOCK > INVALID_START > FAIL-exhaustion >
    FAIL-stability > PASS`; `INCOMPLETE` only when P1 has no data to evaluate.
- Combined `--csv` + `--history` still attaches `history`, `metrics` and
  `tripwires`; the v2 path passes the history span and reset into P1.

### 3. `--exp-s1 --legs <boundary-csv>`

- Boundary parser: `leg,start_ts,end_ts`; ISO with offset (or numeric epoch in
  the ISO columns) plus optional `start_epoch`/`end_epoch` (also accepted as
  `start_ts_epoch`/`end_ts_epoch`) used when the ISO cell is empty. Exactly the
  legs `A1`, `B`, `A2` are required; malformed input yields an `inconclusive`
  record naming the reason.
- Each leg clips the parsed history `+running`/`−running` windows to
  `[start_ts, end_ts)` and reports `duration_s`, `awake_s`, `fraction_pct`,
  `windows`, `mean_s`, `median_s`, `max_s` and the
  `<1m/1-5m/5-15m/15-30m/>30m` histogram — the same bucket helpers the history
  metrics use.
- Verdict (§11.3, absolute points are `fraction × 100`):
  - `sampler_exonerated` when `B ≤ A1 + 5 pt`;
  - `sampler_convicted_transient` when `B ≥ 3×A1` and `A2 ≤ A1 + 5 pt`;
  - `sampler_persistent_contamination` when `B ≥ 3×A1` and `A2 > A1 + 5 pt`;
  - `inconclusive` otherwise.
  Output is `{"mode": "exp-s1", "legs": {...}, "verdict": "...", "rule": "..."}`
  with the one-line rule quoting the three fractions.
- Privacy lint covers the history and the boundary CSV; a hit writes
  `{"mode": "exp-s1", "verdict": "REDACT_REQUIRED", "privacy_lint": …}` and
  exits `2`. Missing `--history` (allowed by the usage) writes an
  `inconclusive` record instead of failing.

## Real output (self-check)

```
$ python3 -m py_compile tests/soak/soak_analyze.py
py_compile rc=0

$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
      --run-id run1-replay --out /tmp/v1.json \
  && python3 -c "import json;d=json.load(open('/tmp/v1.json'));print(d['run_class'],d['run_classes'])"
INVALID_START ['INVALID_START', 'FAIL-exhaustion']
run1 rc=0
```

The whole run-1 verdict was diffed against the stage-B2 output
(`/tmp/b2_csv.json` vs the new file): no field changed; the only differences
are the four new top-level keys (`silence_check`, `t0_ts`, `t0_epoch`,
`t0_source`). The same diff for `--csv` + `--history` was also empty, so the
combined path and the history-only path keep their B2 values.

OBSERVE smoke (run-1 CSV copied to `/tmp`, one synthetic soak-phase row added,
sidecar dir with `run-header.json` t0, one `<epoch>.txt` and `sampler.log`):

```
$ python3 tests/soak/soak_analyze.py --csv /tmp/b3-run1.csv \
      --sidecar-dir /tmp/b3-sidecars --out /tmp/b3-observe.json
observe rc=0
OBSERVE ['OBSERVE', 'INVALID_START', 'FAIL-exhaustion']
{'status': 'annulled'} {'status': 'annulled'} {'status': 'annulled'}
p1_measured: {'ok': False, 'required_s': 172800, 'span_s': 24231}
evidence kinds: ['csv_row', 'log', 'sidecar'] count: 43
```

EXP-S1 smoke (legs around the scratch history's reset +0…6 h):

```
$ python3 tests/soak/soak_analyze.py --exp-s1 --legs /tmp/legs.csv \
      --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt \
      --out /tmp/exp.json; echo rc=$?
rc=0
sampler_exonerated
B 21.9 % <= A1 51.7 % + 5 pt: no sampler effect detected
{'A1': (51.74, 26, 1903.1), 'A2': (1.28, 93, 7.9), 'B': (21.9, 76, 410.0)}
```

The scratch history file was only read; it is not copied into the repo. All
smoke fixtures live under `/tmp`.

Additional smoke runs (not part of the pasted self-check):

- v2 PASS: charging row + first pull at wall +172860 s / realtime 172820 s,
  grace pulls at +30/+60 min, recharge row at 95 % ⇒
  `run_class PASS`, `p1.clock_check pass`, `p2.count 2`, `p3 pass`.
- v2 death signature: same pull with realtime 100000 s, no history ⇒
  `clock_check death-signature`, `FAIL-exhaustion`.
- v2 INVALID-CLOCK: same pull plus a synthetic history spanning 172740 s ⇒
  `INVALID-CLOCK`.
- v2 OBSERVE: a synthetic soak-phase row added inside the window ⇒
  `OBSERVE`, `p1_measured.ok True`, one `csv_row` evidence item.
- Sidecar privacy: a `sampler.log` containing a non-allowlisted MAC ⇒
  `REDACT_REQUIRED`, exit `2`, `silence_check not-evaluated`.
- EXP-S1 epoch-only boundary columns, malformed leg list, and a boundary CSV
  carrying `SSID: evil-net` (⇒ exit `2`).
- `_exp_verdict` was exercised directly on the four bands and the
  tiny-baseline edge; all four outcomes are reachable.

## Deviations / implementation decisions

1. **Band order in EXP-S1.** The task/§11.3 table lists
   `sampler_convicted_transient` before `sampler_exonerated`, but the two bands
   overlap when `A1 < 2.5 pt` (then `3×A1 < A1 + 5 pt`): with `A1 = 0`,
   "B ≥ 3×A1" is true for any B, so the table order alone would convict a
   sampler with 0.1 % awake. `sampler_exonerated` is therefore checked first
   when `B ≤ A1 + 5 pt`; the other three outcomes follow the table. Documented
   in `_exp_verdict`.
2. **`INCOMPLETE` class (v2).** The task's v2 precedence names five classes but
   not the case where P1 cannot be evaluated at all (t0 unknown, or the pull
   row has no realtime). That case emits `run_class = "INCOMPLETE"` rather than
   a false `PASS`; it never occurs with a complete v2 artifact.
3. **v2 A-START uses the charging phase.** S-START-1 asks for a full charge
   before unplug; v2 end-window rows are at 5–20 %, so applying the B1
   "first discharging row ≥ 99 %" check would make every v2 run `INVALID_START`.
   With t0 known, the check uses the maximum level among pre-t0 rows. Without
   t0 the check is not evaluated (`a_start: null`).
4. **P3 wording.** "after the last row" is read as post-soak: rows with
   `ts_epoch > t0 + 172800 s`. The task's condition (`level ≥ 90` and
   `status == 2`) is applied verbatim; a 100 %/FULL-only recharge that never
   logs a charging row at 90–99 % therefore stays `not-evaluated`.
5. **Death vs clock without H1.** The task's death signature is "realtime <<
   wall **and** history truncated". When no `--history` is supplied there is
   nothing to prove the run was continuous, so the analyzer treats
   realtime-behind-wall as the death signature (`FAIL-exhaustion`) instead of
   blaming the clock. A supplied history that spans the run turns the same
   divergence into `INVALID-CLOCK`.
6. **`silence_check` value names.** Only `not-evaluated` was specified; the
   two evaluated outcomes are named `clear` (no offending item) and `violated`.
7. **Evidence `ts` type.** Evidence carries `ts` as epoch seconds (the same
   convention as `ts_epoch`) plus `ts_iso` for reading; sidecar evidential
   filenames are the `<epoch>.txt` stem, not the file mtime.
8. **Sampler-log detection is name-based** (`.log`/`.txt`/`.out` or
   `sampler`/`log` in the name, excluding `run-header.json` and
   `<epoch>.txt`). A stray `README.txt` in the sidecar directory is therefore
   scanned for timestamps; it cannot be mistaken for a pull sidecar because the
   filename is not a bare epoch.
9. **v2 CSV-only t0 is coarse.** Without a run header or history reset the
   fallback is the first discharging row, which in a zero-contact v2 run is
   the first end-window row (≈ t0 + 48 h) — P1 then reports exhaustion. This is
   the specified fallback order, but a v2 artifact should always ship
   `run-header.json` or H1.
10. **P1 scans candidates literally.** As specified, P1 accepts the first row
    with `ts_epoch ≥ t0+48 h` that both reads realtime ≥ 48 h and passes the
    cross-check; a bogus first pull followed by a valid later row would be
    caught by P2/P1 diagnostics, but the row selection itself is the task's
    literal wording.
11. **`--history` without `--csv` still works** and now also evaluates
    A-SILENCE against the sidecar directory when one is given (CSV evidence is
    simply empty).

## Unverified

- No pytest fixtures were added: the task restricts changes to
  `tests/soak/soak_analyze.py` plus this report. The new rules were exercised
  by the CLI smokes above, not by the repo's pytest pattern. §11.6's N2/N3
  fixtures (OBSERVE, four EXP-S1 outcomes, `volt=`-absent, contaminated
  history) remain to be written.
- No real v2 CSV, real sidecar directory, or real EXP-S1 leg-boundary artifact
  from the device was available; all v2/OBSERVE fixtures are synthetic and the
  EXP-S1 smoke used the scratch 36 h history. The real EXP-S1 record must be
  re-run on the device's 6 h experiment.
- The death-signature branch depends on the history span; with a real revival
  capture the tail may instead be truncated inside a valid-length file, which
  this version detects as death only through the span comparison (it does not
  parse "history ends mid-run" separately).
- Wake/awake numbers in the EXP-S1 smoke are inherited from stage B2's
  `+running` pairing heuristic (repeated `+running` treated as a state marker);
  they were not re-validated against the device.
