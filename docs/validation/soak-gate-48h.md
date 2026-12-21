# Q5 Lithium 7 — 48-hour soak gate (v1.0.7)

Normative operating procedure for the controlled 48-hour battery/stability soak.
This document is the operator-facing rewrite of §4 of
`.specs/bob-v1.0.6-power-soak-spec.md`; the spec remains the source of truth if
the two ever disagree. The verdict tool is `tests/soak/soak_analyze.py`.

Related records:

- Release notes: `docs/releases/v1.0.6.md` and `docs/releases/v1.0.7.md`
  (tooling/gate deltas; no image change).
- Specification: `.specs/bob-v1.0.6-power-soak-spec.md` (§4, §5, §11);
  tooling-repair amendment: `.specs/bob-v1.0.7-run2-tooling-spec.md`.
- Run-1 evidence and regression fixture:
  `docs/validation/q5-soak-samples-run1-2026-12-16.csv`,
  `docs/validation/v1.0.5-soak-run1-2026-12-16.json`.
- Run-2 record: `docs/validation/v1.0.5-soak-run2-2026-12-20.md`
  (amended 2026-12-20, v1.0.7).

## 1. Purpose and scope

The gate answers one question: **does the installed v1.0.5/D47 image survive
48 hours on battery, in a quiet screen-off state, without dying, and with a
measurable sleep/awake record that can be audited afterwards?**

It is a survival gate, not a battery-life benchmark. A run passes on duration
and continued liveness; the awake fraction, drain behaviour, wakelock load and
gauge behaviour are recorded as annotative metrics and armed tripwires. A
device that is merely power-hungry does not fail the gate; a device that dies
does.

The gate deliberately has **no contact with the device during the soak phase**.
The on-device `batterystats` history ring is the recorder. This is the only
observation profile compatible with the measured sampler cost (see the evidence
box in §12).

### 1.1 stance (amended 2026-12-20, v1.0.7)

- The gate runs on **byte-identical v1.0.5/D47 boot, system and logo images**.
  There is nothing to flash; v1.0.6 and v1.0.7 are both tooling/gate deltas.
- v1.0.7 adds **repairs to the measurement tooling and this protocol only**:
  one shared `Time on battery` duration grammar (the canonical sampler
  `tests/soak/pull_v2.py` imports it), corrected H2 awake semantics
  (**uptime IS the awake clock**), and the death classes of §9 are now coded
  in the analyzer's revival mode (`--revival --death-procedure` /
  `--late-contact`).
- **The radio-down amendment** (run-2 evidence): an idle Q5 disables its Wi-Fi
  ~18 min after unplug despite `wifi_sleep_policy=0`, so under the
  zero-contact profile the end-window retry is expected to exhaust and the
  **§9 revival history is the normal terminal observation channel**, not an
  exception path (§9.4). "First convenience" for the revival capture means
  minutes after the hard stop.
- The release remains **TEST** until a gate attempt passes.
- No firmware work follows from a run unless a tripwire fires (§8). The armed
  designs in the spec exist so a fired tripwire becomes a build step, not a
  design exercise. Run 2 closed `FAIL-exhaustion` with **no tripwire fired**:
  the D48/W4/OQ-3 designs stay armed, not implemented.

Run 1 is historical evidence, not a gate attempt under this protocol. It
classifies as `INVALID_START` (started at 72 %) **and** `FAIL-exhaustion`, and
is retained as the analyzer's regression pin.

## 2. Start state (S-START-1..5)

All five rules are mandatory. A run that violates S-START-1, S-START-2,
S-START-4 or S-START-5 is recorded **INVALID**, naming the violated rule.
S-START-3 is a declared-configuration rule; deviations are recorded in the run
header and make the run non-reproducible even when they do not invalidate it.

