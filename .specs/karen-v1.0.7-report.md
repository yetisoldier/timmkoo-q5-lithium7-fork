# Karen validation report — v1.0.7 soak-gate tooling repair

**Karen — 2026-12-20.** Independent validation of the v1.0.7 tooling repair
(commits `1b9cdc1` M1, `61e5d5e` M2, `c73a12a` M3, `e88b277` M4, `4772cf9`
M5, `ce10463` report fix) against `.specs/bob-v1.0.7-run2-tooling-spec.md`
(§5–§7, §9–§15) and `.specs/forge-v1.0.7-run2-tooling-report.md` (D1–D9).
Read-only: every probe ran in git worktrees under the gitignored `.karen/`
(`v107-base` @ 5aebed1, `v107-head` @ ce10463) or in `.karen/probes/`; no
source, test, doc or fixture file in the repo was modified. Suite command
throughout: `env -u PYTHONPATH python3 -m pytest tests/soak -q`.

---

## Executive summary

Overall status: **WARN**

Overall risk: **Medium**

Confidence: **High**

The v1.0.7 analyzer, canonical sampler, revival mode, fixtures, gate
amendment and run-2 closure prep are functionally correct on every documented
path: all 50 tests pass with the 29 pre-existing pins untouched and
`evaluate()`/thresholds AST-identical to the pre-M1 baseline; all five
reported defects are genuinely pinned (each unfix goes red in a scratch
worktree, reproducing the exact recorded corruption values); the real run-2
artifacts reproduce the §5.6 death verdict field-for-field and byte-identically
on repeat; the privacy gates hold (raw captures stay out; the committed set is
lint-clean except the D3 precedent-backed version strings); the gate doc
amendment matches the analyzer's actual behaviour; and no document claims the
48 h gate passed.

One Medium defect: **Forge report deviation D7 is not implemented as
described.** It claims `--death-procedure/--late-contact` combined with
`--exp-s1`/`--legs` exits 1; in reality the `--exp-s1` half **silently drops
the revival mode and runs EXP-S1** (exit 0, EXP-S1 verdict emitted — the exact
"silently drop one mode" failure D7 says it prevents). Only the
`--legs`-without-`--exp-s1` half exits 1, via a pre-existing check. One Low
defect (no slice fallback when the `SHUTDOWN` control record is absent but a
`stats=0:"shutdown"` event exists — post-revival events then pollute the
metrics) and two informational notes complete the findings. None of these
affect any verdict the documented invocations produce.

Release-gate condition for Quill (not a Forge defect): per
`.specs/hermes-decision-2026-12-20-soak-accepted-release.md`, Eric accepted the
soak and ordered the release on 2026-12-20; `docs/releases/v1.0.7.md` still
carries the "Experimental Prerelease / TEST build" label because that decision
landed after Forge started. Quill must update the label (and README line) and
add the owner-acceptance fact alongside — never rewriting — the formal
`FAIL-exhaustion` verdict.

---

## Evidence table

