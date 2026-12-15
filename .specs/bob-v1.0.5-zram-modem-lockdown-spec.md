# Bob — v1.0.5 design spec: persistent zram + Wi-Fi-only modem lockdown + Wi-Fi rejoin helper repair (work package m8)

**Status:** offline design only. No device commands, no flashing, no edits to the installed
v1.0.4 image are part of this document. Karen validates artifacts and gates; Hera performs any
device write afterwards, only if Karen's gates pass. v1.0.4 remains an installed **test build**
(never a public release); v1.0.5 is also a **test build** until the outstanding second-network
and 48-hour Wi-Fi soak gates pass. No git tag, no public asset.

**Addendum (2026-12-15, owner directive):** the real second-network production failure
(§2.7) proved the shipped m7 rejoin helper defective on history-rich dumps. The bounded,
fail-closed helper repair is now the **THIRD combined workstream** of this same v1.0.5 test
build, alongside zram (ADR-2) and modem lockdown (ADR-1). It is carried through the delta
allowlist (§5.1), the device partition compare (§5.5), the source/target pins (§2.6), the
regression tests (§9 case 10), the TWRP install path (§5.7/G8, unchanged), and the release
gates (G10, §10). All prior installer correction (§5.7, Appendix B) and data preservation
are intact. One build, one install, one soak.

**Owner request (2026-12-15, paraphrased):** persist on the installed device what Hera proved
live: zram swap active, phone-modem daemons off, unknown-source installs off, ADB off by default
with the Settings toggle retained. Apple Music 4.9.7.2 remains user data and is **not** added to
this image. Addendum, same day: repair the rejoin helper's proven `ARG_MAX`-class failure as
part of this build; no public release until a fresh owner-controlled second-network retest
passes WITH an inhibited control at comparable uptime plus a 48-hour soak.

**Inputs (all in-tree):**
- `.specs/hermes-brief-v1.0.5-zram-modem-lockdown.md` (the brief)
- `.specs/hermes-followup-v1.0.5-wifi-only-boot.md` (the modem-boot follow-up)
- `.specs/hermes-brief-v1.0.5-rejoin-real-failure.md` (the real-failure addendum; §2.7)
- `.specs/bob-m7-wifi-reconnect-spec.md` (the preserved helper contract, V1..V5)
- `build/q5-wifi-rejoin.sh` (v1.0.4 baseline, sha `7b58d47c…`), `build/q5-wifi-rejoin.rc`
- `build/patch_wifi_only_boot.py`, `build/patch_fm_boot_node.py`, `build/q5_runtime_defaults.py`,
  `build/apply_system_defaults.py`, `build/84_system_delta_wifi_rejoin.py`,
  `build/85_device_partition_compare.py`, `build/package_checkpoint.py`,
  `build/install_adb_recovery.py`, `out/boot-d47.img`, `out/m7/system.img`,
  the v1.0.4/v1.0.1 bundles under `out/`.

---

## 1. Requirements and constraints (traceability)

| # | Requirement (brief) | Where satisfied |
|---|---|---|
| R1 | MINIMAL persistent update on top of the ACTUAL installed boot/system image | §3 ADR-3, §5 |
| R2 | Modem service disable: decide boot-image patch vs system init override, with init import/order evidence | §2.1–2.3, §3 ADR-1 |
| R3 | zram boot activation without unsafe live-system remount; one-shot init service after zram disk size and /data are ready; idempotent | §3 ADR-2, §4 |
| R4 | No CPU/overclock; no speed promises | §1 note, §12 |
| R5 | Preserve m7 helper and m5 SettingsProvider (and every other existing capability) | §2.4, §5, §6 preserve gates |
| R6 | Device image comparison and hashes are hard gates | §6, §7 (G5, G6, H-gates) |
| R7 | Lockdown: `install_non_market_apps=0`, `adb_enabled=0` applied LAST by Hera; Settings Developer Options stays accessible; no baked `stop adbd` | §3 ADR-4, §10 |
| R8 | Failure-safe boot/zram path | §8 |
| R9 | Test-build status; no tag/asset; no SSID/MAC/IP/credentials/names in tracked output | §11 |
| R10 | v1.0.4 treated as installed test build, not public release | §0, §11 |
| R11 | Rejoin helper repair: bounded, fail-closed streaming parse of `dumpsys wifi`; V1..V5 contract, 20 s poll and 60/240/600 s reconnect bounds preserved; no raised env limits, no host-builtin reliance; old-helper failure and new-helper pass both proven against a large real-shaped fixture, host-side and then on-device | §2.7, ADR-6, §4.3, §5.8, §9 case 10 |
| R12 | No public release until a FRESH on-device second-AP retest passes post-install WITH an inhibited control at comparable uptime, plus the 48 h soak | §10 step 6, G10 |

Non-negotiables inherited from prior milestones: d47 kernel (stable eMMC-derived MAC, D38
network-panic fix, D45/D46 Wi-Fi), D39 touch/Home baseline, FM, audio HAL `a7cc2dbe…`, Wi-Fi
firmware `07dc74f8…`, media codec limits, USB MTP fix (no mass_storage), removed browser set,
branding, WebView 119, m5 T2 SettingsProvider (`def_wifi_sleep_policy=0`), and the m7 rejoin
helper — preserved **in full function and contract**, repaired **in implementation** for the
proven `ARG_MAX`-class defect (ADR-6 is the single sanctioned change to m7 content; the rc,
the service shape, the V1..V5 contract and every rate bound are byte- or semantics-identical).
Nothing that currently works may regress.

---

## 2. Verified evidence base (all gathered host-side; no device contact)

### 2.1 Import and boot-order evidence (d47 ramdisk, `out/boot-d47.img` sha256 `96e0418e…f284fa`,
byte-identical to the boot image the device runs and to the v1.0.4 bundle's `boot.img`)

- `init.rc` imports: `/init.environ.rc`, `/init.usb.rc`, `/init.${ro.hardware}.rc`
  (= `init.mt6582.rc`), `/init.usb.configfs.rc`, `/init.${ro.zygote}.rc`, `/init.cm.rc`.
- `init.mt6582.rc` imports `/init.mt6582.usb.rc` then **`/init.modem.rc`** (line 3). No rc file in
  the ramdisk imports anything under `/system`; there is **no** `import /system/etc/init/…` line.
- The ramdisk `init` binary nevertheless contains the compiled-in strings `/system/etc/init`,
  `/vendor/etc/init`, `/odm/etc/init` (`strings` evidence): this CM 7.1 init loads
  `/system/etc/init/*.rc` itself, after `/system` is mounted. This is why the shipped m6
  (`/etc/init/q5-wifi-address.rc`, trigger `on post-fs-data`) and m7
  (`/etc/init/q5-wifi-rejoin.rc`, property triggers) files work on the device today — direct
  running proof that a `/system/etc/init` rc with an `on post-fs-data` trigger executes during
  boot. A system rc is parsed strictly **after** the ramdisk files that define the services it
  might otherwise try to redeclare (see ADR-1).
- Boot sequencing (`init.rc`): `on late-init` → `trigger fs` (mount_all, incl. `/system`,
  `/data` per `fstab.mt6582`: `/data` is `wait,check`) → `trigger post-fs` →
  **`trigger post-fs-data`** (line 288) → … → `trigger boot` (line 297); `on boot` →
  `class_start core` (line 590), then `class_start main`, `class_start late_start`.
  Therefore an `on post-fs-data` action runs **after `/data` is mounted and before** any
  `class core`/`class main` service starts.

### 2.2 Modem services in the d47 ramdisk `init.modem.rc`
(sha256 `272bc3996cee92197debfa8c0979c9433ff0c1ce037df5cb0a9b98db8a2d8a58` — the exact pin
already asserted by `build/patch_wifi_only_boot.py`)

- `service ccci_fsd /system/bin/ccci_fsd 0` — `class core`, `oneshot`, **no `disabled`**.
- `service ccci_mdinit /system/bin/ccci_mdinit 0` — `class core`, **no `disabled`**.
- Also present (untouched by this spec, and by the existing patch): `gsm0710muxd*`,
  `muxreport-daemon`, `ril-daemon-mtk*`, `md_minilog_util`, `permission_check`, `ccci_rpcd`,
  `pppd*`, `terservice` — most already carry `disabled`. The R4 change adds `disabled` to
  exactly the two `ccci_*` services and nothing else.
- Android init ignores later duplicate service names (`ignored duplicate definition`), so a file
  parsed later (any `/system/etc/init` rc) **cannot** retroactively disable a ramdisk service;
  a post-hoc `stop` from a property trigger is the only system-side mechanism, and it runs after
  the daemon already did its boot work (ccci_fsd is `oneshot` — its work is done by then).

### 2.3 Live evidence (from the brief, treated as given)

- On v1.0.4: `init.svc.ccci_fsd=running`, `init.svc.ccci_mdinit=running`. Stopping each for 20 s,
  then both together for 25 s, left Wi-Fi `COMPLETED`. No demonstrated Wi-Fi dependency; the
  earlier inconclusive run is superseded by the two clean controls.
- zram on the live d47 kernel: `/dev/block/zram0` present with `disksize` already
  `402653184` bytes; after manual `mkswap`+`swapon`, `SwapTotal=393212 kB`, ~49 MB used under
  app load. Apple Music cold start after compile did **not** improve.
- Unknown-sources already `0` on the device; ADB currently ON deliberately; Developer Options
  exposed (`development_settings_enabled=1`).

### 2.4 Why `/dev/block/zram0` was "already configured" (decisive ramdisk finding)

The d47 ramdisk already contains, unmodified from stock:

```
service enableswap /system/bin/sh /enableswap.sh
    class core
    oneshot
```

with `/enableswap.sh` =

```sh
#!/bin/sh
echo $((384*1024*1024)) > /sys/block/zram0/disksize
/system/bin/tiny_mkswap /dev/block/zram0
/system/bin/tiny_swapon /dev/block/zram0
```

`384*1024*1024 = 402653184` — the exact size Hera observed. In the v1.0.4 system image,
`/system/bin/tiny_mkswap` and `/system/bin/tiny_swapon` are **absent**, while
`/system/bin/mkswap` and `/system/bin/swapon` exist (toybox symlinks). So on every boot today
the stock service sets `disksize` (succeeds) and then fails both swap steps silently (binaries
missing) — which is precisely the observed "disksize configured, swap off" state. The stock
service is `class core`, i.e. it starts at `on boot` (`class_start core`), strictly **after**
`post-fs-data`.

### 2.5 Kernel capability

Pinned source `arch/arm/configs/q5_defconfig` (d47 series): `CONFIG_SWAP=y`, `CONFIG_ZSMALLOC=y`,
`CONFIG_ZRAM=y` (built-in, not a module). Combined with §2.3/§2.4: **no kernel or ramdisk
rebuild is needed for zram**; zram activation is a pure userspace task against an existing node.

### 2.6 Baseline artifact pins

| Artifact | sha256 |
|---|---|
| Installed boot input `out/boot-d47.img` (= v1.0.4 bundle boot.img) | `96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694` |
| d47 kernel span (page..page+ksz, 4,276,200 bytes) | `d41e771df63313b9230d744993c98ef95277ee04ba6d77c1e46bcb65b479e1f2` |
| d47 `init.modem.rc` (stock, patch input pin) | `272bc3996cee92197debfa8c0979c9433ff0c1ce037df5cb0a9b98db8a2d8a58` |
| v1.0.4 system image `out/m7/system.img` (= v1.0.4 bundle system.img) | `b96b2a6e0c0e650d8ac92979b2c57022fcaff6b1babf2b86badd0acd56fe2725` |
| m7 `/etc/q5-wifi-rejoin.sh` (in image and `build/`) — **v1.0.4 BASELINE/source pin** (proven defective, §2.7; replaced by ADR-6) | `7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a` |
| **v1.0.5 TARGET pin**: repaired `/etc/q5-wifi-rejoin.sh` (§4.3, 8528 bytes; the ONLY m7 content change) | `2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8` |
| m7 `/etc/init/q5-wifi-rejoin.rc` (carried byte-identical into v1.0.5) | `8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c` |
| m5 T2 `/priv-app/SettingsProvider/SettingsProvider.apk` | `c6fc0cc472bba80ce06752fb22bab060d487a3ff1d4f0adf15a76d0c3ece6bab` |
| Audio HAL pin, Wi-Fi firmware pin | `a7cc2dbe2cc2b8fd9c06d86f6f9479670a16e66bacc8941660ac81d6a370463e`, `07dc74f8a1bb0c5c554803a0429309552b50caa0b9a956d7c4718016a8125b53` |
| v1.0.1 bundle scatter / logo (packaging inputs, reused) | `099f2d7a7a5888faf95ff9918ae5ad511c2746a0de37a4ccebc1f26f5bc5a90a` / `8dfee5d07788fdcd019d4c9963b05f6f54de0e251d2909a01b612a771eb4ac02` |

Device partition geometry (from `build/85_device_partition_compare.py`, unchanged on v1.0.5):
raw partition copy `859,832,320` bytes; file-system region `761,761,792` bytes.

### 2.7 Real-device rejoin failure evidence (from the addendum brief; sanitized — networks by ID/role only)

Timeline (live, owner-controlled second open AP, 2026-12-15): Hera joined the second AP
through Android Wi-Fi Settings; daemon network id 2 became `[CURRENT]`; home network id 0
became `[DISABLED]` (the exact drift the m7 helper exists to repair). The second AP was
turned OFF; at 11:56:13 the Q5 went DISCONNECTED. Through at least 11:59:00 network 0
remained `[DISABLED]` despite (a) home BSS entries visible in scan results, (b) the Android
framework reporting network 0 `NetworkSelectionStatus NETWORK_SELECTION_ENABLED`, and
(c) `init.svc.q5-wifi-rejoin=running`. **No helper re-enable event was ever logged** — the
production failure, not a synthetic emulation.

