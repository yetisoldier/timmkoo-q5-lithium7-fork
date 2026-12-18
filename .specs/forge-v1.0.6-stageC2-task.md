# Forge task — v1.0.6 stage C2: the pytest suite `tests/soak/test_soak_analyze.py`

Write ONE new file, `tests/soak/test_soak_analyze.py` (pytest 9 is installed; run with
`python3 -m pytest tests/soak/test_soak_analyze.py -q`). All fixtures already exist under
`tests/soak/fixtures/` (see its `README.md` for the file list, ground truth numbers and the exact
analyzer commands that produced them). Do NOT modify the analyzer or the fixtures; if a test
exposes a genuine analyzer bug, do not paper over it — record it in the report and leave the
test failing only if the spec demands it (otherwise note the deviation).

Tests to write (one function per item, names self-describing; use subprocess to invoke the CLI
via `sys.executable` or import the module — either way assert on the real verdict JSON):

1. `test_run1_replay_pin` — `docs/validation/q5-soak-samples-run1-2026-12-16.csv` ⇒ run_class
   INVALID_START, run_classes contains FAIL-exhaustion, `no_reset` true, 41 rows (14 online /
   27 offline / 0 bad), STALL plateau 7 samples, a CLIFF event 63→40, offline_from
   2026-12-17T04:29:48-0600, death estimate inside 04:10–04:25 (window class).
2. `test_pass_48h` — `pass-48h.csv` ⇒ PASS, P1/P2/P3 ok.
3. `test_invalid_start_87` — `invalid-start-87.csv` ⇒ INVALID_START.
4. `test_missing_grace` — `missing-grace.csv` ⇒ not PASS, P2 not ok.
5. `test_clock_diverge` — `clock-diverge.csv` ⇒ INVALID-CLOCK.
6. `test_storm_tripwires` — `history-storm.txt` ⇒ T-K1 fired, M-DRAIN warn (per README values).
7. `test_gauge_stall_cliff` — `gauge-stall-cliff.txt` ⇒ STALL and CLIFF annotations present,
   T-G1 fired.
8. `test_privacy_csv` — `privacy-csv.csv` ⇒ exit code 2 and run_class REDACT_REQUIRED.
9. `test_legacy9_shape` — `legacy9.csv` ⇒ PASS.
10. `test_history_pass_pulls` — `history-pass.txt` + `history-pass-pulls.csv` +
    `history-pass-h2.txt` ⇒ PASS; M-AWAKE value 6.0 ± 0.1; H2 crosscheck_ok true; per-hour
    awake table length and a couple of hour values ± 0.1 pt against the fixture ground truth
    recorded in README; T-K1b insufficient-data.
11. `test_observe_flip` — `observe-soak-row.csv` + `--sidecar-dir tests/soak/fixtures/observe-sidecars`
    ⇒ OBSERVE, P1/P2/P3 annulled (status == "annulled"), `observe_evidence` non-empty.
12. `test_exp_s1_four_outcomes` (parametrized) — the four (legs csv, history txt) pairs ⇒ the
    four verdicts `sampler_convicted_transient`, `sampler_exonerated`,
    `sampler_persistent_contamination`, `inconclusive`, with per-leg fractions ≈ 5/50/5,
    10/10/10, 5/50/50, 5/10/10 (±0.5 pt).
13. `test_history_no_volt` — `history-no-volt.txt` ⇒ M-SLEEPCUR/T-HW insufficient-data and
    nothing else degraded (T-K1 still clear etc.).
14. `test_history_privacy` — `history-contaminated.txt` ⇒ exit 2, REDACT_REQUIRED.
15. `test_garbled_rows_tolerated` — write a tiny temp CSV in `tmp_path` with a non-numeric
    level/voltage row ⇒ rows_bad ≥ 1 and no crash.
16. `test_determinism` — running the analyzer twice on `pass-48h.csv` to two temp outputs gives
    byte-identical JSON.

Guidelines: no network, no adb, no writes outside `tmp_path`; resolve paths relative to the test
file (`Path(__file__).resolve().parent`), not the cwd, so it passes from the repo root or
elsewhere. Keep the file readable, no copy-paste bloat (a small helper to run the CLI and load
its JSON).

Self-check (paste output):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m pytest tests/soak/test_soak_analyze.py -q
python3 -m pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q
```
Write `.specs/forge-v1.0.6-stageC2-report.md`: test count, output, deviations, any analyzer bug
found. Touch only `tests/soak/test_soak_analyze.py` and the report.
