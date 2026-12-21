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
