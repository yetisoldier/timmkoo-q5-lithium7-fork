# Forge task — D49 validation fixes (Karen's D-1 HIGH, D-2 MEDIUM, D-3/D-4/D-5)

Repo `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`,
HEAD `2ca3d13`. Karen's report: `.specs/karen-oq3-d49-report.md` (defects D-1..D-6).
Fix in one commit (targeted `git add`) and update `.specs/forge-oq3-d49-report.md`.

1. **D-1 (HIGH):** `out/boot-d49.img` was repacked against a stale base — its ramdisk is
   the d47-era one (`d3ccf93b…`), reverting the v1.0.5 modem lockdown. Re-repack against
   the v1.0.5 base `out/v1.0.5/boot.img` (sha256 `510c6a57…`), re-run the full D49 gate
   chain, and re-pin the new image hash (Karen expected `ce7a0700…`). Verify the new
   boot's ramdisk equals the v1.0.5 ramdisk and the zImage is still the gate-passed
   build. The task text that called `out/boot-d47.img` the v1.0.5 pin was Hera's error;
   `out/boot-d47.img` is the v1.0.4 pin (`96e0418e…`).
2. **D-2 (MEDIUM):** G7's zero-buffer check is vacuous — its regex extracts 0 regions on
   both sides, so `[] == []` passes. Make it actually extract and compare the regions
   (and prove it fires on a tamper); if that is not feasible, drop the sub-check and say
   so in the gate output instead of printing a PASS for it.
3. **D-3:** rollback artifact is `out/v1.0.5/boot.img` (the manifest pin), not
   `out/boot-d47.img`; correct every place that says otherwise.
4. **D-4:** the D49 patch header comment overstates the thermal invariant — reword to
   the envelope + top-shelf form (or point at the test).
5. **D-5:** fix the inaccurate lines Karen lists in the Forge report.

Keep 53 soak tests green; no device actions; no other changes.
