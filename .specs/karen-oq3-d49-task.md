# Karen task — OQ-3 / D49 gauge calibration validation (host side)

Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`,
HEAD `2ca3d13` ("oq-3: measured gauge-table transplant (D49)"). Report to
`.specs/karen-oq3-d49-report.md` (incremental; verdict first).

Spec: `.specs/bob-oq3-gauge-spec.md` (§11 validation baseline V-G1..V-G5, AC-1..AC-9;
§6 tables; §10 implementation). Forge report: `.specs/forge-oq3-d49-report.md`
(commit 2ca3d13; includes four recorded deviations — judge each).

Validate what can be checked without a device (the operator owns M-G2 flash, boot
smoke and CAL-1):

- Patch/tables: `patches/kernel/D49-gauge-zcv-calibration.patch` rewrites only the
  intended board files; the eight tables match Appendix B / the committed anchors via
  `build/gen_gauge_tables.py`; structural invariants (monotonic DOD, strictly decreasing
  voltage, shared DOD key multisets, no duplicate tail rows); D47 and earlier deltas
  preserved by construction (`build/kernel-d49.series` = d47 + D49).
- Forge's deviation 1 (the §10.3-4 literal thermal band is unsatisfiable by Appendix B,
  so the test implements an envelope + top-shelf direction): decide whether the
  implemented contract is defensible or the spec must be corrected; say which.
- Tests: `build/test_gauge_tables.py` and the new gates actually fire (unfix check: a
  tampered table or a moved DOD must go red), and the 53 soak tests stay green.
- Wrapper/gates: `build/88_kernel_delta_gauge.sh` runs all D47 gates for d49 plus the new
  ones; `out/d49-gate-run.log` shows them green; `out/boot-d49.img` exists, 16 MiB, and
  its banner/strings match the D49 expectations (no D47-only strings that should be gone).
- Rollback: reflashing `out/boot-d47.img` (v1.0.5 pin in `manifests/release-v1.0.5.json`)
  is the documented path; confirm nothing in D49 touches system/logo or manifests.
- Scope: no soak-tooling, docs or firmware out-of-scope changes in the commit; D49 is
  the only kernel change; privacy clean.
- Note: Forge reports pre-existing errors in the wider `tests/` tree (`fixture 'tmp' not
  found`, 71 pass / 15 errors on unmodified tests) — confirm they predate this commit.

Do not flash, do not touch the device, read-only on the repo.
