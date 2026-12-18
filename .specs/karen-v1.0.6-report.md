# Karen — v1.0.6 validation report (G-B1..G-B7)

Date: 2026-12-18. Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.
Scope: v1.0.6 tooling/docs only; no device, adb or network used. Read-only except this report and `/tmp`.

## Executive Summary

Overall Status: **FAIL**
Overall Risk: **High**
Confidence: **High**

All seven gates were replayed. G-B1, G-B2, G-B3, G-B5, G-B6 and G-B7 pass; G-B4 warns on
operator-facing prose. The release is still **not ready to commit/release** because of High
defects found beyond the gates: the analyzer falsely clears **T-HW** and **T-K1** on the real
history artifact, copies **app identifiers** into the verdict JSON that the protocol says to
commit, and the pending `.specs/forge-v1.0.6-stageA-*` files re-introduce the exact
pre-redaction SSID/BSSID/MAC/IP/hostname.

## Test Plan

Executed (all on this host, no device/network):

| Area | Test | Status |
|---|---|---|
| G-B1 | `python3 -m pytest tests/soak/test_soak_analyze.py -q` | PASS |
| G-B1 | `python3 -m pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q` | FAIL (pre-existing `tmp` fixture collection; not caused by v1.0.6) |
| G-B1 | standalone `python3 tests/test_delta_wifi_rejoin.py` / `tests/test_delta_zram.py` | PASS (7/7, 6/6) |
| G-B2 | run-1 analyzer twice; sha256 compare; inspect all required findings | PASS |
| G-B3 | spec privacy grep over `docs/validation/`; contaminated CSV/history exit codes | PASS |
| G-B4 | `docs/validation/soak-gate-48h.md` vs spec §4: S-START rows, 14 columns, thresholds, classes, awake table, withdrawn quote | WARN |
| G-B5 | release pins vs `manifests/release-v1.0.5.json`; TEST status; hash inventory | PASS |
| G-B6 | `git diff CURRENT-STATUS.md`; E6 block vs spec | PASS |
| G-B7 | history fixtures: whole-run/leg awake fractions; four EXP-S1 verdicts; OBSERVE; no-volt | PASS (test tolerance caveat) |
| Extra | independent awake-fraction parser over history/EXP-S1 fixtures | PASS |
| Extra | generator determinism and fixture-vs-generator byte comparison | PASS |
| Extra | real 36 h history (scratch, read-only) tripwire/metric behavior | **FAIL** (T-HW/T-K1 false clear) |
| Extra | sparse `volt=` trace (one token in 147 lines) | **FAIL** (T-HW false clear) |
| Extra | app-identifier scan of analyzer verdict | **FAIL** (leak) |
| Extra | `.specs` scan for pre-redaction identifiers | **FAIL** (leak if committed) |
| Extra | CSV/JSON validity and row counts for E1–E4 | PASS |
| Extra | scope check: tracked diffs, manifests, kernel/build, D48 files | PASS |

## Gate Results

