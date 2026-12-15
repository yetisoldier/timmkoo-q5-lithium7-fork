# Forge Report — m7: Automatic Wi-Fi rejoin after visiting another saved network

> Task: implement `.specs/bob-m7-wifi-reconnect-spec.md` §4 and §5 exactly
> (ADR-m7-FIX: bounded userspace rejoin helper; system-image change only, no
> kernel delta, d47 stable MAC preserved).
> **Verdict: IMPLEMENTATION COMPLETE + TESTED. §5.1 gates exercised green on a
> scratch ext4 image. §5.2 (the official system build) COULD NOT RUN on this
> machine: all nine inputs it names are absent — stopped with the exact error,
> per the binding rule; nothing substituted, nothing relaxed.** The v1.0.4
> system image remains to be produced where the pinned inputs live (Hera/Bob).
> Branch `m7-wifi-rejoin`, 4 local commits, **not pushed** (Hera reviews).

## 1. Files changed

| # | File | State | Lines | sha256 (final) | Evidence |
|---|------|-------|-------|----------------|----------|
| 1 | `build/q5-wifi-rejoin.sh` | ✅ new | 195 | `7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a` | byte-identical to spec §4.1's verbatim block (programmatic diff: identical). Installed as `/etc/q5-wifi-rejoin.sh`. |
| 2 | `build/q5-wifi-rejoin.rc` | ✅ new | 22 | `8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c` | byte-identical to spec §4.2's verbatim block. Installed as `/etc/init/q5-wifi-rejoin.rc`. |
| 3 | `build/apply_system_defaults.py` | ✅ edited | 337 (was 254; +83) | `cbc8a64068b45dbedab1a1afa11cabc766bd2a6e9e980616c5fe84ea8170d59e` | §4.3's three edits and nothing else (git diff reviewed): (a) two new tuples in the wifi-script `put()` loop (`('/etc/q5-wifi-rejoin.sh', …, '/etc/init/q5-wifi-rejoin.rc')` — same `root:root 0644` + `u:object_r:system_file:s0` + sha round-trip + `changes`-manifest record); (b) the §5.1 static-gates block inserted immediately after that loop, aborting on any failure; (c) no other section touched (branding/FM/media/SettingsProvider/property-normalization/packaging untouched — verified by diff). |
| 4 | `tests/test_wifi_rejoin.py` | ✅ new | 342 | `2960a7d8381cf186fd1fcc4e55636a45aa163d0199fd96577af42117de09c708` | deterministic host harness, style of `tests/test_wifi_startup_recovery.py` (see §4). |

Untouched per spec §4.4, verified by `git status`/diff: kernel tree and all
`build/*kernel*`, `patches/**`, ramdisk, `build/q5-wifi-address.*`,
`build/q5-wifi-reconnect.sh`, `build/test_wifi_reconnect.py`,
`build/q5_runtime_defaults.py`, framework/APKs, NVRAM paths. New test fixtures
use synthetic names only (`Net-A/Net-B/Net-C/Other-Net`, `02:81:41:5d:0e:…`);
no device identifiers copied into the repo.

Commits on `m7-wifi-rejoin` (local only, no push, no merge):
`0488096` (spec §4: helper + rc + builder + gates), `394d502` (file mode
100644, §1), `1571779` (tests), `4b56472` (gate-6 fix, §3).

## 2. §5.1 gates — what runs at build time

The inserted block runs on the output image and aborts the build on any failure:

1. **Gate 1** — round-trip re-extract of `/etc/q5-wifi-rejoin.sh` and
   `/etc/init/q5-wifi-rejoin.rc` from the image + sha256 equal to the `build/`
   sources + `changes`-manifest keys present with the same shas.
2. **Gate 2** — `bash -n` syntax check; forbidden-construct lint
   (`awk`, `sed`, `[[`, `local`, `let`, `<<<`, array assignment/reference)
   case-insensitive; presence of `set -eu`, `q5-wifi-rejoin.off`, and the
   contract header `# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)`.
