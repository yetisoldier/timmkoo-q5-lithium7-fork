# Addendum to the v1.0.6 brief (Hera, 2026-12-18, after Bob's spec landed)

New evidence arrived AFTER the original brief was dispatched. It contradicts one premise in
the spec (§2.5 caveat 4: "≤ 20 s poll tails", "60-min cadence costs ≤ ~0.6 %"), so Bob must
amend the spec before Forge implements.

## New evidence — the sampler appears to have kept the device awake

Source: `dumpsys batterystats --history` from the Q5 (read 2026-12-18 ~08:00), awake windows
reconstructed from the `+running` / `-running` transitions. Session reset 2026-12-15 17:15:40.

| Period | Awake fraction | Wake-window shape |
|---|---|---|
| Idle Dec 15 17:15 -> Dec 16 19:42 (no sampler) | 5.8% (93 min of 1586 min) | 292 short blips (~19 s mean) |
| Active Dec 16 19:42 -> 21:15 (owner using it, before sampler) | 22.6% (21 of 93 min) | 15 windows |
| Sampler running, 21:15 -> 00:42 (level flat 72->71) | 57.7% (119 of 207 min) | 11 long windows, 10-30 min each |
| Cliff, 00:42 -> 04:17 | 57.8% (124 of 215 min) | 85 short windows ~0.7 min each, 1% drop per cycle |

Supporting details:
- At 9 of 14 sample instants the device was inside an awake window.
- Only 5 of 97 wake windows after sampler start began within 60 s of a sample (median 8.6 min
  from the nearest sample): the sampler is not the trigger of each individual wake, but the
  awake windows became 10-30 min long once the sampler was running.
- The long windows open on ordinary Android wakes (TIME_TICK, NetworkStats, stats=0:"write")
  and then the device simply stays awake 10-30 min instead of dropping back to sleep.
- The sampler ran `adb connect` + 3 `adb shell` calls every ~31 min (run-1 cadence).
- Caveat: awake fraction alone does not explain the cliff (same ~58% awake cost 0.6 pct/h
  before 00:42 and ~48 pct/h during 03:01-04:16), so a second factor or gauge recalibration
  still needs the interval ledger.

## What this invalidates in the current spec

- §2.5 caveat 4: the "≤ 20 s poll tail / ≤ 0.6 % capacity-equivalent" estimate has no support.
  Observed post-poll awake windows were 10-30 min, which at 60-min cadence would be 20-50%
  awake, far over the ≤11% awake budget.
- §4.1 S-START-4 (two-phase 30/60 min cadence) and the §4.3 M-SAMPLER tripwire assume a small
  poll tail.
- The §5 tripwire set has no path for "the instrument itself invalidates the run".

## What Bob must decide and specify (amend, do not rewrite the whole spec)

1. Choose the run-2 observation design, with a recommendation:
   - (a) no adb polling during the soak at all; read `dumpsys batterystats --history` once at the
     end (36 h of history used 21 KB of the 256 KB ring buffer, so a 48 h soak fits), with a
     minimal single mid-run read optional;
   - (b) keep a poll but at a much longer cadence, with the analyzer computing the awake
     fraction per interval and a gate on it;
   - (c) a short controlled A/B (2 h no poll vs 2 h at cadence) before the 48 h run.
2. Update §4.1 S-START (cadence, sampler profile), §4.2 columns (awake fraction per interval
   from batterystats realtime vs uptime), §4.3 metrics/tripwires (sampler cost, awake budget
   gate), §5 (§4.4/T-K1 etc. if they depend on per-interval awake data), and §6/§7 file and
   validation lists for Forge/Karen.
3. Note the live state: the run-2 30-min sampler (job 4a9f74644d37) is PAUSED. The sampler
   script currently writes 9 columns (ts_iso, ts_epoch, uptime_s, level_pct, voltage_mv,
   status, temp_c, wifi, time_on_battery). The device is charging at ~16%.
4. State what the v1.0.6 release (tooling + docs only, images identical) must still ship.

Write the amendment as an addendum section appended to `.specs/bob-v1.0.6-power-soak-spec.md`
(e.g. "## 11. Addendum 2026-12-18 — sampler awake cost") plus targeted patches to the affected
lines, and report back briefly. Do not redo the sections that still stand.