| ID | Rule | Exact requirement |
|---|---|---|
| S-START-1 | Full charge, evidenced | Device charges on AC to `level == 100` **and** either `status == 5` (FULL) or `voltage ≥ 4150 mV` sustained across two consecutive charging samples. Capture `dumpsys batterystats --charged` to the run record **before** unplug. |
| S-START-2 | Unplug anchoring | Issue `dumpsys batterystats reset` on the **final charging-phase poll, ≤ 5 min before unplug**. There is no adb contact after unplug. Record the reset timestamp and the unplug wall time: **t0 = unplug wall time**. The soak clock is the post-reset on-battery `realtime` read at end-window pulls, cross-checked against wall clock. A continuous run requires `|(wall_pull − t0) − realtime| ≤ 5 min`; a larger divergence is `INVALID-CLOCK`, except `realtime ≪ wallΔ` with a truncated history tail, which is the death signature and classifies `FAIL-exhaustion`. `/proc/uptime` and the CSV uptime column are never used for duration or sleep. |
| S-START-3 | Declared runtime configuration | Record in the run header: `settings get global wifi_sleep_policy` (normalize to **0** once at setup if it reads otherwise — one authorized setup step); Wi-Fi associated on the home network; BT state as found (no change); zram active as shipped; modem lockdown as shipped; ADB state as shipped; screen off for the whole run. **No second-AP, rejoin, camera, audio or input testing inside the soak window** (test isolation; run 1's window followed a full settings/recovery session and contaminated counters). |
| S-START-4 | Observation profile fixed before unplug | **Charging phase:** the 9-column sampler at 30-min cadence may run freely; contact while charging cannot corrupt the on-battery clock or doze behaviour. Log `sampler_connect_s`. **Final charging poll:** perform the reset (S-START-2), write the run header, stop the sampler. **Unplug → end window:** zero host-initiated contact — no adb, no ping/ARP, no device-addressed network stimulus (R-INSTR, §11). The history ring is the recorder (≈ 28 KB of the 256 KB ring for 48 h). **End window:** one adb attempt per 10 min from t0+172800 s until first success, latest t0+52 h (t0+52 h exhaustion ⇒ death procedure, §9). The **first command** of the first successful pull is the history capture (H1). **P2 grace pulls** at first-success +30 min and +60 min. A sanitized copy of the sampler script is committed with the run record only when the run deviated from the canonical `tests/soak/pull_v2.py`; otherwise the run header records that script's commit id (§13; amended 2026-12-20, v1.0.7). |
| S-START-5 | Quiescence and radio silence | No physical input, no screen-on, no cable events during the soak phase, **and no host-initiated contact of any kind from unplug to the end window**. Any planned interaction ends the run first (start state re-established per S-START-1). Any contact inside the silent window reclassifies the run `OBSERVE` via analyzer rule A-SILENCE. |

The analyzer's automatic start guard (`A-START`) is shape-dependent:

- **v2 CSV** (`batt_realtime_s` in the header): `A-START` uses the
  **charging-phase rows** — rows at or before t0 whose status is charging or
  full, plus the last `reset-performed` row. The anchor is the highest level
  in that phase and must be ≥ 99 %. The low end-window rows can never serve as
  start evidence. If no charging-phase rows were supplied, `a_start` is `null`
  and the run is classified `INVALID-START-EVIDENCE`; this cannot fall through
  to PASS.
- **Legacy CSV** (no `batt_realtime_s`): the first discharging sample must be
  ≥ 99 %.

This is a proxy for S-START-1, not a replacement: the operator must still
record the `level == 100` and FULL/4150 mV evidence, because the analyzer
cannot see charge-complete evidence by itself. `--csv` is repeatable: the
charging-phase file and the end-window file may be passed as two separate
`--csv` arguments (or one merged v2 file), and the analyzer merges and sorts
the rows by `ts_epoch` before applying the rule.

## 3. Operator checklist

Run the steps in this order. Do not skip, reorder, or improvise a "quick check"
during the silent window.

### Phase A — setup and charge

1. **Record the run identity.** Device build string, installed-boot identity
   (D47), the v1.0.5 manifest pins, kernel `uname -v`, and the S-START-3
   configuration snapshot.
2. **Check and normalize the Wi-Fi sleep policy.** `settings get global
   wifi_sleep_policy`; if it is not `0`, set it to `0` once and record
   `policy=0` in the run header and the final charging row. This is the only
   authorized setup write.
3. **Charge on AC to full.** Wait for `level == 100` and either `status == 5`
   (FULL) or `voltage ≥ 4150 mV` across two consecutive charging samples.
4. **Capture charge-complete evidence.** Save `dumpsys batterystats --charged`
   to the run record before unplug. This is the pre-unplug capacity/drain
   reference and the calibration input for T-G1.
5. **Start the charging-phase sampler** (9-column, 30-min cadence) if it is not
   already running. Contact during charging is harmless.

### Phase B — final charging poll (≤ 5 min before unplug)

6. **Reset the stats.** Issue `dumpsys batterystats reset`. Record the reset
   timestamp. The CSV row carries `reset-performed` in `sampler_note`.
7. **Snapshot the header.** Capture the per-pull sidecar (`<ts_epoch>.txt`,
   including the `dumpsys batterystats` header block) and write the run header
   (`run-header.json`; see §4.3 and §11). The run header carries `run_id`,
   `policy`, `notes`, and is completed with `t0_unplug_ts` immediately after
   unplug.
8. **Stop the sampler.** Stop the charging-phase sampler permanently for this
   run. It must not produce a row after unplug. Keep the charging-phase CSV in
   the run record: at verdict time pass it and the end-window CSV as two
   `--csv` arguments (or merge them into one v2 file). The charging rows are
   the only valid v2 A-START evidence.
9. **Unplug and record t0.** Unplug at a recorded wall-clock instant. Write that
   instant to `run-header.json` as `t0_unplug_ts` (ISO 8601 with offset). Do this
   host-side; no adb contact.

### Phase C — the silent window

10. **No contact for 48 hours.** No adb, no ping/ARP, no network stimulus
    addressed to the device, no screen-on, no input, no cable event. Do not
    "check that it is alive". The first attempt is at t0+172800 s.

### Phase D — end window and grace pulls

11. **End-window retry.** Starting at t0+172800 s, make at most one adb attempt
    every 10 minutes. Stop at the first success. The hard stop is t0+52 h; if
    no attempt succeeds by then, go to the death procedure (§9). A device
    asleep at exactly t0+48 h is expected and harmless; the retry reaches it at
    its next natural wake (healthy idle model: typically ≤ ~10 min).
12. **First successful pull — history first.** The **first command** is
    `dumpsys batterystats --history`, saved as H1
    (`<run>/batterystats-history.txt`). Only then capture H2, the full
    `dumpsys batterystats` header block, on the same pull. Do not run any other
    command before H1.
13. **Verify the pull data.** Confirm the pull wall time is ≥ t0+172800 s and
    `batt_realtime_s` is ≥ 172800. Confirm the S-START-2 clock cross-check.
14. **Two grace pulls.** Repeat successful pulls at first-success +30 min and
    +60 min. Both must answer with `realtime` still advancing (analyzer
    tolerance ±10 min). A missing or non-advancing grace pull is
    `FAIL-stability`.

### Phase E — post-run cell health

15. **Recharge and P3.** Put the device on charge. Confirm it boots normally and
    reaches `level ≥ 90 %`. Save the recharge evidence. This is P3.
16. **Close the run record.** File the attempt log, H1/H2, the charging-phase
    and end-window CSVs, grace pulls, P3 evidence, the canonical-sampler commit
    pin in `run-header.json` (a per-run sanitized copy only on deviation, §13),
    and the analyzer verdict JSON. If the two CSV phases are separate
    files, record both paths in the invocation.
    Do not close a run while the verdict says `P3: not-evaluated`.
    When the end window exhausted, the death/revival capture set (§9.2) and
    the revival invocation (§15) take the place of the end-window CSVs
    (amended 2026-12-20, v1.0.7).

## 4. What is logged

### 4.1 CSV v2 columns

The sampler writes a v2 CSV for charging-phase, end-window and grace pulls
only. **The soak phase has zero CSV rows by design.** The v2 header is:

| # | Column | Content |
|---|---|---|
| 1 | `ts_iso` | Timestamp with timezone. |
| 2 | `ts_epoch` | Same instant as epoch seconds. |
| 3 | `level_pct` | Battery level, percent. |
| 4 | `voltage_mv` | Battery voltage, mV. |
| 5 | `status` | `BatteryManager` integer verbatim (2 charging, 3 discharging, 4 not charging, 5 full). |
| 6 | `temp_c` | Battery temperature, °C. |
| 7 | `batt_realtime_s` | `batterystats` on-battery realtime, parsed. |
| 8 | `batt_uptime_s` | `batterystats` uptime, parsed. Never used to compute sleep. |
| 9 | `wifi_supplicant` | Supplicant state word only. |
| 10 | `wifi_rssi_dbm` | RSSI in dBm. |
| 11 | `avg_current_raw` | `/sys/class/power_supply/battery/BatteryAverageCurrent` verbatim. |
| 12 | `inst_volt_raw` | `InstatVolt` verbatim. |
| 13 | `sampler_connect_s` | Host connect duration for the polling session. |
| 14 | `sampler_note` | Free note, e.g. `reset-performed`, `header-written`, `policy=0`. |

`NA` is allowed for unavailable optionals. The battery `power_supply` node on
this kernel additionally offers `BatterySenseVoltage`, `ISenseVoltage` and
`ChargerVoltage`; the sampler logs whichever exist. Absence is `NA`, not an
error.

The charging-phase sampler may remain the existing 9-column producer; the
analyzer accepts that legacy shape. Any v2 row, and all end-window/grace rows,
uses the 14-column contract above. Prefer v2 wherever the sampler supports it.
If the charging phase and the end window are separate files, pass each with
its own `--csv`; the analyzer parses them independently, merges them and sorts
by `ts_epoch`. A v2 run is recognised when any supplied file carries
`batt_realtime_s`.

During the soak the record is H1, not CSV. Per-hour awake fractions are derived
from H1 `+running`/`-running` transitions, a finer channel than the retired
60-min CSV pairs. Whole-run totals are cross-checked in H2 against `uptime`
(the awake clock) (amended 2026-12-20, v1.0.7).

### 4.2 Sidecars

Per-pull sidecars live at `<run>/<ts_epoch>.txt`. They exist for charging-phase,
end-window and grace pulls only. Best-effort by permission, each contains:

- the `dumpsys batterystats` header block (first ~60 lines: "Time on battery",
  estimated capacity, computed/actual drain, discharge-step table);
- `/proc/wakelocks`, top 25 by total time with counts;
- `/proc/interrupts` selected lines (EINT, mtk-kpd, wlan/MT662x family);
- only if the adb session happens to have root, a `dmesg` tail grepped for
  `fchr_key_int_handler` and `kpd: dropped … glitch bits`.

### 4.3 H1 and H2

| Artifact | Path | Content |
|---|---|---|
| H1 | `<run>/batterystats-history.txt` | The `dumpsys batterystats --history` text. First command of the first successful end-window pull, the first command on any post-revival contact before level reaches 100 %, and the capture that closes a death case (§9). |
| H2 | `<run>/batterystats-header.txt` (or equivalent) | The full `dumpsys batterystats` header block from the same pull: final realtime/uptime totals and the discharge-step table. The analyzer cross-checks H1's computed awake sum against **H2 `uptime` — the awake clock**; the deep-sleep share is `(realtime − uptime)/realtime` (implementation-defined, annotative tolerance of 120 s or 5 % of H2 awake; a mismatch only adds a reason line and never changes the verdict). (Amended 2026-12-20, v1.0.7: was "against H2 `realtime − uptime`" — that difference is the deep-sleep share, not awake.) |

The history ring holds a reset-anchored 48 h soak comfortably: ≈ 28 KB of the
256 KB ring (≈ 11 %), about 8× margin. Continuity is asserted by the analyzer
anyway.

### 4.4 What is never captured

Never capture SSID, BSSID, MAC addresses, IP addresses, hostnames, serial
numbers, or account/application identifiers. Redact at capture time. The
`run-header.json`, CSV, sidecars and history artifact are all in scope: history
and wakelock tags can embed network identifiers.

Privacy-at-capture is a hard gate, not a cleanup step:

- Before committing, scan the CSV, every sidecar, the run header, and every
  history artifact for MAC-shaped (6×2 hex), IPv4-shaped and quoted-SSID-shaped
  tokens.
- Package-shaped tokens are in scope too. Any `a.b.c`-shaped token outside the
  documented framework allow-list (`android.`, `com.android.`, `androidx.`,
  `java.`, `javax.`, `dalvik.`, `kotlin.`, `kotlinx.`) is an `app_id` finding;
  `com.example.*` is reserved for synthetic fixtures. Real H1 text and wakelock
  sidecars embed third-party package names.
- Before committing H1, the run header and the wakelock sidecars, alias every
  non-framework package to `<app-N>` and every per-app uid (`u0aNN`) to
  `<uid-N>`, then re-run the analyzer. The lint is the gate: it exits `2` with
  `REDACT_REQUIRED` on any hit, and a contaminated artifact cannot produce a
  PASS.
- The repository check is:

  ```sh
  grep -RInE '([0-9a-f]{2}:){5}[0-9a-f]{2}|192\.168\.' docs/validation/
  ```

  Only the documented placeholder/alias forms may remain. This grep covers the
  network identifiers; the analyzer's `app_id` lint is the gate for package
  names.

### 4.5 Run record inventory

A complete run record contains:

- device build string, installed-boot identity (D47), v1.0.5 manifest pins,
  kernel `uname -v`;
- the S-START-3 configuration snapshot;
- the pre-unplug `dumpsys batterystats --charged` capture;
- the pre/post `/proc/interrupts` and kpd drop-counter snapshots used by
  M-WL/T-K1 as corroborating channels;
- the canonical sampler commit pin (v1.0.7): the `run-header.json` records the
  commit id of `tests/soak/pull_v2.py`; a sanitized per-run sampler copy is
  committed only when the run deviated from the canonical script (§13);
- `samples.csv`, `sidecars/` (including `run-header.json`), H1, H2;
- the end-window attempt log, the two grace pulls, the recharge/P3 evidence;
- **the revival battery dump** (`dumpsys battery` at first revived contact,
  §9 — added 2026-12-20, v1.0.7): `--revival` input of the death/late-contact
  invocation;
- the analyzer verdict JSON, and the EXP-S1 verdict if the pre-gate experiment
  was run.

## 5. Verdict classification

### 5.1 The classes

| Class | Meaning |
|---|---|
| `PASS` | P1 and P2 pass, artifacts are privacy-clean, and P3 evidence is recorded. Tripwires are reported separately; they do not turn a PASS into a FAIL. |
| `FAIL-exhaustion` | The device died before P1: the history tail ends mid-run and revival is at ≈ 0–5 %. Death before P1 is `FAIL-exhaustion` regardless of the last level shown: the gauge is a witness, not a defense. End-window exhaustion at t0+52 h opens the death procedure and is classified from the history tail, not assumed. (Amended 2026-12-20, v1.0.7.) In the zero-contact profile the end-window pull can be impossible by construction (radio auto-off, §9.4); such a run ALWAYS classifies via §9 from the revived history. Death before evidence contact with revival in the 0–5 % band is FAIL-exhaustion **even when the history proves ≥ 48 h on battery**; that survival evidence is annotative (`death.survived_required_s`), never a PASS path. **The gauge is a witness, not a defense.** |
| `FAIL-stability` | The device reached P1 but did not keep answering (missing or non-advancing grace pull), or revived at > 20 % with a session/boot discontinuity. |
| `INVALID-<rule>` | The process was broken at setup: `INVALID_START` (charge/start state), `INVALID-CLOCK` (clock divergence beyond 5 min that is not the death signature), or `INVALID-ABORT` (operator aborted for cell safety). Evidence is recorded, but nothing is concluded about the device. |
| `OBSERVE` | Setup was valid, but the observation channel itself intruded: a host-initiated contact occurred inside the silent window. Evidence is retained; P1–P3 are annulled; there is no PASS. |
| `REDACT_REQUIRED` | A CSV, sidecar, run header or history artifact contains a forbidden identifier. Short-circuits the verdict; exit code 2. |

`INVALID` and `FAIL` are not interchangeable. `INVALID` gates the **process**:
fix the procedure and re-run; it says nothing about the hardware or the image.
`FAIL` gates the **device**: it is evidence of exhaustion or instability and
feeds the tripwire/analysis path. A run can carry both classes (run 1 is
`INVALID_START` plus `FAIL-exhaustion`); the analyzer records both in
`run_classes`, and the process verdict is the INVALID class. Do not report a
device failure from an INVALID run.

The analyzer raises `PASS` on P1 plus P2 and reports P3 separately. That is not
permission to close the run: P3 evidence is mandatory for the gate, so a
verdict reading `P3: not-evaluated` leaves the run open until the recharge
evidence is filed.

### 5.2 Precedence

The analyzer evaluates in this order and reports every applicable class in
`run_classes`; `run_class` is the first entry:

1. `REDACT_REQUIRED` — short-circuits before any measurement.
2. `OBSERVE` — A-SILENCE violation; P1/P2/P3 are annulled.
3. `INVALID-CLOCK`
4. `INVALID_START`
5. `FAIL-exhaustion`
6. `FAIL-stability`
7. `PASS`

`INVALID-ABORT` is assigned by the operator (cell safety), not emitted by the
analyzer. The analyzer's history-only replay mode (used for fixtures, not for a
gate attempt) can set `run_class = "TRIPWIRE"` when the span passes P1 but a
tripwire fires; that is a **history-only replay convenience, not a gate class**.
In a gate verdict a fired tripwire is reported in `tripwires` and does not
change `PASS`.

