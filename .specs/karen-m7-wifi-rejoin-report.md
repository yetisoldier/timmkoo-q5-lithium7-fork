# Karen validation report — m7: automatic Wi-Fi rejoin (release v1.0.4)

> Validator: Karen. Date: 2026-12-15. Worktree: detached at `81be943` (branch
> `m7-wifi-rejoin`), read-only — no source, test, build or spec file changed
> (`git status` clean at end of run; all scratch under the worktree's gitignored
> `.karen/`). No adb, no device contact, no image mounting, no flashing.
> Inputs: Hera's brief, Bob's m7 spec (§3/§4/§5/§7 binding), Forge's m7 report
> (§1–9), `git diff main..m7-wifi-rejoin`, the build artifacts in
> `out/m7/` (read-only), the pinned `out/m5-settingsprovider/SettingsProvider-t2.apk`,
> and the private device evidence (read-only; no identifier copied into this
> report — the owner's networks are "the home network" and "the second network").
> Method: line-by-line spec-vs-artifact review; independent replay of every
> §5.1 static gate; both test suites executed plus mutation testing (prove-red);
> verbatim replay of gate 6 against the real v1.0.1 release manifest; read-only
> `debugfs` dumps from `out/m7/system.img`; independent re-run of
> `build/85_device_partition_compare.py` from a privately-settled copy of the
> device partition; systematic privacy grep of the whole m7 diff and the
> spec/report files.

## Verdict table

| # | Question | Verdict | Key evidence |
|---|----------|---------|--------------|
| 1 | `q5-wifi-rejoin.sh` matches spec §4.1 + §3.2 order; V1–V5; bounds; defer; kill-switch; fail-closed; tab-prefix weak spot | **PASS** (weak spot: consequence stays in bounds — Low/Info) | byte-identical to §4.1 (sha `7b58d47c…`); full command trace; gates 2–5 replayed green; test verb audit; prefix-match demo |
| 2 | `q5-wifi-rejoin.rc` matches §4.2; restart-loop / no-daemon risk | **PASS** | byte-identical to §4.2; same shape as proven `q5-wifi-retry`; `oneshot`+`disabled`, no `restart`; distinct service name |
| 3 | `apply_system_defaults.py` m7 change behaviour-preserving; gate 6 correct; nothing else changed | **WARN** | two `put()` installs + gates present; refactor verified behaviour-equivalent; **gate 6 allowlist carries the recorder at `/priv-app/…` while the real v1.0.1 manifest (and the builder itself) uses `/app/Q5AudioRecorder/…` → verbatim replay aborts with 8 stray paths: every future §5.2 full build would fail-closed at gate 6 (delta route unaffected)** |
| 4 | Tests run; exact output; prove-red via mutation | **PASS** | both suites green (exact output in §4); `min_gap=30` mutation → bounds case red `[75,105,135,765,795,825]`; `framework_enabled`→`true` mutation → `framework_permanent` red `[75,145]`; real tree untouched |
| 5 | Delta (84): pin-before-write; policy not widenable; builder's stamp path; both comparisons justified; image contents; ownership | **PASS** (one Info: `kernel_profile` stamp stale vs d47) | code order verified + test 1/4/7; policy = constants-derived frozensets; `write_release_stamps` reused verbatim; all IN/OUT entries read in both reports; block accounting 87/175 both add up; `debugfs` dumps: build.prop exactly 3 lines 1.0.1→1.0.4, q5-release.json v1.0.4, no private identifier; 0:2000 preservation correct for this release |
| 6 | `85_device_partition_compare.py` false-green risk; re-run verdict | **WARN** (verdict itself: **DEVICE MATCH CONFIRMED**, independently reproduced) | compares type/mode/uid/gid/nlink/size/mtime + content sha256 per path; fails closed on unparseable/unreadable entries; no silent skip of files/dirs; **holes: symlink targets (all 221 are fast symlinks → in-inode → bucketed as bookkeeping), device-node rdev, xattrs outside the 5 allowed paths**; my re-run from my own settled copy: identical 2135/6 paths, identical 175-block classification |
| 7 | Battery / behaviour risk (§7.4) | **PASS** | no wakelock/wake source/RTC anywhere; loop freezes in suspend; piggybacks on existing wakes; bounds strictly tighter than the framework's 6/240 s and never compound; V2 honors both disable engines; lost-IP feedback self-limiting; §7.4's "≤3 RPCs" wording undercounts the disconnected tick (Info) |
| 8 | Privacy grep + release-hygiene checklist | **PASS** on privacy (notes inside); docs items listed as checklist, not code failures | no owner SSID/BSSID/IP/router-network-name anywhere in diff/spec/report; synthetic test MACs only; stable-MAC citation pre-existing m6 record; one new absolute personal default path in `build/85` (repo convention already publishes the account name); missing: v1.0.4 release notes, README/docs rejoin claim, BUILDING.md delta route, `manifests/release-v1.0.4.json` (v1.0.3's also still missing), flashable-zip packaging for the delta |

Overall: **WARN** — no Critical or High defect in the shipped-artifact path; one
Medium latent defect (gate 6, full-build route only); tool-hardening and
release-documentation conditions listed in §9.

---

## 1. `build/q5-wifi-rejoin.sh` vs spec §4.1 and §3.2 — PASS

**Byte identity (Forge's claim reproduced).** Extracted the fenced §4.1 block
from the spec and diffed: identical (`diff -u` empty). sha256
`7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a` — matches
Forge §1. `bash -n` clean. The in-image copy carries the same sha (delta
comparison line: `OUT file 644 0:0 1 6962 7b58d47c… /etc/q5-wifi-rejoin.sh`).

**Every command the script can run on the device** (exhaustive token inventory
of the comment-stripped body): `log`, `getprop`, `wpa_cli` (verbs: `status`,
`wps_get_status`, `list_networks`, `get_network key_mgmt|scan_ssid`,
`enable_network`, `scan_results`, `reconnect`), `dumpsys wifi`, `date +%s`,
`sleep`, `grep`, `cut`, `printf`, `wc`, `tail`, `mv`, `tr`, shell builtins
(`read`, `case`, `while`, `set -eu`, `echo` inside `$(…)`). No `/sys`, `/proc`,
`svc`, `am`, `pm`, `settings`, `cmd`, `ip`, `ifconfig`, `ioctl`, no wake-lock
path, no alarm/RTC registration. All constructs are inside §5.1 gate 2's
allowed device-shell set.

**V1 (no credential-mutating command).** No `save_config`, `select_network`,
`set_network`, `disable_network`, `remove_network`, `sta_autoconnect` anywhere
in the executable body — verified three ways: my line-by-line read, an
independent replay of gate 3's patterns on the comment-stripped body (all
absent; `enable_network` and `reconnect` present as required), and the test
harness's per-case verb audit (`tests/test_wifi_rejoin.py` records every
`wpa_cli` invocation and rejects any verb outside the seven-word contract).
The forbidden tokens appear exactly once each — in the contract header
comment, which §4.1 makes part of the artifact; Forge's §6.1 deviation
(negative lints on comment-stripped text) is the only self-consistent reading
and I confirm the tokens never occur in the body.

**V2 (framework-disable honored).** The drift loop collects only ids whose
daemon flags contain `DISABLED` but not `TEMP-DISABLED`; each is re-enabled
only if `framework_enabled` returns 0, which requires the id's
`NetworkSelectionStatus` line to read exactly `NETWORK_SELECTION_ENABLED`
(`${line##*NETWORK_SELECTION_}` must equal `ENABLED` — `TEMPORARILY_DISABLED`
and `PERMANENTLY_DISABLED` both fail the equality). The eligible set excludes
any flags containing `DISABLED` (which also covers `TEMP-DISABLED`), so a
framework-disabled network is neither re-enabled nor reachable by the
`reconnect` order. I verified the parser's shape assumption against the real
device dump: every `NetworkSelectionStatus` line is immediately preceded by
its `ID: … SSID: …` line (4/4 in the snapshot), and a missing/mis-ordered block
leaves `cur` empty → no match → skip (fail-closed).

**V3/V4/V5.** No wake lock (see §7). `STA_AUTOCONNECT` never touched (grep:
absent from the body). While `wpa_state != DISCONNECTED` the only commands are
`status` reads (the `connected` test case asserts the command stream is
nothing but `wpa_cli status`); the 30 s post-order outcome watch also issues
only `status` reads.

**§3.2 per-tick order.** The script executes exactly: state gate → WPS guard
(`PBC Status: Active` → skip tick) → cooldown check → enumerate → drift repair
(one `dumpsys wifi` per tick, only when drift exists; re-enumerate after) →
eligibility (`key_mgmt` excludes EAP/IEEE8021X/WPS) → in-range gate
(`scan_results` + `scan_ssid`) → bounds → one `reconnect` → outcome watch.
The golden-case command-order assertion in the test matches this exactly.

**Bounds.** `min_gap=60` (order only if ≥60 s since the last recorded order),
`win=240`/`win_max=3` (rolling window persisted in
`/data/misc/wifi/q5-wifi-rejoin.state`, one epoch line per order, pruned each
tick), `backoff=600` after 3 consecutive non-completing orders (in-memory
`fail_streak`, reset on any observed `COMPLETED`), `defer=75` (15×5 s startup
deferral to the v1.0.1 helper, exits if the supplicant stops mid-defer),
`tick=20`. All six constants present exactly once (gate 4 replay). The
`bounds` test case asserts the exact order trace `[75, 145, 215, 845]` and
the ≥600 s resumption gap; the relational bounds are asserted independently
for every case. Two observations, both inside spec bounds: (a) the persisted
window is not cleared on `COMPLETED` — only `fail_streak` is; the residual
window entries can only make the helper *slower* (conservative), never more
aggressive; (b) the cooldown check sits before the drift repair, so during a
600 s back-off the helper also pauses daemon-disable repair — a conservative
reading of §3.2.6 whose cost is rejoin latency, not safety.

**Fail-closed exits (each verified in code and by a dedicated test case).**
supplicant unreachable → empty state → sleep; `dumpsys` failure → `wcfg`
empty → `framework_enabled` returns 1 → no enables (`dumpsys_fail` case);
missing parse block → skip id (`parse_missing`); `[TEMP-DISABLED]` never
enabled nor eligible (`temp_excluded`); enterprise/WPS `key_mgmt` excluded
before `scan_results` (`enterprise`, `wps_auth`); out-of-range populated BSS
cache → no order (`out_of_range`); WPS PBC active → tick skipped
(`wps_active`); kill-switch file → clean exit 0 (`kill_switch`); supplicant
down at start → zero commands (`down_at_start`). One spec-accepted fail-open:
an empty `scan_results` (including a failed one) is treated as in-range —
§4.1's own comment documents this and the order bounds cap it.

**Tab-prefix SSID match (the recorded weak spot) — consequence stays inside
the spec's bounds; not a defect.** `in_range` matches with
`grep -F "<TAB>$ssid"` over `scan_results` — a fixed-string *substring* search.
Demonstrated on the host: a cached SSID `Net-A-Extended` matches a search for
`Net-A` (and a purely numeric saved SSID could match the frequency column).
Consequence: the helper may issue a reconnect order when the exact SSID is
absent but a longer SSID sharing its prefix is visible. Why this stays in
bounds: (1) it can only cause *extra orders*, never extra enables (enables are
separately gated by `framework_enabled`) and never orders while connected
(V5); (2) every order is still capped by 1/60 s, 3/240 s and the 600 s
back-off — the same envelope the framework itself allows (6 attempts/240 s);
(3) a failed order costs one supplicant association attempt that finds no
match and aborts. The code is §4.1-verbatim (the spec's own normative
artifact), Forge recorded it (§6.2) and correctly kept it identical. Residual
note for Hera: the §6.3 no-storm audit ("zero RECONNECT lines with both APs
off") can legitimately show bounded orders if a *neighbor* AP's SSID happens
to have a saved SSID as a tab-prefix — that is not a bounds violation and
should not trigger the §6.5 revert criteria (which key on >3 orders/240 s).

## 2. `build/q5-wifi-rejoin.rc` vs spec §4.2 — PASS

Byte-identical to the spec's §4.2 fenced block (diff empty; sha
`8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c`, matching
Forge §1 and the in-image copy). Service name `q5-wifi-rejoin` (no collision
with the existing `q5-wifi-retry`), `class main`, `user root`,
`group root system wifi`, `seclabel u:r:su:s0`, `disabled`, `oneshot`, and
the four property triggers — all asserted by the test's init-file checks and
my gate-5 replay (each exactly once; no `restart` directive).

**Restart-loop analysis.** `oneshot` + `disabled` means init never
auto-restarts the service and never starts it at boot; the only starts come
from `init.svc.{wpa,p2p}_supplicant=running` transitions, and each
`…=stopped` transition stops it. A service exit does not re-emit a
supplicant property, so no self-sustained loop exists; a supplicant flap
produces at most one start per externally-driven transition. If a stop and
start race briefly overlaps two instances, the persisted state-file bounds
(1/60 s, 3/240 s shared via `/data/misc/wifi/q5-wifi-rejoin.state`) cap the
aggregate order rate, and `enable_network` is idempotent — the spec's §7.2
mid-restart edge case is covered by construction.

**Start without the station-mode daemon.** The triggers fire on *either*
supplicant being `running`. If only the non-station daemon were up,
`wpa_cli -i wlan0 status` fails → state is empty → the loop sleeps without
issuing anything but failed `status` reads (fail-closed, negligible cost). On
this ROM the station daemon is `wpa_supplicant` (brief A8), and the dual
trigger mirrors the `q5-wifi-retry` service proven since v1.0.1. The exec path
`/system/etc/q5-wifi-rejoin.sh` resolves to the image's `/etc/` install path
(same convention as the existing `q5-wifi-address.rc`, in place since v1.0.1).

---

## 3. `build/apply_system_defaults.py` m7 change — WARN (one latent gate-6 defect, full-build route only)

**What changed.** The file grew 254 → 421 lines. Beyond §4.3's two `put()`
tuples (`M7_INSTALL`, appended to the existing wifi-script loop) and the §5.1
gate block (`run_m7_gates`, inserted immediately after that loop, before the
ARSC guard and `--settingsprovider`), commit `64f2f07` also restructured the
builder so `build/84` can reuse its primitives verbatim: the old `main()`
closures became the module-level `ImageEditor` class, and
`extract_pinned_firmware`, `assert_voice_capable_off`, `write_release_stamps`,
`fsck_repair_and_verify`, `write_manifest` were extracted. So "nothing outside
those additions changed" is true at *behavior* level, not at text level — the
refactor is the delta route's single-source-of-truth mechanism.

**Behaviour preservation (verified operation-by-operation against
`git show main:build/apply_system_defaults.py`).** Same argparse asserts, same
`shutil.copyfile`, same operation order (firmware pins → M4U → app removals →
8 puts → rild → wifi scripts **+ the two m7 puts** → **m7 gates** → ARSC guard
→ settingsprovider → media libs → codec files → signin → FM/recorder →
permissions prune → build.prop normalize → release stamps → build.prop put →
final firmware re-check), same `ImageEditor` command sequences (the golden
`put()` sequence is asserted by delta test 5), same e2fsck repair+verify,
same manifest content and serialization. Two deltas, both safe: (a) the final
firmware re-check now re-asserts **both** the audio HAL and the Wi-Fi
firmware (the old code re-asserted only the HAL) — a strictness increase that
can only abort a build whose firmware changed mid-build; (b) the manifest is
written by `write_manifest` with identical keys/values and the same default
path. Gate 6's `4b56472` fix is present: `allowed = m6_established |
set(m7_sources)` plus the `set(m7_sources) <= editor.changes.keys()` assert.

**The defect (Medium, latent, fail-closed): gate 6's allowlist mis-enumerates
the recorder.** The builder installs the recorder at
`/app/Q5AudioRecorder/Q5AudioRecorder.apk` with its native libs under
`/app/Q5AudioRecorder/lib/arm/` (both old and new `main()`), and the official
v1.0.1 release manifest (`out/release-v1.0.1/bundle/system-build.json`)
records exactly those paths. But gate 6's `m6_established` set contains
`/priv-app/Q5AudioRecorder/Q5AudioRecorder.apk` and the lib/arm exemption is
prefixed `/priv-app/Q5AudioRecorder/lib/arm/`. I replayed gate 6's exact code
(text-extracted from `run_m7_gates`) against the **real** v1.0.1 changes map
plus the two m7 paths — the assert fires:

```
m7 gate 6: path outside the m6-established set:
['/app/Q5AudioRecorder/Q5AudioRecorder.apk',
 '/app/Q5AudioRecorder/lib/arm/liblame.so',
 '/app/Q5AudioRecorder/lib/arm/liblamejni.so',
 '/app/Q5AudioRecorder/lib/arm/libogg.so',
 '/app/Q5AudioRecorder/lib/arm/libopus.so',
 '/app/Q5AudioRecorder/lib/arm/libopusjni.so',
 '/app/Q5AudioRecorder/lib/arm/libvorbis.so',
 '/app/Q5AudioRecorder/lib/arm/libvorbisjni.so']
```

So the first official §5.2 nine-input build would abort at gate 6 (fail-closed:
no image is produced; the same defect class Forge's own `4b56472` fix
addressed for the m7 paths, but on the m6 side of the allowlist). Why nobody
caught it: Forge's scratch harness installed only the five wifi files, so the
changes map at gate time contained only allowed paths; the §5.2 build never
ran (nine inputs missing, Forge §4). **The v1.0.4 delta route is unaffected**:
at gate time the delta's `editor.changes` holds only the four delta-written
paths (`/etc/q5-wifi-rejoin.sh`, `/etc/init/q5-wifi-rejoin.rc`, `/build.prop`,
`/etc/q5-release.json`) — all allowed; the full v1.0.1 changes map is merged
into the manifest only *after* the gates (84 lines 640–644). I verified both
statements by replaying gate 6 against the delta's actual manifest changes map
(it aborts — confirming the manifest carries the recorder paths) and against
the delta's gate-time `editor.changes` (it passes).

**Recommendation.** Before any §5.2 full build: correct `m6_established` to
`/app/Q5AudioRecorder/Q5AudioRecorder.apk` and the exemption prefix to
`/app/Q5AudioRecorder/lib/arm/` (one-line each), and add a regression test
that replays gate 6 against the pinned v1.0.1 release manifest. Not needed
for the v1.0.4 delta shipment.

## 4. Tests — PASS (both suites green; proven able to go red)

Exact commands and output (run in the worktree, `env -u PYTHONPATH`):

```
$ env -u PYTHONPATH python3 tests/test_wifi_rejoin.py
PASS: rejoin §3.2 order, fail-closed drift/parse/enterprise/WPS/out-of-range, bounds 1/60 s + 3/240 s + 600 s back-off, [TEMP-DISABLED] and framework gates, empty-cache/hidden eligibility, kill switch, quiet while connected, init file shape, count-only logging
(exit 0)

$ env -u PYTHONPATH python3 tests/test_delta_wifi_rejoin.py
1/7 input-sha-mismatch abort + wrong-base abort ... PASS
2/7 tampered result fails real gate 1 ... PASS
3/7 allowed-difference policy (extra/change/removal/shrink/lost+found/Replaced APK) ... PASS
4/7 release-stamp code path + duplicate/missing-key aborts ... PASS
5/7 put() golden debugfs command sequence ... PASS
6/7 path_extents parsing (single-block/range/journal/legacy-indirect) ... PASS
7/7 T2 SettingsProvider pin (m5 carry-over): aborts + pinned file verifies ... PASS
PASS: delta-script aborts (input pin, wrong base, tampered image/gates, T2 SettingsProvider pin), allowed-difference policy, builder release-stamp code path, builder put() golden sequence, extent parsing
(exit 0)
```

**Prove-red (mutation testing, scratch copies under `.karen/` only; the real
tree was never modified — `git status` clean before and after).** The harness
runs the *real* helper (it resolves `build/q5-wifi-rejoin.sh` relative to the
test file), so each mutation was planted in a scratch copy of the tree:

- Mutation A — `min_gap=60` → `min_gap=30` in the helper:
  `AssertionError: ('bounds', [75, 105, 135, 765, 795, 825])`, exit 1. The
  rolling-bound assertions (exact trace + per-pair ≥60 s + ≤3 per 240 s)
  caught the lowered bound; the mutated trace shows the 30 s cadence and the
  back-off cycling exactly as the defect would behave on-device.
- Mutation B — `if framework_enabled "$id"; then` → `if true; then` (skip the
  framework-enabled gate): `AssertionError: ('framework_permanent', [75, 145])`,
  exit 1. With the gate skipped the helper enables a
  framework-PERMANENTLY-disabled network and orders reconnects; the expected
  empty orders/enables for `framework_permanent` fail the case (the enables
  assertion would fail it too).

Both mutations were caught by the *specific* assertions that guard the
mutated behavior — the tests are not decorative. Restoration: nothing to
restore in the real tree (mutations exist only in `.karen/mutA/`, `.karen/mutB/`).

---

## 5. The delta (`build/84_system_delta_wifi_rejoin.py`) and the image — PASS (one Info)

**Input pin before any write.** Verified order in `main()`: bundle metadata
asserts (release_version == 1.0.1, manifest/builder pin agreement, firmware
pins) → `sha(a.input)` asserted equal to the v1.0.1 `output_sha256`
(`ffaad0d2…`, line 530–534) → `assert_settings_provider_pin` (pinned T2 sha
`c6fc0cc4…` + the builder's ARSC `def_wifi_sleep_policy=0` reader, line 538)
→ structural preconditions (m7 files absent; stamped paths and every v1.0.1
changes entry present; the replaced APK's entry exists) → only then
`shutil.copyfile` to the output (line 562), with `assert not a.out.exists()`
before it. Delta test 1 proves the mismatch aborts with **no output created**;
delta test 7 proves the doctored-APK abort likewise. My own replay of the
delta's changes-map merge confirms the manifest only records paths in
`ALLOWED_CHANGED` beyond the v1.0.1 set.

**Allowed-difference policy cannot be widened by a gate failure.**
`ALLOWED_CHANGED`, `PARENT_DIRS` and `LOST_FOUND` are module-level frozensets
derived solely from `M7_INSTALL`, `RELEASE_STAMPED_PATHS` and
`SETTINGS_PROVIDER_REMOTE` (asserted by delta test 3's last two checks); they
are not CLI-parameterizable and no gate code writes them. `run_m7_gates`
runs on the result (line 572) and any failure raises → the build aborts
before the comparison, the manifest and the verdict are produced (the partial
output is refused by the next run's `assert not a.out.exists()`). The policy
evaluation itself (`evaluate_entries`) rejects everything outside the
enumerated set — proven by test 3's negative cases (extra file, unexpected
modification, removal, shrinking parent, unstamped metadata, content-identical
APK, drifted owner).

**Release stamps via the builder's own code path.** 84 imports
`write_release_stamps` from `apply_system_defaults` and calls it on the
extracted `/build.prop` (line 568) — the identical function the full
builder's `main()` calls for `--release-version` — then `put()`s both files.
Delta test 4 verifies the stamp content (four build.prop keys, each asserted
to occur exactly once; the 7-field q5-release.json; duplicate/missing-key
aborts).

**Both comparisons' verdicts are justified by their own data** (I read every
non-identical entry, not just the verdict lines):

- `out/m7/system-delta-comparison.txt` — `MINIMAL DELTA CONFIRMED`: 2136
  identical paths; exactly 5 differing: `/build.prop`
  (`302fee9e…` → `1a8e631f…`, same 10897 B, `644 0:0`),
  `/etc/q5-release.json` (`02b3c2b0…` → `76faca3f…`, same 219 B),
  `/etc/q5-wifi-rejoin.sh` (added, 6962 B, `7b58d47c…` — equals the `build/`
  source), `/etc/init/q5-wifi-rejoin.rc` (added, 643 B, `8deab615…` — equals
  the source), `/priv-app/SettingsProvider/SettingsProvider.apk`
  (stock `803f2b66…` 287,212 B → T2 `c6fc0cc4…` 285,345 B, both `644 0:2000`).
  Block accounting: 2 + 3 + 4 + 78 = 87 differing 4 KiB blocks, all assigned
  (superblock/GDT, bitmaps, inode tables, allowed-file data); no
  "differing block outside the allowed set" violation. All five selinux
  labels `u:object_r:system_file:s0`, identical where required.
- `out/m7/device-vs-delta-comparison.txt` — `DEVICE MATCH CONFIRMED`: 2135
  identical paths **including mtime**; exactly 6 differing: the two stamps
  (device still 1.0.1), the two added m7 files, the SettingsProvider parent
  directory (mtime only — the device's real install updated it; debugfs writes
  do not update parent mtimes, which is why the base-vs-delta report shows the
  parents identical), and the APK itself — **content sha256 identical on both
  sides** (`c6fc0cc4…`, 285,345 B, `644 0:2000`, same label), mtime free by
  policy. Block accounting: 2 + 4 + 6 + 17 + 146 = 175, all assigned,
  including the replayed journal (164376–164392) and both sides' APK data
  regions (the same content legitimately lives at different physical blocks
  on the device vs the delta). Nothing was adjusted to make this pass — the
  policy is constants-derived and the tool exits non-zero on any violation.

**Image contents (read-only `debugfs` on `out/m7/system.img`).**
`/etc/q5-release.json` dumps as:

```json
{
  "name": "Lithium 7 for Q5 Gen 7 (Q5 Mint)",
  "version": "1.0.4",
  "source_ref": "v1.0.4",
  "hardware": "Mint-style MT6582, 480x800, single front Home circle",
  "android": "7.1.2",
  "kernel_profile": "D43-R4"
}
```

(sha `76faca3f…`, matching the comparison report.) The exact change to
`/build.prop` (diffed against the v1.0.1 base image's copy) is three lines:

```
ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.1  ->  …v1.0.4
ro.build.version.incremental=q5gen7.1.0.1     ->  q5gen7.1.0.4
ro.modversion=Q5 Gen 7 Lithium 7 v1.0.1       ->  …v1.0.4
```

(`ro.product.model=Q5 Gen 7` is stamped to its existing value — no visible
diff; output sha `1a8e631f…` matches the report.) **Release identity is sane
for v1.0.4** with one informational caveat: `kernel_profile` still reads
`D43-R4`, the value the v1.0.1 builder wrote, while v1.0.4 pairs with the d47
boot image (stable MAC, unchanged from m6/v1.0.3). This is a pre-existing
stamp constant (the m6 release was boot-only, so the system-image json was
never updated; the m6 Karen report already flagged the surrounding
D43-R4-stale documentation), not an m7 regression — the spec's §4.3 forbids
touching the stamp code beyond the release version. Recommend a
release-notes line and a stamp-constant update in the next system-image
cycle. **No private identifier appears in either file** (checked for SSIDs,
MACs, IPs, account names: none).

**Ownership question (Forge §9.6).** The delta re-sets the replaced APK's
mode/uid/gid from the base's own directory entry (`0644 0:2000`) after
`put()` and asserts the readback (84 lines 581–590); the device carries
`0:2000` and the device-vs-delta comparison proves metadata identity. The
full builder's `--settingsprovider` path relies on `put()` alone, which
labels `0:0`. **The delta's choice is the correct one for this release**: it
makes the flash's device-visible effect exactly the intended content swap
(the device has run this APK at `0:2000` since m5), and it is what makes the
decisive acceptance pass. The full builder's path is the misaligned one
(an m5-spec-inherited behavior — §5.4 item 1 said only "put() it … as
existing put() does"); it must be aligned (gid 2000 at that path) before any
future §5.2 build, exactly as Forge's §9.7 item 2 states — do not ship both
cuts unaligned.

## 6. `build/85_device_partition_compare.py` — WARN (tool holes; my re-run: DEVICE MATCH CONFIRMED)

**What it compares.** Every path in either image (per-directory `debugfs ls
-l` walk) with type, mode, uid/gid, nlink, size, mtime, plus content sha256
for every regular file (one batched read-only dump per image), plus
`security.selinux` for the allowed paths, plus a 4 KiB byte-level block
classification against the filesystem geometry. For untouched paths the
comparison is FULL identity including mtime.

**Fail-closed behavior.** Unparseable non-blank `ls -l` lines → `SystemExit`
(walk aborts); missing batch-dump outputs → assert; `debugfs` hard stderr →
assert (`clean_stdout`); `stat` failures in extent parsing → the same assert;
the settled-copy truncation is an explicit byte-capped loop with a size
assert (Forge's in-run fix verified in the code). **No entry can be silently
skipped**: directories are queued exhaustively, blank lines are the only
ignored `ls` output, and the input partition is size-asserted
(859,832,320 B) before anything runs.

**False-green holes (quantified; none reachable through the delta's own write
path, which touches only 5 regular files):**

1. **Symlink targets are not compared** — only type/mode/owner/size. All 221
   symlinks in this image are fast symlinks (size 7; target stored inside the
   inode), so a same-length target change would (a) compare equal at path
   level and (b) land in the inode-table *bookkeeping* bucket at block level
   — invisible to the verdict. (A slow symlink's target block would be caught
   by the block diff.)
2. **Device-node rdev (major/minor) is not compared** — a same-mode
   chardev/blockdev with different device numbers would compare equal.
3. **xattrs are compared only for the 5 allowed paths** — an xattr change on
   an untouched path would modify its inode block and be bucketed as
   inode-table bookkeeping.

These do not invalidate the v1.0.4 verdict (the delta build demonstrably
writes only the five allowed regular files; the base-vs-delta report
independently bounds the write surface), but the tool's "decisive" claim
should be tempered until it also hashes symlink targets (e.g. via `stat`'s
link-target output) and device nodes. Low severity; recommend hardening
before the next delta relies on it.

**Independent re-run (my scratch, `.karen/`).** I copied
`~/.hermes/cache/scratch/q5-precheck/device-system-full.bin` (sha verified
`3d48d95b…19c720c`, 859,832,320 B — byte-identical to the recorded pin), ran
`e2fsck -fy` on **my copy only** (clean pass, same summary as the official
note: 2149/46560 files, 156788/185977 blocks), then ran
`build/85_device_partition_compare.py --partition <my settled copy> --delta
out/m7/system.img --out <scratch>`:

```
[85] comparison report: .karen/device-vs-delta-comparison.txt — DEVICE MATCH CONFIRMED  (exit 0)
```

My report reproduces the official one exactly where it matters: 2135
identical paths, the same 6 differing paths, the same 175-block
classification (2 superblock/GDT, 4 bitmaps, 6 inode tables, 17 journal/resize
— 164376–164392, 146 allowed-file data). The settled-copy shas differ between
runs (official `dcdd5729…`, mine `1cd5dc00…`) because `e2fsck` stamps the
superblock's check time on every run — the tool correctly buckets those bytes
as bookkeeping, so the verdict is robust to settle-time noise (a useful
robustness property, now demonstrated). The original partition file was
never modified (read-only usage; the tool copies to its own scratch).

---

## 7. Battery and behaviour risk (spec §7.4) — PASS

**Cost while screen-off / in deep sleep.** The helper holds no wake lock,
registers no alarm and no RTC wake source (exhaustive command inventory in
§1: no `/sys/power`, no `svc`, no alarm APIs — `sleep` is a plain nanosleep).
In suspend the process simply deschedules; its pending `sleep` stretches and
exactly one tick runs at the next wake — the loop is wall-clock-driven
(`date +%s`), so there is no catch-up burst after a long sleep (spec §3.1;
the state-file window ages out naturally). A runnable-but-sleeping shell
process cannot keep the device awake: suspend is gated on wake locks, and the
helper never holds one. Crucially, the helper adds **zero new wakeups**: while
disconnected with the screen off, the framework itself already wakes the
device roughly every 30 s (disconnected-PNO emulation) and every 20 min
(watchdog) per the brief and the snapshot; the helper piggybacks a
sub-millisecond tick on wakes that happen anyway.

**Per-tick cost.** Connected steady state: one `wpa_cli status` RPC per 20 s
(the `connected` test case proves nothing else runs — V5). Disconnected tick:
`status`, `wps_get_status`, `list_networks`, one `get_network key_mgmt` per
daemon-enabled id, `scan_results`, and `get_network scan_ssid` per eligible id
until the first hit — local unix-socket RPCs, microseconds each. One
`dumpsys wifi` per tick runs **only** while daemon-disable drift exists (the
failure state), i.e. until the first repair; then never. Informational: §7.4's
"≤3 wpa_cli RPCs steady-state" undercounts the disconnected tick (3 + N + M);
the absolute cost is still far inside the <0.5 % daily-CPU target (a few ms
of shell work per 20 s tick worst case ≈ 0.0x % duty).

**Interaction with the framework's limits.** The framework's 6-attempts/240 s
rate limit counts `WifiConnectivityManager.connectToNetwork` calls; the
helper's `RECONNECT` orders go straight to the supplicant and neither consume
nor are blocked by that budget, and the helper's own cap (1/60 s, 3/240 s,
600 s back-off) is strictly tighter — the two engines cannot compound into a
storm (spec §3.3; the `bounds` test asserts the exact cadence). The 5-minute
disable after lost IP configurations is the newer-status
`TEMPORARY_DISABLED` path: the helper honors it via V2 (only
`NETWORK_SELECTION_ENABLED` ids are ever enabled or eligible) and never races
the framework's own `tryEnableQualifiedNetwork` re-enable. The feedback loop
is self-limiting in the worst case: a helper order that associates but then
loses IP provisioning counts against the network's failure counter; at
threshold (5) the framework temp-disables it in both its newer status and the
daemon, and the helper stands down for that network entirely. Supplicant-side
`[TEMP-DISABLED]` (failed auth) is honored directly. `STA_AUTOCONNECT` stays
0 (V4). The one fail-open in the in-range gate (empty BSS cache → treated
in range) is bounded by the same order caps: worst case ~3 supplicant
association attempts per 10 min against a permanently empty cache — under
15 % of the framework's own scan cadence. **No path drains the battery or
fights the framework.**

## 8. Privacy and release hygiene — PASS on privacy; docs checklist below

**Privacy grep (whole `git diff main..m7-wifi-rejoin`, the m7 spec, the Forge
report).** Systematic search for the owner's SSIDs (the two names recorded
in the private brief), BSSIDs/MACs, IPv4 addresses, router names, personal
paths and account names:

- Owner SSIDs: **absent** from the diff, the spec and the report (the spec's
  own privacy rule — "the home network" / "the second network" — is followed
  everywhere; test fixtures use `Net-A/Net-B/Net-C/Other-Net`).
- IPv4: the only regex hit is `7.1.0.1`, a substring of the version string
  `q5gen7.1.0.1` in a test fixture — not an address. No real IPs.
- MACs: `02:81:41:5d:0e:11/12` — synthetic, locally-administered test
  fixtures (documented as such in the harness). The D47 stable MAC appears
  once in the spec's preserve-list (I14) — pre-existing public record of the
  m6 milestone (m6 spec, m6 reports, `patches/kernel/DELTA-NOTES.md`,
  `tests/wifi_mac_host_d47.c`), cited, not leaked, by m7. The m7 diff itself
  contains no device MAC.
- Router names: "UniFi" (vendor) appears in the spec's §6 device-validation
  procedure and once in the report — a vendor name inherited from the brief's
  own vocabulary, not a network/SSID identifier; fine for the private repo,
  worth a pass if `.specs/` is ever published.
- Personal paths / account name: `~/projects/diagnostics/2026-12-15/…` and
  `~/.hermes/…` (tilde-form, no account name) appear in the spec/report —
  the repo's established convention (the brief and earlier specs on `main`
  carry the same). One **new** instance in committed code:
  `build/85_device_partition_compare.py` line 64 hardcodes the absolute
  default `/home/<account>/.hermes/cache/scratch/q5-precheck/…`. The account
  name is already deliberately public in the repo
  (`build/package_checkpoint.py`'s GitHub URL), so this is a hygiene note,
  not an owner-identity leak: recommend parameterizing the default (or an
  env override) before any public release of the repo.

**Verdict: no leak of the owner's Wi-Fi identity anywhere in the m7
artifacts.** The device-evidence files were read read-only and no identifier
from them is copied into this report.

**Release-hygiene checklist (documentation stage; none of these is a code
failure):**

- [ ] `docs/releases/v1.0.4.md` — does not exist (v1.0.0/1.0.1/1.0.3 exist).
      Must carry the migration expectation (spec §9: after first v1.0.4 boot
      the home network re-enables itself in the background; rejoins are
      automatic everywhere, including at the second network) and the
      kill-switch/rollback instructions (§6.5).
- [ ] README / CURRENT-STATUS / WIFI-BRINGUP make **no** claim about the
      automatic rejoin; README still describes only the v1.0.1
      "bounded startup reconnection recovery". CURRENT-STATUS leads with
      v1.0.3 and has no v1.0.4 section.
- [ ] `docs/BUILDING.md` does not document the delta route
      (`build/84_system_delta_wifi_rejoin.py` + `build/85_device_partition_compare.py`)
      that actually produced v1.0.4 — only the nine-input §5.2 build is
      documented.
- [ ] `manifests/release-v1.0.4.json` does not exist — and
      `manifests/release-v1.0.3.json` is *still* missing (carried from the m6
      report's release-gate conditions; both should be pinned at release).
- [ ] No flashable-zip packaging for the delta: `build/90_package.sh` does
      not know `out/m7/system.img` (Forge §9.7 item 1 — Hera's shipment-route
      decision).
- [ ] O2 is now answered on device (see below) → per §7.6 criterion 5, open
      the m8 entry for F1 (+F2) with the spec's §2.3 revisit record.

**Note for the m8 decision (from the private device evidence, read-only):**
the chooser-starvation probe has since been executed on the device and
confirms the §1.2 mechanism — the supplicant's `tsf=` is a router-relative
value (~22 minutes for the sampled entry), so once the player has been up
longer than that, every scan result is discarded before the chooser
(`numScans=25009` vs `numTotalScanResults=185` over 14 days). The spec's O2
is therefore closed, F1 is writeable per the revisit criteria, and the
evidence adds a design constraint for F1: do not key the fix on `tsf` (use
the daemon's `age=` field or a rule that does not compare the two clocks).
This is m8 scope, not an m7 defect — the m7 helper is deliberately independent
of the chooser path.

---

## 9. Overall verdict and release recommendation

**Overall status: WARN.** Overall risk: **Medium** (no Critical/High defect in
the shipped-artifact path). Confidence: High — every binding requirement was
checked against the artifacts themselves, both test suites were executed and
mutation-proven, the decisive comparison was independently reproduced, and
the one latent defect was demonstrated by replaying the gate's own code
against the official release manifest.

**Defect summary:**

| Sev | Defect | Impact | Recommendation |
|-----|--------|--------|----------------|
| Medium | Gate 6 allowlist mis-enumerates the recorder (`/priv-app/Q5AudioRecorder/…` vs the real `/app/Q5AudioRecorder/…`) in `apply_system_defaults.py` | Every future §5.2 nine-input full build aborts at gate 6 (fail-closed; no bad image possible). The v1.0.4 delta route is unaffected (gate-time changes map holds only the 4 delta paths). | Fix the two allowlist entries + add a gate-6 regression test against the pinned v1.0.1 manifest, before any full build. |
| Low | `85_device_partition_compare.py` does not compare symlink targets (all 221 are fast/in-inode → bookkeeping bucket), device-node rdev, or xattrs outside the 5 allowed paths | Theoretical false-green for changes the delta's write path cannot produce; the v1.0.4 verdict stands | Harden before the next delta relies on the tool as "decisive" |
| Low | `q5-wifi-rejoin.sh` in-range gate: tab-prefix substring match can treat a longer prefix-sharing SSID (or a numeric SSID vs the frequency column) as in-range | Extra bounded reconnect orders only (≤3/240 s, 600 s back-off); spec-verbatim code; §6.3 no-storm audit may show legitimate bounded orders if a neighbor SSID shares a saved prefix | Accept for v1.0.4 (documented); tighten to exact-column matching in a future cycle |
| Info | `kernel_profile: D43-R4` stamp in `/etc/q5-release.json` while v1.0.4 pairs with the d47 boot image | Cosmetic release-metadata staleness inherited from v1.0.1 (m6 was boot-only) | Release-notes line now; update the stamp constant next system-image cycle |
| Info | §7.4's "≤3 wpa_cli RPCs steady-state" undercounts the disconnected tick; `build/85` hardcodes a personal absolute default path; "UniFi" vendor references in the spec | Wording/hygiene only | Spec addendum; parameterize default; keep `.specs/` private |
| Info | Full builder's `--settingsprovider` path lands gid 0 where the device and the delta carry 0:2000 | No v1.0.4 impact (delta route ships); future full builds would deviate from the device | Align before any §5.2 build (Forge §9.7 item 2) |

**Is the image safe to attempt on the real device? Yes.** Reasons:

1. `out/m7/system.img` (sha `b96b2a6e0c0e650d8ac92979b2c57022fcaff6b1babf2b86badd0acd56fe2725`,
   761,761,792 B) is byte-accounted against **both** the official v1.0.1 base
   (`MINIMAL DELTA CONFIRMED`, 87 differing blocks, all classified) and the
   device's own system partition (`DEVICE MATCH CONFIRMED`, independently
   re-run by me from a privately-settled copy: identical 2135/6 path results,
   identical 175-block classification). The only content differences are the
   two m7 artifacts, the 1.0.4 stamps, and the T2 SettingsProvider the
   device already runs (content-identical, metadata-identical).
2. The helper itself is fail-closed at every gate, bounded (1/60 s, 3/240 s,
   600 s back-off), wakelock-free, honors both of the framework's disable
   engines, never mutates credentials or `STA_AUTOCONNECT`, and is
   kill-switchable live (`touch /data/misc/wifi/q5-wifi-rejoin.off` +
   `stop q5-wifi-rejoin`) with a one-file image-level rollback (reflash
   v1.0.3 system; boot image unchanged).
3. The boot image is untouched (d47, stable MAC preserved), so the m6
   validated state carries over; the system delta changes nothing else on the
   device — the acceptance comparison proves it path-by-path, mtime included.

Conditions that remain before "release cleared" (all Hera-stage, none block
the flash attempt): the §6.1 reproduction test ×2, §6.2 48 h soak, §6.3 audits
(with the prefix-match note for the no-storm gate), §6.4 negative gates, and
the D1–D47 preserve smoke; the documentation checklist in §8; the m8/F1 entry
now that O2 is answered. Flash via the established TWRP image-install path
(the delta is a complete system partition image, not a flashable zip).

*(End of report. Scratch artifacts for replay: worktree `.karen/` — gate-6
replay script, mutation trees A/B with their outputs, the settled device copy,
and my independent device-vs-delta comparison report.)*
