# OQ-3 gauge calibration — design report (summary)

**Bob — 2026-12-20.** Full spec: `.specs/bob-oq3-gauge-spec.md` (architecture,
implementation and validation in one). Design only: no code was written, no
device was touched, no kernel was built. Owner priority of 2026-12-20
("the battery percentage is inaccurate"); pre-registered as the T-G1 armed
response in v1.0.6 §5.1.

## What the evidence said

On the current v1.0.5/D47 image, soak run 2 reported 100→93 % across **44.6 h**
while the cell voltage fell 4230→3658 mV, then walked 92→1 % in **44 minutes**,
then sat at 1 % for ~3 h before a real, clean exhaustion shutdown at 52 h 20 m.
Run 1 showed the same shape under load (72 % flat, then 72→15 % as voltage fell
3589→3412 mV). I re-derived the truth from the run-2 `volt=` trace itself: 31
voltage anchors over a 99.3 %-asleep, near-constant-load discharge. Against
those anchors the cloned a106 generic ZCV table over-reports remaining charge
by up to **+35 points** mid-band (4040→3959 mV) and under-reports by **−26
points** in the 3608–3658 mV band. The depletion was always real; the mapping
was wrong.

## Root cause (verified at source, not assumed)

The gauge is the MTK software FG (`SOC_BY_SW_FG`, OAM/D5 tracker). With no
hardware coulomb counter on this path (HAL stubs are `STATUS_UNSUPPORTED`; the
build forces the AUXADC solution), the displayed level is `100 − oam_d_5`,
where `d_5` rate-limits (±1 pt per 60 s of *rawmonotonic* time, which excludes
suspend) toward a table lookup of the **impedance-compensated** battery
voltage. Every step trusts the board ZCV/R tables. Those tables are a106 donor
data (cloned verbatim by D5 because Mint's own numbers were not
binary-recoverable — M2 §2.2/OQ-3). A wrong *shape* fed into that loop yields
exactly the observed plateau → cliff → park-at-1 %; Q_MAX scale cannot fix a
shape error (+35/−26 pt is not monotonic in any scalar).

## The design (D49)

- **D49-gauge-zcv-calibration.patch** — rewrites exactly two board files
  (`q5/power/cust_battery_meter_table.h`, optionally one Q_MAX line in
  `cust_battery_meter.h`): eight 75-row tables (4 ZCV + 4 R) carrying the
  measured curve: top-heavy shelf 4230→3939 mV (DOD 0→65), the real knee at
  ~3950→3780 mV, the long 3650→3400 mV tail; R-shape scaled ×0.85 from the
  charge-curve anchor (~120–190 mΩ measured vs a106's 160–220). All four
  temperature variants now share one DOD key multiset — the a106 originals are
  row-misaligned, so today's runtime interpolation mixes mismatched DODs; D49
  fixes that defect and the flat-tail duplicate rows (a division-by-zero
  hazard) on the way through. Strict 1-mV decrease enforced.
- **Q_MAX resolution:** 2000 (listing/label line of evidence) vs 2400 (an
  Android batterystats estimate sourced from the framework power profile —
  folklore, already flagged circular in v1.0.6 §2.2). D49 keeps **2000**; the
  calibration cycle's charge-phase current integral measures the truth and a
  `|Q_meas − 2000| > 100 mAh` decision rule triggers a one-define follow-up.
  Independently, `Q_meas < 1400 mAh` ⇒ an honest battery-health advisory.
- **Measurement plan (CAL-1):** the run-2 trace is used directly (it is the
  ideal idle calibration already on disk); the 3-row charge curve is
  corroboration only. CAL-1 = charge phase (10-min sysfs rows + dmesg
  witnesses incl. the `new_qmax` line) + a standard zero-contact discharge on
  the D49 image — no new tooling, in-flight v1.0.7 work untouched — producing
  the acceptance anchors, the true capacity, and the refinement input if
  needed.
- **Acceptance:** monotonic unplugged; ±5 pt at every voltage anchor; zero
  STALL (tightened to 3 h/20 mV) / CLIFF flags; charge tracking ±10 pt at ≥ 2
  pt/10 min; 100 % pinned only at BATFULL; 000 at ≥ 3390 mV. The T-G1 limbs are
  re-baselined (capacity vs burned-in Q_MAX instead of "2400 nominal"; new
  > 8 pt anchor-error limb ⇒ D50 trigger).
- **Release/rollback:** v1.0.8, boot-only `out/boot-d49.img`; system/logo stay
  the v1.0.5 pins. Rollback = reflash the D47 boot.img (sha-pinned in
  `manifests/release-v1.0.5.json`); one documented ≤ 40-pt RTC-spare level
  jump at first post-flash boot is expected and one-time.
- **Userspace mitigation:** rejected — the kernel's own power behavior consumes
  the same wrong DOD, a UI-only remap would flatter the number while poisoning
  the M-GAUGE witness channel.

## Pipeline mechanics

`build/kernel-d49.series` = the d47 series + the one patch (preservation of
D1–D47 is by construction — prepare_kernel.py applies the full series onto the
pristine tree). New wrapper `build/88_kernel_delta_gauge.sh`
(`Q5_KERNEL_TAG=d49`) extends `75_kernel_delta_coherent_dma.sh`: all d47 gates
re-run, plus a new table gate — `build/test_gauge_tables.py` re-derives the
expected tables from a committed anchor CSV
(`patches/kernel/calibration/q5-zcv-anchors-run2.csv`) via the committed
generator `build/gen_gauge_tables.py` and compares row-for-row, alongside the
structural invariants, scope gate, and no-defconfig gate. A table typo becomes
a build failure, never a flash.

## For the team

- **Forge:** spec §10 is mechanical — patch, anchors, generator, test, series,
  wrapper, DELTA-NOTES entry; M-G1 exits at a green host build; Forge never
  flashes.
- **Operator (Hera):** M-G2 flash + boot smoke (the `<DOD,Voltage>` dump proves
  kernel *and* table), then CAL-1 phases A and B per spec §5.
- **Karen:** spec §11 is the validation baseline (V-G1..V-G5, AC-1..AC-9 bands,
  M-GAUGE/T-G1 re-baseline, judgment calls for D50 vs REGRESS). Expand freely.
- **Quill:** M-G6 release record once Karen's verdict lands.

## Verdict

Design complete, evidence-locked, fully revertible. The D49 tables are in the
spec verbatim (Appendix B) and are reproducible from the committed anchors by
the committed generator; nothing in the fix depends on judgment calls left to
implementation time.