Root cause (probed on the device): the installed helper buffers the dump —
`wcfg=$(dumpsys wifi)` — and replays it via `printf '%s\n' "$wcfg" | while read …` inside
`framework_enabled()`. Measured at failure time: `dumpsys wifi | wc -c` = **176573** bytes;
the shell variable itself was **224226** bytes. The replay failed with
`/system/bin/printf: Argument list too long`: on this device `printf` resolves to the
**external** binary, and a single exec argument cannot exceed the kernel per-argument limit
(**MAX_ARG_STRLEN = 131072** bytes = 32 × 4 KiB pages). The variable's 224226 bytes exceed
it, so `framework_enabled()` failed closed (returned 1) on **every** poll — the drift gate
silently disabled the entire repair function while the service reported healthy. When the
same framework-status parser was run directly as a stream (`dumpsys wifi | while read …`),
it returned `enabled` for another framework-enabled saved network — the repair mechanism
probed and proven on the affected device. Host tests missed this because they modeled only
short dumps (orders of magnitude below 131072).

Deliberately separated second observation: during manual recovery (`wpa_cli enable_network 0`
+ `reconnect`), the Q5 received repeated association rejects `status_code=1` causing
`[TEMP-DISABLED]`; recovery completed only after a reboot, after which network 0 reached
COMPLETED with an IP. Whether the rejects relate to the parser defect is **unproven — this
spec does not conflate them**: the rejects are tracked as an independent device-behavior
observation (§13), and the §10 retest protocol records them as a distinct signal rather than
a helper-gate outcome.

Final state after cleanup (brief): network 2 forgotten via Settings; only the original ids
0/1 saved; network 0 CURRENT/COMPLETED; unknown-source installs 0; ADB intentionally ON
pending the firmware write. The reboot cleared the temporary zram swap and restored the modem
daemons — the m8 persistence workstream remains necessary and unchanged.

Design consequences (drives ADR-6, R11): (1) the dump must never be stored in a shell
variable nor passed as a single exec argument — stream it; (2) strict enabled/disabled
correlation with zero false positives must be retained; (3) fail-closed semantics preserved;
(4) memory bounded regardless of dump size; (5) the 20 s poll and 1-per-60 s / 3-per-240 s /
600 s-backoff reconnect bounds preserved verbatim; (6) regressions must include a fixture
exceeding the device's per-argument limit, run the actual installed script (not a model),
and demonstrate old-script failure AND new-script pass on the same fixture; (7) no raised
environment limits and no reliance on host shell builtins.

---

## 3. Architecture decisions

### ADR-1 — Modem disable is a **boot-image patch**, not a system init override

- **Problem.** Persist the R4 Wi-Fi-only state on the d47/v1.0.4 boot.
- **Decision.** Reuse `build/patch_wifi_only_boot.py` **unmodified** against the installed
  d47 boot base. Output is fully pre-computed and pinned (§3.1, §App-A).
- **Alternatives considered.**
  1. *System-side rc that `stop`s the services on a property trigger.* Rejected: per §2.2,
     duplicate service redefinition is ignored by init, and a stop trigger races the boot path —
     `ccci_fsd` is `oneshot`; by the time a system rc can run it has already finished its boot
     work. It is also ungateable by image comparison alone (behavior depends on trigger timing).
  2. *New/modified boot script beyond the existing patcher.* Rejected: the existing patcher is
     the exact tool that produced the shipped R4 state; its input pin is the exact byte identity
     of the d47 `init.modem.rc`.
  3. *Do nothing and document.* Rejected by the owner request and the follow-up note.
- **Advantages.** Byte-precise (only `init.modem.rc` differs, +26 bytes); packager already
  asserts the surrounding invariants (FM node, codec hook, USB modes); the d47 kernel span and
  header are asserted byte-identical inside the patcher; identical boot revert story (flash back
  `96e0418e…`).
- **Disadvantages.** A boot write is required (with the standard full-readback gate); the R4
  state alone does not measure battery impact — the 48 h soak gate (§9) covers that.
- **Tradeoffs / consequences.** Boot image becomes v1.0.5-specific; the packager's historical
  "published-stock with warning" exception is closed for >= 1.0.5 (§5.3).
- **Revisit criteria.** If a future base ships a different `init.modem.rc`, re-pin explicitly.

### ADR-2 — zram activation is a **system-side additive pair**, not a ramdisk edit

- **Problem.** Persistent, failure-safe zram activation, idempotent, after /data is ready
  (brief R3), without remounting the live `/system`.
- **Decision.** Two new files in the system image: `/etc/q5-zram.sh` + `/etc/init/q5-zram.rc`
  (§4, byte-pinned). One-shot service started at `on post-fs-data` (the m6-proven trigger,
  §2.1), which on this ROM fires after `/data` mount and after `/system/etc/init` parsing.
- **Alternatives considered.**
  1. *Fix `/enableswap.sh` in the ramdisk* (swap `tiny_mkswap/tiny_swapon` for the toybox
     names + guards). Rejected: it would enlarge the boot-image delta beyond the modem change,
     mix two behaviors into one flash unit, and lose the device-level kill switch; the stock
     trigger/timing is kept as-is (its residual behavior is harmless, §8-F4).
  2. *Trigger later (`on property:sys.boot_completed=1`).* Rejected: delays swap past the very
     memory-pressure window it exists for; post-fs-data is already provably safe here.
  3. *Kernel cmdline swappiness/dirty tweaks, CPU governor, overclock.* Out of scope (R4):
     no unmeasured tunables, no speed promises.
- **Advantages.** Purely additive to the system image (no existing file modified); covered by
  the established delta-compare hard gate; boot and system changes are **decoupled** (every
  boot/system combination boots, §8-F1); script contract guarantees exit-0 on every failure.
- **Disadvantages.** Stock `enableswap` still runs and fails noisily each boot (cosmetic log
  lines only — the same class of noise the device has emitted since v1.0.0; §8-F4).
- **Revisit criteria.** If zram is ever dropped or resized, only the two new files change.

### ADR-3 — Build as a **delta on the actual installed v1.0.4 image** (m8 delta)

- **Decision.** New `build/86_system_delta_zram.py` takes the **v1.0.4** system image
  (`b96b2a6e…`, pinned via the v1.0.4 bundle metadata, exactly the pattern `84_…` used against
  v1.0.1) and adds ONLY: the two zram files, the ADR-6 replacement of
  `/etc/q5-wifi-rejoin.sh`, and the `1.0.5` release stamps, via the builder's
  own `ImageEditor.put()` / `write_release_stamps()` primitives. Same e2fsck repair + read-only
  verify. Full input-vs-output path/block comparison with the m8 allowed set (§5.4). Then
  `build/87_device_partition_compare_zram.py` replays the decisive acceptance against a fresh
  device partition copy (m8 policy, §5.5).
- **Rationale.** The device runs the v1.0.4 delta, not any nine-input build; matching the
  installed bytes is what makes mtime-exact comparison a truthful hard gate. A from-scratch
  nine-input build cannot run on this machine (recorded in `84_…`).
- **`run_m7_gates` is intentionally not reused wholesale** (candid note): its gate 1 asserts the
  m7 shas exist in the *delta's own* `changes` map, which is only true for files the delta
  itself `put()`s. In m8 the rejoin rc still arrives via the base image (carry-over assert),
  while the rejoin SCRIPT is now `put()` by this delta (ADR-6) — so §5.1 step 4 pins the
  BASELINE digest at input, and §5.2 z6 applies the image-side re-extract/sha equality
  against the `build/` source and the target pin. The m7 source lints (gates 2–5, updated per
  §5.8) remain green and are re-executed by the existing test suite (regression, §9).

### ADR-4 — Lockdown is **runtime-only, applied last**, never baked

- **Decision.** The v1.0.5 images contain **no** ADB/install-lockdown change: no `stop adbd`
  service, no `persist.sys.usb.config` edit (ramdisk `default.prop` keeps
  `persist.sys.usb.config=mtp,adb`, `ro.adb.secure=1`, `ro.secure=1` — untouched), no
  `development_settings_enabled` write, no SettingsProvider default change (the m5 T2 APK is
  carried byte-identical). After installation and all validation, Hera applies, in order:
  `settings put secure install_non_market_apps 0` (already true; verify) and
  `settings put global adb_enabled 0` (last). The Settings ▸ Developer Options ▸ USB debugging
  toggle writes the same `adb_enabled` key, so the owner's on-device path to re-enable ADB
  remains fully functional — that toggle is **not** disabled, per R7.
- **Rationale.** Keeps the remote recovery path open through every earlier gate; a lockdown-stage
  failure never requires a reflash (the toggle is UI-reversible); matches the brief exactly.
- **Child-safety accuracy.** The unknown-source block prevents *installation* of a sideloaded
  update; the store app's *update prompt* may still appear. We do not claim prompt suppression.

### ADR-5 — Packaging gate becomes version-aware (lockdown enforcement)

- **Decision.** `build/package_checkpoint.py` keeps its historical behavior for <= 1.0.4
  (accept the pinned published-stock modem state with a warning) but **requires** the R4
  wifi-only state for >= 1.0.5, and additionally asserts the m7 + m8 change-map carry-over
  entries for >= 1.0.5. Exact diff in §5.3.
- **Rationale.** The stock-state exception existed only to ship d47 unchanged as v1.0.3/v1.0.4;
  v1.0.5 re-applies R4, so the exception must stop masking a packaging mistake going forward,
  while reproducibility of the already-shipped v1.0.3/v1.0.4 packages is preserved.

### ADR-6 — Rejoin helper repair is a **streaming-parser replacement** of exactly ONE m7 file

- **Problem.** R11: `framework_enabled()` provably fails closed on every poll once the
  history-rich `dumpsys wifi` output exceeds the kernel per-argument limit (§2.7), silently
  disabling the m7 drift repair while the service reports `running`. The helper is the only
  re-enable authority for framework-enabled `[DISABLED]` drift; the failure is total.
- **Decision.** Replace `build/q5-wifi-rejoin.sh` IN PLACE with the byte-pinned v1.0.5
  artifact (§4.3) inside the m8 system delta: the dump is consumed as a stream directly off
  the pipe — `dumpsys wifi 2>/dev/null | while read -r line; …; done | grep -q yes` — the
  exact construct probed successfully on the affected device (§2.7). The whole-dump shell
  variable, its `printf` replay, and the snapshots-per-tick call line are removed. One fresh
  `dumpsys wifi` runs per queried drifted id; the id set is bounded by the saved-network
  count (device reality: 2) and sits trivially inside the 20 s poll and 60 s order minimum.
  The rc (`8deab615…`), service shape, triggers, kill-switch, contract invariants V1..V5,
  wakelock-free design, and all rate bounds are byte- or semantics-identical. Everything else
  in the helper is byte-identical; the only expression-level hardening is
  `[ "${cur:-}" = "$1" ]` (set -u-safety if a stream ever shows a status line before any ID
  line; identical verdict on every real-shaped stream, still fail-closed).
- **Alternatives considered.**
  1. *Bound the snapshot: capture once per tick, split into ≤ 128 KiB chunks, replay chunk by
     chunk through `printf`.* Rejected: still buffers the full dump in memory (unbounded as
     history grows), still routes payload through the device's external `printf` (the observed
     failure binary), multiplies exec count, and keeps a failure class the fix must eliminate.
  2. *Extract only the configured-networks section with `grep`/`sed`/`awk` before parsing.*
     Rejected: `awk`/`sed` are contractually non-dependencies on this vendor `/system` (m7
     gate 2 list, unchanged here); section delimiters are framework-version cosmetics; and it
     adds a second parser to gate for zero benefit over the probed stream.
  3. *Raise the environment/argument limit or switch to a shell with a builtin `printf`.*
     Rejected explicitly by the brief: ungateable at image level, kernel-bound
     (MAX_ARG_STRLEN is not configurable per-process), and the device already demonstrated
     the external-binary path; relying on a host bash builtin is exactly the blind spot that
     let v1.0.4 ship.
  4. *Single-pass fan-out: stream one dumpsys per tick, print the matching drifted ids.*
     Rejected: larger diff, changes the one-fresh-snapshot-per-id semantics the probe
     verified, and saves at most a handful of sub-second dumpsys calls per drifted tick —
     no measurable value against the added review surface.
  5. *Do nothing; document the defect.* Rejected: the production failure recurs on any
     network-switch event; manual recovery was demonstrably insufficient without reboot.
- **Advantages.** Eliminates the mechanism, not the symptom: no shell variable ever holds
  the dump; no exec argument ever carries it; memory is O(one line). Semantics are the
  contract's own, with strictly-fresher evidence per id (a later snapshot can never be
  staler than a tick-start snapshot). The change is one file, byte-pinned, covered by the
  established delta/device-compare gates, and provably fails closed in every defect mode
  the old helper had (empty/failing dumpsys, missing block → no match → return 1).
- **Disadvantages.** More than one drifted id costs one `dumpsys wifi` exec per id per tick
  (bounded by saved-network count; each is a local binder call far inside the 20 s tick);
  per-id snapshots can theoretically disagree across milliseconds — harmless here, as each
  verdict is re-evaluated next tick anyway. The repaired helper's verdict on a mid-stream
  framework mutation remains as correct as the old snapshot's was.
- **Tradeoffs / consequences.** The v1.0.4 helper sha `7b58d47c…` becomes a baseline/source
  pin (86 input premise, 87 device premise, old-script harness pin); `2b781fbde…` becomes
  the target pin (§4.3 gate, 86 output, manifest carry-over, packager assert, on-device
  spot-check). The v1.0.1→v1.0.4 delta module 84 is frozen as historical tooling (§13): a
  post-repair re-run would stamp 1.0.4 onto an image carrying the 1.0.5 helper — the shipped
  v1.0.4 bundle remains the byte-true record. One sanctioned consequence: the full-build path
  (`apply_system_defaults.py`) installs the repaired helper going forward (§14).
