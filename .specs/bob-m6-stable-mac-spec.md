# Bob Spec — m6: Stable Wi-Fi MAC (kill the Q5 Wi-Fi MAC drift)

> Author: Bob (architecture). Release target: **v1.0.3** patch over shipped v1.0.1.
> Input: `.specs/hermes-brief-v1.0.3-stable-mac.md` (Hera). Root cause is settled and
> Eric's decision is locked (stable-seed, locally-administered unicast, from the eMMC
> CID/PSN). This document CONFIRMS the evidence against source and defines the design.
> Implementer: Forge (cheap model — exact files/symbols/anchors are spelled out below).
> Validator: Karen (§7 is your starting baseline).
> Kernel profile baseline: **d46** (v1.0.1); new kernel tag: **d47**; new patch: **D47**.

---

## Executive summary

The Q5's Wi-Fi MAC changes on every WLAN re-initialisation (three distinct
`00:08:22:xx:xx:xx` addresses observed in one evening). Root cause, verified at
source: `wlanUpdateNetworkAddress()` generates 3 MAC bytes from **`kalGetTimeTick()`
uptime** whenever no factory/eFUSE MAC exists — which is every Q5 unit
(`fgIsEmbbededMacAddrValid == FALSE` from the NIC-capability event). The shipped D43
fix cannot fire at cold boot: it reads `/data/misc/wifi/q5-stable-mac`, and the WLAN
driver initializes **before init mounts `/data`**.

The fix (per Eric's lock): derive the fallback MAC **deterministically from the boot
eMMC identity** — a per-chip, immutable seed the MMC core decodes at probe, which by
construction completes before any userspace exists. Mechanism: one new thin exported
helper in the MSDC host driver (`msdc_get_boot_emmc_cid()`, reusing the already-exported
`msdc_get_host()`), consumed by a rewritten D43 fallback function
(`q5DeriveStableNetworkAddress()`) in `gl_kal.c`. Two kernel files change; nothing else.
`wlanUpdateNetworkAddress()` itself is **not** modified. The `/data` file read is
**removed** from the kernel (proven dead at cold boot); the userspace script that creates
the file stays in the image this wave (inert) and is queued for removal next wave.

Result on the seed unit: `02:30:03:a1:05:60`, stable across boots and reconnects,
locally-administered + unicast by construction, and carrying the eMMC PSN
(`0x03a10560`, readable via `/sys/block/mmcblk0/device/serial`) in its last four bytes
so the value is **field-verifiable without disassembly**.

---

## 0. Scope and invariants

One workstream: the Wi-Fi MAC selection path must become deterministic and stable.

Non-regression invariants (carried from m5, still in force; cited throughout):

| # | Surface to preserve | Prior evidence |
|---|---------------------|----------------|
| I1 | Touch (mtk-tpd/GSL, event3) + bezel Home (mtk-tpd-kpd, event4) + Home shortcuts | user-confirmed D37/D39 |
| I2 | Speaker playback, headphone/speaker switching, unplug-pause/resume | user-confirmed D36 |
| I3 | FM tuner via Lineage FMRadio | user-confirmed |
| I4 | Voice recorder capture/playback | user-confirmed |
| I5 | USB MTP+ADB (D42-R2 ramdisk functions) | verified |
| I6 | WiFi networking (ping, HTTPS) | verified |
| I7 | Media playback (H.264 hw decode path) | verified |
| I8 | Volume keys via mtk-kpd (D45 glitch filter behavior) | verified m5/v1.0.1 |
| I9 | Volume keys while screen OFF during audio playback | verified m5/v1.0.1 |
| I10 | Power key sleep/wake cycles | daily use |
| I11 | Bluetooth controller ON/OFF toggle | verified |
| I12 | D46 WLAN ISR window (20 ms) + all wakelock names | user-confirmed v1.0.1 soak |
| I13 | NVRAM / calibration / eFUSE / protected partitions — **never written** | Eric's lock |

Build/test tooling conventions to reuse: `build/prepare_kernel.py --series`,
`build/75_kernel_delta_coherent_dma.sh` shared pipeline, `build/test_wifi_mac.py` host
harness (extended, §5.5), `build/test_kpd_filter.py` (must keep passing — it is
re-asserted inside the d47 gates), hash-pinned manifests under `manifests/`.

**No new kernel config.** `q5_defconfig` drift vs the d46 build must be EMPTY
(asserted; §5.6 gate 8). No system-image change in this milestone (kernel-only release
shape; the inert D43 userspace artifacts are addressed next wave — §12).

---

## 1. Verification result (confirmed against source — no re-diagnosis)

### 1.1 The defect — CONFIRMED, symbol-level

`....conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c`:

- `wlanUpdateNetworkAddress()` at **line 3931**. When
  `kalRetrieveNetworkAddress()` returns FALSE (or broadcast/zero) AND
  `prAdapter->fgIsEmbbededMacAddrValid == FALSE`, the dynamic branch
  (**lines 3957–3969**) runs:
  ```c
  u4SysTime = kalGetTimeTick();
  rMacAddr[0] = 0x00; rMacAddr[1] = 0x08; rMacAddr[2] = 0x22;   // fixed OUI
  kalMemCopy(&rMacAddr[3], &u4SysTime, 3);                      // UPTIME bytes -> drift
  ```
  This reproduces exactly the observed `00:08:22:xx:xx:xx` family.
- `fgIsEmbbededMacAddrValid` is set from the NIC capability event at **line 4639**
  (`prEventNicCapability->ucMacAddrValid`); FALSE on this unit (brief + live evidence).
- Ordering inside `wlanAdapterStart()`: `wlanQueryNicCapability()` (line 1666) runs
  BEFORE `wlanUpdateNetworkAddress()` (line 1672), so the flag is fresh when the MAC
  decision is made. `kalRetrieveNetworkAddress` has exactly **one** caller
  (wlan_lib.c:3947; declaration gl_kal.h:1836) — single choke point, single owner.

### 1.2 Why D43 cannot fix it — CONFIRMED as timing, not content

- D43 (`patches/kernel/D43-persistent-wifi-fallback-address.patch`) inserted
  `q5ReadPersistentNetworkAddress()` into gl_kal.c, whose first actuator is
  `filp_open("/data/misc/wifi/q5-stable-mac", ...)`.
- Kernel init (all initcalls, including every `module_init`) completes before the
  kernel spawns init; `/data` is mounted by **init's userspace** (`post-fs-data`,
  where `q5-wifi-address.rc` itself hooks — its own design admits the timing).
  Any WLAN adapter start that occurs before that mount ⇒ `filp_open` ⇒ `ENOENT`
  ⇒ return FALSE ⇒ uptime branch. Runtime Wi-Fi restarts (post-mount) did fire D43,
  which is why D43's own validation looked green (brief §"Why Codex's existing D43
  patch does NOT fix it"). Nothing to salvage in the mechanism; the precedence
  structure (factory/eFUSE still wins) IS sound and is retained.