| Gate | Verdict | Evidence |
|---|---|---|
| **G-B1** | **PASS** | `19 passed in 2.39s`; run-1 replay pin present and green. Broader pytest command is red for a pre-existing reason (standalone scripts use a `tmp` parameter, no `conftest.py`): `1 passed, 12 errors`; both scripts pass standalone (`7/7`, `6/6`) and neither file is modified (`git diff --name-only` = `CURRENT-STATUS.md` only). |
| **G-B2** | **PASS** | Two runs on the redacted run-1 CSV are byte-identical (`62845dc8…`); verdict: `rows_online=14`, `rows_offline=27`, `rows_bad=0`, `stall_plateaus[0].n_samples=7`, cliff `63→40`, `offline_start_ts=2026-12-17T04:29:48-0600`, `death_estimate_ts=2026-12-17T04:14:18-0600`, `run_classes=[INVALID_START, FAIL-exhaustion]`, `no_reset=true`. (A second cliff `40→15` is also emitted; disclosed Forge deviation, harmless.) |
| **G-B3** | **PASS** | Spec grep over `docs/validation/` yields only `aa:bb:cc:dd:ee:ff` (15) and `02:00:00:00:00:00` (15); no live MAC/IPv4/SSID. `privacy-csv.csv` → rc=2, `REDACT_REQUIRED`, findings `mac` + `ipv4`; `history-contaminated.txt` → rc=2, `REDACT_REQUIRED`, findings `mac` + `ssid`. The `.specs` leak (D4) is outside this gate’s `docs/validation/` scope but is a commit blocker. |
| **G-B4** | **WARN** | All 5 S-START rows, all 14 CSV columns, all spec thresholds and all classes are present and value-identical: clock 5 min, P1 172800 s, P3 ≥90 %, M-SLEEP 85 %, M-AWAKE 11 %, M-DRAIN 3/75, M-GAUGE 4 h/30 mV and 15 pt/50 mV, T-K1 60 s/600, T-W1 4/10 min, T-HW 15 mA, T-G1 3 CLIFF/70 % of 2400 mAh, EXP-S1 3×/+5 pt/3 h. The 2026-12-18 awake table matches the spec 4/4 rows verbatim; the withdrawn `/proc/uptime` claim is quoted verbatim. **WARN because** the document’s A-START, STALL and CLIFF prose does not match the analyzer’s actual v2/CSV behavior (D5, D6, D9). |
| **G-B5** | **PASS** | Programmatic pin check: `ALL True`; the 3 image pins and bundle filename/bytes/SHA-256 match `manifests/release-v1.0.5.json`; exactly 4 64-hex hashes in the note, all from the manifest; no invented hashes; title/first paragraph/limitations state **TEST** explicitly; image identity with v1.0.5 stated. |
| **G-B6** | **PASS** | `git diff` = 2 hunks: one E6 block insertion and one Pending-line rewrite; `1 file changed, 3 insertions(+), 1 deletion(-)`; the inserted v1.0.6 text is byte-identical to the spec E6 block (after stripping the disclosed bold markers); all prior content intact; only tracked change in the tree is `CURRENT-STATUS.md`. |
| **G-B7** | **PASS** | Analyzer: whole-run `history-pass` 6.0 % awake (ground truth 6.0), `history-storm` 20.0 % (20.0), `history-no-volt` 6.0 %; EXP-S1 `A1/B/A2` = `5/50/5`, `10/10/10`, `5/50/50`, `5/10.5/10.5`, verdicts `sampler_convicted_transient`, `sampler_exonerated`, `sampler_persistent_contamination`, `inconclusive`; OBSERVE fixture → `run_class=OBSERVE`, `silence_check=violated`, one `csv_row`, `p1/p2/p3` annulled, no human flag; no-volt → `M-SLEEPCUR`/`T-HW` `insufficient-data`, awake/level/warn states unchanged. Independent parser reproduced all EXP-S1 fractions to 0.1 pt. **Caveat:** the pytest pin uses ±0.5 pt, not G-B7’s ±0.1 (D8). |

## Defects

Severity counts: **4 High, 5 Medium, 9 Low**.

