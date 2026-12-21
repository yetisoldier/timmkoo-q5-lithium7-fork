# Forge task — OQ-3 gauge calibration, D49 kernel delta (Bob spec §10; milestone M-G1)

Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`.
Spec: `.specs/bob-oq3-gauge-spec.md` (1602 lines) — §10 is the implementation spec,
Appendix B holds the new tables verbatim, §5.6 the OCV↔SOC transform, §6.3 the Q_MAX
rule. Report: `.specs/forge-oq3-d49-report.md` (incremental).

Implement the full §10 file set and take milestone M-G1 (host build green):

- `patches/kernel/D49-gauge-zcv-calibration.patch` (rewrites the two board files per
  §6.1–§6.2; the tables come from Appendix B / the generator, never retyped by hand).
- `patches/kernel/calibration/q5-zcv-anchors-run2.csv` (the committed anchors).
- `build/gen_gauge_tables.py`, `build/test_gauge_tables.py` (§10.3 assertions).
- `build/kernel-d49.series` (= d47 series + the one patch), `build/88_kernel_delta_gauge.sh`
  (§10.2), `patches/kernel/DELTA-NOTES.md` entry.

Host build gate: run the new wrapper with the local kernel checkout
(`.reference-kernel-3.10.54`, toolchain `.reference-kernel-3.10.54/arm-eabi-4.8`) and the
D47 base boot image (`out/boot-d47.img`), producing `out/boot-d49.img` plus the
build/gate logs. Use a work directory under your own scratch (the D47 build used
`~/.hermes/cache/scratch/opencode/forge-m6/build-d47`). If the kernel build hits memory
or timeout limits, do not thrash: record the exact command that failed and report.

Constraints:
- No device actions, no flashing. Do not touch the v1.0.7 soak-tooling files or docs.
- Do not commit `out/` artifacts unless the repo already tracks the d47/d49 image; check
  what D47 did and follow it. Commit your source files with a targeted `git add <paths>`.
- Report deviations from the spec with a reason per item; all prior soak tests stay green.