### 1.3 The seed — CONFIRMED available, unique, immutable, and early

Live device (root ADB): `/sys/block/mmcblk0/device/cid` =
`90014a4838473264040503a105605119`; `/sys/block/mmcblk0/device/serial` =
`0x03a10560`. Source confirmation of every link in the chain:

1. **Host selection.** MT6582 MSDC driver =
   `drivers/misc/mediatek/mmc-host/mt6582/sd.c` (the "msdc / mt_msdc" driver;
   `module_init(mt_msdc_init)` at sd.c:10002 → device_initcall). Q5 board wiring:
   `arch/arm/mach-mt6582/q5/core/board.c:515–541` — `msdc0_hw` (under
   `CFG_DEV_MSDC0`) has `.host_function = MSDC_EMMC` and `.boot = MSDC_BOOT_EN`;
   the `CONFIG_MTK_WCN_CMB_SDIO_SLOT == 0` SDIO variant is **not** compiled (symbol
   absent from q5_defconfig — verified). Enum values:
   `arch/arm/mach-mt6582/include/mach/board.h:37,41`: `MSDC_BOOT_EN (1)`,
   `MSDC_EMMC = 0`.
2. **Existing exported lookup.** sd.c:8885–8910 defines and exports
   `struct msdc_host *msdc_get_host(int host_function, bool boot, bool secondary)`
   (`EXPORT_SYMBOL` at 8910); `msdc_get_host(MSDC_EMMC, MSDC_BOOT_EN, 0)` walks the
   non-static global `mtk_msdc_host[]` (sd.c:348, `HOST_MAX_NUM == 3`, mt_sd.h:24) and
   returns the msdc0 host. Cross-file consumers already use exactly this extern style
   (`mt_sd_misc.c:101`/`emmc_otp.c:43` extern `mtk_msdc_host[]`; `emmc_otp.c:49`).
3. **CID provenance.** The MMC core reads/decodes the CID once at card init:
   `drivers/mmc/core/mmc.c` — `raw_cid[4]` captured at probe and
   `mmc_decode_cid()` (mmc.c:62; for eMMC v4:
   `cid.serial = UNSTUFF_BITS(resp, 16, 32)`, mmc.c:100) during
   `mmc_init_card()`. sysfs `cid` prints `"%08x%08x%08x%08x"` of `raw_cid`
   (mmc.c:634) and `serial` prints `cid.serial` (mmc.c:647) — matching the live reads
   byte-for-byte. `struct mmc_cid` field set at `include/linux/mmc/card.h:17`;
   `raw_cid` at card.h:288; `cid` at card.h:291.
4. **Timing proof.** `raw_cid`/`cid.serial` are populated at eMMC probe, which happens
   inside `mt_msdc_init` (device_initcall). **All initcalls complete before the kernel
   spawns init**; the WLAN adapter start that invokes `wlanUpdateNetworkAddress` is
   driven by userspace (WMT/Wi-Fi enable), and even the earliest enable path is
   strictly post-init. The `mmc_host_class` is `static` (host.c:48) — there is no
   generic "find mmc0 from anywhere" API — but none is needed: the host is reachable
   via the driver-private, already-exported `msdc_get_host()`. Fail-safe: if the host
   or card pointer were ever unresolved, the helper returns `-ENODEV` and the driver
   behaves exactly as today (uptime fallback). Never worse; never a crash.

### 1.4 Precedence and patch interactions — CONFIRMED clean

- D43's precedence edit in `kalRetrieveNetworkAddress` (factory NVRAM read error, or
  broadcast/zero NVRAM content, with no valid eFUSE ⇒ fallback) is retained verbatim;
  only the fallback's body and name change.
- Series order in `build/kernel-d46.series`: D43 … D45 … D46. D46's gl_kal.c hunk is
  at `kalHifAhbKalWakeLockTimeout` (~lines 773–780); D43's hunks live at ~3228–3300.
  No overlap. In sd.c, the only prior series patches are D20 (hunk @~8565) and D21
  (hunk @~228) — D47's insertion point (~8910) is isolated from both.
- D44 does not exist; next free patch tag is **D47**; next free build wrapper number
  is **83**.

---

## 2. Decision 1 — kernel access to the eMMC CID

### Options evaluated

| Opt | Mechanism | Verdict |
|-----|-----------|---------|
| C1 | New thin helper in sd.c, reusing exported `msdc_get_host()`; extern-called from gl_kal.c | **CHOSEN** |
| C2 | Walk `class_find_device()` on `mmc_host_class` from the WLAN tree | Rejected — `mmc_host_class` is `static` in host.c:48; would require editing MMC core (bigger blast radius than C1, and MTK core diverges from mainline here) |
| C3 | Export `mtk_msdc_host[]` struct pointer into gl_kal.c (extern array, like `emmc_otp.c` does) | Rejected — forces gl_kal.c to include the hardware-register-laden `mt_sd.h` (deep include path across trees) and to know `struct msdc_host` internals; brittle coupling |
| C4 | Kernel reads its own `/sys/block/mmcblk0/device/cid` via `filp_open` | Rejected — sysfs is userspace-mounted by init: same boot-timing defect class as D43. The brief's own lesson. |
| C5 | Parse CID from `struct gendisk`/block layer | Rejected — block layer does not retain the CID; the card struct under the host is the only canonical copy. |

### Decision record (ADR-m6-CID)

