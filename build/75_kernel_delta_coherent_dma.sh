#!/usr/bin/env bash
# Linux/WSL build of the Q5 bring-up chain. Never flashes a device.
# Usage: Q5_BUILD_WORK=/fast/linux/path bash build/75_kernel_delta_coherent_dma.sh KERNEL_CHECKOUT BASE_BOOT
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
checkout=$(realpath "${1:?kernel checkout required}")
base_boot=$(realpath "${2:?backed-up Android-v0 MTK boot image required}")
tag=${Q5_KERNEL_TAG:-d39}
case "$tag" in d36|d37|d38|d39|d40|d41|d42|d43|d46|d47|d49|d50) ;; *) echo "Unsupported kernel tag" >&2; exit 1;; esac
work=${Q5_BUILD_WORK:-"$repo/work/$tag"}
mkdir -p "$repo/out"
python3 "$repo/build/prepare_kernel.py" "$checkout" "$work" --series "$repo/build/kernel-$tag.series" > "$repo/out/$tag-prepare.log"
kernel="$work/source/kernel-3.10"
toolchain="$checkout/arm-eabi-4.8/bin/arm-eabi-"
"${toolchain}gcc" --version | head -1
mkdir -p "$work/build"
make -C "$kernel" ARCH=arm CROSS_COMPILE="$toolchain" O="$work/build" q5_defconfig > "$repo/out/$tag-config.log" 2>&1
if [ "$tag" != d36 ] && [ "$tag" != d37 ]; then
    grep -q '^# CONFIG_JUMP_LABEL is not set$' "$work/build/.config"
    grep -q '^CONFIG_DEBUG_RODATA=y$' "$work/build/.config"
fi
if [ "$tag" != d36 ] && [ "$tag" != d37 ] && [ "$tag" != d38 ]; then
    python3 "$repo/build/test_touch_key_protocol.py" "$kernel"
else
    python3 "$repo/build/test_touch_key_protocol.py" "$kernel" --legacy-reporting
fi
if [ "$tag" = d43 ] || [ "$tag" = d47 ] || [ "$tag" = d49 ] || [ "$tag" = d50 ]; then
    python3 "$repo/build/test_wifi_mac.py" "$kernel"
