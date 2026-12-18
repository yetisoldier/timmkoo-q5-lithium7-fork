# Forge — v1.0.6 FX2 report: tests, fixtures and docs after FX1

Date: 2026-12-18. Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.
Scope: FX2 only (tests, fixtures, fixture generator, docs, stage-A report
typo). The analyzer (`tests/soak/soak_analyze.py`) was not changed in FX2.

## Result

- **26 pytest tests pass** (up from 16 passed / 3 failed after FX1; 19 before).
- Run-1 replay is unchanged: `INVALID_START ['INVALID_START', 'FAIL-exhaustion']`.
- Real 36 h history: every tripwire is `insufficient-data` except T-G1 `clear`.
- All Karen must-fixes D8, D9, D11, D12, D13, D14, D16, D17 and D18 are addressed
  at the test/fixture/doc level, plus the D1/D2 tests FX1 asked for.

## Files changed

- `tests/soak/test_soak_analyze.py` — fixed 3 FX1-broken tests; added 7 tests.
- `tests/soak/make_fixtures.py` — new sparse-volt fixture, synthetic app tag,
  pruned aliases, corrected docstring, regenerated README text.
- `tests/soak/fixtures/` — regenerated; added `history-sparse-volt.txt`;
  deleted `exp-s1-exon.csv`, `exp-s1-persist.csv`, `exp-s1-incon.csv`;
  `history-pass.txt` gained one synthetic third-party wake-lock tag.
- `docs/validation/soak-gate-48h.md` — D5, D6, D7, D9, D12, D13.
- `docs/releases/v1.0.6.md` — D14 (and the test count).
- `docs/validation/v1.0.5-adb-verification-2026-12-16.json` — D16 UUID alias.
- `.specs/forge-v1.0.6-stageA-report.md` — D17 `13` → `27` OFFLINE rows.

## Test changes

### Corrected for FX1 behaviour (no false clears restored)

- `test_history_pass_pulls`: `T-K1` and `T-K1b` are now
  `insufficient-data`; `T-G1` `clear`, `T-W1` `insufficient-data` as produced.
  The old `T-K1 == "clear"` assertion is gone.
- `test_history_no_volt`: `T-K1` is now `insufficient-data` alongside
  `M-SLEEPCUR`/`T-HW`; the rest of the awake/level shape is still asserted.
- `test_gauge_stall_cliff`: no longer reads `M-SLEEPCUR.value`. The fixture has
  one long slept interval and one fresh `volt=` interval, below RK-9's minimum
  of three, so the test asserts `M-SLEEPCUR`/`T-HW` `insufficient-data` and
  keeps the STALL/CLIFF/T-G1 assertions.

### EXP-S1 pin (D8)

- Parametrised expected fractions now use `abs=0.1`, and the inconclusive pair
  is the real ground truth `(5.0, 10.5, 10.5)`. The other three stay
  `(5, 50, 5)`, `(10, 10, 10)` and `(5, 50, 50)`.

### New tests

1. `test_sparse_volt_insufficient` — new fixture `history-sparse-volt.txt`
   (one `volt=` token) ⇒ M-SLEEPCUR/T-HW `insufficient-data`.
2. `test_no_event_tags_k1_insufficient` — `history-pass.txt` has wake-lock tags
   but no `eventN` tag ⇒ T-K1/T-K1b `insufficient-data`.
3. `test_v2_no_pre_t0_rows_invalid` — a v2 end-window-only CSV yields
   `a_start = null`, `INVALID-START-EVIDENCE`, and the exact reason line.
4. `test_split_csv_inputs` — `--csv pass-48h.csv --csv pass-48h.csv` gives the
   same PASS/P1/P2/P3/start as one file.
5. `test_verdict_sanitizes_app_ids` — the verdict JSON from `history-pass.txt`
   has no `com.example` substring, contains `<app:` and `<uid:`, and two runs
   are byte-identical.
6. `test_ssid_regex_not_bssid` — the contaminated history yields exactly one
   `ssid` finding (`cafe-guest`), none built from `BSSID:`.
7. `test_sustained_6h_boundary` — five flagged hours do not fire T-K1; a
   six-hour burst does.

## Fixture changes

- `history-pass.txt`: one synthetic tag
  `+wake_lock=u0a58:"*job*/com.example.podcast/androidx.work.Job"` for the
  sanitizer pin. The sanitized verdict shows
  `<uid:1>:"*job*/<app:1>/<app:2>"`.
- `history-sparse-volt.txt`: healthy 48 h shape with exactly one `volt=` token.
- `history-storm.txt`: unchanged; its dense event0 burst spans far more than
  the ≥ 6 h sustained window, so T-K1 still fires.
