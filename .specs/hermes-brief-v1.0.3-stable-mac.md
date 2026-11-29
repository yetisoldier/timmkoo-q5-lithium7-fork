# Hermes Brief — v1.0.3 — Stable MAC address for the Q5 (fix Wi-Fi MAC drift)

Status: Hera diagnosis complete, root cause established, design decision locked by Eric.
Next stage: Bob (architecture) — produce an implementation spec. Then Forge implements,
Karen validates offline, Hera flashes + verifies on-device.

## The defect (observed, live)

The Timmkoo Q5 ("Innioasis QX (powered by Lithium)", MT6582, Android 7.1.2, kernel
3.10.54) changes its Wi-Fi MAC address on every WLAN re-initialisation. UniFi client
history shows three distinct addresses in one evening, all the same device:

- `00:08:22:ec:03:fc`  (IP .211)
- `00:08:22:84:12:4b`  (IP .112)  — this exact value was also read live via ADB
- `00:08:22:52:60:24`  (IP .157, current, renamed "Q5 Mint 1")

Consequence: the router sees a "new" client each reconnect, mints a fresh DHCP lease
(new IP), and never settles into a known-device entry. Any MAC-based rule/static lease
is impossible.

## Root cause (verified against source, file:line)

`drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c`
function `wlanUpdateNetworkAddress()` (~line 3931). When no valid factory/eFUSE MAC is
available, the driver falls back to generating one from uptime:

```c
// wlan_lib.c ~3957-3968, inside the "dynamic generate" branch:
u4SysTime = kalGetTimeTick();
rMacAddr[0] = 0x00;
rMacAddr[1] = 0x08;
rMacAddr[2] = 0x22;              // fixed OUI
kalMemCopy(&rMacAddr[3], &u4SysTime, 3);   // 3 bytes of UPTIME -> drift
```

`prAdapter->fgIsEmbbededMacAddrValid` is FALSE on this unit (no programmed eFUSE MAC;
set at wlan_lib.c:4639 from the NIC capability event). The dynamic branch is the one
being taken.

## Why Codex's existing D43 patch does NOT fix it (do not repeat this mistake)

`patches/kernel/D43-persistent-wifi-fallback-address.patch` already attempted a fix: it
adds `q5ReadPersistentNetworkAddress()` to
`.../conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c`, reading a six-byte
locally-administered address from `/data/misc/wifi/q5-stable-mac`, and calls it from
`kalRetrieveNetworkAddress()` when the factory read fails.

The userspace half works: `q5-wifi-address.sh` (installed at `/system/etc/`) created the
file with valid content `02:40:bd:75:53:4c` (owned system:wifi 0640, present on device).

But the fallback never fires, because the WLAN driver initialises during EARLY BOOT,
BEFORE `/data` is mounted. `filp_open("/data/misc/wifi/q5-stable-mac", ...)` returns
ENOENT, `q5ReadPersistentNetworkAddress()` returns FALSE, and the driver silently falls
through to the uptime fallback. D43's own validation only ever exercised *runtime*
Wi-Fi restarts (post-boot, `/data` mounted), so it looked green while a cold boot still
drifts. This is a timing defect, not a missing feature.

## Device facts for the seed (verified live via root ADB)

- `/proc/cpuinfo` `Serial` = `0000000000000000` (zeroed — NOT usable).
- `ro.serialno` / `ro.boot.serialno` = `0123456789ABCDEF` (MTK default placeholder —
  identical across units, NOT unique).
- `ro.hardware` = `mt6582`; `ro.product.model` = `Q5 Gen 7`.
- **eMMC CID is the available stable unique seed.** `/sys/block/mmcblk0/device/cid` =
  `90014a4838473264040503a105605119`; `/sys/block/mmcblk0/device/serial` =
  `0x03a10560` (the per-chip PSN). The MMC core reads this CID at probe (early, before
  WLAN init), and it is unique per physical eMMC chip and immutable.