| # | Check (source) | Expected | Observed | Status |
|---|---|---|---|---|
| E1 | Full suite at HEAD (§13) | 50 passed | 50 passed in 4.79 s | PASS |
| E2 | Pre-existing suite at pre-M1 5aebed1 (§13) | 29 passed untouched | 29 passed; test-file diff vs HEAD purely additive (1 import line extended, 0 test bodies changed) | PASS |
| E3 | `evaluate()` + thresholds unchanged (§13) | AST-identical | `evaluate()` AST-identical; 0 constants changed/removed, 10 added (all new revival/grammar constants) | PASS |
| E4 | Defect 1 pin: buggy local `secs()` reintroduced in sampler | `test_pull_v2.py` red | 3/3 red; reproduces 245340.0 (realtime) and 56940 (949 min) — the exact recorded corruptions | PASS |
| E5 | Defect 2 pin: clause split reverted to `;`-only | comma pins red | 10 red incl. `test_parse_h2_comma_separator` (uptime 189783.495 — both clauses summed) | PASS |
| E6 | Defect 3 pin: `awake = realtime − uptime` restored | awake pins red | 5 red incl. `test_h2_awake_is_uptime` (187018.403) + corrected-convention pin | PASS |
| E7 | Defect 4a pin: `_on_battery_row` filter removed from v2 P1 | INVALID-CLOCK returns | 1 red: `test_charging_rows_excluded_from_p1` fails on `'INVALID-CLOCK' not in ['INVALID-CLOCK']` | PASS |
| E8 | §9.3 classification pin: D1a sabotaged to FAIL-stability | run2-shape pin red | 1 red: `test_death_procedure_run2_shape` | PASS |
| E9 | Death-slice pin: slice disabled in death mode | slice pins red | 3 red: run2-shape, slice-at-shutdown, multi-boot | PASS |
| E10 | Real-artifact death verdict (§5.6/§12) | FAIL-exhaustion, band 0-5, span 188400.949, awake 1338.5/182, M-SLEEP 99.29, delta −44.0 true, 450 events, T-G1 clear | every value reproduced exactly (`.karen/verdict-run2.json`) | PASS |
| E11 | Determinism on real artifacts | byte-identical repeats | `cmp` clean across two runs | PASS |
| E12 | Boundary revival levels 5/6/20/21 | D1a/D1b/D1b/D1d per §5.6 | 5→FAIL-exhaustion "0-5"; 6→FAIL-exhaustion "5-20"+escalation; 20→"5-20"+escalation; 21→FAIL-stability "20-100"+conflict | PASS |
| E13 | Missing/unreadable revival level | D1e fallback | no-level/empty/garbage → FAIL-exhaustion "unknown" (tail 000/SHUTDOWN); no-SHUTDOWN+nonzero-tail → INCOMPLETE | PASS |
| E14 | Late-contact branch (§9.5) | PASS/FAIL-stability/INCOMPLETE per P1/P2 | fixture PASS; no-anchor → INCOMPLETE (D6); auto-reset drop >600 s annuls advancement, PASS with reason | PASS |
| E15 | OBSERVE flip in revival mode (§13) | planted inside-window row → OBSERVE | OBSERVE, P1–P3 annulled, death class retained in run_classes | PASS |
| E16 | Corrupt/absent inputs | graceful, never crash | absent file → exit 1 + message; corrupt CSV rows tolerated (rows_bad 1); empty H2 → evidence falls back to history-tail-offset; no-RESET:TIME → t0 fallback + reason | PASS |
| E17 | CLI validation (§5.5) | exit 1 on misuse | 5 documented cases + conflicting flags + orphan revival all exit 1; **but `--death-procedure/--exp-s1/--legs/--revival/--history` → exit 0, EXP-S1 runs, revival mode dropped** | **FAIL (M1)** |
| E18 | Privacy: committed run-2 artifacts | lint clean | 5/6 clean; run-header.json flags only `v1.0.5`/`v1.0.6` version strings — identical to the accepted run-1 record (D3 precedent confirmed) | PASS |
| E19 | Privacy: raw captures uncommitted | none committed | `git ls-files`: no q5-soak-run2/death-revival path; committed H1/H2/battery == sanitized copies; raw H1 carries u0a20/org.mokee.lawnchair etc., sanitized uses `<uid-N>`/`<app-N>`; attempt log aliases device to `<device>:5555` (24×) | PASS |
| E20 | Privacy: fixture packs + §4.4 grep | clean | 11/11 fixture files lint-clean; §4.4 grep over docs/validation hits only the run-1 CSV's pre-existing allow-listed placeholders | PASS |
| E21 | Gate doc §7 amendment vs analyzer | bands/classes/presence/budget match | §9.3 D-table == code (E12); §9.4 operator-presence + §7 ≤2 attempts/week unchanged (no diff lines); §9.5 == late-contact code; §14.1 skeleton == emitted JSON field-for-field; §15 invocation runs | PASS |
| E22 | Docs accuracy | no false PASS claim | v1.0.7.md matrix: "❌ Failed… Still no PASS"; run-2 record: FAIL-exhaustion with annotative survival; CURRENT-STATUS consistent; image pins == manifest verbatim | PASS |
| E23 | Scope: no firmware/image/manifest change | `git diff manifests/ patches/` empty | 0 lines; apps/build/out untouched | PASS |
| E24 | Fixture regeneration idempotent | no diff after regen | `make_fixtures.py` in scratch worktree → zero diff | PASS |
| E25 | Sampler = run-2 sanitized copy, repaired | contract unchanged | diff vs `sampler-script.sanitized.py`: docstring/env/shim/grammar-import only; local parser deleted; CSV 14-column contract identical; direct execution from any CWD works (usage, exit 1, no adb call) | PASS |
| E26 | Token fallback edge (§13): SHUTDOWN record absent, `stats=0:"shutdown"` event present | graceful | classification correct (D1a from level) but **no slice**: 497 events, awake 1429.0 (vs 1338.5), M-SLEEP 99.24, crosscheck 46.5 | **WARN (L1)** |
| E27 | Deviations D1–D9 | each acceptable | D1–D6, D8, D9 verified acceptable; **D7 not implemented as described** (E17) | **FAIL (M1)** |


