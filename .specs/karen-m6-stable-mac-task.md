# Karen task — m6 — validate D47 stable-MAC (read-only, independent)

You are validating a kernel patch for the Q5 (MT6582, Android 7.1.2, kernel 3.10.54)
that fixes a Wi-Fi MAC-address drift defect. Read-only: you write NO source files — your
report is the deliverable. Write it INCREMENTALLY (verdict + evidence table first, then
append per-item proofs) to `.specs/karen-m6-stable-mac-report.md`.

## Read these, in order

1. `.specs/hermes-brief-v1.0.3-stable-mac.md` — Hera's diagnosis (root cause, evidence).
2. `.specs/bob-m6-stable-mac-spec.md` — the FULL design spec (authoritative; §7 is your
   baseline). Validate the implementation against THIS intent, not a summary.
3. `.specs/forge-m6-stable-mac-report.md` — the implementer's report, including three
   declared deviations you must independently verify.
4. The actual changes: `patches/kernel/D47-stable-emmc-mac.patch`,
   `build/kernel-d47.series`, `build/83_kernel_delta_stable_mac.sh`,
   `build/75_kernel_delta_coherent_dma.sh` (diff), `build/test_wifi_mac.py` (diff),
   `tests/wifi_mac_host_d47.c`, `patches/kernel/DELTA-NOTES.md`.

## What to validate

1. **Patch correctness against spec §2/§3/§4:** the producer
   `msdc_get_boot_emmc_cid()` and consumer `q5DeriveStableNetworkAddress()` match the
   spec's byte contract. Confirm the derived MAC is `02:30:03:a1:05:60` for the seeded
   CID `90014a4838473264040503a105605119` / PSN `0x03a10560`.
2. **The three deviations (verify each independently — do not rubber-stamp):**
   - (a) `PARAM_MAC_ADDRESS` is an array typedef, so `(*prMacAddr)[n]` is used instead of
     `prMacAddr[n]`. Confirm the typedef is an array type in the tree (grep the header)
     and that the indexing is correct — this is the load-bearing correctness fix.
   - (b) The spec-mandated comment contained the literal `/data/misc/wifi/q5-stable-mac`,
     which the gate requires to grep-fail; Forge shortened it to "q5-stable-mac file
     fallback (under /data)". Confirm no `/data/misc/wifi/q5-stable-mac` literal remains
     anywhere in gl_kal.c.
   - (c) Forge added explicit `|| { echo; exit 1; }` to the must-NOT-find gates because
     bash's errexit exempts `!`-inverted commands. Confirm this is correct and that the
     gates now genuinely abort on failure.
3. **Scope gate:** the patch touches exactly sd.c + gl_kal.c (spec §5.6.6); no
   arch/arm/configs hunk; `wlan_lib.c` uptime branch and `fgIsEmbbededMacAddrValid`
   assignment unchanged (grep for the exact lines).
4. **No regression to shipped D1–D46:** spot-check the untouched-surface list (§5.8/§11)
   — kpd, touch, audio, FM, codec, USB, camera, defconfig, all Kconfig/Makefile are
   untouched.
5. **Host test replay:** run `python3 build/test_wifi_mac.py` against the built kernel
   (the d47 branch) and confirm T1–T11 pass, including the hardcoded fixture (T3) and the
   failure cases (T6/T7 msdc fail and psn==0 → FALSE). Re-run under the repo's canonical
   interpreter and confirm the build artifact `out/boot-d47.img` exists with sha256
   `96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694`.
6. **Mutation check:** in a scratch copy (NOT the repo tree), revert the derive logic to
   the old uptime-only behavior and confirm the focused host test goes red, then restore
   and confirm green — proves the test actually exercises the fix, not the fixture.
7. **No NVRAM/calibration/eFUSE/protected-partition write path** anywhere in the delta.

## Hardware gates (do NOT attempt — they are Hera's job, not yours)

Spec §7.2 gates M1–M9 require the physical device (flash + cold-boot/reconnect + UniFi).
You have no device. Return these as **WARN (unexecuted, hardware-dependent)** — do not
mark them PASS and do not invent results. List them so Hera carries them forward.

## Report format

Verdict first: PASS / FAIL / WARN (overall). Then: (1) the three deviations verdicts,
(2) scope + regression findings, (3) host-test result with the exact T1–T11 outcome,
(4) any release-gate conditions you surface (e.g. a stale string, a missing doc entry),
(5) the hardware-gate WARN list. Separate "code is cleared" from "release is cleared".
Be adversarial — your job is to catch what Forge missed, not to confirm it.
