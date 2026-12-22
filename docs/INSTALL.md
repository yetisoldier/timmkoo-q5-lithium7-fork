# Install Lithium 7 on Q5 Gen 7 (Q5 Mint)

Only for the **MT6582, 480×800 Mint-style Q5 with one front Home circle**.
Read the README's compatibility and known-limits sections first.

## Prepare

1. Charge the Q5. Use a reliable USB data cable and keep the computer powered
   and awake throughout the write.
2. **Back up personal files externally before wipe.** A clean install erases
   internal apps, logins, recordings and files, including keys for adopted/
   encrypted microSD storage. **Remove portable microSD cards.**
3. Download the firmware ZIP and matching `.zip.sha256` sidecar for the version
   you choose from [Releases](https://github.com/yetisoldier/timmkoo-q5-lithium7-fork/releases).
   v1.0.1 is the last complete stable bundle; v1.0.5 is experimental. GitHub's
   automatic **Source code** ZIP is not firmware.
4. Compare the **entire** SHA-256 with that version's sidecar, then extract.
   For the experimental v1.0.5 bundle on Windows:

   ```powershell
   Get-FileHash .\Q5-Gen7-Lithium7-v1.0.5.zip -Algorithm SHA256
   ```

   A mismatch is a stop condition; do not flash the archive.

The bundle contains raw images, not an OTA. **Do not use TWRP Install ZIP.**
It does not repartition the Q5 or install a recovery.

## Method 1: Start from OEM firmware (no ADB required)

This path was exercised from stock **Q5-WV8.02, MT6582/j5052**, through WV8.00 and TWRP, to the v1.0.5 clean install. The enclosure and Home button do not establish compatibility. If you cannot confirm the chipset and matching live eMMC layout, stop.

### 1. Set up SP Flash Tool and back up the stock device

1. The tested build is **SP Flash Tool v5.1648 Linux x86-64** in console mode. The [archived third-party distribution](https://web.archive.org/web/20230308164639if_/https://spflashtool.com/download/SP_Flash_Tool_v5.1648_Linux.zip) has SHA-256 `9c9c57405ee35044e41d7958cfbd01232107101ec5cec03539d33438cbe38b4b`. Use its bundled `MTK_AllInOne_DA.bin`. Set up Linux USB permissions for the flash-mode device and Android ADB separately. If startup reports a missing compatibility library, keep that library local to the tool rather than replacing system libraries.
2. Check your **live** partition table and flash geometry against the [matching reference bootstrap scatter](spft/MT6582_live_scatter.txt), including the [readback layout below](#reference-readback--layout-verification). That scatter is the one used for the bootstrap; it is not byte-identical to the final release scatter, and it is not a way to detect the live layout. Do not use the full T-ROM scatter. **Never accept Format All or Firmware Upgrade, even if SP Flash Tool suggests it after a PMT mismatch.**
3. Before any write, make a **readback-only** backup of your stock BOOTIMG, ANDROID, LOGO and RECOVERY. In the GUI: **Readback → Add**, select a private output path, enter the verified region, start and length, then click **Read Back** before connecting the fully powered-off Q5 without buttons. Privately back up the verified factory/calibration regions, boot chain and tables too. Verify readback success, lengths and SHA-256. Do not publish full dumps or unit-specific data. The [public Q5-WV8.02 stock backup](https://github.com/yetisoldier/timmkoo-q5-lithium7-fork/releases/tag/oem-mint-mt6582-stock-backup) is a four-image reference, not a universal rollback, nor a substitute for your own backup. Only the same unit's stock RECOVERY restore was individually verified in this procedure.
4. The two console examples below pair **Download Only** with **Readback**, as used on the reference Q5. Copy each template to your working folder and replace every `/REPLACE/` path with the correct absolute input or a fresh output filename in an existing directory. Do not change the enabled partitions, regions or extents. Start it from the tool directory with `LD_LIBRARY_PATH="$PWD/lib:$PWD" ./flash_tool -i /absolute/path/to/job.xml`. Confirm the tool says it is searching before triggering USB. If using the equivalent GUI controls, run a separate readback-only job after each write and before normal boot. Never disconnect during an active transfer.

### 2. Boot WV8.00 to obtain working ADB

1. Get `TIMMKOO_Q5_MINT.zip` from [Sendew's Q5 Mint v1.0 release](https://github.com/Sendew/TIMMKOO-Q5-Mint-Custom-ROM/releases/tag/v1.0). Verify the archive and its two extracted images against these exact tested values. The archive's internal SYSTEM checksum entry disagrees with its actual member; stop if your actual archive or either image differs from these values.

   | File | SHA-256 |
   |---|---|
   | `TIMMKOO_Q5_MINT.zip` | `2612c89cbcce51863a6db4158120eebee3102c3dcecd65f75b9286544dc5b2b1` |
   | Mint `boot.img` | `9a545c203ad6aec02fe3a9a944987704a66cfb5d73c45bcf684892be2ad11a58` |
   | Mint `system.img` | `ba1b9b916eaf978c2084a7037ade6f2e1ec4de9dd67b392f82a29aca60b3c56a` |

2. Use the [WV8.00 console template](spft/wv800.xml.example). In GUI terms: **Download Only**, select **BOOTIMG** and **ANDROID** only, pointing them at Mint `boot.img` and `system.img`, respectively. Leave LOGO, RECOVERY, PRELOADER, MBR/EBR, UBOOT/LK, SEC_RO, NVRAM and all other partitions unchecked. Arm the tool, then connect the fully powered-off device without holding buttons.
3. Require **Download Succeeded** and full **Readback Succeeded**. Compare both outputs byte for byte with their source images (`cmp` on Linux, or compare SHA-256). Once the flasher is finished and disconnected, power on with **Power alone**. Run `adb devices -l` and use the displayed serial in the following commands; recheck it after each re-enumeration.

   ```sh
   adb -s YOUR_SERIAL shell getprop ro.build.display.id
   adb -s YOUR_SERIAL reboot recovery
   ```

   The first command must return `Q5 Mint - WV8.00` from a responsive Android shell. The second should take the player to the red-triangle Android robot in **stock recovery**. Do not choose any wipe. If the intermediate does not boot or the recovery screen does not appear, stop and diagnose before writing again.

### 3. Flash only TWRP, then enter it from WV8.00

1. Get [the porter's MT6582 T-ROM V.2.3 without Flashtool archive](https://drive.google.com/file/d/173jifmO8o9_oJve_XStoZnzlpfV4np9n/view), SHA-256 `eaaa9049f0fa6f7fd46a0aa128148720e6065fb7374be5eee03a549c8581a39f`. Extract only its standalone `recovery.img` (9,863,168 bytes; SHA-256 `8f4d1b1f16c36a79a4a92582e2f291d526582ad11a8acfbfd9d7d4a670871fb8`). Do not flash `recovery_bthdr.img` or the rest of T-ROM.
2. Use the [TWRP console template](spft/twrp.xml.example), or select **Download Only** with **RECOVERY alone** enabled and mapped to the verified image. With USB connected and the player still at stock recovery, arm the flasher and confirm it is listening. Press and release the **reset pinhole once**, without either volume button. This triggers flash mode, not the recovery menu.
3. Wait for download and readback success. Compare the first **9,863,168 bytes** from RECOVERY at `0x4180000` in EMMC_USER with the source image. The readback for this comparison is the exact written extent, not the full 16 MiB partition. Stop on any mismatch.
4. After the tool disconnects, boot with **Power alone**, confirm WV8.00 in Android again, and issue `adb -s YOUR_SERIAL reboot recovery`. Wait for the TWRP menu and swipe to allow modifications if prompted. Verify with `adb devices -l` (state `recovery`) and `adb -s YOUR_SERIAL shell 'getprop ro.twrp.version; id; cat /proc/dumchar_info'` (TWRP `3.6.0_9-0`, `uid=0`, matching layout). The USB label can be misleading; a responsive ADB recovery shell and the TWRP menu are the checks. No volume-button sequence is required for this route.

Continue immediately to **Method 2's clean installation**. WV8.00 is only a bootstrap, not the final firmware.

## Method 2: existing compatible TWRP and ADB (Method A)

This is the automated route for devices already running compatible TWRP **3.6.0_9-0**. You need Python **3.11+** and Android platform-tools ([SDK Platform-Tools](https://developer.android.com/studio/releases/platform-tools)).

1. If Android is running, enable USB debugging, approve your computer, then:

   ```text
   adb reboot recovery
   adb devices
   ```

   Wait for `recovery` beside the serial.
2. Open a terminal in the extracted release folder, substitute your serial.
   **For a clean installation** (required when coming from Mint/another ROM):

   ```text
   python install-adb-recovery.py --serial YOUR_SERIAL --factory-reset --reboot
   ```

   **To upgrade v1.0.4 to v1.0.5 without erasing apps, accounts, files or
   adopted-storage keys**, use this instead:

   ```text
   python install-adb-recovery.py --serial YOUR_SERIAL --upgrade --reboot
   ```

   The installer checks the installed version and private data/key fingerprints.
   This v1.0.5 bundle supports a data-preserving upgrade **only from v1.0.4**.
3. Keep USB connected until boot, logo and system each report **Readback verified**, followed by **Installation and bounded readback verification complete.** Only the clean route formats internal data and clears cache. Do not bypass a failed assertion.
4. Allow several minutes for first boot and complete Android setup. Check the installed build in Settings. With authorised ADB, `adb shell getprop sys.boot_completed` should return `1`; the expected Android version is 7.1.2 / API 25. Re-authorise the host after the reset if you plan to sideload apps.

## Reference: Readback & Layout Verification

For those verifying flash geometry or performing manual backups, use the **Readback** tab in SP Flash Tool. Refer to the `EMMC_USER` scatter linear offsets (not Android `dd` offsets).

| Partition | Start Offset | Size |
|---|---|---|
| **BOOTIMG** | `0x3180000` | `0x1000000` |
| **RECOVERY** | `0x4180000` | `0x1000000` |
| **LOGO** | `0x5800000` | `0x300000` |
| **ANDROID** | `0x6500000` | `0x33400000` |

**Note:** `CACHE` starts at `0x39900000` and `USRDATA` at `0x41700000`. Do not attempt to read device-specific private/calibration regions from guessed offsets.

## After installation

- Navigation buttons start visible. Change **Settings → Buttons → Show
  navigation buttons** if desired.
- Physical Home: tap Home, double-tap Back, hold Recent Apps.
- Choose **Transfer files** in USB options to copy media.
- Plug in headphones as the FM antenna and tune a local station.
- After a clean install, follow the [optional app guide](OPTIONAL-CLIENTS.md) and sign in afresh. The apps and Google Play services are not bundled.
- The installer does not format a removable card. A previously adopted card may require reformatting for reuse, which erases it.

## Troubleshooting

- **USB Connection:** If the device is not detected, distinguish between "no permissions" (Linux host needs a udev rule) and "unauthorized" (unlock the device and "Allow USB debugging").
- **First Boot:** Takes longer than usual. If startup fails, return to recovery, check that all three images match this release, and confirm you used the appropriate clean-install or supported-upgrade mode.
- **Recovery:** If you see a red triangle during boot, you are in STOCK recovery. Do not wipe. Use the SP Flash Tool method to flash TWRP.

Keep your own original/Mint backup. The public OEM backup and `reference-firmware` archive are not universal rollback packages. If a transfer is interrupted, treat the affected partition as incomplete; inspect the log before doing anything else. Report reproducible issues without private data. If you have previously used a direct-final SP Flash Tool install, do not substitute it for this OEM bootstrap; use the verified TWRP installer here.
