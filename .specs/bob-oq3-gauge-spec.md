# Bob — OQ-3 Specification: Fuel-Gauge Calibration for the Q5 Cell (D49 kernel delta)
## Q5 Lithium 7 Fork — MTK FGADC ZCV/R-table transplant, `arch/arm/mach-mt6582/q5/power/`

**Status: DESIGN COMPLETE — 2026-12-20**
**Author:** Bob (Principal Software Architect) — OQ-3 design
**Owner direction:** `.specs/hermes-decision-2026-12-20-soak-accepted-release.md` item 3
("the battery percentage is inaccurate" — D49-class rework of the FGADC ZCV table for this cell)
**Task:** `.specs/bob-oq3-gauge-calibration-task.md`
**Design only:** no code written, no device actions, no kernel build in this engagement.

Prior art this design stands on:

- `.specs/bob-m2-spec.md` §2.2 (OQ-2/OQ-3), §3 D4 (Q_MAX=2000 default) — the MTK FGADC
  stack description and the D4/D5 origins of the current tables.
- `.specs/bob-v1.0.6-power-soak-spec.md` §2.2 (plateau/cliff decoded), §4.3 (M-GAUGE),
  §5.1 (T-G1), Option D (gauge transplant armed behind T-G1) — the pre-registration this
  spec executes.
- Mechanics verified against the live sources:
  `.reference-kernel-3.10.54/kernel-3.10/drivers/power/mediatek/battery_meter.c` (3878 lines,
  every function cited below read at source), `…/battery_common.c`,
  `…/drivers/misc/mediatek/power/mt6582/battery_meter_hal.c`, and the live board headers
  `arch/arm/mach-mt6582/q5/power/cust_battery_meter.h` + `cust_battery_meter_table.h` (D4/D5 state).

Privacy: this document carries no app packages, uids, MAC, IPv4 or SSID tokens. Wake
sources in run 2 are described by class only ("hourly system tick", "periodic network-stats
maintenance"). Voltage anchors are (elapsed-time, millivolt) pairs and contain no identifiers.

---

# 1. Executive summary

The Q5's reported battery percentage is not a usable function of remaining charge. On the
current v1.0.5/D47 images the level sat at 100→93 % for ~44.6 h of a 52 h 20 m discharge
while the cell voltage fell 4230 → 3658 mV, then walked 92 → 1 % in 44 minutes, then parked
at 1 % for ~3 h before a clean, real exhaustion shutdown. Run 1 showed the same shape at a
different scale (72 % flat ~3 h, then 72 → 15 % in 3.5 h as voltage fell 3589 → 3412 mV).
The depletion is real; the *mapping* is wrong.

Root cause (§3): the gauge is the MTK software fuel gauge (`SOC_BY_SW_FG`, the OAM tracker)
whose entire state is derived from two board tables cloned verbatim from the a106 donor board
by D5 — a 75-row DOD↔OCV curve per temperature and a matching resistance table. Those tables
describe a different, healthier cell. Against the run-2 voltage trajectory the generic table
over-reports remaining charge by up to **+35 points** in the 3950–4050 mV band and
under-reports by up to **−26 points** in the 3608–3658 mV band (Appendix C); inside the OAM
impedance-compensation loop that shape error produces exactly the observed plateau → cliff →
park-at-1 % behavior. Q_MAX and the R-table are second-order; the ZCV curve shape is the
defect.

The fix (D49, §6): replace the eight runtime tables with this cell's measured curve — 31
voltage anchors from soak run 2 itself (a calibration-grade 52 h idle discharge at ~24 °C),
a charge-curve-derived resistance scale, and Q_MAX anchored at 2000 mAh pending the
calibration cycle's measured capacity. All four temperature profiles are regenerated with
**aligned 75-row DOD keys** (the a106 originals are row-misaligned — an upstream defect this
patch fixes on the way through). Everything else stays put: D4's meter parameters, D6's
charging thresholds, all D1–D47 deltas, defconfig, `battery_meter.c` mechanics.

Delivery (§8): one patch `patches/kernel/D49-gauge-zcv-calibration.patch`, a new
`build/kernel-d49.series` (D47 series + D49), wrapper `build/88_kernel_delta_gauge.sh`, a
table generator + anchor CSV + structural host test. Boot-only artifact `out/boot-d49.img`;
version vehicle **v1.0.8** (v1.0.7 tooling untouched). Acceptance (§7) runs on-device as the
calibration cycle CAL-1 on the D49 image; rollback is a byte-identical return to the D47
boot.img pinned in `manifests/release-v1.0.5.json`.

---

# 2. Requirements and evidence base

## 2.1 Requirements

| ID | Requirement | Source |
|---|---|---|
| G-R1 | The reported level must be a faithful, monotonic representation of remaining charge: it tracks remaining runtime at the device's dominant (idle) load within a stated error band. | owner priority 2026-12-20 |
| G-R2 | No functional regression: charging, shutdown-at-empty, suspend behavior, and every D1–D47 capability preserved. | charter invariant |
| G-R3 | Boot-partition-only change; no system/logo/ramdisk edit; revertible by reflashing the previous boot.img. | task constraint 4 |
| G-R4 | The calibration must be *executable by the operator* on the physical device from a written procedure, using only existing channels (sysfs, dmesg, batterystats history) and existing tooling. No new tooling projects; the in-flight v1.0.7 soak tooling is untouched. | task decision 1 + constraint |
| G-R5 | The patch must be generatable and verifiable host-side: tables derived from a committed anchor set by a committed generator; structural invariants checked before any build. | repo D-series discipline |
| G-R6 | Resolve the 2000-vs-2400 mAh capacity discrepancy in the records by measurement, not by preference. | task decision 2 |
| G-R7 | M-GAUGE/T-G1 gate artifacts (v1.0.6 era) re-baselined for the post-fix gauge so future soak runs judge the new gauge honestly. | task decision 3 |

## 2.2 Evidence inputs (all read, all used)

| Evidence | Role in this design |
|---|---|
| Run-2 revived batterystats history (host: `q5-soak-run2/death-revival/`), 497 events, `volt=` trace | **Primary ZCV source.** 31 (t, mV) anchors across 4230→3418 mV over 52 h 20 m of deep-sleep-dominated discharge (awake 0.73 %): a near-open-circuit, near-constant-load discharge — calibration-grade data already on disk. Appendix A. |
| `docs/validation/v1.0.5-soak-run2-2026-12-20.md` | Level/voltage trajectory summary; death/revival record (level 2 % at revival, AC). |
| `q5-soak-run2/post-recharge.csv` (3 rows, live charge curve) | Charge-phase anchors: ~870–923 mA accepted at 3603–3698 mV from 2 % basis. Used for the R-scale and capacity corroboration only (loaded terminals ≠ OCV). |
| `docs/validation/q5-soak-samples-run1-2026-12-16.csv` | Shape corroboration at high awake fraction (58 %): 72-flat → 72→15 over 3589→3412 mV. Cross-checks the new table's mid/low reading under load. |
| `.reference-kernel-3.10.54/kernel-3.10/` FGADC sources | Mechanism ground truth (§3.1). |
| `build/prepare_kernel.py`, `build/kernel-d47.series`, `build/75_kernel_delta_coherent_dma.sh`, `patches/kernel/DELTA-NOTES.md` | Pipeline contract for D49 (§6.6, §10). |
| `manifests/release-v1.0.5.json` | Rollback artifact pins (boot.img sha256 `510c6a57…`). |

## 2.3 Facts established at source (used normatively below)

| # | Fact | Source location |
|---|---|---|
| F1 | `SOC_BY_SW_FG` is the active gauge mode on the q5 build. `battery_meter_get_battery_percentage()` returns `100 − oam_d_5` (`OAM_D5 == 1`). | `cust_battery_meter.h:11`; `battery_meter.c:2660–2664` |
| F2 | `oam_run()` (per battery-thread tick, `BAT_TASK_PERIOD = 10 s`) infers current *from voltage*: `oam_i = (v_ocv_model − vol_bat)×10⁴ / R_table(v)`, integrates it into `oam_car`, and computes DOD three ways: `d_1/d_2` (integrated), `d_3` (table lookup of the impedance-compensated voltage). `d_5` walks toward `d_3`/`d_4` by **±1 point per 60 s of rawmonotonic time** — and rawmonotonic **does not count suspend**. | `battery_meter.c:1471–1636`; `include/mach/battery_common.h:36` |
| F3 | There is no hardware coulomb counter behind this path: the HAL's `fgauge_read_columb/read_current` are `STATUS_UNSUPPORTED` stubs; `g_auxadc_solution = 1` is forced at init. | `battery_meter_hal.c:156–180`; `battery_meter.c:2697` |
| F4 | ZCV/R tables are compiled in: `battery_profile_t0..t3[]`, `r_profile_t0..t3[]` (75 rows each), interpolated row-wise into `battery_profile_temperature[]` at boot and on temperature change. **The a106 originals are not DOD-key-aligned across t0..t3** (t0 keys start 0,2,4,6,7,9,…; t2 keys 0,2,3,5,6,8,…) — row-wise interpolation across them mixes mismatched DODs today. | `battery_meter.c:940–1208`; `cust_battery_meter_table.h` |
| F5 | Reported level chain: `oam_d_5` → `BMT_status.SOC` (monotonic-clamped downward-only when unplugged) → `UI_SOC` via 0/100/sync tracking (`SYNC_TO_REAL_TRACKING_TIME 60 s`; `V_0PERCENT_TRACKING 3450 mV`; `SYSTEM_OFF_VOLTAGE 3400 mV` force the bottom). | `battery_common.c:2055–2130, 1645–1712` |
| F6 | At `CHR_BATFULL`, `battery_meter_reset()` runs `fg_qmax_update_for_aging()` once (flag rearmed at unplug): if the cycle began at DOD0 > 85, `gFG_BATT_CAPACITY_aging = columb×100/DOD0 × 100/103` — with `gFG_columb` the OAM *inferred* mAh. The learned value is **RAM-only**; every boot reloads it from `Q_MAX_*` (`oam_init`). All OAM DODs re-anchor to `100 − UI_SOC` at every full charge. | `battery_meter.c:1210–1250, 1428, 2783–2803` |
| F7 | SOC persists across reboot only via the RTC spare register, with a ±40-point tolerance against the fresh table read (`CUST_POWERON_DELTA_CAPACITY_TOLRANCE 40`). | `battery_meter.c:1281–1320`; `cust_battery_meter.h:83` |
| F8 | Kernel-exposed channels: `/sys/class/power_supply/battery/{capacity,batt_vol,batt_temp,status,InstatVolt,BatteryAverageCurrent,BatterySenseVoltage,ISenseVoltage,ChargerVoltage}`; `BatteryAverageCurrent` = 10-sample-averaged ISense estimate `(V_isense − V_batsense)×1000/CUST_R_SENSE(200)`, **clamped to 0 while discharging**. `batt_vol` is the 10-sample rolling AUXADC VBAT (mV). | `battery_common.c:264–297, 568–577, 2048, 2074`; `battery_meter.c:2540–2560` |
| F9 | Suspend battery-thread wake cadence: 90 min above 3600 mV, 5 min below 3500 mV, 30 s in the imminent-off band (`VBAT_NORMAL_WAKEUP 3600`, `VBAT_LOW_POWER_WAKEUP 3500`, `NORMAL_WAKEUP_PERIOD 5400`, `LOW_POWER_WAKEUP 300`, `CLOSE_POWEROFF_WAKEUP_PERIOD 30`). This produces the run-2 `volt=` cadence and the cliff's step rate. | `cust_battery_meter.h:94–98` + bat_thread wakeup use |
| F10 | Full log surface for validation: `[FGADC] <19 fields>` per meter tick (charging, current, columb, voltage, capacity_by_v, capacity_by_c, …, DOD0, DOD1, CAR_TUNE, AGING_TUNE); `[oam_init_inf] hw_OCV,hw_D0,RTC,D0,oam_OCV_init,tbat`; `[oam_run_inf] ocv1,ocv2,vbat,i1,i2,r1,r2,car1,car2,qmax_aging,tbat,d0`; `[oam_result_inf] d1,d2,d3,d4,d5,UI_SOC`; `AvgVbat=…,bat_vol=…,AvgI=…,I=…,SOC=…,ZCV=…` per data tick. | `battery_meter.c:1455–1466, 1587–1635, 2122–2128`; `battery_common.c:2108–2114` |

---

# 3. The defect, with numbers

## 3.1 Mechanism: the MTK software fuel gauge on this build (SW-FG / OAM)

There is no fuel-gauge chip on the Q5 Mint and no coulomb counter in the MT6323 path (F3).
What the user sees as "battery percentage" is produced entirely by this loop, run at each
battery-thread tick (10 s awake; frozen in suspend between the §F9 wakeups):

1. Read VBAT (AUXADC ch 7, 18-sample filtered, `MinErrorOffset 1000` outlier gate).
2. **Impedance-compensate** it: `v_ocv = vol_bat + I_inferred × R_table(v_ocv)` solved by
   5× recursion (`mtk_imp_tracking`), where `I_inferred = (v_ocv_model − vol_bat)/R_table` —
   the model's *own* table-driven OCV defines the inferred load.
3. Look up `d_3 = DOD(v_ocv)` in `battery_profile_temperature` (the temperature-interpolated
   ZCV table, F4).
4. Integrate `I_inferred × Δt` into the DOD estimate (`d_1/d_2`).
5. **Rate-limit** the UI-facing DOD (`d_5`) toward `d_3` at ±1 pt per 60 s of
   *rawmonotonic* time, gated by direction: when `I_inferred ≤ 0` the tracker is in
   "charging" mode and never walks `d_5` upward (toward discharge).
6. `SOC = 100 − d_5`, monotone-clamped so it can never rise while unplugged (F5), then
   UI tracking pins 100 % at `CHR_BATFULL` and forces the bottom below 3450/3400 mV.

Every one of steps 2–4 trusts `cust_battery_meter_table.h`. That file is, today, a
byte-identical clone of the a106 donor board's generic MT6582 tables (D5 invariant asserted
in `build/50_kernel_delta.sh`; M2 §2.2 documented the fallback: Mint's own tables were not
binary-recoverable, "if the generic profile produces visibly-wrong SOC, the curve needs
measured data"). Run 2 is that evidence, and it is quantitative.

## 3.2 The a106 curve cannot describe this cell

From Appendix A's anchor set (run-2 `volt=` trace, DOD assigned by elapsed-time fraction of
the 52 h 20 m discharge — justified by 99.3 % deep sleep with uniform periodic wakes, so
capacity-out ∝ wall-clock):