| ID | Severity | What | Where | Why / evidence | Fix |
|---|---|---|---|---|---|
| **D1** | **High** | **T-HW false “clear” on a stale/sparse `volt=` trace** | `tests/soak/soak_analyze.py:1057` (`_sleepcur`), `:758` (`_last_value`), `:1147-1151` | `_last_value` returns the last voltage token at/before each sleep-interval endpoint with no freshness check. A long sleep with no logged `volt=` gives equal endpoints → slope 0 → 0.0 mA → `T-HW clear`. Spec §4.3/RK-9 says report `insufficient-data` when the volt channel granularity fails. Evidence: real 36 h H1 → `M-SLEEPCUR ... 11 slept interval(s) ... median implied 0.0 mA`, `T-HW clear`; a trace with 1 volt token in 147 lines → `72 slept interval(s) ... 0.0 mA`, `T-HW clear`. | Require fresh volt tokens near both endpoints (and a minimum number of valid intervals), else `insufficient-data`; add a sparse-trace test. |
| **D2** | **High** | **T-K1 false “clear” when no event-family tag exists** | `tests/soak/soak_analyze.py:1114-1126` | Only `not tags` yields `insufficient-data`; if any non-event tag exists but no `eventN` tag, T-K1 returns `clear`. The real H1 has **0** `event0` occurrences, while run-1’s `/proc/wakelocks` shows event0 is the dominant lock; absence of the channel is not evidence of absence. Evidence: real H1 → `T-K1 clear`, `grep -c event0` = 0; `history-pass`/`history-no-volt` (no event tags) → `T-K1 clear`. | Return `insufficient-data` when `not event_tags`; add tests/fixtures. Do not let a missing channel exonerate the known event0 defect. |
| **D3** | **High** | **App identifiers copied into the committed verdict JSON** | `tests/soak/soak_analyze.py:824-863` (`_wake_reason`, `wake_reasons`), `:1212-1223` (`M-WL.tags`), `:1250` | Spec §4.2 says never capture “account/app identifiers”; the verdict JSON is a run-record artifact to commit (`docs/validation/v1.0.6-soak-run2-…-verdict.json`). The real H1 verdict contains third-party app package identifiers (a podcast app and a music app; names omitted here); the privacy lint only scans MAC/IPv4/SSID. | Map/sanitize wake-reason and tag strings to role aliases before emitting; extend the lint (or documented allowlist) to app identifiers; test with a synthetic app tag. |
| **D4** | **High** | **Pre-redaction identifiers in pending `.specs` reports** | `.specs/forge-v1.0.6-stageA-report.md:8,10,11,22`; `.specs/forge-v1.0.6-stageA-task.md:11-24` | These untracked files contain the exact pre-redaction SSID, BSSID, device MAC, IPv4 address and hostname (the values are on the cited lines of those files; they are deliberately not repeated here). `.specs` is a tracked directory (63 files); adding these two in the release commit re-leaks exactly what E1–E4 removed, violating the spec’s “no private SSID/MAC/IP … in tracked files” constraint and RK-4. | Exclude these two files from the commit or redact their mappings to role aliases; add a staged-tree privacy grep (not only `docs/validation/`). |
| **D5** | **Medium** | **“Sustained” tripwires are 2 h/1 h, not the spec’s ≥6 h; T-K1b can never fire** | `soak_analyze.py:140` (`TK1_SUSTAINED_HOURS=2`), `:1138-1143` (T-W1 any hour), `:1129-1130` (T-K1b always `insufficient-data`); doc `:350,357-359` | Spec §5 preamble says thresholds are “sustained ≥ 6 h unless stated”; the T-K1/T-W1 rows say “sustained”. A 2 h tag burst or a single-hour WLAN spike can fire a firmware-arming tripwire. The doc claims kpd-counter/`/proc/interrupts` corroboration and matching interval drain, but the analyzer reads neither; a T-K1b case (drop counter advances) is misreported as T-K1 and would arm D48 instead of the `kpd_glitch_ms` field experiment. Evidence: `history-storm` fires T-K1 at 2 h. | Use a 6 h sustained window (or amend the spec explicitly); parse the sidecar counter deltas to distinguish T-K1/T-K1b; check matching drain for T-W1; update fixtures/tests. |
| **D6** | **Medium** | **v2 A-START uses charging-phase maximum, and silently disappears when the CSV has no pre-t0 rows** | `soak_analyze.py:1646-1652`; doc `:64-68` | N1 says A-START = first discharging sample ≥99 %. v2 end-window rows are low, so Forge uses pre-t0 max (defensible), but if the CSV contains only end-window rows (the S-START-4 charging file is separate), `pre` is empty → `a_start=None` → no `INVALID_START`. The doc still describes the first-discharging rule, which is false for v2. A bad start can then pass P1/P2. | Document the v2 rule; require charging-phase rows in the same CSV or add a second input; fail/`not-evaluated` when no pre-t0 evidence; add a test. |
| **D7** | **Medium** | **One `--csv` cannot accept the two-file charging/end-window split the protocol describes** | `soak_analyze.py` `build_parser` (`--csv` single); doc `:61` (9-column charging), `:169-171` (v2 end-window), `:696` (one `<run>/samples.csv`) | S-START-4 tells the operator to run the existing 9-column sampler while charging; §4.1 says v2 for charging too; the gate invocation takes one CSV. A 9-column header plus v2 rows makes `csv_is_v2` false, and A-START then fails on the first end-window row. A future operator will trip on this. | Specify one canonical file (prefer v2 for all phases) or add a repeatable/extra CSV option; update the checklist and add a split-file test. |
| **D8** | **Medium** | **EXP-S1 test tolerance is ±0.5 pt, not G-B7’s ±0.1 pt; expected inconclusive tuple is off** | `tests/soak/test_soak_analyze.py:248` | G-B7 requires per-leg fractions to ±0.1 pt; the test uses `abs=0.5` and `(5,10,10)` while the actual fixture ground truth is `(5,10.5,10.5)`. A 0.4-pt regression would pass. Actual analyzer output is exact, so the gate itself passes, but the suite alone does not enforce it. | Use `abs=0.1` and `(5.0,10.5,10.5)`; keep the README/independent ground truth. |
| **D9** | **Medium** | **CSV STALL/CLIFF rules diverge from the document/spec** | `soak_analyze.py:63` (`STALL_MIN_SAMPLES=4`), `:406` (identical level+voltage), `:427` (pairwise cliff); doc `:329` | Doc: STALL = level flat ≥4 h while volt decays ≥30 mV; CSV: 4 consecutive identical samples (~1.5 h at 30 min) with **identical** voltage. Run-1’s 7-sample 3 h 07 m flat-voltage plateau is labeled STALL only by the legacy rule. Doc CLIFF is a run Σ≥15 pt; CSV is per consecutive pair. A future operator reading the doc would not recognize the run-1 annotation. | Document the legacy CSV rules next to the history rules, or align them; add a fixture that distinguishes the two. |
| **D10** | **Low** | `_SSID_RE` also matches `BSSID:` and emits a bogus SSID token | `soak_analyze.py:154` | `history-contaminated` findings include a bogus SSID token built from the planted BSSID plus `+running`. It still fails REDACT_REQUIRED, but the finding is misleading. | Use `(?<!B)SSID:` or a word-boundary SSID pattern. |
| **D11** | **Low** | **Duplicate/identical EXP-S1 boundary fixtures** | `tests/soak/fixtures/exp-s1-*.csv` | All 7 boundary CSVs are byte-identical (`1936bd34…`); three are intentional aliases per C1c/README. Harmless, but clutter. | Prune the aliases or keep only the canonical names; tests already use the canonical four. |
| **D12** | **Low** | History-only `run_class = "TRIPWIRE"` is outside the spec enum | `soak_analyze.py:1282`; doc `:280` | Documented as a replay convenience in N4/Forge stage B2; it is not used by the gate path. Defensible, but a strict enum reader may object. | Keep, but name it clearly as replay-only (or fold into a `tripwires` annotation). |
| **D13** | **Low** | H2 tolerance 120 s/5 % is implementation-added, not the spec’s clock rule | `soak_analyze.py:107-108`; doc `:195` | This is not the `|wallΔ − realtime| ≤ 5 min` rule; it compares H1 awake to H2 realtime−uptime. Annotative and plausible, but the doc presents it as normative. | Label it “implementation-defined, annotative” in N4. |
| **D14** | **Low** | Release-note overreach | `docs/releases/v1.0.6.md:46-50` | “Images Identical … ✅ Proven” only restates the v1.0.5 manifest; no v1.0.6 image artifact exists to hash. “not a genuine hold” is stronger than the run-1 JSON’s “consistent with … needs confirmation”. “measurements unchanged” cannot be verified because E1–E4 were never tracked. | Say “declared identical; no v1.0.6 artifact exists to hash”; say “measurements retained”; qualify the gauge hold. |
| **D15** | **Low** | E1–E4 are untracked at HEAD; “redacted in place” is unverifiable | `git log --all -- docs/validation/q5-soak-samples-run1-2026-12-16.csv` → empty; `git status` → `??` | The four artifacts are new to git, not edited tracked files. Their content is clean, so this is not a leak, but the release record should not claim in-place history remediation. | Add them in the release commit; note RK-4 history-rewrite is moot if they were never tracked. |
| **D16** | **Low** | Adopted-volume UUID remains in E4/CURRENT-STATUS | `docs/validation/v1.0.5-adb-verification-2026-12-16.json:21`; `CURRENT-STATUS.md:49` | Not in the specified MAC/IPv4/SSID set; if “serial-class” is read broadly, it is a persistent device identifier. | Alias it in E4; keep the operational UUID in CURRENT-STATUS only if the owner accepts it. |
| **D17** | **Low** | Forge stage-A report says “13 OFFLINE rows”; actual is 27 | `.specs/forge-v1.0.6-stageA-report.md:8` | The CSV/JSON agree on `rows_offline=27`, `rows_online=14`, `rows=41`; the report’s “13” is a typo. | Correct the report. |
| **D18** | **Low** | `make_fixtures.py` docstring says one contaminated fixture; there are two | `tests/soak/make_fixtures.py:11-13` | `history-contaminated.txt` is also deliberately contaminated (README is correct). | Say “two” or “privacy-csv.csv and history-contaminated.txt”. |

