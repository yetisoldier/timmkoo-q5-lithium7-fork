# Karen Report — m6: D47 stable-MAC validation (independent, read-only)

> Validator: Karen. Date: 2026-11-29. Method: independent replay — I re-ran every
> offline gate, re-derived the byte contract from the MMC core's decode semantics,
> compiled mutation proofs, and negative-tested the build gates. I wrote no source
> files; this report is the deliverable. Scratch work lives outside the repo under
> `~/.hermes/cache/scratch/opencode/karen-m6/` (mutation trees, gate-block harness,
> errexit proofs, typedef compile tests, round-trip tree).
>
> Inputs: `.specs/hermes-brief-v1.0.3-stable-mac.md`, `.specs/bob-m6-stable-mac-spec.md`
> (authoritative), `.specs/forge-m6-stable-mac-report.md`, `patches/kernel/D47-stable-emmc-mac.patch`
> (sha256 `a5f89e2645d99f0f7cfc2b4c025d1d88dfbc717358b898f41f8381b819920d63` — matches
> Forge's report and the `prepared.json` identity pin), `build/kernel-d47.series`,
> `build/83_kernel_delta_stable_mac.sh`, `build/75_kernel_delta_coherent_dma.sh` (diff),
> `build/test_wifi_mac.py` (diff), `tests/wifi_mac_host_d47.c`,
> `patches/kernel/DELTA-NOTES.md`, and the built d47 tree at
> `~/.hermes/cache/scratch/opencode/forge-m6/build-d47/source/kernel-3.10`
> (kernel revision `96e535524cb10b9e3d9ea2d0e69599726605ae8e`, 38-patch series).

---

## Verdict (overall): **WARN**

**WARN solely because the hardware gates M1–M9 (spec §7.2) are unexecuted — I have no
device; they are Hera's job.** Every offline check I ran passed, including all three
declared deviations (each independently re-proven, not rubber-stamped), the full §5.6
gate block, the T1–T11 host suite with mutation testing, and a whole-tree
byte-identity proof of the scope claim.

- **Code is cleared: YES** (offline evidence complete; see table below).
- **Release is cleared: NO** — pending M1–M9 on hardware plus the release-time
  conditions in §4 of this report (manifest, release docs, user-facing migration note).
- Overall risk: **Low** for the code delta itself (fail-closed design, two-file scope
  proven byte-exact, no write paths); the residual risk is hardware behavior, which is
  exactly what M1–M9 exist to retire.
- Confidence: **High** (every conclusion below is backed by a command I executed and
  whose output I inspected; nothing is inferred from Forge's report alone).

## Evidence table

| # | Check (task item) | Result | Evidence (all executed by Karen) |
|---|--------------------|--------|----------------------------------|
| 1 | Byte contract §3: seeded CID → `02:30:03:a1:05:60` | ✅ PASS | Independent math: fold `0x4a^0x32^0x51^0x19=0x30`; PSN `0x03a10560` → `03:a1:05:60`; sysfs-order check BE(raw_cid)==CID bytes. Confirmed by host test T3 and by mutations 2/3 going red |
| 2 | PSN provenance vs MMC core decode | ✅ PASS | `mmc.c` MMC-v4 branch: `cid.serial = UNSTUFF_BITS(resp, 16, 32)` = CID bytes 10–13 = `0x03a10560` — matches live `/sys/.../serial`; `msdc_get_host(MSDC_EMMC, MSDC_BOOT_EN, 0)` semantics verified in sd.c:8885–8910 |
| 3 | Producer matches spec §2 verbatim | ✅ PASS | Built tree sd.c:8913–8937 == spec §2 code block (comment, NULL triple-check, `mmc_card_mmc`, snapshot, `EXPORT_SYMBOL`); placement after `EXPORT_SYMBOL(msdc_get_host);`, before `mmc_get_disk` |
| 4 | Consumer matches spec §3 (modulo deviation a) + §4 precedence ladder | ✅ PASS | Built tree gl_kal.c:3237–3289; call site 3324 `return q5DeriveStableNetworkAddress(prMacAddr);` + `return FALSE; /* The caller will retain the valid eFUSE address. */`; ladder byte-identical to D43's |
| 5 | **Deviation (a)** array typedef → `(*prMacAddr)[n]` | ✅ CORRECT | `wlan_oid.h:328` `typedef UINT_8 PARAM_MAC_ADDRESS[PARAM_MAC_ADDR_LEN];` (LEN=6 at :232). Spec-style `prMacAddr[0]=0x02;` = hard compile error (gcc: "assignment to expression with array type", exit 1 — demonstrated). Forge-style compiles `-Wall -Wextra` clean and writes correct bytes. Caller chain verified: wlan_lib.c:3936 `PARAM_MAC_ADDRESS rMacAddr;` → `&rMacAddr` |
| 6 | **Deviation (b)** no `/data/misc/wifi/q5-stable-mac` literal in gl_kal.c | ✅ CORRECT | Built gl_kal.c: 0 hits. Patch `+` lines: 0 hits; exactly 1 hit on a `-` line (the D43 `filp_open` deletion — correct audit location). Shortened comment preserves the documentation. Gate-block negative injection proves the gate genuinely aborts, so the spec's verbatim comment could never have coexisted with gate 2 |
| 7 | **Deviation (c)** errexit `!`-exemption fix | ✅ CORRECT | Empirical bash proof: bare `! grep -q forbidden <file-with-forbidden>` under `set -euo pipefail` exits 0 (bug real); `… \|\| { echo; exit 1; }` exits 1 when present, 0 when absent; bare must-FIND grep still aborts when missing. End-to-end: the actual d47 gate block standalone → green on clean tree, exit 1 on injected tree |
| 8 | Scope gate §5.6.6/§5.6.7: exactly sd.c + gl_kal.c; no defconfig hunk | ✅ PASS | Gate string-equality passes; `git apply -R` + re-apply round-trips byte-identically; **full recursive diff of the built d47 tree vs an independently prepared post-D46+D47 tree: 0 differences across the entire kernel tree** |
| 9 | wlan_lib.c uptime branch + `fgIsEmbbededMacAddrValid` unchanged | ✅ PASS | All 4 must-FIND greps hit (1/1/1/1) in built tree; wlan_lib.c byte-identical between d46-baseline+D47 and built d47 trees (recursive diff) |
| 10 | No regression to D1–D46 (kpd/touch/audio/FM/codec/USB/camera/defconfig/Kconfig/Makefile) | ✅ PASS | Recursive diff = 0 differences ⇒ every non-D47 file byte-identical to shipped v1.0.1 source; m5 D45/D46 invariant greps re-run green; `test_kpd_filter.py` G1–G6 PASS; `test_touch_key_protocol.py` PASS; `.config`: JUMP_LABEL off, RODATA on, CONSYS_6582, MMC=y |
| 11 | Host test replay T1–T11 (d47 branch) | ✅ PASS (11/11) | `python3 build/test_wifi_mac.py <built d47 tree>` → PASS, exit 0; spliced test.c verified to contain the REAL extracted kernel functions; mocks semantically faithful to `nic/mac.h` macros |
| 12 | Canonical interpreter | ✅ PASS | PATH `python3` 3.14.3 (what the repo's `#!/usr/bin/env python3` resolves to) → PASS; cross-check `/usr/bin/python3` 3.12.3 → PASS |
| 13 | Artifact: `out/boot-d47.img` sha256 | ✅ PASS | Exists, 16777216 bytes; `sha256sum` = `96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694` == expected == `.sha256` sidecar == build run log |
| 14 | Mutation check (scratch copy, NOT repo) | ✅ PASS | Mutation 1 (derive disabled → uptime-only) → RED at T3; restore → GREEN. Extra: fold-byte mutation → RED; little-endian-PSN mutation → RED; restore → GREEN |
| 15 | No NVRAM/calibration/eFUSE/protected-partition write path | ✅ PASS | Added-lines audit: reads only (`memcpy` into local buffer, `cid.serial` read), DBGLOG print, writes only to the caller's MAC buffer; no `filp_open`/`set_fs`/`get_ds`/`vfs_*` in added lines; no NVRAM/OTP/MTD/partition tokens; producer issues no MMC I/O |
| 16 | Binary-level confirmation | ✅ PASS | `nm vmlinux`: `T msdc_get_boot_emmc_cid` + `__ksymtab_` + `__kstrtab_`; `strings`: `Q5 stable MAC %02x:…` present, `q5-stable-mac` absent; build log: `mt6582/sd.o` + `gl_kal.o` compiled, 0 warnings in D47-touched regions (17 pre-existing gl_kal.c warnings elsewhere) |
| 17 | Series + wrapper + DELTA-NOTES deliverables | ✅ PASS | `kernel-d47.series` = d46.series + exactly one line; `83_kernel_delta_stable_mac.sh` == spec §5.3 verbatim, executable; DELTA-NOTES D47 entry == spec §5.7 block verbatim; 75-script diff = exactly the four §5.4 edits; `test_wifi_mac.py` diff = docstring + auto-detect only; legacy `tests/wifi_mac_host.c` untouched and legacy d43 tree still passes (auto-detect verified both directions) |
| 18 | Hardware gates M1–M9 (spec §7.2) | ⚠️ **WARN** | **Unexecuted — hardware-dependent, no device available.** Not marked PASS; listed in §5 for Hera to carry forward |


---

## 1. The three deviations — independent verdicts

### Deviation (a): `PARAM_MAC_ADDRESS` array typedef → `(*prMacAddr)[n]` — **CORRECT (load-bearing; the spec sketch was uncompilable)**

This is the one deviation that if gotten wrong would produce either a build failure or
silent memory corruption, so I proved both halves from scratch:

1. **The typedef is an array type in this tree** (not a pointer, not a struct):
   `drivers/misc/mediatek/connectivity/conn_soc/drv_wlan/mt_wifi/wlan/include/wlan_oid.h:328`
   reads `typedef UINT_8          PARAM_MAC_ADDRESS[PARAM_MAC_ADDR_LEN];` with
   `#define PARAM_MAC_ADDR_LEN 6` at wlan_oid.h:232. The same array-typedef pattern
   exists in the combo trees (mt6620/mt6628/mt6630 wlan_oid.h) — it is vendor-wide.
2. **The spec's own sketch does not compile.** With the mandated signature
   `q5DeriveStableNetworkAddress(PARAM_MAC_ADDRESS *prMacAddr)`, `prMacAddr[0]` has
   type `UINT_8[6]` (the array lvalue itself). I compiled the spec-style line in
   isolation:
   ```
   error: assignment to expression with array type
       prMacAddr[0] = 0x02;   /* spec §3 sketch style */
                     ^
   ```
   (gcc, exit 1). Additionally, passing `prMacAddr[0]…[5]` as the DBGLOG varargs would
   decay to pointers, not the byte values — the log line would print pointers, not the
   MAC. Forge's report says the same; I did not take its word for it.
3. **Forge's `(*prMacAddr)[n]` is correct and byte-equivalent to D43's semantics.**
   `(*prMacAddr)` is the caller's 6-byte array; `[n]` is the n-th byte. I compiled the
   Forge-style function with `-Wall -Wextra` — clean — and confirmed it writes the
   intended bytes. The caller chain closes the proof: wlan_lib.c:3936 declares
   `PARAM_MAC_ADDRESS rMacAddr;` and wlan_lib.c:3947 passes `&rMacAddr`, so the
   function writes exactly the 6 bytes the caller will hand to the firmware — the same
   bytes D43's `kalMemCopy(prMacAddr, address, MAC_ADDR_LEN)` produced. The DBGLOG
   arguments are `(*prMacAddr)[0…5]` — `UINT_8` values, correctly promoted for `%02x`.
4. The patch also carries an explanatory comment at the assignment site
   ("PARAM_MAC_ADDRESS is an array typedef, so bytes are addressed through the
   pointer") — good defensive documentation.

**Verdict: deviation (a) is not a deviation from the spec's intent but the only
compilable realization of it. The byte contract is preserved exactly.**

### Deviation (b): shortened comment line — **CORRECT (the spec contradicted itself; Forge resolved it the right way)**

1. **The contradiction is real.** Spec §3's mandated comment block contains the
   literal `…The D43 /data/misc/wifi/q5-stable-mac file fallback…`, while §4
   ("every mention … removed"), §5.6.2 (gate greps must FAIL) and §5.7 invariant (1)
   all require that exact string to grep-fail in gl_kal.c. Both cannot hold: with the
   verbatim comment, gate 2 can never pass.
2. **The gate genuinely aborts.** I ran the actual d47 gate block (extracted verbatim
   from `build/75_kernel_delta_coherent_dma.sh`) standalone against a scratch copy of
   the built tree with the literal injected into gl_kal.c:
   ```
   D47 gate (2): /data/misc/wifi/q5-stable-mac must be gone from gl_kal.c
   exit 1
   ```
   and against the clean tree: `ALL GATES GREEN`, exit 0. So the invariant Forge kept
   is enforced, not aspirational.
3. **The literal is gone from the kernel.** Built-tree gl_kal.c: 0 hits. Patch `+`
   lines: 0 hits. The literal appears exactly once in the patch, on a `-` line — the
   D43 `filp_open` deletion (patch line 79) — which is where the audit trail (§5.6.6
   scope gate, `git log`) expects the removal to be visible. Binary confirmation:
   `strings build/vmlinux | grep -c q5-stable-mac` → 0.
4. **Precedence of the resolution is right.** The grep-FAIL invariant is stated in
   four normative places; the comment's exact wording is illustrative documentation.
   Forge kept the invariant and preserved the documentation value
   ("The D43 q5-stable-mac file fallback (under /data) was unreachable…"). I verified
   the shortened line is on the `+` side of the patch (patch line 52).

**Verdict: correct call, correctly executed.**

### Deviation (c): explicit `|| { echo; exit 1; }` on must-NOT-find gates — **CORRECT (real bash bug, real fix, negative-tested end-to-end)**

1. **The bash semantics claim is true.** Under `set -e`, a command whose status is
   inverted with `!` is exempt from errexit. I proved it empirically:
   ```
   #!/usr/bin/env bash; set -euo pipefail
   ! grep -q 'forbidden string' file_with.txt   # file DOES contain it
   echo "OLD STYLE: script continued despite forbidden pattern (BUG)"
   ```
   → prints the message, **exit 0**. A bare `! grep` gate never aborts, even when the
   forbidden pattern is found. (Forge's report says this was discovered live during
   the milestone — run 1 found the path string and the build still completed. The
   behavior I reproduced confirms the mechanism.)
2. **The fix is correct in both directions.** `! grep -q pat file || { echo …; exit 1; }`:
   pattern present → `! grep` fails → `||` fires → exit 1 (I measured exit 1 with the
   message on stderr); pattern absent → status 0 → continues silently (exit 0). No
   false positives.
3. **Must-FIND gates correctly stay bare.** A bare `grep -q required missing-file`
   under errexit aborts (I measured exit 1) — no change needed there.
4. **End-to-end gate proof.** The standalone gate-block run (deviation b, point 2)
   exercised the real gate text from the build script: green on the clean tree,
   abort-on-injection. The gates now genuinely abort on failure.
5. **Residual note (pre-existing, not a D47 defect):** the *inherited m5 block* keeps
   its original bare-`! grep` style (per the §5.4 four-minimal-edits constraint). I
   re-verified its forbidden patterns are genuinely absent in the d47 tree, so it
   passes today — but those legacy gates would not abort on a future regression.
   That is unchanged v1.0.1 behavior; flagged in §4 as next-wave hardening.

**Verdict: correct, and it fixed a gate that was silently dead as the spec wrote it.**


---

## 2. Scope + regression findings

### Scope gate (task item 3) — PASS, proven three independent ways

1. **Patch file set:** the §5.6.6 string-equality gate passes — the patch's `--- a/`
   lines are exactly the two permitted files (gl_kal.c, sd.c), and there is no
   `^--- a/arch/arm/configs/` hunk (gate 7). Visual inspection of the full 127-line
   patch agrees: two file sections, hunks M1 (sd.c @8909), G1 (gl_kal.c @3234),
   G2 (gl_kal.c @3298).
2. **Round-trip:** in a scratch copy I reverse-applied the repo's D47 patch off the
   post-D47 tree with `git apply -R` (strict context matching) — clean; the post-D46
   state re-emerged (D43's `q5ReadPersistentNetworkAddress` back: 2 hits; D47 symbols
   gone: 0 hits). Forward re-apply — clean; both files then `cmp` **byte-identical**
   to the built d47 tree's files.
3. **Whole-tree identity (strongest):** `prepared.json` comparison — the built d47
   tree and the independently prepared post-D46 tree share the same pinned kernel
   revision (`96e5355…`) and **identical sha256 for all 37 common patches**; the only
   difference is D47. A full recursive `diff -qr` of the two source trees returned
   **0 differences**. Therefore the complete d47-vs-shipped-v1.0.1 source delta is
   exactly the D47 patch, which touches exactly two files. Nothing else — not a
   Makefile, not a Kconfig, not a defconfig line — moved.

### wlan_lib.c untouched — PASS

All four §5.6.5 must-FIND markers hit in the built tree (1/1/1/1):
`u4SysTime = kalGetTimeTick();`, `kalMemCopy(&rMacAddr[3], &u4SysTime, 3);`,
`rMacAddr[1] = 0x08;`, and the capability assignment
`fgIsEmbbededMacAddrValid   = (BOOLEAN)prEventNicCapability->ucMacAddrValid;`
(spacing matches the file's actual alignment). The uptime branch remains as
last-ditch only, exactly as the spec requires. The recursive diff independently
proves wlan_lib.c is byte-identical to the d46 baseline.

### No regression to shipped D1–D46 (task item 4) — PASS

- **Source level:** the whole-tree 0-difference proof (above) covers every
  untouched-surface entry in §5.8/§11 in one stroke: kpd, touch (GSL/mtk-tpd), audio,
  FM, codec, USB, camera, `q5_defconfig`, every Kconfig/Makefile — all byte-identical
  to the shipped v1.0.1 kernel source.
- **Gate level:** I re-ran the inherited m5 D45/D46 invariant greps against the built
  d47 tree — all pass (`KPD_PMIC_RSTKEY_MAP` absent; `fchrkey(0)` present / `(1)`
  absent; `0x166,0x1,0x1,1` absent; `pwrkey(1)` present; VOLDOWN/VOLUMEUP keymap +
  1024 debounce present; `kpd_keymap_handler` reports nothing; `(HZ/50)` present /
  `HZ/10` absent; `WLAN AHB ISR` / `WLAN TX THREAD` / `HifAhbPltmSuspend/Resume`
  present).
- **Host-test level:** `build/test_kpd_filter.py` → PASS G1–G6 (I8/I9 evidence);
  `build/test_touch_key_protocol.py` → PASS (I1 evidence).
- **Config level:** built `.config` asserts hold: `# CONFIG_JUMP_LABEL is not set`,
  `CONFIG_DEBUG_RODATA=y`, `CONFIG_MTK_COMBO_CHIP_CONSYS_6582=y`, `CONFIG_MMC=y`;
  `q5_defconfig` byte-identical to the d46 tree (recursive diff) — zero drift.
- **Repo level:** `git status` shows exactly the seven §5 deliverables (plus `.specs/`
  workflow docs); the `75` script diff contains exactly the four §5.4 edits
  (tag list `+d47`; wifi-mac test `d43‖d47`; m5 block `d46‖d47`; new d47 gate block
  before the `KBUILD_BUILD_USER` export); `build/test_wifi_mac.py` diff is the
  docstring rewrite (Forge deviation 4 — accurate and minimal) plus the §5.5
  auto-detect; legacy `tests/wifi_mac_host.c` is untouched and the frozen d43
  workflow still passes (I ran `test_wifi_mac.py` against the legacy d43 tree →
  legacy template auto-selected → PASS — detection verified in both directions).
- **Binary level:** `mt6582/sd.o` and `gl_kal.o` compiled fresh in `out/d47-build.log`
  with **zero warnings in the D47-touched regions** (gl_kal.c 3237–3325, sd.c
  8913–8937); the 17 gl_kal.c warnings in the log are pre-existing vendor warnings at
  unrelated lines (4828–4935).

### No NVRAM/calibration/eFUSE/protected-partition write path (task item 7) — PASS

Audited every added line of the patch. The added code performs: a host lookup
(`msdc_get_host`), three NULL checks, an `mmc_card_mmc()` type check, a `memcpy` of
`raw_cid` **into** a caller-supplied local buffer, a read of `cid.serial`, writes to
the caller's 6-byte MAC buffer, and a DBGLOG print. There is no `filp_open`, no
`set_fs`/`get_ds`, no `vfs_*`, no NVRAM/calibration/OTP/MTD/partition API, and no MMC
I/O of any kind (the snapshot reads in-memory post-probe data). The only "eFUSE" token
in added lines is the word inside a comment. Invariant I13 holds; the producer is
read-only by construction.

### Producer/consumer correctness against spec §2/§3/§4 (task item 1) — PASS

- Producer is spec-§2-verbatim (comment block included) and correctly anchored
  (after `EXPORT_SYMBOL(msdc_get_host);`, before `mmc_get_disk`). `msdc_get_host`'s
  semantics verified in-tree: walks `mtk_msdc_host[]` matching
  `host_function==MSDC_EMMC && boot==MSC_BOOT_EN` — resolves msdc0 on Q5; prints one
  KERN_ERR and returns NULL if absent, which the producer converts to `-ENODEV`
  (fail-closed).
- Consumer implements the §3 layout exactly (modulo deviation a). I re-derived the
  byte contract from first principles rather than trusting the spec's arithmetic:
  - sysfs `cid` order == big-endian bytes of `raw_cid[0..3]` (verified
    programmatically against the live CID string);
  - `cid.serial = UNSTUFF_BITS(resp, 16, 32)` in the MMC-v4 decode branch
    (drivers/mmc/core/mmc.c) = CID bytes 10–13 = `0x03a10560` — the derived
    MAC's last four bytes are literally the `/sys/block/mmcblk0/device/serial`
    bytes, so the field-verifiability claim (§3, §6) is sound;
  - fold: `cid[2]=0x4a ^ cid[6]=0x32 ^ cid[14]=0x51 ^ cid[15]=0x19 = 0x30`;
  - **derived MAC = `02:30:03:a1:05:60`** for CID
    `90014a4838473264040503a105605119` / PSN `0x03a10560` — matches the spec's
    validation anchor, the host-test fixture, and Forge's report.
- Precedence ladder (§4) intact and byte-identical to D43's structure: factory NVRAM
  wins; valid eFUSE wins (`return FALSE` retains it); `fgIsMacAddrOverride` wins;
  deterministic derive fires only when NVRAM is error/broadcast/zero AND
  `fgIsEmbbededMacAddrValid == FALSE`; producer failure or PSN==0 → FALSE → the
  untouched uptime branch behaves exactly as pre-m6. Fail-closed everywhere; no NULL
  dereference path (helper checks all three pointers; consumer checks return + psn).


---

## 3. Host-test result — exact T1–T11 outcome

**Command (replayed by Karen):**
`python3 build/test_wifi_mac.py ~/.hermes/cache/scratch/opencode/forge-m6/build-d47/source/kernel-3.10`

**Output (verbatim):**
```
PASS: factory/eFUSE/override priority, deterministic eMMC-CID fallback (02:30:03:a1:05:60), fail-closed on producer failure/PSN=0, LAA+unicast invariant
```
Exit 0. The d47 branch auto-selected (`'q5DeriveStableNetworkAddress' in source` →
template `tests/wifi_mac_host_d47.c`), compiled with
`cc -std=gnu99 -Wall -Wextra -Werror -fsanitize=address,undefined`, run under
ASan/UBSan. The suite is assert-based: the single PASS line means every T1–T11
assertion held; any failure aborts with SIGABRT and a non-zero exit (demonstrated
live in the mutation runs below, which fail at the T3 assert with exit 1).

| Test | Assertion (from `tests/wifi_mac_host_d47.c`) | Result |
|------|----------------------------------------------|--------|
| T1 | factory NVRAM present → factory bytes returned; `msdc_calls == 0` | ✅ |
| T2 | eFUSE valid (`fgIsEmbbededMacAddrValid=TRUE`) + NVRAM zeroed → FALSE; `msdc_calls == 0` (caller retains eFUSE) | ✅ |
| T3 | NVRAM zeroed, no eFUSE → TRUE; out == `02:30:03:a1:05:60` **hardcoded live-unit fixture**; `msdc_calls == 1` | ✅ |
| T4 | multicast NVRAM, no eFUSE → TRUE; same derived bytes | ✅ |
| T5 | NVRAM read error, no eFUSE → TRUE; same derived bytes | ✅ |
| T6 | producer failure (`msdc_get_boot_emmc_cid` → −ENODEV) → FALSE | ✅ |
| T7 | producer success but PSN == 0 → FALSE | ✅ |
| T8 | two consecutive fallback calls → identical bytes (determinism) | ✅ |
| T9 | PSN ∈ {0x00000001, 0x80000000, 0xffffffff} → TRUE and `(out[0] & 3) == 2` (LAA+unicast for arbitrary seeds) | ✅ |
| T10 | `fgIsMacAddrOverride=TRUE` → override bytes; `msdc_calls == 0` | ✅ |
| T11 | byte contract: `out[2..5] ==` big-endian PSN bytes | ✅ |
| guard | fixture sanity: nonzero, `0x02`, LAA+unicast | ✅ |

**T1–T11: 11/11 PASS.**

**Why I trust the suite (adversarial checks I ran beyond the task):**
- The harness splices the **real extracted kernel functions** (not re-typed copies) —
  I replicated the extraction and verified the spliced `test.c` contains the tree's
  byte-identical derive body and precedence ladder, with no D43 remnants.
- The template's mock macros are semantically faithful to the real ones in
  `wlan/include/nic/mac.h` (`IS_BMCAST_MAC_ADDR` = first-byte bit-0 test,
  `EQUAL_MAC_ADDR` = 6-byte memcmp, `COPY_MAC_ADDR` = 6-byte copy,
  `NULL_MAC_ADDR` = zeros).
- The template matches spec §5.5: msdc mock verbatim, `reset()` seeds the live-unit
  fixture (`mock_cid = {0x90014a48, 0x38473264, 0x040503a1, 0x05605119}`,
  `mock_psn = 0x03a10560`), legacy file mocks dropped, `kalCfgDataRead16` + glue
  structs kept.

**Canonical interpreter:** the repo's scripts pin `#!/usr/bin/env python3`; on this
host that resolves to python 3.14.3 — PASS. Cross-checked under `/usr/bin/python3`
(3.12.3) — PASS. Same result under both.

**Artifact:** `out/boot-d47.img` exists (16777216 bytes, repacked over the d42-r3
16 MiB base, never flashed). `sha256sum` =
`96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694` — matches the
expected value, the `out/boot-d47.img.sha256` sidecar, and the build run log's final
line. Patch provenance pinned: `prepared.json` records the D47 patch sha
`a5f89e2645d99f0f7cfc2b4c025d1d88dfbc717358b898f41f8381b819920d63`, equal to my
independent `sha256sum` of the repo patch.

### Mutation check (task item 6) — PASS, extended

All mutations were performed in a scratch copy under
`~/.hermes/cache/scratch/opencode/karen-m6/mutation/` — the repo tree and the built
tree were never modified.

| Mutation | Change | Host-test result |
|---|---|---|
| 1 (task-mandated) | derive disabled → `return FALSE` unconditionally (old uptime-only behavior: fallback never fires, caller's uptime branch takes over) | **RED** — `Assertion 'select_address(&out) && !memcmp(out,fixture,6) && msdc_calls==1' failed` (the T3 assert), exit 1 |
| 2 (extra, adversarial) | fold byte broken: dropped `^ cid[15]` term | **RED** — same T3 assert, exit 1 |
| 3 (extra, adversarial) | PSN placed little-endian in mac[2..5] | **RED** — same T3 assert, exit 1 |
| restore | original file restored (`cmp`-verified) | **GREEN** — PASS, exit 0 |

Interpretation: the suite exercises the fix, not the fixture — it detects the
uptime-only revert (mutation 1) AND both halves of the byte contract (fold byte,
PSN endianness), and the hardcoded fixture is genuinely asserted, not decorative.

---

## 4. Release-gate conditions surfaced (none block the code; all block "release cleared")

1. **Hardware gates M1–M9 unexecuted** — see §5. This is the primary reason the
   overall verdict is WARN.
2. **No v1.0.3 release manifest yet.** `manifests/` latest is `release-v1.0.1.json`;
   spec §9.1 requires sha-pinned manifests at release. The boot image itself is pinned
   (`out/boot-d47.img.sha256`), but the release manifest is a release-time task
   (Hera), as is the full-zip asset pinning.
3. **Release docs not yet updated.** `CURRENT-STATUS.md` still describes the v1.0.1 /
   D43-R4 state (no mention of m6/D47/stable MAC), and no `docs/releases/v1.0.3.md`
   exists. The user-facing **migration note** (spec §8/R2: first d47 boot changes the
   MAC exactly once more, then never again) must reach the user before flash.
4. **Intentional inert residuals (spec §4 ADR-m6-PLACE + §12 — queued next wave, not
   defects):** `q5-stable-mac` still appears in `build/q5-wifi-address.sh` (2 hits),
   `build/test_wifi_reconnect.py` (1), `WIFI-BRINGUP.md` (1), the legacy
   `tests/wifi_mac_host.c` template, the historical D43 patch, and the
   DELTA-NOTES/75-gate documentation of the invariant. The **kernel** is clean: 0 hits
   in built gl_kal.c and 0 `q5-stable-mac` strings in vmlinux. The userspace script
   keeps creating the file harmlessly until the next system-image cycle removes it.
5. **Informational — spec wording vs pipeline shape (G-B3):** spec §7.1 G-B3 says the
   D47 sha is "recorded in `out/d47-prepare.log` (prepare_kernel.py identity block)";
   in fact the identity block lives in the work dir's `prepared.json` (verified: pins
   the correct sha), and the log contains only the kernel path — the same shape as the
   d43 log, i.e. pre-existing. Intent (provenance) satisfied; wording inaccurate.
6. **Pre-existing gate weakness (inherited m5 block):** its must-NOT-find gates use
   bare `! grep` (errexit-exempt — see deviation (c)). Patterns are genuinely absent
   today (re-verified), so v1.0.1 behavior is unchanged, but a future regression
   would not abort the build. Recommend applying the same
   `|| { echo; exit 1; }` hardening next wave when the four-minimal-edits constraint
   no longer applies.
7. **Forge's deviation 4 (test_wifi_mac.py docstring):** verified minimal, accurate,
   and consistent with the auto-detect behavior. No issue.

---

## 5. Hardware gates — **WARN (unexecuted, hardware-dependent)** — for Hera to carry forward

I have no device. These are returned unexecuted per spec §7.2; **not marked PASS; no
results invented.** Offline evidence predicts `02:30:03:a1:05:60` on the seed unit,
but prediction is not verification.

| Gate | Procedure (adb) | Pass criterion | Status |
|------|-----------------|----------------|--------|
| M1 identity shape | `ip link show wlan0` / `cat /sys/class/net/wlan0/address` | first byte `02`; last four bytes == `cat /sys/block/mmcblk0/device/serial` byte-for-byte (seed unit: `02:30:03:a1:05:60`) | ⚠️ WARN (unexecuted) |
| M2 cold-boot stability | 5× full power-off/on, record MAC each boot | all five identical | ⚠️ WARN (unexecuted) |
| M3 reconnect stability | 10× Wi-Fi toggle + 3× AP re-association; record MAC | identical throughout; one `dmesg` derive line per start | ⚠️ WARN (unexecuted) |
| M4 router stickiness | UniFi client history + DHCP leases over the M2/M3 window | single client identity; lease re-used/renewed, no new IP per reconnect | ⚠️ WARN (unexecuted) |
| M5 derive provenance | `dmesg \| grep 'Q5 stable MAC'` | ≥1 hit, value matches M1 | ⚠️ WARN (unexecuted) |
| M6 Wi-Fi regression (I6) | associate; ping gateway ×5; HTTPS GET 200 | pass as v1.0.1 | ⚠️ WARN (unexecuted) |
| M7 m5 spot checks (I8/I12) | VOL± media adjust; 15-min screen-off soak: `event0*`/`WLAN AHB ISR` within v1.0.1 thresholds | pass | ⚠️ WARN (unexecuted) |
| M8 touch/Home/USB smoke (I1/I5) | tap/swipe + bezel Home + adb/MTP 4 KiB sha | pass | ⚠️ WARN (unexecuted) |
| M9 migration note | first d47 boot MAC vs v1.0.1-era MAC | documented one-time change, then stable (tell user) | ⚠️ WARN (unexecuted) |

Also carried forward (spec §7.3/§8, observation-only): p2p0/SoftAP address stability
across one Wi-Fi toggle (R5); two-unit side-by-side uniqueness spot-check if a second
Q5 is reachable (R3).


---

## Defect summary

| Severity | Count | Items |
|---|---|---|
| Critical | 0 | — |
| High | 0 | — |
| Medium | 0 | — |
| Low | 1 | Pre-existing: inherited m5 must-NOT-find gates are bare `! grep` (errexit-exempt) and would not abort on a future regression. Unchanged v1.0.1 behavior, out of D47's scope constraint; harden next wave (§4 item 6). |
| Informational | 4 | (i) G-B3 wording: patch sha lives in `prepared.json`, not the prepare log (pre-existing pipeline shape; provenance intent satisfied). (ii) Release manifest + release docs + user migration note pending (release-time tasks, §4 items 2–3). (iii) Inert `q5-stable-mac` userspace residuals — intentional per spec §4/§12, next-wave cleanup. (iv) Forge's reported "1897 CC units" vs my count of 1885 `CC` lines in `out/d47-build.log` — counting-method difference, no material impact (both fresh-object evidence and warning audit verified directly). |

**No defects found in the D47 delta itself.** All three declared deviations verified
correct; the two spec defects Forge worked around (uncompilable sketch line,
self-contradicting comment literal) plus the dead-gate bash semantics were real, and
Forge's resolutions were the right ones.

## Release recommendation

**Code: Ready for Production (offline). Release: Requires the M1–M9 hardware session
before shipping — "Ready with Minor Fixes" is NOT claimed because no hardware
evidence exists yet.**

- **Code is cleared:** every offline gate in spec §7.1 (G-B1–G-B3) re-verified
  independently: §5.6 gates 1–8 replayed green (and negative-tested), host suite
  T1–T11 11/11 under ASan/UBSan with mutation proof, scope proven to two files by a
  whole-tree 0-difference identity proof, D1–D46 surfaces byte-identical, no write
  paths, artifact sha pinned and matching. The design is fail-closed: worst case
  (producer unavailable) the device behaves exactly as v1.0.1.
- **Release is not cleared** until: M1–M9 pass on hardware (Hera), the v1.0.3
  manifest is pinned, release docs + the one-time-MAC-change migration note reach
  the user, and the next-wave cleanup list (§4) is acknowledged.
- **What Hera should watch for on device:** the derive line
  `Q5 stable MAC 02:30:03:a1:05:60 from eMMC CID` in dmesg (M5) is the single
  fastest confirmation that the new path fired; its absence with a `00:08:22:…`
  address means the fallback chain fell through (would indicate a board-wiring
  assumption broke, i.e. R1 — the helper resolved no MSDC_EMMC+boot host).

*(End of report. Evidence commands replayable from this report's scratch dirs:
`~/.hermes/cache/scratch/opencode/karen-m6/{typedef-test,errexit,gateblock,mutation,roundtrip}`.
The repo tree was not modified by anything in this validation; the only file written
is this report.)*
