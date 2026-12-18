# Karen task — v1.0.6 re-validation after FX1 + FX2

You are Karen again: independent, adversarial, read-only except `/tmp` and your report
`.specs/karen-v1.0.6-revalidation.md`. Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.

Context: your first report (`.specs/karen-v1.0.6-report.md`) returned FAIL with D1–D18. Forge
applied FX1 (analyzer: `.specs/forge-v1.0.6-fx1-report.md`) and FX2 (tests/fixtures/docs:
`.specs/forge-v1.0.6-fx2-report.md`). Hera redacted the two `.specs/forge-v1.0.6-stageA-*` files
(D4).

Do this:
1. Re-run every gate G-B1..G-B7 from §7.1 of `.specs/bob-v1.0.6-power-soak-spec.md` (same
   commands as before: pytest, run-1 replay twice for byte-stability, privacy grep over
   `docs/validation/`, doc-vs-spec audit for B4, manifest pins for B5, CURRENT-STATUS diff for
   B6, the history/EXP-S1/OBSERVE/no-volt pins for B7).
2. For EACH defect D1–D18 from your first report, state FIXED / PARTIAL / OPEN with the evidence
   (a command and its real output). Especially verify:
   - D1: real 36 h history ⇒ M-SLEEPCUR insufficient-data, T-HW insufficient-data; a sparse-volt
     fixture ⇒ insufficient-data; history-pass (dense volt) still numeric.
   - D2: no event-family tags ⇒ T-K1 insufficient-data (never clear); history-storm still fires.
   - D3: verdict JSON carries no third-party app package identifiers (run on history-pass which
     now has a synthetic app tag; expect `<app:N>` / `<uid:N>` aliases).
   - D4: `.specs/forge-v1.0.6-stageA-report.md` and `-task.md` hold no live identifiers (and
     scan the wider staged candidate set you would commit: the v1.0.6 files + CURRENT-STATUS.md).
   - D5: sustained ≥ 6 h implemented; a < 6 h burst does not fire; docs match code.
   - D6/D7: v2 no pre-t0 rows ⇒ INVALID-START-EVIDENCE; `--csv` repeatable; docs match.
   - D8: EXP-S1 test tolerance ±0.1 with real ground truth (5, 10.5, 10.5).
   - D9–D18 as applicable.
3. Check for regressions from FX1/FX2 (run-1 verdict byte-stable? fixtures regenerated
   deterministically? no new privacy leak? tests actually assert the behaviour, not tautologies?).
4. Check scope again: only `CURRENT-STATUS.md` modified among tracked files; no firmware/kernel/
   manifest/build/patches change; no D48 files; no v1.0.6 manifest.

Write `.specs/karen-v1.0.6-revalidation.md`:
- Overall verdict PASS / WARN / FAIL with one-line summary.
- Gate table G-B1..G-B7 (verdict + evidence).
- Defect closure table D1..D18 (status + evidence).
- Any NEW defects (severity, location, fix).
- Final recommendation: ready to commit/release, or what still blocks it.

Be specific with commands and real output; no claim without a run. Keep it tight.
