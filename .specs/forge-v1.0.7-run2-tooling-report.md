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