3. **Gate 3** — forbidden-command lint (V1), case-insensitive:
   `save_config|select_network|remove_network|disable_network|set_network|sta_autoconnect|SET STA_AUTOCONNECT|wpa_cli.*\bsave\b`
   must not match; `enable_network` and `reconnect` must match.
4. **Gate 4** — bounds lint: `tick=20`, `min_gap=60`, `win=240`, `win_max=3`,
   `backoff=600`, `defer=75`, each exactly once.
5. **Gate 5** — rc lint: `service q5-wifi-rejoin ` ×1, `oneshot` ×1, the four
   property triggers ×1 each, no `restart` directive.
6. **Gate 6** — scope gate: the release `changes` map must lie inside the
   enumerated m6-established set **plus the two m7 paths** (the exact §4.3
   literal names); two m6-established dynamic families (permission pruning
   `.xml`s, pinned-FM/recorder `lib/arm/*.so` names) are handled explicitly;
   also asserts `set(changes) >= {the two m7 paths}`.
7. **Gate 7** — manifest identity: `put()` records both shas in `changes`, which
   the final manifest JSON serializes verbatim (asserted by gate 1's
   `changes`-key check); package step `build/90_package.sh` untouched.

Gate-6 note (defect found and fixed before any release build): as first
written, the stray-path check did not include the two m7 paths in its allowed
set — it would have flagged exactly the files it just installed and aborted
every official build. The scratch harness below caught it; fix is commit
`4b56472` (`allowed = m6_established | set(m7_sources)`).

## 3. Scratch-gate harness (offline substitute verification — the real §5.2 build is blocked, §4)

Because the official build's inputs are absent on this machine (§4), the
newly-written gate code was executed verbatim against a **scratch copy** of the
available donor image, in the style of the m5-pass2 substitute verification
(`.specs/forge-m5-pass2-report.md` D5). Harness:
`~/.hermes/cache/scratch/opencode/forge-m7/gates_harness.py` (not committed —
replay commands in §7). It copies `~/q5-flash/rom/system.img` (re-verifies its
donor pin `cd6e9b54…` before and after; donor untouched), installs the five
wifi files through the verbatim `put()` sequence (debugfs write, `root:root
0644`, `u:object_r:system_file:s0` EA with round-trip readback, sha check,
`changes` record), then runs gates 1–6 verbatim plus gate-7-style manifest
asserts, plus two negative controls (injected `save_config` → gate 3 aborts;
injected `restart` directive → gate 5 aborts).

```
python3 gates_harness.py
→ NEGATIVE CONTROL: gate 3 rejects an injected save_config (assert fired)
→ NEGATIVE CONTROL: gate 5 rejects an injected restart directive
→ PUT + ALL m7 GATES GREEN on scratch donor copy …
→ sha256 /etc/q5-wifi-rejoin.sh      = 7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a
→ sha256 /etc/init/q5-wifi-rejoin.rc = 8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c
```

(`out/system-q5gen7-v1.0.4.img` was asserted ABSENT before the harness ran —
no official output was produced or overwritten.)

## 4. §5.2 build attempt — exact error (stop-and-report, nothing substituted)

The spec invocation was run verbatim:

```
python3 build/apply_system_defaults.py --input out/donor-v1.0.0-raw-system.img \
  --out out/system-q5gen7-v1.0.4.img --branding out/branding --gestures out/gestures \
  --fm out/fm --recorder out/recorder --media out/media --webview out/webview \
  --signin out/signin --settingsprovider out/settingsprovider/t2.apk --release-version 1.0.4
```

Exact error (exit 1):

```
FileNotFoundError: [Errno 2] No such file or directory: 'out/recorder'
  build/apply_system_defaults.py, line 45, in main
    assert sha(a.recorder) == RECORDER, 'Unexpected Audio Recorder APK'
```

`out/recorder` is the first of the *nine* §5.2 inputs missing on this machine.
Full inventory checked with `find` (depth ≤ 8 across `$HOME`) and `ls`:

