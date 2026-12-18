# Forge report — v1.0.6 stage C1a: CSV-shape fixtures

## What was created

- `tests/soak/make_fixtures.py` — deterministic generator (fixed `t0` =
  `2026-12-02T00:00:00-0600`, no random source, no wall clock) for the seven
  CSV-shape fixtures plus the OBSERVE sidecars and `fixtures/README.md`. Running
  the script twice produces byte-identical files (verified with `sha256sum`).
- `tests/soak/fixtures/README.md` — generated table with each fixture's
  purpose, actual analyzer verdict (`run_class` / `run_classes`, P rows,
  tripwires) and the N2 test it feeds.
- Fixtures (≤ 120 rows each, timestamps in `-0600`):
  - `pass-48h.csv`
  - `invalid-start-87.csv`
  - `missing-grace.csv`
  - `clock-diverge.csv`
  - `privacy-csv.csv`
  - `legacy9.csv`
  - `observe-soak-row.csv` + `observe-sidecars/run-header.json` +
    `observe-sidecars/1796364000.txt`
- No pytest tests, history fixtures or EXP-S1 fixtures were written; only
  `tests/soak/` and this report were touched.

## Verdicts (actual analyzer output)

| fixture | run_class | run_classes | P1 | P2 | P3 | tripwires |
|---|---|---|---|---|---|---|
| `pass-48h.csv` | PASS | PASS | pass, span 172800 s / wall 172800 s, clock pass | pass, 2 pulls (174600, 176400 s) | pass, 96 % | all `insufficient-data` |
| `invalid-start-87.csv` | INVALID_START | INVALID_START | pass | pass | pass, 96 % | all `insufficient-data` |
| `missing-grace.csv` | FAIL-stability | FAIL-stability | pass | fail, 0 of 2 | pass, 96 % | all `insufficient-data` |
| `clock-diverge.csv` | INVALID-CLOCK | INVALID-CLOCK | invalid, divergence −900 s | not-evaluated | pass, 96 % | all `insufficient-data` |
| `privacy-csv.csv` | REDACT_REQUIRED (exit 2) | REDACT_REQUIRED | not evaluated | not evaluated | not evaluated | all `insufficient-data`; no rules run |
| `legacy9.csv` | PASS | PASS | pass, span 180000 s | pass, 4 samples at/after 48 h | pass, 96 % | all `insufficient-data` |
| `observe-soak-row.csv` | OBSERVE | OBSERVE | annulled | annulled | annulled | all `insufficient-data` |

OBSERVE evidence: one `csv_row` at `2026-12-03T00:00:00-0600` (t0+86400 s),
strictly inside `(t0, t0+172800)`; `t0_source` is `run-header`; A-SILENCE is
`violated`. The end-window sidecar sits at t0+172800 s and adds no evidence.

## Deviations

- **`clock-diverge.csv` uses realtime 900 s ahead of wall, not behind.** The
  task requested a ~15 min lag, but the analyzer classifies a behind-wall
  realtime with no spanning history as the death signature
  (`clock_check=death-signature` → `FAIL-exhaustion`). A CSV-only INVALID-CLOCK
  needs the non-death direction, i.e. `(wall − realtime) < −300 s`; the fixture
  therefore reads realtime 900 s ahead while still growing. The analyzer then
  reports `clock_check=invalid`, `divergence_s=-900`, `run_class=INVALID-CLOCK`.
  This is documented in `fixtures/README.md`.
- The v2 A-START rule anchors on the charging-phase maximum before t0, not on
  the first discharging row's level. `invalid-start-87.csv` therefore keeps the
  charging phase at 87 % as well as the first discharging row at 87 %, which
  produces the intended `INVALID_START` (`a_start=false`, anchor 87 %).
- `sampler_note` on the last charging row is the single cell
  `reset-performed;header-written` (one CSV field, both required notes).
- `observe-soak-row.csv` keeps both grace pulls and adds the single soak row;
  an earlier draft replaced a grace pull, which left `FAIL-stability` in
  `run_classes` alongside OBSERVE. The final fixture yields `[OBSERVE]` only.

## Self-check output

```
pass-48h rc=0 PASS ['PASS']
invalid-start-87 rc=0 INVALID_START ['INVALID_START']
missing-grace rc=0 FAIL-stability ['FAIL-stability']
clock-diverge rc=0 INVALID-CLOCK ['INVALID-CLOCK']
privacy-csv rc=2 REDACT_REQUIRED ['REDACT_REQUIRED']
legacy9 rc=0 PASS ['PASS']
observe-soak-row rc=0 OBSERVE ['OBSERVE']
```

## Notes for stage C2

- The README maps fixtures to the N2 test numbering in the power-soak spec:
  (2) full PASS, (3) invalid start / missing grace / clock divergence,
  (6) privacy lint, (7) 9-column legacy shape, (9) OBSERVE / A-SILENCE.
- Regenerate everything with `python3 tests/soak/make_fixtures.py`; the script
  also rewrites `fixtures/README.md` from its embedded, measured verdict table.
