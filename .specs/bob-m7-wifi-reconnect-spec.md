# Bob Spec — m7: Automatic Wi-Fi rejoin after visiting another saved network

> Author: Bob (architecture). Release target: **v1.0.4** — system-image change only
> (no kernel delta; kernel profile stays **d47**, stable MAC preserved).
> Input: `.specs/hermes-brief-v1.0.4-wifi-reconnect.md` (Hera), device snapshot
> `~/projects/diagnostics/2026-12-15/morning-072109`, disassembled shipped
> `framework/wifi-service.jar` smali (`~/.hermes/cache/scratch/wifi-smali/...`), repo.
> Implementer: Forge (cheap model — exact files/symbols/anchors spelled out below;
> the helper script and init hook are given verbatim).
> Validator: Karen (§7 is your starting baseline). Flash + device execution: Hera (§6).
> Privacy rule for this workstream: never copy the owner's SSIDs, BSSIDs or MAC
> addresses into any artifact; they are "the home network" and "the second network".

---

## Executive summary

The Q5 does not rejoin a saved Wi-Fi network after the owner has ever selected a
*different* saved network. Three confirmations are now established at method level
(§1); they change two of the brief's hypotheses:

1. **The disable side effect (confirmed exactly as briefed).** Selecting a network
   with `disableOthers=true` writes the legacy per-network flag
   (`WifiConfiguration.status = STATUS_DISABLED`) on every other saved network via
   `WifiConfigStore.selectNetwork → markAllNetworksDisabledExcept`, and the
   supplicant's own `SELECT_NETWORK` semantics daemon-disables them
   (the 18:25:56 native history shows `SELECT_NETWORK 1` + `RECONNECT` and **no**
   `DISABLE_NETWORK` at all). Nothing ever re-enables them: the only other writer
   of the legacy flag, `WifiConfigManager.updateStatus`, sets `ENABLED` only for a
   network that reaches `DetailedState.CONNECTED`.

2. **The chooser never sees scan data (NEW root fact).**
   `WifiQualifiedNetworkSelector.selectQualifiedNetwork` and everything upstream of
   it (`WifiConnectivityManager.handleScanResults`, the listener classes, the
   `com.android.server.wifi.scanner` package) contain **zero reads** of the legacy
   `WifiConfiguration.status` field (grep-verified, §1.2). The chooser's per-network
   gate is the *newer* `NetworkSelectionStatus.isNetworkEnabled()`, which was
   `NETWORK_SELECTION_ENABLED` for the home network all night — so the chooser
   "should" have nominated it. It never did because it was starved: over the
   14-day window the metrics counter shows **25,009** chooser invocations with an
   aggregate of **185** scan results
   (`dumpsys wifi`: `numScans=25009`, `numTotalScanResults=185`,
   `numConnectivityWatchdogPnoGood=605`, `PnoBad=0`). The starvation sits in
   `SupplicantWifiScannerImpl.pollLatestScanData()`, the only producer of
   results for the chooser path on this stack (§1.3). The same starvation makes the
   screen-off "PNO" scan report `results len = 0` at home: the PNO network list built
   by `WifiConfigManager.retrievePnoNetworkList()` is **not** filtered by the legacy
   flag (§1.3), so brief question 2 and question 1 share one cause — but that cause
   is *data delivery from the supplicant-backed scanner*, not the legacy flag.

3. **The proven remedy mechanism (confirmed on device, experiment C).** Re-enabling
   the daemon-side networks plus one explicit `RECONNECT` order made the supplicant
   associate in 5 s and complete IPv4 in 15 s, with the framework accepting the
   connection through the normal path (`NETWORK_CONNECTION_EVENT` sets
   `mLastNetworkId`, IP provisioning runs, `updateStatus(..., CONNECTED)` even heals
   the legacy flag to `ENABLED` for the connected network — §1.4). Bookkeeping is
   correct across a later disconnect (watchdog armed, scan policy re-evaluated).

**Decision (ADR-m7-FIX):** ship a bounded, framework-aware userspace rejoin helper
(new init service + shell script) that repairs the daemon-side disable drift and
issues a bounded, gated `RECONNECT` when a framework-enabled saved network is in
range. Do **not** patch `wifi-service.jar` in this milestone: the chooser-starvation
hypothesis within `SupplicantWifiScannerImpl` has one unproved link (the
`tsf`/timestamp gate — measurable on device in two minutes, §8/O2), and smali surgery
on a backported framework on the legacy vendor stack has a blast radius
(disassemble → patch → reassemble → flash) wholly out of proportion to the userspace
remedy whose exact mechanism experiments A–D already proved. The jar patch is
specified as a deferred ADR with revisit criteria (§2.3, §8/O1–O3).

Files change: **2 new + 1 edited**, all in the system-image build path; no kernel,
no framework, no existing script modified (§4).

---

## 0. Scope and invariants

One workstream: automatic rejoin of saved networks after the legacy-disable side
effect, without regressing anything that currently works.

Non-regression invariants (carried from m5/m6, still in force; cited throughout):