---

## Per-item proofs

### P1 — Pre-existing suite untouched (E1–E3)

- Baseline worktree `.karen/v107-base` @ `5aebed1` (pre-M1): 29 collected, 29
  passed. HEAD: 50 passed (29 pre-existing + 7 M1 + 3 M2 + 1 M3 + 10 M4).
- `git diff 5aebed1..HEAD -- tests/soak/test_soak_analyze.py`: the only
  non-appended change is `from datetime import datetime` →
  `from datetime import datetime, timedelta, timezone` plus a `sys.path`
  shim + `import soak_analyze` for the unit-level pins. Zero pre-existing test
  bodies modified; all new tests appended after `test_determinism`.
- AST comparison of `tests/soak/soak_analyze.py` (5aebed1 vs HEAD):
  `evaluate()` **AST-identical**; constants: 0 changed, 0 removed, 10 added
  (`_H2_CLAUSE_SPLIT_RE`, `_HISTORY_{SHUTDOWN,START,TIME_MARK}_RE`,
  `_ON_BATTERY_STATUSES`, `EXHAUSTION_BAND_MAX_PCT`, `STABILITY_BAND_MIN_PCT`,
  `CHARGE_RESET_DROP_S`, `LATE_CONTACT_SLACK_S`, `_REVIVAL_INT_FIELDS`).
  Changed functions are exactly the spec's §5.1–§5.6 set: `parse_h2`,
  `h2_report`, `parse_history`, `analyze_history`, `evaluate_v2`,
  `_v2_grace_row`, `build_parser`, `main`. `evaluate_silence`, `privacy_lint`,
  `run_exp_s1`, `parse_leg_boundaries`, `_exp_verdict`,
  `evaluate_history_only` untouched. Thresholds/tolerances (120 s/5 %, 99 %,
  90 %, 300 s, 600 s, ±10 min, 172800 s) all unchanged.

### P2 — Defect pinning (E4–E9): each unfix goes red in `.karen/v107-head`

Method: restore the HEAD blob via python write, apply one surgical unfix,
run the suite, restore. Never `git checkout`/`sed` in the main tree.

| Unfix | Red tests | Reproduced corruption |
|---|---|---|
| 1 — reintroduce the run-2 local `secs()` `(d\|h\|m\|s\|ms)` in `pull_v2.py` | all 3 sampler pins | `949ms` → 56940 s (949 min); real line → realtime 245340.0 — the exact value recorded in the run-2 post-recharge row |
| 2 — `_H2_CLAUSE_SPLIT_RE` back to `";"` | 10 (incl. 1 pre-existing `test_history_pass_pulls`, expected: the M1 fixture flip is comma-shaped) | uptime 189783.495 s — both clauses summed, the exact spec §2.1 broken output |
| 3 — `awake = realtime − uptime` restored | 5 | `h2_awake_s` 187018.403 (deep-sleep share) instead of 1382.546 |
| 4 — `and _on_battery_row(sample)` removed from v2 P1 candidacy | 1 (surgical) | `INVALID-CLOCK` reappears from the charging row — the run-2 defect verbatim |
| 5 — D1a band misclassified as FAIL-stability | 1 (surgical) | `test_death_procedure_run2_shape` red |
| 5b — death-mode slice disabled | 3 | run2-shape, slice-at-shutdown, multi-boot red |

