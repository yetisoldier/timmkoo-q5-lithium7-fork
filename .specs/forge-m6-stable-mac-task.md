# Forge task — m6 — implement D47 stable-MAC (Q5 Wi-Fi MAC drift fix)

Read the authoritative implementation spec first: `.specs/bob-m6-stable-mac-spec.md`.
Implement it EXACTLY as §5 specifies. Do not improvise the design — every file, symbol,
line anchor and gate is already decided. Your job is faithful, buildable implementation.

## Locked decisions (do not revisit — Eric already chose)

- Stable-seed approach: derive the fallback Wi-Fi MAC deterministically from the boot
  eMMC CID/PSN (NOT uptime, NOT the `/data` file).
- Do NOT modify vendor NVRAM / calibration / eFUSE / protected partitions — ever.
- Do NOT touch `wlan_lib.c` (the uptime last-ditch branch and the
  `fgIsEmbbededMacAddrValid` assignment stay byte-identical).
- Supersede D43's `q5ReadPersistentNetworkAddress()` with `q5DeriveStableNetworkAddress()`;
  remove the `/data/misc/wifi/q5-stable-mac` read from the kernel entirely.

## Deliverables (all from spec §5)

1. `patches/kernel/D47-stable-emmc-mac.patch` — exactly two files (sd.c producer +
   gl_kal.c consumer), hunks M1 + G1 + G2 verbatim from spec §2/§3/§4/§5.1.
2. `build/kernel-d47.series` — byte-copy of `kernel-d46.series` + `D47-stable-emmc-mac.patch`.
3. `build/83_kernel_delta_stable_mac.sh` — the d47 wrapper (§5.3), chmod +x.
4. `build/75_kernel_delta_coherent_dma.sh` — the FOUR additive edits in §5.4
   (tag list, wifi-mac test condition, m5 invariant-block condition, new d47 gate block
   with the §5.6 gates).
5. `build/test_wifi_mac.py` — the auto-detecting d43/d47 branch (§5.5).
6. `tests/wifi_mac_host_d47.c` — the new host template with T1–T11 (§5.5); do NOT touch
   `tests/wifi_mac_host.c`.
7. `patches/kernel/DELTA-NOTES.md` — append the D47 entry (§5.7).

## Corrected build environment (Bob's spec §5.9 has stale WSL paths — use THESE)

- Kernel checkout (arg 1): `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork/.reference-kernel-3.10.54`
  (contains `kernel-3.10/` + `arm-eabi-4.8/`).
- Base boot image (arg 2): `/home/yetisoldier/.hermes/cache/scratch/opencode/forge-m5p1/base/boot-d42-r3-16MiB.img`
- Work dir: set `Q5_BUILD_WORK=/home/yetisoldier/.hermes/cache/scratch/opencode/forge-m6/build-d47`

Build (from the repo root):
```bash
export PATH="$HOME/.npm-global/bin:$PATH"
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
Q5_BUILD_WORK=/home/yetisoldier/.hermes/cache/scratch/opencode/forge-m6/build-d47 \
  bash build/83_kernel_delta_stable_mac.sh \
  /home/yetisoldier/projects/timmkoo-q5-lithium7-fork/.reference-kernel-3.10.54 \
  /home/yetisoldier/.hermes/cache/scratch/opencode/forge-m5p1/base/boot-d42-r3-16MiB.img
```

This must produce `out/boot-d47.img` (+ `.sha256`). The full D1..D47 series rebuild is a
long cross-compile — that is expected. Verify the §5.6 gates all pass, including the
host test (`python3 build/test_wifi_mac.py <kernel>`) green on T1–T11 with the hardcoded
fixture `02:30:03:a1:05:60`.

## Do NOT touch (spec §5.8)

`wlan_lib.c`, `gl_init.c`, `gl_kal.h`, `hif/**`, `drivers/mmc/**`, other
`mmc-host/mt6582/*`, kpd/pmic/touch/audio/FM/codec/USB/camera, `q5_defconfig`,
all Kconfig/Makefile, `build/q5-wifi-address.*`, `build/test_wifi_reconnect.py`,
`tests/wifi_mac_host.c`, `WIFI-BRINGUP.md`. The D47 patch must touch ONLY sd.c + gl_kal.c
(the scope gate §5.6.6 enforces this).

## Report

Write `forge-m6-stable-mac-report.md` in `.specs/` (incrementally — verdict and evidence
first), containing: (1) files changed, (2) the build result and every §5.6 gate outcome,
(3) the host test T1–T11 result, (4) the `out/boot-d47.img` sha256, and (5) an explicit
"deviations from spec" section (empty if you followed it exactly; if you corrected a
spec sketch, say so and why). Do not commit; Hera verifies and commits after review.
