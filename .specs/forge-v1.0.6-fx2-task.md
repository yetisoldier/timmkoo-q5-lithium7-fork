# Forge task — v1.0.6 fixes FX2: tests, fixtures and docs after FX1 + Karen's validation

FX1 is done (analyzer now 2475 lines; `T-HW`/`T-K1` are `insufficient-data` on the real history;
3 pytest failures expected: `test_gauge_stall_cliff`, `test_history_pass_pulls`,
`test_history_no_volt` — see `.specs/forge-v1.0.6-fx1-report.md`). Read
`.specs/karen-v1.0.6-report.md` Defects rows D8, D9, D11, D12, D13, D14, D16, D17, D18 and the
FX1 report first. Apply the following so the suite is green again and Karen's must-fixes +
lows are closed. Keep reasoning short; edit in place.

## Tests (`tests/soak/test_soak_analyze.py`)
- Fix the 3 FX1-broken tests to assert the CORRECT behaviour (never restore the false clears):
  - `test_history_pass_pulls`: T-K1 must be `insufficient-data` (fixture has no eventN tags),
    T-K1b `insufficient-data`, T-G1/T-W1 as produced; drop the "T-K1 clear" assertion.
  - `test_history_no_volt`: T-K1 `insufficient-data`, T-HW/M-SLEEPCUR `insufficient-data`.
  - `test_gauge_stall_cliff`: FX1's volt freshness changed M-SLEEPCUR keys — assert against the
    actual output (or extend the fixture's volt density so M-SLEEPCUR is numeric); the point of
    the test is STALL + CLIFF + T-G1.
- D8: EXP-S1 parametrised pin → `abs=0.1` and the real ground truth `(5.0, 10.5, 10.5)` for
  inconclusive (check the other three: 5/50/5, 10/10/10, 5/50/50).
- Add new tests:
  - `test_sparse_volt_insufficient`: a temp/fixture history with one `volt=` token in many lines
    ⇒ M-SLEEPCUR/T-HW `insufficient-data` (add fixture `history-sparse-volt.txt`).
  - `test_no_event_tags_k1_insufficient`: history with wake-lock tags but no `eventN` tag ⇒ T-K1
    `insufficient-data`.
  - `test_v2_no_pre_t0_rows_invalid`: pass a v2 CSV with only end-window rows (no pre-t0 charging
    rows) ⇒ `a_start` null and run class contains `INVALID-START-EVIDENCE`.
  - `test_split_csv_inputs`: `--csv pass-48h.csv --csv pass-48h.csv` (repeatable flag) yields the
    same PASS as one file.
  - `test_verdict_sanitizes_app_ids`: run the analyzer on `history-pass.txt` (add one synthetic
    third-party app tag to the fixture, e.g. `+wake_lock=u0a58:"*job*/com.example.podcast/
    androidx.work.Job"` on some line) and assert the verdict JSON contains no `com.example`
    substring, contains `<app:` and `<uid:` aliases, and is deterministic.
  - `test_ssid_regex_not_bssid`: `history-contaminated.txt` findings have exactly one ssid
    finding (no bogus one built from the BSSID text).
  - `test_sustained_6h_boundary`: a burst shorter than the sustained window does NOT fire T-K1
    (use history-storm-style fixture variant or temp file).

## Fixtures (`make_fixtures.py` + `tests/soak/fixtures/`)
- `history-storm.txt`: ensure T-K1 fires under the new ≥ 6 h sustained rule (extend the dense
  burst to ≥ 6 h), and keep T-W1/T-G1/M-DRAIN targets as documented.
- `gauge-stall-cliff.txt`: give it enough `volt=` density for ≥ 3 fresh slept intervals (or keep
  it sparse and document M-SLEEPCUR insufficient-data — but the test must pass).
- Add `history-sparse-volt.txt` (see test above) and add the synthetic app tag to
  `history-pass.txt`.
- D11: prune the three alias boundary CSVs (`exp-s1-exon.csv`, `exp-s1-persist.csv`,
  `exp-s1-incon.csv`), keeping the canonical four (`exp-s1-transient`, `-exonerated`,
  `-persistent`, `-inconclusive`). Update the README table and any test that referenced aliases.
- D18: fix `make_fixtures.py` docstring ("two contaminated fixtures: privacy-csv.csv and
  history-contaminated.txt").
- Update `fixtures/README.md` with the post-FX1 verdicts and the new fixtures (run the analyzer
  and paste real numbers; do not hand-write).

## Docs
- `docs/validation/soak-gate-48h.md`:
  - D5: T-K1/T-W1 "sustained" = the implemented ≥ 6 h rule (describe exactly what the analyzer
    does; do not claim sidecar counter corroboration the analyzer does not do; say T-K1b needs
    the kpd drop counter and is `insufficient-data` without it).
  - D6/D7: document the v2 A-START rule (charging-phase rows, else `INVALID-START-EVIDENCE`) and
    that `--csv` is repeatable so the charging CSV and the end-window CSV can be passed
    separately; make the operator checklist match.
  - D9: document the legacy CSV STALL (≥ 4 consecutive identical level+voltage samples) and
    CLIFF (pairwise ≥ 15 pt drop with ≤ 50 mV change) rules next to the history-derived rules.
  - D12: label `run_class = "TRIPWIRE"` as history-only replay convenience, not a gate class.
  - D13: label the H2 cross-check tolerance (120 s or 5 % of H2 awake) as implementation-defined
    and annotative.
- `docs/releases/v1.0.6.md` (D14): "declared identical to v1.0.5; no v1.0.6 image artifact exists
  to hash"; "measurements retained" instead of "unchanged"; soften "not a genuine hold" to the
  evidence level ("consistent with a gauge artefact; needs confirmation").
- `docs/validation/v1.0.5-adb-verification-2026-12-16.json` (D16): alias the adopted-volume UUID
  to `<adopted-volume-uuid>` (keep valid JSON, keep all measurements).
- `.specs/forge-v1.0.6-stageA-report.md` (D17): fix "13 OFFLINE rows" → 27 (the identifiers in
  this file were already redacted — do not re-introduce them).

## Verification (paste real output)
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py
python3 -m pytest tests/soak/test_soak_analyze.py -q
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id r1 --out /tmp/r1.json && python3 -c "import json;d=json.load(open('/tmp/r1.json'));print(d['run_class'],d['run_classes'])"
python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --run-id real --out /tmp/real.json && python3 -c "import json;print(json.load(open('/tmp/real.json'))['tripwires'])"
git status --short tests/soak docs/validation docs/releases CURRENT-STATUS.md
```
Expected: all pytest green (≥ 23 tests), run-1 unchanged, real-history tripwires all
`insufficient-data` except T-G1 (as produced).

Write `.specs/forge-v1.0.6-fx2-report.md` with test count, outputs, deviations. Touch only the
files listed above + the report.
