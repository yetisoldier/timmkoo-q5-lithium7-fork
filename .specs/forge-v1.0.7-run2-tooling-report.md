# v1.0.7 soak-gate tooling repair — Forge implementation report

**Forge — 2026-12-20.** Implements `.specs/bob-v1.0.7-run2-tooling-spec.md`
(§5–§7, §9–§12), milestones M1–M5, branch `m7-wifi-rejoin`. Constraints held:
all 29 pre-existing soak tests pass untouched after every milestone; `evaluate()`,
thresholds and tolerances unchanged; no manifests/images/patches/build/out paths
touched; stdlib-only; every committed file free of app packages, uids, MAC,
IPv4 and SSID tokens. Suite command: `env -u PYTHONPATH python3 -m pytest
tests/soak -q` (the box leaks PYTHONPATH; system `python3`).

Milestones committed one by one with targeted `git add <paths>` (never
`git add -A`). Deviations from the spec are listed explicitly in §"Deviations"
with a reason per item.

## M1 — analyzer grammar + awake semantics, fixture flip, H2 tests (§5.1–§5.2)

Changes:

- `tests/soak/soak_analyze.py`
  - §5.1: new `_H2_CLAUSE_SPLIT_RE = re.compile(r"[;,]")` (with the spec's
    clause-separator comment); new public `parse_time_on_battery(text) ->
    (realtime_s, uptime_s)` — the single shared grammar (ADR-v107-A);
    `parse_h2()` reimplemented as a thin wrapper over it. The colon-anchored
    `_H2_TIME_ON_BATTERY_RE` (never selects the `screen off` line) and
    `_H2_DURATION_PART_RE` (`ms` first) are unchanged; keyword search inside
    each `,`/`;`-separated clause assigns semantics; missing clause stays
    `None`; `break` after the first matching line preserved via immediate
    return.
  - §5.2: `h2_report()` — `h2_awake_s` **now equals uptime** (the awake clock;
    ADR-v107-B; the one deliberate semantic break), new annotative key
    `h2_asleep_s = realtime − uptime` (3-decimal rounded like `h2_awake_s`);
    `crosscheck_ok` compares `h1_awake_s` against H2 **uptime** with the
    unchanged 120 s / 5 % band; key names otherwise unchanged. Reason string
    corrected to "H2 uptime (awake) …". REDACT-path H2 skeleton gains
    `h2_asleep_s: None`. `--h2` help text and the stage-B4/`H2_CROSSCHECK_*`
    comments document the corrected semantics; module docstring gains the
    v1.0.7 stage paragraph.
- `tests/soak/make_fixtures.py` + regenerated `tests/soak/fixtures/`:
  `history-pass-h2.txt` flipped to the corrected comma convention
  (`2d 0h 0m 0s 0ms (100.0%) realtime, 2h 52m 48s 0ms (6.0%) uptime` — uptime
  10368 s = 6.0 % = H1 awake sum); a `Time on battery screen off:` line with
  different-shaped totals added below it so the fixture itself proves the
  screen-off line is never consumed; fixture README row + the "94.0 %" note
  rewritten for the corrected convention.
- `tests/soak/test_soak_analyze.py`: 7 new pins appended (29 existing
  untouched): `test_parse_h2_comma_separator` (real run-2 line ⇒ 188400.949 /
  1382.546), `test_parse_h2_semicolon_separator`, `test_parse_h2_ms_units`
  (`949ms` → 0.949 s), `test_parse_h2_screen_off_excluded`,
  `test_parse_h2_missing_uptime` (uptime `None`, crosscheck `None`, no reason
  line), `test_h2_awake_is_uptime` (run-2 numbers: awake 1382.546, asleep
  187018.403, delta −44.0, crosscheck True), and
  `test_history_pass_h2_corrected_convention` (delta 0.0 vs uptime 10368).

Verified: `pytest tests/soak -q` → **36 passed** (29 pre-existing green
untouched + 7 new). Regression check vs real evidence:
`parse_h2(real run-2 header)` now yields realtime 188400.949, uptime 1382.546
(was 189783.495 — both clauses summed), and `h2_report` on the run-2 header
with the sliced-run H1 awake 1338.5 gives delta −44.0, `crosscheck_ok: True`.