OBSERVE semantics, precisely:

- The analyzer keeps the measured P1/P2/P3 values under `p1_measured`,
  `p2_measured`, `p3_measured`, and sets `p1`, `p2`, `p3` to
  `{"status": "annulled"}`.
- `tripwires` still evaluate on the surviving channels (the history ring is
  usually intact).
- Because there is no PASS, the §8 non-response rule cannot fire.
- `observe_evidence` lists every offending artifact.

## 6. What one run decides (the run-1 diagnostic)

The run-1 question was whether the drain was a real awake-state cost, a
constant hardware leak, or a gauge artefact. One clean run separates them
mechanically:

- **Slope vs intercept (real drain vs hardware leak).** Regress per-interval
  charge cost against per-interval awake seconds. Charge cost comes from H1
  discharge steps; awake seconds come from H1 `±running` transitions. Use the
  voltage-slope back-out over history-verified slept-through intervals as the
  gauge-independent channel. A large zero-awake intercept points to a constant
  hardware leak (modem power domain, PMIC/LDO residuals — T-HW). A
  slope-dominated result points to awake-state consumption; M-WL and M-SLEEP
  then name the wakelock family (T-K1/T-W1).
- **Gauge artefact (is the 20 %/h tail real?).** Compare level-step energy in
  every CLIFF-flagged window with the `volt=` trajectory. A flat volt slope
  while level free-falls is an artefact; a volt collapse in proportion is a
  real load. Run 1's pattern (26 mV drop on the 63→40 step) predicts an
  artefact-shaped cliff with real depletion. The 2026-12-18 history evidence
  shows the same shape from the awake side (≈ 58 % awake at 0.6 pt/h, then
  ≈ 58 % awake at ~48 pt/h); run 2's uncontaminated history proves or kills it.