- **Revisit criteria.** A future base with materially different `dumpsys wifi` block syntax
  re-opens the parser (the §9 case-10 fixtures fail first). If per-id exec cost ever matters,
  ADR-6-4 becomes the fallback with fresh gates; both forms keep this ADR's no-buffer,
  no-giant-argument, fail-closed invariants.
- **Dependencies.** None new: pure POSIX sh on `/system/bin/sh`; `grep` already shipped and
  used by the v1.0.4 helper; no awk/sed; no kernel/boot change; no rc change.

---

## 4. Verbatim new artifacts (Forge creates these EXACTLY; sha256 are hard gates)

### 4.1 `build/q5-zram.sh` (installed as `/etc/q5-zram.sh`)

- 2613 bytes, sha256 `ceb03cf9eadae5ca2c5878c683836bb01b572ed7fc250fcfbd868f31724d50f9`
- Content (exact; note the heredoc-style blocks are literal):

```sh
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
```

**Host-verified logic** (sandboxed dry runs of every branch, `bash -n` clean): fresh-boot
activation; already-active no-op on both `/dev/block/zram0` and `/dev/zram0` names; kill-switch;
pre-set disksize (the today's-boot stock case) skips the size write and still activates;
missing node; failing `mkswap` — each exits 0 with an explanatory `log -t Q5Zram` line.

### 4.2 `build/q5-zram.rc` (installed as `/etc/init/q5-zram.rc`)

- 489 bytes, sha256 `ef036fbf30f4e1ff78fdf18734091ee3335bcbf17b0bd1465f5f90c31ba5c880`
- Content (exact):

```
# v1.0.5 zram swap activation. One-shot, started once per boot at post-fs-data
# (after /data is mounted) by the trigger below. The helper exits 0 on every
# failure path; a failed or absent run is exactly the proven v1.0.4 runtime
# state. Never resident, no restarts, no boot-blocking side effects.
service q5-zram /system/bin/sh /system/etc/q5-zram.sh
    class main
    user root
    group root system
    seclabel u:r:su:s0
    disabled
    oneshot

on post-fs-data
    start q5-zram
```

Notes: `class main` is inert because the service is `disabled`; the only start path is the
explicit `on post-fs-data` trigger. `seclabel u:r:su:s0` matches the m6/m7 helpers. The service
name is new (`q5-zram`) and can never collide with a ramdisk service.

### 4.3 `build/q5-wifi-rejoin.sh` v1.0.5 (installed as `/etc/q5-wifi-rejoin.sh`; REPLACES the v1.0.4 helper in place)

- **8528 bytes**, sha256 `2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8`
- Baseline it replaces (byte-pinned premise everywhere): v1.0.4 helper, 6962 bytes, sha256
  `7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a` — still installed on
  the device, still inside `out/m7/system.img` and the v1.0.4 bundle, still in git history.
- `build/q5-wifi-rejoin.rc` is **NOT changed** (pin `8deab615…`, carried byte-identical).
- Content (exact):

```sh
#!/system/bin/sh
# Q5 Wi-Fi rejoin helper (m8 / v1.0.5). Repairs the daemon-side "disabled" drift
# left by the framework's select-network side effect (WifiConfigStore
# .selectNetwork -> markAllNetworksDisabledExcept plus supplicant SELECT_NETWORK
# semantics) and issues one bounded, gated RECONNECT while disconnected.
#
# v1.0.5 repair (real production failure, 2026-12-15): the v1.0.4 helper
# captured the whole `dumpsys wifi` output in a shell variable and replayed it
# through `printf '%s\n' "$wcfg"`. History-rich dumps (176573 bytes observed in
# the dump, 224226 in the variable) exceed the kernel's single-argument limit
# (131072 bytes) for the external /system/bin/printf on this device, so the
# framework-status check failed closed on every poll and the DISABLED drift was
# never repaired. framework_enabled now consumes the dump as a STREAM, straight
# off the pipe, one line at a time: it is never stored in a shell variable and
# never crosses an exec boundary as an argument, so memory stays bounded at any
# dump size. No environment limit is raised and no shell-builtin printf trick
# is relied upon.
#
# Contract (.specs/bob-m7-wifi-reconnect-spec.md §3, invariants V1..V5,
# unchanged by this repair; repair rationale in
# .specs/bob-v1.0.5-zram-modem-lockdown-spec.md ADR-6):
#  - acts only while wpa_state=DISCONNECTED;
#  - re-enables ONLY daemon networks flagged [DISABLED] whose framework
#    NetworkSelectionStatus is NETWORK_SELECTION_ENABLED; never [TEMP-DISABLED];
#  - never issues save_config/select_network/set_network/disable_network/
#    remove_network; never touches STA_AUTOCONNECT; never holds a wakelock;
#  - at most 1 reconnect per 60 s, 3 per rolling 240 s, plus 600 s backoff after
#    3 consecutive orders that did not reach COMPLETED.
set -eu

iface=wlan0
off_file=/data/misc/wifi/q5-wifi-rejoin.off
state_file=/data/misc/wifi/q5-wifi-rejoin.state
tick=20
min_gap=60
win=240
win_max=3
backoff=600
defer=75

say() { log -p i -t Q5WiFi "rejoin: $*"; }

active() {
    [ "$(getprop init.svc.p2p_supplicant)" = running ] ||
        [ "$(getprop init.svc.wpa_supplicant)" = running ]
}

supplicant_state() {
    wpa_cli -i "$iface" status 2>/dev/null | grep -m1 '^wpa_state=' | cut -d= -f2-
}

# Rolling-window accounting on wall clock (survives suspend correctly).
win_prune() {
    cutoff=$(( $(date +%s) - win ))
    [ -f "$state_file" ] || return 1
    tmp="$state_file.$$"
    while read -r t; do
        case "$t" in ''|*[!0-9]*) continue;; esac
        [ "$t" -gt "$cutoff" ] && printf '%s\n' "$t"
    done < "$state_file" > "$tmp" || true
    mv "$tmp" "$state_file"
}

win_count() {
    win_prune || { echo 0; return; }
    wc -l < "$state_file" | tr -d ' '
}

order_recorded() { printf '%s\n' "$(date +%s)" >> "$state_file" 2>/dev/null || true; }

# framework_enabled <id>: 0 iff the latest dumpsys stream shows this id with
# NetworkSelectionStatus NETWORK_SELECTION_ENABLED. The dump is consumed as a
# stream directly off the pipe (the exact form probed on the device for the
# v1.0.5 repair): never buffered in a shell variable, so the dump size is
# irrelevant and no single exec argument can approach the kernel's 131072-byte
# per-argument limit. One fresh `dumpsys wifi` runs per queried id; the queried
# id set is bounded by the saved-network count and sits well inside the 20 s
# poll and the 60 s order minimum. Pure shell: awk is not a dependency we may
# assume on this vendor /system. Fails closed (1): a failing or empty dumpsys,
# or a missing block, yields no match.
framework_enabled() {
    dumpsys wifi 2>/dev/null | while read -r line; do
        case "$line" in
        *"ID: "*" SSID: "*)
            idrest=${line#*ID: }
            cur=${idrest%% *}
            ;;
        *"NetworkSelectionStatus NETWORK_SELECTION_"*)
            sel=${line##*NETWORK_SELECTION_}
            if [ "${cur:-}" = "$1" ] && [ "$sel" = "ENABLED" ]; then
                echo yes
                break
            fi
            cur=
            ;;
        esac
    done | grep -q yes
}

eligible_enabled_ids() {
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$flags" in *DISABLED*) continue;; esac
        auth=$(wpa_cli -i "$iface" get_network "$id" key_mgmt 2>/dev/null) || continue
        case "$auth" in *EAP*|*IEEE8021X*|*WPS*) continue;; esac
        printf '%s ' "$id"
    done <<EOF
$1
EOF
}

# in_range <ids> <list_networks>: 0 iff an eligible id is plausibly in range.
# A hidden network (scan_ssid=1) is always eligible. A completely empty BSS
# cache cannot disambiguate and is treated as in range (the supplicant scans
# ~every 15 s anyway; a bound on orders in §3.2.6 still applies). A populated
# cache without the SSID is strong evidence of out of range.
in_range() {
    bss=$(wpa_cli -i "$iface" scan_results 2>/dev/null) || bss=
    [ -n "$bss" ] || return 0
    while IFS="$(printf '\t')" read -r id ssid bssid flags; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case " $1 " in *" $id "*) :;; *) continue;; esac
        hid=$(wpa_cli -i "$iface" get_network "$id" scan_ssid 2>/dev/null) || hid=0
        [ "$hid" = "1" ] && return 0
        [ -n "$ssid" ] || continue
        printf '%s\n' "$bss" | grep -F "$(printf '\t')$ssid" >/dev/null 2>&1 && return 0
    done <<EOF
$2
EOF
    return 1
}

# Startup deference: the v1.0.1 helper owns the first <defer> seconds after the
# supplicant comes up (I16).
waited=0
while [ "$waited" -lt "$defer" ]; do
    active || exit 0
    sleep 5
    waited=$(( waited + 5 ))
done

cool_until=0
fail_streak=0
while active; do
    [ -e "$off_file" ] && { say 'kill-switch present; exiting'; exit 0; }
    state=$(supplicant_state) || state=
    if [ "$state" != "DISCONNECTED" ]; then
        [ "$state" = "COMPLETED" ] && fail_streak=0
        sleep "$tick"
        continue
    fi
    wps=$(wpa_cli -i "$iface" wps_get_status 2>/dev/null) || wps=
    case "$wps" in *'PBC Status: Active'*) sleep "$tick"; continue;; esac
    [ "$(date +%s)" -lt "$cool_until" ] && { sleep "$tick"; continue; }

    nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    [ -n "$nets" ] || { sleep "$tick"; continue; }

    # Repair the daemon disable drift for framework-enabled networks (V2).
    drift=$(printf '%s\n' "$nets" | while IFS="$(printf '\t')" read -r id s b f; do
        case "$id" in ''|*[!0-9]*) continue;; esac
        case "$f" in *TEMP-DISABLED*) continue;; esac
        case "$f" in *DISABLED*) printf '%s ' "$id";; esac
    done)
    drift=${drift% }
    enabled_n=0
    if [ -n "$drift" ]; then
        # v1.0.5: no whole-dump snapshot is taken anymore. framework_enabled
        # streams one fresh `dumpsys wifi` per drifted id; each call is
        # bounded, and the drift set is at most the saved-network count.
        for id in $drift; do
            if framework_enabled "$id"; then
                wpa_cli -i "$iface" enable_network "$id" >/dev/null 2>&1 &&
                    enabled_n=$(( enabled_n + 1 ))
            fi
        done
        [ "$enabled_n" -gt 0 ] && say "re-enabled $enabled_n framework-enabled network(s)"
        nets=$(wpa_cli -i "$iface" list_networks 2>/dev/null) || nets=
    fi

    ids=$(eligible_enabled_ids "$nets") || ids=
    ids=${ids% }
    [ -n "$ids" ] || { sleep "$tick"; continue; }
    in_range "$ids" "$nets" || { sleep "$tick"; continue; }

    # Bounds (§3.2 step 6).
    last=0
    [ -f "$state_file" ] && last=$(win_prune; tail -n 1 "$state_file" 2>/dev/null) || last=0
    case "$last" in ''|*[!0-9]*) last=0;; esac
    now=$(date +%s)
    [ $(( now - last )) -lt "$min_gap" ] && { sleep "$tick"; continue; }
    [ "$(win_count)" -ge "$win_max" ] && { sleep "$tick"; continue; }

    order_recorded
    wpa_cli -i "$iface" reconnect >/dev/null 2>&1 || true
    say "reconnect issued (eligible set present in BSS cache)"

    # Outcome watch: 30 s to reach COMPLETED, else streak bookkeeping.
    watch=0; ok=0
    while [ "$watch" -lt 30 ]; do
        s=$(supplicant_state) || s=
        [ "$s" = "COMPLETED" ] && { ok=1; break; }
        sleep 3; watch=$(( watch + 3 ))
        active || { ok=1; break; }
    done
    if [ "$ok" = 1 ]; then
        fail_streak=0
    else
        fail_streak=$(( fail_streak + 1 ))
        [ "$fail_streak" -ge 3 ] && {
            cool_until=$(( $(date +%s) + backoff ))
            fail_streak=0
            say "no completion after 3 orders; backing off ${backoff}s"
        }
    fi
done
exit 0
```

**Host-verified design proofs** (pre-spec validation on the build host, artifact assembled
byte-exactly then exercised; full harness requirements are §9 case 10): `bash -n` and
`dash -n` clean; the m7 forbidden-construct lint clean on the comment-stripped body; markers
and all six bounds constants present; the V1 forbidden-command lint clean. On a 226,056-byte
real-shaped fixture (dominating both device observations 176573/224226): single-arg exec of
the fixture fails `E2BIG` on this platform (the same per-argument limit class); the v1.0.4
script **fails closed** (no `enable_network`, no re-enable log line, stderr shows
`Argument list too long`) when `printf` is forced through a real external exec mirroring the
device; the v1.0.5 script **re-enables network 0** on the same fixture under BOTH external
and builtin `printf`; on a small control fixture both scripts re-enable (why all prior host
tests missed the defect); and the v1.0.5 golden first-tick command order is byte-identical
to the pinned §3.2 order of the v1.0.4 helper with `dumpsys wifi` consulted exactly once for
a single drifted id.

---

## 5. Exact build/tool changes

### 5.1 New: `build/86_system_delta_zram.py` (m8 system delta)

Modeled line-for-line on `build/84_system_delta_wifi_rejoin.py`; reuses from
`build/apply_system_defaults.py` verbatim: `ImageEditor`, `write_release_stamps`,
`assert_voice_capable_off`, `extract_pinned_firmware`, `fsck_repair_and_verify`,
`write_manifest`, `sha`; reuses the comparison machinery from the 84 module exactly the way
`build/85_device_partition_compare.py` imports it (`importlib` load of
`84_system_delta_wifi_rejoin.py`).

Constants and structure (normative; the rejoin rows implement ADR-6, R11):

```python
RELEASE_VERSION = '1.0.5'
BASE_RELEASE_VERSION = '1.0.4'
ZRAM_INSTALL = (('q5-zram.sh', '/etc/q5-zram.sh'),
                ('q5-zram.rc', '/etc/init/q5-zram.rc'))
ADDED_ZRAM_PATHS = tuple(remote for _, remote in ZRAM_INSTALL)
# ADR-6: the rejoin helper script is REPLACED (content rewrite in place); the
# rc is carried byte-identical via the base and is NOT written by this delta.
REJOIN_REMOTE = '/etc/q5-wifi-rejoin.sh'
REJOIN_SOURCE = 'q5-wifi-rejoin.sh'
REJOIN_OLD_SHA = '7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a'   # input/baseline pin
REJOIN_NEW_SHA = '2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8'   # §4.3 target pin
REJOIN_RC_SHA = '8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c'    # carried, unchanged
ALLOWED_CHANGED = (frozenset(ADDED_ZRAM_PATHS) | frozenset(RELEASE_STAMPED_PATHS)
                   | frozenset((REJOIN_REMOTE,)))
PARENT_DIRS = frozenset({'/etc', '/etc/init'})
M7_CARRY = {'/etc/q5-wifi-rejoin.sh': REJOIN_NEW_SHA,      # digest TRANSITIONS old -> new
            '/etc/init/q5-wifi-rejoin.rc': REJOIN_RC_SHA}  # unchanged
SETTINGS_PROVIDER_SHA = 'c6fc0cc472bba80ce06752fb22bab060d487a3ff1d4f0adf15a76d0c3ece6bab'  # m5 T2 pin, restated
DEFAULT_BUNDLE = ROOT / 'out' / 'Q5-Gen7-Lithium7-v1.0.4'
```

Flow (abort anywhere leaves **no** output image; every assert message names both digests where
applicable):

1. `--input` (default `<bundle>/system.img`), `--bundle` (default
   `out/Q5-Gen7-Lithium7-v1.0.4`), `--out` (default `out/v1.0.5/system.img`; must not exist).
2. Load `system-build.json` + `manifest.json` from the bundle; assert
   `release_version == '1.0.4'`; assert bundle-internal agreement
   (`manifest['system.img']['sha256'] == build_meta['output_sha256']`); assert the bundle
   carries the m7 entries with the **v1.0.4 baseline digests** (rejoin sh `REJOIN_OLD_SHA`,
   rc `REJOIN_RC_SHA`) and the T2 entry in `changes` with exactly the §2.6 shas — the input
   side of the source/target pin pair.
3. Assert `sha(input) == build_meta['output_sha256']` — abort BEFORE any write.
4. Read-only structural premises on the input: both m7 paths PRESENT; both zram paths ABSENT;
   `/build.prop`, `/etc/q5-release.json`, `/priv-app/SettingsProvider/SettingsProvider.apk`
   PRESENT. Extract the rejoin sh and rc (read-only debugfs `dump`) and assert sh ==
   `REJOIN_OLD_SHA` (the baseline pin — an input already at `REJOIN_NEW_SHA` or at any other
   digest aborts by name: the delta applies to the v1.0.4 baseline exactly once) and rc ==
   `REJOIN_RC_SHA`; extract the SettingsProvider APK and assert sha == T2 pin. (These sha
   re-extraction asserts are the m8 replacement for `run_m7_gates` gate 1; see ADR-3.)
5. Fresh work copy; `ImageEditor`: `put()` the two zram sources AND `put()` the §4.3 rejoin
   source onto `REJOIN_REMOTE` (content replacement; mode/uid/gid/label preserved per the
   golden put() sequence); extract `/build.prop`,
   `write_release_stamps(editor, text, '1.0.5')`, `put()` `/build.prop`.
   Gates on the result, all aborting: `run_zram_gates(editor)` (§5.2);
   `run_rejoin_gates(editor)` (§5.2 z6); m8 scope gate —
   `set(editor.changes) <= ALLOWED_CHANGED` and
   `(ADDED_ZRAM_PATHS + (REJOIN_REMOTE,)) <= set(editor.changes)` — because this delta may
   legitimately write nothing else; `assert_voice_capable_off(editor)`;
   `extract_pinned_firmware(editor)`.
6. `fsck_repair_and_verify(out)`; assert hal/wifi shas == bundle values.
7. Full input↔output comparison (84 machinery): entries + content shas + `security.selinux`
   xattrs + 4 KiB block classification. Policy: added = the two zram paths; rewritten-content
   = the two stamps AND `REJOIN_REMOTE` (whose input side must hash `REJOIN_OLD_SHA` and
   output side `REJOIN_NEW_SHA` — asserted against the pins, not merely "differed"); parent
   dirs `/etc`, `/etc/init` may grow (layout fixed, growth-only); `lost+found` subtree
   bookkeeping; **everything else byte- and metadata-identical, mtime included** (the rejoin
   rc included — its mtime equality proves the delta never touched it). Added zram files and
   the replaced rejoin script must carry the `u:object_r:system_file:s0` label (same label
   check as 84 uses against the stamp reference).
8. Write `out/v1.0.5/system-build.json` via `write_manifest(...)`, `system.img.sha256`, and
   `out/v1.0.5/system-delta-comparison.txt`; print the manifest JSON. The composed `changes`
   map equals the v1.0.4 map with exactly: the two zram additions, the two stamp digest
   updates, and the rejoin sh digest transition `REJOIN_OLD_SHA → REJOIN_NEW_SHA`; ANY other
   key or value drift aborts (the 84 overlay-assert pattern, z5 below).

### 5.2 `run_zram_gates(editor)` (inside the 86 module; pattern mirrors `run_m7_gates`)

- **z1** re-extract `/etc/q5-zram.sh`, `/etc/init/q5-zram.rc`; sha == `build/` sources ==
  §4 pins; `editor.changes[remote] == sha(source)` for both.
- **z2** `bash -n` the script; on the comment-stripped body forbid the m7 gate-2 construct list
  (`awk`, `sed`, `[[`, `local`, `let`, `<<<`, array assignment/reference); require markers:
  `#!/system/bin/sh`, `set -u`, `size=402653184` (exactly once), `/dev/block/zram0`,
  `/proc/swaps`, `Q5Zram`, `off_file=/data/misc/q5-zram.off` (exactly once). Forbid, also on the
  comment-stripped body: regex `\bset\s+-[A-Za-z]*e` (no implicit abort — the failure-safe
  contract), `swapoff`, `zramctl`, `\breset\b`, `exit\s+[1-9]`.
- **z3** rc lint on the comment-stripped rc: exactly one `service q5-zram ` line, one
  `disabled`, one `oneshot`, one `on post-fs-data` trigger section containing `start q5-zram`,
  `seclabel u:r:su:s0` present; forbid `restart`, and forbid the scope-violation strings
  `adbd`, `ccci`, `development_settings`, `install_non_market`.
- **z4** golden install check: put() sequence/labels are the builder's — asserted structurally
  by z1 + the comparison label check (added files carry `system_file` like the stamps).
- **z5** manifest identity: the final `changes` map must equal `v1.0.4 changes` with exactly
  the zram additions, the updated stamp digests, AND the rejoin sh digest transition
  (`REJOIN_OLD_SHA → REJOIN_NEW_SHA`; the rc digest unchanged) — enforced when step 8
  composes the manifest (abort on any unexpected key or value, like 84's overlay assert).
- **z6** `run_rejoin_gates(editor)` (ADR-6; single source of truth for the helper's lint is
  the updated `run_m7_gates` marker set — §5.8 — mirrored here against the same constants):
  - **r1** re-extract `/etc/q5-wifi-rejoin.sh`; sha == `sha(build/q5-wifi-rejoin.sh)` ==
    `REJOIN_NEW_SHA`; `editor.changes[REJOIN_REMOTE] == REJOIN_NEW_SHA`.
  - **r2** `bash -n`, then on the comment-stripped body: the m7 gate-2 forbidden-construct
    list (awk/sed/`[[`/local/let/`<<<`/arrays) PLUS the ADR-6 regression forbids
    `r'\bwcfg\b'` (the whole-dump variable may never return), `r'\$\(\s*dumpsys'`, and
    `` r'`[^`]*dumpsys' `` (no command substitution on the dump). Required markers, each
    exactly once unless noted: `#!/system/bin/sh` (first line), `set -eu`,
    `# Q5 Wi-Fi rejoin helper (m8 / v1.0.5)`,
    `dumpsys wifi 2>/dev/null | while read -r line` (exactly once — THE repair),
    `q5-wifi-rejoin.off`, and the six bounds constants (`tick=20`, `min_gap=60`, `win=240`,
    `win_max=3`, `backoff=600`, `defer=75`). The V1 forbidden-command lint and the
    `enable_network`/`reconnect` presence asserts apply unchanged.
  - **r3** the in-image `/etc/init/q5-wifi-rejoin.rc` re-extracts to sha `REJOIN_RC_SHA`
    and is byte-equal to `build/q5-wifi-rejoin.rc` (the file this delta never writes).
  - **r4** golden install semantics: the replacement keeps mode `0100644`, uid/gid 0, and
    the `u:object_r:system_file:s0` label — asserted by r1 plus the §5.1-step-7 comparison
    label/metadata checks (same mechanism as z4).

### 5.3 Edit: `build/package_checkpoint.py` (version-aware gates; everything else untouched)

Exact diff (semantic; Forge applies to the stated locations):

1. Immediately after `a = p.parse_args()` add:

   ```python
   release_tuple = None
   if a.release_version is not None:
       assert re.fullmatch(r'\d+\.\d+\.\d+', a.release_version), a.release_version
       release_tuple = tuple(int(v) for v in a.release_version.split('.'))
   ```

   (The existing later `release_version` regex assert stays — now redundant but harmless; do
   not remove, to keep the diff minimal.)

2. Inside the existing `if not all(disable_service(modem, ...) == modem ...)` block, BEFORE the
   pinned-stock assert, keep the history comment and add:

   ```python
       # v1.0.5 re-applies the R4 wifi-only patch on the d47 base (this spec,
       # ADR-1/ADR-5): from 1.0.5 on, the modem-enabled stock state is a hard
       # packaging failure, not a tolerated warning.
       if release_tuple is not None and release_tuple >= (1, 0, 5):
           raise AssertionError(
               'v1.0.5+ requires the wifi-only (R4) boot: apply '
               'build/patch_wifi_only_boot.py to the pinned d47 base')
   ```

   The existing `assert hashlib.sha256(modem).hexdigest() == '272bc399…'` + `WARNING` path is
   retained for <= 1.0.4 and unnamed checkpoints.

3. Immediately after the existing required-`changes` loop add (presence AND the exact
   v1.0.5 target digests — the rejoin sh must be the ADR-6 target, never the baseline):

   ```python
   if release_tuple is not None and release_tuple >= (1, 0, 5):
       m8_changes = {'/etc/q5-wifi-rejoin.sh': '2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8',
                     '/etc/init/q5-wifi-rejoin.rc': '8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c',
                     '/etc/q5-zram.sh': 'ceb03cf9eadae5ca2c5878c683836bb01b572ed7fc250fcfbd868f31724d50f9',
                     '/etc/init/q5-zram.rc': 'ef036fbf30f4e1ff78fdf18734091ee3335bcbf17b0bd1465f5f90c31ba5c880'}
       for required, digest in m8_changes.items():
           assert system_manifest['changes'].get(required) == digest, \
               'v1.0.5 change-map pin mismatch for %s' % required
   ```

4. Immediately after
   `shutil.copyfile(ROOT / 'build/install_adb_recovery.py', a.out / 'install-adb-recovery.py')`
   (inside the existing `if a.release_version:` block) add:

   ```python
        # v1.0.5 spec section 5.7: the bundled recovery installer MUST be the
        # gated build/ source byte-for-byte; a stale or edited bundle copy is a
        # hard packaging failure, caught before manifest/SHA256SUMS generation.
        assert sha(a.out / 'install-adb-recovery.py') == sha(ROOT / 'build' / 'install_adb_recovery.py'), \
            'Bundled install-adb-recovery.py differs from build/install_adb_recovery.py'
   ```

   (Uses the module's existing `sha()` helper. The bundle manifest/SHA256SUMS already cover
   the copied file; this assert fails EARLIER and by name — redundancy is intentional.)

Beyond this copy-integrity assert and the version-gate items above, no other line of the
packager changes: the scatter-layout asserts, FM/codec/USB boot asserts, raw-ext4 check,
manifest pin check and zip/SHA256SUMS machinery are untouched.

### 5.4/5.5 New: `build/87_device_partition_compare_zram.py` (decisive acceptance, m8 policy)

Same structure as 85 (imports 84 machinery via `importlib`; imports the 86 module the same way
for the m8 allowed sets). **F2/F3 correction:** use the 86-corrected `path_extents` for every
87 extent lookup on both sides, not frozen 84's parser: a real fragmented inode line of the
form `(0-1):135240-135241, (2):135244` makes 84's line-level logical-span assertion abort
on a valid single extent. This changes parsing, not the allowed-difference policy. 84/85 stay
untouched. `M84.read_geometry(delta)` still internally calls the frozen parser for the delta's
journal/resize inodes; on the pinned F2 delta that call passed, and 87 unions corrected-parser
flex extents afterward. A future rebuilt delta with fragmented journal/resize extents must
STOP for review rather than silently relax this requirement. Differences from 85, normative:

- Inputs: `--partition` (same default scratch path shape), `--delta` default
  `out/v1.0.5/system.img`, report `out/v1.0.5/device-vs-delta-comparison.txt`. Same byte
  constants (`859,832,320` / `761,761,792`).
- PASS policy: device copy vs delta identical **except**:
  - the two zram paths exist only on the delta side (additions);
  - `/build.prop`, `/etc/q5-release.json` differ in content (1.0.4 → 1.0.5), identical metadata
    layout;
  - `/etc/q5-wifi-rejoin.sh` differs in content BY DESIGN: device side MUST hash the baseline
    `REJOIN_OLD_SHA`, delta side MUST hash the target `REJOIN_NEW_SHA` (ADR-6); mode, uid/gid,
    SELinux label identical, mtime free (installed at its own time);
  - `/etc/init/q5-wifi-rejoin.rc` content **identical** at `REJOIN_RC_SHA` on both sides,
    metadata layout identical, mtime free;
  - parent dirs `/etc`, `/etc/init`: no shrink, layout fixed, mtime free;
  - `/priv-app/SettingsProvider` and `/priv-app/SettingsProvider/SettingsProvider.apk`:
    content **identical** and equal to the T2 pin, metadata layout identical, mtime free
    (each side installed at its own time);
  - `lost+found` / fs bookkeeping (incl. settled-copy journal/resize extents).
- Required premises (violations, not assumptions):
  - the device copy MUST carry `/etc/q5-wifi-rejoin.sh` at exactly `REJOIN_OLD_SHA` and the
    rc at exactly `REJOIN_RC_SHA` (proves the device baseline is genuinely v1.0.4 before a
    v1.0.5 write — the source pin of the ADR-6 pair);
  - the device copy MUST NOT carry either zram path;
  - the device copy MUST NOT already carry `REJOIN_NEW_SHA` at `/etc/q5-wifi-rejoin.sh`
    (a v1.0.5 helper on a "1.0.4"-stamped device means an unknown write happened — refuse).
- Report format and verdict strings mirror 85 (`DEVICE MATCH CONFIRMED`).

### 5.6 Boot-artifact production (no new code)

```
python3 build/patch_wifi_only_boot.py out/boot-d47.img out/v1.0.5/boot.img
```

**Hard gate:** output sha256 MUST equal
`510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2`
(pre-computed from the repo files by this design pass; the pipeline is deterministic:
`gzip.compress(..., mtime=0)` over the same input). Byte-level evidence: only the
`init.modem.rc` cpio entry differs (3555 → 3581 bytes; exactly two added `    disabled` lines);
kernel span sha256 `d41e771d…` unchanged; header bytes `[64:576)` unchanged; entry set
unchanged. If a future toolchain ever yields a different container sha with the same entry-level
diff, that deviation is a Karen stop-and-investigate item, not a silent pass (§9.4).

Packaging (after Karen's gates):

```
python3 build/package_checkpoint.py \
  --boot out/v1.0.5/boot.img --system out/v1.0.5/system.img \
  --logo out/release-v1.0.1/bundle/logo.bin \
  --scatter out/release-v1.0.1/bundle/MT6582_Android_scatter.txt \
  --out out/Q5-Gen7-Lithium7-v1.0.5 --release-version 1.0.5
```

(LOGO is byte-identical to v1.0.1/v1.0.4; writing it to the device is optional/no-op.)

### 5.7 Edit: `build/install_adb_recovery.py` (narrow upgrade-pair gate; everything else untouched)

The v1.0.5 image set this spec produces CANNOT be installed with the installer as shipped:
its upgrade gates predate v1.0.4-as-source and v1.0.5-as-target. This is the focused
correction (owner directive 2026-12-15). Verified current state — pre-change file sha256
`291e68ff4ec852e168797dca5949722567913b82d2c114b280815a2c8a652bc6`, byte-identical to the
`install-adb-recovery.py` inside the v1.0.4 bundle (packager copies it verbatim; now also
sha-asserted per §5.3 item 4):

- **Source gate (line 44):**
  `assert installed['version'] in {'1.0.0', '1.0.1'}, 'Unsupported upgrade source'` —
  `installed` is the device's `/system/etc/q5-release.json` (`name` and
  `android == '7.1.2'` asserted immediately above; the stamp shape matches the builder's
  `write_release_stamps` output).
- **Target gate (lines 98–99):**
  `assert build['release_version'] in {'1.0.1', '1.0.4'}, 'Upgrade target must be the tested
  v1.0.1 or v1.0.4'` — `build` is the bundle's `system-build.json` (top-level
  `release_version`, exactly the key `write_manifest` emits; §5.1 step 8 writes `1.0.5`).
- **`--upgrade` help (line 71):**
  `'Preserve data; tested v1.0.4 or v1.0.1 over official v1.0.0/v1.0.1 only'`.
- Net effect: the required work-package path (installed **1.0.4 → bundle 1.0.5**) is refused
  at BOTH gates. Consumed manifest shapes re-verified against
  `out/Q5-Gen7-Lithium7-v1.0.4/`: bundle `manifest.json` entries `{'bytes', 'sha256'}` keyed
  `boot.img`/`logo.bin`/`system.img`, and `system-build.json['release_version']`. The §5.6
  packaging already produces both files identically for 1.0.5 — no manifest-shape change.

**Normative diff** (Forge applies exactly; no other line of the installer changes):

1. Immediately after the `TARGETS` dict add:

   ```python
   # Data-preserving upgrade pairs ever test-proven on the release device, as
   # (installed source, bundle target). The previous two independent set gates
   # permitted exactly the first four rows; the fifth is the v1.0.5 work-package
   # addition (this spec section 5.7) and is intentionally the ONLY 1.0.5 row.
   UPGRADE_PAIRS = frozenset({
       ('1.0.0', '1.0.1'), ('1.0.1', '1.0.1'),
       ('1.0.0', '1.0.4'), ('1.0.1', '1.0.4'),
       ('1.0.4', '1.0.5'),
   })
   ```

2. `prepare_upgrade` gains the target: signature becomes
   `def prepare_upgrade(shell, target):` and the line-44 source assert becomes:

   ```python
       pair = (installed['version'], target)
       assert pair in UPGRADE_PAIRS, 'Unsupported upgrade path %s -> %s' % pair
   ```

   Same position: after the `name`/`android` asserts, BEFORE `twrp mount data` and the
   fingerprint read — a refused pair never touches `/data`.

3. The target gate in `main()` becomes:

   ```python
        build = json.loads((a.directory / 'system-build.json').read_text())
        assert build['release_version'] in {'1.0.1', '1.0.4', '1.0.5'}, \
            'Upgrade target must be a tested v1.0.1, v1.0.4 or v1.0.5'
        before = prepare_upgrade(shell, build['release_version'])
   ```

   Gate order preserved: a bad bundle target still refuses after exactly the five
   board-check shell calls, before any `twrp` command — the flow shape pinned by
   `UpgradeTargetGate`.

4. The `--upgrade` help text becomes:

   `'Preserve data; tested v1.0.5 over v1.0.4, or v1.0.4/v1.0.1 over official v1.0.0/v1.0.1 only'`

**Preserved verbatim (do not touch):** the `TARGETS` geometry table; every manifest
byte-count/sha256 assert including the exact boot/logo size asserts; the root-recovery,
`mt6582`, TWRP-version, `/proc/dumchar_info` start+size and `recovery.fstab` mmcblk0p7
asserts; the "no `/system` mounted" assert; the no-PTY binary-transport self-test; the
per-image `exec-in dd bs=1048576` write + `sync` + bounded `exec-out` readback hashed
against the bundle manifest BEFORE the next image starts; `data_fingerprints`
(`packages.xml` sha + sorted vold expand-key hashes) taken before the first write and
re-verified after the last, refusing with `Userdata/key state changed; do not reboot`;
the explicit-mode assert (`factory_reset == (before is None)`); the entire
`--factory-reset` format/wipe path (unchanged — and forbidden for this work package);
final `sync` and trailing optional `--reboot`. The four historical pairs keep working;
`('1.0.4', '1.0.5')` is the only new pair; every other combination (1.0.0/1.0.1 → 1.0.5,
1.0.4 → 1.0.1/1.0.4, anything → 1.0.6+) still refuses. The installer remains a
no-downgrade tool by design (§8-F5 rollback path is unaffected).

### 5.8 Edit: `build/apply_system_defaults.py` + `tests/test_wifi_rejoin.py` (lint/marker pins track the repair; minimal diffs)

The m7 static gates and the behavioral suite pin the v1.0.4 helper's header comment.
After Forge replaces `build/q5-wifi-rejoin.sh` with the §4.3 artifact, EXACTLY these
edits keep every consumer of the real gate code green — nothing else in either file
changes:

1. `build/apply_system_defaults.py`, `run_m7_gates` gate 2: the marker tuple entry
   `'# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)'` becomes
   `'# Q5 Wi-Fi rejoin helper (m8 / v1.0.5)'`; and gate 2 gains the §5.2-z6 forbidden
   patterns on the comment-stripped body — `r'\bwcfg\b'`, `r'\$\(\s*dumpsys'`, and
   `` r'`[^`]*dumpsys' `` — plus the required marker
   `'dumpsys wifi 2>/dev/null | while read -r line'`. Gates 1, 3, 4, 5, 6 are untouched:
   gate 1 compares image content against the build/ source (self-consistent with the
   repaired source), and the full-build path henceforth installs the repaired helper
   (desired; §14).
2. `tests/test_wifi_rejoin.py`: the header-pin tuple's first entry
   `'# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)'` becomes
   `'# Q5 Wi-Fi rejoin helper (m8 / v1.0.5)'`; the three remaining pinned lines
   (the "never issues …" contract lines) stay verbatim — they are unchanged in §4.3.
   **Every behavioral expectation in that file is unchanged**: with all its fixtures
   carrying at most one drifted id, `dumpsys wifi` is consulted exactly once per tick
   under the repair, so the golden command prefix and every `EXPECTED` row stand
   (design-verified host-side, §4.3). The suite is the §9-case-8 regression proof that
   the repair changed no contract behavior.
3. No other consumer needs edits: `tests/test_delta_wifi_rejoin.py` and
   `tests/test_gate6_replay.py` put() the build/ source into fabric images and compare
   against the same source — self-consistent; their synthetic size/digest fixtures
   (e.g. the `6962`/`sha-m7` entry) are internal stand-ins, not cross-checked against
   the real script, and stay green. The v1.0.4-shipped bytes remain pinned by the
   bundle records, the §2.6 baseline pin, and the §9-case-10 harness extraction.

---

## 6. Gate summary (all hard gates; any failure aborts/returns non-zero)

- **G1 source pins:** §4 shas of the two zram artifacts AND the §4.3 rejoin artifact
  (`2b781fbde…`, 8528 bytes), byte-exact; the replaced baseline stays pinned at `7b58d47c…`.
- **G2 static lint:** z2/z3 (script + rc), z6/r1–r4 (repaired helper: stream marker present,
  `\bwcfg\b`/`$(dumpsys` constructs absent, contract lints, rc byte-equality), plus the
  §5.8-updated m7 lints via the existing suites.
- **G3 delta build:** 86 steps 3–8 (input pin, baseline rejoin sha premise, carry-over pins,
  scope, minimal-delta comparison with the old→new rewrite accounted BY PIN).
- **G4 boot patch:** sha `510c6a57…` + kernel/header/entry evidence (App-A).
- **G5 packaging:** packager asserts incl. the new >= 1.0.5 gates AND the
  `install-adb-recovery.py` build↔bundle sha256-equality assert (§5.3 item 4);
  `SHA256SUMS`/manifest.
- **G6 decisive device acceptance:** 87 on a fresh pre-write device system-partition copy —
  `DEVICE MATCH CONFIRMED` required (device proven genuinely v1.0.4 before the installer
  is allowed to run; the installer's own source gate asserts the same identity at
  `/system/etc/q5-release.json`).
- **G7 host tests:** `tests/test_delta_zram.py` (§9 cases 1–8) green, the UPDATED
  `tests/test_recovery_install_modes.py` (§9 case 9: five-pair positive matrix including
  the 1.0.4 → 1.0.5 acceptance; negative target/pair refusals; packager copy-equality
  cases) green, the NEW `tests/test_wifi_rejoin_large_dump.py` (§9 case 10:
  old-script-failure/new-script-pass on the oversized real-shaped fixture) green, AND the
  remaining pre-existing suites green (`tests/test_wifi_rejoin.py` with its one updated
  header pin among them — §5.8).
- **G8 device write readbacks (Hera):** the device write is ONE bundled
  `install-adb-recovery.py --upgrade` run against the existing compatible TWRP (§5.7,
  §10 step 3, Appendix B) — never a raw GUI flasher, Install ZIP, or factory reset. The
  installer's built-in asserts ARE this gate: full 16 MiB `boot.img` bounded readback
  sha == `510c6a57…76cf2` (the §5.6 pin), full-length `system.img` bounded readback
  sha == the `out/v1.0.5/system.img` sha, `logo.bin` readback sha == the
  v1.0.1/v1.0.4 pin `8dfee5d0…` — each hashed against the bundle manifest before the
  next image starts — followed by the before/after data-fingerprint verification line
  (`Verified: existing package state and adopted-storage keys retained.`). A post-install
  87 replay on a fresh partition copy (settled-copy semantics, as for v1.0.4) MAY be
  captured for the record but is not required; the v1.0.4-proven evidence is the
  per-image readbacks plus the fingerprint equality.
- **G9 runtime validation (Hera):** §10 ordered checklist.
- **G10 soak:** outstanding v1.0.4 gates remain inherited and are now SPECIFIED as the
  §10-step-6 protocol: a FRESH post-install second-owner-AP reproduction with an inhibited
  control phase at comparable uptime (helper proven running, helper proven inhibited, then
  treatment), plus the 48-hour Wi-Fi stability/battery soak — all with modems off, zram on,
  and the repaired helper active. The second-network retest is a release gate, not advice.

**Preserve list (byte-pinned by G3/G6):** d47 kernel span; m7 rejoin rc AND the repaired
rejoin script at the §4.3 target pin (the baseline helper is preserved as the v1.0.4 baseline
pin and as the installed byte-true record inside the v1.0.4 bundle); m5 T2 SettingsProvider;
m6 Wi-Fi address/reconnect pair; audio HAL/Wi-Fi firmware pins; FM/recorder apps & native libs;
media codec files; usb/webview/framework/Home/branding change set; removed-browser set;
`ro.radio.noril=true`; ART default properties; scatter/logo. None may regress.

---

## 7. Forge implementation order (each milestone independently testable)

- **F1** Create `build/q5-zram.sh`, `build/q5-zram.rc` byte-exact per §4.1/§4.2; assert shas.
- **F1b** (third workstream, ADR-6): replace `build/q5-wifi-rejoin.sh` byte-exact per §4.3;
  assert sha `2b781fbde…` and 8528 bytes; `bash -n` clean. Apply the §5.8 marker/pin edits.
  Run the UPDATED `tests/test_wifi_rejoin.py` alone first: all green = the contract survived.
  Then write `tests/test_wifi_rejoin_large_dump.py` per §9 case 10 and run it: the pinned
  v1.0.4 helper must FAIL and the §4.3 helper must PASS on the oversized real-shaped fixture.
  Both suites green before F2.
- **F2** Write `build/86_system_delta_zram.py` per §5.1/§5.2 (including the ADR-6 replacement
  put(), the baseline/target sha premises, the z1–z6 gates, and the extended comparison
  policy). Dry-run against the real v1.0.4 bundle: produces `out/v1.0.5/system.img` +
  comparison report + manifest; assert `MINIMAL DELTA CONFIRMED` and the manifest's
  `REJOIN_OLD_SHA → REJOIN_NEW_SHA` transition.
- **F3** Write `build/87_device_partition_compare_zram.py` per §5.5 (self-checks with fixtures
  run on host; the real device copy enters at Karen's gate).
- **F4** Apply the §5.3 packager diff (version gates AND the §5.3-item-4 installer
  copy-equality assert).
- **F4b** Apply the §5.7 installer gate diff to `build/install_adb_recovery.py`, then
  update `tests/test_recovery_install_modes.py` per §9 case 9 (the stale refuses-1.0.5
  rows move into the positive pair matrix; `Modes` call sites gain the target argument;
  help-text pin updated) and run that file alone: all green before F5 begins.
- **F5** Write `tests/test_delta_zram.py` per §9 cases 1–8 (their §5.5/§5.1-amended policy
  sets now include the rejoin rows); run it plus the regression suite (case 8 list, which
  now includes `tests/test_wifi_rejoin_large_dump.py` from F1b).
- **F6** Produce boot artifact (§5.6) and, only after Karen approves, the packaged zip.

## 8. Failure analysis & failure-safe paths

- **F1 decoupling (design intent):** any combination of {d47 boot, d47+R4 boot} × {v1.0.4
  system, v1.0.5 system} boots and runs: the zram service needs no new boot content; the
  modem-off boot needs no new system content. Every partial revert is coherent.
- **F2 boot-write failure:** the installer writes `/dev/bootimg` FIRST and verifies the full
  16 MiB bounded readback (`510c6a57…76cf2`) before logo/system are touched; the trailing
  `--reboot` runs only after every assert passed, so any mismatch leaves the device sitting
  in TWRP with ADB up (lockdown is last, §10.9). Recovery in the same session: fix the
  transport cause and re-run the installer — it is idempotent, rewriting every target in
  full — or restore `out/boot-d47.img` (`96e0418e…`, the current known-good) manually with
  the same `dd` + readback discipline. Decoupling (F1) makes a lone boot revert coherent.
- **F3 zram failure at boot:** the service is `disabled`+`oneshot` started by a queued trigger;
  the script never runs `set -e`, and every error path exits 0, so init is never blocked and a
  failed/absent run is exactly the v1.0.4 runtime. Kill-switch: create `/data/misc/q5-zram.off`
  → next boot stays no-swap; delete → zram returns next boot. No reflash either way.
- **F4 stock `enableswap` interaction:** our post-fs-data run precedes `class_start core`; if
  zram is already active when the stock script runs, its `disksize` write is refused (device
  busy) and its `tiny_*` calls fail as they always have — log noise only, present since v1.0.0.
  If the stock script somehow runs first, its preset `disksize=402653184` is detected and our
  mkswap/swapon proceed (branch D, §4.1). Both orders converge to the same active state.
- **F5 system-write failure:** the system image is the last target written and is verified by
  bounded readback against the bundle manifest before `finish_data` runs; a mismatch aborts
  with userdata still untouched (upgrade mode never formats — the explicit-mode assert
  guarantees it). The installer is deliberately not a downgrade tool (the §5.7 pair table
  has no 1.0.4 target row), so rollback is the staged manual path: in the same TWRP session
  write `out/m7/system.img` (`b96b2a6e…`, also retained in the v1.0.4 bundle) with the same
  `dd` + bounded-readback discipline, re-verify with 87 semantics, and only then reboot.
- **F6 lockdown-stage failure/mistiming:** because nothing is baked, the recovery path is the
  on-device Settings toggle (Developer Options remains visible) — no flash needed. Premature
  `adb_enabled=0` merely ends the ADB session early; finish remaining UI checks on-device.
- **F7 build/gate failures:** all build-side gates abort without artifacts; nothing reaches the
  device. Karen sees exact violation lists in the comparison reports.
- **F8 regression after soak (hypothetical):** revert either image independently per F2/F5;
  artifacts and shas for both revert sources are retained in `out/`.
- **F9 installer-gate or fingerprint refusal:** every installer refusal (bundle manifest
  byte/sha, geometry, `/system` still mounted, transport fixture, `Upgrade target must be…`,
  `Unsupported upgrade path …`, release name/android identity) fires BEFORE the
  corresponding write or data operation — nothing has been written and nothing has been
  formatted. A refusal is a stop-and-investigate signal, never something to bypass by
  editing flags or running the write by hand. The post-write refusal
   `Userdata/key state changed; do not reboot` fires only after all three image writes
   succeeded: stay in TWRP, restore the staged `96e0418e…` boot + `b96b2a6e…` system pair
   per F2/F5, verify readbacks, THEN reboot into the proven v1.0.4 state. Forbidden under
   every failure scenario in this work package: raw SP Flash Tool writes, TWRP Install
   ZIP, `twrp format data`, `twrp wipe cache`, and `--factory-reset`.
- **F10 rejoin-repair runtime failure modes (ADR-6):** every failure path of the repaired
  parser stays fail-closed and matches the v1.0.4 helper's observable behavior: `dumpsys`
  absent/failing/empty mid-boot → no match → no re-enable (identical to the old
  empty-snapshot guard); a dump of ANY size parses line-wise (no buffer, no giant argument —
  the size failure class is eliminated, not raised); multiple drifted ids cost one bounded
  dumpsys exec each, well inside the 20 s tick; a framework-side format change yields no
  match → fail closed, exactly like v1.0.4's missing-block case (§9 case 10's negative
  fixtures pin each of these). The kill-switch, the rc service shape, and the reconnect
  bounds are untouched, so v1.0.4 operational knowledge (inhibit via
  `/data/misc/wifi/q5-wifi-rejoin.off`, restart via Wi-Fi toggle) transfers verbatim. A
  helper-regression revert is NEVER a live `/system` edit: it is the F5 staged full-system
  revert to `b96b2a6e…` (which carries the v1.0.4 helper byte-exact), same `dd` + bounded
  readback discipline, in the same TWRP session.
- **F11 association-reject ambiguity (separate channel, §2.7):** if the §10 retest shows
  `status_code=1` rejects driving network 0 to `[TEMP-DISABLED]`, the helper correctly does
  not touch it (V2); that run is then INCONCLUSIVE for the helper gate — Karen
  stop-and-investigate, classify against the §2.7 second observation, retry after the
  framework's cooldown expires (typically the next Wi-Fi toggle or a re-saved network).
  The helper gate and the reject investigation proceed as separate threads; neither
  auto-passes nor auto-fails the other.

## 9. Test specification — `tests/test_delta_zram.py` (host-only; mke2fs/debugfs needed)

Style: standalone script with plain asserts, like `tests/test_delta_wifi_rejoin.py`. Cases 1–8
live in `tests/test_delta_zram.py`; case 9 instead amends the EXISTING
`tests/test_recovery_install_modes.py` in place (its §5.7-stale assertions are updated, not
appended alongside); case 10 is the NEW `tests/test_wifi_rejoin_large_dump.py`. Cases:

1. **86 aborts:** wrong input sha (message names the v1.0.4 pin, no output file); wrong base
   bundle (`release_version != 1.0.4`); bundle lacking the m7/T2 change-map pins; bundle whose
   m7 change-map digests are NOT the v1.0.4 baselines (e.g. already carrying
   `REJOIN_NEW_SHA`); m7 files absent in an honest-pin base (structural premise); base image
   whose rejoin sh extracts to anything but `REJOIN_OLD_SHA` — all abort non-zero with no
   output.
2. **gates positive:** clean mke2fs image + `put()` of the two zram artifacts passes
   `run_zram_gates`; in-image tamper then fails z1 (`re-extract sha mismatch`). Same shape
   for the ADR-6 replacement: clean `put()` of the §4.3 script passes `run_rejoin_gates`;
   an in-image single-byte tamper fails r1 by name; a fixture script reintroducing `wcfg=`,
   or `$(dumpsys …`, or missing the stream marker fails r2 by name; an rc with flipped bytes
   fails r3; the z2 negative-lint matrix (awk/sed/`[[`/local/let/`<<<`/arrays, `set -e`,
   `swapoff`, `reset`, `exit 1`, wrong `size=`) is unchanged.
3. **zram gates negative lint:** `awk`/`sed`/`[[`/`local`/`let`/`<<<`/arrays injected → z2
   fires; `set -e` variant → z2 fires; `swapoff`/`reset`/`exit 1` variants → z2 fires; rc
   missing `oneshot`/containing `restart`/mentioning `adbd` or `ccci` → z3 fires; wrong
   `size=` value → z2 fires. Rejoin row: an rc carrying a `restart` directive, a changed
   trigger line, or any byte drift at all → r3 byte-equality fires (the rc is pinned).
4. **policy:** 86's allowed-set evaluator accepts exactly {zram added, stamps rewritten,
   **rejoin sh rewritten with input side `REJOIN_OLD_SHA` / output side `REJOIN_NEW_SHA`**,
   parents grown, lost+found} and rejects: unexpected addition/removal/modification, m7-path
   content drift (rc drift; rejoin sh at any digest pair other than the pinned old→new
   transition — including a pair "rewritten" to the SAME digest on both sides, which the
   by-pin accounting flags as an unchanged allowed-changed path), SettingsProvider content
   drift, unchanged stamps, parent shrink, label mismatch.