- **Decision:** C1 — append one function to sd.c, immediately after
  `EXPORT_SYMBOL(msdc_get_host);` (sd.c:8910), before
  `struct gendisk * mmc_get_disk(struct mmc_card *card)` (sd.c:8912):
  producer **`int msdc_get_boot_emmc_cid(unsigned int raw_cid[4], unsigned int *psn)`**,
  exported. Consumer: `extern` declaration at point of use in gl_kal.c (same
  vendor-tree pattern as `emmc_otp.c`/`mt_sd_misc.c`; both objects are built-in —
  `CONFIG_MTK_COMBO_CHIP_CONSYS_6582=y`, `CONFIG_MMC=y` at q5_defconfig:2364 — so
  link resolution is unconditional; the `EXPORT_SYMBOL` additionally keeps the ABI
  module-clean and greppable).
- **Advantages:** one-line re-use of the proven lookup; no MMC-core edits; no include
  of `mt_sd.h` outside the MSDC tree; lock-free snapshot of post-probe immutable data;
  zero new config; 14 lines of code.
- **Tradeoffs:** crosses the storage→connectivity subsystem boundary (accepted: one
  read-only getter, documented, fail-closed); `msdc_get_host()` emits one
  `KERN_ERR` printk if the boot host is missing (on Q5 it is always present; the
  printk is desirable diagnostics anyway).
- **Consequences:** sd.c gains an export but no behavior change to any existing
  path; nothing in the eMMC request path, suspend/resume, tuning, or dump code is
  touched.
- **Revisit criteria:** never expected. If a future platform moves Wi-Fi identity to
  a different host, the helper's contract (`boot eMMC only`) is the thing to widen,
  not to replace.

**Exact producer code** (Forge: copy verbatim; comment block included):

```c
/*
 * Q5 (m6 stable-mac, D47): expose the boot eMMC card identity (raw CID words and
 * decoded product serial number) as a stable seed for the WLAN driver's
 * deterministic fallback MAC (see q5DeriveStableNetworkAddress() in the conn_soc
 * gl_kal.c). msdc_get_host(MSDC_EMMC, MSDC_BOOT_EN, 0) resolves to msdc0 on q5
 * (arch/arm/mach-mt6582/q5/core/board.c msdc0_hw: host_function = MSDC_EMMC,
 * boot = MSDC_BOOT_EN). card->raw_cid and card->cid.serial are decoded once at
 * probe (mmc_init_card -> mmc_decode_cid) and never change afterwards, so this
 * lock-free snapshot is safe and never issues MMC I/O.
 *
 * Returns 0 on success, -ENODEV while/if the boot eMMC is not enumerated.
 */
int msdc_get_boot_emmc_cid(unsigned int raw_cid[4], unsigned int *psn)
{
    struct msdc_host *host = msdc_get_host(MSDC_EMMC, MSDC_BOOT_EN, 0);

    if (host == NULL || host->mmc == NULL || host->mmc->card == NULL)
        return -ENODEV;
    if (!mmc_card_mmc(host->mmc->card))
        return -ENODEV;

    memcpy(raw_cid, host->mmc->card->raw_cid, 4 * sizeof(unsigned int));
    *psn = host->mmc->card->cid.serial;
    return 0;
}
EXPORT_SYMBOL(msdc_get_boot_emmc_cid);
```