| # | Surface to preserve | Prior evidence |
|---|---------------------|----------------|
| I1 | Touch (mtk-tpd/GSL, event3) + bezel Home (mtk-tpd-kpd, event4) + Home shortcuts | D37/D39 user-confirmed |
| I2 | Speaker playback, headphone/speaker switching, unplug-pause/resume | D36 user-confirmed |
| I3 | FM tuner via Lineage FMRadio | user-confirmed |
| I4 | Voice recorder capture/playback | user-confirmed |
| I5 | USB MTP+ADB (D42-R2 ramdisk functions) | verified |
| I6 | Wi-Fi networking (ping, HTTPS) | verified |
| I7 | Media playback (H.264 hw decode) | verified |
| I8/I9 | Volume keys incl. screen-off during playback (D45) | verified m5/v1.0.1 |
| I10 | Power key sleep/wake cycles | daily use |
| I11 | Bluetooth controller ON/OFF toggle | verified |
| I12 | D46 WLAN ISR window (20 ms) + all wakelock names | v1.0.1 soak |
| I13 | NVRAM / calibration / eFUSE / protected partitions — never written | Eric's lock |
| I14 | **D47 stable MAC** (`02:30:03:a1:05:60`-family from boot eMMC CID/PSN) | m6 validated |
| I15 | Manual Wi-Fi UX: tapping a network in Settings connects immediately (framework's own `SELECT_NETWORK`+`RECONNECT` path) | observed 17:15/18:25 |
| I16 | Existing v1.0.1 startup helper `q5-wifi-reconnect.sh` behavior at boot | brief A6 |
| I17 | `wifi_sleep_policy=2`, `STA_AUTOCONNECT 0` at every daemon start, `SCAN_INTERVAL 15` | device evidence |

New invariants this milestone adds (these are the helper's own contract):

| # | Invariant |
|---|-----------|
| V1 | The helper never issues `DISABLE_NETWORK`, `REMOVE_NETWORK`, `SAVE_CONFIG`, `SELECT_NETWORK`, `SET_NETWORK` or any wpa_supplicant command that mutates credentials. |
| V2 | The helper never re-enables a network the framework's *newer* selection status marks disabled (permanently or temporarily), and never touches supplicant `[TEMP-DISABLED]` networks. |
| V3 | The helper holds no wake lock and adds no wake sources; it stalls naturally in suspend and resumes on any wake. |
| V4 | `STA_AUTOCONNECT` stays 0; the helper never touches it. |
| V5 | While `wpa_state != DISCONNECTED` the helper issues no commands at all. |

---

## 1. Verification result (confirmed against smali and the device snapshot — no re-diagnosis)

### 1.1 The legacy-disable mutation — CONFIRMED, symbol-level

User selection of a network with `disableOthers=true` runs:

- `WifiConfigManager.enableNetwork(config, true, uid)` (smali line 7716) →
  `selectNetworkWithoutBroadcast(netId)` (smali 13488) →
  `WifiConfigStore.selectNetwork(config, allConfigs)` (WifiConfigStore.smali 5503):
  1. `mWifiNative.selectNetwork(netId)` — issues supplicant `SELECT_NETWORK <id>`
     (native history 12-14 18:25:56.927). In wpa_supplicant, `select_network`
     marks every *other* network `disabled=1` **inside the daemon** (standard
     supplicant semantics; the device log shows no `DISABLE_NETWORK` command
     anywhere in the two-week native history — `grep DISABLE_NETWORK dumpsys-wifi.txt`
     is empty — so this is where the daemon flag came from).
  2. `config.status = 2` (`STATUS_CURRENT`) for the selected network, then
  3. `markAllNetworksDisabledExcept(netId, allConfigs)` (WifiConfigStore.smali 1083):
     sets `status = 1` (`STATUS_DISABLED`) on every other WifiConfiguration that is
     not already `STATUS_DISABLED`. This is the framework's legacy-flag mutation.
- `SAVE_CONFIG` persists the supplicant's `disabled=1` flags into
  `wpa_supplicant.conf`, so the daemon-side disable survives daemon restarts and
  is re-imported into the framework on every load.

Re-enable writers of the legacy flag — exhaustive: `WifiConfigManager.updateStatus`
(smtp 14821): on `DetailedState` case 1 (CONNECTED) sets `status=0 (ENABLED)`;
on DISCONNECTED only translates ENABLED→CURRENT(2). **No path clears a DISABLED
value** — brief A9 confirmed verbatim. The 07:21 dump state (network 0 = the home
network `- DSBLE` with `NetworkSelectionStatus NETWORK_SELECTION_ENABLED`, supplicant
`list_networks` `[DISABLED]`) is exactly the stale outcome of the 18:25:56 event.

### 1.2 Brief question 1 — why the chooser nominates nothing

**Code answer: the legacy flag is not the reason; the chooser never gets scan data.**

Filter chain of `WifiQualifiedNetworkSelector.selectQualifiedNetwork(ZZLjava/util/List;ZZZZ)`
(smali 3275–5460), enumerated in order:

1. Empty-list early exit: `needQualifiedNetworkSelection(ZZZZ)` (smali 1068–1280)
   returns false if `mScanDetails.size() == 0` ("empty scan result"), during link
   debouncing, when `skipQualifiedNetworkSelectionForAutoConnect` is set, or when
   neither connected nor disconnected. (Disconnected + not transient → true.)
2. Per `ScanDetail`: skip no-SSID; skip if `WifiConfigManager.isBssidBlacklisted`
   or `isBssidDisabled` (BSSID blacklist, logcat `… is in blacklist.` — **zero hits
   in two weeks of logcat**); skip if RSSI below `mThresholdMinimumRssi24/5`
   (home was -54/-64 dBm — far above).
3. Config match: `WifiConfigManager.updateSavedNetworkWithNewScanDetail` →
   `getSavedNetworkFromScanDetail` (smali 14693) — pure SSID + encryption-family
   match; **no status flag checked**.
4. Per matched config (smali 4363–4623): `NetworkSelectionStatus.setSeenInLast…(true)`;
   skip unless `NetworkSelectionStatus.isNetworkEnabled()` (**newer** flag — home was
   `NETWORK_SELECTION_ENABLED`); skip pinned-BSSID mismatch; `useExternalScores` fork;
   else `calculateBssidScore` (smali 1689–2219 — pure RSSI/band/award arithmetic, no
   status checks) and track `currentHighestScore`.
5. Tail (smali 4728–5460): connectChoice chain chasing, external/carrier evaluators,
   `is already the best choice`, return best candidate.

`grep` for `Landroid/net/wifi/WifiConfiguration;->status:I` over
`WifiQualifiedNetworkSelector.smali`, all `WifiConnectivityManager*.smali`, and the
entire `com/android/server/wifi/scanner/` package: **zero hits**. The legacy flag is
invisible to the modern chooser path. Brief candidates disposition:

| Brief candidate | Verdict | Evidence |
|-----------------|---------|----------|
| last-user-selection branch | Not the blocker | only a score award (`calculateBssidScore` smali 1808–1903) and the connectChoice tail; no veto on home |
| "connected or connecting" early exit | Not the blocker | device was in `DisconnectedState`; SUPPLICANT_STATE records cycle SCANNING/DISCONNECTED (snapshot rec[0..N]) |
| BSSID blacklist | Not the blocker | zero `is in blacklist` logcat lines; zero connection attempts all night (nothing blacklists BSSIDs) |
| a store method consulting the legacy flag | Not the blocker | `getSavedNetworkFromScanDetail`/`updateSavedNetworkWithNewScanDetail` have no status read |

**What actually starves the chooser.** All chooser-bound scan data on this ROM flows
through `SupplicantWifiScannerImpl` (the supplicant-backed `WifiScanner`
implementation; confirmed on device by `AlarmManager: Unrecognized alarm listener
com.android.server.wifi.scanner.SupplicantWifiScannerImpl$2/3…` warnings). The
listeners accumulate results exclusively from `onFullResult(ScanResult)`
(`WifiConnectivityManager$AllSingleScanListener.onFullResult` smali 127–217 appends to
`mScanDetails`; `$PeriodicScanListener` identical; `$SingleScanListener`'s and
`$PnoScanListener`'s `onFullResult` are **empty stubs**). The only producer of
`onFullScanResult` for single scans is `SupplicantWifiScannerImpl.pollLatestScanData()`
(smali 555–1276), which polls `WifiNative.getScanResults()` (supplicant `BSS <range>`
parsing) and reports only entries passing:

```java
if (timestamp_ms > mLastScanSettings.startTime) { … singleScanResults.add(result) … }
```

where `timestamp` is the supplicant `BSS tsf=` field copied verbatim into
`ScanResult.timestamp` (`WifiNative.getScanResults`, smali 5074+; `ScanDetail`
constructor/updateResults smali 795) and `startTime` is `Clock.elapsedRealtime()` at
scan start (smali 1331/1654/1962). If this vendor stack reports `tsf=0` or a
non-boot-relative value, **every** entry is dropped and every downstream consumer sees
an empty batch — matching `numTotalScanResults=185` against `numScans=25009`
(99.3 % of chooser invocations had zero usable results) and matching the entire
14-night failure pattern (brief: "no `connectToNetwork` entry, zero connection
attempts ever rate limited"). The unproved link is the actual `tsf` value on this
unit; it is measurable on the device in one command (§8/O2) and is the acceptance
criterion for the deferred jar patch (§2.3).

Corrections the brief therefore needs (§10 tracks them):
- The legacy `WifiConfiguration.status` flag is a **real but separate** defect
  (daemon-side disable + never re-enabled), not the chooser's reason.
- The chooser was not "declining to nominate" — it was **starved of input**.

### 1.3 Brief question 2 — why the disconnected PNO scan reports zero at home

`WifiConnectivityManager.startDisconnectedPnoScan` (smali 2093–2227) builds
`pnoSettings.networkList` from
`WifiConfigManager.retrieveDisconnectedPnoNetworkList()` → private
`retrievePnoNetworkList(sDisconnectedPnoListComparator)` (WifiConfigManager smali
5589): it builds the list from **all** configured networks of the current user and
removes only networks whose **newer** status
`NetworkSelectionStatus.isNetworkPermanentlyDisabled()`; the
`PnoListComparator` ranks ENABLED(3) > TEMPORARY(2) > PERMANENT(1), again on the
newer status only. **No legacy-flag read.** With both saved networks at
`NETWORK_SELECTION_ENABLED` (07:21 dump), the PNO list contained both SSIDs. (Had it
been empty, the log would say `No saved network for starting disconnected PNO.` —
that line never appears; instead `PnoScanListener onSuccess` follows each arming.)

Therefore the `results len = 0` at home is not a list filter. Two further facts
apply: (a) on this stack PNO is delivered by the *same* `SupplicantWifiScannerImpl`
(`WifiPnoScanStateMachine` exists; `SupplicantWifiScannerImpl` has
`startHwPnoScan`/`isHwPnoSupported` but the 30 s cadence with AlarmManager wakeups
matches the software emulation path), whose `hwPnoScanResults` come from the same
`pollLatestScanData` production line as §1.2 — the starvation starves PNO identically;
(b) experiments A+B show the daemon side is separately not self-recovering
(`STA_AUTOCONNECT 0`, and even `sta_autoconnect 1` did not connect within 2 minutes).
Questions 1 and 2 thus share one cause at the data-delivery layer, **not** at the
legacy flag. Either way the PNO channel has delivered exactly zero events of value in
14 nights and must be treated as non-functional for this design.

### 1.4 Brief question 3 — framework bookkeeping after a daemon-initiated connect

Code chain (each step verified):

1. `WifiMonitor NETWORK_CONNECTION_EVENT = 0x24003`
   (WifiMonitor.smali 118) → `WifiStateMachine$ConnectModeState` handler
   (smali sswitch_1b62): sets `mLastNetworkId = msg.arg1`, `mLastBssid`,
   `mWifiInfo.setBSSID/setNetworkId`, calls
   `mWifiQualifiedNetworkSelector.enableBssidForQualityNetworkSelection(bssid, true)`
   and transitions into the L2/IP acquisition state (`-get45`).
2. IP provisioning completes → handler containing smali 9543:
   `setNetworkDetailedState(CONNECTED)` and
   `mWifiConfigManager.updateStatus(mLastNetworkId, CONNECTED)` → legacy flag of the
   connected network becomes `ENABLED` (**self-healing of §1.1 for the network that
   actually connects**).
3. `WifiConnectivityManager.handleConnectionStateChanged(CONNECTED)` (smali 3020):
   stops scans (`startConnectivityScan`), state machine records.
4. Later disconnect → `SUP_DISCONNECTION_EVENT 0x24002` → the disconnect handler
   (smali ~7400): `updateStatus(mLastNetworkId, DISCONNECTED)`,
   `mLastNetworkId=-1`, NetworkAgent teardown;
   `handleConnectionStateChanged(DISCONNECTED)`: clears `mLastConnectionAttemptBssid`,
   arms the 20-minute watchdog, re-evaluates scan mode. `WifiConfigManager` failure
   counters are only touched by explicit failure events
   (`handleIpConfigurationLost` → `updateNetworkSelectionStatus(netId, 4)` with
   threshold 5 / timeout 5 min from clinit arrays §1.6) — none fire on a clean roam
   away.

Experiment C on the device confirmed the whole empirical half: NetworkAgent WIFI
CONNECTED, DHCP address, router visibility, name resolution, external ping. The
remaining formal check (helper-driven connect → later disconnect → return →
automatic rejoin *again*) is device gate **M-3** (§6, §7); code-side there is no
mechanism that would corrupt bookkeeping: the daemon events feed exactly the same
`WifiMonitor` pipeline as framework-driven connects.

### 1.5 Constants the design interacts with (all from smali)

| Constant | Value | Source |
|----------|-------|--------|
| framework connection-attempt rate limit | max 6 per 240,000 ms window; **screen-off only** (`if (!mScreenOn && shouldSkipConnectionAttempt())`) | `WifiConnectivityManager.shouldSkipConnectionAttempt` smali 1857; 0x3a980 at 1898 |
| watchdog after disconnect | one forced single scan every 20 min (`WATCHDOG_INTERVAL_MS` cadence in device log) | `handleConnectionStateChanged`/`watchdogHandler` smali 2725 |
| periodic screen-on scans | 20 s backing off to 160 s (`mPeriodicSingleScanInterval`, cap 0x27100) | `startPeriodicSingleScan` smali 2279 |
| disconnected-PNO cadence | `periodInMs = 20000` (0x4e20) requested; device observed ~30 s | `startDisconnectedPnoScan` smali 2204 |
| `STA_AUTOCONNECT 0` + `SCAN_INTERVAL 15` at every daemon start | unconditional | `WifiStateMachine$SupplicantStartedState` enter (smali 142 enableAutoConnect(false), 147 checkAndSetAutoConnection), native history 17:15:50 |
| `wifi_sleep_policy=2` → Wi-Fi never turned off at screen-off | policy honored by `WifiController.shouldWifiStayAwake` | brief A7; device `settings get` value 2 |

### 1.6 Failure-policy arrays (clinit, mapped by index)

`WifiConfigManager.<clinit>` (smali 788–816):

```
NETWORK_SELECTION_DISABLE_THRESHOLD = [ -1, 1, 5, 5, 5, 5, 6, 1, 1, 1 ]
NETWORK_SELECTION_DISABLE_TIMEOUT   = [ MAX, 15, 5, 5, 5, 5, MAX, MAX, MAX, MAX ]   (minutes)
```

Index = `NetworkSelectionStatus` disable reason; `updateNetworkSelectionStatus(netId,
reason)` increments the reason counter and, at threshold, `updateNetworkStatus` calls
`disableNetworkNative` (daemon `DISABLE_NETWORK`) and sets the newer status
TEMPORARY_DISABLED with `disableTime`; `tryEnableQualifiedNetwork` (smali 5916)
re-enables after the timeout (reason<6) — the framework's own recovery path, which
the helper must respect (V2) and never race.

---

## 2. Decision 1 — framework patch vs userspace measure (ADR-m7-FIX)

### Options evaluated

| Opt | Mechanism | Verdict |
|-----|-----------|---------|
| F1 | **smali-patch `wifi-service.jar`**: in `SupplicantWifiScannerImpl.pollLatestScanData`, treat `tsf==0`/non-monotonic `ScanResult.timestamp` as fresh (accept the entry) — restores the whole modern chooser + PNO data path | **DEFERRED** — pending O2 device probe (§8). Root-cause-correct for §1.2/§1.3, but the `tsf=0` hypothesis has one unproved link, and this is binary surgery on a backported framework class |
| F2 | **smali-patch `wifi-service.jar`**: stop the disable-others mutation — either neutralize `WifiConfigStore.markAllNetworksDisabledExcept` or re-enable all framework-enabled networks on disconnect in `WifiStateMachine$DisconnectedState`/`handleConnectionStateChanged(DISCONNECTED)` | **DEFERRED** — fixes §1.1 permanently but is *sufficient only with F1*: with the chooser starved, an all-enabled daemon + `STA_AUTOCONNECT 0` still connects to nothing |
| U1 | **Bounded userspace rejoin helper**: init service + shell script that (a) re-enables daemon `[DISABLED]` networks the framework's newer status marks enabled, and (b) issues one gated `RECONNECT`; experiment-C mechanism, bounded §3 | **CHOSEN** — ships now as the sole m7 change |
| H1 | U1 now + F1/F2 same release | Rejected for m7 — doubles validation surface; the jar patch needs evidence U1 does not depend on |

### ADR-m7-FIX

- **Decision:** U1 (userspace helper) in m7; F1 deferred behind two-minute device
  probe O2; F2 deferred as optional companion to F1.
- **Advantages:** mechanism already proven end-to-end on the target build
  (experiments A–D); zero binary edits to any shipped component; fail-closed at
  every gate; live kill-switch and one-file rollback (§6.5); independent of which
  precise sub-cause starves the chooser (uses the legacy control path that is
  demonstrably healthy); subsumes the startup window after the existing helper's
  60 s coverage without touching it (I16).
- **Disadvantages / tradeoffs:** does not repair the modern chooser path (on this
  ROM it has never functioned — nothing that worked is regressed, §0 rule);
  association among multiple enabled networks follows supplicant priority/signal,
  not the framework scorer (documented behavior change, §3.6 — matches upstream
  Android 8.0+, where disableOthers semantics were removed for exactly this reason);
  helper is asleep during suspend, so absolute worst-case rejoin latency is one
  framework-watchdog wake period (~20 min) in total stillness — typical case is the
  next wake event, and `wifi_sleep_policy=2` keeps the supplicant scanning so the
  first post-return tick sees a warm BSS cache.
- **Consequences:** F1/F2 stay as the documented m8 candidate; O2's result decides.
- **Revisit criteria:** O2 probe shows `tsf` sane → reassess whether a different
  starvation cause exists before writing F1; U1 device validation shows a gap
  (e.g., §6 M-2 failure) that traces to framework state the helper cannot see →
  promote F1+F2.

---

## 3. The userspace measure — exact behavior contract (normative)

The helper is a POSIX `/system/bin/sh` script (`q5-wifi-rejoin.sh`, verbatim §4.1)
running as a resident init service (`q5-wifi-rejoin`, §4.2) while the station-mode
supplicant is up. All bounds are compile-time constants; grep gates in §5 assert
them.

### 3.1 Trigger and lifecycle

- Started by init on `init.svc.wpa_supplicant=running` **or**
  `init.svc.p2p_supplicant=running` (whichever hosts wlan0); stopped when both go
  down. Follows the existing `build/q5-wifi-address.rc` pattern byte-for-byte in
  style.
- First 75 s after supplicant start are owned by the existing v1.0.1 startup helper
  (I16); the rejoin helper idles through that window.
- Kill-switch: existence of `/data/misc/wifi/q5-wifi-rejoin.off` → clean stop at the
  next tick (live rollback without reflashing, §6.5).
- Loop cadence TICK = 20 s of CPU time. During suspend the process deschedules; the
  loop uses wall-clock (`date +%s`) so no catch-up burst occurs after a long sleep
  (attempt timestamps age out naturally).

### 3.2 Per-tick decision procedure (exact order; any "no" exits the tick silently)

1. supplicant reachable (`wpa_cli -i wlan0 status` succeeds) and
   `wpa_state=DISCONNECTED` exactly (V5: not SCANNING/ASSOCIATING/ASSOCIATED/
   4WAY/GROUP/CONNECTING/COMPLETED/DORMANT/INACTIVE).
2. WPS guard: `wpa_cli wps_get_status` does not contain `PBC Status: Active`
   (mirrors the startup helper's WPS respect).
3. Enumerate daemon networks (`wpa_cli -i wlan0 list_networks`). For each id with
   flags containing `DISABLED` but not `TEMP-DISABLED`: consult the framework's
   newer selection status once per tick via `dumpsys wifi` (parse the `Configured
   networks` section: blocks `[- DSBLE ]ID: N SSID: …` each followed by
   ` NetworkSelectionStatus NETWORK_SELECTION_*`). **Only** ids whose status is
   `NETWORK_SELECTION_ENABLED` are re-enabled with `enable_network <id>` (V2). If
   `dumpsys` fails or the parse finds no block for the id → skip that id this tick
   (fail-closed; do not guess).
4. Compute the *eligible set*: daemon-enabled ids (not DISABLED, not TEMP-DISABLED),
   filtered to personal-security profiles (`key_mgmt` not containing
   EAP/IEEE8021X/WPS — same conservatism as the startup helper; enterprise networks
   are left entirely alone).
5. In-range gate: at least one eligible network's SSID appears in the supplicant's
   current BSS cache (`wpa_cli scan_results` SSID column), or the network has
   `scan_ssid=1` (hidden network — `get_network <id> scan_ssid`). The BSS cache is
   warm: the framework's own scans (PNO-emulation ~30 s, watchdog 20 min, screen-on
   periodic) populate it all night per the brief and the snapshot.
6. Bounds: count helper-issued `RECONNECT` orders in a rolling 240 s wall-clock
   window persisted in `/data/misc/wifi/q5-wifi-rejoin.state` (one epoch line per
   order, pruned each tick; a few dozen bytes of writes, only on attempts).
   Order allowed iff: ≥60 s since last order **and** <3 orders in window.
   On hitting the window cap: cooldown — no orders until the window drains
   (≤240 s) — then resume. After 3 consecutive orders that did not reach
   `wpa_state=COMPLETED` within 30 s of each: back off 600 s. All counters reset on
   any observed `COMPLETED` state.
7. Exactly one order: `wpa_cli -i wlan0 reconnect`. (Not `reassociate`, which needs
   a current network and is a no-op here — brief A6; not daemon autoconnect —
   V4.) Then log: `log -p i -t Q5WiFi 'rejoin: enabled <n> networks, reconnect issued'`
   (counts only, never SSIDs/BSSIDs).

### 3.3 Interaction with the framework's own limits

- The framework's 6-per-240 s rate limit (`shouldSkipConnectionAttempt`, §1.5)
  counts only `WifiConnectivityManager.connectToNetwork` calls — the helper's orders
  do not feed it, and the helper's own cap (3/240 s + 600-s backoff) is strictly
  tighter, so the two never compound into a storm.
- Framework temporary disables (failure counters, §1.6) are honored by V2 via the
  newer-status read; supplicant-side `[TEMP-DISABLED]` (failed auth etc.) is honored
  directly. The helper thus never fights either policy engine; the framework's own
  `tryEnableQualifiedNetwork` remains the owner of timeout-driven re-enables.
- A user `disableNetwork` (permanent disable in newer status) is honored the same
  way; a user *forget* removes the network from the daemon list entirely — nothing
  for the helper to touch.

### 3.4 Screen off and deep sleep

No wakelock (V3). Screen-off behavior identical to screen-on. In suspend the loop
freezes; wake sources on this build that will resume it include any alarm (the
framework's scheduler/scan alarms and 20-min watchdog are RTC-backed), key events,
and supplicant/driver events. Acceptance: rejoin happens (a) typically within ~30 s
of returning to range with any wake event, (b) worst case one watchdog period when
fully suspended; this is accepted because today's behavior is *never*, and the
overnight-absence symptom is eliminated at the first wake event.

### 3.5 STA_AUTOCONNECT

Left at 0 (V4). Experiment B proved autoconnect-1 is not a sufficient remedy on
this stack (daemon stayed disconnected ≥2 min, scanned only after 60 s), and
enabling it would fight the framework's documented authority model (it reissues
`enableAutoConnect(false)` at every supplicant start, `SupplicantStartedState.enter`
smali 142).

### 3.6 Consequence on multi-network environments (documented)

Once the daemon side is healthy, arriving in range of any framework-enabled saved
network triggers one bounded `RECONNECT` and the supplicant picks the best
enabled+visible network — i.e., the device will now auto-join the *second* network
when returning to it too, which is the desired outcome (and Android-8+ semantics).
The user's explicit tap always still wins immediately (I15), because the helper never
acts while connected or connecting (V5) and the framework's own
`SELECT_NETWORK`+`RECONNECT` runs first.

---

## 4. Implementation specification (Forge: implement EXACTLY this)

### 4.1 New file `build/q5-wifi-rejoin.sh` (installed as `/etc/q5-wifi-rejoin.sh`)

Copy verbatim. Comment block is part of the artifact (§5 gate 4 greps it).

```sh
#!/system/bin/sh
# Q5 Wi-Fi rejoin helper (m7 / v1.0.4). Repairs the daemon-side "disabled" drift
# left by the framework's select-network side effect (WifiConfigStore
# .selectNetwork -> markAllNetworksDisabledExcept plus supplicant SELECT_NETWORK
# semantics) and issues one bounded, gated RECONNECT while disconnected.
#
# Contract (.specs/bob-m7-wifi-reconnect-spec.md §3, invariants V1..V5):
#  - acts only while wpa_state=DISCONNECTED;
#  - re-enables ONLY daemon networks flagged [DISABLED] whose framework
#    NetworkSelectionStatus is NETWORK_SELECTION_ENABLED; never [TEMP-DISABLED];
#  - never issues save_config/select_network/set_network/disable_network/
#    remove_network; never touches STA_AUTOCONNECT; never holds a wakelock;
#  - at most 1 reconnect per 60 s, 3 per rolling 240 s, plus 600 s backoff after
#    3 consecutive orders that did not reach COMPLETED.
set -eu

iface=wlan0
off_file=/data/misc/wifi/q5-wifi-rejoin.off
state_file=/data/misc/wifi/q5-wifi-rejoin.state
tick=20
min_gap=60
win=240
win_max=3
backoff=600
defer=75

say() { log -p i -t Q5WiFi "rejoin: $*"; }

active() {
    [ "$(getprop init.svc.p2p_supplicant)" = running ] ||
        [ "$(getprop init.svc.wpa_supplicant)" = running ]
}

supplicant_state() {
    wpa_cli -i "$iface" status 2>/dev/null | grep -m1 '^wpa_state=' | cut -d= -f2-
}

# Rolling-window accounting on wall clock (survives suspend correctly).
win_prune() {
    cutoff=$(( $(date +%s) - win ))
    [ -f "$state_file" ] || return 1
    tmp="$state_file.$$"
    while read -r t; do
        case "$t" in ''|*[!0-9]*) continue;; esac
        [ "$t" -gt "$cutoff" ] && printf '%s\n' "$t"
    done < "$state_file" > "$tmp" || true
    mv "$tmp" "$state_file"
}

win_count() {
    win_prune || { echo 0; return; }
    wc -l < "$state_file" | tr -d ' '
}

order_recorded() { printf '%s\n' "$(date +%s)" >> "$state_file" 2>/dev/null || true; }

# framework_enabled <id>: 0 iff the latest dumpsys snapshot shows this id with
# NetworkSelectionStatus NETWORK_SELECTION_ENABLED. Pure shell: awk is not a
# dependency we may assume on this vendor /system. Fails closed (1).
framework_enabled() {
    [ -n "$wcfg" ] || return 1
    printf '%s\n' "$wcfg" | while read -r line; do
        case "$line" in
        *"ID: "*" SSID: "*)
            idrest=${line#*ID: }
            cur=${idrest%% *}
            ;;
        *"NetworkSelectionStatus NETWORK_SELECTION_"*)
            sel=${line##*NETWORK_SELECTION_}
            if [ "$cur" = "$1" ] && [ "$sel" = "ENABLED" ]; then
                echo yes
                break
            fi
            cur=
            ;;
        esac
    done | grep -q yes
}

eligible_enabled_ids() {
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$flags" in *DISABLED*) continue;; esac
        auth=$(wpa_cli -i "$iface" get_network "$id" key_mgmt 2>/dev/null) || continue
        case "$auth" in *EAP*|*IEEE8021X*|*WPS*) continue;; esac
        printf '%s ' "$id"
    done <<EOF
$1
EOF
}

# in_range <ids> <list_networks>: 0 iff an eligible id is plausibly in range.
# A hidden network (scan_ssid=1) is always eligible. A completely empty BSS
# cache cannot disambiguate and is treated as in range (the supplicant scans
# ~every 15 s anyway; a bound on orders in §3.2.6 still applies). A populated
# cache without the SSID is strong evidence of out of range.
in_range() {
    bss=$(wpa_cli -i "$iface" scan_results 2>/dev/null) || bss=
    [ -n "$bss" ] || return 0
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case " $1 " in *" $id "*) :;; *) continue;; esac
        hid=$(wpa_cli -i "$iface" get_network "$id" scan_ssid 2>/dev/null) || hid=0
        [ "$hid" = "1" ] && return 0
        [ -n "$ssid" ] || continue
        printf '%s\n' "$bss" | grep -F "$(printf '\t')$ssid" >/dev/null 2>&1 && return 0
    done <<EOF
$2
EOF
    return 1
}

# Startup deference: the v1.0.1 helper owns the first <defer> seconds after the
# supplicant comes up (I16).
waited=0
while [ "$waited" -lt "$defer" ]; do
    active || exit 0
    sleep 5
    waited=$(( waited + 5 ))
done

cool_until=0
fail_streak=0
while active; do
    [ -e "$off_file" ] && { say 'kill-switch present; exiting'; exit 0; }
    state=$(supplicant_state) || state=
    if [ "$state" != "DISCONNECTED" ]; then
        [ "$state" = "COMPLETED" ] && fail_streak=0
        sleep "$tick"
        continue
    fi
    wps=$(wpa_cli -i "$iface" wps_get_status 2>/dev/null) || wps=
    case "$wps" in *'PBC Status: Active'*) sleep "$tick"; continue;; esac
    [ "$(date +%s)" -lt "$cool_until" ] && { sleep "$tick"; continue; }

    nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    [ -n "$nets" ] || { sleep "$tick"; continue; }

    # Repair the daemon disable drift for framework-enabled networks (V2).
    drift=$(printf '%s\n' "$nets" | while IFS="$(printf '\t')" read -r id s b f; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$f" in *TEMP-DISABLED*) continue;; esac
        case "$f" in *DISABLED*) printf '%s ' "$id";; esac
    done)
    drift=${drift% }
    enabled_n=0
    if [ -n "$drift" ]; then
        wcfg=$(dumpsys wifi 2>/dev/null) || wcfg=
        for id in $drift; do
            if framework_enabled "$id"; then
                wpa_cli -i "$iface" enable_network "$id" >/dev/null 2>&1 &&
                    enabled_n=$(( enabled_n + 1 ))
            fi
        done
        [ "$enabled_n" -gt 0 ] && say "re-enabled $enabled_n framework-enabled network(s)"
        nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    fi

    ids=$(eligible_enabled_ids "$nets") || ids=
    ids=${ids% }
    [ -n "$ids" ] || { sleep "$tick"; continue; }
    in_range "$ids" "$nets" || { sleep "$tick"; continue; }

    # Bounds (§3.2 step 6).
    last=0
    [ -f "$state_file" ] && last=$(win_prune; tail -n 1 "$state_file" 2>/dev/null) || last=0
    case "$last" in ''|*[!0-9]*) last=0;; esac
    now=$(date +%s)
    [ $(( now - last )) -lt "$min_gap" ] && { sleep "$tick"; continue; }
    [ "$(win_count)" -ge "$win_max" ] && { sleep "$tick"; continue; }

    order_recorded
    wpa_cli -i "$iface" reconnect >/dev/null 2>&1 || true
    say "reconnect issued (eligible set present in BSS cache)"

    # Outcome watch: 30 s to reach COMPLETED, else streak bookkeeping.
    watch=0; ok=0
    while [ "$watch" -lt 30 ]; do
        s=$(supplicant_state) || s=
        [ "$s" = "COMPLETED" ] && { ok=1; break; }
        sleep 3; watch=$(( watch + 3 ))
        active || { ok=1; break; }
    done
    if [ "$ok" = 1 ]; then
        fail_streak=0
    else
        fail_streak=$(( fail_streak + 1 ))
        [ "$fail_streak" -ge 3 ] && {
            cool_until=$(( $(date +%s) + backoff ))
            fail_streak=0
            say "no completion after 3 orders; backing off ${backoff}s"
        }
    fi
done
exit 0
```

### 4.2 New file `build/q5-wifi-rejoin.rc` (installed as `/etc/init/q5-wifi-rejoin.rc`)

```text
# m7 rejoin helper. Resident while the station-mode supplicant is up; never
# started at boot without Wi-Fi, never restarted into a sleep storm (init's
# default onrestart rate limit applies).
service q5-wifi-rejoin /system/bin/sh /system/etc/q5-wifi-rejoin.sh
    class main
    user root
    group root system wifi
    seclabel u:r:su:s0
    disabled
    oneshot

on property:init.svc.p2p_supplicant=running
    start q5-wifi-rejoin

on property:init.svc.wpa_supplicant=running
    start q5-wifi-rejoin

on property:init.svc.p2p_supplicant=stopped
    stop q5-wifi-rejoin

on property:init.svc.wpa_supplicant=stopped
    stop q5-wifi-rejoin
```

Rationale for `oneshot`+`disabled`+property triggers: `oneshot` means init runs
the script exactly once per trigger and never auto-restarts it on exit — the
script's own outer `while active` loop provides steady state; if the script ever
exits (crash, kill-switch, supplicant gone), the next supplicant `running`
property transition re-arms a fresh instance. This is deliberate fail-quiet and
matches the existing `q5-wifi-retry` service shape (`build/q5-wifi-address.rc`).

### 4.3 Edit `build/apply_system_defaults.py` (system-image builder)

Three minimal, additive edits:

1. In the existing wifi-script `put()` loop (currently lines 141–144, the
   `for name, remote in [('q5-wifi-address.sh', ...), ...]` list), append two
   tuples:
   ```python
      ('q5-wifi-rejoin.sh', '/etc/q5-wifi-rejoin.sh'),
      ('q5-wifi-rejoin.rc', '/etc/init/q5-wifi-rejoin.rc'),
   ```
   (the loop already labels `root:root 0644`, sets the
   `u:object_r:system_file:s0` selinux EA, verifies the sha256 round-trip, and
   records both in the build manifest — all reused unchanged).
2. Immediately after that loop, insert the §5 static gates block (§5.1).
3. **Nothing else in the builder changes** (branding, FM, media, SettingsProvider,
   property normalization, packaging all untouched). The release run uses
   `--release-version 1.0.4` on builder and packager as usual.

### 4.4 Files Forge must NOT touch in this milestone

- Kernel tree, `arch/arm/configs/q5_defconfig`, every `build/*kernel*` wrapper —
  no kernel work at all (d47 unchanged).
- `build/q5-wifi-address.sh`, `build/q5-wifi-address.rc`, `build/q5-wifi-reconnect.sh`,
  `build/test_wifi_reconnect.py`, `build/q5_runtime_defaults.py` — preserve (I16);
  the m6 §12 queued items (D43 userspace cleanup, `def_wifi_sleep_policy=0` baked
  default) ride the same system-image rebuild but are separate, already-specified
  entries — do not fold them into m7 without Hera's explicit go.
- Framework jars/APKs (no smali work — F1/F2 deferred), ramdisk, NVRAM (I13).
- Anything in preserve list D1–D47 (§0).

---

## 5. Build-time gates (m7 block inside apply_system_defaults.py — abort on failure)

### 5.1 Static gates (insert after the put() loop; all run on the output image)

1. Re-extract `/etc/q5-wifi-rejoin.sh` and `/etc/init/q5-wifi-rejoin.rc`; sha256
   equals the `build/` sources (already guaranteed by `put()`; assert via
   `changes` manifest keys present).
2. `sh -n`-equivalent syntax check on the host (`bash -n build/q5-wifi-rejoin.sh`)
   plus a device-shell compatibility lint: the script may use only constructs
   already proven by the shipped `q5-wifi-address.sh`/`q5-wifi-reconnect.sh`
   (POSIX `case`/`while`/`${var#..}`-family substitution, `getprop`, `wpa_cli`,
   `grep`, `cut`, `printf`, `wc`, `tail`, `date`, `mv`, `log`, `sleep`); it must
   NOT use `awk`, `sed`, arrays, `[[ ]]`, `local`, `let`, `<<<` (grep asserts).
   Also grep-assert the presence of `set -eu`, `q5-wifi-rejoin.off`, and the
   contract comment header `# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)`.
3. **Forbidden-command lint** (V1): script must NOT match
   `save_config|select_network|remove_network|disable_network|set_network|sta_autoconnect|SET STA_AUTOCONNECT|wpa_cli.*\bsave\b`
   (case-insensitive); and must match `enable_network` and `reconnect`.
4. **Bounds lint**: script contains `min_gap=60`, `win=240`, `win_max=3`,
   `backoff=600`, `defer=75`, `tick=20` exactly once each.
5. rc lint: rc contains `service q5-wifi-rejoin `, `oneshot`, the four property
   trigger lines; contains no `restart` directive.
6. Scope gate for the whole m7 delta: the builder's `changes` map for this release
   equals (previous release's map minus nothing) — i.e., assert explicitly:
   `set(changes) >= {'/etc/q5-wifi-rejoin.sh', '/etc/init/q5-wifi-rejoin.rc'}` and,
   for a pure-m7 rebuild, that no path outside the m6-established set plus these
   two appears. (When m6 §12 queued items ship in the same image, enumerate them in
   this assert explicitly by name — no silent additions.)
7. Manifest identity: builder's existing manifest JSON records both new files'
   sha256 (it does, via `put()`); package step (`build/90_package.sh`) unchanged.

### 5.2 Build invocation (Forge — builds images, never flashes)

Per `docs/BUILDING.md` §"official system build":
```
python3 build/apply_system_defaults.py --input <pinned donor v1.0.0 raw system> \
  --out out/system-q5gen7-v1.0.4.img --branding out/branding --gestures out/gestures \
  --fm out/fm --recorder out/recorder --media out/media --webview out/webview \
  --signin out/signin --settingsprovider out/settingsprovider/t2.apk \
  --release-version 1.0.4
bash build/90_package.sh ...   # matching d47 boot image (out/boot-d47.img)
# Hera flashes boot-d47 (stable MAC) + this system image via the TWRP path
```

---

## 6. Device validation gates (Hera — flash owner; Karen replays/extends, §7)

### 6.0 Pre-flash evidence capture (2 minutes; answers the last open question)

- **O2 probe:** `wpa_cli -i wlan0 bss id=<any>` (or `bss 0`) after a fresh scan;
  read the `tsf=` field. Record into the spec-addenda issue. If `tsf=0`/static →
  §1.2's starvation chain fully device-confirmed → F1 becomes writeable (m8).
- Also `dumpsys wifi | grep -n 'Configured networks'` block captured pre-flash as
  the failure-state baseline (already in morning-072109).

### 6.1 The reproduction test (primary acceptance)

On the flashed v1.0.4 device, reproduce the failure end-to-end:

1. Connect to the home network by selecting it; confirm IPv4.
2. Move out of range (or power off the home AP) until `wpa_cli status` shows
   DISCONNECTED (record time).
3. Join the second network via Settings selection; confirm IPv4.
4. Verify the failure state now exists as before: `dumpsys wifi` → home shows
   `- DSBLE`; `wpa_cli list_networks` → home id `[DISABLED]`; both newer statuses
   `NETWORK_SELECTION_ENABLED`.
5. Return to home range. **Do not touch the UI.** Screen may stay off.
6. PASS criteria (all):
   - within ≤120 s of any wake event (press power once if fully asleep),
     `wpa_cli status` = `wpa_state=COMPLETED` with `ip_address=…` on the home
     network — **zero taps**;
   - `dumpsys wifi` native command history shows helper-driven
     `ENABLE_NETWORK 0 → true` and `RECONNECT → true` after the framework's
     18:25-style `SELECT_NETWORK 1` (order matters);
   - `wpa_cli list_networks`: home no longer `[DISABLED]`;
   - router view (UniFi roster) shows the device present on the home SSID;
   - `logcat | grep Q5WiFi` contains only the helper's count-only lines
     (no SSIDs), incl. `re-enabled N framework-enabled network(s)` then
     `reconnect issued (…)`;
   - legacy flag self-heal: `dumpsys wifi` shows home's `- DSBLE` gone
     (`updateStatus(.., CONNECTED)` chain, §1.4.2).
7. Repeat once immediately (disconnect via out-of-range, return) — second rejoin
   must also be automatic (this exercises post-heal steady state).

### 6.2 Overnight soak

48 h normal use with the UniFi watcher: device present on the roster whenever in
range, including screen-off nights; no manual reconnect anywhere; helper
`Q5WiFi rejoin:` lines only in genuinely disconnected windows.

### 6.3 Bounds and non-interference audits

| Gate | Procedure | Pass |
|------|-----------|------|
| No-storm | Leave device 3 h with NO saved network in range (both APs off), adb over USB watching native history | zero `RECONNECT`/`ENABLE_NETWORK` lines in window (in-range gate) |
| Cap | With one saved network in range but forced to fail auth (wrong PSK on a scratch AP), watch native history | ≤3 `RECONNECT` in any 240 s; then ≥600 s silence; framework's newer status goes TEMP-disabled → helper stops touching it (V2 visible in dumpsys) |
| Wakelock | `dumpsys power` / batterystats before vs after 8 h idle | no wakelock attributable to `q5-wifi-rejoin`; drain within ±2 % of v1.0.3 baseline |
| Sleep | Overnight screen-off: helper resumes within ticks of wake events; no RTC churn added | kernel suspend stats unchanged vs baseline |
| STA_AUTOCONNECT | native history after every daemon start during soak | `STA_AUTOCONNECT 0` on each start; helper never sets it |
| Startup coexistence | 5× cold boot: startup helper exits ≤60 s post supplicant start, rejoin defers to 75 s | no duplicated effort in native history; boot-to-Wi-Fi time unchanged ±2 s |

### 6.4 Negative gates

- User/NetworkManager-initiated `disableNetwork` (if reachable on this build via
  settings/global or a test command): network must STAY disabled even after hours
  (helper skips any non-`NETWORK_SELECTION_ENABLED` status).
- Forget the second network via Settings: helper never resurrects it.
- Airplane-style radio stop (`svc wifi disable`): helper exits; restart on enable;
  first rejoin after enable is as in startup-window (I16 respected).
- Connected-state silence: while COMPLETED, helper issues zero commands across a
  10-min window (native history diff).

### 6.5 Rollback / revert criteria and mechanics

Revert immediately and permanently if any of: any preserve-list regression; helper
observed issuing >3 reconnect orders/240 s or re-enabling a network whose newer
status is not enabled; Wi-Fi toggle/boot regressions.

Mechanics, in order of preference:
1. **Live, no reflash:** `adb shell touch /data/misc/wifi/q5-wifi-rejoin.off` +
   `adb shell stop q5-wifi-rejoin` → helper stops at next tick (≤20 s); state
   file may remain.
2. **Image-level:** reflash the v1.0.3 system image (helper files absent); boot
   image unchanged. To roll forward again, reflashing v1.0.4 with the sentinel
   deleted restores function.
3. The state file `/data/misc/wifi/q5-wifi-rejoin.state` is regenerated; never
   needs cleanup.

---

## 7. Validation specification (Karen baseline — expand freely)

### 7.1 Functional requirements the build must meet

- FR1: after visiting a second saved network, returning in range rejoins the
  earlier network with no user interaction (§6.1/6.2).
- FR2: manual selection UX unchanged (I15): tapping connects immediately, and the
  tap's side effects no longer trap the other networks (helper repairs within one
  tick while disconnected).
- FR3: boot behavior unchanged (I16 + defer window).
- FR4: helper is idempotent and quiet while connected (V5), while out of range,
  while WPS PBC is active, and while no eligible network exists.
- FR5: helper honors framework disable policy and user disables (V2),
  supplicant [TEMP-DISABLED], enterprise network types (left alone).

### 7.2 Edge cases to include

- Two saved networks same SSID different security (configKey disambiguation is
  framework-side; helper operates on ids only).
- Hidden saved network (`scan_ssid=1`) — eligible without BSS-cache presence.
- `dumpsys wifi` transiently failing (heavy load) → helper skips enabling that
  tick (fail-closed), still may reconnect already-enabled networks.
- Script restart mid-run (init stop/start storm): each instance re-derives all
  state from daemon + state file; no double-enable side effects (enable_network is
  idempotent).
- Clock: `date +%s` wall-clock jumps (SNTP) only age the window conservatively
  (attempts older, window drains) — never produces negative-gapped storms.
- Supplicant crash/restart while helper loops: `status` fails → tick sleep;
  init triggers re-run the service on the fresh `running` transition.

### 7.3 Security expectations

- Helper never logs SSIDs/BSSIDs/PSKs (grep its log lines; count-only messages).
- Scripts rc/script `root:root 0644`, selinux `u:object_r:system_file:s0`, service
  seclabel mirrors the existing `q5-wifi-retry` (u:r:su:s0 on this debuggable
  build); no new sysfs/proc writes; no NVRAM/partition writes (I13).
- State/sentinel files live only under `/data/misc/wifi/` with default perms
  (root-owned 0600/0644), symlinks rejected (script uses `mv` of a fresh temp
  file; document that `state_file`/`off_file` are never followed across users).

### 7.4 Performance/power expectations

- ≤1 shell tick per 20 s; each tick ≤3 wpa_cli RPCs steady-state +
  at most one `dumpsys wifi` per tick *only when* daemon shows [DISABLED]
  (else none). Target: helper CPU < 0.5 % daily average (`dumpsys cpuinfo`).
- No wakelocks, no extra scans requested, no RTCs registered (V3 gate 6.3).

### 7.5 UI expectations

- Settings Wi-Fi list: after the helper repairs the daemon, the framework's list
  continues to show the saved networks (no removal, no "disabled" badge churn —
  legacy flag self-heals on next connect anyway, §1.4.2).
- Never any dialog/notification from the helper (it's silent).

### 7.6 Acceptance criteria (release gate v1.0.4, this workstream)

1. §5 build gates pass; builder manifest contains both new artifacts with sha256.
2. §6.1 reproduction test passes twice consecutively; §6.2 soak passes.
3. §6.3 audits all pass; §6.4 negatives hold.
4. Preserve list D1–D46 smoke (I1–I12) + D47 MAC-stable (I14: MAC identical to
   d47 value across ≥3 reboots) green.
5. If O2 probe confirms `tsf==0`-class starvation: open m8 entry for F1 (+F2)
   with this spec's §2.3 revisit record (no m7 scope creep).

---

## 8. Risks, open items, revisit criteria

- **R1 (low):** supplicant picks the "wrong" of two simultaneously-visible enabled
  networks by priority/signal where the framework scorer would have chosen
  differently. Accepted: AOSP 7.1.2 on this ROM has never had a functional scorer
  input; worst case the owner sees the other saved network, which is a saved
  network — and can tap. Logged for Hera feedback during soak.
- **R2 (low):** `dumpsys wifi` parse drift if a future framework changes the dump
  block layout → gate 3 fails closed (helper stops enabling, still reconnects
  already-enabled ones) plus §5's structural lint on known-good output captures a
  sample in the repo for comparison.
- **R3 (accepted):** suspended worst-case latency one watchdog period (§3.4).
- **R4 (informational):** helper re-enables daemon networks the framework's newer
  status considers enabled even though the legacy flag stays DISABLED until a
  connect heals it — visible in dumpsys as `- DSBLE` until first rejoin; harmless,
  and explicitly part of the fix narrative.
- **O1 (deferred ADR):** F1 — smali patch
  `SupplicantWifiScannerImpl.pollLatestScanData` (accept `timestamp==0` results as
  fresh; keep `tsf`-relative ordering when real tsf exists). Prerequisite: O2
  probe result. Risk class: wifi-service.jar reassembly regression → needs a full
  Wi-Fi framework regression matrix before any ship consideration.
- **O2 (pending Hera, §6.0):** `tsf=` probe + one verbose-logging attempt via
  system property if available; outcome feeds O1.
- **O3 (deferred ADR):** F2 — neutralize `markAllNetworksDisabledExcept`'s legacy
  mutation (pair with F1; alone it does not suffice, §2).
- **O4 (Hera-tracked, not m7):** m6 §12 items (D43 userspace cleanup,
  `def_wifi_sleep_policy=0` baked default) to schedule with this same system-image
  rebuild.
- **O5 (out of scope):** hardware PNO remains non-functional on this vendor stack;
  do not pursue in the m-series; the helper supersedes its intended role.

---

## 9. Deployment notes

- Delivery shape: system image v1.0.4 (donor-raw + builder) + existing d47 boot
  image. TWRP path as established; no userdata/NVRAM writes (I13).
- Migration expectation to communicate to the owner: after first v1.0.4 boot,
  the home network re-enables itself in the background the next time both
  networks have been visited; from then on rejoins are automatic everywhere —
  including at the second network, which previously also required a manual tap.
- Observability: `logcat -s Q5WiFi` shows the helper's count-only lines;
  `dumpsys wifi` native history shows `ENABLE_NETWORK`/`RECONNECT`; the absence of
  any `- DSBLE` blocks in `dumpsys wifi` after first rejoin is the steady-state
  health signal.

## 10. ADR index and brief corrections

- **ADR-m7-FIX** (§2): bounded framework-aware userspace rejoin (U1) now; jar
  patches F1 (SupplicantWifiScannerImpl.pollLatestScanData tsf gate) and F2
  (disable-others mutation) deferred behind the O2 probe; hybrid H1 rejected on
  validation cost. Tradeoffs/advantages in §2.
- Corrections to the brief the device+code evidence forces (brief stays as
  written; the spec is authoritative): brief Q1's premise that the chooser's null
  result is tied to the legacy flag is refuted at code level (§1.2 — zero
  `status:I` reads in the chain); brief Q2's suspicion about
  `retrieveDisconnectedPnoNetworkList` filtering the legacy flag is refuted
  (§1.3); the shared cause of Q1+Q2 is scan-data delivery in
  `SupplicantWifiScannerImpl.pollLatestScanData`; the legacy-flag defect of §1.1
  is real but orthogonal and is precisely what U1 repairs at the daemon layer.

## 11. Untouched-surface list

Kernel tree and defconfig entirely; all `build/*kernel*` wrappers and series;
ramdisk patches; `build/q5-wifi-address.*`, `build/q5-wifi-reconnect.sh`,
`build/test_wifi_reconnect.py`, `build/q5_runtime_defaults.py`;
`framework/` jars and all APKs (no smali this milestone); touch/Home/audio/FM/
codec/USB/camera (D1–D46) and D47 MAC path; NVRAM/calibration/eFUSE/protected
partitions — never touched, never written. The m7 delta is exactly:
`build/q5-wifi-rejoin.sh` (new), `build/q5-wifi-rejoin.rc` (new),
`build/apply_system_defaults.py` (§4.3's three additive edits).

(End of spec — Final Review Checklist: requirements satisfied ✓ (rejoin after
second-network visit, no taps); existing functionality preserved (preserve list
D1–D47 plus Wi-Fi UX invariants I15–I17; helper invariants V1–V5) ✓; research
completed on the shipped framework smali and device snapshot, every §1 claim
carries method-level citation ✓; alternatives evaluated (F1/F2/U1/H1) with
tradeoffs ✓; security (no credential access, no NVRAM writes, count-only logs,
fail-closed gates) ✓; performance/power (no wakelock, 20 s cadence, bounds)
✓; observability §9 ✓; testability §5–§7 ✓; risks §8 ✓; Forge guidance §4–§5
✓; Karen plan §7 ✓; Hera execution plan §6 incl. rollback §6.5 ✓.)