## Adversarial Findings (numbered)

1. **Forge behaviours not in the spec enum.**
   - history-only `run_class="TRIPWIRE"`: **defensible** as a replay convenience; documented in N4 and not used by the gate path (D12, Low).
   - CLIFF runs split at a 15-min step gap: **defensible** for history where level steps can be seconds apart; the spec does not define run boundaries. Low.
   - EXP-S1 exoneration checked before the 3× band: **defensible** because the bands overlap when A1 < 2.5 pt; documented in `_exp_verdict`. Low.
   - v2 A-START uses charging-phase rows: **defensible for v2** (end-window rows are at 5–20 %), but **undocumented** and it silently yields `a_start=None` when there are no pre-t0 rows (D6, Medium).
   - T-HW “clear” on a volt trace that only logs on change: **NOT defensible.** A missing/stale reading is not 0.0 mA; the spec explicitly routes a coarse channel to `insufficient-data` (D1, High). The real 36 h H1 demonstrates the false clear.
   - H2 tolerance 120 s/5 % vs the spec’s `|wallΔ − realtime| ≤ 5 min`: **not a contradiction** — they measure different things — but it is an implementation-added tolerance and should be labelled as such (D13, Low).

2. **Duplicate fixtures.** The seven EXP-S1 boundary CSVs are byte-identical (`1936bd34…`); three are intentional aliases for Forge’s self-check, documented in the README. No functional duplicate histories. **Clean enough; pruning the aliases is nice-to-have** (D11, Low).