5. **stamps:** `write_release_stamps('1.0.5')` on 1.0.4 build.prop text yields exactly the four
   1.0.5 identity lines + the **six-field** `q5-release.json` ({name, version, source_ref,
   hardware, android, kernel_profile}; corrected against the actual builder output). Note:
   `kernel_profile` remains the builder's literal — cosmetic debt §14/below — Karen must
   expect the v1.0.4-shaped field.
6. **87 policy:** fabricated entry maps accept the m8 allowed set — now including the
   device-old/delta-new rejoin row — and reject: device missing an m7 file (baseline
   premise), device rejoin sh NOT at `REJOIN_OLD_SHA` (wrong baseline, incl. already at
   `REJOIN_NEW_SHA`), delta side rejoin sh NOT at `REJOIN_NEW_SHA`, rc digest drift on
   either side, device already carrying a zram path, SP content drift, stamp
   metadata-layout drift, stray path changes.
7. **packager gates:** synthetic ANDROID!-v0/MTK boot fixtures built in-test (page 2048;
   512-byte MTK `KERNEL`/`ROOTFS` headers; gzip `mtime=0` cpio carrying `init.mt6582.rc` with
   codec markers and no FM mknod, `ueventd.mt6582.rc` with the FM rule, `init.mt6582.usb.rc`
   without `mass_storage` in the `mtp`/`mtp,adb` actions, and a parametrized `init.modem.rc`)
   assert: 1.0.5 + modem-enabled → hard fail naming the wifi-only requirement; 1.0.5 + R4 →
   gate passes; 1.0.4 + pinned-stock → warning path retained (regression); m7/m8 change-map
   asserts fire for 1.0.5 when missing. Use a 4 MiB `mke2fs` ext4 + hand-written
    `system-build.json`/`manifest.json` for the system side; scatter fixture = the v1.0.1 bundle
    scatter copy in a temp dir. **Installer-copy equality (§5.3 item 4):** the packaged
    fixture bundle's `install-adb-recovery.py` sha256 MUST equal
    `sha(build/install_adb_recovery.py)` (positive — the real copyfile path runs in-test);
    negative: patch the installer `copyfile` (unittest.mock) to emit one corrupted byte and
    assert packaging aborts naming `install-adb-recovery.py`, and that no
    `manifest.json`/`SHA256SUMS`/zip artifact is produced.
   **Change-map digest pins (§5.3 item 3 as amended):** for a 1.0.5 fixture bundle, a
   `system-build.json` whose `changes` carry the rejoin sh at the BASELINE sha
   (`7b58d47c…`), or miss any of the four m8 entries, or carry any of the four at a wrong
   digest → hard packaging failure naming the path; the correct four-entry map passes —
   this is the packaging-time backstop that the ADR-6 target (not the baseline) shipped.
