#!/system/bin/sh
# Q5 zram swap activation (v1.0.5). One-shot init-time activation of the
# stock-size zram0 swap device (384 MiB, 402653184 bytes), started once per
# boot at post-fs-data, when /data is already mounted.
#
# Contract (.specs/bob-v1.0.5-zram-modem-lockdown-spec.md section 3):
#  - failure-safe: this helper never blocks init and never changes the boot
#    outcome. Every error path exits 0, leaving the device in its proven
#    no-swap state (the d47/v1.0.4 runtime). Deliberately no `set -e`.
#  - idempotent: if zram0 is already an active swap device, do nothing.
#    Never write the disksize while the device is in use, and never run
#    swapoff or write the zram reset node.
#  - writes only /sys/block/zram0/disksize and the swap signature/state of
#    /dev/block/zram0 itself, plus the q5.zram.active property. /system and
#    /data are never modified. No wakelock; the only loop is the bounded
#    /proc/swaps scan.
#  - pure POSIX sh for /system/bin/sh: no bashisms; awk is not a dependency;
#    sed is not a dependency.
set -u

dev=/dev/block/zram0
sys=/sys/block/zram0
size=402653184
off_file=/data/misc/q5-zram.off

say() { log -p i -t Q5Zram "$*"; }

# The zram node and its disksize attribute exist on every d47-class kernel
# (CONFIG_ZRAM=y). If a future kernel lacks them, keep booting exactly as
# v1.0.4 did: without swap.
if [ ! -b "$dev" ] || [ ! -f "$sys/disksize" ]; then
    say "zram0 not present; leaving swap off"
    exit 0
fi

# Owner escape hatch, checked once per boot at service start: while this file
# exists the device stays in the proven no-swap state; deleting it restores
# activation on the next boot. No reflash needed in either direction.
if [ -f "$off_file" ]; then
    say "kill-switch file present; leaving swap off"
    exit 0
fi

is_active=0
while read -r name _; do
    case "$name" in
        /dev/block/zram0|/dev/zram0) is_active=1 ;;
    esac
done < /proc/swaps
if [ "$is_active" -eq 1 ]; then
    say "zram0 swap already active; nothing to do"
    exit 0
fi

current=0
read -r current < "$sys/disksize" 2>/dev/null || current=0
if [ "$current" != "$size" ]; then
    if ! echo "$size" > "$sys/disksize" 2>/dev/null; then
        say "cannot set zram0 disksize to $size (current $current); leaving swap off"
        exit 0
    fi
fi

if ! /system/bin/mkswap "$dev" >/dev/null 2>&1; then
    say "mkswap failed on $dev; leaving swap off"
    exit 0
fi

if ! /system/bin/swapon "$dev" >/dev/null 2>&1; then
    say "swapon failed on $dev; leaving swap off"
    exit 0
fi

setprop q5.zram.active 1
say "zram0 swap active: $size bytes"
exit 0