- `gauge-stall-cliff.txt`: kept sparse (the allowed alternate in the task);
  README documents M-SLEEPCUR/T-HW `insufficient-data`.
- D11: the three short-stem EXP-S1 alias CSVs were deleted; the canonical four
  and their histories remain.
- D18: generator docstring now names both contaminated fixtures.
- `fixtures/README.md` regenerated with the post-FX1 verdicts and the new
  fixture; alias paragraph removed.

## Docs

- D5: §8 now states the implemented "sustained" rule exactly — at least six
  flagged wall-hours inside any eight-hour window, used by both T-K1 and T-W1.
  It says T-K1 reads H1 tags only (no kpd/`/proc/interrupts` parsing), and that
  T-K1b is always `insufficient-data` without the drop counter. M-WL no longer
  claims analyzer counter corroboration.
- D6/D7: the A-START paragraph distinguishes the v2 charging-phase rule from
  the legacy first-discharging rule and documents `INVALID-START-EVIDENCE`.
  §4.1, the checklist (steps 8 and 16) and §15 now describe the repeatable
  `--csv` split. The gate invocation shows two `--csv` arguments.
- D9: M-GAUGE now lists the history rules and, separately, the legacy CSV rules
  (≥ 4 identical level+voltage samples; pairwise ≥ 15 pt drop with ≤ 50 mV).
- D12: `run_class = "TRIPWIRE"` is explicitly labelled a history-only replay
  convenience, not a gate class.
- D13: the H2 cross-check tolerance is labelled implementation-defined and
  annotative; a mismatch only adds a reason line.

## Verification (real output)

```
$ python3 tests/soak/make_fixtures.py
(no output)

$ python3 -m pytest tests/soak/test_soak_analyze.py -q
26 passed in 2.48s

$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id r1 --out /tmp/r1.json && python3 -c "..."
INVALID_START ['INVALID_START', 'FAIL-exhaustion']

$ python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --run-id real --out /tmp/real.json && python3 -c "..."
{'T-G1': 'clear', 'T-HW': 'insufficient-data', 'T-K1': 'insufficient-data', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'}

$ git status --short tests/soak docs/validation docs/releases CURRENT-STATUS.md
 M CURRENT-STATUS.md
?? docs/releases/v1.0.6.md
?? docs/validation/q5-soak-samples-run1-2026-12-16.csv
?? docs/validation/q5-soak-samples.csv
?? docs/validation/soak-gate-48h.md
?? docs/validation/v1.0.5-adb-verification-2026-12-16.json
?? docs/validation/v1.0.5-soak-run1-2026-12-16.json
?? tests/soak/
```

Per-fixture spot checks (used for the README):

```
history-pass + pulls + h2: PASS; awake 6.0; sleep 94.0; M-SLEEPCUR 47.89 mA;
  T-G1 clear, T-HW fired, T-K1/T-K1b/T-W1 insufficient-data
history-no-volt: PASS; M-AWAKE 6.0; M-SLEEPCUR/T-HW/T-K1/T-W1/T-K1b
  insufficient-data; T-G1 clear
history-sparse-volt: PASS; M-SLEEPCUR/T-HW/T-K1/T-W1/T-K1b insufficient-data;
  T-G1 clear
gauge-stall-cliff: TRIPWIRE; M-GAUGE warn (1 STALL, 3 CLIFF); T-G1 fired;
  M-SLEEPCUR/T-HW insufficient-data (1 fresh interval of 3)
history-storm: TRIPWIRE; M-AWAKE 20.0; M-DRAIN warn; T-K1 fired;
  T-W1/T-G1 clear
```

## Deviations / notes

1. **Gauge fixture kept sparse.** The task allowed either more `volt=`
   density or documenting `insufficient-data`; the fixture has no wake windows
   to create three slept intervals, so extending density alone would not reach
   the minimum. The test and README now assert the correct degradation.
2. **`history-pass.txt` still reports M-SLEEPCUR 47.89 mA / T-HW fired.** This
   is the FX1 deviation 1 (fresh readings on the next wake expose the intended
   flat gap). FX2 did not redesign the sleep gaps; the test only pins the
   tripwires the task names, and the README records the actual value.
3. **D16 is fixed in the ADB verification JSON only.** `CURRENT-STATUS.md`
   retains its operational UUID line; the task limited FX2 to the listed files.
4. **`--csv` split test uses the same file twice** as specified, so it pins the
   parser/merge path rather than a distinct charging file fixture. The v2
   no-pre-t0 test covers the missing-evidence path with a distinct end-window
   file.