All five reported defects are genuinely pinned; the pins are surgical (unfixes
4/5 flip exactly one test) and the defect-1/2 pins reproduce the exact
recorded corruption numbers.

### P3 — Real-artifact verification (E10–E11)

Invocation (M4 shape) over `/home/yetisoldier/q5-soak-run2/` (both CSVs,
sanitized H1/H2/battery, `--death-procedure`, no sidecar dir — matching the
committed §10 record):

- `run_class` FAIL-exhaustion; `p1` {span 188400.949, evidence
  "revived-h2-realtime", clock_check "not-evaluated" + detail}; `p2`
  not-evaluated (0 live pulls); `p3` not-evaluated (≥90 % row pending).
- `death` {level 2, voltage 3556, band "0-5", classification
  FAIL-exhaustion, survived_required_s true, duration_evidence_s 188400.949,
  terminal {tail 188400.936/000 → 19:29:49-0600; SHUTDOWN 188400.944;
  revival START 188400.975 → 21:00:15-0600}}; `annotations.death_window`
  [19:29:49, 21:00:15].
- Sliced history: 450 events (497 − 47), span 188400.936, awake 1338.5 s over
  **182 windows** (0.71 %), M-SLEEP **99.29**; slice note "47 post-revival
  event(s) excluded".
- H2 cross-check: h1_awake 1338.5 vs uptime 1382.546 → **delta −44.0,
  crosscheck_ok true** (first real-artifact pass); h2_asleep 187018.403.
- Tripwires: T-G1 clear; T-K1/T-K1b/T-W1/T-HW insufficient-data.
- Two runs → `cmp` byte-identical. The committed artifact set
  (`docs/validation/v1.0.5-soak-run2-2026-12-20-*`) reproduces the same
  verdict identically (only the `h2.path` string differs, as it must).

### P4 — Adversarial probes (E12–E17)

- **Boundaries** (real artifacts, revival level edited): 5 % → D1a "0-5";
  6 % → D1b "5-20" + escalation reason; 20 % → D1b "5-20" + escalation;
  21 % → D1d "20-100" FAIL-stability + conflict escalation (real history has
  SHUTDOWN-before-START, so no discontinuity). Matches §5.6/§9.3 exactly.
- **D1e**: level line removed / empty dump / garbage dump → FAIL-exhaustion
  "unknown" with the degraded reason (tail 000 + SHUTDOWN record). With the
  SHUTDOWN record also stripped and a nonzero tail → **INCOMPLETE** (clean
  probe on the death pack). Precedence: INVALID-START-EVIDENCE (from a
  no-pre-t0-rows shape) correctly outranks the §9 class; both classes listed.
- **Late-contact**: fixture pack → PASS (frozen-realtime pulls at +30/+60);
  no post-soak anchor → INCOMPLETE with reasons (D6 verified); a >600 s
  realtime drop between pulls → auto-reset annulment reason, P2 still pass.
  Misattested `--late-contact` on the real run-2 artifacts (device actually
  dead) yields FAIL-stability (P2 1/2) — conservative, no PASS path.
- **OBSERVE**: a row planted at t0+24 h (epoch verified against the fixture
  sidecar t0) + `--sidecar-dir` → silence violated → OBSERVE, P1–P3 annulled,
  death classification retained in `run_classes`.
- **Corrupt/absent inputs**: absent `--history`/`--revival` file → exit 1 +
  message; garbage CSV rows tolerated (`rows_bad` 1, verdict unchanged);
  empty H2 → P1 evidence "history-tail-offset" (span 188400.936), h2 block
  null, crosscheck None; history without RESET:TIME → t0 falls back (None
  here), reason "RESET:TIME missing or malformed", class
  INVALID-START-EVIDENCE with FAIL-exhaustion appended.
