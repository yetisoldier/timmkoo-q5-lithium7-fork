# Forge — OQ-3 gauge calibration (D49), milestone M-G1 — report

Workspace: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`.
Basis: `.specs/bob-oq3-gauge-spec.md` §5.6/§6/§10 + Appendix A/B. Engagement scope: the
full §10 file set and the M-G1 host build. **No device actions, no flashing**; v1.0.7
soak tooling and docs untouched (verified by `git status`: zero modifications outside
the §10 file set, this report, and the amended delta pipeline files listed below).

Update 2026-12-20 (validation fix): Karen's host-side validation
(`.specs/karen-oq3-d49-report.md`, installment 1) confirmed the table work and gates,
but returned FAIL on a single HIGH defect (D-1: the M-G1 image was repacked against the
stale v1.0.4-era boot base). All of D-1…D-5 are fixed in the validation-fix commit —
§9 records each fix with fresh reproducible evidence, and §1/§3/§4/§5 mark the affected
material. The host side now returns to Karen for the expected confirmation pass
(hash check + gate-log review).

## 1. Status — M-G1 complete

| Item | State |
|---|---|
| `patches/kernel/calibration/q5-zcv-anchors-run2.csv` | ✅ 31 anchors, generated from Appendix A and cross-checked (§2) |
| `build/gen_gauge_tables.py` (§5.6 transformer) | ✅ three-way value-identity proven (§2) |
| `patches/kernel/D49-gauge-zcv-calibration.patch` | ✅ 1 file, data-only; apply/reverse proven (§3) |
| `build/test_gauge_tables.py` (§10.3 contract) | ✅ G1–G9 green; negative-tested (§4) |
| `build/kernel-d49.series` / `build/88_kernel_delta_gauge.sh` | ✅ d47 series + D49; wrapper per house pattern |
| `build/75_kernel_delta_coherent_dma.sh` amendments (§10.2) | ✅ tag d49; all d47 gates re-run for d49; new pre-build + β-blob gates |
| `patches/kernel/DELTA-NOTES.md` D49 entry | ✅ §10.4 content incl. supersession + known-deviation note |
| **M-G1: `out/boot-d49.img`** | ✅ **built green**; re-pinned per Karen OQ-3 D-1 — base = the v1.0.5 boot (`510c6a57…`), sha256 `ce7a0700…46e0c` (§5, §9.1) |
| Karen OQ-3 validation fixes D-1…D-5 | ✅ all fixed in the validation-fix commit (§9); D-6 spec note queued for the M-G6 spec edit |
| Report deviations | §6 |

## 2. Anchor CSV and the generator (§10.1, §5.6)

- `q5-zcv-anchors-run2.csv`: column header + 31 data rows `t_s,volt_mv,dod_pt` plus `#`
  metadata comments (provenance note and `T_total_s=188400.9` — the run-2 H2 on-battery
  realtime, the §5.5 transform input; see deviation 6.2). The second-resolution times
  and voltages were extracted **programmatically** from Bob's design-derivation script
  (scratch `derive_zcv.py`, the exact generator of Appendix A) and every row was
  cross-checked against the spec's Appendix A table: all 31 (t(h), mV, DOD-2dp)
  triples match exactly (0 mismatches; the verification script asserted equality).
- `gen_gauge_tables.py` implements §5.6 verbatim (anchor polyline → sample at the a106 t2
  key multiset → strict 1 mV decrease with `round()` half-even, matching the design
  phase → thermal deltas interpolated from a106 DOD-polylines (last-row-wins on
  duplicate keys), clamp ≥ 3000 mV, re-monotonized → R tables ×0.85, floor 110,
  voltages retagged), is deterministic (no clock/random; IEEE-754 doubles), and prints
  structural self-checks. It is importable — `test_gauge_tables.py` reuses its parse/
  load/generate functions for the §10.3-6 value-lock.
- **Value identity, three independent ways** — parsed rows equal, all eight tables:
  1. my committed generator (+ my committed CSV),
  2. Bob's design-phase derivation (`gen_tables2.py` → `d49_tables_final.txt` scratch output),
  3. the Appendix B tables transcribed from the spec markdown.
  Result: `ALL EIGHT TABLES EQUAL: mine == bob-scratch == AppendixB`. Nothing was typed
  by hand; Appendix B's comment labels ("32 anchors" for t2 vs 31 rows in Appendix A)
  are spec-annotation cosmetics not carried into the file.