3. **Privacy leakage.** Scope (`tests/soak`, `docs/validation`, `docs/releases/v1.0.6.md`, `CURRENT-STATUS.md`) is clean: only the five allow-listed forms plus the two intentional contaminated fixtures (documentation-range fake MAC/SSID/IP values). **But:** the analyzer verdict leaks app identifiers (D3, High), and the pending `.specs/forge-v1.0.6-stageA-*` files leak the real SSID/BSSID/MAC/IP/hostname (D4, High). `CURRENT-STATUS.md` retains only the partial OUI `00:08:22:xx` (pre-existing historical text, not a full MAC). The E4/CURRENT-STATUS adopted-volume UUID is a residual if “serial-class” is read broadly (D16, Low).

4. **Factual overreach / spec contradictions.** The release note’s “Images Identical ✅ Proven” is a restatement of the v1.0.5 manifest, not a verification of a v1.0.6 artifact; “not a genuine hold” is stronger than the evidence (D14, Low). The doc’s A-START paragraph is false for v2 (D6), its STALL/CLIFF prose does not match the CSV analyzer (D9), and the single-CSV invocation conflicts with the 9-column-charging/14-column-end-window split (D7). The T-K1/T-W1 “sustained” implementation is 2 h/1 h against the doc’s ≥6 h (D5). These are exactly the traps a future operator would hit.

