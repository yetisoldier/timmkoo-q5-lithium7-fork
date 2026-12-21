# Karen — OQ-3 / D49 gauge calibration validation, installment 1 (host side, pre-M-G2)

**Repo:** `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`, HEAD `2ca3d13`
("oq-3: measured gauge-table transplant (D49)"). **Basis:** `.specs/bob-oq3-gauge-spec.md` §5.6/§6/§10/§11,
Appendix A/B/C; `.specs/forge-oq3-d49-report.md` (M-G1, commit 2ca3d13).
**Scope of this installment:** everything checkable without a device. No flash, no device contact,
repo read-only (this report is the only write). M-G2 flash, boot smoke (V-G1) and CAL-1 are the
operator's; AC-1…AC-9 verdicts are a later installment on that evidence.

---

# Verdict

## **FAIL — do not flash `out/boot-d49.img` as delivered. One HIGH defect (D-1: stale repack base).**

Overall status: **FAIL** (for the M-G1 artifact; see nuance below)
Overall risk: **High** (if the delivered image were flashed)
Confidence: **High** (every conclusion below is backed by executed evidence, most of it reproduced
independently from the committed artifacts, not from Forge's scratch state)

**Nuance, stated plainly:** the *table work* — the actual OQ-3 payload — is verified correct and
excellent by every host-side means available: the eight tables equal Appendix B exactly, equal the
§5.6 re-derivation from the committed anchors, satisfy every structural invariant, are compiled
byte-for-byte into the built kernel, and the old a106 tables are provably gone from the binary.
The gate suite is real (I made it go red seven ways) with one dead sub-check (D-2). The single
blocking defect is in the **boot-image packaging**, not the kernel: the image was repacked against
`out/boot-d47.img` (the v1.0.3/v1.0.4-era boot) instead of the v1.0.5 boot.img that is actually
installed on the device, so its ramdisk silently lacks the v1.0.5 modem-lockdown edit. The fix is
mechanical (re-repack against the v1.0.5 base, re-run the chain, re-pin the sha) — the kernel bytes
are unaffected (proven identical, see T-30). Everything else is green.

---

# 1. Executive summary

| Area | Result |
|---|---|
| Commit scope (§10.1 file set, nothing else) | ✅ PASS — 9 files, exactly the spec's list; no soak tooling, docs, firmware, manifests, system/logo |
| Patch scope (one file, data-only, reversible) | ✅ PASS — only `q5/power/cust_battery_meter_table.h`; forward+reverse apply proven byte-identical |
| Anchor CSV vs Appendix A | ✅ PASS — all 31 (t, mV, DOD) rows match; T_total committed as metadata; dod_pt cross-validated |
| Eight tables vs Appendix B | ✅ PASS — all eight equal, row-for-row, via independent parse of the spec markdown |
| Eight tables vs §5.6 re-derivation (value-lock) | ✅ PASS — reproduced from my own independently prepared tree |
| Structural invariants (my independent checker) | ✅ PASS — 75×8 rows, monotonic DOD, strictly decreasing voltage, shared key multisets, no duplicate (DOD,volt) rows, R retag/range, endpoints |
| a106 defect claims (F4 misalignment, duplicate tail) | ✅ CONFIRMED at source — t0 keys 0,2,4,6,7,9… vs t2 0,2,3,5,6,8…; tail (100,3253),(100,3253) present; div-zero mechanism verified in `fgauge_read_d_by_v` |
| kernel-d49.series = d47 + D49 | ✅ PASS — diff is exactly one appended line; prepared d49 tree differs from d47 tree in exactly one file |
| Gates actually fire (unfix check) | ✅ PASS (7 of 8 cases) — unpatched tree, 1 mV tamper, moved DOD (single-table and all-four), R tamper, NTC tamper, out-of-region edit, Q_MAX tamper all exit 1; ❌ one dead sub-check: G7's zero-buffer comparison is vacuous (D-2, backstopped by G9) |
| CSV tamper response | ✅ PASS — voltage edit → all eight tables diverge (G6 fails); dod_pt edit → load_anchors rejects; malformed row → loud error |
| Wrapper + 75-chain (§10.2) | ✅ PASS — tag d49; all d47 gates re-run (structure + completed build under `set -e`); new d49 gates pre-build; parity gate post-build |
| `out/d49-gate-run.log` | ✅ PASS — 209 lines, all gates green, matches Forge's claims |
| `out/boot-d49.img` | ⚠️ size 16 MiB ✅, sha matches sidecar ✅, banner `codex@q5-d49` ✅, `q5-d47` strings absent ✅, D49 tables compiled in / a106 tables absent ✅ — **but wrong ramdisk base (D-1, HIGH)** |
| 53 soak tests | ✅ PASS — 53 passed |
| Wider `tests/` tree | ✅ CONFIRMED pre-existing — 71 passed, 15 errors, all `fixture 'tmp' not found`; `tests/` diff vs 2ca3d13^ is empty (last tests/ commit is 3daf409) |
| Rollback path | ⚠️ the manifest pin (510c6a57) is correct and on-hand (verified ×2), **but the task's parenthetical "out/boot-d47.img (v1.0.5 pin)" is wrong** — out/boot-d47.img is the *v1.0.4* pin (96e0418e); see D-1/D-3 |
| Privacy | ✅ PASS — no MAC/IPv4/SSID/package/uid tokens in any committed D49 file |

**Blocking defect count: 1 (HIGH). Non-blocking: 1 MEDIUM, 3 LOW, 1 INFO.**

---

# 2. Test plan and execution

Planned from the task + spec §10.3/§11; all executed host-side. "Added" = tests I created beyond
the requested set (adversarial/unfix checks and binary-level proofs).

| # | Test | Purpose | Result | Evidence |
|---|---|---|---|---|
| T-01 | Repo state | branch/HEAD/commit identity | PASS | `git rev-parse HEAD` = 2ca3d13…; branch m7-wifi-rejoin; tree clean (untracked .specs only) |
| T-02 | Commit scope | §10.1 file set only; no out-of-scope | PASS | `git show --stat`: 9 files (patch, CSV, generator, test, series, wrapper, 75-chain, DELTA-NOTES, forge report); `tests/`, `docs/`, `manifests/`, firmware diffs empty |
| T-03 | Series = d47 + D49 | D47 deltas preserved by construction | PASS | `diff kernel-d47.series kernel-d49.series` = one appended line 39 |
| T-04 | Independent tree prepare | committed patches reproduce the build tree | PASS | `prepare_kernel.py` with kernel-d49.series in my scratch; board headers byte-identical to Forge's build tree (cmp OK ×2) |
| T-05 | Patch scope | only the intended board file | PASS | single `--- a/` = `arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h`; 2 hunks; D-series header comment present |
| T-06 | Patch forward apply | pristine a106 + patch = committed patched header | PASS | pure-Python diff applier: BYTE-IDENTICAL |
| T-07 | Patch reverse apply | patched header − patch = pristine a106 | PASS | pure-Python reverse walk: BYTE-IDENTICAL |
| T-08 | Anchor CSV vs Appendix A | 31 anchors, numbers match | PASS | all 31 (t_s ↔ h:m, mV, DOD) cross-checked against the spec table; T_total_s=188400.9 committed |
| T-09 | Tables vs Appendix B | payload = spec | PASS | independent parse of spec markdown: all 8 tables equal row-for-row |
| T-10 | Tables vs §5.6 re-derivation | value-lock (§10.3-6) | PASS | G6 green on my tree; also re-derived via gen_gauge_tables from my tree's a106 + committed CSV |
| T-11 | Structural invariants (independent) | monotonic DOD, strict decrease, shared multisets, no dup rows | PASS | my own checker (no build/ code reuse): 41 checks, all pass |
| T-12 | R-table contract | ×0.85 scale, floor 110, retag | PASS | `R == max(110, round(0.85·R_a106))` row-for-row ×4; voltages retagged ×4 |
| T-13 | a106 defect claims | F4 misalignment + duplicate tail | CONFIRMED | a106 t0 keys 0,2,4,6,7,9,11,13 vs t2 0,2,3,5,6,8,10,11; tail rows …(100,3251),(100,3253),(100,3253),(100,3254) |
| T-14 | Div-zero hazard mechanism | spec §5.6-3 claim at source | CONFIRMED (with citation slip, D-6) | `fgauge_read_d_by_v` divides by `p[i].voltage − p[i+1].voltage` → 0 on duplicate-voltage rows; spec names `fgauge_read_v_by_d` |
| T-15 | Row-wise interpolation claim | ADR-OQ3-3 basis | CONFIRMED | `fgauge_construct_battery_profile` interpolates row `i`↔row `i` across tN tables; misaligned keys mix DODs |
| T-16 | G1–G9 on my tree | §10.3 contract | PASS | all nine PASS lines; delta summary matches gate log |
| T-17 | Unfix: unpatched d47 tree | gate fires on missing D49 | PASS | exit 1, explicit "D49 not applied: q5 table is still the verbatim a106 clone" |
| T-18 | Unfix: 1 mV tamper (t2 row0) | gate fires on value typo | PASS | exit 1 at the retag contract (G5), before G6 — matches Forge's claim |
| T-19 | Unfix: moved DOD, single table | alignment gate fires | PASS | exit 1, "battery_profile_t2: DOD keys misaligned" |
| T-20 | Unfix: moved DOD, all four tables | committed-key-list gate fires | PASS | exit 1, "key span 1..100" |
| T-21 | Unfix: R value tamper | value-lock fires | PASS | exit 1, G6 first-diff row printed |
| T-22 | Unfix: NTC tamper | G7 NTC half fires | PASS | exit 1, "Batt_Temperature_Table region(s) changed vs a106" |
| T-23 | Unfix: zero-buffer tamper | G7 zero-buffer half fires | **FAIL of the test** (D-2) | G7 passes vacuously (0 regions extracted on both sides); suite still exits 1 via G9 |
| T-24 | Unfix: edit outside the eight arrays | G9 fires | PASS | exit 1, "table header differs from a106 outside the eight initializer regions" |
| T-25 | Unfix: Q_MAX tamper (2000→2400) | G8 fires | PASS | exit 1, "Q_MAX uniform rule violated: [2400, 2000, …]" |
| T-26 | Unfix: anchors CSV voltage tamper | G6 fires on input tamper | PASS | all eight tables diverge from the re-derivation |
| T-27 | Unfix: anchors CSV dod_pt tamper | load_anchors validation fires | PASS | "dod_pt 9.99 disagrees with t_s (…= 9.7133)" |
| T-28 | Soak tests | 53 stay green | PASS | `pytest tests/soak/` → 53 passed |
| T-29 | Wider tests/ tree | pre-existing errors predate commit | PASS | 71 passed, 15 errors, all `fixture 'tmp' not found` (6+6+3 across test_delta_wifi_rejoin / test_delta_zram / test_gate6_replay); `git diff 2ca3d13^ 2ca3d13 -- tests/` empty; last tests/ commit 3daf409 |
| T-30 | boot-d49.img composition | right kernel, right base? | **FAIL (D-1)** | zImage inside the image sha-identical to the gate-passed build (b5530761…); banner `codex@q5-d49`; **ramdisk = d47-era (d3ccf93b), not the v1.0.5 ramdisk (6099e6d5)** |
| T-31 | Compiled payload carries D49 tables | binary proof of the payload | PASS | all 8 tables found in the built Image at consecutive 600-byte strides; a106 tables ABSENT; `<DOD,Voltage> at %d = <%d,%d>` string present |
| T-32 | Banner/strings expectations | q5-d49 in, q5-d47 out | PASS | `q5-d49` ×2, `q5-d47` ×0 in the Image; fail-class strings = exactly the battery_meter.c literals (rodata-residue prefix tolerated by containment) |
| T-33 | Gate log | all gates green | PASS | out/d49-gate-run.log (209 lines): touch, wifi-MAC, kpd G1–G6, gauge G1–G9, parity, sha, "not flashed" |
| T-34 | Determinism contract | fixed user/host/timestamp | PASS | banner `(codex@q5-d49) … #1 SMP PREEMPT 2026-11-26 17:00:00 UTC` |
| T-35 | Rollback artifact on-hand | v1.0.5 pin exists and hashes right | PASS | `out/v1.0.5/boot.img` and `out/Q5-Gen7-Lithium7-v1.0.5/boot.img` both = 510c6a57… (manifest pin) |
| T-36 | Device boot state | what D49 must be built against | ESTABLISHED | v1.0.5-install.json: boot 510c6a57 readback-verified 2026-12-15; v1.0.6/v1.0.7 ship no firmware ("declared identical to v1.0.5") |
| T-37 | Ramdisk delta d47→v1.0.5 | what the stale base loses | CONFIRMED | cpio diff: only `init.modem.rc` differs (+26 B): `disabled` added to `ccci_fsd` and `ccci_mdinit` (the v1.0.5 modem lockdown) |
| T-38 | Corrected repack (scratch demo) | fix is mechanical, kernel unaffected | PASS | repack v1.0.5 base + delivered zImage → kernel identical, ramdisk = v1.0.5; sha256 ce7a0700… (expected hash of the corrected artifact) |
| T-39 | Header args preserved | E4 contract | PASS | bytes 64:576 identical across d47 base, v1.0.5 boot, and d49 image; cmdline identical |
| T-40 | Privacy scan | no identifiers in committed files | PASS | no MAC/IPv4/SSID/package/uid patterns in any of the 9 committed files (added-lines-only for DELTA-NOTES) |
| T-41 | Deviation 1 fact-check | donor crossings + violation counts | CONFIRMED | a106 polylines cross (t0−t2 up to +15 at key 6, +146 resolved at deep tail; t2−t3 up to +22); final tables violate the literal band in 63 (table,row) pairs = 10+14+39 (Forge's "63 of 75"), 40 distinct rows; realized envelopes t0 [−49,+5], t1 [−65,+16], t3 [−22,+9] — exactly Forge's claimed values |

Skipped (not host-checkable, owner-sequenced per §10.5): M-G2 flash + V-G1 boot smoke, V-G2…V-G5,
CAL-1 A/B, AC-1…AC-9 verdicts, M-GAUGE/T-G1 re-baselining, `manifests/release-v1.0.8.json` (M-G6,
Quill — correctly absent at this stage).

---

# 3. Defects

## D-1 — HIGH — `out/boot-d49.img` repacked against a stale base; its ramdisk reverts the v1.0.5 modem lockdown

**Issue.** The D49 image was built by `88_kernel_delta_gauge.sh … out/boot-d47.img` (Forge report §5
command), i.e. repacked against `out/boot-d47.img` (sha 96e0418e… — the **v1.0.3/v1.0.4** boot, per
`manifests/release-v1.0.4.json` and wifi-m7-rejoin.json "byte-identical to the partition already on
the device (published v1.0.3 boot)"). The boot partition actually on the device is the **v1.0.5**
boot.img, sha 510c6a57… (v1.0.5-install.json: flashed 2026-12-15, readback_verified; v1.0.6 and
v1.0.7 ship no firmware and declare the pins unchanged). The two images share the identical D47
kernel (d41e771d…) but differ in the ramdisk: the v1.0.5 ramdisk's `init.modem.rc` adds `disabled`
to `ccci_fsd` and `ccci_mdinit` — that IS the v1.0.5 "modem lockdown" release feature
(`build/patch_wifi_only_boot.py`, F6a). The delivered boot-d49.img carries the pre-v1.0.5 ramdisk
(d3ccf93b, no `disabled` lines) instead of the v1.0.5 ramdisk (6099e6d5).

**Impact.** Flashing the delivered image would (a) silently regress a shipped, owner-accepted
v1.0.5 feature — the two cellular modem daemons would auto-start again (v1.0.5's post-install proof
"modem_process_count: 0" would no longer hold); (b) change the CAL-1 phase-B discharge load profile
relative to run 2 (the calibration basis), since run 2 ran with the lockdown active — contaminating
the AC-2 anchor comparison and the §5.3 awake-bound validity the spec depends on; (c) make the
"boot-partition-only, ramdisk-unchanged" framing (G-R3, §8.1) false in effect: the device's ramdisk
content would change at flash time even though no ramdisk byte was edited relative to the (stale)
base.

**Evidence.** Boot-image decomposition (my scratch tooling): d47 base = kernel d41e771d + ramdisk
d3ccf93b (1389288 B); v1.0.5 boot = kernel d41e771d + ramdisk 6099e6d5 (1389290 B); boot-d49.img =
kernel 42a757f0 + ramdisk d3ccf93b. Ramdisk cpio diff: exactly one file differs, `init.modem.rc`
(3555 → 3581 B), +2 `disabled` lines on `ccci_fsd`/`ccci_mdinit`. Corrected repack demo
(T-38): v1.0.5 base + the delivered zImage → kernel byte-identical, ramdisk = v1.0.5; expected
corrected sha256 `ce7a070013760915fcfaed07c2f499826ef933af085a1c8b1c6ad60db5046e0c`.

**Likely root cause.** A spec premise error executed faithfully: spec §8.1 says "repack against the
standard base boot image" and §8.2 calls the v1.0.5-pinned boot.img "the D47 boot.img" — the spec
author believed the v1.0.5 boot.img was byte-identical to out/boot-d47.img. It is not: v1.0.5's
ramdisk edit (`patch_wifi_only_boot.py`) happened **outside** the kernel-delta chain, so the chain's
notion of "the base" (previous delta image, D47-era precedent: d42-r3 base → boot-d47) went stale on
2026-12-15. Forge followed the precedent and did not audit the base against the device state (the
report's "Base integrity: out/boot-d47.img byte-identical before/after" verifies the base wasn't
corrupted, not that it's the right base).

**Recommendation.** Before M-G2: re-run the chain against the v1.0.5 base —
`Q5_BUILD_WORK=<fresh> bash build/88_kernel_delta_gauge.sh .reference-kernel-3.10.54 out/v1.0.5/boot.img`
— re-verify gates (kernel is deterministic; the zImage should hash b5530761… again), re-pin
`out/boot-d49.img.sha256` (expect ce7a0700… per T-38), and update the Forge report/commit-message
base references. Add a cheap permanent guard to the 75 chain or the wrapper: assert the repack
base's ramdisk equals the current release manifest's boot.img ramdisk (or simply document "base =
the manifest-pinned boot.img of the installed release" as the house rule). Also fix the spec §8.1/§8.2
wording at the next spec edit ("standard base" → "the manifest-pinned boot.img of the release
currently installed"; stop calling 510c6a57 "the D47 boot.img").

## D-2 — MEDIUM — G7's zero-buffer check is vacuous (dead gate half); Forge report overstates it

**Issue.** `test_gauge_tables.py` G7 claims "battery/r_profile_temperature zero buffers
byte-identical to a106", but `_extract_regions` uses the pattern `{struct} {name}\[\] = \{{` (space
before the brace). The NTC tables are declared `…[] = {` (brace on the same line) and extract
correctly (2 regions each, compared — my NTC tamper fired G7, T-22); the zero buffers are declared
`…[] =\n{` (brace on the next line) and extract **0 regions on both sides**, so the comparison is
`[] == []` — always true. The check never runs.

**Impact.** No build-safety impact today: G9's region-stripped byte-identity covers the zero buffers
(proven — my zero-buffer tamper `{0,0}→{0,1}` fails the suite via G9, exit 1, T-23). But the PASS
line asserts a check that is not performed; if G9 were ever weakened, the §10.3-7 zero-buffer
protection would silently vanish, and the Forge report's G7 description ("two zero buffers
byte-identical") is inaccurate as written.

**Evidence.** Direct extraction test: 0 regions for both zero-buffer names in both a106 and q5
files; G7 passes with the zero buffer tampered; full suite still exits 1 (G9).

**Recommendation.** One-line fix: use the G9-style pattern (`=\n\{`, or `=\s*\{` with re.S) in
`_extract_regions`, and assert the extracted region count is non-zero (2 NTC, 1+1 buffers) so a
pattern drift can never again degrade to a vacuous pass. Re-run the negative test for the buffer
case and record it.

## D-3 — LOW — the rollback instruction's parenthetical names the wrong artifact

**Issue.** The task (and, in spirit, spec §8.2's label) says "reflashing `out/boot-d47.img` (v1.0.5
pin in `manifests/release-v1.0.5.json`)". `out/boot-d47.img` is the **v1.0.4** pin (96e0418e,
`manifests/release-v1.0.4.json`); the v1.0.5 pin is **510c6a57** =
`out/v1.0.5/boot.img` = `out/Q5-Gen7-Lithium7-v1.0.5/boot.img` (both verified on-hand).

**Impact.** Operator-facing: an operator following the parenthetical and reflashing out/boot-d47.img
as "rollback" would not restore the device's current state — they would additionally lose the v1.0.5
modem lockdown (same ramdisk as D-1). The documented path itself (reflash the manifest-pinned
v1.0.5 boot.img) is correct and byte-restores the pre-D49 state.

**Recommendation.** Rollback = reflash `out/v1.0.5/boot.img` (verify sha256 510c6a57… first). Never
use out/boot-d47.img as the rollback artifact for a device running v1.0.5+. Correct the §8.2 label
("the D47 boot.img" → "the v1.0.5 boot.img, kernel D47") at the next spec edit.

## D-4 — LOW — the D49 patch header comment overstates the thermal invariant

**Issue.** The patch's `#` header lists "thermal order t0,t1 <= t2 <= t3" among the invariants — the
spec §10.3-4 literal band that the payload itself violates in 40 of 75 rows (per the recorded
deviation; the DELTA-NOTES entry and the test docstring state the envelope truth).

**Impact.** Documentation only; the patch header travels with the patch forever and a future reader
could "restore" the literal band and break the build. **Recommendation.** When the patch is next
touched (or in the D-1 re-pin commit), reword to the envelope + top-shelf form, or point at the
DELTA-NOTES deviation note.

## D-5 — LOW — Forge report inaccuracies (no functional impact)

(a) "one pre-existing `-Wunused-variable` warning in untouched battery_meter.c" — the d49 build log
shows three `-Wunused-variable` warnings (mt_pm_init.c:309, camera_isp.c:6734, swap.c:913) and
**none in battery_meter.c** (934 warnings total, typical vendor-kernel noise). (b) The tmp-fixture
error list names `test_delta_wifi_rejoin.py` / `test_gate6_replay.py` but omits `test_delta_zram.py`
(6 of the 15 errors). Counts and signatures are otherwise exact. **Recommendation.** Correct both
lines in the Forge report when it is next updated (with the D-1 re-pin).

## D-6 — INFO — spec §5.6-3 cites the wrong lookup function for the div-zero hazard

The duplicate-voltage tail zeroes the divisor in `fgauge_read_d_by_v` (divides by
`p[i].voltage − p[i+1].voltage`); the spec names `fgauge_read_v_by_d` (which divides by the
percentage difference — also made safe by the fix, since the (100,100) segments are unreachable
after the (99,100) segment matches first). The hazard class, the a106 evidence, and the strict-
decrease fix are all correct; only the function name is off. Note for the next spec edit.

---

# 4. Judgement of Forge's recorded deviations

| # | Deviation (Forge report §6) | Karen verdict |
|---|---|---|
| 1 | §10.3-4 literal thermal band unsatisfiable; implemented envelope [−80,+30] + top-shelf direction | **Defensible implementation; the spec must be corrected.** Independently verified: the a106 donor polylines cross (t0−t2 up to +15 at key 6; t2−t3 up to +22 in the tail), the §5.6-4 construction cannot satisfy the literal band, and Appendix B itself violates it in 63 (table,row) pairs (10+14+39 — Forge's count is exact) across 40 distinct rows. A gate the spec's own normative payload fails is a spec bug, not a payload bug; "fixing" the data to pass the literal band would have meant deviating from §5.6/Appendix B. The implemented contract preserves the corruption-catching intent (envelope + §6.2 top-shelf direction, where the spec actually states direction) and is backstopped by G6 value-lock — a swapped t0/t3 is caught by G4b and any payload drift by G6. Required follow-up: amend spec §10.3-4 at the next spec/gate edit to the envelope + top-shelf form (the DELTA-NOTES entry + test docstring already record it; queue the spec text). |
| 2 | Anchor CSV carries `#` metadata + column header | **Accept.** T_total is a §5.6 transform input and committing it as metadata is better than hardcoding; the dod_pt column is cross-validated against t_s/T_total at a 0.005 pt bound (verified: T-27), so hand-edits of either column fail loudly; data rows are numbers-only (privacy rule honored). |
| 3 | Parity-strings gate runs post-build | **Accept — physically necessary.** The gate checks the built Image's strings; the blob does not exist pre-build. The other four §10.2-3 gates run pre-build as specified. The spec's placement was impossible, not the implementation. |
| 4 | "Existing check in the chain" didn't exist; implemented new | **Accept.** The Image-strings parity lived in the retired 50/60–74 scripts, outside the d36+ path — a spec premise error, correctly implemented in the §4.1.2 family form. The rodata-residue containment approach is sound (verified against the actual Image strings, T-32). |
| 5 | G6 compares parsed numeric rows, not byte text | **Accept.** The patch replaces whole initializer interiors (whitespace normalization inherent); byte-level protection is separately guaranteed by G9 (verified: T-24). |
| 6 | Pre-existing tests/ errors reported, not fixed | **Accept — confirmed pre-existing.** 71 passed / 15 errors, all `fixture 'tmp' not found`; `tests/` is byte-unchanged by 2ca3d13 (last tests/ commit 3daf409). Minor: the file list omits test_delta_zram.py (D-5b). |
| 7 | 50/60–74 D5-cmp scripts untouched | **Accept — per spec §6.4** ("noted in DELTA-NOTES, not implemented now"); the supersession is recorded in the D49 DELTA-NOTES entry. |

---

# 5. Scope, rollback and privacy (task items)

- **Scope:** commit 2ca3d13 touches exactly the §10.1 file set (9 files). No `tests/soak/*`, no
  `docs/`, no firmware, no `manifests/`, no system/logo paths. D49 is the only kernel-content change
  (the patch); everything else is host tooling. `out/` untracked (0 tracked paths) — consistent with
  the D47 precedent.
- **Rollback:** the documented path is coherent once D-3's mislabel is corrected: reflash the
  v1.0.5 boot.img pinned in `manifests/release-v1.0.5.json` (510c6a57…), on-hand at
  `out/v1.0.5/boot.img` and in the release zip (both re-hashed during this review). System/logo
  never moved (D49 touches neither; the commit diff proves it). Source-level revert (drop the last
  series line → rebuild d47) verified viable: the series diff is one line and the d47 tree is
  byte-identical outside the table header.
- **Privacy:** all nine committed files scanned — no MAC, IPv4, SSID, package or uid tokens. The
  anchor CSV is numbers-only in its data rows, as committed.

---

# 6. What remains (owner-sequenced, not Karen-blocked)

1. **Fix D-1** (re-repack against the v1.0.5 base, re-gate, re-pin; expected sha ce7a0700…), plus
   the D-2 test fix and the D-4/D-5 wording corrections — then this verdict flips to PASS for the
   host side.
2. M-G2: operator flash + §7.2-1 boot smoke (V-G1: `<DOD,Voltage> at 24` rows — spot-check DOD 0 ≈
   4230, 65 ≈ 3939, 70 ≈ 3615, 100 ≈ 3391 interpolated; no ZCV/R fail lines; AC-9 one-jump rule).
3. CAL-1 A/B → Q_meas, §6.3 decision rule (D50 trigger), AC-1…AC-8, M-GAUGE under §7.3 bands,
   T-G1 limbs — Karen's installment 2 on that evidence.
4. M-G6: `manifests/release-v1.0.8.json` (system/logo re-listed hash-identical to the v1.0.5 pins),
   release notes, gate-text amendments (incl. the §10.3-4 spec correction and the §8.1/§8.2 base
   wording).

---

## Release recommendation

**Not ready for M-G2 flash as delivered — one mechanical fix required** (D-1: re-repack against the
v1.0.5 base and re-run the gate chain; the kernel payload itself is verified correct and unchanged).
The table transplant, gate suite, series mechanics, scope discipline and privacy are all verified
green; the failure is isolated to the boot-image packaging base and is cheap to remediate. After the
D-1 re-pin (and ideally the D-2 test fix), the host-side milestone should return for a confirmation
pass — expected to be a hash check plus gate-log review, not a re-review.

*Karen — installment 1, host side. No device was touched; the repo is unmodified except this report.*
