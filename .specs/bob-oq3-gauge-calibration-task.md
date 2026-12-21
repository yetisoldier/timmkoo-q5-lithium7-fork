# Bob task — OQ-3 gauge calibration: fix the inaccurate battery percentage (D49 kernel delta)

Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.
Spec: `.specs/bob-oq3-gauge-spec.md`; summary: `.specs/bob-oq3-gauge-report.md`.
Design only; no code, no device actions, no kernel build. This is the owner's
(2026-12-20) next priority: the battery percentage is inaccurate.

## Evidence

- `docs/validation/v1.0.5-soak-run2-2026-12-20.md` — run-2 level/voltage trajectory on
  the current D47 image.
- `/home/yetisoldier/q5-soak-run2/death-revival/batterystats-history-revived.txt` (raw;
  read `volt=` traces; no identifiers into the spec) and `sanitized/batterystats-history.txt`.
- `/home/yetisoldier/q5-soak-run2/post-recharge.csv` — a live charge curve on the
  device right now (every 10 min: level, voltage, status, avg_current_raw, inst_volt_raw).
- `docs/validation/q5-soak-samples-run1-2026-12-16.csv` — run-1 shape (72 % flat 3 h
  then 72 → 15 % while voltage fell 3589 → 3412 mV).
- `.specs/bob-m2-spec.md` §2.2 and OQ-2/OQ-3 — the MTK FGADC stack, the D4/D5 clone
  (Q_MAX 2000 mAh, `FG_METER_RESISTANCE 0`, generic a106 100-pt ZCV tables per
  temperature, R-tables), and why Mint's numbers were unrecoverable.
- `.specs/bob-v1.0.6-power-soak-spec.md` §2.2 (plateau/cliff decoded) and §4.3 (M-GAUGE).
- Kernel reference tree: `.reference-kernel-3.10.54/kernel-3.10/` — the live tables at
  `arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h` (battery_profile_t0..t3,
  r_profile_t0..t3, battery_profile_temperature) and `cust_battery_meter.h`.
- Kernel delta pipeline: `build/prepare_kernel.py`, `build/kernel-d47.series`,
  `patches/kernel/D*.patch`; the D5 patch created the current tables.

## Observed facts (D47, run 2)

- Level stayed 100 → 93 for ~44.6 h while `volt=` fell 4230 → 3658 mV (99 % at 4076 mV,
  98 % at 3937 mV, 97 % at 3658 mV). Then 92 → 1 % in 44 min (3439 mV at 39 %, 3418 mV
  at 1 %), then 1 % held ~3 h to 000. Total 52 h 20 m on battery.
- Run 1 (same image family): 72 % flat ~3 h (3589 mV) then 72 → 15 % in 3.5 h to
  3412 mV, then dead.
- Charging from 2 % today: 3 % at 3603 mV (~870 mA raw), 7 % at 3698 mV 20 min later.
- The depletion is real; the reported percentage is not a linear function of the charge
  left. `wifi_sleep_policy` and Deep Sleep are irrelevant to this defect.

## Decisions the spec must make

1. **Measurement plan** to calibrate the gauge for this cell (the operator runs it on the
   device; Bob specifies it): what cycle, what to sample and when, from which sysfs /
   dmesg channels (FGADC `[FGADC]` logs, `batt_vol`, `capacity`, ISense current),
   how many points, what counts as valid, and how to derive the OCV↔SOC points from it.
   Say whether the charge curve in `post-recharge.csv` and the run-2 discharge trace can
   be used directly or a dedicated cycle is required.
2. **Table/parameter change** in `cust_battery_meter_table.h` / `cust_battery_meter.h`
   (temperature profiles, Q_MAX from OQ-2, R-table, aging-learning behaviour): the new
   D49 patch, its exact shape, how it preserves D47 and earlier deltas, and whether the
   battery capacity is 2000 or 2400 mAh (resolve the discrepancy in the records).
3. **Acceptance**: what a correct gauge looks like (monotonic, level tracks remaining
   runtime, error band), the on-device validation the operator runs, and what the
   M-GAUGE/T-G1 thresholds should become after the fix.
4. **Release/rollback**: D49 is a boot-only change. What artifact, which version vehicle
   (v1.0.8?), how to back out to D47 if the device behaves badly, and what evidence
   closes the work.
5. Any interim userspace mitigation is out of scope unless you judge it necessary; say so
   if you do.

## Constraints

- No firmware changes in this design beyond the gauge patch; do not touch the v1.0.7
  soak-tooling work in flight.
- No identifiers in the spec or report. No device access.
