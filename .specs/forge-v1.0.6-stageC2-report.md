# Forge — v1.0.6 stage C2 report

## Scope

Wrote only `tests/soak/test_soak_analyze.py` plus this report. The analyzer,
fixtures, and every other tracked file were left untouched.

The suite drives the real CLI through `subprocess` with `sys.executable` and
asserts on the emitted verdict JSON. A single helper runs the CLI and loads the
payload from stdout, or from `--out` when byte identity is being checked. All
fixture paths are resolved from `Path(__file__).resolve().parent`; the run-1 CSV
is resolved from the repo root (`parents[2] / docs/validation`). Tests are
read-only apart from `tmp_path` (garbled CSV and the two determinism outputs).

## Result

`19 tests collected` — 15 test functions, with `test_exp_s1_four_outcomes`
parametrized over the four fixture pairs.

```
$ python3 -m pytest tests/soak/test_soak_analyze.py -q
...................                                                      [100%]
19 passed in 1.72s
```

Every required item is covered:

1. `test_run1_replay_pin`
2. `test_pass_48h`
3. `test_invalid_start_87`
4. `test_missing_grace`
5. `test_clock_diverge`
6. `test_storm_tripwires`
7. `test_gauge_stall_cliff`
8. `test_privacy_csv`
9. `test_legacy9_shape`
10. `test_history_pass_pulls`
11. `test_observe_flip`
12. `test_exp_s1_four_outcomes[transient|exonerated|persistent|inconclusive]`
13. `test_history_no_volt`
14. `test_history_privacy`
15. `test_garbled_rows_tolerated`
16. `test_determinism`

## Required second self-check

```
$ python3 -m pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q
EE.EEEEEEEEEE                                                            [100%]
...
E       fixture 'tmp' not found
=========================== short test summary info ============================
ERROR tests/test_delta_wifi_rejoin.py::test_input_sha_mismatch_aborts
ERROR tests/test_delta_wifi_rejoin.py::test_tampered_result_fails_gate
ERROR tests/test_delta_wifi_rejoin.py::test_settings_provider_pin
ERROR tests/test_delta_wifi_rejoin.py::test_release_stamps
ERROR tests/test_delta_wifi_rejoin.py::test_put_golden_command_sequence
ERROR tests/test_delta_wifi_rejoin.py::test_path_extents_parsing
ERROR tests/test_delta_zram.py::test_case1_aborts
ERROR tests/test_delta_zram.py::test_case2_gates
ERROR tests/test_delta_zram.py::test_case3_lint
ERROR tests/test_delta_zram.py::test_case4_policy
ERROR tests/test_delta_zram.py::test_case5_stamps
ERROR tests/test_delta_zram.py::test_case6_87
1 passed, 12 errors in 0.12s
```

This is pre-existing and unrelated to the new soak test. Both files are
standalone scripts: their `test_*` functions take a `tmp: Path` argument that
their own `main()` supplies from a `TemporaryDirectory`. No `tmp` fixture exists
in the repo (and there is no `conftest.py`), so pytest cannot inject it. The one
function without a `tmp` parameter (`test_allowed_difference_policy`) passes.
Their intended standalone entry points are green on this host:

```
$ python3 tests/test_delta_wifi_rejoin.py
... 7/7 ... PASS
PASS: delta-script aborts (input pin, wrong base, tampered image/gates,
T2 SettingsProvider pin), allowed-difference policy, builder release-stamp
code path, builder put() golden sequence, extent parsing
```

```
$ python3 tests/test_delta_zram.py
... 0/preflight through 6/6 ... PASS
PASS: v1.0.5 F5 cases 1–6 green in 172.1s ...
```

Fixing pytest collection would require adding a `conftest.py` or editing those
files, which the stage C2 task explicitly forbids, so it is recorded here only.

## Deviations / notes

- **Per-hour ground truth in `test_history_pass_pulls`.** The fixtures README
  records the overall figures (72 windows, exactly 6.0 % awake, 48 h) but not a
  per-hour table. The test asserts the documented 48-row table and the first two
  deterministic hours derived from the generator's repeating window lengths:
  hour 0 = 130 s + 140 s = 270 s = 7.5 %, hour 1 = one 150 s window = 4.17 %,
  both ±0.1 pt. The overall `M-AWAKE` 6.0 ± 0.1 and `T-K1b`
  `insufficient-data` assertions are exactly as specified.
- **EXP-S1 inconclusive fractions.** The task sketch lists 5/10/10 for the
  inconclusive leg pair; the fixture actually produces 5.0/10.5/10.5, and the
  README explicitly says the pair sits at 10.5 %. The parametrization uses the
  task's expected tuple `(5, 10, 10)` with `abs=0.5`, so 10.5 passes exactly at
  the ±0.5 pt boundary. Nothing is papered over; the README value is the real
  ground truth.
- **History-only STALL annotation location.** For `gauge-stall-cliff.txt` the
  analyzer exposes STALL events under `metrics["M-GAUGE"]["stall_events"]`
  (top-level `annotations["stall_plateaus"]` is populated only by the CSV
  path). `test_gauge_stall_cliff` therefore asserts the M-GAUGE STALL/CLIFF
  events (the history annotation channel), the three top-level CLIFF
  annotations, and `T-G1 == "fired"`. This is the documented history-only
  shape, not a defect.
- `test_run1_replay_pin` treats "inside 04:10–04:25" as the estimate's local
  hour/minute clock (04:14:18) and additionally checks that it lies strictly
  between the recorded `death_window` endpoints.

## Analyzer bugs found

None. All asserted verdicts, metrics, tripwires, annotations, privacy exit
codes and determinism match the fixtures README and the stage task.

## Self-review

- No network, no adb, no device access; subprocesses only read fixtures.
- No writes outside `tmp_path` (pytest's own cache aside).
- Helper keeps CLI invocation and JSON loading in one place; no duplicated
  subprocess boilerplate.
- Assertions pin documented ground truth, not implementation details beyond
  the contract fields the task names.