## Eric's locked decision

Use the **stable-seed** approach: derive a deterministic, locally-administered unicast
MAC from a stable hardware identifier (the eMMC CID/PSN) instead of uptime. Explicitly:

- Do NOT use the `/data/...` file approach (D43) — proven broken by boot timing.
- Do NOT modify vendor NVRAM / calibration / eFUSE / protected partitions.
- The derived MAC MUST be locally-administered (first byte bit 1 = 1) and unicast
  (bit 0 = 0), i.e. `02:xx:xx:xx:xx:xx`, and stable across boots/reconnects, unique per
  device.

## Decisions Bob must make (answer from evidence, enumerate options)

1. **Kernel access to the eMMC CID.** How does the WLAN driver (conn_soc) obtain the
   eMMC CID/PSN at its init time? Options to evaluate: (a) read the MMC core's
   `struct mmc_card` CID via a small exported helper from the MTK MSDC/MMC driver;
   (b) expose the CID into a global/kernel parameter that gl_kal.c can read; (c) some
   existing MTK API. Name the exact function/symbol and the file(s) touched. Confirm the
   MMC host driver name for MT6582 (msdc / mt_msdc) and that its card's CID is in scope
   when wlanUpdateNetworkAddress runs.

2. **MAC derivation.** Exact deterministic mapping from the seed (CID 16 bytes and/or PSN
   4 bytes) to 5 bytes following a `0x02` first byte. Must be collision-resistant enough
   for a handful of units and stable. Specify the byte layout and the mixing (e.g. which
   CID bytes feed which MAC bytes, or a small FNV/Jenkins hash), and justify uniqueness.

3. **Where the change lives.** Replace/extend the existing D43 fallback
   (`q5ReadPersistentNetworkAddress` in gl_kal.c) or add a new path in
   `wlanUpdateNetworkAddress` (wlan_lib.c)? Specify exact function/file/line edits and
   whether the old `/data` read should be removed, kept as a secondary, or superseded.
   Note the D43 patch is part of the shipped series (kernel-d43.series / kernel-d46.series
   both include `D43-persistent-wifi-fallback-address.patch`); the new work must be a new
   patch tag (D47 or later) in `patches/kernel/` and appended to the series files and a new
   `build/82_...`/`83_...` kernel-delta wrapper following the existing pattern.

4. **Scope discipline.** No change to touch/Home/speaker/USB/FM/codec/audio fixes
   (D1–D46 are shipped and user-confirmed). The new patch must touch only the WLAN MAC
   path. Existing build/repack scripts (`75_kernel_delta_coherent_dma.sh` chain) must be
   reused; no new kernel config needed unless Bob justifies one.

## Reference files (repo `timmkoo-q5-lithium7-fork`)

- Kernel source (pinned base): `.reference-kernel-3.10.54/kernel-3.10/`
- MAC fallback caller: `drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c` (wlanUpdateNetworkAddress ~3931, fgIsEmbbededMacAddrValid set ~4639)
- D43 patch target: `drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c` (kalRetrieveNetworkAddress ~3232)
- Patch inventory + series: `patches/kernel/`, `build/kernel-d43.series`, `build/kernel-d46.series`
- Build wrappers: `build/82_kernel_persistent_wifi.sh` (d43), `build/82_kernel_delta_power_audio.sh` (d46)
- Prior Wi-Fi evidence: `WIFI-BRINGUP.md`
- Existing specs trail: `.specs/` (bob-m5-*, forge-m5-*, karen-m5-* show the working pattern)

## Out of scope for THIS brief (tracked separately by Hera)

- `wifi_sleep_policy=0` default: already coded in `build/apply_system_defaults.py` /
  `build/q5_runtime_defaults.py`; requires a system-image rebuild + flash, not a code change.
- Kindle app: independent APK side-load, no kernel involvement.