| Band (mV) | Actually carries (of true capacity) | a106 t2 table believes | Gauge error |
|---|---|---|---|
| 4230 → 4076 | DOD 0 → 44 % | DOD 0 → ~12 % | over-reports up to +32 pt |
| 4076 → 4040 | 44 → 50 % | ~12 → 16 % | +34 pt at 4040 |
| 4040 → 3959 | 50 → 62 % | 16 → 28 % | +35 pt at 4000 |
| 3959 → 3781 | 62 → 67 % (the knee) | 28 → 61 % | shrinking |
| 3658 | 69 % | ~94 % | **−25 pt (under-reports)** |
| 3500 → 3400 | 88 → 100 % (tail) | ~99–100 % | ≈ 0 at the very bottom |

(The full per-anchor table is Appendix C.) The cell is **top-heavy**: the first ~62 % of its
charge lives above 3959 mV, then a sharp knee (~3950 → 3780 mV for ≈ 5 pt of capacity),
then a long shallow shelf (3650 → 3400 mV carrying ~30 %). The generic curve expects the
middle of the pack at ~3775 mV; this cell's middle is at ~4040 mV. No scale knob (Q_MAX,
CAR_TUNE, AGING_TUNING) can correct a *shape* error of this size.

Behavioral consequences, each observed in run 2:

- **Plateau (100 → 93 % for 44.6 h):** at 4076 mV the compensated-OCV lookup says DOD ≈ 12;
  with the tracker anchored near full, `I_inferred` stays tiny and `d_5` crawls; additionally,
  fresh-off-charge readings 4230 ≥ table top (4187) put the tracker in "charging" mode where
  `d_5` cannot walk upward at all. The level hangs.
- **Cliff (92 → 1 % in 44 min):** once voltage crossed into the table's steep region
  (< 3500 mV), `d_3` jumped through 30+ DOD points at once; the rate limiter (±1/60 s
  rawmonotonic, and the 30-s close-poweroff wake cadence below 3400-ish mV) walked the
  display down 91 points in 44 minutes.
- **Park at 1 % (~3 h):** the table maps 3420–3400 mV to DOD ≈ 99 and the UI bottom-tracking
  (`V_0PERCENT_TRACKING 3450`, `SYSTEM_OFF_VOLTAGE 3400`) holds 1 % until the hardware
  cutoff. Meanwhile ~2.3 % of real capacity remained — the device ran 3 h at "1 %".

## 3.3 Run-1 corroboration under load

Run 1 (sampler-contaminated, ~58 % awake, Wi-Fi active): level flat 72 % at 3589 mV for 3 h,
then 72 → 15 % as voltage fell 3589 → 3412 mV in 3.5 h, then death. On the new curve
(Appendix B, t2), 3589 mV ⇒ DOD ≈ 72 → level ≈ 28 %; the device died ~3.5 h later at an
estimated 150–400 mA awake load — consistent with ~500–1000 mAh remaining at the plateau.
The same defect, amplified by load (the old table's under-report band), killed the device
"at 15 %". The new table reads this regime correctly by construction.

## 3.4 Charge-phase corroboration

From the live charge curve (`post-recharge.csv`): 2 % → 3 % → 5 % → 7 % across 30 min at
~870–923 mA accepted. Physics says 30 min at ~900 mA moves 450 mAh ≈ 22 pt of a 2000 mAh
cell (≈ 4–5 pt per 10 min during CC). The gauge showed ≈ 1.3 pt/10 min — the same plateau
mechanism in the charge direction (the D5 tracker's charge-mode walk is voltage-anchored to
the wrong table). With the measured tables, early-CC readings map: 3603 mV under 870 mA ≈
compensated ≈ 3440–3470 mV ⇒ DOD ≈ 88–92 ⇒ level 8–12 % — the band the cell was actually in.

## 3.5 Non-causes (checked, excluded)

- **Q_MAX scale (alone).** A wrong 2000-vs-2400 mAh scales the integrated-DOD slope (d_1/d_2
  path) but does not move the voltage lookup (`d_3`, the path the UI actually follows) and
  cannot produce a 44-h plateau at −35 pt. Secondary term; handled in §6.3 by measurement.
- **`wifi_sleep_policy` / Deep Sleep.** Power-side variables; the gauge map is wrong at every
  load examined (idle run 2, loaded run 1, charging). Excluded by the task, confirmed here.
- **NTC / temperature table.** Batt temp read 24.0 °C steady through both runs (plausible);
  `Batt_Temperature_Table` untouched by D49.
- **ISense path (`CUST_R_SENSE 200`).** Charge-current reads ~870–923 mA, plausible for the
  autonomous SW6106 into a ~2 Ah cell (≈ 0.45 C). No contradiction; untouched.
- **Charging thresholds (D6).** SW6106 is autonomous; `cust_charging.h` notification
  thresholds unchanged (D6 invariant). `V_0PERCENT_TRACKING 3450` / `SYSTEM_OFF_VOLTAGE 3400`
  are consistent with the measured tail (functional empty ≈ 3390–3400 mV) — deliberately
  kept.

---

# 4. Architecture options

| Option | Description | Verdict |
|---|---|---|
| **G1 — Measured table transplant (D49)** | Replace `battery_profile_t0..t3` with the run-2-measured curve (temperature variants via interpolated a106 thermal deltas), re-scale `r_profile_t0..t3` from the charge-curve anchor, align all DOD keys, keep `Q_MAX 2000` pending CAL-1's measured capacity. Zero C-code changes. | **RECOMMENDED** |
| G2 — Single-temperature table + fixed 25 °C | Same payload but compile one curve and freeze TBAT. | Rejected: discards the MTK thermal model for zero benefit; TBAT sensor works (24 °C readings); more invasive to the mechanics (forces `FIXED_TBAT_25` semantics) than a data-only swap. |
| G3 — Parameter-only tuning (Q_MAX / CAR_TUNE / AGING / OCV_BOARD_COMPESATE) | Keep generic tables, tune scalars. | Rejected: the defect is curve *shape*, not scale; no scalar fixes a ±35-pt non-monotonic-shaped mapping error (§3.2). |
| G4 — Userspace/framework remap | Re-map reported % in Android. | Rejected (§9): kernel policies (low-power wake cadence, 0 %-tracking, shutdown) would still run on the wrong internal DOD; contaminates the M-GAUGE witness channel; a flattering lie is worse than an honest one (v1.0.6 §5.2). |
| G5 — Kernel ISense coulomb-integrating gauge | Write a real coulomb counter on the ISense AUXADC channel to replace the OAM voltage model. | Rejected for D49: large new kernel surface against an un characterised channel (reads 0 in discharge, F8 — sign-blind), days of regression risk; the OAM machinery behaves correctly once its tables are true. Revisit only if CAL-1 shows the table-driven gauge cannot hold the §7 band. |

**Decision (ADR-OQ3-1, §15): G1.** It is the minimal, evidence-locked, fully revertible
change that addresses the measured defect; it needs no new mechanism, so residual risk is
table content only — which CAL-1 measures.

---

# 5. Decision 1 — Measurement plan (CAL-1)

## 5.1 Can the existing data be used directly?

**Yes for the ZCV source; no for capacity; and a dedicated cycle is still required — as the
acceptance gate, not as an input to this patch.**

- The **run-2 discharge trace is used directly** as the D49 ZCV basis. It is denser and
  cleaner than any procedure a laboratory-style calibration would produce on this device:
  31 voltage anchors spread over the full 4230→3390 mV working range at ~24 °C, under a
  99.3 %-deep-sleep, near-constant micro-load — i.e., nearly at open circuit, which is
  exactly what an OCV table must encode. No dedicated pre-D49 cycle can improve on it;
  it would only cost ~3 days and reproduce it.
- **`post-recharge.csv` cannot serve as the ZCV source** (charging terminals are
  load-lifted by up to ~160 mV at ~900 mA, and three rows are three points). It *is* used
  for the R-scale anchor and charge-rate sanity (§3.4, §6.2), and its loop continues into
  CAL-1 phase A.
- **CAL-1 (defined below) is required** for three things existing data cannot give:
  (1) a charge-phase coulomb integral ⇒ the cell's true full-charge capacity (settles
  2000-vs-2400 by measurement, G-R6); (2) an anchor-density pass over the knee (3900–3780 mV)
  and tail (< 3500 mV) where the time-linearization model carries ±3 pt of model uncertainty;
  (3) the acceptance evidence that D49's gauge stays inside the §7 error band — run **on the
  D49 image**, so the measurement doubles as validation. If CAL-1 and the D49 table disagree
  beyond band, its anchors feed a follow-on **D50** refinement entry (§14).

CAL-1 is run by the operator on the physical device. It reuses the existing zero-contact
soak protocol and the existing charge-phase sampling loop shape — no tooling changes
(G-R4); the v1.0.7 analyzer/parser fixes in flight are not touched by this spec.

## 5.2 CAL-1 phase A — charge to full (capacity + R + charge-tracking evidence)

Precondition: device at functional empty (auto-shutdown at 000) — the state it is in after
any exhaustion run; for the scheduled CAL-1 this is "the day the D49 flash happens",
continuing the run-2 revival charge.

