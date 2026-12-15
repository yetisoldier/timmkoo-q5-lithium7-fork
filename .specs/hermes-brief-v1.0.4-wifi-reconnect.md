# Hera brief, v1.0.4 workstream: Q5 does not rejoin Wi-Fi automatically after losing the link

Status: **root cause established on the device** (2026-12-15 07:18 to 07:50, root ADB; read-only
apart from the logged experiments in "Experiments"). Next stage: Bob (architecture) produces the
fix design; then Forge implements, Karen validates, Hera flashes and verifies on the device.

## What the owner saw

- Connected at home on 2026-12-14 at 17:15 by selecting the network, carried out of range, joined a
  second saved network at 18:25, came home. The Q5 never rejoined the home network.
- It stayed off the router all night (UniFi watcher: absent from 21:41 until 07:45).
- History: manual reconnects have been needed on every release since v1.0.0.
- Router rules ruled out: none of the 25 UniFi firewall policies references any address this device has used.

## Device state at 07:21 (v1.0.3, uptime 14 days, no reboot since the last flash)

| Observation | Value |
|-------------|-------|
| Daemon view of saved networks (`wpa_cli list_networks`) | `0 crazy [DISABLED]`, `1 MACTIRIRISHDANCE` (enabled) |
| Framework older per-network flag (`dumpsys wifi`, printed as `- DSBLE`) | network 0 **DISABLED**; network 1 normal |
| Framework newer selection status | both `NETWORK_SELECTION_ENABLED` |
| Daemon connection mode | `STA_AUTOCONNECT 0`, set by the framework at every daemon start |
| Supplicant state | DISCONNECTED; wlan0 NO-CARRIER |
| `settings get global wifi_sleep_policy` | `2` (the `0` recorded on 2026-11-28 is no longer present; see A7) |
| Framework scan results | home network present at -54 dBm and -64 dBm |

## Confirmed causal chain (native command history in `dumpsys wifi` reaches back to 12-14 12:03)

1. 17:15:47 the framework restarted the daemon; at 17:15:50 it set `STA_AUTOCONNECT 0` and `SCAN_INTERVAL 15`.
2. 17:15:57 and 17:16:03 the owner selected the home network: `SELECT_NETWORK 0` + `RECONNECT` (connected).
3. **18:25:56 `ADD_NETWORK -> 1`, then `SELECT_NETWORK 1` + `RECONNECT`.** The framework's connect path
   for a user-selected network (`enableNetwork(..., disableOthers=true)`) marks every other saved
   network disabled in its older flag and disables it in the daemon. The home network was switched
   off here, as a side effect of joining the second network.
4. **From 18:25:56 to 07:21 the framework issued no further `SELECT_NETWORK`, `RECONNECT`,
   `ENABLE_NETWORK` or `DISABLE_NETWORK` for either network.** Nothing reverses step 3 when the
   device later disconnects from the selected network.
5. The framework's scanning ran continuously and correctly all night:
   - screen off: a hardware "disconnected PNO" scan about every 30 s (`SCAN TYPE=ONLY -> true`), each
     ending `onPnoNetworkFound: results len = 0`, while at home;
   - the 20-minute watchdog fired on schedule (04:45, 05:05 ... 07:25), each with one ordinary scan
     passed to the chooser;
   - screen on: one periodic scan passed to the chooser (07:18:05, 07:25:50, 07:31:49, 07:33:22).
   The chooser (`WifiQualifiedNetworkSelector.selectQualifiedNetwork`) returned no candidate every
   time: no `connectToNetwork` entry, and zero connection attempts ever rate limited.
6. The daemon cannot recover this on its own: it holds the home network disabled and is told not to choose.

Result: after visiting any other saved network, the home network cannot be rejoined automatically
until a person selects it by hand. That matches every report since v1.0.0.

## Experiments on the device (each marked in logcat under tag `Q5Diag`)

| Id | Action | Result |
|----|--------|--------|
| A | `wpa_cli enable_network 0` (both networks then enabled in the daemon), wake the screen | The framework still issued no connect order; the device stayed DISCONNECTED. There are two independent locks: the daemon-side disable, and the chooser not nominating the network. |
| B | `wpa_cli sta_autoconnect 1` (daemon allowed to choose), about 2 minutes | The daemon stayed DISCONNECTED, began scanning only after 60 s and never connected. Allowing the daemon to choose is not a sufficient fix on this stack. Restored to 0 afterwards. |
| C | `wpa_cli reconnect` (one explicit order) | **ASSOCIATED in 5 s; COMPLETED with IPv4 192.168.1.57 in 15 s.** The framework accepted the connection (NetworkAgent WIFI CONNECTED, address request done), the router shows the device, name lookups resolve, outside ping 4 of 4. |
| D | Wake by injected key | Works, but the screen sleeps again after about 8 s (very short screen timeout). |