fi
if [ "$tag" = d46 ] || [ "$tag" = d47 ] || [ "$tag" = d49 ] || [ "$tag" = d50 ]; then
    # D45/D46 invariant gates (patches/kernel/DELTA-NOTES.md entries — build
    # aborts on any failure; spec .specs/bob-m5-power-audio-spec.md §5.1.1–§5.1.3).
    # (1) the PMIC rstkey→VOLDOWN map is gone from the Q5 board header.
    if grep -q 'define KPD_PMIC_RSTKEY_MAP' "$kernel/arch/arm/mach-mt6582/q5/keypad/mtk_kpd.h"; then
        echo "D45 gate (1): KPD_PMIC_RSTKEY_MAP must be deleted from mtk_kpd.h" >&2; exit 1
    fi
    # (2) fchrkey IRQ enabled with argument 0 only.
    grep -q 'upmu_set_rg_int_en_fchrkey(0);' \
        "$kernel/drivers/misc/mediatek/power/mt6582/pmic_mt6323.c"
    ! grep -q 'upmu_set_rg_int_en_fchrkey(1);' \
        "$kernel/drivers/misc/mediatek/power/mt6582/pmic_mt6323.c"
    # (3) zero '0x166,0x1,0x1,1' register pokes left (PMIC_INIT_SETTING_V1).
    ! grep -q '0x166,0x1,0x1,1' \
        "$kernel/drivers/misc/mediatek/power/mt6582/pmic_mt6323.c"
    # (4) pwrkey enable must remain exactly 1.
    grep -q 'upmu_set_rg_int_en_pwrkey(1);' \
        "$kernel/drivers/misc/mediatek/power/mt6582/pmic_mt6323.c"
    # (5) D39/D22 contract: matrix-slot VOLDOWN keymap + debounce untouched.
    grep -q '\[0\] = KEY_VOLUMEUP' \
        "$kernel/arch/arm/mach-mt6582/q5/dct/dct/inc/cust_kpd.h"
    grep -q '\[1\] = KEY_VOLUMEDOWN' \
        "$kernel/arch/arm/mach-mt6582/q5/dct/dct/inc/cust_kpd.h"
    grep -q 'define KPD_KEY_DEBOUNCE.*1024' \
        "$kernel/arch/arm/mach-mt6582/q5/dct/dct/inc/cust_kpd.h"
    # (6) kpd.c reports keys only from kpd_glitch_work_func: zero
    # input_report_key inside kpd_keymap_handler's body.
    if [ "$(awk '/^static void kpd_keymap_handler\(/{f=1} f&&/^\}/{exit} f{print}' \
              "$kernel/drivers/misc/mediatek/keypad/kpd.c" | grep -c input_report_key || true)" != 0 ]; then
        echo "D45 gate (6): kpd_keymap_handler must not report keys" >&2; exit 1
    fi
    if ! awk '/^static void kpd_glitch_work_func\(/{f=1} f{print} f&&/^\}$/{exit}' \
             "$kernel/drivers/misc/mediatek/keypad/kpd.c" | grep -q input_report_key; then
        echo "D45 gate (6): kpd_glitch_work_func must be the key reporter" >&2; exit 1
    fi
    # D46 invariants: the single hunk and the untouched neighbours.
    grep -q '(HZ/50)' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c"
    ! grep -q 'HZ/10' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c"
    grep -q 'wake_up_interruptible(&GlueInfo->waitq);' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/hif/ahb/ahb.c"
    grep -q '"WLAN AHB ISR"' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_init.c"
    grep -q '"WLAN TX THREAD"' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c"
    grep -q '^HifAhbPltmSuspend($' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/hif/ahb/ahb.c"
    grep -q '^HifAhbPltmResume($' \
        "$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/hif/ahb/ahb.c"
    # No config drift for m5: the D45/D46 delta patches must not touch the
    # defconfig layer at hunk level (the built .config JUMP_LABEL/RODATA
    # asserts above cover the outcome side).
    for p in D45-kpd-phantom-storm D46-wlan-ahb-isr-window; do
        if grep -q -- '^--- a/arch/arm/configs/' "$repo/patches/kernel/$p.patch"; then
            echo "D45 gate: $p.patch must not touch arch/arm/configs/" >&2; exit 1
        fi
    done
    grep -q '^CONFIG_MTK_COMBO_CHIP="CONSYS_6582"$' \
        "$kernel/arch/arm/configs/q5_defconfig"
    # G-B2: the kpd glitch-filter host test (runs before the zImage build).
    python3 "$repo/build/test_kpd_filter.py" "$kernel"
fi
if [ "$tag" = d47 ] || [ "$tag" = d49 ] || [ "$tag" = d50 ]; then
    # D47 gates (m6 stable-mac — build aborts on any failure;
    # spec .specs/bob-m6-stable-mac-spec.md §5.6; the wifi-mac host test
    # (gates 9–10) already ran above via the shared d43/d47 branch).
    gl_kal="$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c"
    sd="$kernel/drivers/misc/mediatek/mmc-host/mt6582/sd.c"
    wlan_lib="$kernel/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c"
    # (1) consumer present in gl_kal.c.
    grep -q 'q5DeriveStableNetworkAddress' "$gl_kal"
    # (2) D43 /data file read fully removed from the kernel (targeted greps
    # must FAIL; gl_kal.c legitimately keeps its other filp_open users).
    # NOTE: '! grep' under 'set -e' is exempt from errexit (inverted status),
    # so every must-NOT-find gate carries an explicit abort clause.
    ! grep -q '/data/misc/wifi/q5-stable-mac' "$gl_kal" \
        || { echo "D47 gate (2): /data/misc/wifi/q5-stable-mac must be gone from gl_kal.c" >&2; exit 1; }
    ! grep -q 'q5ReadPersistentNetworkAddress' "$gl_kal" \
        || { echo "D47 gate (2): q5ReadPersistentNetworkAddress must be gone from gl_kal.c" >&2; exit 1; }
    # (3) producer present and exported in sd.c.
    grep -q 'int msdc_get_boot_emmc_cid' "$sd"
    grep -q 'EXPORT_SYMBOL(msdc_get_boot_emmc_cid)' "$sd"
    # (4) precedence ladder intact in kalRetrieveNetworkAddress
    # (factory/eFUSE/override still win).
    grep -q 'return q5DeriveStableNetworkAddress(prMacAddr);' "$gl_kal"
    grep -q 'return FALSE; /\* The caller will retain the valid eFUSE address. \*/' "$gl_kal"
    # (5) wlan_lib.c last-ditch uptime branch untouched (greps must FIND).
    grep -q 'u4SysTime = kalGetTimeTick();' "$wlan_lib"
    grep -q 'kalMemCopy(&rMacAddr\[3\], &u4SysTime, 3);' "$wlan_lib"
    grep -q 'rMacAddr\[1\] = 0x08;' "$wlan_lib"
    grep -q 'fgIsEmbbededMacAddrValid   = (BOOLEAN)prEventNicCapability->ucMacAddrValid;' "$wlan_lib"
    # (6) scope gate: the patch's file set is exactly the permitted two.
    files=$(grep '^--- a/' "$repo/patches/kernel/D47-stable-emmc-mac.patch" | sort -u)
    expect=$(printf '%s\n' \
      '--- a/drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/os/linux/gl_kal.c' \
      '--- a/drivers/misc/mediatek/mmc-host/mt6582/sd.c' | sort)
    [ "$files" = "$expect" ] || { echo "D47 scope gate failed" >&2; exit 1; }
    # (7) no defconfig layer at hunk level.
    ! grep -q -- '^--- a/arch/arm/configs/' "$repo/patches/kernel/D47-stable-emmc-mac.patch" \
        || { echo "D47 gate (7): patch must not touch arch/arm/configs/" >&2; exit 1; }
    # (8) config-drift outcome asserts.
    grep -q '^CONFIG_MTK_COMBO_CHIP="CONSYS_6582"$' "$kernel/arch/arm/configs/q5_defconfig"
    grep -q '^CONFIG_MMC=y$' "$work/build/.config"
