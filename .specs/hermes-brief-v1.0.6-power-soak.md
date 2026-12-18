# Q5 v1.0.6 — power / soak changes after soak run 1 (v1.0.5, kernel D47)

Owner request (2026-12-18): the first 48-hour soak test failed; Bob specs the changes, Forge implements.

## What happened (measured facts, soak run 1)

- Installed build: v1.0.5, kernel D47 (kernel-d47.series includes D43, D45 kpd phantom-storm, D46 WLAN AHB ISR 20 ms window, D47 stable MAC). Install log written 2026-12-15 15:07:45; the device booted into D47 at 15:07.
- Soak run 1 (wireless adb sampler every 30 min): first sample 2026-12-16 21:14:58 at 72%, status 4 (discharging), 3589 mV, 24.0 C; last online sample 2026-12-17 03:58:49 at 15%, 3412 mV; first OFFLINE sample 04:29:48. Device died between 03:58 and 04:29 (estimated 04:10-04:25).
- Uptime at last sample 132,672 s (36.85 h); the device had booted at 2026-12-15 15:07.
- Soak started at 72%, NOT at 100%. Time from 72% to death ~7.0 h.
- Wi-Fi stayed associated the whole time (SSID present; RSSI -48 to -51 dBm; 65 Mbps; 2.4 GHz ch 6). Temperature flat 24.0 C.
- Fuel gauge: level and voltage were byte-identical for the first seven samples (21:14 -> 00:21, 3h07m at 72% / 3589 mV), then 71 (00:52), 71 (01:23), 69 (01:54), 66 (02:25), 63 (02:56), 40 (03:27), 15 (03:58).
- Raw trace: docs/validation/q5-soak-samples-run1-2026-12-16.csv
- Failure record: docs/validation/v1.0.5-soak-run1-2026-12-16.json

## batterystats evidence (session start 2026-12-15 17:15:40, on the D47 kernel; ends at device death)

- Time on battery: 1d 11h 01m 24s realtime, 6h 04m 13s uptime (17.3%) -> deep sleep ~82.7% across the whole session (this session includes ~28 h of pre-soak idle).
- Screen on 36m 10s (1.7%), 34 wakes. Wi-Fi on 100.0%.
- Estimated capacity 2400 mAh; computed drain 917 mAh; actual drain 2376-2400 mAh.
- Discharge step table (time per 1% band, total 34.58 h): long plateaus at 85% 13h44m, 84% 9h13m, 71% 3h35m. After 71% the level falls to 0 in ~3h35m (about 1m10s per 1%, ~20 pct/h).
- Kernel wake locks (whole session):
  - event0 3h 13m 21s (86,622 wakeups)
  - PowerManagerService.WakeLocks 54m 58s (217)
  - bluetooth_timer 50m 17s (5)
  - WLAN AHB ISR 25m 32s (97,118)
  - MT662x 19m 58s (288,659)
  - event1 6m 58s (87,618)
  - WLAN TX THREAD 5m 57s (152,886)
  - event3 5m 57s (87,780)
  - event4 5m 55s (87,702)
  - EINT wakelock 4m 18s (523)
- Live input device map: event0 = mtk-kpd, event1 = ACCDET, event2 = hwmdata, event3 = mtk-tpd, event4 = mtk-tpd-kpd.
- Fresh-boot 5 s /proc/interrupts sample (2026-12-18): EINT 214 -> 214 flat; mtk-kpd 0 -> 0.

## Contradictions / caveats that MUST be handled, not skipped

1. /proc/uptime on this kernel uses the boottime clock and INCLUDES suspend (verified live: /proc/uptime 3277.76 s vs date-btime 3278 s). An earlier claim that the device "slept 0.1%" was derived from /proc/uptime and is WRONG / withdrawn. Deep sleep can only be read from batterystats realtime-vs-uptime. The sampler now captures the batterystats "Time on battery" line as a 9th CSV column and the analyzer derives sleep from it.
2. Live `settings get global wifi_sleep_policy` returns 2, while CURRENT-STATUS.md says the m5 SettingsProvider default is def_wifi_sleep_policy=0 and that the "always-on-during-sleep" default is applied at runtime. Determine what the installed SettingsProvider APK actually carries and whether the Settings.Global value (2) overrides the resource default.
3. The soak began at 72%, not 100%. A valid 48-hour gate needs a defined start state.
4. The sampler itself polls wireless adb every 30 min (connect + dumpsys battery/wifi/batterystats). Its own effect on the drain is unmeasured.
5. zram is active at boot (393212 kB SwapTotal) and modem daemons are disabled (v1.0.5). Their battery effect is still "unmeasured".
6. D45 was supposed to kill the keypad phantom storm and D46 shortened the WLAN AHB ISR window to 20 ms, yet on D47 the wake locks above show event0 86,622 wakeups and WLAN AHB ISR 97,118 wakeups in 6h04m of uptime. Decide whether these counters are the same defect, a residual, or measurement artefact of how the input core's eventN wake lock is accounted.

## Questions Bob must answer

1. Is a firmware change justified by this evidence? If yes, which change(s), with exact files, functions, change tables and test gates (follow the existing kernel delta conventions: patches/kernel/Dnn-*.patch, build/kernel-d48.series, build/NN_kernel_delta_*.sh if a kernel change is proposed).
2. Is the ~20%/h awake-drain tail a real drain, a fuel-gauge artefact, or a battery-capacity/calibration issue? What on-device diagnostic would distinguish them?
3. Define the 48-hour soak gate as an objective, measurable test: start state, duration basis (uptime vs unplugged time), what is logged, and the numeric pass/fail criteria.
4. What should NOT be changed, and why.

## Constraints

- Minimal change on top of the actual installed v1.0.5 / D47 image. Do not redo D43-D47 work.
- No device commands and no flashing by specialists. Offline spec only, in-repo.
- No private SSID, MAC, IP, credentials or personal names in tracked files.
- The release remains a TEST build until the hardware soak passes.
- Write the spec to .specs/bob-v1.0.6-power-soak-spec.md and stop; Forge implements afterwards.