Not available on this ROM: `cmd wifi` ("No shell command implementation"). The chooser's own log
could not be enabled from a shell (`settings put global wifi_verbose_logging_enabled 1` and
`dumpsys wifi set-verbose-logging enabled` both left the `WifiQualifiedNetworkSelector` log empty).
That setting was restored to unset.

## Corrections to the 2026-12-14 static reading

| Earlier statement | Corrected by device evidence |
|-------------------|------------------------------|
| A1: with the screen off the framework runs no scan at all | Not accurate in practice for this ROM: the hardware "PNO" scan runs about every 30 s and the watchdog every 20 minutes, so scans do happen while asleep. Scanning was never the blocker. |
| A6: the v1.0.1 helper only covers start-up | Confirmed, and it cannot help here: it calls `reassociate`, which only considers enabled networks, and the network is disabled. |
| M1 (no scanning when screen off) | Not supported: scanning ran all night. |
| M3 (suspend interrupting a handshake) | Not supported: experiment C associated in 5 s from a screen-off state on battery power the previous night and plugged in this morning. |
| M5 (Wi-Fi switched off at screen-off) | Refuted by code and by the dump: Wi-Fi stayed enabled all night. |

## Still open (for Bob; the device is available on request)

1. Why `selectQualifiedNetwork` returns no candidate for a network whose newer selection status is
   enabled while its older flag is disabled. Candidates to test: the branch that reads the last user
   selection, the "connected or connecting" early exit, the BSSID blacklist, or a store method that
   consults the older flag. This decides whether the framework needs a patch or a userspace measure is enough.
2. Why the hardware PNO scan reports zero networks at home. If its network list is built only from
   networks whose older flag is enabled, this and item 1 share one cause.
3. Whether a daemon-initiated connection (experiment C) leaves the framework's bookkeeping correct
   across a later disconnect and reconnect.

## Constraints for the design

- Wi-Fi reconnect path only. Touch, Home, speaker, USB, FM, codec and audio fixes (D1 to D46) and the
  stable MAC (D47) are preserve-list.
- Experiment C shows a viable mechanism: re-enable the saved networks the framework considers enabled,
  then issue an explicit reconnect, bounded and battery-aware, while the device is disconnected and
  has such networks. The design must also decide whether the framework should stop leaving other
  networks disabled, or be repaired so the chooser nominates them again.
- Do not clear saved networks, accounts or adopted storage. Do not write NVRAM or protected partitions.
- Validation evidence: `wpa_cli list_networks` flags, the native command history in `dumpsys wifi`,
  the `WifiConnectivityManager` log, and the router's view of the device.

## Static code facts (2026-12-14, retained; file:line)

Kernel (prepared d47 tree, `conn_soc/drv_wlan/mt_wifi/wlan`):

| # | Fact | Location |
|---|------|-----------|
| K1 | Screen-off runs `wlanEarlySuspend()`: sets `fgIsUnderEarlierSuspend=true` and installs the chip's network-address (ARP/wake pattern) filter for the current IPv4 address. It does not stop the driver or tell the chip anything. | `os/linux/gl_init.c:2459-2591` |
| K2 | Wake runs `wlanLateResume()`: clears the flag, queries the chip's BSS state once, then clears the address filter. It never requests a scan or reassociation. | `gl_init.c:2593-2700` |
| K3 | `wlanLateResume` has two early `return`s before the filter is cleared at line 2681: no IPv4 (lines 2655-2656) and no IPv6 (lines 2669-2670; CONFIG_IPV6=y). Wake with no address leaves the screen-off filter installed. Code-proven hole; device impact unknown. | `gl_init.c:2593-2700` |
| K4 | The only mismatch recovery after wake: if the chip reports infrastructure mode with a link state that differs from the driver's, `nicCmdEventGetBSSInfo` aborts the driver state machine with `DISCONNECT_REASON_CODE_RADIO_LOST`. A query timeout or a non-infrastructure reply falls through silently. | `nic/nic_cmd_event.c:1859-1890`, `wlan_oid.c:11015-11054` |
| K5 | Host-interface suspend/resume are empty stubs. Chip core suspend/resume only toggles clock control. No host-sleep message is sent to the chip. | `os/linux/hif/ahb/ahb.c:2354-2378`, `conn_soc/common/linux/pri/wmt_dev.c:306-319` |
| K6 | Driver wake locks: "WLAN AHB ISR" 20 ms after each interrupt (D46 changed 100 to 20 ms in v1.0.1), "WLAN TX THREAD" around transmit, "WLAN AP" (AP mode). No wake lock spans a scan, an association or the 4-way handshake. | `gl_kal.c:774-786`, `gl_kal.c:2956-3003`, `ahb.c:1884` |
| K7 | No `enable_irq_wake`/`irq_set_wake` in the conn_soc driver; whether the Wi-Fi interrupt wakes a suspended system is unverified. | search of `conn_soc` |

