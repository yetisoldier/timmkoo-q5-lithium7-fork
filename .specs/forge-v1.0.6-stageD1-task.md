# Forge task — v1.0.6 stage D1: write `docs/validation/soak-gate-48h.md` (N4)

Write the normative, operator-facing 48-hour soak gate document at
`docs/validation/soak-gate-48h.md`. Source of truth: `.specs/bob-v1.0.6-power-soak-spec.md`.
Read ONLY these ranges of the spec (not the whole file):
- lines 327–468 (§4.1–§4.4: start state, logging, pass/fail numerics, the run-1 diagnostic)
- lines 478–553 (§5.1 tripwire table, §5.3 non-response rule, §5.5 R-INSTR/OBSERVE)
- lines 771–930 (§11 addendum: 2026-12-18 evidence table, EXP-S1 decision table, protocol
  changes, channel changes)
- line 566 (the N4 row in §6: the required content list)
Also look at the analyzer's actual CLI (`python3 tests/soak/soak_analyze.py --help`) and one real
verdict JSON (`python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt
--h2 tests/soak/fixtures/history-pass-h2.txt --out /tmp/hp.json`) so the sample JSON skeleton
matches what the tool really emits.

The document must contain (rewrite the spec's §4 into clean operator-facing prose/tables — do
not paste spec jargon verbatim except where noted):

1. Purpose and scope; the v1.0.6 stance (images identical to v1.0.5; measurement tooling only).
2. The **operator checklist** in order: charge-complete evidence (level 100 + FULL/voltage),
   `dumpsys batterystats --charged` capture, policy normalisation to 0, `batterystats reset` on
   the final charging poll (≤ 5 min before unplug), header snapshot, stop sampler, unplug at
   recorded t0, no contact for 48 h, end-window retry (one attempt per 10 min from t0+48 h to
   t0+52 h), first successful pull = history first (H1) + H2 header, two grace pulls at +30/+60
   min, recharge and P3.
3. Start-state table S-START-1..5 (exact rule IDs).
4. Logging contract: v2 CSV columns (§4.2 list), sidecars, H1/H2 artifacts, what is never
   captured, privacy-at-capture (lint before commit).
5. Classification taxonomy: PASS / FAIL-exhaustion / FAIL-stability / INVALID-<rule> / OBSERVE /
   REDACT_REQUIRED, with the precedence order; INVALID vs FAIL explained.
6. Cell-care under radio silence: bounded damage, ≤ 2 gate attempts per week, P3 post-run cell
   health, operator-sense INVALID-ABORT.
7. The tripwire table (T-K1, T-K1b, T-W1, T-HW, T-G1) as the ONLY path to firmware change.
8. Death and revival procedure: capture history BEFORE the level reaches 100 % (charge-full
   auto-reset guard).
9. The **EXP-S1 pre-gate experiment** procedure (≥ 80 % charge; legs A1 2 h / B 2 h with the
   run-1-cadence sampler as treatment / A2 2 h; single end pull with schema inventory and
   device-date readback; the decision table as operator-facing dispatch: convicted_transient /
   exonerated / persistent_contamination / inconclusive).
10. OBSERVE / R-INSTR taxonomy with the A-SILENCE rule (any CSV row, sidecar or sampler log in
    the silent window ⇒ OBSERVE, P1–P3 annulled).
11. A warning box quoting the withdrawn `/proc/uptime` sleep claim as never to be used again
    (sleep is batterystats realtime-vs-uptime only).
12. An **evidence box quoting verbatim** the 2026-12-18 awake-window table from §11.1 (idle
    5.8 %, owner-active 22.6 %, sampler 57.7 %, cliff 57.8 % with the window shapes), so no
    future operator reintroduces polling "because nothing looked wrong".
13. The requirement that a sanitized copy of the sampler script be committed with every run
    record.
14. A sample verdict JSON skeleton matching the analyzer's real output keys (`run_class`,
    `run_classes`, `p1`, `p2`, `p3`, `tripwires`, `metrics`, `history.awake` / `awake_windows`,
    `exp_s1`, `h2`, `observe_evidence`), clearly marked as a skeleton.

Cross-reference the release note `docs/releases/v1.0.6.md` (written next) and the analyzer path
`tests/soak/soak_analyze.py`. Markdown style: plain GitHub markdown, tables where useful, no
emoji. Keep it accurate — every number/threshold must match the spec and the analyzer code.

Self-check: paste `wc -l docs/validation/soak-gate-48h.md`, the section heading list
(`grep -n '^#'`), and confirm the awake-window table numbers appear verbatim.
Write `.specs/forge-v1.0.6-stageD1-report.md` (what you wrote, deviations). Touch only
`docs/validation/soak-gate-48h.md` and the report.
