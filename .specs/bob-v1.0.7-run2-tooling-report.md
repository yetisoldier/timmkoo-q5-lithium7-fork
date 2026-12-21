# v1.0.7 run-2 tooling — design report (summary)

**Bob — 2026-12-20.** Design spec: `.specs/bob-v1.0.7-run2-tooling-spec.md`.
No code was written; no firmware/image/manifest change is proposed. This is
measurement tooling only (the v1.0.5/D47 images stay byte-identical).

## What happened

Run 2 (zero-contact 48 h soak) never answered the end window — 24 attempts,
all "No route to host". The revived history shows the device was **alive the
whole time** (2 d 04 h 20 m on battery, 0.73 % awake, 99.4 % of the soak with
the Wi-Fi supplicant disabled), then did a clean shutdown at level 000 twenty
minutes past the hard stop, and revived at 2 %. The ROM turned Wi-Fi off by
itself at +18 m 21 s despite `wifi_sleep_policy=0`; the retries could never
connect. I reproduced every reported tooling defect against the real sanitized
artifacts before designing.

## The four defects and their fixes

| # | Defect (root cause) | Designed fix |
|---|---|---|
| 1 | Sampler `secs()` alternation `(d\|h\|m\|s\|ms)` — `m` eats `949ms` as minutes (realtime 188400.9 became 245340.0) | One shared `Time on battery` grammar owned by the analyzer (`parse_time_on_battery()`); canonical sampler committed in-repo as `tests/soak/pull_v2.py` and imports it (ADR-v107-A/D) |
| 2 | `parse_h2()` splits clauses on `;`; this ROM prints `realtime, uptime` — uptime swallowed both clauses (189783.5 s) | Split on `[;,]`; keyword-tagged clauses; regression fixture carries the real run-2 comma line |
| 3 | `h2_report()` treats `realtime − uptime` as awake — that is the **deep-sleep** share; uptime IS awake (0.73 %) | `h2_awake_s := uptime`; new `h2_asleep_s`; fixture `history-pass-h2.txt` convention flipped; gate doc + v1.0.6 spec + analyzer + fixtures all made consistent (ADR-v107-B). With the fix, run 2's cross-check passes: \|1338.5 − 1382.546\| = 44.0 s ≤ 120 s |
| 4 | Post-recharge v2 row entered the P1 clock comparison → `INVALID-CLOCK`; §9.3 death rule had no code path | v2 P1/P2 candidacy restricted to on-battery rows (charging rows = P3 evidence, structurally excluded); new revival mode `--revival PATH --death-procedure/--late-contact` classifies from the revived H1 tail + H2 + revival level (ADR-v107-C). The H1's own SHUTDOWN/START records are now parsed and death-mode metrics slice at that boundary (497 events → 450 pre-death) |

## The gate amendment (radio-down profile)

An idle Q5 drops its radio ~18 min after screen-off, so under the zero-contact
profile the end-window retry is futile by construction. Options weighed:

- **(a) Adopted:** keep zero-contact; document the §9 revival history as the
  *normal* terminal observation channel, with codified bands: revival 0–5 % ⇒
  `FAIL-exhaustion`; 6–20 % ⇒ `FAIL-exhaustion` + escalation note; >20 % with
  boot discontinuity ⇒ `FAIL-stability`; >20 % without ⇒ `FAIL-stability` +
  conflict escalation.
- (b) Rejected: no keep-Wi-Fi-up setup change is known to exist on this ROM
  (`wifi_sleep_policy=0` demonstrably failed), and anything stronger is either
  an on-device software change that contaminates the measurement (violates
  S-START-3 as-shipped) or firmware work, which only the tripwire path may
  open.
- (c) USB-cable end-window contact is attractive (cell care, immediate
  evidence) but deferred — USB-adb state unverified and it conflicts with the
  new on-battery-only P1 candidacy; revisit criteria recorded (spec §14.2).
  AP-side logs rejected for gating (identifier-dense; operator annotation only).

**Classes a radio-down run can earn:** all existing ones, keyed on the device
state at first post-stop contact — alive ⇒ PASS/FAIL-stability via the new
late-contact branch (frozen realtime expected, P1 spans from H2); dead ⇒
FAIL-exhaustion/FAIL-stability per the bands. A dead device cannot PASS.
Consequences: run 3 keeps the ≤ 2 attempts/week budget and unchanged protocol,
but the operator is now required to be present at the t0+52 h hard stop and run
the revival capture immediately (run 2's device depleted 20 min after the
stop).

## Run-2 closure

The record closes as **`FAIL-exhaustion` with P3 evidence** once the recharge
row ≥ 90 % lands (gate forbids closing while P3 is not-evaluated). Committed to
`docs/validation/`: the v1.0.7 death-procedure verdict JSON, sanitized H1/H2,
both CSVs, the sanitized attempt log and run header, and the updated outcome
`.md`. The first post-recharge CSV row keeps its known-corrupt realtime/uptime
cells (written by the buggy sampler; history is annotated, never rewritten).
No tripwire fired (T-G1 clear; the rest insufficient-data), so per gate §8 the
armed designs stay armed — no firmware work follows.

## Vehicle

v1.0.7 is right: identical shape to v1.0.6 (tooling/gate delta, nothing to
flash, release note with the v1.0.5 image table, CURRENT-STATUS block, manifest
untouched).

## For the team

- **Forge:** spec §9 is the file-level change list; milestones M1–M5 are
  independently testable. All 29 existing tests must stay green untouched.
- **Karen:** spec §13 is the validation baseline (edge cases, boundary levels
  5/6/20/21, grammar fixtures from the real run-2 line, real-artifact
  verification of the FAIL-exhaustion verdict). Expand freely.