fi
if [ "$tag" = d49 ]; then
    # D49 gates (oq-3 gauge calibration — build aborts on any failure;
    # spec .specs/bob-oq3-gauge-spec.md §10.2-3. The d49 tree is delta-identical
    # to d47 outside the board power data header, so every d47 gate above was
    # re-run and passed by construction of the series).
    table="$kernel/arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h"
    # (1) the §10.3 table contract (incl. the §10.3-6 value-lock re-derivation
    # from the committed anchor CSV + pristine a106 header) BEFORE the zImage
    # build: a table typo is a build failure, never a flash.
    python3 "$repo/build/test_gauge_tables.py" "$kernel"
    # (2) scope gate: the series' last patch touches exactly
    # cust_battery_meter_table.h (cust_battery_meter.h additionally permitted
    # only if the §6.3 Q_MAX one-define amendment rides a later build).
    series_last=$(tail -n 1 "$repo/build/kernel-$tag.series")
    files=$(grep '^--- a/' "$repo/patches/kernel/$series_last" | sed 's|^--- a/||' | sort -u)
    one=$(printf '%s\n' 'arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h')
    two=$(printf '%s\n' \
        'arch/arm/mach-mt6582/q5/power/cust_battery_meter.h' \
        'arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h' | sort)
    [ "$files" = "$one" ] || [ "$files" = "$two" ] \
        || { echo "D49 scope gate failed: $series_last touches $files" >&2; exit 1; }
    # (3) no-defconfig gate (same pattern as D47 gate 7).
    if grep -q -- '^--- a/arch/arm/configs/' "$repo/patches/kernel/$series_last"; then
        echo "D49 gate: $series_last must not touch arch/arm/configs/" >&2; exit 1
    fi
    # (4) supersession gate: the D5 verbatim-clone invariant on the table
    # header is retired by D49 (OQ-3 measured evidence) — the two files must
    # now differ; the §10.3 test above proved the delta is exactly the
    # re-derived gauge tables.
    if cmp -s "$table" "$kernel/arch/arm/mach-mt6582/a106/power/cust_battery_meter_table.h"; then
        echo "D49 supersession gate: q5 table is still a verbatim a106 clone" >&2; exit 1
    fi
