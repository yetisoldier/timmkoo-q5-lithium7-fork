# Hermes brief, v1.0.4 workstream: Q5 does not rejoin Wi-Fi automatically after losing the link

Status: **static analysis complete; live on-device evidence pending** (device is powered but
physically out of reach and asleep). Nothing below has been confirmed on the device unless marked "verified".
Bob should design only after the evidence section is filled from a root-ADB snapshot
(`~/projects/diagnostics/snap.sh`), except for the one robustness item marked "code-proven" (K3).

## Observed (owner, 2026-12-14)

- Device is v1.0.3 (kernel tag d47, boot image SHA-256 96e0418e...), data-preserving install of v1.0.1 system.
- Associated to the home network between 17:00 and 18:00, then carried out of the house (out of range).
- It did not rejoin on return. At 21:30 it had no active association (UniFi Integration API
  `clients`), no wireless adb listener, and it was not on USB.
- Earlier history: on v1.0.0 the owner already needed manual reconnects ("AP authentication
  timeouts"). v1.0.1 added a bounded startup helper. Owner reports auto-connect still failing.
- Router rules ruled out: none of the 25 UniFi firewall policies references any MAC this device has used.

## Verified code facts (repo tree + shipped artifacts)

Kernel (prepared d47 tree; `conn_soc/drv_wlan/mt_wifi/wlan`, file:line):

| # | Fact | Location |
|---|------|-----------|
| K1 | Screen-off runs `wlanEarlySuspend()`: sets `fgIsUnderEarlierSuspend=true` and installs the chip's network-address (ARP/wake pattern) filter for the current IPv4 address. It does not stop the driver or tell the chip anything. | `os/linux/gl_init.c:2459-2591` |
| K2 | Wake runs `wlanLateResume()`: clears the flag, queries the chip's BSS state once, then clears the address filter. It never requests a scan or reassociation. | `gl_init.c:2593-2700` |
| K3 | `wlanLateResume` has two early `return`s **before** the filter is cleared at line 2681: "ip is not avaliable" (no IPv4 on wlan0, lines 2655-2656) and "ipv6 is not avaliable" (lines 2669-2670; CONFIG_IPV6=y in this build). Wake with no address leaves the screen-off filter installed. **Code-proven hole; device impact unknown** (firmware behaviour is a blob). | `gl_init.c:2593-2700` |
| K4 | The only mismatch recovery after wake: if the chip reports infrastructure mode with a link state that differs from the driver's, `nicCmdEventGetBSSInfo` aborts the driver state machine with `DISCONNECT_REASON_CODE_RADIO_LOST`, which should surface a disconnect to userspace. A query timeout or a non-infrastructure mode reply falls through silently. | `nic/nic_cmd_event.c:1859-1890`, `wlan_oid.c:11015-11054` |
| K5 | Host-interface suspend/resume are empty stubs (`return 0`). Chip core suspend/resume only toggles clock control. No host-sleep message is sent to the chip. | `os/linux/hif/ahb/ahb.c:2354-2378`, `conn_soc/common/linux/pri/wmt_dev.c:306-319` |
| K6 | Wake locks in the driver: "WLAN AHB ISR" 20 ms after each interrupt (D46 changed 100 to 20 ms in v1.0.1), "WLAN TX THREAD" around transmit, "WLAN AP" (AP mode). **No wake lock spans a scan, an association or the 4-way handshake.** v1.0.1 was the first build in which the device actually reaches deep sleep, so an association begun with the screen off is now exposed to suspend between frames. Hypothesis, not a finding. | `gl_kal.c:774-786`, `gl_kal.c:2956-3003`, `ahb.c:1884` |
| K7 | No `enable_irq_wake`/`irq_set_wake` anywhere in the conn_soc driver; whether the Wi-Fi interrupt can wake a suspended system depends on the platform irqchip and is unverified. | grep of `conn_soc` |

Android framework (shipped `framework/wifi-service.jar`, disassembled with the repo's pinned baksmali; smali kept out of the repo):

| # | Fact | Location (smali class, method) |
|---|------|--------------------------------|
| A1 | This ROM carries a backported newer `WifiConnectivityManager`. With the screen **on** it runs periodic scans (20 s, backing off to 160 s). With the screen **off** it runs no periodic scan at all: connected -> empty stub (`startConnectedPnoScan` is `return-void`; `ENABLE_CONNECTED_PNO_SCAN=false`); disconnected -> one request for a hardware "disconnected PNO scan" (`ENABLE_BACKGROUND_SCAN=false` is declared; support depends on the vendor HAL and is unverified). | `WifiConnectivityManager.startConnectivityScan(Z)`, `startConnectedPnoScan`, `startDisconnectedPnoScan` |
| A2 | On every disconnect it clears the last-attempt record, arms a 20-minute watchdog, and re-evaluates A1. The watchdog, when it fires while disconnected, forces one single scan regardless of screen state; whether the alarm wakes a suspended device is unverified. | `handleConnectionStateChanged(I)`, `watchdogHandler()` |
| A3 | Connection attempts are rate limited: at most 6 in any 240,000 ms window; further attempts are skipped. | `shouldSkipConnectionAttempt`, fields `MAX_CONNECTION_ATTEMPTS_RATE=6`, `MAX_CONNECTION_ATTEMPTS_TIME_INTERVAL_MS=240000` |
| A4 | The only place the state machine marks a saved network's status is a lost IP configuration: it updates the status with reason 4 and disconnects. The store counts failures per reason and acts only at a threshold: reason 4 needs **5**. At threshold the network is **disabled in the daemon** (`disableNetworkNative`) and skipped for **5 minutes**; reasons 1, 6 and above disable permanently. | `WifiStateMachine.handleIpConfigurationLost`, `IpManagerCallback.onProvisioningFailure` (sends `CMD_IP_CONFIGURATION_LOST`), `WifiConfigManager.updateNetworkSelectionStatus`, `updateNetworkStatus`, `<clinit>` threshold/timeout arrays |
| A5 | The supplicant is wpa_supplicant 2.6-devel-7.1.2 with nl80211 (`-Dnl80211`), default AP scanning; it carries temporary network disabling after connection failures (`TEMP-DISABLED`, `CONN_FAILED`). It runs its own reconnection scans only while the processor is awake. | ramdisk `init.mt6582.rc:762-771`, `/system/bin/wpa_supplicant` strings, `/system/etc/wifi/wpa_supplicant.conf` |
| A6 | The v1.0.1 helper (`/system/etc/q5-wifi-reconnect.sh`) runs only when the supplicant starts, retries at most twice, and exits on connection. **No component re-prods a failed reconnect that happens later**, such as returning into range. | repo `build/q5-wifi-reconnect.sh`, `build/q5-wifi-address.rc` |
| A7 | `wifi_sleep_policy=0` was only set at runtime on 2026-11-28 and is not baked into the shipped system image; the current value on the device is unverified. **Refuted by code as a cause:** this ROM's `WifiController` never switches Wi-Fi off on screen-off. On screen-off, if `shouldWifiStayAwake(pluggedType)` is false it only starts an idle timer (connected) or sends CMD_DEVICE_IDLE immediately (disconnected), which moves between internal states. No state calls `setWifiEnabled(false)`. The setting therefore does not explain the device leaving the network. Note for the builder: `shouldWifiStayAwake` returns true for policy 2, and for policy 1 only when on battery; the runtime value 0 is not an always-stay-awake value in this ROM. | `WifiController.shouldWifiStayAwake(I)`, `WifiController$DefaultState` screen-off branch, all `WifiController$*State` classes |

## Candidate mechanisms (to confirm or refute with the device evidence)

| M | Mechanism | Consistent with | What would confirm it |
|---|-----------|------------------|------------------------|
| M1 | With the screen off the framework never scans (A1); the hardware background scan is unsupported or fails; deep sleep stops the daemon's own scans (A5). Device cannot rejoin until the screen is touched, and if it is not touched it stays off. | Out-of-range then return; absent at 21:30 | Q5 stays absent all night; `dumpsys wifi` WifiConnectivityManager log shows no periodic scans with screen off, PNO failure lines |
| M2 | The legacy association stall (seen on v1.0.0) recurs on reconnect attempts; nothing re-prods it (A6); attempts are then rate limited (A3) or the network lands in the 5-minute disable (A4). | Owner history of manual reconnects | `logcat` wpa_supplicant association/auth timeouts around 18:00-21:00, "Too many connection attempts", "disable counter ... IP configuration lost" |
| M3 | Screen-off association attempt is interrupted by suspend because no wake lock spans it (K6), producing handshake timeouts that feed M2. | Stalls more frequent since v1.0.1 | Stall only when screen off; uptime-to-realtime gap during a failed attempt |
| M4 | Resume filter hole (K3) or silent mismatch path (K4) leaves driver or chip in a stale state after a long sleep. | Failure after long idle | `dmesg`: "wlanLateResume", "ip is not avaliable", "driver[..] & FW[..] status didn't sync" |
| M5 | Wi-Fi is being switched off at screen-off by the sleep policy. | Vanished from router while idle | **Refuted by code (A7):** no screen-off path disables Wi-Fi. Only a non-zero `wifi_sleep_policy` plus an unexpected behaviour would reopen it. |

## Evidence to collect (root ADB, read-only; snapshot does not read credentials)

`~/projects/diagnostics/snap.sh` captures: identity and MAC; `wifi_sleep_policy` and related settings;
`wpa_cli status/list_networks`; full and Wi-Fi-filtered `logcat`; `dmesg`; `dumpsys wifi` (includes the
WifiConnectivityManager and WifiConfigManager ring logs), `dumpsys connectivity`, `dumpsys power`,
`dumpsys batterystats` (history includes screen on/off and Wi-Fi on/off with timestamps for the evening).

Constraints: capture **before** any reboot and before unplugging (batterystats history does not survive
a reboot and is reset when a full battery is unplugged).

## What this brief deliberately does not do

No fix is specified yet. A robust fix must not depend on which of M1 to M5 is active: a bounded,
battery-aware reconnect watchdog that covers the screen-off and post-resume cases (rather than only
supplicant start), plus the code-proven K3 filter-clear hole, are the likely shape; that decision is Bob's
once the snapshot rules mechanisms in or out. Touch/Home/speaker/FM/USB/codec paths (D1 to D46) are
preserve-list and must not be modified.