1. Charge on the stock AC path, uninterrupted, screen off, from auto-shutdown to
   `CHR_BATFULL` (status 5 / "Full"), then hold 30 min on charge.
2. Sample every **10 min** (the existing P3 loop shape, verbatim): timestamp, `capacity`,
   `batt_vol`, `batt_temp`, `status`, `BatteryAverageCurrent`, `InstatVolt` (F8 channels).
3. dmesg captures at start, mid-CC, CV knee (~4050 mV), BATFULL detection, and +30 min:
   `dmesg` filtered for `FGADC|oam_|bat_thread|AvgVbat` (F10 formats). The
   `[fg_qmax_update_for_aging] … new_qmax=…` line at BATFULL is **required** capture — it is
   the gauge's own learned-capacity witness (F6).
4. Deliverables (host): the phase-A CSV (one row per sample), the five dmesg excerpts, and
   the computed **Q_meas = Σ avg_current_i × Δt_i / 3600 mAh over rows with
   100 ≤ avg_current ≤ 1200 mA**, plus the taper-tail estimate (~5–8 % adder for the CV
   region where the channel under-reads declining current — compute it, don't guess: extend
   integration until avg_current < 100 or status=5, using measured tail rows).

**Validity (phase A):** temp within 15–35 °C at every row; no unplug; ≥ 12 rows during CC;
avg_current never 0 during CC before the taper; BATFULL reached within 4 h (the SW6106's
regime). Any violation ⇒ repeat phase A; a second failure ⇒ escalate to Bob (charger-side
defect, out of D49 scope).

## 5.3 CAL-1 phase B — discharge to empty (ZCV verification anchors)

This is the standard 48-h zero-contact soak shape (S-START per the existing gate doc; run-3
counting/limits already govern it) — on the D49 image, the run simultaneously serves as the
next soak-gate data point and as D49 acceptance.

1. Unplug at confirmed BATFULL (UI 100 %, status 5 sustained). No screen-on, no cable,
   no host contact (the R-INSTR rule) until auto-shutdown.
2. At shutdown: power on, AC, capture `dumpsys batterystats --history` (H1) before the
   history cools past availability, then the header dump (H2) and a battery status dump —
   the revival procedure already documented for run 2, verbatim.
3. Deliverables: H1 (contains the `volt=` anchors and level steps), H2, revival state row.

**Validity (phase B):** cumulative awake ≤ 10 % (same load-model assumption as run 2);
≥ 20 `volt=` anchors with ≥ 3 below 3500 mV and ≥ 2 inside the knee band 3780–3960 mV;
batt temp 15–30 °C at capture; total on-battery realtime ≥ 40 h (run 2 gave 52.3 h;
a substantially shorter run under valid sleep implies reduced capacity → feeds §7.3 T-G1,
not a gauge verdict).

## 5.4 Channels and why (exhaustive list)

| Channel | Path | Phase | Used for |
|---|---|---|---|
| `capacity` | `/sys/class/power_supply/battery/capacity` | A, B | the gauge under test (UI_SOC) |
| `batt_vol` | same | A, B | 10-sample VBAT mV (table input domain) |
| `batt_temp` | same | A, B | validity (t2-basis ±) |
| `status` | same | A | CC/CV/BATFULL transitions |
| `BatteryAverageCurrent` | same | A only | Q_meas integrand (0 while discharging, F8) |
| `InstatVolt` | same | A | instantaneous VBAT (vs averaged) |
| dmesg `[FGADC]` 19-field | kernel log via adb | A (B at revival) | meter internals: capacity_by_v, capacity_by_c, columb, qmax_aging |
| dmesg `[oam_run_inf]` / `[oam_result_inf]` | kernel log | A (B at revival) | tracker state d1..d5/UI — verification that d_5 convergence is now driven by true voltage |
| dmesg `[fg_qmax_update_for_aging]` | kernel log | A | learned-capacity witness (F6) |
| batterystats H1 `volt=` + level steps | `dumpsys batterystats --history` | B (revival) | the calibration anchors (Appendix A form) |

Cadence: phase A 10 min (existing loop). Phase B: natural battery-thread cadence (F9:
90 min > 3600 mV; 5 min < 3500 mV; 30 s imminent-off) — do not alter; the wake thresholds
stay as-is in D49 (§6.5).

## 5.5 What counts as a valid anchor (normative)

A phase-B `volt=` event is an anchor iff: it is attached to a real `+running` interval in H1
(fresh AUXADC sample, not history echo); batt temp at the nearest reading is within the
validity band; no charge event since unplug; and the event timestamp is within the run (t0 at
unplug to SHUTDOWN event). DOD assignment: `DOD_i = t_i / T_total × 100` with `T_total` the
on-battery realtime from H2 — the time-linearization error is ≤ ~1–2 pt per anchor under the
validity awake bound, except inside the knee and tail where it is bounded at ±3 pt and
recorded as model uncertainty. Phase-B level readings are **never** used as anchors (the
gauge is the unit under test); only `(t, mV)` pairs are.

## 5.6 OCV↔SOC derivation (the normative transform)

The same algorithm produced Appendix B and must produce any D50 refinement (Forge commits it
as `build/gen_gauge_tables.py`, §10):

1. Anchors → polyline `V(DOD)` (piecewise-linear through the 31 points, Appendix A).
2. Sample `V` at the 75 DOD keys = the a106 t2 key multiset (row-count and keys are a
   hardware contract of the runtime row-wise interpolation, F4).
