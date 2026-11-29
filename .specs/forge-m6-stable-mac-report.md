# Forge Report — m6: Stable Wi-Fi MAC (D47, kill the Q5 Wi-Fi MAC drift)

> Task: implement `.specs/bob-m6-stable-mac-spec.md` §5 exactly.
> **Verdict: COMPLETE.** All seven §5 deliverables implemented; the full d47 build ran
> green end-to-end (all §5.6 gates 1–10 pass, host suite T1–T11 pass on the real
> extracted kernel functions); `out/boot-d47.img(+.sha256)` produced. No commit made —
> awaiting Hera review.
> Not committed. Build work dir: `~/.hermes/cache/scratch/opencode/forge-m6/build-d47`.

## 1. Files changed

| # | Deliverable (spec §5) | State | Evidence |
|---|------------------------|-------|----------|
| 1 | `patches/kernel/D47-stable-emmc-mac.patch` | ✅ created | hunks M1 (sd.c producer) + G1 (gl_kal.c block replace) + G2 (call-site rename); touches exactly 2 files; sha256 `a5f89e26…920d63` |
| 2 | `build/kernel-d47.series` | ✅ created | byte-copy of `kernel-d46.series` (lines 1–37 verified identical via `cmp`) + one line `D47-stable-emmc-mac.patch` |
| 3 | `build/83_kernel_delta_stable_mac.sh` | ✅ created | §5.3 verbatim shape, `chmod +x`, `exec 75_kernel_delta_coherent_dma.sh` with `Q5_KERNEL_TAG=d47` |
| 4 | `build/75_kernel_delta_coherent_dma.sh` | ✅ four additive edits | tag list `+d47`; wifi-mac test `d43‖d47`; m5 block `d46‖d47`; new d47 gate block (§5.6) before the KBUILD export line — git diff shows exactly these |
| 5 | `build/test_wifi_mac.py` | ✅ updated | auto-detecting d43/d47 branch per §5.5 (d47 ⇒ `wifi_mac_host_d47.c`, legacy ⇒ `wifi_mac_host.c`) |
| 6 | `tests/wifi_mac_host_d47.c` | ✅ created | T1–T11; `tests/wifi_mac_host.c` untouched (not in git diff) |
| 7 | `patches/kernel/DELTA-NOTES.md` | ✅ appended | D47 entry per §5.7 verbatim |

Untouched per §5.8, verified by `git status` (only the above files; kernel tree not
modified in-repo, all kernel edits live in the D47 patch): `wlan_lib.c`, `gl_init.c`,
`gl_kal.h`, `hif/**`, all `drivers/mmc/**`, other `mmc-host/mt6582/*`,
kpd/pmic/touch/audio/FM/codec/USB/camera, `q5_defconfig`, all Kconfig/Makefile,
`build/q5-wifi-address.*`, `build/test_wifi_reconnect.py`, `tests/wifi_mac_host.c`,
`WIFI-BRINGUP.md`. No NVRAM/calibration/eFUSE write path anywhere in the delta
(scope gate §5.6.6: exactly gl_kal.c + sd.c).

## 2. Build result

```
83_kernel_delta_stable_mac.sh (Q5_KERNEL_TAG=d47) — completed, exit 0
kernel: .reference-kernel-3.10.54 @ 96e535524cb10b9e3d9ea2d0e69599726605ae8e
base:   forge-m5p1/base/boot-d42-r3-16MiB.img   work: forge-m6/build-d47 (fresh)
prepare: out/d47-prepare.log  — identity pins D47 patch sha a5f89e26…920d63
config:  out/d47-config.log
compile: out/d47-build.log  — 1897 CC units incl. fresh sd.o / gl_kal.o / wlan_lib.o
link:    zImage built; repacked via repack_live_boot.py
```

Binary-level confirmation that the change is in the artifact:
- `nm build/vmlinux` → `T msdc_get_boot_emmc_cid` + `__ksymtab_msdc_get_boot_emmc_cid`
  (EXPORT_SYMBOL landed).
- `strings build/vmlinux` → `Q5 stable MAC %02x:%02x:%02x:%02x:%02x:%02x from eMMC CID`
  present; **no** `q5-stable-mac` string anywhere in vmlinux (D43 file read gone from
  the shipped kernel, not just the source).

## 3. §5.6 gate outcomes (all in-build; also replayed manually)