## 3. The D49 patch (§6.1, §10.1)

- Old side = the pristine a106 `cust_battery_meter_table.h`, proven byte-identical to the
  pinned kernel-revision archive blob (`git show 96e5355…:kernel-3.10/…` cmp OK).
- New side = same file with the **interiors of the eight array initializers** replaced by
  the generator output (declaration lines, `};` closers, NTC tables, zero buffers,
  section comments all byte-untouched). Verified: files byte-identical outside the eight
  initializer regions.
- Patch shape: D-series `#` header comment (defect, mechanism, evidence, table
  generation/verification story, invariants, revert criterion, spec pointer — per §6.1)
  + `diff -u` with `a/…`/`b/…` labels, no timestamps; 2 hunks; the only `--- a/` file is
  `arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h`.
- Apply proof: `patch -p1 --batch` into a scratch copy of the pristine header reproduces
  the new bytes exactly; `patch -R` restores the pristine bytes. At M-G1 the patch pinned
  sha256 `fb2642176642badbef73b3ae6d77bfc13afd6a85ce3b94180bf2cc68147d24fe` in
  `prepared.json`; the Karen OQ-3 D-4 fix reworded the `#` header comment (no hunk
  change) and re-pinned it as `4afb4b1d96a03050364eb6d3a191b21bdbb3384af289c3b318cfcd218ee78cd8`,
  with forward/reverse apply re-proven byte-identical and the prepared tree unchanged
  (§9.4).

## 4. The table contract test (§10.3) — `build/test_gauge_tables.py`

