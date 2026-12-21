# Forge — OQ-3 gauge calibration (D49), milestone M-G1 — report

Workspace: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`.
Basis: `.specs/bob-oq3-gauge-spec.md` §5.6/§6/§10 + Appendix A/B. Engagement scope: the
full §10 file set and the M-G1 host build. **No device actions, no flashing**; v1.0.7
soak tooling and docs untouched (verified by `git status`: zero modifications outside
the §10 file set, this report, and the amended delta pipeline files listed below).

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
| **M-G1: `out/boot-d49.img`** | ✅ **built green**, sha256 `0374be3c…65cef` (§5) |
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
  the new bytes exactly; `patch -R` restores the pristine bytes. sha256
  `fb2642176642badbef73b3ae6d77bfc13afd6a85ce3b94180bf2cc68147d24fe` (pinned by
  `prepared.json` at prepare time).

## 4. The table contract test (§10.3) — `build/test_gauge_tables.py`

Gates G1–G9, one PASS line each, aborting the build on any failure:
G1 75×4 + committed key list (with the 0,2,3,5,6,8,10,11,13 prefix canary); G2 strict
decrease; G3 endpoints (t2 4230/3378 in band; [3000, 4245]); G4 thermal ordering —
**implemented as the donor-following envelope (see deviation 6.1)**; G5 R
range/retag; G6 **value-lock** (generator re-run from the committed CSV + the same
prepared tree's pristine a106 header, compared row-for-row, parsed numerically); G7 NTC
(both variants) + two zero buffers byte-identical; G8 meter defines (incl. Q_MAX uniform
∈ {2000}); G9 region-stripped byte-identity for the table header and "meter.h == a106 +
D4.patch exactly" (D4.patch applied to a fresh a106 copy and compared), plus the
§10.3-9 difference summary printed for the build log.

Negative tests: (a) against a d47-prepared tree it aborts with the explicit
"D49 not applied: q5 table is still the verbatim a106 clone" precondition; (b) a 1 mV
tamper of `t2` row 0 fails (retag contract trips before G6); after restore the suite is
green again.

## 5. M-G1 host build gate

Command (work dir under my scratch, per the D47 precedent):

```
Q5_BUILD_WORK=~/.hermes/cache/scratch/opencode/forge-d49/build-d49 \
  bash build/88_kernel_delta_gauge.sh .reference-kernel-3.10.54 out/boot-d47.img
```

- Wrapper chain (§10.2): prepare (39-patch series, identity pinned) → q5_defconfig
  (JUMP_LABEL-not-set + DEBUG_RODATA asserts) → touch-key protocol test → wifi-MAC test
  (d43/d47/d49 branch, live-unit fixture) → D45/D46/D47 invariant block (incl.
  `test_kpd_filter.py` G1–G6) → D47 gates 1–8 → **d49 gates: §10.3 test, scope gate,
  no-defconfig gate, supersession gate** → `make zImage` (`codex@q5-d49`, fixed
  timestamp) → **β-blob parity strings gate** → repack vs the d47 base boot image.
- All gates green in `out/d49-gate-run.log` (209 lines); three wrapper invocations were
  needed (§6.3c: two parity-extractor fixes on my side — kernel builds were correct in
  every run; the final run rebuilt the full 1885-object build and repacked).
- Artifact: `out/boot-d49.img` 16 777 216 B, sha256
  `0374be3cf2239c693324e66665f89886aac76bb7cbeb3a162aa3da4dc3465cef`
  (= `out/boot-d49.img.sha256`, re-verified).
- Image banner: `Linux version 3.10.54 (codex@q5-d49) (gcc version 4.8 (GCC) ) #1 SMP
  PREEMPT 2026-11-26 17:00:00 UTC` — the determinism contract (fixed user/host/timestamp).
- Base integrity: `out/boot-d47.img` byte-identical before/after
  (sha256 `96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694`).
- Logs: `out/d49-prepare.log`, `out/d49-config.log`, `out/d49-build.log` (7223 lines,
  full 1885-CC build incl. `battery_meter.o`/`battery_meter_hal.o`; one pre-existing
  `-Wunused-variable` warning in untouched battery_meter.c — same class as D47 builds),
  `out/d49-gate-run.log` (all gate PASS lines + build notice).
- Memory/time: no thrash; 12 parallel jobs on 12 cores, ~45 GiB RAM available; build
  completed well within limits (no command failed on memory/timeout).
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
   HEAD-state gives 71 passed, 15 errors, all `fixture 'tmp' not found` in
   `test_delta_wifi_rejoin.py` / `test_gate6_replay.py` (no `tmp` fixture or conftest
   exists in the repo; zero `tests/` modifications by this engagement). Unrelated to
   D49; fixing other owners' harness is outside this task's constraints (v1.0.7 tooling
   untouched).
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
  or Q_meas < 1400 advisory); T-G1 limb values per §7.3. Rollback if needed: reflash the
  v1.0.5 D47 boot.img (sha-pinned in `manifests/release-v1.0.5.json`).
