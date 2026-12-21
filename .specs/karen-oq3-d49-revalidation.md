# Karen — OQ-3 / D49 confirmation pass (fixes commit 91ea83e, host side)

**Repo:** `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`, branch `m7-wifi-rejoin`, HEAD
`91ea83e` ("oq-3 D49 validation fixes: D-1 v1.0.5-base re-pin, D-2 G7 fix, D-3/D-4/D-5 docs").
**Basis:** my installment-1 report (`.specs/karen-oq3-d49-report.md`, HEAD 2ca3d13, verdict FAIL on
D-1 alone) and the fix commit's claims (Forge report §9). **Scope:** confirmation pass — D-1…D-5
closure plus a regression sweep. No device actions; repo read-only except this report. All evidence
below was executed fresh this session (independent decomposition, tamper probes, test runs,
log fact-checks), not copied from Forge's records.

---

# Verdict

## **PASS — host side. D-1…D-5 are closed; nothing regressed.**

Overall status: **PASS** (host-side milestone; M-G2 flash and everything downstream remain
owner-sequenced per §10.5, unchanged)
Overall risk: **Low** (the delivered artifact is verified by independent byte-level decomposition,
including reproduction of my own T-38 construct bit-exactly)
Confidence: **High**

The one HIGH defect (D-1, stale repack base reverting the v1.0.5 modem lockdown) is closed exactly
per the T-38 construct I demonstrated in installment 1: `out/boot-d49.img` now hashes
`ce7a0700…46e0c` — my predicted corrected-artifact hash — and is **byte-identical to my own
scratch-built corrected repack**. Its ramdisk is the v1.0.5 ramdisk (lockdown lines verified in the
cpio), its zImage is the gate-passed M-G1 build (decompressed bit-for-bit to the gate-passed Image
`7de19980…`), and the v1.0.5 base is unchanged. The D-2 gate fix does what I asked and more
(count pins), proven by tamper. D-3/D-4/D-5 wording is corrected — and on D-5(a) the fix is right
where my installment-1 reading was wrong (I acknowledge that below; the log is the authority).

---

# 1. Executive summary