Gates G1–G9, one PASS line each, aborting the build on any failure:
G1 75×4 + committed key list (with the 0,2,3,5,6,8,10,11,13 prefix canary); G2 strict
decrease; G3 endpoints (t2 4230/3378 in band; [3000, 4245]); G4 thermal ordering —
**implemented as the donor-following envelope (see deviation 6.1)**; G5 R
range/retag; G6 **value-lock** (generator re-run from the committed CSV + the same
prepared tree's pristine a106 header, compared row-for-row, parsed numerically); G7 NTC
(both variants) + the two zero buffers byte-identical — per-name extraction counts
pinned (2 NTC variants, 1+1 zero buffers) so a regex drift can never again degrade the
check to a vacuous 0-vs-0 pass (Karen OQ-3 D-2 fix, §9.2); G8 meter defines (incl.
Q_MAX uniform ∈ {2000}); G9 region-stripped byte-identity for the table header and
"meter.h == a106 +
D4.patch exactly" (D4.patch applied to a fresh a106 copy and compared), plus the
§10.3-9 difference summary printed for the build log.

Negative tests: (a) against a d47-prepared tree it aborts with the explicit
"D49 not applied: q5 table is still the verbatim a106 clone" precondition; (b) a 1 mV
tamper of `t2` row 0 fails (retag contract trips before G6); after restore the suite is
green again. Fix-commit negatives, all reproduced this session (§9.2): (c) a zero-buffer
`{0,0}`→`{0,1}` tamper now exits 1 at G7 itself ("battery_profile_temperature region(s)
changed vs a106 (1 -> 1)") — at M-G1 G7 passed that tamper vacuously and only G9 caught
it; (d) an NTC value tamper still exits 1 at G7 ("Batt_Temperature_Table region(s)
changed vs a106 (2 -> 2)"); (e) reviving the old same-line-brace-only extraction
pattern exits 1 at the new region-count assert ("extracted 0 a106 / 0 q5 region(s),
expected 1"), so the vacuous-pass path is dead.

## 5. M-G1 host build gate — original run, the D-1 defect, and the fix-commit re-run/re-pin

M-G1 command (D47 precedent) — **wrong repack base, Karen OQ-3 D-1 (HIGH):**

```
Q5_BUILD_WORK=~/.hermes/cache/scratch/opencode/forge-d49/build-d49 \
  bash build/88_kernel_delta_gauge.sh .reference-kernel-3.10.54 out/boot-d47.img
```

- Wrapper chain (§10.2): prepare (39-patch series, identity pinned) → q5_defconfig
  (JUMP_LABEL-not-set + DEBUG_RODATA asserts) → touch-key protocol test → wifi-MAC test
  (d43/d47/d49 branch, live-unit fixture) → D45/D46/D47 invariant block (incl.
  `test_kpd_filter.py` G1–G6) → D47 gates 1–8 → **d49 gates: §10.3 test, scope gate,
  no-defconfig gate, supersession gate** → `make zImage` (`codex@q5-d49`, fixed
  timestamp) → **β-blob parity strings gate** → repack vs the base boot image.
- All gates green in `out/d49-gate-run.log` (209 lines); three wrapper invocations were
  needed at M-G1 (§6.3c: two parity-extractor fixes — kernel builds correct in every
  run; the final run rebuilt the full 1885-object build and repacked). M-G1 artifact
  `0374be3c…65cef` — **superseded**: its base `out/boot-d47.img` is the v1.0.3/v1.0.4-era
  boot (sha256 `96e0418e…`, `manifests/release-v1.0.4.json`), not the boot actually
  installed on the device — the v1.0.5 boot carrying the modem-lockdown ramdisk
  (`manifests/release-v1.0.5.json` pin `510c6a57…`). The "previous delta boot" precedent
  silently carried the d47-era ramdisk (d3ccf93b…) and reverted the shipped v1.0.5
  lockdown (see §9.1 for the byte-level proof). The defective artifact is kept for audit
  as `out/boot-d49-stalebase-0374be3c.img` (untracked, like all `out/` content).
- **House rule going forward** (root-cause remediation, Karen D-1): the repack base is
  the **manifest-pinned boot.img of the release currently installed on the device**, not
  the previous delta image. Kernel bytes to reuse for a corrected artifact are the
  sha-pinned zImage of the gate-passed artifact — see the reproducibility findings below.

Fix-commit re-runs (committed tree changed only by the D-2 gate fix and the D-4
patch-header reword — both proven content-irrelevant to the prepared kernel tree,
`diff -r` of two independently prepared trees: empty, §9.4):

1. Full chain against the correct base, fresh work dir
   (`Q5_BUILD_WORK=…/forge-d49/build-d49-v105-base … out/v1.0.5/boot.img`): all gates
   green; chain artifact sha `e0eca8df…`. **Reproducibility finding #1:** the vendor
   kernel embeds ~1002 absolute `__FILE__`-style work-path strings, so building at a
   different work-dir path yields a structurally different binary (uncompressed Image
   14 201 272 B vs the gate-passed 14 193 080 B). Karen's "zImage should hash b5530761…
   again" can only hold from the gate-passed work path.
2. Full chain again **at the gate-passed work path** (`…/forge-d49/build-d49`, full
   1885-object rebuild): all gates green; Image size exactly equals M-G1's
   (14 193 080 B); it differs from the gate-passed Image in exactly 7 spans — six
   2-byte wall-clock `__TIME__` strings (`BUILD TIME`-class literals in untouched
   vendor drivers: mali, ccci, wifi swcr; M-G1 compiled 22:06:xx → rerun 22:22:xx) plus
   the 20-byte GNU build-id recomputed from them. **Reproducibility finding #2:**
   vendor sources embed `__DATE__`/`__TIME__` and gcc 4.8 has no `SOURCE_DATE_EPOCH`, so
   a zImage can never be byte-reproduced across wall-clock rebuilds; the determinism
   contract (fixed KBUILD user/host/timestamp) covers the banner, not the binary. Chain
   artifact sha `0b224c41…` (v1.0.5 base + that rebuilt zImage) — diagnostic only.
3. **D-1 re-pin — the artifact of record (Karen's T-38 construct, reproduced
   bit-exactly):** the gate-passed zImage bytes themselves, recovered from the archived
   defective image (kernel region minus the 512-byte MTK section header; sha256
   `b553076196aa1d55dc3641d4dbc7f64b66865d6024e895ba83ef03e933a21f32` — verified), then
   `python3 build/repack_live_boot.py out/v1.0.5/boot.img <that zImage> out/boot-d49.img`
   with the unchanged packer → sha256
   **`ce7a070013760915fcfaed07c2f499826ef933af085a1c8b1c6ad60db5046e0c`**
   (= Karen's T-38 prediction, bit-exact) = `out/boot-d49.img.sha256` (re-pinned).
   Verification battery (§9.1): ramdisk region byte-identical to the v1.0.5 boot
   (6099e6d5…) and different from the stale base (d3ccf93b…); `init.modem.rc` +26 B =
   exactly the two `disabled` lines on `ccci_fsd`/`ccci_mdinit`; decompressed kernel
   Image == the M-G1 gate-passed Image (`7de19980…`) bit-for-bit; banner still the
   determinism contract (`codex@q5-d49 … 2026-11-26 17:00:00 UTC`); `<DOD,Voltage> at
   %d` present, `q5-d49` ×2, `q5-d47` ×0; ANDROID header args bytes 64:576 == base
   (E4); base `out/v1.0.5/boot.img` sha `510c6a57…` byte-identical before/after (the
   packer is read-only on the source; re-verified twice).

- Logs: `out/d49-prepare.log`, `out/d49-config.log`, `out/d49-build.log` (7223 lines,
  full 1885-CC build incl. `battery_meter.o`/`battery_meter_hal.o`),
  `out/d49-gate-run.log` (209 gate lines + a dated appendix recording the diagnostic
  chain artifacts and the D-1 re-pin with its verification).
- Build warnings — corrected per Karen OQ-3 D-5(a) and re-verified against the actual
  log this session: 934 `warning:` lines total (same vendor-noise class as the d43/d47
  builds); **165** of them are `-Wunused-variable`, **including three in the untouched
  battery_meter.c** (`drivers/power/mediatek/battery_meter.c:3511` unused `xts`,
  `:3807` unused `battery_dir`, `:3822` `battery_meter_dts_driver` defined-but-not-used
  — all three byte-identical in the d47 build log, i.e. pre-existing). The M-G1 wording
  ("one … in untouched battery_meter.c") was wrong, and Karen's D-5(a) restatement
  ("three … and none in battery_meter.c") is likewise inaccurate: the sites she names
  (`mt_pm_init.c:309`, `camera_isp.c:6734`, `swap.c:913`) exist but are three of the
  165. Corrected in both directions here.
- Memory/time: no thrash; 12 parallel jobs on 12 cores, ~41 GiB RAM available; both fix
  chain rebuilds completed well within limits (no command failed on memory/timeout).
- Defconfig isolation, additionally proven: `q5_defconfig` byte-identical between the
  fresh d47 tree and the d49 tree (D49 adds zero defconfig delta).
- Not committed: `out/` is entirely untracked in this repo (0 files tracked; all
  release images live outside git) — consistent with D47's handling.

## 6. Deviations from spec, each with reason

1. **§10.3-4 thermal band ("tN ∈ {t0,t1} ≤ t2 ≤ t3 within ±2 mV") is unsatisfiable as
   literally written — implemented as the Appendix-B-true contract instead.** Measured
   evidence: the a106 donor DOD-polylines themselves cross — t0−t2 = +3 mV at keys 6,
   65…78; t2−t3 = +3 mV at keys 46/54/59 and up to +22 mV across the 100-DOD tail
   (63 of 75 rows violate the literal band against Appendix B). Additionally the §5.6-3
   strict-decrease walk reshapes the tail rows independent of the donor delta. The test
   asserts what §5.6-4/ADR-OQ3-3 actually construct and Appendix B verifiably
   satisfies: (a) per-row realized thermal delta |tN−t2| within [−80, +30] mV for
   tN ∈ {t0,t1,t3} (Appendix B realizes t0 [−49,+5], t1 [−65,+16], t3 [−22,+9]); (b)
   top-shelf direction (DOD ≤ 13, where §6.2 states it): t3 ≥ t2+3 (the §6.2 "+5..9"
   band minus a 2 mV rounding margin) and t0/t1 ≤ t2+3 (the donor's own crossing max).
   This preserves the corruption-catching intent; the payload itself remains value-locked
   by §10.3-6. Also recorded in the DELTA-NOTES D49 entry.
2. **Anchor CSV carries `#` metadata comment lines + a column header in addition to the
   31 data rows.** Reason: §5.6 requires `T_total` (the H2 on-battery realtime,
   188400.9 s) and committing it as CSV metadata keeps the transform input committed
   rather than hardcoded in the generator; the generator validates every `dod_pt`
   display value against `t_s/T_total` (0.005 pt bound), so a hand-edit of either
   column cannot pass. "Numbers only" is honored — no identifiers, data rows are
   numbers only.
3. **The §10.2-3 parity-strings gate runs post-build, right after `make zImage`, in a
   second `d49` block (not inside the pre-build block the spec lists).** Reason: the gate
   is defined as a β-blob check (`battery_meter` + `[FGADC]` present in the built Image,
   fail-class strings known-only) and the blob does not exist before the build; the
   house precedent for Image-strings parity (45/50/60–74 scripts) checks the built
   `arch/arm/boot/Image`. The other four §10.2-3 gates run pre-build as specified.
4. **"Existing check in the chain" context: no Image-strings parity check existed in the
   75 chain** (it lives in the older 50/60–74 scripts, outside the d36+ path). Reason:
   implemented new, in the §4.1.2 family form (`battery_meter|\[FGADC\]` presence +
   fail-class containment against the `battery_meter.c` literals). Fail-class matching
   must tolerate `strings(1)` runs with prepended rodata residue (e.g.
   `5[FGADC] fgauge get ZCV profile : fail !`), so the check is literal-containment of
   known source literals, with unknown fail-class lines aborting the build.
5. **G6 value-lock compares parsed numeric rows rather than byte text.** Reason: §10.3-6
   says "require the emitted eight tables to equal the patched header's eight tables
   exactly (row-for-row comparison per row)" / "the true anti-typo gate"; the committed
   emitter formats rows tab-separated (`{\t0\t,\t4230\t},`) while a106 originals use a
   different spacing; the patch replaces whole initializer interiors so whitespace
   normalization is inherent. Byte-level delta protection is separately guaranteed by
   G9 (region-stripped byte-identity vs a106).
6. **Pre-existing test-suite errors, reported not fixed:** `python3 -m pytest tests/` on
   HEAD-state gives 71 passed, 15 errors, all `fixture 'tmp' not found` — 6 in
   `test_delta_wifi_rejoin.py`, 6 in `test_delta_zram.py`, 3 in `test_gate6_replay.py`
   (no `tmp` fixture or conftest exists in the repo; zero `tests/` modifications by this
   engagement). Unrelated to D49; fixing other owners' harness is outside this task's
   constraints (v1.0.7 tooling untouched). (M-G1 wording omitted `test_delta_zram.py`;
   split re-verified this session per Karen OQ-3 D-5(b).)
7. Also noted (not a deviation): `build/50_kernel_delta.sh` and its D5 `cmp` clones in
   60–74 are untouched per §6.4 ("noted in DELTA-NOTES, not implemented now"); the
   retirement is recorded in the DELTA-NOTES D49 entry.

## 7. Constraint compliance

- No device actions, no flashing anywhere in this engagement (wrapper prints "not flashed").
- v1.0.7 soak-tooling files untouched: no changes to `tests/soak/*`, `pull_v2.py`,
  `docs/validation/*`, gate docs (`git status` clean outside the §10 file set).
- `out/` not committed (repo tracks zero `out/` paths; release images live outside git).
- Prior soak tests: the green set is untouched (§6.6: pre-existing `tmp`-fixture errors
  on unrelated test files predate this engagement).

## 8. Handoff to M-G2+ (not this engagement)

- M-G2: operator flashes `out/boot-d49.img` (+`.sha256` verify) and runs the §7.2-1 boot
  smoke (expect `<DOD,Voltage> at 24` rows matching the t1↔t2 interpolation of the
  committed tables; AC-9 one-jump rule).
- CAL-1 (M-G3/M-G4) → §6.3 Q_MAX decision rule (D50 one-liner if |Q_meas − 2000| > 100
  or Q_meas < 1400 advisory); T-G1 limb values per §7.3. Rollback if needed: reflash
  `out/v1.0.5/boot.img` after verifying sha256 `510c6a57…` (the manifest pin in
  `manifests/release-v1.0.5.json`). Never reflash `out/boot-d47.img` as "rollback" — it
  is the v1.0.4-era pin (`96e0418e…`) and would additionally revert the v1.0.5 modem
  lockdown (Karen OQ-3 D-3; §9.3). M-G2 flashes the re-pinned
  `out/boot-d49.img` (ce7a0700…) + `.sha256` verify.

## 9. Validation fixes — Karen OQ-3 host-side installment 1, D-1…D-5 (2026-12-20)

Karen's report: `.specs/karen-oq3-d49-report.md` (verdict: FAIL on the M-G1 artifact for
D-1 alone; table work, gates, series mechanics, scope and privacy all green). This
section records every fix with fresh, reproducible evidence gathered this session; the
defect analyses themselves live in Karen's report.

### 9.1 D-1 (HIGH) — re-repack against the v1.0.5 base; artifact re-pinned to ce7a0700…

- Root cause (as Karen established): the M-G1 chain followed the "previous delta boot"
  precedent and repacked against `out/boot-d47.img` (v1.0.4-era `96e0418e…`, ramdisk
  d3ccf93b…), silently reverting the v1.0.5 modem-lockdown ramdisk (6099e6d5…).
- **Fix (Karen's T-38 construct, executed byte-exactly):** recovered the gate-passed
  zImage `b5530761…a21f32` bit-exact from the archived defective image
  (`out/boot-d49-stalebase-0374be3c.img`: page-sized ANDROID header, kernel region minus
  its 512-byte MTK header, sha-verified), then `repack_live_boot` — see §5 step 3 for the
  exact unchanged-packer command — against `out/v1.0.5/boot.img`. Result sha256
  **`ce7a070013760915fcfaed07c2f499826ef933af085a1c8b1c6ad60db5046e0c`**: Karen's
  expected corrected-artifact hash reproduced bit-exactly. Sidecar re-pinned in the
  house format.
- **Full chain re-run for the gate requirement** (twice, §5 steps 1–2): all d47+d49
  gates green, incl. the D-2-hardened §10.3 test and the β-blob parity gate. Why the
  chain's own artifacts (`e0eca8df…`, `0b224c41…`) cannot be the pinned artifact: the
  vendor kernel is not byte-reproducible across rebuilds (work-path `__FILE__` strings;
  wall-clock `__DATE__/__TIME__`; gcc 4.8 without `SOURCE_DATE_EPOCH` — §5 findings
  #1/#2 with measured numbers). The pinned artifact therefore reuses the exact
  gate-passed kernel bytes — the only way "the zImage is still the gate-passed build"
  holds as a bit-identity claim.
- **Verification battery on the pinned image (first-hand, this session):** 16 MiB;
  zImage == `b5530761…` (the gate-passed build); ramdisk region byte-identical to
  `out/v1.0.5/boot.img`'s (`6099e6d5…`, 1 389 290 B) and different from the stale base's
  (d3ccf93b…, 1 389 288 B); ramdisk cpio: exactly one file differs from the stale
  base's — `init.modem.rc`, +26 B (3 555 → 3 581), precisely two added `disabled` lines
  under `service ccci_fsd` and `service ccci_mdinit` (the v1.0.5 lockdown — its absence
  was the D-1 defect); decompressed kernel Image == the M-G1 gate-passed Image
  (`7de19980…`) bit-for-bit; banner `Linux version 3.10.54 (codex@q5-d49) … #1 SMP
  PREEMPT 2026-11-26 17:00:00 UTC`; `<DOD,Voltage> at %d` present, `q5-d49` ×2,
  `q5-d47` ×0; ANDROID header args bytes 64:576 == base (E4 contract); kernel-region
  sha `42a757f0…` matches Karen's independent decomposition of the expected artifact;
  base `out/v1.0.5/boot.img` `510c6a57…` byte-identical before/after (packer is
  read-only on the source — verified twice, which also re-proves the rollback artifact).
- **Determinism findings recorded for future rebuilds** (measured, this session):
  (a) kernel bytes embed the absolute work-dir path (~1002 `__FILE__`-class strings;
  uncompressed Image grows +8192 B when the work dir name changes) — a rebuild is
  bit-comparable to a previous one ONLY at the same work path; (b) vendor
  `__DATE__/__TIME__` literals change every rebuild (6 × 2-byte time fields + the 20 B
  GNU build-id). Consequence: bit-identity claims must be anchored to produced bytes
  (sha of the artifact/zImage), never assumed from a rebuild; the D-1 house rule in §5
  covers this.
- **Artifact ledger:** `0374be3c…` defective M-G1 artifact (stale base) → preserved as
  `out/boot-d49-stalebase-0374be3c.img`; `e0eca8df…`/`0b224c41…` diagnostic chain
  artifacts (superseded; mechanism §5); **`ce7a0700…` = `out/boot-d49.img` + sidecar —
  the artifact for M-G2**. No device actions; nothing flashed.

### 9.2 D-2 (MEDIUM) — G7 zero-buffer check un-vacuoused, count-pinned, tamper-proven

- Cause (Karen): `_extract_regions` used `= \{` (brace required on the declaration
  line), matching the two NTC variants but extracting 0 regions for the zero buffers
  (`…[] =\n{`), so the G7 buffer comparison was `[] == []` — always true. Reproduced
  first-hand before the fix (0 regions on both sides, both files, both buffer names).
- Fix: pattern `=\s*\{` (matches both initializer styles) + per-name extraction-count
  pins in G7 — `(Batt_Temperature_Table, 2)`, `(battery_profile_temperature, 1)`,
  `(r_profile_temperature, 1)` — asserted on both a106 and q5 sides, so a future
  pattern drift fails loudly instead of passing vacuously. The old redundant trailing
  count assert is subsumed; the module docstring records the pins.
- Proof the check now performs (scratch-only tampers; repo carries only the fix):
  (i) pristine tree: `PASS G7: NTC table (both variants) + battery/r_profile_temperature
  zero buffers (2+1+1 regions extracted) byte-identical to a106`;
  (ii) zero-buffer tamper `{0,0}→{0,1}` → exit 1 at G7: "battery_profile_temperature
  region(s) changed vs a106 (1 -> 1)" — the same tamper that at M-G1 passed G7 vacuously
  and only fell to the G9 backstop (Karen T-23);
  (iii) NTC value tamper → exit 1 at G7: "Batt_Temperature_Table region(s) changed vs
  a106 (2 -> 2)";
  (iv) anti-drift: the old pattern re-created in a scratch copy of the test exits at
  the new count assert: "G7: battery_profile_temperature: extracted 0 a106 / 0 q5
  region(s), expected 1" — the vacuous-pass path is dead.
- The chain gate log now shows the hardened G7 PASS line (`out/d49-gate-run.log`).

### 9.3 D-3 (LOW) — rollback artifact references corrected

- The correct rollback artifact: reflash `out/v1.0.5/boot.img` after verifying sha256
  `510c6a57…` (the `manifests/release-v1.0.5.json` pin). Never `out/boot-d47.img` —
  the v1.0.4-era pin (`96e0418e…`), which would additionally revert the v1.0.5 lockdown
  (the very ramdisk D-1 was about).
- Corrected in this commit: this report's §8 handoff (previously "reflash the v1.0.5 D47
  boot.img") and the commit message; §5 now states the house rule.
- Verified already-correct: the D49 patch header's revert criterion ("device-level =
  reflash the v1.0.5 boot.img (§8.2)") and the DELTA-NOTES D49 entry (no rollback
  reference). Historical task documents keep the old parenthetical by design — audit
  records, not rewritten: `.specs/karen-oq3-d49-task.md`, the forge-oq3-d49 task text,
  Hera's fixes-task text. Spec §8.2's label ("flash the D47 boot.img … sha256
  `510c6a57…`") names the correct artifact by sha under a misnomer; its amendment rides
  the M-G6 spec/gate-text edit Karen queued (with the §10.3-4 band wording and the D-6
  function-name slip).

### 9.4 D-4 (LOW) — patch header thermal invariant reworded to the implemented form

- The `#` header of `patches/kernel/D49-gauge-zcv-calibration.patch` listed "thermal
  order t0,t1 <= t2 <= t3" — the literal §10.3-4 band the payload itself violates in 63
  of 75 rows (recorded deviation, Karen §4 item 1). Reworded to the implemented
  envelope + top-shelf contract (|tN−t2| ∈ [−80,+30] mV; top shelf DOD ≤ 13: t3 ≥ t2+3,
  t0/t1 ≤ t2+3) with pointers to `build/test_gauge_tables.py` G4 (its docstring NOTE)
  and the DELTA-NOTES D49 deviation entry.
- No hunk changed — proven three ways: forward-apply onto a pristine a106 copy
  reproduces the pre-reword patched header byte-for-byte; reverse-apply restores the
  pristine bytes; and `diff -r` of two independently prepared kernel trees (one from the
  old patch pin `fb264217…`, one from the new `4afb4b1d…`) is empty. The gate-passed
  work dir's `prepared.json` was re-stamped to the new identity with that
  tree-identity proof recorded first. New patch pin:
  `4afb4b1d96a03050364eb6d3a191b21bdbb3384af289c3b318cfcd218ee78cd8`.
- Kernel-level no-effect proof: the same-path chain rebuild (§5 step 2) differs from the
  gate-passed Image ONLY in the 7 wall-clock/build-id spans — the D-4/D-2 host-file
  edits moved nothing else. Also, while editing the same test: the module docstring's
  G4b bound had drifted ("t0, t1 <= t2 + 1") from the implemented constant
  (`COLD_TOP_SHELF_MAX = 3`, as stated in the code comment, the M-G1 report and the gate
  PASS line) — corrected to "+3" in this commit (comment-only accuracy fix, disclosed
  here).

### 9.5 D-5 (LOW) — Forge report lines corrected

- (a) Build warnings: the M-G1 line "one pre-existing `-Wunused-variable` warning in
  untouched battery_meter.c" is wrong; §5 now records the verified facts (934 warnings
  total; 165 `-Wunused-variable`; battery_meter.c carries three of them at :3511/:3807/
  :3822, byte-identical in the d47 build log — pre-existing). Karen's D-5(a) restatement
  ("three — mt_pm_init.c:309, camera_isp.c:6734, swap.c:913 — and none in
  battery_meter.c") also under-counted the class and, on the battery_meter.c point,
  does not match the log; both readings are corrected against the primary evidence.
- (b) tmp-fixture error list: `test_delta_zram.py` added; the 15 `fixture 'tmp' not
  found` errors split 6 + 6 + 3 across `test_delta_wifi_rejoin.py` /
  `test_delta_zram.py` / `test_gate6_replay.py` (re-verified this session: 71 passed,
  15 errors, 16 subtests passed on the wider `tests/` tree).
- Soak: `pytest tests/soak/` → **53 passed** (re-run after all edits).

### 9.6 D-6 (INFO) — not actionable in this commit

Spec §5.6-3 cites `fgauge_read_v_by_d`; the duplicate-voltage tail zeroes the divisor
in `fgauge_read_d_by_v` (per-row `p[i].voltage − p[i+1].voltage`). Spec-text edit is
queued with the M-G6 gate-text/spec amendments (together with the §8.2 label and the
§10.3-4 band wording). No code change needed: G2's strict voltage decrease removes the
duplicate-voltage divisor for `d_by_v`, and Karen's analysis shows the percentage-
division segments are unreachable once the (99,100) row matches first.

## 10. Constraint compliance for the validation-fix commit

- Repo files touched: `build/test_gauge_tables.py` (D-2 gate fix + docstring G4b digit),
  `patches/kernel/D49-gauge-zcv-calibration.patch` (D-4 header comment lines only),
  `.specs/forge-oq3-d49-report.md` (D-3/D-5 corrections + this record). Nothing else:
  no `tests/soak/*`, docs/, manifests/, firmware or wrapper changes; no device actions;
  no flashing; `out/` artifacts remain untracked as always.
- 53 soak tests green (re-run after the edits). Wider `tests/` tree unchanged from the
  M-G1 record (71 passed, 15 pre-existing `tmp`-fixture errors).
- One commit, targeted `git add`: validation fixes only.