- **Grammar edges**: CRLF, bare `ms`, `0s`, hour-only clauses, leading
  whitespace, missing uptime clause (→ None), screen-off-only (→ None, None),
  extra clauses — all correct.
- **CLI validation**: the five documented exit-1 cases, conflicting mode
  flags, and orphan `--revival` all exit 1. **But** (defect M1, below)
  `--exp-s1` combined with a complete revival arg set silently runs EXP-S1.

### P5 — Privacy (E18–E20)

- Analyzer lint over all six committed run-2 artifacts: 5 clean; the
  run-header.json's only findings are the bare version strings `v1.0.5` /
  `v1.0.6` — the committed run-1 record carries the same shape
  (`v1.0.5`/`v1.0.6`/`v1.0.6_resolution`), confirming D3's precedent claim.
- Raw captures stay out: `git ls-files` shows no `q5-soak-run2`/`death-revival`
  path (only the synthetic `tests/soak/fixtures/death-revival-*` pack, which
  lints clean). The committed H1/H2/battery files are byte-identical to the
  sanitized copies; the raw H1 contains real identifiers
  (`u0a20:"org.mokee.lawnchair"`, `u0a60:"com.apple.android.music/…"`) that
  the sanitized version aliases to `<uid-N>`/`<app-N>`. The committed attempt
  log aliases the device 24× to `<device>:5555` and carries no IPv4 (the raw
  log's `192.168.1.57` is absent).
- §4.4 grep over `docs/validation/`: only the run-1 CSV's pre-existing
  allow-listed placeholders (`aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`,
  `home-net`) — exactly as the Forge report states. The §15 invocation
  against the **raw** sidecar dir correctly exits 2 REDACT_REQUIRED (real
  `com.apple.android.music` / `com.google.android.gms…` tokens) — the lint
  gate demonstrably fires on unsanitized input.
- Fixture packs (11 files) lint clean; the lint-bait tokens in
  `make_fixtures.py`/fixtures README are reserved-range synthetics
  (TEST-NET-3 `203.0.113.9`, `de:ad:be:ef:12:34`, `cafe-guest`) used to test
  the lint itself.

### P6 — Gate doc amendment vs analyzer behaviour (E21)

- §9.3 D1a–D1e table is normative and matches the code branch-for-branch
  (verified by the E12 boundary probes and the E13 fallback probes).
- §9.4: operator presence at the hard stop ("minutes, not hours"), the
  policy=0 recorded-but-not-holding statement, the no-further-keep-radio-up
  rule, and the retry-loop-still-runs statement are all present; §7's
  "at most two gate attempts per week" is untouched by the diff (no ± lines).
- §9.5 matches the late-contact code (P1 from frozen H2 realtime; answered
  pulls ±10 min; 60 s slack; >600 s auto-reset annulment; the 100 % hazard).
- §9.6: alive ⇒ PASS/FAIL-stability; dead ⇒ FAIL-exhaustion ≤20 % /
  FAIL-stability >20 %; "a dead device cannot PASS" — matches the code (the
  D1d >20 %-without-discontinuity FAIL-stability row is summarised under the
  "per §9.3" pointer; informational note I2 below).
- §14.1 revival/death skeleton == the emitted verdict field-for-field;
  §14 h2 skeleton internally consistent (uptime 10368 = awake; asleep
  162432 = 172800 − 10368). §13 canonical-sampler text matches ADR-v107-D
  and the actual file. §15's revival invocation runs as documented (the
  raw-sidecar variant correctly REDACTs). §5.1's appended exhaustion text and
  §12's run-2 line are verbatim from the spec. D2's extra edits (S-START-4
  row, Phase E step 16, §16 references) all carry the amendment trail.
- The v1.0.6 spec cross-edit is exactly D1: two sentences corrected with the
  "(amended 2026-12-20, v1.0.7)" trail + one `ADR-v106-G` bullet in the ADR
  index (no separate amendment-log table exists there — D1's placement claim
  verified).

### P7 — Docs accuracy (E22–E23)