Context anchors for the patch hunk (both unique in sd.c):
```
 EXPORT_SYMBOL(msdc_get_host);
<blank line>
 struct gendisk * mmc_get_disk(struct mmc_card *card)
```
Required identifiers already in scope in sd.c (all verified in-tree):
`struct msdc_host` (own file's type), `msdc_get_host` (defined above at 8885),
`MSDC_EMMC`/`MSDC_BOOT_EN` (mach/board.h via existing includes — used at 2441/3261),
`mmc_card_mmc` (used at 2441), `memcpy`/`-ENODEV` (used throughout).

---

## 3. Decision 2 — MAC derivation (exact byte contract)

### Layout (normative — the host test asserts these exact bytes)

Let `cid[0..15]` be the sixteen CID register bytes in **sysfs `cid` order**
(big-endian bytes of `raw_cid[0]` … `raw_cid[3]`), and `psn = cid.serial`
(u32, decoded by the MMC core):

```
mac[0] = 0x02                                  <- locally administered, unicast (fixed)
mac[1] = cid[2] ^ cid[6] ^ cid[14] ^ cid[15]   <- OID-lo ^ PNM[3] ^ MDT ^ CRC7 fold
mac[2] = (psn >> 24) & 0xff                    <- PSN MSB
mac[3] = (psn >> 16) & 0xff
mac[4] = (psn >>  8) & 0xff
mac[5] = (psn      ) & 0xff                    <- PSN LSB
Abort (return FALSE) iff the producer fails or psn == 0.
```

### Justification

- **Regulatory bits, by construction:** `mac[0] = 0x02` ⇒ bit 0 = 0 (unicast),
  bit 1 = 1 (locally administered) for every possible seed. Passes the existing
  checks (`IS_BMCAST_MAC_ADDR`, `(address[0] & 0x03) == 0x02`-family) always.
- **Stability:** `raw_cid`/`cid.serial` are decoded once at probe and are immutable
  properties of the physical chip. No uptime, no filesystem, no NVRAM.
- **Uniqueness:** `mac[2..5]` are a **bit-for-bit relocation of the 32-bit PSN** —
  an injective map (distinct PSN ⇒ distinct MAC, no hash aliasing). eMMC JEDEC PSNs
  are assigned per physical chip by the manufacturer (Samsung MID `0x90` here).
  `mac[1]` folds four uncorrelated CID fields (OEM-ID low byte, product-name byte 3,
  manufacturing-date byte, CRC7) to discriminate the hypothetical same-PSN edge
  (re-balled/aftermarket silicon) — belt over suspenders, at zero cost.
- **Alternatives considered (ADR-m6-DERIVE):** (d1) pure PSN placement without the
  fold byte — same as chosen minus batch-mix; less discriminating in the residual
  non-Samsung case; (d2) FNV-1a/Jenkins over all 16 CID bytes into 40 bits — good
  avalanche but destroys the injective-in-PSN guarantee and the field-verifiability;
  (d3) random-once + persist to `/data` (D43's approach) — rejected with D43
  (boot-timing unreachable, and non-deterministic across re-flashes). Chosen layout
  maximizes the guarantee for the dominant failure mode (different units of the same
  model ⇒ different PSN ⇒ unconditionally different MAC) while keeping the value
  human-checkable against `/sys/block/mmcblk0/device/serial`.
- **Fleet scale:** even if PSNs were merely pseudorandom, the 40-bit payload would
  give birthday-collision odds of ~0.5 % at 2,300 units; the actual shipment is
  single-digit dev units plus one customer unit, and PSNs are manufacturer-unique
  anyway. Non-issue.

### Expected value on the seeded unit (validation anchor)

CID `90 01 4a 48 38 47 32 64 04 05 03 a1 05 60 51 19`, PSN `0x03a10560`:

```
mac[1] = 0x4a ^ 0x32 ^ 0x51 ^ 0x19 = 0x30
mac    = 02:30:03:a1:05:60
```

Karen: the last four bytes must literally equal the `/sys` serial bytes
(`03:a1:05:60`); byte 1 is the fold — the host test hardcodes this fixture.

**Exact consumer code** (Forge: copy verbatim; replaces the entire D43-inserted
function in gl_kal.c, §4):

```c
/* Q5 (m6 stable-mac, D47): deterministic fallback MAC.
 *
 * Q5 units have no factory/eFUSE MAC and firmware reports
 * fgIsEmbbededMacAddrValid == FALSE, so the driver historically fell through to
 * the uptime-derived 00:08:22:xx:xx:xx address and drifted on every WLAN
 * re-initialisation (UniFi observed three addresses in one evening).  The D43
 * /data/misc/wifi/q5-stable-mac file fallback was unreachable exactly when it
 * mattered (WLAN init precedes the /data mount at cold boot) and is superseded
 * by this deterministic seed: the boot eMMC CID, decoded once by the MMC core
 * at probe (mmc_init_card -> mmc_decode_cid), which is complete before kernel
 * initcalls finish and immutable per physical chip.
 *
 * Layout (cid[] = sysfs cid byte order; psn = cid.serial):
 *   mac[0] = 0x02                                  locally administered, unicast
 *   mac[1] = cid[2] ^ cid[6] ^ cid[14] ^ cid[15]   OEM/PNM/MDT/CRC fold
 *   mac[2..5] = psn MSB..LSB                        per-chip eMMC serial
 * Distinct PSN => distinct MAC by construction.  Fails closed: FALSE hands the
 * caller the pre-m6 uptime behaviour, never an invalid address.
 */
extern int msdc_get_boot_emmc_cid(unsigned int raw_cid[4], unsigned int *psn);

static BOOLEAN
q5DeriveStableNetworkAddress(PARAM_MAC_ADDRESS *prMacAddr)
{
    unsigned int raw_cid[4];
    unsigned int psn;
    UINT_8 cid[16];
    int i;

    if (msdc_get_boot_emmc_cid(raw_cid, &psn) != 0 || psn == 0)
        return FALSE;

    for (i = 0; i < 4; i++) {           /* big-endian bytes, sysfs cid order */
        cid[i * 4 + 0] = (UINT_8)(raw_cid[i] >> 24);
        cid[i * 4 + 1] = (UINT_8)(raw_cid[i] >> 16);
        cid[i * 4 + 2] = (UINT_8)(raw_cid[i] >> 8);
        cid[i * 4 + 3] = (UINT_8)(raw_cid[i]);
    }

    prMacAddr[0] = 0x02;
    prMacAddr[1] = cid[2] ^ cid[6] ^ cid[14] ^ cid[15];
    prMacAddr[2] = (UINT_8)(psn >> 24);
    prMacAddr[3] = (UINT_8)(psn >> 16);
    prMacAddr[4] = (UINT_8)(psn >> 8);
    prMacAddr[5] = (UINT_8)(psn);

    DBGLOG(INIT, INFO, ("Q5 stable MAC %02x:%02x:%02x:%02x:%02x:%02x from eMMC CID\n",
            prMacAddr[0], prMacAddr[1], prMacAddr[2],
            prMacAddr[3], prMacAddr[4], prMacAddr[5]));
    return TRUE;
}
```

Types: `BOOLEAN`, `UINT_8`, `PARAM_MAC_ADDRESS`, `DBGLOG` all resolve via the
pre-existing gl_kal.c includes (`gl_os.h`/`precomp.h`, ~lines 685–687); `CFG_SHOW_MACADDR_SOURCE`
is 1 (config.h:1509) and INIT/INFO logging is enabled for the init phase. The
`extern` decl placement directly above the function matches the vendor-tree
convention (`emmc_otp.c:43`). Context: `kalRetrieveNetworkAddress` runs in the
adapter-start (process) context; the helper is non-blocking, so context is a
non-issue regardless.

---

## 4. Decision 3 — placement (supersede D43; one choke point; kill the `/data` read)

### Options evaluated

| Opt | Where the deterministic MAC lands | Verdict |
|-----|-----------------------------------|---------|
| P1 | **Rewrite D43's fallback in gl_kal.c** (`q5ReadPersistentNetworkAddress` → `q5DeriveStableNetworkAddress`), same call site, same precedence; `wlanUpdateNetworkAddress()` untouched | **CHOSEN** |
| P2 | Modify the dynamic branch inside `wlanUpdateNetworkAddress()` (wlan_lib.c) | Rejected — duplicates the derivation site (the `kalRetrieveNetworkAddress`-returns-TRUE-but-invalid corner also needs coverage), splits ownership across common/os-linux layers, and touches the shared fw-cmd composition function for no benefit |
| P3 | Keep D43's `/data` read as secondary after CID derive | Rejected — CID derive cannot disagree with itself; a file-based override reintroduces the drift vector (fresh flash changes the MAC). Eric's lock says the file approach is out. |
| P4 | Keep D43's `/data` read as **primary** before CID derive | Rejected — same drift vector; the file must become irrelevant. |

### Fate of the existing `/data` artifacts — explicit decision (ADR-m6-PLACE)

- **Kernel: REMOVE.** The D47 patch deletes `q5ReadPersistentNetworkAddress()` and
  every mention of `/data/misc/wifi/q5-stable-mac` from gl_kal.c. The string must
  grep-fail post-patch (build gate §5.6.2).
- **Userspace: KEEP, inert, this wave.** `build/q5-wifi-address.sh` /
  `build/q5-wifi-address.rc` stay in the shipped system image in v1.0.3 and keep
  creating the file harmlessly (nothing reads it). Removing them requires a
  system-image rebuild cycle that is explicitly out of this milestone's scope;
  logged as a next-wave entry point (§12). One `git grep q5-stable-mac` sweep next
  wave touches `build/q5-wifi-address.*`, `build/test_wifi_reconnect.py`, and
  `WIFI-BRINGUP.md`.
- **Migration expectation (document to the user):** the first d47 boot changes the
  MAC exactly once more (from whatever the last D43-epoch value was to the derived
  one) and then never again.

### Integration point (retained from D43 — unchanged logic)

`kalRetrieveNetworkAddress()` (gl_kal.c, D43-patched) already implements exactly the
right precedence and needs only the call-site rename (§5.1 hunk G2):
```c
if (fgIsReadError == TRUE || IS_BMCAST_MAC_ADDR(prMacAddr) ||
        EQUAL_MAC_ADDR(aucZeroMacAddr, prMacAddr)) {
    if (prGlueInfo->prAdapter->fgIsEmbbededMacAddrValid == FALSE)
        return q5DeriveStableNetworkAddress(prMacAddr);   // <- renamed call only
    return FALSE; /* The caller will retain the valid eFUSE address. */
}
```
Factory NVRAM still wins; valid eFUSE still wins; `fgIsMacAddrOverride` still wins;
and when every seed source fails, control returns FALSE and the untouched
wlan_lib.c uptime branch behaves exactly as pre-m6 (fail-closed, never an invalid
or missing MAC).

---

## 5. Implementation specification (Forge: implement EXACTLY this; do not improvise)

### 5.1 Kernel patch — ONE new file: `patches/kernel/D47-stable-emmc-mac.patch`

Generated with `git diff`/`diff -u` `-p1` format applicable by `patch -p1` (the
mechanism `build/prepare_kernel.py` uses — prepare_kernel.py:40). The patch touches
**exactly two files** (enforced by gate §5.6.6):

**Hunk M1 — `drivers/misc/mediatek/mmc-host/mt6582/sd.c`** (producer).
Insert §2's helper + comment + `EXPORT_SYMBOL` after line 8910's
`EXPORT_SYMBOL(msdc_get_host);`, before `struct gendisk * mmc_get_disk(struct mmc_card *card)`.
No other line in sd.c changes. No Makefile/Kconfig change (sd.c is already compiled).

**Hunk G1 — `drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c`** (consumer).
Replace the whole D43-inserted block — from the comment line
`/* Q5 devices without a programmed MAC must not derive it from uptime.` through the
closing `}` of `q5ReadPersistentNetworkAddress` — with §3's comment + `extern` +
`q5DeriveStableNetworkAddress()` verbatim. This removes the
`filp_open`/`vfs_read`/`filp_close`/`set_fs` machinery **from this function only**;
gl_kal.c retains legitimate `filp_open` users elsewhere (firmware loading at
lines 845–876, kalFileOpen at 4209) — do not touch them.

**Hunk G2 — same file**, a few dozen lines later inside `kalRetrieveNetworkAddress`:
rename the call `q5ReadPersistentNetworkAddress(prMacAddr)` →
`q5DeriveStableNetworkAddress(prMacAddr)`. No other token on those lines changes
(the surrounding `if` ladder and comments stay byte-identical, §4).

**Explicitly NOT touched (hunk-level asserts in §5.6):**
- `wlan_lib.c` — `wlanUpdateNetworkAddress()` keeps the OUI/uptime last-ditch branch
  (`u4SysTime = kalGetTimeTick();`, `kalMemCopy(&rMacAddr[3], &u4SysTime, 3);`,
  `0x00/0x08/0x22`) and the fgIsEmbbededMacAddrValid logic at 4639 — greps must FIND,
  unchanged.
- `arch/arm/configs/q5_defconfig` — zero drift.
- Every other file in the tree.

### 5.2 Patch series — new `build/kernel-d47.series`

Byte-exact contents of `build/kernel-d46.series` with one line appended:
```
D47-stable-emmc-mac.patch
```
(d46.series tail currently: `D43-persistent-wifi-fallback-address.patch`,
`D45-kpd-phantom-storm.patch`, `D46-wlan-ahb-isr-window.patch` — D47 lands after D46.
D47's contexts were written against the post-D46 tree; the D45/D46 gl_kal.c and the
D20/D21 sd.c hunks do not intersect, §1.4.)

### 5.3 Build wrapper — new `build/83_kernel_delta_stable_mac.sh`

```bash
#!/usr/bin/env bash
# D47 (m6 stable-mac): deterministic WLAN fallback MAC from the boot eMMC CID.
# Builds the d47 kernel. Never flashes a device.
set -euo pipefail
export Q5_KERNEL_TAG=d47
exec bash "$(dirname "$0")/75_kernel_delta_coherent_dma.sh" "$@"
```
(chmod +x; matches the `82_kernel_delta_power_audio.sh` shape byte-for-byte in style.)

### 5.4 Shared pipeline edits — `build/75_kernel_delta_coherent_dma.sh`

Four minimal edits, ALL additive/conditional (existing tags' behavior must not change):

1. **Tag list** (line 9): `d36|d37|d38|d39|d40|d41|d42|d43|d46` → append `|d47`.
2. **Wi-Fi MAC host test** (lines 27–29): condition `[ "$tag" = d43 ]` →
   `[ "$tag" = d43 ] || [ "$tag" = d47 ]`. (§5.5's auto-detection makes the same
   script correct for both generations.)
3. **m5 invariant block** (line 30): condition `[ "$tag" = d46 ]` →
   `[ "$tag" = d46 ] || [ "$tag" = d47 ]`. All D45/D46 source invariants and
   `test_kpd_filter.py` still hold in the d47 tree (D47 touches neither kpd.c,
   pmic_mt6323.c, mtk_kpd.h, cust_kpd.h, nor the wakelock code), so inheriting the
   whole block is free regression insurance for I8/I9/I12.
4. **New `if [ "$tag" = d47 ]` block** immediately after the d46 block (before the
   `KBUILD_BUILD_USER` export line), containing §5.6's gates.

### 5.5 Host test update — `build/test_wifi_mac.py` + new `tests/wifi_mac_host_d47.c`

**test.py change (tiny, auto-detecting):** after reading the (patched) gl_kal.c
source, choose by presence:
```python
if 'q5DeriveStableNetworkAddress' in source:
    signatures = ['static BOOLEAN\nq5DeriveStableNetworkAddress(',
                  'BOOLEAN\nkalRetrieveNetworkAddress(']
    template_name = 'wifi_mac_host_d47.c'
else:
    signatures = ['static BOOLEAN\nq5ReadPersistentNetworkAddress(',
                  'BOOLEAN\nkalRetrieveNetworkAddress(']
    template_name = 'wifi_mac_host.c'
```
Then the existing extract→substitute→compile(`-fsanitize=address,undefined -Werror`)
→run flow, unchanged, against
`tests/<template_name>`. The legacy `tests/wifi_mac_host.c` stays **untouched** so the
frozen d43 workflow still rebuilds green.

**New template `tests/wifi_mac_host_d47.c`** — same harness skeleton as the legacy one
(drop the `struct file`/`filp_open`/`vfs_read`/`filp_close`/`get_fs`/`set_fs`/`get_ds`
mocks entirely; keep `kalCfgDataRead16` and the glue/adapter structs verbatim), plus:

```c
#define DBGLOG(...) ((void)0)
static unsigned int mock_cid[4], mock_psn;
static int msdc_fail, msdc_calls;
static int msdc_get_boot_emmc_cid(unsigned int out[4], unsigned int *psn) {
    msdc_calls++;
    if (msdc_fail) return -19;
    memcpy(out, mock_cid, sizeof(mock_cid));
    *psn = mock_psn;
    return 0;
}
```
`reset()` must seed the live-unit fixture:
`mock_cid = {0x90014a48, 0x38473264, 0x040503a1, 0x05605119}; mock_psn = 0x03a10560;
msdc_fail = msdc_calls = 0;`

Mandatory assertions (all must pass; add more freely):
- T1 factory NVRAM present → returns factory bytes; `msdc_calls == 0`.
- T2 eFUSE valid + NVRAM zeroed → FALSE; `msdc_calls == 0` (caller retains eFUSE).
- T3 NVRAM zeroed, no eFUSE → TRUE; out == `{0x02,0x30,0x03,0xa1,0x05,0x60}`;
  `msdc_calls == 1`. **This is the seeded device's expected address — hardcoded.**
- T4 multicast NVRAM, no eFUSE → TRUE; same derived bytes.
- T5 NVRAM read error, no eFUSE → TRUE; same derived bytes.
- T6 `msdc_fail=1` → FALSE (uptime fallback delegated to caller).
- T7 `mock_psn=0` with msdc_fail=0 → FALSE.
- T8 two consecutive fallback calls → identical bytes (determinism).
- T9 for `mock_psn` in `{0x00000001, 0x80000000, 0xffffffff}`: fallback TRUE and
  `(out[0] & 3) == 2` (LAA+unicast invariant holds for arbitrary seeds).
- T10 `fgIsMacAddrOverride=TRUE` → override bytes; `msdc_calls == 0`.
- T11 byte contract: on the fixture, `out[2..5] == big-endian bytes of mock_psn`.

### 5.6 d47 build gates (the new block from §5.4.4 — build aborts on any failure)

1. `grep -q 'q5DeriveStableNetworkAddress' gl_kal.c` — consumer present.
2. `! grep -q '/data/misc/wifi/q5-stable-mac' gl_kal.c` AND
   `! grep -q 'q5ReadPersistentNetworkAddress' gl_kal.c` — D43 file path fully removed
   (targeted greps; gl_kal.c legitimately keeps other `filp_open` users, §5.1).
3. `grep -q 'int msdc_get_boot_emmc_cid' sd.c` AND
   `grep -q 'EXPORT_SYMBOL(msdc_get_boot_emmc_cid)' sd.c` — producer present/exported.
4. `grep -q 'return q5DeriveStableNetworkAddress(prMacAddr);' gl_kal.c` AND
   `grep -q 'return FALSE; /\* The caller will retain the valid eFUSE address. \*/'
   gl_kal.c` — precedence ladder intact.
5. wlan_lib.c last-ditch branch untouched: `grep -q 'u4SysTime = kalGetTimeTick();'`
   AND `grep -q 'kalMemCopy(&rMacAddr\[3\], &u4SysTime, 3);'` AND
   `grep -q 'rMacAddr\[1\] = 0x08;'` (all must FIND, in wlan_lib.c);
   `grep -q 'fgIsEmbbededMacAddrValid   = (BOOLEAN)prEventNicCapability->ucMacAddrValid;'`
   must FIND (spacing: match the file's actual column alignment — verify by reading
   line 4639 before writing the grep).
6. **Scope gate:** the patch's file set is exactly the permitted two:
   ```bash
   files=$(grep '^--- a/' "$repo/patches/kernel/D47-stable-emmc-mac.patch" | sort -u)
   expect=$(printf '%s\n' \
     '--- a/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c' \
     '--- a/drivers/misc/mediatek/mmc-host/mt6582/sd.c' | sort)
   [ "$files" = "$expect" ] || { echo "D47 scope gate failed" >&2; exit 1; }
   ```
7. `! grep -q -- '^--- a/arch/arm/configs/' patches/kernel/D47-stable-emmc-mac.patch`
   (no defconfig layer at hunk level).
8. Config-drift outcome check comes free via the existing JUMP_LABEL/RODATA greps;
   additionally assert `grep -q '^CONFIG_MTK_COMBO_CHIP="CONSYS_6582"$' q5_defconfig`
   and `grep -q '^CONFIG_MMC=y$' "$work/build/.config"`.
9. Run `python3 build/test_wifi_mac.py "$kernel"` — via the §5.4.2 edit (d47 branch).
10. `build/test_kpd_filter.py` and the touch-key protocol gate already run inside the
    inherited m5 block and the pre-existing per-tag gate lines — no extra call needed.

### 5.7 `patches/kernel/DELTA-NOTES.md` — append verbatim-format entry

```
## D47 (m6 stable-mac: deterministic WLAN fallback MAC from boot eMMC CID)
- Problem: fallback MAC derived from uptime (wlan_lib.c dynamic branch) —
  UniFi saw three 00:08:22:xx:xx:xx addresses in one evening; D43's /data file
  fallback is unreachable before the /data mount at cold boot.
- Change: gl_kal.c replaces q5ReadPersistentNetworkAddress() with
  q5DeriveStableNetworkAddress() (eMMC CID/PSN-derived 02:XX:PSN32); sd.c gains
  exported msdc_get_boot_emmc_cid() helper (msdc_get_host(MSDC_EMMC, MSDC_BOOT_EN, 0)
  + raw_cid/cid.serial snapshot). wlanUpdateNetworkAddress() untouched; uptime
  branch remains as last-ditch only.
- Invariants asserted by build/83 gates:
  (1) /data/misc/wifi/q5-stable-mac and q5ReadPersistentNetworkAddress absent from
      gl_kal.c (greps must FAIL);
  (2) q5DeriveStableNetworkAddress present; precedence ladder in
      kalRetrieveNetworkAddress intact (factory/eFUSE/override still win);
  (3) msdc_get_boot_emmc_cid present and EXPORT_SYMBOLed in sd.c;
  (4) wlan_lib.c uptime branch + fgIsEmbbededMacAddrValid assignment unchanged
      (greps must FIND);
  (5) D47.patch touches exactly gl_kal.c + sd.c; no arch/arm/configs hunk;
  (6) m5 invariants (D45/D46 gate block, test_kpd_filter.py, touch-key protocol
      gate) all re-run and pass; q5_defconfig diff vs d46 build EMPTY;
  (7) build/test_wifi_mac.py host suite passes incl. hardcoded live-unit fixture
      02:30:03:a1:05:60 for CID 90014a4838473264040503a105605119.
- Rationale: .specs/bob-m6-stable-mac-spec.md §2–§4 (ADR-m6-CID / ADR-m6-DERIVE /
  ADR-m6-PLACE). Root cause: .specs/hermes-brief-v1.0.3-stable-mac.md.
```

### 5.8 Files Forge must NOT touch in this milestone

- `wlan/common/wlan_lib.c`, `wlan/os/linux/hif/**`, `gl_init.c`, `gl_kal.h`,
  `config.h` — the connectivity tree outside the two gl_kal.c hunks.
- `drivers/mmc/**` (MMC core) and every other file in `mmc-host/mt6582/` (dbg.c,
  mt_dump.c, mt_sd_misc.c, emmc_otp.c, sdio_autok*, mt_sd.h, Makefiles).
- `drivers/input/**`, `drivers/misc/mediatek/keypad/**`,
  `drivers/misc/mediatek/power/**`, audio/touch/FM/codec anything (D1–D46 shipped).
- `build/q5-wifi-address.sh`, `build/q5-wifi-address.rc`, `build/q5-wifi-reconnect.sh`,
  `build/test_wifi_reconnect.py`, `tests/wifi_mac_host.c` (legacy template stays for
  d43 rebuilds), `WIFI-BRINGUP.md` — next wave (§12).
- NVRAM/calibration/eFUSE/protected partitions — no write path is added, ever (I13).
- `q5_defconfig` and every Kconfig/Makefile.

### 5.9 Build invocation (Forge)

```
Q5_BUILD_WORK=/root/q5-build-d47 bash build/83_kernel_delta_stable_mac.sh \
    /root/q5-kernel-reference /path/to/boot-before.img
# emits out/boot-d47.img (+ .sha256) — never flashes
```

---

## 6. Observability & deployment

- **Boot log line:** one `Q5 stable MAC 02:...:.. from eMMC CID` INIT/INFO print per
  adapter start (`dmesg | grep 'Q5 stable MAC'`) — presence/absence is itself the
  field diagnostic ("derived" vs "still drifting").
- **Field cross-check without logs:** last four MAC bytes ==
  `/sys/block/mmcblk0/device/serial` bytes; byte0 == `02`.
- **UniFi side:** client history must stop accumulating new identities; DHCP lease
  must become sticky.
- **Deployment:** kernel-boot-image-only delivery via the existing TWRP path
  (boot image swap; no system/userdata/NVRAM writes). Rollback = reflash the
  v1.0.1 (d46) boot image — no persistent state exists to unwind.

---

## 7. Validation specification (Karen baseline — expand freely)

### 7.1 Pre-flash gates (offline; Forge runs, Karen may replay)

- G-B1: `83_kernel_delta_stable_mac.sh` completes; all §5.6 gates pass; the
  inherited m5 gate block and touch-key protocol gate pass; `test_wifi_mac.py`
  (d47 branch) passes all T1–T11 on the real extracted kernel functions under
  ASan/UBSan.
- G-B2: defconfig sanity — built `.config` has `CONFIG_MMC=y`,
  `CONSYS_6582` selection; JUMP_LABEL off / DEBUG_RODATA on (existing gate).
- G-B3: patch provenance — `D47-stable-emmc-mac.patch` sha256 recorded in
  `out/d47-prepare.log` (`prepare_kernel.py` identity block) and series file ==
  d46.series + one line.

### 7.2 Functional gates (device, post boot-image flash)

| Gate | Procedure (adb) | Pass |
|------|-----------------|------|
| M1 identity shape | `ip link show wlan0` (or `cat /sys/class/net/wlan0/address`) | first byte `02`; last four bytes equal `cat /sys/block/mmcblk0/device/serial` byte-for-byte (seed unit: `02:30:03:a1:05:60`) |
| M2 cold-boot stability | 5× full power-off/on, record MAC each boot | all five identical |
| M3 reconnect stability | 10× Wi-Fi toggle + 3× AP re-association; record MAC | identical throughout; one `dmesg` derive line per start |
| M4 router stickiness | UniFi client history + DHCP leases over the M2/M3 window | single client identity; lease re-used/renewed (no new IP per reconnect) |
| M5 derive provenance | `dmesg \| grep 'Q5 stable MAC'` | ≥1 hit, value matches M1 |
| M6 Wi-Fi regression (I6) | associate; ping gateway ×5; HTTPS GET 200 | pass as v1.0.1 |
| M7 m5 spot checks (I8/I12) | VOL± adjust media; 15-min screen-off soak: `event0*`/`WLAN AHB ISR` holds within v1.0.1 thresholds | pass |
| M8 touch/Home/USB smoke (I1/I5) | tap/swipe + bezel Home + adb/MTP 4 KiB sha | pass |
| M9 migration note | first d47 boot MAC vs v1.0.1-era MAC | documented one-time change, then stable (expected, tell user) |

### 7.3 Failure/abuse cases to include

- Corrupt-seed simulation is host-side only (T6/T7) — on device, eMMC CID loss is
  physically implausible; if it ever occurred the device would boot with today's
  uptime behavior (no worse than v1.0.1, never an invalid MAC, no crash). Verify by
  code review that no NULL dereference path exists (helper checks all three pointers;
  consumer checks the return code and `psn`).
- eMMC replaced/mainboard swap: MAC follows the eMMC (new identity once) — correct
  and documented behavior; the eMMC IS the device's root of identity.
- Two units side-by-side on the same AP: distinct MACs (spot-check if a second unit
  is reachable; uniqueness is injective in PSN by construction, §3).

---

## 8. Risks, open items, revisit criteria

- **R1 (low):** `msdc_get_boot_emmc_cid` resolves the *boot* eMMC by board flag, not
  by index — correct on Q5 by construction (§1.3.1) and independent of MSDC probe
  ordering between hosts. Revisit only if a future board wires eMMC off msdc0
  (helper still returns the MSDC_EMMC+boot host — correct by the same flag).
- **R2 (info):** one-time MAC migration on first d47 boot (§4 ADR-m6-PLACE). Router
  mints one final new lease; afterwards identity is permanent.
- **R3 (info):** PSN collision across units would collide MACs in the last four
  bytes; mitigated by manufacturer PSN assignment discipline + the fold byte (§3).
  Detectable in the field (two Q5s, same MAC) — none expected.
- **R4 (accepted):** the inert `/data/misc/wifi/q5-stable-mac` file continues to be
  created by userspace in v1.0.3 (nothing reads it). Removed next wave (§12) with the
  system-image cycle it requires.
- **R5 (info):** P2P/SoftAP virtual-interface addresses derive from the adapter base
  MAC firmware-side; with a stable base they are expected stable. Karen: observe
  p2p0 address across one toggle during M3 (no code change planned; note only).
- **Open (out of scope, Hera-tracked):** `wifi_sleep_policy=0` baked default (system
  image); Kindle APK side-load; WOWLAN power rework (m5 §8/W4, deferred).

---

## 9. Acceptance criteria (release gate v1.0.3, kernel portion)

1. G-B1..G-B3 pass; `out/boot-d47.img(.sha256)` exists; manifests sha-pinned.
2. Device gates M1, M2, M3, M5 pass in one session; M4 confirmed on the user's UniFi
   within 48 h of normal use (single identity, IP stable across reconnects).
3. M6–M8 — no regression on Wi-Fi, m5 power/volume, touch/Home, USB surfaces
   (invariants I1–I13 hold).
4. DELTA-NOTES.md D47 entry present; series = d46 + D47; wrapper 83 exists and is the
   only pipeline change beyond the four §5.4 line edits.
5. No writes to NVRAM/calibration/eFUSE/protected partitions anywhere in the delta
   (asserted by the §5.6.6 scope gate: two files only).

## 10. ADR index

- **ADR-m6-CID** (§2): exported `msdc_get_boot_emmc_cid()` in the MSDC host driver,
  consumed via extern in gl_kal.c; rejected MMC-core class walk (static class),
  raw host-struct coupling, sysfs-read (boot-timing — the D43 lesson), block-layer
  fishing.
- **ADR-m6-DERIVE** (§3): fixed `0x02` + fold byte + verbatim 32-bit PSN placement;
  injective in PSN, field-verifiable; rejected pure-PSN (no batch mix), FNV/Jenkins
  hash (loses injectivity + verifiability), random-once-persist (the D43 failure).
- **ADR-m6-PLACE** (§4): supersede D43 at its own call site in gl_kal.c; delete the
  `/data` read from the kernel; keep userspace artifacts inert this wave; uptime
  branch stays as last-ditch; precedence (factory > eFUSE/embedded > override >
  deterministic fallback > uptime) unchanged.

## 11. Untouched-surface list (hunk-verifiable; §5.6 gates)

`wlan_lib.c` (uptime branch + capability assignment), `gl_init.c`, `gl_kal.h`,
`hif/ahb/*`, all of `drivers/mmc/`, all other `mmc-host/mt6582/*`, kpd/pmic/touch/
audio/FM/codec/USB/camera (D1–D46), `arch/arm/configs/q5_defconfig`, all
Kconfig/Makefile files, `build/q5-wifi-address.*`, `build/test_wifi_reconnect.py`,
`tests/wifi_mac_host.c`, ramdisk patches, system-image pipeline scripts. NVRAM,
calibration, eFUSE, and every protected partition: untouched and unwritten, as locked.

## 12. Remaining entry points (next wave — not this milestone)

1. **D43 userspace cleanup:** remove `build/q5-wifi-address.sh` + `.rc` from the
   system image and pipeline; delete the file reference from
   `build/test_wifi_reconnect.py`; update `WIFI-BRINGUP.md` (single `git grep
   q5-stable-mac` sweep; needs a system-image rebuild cycle).
2. **`wifi_sleep_policy=0` baked default** — already coded in
   `build/apply_system_defaults.py` / `q5_runtime_defaults.py`; ships with the next
   system-image rebuild (Hera-tracked).
3. **Kindle app** — independent APK side-load, no kernel involvement (Hera-tracked).
4. **R5 observation:** p2p0/SoftAP address stability across one Wi-Fi toggle — report
  only; code change only if observed unstable.
5. **m5 §8 residuals:** WOWLAN-based WLAN suspend integration (W4-class work) and
   optional telephony-package hygiene diet — revisit only on new power evidence.

(End of spec — Final Review Checklist: requirements satisfied ✓; existing
functionality preserved I1–I13 ✓; evidence re-verified from source incl. producer
symbol `msdc_get_host` (sd.c:8885, EXPORT_SYMBOL:8910), board wiring (board.c:515–
541), CID decode (mmc.c:62/100), timing (initcalls-complete-before-init) ✓;
alternatives evaluated C1–C5 / P1–P4 / d1–d3 ✓; tradeoffs documented ✓; security
(no NVRAM writes, no new attack surface, fail-closed) ✓; performance (zero-runtime-
cost snapshot, no MMC I/O) ✓; observability §6 ✓; testability host T1–T11 + device
M1–M9 ✓; extensibility (single helper contract) ✓; risks §8 ✓; Forge guidance §5 ✓;
Karen plan §7 ✓.)