8. **regression:** run and keep green: `tests/test_delta_wifi_rejoin.py`,
   `tests/test_wifi_rejoin.py` (with ONLY the §5.8 header-pin line updated — every behavioral
   expectation, command trace, bounds assertion and log audit unchanged: the contract held),
   `tests/test_wifi_rejoin_large_dump.py` (case 10),
   `tests/test_wifi_startup_recovery.py`,
   `tests/test_gate6_replay.py`, `build/test_wifi_mac.py`,
   `build/test_kpd_filter.py`, `build/test_touch_key_protocol.py`, and the UPDATED
   `tests/test_recovery_install_modes.py` of case 9 — its refreshed assertions are the
   authoritative expectation once §5.7 lands (the pre-edit file asserts 1.0.5 refusal,
   which becomes stale-by-design). **Do NOT include `build/test_wifi_reconnect.py` in the
   offline list:** it runs `svc wifi disable`/`svc wifi enable` against the attached Q5.
   F5 accidentally ran it once, leaving home Wi-Fi disabled/temporarily disabled after an
   AP association reject; Hera restored the connection through Android Wi-Fi Settings.
   Route any future use to Hera's explicitly coordinated §10 device steps only, with a
   recovery path and a post-probe connection check. Its prior timed-out run is neither an
   offline PASS nor proof of a new-image regression.