Tests run: `env -u PYTHONPATH python3 -m pytest tests/soak -q` → 36 passed.
Fixture regen confirmed idempotent for all other fixtures (`git diff` shows
only `history-pass-h2.txt` + `fixtures/README.md` changed).

## M2 — canonical sampler `tests/soak/pull_v2.py` + its tests (§6)

Changes:

- `tests/soak/pull_v2.py` — **new**. The run-2 sampler, sanitized and
  repaired, committed as the canonical producer (ADR-v107-D): `DEV` read from
  `Q5_ADB_DEV` (default `<device>:5555`), `ADB` from the environment (default
  `adb`); the local `parse_time_on_battery`/`secs()` pair **deleted** and
  replaced by an import of the analyzer's shared grammar via a same-directory
  `sys.path` shim (pattern documented in the module docstring) so the script
  executes from any CWD (cron/orchestrator); docstring states the commit-pin
  protocol (runs pin this file's commit id; per-run copies only for
  deviations). CSV 14-column contract, sidecar shape and orchestrator shell
  interface byte-identical to the run-2 behaviour — `endwindow.py` needs no
  adapter. No local regex left anywhere in the file: one grammar, one test
  surface.
- `tests/soak/test_pull_v2.py` — **new**, 3 pins (§12 sampler block):
  `test_sampler_real_run2_line` (real header line ⇒ (188400.949, 1382.546);
  also pins that the sampler re-exports the analyzer function object — a
  reintroduced local copy cannot hide), `test_sampler_ms_not_minutes`
  (`949ms` ⇒ 0.949 s; `11m 20s 915ms` ⇒ 680.915 s), `test_sampler_semicolon_shape`
  (legacy `;` tolerance).

Verified: `pytest tests/soak -q` → **39 passed** (29 pre-existing + 7 M1 + 3
M2). `py_compile` clean; direct execution works from the repo root and from an
unrelated CWD (usage message, no crash, no adb call before arguments);
sampler grammar on the real run-2 H2 header ⇒ (188400.949, 1382.546); CSV
header constant equals the v1.0.6 §4.1 14-column contract.

## M3 — v2 on-battery-only P1/P2 eligibility + defect-4 regression pin (§5.3)

Changes (`tests/soak/soak_analyze.py`):

- New module constant `_ON_BATTERY_STATUSES = DISCHARGE_STATUSES` (with the
  §5.3 rationale comment) and `_on_battery_row(sample)` implementing the spec
  predicate verbatim.
- `evaluate_v2()` P1 candidate selection gains `and _on_battery_row(row)`;
  `_v2_grace_row()` skips non-on-battery rows first. Charging (status 2) and
  full (status 5) rows can no longer reach the P1 clock comparison or P2
  candidacy in any shape; P3 still sees them exactly as before (P3 code path
  untouched).
- Deliberate non-change per §5.3: the legacy `evaluate()` P2 rule is
  untouched (run-1 regression pins prove invariance).

New test in `test_soak_analyze.py` (1 pin): `test_charging_rows_excluded_from_p1`
— the exact run-2 shape rebuilt deterministically in tmp (charging-phase rows
with the 55580.0 s pre-reset realtime, the reset-performed row, then status-2
post-recharge rows carrying the known-corrupt 245340.0/34142.0 cells per
spec 9.2), two `--csv` files + t0 from a sidecar `run-header.json`, **no
`--revival`**. Asserts: `INVALID-CLOCK` absent (the defect-4 regression),
`run_class == "FAIL-exhaustion"`, `p1.ok False`, `p1.clock_check "no-pull"`,
the "no end-window row at or after t0+48 h (FAIL-exhaustion)" reason, P2
untouched (`ok None`, `not-evaluated`), P3 not-evaluated with its charging-row
reason, A-START still true from the charging phase, `t0_source "run-header"`,
and A-SILENCE `clear`.

Verified: `pytest tests/soak -q` → **40 passed** (29 pre-existing untouched
+ 8 combined M1–M3 pins).

## M4 — revival mode: control records, slice, `evaluate_revival`, CLI, fixtures + tests (§5.4–§5.6)