| Area | Result |
|---|---|
| Repo state | ✅ HEAD 91ea83e, branch m7-wifi-rejoin, tracked tree clean, `out/` untracked (0 tracked paths) |
| Commit scope since 2ca3d13 | ✅ exactly 3 files: `build/test_gauge_tables.py` (D-2), `patches/kernel/D49-gauge-zcv-calibration.patch` (D-4), `.specs/forge-oq3-d49-report.md` (D-3/D-5 + §9 record). `tests/`, `docs/`, `manifests/`, series, wrapper, generator, anchors CSV, 75-chain: all byte-unchanged |
| D-1 artifact hash | ✅ `out/boot-d49.img` = `ce7a070013760915fcfaed07c2f499826ef933af085a1c8b1c6ad60db5046e0c` = sidecar = **my T-38 prediction**, and byte-identical to my own corrected repack (independent reproduction) |
| D-1 ramdisk | ✅ region sha `6099e6d5…` = v1.0.5 base ramdisk byte-identical (1 389 290 B); ≠ stale `d3ccf93b…`; `init.modem.rc` 3 581 B, byte-identical to v1.0.5's, `disabled` verified under `service ccci_fsd` and `service ccci_mdinit` — **modem lockdown intact** |
| D-1 kernel | ✅ zImage `b5530761…` = gate-passed M-G1 build; decompresses bit-for-bit to the gate-passed Image `7de19980…`; banner `Linux version 3.10.54 (codex@q5-d49) … #1 SMP PREEMPT 2026-11-26 17:00:00 UTC`; `q5-d49` ×2, `q5-d47` ×0; D49 rows present, a106 rows (incl. the duplicate-voltage tail) absent |
| D-1 base integrity | ✅ `out/v1.0.5/boot.img` = `510c6a57…` unchanged (both copies re-hashed); header args 64:576 identical across base/stale/delivered; defective M-G1 artifact archived as `out/boot-d49-stalebase-0374be3c.img` (re-hashed `0374be3c…`) |
| D-1 gate log | ✅ `out/d49-gate-run.log` (222 lines) green end to end: touch, wifi-MAC, kpd G1–G6, gauge G1–G9 (hardened G7 line), parity strings, delta summary, "not flashed"; zero FAIL lines; dated appendix honestly records the chain-rebuild artifacts and the re-pin |
| D-1 reproducibility findings | ✅ independently confirmed: same-path rebuild differs from the gate-passed Image in exactly 7 spans (6 × 2-byte `__TIME__` wall-clock literals + 20-byte GNU build-id); fresh-work-dir rebuild is +8 192 B. The vendor kernel is NOT byte-reproducible; pinning the gate-passed bytes is the only sound "zImage == gate-passed" construct |
| D-2 G7 fix | ✅ pattern `=\s*\{` + per-name count pins (2/1/1) asserted on both sides; zero-buffer tamper now exits 1 **at G7 itself** ("(1 -> 1)"); NTC tamper fires ("(2 -> 2)"); G9 backstop intact; old pattern revived in scratch dies at the count assert ("extracted 0 … expected 1") — the vacuous pass is dead |
| Other gates regression | ✅ unpatched-tree precondition, G1 (single/all-table DOD move), G5 (1 mV retag), G6 (R tamper), G8 (Q_MAX) all still exit 1 with the same signatures as installment 1 |
| D-3 rollback wording | ✅ report §8: reflash `out/v1.0.5/boot.img` (verify `510c6a57…`), never `out/boot-d47.img` (v1.0.4 pin `96e0418e…`); patch-header revert line already correct; DELTA-NOTES has no rollback reference; spec §8.2 mislabel queued for M-G6 as I recommended |
| D-4 patch header | ✅ reworded to envelope + top-shelf form with pointers to the G4 docstring NOTE and the DELTA-NOTES deviation entry; **hunks byte-identical** (only 9 `#` preamble lines changed); forward apply → `84e9c541…` == prepared-tree header; reverse apply → pristine `a3a3eda8…`; new pin `4afb4b1d…` in both prepared.json files |
| D-5(a) warnings | ✅ corrected **and my installment-1 claim was wrong**: the log shows 934 `warning:` lines, 165 `-Wunused-variable`, **three in battery_meter.c** (:3511/:3807/:3822, byte-identical in the d47 log). The sites I named exist but are 3 of 165; "none in battery_meter.c" does not match the log. Correction verified against primary evidence, both directions |
| D-5(b) tmp-fixture list | ✅ `test_delta_zram.py` added; 6+6+3 split re-verified by my own run: 71 passed, 15 errors, 16 subtests, all `fixture 'tmp' not found` |
| 53 soak tests | ✅ `pytest tests/soak/` → 53 passed |
| Privacy | ✅ 298 added lines scanned: no MAC/IPv4/SSID/secret/package/uid tokens |

**Blocking defects remaining: 0. New findings: 2 INFO observations (§4).**

---

# 2. Test plan and execution

Confirmation-pass plan from the task, plus the adversarial probes I re-ran from installment 1
(markers: [T-nn] = re-run of installment-1 test T-nn; [R-nn] = new this session).