- **Capacity/calibration.** The pre-unplug `--charged` capture plus one full
  controlled charge/discharge cycle — performed as a **separate** procedure
  after the gate, never inside it — yield the learned/estimated capacity.
  Compare with 2400 mAh nominal for the cell-health statement; feeds T-G1 and
  recalibrates future %-based expectations.

Annotative metrics recorded by the analyzer, never gating P1–P3 in v1.0.6:

| Metric | Derivation | Warning band |
|---|---|---|
| M-SLEEP | Deep-sleep share per wall-hour and cumulative from H1 `±running`; whole-run cross-check reads **H1 awake sum vs H2 `uptime`**, and the M-SLEEP share from H2 = `(realtime − uptime)/realtime` (amended 2026-12-20, v1.0.7). | Cumulative < 85 %. |
| M-AWAKE | Awake fraction per wall-hour from H1, plus an `awake_windows` object (count, length distribution, wake-reason histogram). | Cumulative > 11 % (the 48 h budget). |
| M-DRAIN | H1 discharge-step durations and level steps, with `volt=` trace where recorded; per-hour level-step count and volt slope. | Any soak hour with ≥ 3 level steps and \|volt slope\| ≥ 75 mV/h (storm signature); level-only speed-ups are gauge-flagged instead. |
| M-WL | Per-wall-hour held seconds and counts per tag from H1 `+wake_lock`/`−wake_lock` (tags un-stripped). The run record's pre/post `/proc/interrupts` and kpd drop-counter snapshots are operator corroboration; the analyzer does not parse them. | Tripwire table §8. |
| M-GAUGE | **History path:** STALL = level flat ≥ 4 h while `volt=` decays ≥ 30 mV (or H1 shows continued discharge). CLIFF = a level-step run of Σ ≥ 15 pt against ≤ 50 mV of volt movement. **Legacy CSV path (different rule):** STALL = ≥ 4 consecutive identical level+voltage samples; CLIFF = any consecutive pair with a ≥ 15 pt level drop against ≤ 50 mV of voltage change (per pair, not a run sum). | ≥ 1 STALL or ≥ 3 CLIFF annotations. |
| M-SAMPLER | Zero during the soak by construction. Charging/end connect durations still logged. The withdrawn ≤ 0.6 % estimate is replaced by EXP-S1's measured leg effects, reported in the run record. | Legacy bands (median `sampler_connect_s` > 20 s, estimate > 250 mAh) apply to the charging phase only. |
| M-SLEEPCUR | Primary channel: voltage-slope back-out over history-verified asleep intervals ≥ 30 min (implied mA = \|slope\| × 2400 / 800). An interval counts only when both endpoints have a fresh `volt=` reading within **300 s**, and at least **3** such fresh intervals are required; fewer ⇒ `insufficient-data`, never a number (RK-9). | > 15 mA-equivalent (T-HW threshold); `insufficient-data` if the volt channel is absent or too coarse (routes V-TRIP to the run-3 fallback). |

**M-SLEEPCUR freshness (RK-9).** The 300 s endpoint freshness and the ≥ 3
fresh-interval minimum are deliberate. On the real run-1 trace the sampler
logged `volt=` tokens roughly 45–60 min apart, so a slept interval's endpoint
usually has no reading inside 300 s: M-SLEEPCUR/T-HW read `insufficient-data`
**by design**, not because the channel is broken. EXP-S1's schema inventory
decides whether run 2 can capture a denser `volt=` trace; if it cannot, T-HW
stays `insufficient-data` and V-TRIP routes to the run-3 fallback.

## 7. Cell care under radio silence

There is no mid-run telemetry by design, so the old live voltage/level-triggered
abort cannot fire. Damage is bounded instead:

- The hardware cutoff ends any exhaustion run.
- At most **two gate attempts per week** are allowed.
- P3 verifies post-run cell health on recharge.
- One full-discharge excursion per failed attempt is accepted and recorded.
  Repeated excursions beyond the weekly limit are not.
- Operator-sense anomalies — swelling, heat, smell — mean abort immediately,
  recharge, and classify `INVALID-ABORT`. Do not finish the window for the sake
  of the data.

## 8. Tripwires — the only path to firmware change

All thresholds are measured on the post-reset session, in quiescent windows
(no screen-on, no input, no cable), sustained ≥ 6 h unless stated. In the
zero-contact profile the whole soak is one long quiescent window; per-interval
channels come from H1. OBSERVE runs still evaluate tripwires on surviving
channels.

Implementation note for "sustained": the analyzer requires **at least six
flagged wall-hours inside any span of at most eight hours** (the flagged hours
need not be consecutive). T-K1 and T-W1 both use that same test. T-K1b is
always `insufficient-data` because this analyzer does not parse the kpd drop
counter; distinguishing it from T-K1 needs the pre/post sidecar counter
deltas. The analyzer reads H1 tags only: kpd/`/proc/interrupts` deltas and the
matching interval drain are corroboration for the operator, not inputs to the
automated verdict.