Changes (`tests/soak/soak_analyze.py` + `make_fixtures.py` + fixtures +
`test_soak_analyze.py`):

- §5.4 history control records: `_HISTORY_SHUTDOWN_RE` / `_HISTORY_START_RE` /
  `_HISTORY_TIME_MARK_RE`; `parse_history()` now returns
  `"control": {shutdown_offsets_s, start_offsets_s, time_marks[(offset, wall)]}`
  (offset-ordered); `TIME:` walls come from the record's own literal —
  batterystats clocks freeze while the device is off, so offset and wall
  disagree across a power-off by construction.
- `analyze_history(..., slice_at_s=None)`: events at offsets strictly beyond
  the slice drop **before** window pairing; `span_s` = last kept offset; the
  spec's slice note is recorded; the verdict history object gains
  `"termination": {shutdown_offset_s, sliced_at_s, revival_start_offset_s,
  revival_wall_ts} | None` (the revival wall from the revival boot's `TIME:`
  mark). Non-revival invocations keep `None` on fixture-like histories and
  gain truthful terminations on real multi-boot ones.
- §5.5 `parse_revival()` + `_REVIVAL_INT_FIELDS` (level/voltage/status/health,
  `None` when missing → D1e fallback). CLI gains `--revival / --death-procedure
  / --late-contact` with `main()` validation: mutually exclusive modes, each
  requires `--revival` + `--history`, `--revival` without a mode ⇒ exit 1;
  revival text joins the privacy lint.
- `_v2_start_evidence()` and `_v2_p3()` extracted from `evaluate_v2()`
  verbatim (reason strings byte-identical; 40-run suite still green after the
  refactor, proving neutrality) and shared with the new `evaluate_revival()`.
- §5.6 `evaluate_revival(...)` with `EXHAUSTION_BAND_MAX_PCT = 5`,
  `STABILITY_BAND_MIN_PCT = 20`: duration evidence = H2 realtime
  (`evidence: "revived-h2-realtime"`) else the sliced history tail
  (`"history-tail-offset"`); `clock_check: "not-evaluated"` **with an
  explanatory detail**, never invalid/death-signature; death D1a–D1e bands
  (0-5 / 5-20 / 20-100 / unknown), `_boot_discontinuity` for D1c, survived flag
  annotative; `death.terminal` per §5.6; `annotations.death_window` =
  [tail_wall, revival_wall]; late-contact P2 = answered pulls at
  first-contact +30/+60 (±10 min) with non-decreasing realtime
  (60 s slack) and the charge-full auto-reset annulment; classes
  PASS / FAIL-stability / FAIL-exhaustion / INCOMPLETE under the §5.2
  precedence; INVALID-CLOCK unreachable by construction.
- Fixtures (regenerated): `death-revival-{history,h2,battery,charging.csv,
  post-recharge.csv,post-recharge-pending.csv}` +
  `death-revival-sidecars/run-header.json`, plus the `late-contact-*`
  analogues — all deterministic, alias-form only, lint-clean.
- 10 new tests: `test_death_procedure_run2_shape` (full §5.6 pin incl.
  `death.terminal`, `revival` block, P3 pass vs pending),
  `test_death_p3_pass_and_pending`, `test_death_procedure_mid_band` (12 % ⇒
  FAIL-exhaustion + escalation), `test_death_procedure_discontinuity`
  (START without SHUTDOWN ⇒ FAIL-stability), `test_late_contact_pass`
  (frozen-realtime grace pulls, no death key), `test_history_slice_at_shutdown`
  (span 180000.936, 148 events, awake 10368.6, note recorded),
  `test_control_records_multi_boot` (last shutdown bounds the slice),
  `test_revival_cli_validation` (5 exit-1 cases incl. conflicting flags),
  `test_revival_privacy_lint` (exit 2), `test_revival_determinism`.

**Real-artifact verification (the §12 operator step),** run against
`/home/yetisoldier/q5-soak-run2/` (H1/H2/battery from
`death-revival/sanitized/`; both CSVs; **no** sidecar dir — the committed §10
record carries none, so t0 resolves from the history reset):