5. **Test quality.** The run-1 replay pin is strong and would fail on a broken analyzer (concrete rows, plateau length, cliff endpoints, death bracket, `no_reset`, class list). The EXP-S1 pin is loose (±0.5 pt, D8). Worse, `test_history_pass_pulls` and `test_history_no_volt` assert `T-K1 == "clear"` and `T-HW == "clear"` on fixtures that contain no event-family tags and 0.0 mA synthetic sleep current — the tests enshrine D1/D2 and will block the correct fix. There is no test for a sparse `volt=` trace, no test for the v2 null-A-START case, and no test that the verdict JSON is free of app identifiers.

6. **Scope.** **PASS.** Only `CURRENT-STATUS.md` is modified among tracked files (`git diff --stat` = 1 file, 3 insertions, 1 deletion). No kernel, boot/system image, framework, manifest, `build/`, `patches/` or script change; no `D48`/`kernel-d48`/`88_*` files; no v1.0.6 manifest or package. The new files are docs/tests/specs. The `build/test_wifi_mac.py` D47 fixture is untouched, as the spec requires.

## Release Recommendation

**Requires Significant Fixes — not ready to commit/release as-is.**

The seven gates are replayed and mostly pass, and the current evidence/docs are clean. However, the release’s core deliverable is a trustworthy soak analyzer, and it currently:
- falsely exonerates the two most important tripwires (T-HW, T-K1) on the only real history artifact;
- writes app identifiers into the verdict JSON the protocol tells the operator to commit;
- would be accompanied by `.specs` reports that re-leak the pre-redaction network identifiers.

### Must-fix before commit/release

1. **D1/D2:** T-HW and T-K1 must return `insufficient-data` when their channel is absent/too coarse; add sparse-volt and no-event-tag tests; update the fixtures/tests that currently pin the false clears.
2. **D3:** sanitize app identifiers in the verdict (wake reasons/tags) or add them to the privacy lint; add a test.
3. **D4:** exclude or redact `.specs/forge-v1.0.6-stageA-report.md` and `stageA-task.md`; run a staged-tree privacy grep.
4. **D6/D7:** resolve the v2 A-START / two-file CSV ambiguity so a bad start cannot silently pass; document the chosen rule.
5. **D8:** tighten the EXP-S1 pin to ±0.1 pt and the real `(5,10.5,10.5)` ground truth.
6. Re-run G-B1..G-B7 after the fixes; do not commit the current analyzer as a gate tool.

### Nice-to-have

- D5: align T-K1/T-W1 “sustained” with ≥6 h, parse the sidecar counters, and distinguish T-K1/T-K1b.
- D9: document or align the legacy CSV STALL/CLIFF rules.
- D10: fix the `BSSID`/SSID regex.
- D11/D12/D13: prune the EXP-S1 aliases; label the replay-only `TRIPWIRE` class; label the H2 tolerance as implementation-defined.
- D14/D15/D16/D17/D18: release-note wording, add E1–E4 in the commit, consider aliasing the adopted-volume UUID, correct the two report/docstring typos.

## Evidence Appendix (commands and real output)

