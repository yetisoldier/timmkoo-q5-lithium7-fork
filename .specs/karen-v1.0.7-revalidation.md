# Karen revalidation — v1.0.7 fixes commit 3daf409 (M1, L1, I1, I2)

**Karen — 2026-12-20.** Focused revalidation of `3daf409` ("v1.0.7 validation
fixes: D7 CLI guard, L1 death-slice token fallback, I1 §9.6 wording, I2
sampler adb guard") against my `.specs/karen-v1.0.7-report.md` findings and
Forge's appended "Validation fixes" section. Read-only: probes ran in the
gitignored `.karen/` (new worktree `v107-fixes` @ 3daf409 for unfixes;
`.karen/probes/` for outputs); no repo source, test, doc or fixture file was
modified. Suite command: `env -u PYTHONPATH python3 -m pytest tests/soak -q`.

---

## Verdict

**PASS — cleared for Quill.** All four fixes are implemented as described,
each pinned by a surgical new test (every unfix flips exactly its one test,
52 green), the real run-2 verdict is byte-identical to the pre-fix build on
identical inputs, and the six-file diff contains nothing outside the four
fixes and the report. No Critical/High/Medium defect remains. One new
informational note (I2b, non-executable-adb edge) and the previously flagged
Quill release-gate condition (TEST label) are carried below; neither blocks.

Overall risk: **Low.** Confidence: **High.**

---

## Evidence table

| # | Check | Expected | Observed | Status |
|---|---|---|---|---|
| R1 | Suite at HEAD | 53 passed | 53 passed in 5.23 s (50 + 3 new pins) | PASS |
| R2 | M1: `--exp-s1` × `--death-procedure` / `--late-contact` / `--revival` (complete revival arg set each) | exit 1, error, no verdict | all three exit 1, one-rule guard message on stderr, stdout empty | PASS |
| R3 | M1: guard ordering | guard fires before older checks/dispatch | incomplete combos (`--exp-s1 --death-procedure` alone; `--exp-s1 --revival <file>` w/o legs) get the guard message; legitimate `--exp-s1 --legs` still exit 0 (mode exp-s1); pre-existing legs-pairing / mutual-exclusion / orphan-revival / revival-requires checks intact | PASS |
| R4 | M1: new test pins it | unfix → red | guard deleted in `v107-fixes`: exactly `test_exp_s1_conflicts_with_revival_mode` red, 52 green; CLI probe reproduces my exact prior defect — **exit 0, `"mode": "exp-s1"`, verdict `sampler_exonerated`, no death block** | PASS |
| R5 | M1: D7 row corrected in Forge report | amendment trail | D7 row rewritten with "Corrected 2026-12-20 (Karen's validation round 2, her M1)" trail naming the original gap | PASS |
| R6 | L1: token fallback on real artifacts (my E26 input, control record stripped) | slice at `stats=0:"shutdown"` event | 450 events (was 497), span 188400.936, awake 1338.5 (was 1429.0), M-SLEEP 99.29, 182 windows, crosscheck delta **−44.0** (was 46.5), class FAIL-exhaustion band 0-5, slice note `sliced at +188400.9 s on the stats=0:"shutdown" event; 47 post-revival event(s) excluded`, `termination: null`, `shutdown_offset_s: null` (honest) | PASS |
| R7 | L1: real run-2 verdict unchanged (control record intact) | byte-identical to pre-fix | committed-set invocation (charging CSV only): **byte-identical** ce10463 vs 3daf409, md5 `5821ddce01b00402943015bc0600c3d0` (matches Forge's claim); both-live-CSVs M4-shape invocation also byte-identical; repeat run byte-identical (determinism). Values vs prior report: FAIL-exhaustion, band 0-5, awake 1338.5 s, 450 events, delta −44.0, T-G1 clear — all reproduced | PASS |
| R8 | L1: new test pins it | unfix → red | fallback removed in `v107-fixes`: exactly `test_death_slice_falls_back_to_shutdown_event` red (`assert 157 == 148`), 52 green; real-artifact probe reproduces the polluted values (497 / 1429.0 / 46.5) | PASS |
| R9 | L1: degenerate case (neither record nor token) | honest, no slice | history left whole (496 events), `termination: null`, `shutdown_offset_s: null`, D1a classification intact, no crash | PASS |
| R10 | I1: gate §9.6 wording | covers D1d + §9.3 pointer | "…`FAIL-stability` (> 20 % — D1c with a boot discontinuity, **D1d without one**, where the reason line records the conflict and escalates) **per the normative §9.3 table (D1a–D1e)**" — matches the D1d table row and the code (my prior E12 21 % probe); only §9.6 changed in the gate doc | PASS |
| R11 | I2: sampler missing adb | exit 1, clean message, no traceback, no row | exit 1; one line: `pull_v2.py: adb binary not found: <ADB> (device destination <DEV>; set ADB and Q5_ADB_DEV in the environment); no row written`; no traceback; no CSV written | PASS |
| R12 | I2: new test pins it | unfix → red | try/except removed in `v107-fixes`: exactly `test_sampler_missing_adb_clean_error` red (traceback present, message absent), 52 green | PASS |
| R13 | Six-file diff scope | nothing outside the four fixes + report | hunk-by-hunk review + AST: analyzer changes only `analyze_history` (slice_source param/note) + `main()` (guard + fallback) + new `_shutdown_token_offset`/token constant; `evaluate()` AST-identical, nothing removed; test diffs purely additive (0 deleted lines); pull_v2 only the connect guard; gate doc only §9.6; Forge report only the D7 row + appended section | PASS |
| R14 | Privacy lint on the six changed files | no new findings | 0 new findings (pre-existing only: D3 version strings, code-identifier dotted-token false positives, reserved-range lint bait) | PASS |
| R15 | Fixtures/artifacts/manifests untouched | no regeneration | numstat: only the six files; `manifests/`, `patches/`, `tests/soak/fixtures/`, committed run-2 artifacts all untouched | PASS |

---

## Notes

- **Input drift, not code drift (R7):** my prior baselines recorded 7 CSV rows;
  today's both-CSVs invocation sees 8 — the live `post-recharge.csv` gained
  Hera's 5th P3 row at 21:44 (12 % at 21:44:31, recharge in progress). The
  row-count delta is identical across the pre-fix and post-fix builds
  (byte-identical outputs on identical inputs); the death-side values the
  task pins are unaffected. D9 closure remains pending on the ≥ 90 % row.
- **I2b (new, informational):** the I2 guard catches `FileNotFoundError`
  only. A present-but-non-executable `ADB` path raises `PermissionError` and
  still surfaces a raw traceback — exit 1, no CSV row written, path named in
  the traceback, so no data-integrity risk; cosmetic only. Catching `OSError`
  (or adding `PermissionError`) would close it. Not blocking; same defect
  class, rarer shape.
- **Quill release-gate condition (carried from my prior report, unchanged,
  out of this commit's scope):** `docs/releases/v1.0.7.md` still carries the
  "Experimental Prerelease / TEST build" label and the README still presents
  v1.0.5 as the prerelease. Per
  `.specs/hermes-decision-2026-12-20-soak-accepted-release.md`, Quill must
  update the label/README and add Eric's 2026-12-20 owner-acceptance fact
  alongside — never rewriting — the formal `FAIL-exhaustion` verdict, and
  state plainly that the second-network rejoin test is still not claimed.

---

## Release recommendation

**Cleared for Quill** (with the carried release-gate condition above).
M1, L1, I1 and I2 are fixed, pinned and regression-free; the D7 report row is
corrected with the amendment trail; the real run-2 verdict is unchanged and
deterministic; the privacy gates hold. Nothing in this commit blocks the
run-2 closure or the release.

---

*Validated by Karen, 2026-12-20. Probes reproducible from `.karen/probes/`
(`verdict-tokenfb-r2.json`, `verdict-committed-set-fixes.json`,
`verdict-run2both-{prefix,fixes}.json`, `verdict-degenerate.json`) and the
`v107-fixes` worktree (restored to HEAD, 53 passed, clean diff). No repo
file was modified by this validation.*