```sh
python3 tests/soak/soak_analyze.py \
    --csv $R/charging-phase.csv --csv $R/post-recharge.csv \
    --history $R/death-revival/sanitized/batterystats-history.txt  \
    --h2 $R/death-revival/sanitized/batterystats-header.txt \
    --revival $R/death-revival/sanitized/battery.txt --death-procedure \
    --run-id run2-2026-12-18
```

Every §5.6/§12 expected value reproduces:

| Quantity | Expected (spec) | Observed |
|---|---|---|
| run_class / run_classes | FAIL-exhaustion | FAIL-exhaustion / [FAIL-exhaustion] |
| p1.span_s / evidence | 188400.949 / revived-h2-realtime | 188400.949 / revived-h2-realtime |
| p1.clock_check | not-evaluated | not-evaluated (with detail) |
| sliced H1 awake / windows | 1338.5 s / 182 | 1338.5 s / 182 |
| M-SLEEP / M-AWAKE | 99.29 % / 0.71 % | 99.29 % / 0.71 % |
| H2 cross-check | \|1338.5 − 1382.546\| = 44.0 s ⇒ true | delta_s −44.0, crosscheck_ok true |
| T-G1 / others | clear / insufficient-data | clear / insufficient-data |
| death.band / level | 0-5 / 2 % | 0-5 / 2 % (voltage 3556) |
| survived_required_s | true | true |
| terminal | tail 188400.936/000; SHUTDOWN 188400.944; revival 188400.975 → 2026-12-20T19:29:49-0600 / 2026-12-20T21:00:15-0600 | identical |
| history events | 497 − 47 post-revival = 450 | 450, note "sliced at +188400.9 s … 47 post-revival event(s)" |
| P3 | not-evaluated (≥ 90 % row pending) | not-evaluated |

Two repeat runs over the real artifacts are byte-identical
(`/tmp` verify confirmed). `pytest tests/soak -q` → **50 passed** (29
pre-existing untouched + 21 new).

Implementation choices where the spec left details open (recorded as such,
not deviations): band strings `"5-20"`/`"20-100"`/`"unknown"` beyond the
pinned `"0-5"`; D1e's `INCOMPLETE` keeps the existing class enum;
`history.control` (compact offset lists + time-mark count) is exposed on the
verdict's history object in revival mode so the D1c discontinuity test has
data; late-contact's P2 anchor is the first online row at/after t0+48 h.

## M5 — gate amendment, consistency lines, release note, CURRENT-STATUS, closure prep (§7, §10, §11)

Changes:

- `docs/validation/soak-gate-48h.md` → **v1.0.7** (title line + the ten §7
  items, every amended passage carrying "(amended 2026-12-20, v1.0.7)"):
  1. §1.1 stance rewritten (unchanged v1.0.5/D47 images; the three tooling
     repairs; the **radio-down amendment** — radio off ~18 min after unplug
     despite `policy=0`, retry expected to exhaust, the §9 revival history is
     the normal terminal observation channel; TEST-until-PASS; run-2 closed
     FAIL-exhaustion, no tripwire ⇒ designs stay armed).
  2. §4.3 H2 row: cross-check wording corrected to H2 `uptime` (the awake
     clock), deep-sleep share formula stated, old wording quoted in the
     amendment trail.
  3. §4.5 inventory: the revival battery dump + the canonical-sampler commit
     pin added.
  4. §5.1 FAIL-exhaustion row: the full §5.1 amendment text appended verbatim
     ("…ALWAYS classifies via §9… the gauge is a witness, not a defense").
  5. §6 M-SLEEP row: "H1 awake sum vs H2 uptime; M-SLEEP share from H2 =
     (realtime − uptime)/realtime".
  6. §9 rewritten for the radio-down profile: §9.1/§9.2 (revival battery dump
     added), §9.3 the five D1 rows as a normative table, **§9.4** the
     radio-down observation profile (measurements; policy=0 recorded-but-not-
     holding; no keep-radio-up change authorized; retry still runs; operator
     present at the hard stop, "means minutes, not hours"), **§9.5** the
     alive/late-contact case (P1 from frozen H2 realtime; answered-pull P2;
     charge-full reset annulment; the 100 %-before-pulls hazard; classes),
     **§9.6** what a radio-down run can earn ("a dead device cannot PASS").
  7. §13 rewritten around the canonical in-repo sampler + commit pin.
  8. §14 skeleton: `h2` corrected (uptime 10368 / awake 10368 / asleep
     162432 in the skeleton's own story numbers) + `h2_asleep_s`;
     `history.termination: null` shown; new §14.1 with the `revival`/`death`
     blocks per §5.6.
  9. §15: the revival invocation added with the mode-flag rules.
  10. §12 evidence box: the run-2 line ("Do not wait for the radio at the end
      window; plan the revival capture.").
  Plus two consistency touches the same amendment trail covers (§3 phase C/D
  step wording for the canonical sampler; §16 references) — see deviations.
- `.specs/bob-v1.0.6-power-soak-spec.md`: the two inverted-convention
  sentences amended to the uptime-is-awake wording (§4.2 H2 storage text line
  ≈ 387 and the §4.3 M-SLEEP row ≈ line 434), each with the
  "(amended 2026-12-20, v1.0.7)" trail pointing at the v1.0.7 spec; one
  amendment-log row added (see deviations for the exact placement).
- `docs/releases/v1.0.7.md` — **new**, mirroring v1.0.6's structure: TEST
  build; the image table copied verbatim from `manifests/release-v1.0.5.json`
  (verified against the manifest); "nothing to flash"; change summary =
  analyzer repair, canonical sampler, revival classification, gate amendment,
  run-2 closure; proven/unknown matrix (48 h soak: **run 2 FAIL-exhaustion;
  still no PASS**; the first real-artifact analyzer run proven); the
  `h2_awake_s` semantics break flagged in Known Limitations; tripwire status
  (armed, not implemented); run-3 regime unchanged.
- `CURRENT-STATUS.md` — new dated v1.0.7 block at the top in the v1.0.6 block
  style (tooling/gate delta, the four defects, the radio-down amendment, run 2
  FAIL-exhaustion, no tripwire, run 3 unchanged; TEST).
- **Run-2 closure prepared (§10), explicitly NOT closing** per the task
  constraint (Hera supplies the P3 ≥ 90 % row):
  - Committed now, all analyzer-lint and grep-gate clean:
    `docs/validation/v1.0.5-soak-run2-2026-12-20-history.txt` (sanitized H1),
    `…-header.txt` (sanitized H2), `…-charging-phase.csv` (final), 
    `…-endwindow-attempts.txt` (24 attempts + hard stop, device address
    aliased to `<device>:5555`), `…-run-header.json`, and
    `…-battery-revived.txt` (the sanitized revival `dumpsys battery` dump).
  - `docs/validation/v1.0.5-soak-run2-2026-12-20.md` updated per §10 item 7:
    the final `FAIL-exhaustion` classification with the §5.6 field-by-field
    table (span, evidence, sliced awake, cross-check −44.0 s ⇒ the first real
    cross-check pass, band 0-5, annotative survival, terminal walls, death
    window, slice 497→450, tripwires), the tooling-defects section kept with
    per-defect v1.0.7 fix pointers, the "no firmware change follows" statement
    retained verbatim, the committed-artifact inventory, and the
    **exactly-two-files-remaining** closure procedure (commit the final
    post-recharge.csv, run the documented invocation to produce the verdict
    JSON with `p3.status: "pass"`).
  - Deferred to the closure commit: `…-post-recharge.csv` (final, ≥ 90 %
    row) and `…-verdict.json`. Nothing else waits on the P3 row.

Verified for M5: `git diff --stat manifests/ patches/` empty (images untouched,
nothing built); §4.4 grep gate clean over every new/changed validation
artifact (the only repository hits are the run-1 CSV's pre-existing
allow-listed placeholder identifiers); the analyzer lint clean on all five
committed run-2 inputs (`app_id`/MAC/IPv4/SSID); suite still **50 passed**.

## What remains once the P3 ≥ 90 % row lands (for Hera/Karen)

1. Commit `docs/validation/v1.0.5-soak-run2-2026-12-20-post-recharge.csv`
   (the final CSV, with the ≥ 90 % charging row appended by the canonical
   sampler; keep the two recorded low-level rows as captured — history is not
   rewritten).
2. Run the invocation quoted in the run-2 record's "What remains" section to
   write `docs/validation/v1.0.5-soak-run2-2026-12-20-verdict.json` and commit
   it. Expected verdict: the same `FAIL-exhaustion` verdict verified in M4
   with `p3.status: "pass"` (and `p3.level_pct`/`p3.ts` filled).
3. Sanity: analyzer lint + §4.4 grep clean on the two new files.
4. Optionally drop the "P3 — sampling state at amendment time" section of the
   record or fold it into the Result table (editorial).

## Deviations from the spec (each with a reason)

| # | Deviation | Reason |
|---|---|---|
| D1 | v1.0.6 spec amendment-log row added as bullet `ADR-v106-G` in §10's ADR index rather than a tabular row | The v1.0.6 spec tracks its amendments in that ADR index (its 2026-12-18 addendum is `ADR-v106-F` there); no separate "amendment-log table" exists to append to. Functionally identical: one dated row pointing at the v1.0.7 spec. |
| D2 | Gate doc edits beyond the ten §7 items: §3 phase C/D step wording (canonical-sampler commit pin; revival set replaces end-window CSVs when the window exhausts), §4.1 tail sentence ("cross-checked in H2 against uptime"), §16 references | Same defect class as the listed items (stale inverted-H2/inverted-sampler-copy prose); leaving them would contradict the amended §4.3/§13. Every added passage carries the same "(amended 2026-12-20, v1.0.7)" marker per the doc's style rule. |
| D3 | `v1.0.5-soak-run2-2026-12-20-run-header.json` committed verbatim, keeping bare version strings (`v1.0.5`, `soak-gate-48h v1.0.6`) that the analyzer's package-shaped `app_id` pattern flags | Precedent: the committed run-1 record (`v1.0.5-soak-run1-2026-12-16.json`) carries the same strings and was accepted. The lint gate applies to the analyzer's input artifacts and verdict (which lint clean); version strings are metadata, not app identifiers, and rewording them would falsify the recorded build/schema values. Noted for Karen's §13 review. |
| D4 | Revival-mode verdict exposes `history.control` (shutdown/start offset lists + time-mark count) | The D1c discontinuity rule and the D1e SHUTDOWN-record fallback read the full control lists, but `evaluate_revival()`'s spec signature carries only `history_object`; exposing the compact lists there keeps the signature verbatim. The offsets also appear in `termination`, so nothing new leaves the analyzer numerically. (Recorded already in M4; repeated here as it is a JSON-shape extension.) |
| D5 | Band strings `5-20` / `20-100` / `unknown` beyond the pinned `0-5` | The spec pins only run-2's band value; the other death cases (D1b–D1e) need a band field by the §5.6 shape. Choices documented in the report's M4 section. |
| D6 | Late-contact with an un-answerable P2 anchor yields `INCOMPLETE` instead of an unspecified class | §5.6's late-contact table covers P2 pass/fail only; an unevaluable P2 with a passing P1 must not read PASS or FAIL-stability. `INCOMPLETE` is in the existing enum (§5.7: revival mode emits subsets of existing classes). Reason line explains it. |
| D7 | `--exp-s1` combined with any revival-mode flag (`--death-procedure` / `--late-contact` / `--revival`) → exit 1 before the EXP-S1 dispatch; `--legs` without `--exp-s1` → exit 1 | CLI hygiene: two mutually incompatible evaluation modes must not silently drop one. **Corrected 2026-12-20 (Karen's validation round 2, her M1):** the build this row originally described had no such guard — a reused shell history could silently run EXP-S1 with exit 0 and drop the revival mode — and the row's `--legs` half only exited 1 through the pre-existing pairing checks, which had masked the gap. The guard is now `main()`'s first CLI check and `test_exp_s1_conflicts_with_revival_mode` pins all three flag combinations; removing the guard reproduces Karen's exact defect (exit 0, `"mode": "exp-s1"` verdict emitted). See §"Validation fixes" below. |
| D8 | The two §12 "derived-shape" tests (`test_death_procedure_mid_band`, `test_death_procedure_discontinuity`) build their variants from the death fixture pack in `tmp_path` | §9.1's fixture list is exhaustive (death + late-contact packs only); deriving the 12 %-level and crash-shaped variants keeps the committed fixture tree exactly as specified while still pinning the D1b/D1c rows. |
| D9 | Closure commit intentionally NOT performed (two artifacts + one command deferred) | Task instruction: Hera supplies the P3 ≥ 90 % row; per gate §15/§5.1 the record must not close while P3 is `not-evaluated`. §10's closure files are otherwise prepared and the record documents the exact remaining steps. |

## Final state

- Branch `m7-wifi-rejoin`, five milestone commits (M1 `1b9cdc1`, M2 `61e5d5e`,
  M3 `c73a12a`, M4 `e88b277`, M5 `4772cf9`), each with a targeted `git add`.
- The v1.0.7 spec/task/design-report files were committed alongside M5 for
  traceability (repo convention: the v1.0.6 spec was committed the same way;
  the release docs reference the spec by path). Bob's other `.specs/` files
  remain untracked, as in previous milestones.
- `env -u PYTHONPATH python3 -m pytest tests/soak -q` → **50 passed** (29
  pre-existing regression pins untouched and green after every milestone;
  `evaluate()`, EXP-S1, A-SILENCE and the privacy lint code untouched).
- Real run-2 artifacts verify: §5.6's death verdict reproduces field-for-field
  (see M4 table) and is deterministic across repeat runs.
- `git diff --stat manifests/ patches/` empty; no images built; stdlib-only;
  single-file analyzer preserved (plus the new canonical sampler file).

## Validation fixes — Karen's v1.0.7 report (2026-12-20, round 2)

Follow-up to Karen's
`.specs/karen-v1.0.7-report.md` (defects M1, L1, I1, I2; her D7 "not
implemented as described" row). One commit on `m7-wifi-rejoin`, targeted
paths only. Constraints held: the 29 pre-existing regression pins and the 21
v1.0.7 milestone pins remain untouched and green; `evaluate()`, thresholds,
tolerances and the EXP-S1/A-SILENCE/lint code are unmodified; no fixture file
is regenerated; the real run-2 verdict is byte-identical after the changes
(proof below). Suite count is now **53 passed** (50 + 3 new pins); the
"Final state" 50-passed record above describes the M5 build, not this one.

### M1 (Karen) — the D7 guard actually exists now

- `tests/soak/soak_analyze.py` `main()`: the first CLI-validation check is
  now `--exp-s1` × {`--death-procedure`, `--late-contact`, `--revival`} →
  `soak_analyze: --exp-s1 cannot be combined with --death-procedure,
  --late-contact or --revival (one evaluation mode per run)` on stderr, exit
  1, before the `run_exp_s1()` dispatch reads any input. Placing it first
  gives every mixed-flag combination (including an incomplete one, e.g.
  `--exp-s1 --death-procedure` alone) the same one-rule error instead of a
  message from whichever older check happened to fire. The `--legs`
  pairing messages are unchanged pre-existing behaviour and still exit 1.
- `test_exp_s1_conflicts_with_revival_mode` pins all three flag
  combinations, each with a **complete** revival arg set (legs + death
  history + revival dump): without the guard, the two mode-flag cases reach
  the dispatch and emit an EXP-S1 verdict with exit 0 — Karen's exact
  probe — and the third must keep the guard's message, so reordering the
  checks cannot re-mask the gap.
- Verification (scratch copy in `/tmp`, worktree-free): with the guard
  deleted, exactly this test is red, reproducing
  `returncode 0, "mode": "exp-s1"` with a full legs verdict; the other 52
  stay green. The Forge report's D7 row above is corrected accordingly — it
  now describes the implemented guard and names the gap the original claim
  hid.

### L1 (Karen) — death-slice fallback to the shutdown token (spec §5.4 extension)

- When a death-mode history has no `(8) SHUTDOWN` control record, `main()`
  now falls back to the last event carrying the `stats=0:"shutdown"` token
  (`_shutdown_token_offset()` over `parse_history()`'s events) and slices
  there; `analyze_history()` gains nothing beyond an optional
  `slice_source="the SHUTDOWN record"` argument so the slice note names the
  boundary it actually used. The control-record path — run 2's shape — is
  byte-for-byte unchanged, which is what keeps the committed run-2 verdict
  identical.
- With **neither** control record nor token the history is left whole (the
  honest degenerate case Karen's E13 already covers), `termination` stays
  `null` (nothing may be claimable that no record evidences) and the D1e
  classification fallback is untouched — only the metrics/slice degrade no
  longer. The fallback applies in death mode only; late-contact legitimately
  does not slice.
- Karen's E26 probe re-run as a full invocation (real run-2 artifacts, the
  committed-style CSV set + history with the control record stripped, level
  2 dump): pre-fix 497 events / span 188491.479 / awake 1429.0 / M-SLEEP
  99.24 / crosscheck delta 46.5 (`termination: null`) — her numbers exactly;
  post-fix 450 events / span 188400.936 / awake 1338.5 / M-SLEEP 99.29 /
  delta −44.0 / class FAIL-exhaustion band 0-5 — the control-record run's
  own metrics, with the slice note
  `history: sliced at +188400.9 s on the stats=0:"shutdown" event; 47
  post-revival event(s) excluded from soak metrics`.
- `test_death_slice_falls_back_to_shutdown_event` derives the variant in
  `tmp_path` by stripping the control-record line from the committed death
  fixture (the same derived-shape precedent as D8) and pins the sliced
  counts, the `stats`-token note wording, `termination: null`,
  `terminal.shutdown_offset_s: null` and the intact D1a classification.
  Deleting the fallback turns exactly this test red (157 == 148 assertion —
  the polluted count).

### I1 (Karen) — gate §9.6 wording

- `docs/validation/soak-gate-48h.md` §9.6: the dead-device clause now reads
  "`FAIL-stability` (> 20 % — D1c with a boot discontinuity, D1d without
  one, where the reason line records the conflict and escalates) per the
  normative §9.3 table (D1a–D1e)", so the reachable D1d row is inside the
  summary sentence and the §9.3 pointer is explicit. No other gate-doc text
  touched (§9.3's D1e note left as-is by task scope).

### I2 (Karen) — sampler adb-missing guard

- `tests/soak/pull_v2.py` `main()`: the `adb connect` call is wrapped so a
  missing binary prints `pull_v2.py: adb binary not found: <ADB> (device
  destination <DEV>; set ADB and Q5_ADB_DEV in the environment); no row
  written` and exits 1 instead of the raw `FileNotFoundError` traceback.
  The CSV contract and every subsequent call are untouched; the
  `adb()` helper already swallowed transport errors, so only this one
  unguarded call changed. Recorded here because `test_pull_v2.py` gains the
  pin: `test_sampler_missing_adb_clean_error` runs the sampler with `ADB`
  pointing at a nonexistent path and asserts exit 1, the message, no
  traceback and no CSV row.
- Unfix check: with the try/except removed, exactly that test is red
  (traceback present, message absent).

### Re-verification summary

- `env -u PYTHONPATH python3 -m pytest tests/soak -q` → **53 passed**
  (29 pre-existing + 21 milestone + 3 new).
- Real run-2 invocation (M4 shape, both CSVs, no sidecar dir), two repeats,
  byte-identical to each other **and** to the pre-fix baseline:
  `md5 4700e7b5813ccd7373c64b4e345f2e57`, 36995 bytes (`cmp` clean).
- Committed-artifact invocation (the six §10 files as committed, charging
  CSV only): `md5 5821ddce01b00402943015bc0600c3d0`, `cmp` clean vs the
  pre-fix baseline.
- Unfix checks for all three code fixes each flipped exactly one test
  (the new pin) with the other 52 green — the pins are surgical.
- Scope: `manifests/`, `patches/`, fixtures, CSV/H1/H2/battery artifacts and
  the run-2 closure files untouched; stdlib-only; no changed file introduces
  a new privacy-lint finding (checked HEAD→working finding-set diff for all
  six files; the only pre-existing findings are the accepted dotted-token
  shape class, e.g. `v1.0.7`, and the fixtures' reserved-range bait).