3. Enforce strict decrease: walking left→right, `V[j] = min(V[j], V[j−1] − 1 mV)`
   (removes flats and the a106 duplicate-voltage tail, which is a division-by-zero hazard in
   `fgauge_read_v_by_d`; D49 deliberately does **not** reproduce upstream's `{100,3253},
   {100,3253}` duplicate rows).
4. Thermal variants: `V_tN[j] = V_t2[j] + (Ṽ_a106,tN(key_j) − Ṽ_a106,t2(key_j))` where `Ṽ`
   interpolates the a106 source tables **as DOD polylines** (duplicate tail keys resolved
   last-row-wins), clamp ≥ 3000 mV, re-monotonized. This preserves the MTK thermal model's
   direction (colder ⇒ lower OCV) without importing its row misalignment.
5. R tables: `R_tN[j] = max(110, round(0.85 × R_a106,tN[j]))` mΩ, with each R row's voltage
   re-tagged to the new ZCV row voltage (a106 convention: r-profile row voltage ≡ battery
   profile row voltage). Scale anchor: charge-curve Δ(V_term − OCV)/I ≈ 120–190 mV/A over
   the low-SOC region ⇒ R ≈ 120–190 mΩ vs a106's ~160–220; central scale 0.85. Tolerance
   ±30 % (second-order at this device's loads, §13).
6. All four battery tables and all four R tables: exactly 75 rows, identical key multisets.

---

# 6. Decision 2 — the D49 delta

## 6.1 What the patch contains

`patches/kernel/D49-gauge-zcv-calibration.patch` touches **exactly two files**, both under
`arch/arm/mach-mt6582/q5/power/` (the copytree'd board dir — a106 sources stay untouched as
reference, per the M2 layout):

| File | Change |
|---|---|
| `cust_battery_meter_table.h` | Replace the eight arrays' initializers: `battery_profile_t0..t3` ← Appendix B (measured); `r_profile_t0..t3` ← Appendix B (×0.85, floor 110 mΩ, retagged voltages). **Untouched:** `Batt_Temperature_Table` (NTC, both variants), the `battery_profile_temperature` / `r_profile_temperature` 75-row zero buffers (runtime-constructed, F4), the pull-up/pull-down constants, function prototypes. |
| `cust_battery_meter.h` | Optionally `Q_MAX_*` per §6.3 (the initial D49 keeps 2000 = D4's value; a one-line `Q_MAX` amendment rides CAL-1's result — see the decision rule). Every other define untouched. |

The patch carries the D-series header comment: defect, mechanism, evidence (run-2 anchors,
Appendix C error table), invariants (75 rows/key alignment/strict decrease/endpoints), revert
criterion, and a pointer to this spec.

## 6.2 The new tables (summary; full payload = Appendix B)

- Top: row 0 = (DOD 0, 4230 mV) — the observed full-charge rest/unplug point (old: 4187).
- Upper shelf: gentle −4 to −7 mV/pt slope to (DOD 65, 3939) — the old table had the
  half-pack point here at 3775 mV, the entire source of the +35-pt mid-band lie.
- Knee: (65, 3939) → (70, 3615) — the real cell's mid knee; the tracker now steps *through*
  it at true voltage correspondence instead of cliff-jumping a stale region.
- Lower shelf: (75, 3578) → (90, 3483); tail: (98, 3414) → (100, 3390) → last row
  (100, 3378) — functional empty sits at 3390–3400 ≈ `SYSTEM_OFF_VOLTAGE 3400` (unchanged,
  §3.5): the device will now read ~1–3 % in the band where it used to park.
- Thermal: t0/t1 sit 0–30 mV below t2 mid-band (colder lower, MTK direction); t3 +5–9 mV.
  All extrapolated shapes; **measured only at 25 °C** — stated honestly, validated in CAL-1's
  validity band (15–30 °C interpolates t1↔t2↔t3 within ~3 mV of t2 at 24–26 °C).
- R: t2 mid-flat ≈ 134–136 mΩ, tail ≈ 174–187 mΩ, floor 110 — the a106 shape scaled to the
  charge-curve anchor (±30 % tolerance, refined by CAL-1 phase A into a possible D50).

## 6.3 Q_MAX — resolving the 2000-vs-2400 discrepancy in the records

The two numbers in the records have different provenance:

- **2000 mAh** — the physical cell's rating (product listing/label line of evidence,
  `.specs/hardware-facts-q5-mint.md`, "confirmed from the listing"), used by D4 as the OQ-2
  default.
- **2400 mAh** — appears only as Android batterystats' "Estimated battery capacity"
  (run-1 dumps) and downstream gate text. That estimate reads the framework power-profile
  constant (marketing lineage), **not** a measurement; it is gauge-independent folklore that
  then fed a circular "actual drain 2376–2400 mAh" reading (v1.0.6 §2.2 already flagged this
  inheritance).

**Decision (ADR-OQ3-2):** D49 keeps `Q_MAX_* = 2000` (the physical-evidence value; the D4
comment block stays accurate). CAL-1 phase A then measures `Q_meas` (charge integral, §5.2)
with the `[fg_qmax_update_for_aging]` print as corroboration. **Decision rule:**
`|Q_meas − 2000| > 100 mAh` ⇒ a one-define follow-up patch (D50-class, same series
mechanism) sets all eight `Q_MAX_*` to `round5(Q_meas)`; otherwise the value stands.
Independent limb: `Q_meas < 1400 mAh` (70 % of the 2000 label rating) ⇒ battery-health
advisory to the owner (the T-G1 spirit, §7.3) regardless of the table decision — the gauge
still reports truthfully against the cell as-found. The 2400-based constants inside gate
text (M-SLEEPCUR's `×(2400/800)` slope-to-mA shortcut, T-G1's "70 % of 2400") are
curve-shape-blind and are **superseded** by §7.3's re-baselined forms; the gate document
itself is Karen's to amend at the v1.0.8 gate amendment (this spec does not edit the
in-flight v1.0.7 text).

Aging-learning behavior under D49 (F6), stated explicitly: the learned
`gFG_BATT_CAPACITY_aging` is recomputed at BATFULL from the OAM-inferred columb when the
cycle started below DOD 15, tuned by `AGING_TUNING_VALUE 103`; it is RAM-only and reloaded
from `Q_MAX_*` at every boot. With true tables its input (inferred capacity) becomes
meaningful; with the phase-A charge-from-empty precondition (DOD0 > 85 satisfied), CAL-1
produces the first trustworthy learned value — captured as the §5.2 witness line. No
parameter changes to the learning path in D49.

## 6.4 How D49 preserves D47 and everything before it

Structural — no new preservation code is needed, and none is added:

- `build/kernel-d49.series` = `build/kernel-d47.series` verbatim plus one final line,
  `D49-gauge-zcv-calibration.patch`. `build/prepare_kernel.py` re-extracts the pristine
  kernel at the pinned revision, copytrees a106→q5, applies the series in order:
  D49 lands **after** D47, so every earlier delta is byte-preserved by construction and D49's
  two-file scope is enforced by a scope gate (§10).
- The D5 invariant ("`cust_battery_meter_table.h` is a verbatim a106 clone") is intentionally
  **retired by D49**: the D49 gate block replaces it with the stronger check — the file
  differs from a106 *exactly* by the Appendix B payload (the host test re-derives the table
  from the committed anchors and compares). The DELTA-NOTES entry records the supersession
  and the reason (OQ-3 evidence).
- The retired-M1b-era `build/50_kernel_delta.sh` keeps its D5 assert (it is not in the
  d47/d49 build path; touching it is out of scope). If it is ever resurrected, its D5 check
  must be skipped for tags ≥ d49 — noted in DELTA-NOTES, not implemented now.

## 6.5 Explicitly unchanged (regression surface fence)

- `cust_charging.h` (D6) — all thresholds, including `V_0PERCENT_TRACKING 3450` and
  `ONEHUNDRED_PERCENT_TRACKING_TIME 10`.
- Wake cadence constants (`VBAT_NORMAL_WAKEUP 3600`, `VBAT_LOW_POWER_WAKEUP 3500`, periods)
  — F9 behavior identical; with the true curve, the 5-min cadence now engages at ~12 %
  remaining instead of wherever the wrong table put it — the intended coupling of "poll more
  when actually low".
- `CUST_TRACKING_POINT 14`, `CAR_TUNE_VALUE 94`, `AGING_TUNING_VALUE 103`, `MinErrorOffset`,
  `FG_VBAT_AVERAGE_SIZE 18`, `CUST_R_SENSE 200`, `FG_METER_RESISTANCE 0`, all `CUST_POWERON_*`
  tolerances.
- `SYSTEM_OFF_VOLTAGE 3400` (include/mach/battery_common.h) — matches the measured tail.
- `gFG_15_vlot`'s "over range, reset to 3700" log may still appear at init (with the new
  table, `v_by_capacity(86) ≈ 4180 > 3800 → clamp 3700`): **cosmetic in this build**
  (its only consumer, nPercent tracking, is `#if defined(SOC_BY_HW_FG)` — not compiled).
  Deliberately not chased; changing `CUST_TRACKING_POINT` would alter low-battery UX
  semantics, which is out of scope.
- Defconfig: zero changes (the build asserts an empty defconfig diff, as ever).
- No C-code edits anywhere. No userspace/framework edit (§9).

---

# 7. Decision 3 — acceptance

## 7.1 What a correct gauge looks like on this device (bands)

On the calibrated device at its dominant idle load (CAL-1 phase B validity conditions):

| # | Assertion | Band | Measured from |
|---|---|---|---|
| AC-1 | Level is **monotonic non-increasing** while unplugged (the kernel already clamps, F5; the table must make the clamp passive, not active) | no upward level step in any 1-h window | H1 level steps |
| AC-2 | Level tracks the voltage anchors: at every valid phase-B anchor, `|100 − DOD(t/T) − level_reported| ≤ 5 pt` | ±5 pt | H1 `volt=` + level |
| AC-3 | First-30-min-after-unplug transient (surface-charge bleed 4230 → ~4200) | error ≤ 10 pt allowed there only | H1 |
| AC-4 | **No plateau:** never level-flat ≥ 3 h while `volt=` decayed ≥ 20 mV | 0 STALL annotations under the new §7.3 band | M-GAUGE |
| AC-5 | **No cliff:** no level-step run of Σ ≥ 15 pt against ≤ 50 mV of volt movement | 0 CLIFF annotations | M-GAUGE |
| AC-6 | Charge tracking (phase A): level rises ≥ 2 pt per 10 min during CC at ≥ 850 mA, and `|level − (start + 100×∫I dt/Q_MAX)| ≤ 10 pt` at each row | G3-lineage criterion, charge direction | phase-A CSV |
| AC-7 | Full behavior: UI pins 100 % only at/after `CHR_BATFULL`, then holds through the 30-min taper hold | phase-A CSV + dmesg |
| AC-8 | Empty behavior: UI reaches 000 with `batt_vol` ≥ 3390 mV (no premature death at > 3450 mV… the 3450/3400 forced-tracking semantics unchanged); a 3 % → 1 % dwell of ≥ 1 h at idle before 000 is *expected* (the tail is real capacity now) and must not present as a level-freeze against falling voltage (AC-4 governs) | phase-B H1 tail |
| AC-9 | First boot after the flash: level may jump once by ≤ 40 pt (RTC-spare re-anchor, F7) — documented, one-time, cleared at the first BATFULL; a jump > 40 pt or repeated jumps ⇒ defect report, not acceptance | operator boot log |

Whole-run sense check: at run-2's exact profile, a correct gauge reads ≈ 100 − (t/52.3 h)×100
±5 — i.e., 50 % at ~26 h, 25 % at ~39 h, 10 % at ~47 h.

## 7.2 On-device validation procedure (operator)

In order, on the D49 image:

1. **Boot smoke** (5 min): boots; `uname` banner = q5-d49 build host tag; `capacity` plausible
   (within AC-9's one-jump rule); `dmesg` shows `<DOD,Voltage> at 24 = <…>` dump matching
   Appendix B t1↔t2 interpolation (compile-time rows — proves the right kernel **and** the
   right table); no `fgauge get ZCV profile : fail` / R-table-fail lines.
2. **CAL-1 A** (§5.2) → compute Q_meas; apply the §6.3 decision rule (D50 trigger or not).
3. **CAL-1 B** (§5.3) → anchors, AC-1…AC-8 verdicts, M-GAUGE table (Karen, §11).
4. **Everyday sanity** (48 h normal use after CAL-1s): level never climbs unplugged, no
   "stuck" indicator ≥ 3 h with visible voltage decay, low-battery warnings at plausible
   times.

## 7.3 Post-fix M-GAUGE / T-G1 thresholds (what they become)

M-GAUGE keeps its two flags with bands re-justified for the true curve (the old bands were
sized for a gauge we knew was lying):

| Flag | Old band (v1.0.6 §4.3) | New band (this spec) | Why it is now the right tripwire |
|---|---|---|---|
| STALL | level flat ≥ 4 h while volt decays ≥ 30 mV | level flat ≥ **3 h** while volt decays ≥ **20 mV** | On the calibrated curve the idle level moves ≈ 1.9 pt/h mid-band with ~4–9 mV/pt sensitivity; a correct gauge cannot sit flat 3 h through a 20 mV fall. |
| CLIFF | level-step run Σ ≥ 15 pt vs ≤ 50 mV | **unchanged** | Physically unhittable on the true curve at idle (worst true slope is the knee at ~30 mV/pt over ~5 pt); a hit now means a new defect class, exactly what the flag exists for. |
| T-G1 limb 1 | ≥ 3 CLIFF flags | unchanged (under new M-GAUGE) | escalation to Bob |
| T-G1 limb 2 | learned capacity < 70 % of **2400** mAh | `Q_meas` (CAL-1 charge integral) < **70 % of the burned-in Q_MAX** (2000 at D49 ship ⇒ < 1400 mAh) | capacity truth replaces power-profile folklore; advisory = owner-facing battery-health note + re-baseline of all %-based expectations; not a gate failure |
| T-G1 limb 3 (new) | — | any CAL-1 anchor gauge error > **8 pt** (AC-2's 5 pt + 3 pt model uncertainty) | **D50 refinement trigger**: anchors to Bob, table regenerated per §5.6 |

---

# 8. Decision 4 — release and rollback

## 8.1 Vehicle and artifacts

- **Version vehicle: v1.0.8.** v1.0.7 stays the tooling-only release (nothing flashed by it);
  v1.0.8 is the first image delta after v1.0.5. Heading/status wording: not "experimental
  TEST" — per the 2026-12-20 owner decision — with the gauge-fix claim stated conditionally
  until CAL-1 closes (§8.3).
- **Artifacts:** `out/boot-d49.img` (+ `.sha256`), built by the standard chain
  (`build/88_kernel_delta_gauge.sh` → `75_kernel_delta_coherent_dma.sh` with
  `Q5_KERNEL_TAG=d49`; `repack_live_boot.py` against the standard base boot image — Lithium
  header args and stock ramdisk bytes unchanged, E4 contract). **Boot partition only:**
  system.img and logo.bin remain the v1.0.5 pins, re-listed hash-identical in
  `manifests/release-v1.0.8.json`.
- Install path: the established recovery-sideload/adb boot-partition path the project already
  uses (`build/install_adb_recovery.py` family) — referenced, not redefined. Data preserved;
  no wipe; no ramdisk delta, so system-side state (including the RTC-spare SOC context, F7)
  carries over with at most the one documented level jump (AC-9).

## 8.2 Rollback

- **Backout = flash the D47 boot.img** from `manifests/release-v1.0.5.json` (sha256
  `510c6a57…`, on-hand by definition). System/logo never moved. This is byte-identical
  restoration of the pre-D49 gauge behavior — the change is data-only in the kernel payload
  and has no persistent side effects beyond the volatile OAM state and the RTC-spare value,
  which re-tolerances on any boot (F7). One cosmetic note: the first D47 boot after rollback
  re-reads SOC against the old (wrong) table — the pre-D49 plateau/cliff behavior returns;
  that is the point of the rollback.
- **Rollback triggers (any one):** (a) boot failure or instability attributable to the image;
  (b) CAL-1 verdict REGRESS — M-GAUGE annotations on D49 *worse* than the run-2 baseline
  (≥ 1 STALL or ≥ 3 CLIFF under the new bands), or any anchor error > 15 pt; (c) owner judges
  UX worse. Rollback decision notes the trigger and files the D49 branch evidence for a D50
  attempt rather than abandoning OQ-3 — T-G1 already fired; the defect is proven to exist.

## 8.3 Evidence that closes the work

1. Host: green `88_kernel_delta_gauge.sh` run (all gates incl. the new table test), build
   log + parity strings (`battery_meter`/`[FGADC]` present), sha-pinned artifact.
2. On-device: boot smoke lines (§7.2-1) incl. the `<DOD,Voltage>` table dump.
3. CAL-1 phase A: Q_meas + learned `new_qmax` witness + charge-tracking rows (AC-6/AC-7).
4. CAL-1 phase B: anchor table with AC-1…AC-8 verdicts (Karen's verdict JSON +
   `docs/validation/v1.0.8-gauge-cal1-<date>.md`, sanitized per the repo privacy lint).
5. §6.3 decision recorded (Q_MAX stands at 2000 or D50 issued; T-G1 capacity-limb statement).
6. `manifests/release-v1.0.8.json` + release notes (Quill) stating the fix and its measured
   error band; gate-text amendments for §7.3 lands with the next gate edit, not retroactively.

---

# 9. Decision 5 — interim userspace mitigation

**Judged unnecessary; explicitly out of scope.** Reasons: (a) the kernel's own power
behavior (wake cadence F9, 0 %-tracking, shutdown) consumes the same wrong DOD — a UI remap
would paint the number while the device still misbehaves underneath it; (b) any userspace
rescale contaminates the M-GAUGE witness channel that CAL-1 and future soak runs depend on
(the gauge is a witness, not a defense — v1.0.6 §4.4); (c) the defect is accuracy, not
availability — the device runs to empty and charges fine; (d) the kernel fix and the
userspace hack would land in the same calendar window anyway, and only one of them is
revertible without a data-preserving system flash. If CAL-1 *fails hard* (G5-class
reconsideration, §14), the mitigation question may be re-raised at that design review —
until then, no userspace gauge code is written.

---

# 10. Implementation specification (Forge)

Forge should need no architectural interpretation; everything below is mechanical.

## 10.1 Repository additions (committed)

| File | Kind | Content |
|---|---|---|
| `patches/kernel/D49-gauge-zcv-calibration.patch` | unified diff, `-p1` | Exact replacement of the eight array initializers in `arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h` with Appendix B's payload. Header comment: this spec's §3/§6 distilled (defect, mechanism, evidence, invariants, revert criterion). **Scope: this one file.** (`cust_battery_meter.h` is touched only if the §6.3 rule fires **before** the first D49 build — see 10.3 note.) |
| `patches/kernel/calibration/q5-zcv-anchors-run2.csv` | data | 31 rows, columns `t_s,volt_mv,dod_pt` — Appendix A's anchor set (numbers only; the privacy rule applies to this file too). |
| `build/gen_gauge_tables.py` | host tool | The §5.6 algorithm, executable: reads the anchor CSV + the a106 `cust_battery_meter_table.h` (from the prepared kernel tree), emits the eight tables as C initializers, prints the structural self-checks. Deterministic (no wall-clock/random inputs). |
| `build/test_gauge_tables.py` | host test (pytest-style, mirroring `build/test_kpd_filter.py` conventions) | Parses the **patched** header in the prepared tree and asserts every §10.3 invariant, including re-deriving the expected tables from `q5-zcv-anchors-run2.csv` via the same algorithm and comparing row-for-row. |
| `build/kernel-d49.series` | series | `kernel-d47.series` + `D49-gauge-zcv-calibration.patch` (last line). |
| `build/88_kernel_delta_gauge.sh` | wrapper | Six-liner per house pattern: `export Q5_KERNEL_TAG=d49; exec …/75_kernel_delta_coherent_dma.sh "$@"`. |
| `patches/kernel/DELTA-NOTES.md` | notes +1 entry | D49 entry (below). |

## 10.2 `75_kernel_delta_coherent_dma.sh` amendments (minimal, patterned)

1. Tag case list: add `d49` (`case "$tag" in d36|…|d46|d47|d49)`).
2. Every conditional gate block that currently reads `[ "$tag" = d46 ] || [ "$tag" = d47 ]`,
   `[ "$tag" = d43 ] || [ "$tag" = d47 ]` (wi-fi-mac test), and the `d47` D45/D46/D47 block:
   extend to include `d49` — the d49 build must re-pass **all** d47 gates (kpd filter, touch
   protocol, wifi MAC, jump-label/RODATA asserts, D45/D46/D47 greps, defconfig outcome
   asserts), because D49's tree must be delta-identical outside the two board power headers.
3. New `if [ "$tag" = d49 ]` gate block:
   - `python3 "$repo/build/test_gauge_tables.py" "$kernel"` **before** the zImage build.
   - Scope gate: `grep '^--- a/' patches/kernel/D49-*.patch | sort -u` equals exactly
     `--- a/arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h` (plus
     `…/cust_battery_meter.h` iff the §6.3 Q_MAX line rides — the block reads the series'
     last patch and derives the allowed set: one file, or these two).
   - No-defconfig gate: patch must not touch `arch/arm/configs/` (same pattern as D47 gate 7).
   - Supersession gate: `cmp -s q5/power/cust_battery_meter_table.h a106/power/cust_battery_meter_table.h`
     must now **fail** (D5 clone retired; the test_gauge_tables run is what makes this safe).
   - Parity strings gate (β-blob): `battery_meter` and `[FGADC]` still present (existing
     check in the chain), and no new `fgauge … fail` class strings appear.
4. Determinism: unchanged (`KBUILD_BUILD_USER=codex`, `KBUILD_BUILD_HOST="q5-d49"`, the fixed
   timestamp), output `out/boot-d49.img` + `.sha256`, build log `out/d49-build.log`.

## 10.3 `test_gauge_tables.py` required assertions (the table contract)

Parse `q5/power/cust_battery_meter_table.h` after series application; FAIL the build unless:

1. Each of `battery_profile_t0..t3` has **75 rows**; the DOD key multisets are identical
   across all four and equal the committed key list (a106 t2 keys: 0,2,3,5,6,8,10,11,13,…);
   first key 0, last key 100.
2. Voltages **strictly decrease** row-to-row within each battery table (no flats, no
   duplicates — kills the upstream div-zero hazard rows).
3. Endpoints: `t2` row0 ∈ [4210, 4240] mV; `t2` last row ∈ [3300, 3410] mV; every tN row in
   [3000, 4245].
4. Thermal ordering per row: `tN ∈ {t0,t1}` ≤ t2 ≤ t3 within ±2 mV slack (integer rounding).
5. Each `r_profile_tN` has 75 rows; resistances ∈ [110, 800]; each R row's voltage equals the
   same-index battery row's voltage of its temperature (the retag contract).
6. **Value-locked:** re-run the §5.6 generator from the committed anchor CSV and the pristine
   a106 table (parsed from the same prepared tree's `a106/` copy) and require the emitted
   eight tables to equal the patched header's eight tables exactly (the true anti-typo gate).
7. `NTC` table and the two 75-row zero buffers untouched vs the a106 file (cmp the specific
   regions, e.g. by brace-section extraction).
8. In `q5/power/cust_battery_meter.h`: `FG_METER_RESISTANCE 0`, `CUST_R_SENSE 200` in the
   `#else` branch, `CAR_TUNE_VALUE 94`, `AGING_TUNING_VALUE 103`, `CUST_TRACKING_POINT 14`,
   wake thresholds 3600/3500/5400/300/30 all unchanged from a106/D4 state; and
   `Q_MAX_POS_50 == Q_MAX_POS_25 == Q_MAX_POS_0 == Q_MAX_NEG_10 == Q_MAX_*_H_CURRENT` (the
   uniform rule) with the common value ∈ {2000} until the §6.3 rule changes it.
9. No other content delta in either file vs a106 + D4 + Appendix B (line-oriented
   difference summary printed for the build log).

## 10.4 DELTA-NOTES.md — D49 entry (normative content)

- What: measured ZCV/R transplant for the Q5 cell (OQ-3); anchors
  `patches/kernel/calibration/q5-zcv-anchors-run2.csv`; generator `build/gen_gauge_tables.py`;
  test `build/test_gauge_tables.py`.
- Invariants: §10.3 list; scope = the two board power headers; zero C-code; defconfig empty;
  all d47 gates re-run green.
- Supersession: retires the D5 verbatim-clone invariant for `cust_battery_meter_table.h`
  (reason: OQ-3 measured evidence; noted for any future resurrection of the retired
  `50_kernel_delta.sh`: skip its D5 `cmp` for tags ≥ d49). D4's `cust_battery_meter.h`
  change stands (Q_MAX uniform 2000 retained).
- Rationale cites: this spec, the 2026-12-20 owner decision, T-G1 (v1.0.6 §5.1).
- Revert criterion: flash the v1.0.5 boot.img (rollback, §8.2) — no code-level revert knob
  is needed for a data-only table change; the series mechanism gives the source-level revert
  (drop the last series line → rebuild d47).

## 10.5 Milestones

| # | Milestone | Exit | Owner |
|---|---|---|---|
| M-G1 | Patch + anchors + generator + test + series + wrapper + gates; `out/boot-d49.img` built, host gates green | build log, sha256, gate output | Forge |
| M-G2 | Operator flash (boot only) + §7.2-1 boot smoke | smoke capture | operator |
| M-G3 | CAL-1 phase A → Q_meas; §6.3 decision rule applied (D50 one-liner if triggered — loop back through the same pipeline with an amended `Q_MAX` line and, if needed, regenerated anchors) | phase-A CSV + witness lines | operator + Bob (decision) |
| M-G4 | CAL-1 phase B → H1/H2/revival captures | artifacts staged | operator |
| M-G5 | Karen verdict per §11 (AC-1…AC-8, M-GAUGE, T-G1 limbs) → PASS closes OQ-3; REGRESS ⇒ §8.2 rollback path | verdict doc | Karen |
| M-G6 | Release vehicle: `manifests/release-v1.0.8.json`, docs/releases note, README/CURRENT-STATUS (Quill); gate-text amendments per §7.3 at the next gate edit | release record | Quill |

Rollback at M-G2–M-G4 at any instability ⇒ §8.2 (flash D47 boot.img), record trigger, D50 planned from whatever evidence exists. **Forge must NOT** flash; operator gates M-G2.

## 10.6 What Forge must not do

- No edits to `battery_meter.c` / `battery_common.c` / the HAL / defconfig / any non-listed
  file (the wrapper gates enforce; discipline anyway).
- No "improvements" to the anchor data (no smoothing, no curve-fitting beyond §5.6; the
  anchors are the evidence).
- No touching v1.0.7 in-flight tooling files (`tests/soak/*`, `pull_v2.py`, the gate doc).
  CAL-1 reuses their behavior by reference only.
- No userspace/framework battery changes (§9). No power_profile edit.
- No flash: Forge stops at the built artifact.

---

# 11. Validation specification (Karen's baseline; expand as usual)

## 11.1 V-GAUGE functional tests (post-M-G2, before CAL-1 verdict)

| ID | Test | Steps (operator-run; Karen writes the runnable form) | Expected |
|---|---|---|---|
| V-G1 | Boot smoke | boot d49 image; capture dmesg | `<DOD,Voltage> at 24` rows interpolate Appendix B (spot-check rows: DOD 0 ≈ 4230, DOD 65 ≈ 3939, DOD 70 ≈ 3615, DOD 100 ≈ 3391); no ZCV/R-table "fail" lines; level within AC-9's jump rule |
| V-G2 | Monotonic idle | 2 h screen-off unplugged, 10-min reads (`capacity`, `batt_vol`) | level non-increasing; any level step ≤ 1 pt per 10 min at idle; `|Δlevel| ≥ 1` follows `|Δvolt|` sign |
| V-G3 | Charge tracking | 30 min on AC from ≤ 20 %, 10-min rows | AC-6 (≥ 2 pt/10 min at ≥ 850 mA; level within ±10 pt of current-integral at Q_MAX 2000) |
| V-G4 | Full pin | continue charge to status 5 + 30 min | UI 100 only at/after BATFULL; `[fg_qmax_update_for_aging] … new_qmax=` line captured |
| V-G5 | First-boot jump | capture level through the flash reboot | single jump ≤ 40 pt, then stable (AC-9) |

## 11.2 CAL-1 acceptance evaluation (the §7.1 bands applied to §5 artifacts)

- Build the anchor table: for each valid H1 `volt=` anchor, `(t, mV, level_reported, DOD_model = t/T×100, error = 100 − DOD_model − level_reported)`. AC-1…AC-5, AC-8 per row/window.
- M-GAUGE under the new §7.3 bands (STALL 3 h/20 mV; CLIFF unchanged) — expected: zero flags;
  any flag is either a real regression or evidence the table needs D50 — report which band
  and which anchors, routed to Bob, not worked around.
- T-G1 limbs per §7.3 (Q_meas vs 1400 mAh advisory threshold; anchor-error > 8 pt ⇒ D50
  recommendation).
- Capacity statement for the owner: Q_meas with method note (CC integral + taper treatment)
  and the health percentage vs the 2000 label rating.

## 11.3 Regression surface (prove nothing else moved)

- Boot-time: same dmesg signature family as D47 boot (no new `[FGADC]` failure strings;
  parity strings passed host-side already).
- Charging D6 surface: precharge/CC/CV and recharge-threshold behavior unchanged (thresholds
  constants untouched); off-mode charge animation path unchanged (system side never touched).
- Suspend wake cadence: H1 `volt=` cadence follows the F9 thresholds (90 min / 5 min / 30 s) —
  same thresholds as D47; verify by cadence, not by constant.
- All D47 device gates that are quick to re-run (touch keys, bezel keys, Wi-Fi MAC stability
  check, camera probe) — Karen's M7/v1.0.5 regression rows, smoke tier only.

## 11.4 Edge cases to cover explicitly

- Reboot mid-discharge: level may re-anchor within the RTC ±40 tolerance; never an **upward**
  jump beyond it unplugged (F5 clamp); then tracking resumes. (This is also why CAL-1 B wants
  zero reboots; a mid-run reboot invalidates the anchor times but not the voltages — record.)
- Warm charge (batt_temp 30–40 °C): level behavior remains monotonic; tables interpolate
  t2↔t3 (≈ +1–4 mV shift at 30–35 °C — sub-point effect; flag anything > 1 pt attributable).
- Charge interrupts in phase A: invalidate Q_meas only (rows partition at the gap; the
  integral resumes — sum contiguous spans, note the gap); the run stays valid for tracking.
- Device dies before BATFULL in phase A (charge-capacity collapse symptom): that IS the
  capacity finding — stop, report `Q_meas < 1400` limb directly to Bob with the CSV.

## 11.5 Suggested verdict record

`docs/validation/v1.0.8-gauge-cal1-<date>.md` + JSON: the §11.1 table with PASS/FAIL per
row, the anchor table with errors, M-GAUGE flags, T-G1 limb values, Q_meas, and a closing
verdict line: `GAUGE-CALIBRATED` / `GAUGE-NEEDS-D50` / `REGRESS-ROLLBACK-DONE`. Privacy lint
applies to all artifacts (the repo's hard rule).

---

# 12. Observability (gauge-specific, on top of repo norms)

- The `<DOD,Voltage> at <T> = <d,v>` boot dump (75 rows) is the single highest-value
  diagnostic: it proves the compiled table, the temperature, and the interpolation in one
  capture. It is mandatory in the flash smoke and in CAL-1 A starts.
- `[oam_result_inf] d1,d2,d3,d4,d5,UI_SOC` at any moment shows the tracker's three opinions
  converging; on D49 mid-idle they should sit within ~5 pt of each other (on D47 they were
  the plateau's smoking gun: `d_3` raced while `d_5` slept).
- `[FGADC]` 19-field rows (F10) at 10-min phase-A cadence give columb/qmax_aging growth.
- The existing sampler CSV channels (level, batt_vol, avg_current_raw, inst_volt_raw) remain
  the framework-level trace; no new channels are introduced by D49.
- Log-volume risk: none — BM_LOG_CRTI rows emit per meter tick (10 s awake; F9 cadence in
  suspend), which run 2 already demonstrated is a trickle on this idle device.

---

# 13. Failure analysis and risks

| # | Risk / failure mode | Likelihood | Mitigation / bound |
|---|---|---|---|
| RK-G1 | Knee-band model error (anchors 3937→3658 mV assigned by time-linearization carry ±3 pt; the band had extra wakes) | medium | CAL-1 B's knee anchors re-measure; AC-2 band + T-G1 limb 3 catch it; D50 path defined |
| RK-G2 | Tail drain non-linearity (below 3500 mV the 5-min wake cadence raises drain ~20–30 %, so tail anchors skew high-DOD by ~2 pt) | likely, small | bounded + documented; tail width < 8 pt of scale; AC-8 accepts the honest dwell |
| RK-G3 | R-table scale wrong (single-region anchor, ±30 %) | medium | second-order at ≤ 400 mA loads (≤ ~5 pt mid-band distortion); CAL-1 A's dense curve refines in D50 if AC-6 fails |
| RK-G4 | Thermal variants extrapolated (measured only at 25 °C) | low at device temps (24–26 °C observed; ±3 mV interpolation effect) | validity bands restrict verdicts to 15–30 °C; cold-weather behavior approximates a106 deltas — acceptable, documented |
| RK-G5 | Learned Q_MAX garbage if a charge-full happens on a shallow cycle (DOD0 ≤ 85 → no learn, by design) | n/a | F6 gate is unchanged; CAL-1 A preconditions satisfy the learn window; witness line captured |
| RK-G6 | RTC-spare re-anchor jump confuses users after flash | expected once | AC-9 + release note line ("level may jump once at first boot") |
| RK-G7 | True capacity far below label (aged cell ⇒ shorter real runtime becomes *visible* — the fix exposes, not causes, the truth) | plausible (run-1/run-2 hints) | T-G1 capacity limb frames the owner advisory honestly; Q_MAX set to measured (truthful gauge on an old cell > flattering gauge) |
| RK-G8 | Patch misapplication / table typo | low | test_gauge_tables re-derivation gate (§10.3-6) makes a typo a build failure, never a flash |
| RK-G9 | `prepare_kernel.py` stamp pinning: a d49 work dir reuses stale content | low | the prepared.json identity check already aborts on series/patch hash change; use a fresh `work/d49` per pipeline convention |

No single points of failure are introduced: the change is data inside a compiled blob, the
fallback behavior on any gauge doubt is the hardware cutoff (`SYSTEM_OFF_VOLTAGE` then PMIC
UVLO), which the tail measurements confirm is intact.

---

# 14. Future evolution

- **D50 (data-driven refinement):** triggered by T-G1 limb 3 (anchor error > 8 pt) or the
  §6.3 Q_MAX rule. Same series/pipeline mechanism; reuses the generator + new anchors; the
  rerun cost is one build + one flash + a shortened CAL-B sanity (the bands, not the full
  gate).
- **R-table densification:** if AC-6 (charge tracking) fails while discharge passes, the R
  scale is the suspect; CAL-1 A's row set supports a per-region R fit in D50.
- **Capacity persistence:** the learned-QMAX-RAM-only property (F6) means every boot trusts
  the header value; if CAL-1 shows meaningful cell decline over months, a future delta could
  persist the learned value (RTC spare or /persist file). Not in D49: new write paths are new
  risk, and the honest constant is enough at this device's age.
- **G5 revisit** (kernel ISense coulomb integration): justified only if two successive table
  iterations cannot hold the §7 band; the discharge-blind channel (F8) is the blocker to
  solve first, so it stays parked.

---

# 15. Architecture decision records

## ADR-OQ3-1 — Measured table transplant (G1) over parameter tuning, UI remap, or new gauge code

- Problem: 44-h plateau + 44-min cliff + 3-h park-at-1 %; percentage unusable.
- Decision: replace the FGADC ZCV/R tables with the cell's measured curve (Appendix B);
  zero C-code changes; boot-only delta.
- Alternatives considered: G2 (fixed-25 °C single table), G3 (scalar tuning), G4 (userspace
  remap), G5 (kernel coulomb integration) — §4 for the reasoning per option.
- Advantages: addresses the proven root cause (table shape) directly; smallest possible
  regression surface; fully revertible by reflash; evidence-locked to run 2's 31 anchors;
  gives the calibration cycle something true to validate against.
- Disadvantages: table quality bounded by the time-linearization model (±3 pt worst band);
  thermal variants extrapolated, not measured; capacity still pending measurement (Q_MAX
  stays 2000 until CAL-1).
- Tradeoffs accepted: ship-from-existing-data now vs wait 3–5 days for a pre-calibration
  cycle that could not beat run-2's anchor density at this load.
- Rationale: F1–F10 mechanics show the tracker is table-driven end-to-end; Appendix C shows
  the a106 curve carries ±35-pt structured error against measured anchors; no scalar or UI
  change can fix a shape error inside an impedance-compensated lookup loop.
- Consequences: D5's verbatim-clone invariant is retired (documented); CAL-1 becomes
  acceptance, not preparation; §7.3 gate constants re-baselined; v1.0.8 vehicle.
- Revisit criteria: CAL-1 anchor error > 8 pt (D50), or two failed table iterations (G5).

## ADR-OQ3-2 — Q_MAX kept at 2000 pending measurement; 2400-classed as folklore

- Problem: records disagree on cell capacity (2000 listing/label line vs 2400 batterystats
  estimate line); D4 hardcodes 2000; gate text encodes 2400-derived constants.
- Decision: Q_MAX uniform 2000 in D49; CAL-1 phase A measures Q_meas (CC integral +
  taper treatment, witnessed by the aging-learn print); `|Q_meas − 2000| > 100 mAh` ⇒ a
  single-define follow-up; T-G1's capacity limb re-based to 70 % of the burned-in value.
- Alternatives: burn 2400 now (rejected — the only source is a framework constant, and
  scaling the integrator up 20 % before any measurement repeats D4's guess at bigger scale);
  wait for CAL-1 before any D49 (rejected — the gauge defect blocks owner use now; the
  integrator scale is second-order at idle, and CAL-1's anchor method is gauge-independent).
- Rationale: provenance beats repetition; the records' audit trail shows 2400 derives from
  power_profile.xml's marketing lineage, while 2000 is the physical listing/label value; the
  discrepancy is resolved by making the decision rule explicit and measured rather than by
  picking a side blind.
- Consequences: gate text carrying `2400`-derived constants is superseded by §7.3 for
  post-D49 verdicts; the owner gets a truthful capacity statement from CAL-1 either way.
- Revisit criteria: automatic — the §6.3 decision rule on Q_meas.

## ADR-OQ3-3 — Four aligned 75-row temperature tables, not one verbatim t2

- Problem: the runtime interpolates **row-wise** between t0/t1/t2/t3, but the a106 originals
  are not key-aligned (F4) — today's runtime table is already a muddled interpolate.
- Decision: all four D49 tables share the a106 t2 key multiset (75 rows); thermal variants
  computed from a106 deltas evaluated as DOD-polylines at those keys; strict 1-mV decrease
  everywhere (also removes upstream's duplicate-row division-by-zero hazard).
- Alternatives: verbatim row-aligned copies of the new t2 (rejected — kills the thermal
  model's direction for no gain); a106-style misaligned keys preserved (rejected — encodes a
  known defect); 51-row uniform DOD grid matching the init normalizer's 0,2,…,100 (rejected —
  changes the saddles contract against the 75-row `*_temperature` buffers for zero benefit).
- Rationale: the row-wise constructor (`fgauge_construct_battery_profile`) is only correct
  under key alignment; at device temps (24–26 °C) the interpolate deviates from t2 by < 3 mV,
  so the thermal model stays essentially free.
- Consequences: test asserts alignment + strict decrease (§10.3); the improvement is
  silent (no log-signature change beyond correct values).
- Revisit criteria: multi-temperature measurement campaign (none planned — bedside device).

## ADR-OQ3-4 — CAL-1 runs ON the D49 image (build from run 2, validate after)

- Problem: sequencing — calibrate-then-patch (2 extra cycles of delay on a broken gauge) or
  patch-then-validate.
- Decision: build D49 from the existing run-2 anchors; run CAL-1 on D49 as acceptance +
  capacity measurement + refinement input.
- Advantages: owner relief now (the plateau is gone from the first D49 boot); CAL-1 doubles
  as the soak run-3 data point (same protocol shape); anchors are gauge-independent, so
  validating on-D49 is methodologically clean.
- Disadvantages: if D49 is wrong beyond band, one extra flash cycle (D50) — bounded by the
  rollback being one boot.img reflash.
- Rationale: run 2 already *is* the ideal calibration discharge for the ZCV question; a
  pre-patch cycle would re-measure what is already on disk with less anchor density.
- Revisit criteria: none — sequencing decision; D50 covers the residual.

---

# Appendix A — Run-2 ZCV anchor set (the calibration input)

Source: run-2 revived batterystats history `volt=` trace (2026-12-18 15:09:49 unplug-time
basis). `T_total = 2 d 04 h 20 m 00.9 s` on-battery realtime (clean-shutdown event at the
end). DOD assigned by the §5.5 rule. The terminal row (DOD 100) is the `SYSTEM_OFF_VOLTAGE
3400` shutdown crossing, read as 3390 mV functional-empty under micro-load.

| # | t after unplug | t (h) | volt (mV) | DOD (pt) | remaining (pt) |
|---|---|---|---|---|---|
| 1 | +0 h 00 m | 0.00 | 4230 | 0.00 | 100.00 |
| 2 | +5 h 05 m | 5.08 | 4207 | 9.71 | 90.29 |
| 3 | +9 h 55 m | 9.92 | 4184 | 18.95 | 81.05 |
| 4 | +13 h 10 m | 13.17 | 4163 | 25.16 | 74.84 |
| 5 | +16 h 30 m | 16.50 | 4138 | 31.53 | 68.47 |
| 6 | +19 h 40 m | 19.67 | 4108 | 37.58 | 62.42 |
| 7 | +22 h 55 m | 22.92 | 4076 | 43.79 | 56.21 |
| 8 | +26 h 00 m | 26.00 | 4040 | 49.68 | 50.32 |
| 9 | +29 h 20 m | 29.33 | 4000 | 56.05 | 43.95 |
| 10 | +32 h 30 m | 32.50 | 3959 | 62.10 | 37.90 |
| 11 | +34 h 10 m | 34.17 | 3937 | 65.29 | 34.71 |
| 12 | +34 h 20 m | 34.33 | 3897 | 65.60 | 34.40 |
| 13 | +34 h 35 m | 34.58 | 3858 | 66.08 | 33.92 |
| 14 | +34 h 45 m | 34.75 | 3820 | 66.40 | 33.60 |
| 15 | +35 h 00 m | 35.00 | 3781 | 66.88 | 33.12 |
| 16 | +35 h 15 m | 35.25 | 3744 | 67.36 | 32.64 |
| 17 | +35 h 35 m | 35.58 | 3711 | 67.99 | 32.01 |
| 18 | +35 h 45 m | 35.75 | 3683 | 68.31 | 31.69 |
| 19 | +36 h 05 m | 36.08 | 3658 | 68.95 | 31.05 |
| 20 | +36 h 25 m | 36.42 | 3629 | 69.59 | 30.41 |
| 21 | +36 h 45 m | 36.75 | 3608 | 70.22 | 29.78 |
| 22 | +37 h 55 m | 37.92 | 3587 | 72.45 | 27.55 |
| 23 | +40 h 55 m | 40.92 | 3566 | 78.18 | 21.82 |
| 24 | +43 h 15 m | 43.25 | 3545 | 82.64 | 17.36 |
| 25 | +45 h 30 m | 45.50 | 3523 | 86.94 | 13.06 |
| 26 | +45 h 50 m | 45.83 | 3502 | 87.57 | 12.43 |
| 27 | +47 h 14 m | 47.23 | 3481 | 90.25 | 9.75 |
| 28 | +48 h 21 m | 48.34 | 3460 | 92.37 | 7.63 |
| 29 | +49 h 07 m | 49.11 | 3439 | 93.84 | 6.16 |
| 30 | +51 h 07 m | 51.12 | 3418 | 97.68 | 2.32 |
| 31 | +52 h 20 m | 52.33 | 3390 | 100.00 | 0.00 |

Model-uncertainty annotation: anchors 11–21 (the knee, extra-wake zone) and 26–31 (the tail,
5-min wake cadence) carry up to ±3 pt of assignment uncertainty (§13 RK-G1/RK-G2); the rest
carry ≤ ±1–2 pt under the phase-B awake bound.

# Appendix B — The D49 table payload (generated per §5.6; build-pinned by §10.3-6)

Generated from Appendix A; all structural self-checks (75 rows, aligned keys, strict
decrease, endpoints, R range) passed at generation time.

```c
// arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h — array initializers
// (NTC table and the *_temperature runtime zero-buffers are untouched)

// -10C: t2_new + interpolated a106(t0-t2) delta
BATTERY_PROFILE_STRUC battery_profile_t0[] =
{
{	0	,	4226	},
{	2	,	4222	},
{	3	,	4221	},
{	5	,	4220	},
{	6	,	4219	},
{	8	,	4211	},
{	10	,	4199	},
{	11	,	4198	},
{	13	,	4191	},
{	15	,	4175	},
{	16	,	4171	},
{	18	,	4140	},
{	20	,	4131	},
{	21	,	4130	},
{	23	,	4125	},
{	24	,	4124	},
{	26	,	4119	},
{	28	,	4109	},
{	29	,	4105	},
{	31	,	4096	},
{	33	,	4087	},
{	34	,	4086	},
{	36	,	4079	},
{	37	,	4078	},
{	39	,	4074	},
{	41	,	4065	},
{	42	,	4063	},
{	44	,	4054	},
{	46	,	4042	},
{	47	,	4040	},
{	49	,	4030	},
{	51	,	4020	},
{	52	,	4016	},
{	54	,	4003	},
{	55	,	4001	},
{	57	,	3988	},
{	59	,	3976	},
{	60	,	3972	},
{	62	,	3961	},
{	64	,	3948	},
{	65	,	3942	},
{	67	,	3775	},
{	68	,	3713	},
{	70	,	3619	},
{	72	,	3593	},
{	73	,	3589	},
{	75	,	3581	},
{	77	,	3571	},
{	78	,	3570	},
{	80	,	3556	},
{	81	,	3553	},
{	83	,	3543	},
{	85	,	3534	},
{	86	,	3533	},
{	88	,	3504	},
{	90	,	3482	},
{	91	,	3472	},
{	93	,	3440	},
{	95	,	3405	},
{	96	,	3404	},
{	98	,	3380	},
{	99	,	3379	},
{	100	,	3378	},
{	100	,	3377	},
{	100	,	3376	},
{	100	,	3375	},
{	100	,	3374	},
{	100	,	3373	},
{	100	,	3372	},
{	100	,	3371	},
{	100	,	3370	},
{	100	,	3369	},
{	100	,	3368	},
{	100	,	3367	},
{	100	,	3366	},
};

// 0C:  t2_new + interpolated a106(t1-t2) delta
BATTERY_PROFILE_STRUC battery_profile_t1[] =
{
{	0	,	4228	},
{	2	,	4219	},
{	3	,	4202	},
{	5	,	4174	},
{	6	,	4173	},
{	8	,	4157	},
{	10	,	4145	},
{	11	,	4139	},
{	13	,	4134	},
{	15	,	4131	},
{	16	,	4130	},
{	18	,	4129	},
{	20	,	4128	},
{	21	,	4127	},
{	23	,	4124	},
{	24	,	4123	},
{	26	,	4116	},
{	28	,	4109	},
{	29	,	4106	},
{	31	,	4099	},
{	33	,	4092	},
{	34	,	4089	},
{	36	,	4080	},
{	37	,	4079	},
{	39	,	4070	},
{	41	,	4061	},
{	42	,	4060	},
{	44	,	4050	},
{	46	,	4038	},
{	47	,	4033	},
{	49	,	4023	},
{	51	,	4014	},
{	52	,	4008	},
{	54	,	3998	},
{	55	,	3996	},
{	57	,	3984	},
{	59	,	3973	},
{	60	,	3969	},
{	62	,	3960	},
{	64	,	3948	},
{	65	,	3942	},
{	67	,	3777	},
{	68	,	3716	},
{	70	,	3622	},
{	72	,	3598	},
{	73	,	3595	},
{	75	,	3590	},
{	77	,	3584	},
{	78	,	3583	},
{	80	,	3568	},
{	81	,	3565	},
{	83	,	3549	},
{	85	,	3536	},
{	86	,	3535	},
{	88	,	3495	},
{	90	,	3465	},
{	91	,	3451	},
{	93	,	3402	},
{	95	,	3370	},
{	96	,	3367	},
{	98	,	3366	},
{	99	,	3365	},
{	100	,	3364	},
{	100	,	3363	},
{	100	,	3362	},
{	100	,	3361	},
{	100	,	3360	},
{	100	,	3359	},
{	100	,	3358	},
{	100	,	3357	},
{	100	,	3356	},
{	100	,	3355	},
{	100	,	3354	},
{	100	,	3353	},
{	100	,	3352	},
};

// 25C:  measured run-2 OCV curve (32 anchors)
BATTERY_PROFILE_STRUC battery_profile_t2[] =
{
{	0	,	4230	},
{	2	,	4225	},
{	3	,	4223	},
{	5	,	4218	},
{	6	,	4216	},
{	8	,	4211	},
{	10	,	4206	},
{	11	,	4204	},
{	13	,	4199	},
{	15	,	4194	},
{	16	,	4191	},
{	18	,	4186	},
{	20	,	4180	},
{	21	,	4177	},
{	23	,	4170	},
{	24	,	4167	},
{	26	,	4160	},
{	28	,	4152	},
{	29	,	4148	},
{	31	,	4140	},
{	33	,	4131	},
{	34	,	4126	},
{	36	,	4116	},
{	37	,	4111	},
{	39	,	4101	},
{	41	,	4090	},
{	42	,	4085	},
{	44	,	4075	},
{	46	,	4062	},
{	47	,	4056	},
{	49	,	4044	},
{	51	,	4032	},
{	52	,	4025	},
{	54	,	4013	},
{	55	,	4007	},
{	57	,	3994	},
{	59	,	3980	},
{	60	,	3973	},
{	62	,	3960	},
{	64	,	3946	},
{	65	,	3939	},
{	67	,	3772	},
{	68	,	3710	},
{	70	,	3615	},
{	72	,	3591	},
{	73	,	3585	},
{	75	,	3578	},
{	77	,	3570	},
{	78	,	3567	},
{	80	,	3557	},
{	81	,	3553	},
{	83	,	3543	},
{	85	,	3533	},
{	86	,	3528	},
{	88	,	3499	},
{	90	,	3483	},
{	91	,	3474	},
{	93	,	3451	},
{	95	,	3433	},
{	96	,	3427	},
{	98	,	3414	},
{	99	,	3402	},
{	100	,	3390	},
{	100	,	3389	},
{	100	,	3388	},
{	100	,	3387	},
{	100	,	3386	},
{	100	,	3385	},
{	100	,	3384	},
{	100	,	3383	},
{	100	,	3382	},
{	100	,	3381	},
{	100	,	3380	},
{	100	,	3379	},
{	100	,	3378	},
};

// 50C:  t2_new + interpolated a106(t3-t2) delta
BATTERY_PROFILE_STRUC battery_profile_t3[] =
{
{	0	,	4236	},
{	2	,	4232	},
{	3	,	4231	},
{	5	,	4225	},
{	6	,	4224	},
{	8	,	4219	},
{	10	,	4212	},
{	11	,	4210	},
{	13	,	4204	},
{	15	,	4193	},
{	16	,	4192	},
{	18	,	4191	},
{	20	,	4182	},
{	21	,	4181	},
{	23	,	4171	},
{	24	,	4170	},
{	26	,	4165	},
{	28	,	4152	},
{	29	,	4151	},
{	31	,	4140	},
{	33	,	4133	},
{	34	,	4132	},
{	36	,	4120	},
{	37	,	4119	},
{	39	,	4107	},
{	41	,	4095	},
{	42	,	4094	},
{	44	,	4077	},
{	46	,	4059	},
{	47	,	4057	},
{	49	,	4045	},
{	51	,	4030	},
{	52	,	4025	},
{	54	,	4010	},
{	55	,	4006	},
{	57	,	3992	},
{	59	,	3976	},
{	60	,	3971	},
{	62	,	3956	},
{	64	,	3941	},
{	65	,	3934	},
{	67	,	3766	},
{	68	,	3703	},
{	70	,	3602	},
{	72	,	3572	},
{	73	,	3569	},
{	75	,	3559	},
{	77	,	3552	},
{	78	,	3549	},
{	80	,	3539	},
{	81	,	3538	},
{	83	,	3525	},
{	85	,	3517	},
{	86	,	3513	},
{	88	,	3483	},
{	90	,	3467	},
{	91	,	3460	},
{	93	,	3438	},
{	95	,	3411	},
{	96	,	3410	},
{	98	,	3409	},
{	99	,	3408	},
{	100	,	3379	},
{	100	,	3378	},
{	100	,	3377	},
{	100	,	3376	},
{	100	,	3375	},
{	100	,	3374	},
{	100	,	3373	},
{	100	,	3372	},
{	100	,	3371	},
{	100	,	3370	},
{	100	,	3369	},
{	100	,	3368	},
{	100	,	3367	},
};

R_PROFILE_STRUC r_profile_t0[] =
{
{	228	,	4226	},
{	224	,	4222	},
{	230	,	4221	},
{	234	,	4220	},
{	241	,	4219	},
{	242	,	4211	},
{	251	,	4199	},
{	264	,	4198	},
{	304	,	4191	},
{	378	,	4175	},
{	446	,	4171	},
{	513	,	4140	},
{	530	,	4131	},
{	540	,	4130	},
{	544	,	4125	},
{	547	,	4124	},
{	551	,	4119	},
{	551	,	4109	},
{	548	,	4105	},
{	551	,	4096	},
{	547	,	4087	},
{	547	,	4086	},
{	544	,	4079	},
{	547	,	4078	},
{	544	,	4074	},
{	547	,	4065	},
{	548	,	4063	},
{	552	,	4054	},
{	559	,	4042	},
{	561	,	4040	},
{	565	,	4030	},
{	565	,	4020	},
{	570	,	4016	},
{	574	,	4003	},
{	576	,	4001	},
{	581	,	3988	},
{	585	,	3976	},
{	586	,	3972	},
{	591	,	3961	},
{	589	,	3948	},
{	589	,	3942	},
{	591	,	3775	},
{	593	,	3713	},
{	593	,	3619	},
{	593	,	3593	},
{	595	,	3589	},
{	604	,	3581	},
{	620	,	3571	},
{	642	,	3570	},
{	672	,	3556	},
{	701	,	3553	},
{	731	,	3543	},
{	759	,	3534	},
{	772	,	3533	},
{	725	,	3504	},
{	697	,	3482	},
{	678	,	3472	},
{	663	,	3440	},
{	649	,	3405	},
{	640	,	3404	},
{	636	,	3380	},
{	632	,	3379	},
{	623	,	3378	},
{	616	,	3377	},
{	619	,	3376	},
{	619	,	3375	},
{	608	,	3374	},
{	608	,	3373	},
{	608	,	3372	},
{	610	,	3371	},
{	610	,	3370	},
{	610	,	3369	},
{	610	,	3368	},
{	608	,	3367	},
{	434	,	3366	},
};

R_PROFILE_STRUC r_profile_t1[] =
{
{	191	,	4228	},
{	181	,	4219	},
{	183	,	4202	},
{	225	,	4174	},
{	270	,	4173	},
{	289	,	4157	},
{	296	,	4145	},
{	302	,	4139	},
{	310	,	4134	},
{	313	,	4131	},
{	319	,	4130	},
{	323	,	4129	},
{	326	,	4128	},
{	332	,	4127	},
{	334	,	4124	},
{	336	,	4123	},
{	340	,	4116	},
{	340	,	4109	},
{	343	,	4106	},
{	340	,	4099	},
{	340	,	4092	},
{	340	,	4089	},
{	334	,	4080	},
{	327	,	4079	},
{	321	,	4070	},
{	317	,	4061	},
{	314	,	4060	},
{	314	,	4050	},
{	313	,	4038	},
{	313	,	4033	},
{	314	,	4023	},
{	313	,	4014	},
{	314	,	4008	},
{	317	,	3998	},
{	321	,	3996	},
{	323	,	3984	},
{	326	,	3973	},
{	330	,	3969	},
{	332	,	3960	},
{	332	,	3948	},
{	334	,	3942	},
{	334	,	3777	},
{	338	,	3716	},
{	340	,	3622	},
{	343	,	3598	},
{	343	,	3595	},
{	347	,	3590	},
{	347	,	3584	},
{	348	,	3583	},
{	353	,	3568	},
{	360	,	3565	},
{	364	,	3549	},
{	370	,	3536	},
{	378	,	3535	},
{	387	,	3495	},
{	394	,	3465	},
{	395	,	3451	},
{	398	,	3402	},
{	400	,	3370	},
{	415	,	3367	},
{	438	,	3366	},
{	474	,	3365	},
{	415	,	3364	},
{	415	,	3363	},
{	404	,	3362	},
{	402	,	3361	},
{	398	,	3360	},
{	391	,	3359	},
{	395	,	3358	},
{	387	,	3357	},
{	389	,	3356	},
{	395	,	3355	},
{	398	,	3354	},
{	400	,	3353	},
{	398	,	3352	},
};

R_PROFILE_STRUC r_profile_t2[] =
{
{	117	,	4230	},
{	134	,	4225	},
{	134	,	4223	},
{	134	,	4218	},
{	134	,	4216	},
{	134	,	4211	},
{	139	,	4206	},
{	139	,	4204	},
{	140	,	4199	},
{	140	,	4194	},
{	143	,	4191	},
{	144	,	4186	},
{	143	,	4180	},
{	149	,	4177	},
{	153	,	4170	},
{	153	,	4167	},
{	156	,	4160	},
{	160	,	4152	},
{	162	,	4148	},
{	164	,	4140	},
{	164	,	4131	},
{	164	,	4126	},
{	160	,	4116	},
{	156	,	4111	},
{	149	,	4101	},
{	143	,	4090	},
{	139	,	4085	},
{	139	,	4075	},
{	136	,	4062	},
{	134	,	4056	},
{	134	,	4044	},
{	132	,	4032	},
{	136	,	4025	},
{	136	,	4013	},
{	136	,	4007	},
{	136	,	3994	},
{	140	,	3980	},
{	139	,	3973	},
{	139	,	3960	},
{	139	,	3946	},
{	143	,	3939	},
{	139	,	3772	},
{	143	,	3710	},
{	140	,	3615	},
{	140	,	3591	},
{	139	,	3585	},
{	136	,	3578	},
{	134	,	3570	},
{	134	,	3567	},
{	136	,	3557	},
{	143	,	3553	},
{	140	,	3543	},
{	139	,	3533	},
{	139	,	3528	},
{	139	,	3499	},
{	143	,	3483	},
{	144	,	3474	},
{	151	,	3451	},
{	170	,	3433	},
{	183	,	3427	},
{	174	,	3414	},
{	174	,	3402	},
{	187	,	3390	},
{	149	,	3389	},
{	134	,	3388	},
{	123	,	3387	},
{	122	,	3386	},
{	122	,	3385	},
{	122	,	3384	},
{	117	,	3383	},
{	119	,	3382	},
{	110	,	3381	},
{	117	,	3380	},
{	115	,	3379	},
{	126	,	3378	},
};

R_PROFILE_STRUC r_profile_t3[] =
{
{	110	,	4236	},
{	110	,	4232	},
{	110	,	4231	},
{	110	,	4225	},
{	110	,	4224	},
{	110	,	4219	},
{	110	,	4212	},
{	110	,	4210	},
{	110	,	4204	},
{	110	,	4193	},
{	110	,	4192	},
{	110	,	4191	},
{	110	,	4182	},
{	110	,	4181	},
{	110	,	4171	},
{	110	,	4170	},
{	113	,	4165	},
{	115	,	4152	},
{	115	,	4151	},
{	117	,	4140	},
{	119	,	4133	},
{	123	,	4132	},
{	123	,	4120	},
{	123	,	4119	},
{	123	,	4107	},
{	117	,	4095	},
{	110	,	4094	},
{	110	,	4077	},
{	110	,	4059	},
{	110	,	4057	},
{	110	,	4045	},
{	110	,	4030	},
{	110	,	4025	},
{	110	,	4010	},
{	110	,	4006	},
{	110	,	3992	},
{	110	,	3976	},
{	110	,	3971	},
{	110	,	3956	},
{	110	,	3941	},
{	110	,	3934	},
{	110	,	3766	},
{	113	,	3703	},
{	113	,	3602	},
{	110	,	3572	},
{	110	,	3569	},
{	110	,	3559	},
{	110	,	3552	},
{	110	,	3549	},
{	110	,	3539	},
{	110	,	3538	},
{	110	,	3525	},
{	110	,	3517	},
{	110	,	3513	},
{	110	,	3483	},
{	110	,	3467	},
{	110	,	3460	},
{	113	,	3438	},
{	110	,	3411	},
{	119	,	3410	},
{	123	,	3409	},
{	122	,	3408	},
{	123	,	3379	},
{	128	,	3378	},
{	123	,	3377	},
{	110	,	3376	},
{	110	,	3375	},
{	110	,	3374	},
{	110	,	3373	},
{	110	,	3372	},
{	110	,	3371	},
{	110	,	3370	},
{	110	,	3369	},
{	110	,	3368	},
{	110	,	3367	},
};
```

# Appendix C — The defect, quantified per anchor (old table vs truth)

For each run-2 anchor: time-DOD truth vs what the D47 (D5-cloned a106 t2) table infers from
the same voltage. Positive error = over-report (the plateau); negative = under-report (the
cliff's setup).

| volt (mV) | truth remaining (pt) | a106-table remaining (pt) | error (pt) |
|---|---|---|---|
| 4076 | 56.2 | 88.4 | +32.2 |
| 4040 | 50.3 | 84.1 | +33.8 |
| 4000 | 43.9 | 79.0 | +35.1 |
| 3959 | 37.9 | 72.5 | +34.6 |
| 3937 | 34.7 | 69.5 | +34.8 |
| 3897 | 34.4 | 63.9 | +29.5 |
| 3858 | 33.9 | 58.8 | +24.9 |
| 3820 | 33.6 | 51.6 | +18.0 |
| 3781 | 33.1 | 38.5 | +5.4 |
| 3744 | 32.6 | 22.2 | −10.5 |
| 3711 | 32.0 | 15.0 | −17.0 |
| 3683 | 31.7 | 9.9 | −21.8 |
| 3658 | 31.1 | 5.9 | −25.1 |
| 3629 | 30.4 | 4.2 | −26.2 |
| 3608 | 29.8 | 3.5 | −26.3 |

Read against the observed plateau (reported 99–97 % across 4076→3658 mV): the impedance-
compensated tracker's lookups against this table produced exactly these inflated readings,
and the D5 rate limiter then walked the displayed number down through the 92→1 cliff once
voltage left the table's mid-band. The new curve's midpoints reproduce the truth column to
≤ 0.3 pt at anchors (bounded by anchor spacing, per the §5.6 interpolation).

# Appendix D — FGADC log line formats referenced in this spec

- `<DOD,Voltage> at <temp> = <DOD>,<mV>` — the constructed runtime table dump (boot and on
  temperature change); 75 rows on this build.
- `[FGADC] isCharging,current,columb,voltage,cap_by_v,cap_by_c,cap_by_c_init,Q_MAX,qmax_aging,compensate,ori_volt,OCV_BOARD_COMPESATE,R_FG_BOARD_SLOPE,volt_init,MinErrorOffset,DOD0,DOD1,CAR_TUNE,AGING_TUNE`
- `[FGADC] SWOCV : volt_init, volt_compensated, current, is_charging, r_bat, compensate`
- `[oam_init_inf] hw_OCV, hw_D0, rtc_spare, D0, oam_OCV_init, tbat`
- `[oam_run_inf] ocv1, ocv2, vbat, i1, i2, r1, r2, car1, car2, qmax_aging, tbat, d0`
- `[oam_result_inf] d1, d2, d3, d4, d5, UI_SOC`
- `[fg_qmax_update_for_aging] need update : gFG_columb=<…>, gFG_DOD0=<…>, new_qmax=<…>` —
  the capacity witness; `no update :` form when DOD0 ≤ 85; `hw_charging_done=0` while
  charging.
- `AvgVbat=(…),bat_vol=(…),AvgI=(…),I=(…),VChr=(…),AvgT=(…),T=(…),pre_SOC=(…),SOC=(…),ZCV=(…)`
  per `mt_battery_GetBatteryData` tick.

---
*Bob — Principal Software Architect. End of OQ-3 gauge calibration spec.*