| # | Test | Purpose | Result | Evidence |
|---|---|---|---|---|
| R-01 | Repo state | HEAD/branch/clean tree | PASS | `git rev-parse HEAD` = 91ea83e…; branch m7-wifi-rejoin; `git status` clean (untracked .specs only); `git ls-files out/` = 0 |
| R-02 | Commit scope | only intended files since 2ca3d13 | PASS | `git diff 2ca3d13 91ea83e --name-only` = 3 files; diffs for `tests/`, `docs/`, `manifests/`, `build/kernel-d49.series`, `88_kernel_delta_gauge.sh`, `gen_gauge_tables.py`, `patches/kernel/calibration/`, `75_kernel_delta_coherent_dma.sh` all empty |
| R-03 | [D-1] Artifact hash + sidecar | delivered image = my predicted corrected hash | PASS | `sha256sum out/boot-d49.img` = `ce7a0700…46e0c`; sidecar identical; 16 777 216 B |
| R-04 | [D-1, T-38] Independent reproduction | the fix is my construct, bit-exactly | PASS | delivered `boot-d49.img` **byte-identical** (`==`) to my scratch `boot-d49-CORRECT-base.img` built in installment 1 from `out/v1.0.5/boot.img` + the gate-passed zImage |
| R-05 | [D-1, T-30] Image decomposition | right kernel, right ramdisk | PASS | kernel region `42a757f0…` (== stale-base kernel: recovered bit-exact); ramdisk `6099e6d5…` == v1.0.5 base ramdisk, ≠ stale `d3ccf93b…`; header args 64:576 identical across all three images; cmdline identical |
| R-06 | [D-1, T-37] Modem lockdown content | the D-1 regression is actually fixed | PASS | cpio-extracted `init.modem.rc` = 3 581 B, byte-identical to v1.0.5's; `disabled` present under `service ccci_fsd` and `service ccci_mdinit` (the +26 B lockdown delta) |
| R-07 | [D-1, T-31/T-32] Kernel payload + banner | gate-passed kernel, D49 tables in, a106 out | PASS | delivered zImage `b5530761…` XZ-decompresses to `7de19980…` == M-G1 gate-passed Image bit-for-bit; banner `codex@q5-d49` fixed timestamp; `q5-d49` ×2 / `q5-d47` ×0; `<DOD,Voltage> at %d` present; D49 rows (0,4230)/(100,3378)/(0,4226)/(100,3367) found; a106 rows (0,4187)/(100,3254)/(100,3243)/(100,3253 dup) all absent |
| R-08 | [D-1] Base integrity | v1.0.5 base untouched | PASS | `out/v1.0.5/boot.img` and release-zip copy both `510c6a57…`; `out/boot-d47.img` still `96e0418e…`; stale artifact archived `0374be3c…` (re-hashed) |
| R-09 | [D-1, T-33] Gate log green end to end | chain re-run all-green; re-pin documented | PASS | full 222-line read: touch PASS, wifi-MAC PASS, kpd G1–G6 PASS, gauge G1–G9 PASS (G7 shows the new "(2+1+1 regions extracted)" line), parity PASS, delta summary, "not flashed"; `grep -i fail/error` → zero FAIL lines; dated appendix records chain artifacts (`0b224c41…` diagnostic) and the re-pin (`ce7a0700…` == T-38 prediction) |
| R-10 | [D-1] Reproducibility findings | Forge's §5 #1/#2 claims (my "deterministic" premise was wrong) | CONFIRMED | same-path rebuild Image: same length as gate-passed, differs in **exactly 7 spans** — six 2-byte `HH:MM` `__TIME__` literals (22:06→22:1x, in wlan/ccci/vendor drivers) + one 20-byte GNU build-id; fresh-work-dir rebuild: 14 201 272 B = gate-passed +8 192 B. The vendor kernel is not byte-reproducible; the delivered artifact pins the gate-passed bytes — the only sound construct |
| R-11 | [D-2] Fix inspection | pattern + count pins as recommended | PASS | `_extract_regions` now `=\s*\{`; G7 loop pins (2, 1, 1) per name, asserted on **both** a106 and q5 sides; old NTC-only trailing assert subsumed; docstring records the pins |
| R-12 | [D-2, T-16] Good tree | all nine gates green, pins live | PASS | full suite on my prepared tree: G1–G9 all PASS, exit 0; G7 line "(2+1+1 regions extracted)" |
| R-13 | [D-2, T-23] Zero-buffer tamper | the vacuous half now fires | PASS | `{0,0}`→`{0,1}` in `battery_profile_temperature` → exit 1 **at G7**: "region(s) changed vs a106 (1 -> 1)" — at M-G1 this passed G7 vacuously and only G9 caught it |
| R-14 | [D-2, T-22] NTC tamper | NTC half still fires | PASS | value tamper in `Batt_Temperature_Table` → exit 1 at G7: "(2 -> 2)" (my installment-1 `tamper-ntc` tree turned out to be untampered — a botched probe of my own; `tamper-ntc2` is the real one and fires) |
| R-15 | [D-2, T-24] G9 backstop | region-stripped identity intact | PASS | edit outside the eight arrays → exit 1 at G9, same signature as installment 1 |
| R-16 | [D-2] Anti-drift probe | pattern drift can't degrade to vacuous again | PASS | old `= \{` pattern revived in a scratch copy of the test → exit 1 at the new count assert: "extracted 0 a106 / 0 q5 region(s), expected 1" |
| R-17 | [D-2, T-17/18/19/20/21/25] Other gates regression | nothing else weakened | PASS | unpatched tree → "D49 not applied" exit 1; 1 mV → G5 retag exit 1; DOD move single/all → G1 exit 1; R tamper → G6 exit 1; Q_MAX 2400 → G8 exit 1 — all same signatures as installment 1 |
| R-18 | [D-3] Rollback wording | operator path corrected | PASS | report §8: "reflash `out/v1.0.5/boot.img` after verifying sha256 `510c6a57…` … Never reflash `out/boot-d47.img` (v1.0.4-era pin `96e0418e…`)"; patch header revert line "reflash the v1.0.5 boot.img" (already correct); DELTA-NOTES D49 entry has no rollback reference; spec §8.2 mislabel queued for M-G6 (matches my recommendation) |
| R-19 | [D-4] Patch header rewording | literal band → envelope + top-shelf, with pointers | PASS | preamble now states the envelope \|tN−t2\| ∈ [−80,+30] + top-shelf (t3 ≥ t2+3, t0/t1 ≤ t2+3 at DOD ≤ 13), names the literal band unsatisfiable, points at G4's docstring NOTE and the DELTA-NOTES deviation entry |
| R-20 | [D-4] Hunks unchanged / apply-reverse | comment-only change, no build effect | PASS | patch body from `--- a/` onward **byte-identical** old↔new (21 201 B both); only 9 `#` preamble lines differ, all comments; `git apply` new patch onto pristine a106 → `84e9c541…` == my prepared tree's header (old patch); `git apply -R` → pristine `a3a3eda8…` byte-exact; new pin `4afb4b1d…` (old `fb264217…`) re-stamped in both prepared.json files |
| R-21 | [D-5(a)] Warnings facts | corrected numbers vs the actual log | PASS (correction **of my claim**) | `out/d49-build.log`: 934 `warning:` lines, 165 `-Wunused-variable`, **three in battery_meter.c** (:3511 `xts`, :3807 `battery_dir`, :3822 `battery_meter_dts_driver`) — byte-identical in `out/d47-build.log`. My installment-1 D-5(a) ("three … none in battery_meter.c") misread the log; the sites I named exist but are 3 of 165. Forge's M-G1 line was also wrong ("one …"); both corrected accurately |
| R-22 | [D-5(b)] tmp-fixture list | zram omission fixed | PASS | my own `pytest tests/`: 71 passed, 15 errors, 16 subtests; errors split 6 `test_delta_wifi_rejoin.py` / 6 `test_delta_zram.py` / 3 `test_gate6_replay.py`, all `fixture 'tmp' not found` — exactly the corrected record |
| R-23 | [T-28] Soak tests | 53 stay green | PASS | `pytest tests/soak/` → 53 passed |
| R-24 | [T-29] Wider tests/ tree | pre-existing errors unchanged, tests/ untouched | PASS | `git diff 2ca3d13 91ea83e -- tests/` empty; same 71/15/16 as installment 1 |
| R-25 | [T-40] Privacy scan on the fix commit | no identifiers in added lines | PASS | 298 added lines: 0 MAC, 0 IPv4, 0 SSID/secret, 0 package/uid matches |