- `docs/releases/v1.0.7.md` never claims the gate passed: the matrix row reads
  "❌ Failed (device survived, gate failed)… Still no PASS"; the narrative says
  "classifies run 2: FAIL-exhaustion… The release remains TEST; still no
  passing gate attempt." The `h2_awake_s` semantics break is flagged in Known
  Limitations. Image pins match `manifests/release-v1.0.5.json` verbatim
  (bytes + SHA-256 for boot/logo/system). "50/50 pytest (29 + 21)" arithmetic
  checks out (7+3+1+10 = 21).
- `docs/validation/v1.0.5-soak-run2-2026-12-20.md`: final class
  FAIL-exhaustion with the §5.6 field-by-field table (matches my E10 output),
  the four tooling defects kept with v1.0.7 fix pointers, the known-corrupt
  245340.0/34142.0 cells kept as recorded (§9.2), the "no firmware change
  follows" statement retained, and the exactly-two-files closure procedure
  with a runnable invocation.
- `CURRENT-STATUS.md` v1.0.7 block: consistent (FAIL-exhaustion, no tripwire,
  TEST, run 3 unchanged).
- Scope: `git diff 5aebed1..HEAD --stat -- manifests/ patches/ apps/ build/
  out/` → 0 lines.
- **Release-gate condition for Quill** (per
  `.specs/hermes-decision-2026-12-20-soak-accepted-release.md` and my task
  brief): the v1.0.7 note's "Experimental Prerelease / TEST build" heading
  and the README line must be updated to reflect Eric's 2026-12-20
  owner-acceptance ("48 h battery/standby accepted by owner on the run-2
  evidence; second-network rejoin test still not claimed"), with the
  owner-acceptance fact added **alongside** — never rewriting — the formal
  FAIL-exhaustion verdict. Not a Forge defect; the decision postdates Forge's
  start. Flagged as a Quill release-gate condition, not a recycle.

### P8 — Sampler (E25)

- `tests/soak/pull_v2.py` vs the run-2 `sampler-script.sanitized.py`: the
  diff is exactly spec §6 — docstring/version, `DEV`/`ADB` from env
  (`Q5_ADB_DEV` default `<device>:5555`, `ADB` default `adb`), the
  same-directory `sys.path` shim, the grammar import, and the deletion of the
  local `parse_time_on_battery`/`secs`. The 14-column CSV contract, sidecar
  shape and main() body are unchanged.
- Direct execution from the repo root and from an unrelated CWD: usage
  message, exit 1, no adb call before arguments. `test_pull_v2.py` pins the
  re-export identity (`pull_v2.parse_time_on_battery is
  soak_analyze.parse_time_on_battery`), so a reintroduced local copy cannot
  hide (proven by unfix 1).
- Informational (pre-existing, out of v1.0.7 scope): a missing adb binary
  crashes the sampler with an uncaught FileNotFoundError at the
  `adb connect` call — byte-identical to the run-2 original's behaviour,
  which §6 required preserved.


---

## Defects found

### M1 (Medium) — D7's claimed CLI guard does not exist; `--exp-s1` silently drops the revival mode

- **Issue:** Forge report deviation D7 states
  "`--death-procedure/--late-contact` combined with `--exp-s1`/`--legs` →
  exit 1 — two mutually incompatible evaluation modes must not silently drop
  one." In `main()` the revival-flag validation runs first and then
  `if args.exp_s1: return run_exp_s1(args)` dispatches EXP-S1 with the
  revival flags still set; no cross-check exists.
- **Evidence:** probe (fixture inputs, `.karen/probes/d7a.json`):
  `soak_analyze.py --exp-s1 --legs <legs.csv> --history <death-history>
  --revival <battery> --death-procedure` → **exit 0**, an EXP-S1 verdict
  (`{"legs": {"A1": …}}`) is emitted, the death-procedure mode is silently
  dropped. Same for `--late-contact`. Only `--legs` without `--exp-s1`
  exits 1 (pre-existing "--legs requires --exp-s1" check), and `--exp-s1`
  without `--legs` exits 1 (pre-existing check) — neither is the D7 guard.
  `test_revival_cli_validation` does not cover the combination, so nothing
  pins D7's claim.
- **Impact:** an operator reusing a shell history that mixes EXP-S1 and
  revival flags gets a wrong-shape verdict with exit 0 instead of the §9
  death/late-contact verdict. All documented invocations (gate §15) are
  unaffected; the emitted JSON is visibly `"mode": "exp-s1"`. The larger
  cost is record accuracy: a committed implementation report claims a
  validation that does not exist.
- **Likely root cause:** the D7 guard was described in the report but never
  coded (the `--legs`-half exits 1 through pre-existing checks, which may
  have masked it during self-verification).
- **Recommendation:** one guard in `main()` before the EXP-S1 dispatch, e.g.
  `if args.exp_s1 and (args.death_procedure or args.late_contact or
  args.revival): error, exit 1`, plus one CLI-validation test case, plus a
  one-line D7 correction in the Forge report (or the D7 row retracted).
  Safe to fold into the run-2 closure commit or a small v1.0.7 follow-up;
  does not gate the release on its own because no documented path is
  affected.

### L1 (Low) — no death-slice fallback when the SHUTDOWN control record is absent

- **Issue:** the death-mode slice keys solely on the `(8) SHUTDOWN` control
  record. If a history carries only the `stats=0:"shutdown"` event (the
  spec §13 "token fallback" edge case) the slice never happens and the
  post-revival events pollute the soak metrics.
- **Evidence:** real run-2 history with the SHUTDOWN record stripped
  (`.karen/probes/history-noshutdownrec.txt`), readable level-2 revival dump:
  class FAIL-exhaustion band 0-5 (classification itself correct — D1a reads
  the revival level), but 497 events (no slice), awake 1429.0 s vs 1338.5
  sliced, M-SLEEP 99.24 vs 99.29, H2 crosscheck delta 46.5 vs 44.0,
  `termination: null`. The D1e classification fallback (tail level 000)
  still works via `per_hour`, so only the metrics/slice degrade.
- **Impact:** only histories whose control record is missing/malformed
  (alternate ROM shape). The real ROM emits the record (run 2 proves it);
  the verdict honestly reports the un-sliced event count and a null
  termination. No misclassification observed.
- **Recommendation:** if desired, fall back to the `stats=0:"shutdown"`
  event's offset for `slice_at_s` when no control record exists (spec §5.4
  extension); at minimum record the behaviour in gate §9.3's D1e note.
  Not release-blocking.

