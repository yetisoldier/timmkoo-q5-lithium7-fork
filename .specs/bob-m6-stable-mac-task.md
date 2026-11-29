# Bob task — m6 — stable-MAC architecture (Q5 Wi-Fi MAC drift)

Read the diagnostic brief first: `.specs/hermes-brief-v1.0.3-stable-mac.md`. It contains
the verified root cause, the live device evidence, Eric's locked decision, and the
decisions you must resolve. Your deliverable is a code-level implementation spec for Forge.

## Objective

Design the kernel change that replaces the uptime-derived Wi-Fi MAC fallback
(`wlanUpdateNetworkAddress()` in
`drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/common/wlan_lib.c`)
with a deterministic, locally-administered unicast MAC derived from the eMMC CID/PSN,
so the Q5 keeps one stable MAC across boots and reconnects.

## You must decide and specify (from the brief, with evidence)

1. **Kernel access to the eMMC CID.** Name the exact kernel function/symbol to obtain the
   eMMC CID/PSN from the WLAN driver's init context on MT6582, and the file(s) touched.
   Confirm the MTK MMC host driver (msdc / mt_msdc) exposes the card CID and that it is
   populated before wlanUpdateNetworkAddress runs. If no clean existing API exists, design
   a minimal exported helper and name both the producer (MMC side) and consumer (gl_kal.c
   / wlan_lib.c) edits. Inspect the actual MT6582 source under `.reference-kernel-3.10.54/`
   — do not assume a generic `mmc_get_card` shape.

2. **MAC derivation.** Specify the exact deterministic byte layout: first byte `0x02`, and
   precisely which seed bytes (CID/PSN) map to the remaining five, or a small stable hash.
   Justify uniqueness and stability. The result must always pass the locally-administered +
   unicast checks the code already applies.

3. **Placement.** Decide whether to supersede D43's `q5ReadPersistentNetworkAddress`
   (gl_kal.c) or add a new fallback path, and give exact file/line edit points. State what
   happens to the existing `/data/misc/wifi/q5-stable-mac` read (remove / keep as
   secondary / ignore).

4. **Packaging.** Specify the new patch as a new tag (D47+) in `patches/kernel/` with its
   `.patch`, appended to `build/kernel-d46.series` (and a new series file if that is the
   repo convention), plus a new `build/83_...` (or next free number) kernel-delta wrapper
   following the `82_kernel_delta_power_audio.sh` / `75_kernel_delta_coherent_dma.sh`
   pattern. Reuse existing build/repack scripts; no new kernel config unless justified.

## Scope discipline (hard constraints)

- Touch ONLY the WLAN MAC path. D1–D46 are shipped and user-confirmed
  (touch/Home/speaker/USB/FM/codec/audio/battery) — do not alter any of them.
- Do not modify NVRAM / calibration / eFUSE / protected partitions.
- No cellular, no new features.

## Deliverable

Write `bob-m6-stable-mac-spec.md` beside this file in `.specs/`, in the same code-level
style as the existing `bob-m5-power-audio-spec.md` (per-module change tables, exact
signatures and line anchors, untouched-surface list, and a test/validation plan Forge and
Karen can follow). Include an explicit "remaining entry points" list at the end for the
next wave. Save and stop when the spec is complete; do not implement.
