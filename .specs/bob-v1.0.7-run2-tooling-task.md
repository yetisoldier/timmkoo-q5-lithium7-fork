# Bob task — v1.0.7 soak-gate tooling repair + gate amendment after run 2

Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`
Write the design spec to `.specs/bob-v1.0.7-run2-tooling-spec.md` and the summary to
`.specs/bob-v1.0.7-run2-tooling-report.md`. Do not implement code; no firmware or image
changes. The v1.0.5 (D47) images stay byte-identical; this is measurement tooling only.

## Evidence (read these first)

- `docs/validation/v1.0.5-soak-run2-2026-12-20.md` — the run 2 outcome record.
- `docs/validation/soak-gate-48h.md` — the gate protocol (§4, §9, §11 are the relevant ones).
- `/home/yetisoldier/q5-soak-run2/death-revival/batterystats-history-revived.txt` — the real
  H1 (raw; contains app identifiers — do not copy identifiers into the spec).
- `/home/yetisoldier/q5-soak-run2/death-revival/batterystats-header-revived.txt` — the real H2.
- `/home/yetisoldier/q5-soak-run2/death-revival/sanitized/` — lint-clean copies.
- `/home/yetisoldier/q5-soak-run2/post-recharge.csv` — the P3 rows (post-reboot).
- `/home/yetisoldier/q5-soak-run2/pull_v2.py`, `tests/soak/soak_analyze.py`, `tests/soak/fixtures/`.
- `/home/yetisoldier/q5-soak-run2/endwindow-attempts.log` — 24 attempts, all
  "No route to host", hard stop 19:11:12.

## Facts the design must account for

Run 2 (zero-contact) had no end-window pull. On revival the history showed the device was
alive the whole time: 2 d 04 h 20 m realtime on battery, 23 m 02 s uptime (0.73 % awake),
Wi-Fi supplicant disabled 99.4 % of the soak, clean shutdown at level 000 twenty minutes
after the t0+52 h hard stop, revival at 2 %. The framework turned Wi-Fi off at +18 m 21 s
after unplug even with `wifi_sleep_policy=0`, so the end-window retry could never reach it.

Observed tooling defects (all reproducible from the files above):

1. `pull_v2.py` `secs()` uses `re.findall(r"(\\d+(?:\\.\\d+)?)(d|h|m|s|ms)", s)` — `m`
   matches before `ms`, so `949ms` = 949 minutes. `batt_realtime_s` 188400.949 became
   245340.0; `batt_uptime_s` 1382.546 became 34142.0. Check for the same pattern elsewhere
   in the repo (`tests/soak/make_fixtures.py`, etc.).
2. `soak_analyze.parse_h2()` splits the `Time on battery:` clauses on `";"`. This ROM
   prints `Time on battery: 2d 4h 20m 0s 949ms (100.0%) realtime, 23m 2s 546ms (0.7%)
   uptime` (comma). Result: `h2_uptime_s` = 189783.495 (realtime + uptime) and
   `h2_awake_s` = -1382.546.
3. `h2_report()` computes `awake = realtime - uptime`. On this ROM the second clause is
   the awake time: H1 awake 1429 s, H2 uptime 1382.546 s (delta 46.5 s, inside the 120 s
   tolerance). `realtime - uptime` is the deep-sleep share (99.3 %). The fixture
   `history-pass-h2.txt` ("...realtime; 1d 21h 7m 12s (94.0%) uptime" with M-AWAKE 6.0)
   encodes the inverted convention. Whatever convention you choose, the header, the
   cross-check, the fixture and the gate doc must agree, and it must match the real dumps.
4. Death-procedure classification gap. Running the analyzer with
   `--csv charging-phase.csv --csv post-recharge.csv --history <revived H1> --h2 <revived H2>
   --sidecar-dir commit-stage/sidecars` yields `INVALID-CLOCK` ("realtime 245340 s is ahead
   of wall by 51278 s") — the ms bug plus a post-reboot `Time on battery` reading. With
   only `charging-phase.csv` it yields `FAIL-exhaustion` ("no end-window row at or after
   t0+48 h"). §9.3 says the death case must be classified from the history tail and the
   revival level (2 % is in the 0-5 % band ⇒ `FAIL-exhaustion`), not from a v2 row.

## Decisions the spec must make

1. Exact fixes for defects 1-3, with the correct clause parse, the correct awake/sleep
   semantics, the fixture changes and new regression fixtures built from the real run-2
   shape (comma separator) and a synthetic ms-bearing duration.
2. How the analyzer classifies a §9 death case: what inputs it takes (revived H1, H2,
   revival level), which rule fires (`FAIL-exhaustion`), how P3 rows are kept out of the
   P1 clock comparison, and what the verdict JSON looks like.
3. The gate amendment for the zero-contact profile: an idle Q5 turns its radio off about
   18 min after screen-off. Options to weigh: (a) keep the zero-contact window and make
   the history at revival the observation record (§9 path documented as the normal
   outcome rather than an exception); (b) a pre-unplug setup change that keeps Wi-Fi up in
   Doze (state whether one is known to exist on this ROM); (c) something else. State the
   consequences for run 3, the two-attempts-per-week budget, and which classes a run whose
   radio is off at t0+48 h can earn.
4. Whether the run-2 record closes as `FAIL-exhaustion` with P3 evidence, and what
   (if anything) is committed to `docs/validation/` for it.
5. Whether `v1.0.7` is the right vehicle for this (tooling only, images unchanged).

## Constraints

- No firmware, kernel, image or manifest changes. `manifests/release-v1.0.5.json` stays.
- No identifiers (app packages, uids, MAC, IPv4, SSID) in the spec or report.
- Keep the deliverable a design: file-level change list, signatures, test list.
