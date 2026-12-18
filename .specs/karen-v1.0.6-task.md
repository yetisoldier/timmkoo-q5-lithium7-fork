# Karen task — v1.0.6 validation (G-B1..G-B7) of the soak tooling release

You are Karen: independent, adversarial validation. You may read anything and run commands, but
do NOT edit any repo file except your report `.specs/karen-v1.0.6-report.md` and scratch files
under `/tmp`. Do not use adb, the device, or the network.

Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork` (run everything from there).

Read first:
- `.specs/bob-v1.0.6-power-soak-spec.md` §7.1 (lines 612–625: gates G-B1..G-B7) and §7.4
  (acceptance criteria); §6 (lines 554–611) for the deliverables list; §11.6 for the deltas.
- `.specs/forge-v1.0.6-stageA-report.md`, `stageB1`, `stageB2`, `stageB3`, `stageB4`, `stageC1a`,
  `stageC1b`, `stageC1c`, `stageC2`, `stageD1`, `stageD2` reports for the deviations Forge
  declared.

Deliverables under review (v1.0.6 = tooling and docs only; boot/system/logo images byte-identical
to v1.0.5):
- `tests/soak/soak_analyze.py`, `tests/soak/test_soak_analyze.py`, `tests/soak/make_fixtures.py`,
  `tests/soak/fixtures/*`
- `docs/validation/soak-gate-48h.md`
- `docs/releases/v1.0.6.md`
- `CURRENT-STATUS.md` (E6 edit)
- redacted `docs/validation/*.csv` / `*.json` (E1–E4)

## Gates you must replay and report on (one row each: PASS / WARN / FAIL + evidence)

- G-B1: `python3 -m pytest tests/soak/test_soak_analyze.py -q` green incl. run-1 replay pin; also
  run the broader existing tests you can (`tests/test_delta_wifi_rejoin.py`,
  `tests/test_delta_zram.py`) to show nothing broke.
- G-B2: analyzer on the redacted run-1 CSV reproduces §6's findings (14 online rows, 7-sample
  STALL plateau, CLIFF at 63→40, OFFLINE from 04:29:48, death inside 04:10–04:25,
  INVALID_START + FAIL-exhaustion, no_reset) and is byte-stable across two consecutive runs.
- G-B3: privacy grep over `docs/validation/` shows only placeholder/alias forms; contaminated
  fixtures are flagged (REDACT_REQUIRED, exit 2).
- G-B4: `docs/validation/soak-gate-48h.md` reviewed against §4: every S-START row, CSV column,
  tolerance and classification present and value-identical to the spec; the 2026-12-18 awake
  table quoted verbatim; withdrawn /proc/uptime claim quoted as a warning.
- G-B5: `docs/releases/v1.0.6.md` states image identity with v1.0.5, carries the pins copied
  from `manifests/release-v1.0.5.json` (verify programmatically), TEST status explicit, no
  invented hashes.
- G-B6: `CURRENT-STATUS.md` diff is exactly the E6 block insertion plus the one stale-line
  rewrite; all prior content intact.
- G-B7: history + EXP-S1 pins: per-leg and whole-run awake fractions to ±0.1 pt vs fixture
  ground truth; the four EXP-S1 fixtures verdict matches their labels; OBSERVE fixture is
  classified by A-SILENCE with no human input; the no-volt fixture yields insufficient-data on
  M-SLEEPCUR/T-HW and nothing else degrades.

## Adversarial checks beyond the gates (judge these honestly)

1. Forge introduced behaviours not in the spec enum: a history-only `run_class = "TRIPWIRE"`
   when a tripwire fires; CLIFF runs split at a 15-min step gap; EXP-S1 checks exonerated before
   the 3× band; v2 A-START uses charging-phase rows; T-HW "clear" on a volt trace that only logs
   on change (M-SLEEPCUR implied 0.0 mA) — is that defensible or should it be insufficient-data
   per RK-9? Also check the H2 tolerance implementation (120 s or 5 %) against the spec's
   "|wallΔ − realtime| ≤ 5 min" rule.
2. Duplicate fixture files (`exp-s1-exon.csv` vs `exp-s1-exonerated.csv` etc.): is the fixture
   set clean, or do duplicates need pruning?
3. Any privacy leakage in committed fixtures/docs/tests (grep for MAC/IPv4/SSID patterns over
   tests/soak, docs/validation, docs/releases, CURRENT-STATUS.md) — allowlist only
   `home-net`, `aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`, `<device>`, `<device-hostname>`.
4. Is anything in the analyzer or docs a factual overreach (claiming things unverified), or a
   spec contradiction a future operator would trip on?
5. Test quality: does the suite actually assert the pins (not tautologies), and would a broken
   analyzer fail it?
6. Is there any change to firmware, kernel, manifests or scripts outside scope (spec §8 — what
   must not change)?

Write `.specs/karen-v1.0.6-report.md`:
- Overall verdict: PASS / WARN / FAIL, one-line summary.
- Gate table G-B1..G-B7 with PASS/WARN/FAIL + evidence line each.
- Defects list: severity (Critical/High/Medium/Low), what, where (file:line), why, fix.
- Adversarial findings numbered, each with a judgement.
- What must change before the commit/release (must-fix vs nice-to-have).

Be specific with commands and their real output. Do not claim a gate passed without running the
command. Keep the report tight (no fluff).