### I1 (Informational) — §9.6 dead-device summary omits the D1d row

§9.6 summarises "dead ⇒ FAIL-exhaustion (≤ 20 %) / FAIL-stability (> 20 %
with a boot discontinuity) per §9.3"; the D1d row (> 20 % **without**
discontinuity → FAIL-stability + conflict escalation) is reachable (my 21 %
probe) and covered by the normative §9.3 table the sentence points to.
Editorial only.

### I2 (Informational) — sampler crashes on a missing adb binary

`subprocess.run([ADB, "connect", DEV], …)` is unguarded; a missing/renamed
adb binary raises FileNotFoundError. Byte-identical to the run-2 original
(§6 required the shell interface preserved); pre-existing, out of v1.0.7
scope. A `try/except` around the connect call would harden the P3 loop.

---

## Deviations D1–D9 (each checked)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| D1 | v1.0.6 amendment row as `ADR-v106-G` bullet in the ADR index | **Acceptable** | diff shows exactly the two sentence amendments + the ADR-v106-G bullet; no amendment-log table exists in that spec; functionally the spec's intent |
| D2 | extra gate-doc edits (S-START-4, Phase E step 16, §16) | **Acceptable** | all carry the "(amended 2026-12-20, v1.0.7)" trail; same stale-prose defect class; leaving them would contradict §4.3/§13 |
| D3 | run-header.json version strings kept verbatim | **Acceptable** | lint findings are exactly `v1.0.5`/`v1.0.6`; the accepted run-1 record carries the same shape; version strings are recorded metadata, not app identifiers |
| D4 | `history.control` exposed on the revival verdict | **Acceptable** | compact offset lists + time_mark_count; keeps the spec signature verbatim; offsets duplicated in `termination`; no new numbers leave the analyzer |
| D5 | band strings 5-20/20-100/unknown | **Acceptable** | verified empirically (E12/E13); §5.6 requires a band field for every death case and pins only run-2's "0-5" |
| D6 | un-answerable late-contact anchor → INCOMPLETE | **Acceptable** | verified empirically; INCOMPLETE is in the existing enum and an unevaluable P2 must not read PASS/FAIL-stability |
| D7 | revival flags + `--exp-s1`/`--legs` → exit 1 | **NOT IMPLEMENTED AS DESCRIBED** | defect M1: the `--exp-s1` half silently drops the revival mode (exit 0); only the `--legs` half exits 1, via a pre-existing check |
| D8 | mid-band/discontinuity tests derived in tmp_path | **Acceptable** | both tests build variants from the committed fixture pack; the fixture tree matches §9.1's exhaustive list; the D1b/D1c rows are still pinned |
| D9 | closure intentionally deferred (P3 ≥ 90 % row) | **Acceptable** | no post-recharge.csv/verdict.json committed; the record documents the exact two-file procedure; gate §15 forbids closing while P3 not-evaluated — known pending, not a defect |