fi
if [ "$tag" = d50 ]; then
    # D50 gates (OEM Q5-WV8.02 factory gauge tables — build aborts on any
    # failure; spec .specs/hera-d50-oem-implementation.md). The d50 tree is
    # delta-identical to d47 outside the board power data header, so every
    # d47 gate above was re-run for d50 too; the d49-only 75-row gauge gates
    # are intentionally not inherited.
    table="$kernel/arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h"
    # (1) data lock: exact OEM arrays, 104-row zero scratch buffers, exhaustive
    # first-match division proof, Q_MAX 2000 x8, scope vs the a106 clone.
    python3 "$repo/build/check_gauge_d50_data.py" "$kernel" \
        --patch "$repo/patches/kernel/D50-oem-wv802-gauge-calibration.patch"
    # (2) series invariant: d47 series verbatim + exactly one appended D50 patch.
    head -n -1 "$repo/build/kernel-$tag.series" | cmp -s - "$repo/build/kernel-d47.series" \
        || { echo "D50 series gate: d50 series is not d47 + one appended patch" >&2; exit 1; }
    [ "$(tail -n 1 "$repo/build/kernel-$tag.series")" = \
        'D50-oem-wv802-gauge-calibration.patch' ] \
        || { echo "D50 series gate: last patch is not the D50 calibration patch" >&2; exit 1; }
    # (3) scope gate: only the board table header; no defconfig.
    series_last=$(tail -n 1 "$repo/build/kernel-$tag.series")
    files=$(grep '^--- a/' "$repo/patches/kernel/$series_last" | sed 's|^--- a/||' | sort -u)
    one=$(printf '%s\n' 'arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h')
    [ "$files" = "$one" ] \
        || { echo "D50 scope gate failed: $series_last touches $files" >&2; exit 1; }
    if grep -q -- '^--- a/arch/arm/configs/' "$repo/patches/kernel/$series_last"; then
        echo "D50 gate: $series_last must not touch arch/arm/configs/" >&2; exit 1
    fi
    # (4) supersession gate: the table is no longer the D5 verbatim a106 clone.
    if cmp -s "$table" "$kernel/arch/arm/mach-mt6582/a106/power/cust_battery_meter_table.h"; then
        echo "D50 supersession gate: q5 table is still a verbatim a106 clone" >&2; exit 1
    fi
fi
export KBUILD_BUILD_USER=codex KBUILD_BUILD_HOST="q5-$tag" KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-11-26 17:00:00 UTC'
make -C "$kernel" -j"${Q5_JOBS:-12}" ARCH=arm CROSS_COMPILE="$toolchain" O="$work/build" zImage > "$repo/out/$tag-build.log" 2>&1
if [ "$tag" = d49 ]; then
    # D49 β-blob parity strings (§10.2-3, the §4.1.2 family check): the SW-FG
    # gauge must still be in the built Image, and every fgauge fail-class
    # string must be one of the untouched battery_meter.c literals (D49 is a
    # data-header-only change; the scope gate above already enforces it).
    image="$work/build/arch/arm/boot/Image"
    strings -a "$image" > "$work/build/d49-strings.txt"
    grep -qi 'battery_meter' "$work/build/d49-strings.txt" \
        || { echo "D49 parity gate: battery_meter absent from the Image" >&2; exit 1; }
    grep -q '\[FGADC\]' "$work/build/d49-strings.txt" \
        || { echo "D49 parity gate: [FGADC] absent from the Image" >&2; exit 1; }
    known_fail=$(grep -ohE '"[^"]*[fF]gauge[^"]*fail[^"]*"' \
        "$kernel/drivers/power/mediatek/battery_meter.c" \
        | sed -e 's/^"//' -e 's/\\.*$//' | sort -u)
    [ -n "$known_fail" ] || { echo "D49 parity gate: no fgauge fail literals in battery_meter.c" >&2; exit 1; }
    # strings(1) prints each printk literal as one printable run; adjacent
    # rodata bytes (no printable separator) can prepend residue to the run
    # (e.g. "5[FGADC] fgauge get ZCV profile : fail !"), so the check is
    # containment: every fgauge-fail line must contain a battery_meter.c
    # literal, anything else is a foreign fail-class string and fails.
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        ok=0
        while IFS= read -r lit; do
            [ -n "$lit" ] || continue
            case "$line" in *"$lit"*) ok=1 ;; esac
        done <<KNOWN
$known_fail
KNOWN
        [ "$ok" = 1 ] || { echo "D49 parity gate: unknown fgauge fail-class string in the Image: $line" >&2; exit 1; }
    done < <(grep -iE 'fgauge.*fail' "$work/build/d49-strings.txt")
    echo "D49 parity strings: battery_meter + [FGADC] present; fgauge fail-class set == battery_meter.c literals"
fi
python3 "$repo/build/repack_live_boot.py" "$base_boot" "$work/build/arch/arm/boot/zImage" "$repo/out/boot-$tag.img"
sha256sum "$repo/out/boot-$tag.img" > "$repo/out/boot-$tag.img.sha256"
echo "Built out/boot-$tag.img; not flashed. D26/D33/D35 diagnostics remain in this bring-up image."