9. **installer upgrade-gate addendum** — edits to the EXISTING
   `tests/test_recovery_install_modes.py` (no new test file), reusing its host-only
   pattern: real `installer.main()`/module functions, stubbed adb I/O, the
   `TransportFixtureReached` sentinel stopping the flow before any binary device I/O;
   no device, no flash, no real adb. Required cases:
   - **Positive pair matrix (acceptance):** parametrize the fake installed stamp version
     and drive `--upgrade` for ALL FIVE §5.7 pairs — (1.0.0→1.0.1), (1.0.1→1.0.1),
     (1.0.0→1.0.4), (1.0.1→1.0.4), and the work-package pair **(1.0.4→1.0.5)**. Each MUST
     reach `TransportFixtureReached` with the existing flow invariants intact:
     `cat /system/etc/q5-release.json` seen, `sha256sum /data/system/packages.xml` seen
     (fingerprints taken), `twrp unmount system` seen, last command `cat /proc/mounts`,
     and NO `format`/`wipe` command anywhere. This case replaces
     `test_gate_accepts_only_the_tested_targets` and absorbs the `'1.0.5'` row removed
     from `test_gate_refuses_untested_targets`.
   - **Negative target gate:** bundle `release_version` ∈ {'1.0.0', '1.0.6', '2.0.0'}
     (and off-list values generally) refuses with EXACTLY
     `'Upgrade target must be a tested v1.0.1, v1.0.4 or v1.0.5'`; preserve the pinned
     pre-gate shape: exactly the five board-check shell commands seen
     (`id`, two `getprop`, `cat /proc/dumchar_info`, `cat /etc/recovery.fstab`), no
     `twrp` command issued, `q5-release.json` never read, the bundle's
     `system-build.json` untouched.
   - **Negative pair gate:** valid targets with wrong sources — (1.0.0→1.0.5),
     (1.0.1→1.0.5), (1.0.4→1.0.1), (1.0.4→1.0.4), (1.0.5→1.0.1) — each refuses with
     EXACTLY `'Unsupported upgrade path <src> -> <tgt>'`; the installed-identity check
     ran (`cat /system/etc/q5-release.json` seen) but `twrp mount data` and both
     fingerprint commands did NOT (assert their absence — refusal precedes any `/data`
     access), and `TransportFixtureReached` is never raised.
   - **Data-preservation retention for the m8 pair:** a `Modes` case with fake stamp
     `version='1.0.4'`: `prepare_upgrade(shell, '1.0.5')` then
     `finish_data(shell, False, before)` preserves packages/keys with zero `format`/`wipe`
     commands; flipping a vold key hash afterwards still refuses with the
     `do not reboot` assertion (extends `test_changed_key_refused` semantics to the
     1.0.4→1.0.5 pair). Existing `Modes` call sites gain the target argument (`'1.0.1'`,
     preserving today's semantics against the default `'1.0.0'` stamp); the
     factory-reset, missing-data and mutual-exclusion tests stay UNCHANGED and green —
     the forbidden path is not weakened.
   - **Help text:** `test_upgrade_help_states_the_tested_targets` now pins EXACTLY
     `'Preserve data; tested v1.0.5 over v1.0.4, or v1.0.4/v1.0.1 over official v1.0.0/v1.0.1 only'`
     (unwrapped comparison as today).

10. **ADR-6 regression — NEW `tests/test_wifi_rejoin_large_dump.py`** (host-only; the
    "old-helper failure / new-helper pass on a large real-shaped dump" gate the brief
    demands). Design-validated on this host before this spec was finalized (§4.3). Reuse
    the `tests/test_wifi_rejoin.py` harness pattern verbatim (mock PATH commands,
    `/data/misc/wifi/` redirected to a temp dir, `['bash', helper]` exec, state JSON),
    with these pinned elements:
    - **Artifact identity (direct actual-script harness):** at start, assert
      `sha256(build/q5-wifi-rejoin.sh) == REJOIN_NEW_SHA` (the test runs the byte-exact
      §4.3 artifact, never a paraphrase) and `bash -n` it.
    - **Fixture (real-shaped, oversized, privacy-safe):** a synthetic `dumpsys wifi`
      output built in-test: a plausible state header, a `Configured networks` section
      carrying fixture networks (e.g. `Net-Fixture-0` id 0 with
      `NetworkSelectionStatus NETWORK_SELECTION_ENABLED`, id 1 likewise), then inert
      history/journal filler lines (scan/connectivity score lines, NO `ID: … SSID:`
      or `NetworkSelectionStatus` marker strings) until the total is **≥ 226000 bytes** —
      deliberately dominating both device observations (176573 dump / 224226 variable)
      and the 131072-byte per-argument kernel limit. Assert the built size ≥ 226000.
      Fixture SSIDs/BSSIDs are the same `Net-Fixture-*`/`02:28:…`-class placeholders the
      existing suite uses; nothing real ever enters the tree.
    - **Mechanism proof (the device's limit class on THIS host):** a single-argument
      subprocess exec carrying the fixture (`['/usr/bin/printf', '%s\\n', fixture]`)
      MUST raise `OSError` `errno.E2BIG`; if it does not, the host's per-argument limit
      differs and the test FAILS LOUDLY (it would no longer be modeling the device).
    - **External-printf environment (device realism, not host-builtin reliance):** the
      helper runs via a wrapper that defines `printf() { /usr/bin/printf "$@"; }` and
      `export -f printf`, then execs bash on the helper — bash function resolution
      precedes the builtin, so every `printf` in the helper performs a REAL execve
      through the kernel limit, exactly the behavior observed on the device
      (`/system/bin/printf: Argument list too long`). A canary asserts the
      externalization is live: through the same wrapped PATH/env, a sub-shell probe
      `printf '%s\n' "<fixture>"` fails with `Argument list too long`. Small helper
      `printf` uses (state files, id lists) are tiny and unaffected — as on-device.
    - **Old-script failure (baseline pin):** the v1.0.4 helper bytes are obtained by
      read-only debugfs `dump` of `/etc/q5-wifi-rejoin.sh` from the pinned v1.0.4 bundle
      image (`out/Q5-Gen7-Lithium7-v1.0.4/system.img`, fallback `out/m7/system.img`);
      assert sha == `7b58d47c…` BEFORE running it. Under the oversized fixture and the
      external-printf environment: zero `enable_network` commands, no
      `re-enabled … network(s)` log line, stderr carries `Argument list too long` —
      the December device failure reproduced deterministically. If neither bundle image
      exists on the machine, print a loud `SKIP` for this half (a SKIP here is a G7
      release-gate failure on the build machine, where the bundle always exists) and
      still run everything else.
    - **New-script pass (same fixture, same environment):** the §4.3 artifact repairs
      the drift — exactly one `enable_network 0`, the `re-enabled 1 framework-enabled
      network(s)` log line, `dumpsys wifi` consulted exactly once for the single
      drifted id, and the pinned §3.2 golden command prefix intact. A second run under
      PLAIN host bash (builtin printf, no wrapper) MUST also pass — the repair's pass
      is printf-variant-independent; only its failure mode was printf-dependent.
    - **Small-dump control (why the defect hid for two milestones):** on the existing
      small `Configured networks` fixture shape, BOTH scripts re-enable network 0 under
      BOTH printf environments — pinning that the failure is size-gated, not behavior
      drift.
    - **Fail-closed negatives on the NEW artifact (carried from the m7 suite, now under
      the external-printf environment):** `dumpsys` exits non-zero with empty output;
      `dumpsys` output lacks any `NetworkSelectionStatus` block; framework reports
      `PERMANENTLY_DISABLED` / `TEMPORARY_DISABLED` for the drifted id — each yields
      zero `enable_network` and zero reconnects. A false positive here is a release
      blocker class, not a nit.
    - **Bounded-memory structural canary:** the comment-stripped body of the shipped
      script contains no `\bwcfg\b`, no `$( … dumpsys … )` command substitution, and
      exactly one `dumpsys wifi 2>/dev/null | while read -r line` — the pipeline is a
      stream, so no dump-sized buffer can exist. (A runtime ulimit harness is
      explicitly NOT required: the mock commands are Python and would confound it; the
      structural ban is the truthful gate.)
    - **No verb drift:** the per-case `wpa_cli` verb audit from the existing suite
      applies — only {status, wps_get_status, list_networks, get_network,
      enable_network, reconnect, scan_results}; logs remain count-only (no SSID/BSSID
      fixture strings in any log line).

## 10. Validation plan (Karen expands; Hera executes device steps in order)

Device gates (Hera), strictly ordered, each with an abort path per §8. The step-3 device
write is performed ONLY by the bundled `install-adb-recovery.py` in `--upgrade` mode against
the existing compatible TWRP — the same installer and method that performed the verified
v1.0.4 install (Appendix B). Raw SP Flash Tool writes, manual image `dd` of the new images,
TWRP Install ZIP, and ANY factory-reset/data wipe are prohibited for this work package.

1. Karen: G1–G7 all green; review `system-delta-comparison.txt` + 87 report — in particular
   that the ONLY unexpected-at-first-glance content change (`/etc/q5-wifi-rejoin.sh`) is
   attributed in both reports to the pinned `REJOIN_OLD_SHA → REJOIN_NEW_SHA` transition and
   matches the ADR-6 artifact byte count 8528; confirm no
   prohibited content (no SSID/MAC/IP/credentials/names) in any tracked output.
   Additionally verify the packaged installer for the record:
   `sha256(out/Q5-Gen7-Lithium7-v1.0.5/install-adb-recovery.py) ==
   sha256(build/install_adb_recovery.py)` (also hard-gated at packaging time by §5.3
   item 4), and diff that script against the pinned v1.0.4-bundle predecessor
   (`291e68ff…`): the ONLY differences are the §5.7 gate diff (UPGRADE_PAIRS table,
   `prepare_upgrade` target parameter, extended target set/message, help text).
2. Fresh partition backups current; revert sources staged (`96e0418e…` boot, `b96b2a6e…`
   system).
3. Boot the device into the existing compatible TWRP (root ADB shell; the same recovery used
   for the verified v1.0.4 install), then from the packaged v1.0.5 bundle directory run
   EXACTLY:

   ```text
   python install-adb-recovery.py --serial <recovery-adb-serial> --upgrade --reboot
   ```

   (host requirement: Python 3.11+ and platform-tools as documented; equivalently
   `python3 build/install_adb_recovery.py --directory out/Q5-Gen7-Lithium7-v1.0.5
   --serial <recovery-adb-serial> --upgrade --reboot` — both forms execute the
   sha-equality-verified §5.7 script against the bundle's own manifest/system-build.json).
   Expected output, in order: `Writing boot.img to /dev/bootimg` →
   `Readback verified: boot.img` (bounded 16 MiB readback sha == `510c6a57…76cf2`);
   `Writing logo.bin to /dev/logo` → `Readback verified: logo.bin` (byte-identical to
   v1.0.1/v1.0.4, verified like the others); `Writing system.img to
   /dev/block/mmcblk0p5` → `Readback verified: system.img` (full-length bounded readback
   == `out/v1.0.5/system.img`); then `Verified: existing package state and
   adopted-storage keys retained.` (before/after fingerprints equal — userdata untouched:
   Apple Music 4.9.7.2 and all accounts/keys preserved); then
   `Installation and bounded readback verification complete.`; only THEN the automatic
   reboot (the trailing `--reboot` fires solely after every assert passed). Capture the
   console log as `out/install-v1.0.5.log` (same record shape as `out/install-v1.0.4.log`)
   for Karen to sanitize and archive. ANY refusal or readback mismatch → §8-F9/F2/F5:
   stop; do not retry with edited flags, a different flasher, or a manual write.
4. Boot to launcher. ADB up (expected: still enabled).
5. Runtime checks: `getprop q5.zram.active` = 1; `/proc/swaps` lists `zram0`,
   `SwapTotal ≈ 393212 kB`; `getprop init.svc.ccci_fsd` / `init.svc.ccci_mdinit` report
   stopped/empty (never started); `getprop init.svc.q5-zram` = stopped (oneshot completed);
   log shows `Q5Zram` activation line. **Rejoin repair spot-check:**
   `cat /system/etc/q5-wifi-rejoin.sh | sha256sum` == `2b781fbde…ce4c8` and
   `cat /system/etc/init/q5-wifi-rejoin.rc | sha256sum` == `8deab615…3332c`
   (per-file on-device readback of the ADR-6 target pins, independent of the installer's
   whole-image readbacks); with the supplicant up, `getprop init.svc.q5-wifi-rejoin` =
   `running` while DISCONNECTED.
6. Wi-Fi connects (COMPLETED) on the primary network. Then the **R12 second-network retest
   protocol** — a FRESH post-install session, networks referred to by ID/role only, no
   reboot between phases (comparable uptime; record `uptime` at each phase start):

   - **6a setup (drift creation):** enable the owner-controlled open second AP; join it via
     Android Wi-Fi Settings; confirm the new daemon network becomes `[CURRENT]` and the
     home network (id from `wpa_cli list_networks`) shows `[DISABLED]` with framework
     `NetworkSelectionStatus NETWORK_SELECTION_ENABLED` — the December precondition.
     Host-side, capture `dumpsys wifi | wc -c` and `getprop init.svc.q5-wifi-rejoin`
     (= running) for the record (byte counts only; the raw dump stays in the local
     diagnostics scratch per §11).
   - **6b inhibited control (proves the scenario still exercises the defect path):** create
     `/data/misc/wifi/q5-wifi-rejoin.off` (the shipped kill-switch); within 40 s the helper
     logs `kill-switch present; exiting` and `getprop init.svc.q5-wifi-rejoin` = `stopped`.
     Turn the second AP OFF. REQUIRE for **≥ 15 minutes** (5× the December ≥ 3-minute
     silent window) with home BSS entries visible in scans: state stays DISCONNECTED (no
     COMPLETED on the home network), the home id stays `[DISABLED]`, and NO
     `Q5WiFi rejoin` re-enable log line appears. This is the inhibited control at
     comparable uptime: the environment reproduces the drift, and nothing self-heals
     without the helper.
   - **6c treatment (the repaired helper passes the real scenario):** remove the
     kill-switch file; toggle Wi-Fi OFF then ON in Settings (the rc property triggers start
     the helper; `getprop init.svc.q5-wifi-rejoin` = `running`). Re-join the open second
     AP via Settings (fresh drift, same shape as 6a); confirm home id `[DISABLED]` again.
     Turn the second AP OFF. REQUIRE within **3 minutes**: the log line
     `Q5WiFi rejoin: re-enabled 1 framework-enabled network(s)` (count matches the drifted
     framework-enabled set), home id leaves `[DISABLED]`, and supplicant state reaches
     COMPLETED on the home network — with zero `save_config`/`select_network`/
     `disable_network`/`remove_network` activity (V1 holds live), zero `[TEMP-DISABLED]`
     re-enables (V2), and reconnect orders inside the 60/240/600 s bounds.
   - **6d ambiguity rule:** if association rejects `status_code=1` drive the home id to
     `[TEMP-DISABLED]` during 6c, the helper correctly does not touch it — record and
     classify per §8-F11 (separate channel from the helper gate; NOT conflated; retry the
     phase after the framework cools down). The helper gate passes only on the 6c criteria
     above.
   - **6e cleanup to the intended final state:** turn the second AP back on, FORGET the
     open second network via Android Settings, turn the AP off. Verify only the original
     saved ids remain, the home network is CURRENT/COMPLETED with an IP. Then begin the
     48-hour soak (battery + wake-ups + reconnects) with modems off, zram on, and the
     repaired helper active (G10).
7. Regression smokes: touch + physical Home gestures, speaker + wired-headphone playback, FM on
   the user-confirmed station, MTP file transfer, Apple Music 4.9.7.2 launches with data intact
   (userdata untouched by design), rejoin-helper property/log spot-check (service state across
   a Wi-Fi toggle; kill-switch round-trip returns the service to `running`).
8. Settings ▸ Developer Options visible; USB debugging toggle works (on → adbd available;
   off → unavailable).
9. Lockdown LAST: verify `install_non_market_apps` = 0; then `settings put global adb_enabled 0`
   (ADB session ending is expected). On-device confirm toggle still re-enables ADB; leave ADB
   OFF for the final state.
10. Karen records sanitized results; only after G10 soak completes is any release decision
    revisited — and any release step is a separate owner decision.

Acceptance baseline (Karen to expand): all §6 gates green; zero regressions in the §9.8 suite;
§9 case 9 installer-gate tests green (five positive pairs including 1.0.4→1.0.5; all negative
target/pair refusals pinned by exact message; help text pinned); §9 case 7 installer
copy-equality and change-map digest-pin cases green; §9 case 10 green on the build machine
(E2BIG mechanism proof, external-printf old-script FAILURE and new-script PASS on the
≥ 226000-byte real-shaped fixture, small-dump control both-pass, all fail-closed negatives);
the step-3 `out/install-v1.0.5.log` shows the three
`Readback verified:` lines plus the data-retention verification line and ZERO `format`/`wipe`
activity; the step-5 per-file sha spot-checks match the §4.3/rc target pins; the step-6
protocol passes — inhibited control silent for ≥ 15 minutes with the drift genuinely present,
treatment reaching COMPLETED with the re-enable log line within 3 minutes at comparable
uptime — and any `status_code=1` rejects, if observed, are filed under §8-F11 separately;
soak clean; lockdown end-state verified on-device; reports sanitized (IDs/roles only).

## 11. Release status & privacy

v1.0.5 is a TEST BUILD: no git tag, no published asset, no announcement. All tracked outputs
(reports, manifests, this spec) contain hashes and paths only — no private SSIDs, MACs, IPs,
credentials, or personal names (the storage UUID, accounts, and logs stay out of the tree).
The §10-step-6 retest evidence follows the same rule: tracked records carry network
IDs/roles, byte counts (`dumpsys wifi | wc -c`, argument-limit numbers), uptime values,
counts, and helper log lines only; raw dumps and any captured supplicant/framework output
remain in the local diagnostics scratch, untracked.

## 12. Explicit non-goals (do not "helpfully" add)

No CPU/governor/overclock or swappiness/dirty-ratio tuning; no speed claims (brief evidence:
no cold-start improvement). No Apple Music bundling (user data). No baked ADB/developer-options
changes; no `stop adbd` service anywhere. No SettingsProvider re-patch (m5 T2 carried
byte-identical). No `enableswap.sh` ramdisk edit (documented noise accepted). No userdata,
NVRAM, calibration, preloader, recovery, or partition-table writes. No store/update-prompt
suppression claims. No change to the installed v1.0.4 image as part of THIS design.
Rejoin-repair scope (ADR-6): no raised environment/argument limits; no reliance on any shell
builtin where the device uses an external binary (the regression harness proves behavior
through a REAL external `printf` exec); no awk/sed additions; no supplicant, framework, or
Wi-Fi driver changes; no AP-side configuration changes; no root-cause claim about the
`status_code=1` association rejects (§2.7/§8-F11 — separate, unproven observation); no live
`/system` edits or partial-file device "hotfixes" (all system changes arrive via the verified
delta image only); no change to the rejoin rc, service shape, kill-switch path, V1..V5
contract, or the 20 s/60 s/240 s/600 s timing.

## 13. Candid blockers, unknowns, and debts

- **No hard blockers.** All mechanisms are evidenced on the installed base (§2).
- Outstanding v1.0.4 gates (second-network reproduction, 48 h soak) are inherited prerequisites
  for any release decision; they do not block building/testing v1.0.5.
- Modem-off overnight battery/peripheral impact remains unmeasured; the soak gate exists
  precisely for that (brief acknowledged).
- The `/system/etc/init` parse feature is this CM init's compiled-in behavior (strings +
  two shipped proof-points); future base-ROM changes must re-verify it before assuming m8-style
  rc files load.
- Cosmetic: `enableswap` boot log noise (present since v1.0.0, slightly different text now);
  `q5-release.json`'s `kernel_profile` field keeps the builder's literal `D43-R4` (single-source
  reuse beats a cosmetic string; revisit when a full nine-input build returns).
- Determinism note (§5.6): if the boot container sha ever deviates from `510c6a57…` with an
  identical entry-level diff, treat as investigation, not waiver.
- The `status_code=1` association-reject observation (§2.7) is an open, UNPROVEN risk channel
  tracked separately from the helper defect; the §10-6d rule governs classification, and the
  soak either accumulates or clears evidence. No fix is designed against an unproven cause.
- Frozen historical tooling: after the §4.3 replacement, re-running the 84 module
  (v1.0.1→v1.0.4 delta) would stamp `1.0.4` onto an image carrying the v1.0.5 helper. 84 is
  frozen as historical tooling; the shipped v1.0.4 bundle remains the byte-true install
  record (its records/pins are untouched), and 84's suite cases stay green because they run
  against fabric images + the current build/ sources (§5.8 note 3).
- Per-id `dumpsys` cost: bounded by the saved-network count per drifted tick (device
  reality: 2); each is a sub-second local binder call inside the 20 s poll. If a future
  device profile makes this measurable, ADR-6's considered alternative 4 (single-pass
  fan-out) is the pre-analyzed fallback — adopt only with fresh gates.

## 14. Future evolution (revisit criteria)

Full-build reunification should fold the two zram artifacts into `apply_system_defaults.py`'s
install list (an `M8_INSTALL` tuple beside `M7_INSTALL`) and update the stale profile string
there; `M7_INSTALL` already points at `build/q5-wifi-rejoin.sh`, so a full build automatically
installs the ADR-6 repaired helper (single source of truth, no dual pinning). Consider a
future optional hardening of the SettingsProvider default
`def_install_non_market_apps=false` for fresh installs only — explicitly NOT in v1.0.5 because
it would disturb the pinned m5 T2 APK the device already runs.

---

## Appendix A — Boot patch evidence (computed on the repo artifacts, host-side)

- Input `out/boot-d47.img` sha256 `96e0418e…95694` → output `510c6a57…76cf2`.
- cpio: entry set identical; ONLY `init.modem.rc` differs; sha
  `272bc399…` → `0b9904cfbb451d52489cee2c3428db80bb4c191ef9efda967adcb1cc565fd570`;
  content 3555 → 3581 bytes; unified diff = exactly:

```diff
 service ccci_fsd /system/bin/ccci_fsd 0
+    disabled
     user radio
 …
 service ccci_mdinit /system/bin/ccci_mdinit 0
+    disabled
     user system
```

- Kernel span (page 2048; 4,276,200 bytes) byte-identical, sha `d41e771d…`; header `[64:576)`
  byte-identical; ramdisk length 1,389,288 → 1,389,290 (MTK header updated by the patcher);
  MTK boot-id recomputed by the patcher.

## Appendix B — Install topology reference (corrected 2026-12-15: TWRP recovery installer; SP Flash Tool removed)

**Correction.** The previous text described an SP Flash Tool route as the install path.
That was wrong as a description of this device and is prohibited for this work package:
the actual v1.0.4 installation was performed with `--upgrade` by the bundled
`install-adb-recovery.py` (byte-identical copy of `build/install_adb_recovery.py`,
packager §5.3; pre-§5.7 sha256 `291e68ff…`) against the device's existing compatible
TWRP — host log `out/install-v1.0.4.log` records `Readback verified:` for `boot.img`,
`logo.bin`, `system.img`, then `Verified: existing package state and adopted-storage keys
retained.` All three bounded image readbacks matched the bundle manifest; userdata,
installed packages and adopted-storage keys were preserved; no factory reset, no raw
GUI flasher, no Install ZIP. **v1.0.5 uses the same installer carrying the §5.7 gate
update, and that installer is the ONLY permitted device-write path** (§10 preamble).
The packaged scatter file remains in the bundle as an unchanged byte artifact (pin
`099f2d7a…`, §2.6); this spec prescribes no GUI-flasher path of any kind for v1.0.5.

**Write targets (unchanged hardware facts):** boot → `/dev/bootimg` (full 16 MiB;
post-patch sha `510c6a57…76cf2`); system → `/dev/block/mmcblk0p5` (the first
761,761,792 bytes = the whole image; partition span 859,832,320 bytes, §2.6); LOGO →
`/dev/logo` (byte-identical to v1.0.1/v1.0.4 — verified, effectively a no-op write).

**Installer safety contract (asserted by the script itself, in order):** bundle
`manifest.json` byte-count + sha256 for every target file; exact boot/logo size pins;
root recovery shell; `ro.board.platform == mt6582`; TWRP version present; partition
start/size verified against `/proc/dumchar_info`; the `/data` node present in
`recovery.fstab`; `/system` verified unmounted; the no-PTY binary transport fixture
echoed and compared; only then per-image `exec-in dd bs=1048576` writes, each followed
by `sync` and a bounded `exec-out` readback (4096-byte blocks over exactly the image
length) hashed against the manifest BEFORE the next image starts. Upgrade gates:
bundle `system-build.json['release_version']` ∈ {1.0.1, 1.0.4, 1.0.5} (updated message,
§5.7); installed `/system/etc/q5-release.json` name/`android=7.1.2` identity; the §5.7
pair table — (1.0.0 | 1.0.1) → (1.0.1 | 1.0.4) as before, plus 1.0.4 → 1.0.5, and NO
other combination. Data preservation: sha256 of `/data/system/packages.xml` plus the
sorted `/data/misc/vold/expand_*.key` hashes are captured before the first write and
re-verified after the last; any change aborts with `Userdata/key state changed; do not
reboot` (§8-F9). `format data` / `wipe cache` exist solely behind `--factory-reset`
(the explicit-mode assert makes upgrade mode incapable of formatting), and
`--factory-reset` is forbidden for this work package. The installer never writes
preloader, partition table, recovery, NVRAM or calibration partitions (§12).