Skipped (unchanged from installment 1, owner-sequenced per §10.5): M-G2 flash + V-G1 boot smoke,
V-G2…V-G5, CAL-1 A/B, AC-1…AC-9, M-GAUGE/T-G1, M-G6 manifest/spec-text amendments.

---

# 3. Defects

**None blocking. D-1 (HIGH), D-2 (MEDIUM), D-3/D-4/D-5 (LOW) are all closed, verified above.**

## Corrections to my own installment-1 record (evidence-based, both directions)

- **My D-5(a) was wrong.** The d49 build log carries 165 `-Wunused-variable` warnings, three of
  them in the untouched `battery_meter.c` (:3511/:3807/:3822, byte-identical in the d47 log). My
  claim "three … and none in battery_meter.c" misread the log (the three sites I named are real
  but are 3 of 165). Forge's fix corrects both its own M-G1 line and mine, accurately. I verified
  every number against the primary logs this session.
- **My D-1 recommendation's premise was wrong.** I wrote "kernel is deterministic; the zImage
  should hash b5530761… again" on re-run. It is not: the vendor kernel embeds ~1002 work-path
  `__FILE__`-class strings and wall-clock `__DATE__`/`__TIME__` literals (gcc 4.8, no
  SOURCE_DATE_EPOCH). I independently confirmed Forge's measured findings (same-path rebuild
  differs in exactly 7 spans — six 2-byte `__TIME__` fields + the 20-byte build-id; different
  work path → +8 192 B). The executed fix — pin the gate-passed kernel bytes and repack them onto
  the v1.0.5 base (my T-38 construct) — is the only sound way to honor "zImage == gate-passed
  build", and the house rule now recorded in the Forge report (repack base = the manifest-pinned
  boot.img of the installed release) closes the root cause.