---

## Test plan (executed)

Planned per the task (spec §13) and all executed: baseline suite (E1–E3);
five defect-pinning unfixes + the slice unfix (E4–E9); real-artifact
verification incl. determinism (E10–E11); adversarial probes — boundary
levels 5/6/20/21, missing level, late-contact branch, corrupt/absent inputs,
CLI validation (E12–E17); privacy lint + raw-file exclusion + §4.4 grep
(E18–E20); gate-doc vs analyzer (E21); docs accuracy + Hermes decision
(E22); scope diff (E23). **Added beyond the original baseline** (my
expansion): fixture-regeneration idempotence (E24); canonical-sampler vs
run-2 sanitized-copy diff + direct-execution and missing-adb probes (E25,
I2); the SHUTDOWN-record-absent token-fallback probe (E26, L1); the
D1e-INCOMPLETE clean probe; the OBSERVE-flip-in-revival-mode probe; the
charge-full auto-reset annulment probe; the misattested late-contact probe;
grammar edge sweep (CRLF/bare-ms/0s/hour-only/missing-clause); committed-set
vs raw-set verdict identity; AST-level `evaluate()`/constant comparison;
per-deviation D1–D9 verification. Nothing skipped; no device interaction
required (host tooling only).

---

## Release recommendation

**Ready with Minor Fixes.**

The v1.0.7 tooling repair does what the spec requires: the four run-2
defects are fixed and pinned, the §9 death/late-contact classification is
coded and matches the amended gate, the real run-2 verdict reproduces
field-for-field and deterministically, the privacy gates hold, and no
document overstates the outcome (formal verdict FAIL-exhaustion, owner
acceptance recorded separately). The two closure files remain pending on
Hera's ≥ 90 % row, as documented.

Before or alongside the run-2 closure commit, apply the minor fixes:

1. **M1:** add the missing `--exp-s1` × revival-mode CLI guard + one test
   case, and correct (or retract) the D7 row in the Forge report — a
   committed report must not claim a validation that does not exist.
2. **L1/I1/I2:** optional, non-blocking (slice token fallback; §9.6 wording;
   sampler adb-missing guard).

Release-gate condition for Quill (not a Forge defect): update the
"Experimental Prerelease / TEST build" label in `docs/releases/v1.0.7.md`
(and the README line) per Eric's 2026-12-20 decision, adding the
owner-acceptance fact alongside — never rewriting — the formal
FAIL-exhaustion verdict, and state plainly that the second-network rejoin
test is still not claimed.

---

*Validated by Karen, 2026-12-20. All probes reproducible from the evidence
paths above; scratch state under the gitignored `.karen/` (worktrees
`v107-base` @ 5aebed1, `v107-head` @ ce10463, probes in `.karen/probes/`).
No repo file was modified by this validation.*