Android framework (shipped `framework/wifi-service.jar`, disassembled with the repo's pinned baksmali):

| # | Fact | Location (smali class, method) |
|---|------|--------------------------------|
| A1 | Backported `WifiConnectivityManager`. Screen on: periodic scans (20 s, backing off to 160 s). Screen off and connected: empty stub (`ENABLE_CONNECTED_PNO_SCAN=false`). Screen off and disconnected: one hardware "disconnected PNO" request (`startDisconnectedPnoScan`); `ENABLE_BACKGROUND_SCAN` is declared false but is not consulted there. | `WifiConnectivityManager.startConnectivityScan(Z)`, `startConnectedPnoScan`, `startDisconnectedPnoScan` |
| A2 | On every disconnect it clears the last-attempt record, arms a 20-minute watchdog and re-evaluates A1. The watchdog forces one single scan regardless of screen state; the device shows it firing while asleep. | `handleConnectionStateChanged(I)`, `watchdogHandler()` |
| A3 | At most 6 connection attempts in any 240,000 ms window; further attempts are skipped. | `shouldSkipConnectionAttempt` |
| A4 | A lost IP configuration counts against the saved network; at 5 such losses the network is disabled in the daemon for 5 minutes. Other reasons: see the threshold and timeout arrays. | `WifiStateMachine.handleIpConfigurationLost`, `WifiConfigManager.updateNetworkSelectionStatus`, `updateNetworkStatus`, `<clinit>` |
| A5 | wpa_supplicant 2.6-devel-7.1.2 with nl80211; temporary network disabling after connection failures is present. | ramdisk `init.mt6582.rc:762-771`, `/system/bin/wpa_supplicant` |
| A6 | The v1.0.1 helper runs only at daemon start, retries at most twice, and exits on connection. | repo `build/q5-wifi-reconnect.sh`, `build/q5-wifi-address.rc` |
| A7 | This ROM's `WifiController` never switches Wi-Fi off at screen-off; the sleep policy only starts an idle timer or moves between internal states. `shouldWifiStayAwake` returns true for policy 2, and for policy 1 only when on battery; value 0 is not an always-stay-awake value here. | `WifiController.shouldWifiStayAwake(I)`, `WifiController$DefaultState` |
| A8 | The framework disables the daemon's own network selection at every daemon start (`STA_AUTOCONNECT 0`) and sets the scan interval to 15 s; the framework's chooser must nominate every connection. | `dumpsys wifi` native command history, 12-14 17:15:50 |
| A9 | Selecting a network with "disable others" writes the older per-network flag and disables the network in the daemon; the only other writer of that flag (`WifiConfigManager.updateStatus`) never clears a disabled value. | `WifiConfigStore` (flag writes), `WifiConfigManager.updateStatus`, `WifiConfiguration.toString` (`"- DSBLE "` when the flag is DISABLED) |

## Tooling

- `~/projects/diagnostics/snap.sh [label]`: read-only root-ADB snapshot (reads no credential files).
- `~/projects/diagnostics/watch-q5.sh`: USB ADB arrival watcher; `watch-q5-net.sh`: router presence
  watcher with a wireless-ADB attempt. Snapshot: `~/projects/diagnostics/2026-12-15/morning-072109/`.
- Static reading aids: device-firmware skill `scripts/smali_method.py`, `scripts/ramdisk_extract.py`.