| ID | Fires when (run-2 evidence) | Armed response | Owner of next spec |
|---|---|---|---|
| T-K1 | `event0*` family from H1 `±wake_lock` tag reconstruction (un-stripped `eventN-<tgid>` names): **> 60 s held per wall-hour** OR **> 600 wakeups per wall-hour**, in at least six flagged wall-hours inside any eight-hour window. The analyzer reads H1 tags only; it does not parse the kpd drop counter or `/proc/interrupts`. | **D48** (W2 evdev bound) via the standard kernel-delta pipeline. | Bob sign-off on the fired-tripwire record, then Forge. |
| T-K1b | Same tag condition as T-K1, but the kpd drop counter **advances** (the D45 filter visibly killing bits). The analyzer does not read the drop counter, so T-K1b is always `insufficient-data`; the pre/post sidecar deltas are needed to tell it from T-K1. | No image change: run the `kpd_glitch_ms` module-param field experiment (param is 0644), then re-gate. | Bob. |
| T-W1 | `WLAN AHB ISR` **> 4 min held per wall-hour** (m5 V1 budget verbatim), or MT662x-family held **> 10 min per wall-hour** (both from H1 tag reconstruction), in at least six flagged wall-hours inside any eight-hour window. Elevated interval drain is operator corroboration; the analyzer reads H1 tags only. | **W4** WOWLAN/suspend-integration scoping spec. | Bob. |
| T-HW | History-verified slept-through intervals (≥ 30 min): **voltage-slope back-out > 15 mA-equivalent** (M-SLEEPCUR primary). The sysfs `avg_current_raw` median is unreadable during soak silence and is no longer the primary. Channel absent or too coarse ⇒ `insufficient-data` routing per V-TRIP to the run-3 fallback. | Hardware-leak attribution plan: PMIC/modem power-domain audit; zram kill-switch and modem-state attribution reruns *outside* the gate. | Bob. |
| T-G1 | **≥ 3 CLIFF flags** (history-derived M-GAUGE), or learned capacity **< 70 % of 2400 mAh nominal** on the calibration cycle. | **OQ-3** gauge calibration transplant (D49-class kernel series entry) and/or battery-health advisory; gate interpretation recalibrated. | Bob. |

Exactly one armed design executes per fired tripwire. **No tripwire fired ⇒ no
firmware work**; the release decision proceeds on the gate result.

Non-response rule: if the run passes with M-SLEEP ≥ 85 % and no tripwire fires,
the drain defect is declared *not reproduced under controlled conditions*, and
the D48/W4/OQ-3 armed designs are archived with the spec. An OBSERVE run cannot
invoke this rule because it has no PASS.

## 9. Death and revival — amended for the radio-down profile (2026-12-20, v1.0.7)

If no end-window attempt succeeds through t0+52 h, the run has exhausted the
protocol. **This is the expected path on this build** (§9.4); under the
zero-contact profile the revived history is the normal terminal observation
record, not an exception. Do not declare a silent failure.

### 9.1 Trigger (unchanged)

No end-window success by t0+52 h (`no-success-by-hard-stop`).

### 9.2 Capture rules (unchanged, plus the revival battery dump)

1. **Recharge at first convenience** — minutes, not hours: run 2 lost the
   device to natural depletion 20 min after the hard stop.
2. **Revive, then capture history before level reaches 100 %.** The first
   contact after revival must be `dumpsys batterystats --history`, issued
   **before the level reaches 100 %**. A charge-full auto-reset would erase the
   evidence. Save it as H1 before anything else.
3. **Capture the revival battery dump**: `dumpsys battery` at first revived
   contact, before any meaningful charge has accumulated. It is the
   `--revival` input of the death/late-contact invocation and one of the four
   §9.3 classification channels (added 2026-12-20, v1.0.7).
4. **Evaluate with the revival invocation** (§15), `--death-procedure` or
   `--late-contact` per the device's state at first contact.

### 9.3 Classification bands (normative — verbatim the analyzer's D-rows)