| §5.2 input (spec's name) | Status | Evidence |
|---|---|---|
| `--input <pinned donor v1.0.0 raw system>` (docs/BUILDING.md pin: sha256 `0b5769d4ab571f6b028d93e30fe11faaba67504cb850df15fb18520d74ea95fe`) | **MISSING** — no file on this machine carries that sha | hashed every candidate image: `~/q5-flash/rom/system.img` = `cd6e9b54…` (that is the M1a-era D-LITHIUM-SYS donor, a *different* image), `work/images/system-fork.img` and `out/system.img` = `2dc72884…`, `~/.hermes/q5-recovery/base/T-ROM_V2.3/system.img` = `3d5350e7…`, `Mint_V1.0/system.img` = `ba1b9b91…`, `out/fork-m1a-system.zip` = `17e2a0bc…` |
| `--branding out/branding` | MISSING | no such dir anywhere |
| `--gestures out/gestures` | MISSING | no such dir anywhere |
| `--fm out/fm` | MISSING | no such dir anywhere |
| `--recorder out/recorder` | MISSING | → the exact error above |
| `--media out/media` | MISSING | no such dir anywhere |
| `--webview out/webview` | MISSING | no such dir anywhere |
| `--signin out/signin` | MISSING | no such dir (+ its required `plex-signin-manifest.json` absent anywhere) |
| `--settingsprovider out/settingsprovider/t2.apk` | MISSING | no such file |

Their sibling manifests (`fm-build-manifest.json`, `media-compat-manifest.json`,
`plex-signin-manifest.json`) also exist nowhere on this machine. Per the
binding rule the build was **stopped at the first missing input**: no donor
substituted, no pin relaxed, no gate bypassed. `bash build/90_package.sh` was
not run (there is no v1.0.4 system image to package). **No flash, no adb, no
device contact anywhere in this milestone.**

This is the same environment class already recorded in
`.specs/forge-m5-pass2-report.md` (D5: "the v1.0.1 build inputs … live on Bob's
machine"). The m7 builder change is in place and gate-proven (§2/§3) so the
release build can run wherever the pinned inputs live, with §5.1's gates
aborting automatically on any defect.

## 5. Tests — exact commands and results

New deterministic host harness `tests/test_wifi_rejoin.py` (17 cases; fake
`wpa_cli`/`getprop`/`dumpsys`/`date`/`sleep`/`log` via a mocked PATH + JSON
state, daemon flags and wpa_state mutate like a real supplicant, the clock
advances only when the helper sleeps):

| Command | Result |
|---|---|
| `python3 tests/test_wifi_rejoin.py` | **PASS** — §3.2 per-tick decision order (golden case asserts the exact command order: status → wps_get_status → list_networks → dumpsys ×1 → enable_network 0 → re-list → key_mgmt eligibility → scan_results + scan_ssid → reconnect; `get_network 1 scan_ssid` never issued — loop short-circuits on the first hit); every fail-closed exit (dumpsys failure, missing parse block, framework `PERMANENTLY/TEMPORARY_DISABLED`, supplicant `[TEMP-DISABLED]` never enabled nor eligible, enterprise/WPS key_mgmt excluded before scan_results, out-of-range BSS cache, WPS PBC active, kill-switch exits cleanly, supplicant down = zero commands); rolling bounds (min-gap ≥ 60 s asserted on every order pair; ≤ 3 in any 240 s window asserted; exact order trace **[75, 145, 215, 845]** — three auth-failing orders 70 s apart, then the 600 s back-off + window drain, resuming exactly when both expired; back-off log line asserted); hidden (`scan_ssid=1`) eligible without BSS presence; empty BSS cache treated in range; quiet while COMPLETED (only `status` commands, V5); count-only logs (no SSID/BSSID in any log line, §7.3); init file: service name `/system/etc/q5-wifi-rejoin.sh` exec, `class main`, `user root`, `group root system wifi`, `seclabel u:r:su:s0`, `disabled`+`oneshot` ×1, the four property triggers ×1, no `restart`; the "never" list in the script header asserted verbatim; and a post-case **wpa_cli verb audit** (every recorded verb ∈ {status, wps_get_status, list_networks, get_network, enable_network, reconnect, scan_results}) |
| `python3 tests/test_wifi_startup_recovery.py` | PASS `recovery/exits/budget, Wi-Fi off, disabled/no profiles, enterprise and WPS` |
| `python3 tests/test_recovery_install_modes.py` | `Ran 7 tests … OK` |
| `python3 build/test_wifi_mac.py <d47-prepared>` (pinned tree `~/.hermes/cache/scratch/opencode/forge-m6/build-d47/source/kernel-3.10`) | PASS (d47 branch: factory/eFUSE/override priority, deterministic eMMC-CID fallback, fail-closed producer paths, LAA+unicast invariant) |
| `python3 build/test_wifi_mac.py <legacy-d43-prepared>` (`forge-m6/legacy-d43/source/kernel-3.10`) | PASS (legacy branch — both template directions, as in the m6 report) |
| `python3 build/test_kpd_filter.py <d47-prepared>` | PASS: D43 kpd glitch filter G1–G6 |
| `python3 build/test_touch_key_protocol.py <d47-prepared>` | PASS: paired Home/Back press/release, no off-display contacts |
| `gcc -O1 -g -Wall -Wextra -fsanitize=address,undefined -fno-omit-frame-pointer tests/test_media_memory.c -o /tmp/q5-media-test && /tmp/q5-media-test` | `M4U cleanup: overlap, failure, identity, overflow and errno checks passed` (exit 0) |
| `bash build/d22_host_tests/run.sh <d17 src> <d22 src> <prepared gslX680 dir>` | `ALL D22 HOST TESTS PASS` |
| `python3 build/test_wifi_reconnect.py …` | device-only (requires root ADB; §task) — cannot run on this host; unchanged, untouched |

Negative controls (prove the new tests catch regressions, m6-report §"negative
validation" style): *(a)* inject `wpa_cli … save_config` into a scratch copy of
the helper with stdin/stdout suppressed — the helper itself swallows the
failure (exit 0), but the harness's verb audit records `save_config` and the
test fails; injection rejected. *(b)* in the scratch-gate harness: injected
`save_config` aborted by gate 3; injected `restart` by gate 5.

## 6. Deviations from the spec / implementation notes (what could not be implemented as written, and why)

1. **Gate 2/3's negative greps run on comment-stripped script text.** The
   spec's own verbatim §4.1 artifact mandates a contract header that literally
   contains the forbidden tokens ("never issues save_config/select_network/…",
   "Pure shell: awk is not a…"), and §4.1 says the comment block is part of the
   artifact. A whole-file case-insensitive grep both must match (header) and
   must not match (gate 2/3) — both cannot hold, so the lints grep the
   command-bearing text (comments stripped) with the spec's patterns unchanged.
   Same self-contradiction class as the m6 report §"Spec §3 comment" deviation;
   gate-4's presence asserts and gate 5 still read the full file, so the
   header/lint coverage is complete. Karen can replay: the offline grep sweep
   in §2 of my run log shows `awk`, `save_config`, `select_network`,
   `set_network`, `disable_network` DO appear in the artifact (in comments) and
   never in the body.
2. **`in_range` tab-prefix SSID match (recorded per the task; spec-verbatim,
   deliberately not changed):** the helper matches an SSID with
   `grep -F "<TAB><ssid>"` over `scan_results`, a fixed-string *substring*
   search, so a cached SSID that merely starts with the searched text (e.g.
   `Net-A…` vs `Net-A`) also counts as in range. Consequence: the helper might
   issue a reconnect order for a network whose exact SSID is absent when a
   longer SSID sharing its prefix is visible — a harmless extra reconnect
   order, strictly bounded by the rate limits (1 per 60 s, 3 per 240 s, 600 s
   back-off) and by V2/V5 (framework/daemon state still gates it). No security
   or power concern; kept identical to the spec's code per the task
   instruction.
3. **§5.2 could not run on this machine** — nine missing inputs, exact error
   in §4; nothing substituted or relaxed. The §5.2 line `--input <pinned donor
   v1.0.0 raw system>` is not pinned anywhere in the repo to a path, only to
   the BUILDING.md sha `0b5769d4…`; on this machine that image is absent
   (candidate hashes in §4). No v1.0.4 artifacts exist; hence this report has
   no image sha/sizes — the release build remains an open item (§8).
4. **Test harness paths:** `/data/misc/wifi/q5-wifi-rejoin.{off,state}` are
   host-unwritable, so the harness substitutes the directory constant with the
   temp dir in a copy of the real script (substitution asserted both ways:
   constants present in the original, absent after). Everything else — the
   helper's control flow, heredocs, bounds logic — runs as-is under `bash`
   exactly like `tests/test_wifi_startup_recovery.py` does for the v1.0.1
   helper.
5. **Bounds-test determinism:** the exact order trace [75, 145, 215, 845] and
   the 620 s back-off gap follow from the virtual clock (time advances only via
   mocked `sleep`); on the device the spec's relational bounds are what matters
   and are asserted independently of the trace (gap ≥ 60 s per pair, ≤ 3 per
   rolling 240 s, ≥ 600 s before resumption).
6. **Gate 6 initial defect** (would have aborted every official build;
   found by the scratch harness, fixed in commit `4b56472`): see §2.
7. **File mode normalized to 0644** for `build/q5-wifi-rejoin.sh` (the
   previous run had left it 0755 in-tree; the sibling wifi scripts are 0644 in
   git — commit `394d502`).

## 7. Replay pointers for Karen / Hera

- New helper tests: `python3 tests/test_wifi_rejoin.py` (host-only, no device).
- Both new artifacts are byte-identical to the spec: diff them against the
  fenced blocks in `.specs/bob-m7-wifi-reconnect-spec.md` §4.1/§4.2
  (`diff -u /tmp/spec41.sh build/q5-wifi-rejoin.sh` → empty).
- Scratch-gate harness (this machine, donor intact):
  `python3 ~/.hermes/cache/scratch/opencode/forge-m7/gates_harness.py`
  (copies the donor to a temp dir; re-verifies and restores nothing on the
  donor; asserts its pin cd6e9b54… before and after).
- Builder diff: `git diff main..m7-wifi-rejoin -- build/apply_system_defaults.py`
  shows exactly the §4.3 three edits.
- §7.6 criterion 1 completion requires the release run on the machine with the
  nine §5.2 inputs: the manifest JSON's `changes` will then carry
  `/etc/q5-wifi-rejoin.sh`/`/etc/init/q5-wifi-rejoin.rc` with the §5 shas above.

## 8. Open items

For **Hera** (next steps, not m7 code work):
1. Run the §5.2 release build where the pinned inputs live (`--release-version
   1.0.4`, per docs/BUILDING.md), package with the existing d47 boot image
   (`out/boot-d47.img`, 96e0418e…, unchanged from m6 — no rebuild needed), and
   flash via the established TWRP path.
2. O2 probe (`wpa_cli -i wlan0 bss … tsf=`) still pending from §6.0 — feeds the
   F1 m8 decision; unrelated to this implementation.
3. Device gates §6.1 (reproduction ×2), §6.2 (48 h soak), §6.3 audits, §6.4
   negatives — spec §6; kill-switch rollback `touch
   /data/misc/wifi/q5-wifi-rejoin.off` + `stop q5-wifi-rejoin` (§6.5).

For **Karen**:
1. §7.6 criterion 1 (§5 build gates + manifest) can only be observed inside a
   real release build; until then, the scratch harness of §3 is the
   substitute evidence, and the negative controls of §5 prove the build
   aborts. Replay pointers in §7.
2. R2 (`dumpsys wifi` parse drift) — the repo now contains no captured
   dumpsys-wifi sample; the spec §5 R2 structural lint idea (compare against a
   known-good capture) should be filed when Hera captures one on device
   (pre-flash baseline already exists in `~/projects/diagnostics/2026-12-15/morning-072109`).
3. Note the recorded prefix-match semantics of the in-range gate (§6.2) when
   validating §6.3's no-storm audit.

## Short summary (reply body)

Files changed: `build/q5-wifi-rejoin.sh` (new, 195 lines, verbatim §4.1),
`build/q5-wifi-rejoin.rc` (new, 22 lines, verbatim §4.2),
`build/apply_system_defaults.py` (+83 lines: 2 put() tuples + §5.1 gates),
`tests/test_wifi_rejoin.py` (new, 342 lines). Four commits on local branch
`m7-wifi-rejoin`, not pushed. Tests: new harness PASS (17 cases incl. exact
bounds trace + negative controls) and all runnable repo suites PASS
(startup-recovery, install-modes 7/7, wifi-mac d47+legacy, kpd G1–G6, touch,
media-memory, D22 host tests); `test_wifi_reconnect.py` is device-only.
Build: §5.2 NOT RUN — stopped on the first missing input with the exact error
`FileNotFoundError: … 'out/recorder'`; all nine §5.2 inputs (incl. the pinned
`0b5769d4…` donor) are absent on this machine; nothing substituted or
relaxed; no v1.0.4 artifacts exist. The §5.1 gate code was exercised on a
scratch ext4 donor copy (all gates green; two negative controls fire; one
gate-6 defect found and fixed). Open items: Hera runs the release build +
device gates; Karen to replay via §7 pointers.

*(End of report — implementation faithful to spec §4/§5 modulo the documented
§6 items.)*

*(End of report — implementation faithful to spec §4/§5 modulo the documented
§6 items.)*

## 9. Continuation — m7 system DELTA resumed (TASK3 continuation): parser fix, T2 SettingsProvider carry-over, device-partition acceptance

This section records the resumed work after the TASK3 run was interrupted by an
external signal (nothing was lost; both interrupted files were still consistent).
Earlier sections 1–8 are unchanged. Branch `m7-wifi-rejoin`, not pushed.

### 9.1 What changed

1. **STEP 1 — parser-regression test finished** (commit `813d42b`):
   `path_extents` hardened (range and single-block extents `(0-2):33304-33306`
   / `(0):14943`, `ET`-flagged and multi-extent lines, plus the legacy
   indirect-mapped resize inode whose `stat <7>` has no EXTENTS section) and
   test 6/6 added to `tests/test_delta_wifi_rejoin.py`. The logical/physical
   span of every extent line is cross-asserted while parsing.
2. **STEP 2 — the T2 SettingsProvider carry-over** (commit `aea07c7`): the
   device's system partition differs from the official v1.0.1 image in exactly
   one deliberate file: `/priv-app/SettingsProvider/SettingsProvider.apk` was
   replaced by the m5 T2-patched APK (`def_wifi_sleep_policy=0`; sha
   `c6fc0cc472bba80ce06752fb22bab060d487a3ff1d4f0adf15a76d0c3ece6bab`, the
   recorded m5 T2 output in `.specs/karen-m5-report.md`) and has run on the
   device for weeks. A v1.0.4 built from the official v1.0.1 base alone would
   silently revert it. The delta now re-installs exactly that pinned APK
   (`out/m5-settingsprovider/SettingsProvider-t2.apk` + `.sha256` sidecar):
   - the input APK's sha256 is asserted against the m5 record BEFORE any write
     (with the builder's donor ARSC pre-check: `def_wifi_sleep_policy` reads
     `integer == 0`; a wrong/missing/unsigned APK aborts);
   - installed via the builder's own `--settingsprovider` code path
     (`ImageEditor.put()`: rm + write, selinux label, content sha readback,
     `changes` record — no invented mechanism);
   - mode/uid/gid re-set from the REPLACED file's entry (the stock APK in the
     v1.0.1 base is `0644 0:2000`; `put()` alone would leave 0:0) with a
     readback assert;
   - allowed-difference policy: the path is allowed-changed (content only,
     metadata layout fixed); its parent may rewrite its entry;
   - `system-build.json` records the APK under the same key the builder's
     `--settingsprovider` run records: `"/priv-app/SettingsProvider/
     SettingsProvider.apk": "c6fc0cc4…"` (path → sha, builder format);
   - tests extended: policy accepts only the expected set (and rejects a
     content-identical APK / drifted owner), pin-abort paths (wrong sha via
     the real CLI with no output created, unsigned donor, missing file).
3. **STEP 3/4 — acceptance tool + rebuild** (commit `70d10da`):
   `build/85_device_partition_compare.py` runs the decisive device-vs-delta
   comparison (below). The delta was then REBUILT with all changes
   (`out/m7/system.img` + `system.img.sha256` + `system-build.json`, output
   sha updated).

### 9.2 Build commands and final hashes

- Build: `python3 build/84_system_delta_wifi_rejoin.py --input
  out/release-v1.0.1/bundle/system.img --out out/m7/system.img`
  → `MINIMAL DELTA CONFIRMED` (`out/m7/system-delta-comparison.txt`).
- Acceptance: `python3 build/85_device_partition_compare.py` (defaults)
  → `DEVICE MATCH CONFIRMED` (`out/m7/device-vs-delta-comparison.txt`).
- Input pin: v1.0.1 bundle `system.img` sha
  `ffaad0d25827287a52aab79853ef373c20d427d539494cebc47f4c1d5b14bbe8`.
- Output pin: `out/m7/system.img` sha
  `b96b2a6e0c0e650d8ac92979b2c57022fcaff6b1babf2b86badd0acd56fe2725`
  (761,761,792 bytes; also in `out/m7/system.img.sha256` and
  `system-build.json`'s `output_sha256`).

### 9.3 Comparison verdict 1 — base vs delta (`out/m7/system-delta-comparison.txt`)

`MINIMAL DELTA CONFIRMED`. Identical paths 2136; differing/added/removed 5:
`/build.prop` and `/etc/q5-release.json` (stamped 1.0.4 → shas
`1a8e631f…` / `76faca3f…`), the two m7 files (added, §5 shas), and
`/priv-app/SettingsProvider/SettingsProvider.apk`
(stock `803f2b66…`, 287,212 B, `644 0:2000` → T2 `c6fc0cc4…`, 285,345 B,
same `644 0:2000` layout; label identical `u:object_r:system_file:s0`).
All 87 differing 4 KiB blocks accounted for (bookkeeping + the allowed
files' data). No other path differs.

### 9.4 Comparison verdict 2 — the decisive acceptance (`out/m7/device-vs-delta-comparison.txt`)

Input: `~/.hermes/cache/scratch/q5-precheck/device-system-full.bin`
(raw device system partition, 859,832,320 B, sha `3d48d95b…19c720c`,
read-only). The bytes were copied to scratch; the COPY settled with the
builder's `e2fsck -f -y` pass (journal replay, log also at
`out/m7/device-copy.fsck.txt`; settled-file sha
`dcdd5729f0cb1e9302ae8938bea2f92ff357d72cf44819296c9734b8679ee86c`); the
settled copy's file-system region (first 761,761,792 B) compared against the
rebuilt delta with the delta build's own machinery (per-directory walk +
content sha256 + selinux xattrs + 4 KiB block classification, all read-only
debugfs).

`DEVICE MATCH CONFIRMED`. Identical paths 2135 (metadata AND mtime);
differing/added/removed 6 — exactly the pass-condition set:
- `/build.prop`, `/etc/q5-release.json` — the 1.0.4 stamps (device side still
  1.0.1: shas `302fee9e…` / `02b3c2b0…`);
- `/etc/q5-wifi-rejoin.sh`, `/etc/init/q5-wifi-rejoin.rc` — added m7 files;
- `/priv-app/SettingsProvider` — the apk's parent (mtime only);
- `/priv-app/SettingsProvider/SettingsProvider.apk` — **content sha256 and
  metadata identical on both sides** (`c6fc0cc4…`, 285,345 B, `644 0:2000`,
  same label); only its mtime differs (each side installed it at its own
  time).
All 175 differing 4 KiB blocks accounted for (fs bookkeeping incl. the
replayed journal 164376-164392, plus the allowed files' data). No other path
differs; nothing was adjusted to make this pass.

### 9.5 Tests — commands and results

- `python3 tests/test_delta_wifi_rejoin.py` → 7/7 PASS (input/wrong-base
  aborts, gate-1 tamper, allowed-difference policy incl. the replaced APK +
  parent, release-stamp path, put() golden sequence, extent parsing, T2
  SettingsProvider pin incl. real-pinned-file verification + doctored-CLI
  abort with no output).
- `python3 tests/test_wifi_rejoin.py` → PASS (unchanged §3.2 suite).

### 9.6 Deviations / implementation notes

- The delta route (commit `64f2f07`) remains in place instead of the §5.2
  nine-input full build (machine limitation, section 4 above).
- `build/85_device_partition_compare.py` is a NEW committed tool (no other
  change): the decisive acceptance must be replayable. It defaults to the
  q5-precheck partition path and the rebuilt delta; both are overridable via
  CLI. It found and I fixed, during the run, one bug of its own: the first
  truncation used `shutil.copyfileobj(s, t, FS_BYTES)` (buffer size, not a
  byte cap); now an explicit byte-capped loop.
- The full builder's `--settingsprovider` path (when a §5.2 v1.0.4 build ever
  runs on the nine-input machine) currently relies on `put()` alone, which
  leaves gid 0 at that path — the device carries gid 2000. NOT changed here
  (Bob's instruction covered the delta only); see open items.
- `path_extents` of 84 gained the logical/physical span assert and the
  legacy-indirect fallback during the resumed session; the interrupted
  parser-regression test was finished and cleaned (the draft's tautological
  asserts were replaced by real in-range and disjointness checks).

### 9.7 Open items for Karen and Hera

For **Karen** (replay pointers):
1. Tests: the two commands of §9.5 (host-only; no device, no image needed).
2. Build verdict: `out/m7/system-delta-comparison.txt`; acceptance verdict:
   `out/m7/device-vs-delta-comparison.txt` (+ `out/m7/device-copy.fsck.txt`).
   The device-partition input is OUT-OF-REPO: it must be the same raw copy
   (sha `3d48d95b…19c720c`) for an identical verdict; `build/85` asserts the
   size (859,832,320 B) and reads it read-only via a scratch copy only.
3. Confirm the manifest format of the SettingsProvider entry (§9.1) matches
   the builder's `--settingsprovider` record semantics (§5.4 item 5 of
   `.specs/bob-m5-power-audio-spec.md`).

For **Hera** (next steps; earlier §8 items stay valid):
1. Shipment route for the delta (out/m7/system.img + the d47 boot image,
   `96e0418e…`, unchanged from m6): decide/install via the established TWRP
   image-install path — the delta is a complete system partition image, NOT
   a flashable zip; package step `build/90_package.sh` does not know this
   artifact yet.
2. If/when the §5.2 nine-input v1.0.4 build runs, align the full builder's
   `--settingsprovider` metadata with this delta (gid 2000 at
   `/priv-app/SettingsProvider/SettingsProvider.apk`, cf. §9.6) or ship THIS
   delta image as v1.0.4's system — do not ship both cuts unaligned.
3. §8 items 2–3 (O2 probe, R2 dumpsys capture) still pending; §6.1–6.6 device
   gates unchanged after this acceptance (the on-device Wi-Fi behavior is
   unchanged by the carry-over: the APK is byte-identical to what runs now).