```
$ python3 -m pytest tests/soak/test_soak_analyze.py -q
...................                                                      [100%]
19 passed in 2.39s

$ python3 -m pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q
...
ERROR tests/test_delta_wifi_rejoin.py::test_input_sha_mismatch_aborts
... (12 errors: fixture 'tmp' not found)
1 passed, 12 errors in 0.04s
# Both files unchanged vs HEAD; standalone:
$ python3 tests/test_delta_wifi_rejoin.py   -> 7/7 PASS
$ python3 tests/test_delta_zram.py          -> 6/6 PASS

$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id run1-replay --out /tmp/k-run1-a.json
$ sha256sum /tmp/k-run1-a.json /tmp/k-run1-b.json
62845dc82ca29aa3f27db3c16f721882567ebbe70331139bbbc17a389ecae955  /tmp/k-run1-a.json
62845dc82ca29aa3f27db3c16f721882567ebbe70331139bbbc17a389ecae955  /tmp/k-run1-b.json
# verdict: INVALID_START [INVALID_START, FAIL-exhaustion]; rows 41/online 14/offline 27/bad 0;
# stall n=7; cliff 63->40; offline 2026-12-17T04:29:48-0600; death 2026-12-17T04:14:18-0600; no_reset true.

$ grep -RInE '([0-9a-f]{2}:){5}[0-9a-f]{2}|192\.168\.' docs/validation/
# only aa:bb:cc:dd:ee:ff (15) and 02:00:00:00:00:00 (15)

$ python3 tests/soak/soak_analyze.py --csv tests/soak/fixtures/privacy-csv.csv --run-id p --out /tmp/kc.json
REDACT_REQUIRED {'findings': [{'kind': 'ipv4', ...}, {'kind': 'mac', ...}], 'ok': False}  rc=2
$ python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-contaminated.txt --run-id h --out /tmp/kh.json
REDACT_REQUIRED {'findings': [{'kind': 'mac', ...}, {'kind': 'ssid', ...}], 'ok': False}  rc=2

$ wc -l docs/validation/soak-gate-48h.md
724 docs/validation/soak-gate-48h.md
# 4/4 2026-12-18 awake-table rows match spec verbatim; withdrawn /proc/uptime quote present verbatim.

$ python3 - <<'PY'
import json, re
m = json.load(open('manifests/release-v1.0.5.json')); t = open('docs/releases/v1.0.6.md').read()
print('ALL', all(re.search(rf'\|\s*`{re.escape(n)}`\s*\|\s*{v["bytes"]}\s*\|\s*`{v["sha256"]}`', t) for n, v in m['firmware_files'].items())
      and m['bundle']['filename'] in t and m['bundle']['sha256'] in t)
print('hashes', len(set(re.findall(r'\b[0-9a-f]{64}\b', t))),
      'all known', set(re.findall(r'\b[0-9a-f]{64}\b', t)) <= {v['sha256'] for v in m['firmware_files'].values()} | {m['bundle']['sha256']})
PY
ALL True
hashes 4 all known True
$ git diff --stat      -> CURRENT-STATUS.md | 4 +++- ; 1 file changed, 3 insertions(+), 1 deletion(-)

# G-B7:
history-pass: class PASS, awake 6.0, M-SLEEPCUR 0.0, T-HW clear, T-K1 clear
history-no-volt: M-SLEEPCUR {'status':'insufficient-data'}, T-HW insufficient-data, M-AWAKE 6.0, M-DRAIN warn False, T-K1 clear
observe: OBSERVE ['OBSERVE'], silence violated, 1 evidence, p1/p2/p3 annulled
exp transient: sampler_convicted_transient  A1/B/A2 5.0/50.0/5.0
exp exonerated: sampler_exonerated          10.0/10.0/10.0
exp persistent: sampler_persistent_contamination 5.0/50.0/50.0
exp inconclusive: inconclusive              5.0/10.5/10.5
# independent parser matched all four to 0.1 pt.

# Real H1 (scratch, read-only):
FAIL-exhaustion span 129628.933 awake 19.55
M-SLEEPCUR: voltage-slope back-out over 11 slept interval(s) >= 30 min; median implied 0.0 mA (RK-9)
tripwires: T-HW clear, T-K1 clear, T-G1 clear, T-K1b/T-W1 insufficient-data
grep -c event0 q5-bst-history.txt -> 0
wake_reasons include third-party app package identifiers (podcast/music apps; names omitted here)

# Sparse-volt synthetic (1 volt token / 147 lines):
M-SLEEPCUR: 72 slept interval(s), median implied 0.0 mA; T-HW clear
```