## Observations (INFO, non-blocking)

- **O-1 — the fresh-work-dir chain re-run has no preserved gate log.** Forge report §5 step 1
  claims the first fix-commit chain run (fresh work dir, artifact `e0eca8df…`) was all-green, but
  `out/` contains only the same-path run's log (artifact `0b224c41…`, recorded in the appendix).
  The claim is therefore not independently checkable. Not blocking: that run is diagnostic-only
  (its artifact was superseded by the re-pin), and the artifact of record (`ce7a0700…`) is fully
  verified by my independent decomposition — including that its kernel is the M-G1 gate-passed
  build, whose own gate run I verified green in installment 1 (T-33) and re-probed at the binary
  level this session (R-07).
- **O-2 — the G4b docstring digit fix is disclosed in the report but not the commit message.**
  While fixing G7, the module docstring's G4b bound was corrected from "t0, t1 <= t2 + 1" to
  "+3", matching the pre-existing `COLD_TOP_SHELF_MAX = 3` constant (the code was already +3 at
  2ca3d13; the docstring had drifted — a defect I missed in installment 1). Docstring-only,
  verified no code change; disclosed in Forge report §9.4. No action needed; noted for the record.

---

# 4. Release recommendation

**Ready for M-G2 (host side PASS).** The delivered `out/boot-d49.img` (`ce7a0700…46e0c`, sidecar
pinned) is the correct artifact: v1.0.5 ramdisk with the modem lockdown intact, gate-passed D49
kernel with the correct banner and payload, v1.0.5 base untouched, defective predecessor archived
for audit. The gate suite is green end to end and now hardened (G7 performs its zero-buffer
comparison for real and cannot drift back to a vacuous pass). Scope discipline held (3 files,
exactly the fix set); 53 soak tests green; wider tree unchanged; privacy clean. The two INFO
observations require no action before flashing.

Next steps are the owner's, unchanged from installment 1 §6: M-G2 flash + V-G1 boot smoke
(`<DOD,Voltage> at 24` rows; DOD 0 ≈ 4230, 65 ≈ 3939, 70 ≈ 3615, 100 ≈ 3391 interpolated; no
ZCV/R fail lines; AC-9 one-jump), then CAL-1 A/B → AC-1…AC-9, and the M-G6 spec-text amendments
(§10.3-4 band wording, §8.1/§8.2 base/rollback labels, D-6 function name) — my installment 2 will
follow on that evidence.

*Karen — confirmation pass, host side. No device was touched; the repo is unmodified except this
report. All scratch probes ran outside the repo.*