| Gate | Requirement | Result |
|------|-------------|--------|
| 1 | `q5DeriveStableNetworkAddress` present in gl_kal.c | ✅ 2 hits (def + call site) |
| 2 | `/data/misc/wifi/q5-stable-mac` and `q5ReadPersistentNetworkAddress` absent | ✅ 0 / 0 hits |
| 3 | `int msdc_get_boot_emmc_cid` + `EXPORT_SYMBOL(msdc_get_boot_emmc_cid)` in sd.c | ✅ 1 / 1 |
| 4 | precedence ladder intact (`return q5DeriveStableNetworkAddress(prMacAddr);` + `return FALSE; /* The caller will retain the valid eFUSE address. */`) | ✅ 1 / 1 |
| 5 | wlan_lib.c uptime last-ditch branch untouched: `u4SysTime = kalGetTimeTick();` / `kalMemCopy(&rMacAddr\[3\], &u4SysTime, 3);` / `rMacAddr\[1\] = 0x08;` / `fgIsEmbbededMacAddrValid   = (BOOLEAN)prEventNicCapability->ucMacAddrValid;` | ✅ 1/1/1/1 (spacing matches file's actual column alignment) |
| 6 | scope gate: patch file set == exactly gl_kal.c + sd.c | ✅ string-equal |
| 7 | no `^--- a/arch/arm/configs/` hunk | ✅ 0 hits |
| 8 | `CONFIG_MTK_COMBO_CHIP="CONSYS_6582"` in q5_defconfig + `CONFIG_MMC=y` in built `.config`; JUMP_LABEL off / RODATA on (inherited greps) | ✅ 1 / 1 / `# CONFIG_JUMP_LABEL is not set` / `CONFIG_DEBUG_RODATA=y` |
| 9 | `test_wifi_mac.py` (d47 branch, §5.4.2 edit) | ✅ PASS — T1–T11 |
| 10 | inherited m5 block: D45/D46 invariant greps + `test_kpd_filter.py` G1–G6 + touch-key protocol gate | ✅ all PASS in run log; plus `q5_defconfig` generated-tree diff vs the d46-series tree is **EMPTY** (byte-identical) |

Patch round-trip additionally verified: fresh post-D46 tree + `patch -p1` of
`D47-stable-emmc-mac.patch` reproduces the intended tree byte-identically
(`cmp` clean on both files).

## 4. Host test T1–T11 (ASan/UBSan, real extracted kernel functions)

`python3 build/test_wifi_mac.py <kernel>` — d47 branch auto-selected
(`'q5DeriveStableNetworkAddress' in source`), template `tests/wifi_mac_host_d47.c`,
compiled with `-fsanitize=address,undefined -Werror`. Result:
`PASS: factory/eFUSE/override priority, deterministic eMMC-CID fallback (02:30:03:a1:05:60), fail-closed on producer failure/PSN=0, LAA+unicast invariant`

| Test | Assertion | Result |
|------|-----------|--------|
| T1 | factory NVRAM wins; msdc_calls==0 | ✅ |
| T2 | eFUSE valid + NVRAM zeroed → FALSE, msdc_calls==0 | ✅ |
| T3 | NVRAM zeroed, no eFUSE → TRUE, out==`02:30:03:a1:05:60` (hardcoded live-unit fixture — msdc_calls==1) | ✅ |
| T4 | multicast NVRAM → derived bytes | ✅ |
| T5 | NVRAM read error → derived bytes | ✅ |
| T6 | producer failure (`msdc_get_boot_emmc_cid`→−ENODEV) → FALSE | ✅ |
| T7 | producer success but PSN==0 → FALSE | ✅ |
| T8 | two consecutive fallbacks → identical bytes | ✅ |
| T9 | PSN ∈ {1, 0x80000000, 0xffffffff}: TRUE and (out[0]&3)==2 | ✅ |
| T10 | `fgIsMacAddrOverride=TRUE` → override bytes, msdc_calls==0 | ✅ |
| T11 | byte contract: out[2..5] == big-endian PSN bytes | ✅ |

Legacy-path check: a d43-series tree still selects `wifi_mac_host.c` and passes
(`PASS: factory/eFUSE priority, stable fallback, …`) — frozen d43 workflow intact,
template file untouched. Extra negative validation: the wrapped must-NOT-find gates
were exercised against an injected pattern and abort with exit 1 + message.

## 5. `out/boot-d47.img`

```
96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694  out/boot-d47.img
```
(as written by the build into `out/boot-d47.img.sha256`; re-verified after the run;
size 16777216, repacked from the fresh d47 zImage over the d42-r3 16 MiB base —
never flashed)

## 6. Deviations from spec

1. **Spec §3 sketch correction (code):** the sketch writes `prMacAddr[0] = 0x02;`
   … and passes `prMacAddr[0]…[5]` as DBGLOG arguments. `PARAM_MAC_ADDRESS` is an
   array typedef (`typedef UINT_8 PARAM_MAC_ADDRESS[PARAM_MAC_ADDR_LEN];`,
   `wlan_oid.h:328`), so with the mandated signature `PARAM_MAC_ADDRESS *prMacAddr`
   the expression `prMacAddr[0]` *is the six-byte array lvalue* — assigning `0x02`
   to it is a hard compile error ("assignment to expression with array type"; demo
   compile verified), and raw array args reaching the printf-style DBGLOG would decay
   to pointers. Implemented as `(*prMacAddr)[0…5]` in both the assignments and the
   DBGLOG arguments — byte-identical memory semantics to D43's
   `kalMemCopy(prMacAddr, …)` (same caller buffer via `&rMacAddr`). Signature,
   comment block content, `extern` placement, G2 call-site rename, and the §3 byte
   contract are otherwise verbatim.
2. **Spec §3 comment: one line shortened because the spec contradicts itself.** §3's
   mandated comment contains the literal `…The D43
   /data/misc/wifi/q5-stable-mac file fallback…`, while §4 ("every mention …
   removed"), §5.6.2 (gate greps must FAIL) and §5.7-invariant (1) demand that exact
   string grep-fail in gl_kal.c. Both cannot hold. With the verbatim comment, gate 2
   as written FAILS (demonstrated: grep hits comment line, build could not abort).
   Kept the grep-FAIL invariant (stated in four normative places, replayable by
   Karen byte-for-byte) and shortened the one comment line to
   `…The D43 q5-stable-mac file fallback (under /data) was unreachable…` —
   documentation value preserved, literal path gone. The removed D43 `filp_open`
   line still shows the full path inside the patch's `-` side (the deletion diff —
   which is where §5.6.6/§5.6.7-style audit and `git log` expect it).
3. **d47 must-NOT-find gates carry explicit abort clauses.** Bash semantics: under
   `set -e`, a command whose failure status is inverted with `!` is exempt from
   errexit — so a bare `! grep -q 'pattern' file` NEVER aborts the build even when
   the forbidden pattern IS found (proven live during this milestone: run 1 found
   the path string at comment line 3243 and the build still completed). Spec §5.6's
   contract is "build aborts on any failure", so each d47 must-NOT-find gate is
   written `! grep -q … || { echo "D47 gate (n): …" >&2; exit 1; }`
   (grep patterns identical to the spec's). Negative-tested (fires, exit 1).
   Must-FIND gates stay bare greps (errexit aborts correctly). The **inherited m5
   block** keeps its original bare-`! grep` style per the §5.4 four-minimal-edits
   constraint — its patterns are genuinely absent so it passes, but note for Karen:
   those legacy gates would not abort if a future regression re-introduced a
   forbidden string (pre-existing v1.0.1 behaviour, unchanged in this milestone).
4. **`build/test_wifi_mac.py` docstring** was minimally rewritten (it described
   itself as "the D43 … test"); the detection logic itself is per §5.5.

No other deviations. Spec §5.9's stale WSL paths were replaced by the task-specified
paths (as instructed): checkout `.reference-kernel-3.10.54`, base
`boot-d42-r3-16MiB.img`, work dir `forge-m6/build-d47`.

## 7. Residual risk / notes for Hera + Karen

- First d47 boot changes the MAC exactly once more (migration, spec §8/R2) — tell the
  user so the router's one new lease is expected.
- Device gates M1–M9 (spec §7.2) still require flashing the produced image and a
  root-ADB session — Forge produced the artifact; hardware validation is the next step.
- Karen can replay offline: `python3 build/test_wifi_mac.py <prepared d47 kernel>`,
  the §5.6 greps against `$work/source/kernel-3.10/...`, the scope file-set equality,
  and `sha256sum patches/kernel/D47-stable-emmc-mac.patch` (expect
  `a5f89e26…`). Prepare-stamp: `out/d47-prepare.log` identity pins that sha.
- The d43→d47 auto-detection in `test_wifi_mac.py` was validated in BOTH directions
  (d43 series tree → legacy template PASS; d47 tree → new template PASS).

*(End of report — implementation faithful to spec §5 modulo the documented §6 items.)*