| # | Condition | Class | Notes |
|---|---|---|---|
| D1a | revival level ≤ 5 % | `FAIL-exhaustion` | §9.3 exhaustion band; run 2 (2 %) landed here. |
| D1b | 5 % < level ≤ 20 % | `FAIL-exhaustion` + escalation reason | The gap band closes conservatively: the device died before evidence contact; the reason line records the ambiguity and routes to operator/Bob review. |
| D1c | level > 20 % with discontinuity (a `START` record with no earlier `SHUTDOWN` in the control list) | `FAIL-stability` | Crash-shaped revival; collect `expdb`/last-kmsg evidence if any (this platform's `expdb` previously yielded the D38 panic). |
| D1d | level > 20 % without discontinuity | `FAIL-stability` + conflict reason | "Device died before contact yet revived above 20 %" contradicts the exhaustion narrative; escalate. |
| D1e | level unreadable (unparseable dump) | `FAIL-exhaustion` iff the H1 tail shows level 000 or a `SHUTDOWN` record, else `INCOMPLETE` | Evidence-degraded fallback, explicit in the verdict reasons. |

Death window = [last on-battery history event, revival START] — emitted as
`annotations.death_window = [tail_wall_ts, revival_wall_ts]`. **Death before
P1 is `FAIL-exhaustion`** regardless of the distance travelled: survival
evidence beyond 48 h is annotative (`death.survived_required_s`), never a
PASS path. The gauge is a witness, not a defense.

### 9.4 The radio-down observation profile (new, v1.0.7)

Measurements from run 2: the Wi-Fi supplicant was disabled for **99.4 %** of
the soak; the framework turned Wi-Fi off at **+18 min 21 s** after unplug
despite the authorized `wifi_sleep_policy=0` write. Conclusions:

- `wifi_sleep_policy=0` is recorded at setup as before, but it is **known not
  to hold the radio on this build**. Do not read its presence as a promise.
- **No further keep-radio-up setup change is authorized**: none is known to
  exist on this ROM, and any stronger mechanism (a wakelock, a WifiLock, a
  framework toggle) is either firmware work reserved for the tripwire path
  (§8) or an on-device software change that violates S-START-3's as-shipped
  quiescence and contaminates the very sleep record under measurement.
- The end-window retry loop **still runs as written** (§3, phase D): it is
  cheap and harmless, and would succeed immediately on any build whose radio
  survives the idle soak.
- **Operator presence at the hard stop is now a checklist item.** Be present
  at t0+52 h and run the §9.2 revival capture **immediately** when the
  window exhausts — "first convenience" means minutes, not hours (run 2's
  device depleted 20 min after the stop and the revival capture was made
  110 min after it by the watcher).

### 9.5 The alive case — late contact (new, v1.0.7)

The device was alive at the operator's return but only answered after
plug-in (radio returns ≈ 90 s after the cable, run-2 revival observation;
the on-battery clock freezes at plug-in):

1. **Plug in.** History first as always (§9.2 order), then the pulls.
2. **P1** spans from H2 realtime (frozen at plug-in) ≥ 172800. A wall
   cross-check against plugged-in rows is meaningless (the clock is frozen)
   — the analyzer emits `clock_check: "not-evaluated"`, never a clock
   verdict.
3. **P2** = two pulls at first-contact +30 min and +60 min (±10 min) that
   **answer** with non-decreasing realtime (≥ previous − 60 s). Strict
   advancement cannot be required while charging. A charge-**full**
   auto-reset between pulls (realtime drops ≫ 600 s) annuls the realtime
   criterion for the remaining pulls; answerability is still required.
4. **Operator hazard, documented:** complete H1 + H2 + both grace pulls
   **before the charge reaches 100 %** — the auto-reset erases the run's
   totals.
5. Classes: P1 + P2 pass ⇒ `PASS`; P1 pass + P2 fail ⇒ `FAIL-stability`;
   P1 fail ⇒ `FAIL-exhaustion` (plugged before 48 h — not a 48 h run).
   `INVALID` classes join via A-START as usual.

### 9.6 What a radio-down run can earn (new, v1.0.7)

All existing classes remain reachable, keyed on the device's state at first
post-stop contact: **alive** ⇒ `PASS` / `FAIL-stability` possible (§9.5);
**dead** ⇒ `FAIL-exhaustion` (revival ≤ 20 %) / `FAIL-stability`
(> 20 % — D1c with a boot discontinuity, D1d without one, where the reason
line records the conflict and escalates) per the normative §9.3 table
(D1a–D1e); `INVALID*`, `OBSERVE` and `REDACT_REQUIRED` behave exactly as
before. Radio-down alone caps nothing: a dead device cannot PASS, and an
alive device is judged on its own pulled evidence.

## 10. EXP-S1 pre-gate experiment

EXP-S1 characterises the sampler's awake cost before the gate commits to
channels. It costs ≈ 6 h wall and 2–4 % cell, is bounded and reversible, and
converts "the sampler *appears to*" into a number. It is not part of the gate
run and does not use a `batterystats reset`.

### 10.1 Preconditions and setup

- Start at **≥ 80 % charge**.
- On battery, screen off, quiescent, no other testing.
- No `batterystats reset`; the legs are sliced by wall-clock boundaries from
  the single end pull.
- Record the planned and actual host wall times for each leg boundary, plus a
  device `date` readback to bound host/device clock skew.

### 10.2 Legs

| Leg | Duration | Treatment |
|---|---|---|
| A1 | 2 h | Sampler disabled (baseline). |
| B | 2 h | The existing sampler at the **run-1 cadence** (~31 min; `adb connect` + 3 `adb shell` calls per contact). This is the treatment that must be explained. |
| A2 | 2 h | Sampler disabled again (recovery). |

### 10.3 Single end pull

One pull at the end captures:

- `dumpsys batterystats --history` (the leg-slicing source);
- a **schema inventory**: does this build record `volt=`, per-tag
  `±wake_lock`, and wake reasons? This decides RK-9 before the gate commits to
  channels;
- a device `date` readback.

Analyze with:

```sh
python3 tests/soak/soak_analyze.py --exp-s1 \
    --legs <run>/exp-s1-legs.csv \
    --history <run>/batterystats-history.txt \
    --out <run>/exp-s1-verdict.json
```

`exp-s1-legs.csv` has the columns `leg,start_ts,end_ts` (ISO 8601; optional
`start_epoch`/`end_epoch`).

### 10.4 Decision table (operator dispatch)

A1 is the baseline; "pt" means percentage points of awake fraction.

| Outcome | Bands | Dispatch |
|---|---|---|
| `sampler_convicted_transient` | B ≥ 3× A1 awake (run 1 showed ≈ 10×) **and** A2 ≤ A1 + 5 pt | Zero-poll gate vindicated; mechanism note to the spec; proceed to the 48 h gate. |
| `sampler_exonerated` | B ≤ A1 + 5 pt | Something else flipped at 21:15 in run 1; a new hypothesis is required. The run-2 profile is fixed: **it still runs zero-contact**. |
| `sampler_persistent_contamination` | B ≥ 3× A1 **and** A2 > A1 + 5 pt | Any adb contact is evidence-destroying on this unit; the run-3 fallback is void; Bob spec required before any further instrumentation. |
| `inconclusive` | Otherwise | Repeat EXP-S1 once at 3 h/leg; still inconclusive ⇒ treat as convicted. |

If EXP-S1 is inconclusive and the repeat is not possible, do not start the gate
on an uncharacterised instrument.

## 11. OBSERVE / R-INSTR and A-SILENCE

**R-INSTR:** any host-initiated contact with the device between unplug (t0) and
the end window (t0+172800 s) — adb, ping/ARP probes, or any network stimulus
addressed to the device — reclassifies the run **OBSERVE**.

Detection is mechanical, by analyzer rule **A-SILENCE**: any CSV row, sidecar,
or sampler log timestamped strictly inside `(t0, t0+172800 s)` is evidence. No
attestation is required or accepted.

- A run record must include `sidecars/run-header.json` with `t0_unplug_ts` so
  the analyzer can resolve t0 and evaluate A-SILENCE. Without a sidecar
  directory, `silence_check` is `not-evaluated` and OBSERVE cannot be detected.
- Evidence is retained in full.
- Tripwires evaluate on surviving channels; the history ring is usually intact.
- P1/P2/P3 gate verdicts are annulled: there is no PASS, so the §8 non-response
  rule cannot fire.
- The run record names the contact and its likely-contaminated span.
- `observe_evidence` lists each offending artifact as
  `{kind, ts, ts_iso, file}`.
- Two consecutive OBSERVE runs mean the *instrument or process* is defective,
  not the device. Escalate to Bob before any third attempt (the mirror of the
  two-FAIL rule).

OBSERVE is distinct from INVALID: INVALID means setup rules were broken;
OBSERVE means setup was valid but the observation channel itself intruded.

EXP-S1 is the standing instrument health check. A sampler design without an
EXP-S1-class characterisation has no place in a gate run.

## 12. Warnings and standing evidence

> **Warning — never compute sleep from `/proc/uptime`.** The withdrawn claim is
> quoted here so it is never used again:
>
> > "an earlier analysis computed '1-(uptime delta/realtime delta)' from
> > /proc/uptime and concluded the device slept 0.1% of the soak. That is
> > WRONG."
>
> `/proc/uptime` on this kernel uses the boottime clock, which includes suspend.
> The correct metric is `batterystats` "Time on battery": **realtime vs uptime**
> (Android uptime excludes deep sleep). The CSV `batt_uptime_s` column is never
> used for duration or sleep. The statement on record is: the
> `/proc/uptime`-derived sleep claim remains withdrawn — **sleep is
> `batterystats` realtime-vs-uptime only**.

> **Evidence box — 2026-12-18 awake-window reconstruction (quoted verbatim from
> spec §11.1).** Do not reintroduce polling "because nothing looked wrong".
>
> | Period | Awake fraction | Wake-window shape |
> |---|---|---|
> | Idle, Dec 15 17:15 → Dec 16 19:42 (no sampler) | 5.8 % (93 of 1586 min) | 292 short blips (~19 s mean; mean spacing ≈ 5.4 min) |
> | Owner-active, Dec 16 19:42 → 21:15 | 22.6 % (21 of 93 min) | 15 windows |
> | Sampler running, 21:15 → 00:42 | 57.7 % (119 of 207 min) | 11 long windows, 10–30 min each |
> | Cliff, 00:42 → 04:17 | 57.8 % (124 of 215 min) | 85 short windows ~0.7 min, ~1 % drop per cycle |

What the evidence means, in operator terms:

- At 9 of 14 run-1 sample instants the device was inside an awake window.
- Only 5 of 97 post-sampler wake windows began within 60 s of a sample (median
  8.6 min from the nearest sample). The poll did not trigger each wake;
  ordinary wakes started the windows, which then stayed open 10–30 min instead
  of resuspending.
- At 60-min cadence the observed 10–30 min tails project to 20–50 % awake — up
  to ~4× the 11 % budget. Even a 2 h cadence projects to up to 25 %.
- **No in-gate adb cadence is compatible with the awake budget now that tails
  are measured, not assumed.** That is why the gate is zero-contact and why
  EXP-S1 is the only sanctioned way to measure a sampler effect.

**Run 2 (2026-12-20), added 2026-12-20, v1.0.7:** idle zero-contact Q5 —
99.3 % deep sleep over 52 h 20 m; radio off at +18 m 21 s despite
`policy=0`. Do not wait for the radio at the end window; plan the revival
capture.

## 13. Sampler script copy (amended 2026-12-20, v1.0.7)

The canonical v2 sampler lives **in the repository** as
`tests/soak/pull_v2.py` (ADR-v107-D). A run records that file's **commit id**
in `run-header.json`; a sanitized per-run copy of the script is committed
only when a run deviated from the canonical script, and then the diff is
committed too. This closes the hole that let the unversioned run-2 copy ship
the `ms`→minutes parsing defect while §13's audit intent is preserved: the
canonical code is reviewable before a run and its grammar is pinned by
`tests/soak/test_pull_v2.py` and the analyzer's shared
`parse_time_on_battery` (one grammar, one test surface).

- Sanitize any per-run copy first: no hostnames, IPs, serials, device aliases
  or credentials.
- The remaining pre-v1.0.6 note stands: the run-1 9-column sampler must not
  resume as soak instrumentation; EXP-S1 leg B was its only sanctioned use.
- The P3 recharge loop and any host copies switch to the repo script by path.

## 14. Verdict JSON skeleton

The analyzer emits deterministic JSON (sorted keys). The block below is a
**skeleton**: key names and nesting match `tests/soak/soak_analyze.py`, but
values are abbreviated and representative. It is not a literal expected
verdict.

`observe_evidence` is present only when the run class is OBSERVE; it is shown
empty here. `exp_s1` is the separate document produced by `--exp-s1` and copied
into the run record; it is not produced by the gate invocation itself.
`(amended 2026-12-20, v1.0.7)`: `h2` carries `h2_asleep_s` and its
`h2_awake_s` is the **uptime** total (the awake clock); `history` gains a
`termination` object when control records exist; top-level `revival` and
`death` blocks appear in the §9 revival invocation.

```json
{
  "_skeleton": "Illustrative only. Key names and nesting match tests/soak/soak_analyze.py; values are abbreviated.",
  "run_id": "run2-2026-12-19",
  "run_class": "PASS",
  "run_classes": ["PASS"],
  "privacy_lint": {"ok": true, "findings": []},
  "artifact": {
    "path": ".../samples.csv",
    "rows": 6,
    "rows_bad": 0,
    "rows_offline": 0,
    "rows_online": 6
  },
  "start": {
    "anchor_ts": "2026-12-19T08:00:00-0600",
    "anchor_level_pct": 100,
    "no_reset": false,
    "a_start": true
  },
  "t0_ts": "2026-12-19T08:00:00-0600",
  "t0_epoch": 1797688800,
  "t0_source": "run-header",
  "silence_check": "clear",
  "p1": {
    "ok": true,
    "status": "pass",
    "span_s": 172800,
    "wall_s": 172800,
    "required_s": 172800,
    "pull_ts": "2026-12-21T08:00:00-0600",
    "clock_check": "pass"
  },
  "p2": {
    "ok": true,
    "count": 2,
    "required": 2,
    "status": "pass",
    "window_start_ts": "2026-12-21T08:30:00-0600",
    "pulls": [
      {"ts": "2026-12-21T08:30:00-0600", "batt_realtime_s": 174600},
      {"ts": "2026-12-21T09:00:00-0600", "batt_realtime_s": 176400}
    ]
  },
  "p3": {"status": "pass", "level_pct": 96, "ts": "2026-12-21T10:00:00-0600"},
  "tripwires": {
    "T-K1": "clear",
    "T-K1b": "insufficient-data",
    "T-W1": "insufficient-data",
    "T-HW": "clear",
    "T-G1": "clear"
  },
  "metrics": {
    "M-SLEEP": {"value": 94.0, "warn": false, "detail": "..."},
    "M-AWAKE": {
      "value": 6.0,
      "warn": false,
      "detail": "awake 6.0 % over 72 window(s) (warn > 11.0 %)",
      "awake_windows": {
        "windows": 72,
        "total_s": 10368.0,
        "fraction_pct": 6.0,
        "mean_s": 144.0,
        "median_s": 145.0,
        "max_s": 156.0,
        "histogram": {"<1m": 0, "1-5m": 72, "5-15m": 0, "15-30m": 0, ">30m": 0},
        "wake_reasons": {"1000:\"WifiSuspend\"": 12, "unknown": 60}
      }
    },
    "M-DRAIN": {"warn": false, "detail": "...", "hours": ["..."]},
    "M-GAUGE": {"warn": false, "cliff_events": [], "stall_events": [], "detail": "..."},
    "M-SAMPLER": {"status": "insufficient-data"},
    "M-SLEEPCUR": {"value": 8.2, "warn": false, "detail": "...", "intervals": []},
    "M-WL": {"warn": false, "detail": "...", "tags": {}, "wake_lock_tags": ["..."]}
  },
  "history": {
    "path": ".../batterystats-history.txt",
    "reset_ts": "2026-12-19T08:00:00-0600",
    "span_s": 172800,
    "events": 145,
    "wake_windows_count": 72,
    "wake_lock_tags": ["..."],
    "termination": null,
    "awake": {
      "total_s": 10368.0,
      "fraction_pct": 6.0,
      "windows": 72,
      "mean_s": 144.0,
      "median_s": 145.0,
      "max_s": 156.0,
      "histogram": {"<1m": 0, "1-5m": 72, "5-15m": 0, "15-30m": 0, ">30m": 0},
      "wake_reasons": {"1000:\"WifiSuspend\"": 12, "unknown": 60}
    },
    "per_hour": ["..."]
  },
  "h2": {
    "path": ".../batterystats-header.txt",
    "h2_realtime_s": 172800,
    "h2_uptime_s": 10368,
    "h2_awake_s": 10368.0,
    "h2_asleep_s": 162432.0,
    "h1_awake_s": 10368,
    "delta_s": 0.0,
    "crosscheck_ok": true
  },
  "exp_s1": {
    "mode": "exp-s1",
    "verdict": "sampler_convicted_transient",
    "rule": "B 50.0 % >= 3x A1 5.0 % (10.0x) and A2 5.0 % <= A1 + 5 pt: transient sampler effect",
    "legs": {
      "A1": {
        "awake_s": 360.0, "duration_s": 7200, "fraction_pct": 5.0,
        "start_ts": "...", "end_ts": "...", "windows": 4,
        "mean_s": 90.0, "median_s": 90.0, "max_s": 90.0,
        "histogram": {"<1m": 0, "1-5m": 4, "5-15m": 0, "15-30m": 0, ">30m": 0}
      },
      "B": {
        "awake_s": 3600.0, "duration_s": 7200, "fraction_pct": 50.0,
        "start_ts": "...", "end_ts": "...", "windows": 1,
        "mean_s": 3600.0, "median_s": 3600.0, "max_s": 3600.0,
        "histogram": {"<1m": 0, "1-5m": 0, "5-15m": 0, "15-30m": 0, ">30m": 1}
      },
      "A2": {
        "awake_s": 360.0, "duration_s": 7200, "fraction_pct": 5.0,
        "start_ts": "...", "end_ts": "...", "windows": 4,
        "mean_s": 90.0, "median_s": 90.0, "max_s": 90.0,
        "histogram": {"<1m": 0, "1-5m": 4, "5-15m": 0, "15-30m": 0, ">30m": 0}
      }
    }
  },
  "observe_evidence": [],
  "annotations": {
    "stall_plateaus": [],
    "cliff_events": [],
    "offline_start_ts": null,
    "death_estimate_ts": null,
    "death_window": null
  },
  "reasons": ["end-window P1/P2 pass; P3 pass (spec 4.3)"]
}
```

For an OBSERVE verdict, `run_class` is `OBSERVE`, `run_classes` starts with
`OBSERVE`, `p1`/`p2`/`p3` each read `{"status": "annulled"}`, the measured
values move to `p1_measured`/`p2_measured`/`p3_measured`, and
`observe_evidence` is non-empty.

### 14.1 Revival-mode blocks (added 2026-12-20, v1.0.7)

The §9 invocation (§15) adds top-level `revival` and — in death mode — `death`.
In death mode `clock_check` is always `"not-evaluated"` and the `p2` row reads
`{"ok": null, "count": 0, "required": 2, "status": "not-evaluated"}`;

```json
{
  "revival": {
    "mode": "death",
    "level_pct": 2, "voltage_mv": 3556, "status": 2, "health": 2,
    "path": ".../battery-revived.txt"
  },
  "death": {
    "revival_level_pct": 2,
    "revival_voltage_mv": 3556,
    "band": "0-5",
    "classification": "FAIL-exhaustion",
    "survived_required_s": true,
    "duration_evidence_s": 188400.949,
    "terminal": {
      "tail_offset_s": 188400.936,
      "tail_level_pct": 0,
      "tail_wall_ts": "2026-12-20T19:29:49-0600",
      "shutdown_offset_s": 188400.944,
      "revival_start_offset_s": 188400.975,
      "revival_wall_ts": "2026-12-20T21:00:15-0600"
    }
  },
  "p1": {
    "ok": true, "status": "pass", "span_s": 188400.949,
    "required_s": 172800, "evidence": "revived-h2-realtime",
    "clock_check": "not-evaluated", "pull_ts": null
  },
  "annotations": {
    "death_window": ["2026-12-20T19:29:49-0600", "2026-12-20T21:00:15-0600"]
  }
}
```

`survived_required_s` is annotative (§5.1/§9.3): a dead device cannot PASS.
`history.termination` is `{shutdown_offset_s, sliced_at_s,
revival_start_offset_s, revival_wall_ts}` when the history carries control
records (revival mode slices the soak metrics at the SHUTDOWN boundary).

## 15. Gate invocation

A complete gate verdict is produced with the CSV, H1, H2 and the sidecar
directory:

```sh
python3 tests/soak/soak_analyze.py \
    --csv <run>/charging-phase.csv \
    --csv <run>/end-window.csv \
    --history <run>/batterystats-history.txt \
    --h2 <run>/batterystats-header.txt \
    --sidecar-dir <run>/sidecars \
    --run-id <run-id> \
    --out <run>/verdict.json
```

`--csv` is repeatable; pass the charging-phase and end-window files
separately (rows are merged and sorted by `ts_epoch`), or use one combined v2
file. At least the charging-phase rows are required for v2 A-START; an
end-window-only input is `INVALID-START-EVIDENCE`.

**Revival invocation (added 2026-12-20, v1.0.7)** — the §9 evaluation, with
the revival battery dump and the mode flag:

```sh
python3 tests/soak/soak_analyze.py \
    --csv <run>/charging-phase.csv \
    --csv <run>/post-recharge.csv \
    --history <run>/batterystats-history.txt \
    --h2 <run>/batterystats-header.txt \
    --revival <run>/battery-revived.txt --death-procedure \
    --sidecar-dir <run>/sidecars \
    --run-id <run-id> \
    --out <run>/verdict.json
```

`--death-procedure` when the device was dead at first post-stop contact;
`--late-contact` when it was alive and answered only after plug-in (§9.5).
The two are mutually exclusive and each requires `--revival` and `--history`;
`--revival` without a mode flag is a CLI error (exit 1).

The sidecar directory must contain `run-header.json` (with `t0_unplug_ts`) and
the per-pull `<ts_epoch>.txt` files. Exit codes: `0` verdict produced, `2`
`REDACT_REQUIRED`, `1` unreadable input or invalid CLI use.

**Before committing the end-window artifacts**, sanitize H1 and the sidecars:
alias non-framework package tokens to `<app-N>` and per-app uids (`u0aNN`) to
`<uid-N>`, then re-run the analyzer. The `app_id` lint (exit `2`,
`REDACT_REQUIRED`) is the gate; a dirty artifact must not be committed (§4.4).

## 16. References

- `.specs/bob-v1.0.6-power-soak-spec.md` — §4 (start state, logging, numerics,
  diagnostic), §5 (tripwires, non-response, R-INSTR/OBSERVE), §11 (2026-12-18
  addendum).
- `.specs/bob-v1.0.7-run2-tooling-spec.md` — the v1.0.7 tooling-repair design
  (defects, ADRs, the §9 coding, milestones) (amended 2026-12-20, v1.0.7).
- `tests/soak/soak_analyze.py` — analyzer, CLI, JSON keys, privacy lint;
  `tests/soak/pull_v2.py` — the canonical sampler; `tests/soak/test_pull_v2.py`
  — the sampler grammar pins.
- `tests/soak/test_soak_analyze.py` and `tests/soak/fixtures/` — regression
  pins, including run 1, OBSERVE, EXP-S1 and history-channel fixtures, and the
  v1.0.7 death/late-contact fixture packs.
- `docs/releases/v1.0.6.md` and `docs/releases/v1.0.7.md` — release notes for
  the tooling-only deltas.
- `docs/validation/q5-soak-samples-run1-2026-12-16.csv` and
  `docs/validation/v1.0.5-soak-run1-2026-12-16.json` — run-1 evidence and the
  withdrawn `/proc/uptime` claim.
- `docs/validation/v1.0.5-soak-run2-2026-12-20.md` and the
  `v1.0.5-soak-run2-2026-12-20-*` artifacts — run-2 evidence under the
  v1.0.7 radio-down classification.
