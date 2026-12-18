# Karen — v1.0.6 re-validation after FX1 + FX2

Date: 2026-12-18. Repo: `/home/yetisoldier/projects/timmkoo-q5-lithium7-fork`.
Scope: offline only (no device/adb/network). Read-only except `/tmp/karen-reval/` and this report.
Baseline: `.specs/karen-v1.0.6-report.md` (FAIL, D1–D18); fixes `.specs/forge-v1.0.6-fx1-report.md`,
`.specs/forge-v1.0.6-fx2-report.md`; gate spec `.specs/bob-v1.0.6-power-soak-spec.md` §7.1.
(The live device IPv4 found in D4 is masked to `192\.168\.1\.xx` in this report; the source files hold it in full.)

## Executive Summary

Overall Status: **WARN**
Overall Risk: **Medium**
Confidence: **High**

**One line:** all seven gates G-B1..G-B7 pass and 14 of 18 defects are closed, but one High privacy
residual (the pre-redaction device IPv4, still verbatim in two staged `.specs` files) blocks committing
the staged set as-is; no code or gate defect remains.

The FX1 analyzer changes behave as claimed: the real 36 h trace now degrades T-HW/T-K1 to
`insufficient-data` instead of a false clear, the verdict aliases app/uid identifiers, the sustained
rule is ≥ 6 flagged hours in ≤ 8 h, `--csv` is repeatable and the no-pre-t0 case is
`INVALID-START-EVIDENCE`. FX2's fixtures regenerate byte-identically and the suite is 26/26 green.
The run-1 replay is byte-identical to my first review (`62845dc8…`), so FX1/FX2 caused no regression.

## Gate table (G-B1..G-B7)

| Gate | Verdict | Evidence (command → real output) |
|---|---|---|
| **G-B1** | **PASS** | `python3 -m pytest tests/soak/test_soak_analyze.py -q` → `26 passed in 2.52s`. Broader `pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q` → `1 passed, 12 errors` (pre-existing `fixture 'tmp' not found`; both files unmodified). Standalone → `7/7 PASS`, `6/6 PASS`. |
| **G-B2** | **PASS** | Two runs on `docs/validation/q5-soak-samples-run1-2026-12-16.csv` → `62845dc82ca29aa3f27db3c16f721882567ebbe70331139bbbc17a389ecae955` both; `cmp` clean. Verdict: `INVALID_START ['INVALID_START','FAIL-exhaustion']`; `rows 41 / online 14 / offline 27 / bad 0`; `stall_plateaus[0] n_samples=7 level 72 volt 3589` (`21:14:58→00:21:48`); cliff `63→40` (`-26 mV`) plus disclosed `40→15`; `offline_start_ts 2026-12-17T04:29:48-0600`; `death_estimate 2026-12-17T04:14:18-0600` (window `03:58:48..04:29:48`); `start.no_reset true`. |
| **G-B3** | **PASS** | `grep -RInE '([0-9a-f]{2}:){5}[0-9a-f]{2}|192\.168\.' docs/validation/` → only `aa:bb:cc:dd:ee:ff` (15) and `02:00:00:00:00:00` (15); no live MAC/IPv4/SSID. `privacy-csv.csv` → rc=2 `REDACT_REQUIRED` findings `ipv4 203.0.113.9`, `mac de:ad:be:ef:12:34`; `history-contaminated.txt` → rc=2 findings `mac …`, `ssid cafe-guest`. |
| **G-B4** | **PASS** | Audit of `docs/validation/soak-gate-48h.md` (762 lines): S-START-1..5 all present; all 14 v2 columns; every spec threshold value-identical (5 min clock, P1 172800 s, P3 ≥90 %, M-SLEEP 85 %, M-AWAKE 11 %, M-DRAIN ≥3 steps + 75 mV/h, M-GAUGE 4 h/30 mV and 15 pt/50 mV, M-SAMPLER 20 s/250 mAh, M-SLEEPCUR 15 mA + 2400/800 formula, T-K1 60 s/600, T-W1 4/10 min, T-G1 3 CLIFF/70 %/2400, EXP-S1 3×/+5 pt/3 h); all classes incl. `INVALID-START-EVIDENCE`; 2026-12-18 awake table 4/4 rows verbatim (line 539-542); withdrawn `/proc/uptime` quote verbatim (line 520-530). The prior prose mismatches (v2 A-START, STALL/CLIFF, sustained) are now documented. |
| **G-B5** | **PASS** | Programmatic pin check → `pins ALL True`; bundle filename/SHA-256 present; `hashes 4 all known True`; `TEST` stated twice. (Doc nit N3: release note still says the gate document is "724 lines"; actual 762.) |
| **G-B6** | **PASS** | `git --no-pager diff CURRENT-STATUS.md` → exactly one dated block insertion + the `Pending` line rewrite; `1 file changed, 3 insertions(+), 1 deletion(-)`; all prior content intact; no other tracked modification. |
| **G-B7** | **PASS** | Analyzer: `history-pass` 6.0 % awake, `history-storm` 20.0 %, `history-no-volt` 6.0 %; independent parser (no analyzer import) awake sums 10368.0 s / 34560.0 s ⇒ **6.000 % / 20.000 %** over 48 h. EXP-S1 → `sampler_convicted_transient (5.0,50.0,5.0)`, `sampler_exonerated (10.0,10.0,10.0)`, `sampler_persistent_contamination (5.0,50.0,50.0)`, `inconclusive (5.0,10.5,10.5)`; independent per-leg parse matched all four exactly. OBSERVE fixture → `OBSERVE`, `silence_check=violated`, `p1/p2/p3=annulled`, one `csv_row` evidence. No-volt → M-SLEEPCUR/T-HW `insufficient-data`, awake/level/warn unchanged. Test pin now `abs=0.1` with `(5.0,10.5,10.5)`. |

## Defect closure (D1..D18)

| ID | Status | Evidence |
|---|---|---|
| **D1** | **FIXED** | Real 36 h H1 → `M-SLEEPCUR {'status':'insufficient-data','fresh_intervals':0,'detail':'0 fresh volt interval(s) (need 3)…'}`, `T-HW insufficient-data`. `history-sparse-volt.txt` (1 `volt=`) → M-SLEEPCUR/T-HW `insufficient-data`. `history-pass` + pulls + H2 → `M-SLEEPCUR 47.89` (numeric), `T-HW fired`. Freshness constants at `soak_analyze.py:139-142`; min-3 gate at `:1228-1235`. |
| **D2** | **FIXED** | `history-pass.txt` (wake locks, no `eventN`) → `T-K1 insufficient-data`; `history-no-volt.txt` → same. `history-storm.txt` → `T-K1 fired` (event0 sustained). Event-family key at `soak_analyze.py:1284-1298`. |
| **D3** | **FIXED** | `history-pass` verdict: `"com.example" not in raw`, `<app:`/`<uid:` present, aliases `u0a... → <uid:N>`; two runs byte-identical. Real H1 verdict: aliases `<app:1..4>`/`<uid:1..4>`; only retained dotted tokens are the allow-listed `com.android.internal…`/`com.android.server…`; no `u0a` remains. |
| **D4** | **PARTIAL (High — commit blocker)** | SSID/BSSID/MAC/hostname are now `<redacted-*>` placeholders. **But** the pre-redaction device IPv4 is still verbatim (escaped) in both files: `grep -nE '192\\\.168' .specs/forge-v1.0.6-stageA-*.md` → `stageA-report.md:22` and `stageA-task.md:36`, inside the verification grep pattern (`192\.168\.1\.xx`, full last octet in file). R7 forbids private IP in tracked files; `.specs` is tracked (63 files) and neither file is ignored. Wider v1.0.6 scan: no other live MAC/IP/SSID/hostname (the `10.1.2.3`, `aa:bb:…:01`, `11:22:…:66` hits are synthetic fixture values). |
| **D5** | **PARTIAL** | Sustained fixed: `TK1_SUSTAINED_HOURS=6`, `TK1_SUSTAINED_WINDOW_HOURS=8`, one `_sustained_hours()` used by T-K1 and T-W1; `pytest -k sustained` → `1 passed` (5 h → `clear`, 6 h → `fired`); `history-storm` still fires. Docs match code (§8 says 6 flagged hours in ≤ 8 h; T-K1/T-W1 read H1 tags only). **Residual:** T-K1b is still always `insufficient-data` (drop counter not parsed), so a kpd-filter case is reported as T-K1 and would arm D48 rather than the `kpd_glitch_ms` experiment. Documented as such; severity now Low. |
| **D6** | **FIXED** | v2 end-window-only CSV → `INVALID-START-EVIDENCE ['INVALID-START-EVIDENCE','FAIL-exhaustion']`, `a_start null`, reason exactly `A-START: no charging-phase rows (ts<=t0) in the supplied CSV(s)`; precedence at `soak_analyze.py:2002-2012`. Doc §3 distinguishes the v2 charging rule from the legacy first-discharging rule and documents missing-evidence. |
| **D7** | **FIXED** | `--csv` is `action="append"`; real mixed split tested: 9-column `charging-phase.csv` + v2 `end-window.csv` + `run-header.json` → `PASS`, `t0_source run-header`, `a_start True anchor 100`, `P1 172800`, `P2 2`, `P3 pass`, 8 rows. Doc §15 shows the two-`--csv` invocation and mandates `run-header.json`. (Deviation: the unit test reuses one file; the mixed shape was verified here manually.) |
| **D8** | **FIXED** | `test_soak_analyze.py:256` uses `abs=0.1`; inconclusive expected tuple `(5.0,10.5,10.5)` at `:233`; actual output `5.0/10.5/10.5`. `pytest -k "sparse_volt or sanitizes"` → 2 passed. |
| **D9** | **FIXED** | Doc M-GAUGE row (line 352) now lists the history rule and, separately, the legacy CSV rule: STALL = ≥4 consecutive identical level+voltage; CLIFF = any consecutive pair ≥15 pt against ≤50 mV. Matches `STALL_MIN_SAMPLES=4`, `CLIFF_MIN_DROP_PT=15`, pairwise code. |
| **D10** | **FIXED** | `_SSID_RE = (?<![A-Za-z0-9])SSID:…` (`:169`); contaminated history → exactly one `ssid` finding `cafe-guest`, no BSSID-derived token (`test_ssid_regex_not_bssid` passed). |
| **D11** | **FIXED** | Alias CSVs `exp-s1-exon.csv`, `-persist.csv`, `-incon.csv` deleted; the four canonical leg CSVs remain. They are byte-identical by design (same A1/B/A2 boundaries; the histories carry the difference). |
| **D12** | **FIXED** | Doc line 302: `run_class="TRIPWIRE"` is "a history-only replay convenience, not a gate class". |
| **D13** | **FIXED** | Doc H2 row (line 217): "implementation-defined, annotative tolerance of 120 s or 5 % … never changes the verdict". |
| **D14** | **FIXED** | Release note now says "no v1.0.6 image artifact exists to hash", "measurements retained", and "consistent with a gauge artefact; needs confirmation" (lines 5, 9, 36, 46). Two new doc nits N2/N3 below. |
| **D15** | **OPEN (Low)** | `git log --all --oneline -- docs/validation/<E1..E4>` → 0 commits for all four; they are still `??` new files. Release note line 25 still says "the tracked run-1 CSV, run JSON, … were replaced in place" — not true until they are added. |
| **D16** | **PARTIAL (Low)** | E4 now has `"path": "/mnt/expand/<adopted-volume-uuid>"`; `CURRENT-STATUS.md:49` still carries the operational UUID `c9c65e1c-…` (FX2 deviation 3: out of the listed file scope). |
| **D17** | **FIXED** | `.specs/forge-v1.0.6-stageA-report.md:8` → "27 OFFLINE rows intact" (was 13). |
| **D18** | **FIXED** | `make_fixtures.py:12-13` → "The two deliberately contaminated fixtures (`privacy-csv.csv` and `history-contaminated.txt`)". |

Count: **14 FIXED, 3 PARTIAL, 1 OPEN** (D4 High; D5/D16 Low; D15 Low).

## New defects

| ID | Severity | Location | What / fix |
|---|---|---|---|
| **N1** | **Medium** (privacy, run-2 risk) | `docs/validation/soak-gate-48h.md` §4.4/§15 + `soak_analyze.py:420-433`; V-END commit rule | The verdict is sanitized, but the **committed H1/sidecars are not**: they are copied verbatim per V-END. The real H1 contains `<app-id-A>` (92), `<app-id-B>` (59), `<app-id-C>` (31); the lint flags only MAC/IPv4/SSID and reports `ok: true` on that file. Fix: redact/alias app/uid tokens in H1 and wakelock sidecars before commit, or add them to the lint with a documented framework allow-list. |
| **N2** | **Low** | `docs/releases/v1.0.6.md:59` | T-K1 row still lists "with the kpd glitch-drop counter delta flat and mtk-kpd `/proc/interrupts` flat or slow" as part of the firing condition; the analyzer (and gate doc §8) reads H1 tags only. Fix: say the counter/interrupt deltas are operator corroboration, not analyzer inputs. |
| **N3** | **Low** | `docs/releases/v1.0.6.md:44` | "`docs/validation/soak-gate-48h.md` present (724 lines)"; actual `wc -l` = 762. Fix the number (or drop it). |
| **N4** | **Low** (test coverage) | `tests/soak/test_soak_analyze.py` | No test pins a numeric M-SLEEPCUR below the 15 mA threshold (`T-HW clear`) and none pins `T-W1 fired`. `history-pass` now yields 47.89 mA / `T-HW fired`, so the "numeric and clear" branch is unexercised. Fix: one low-current history fixture (≤ 10 mA) asserting T-HW `clear`, and one WLAN/MT662x sustained fixture asserting T-W1 `fired`. |
| **N5** | **Low** (doc + methodology) | `soak_analyze.py:139-142`, doc M-SLEEPCUR row (line 353) | The 300 s endpoint freshness and ≥3 fresh-interval minimum are not documented in N4. On the real 36 h trace there are 11 slept intervals ≥30 min but 0 fresh endpoints (readings ~45-60 min apart), so M-SLEEPCUR/T-HW will always be `insufficient-data` on real data — correct per RK-9, but the primary T-HW channel is effectively unavailable for run 2. Document the constants and let EXP-S1 decide whether to capture a denser `volt=` trace (or bracket/interpolate readings). |

## Regression, determinism, test quality

- **Run-1 verdict byte-stable:** hash `62845dc8…` is identical to the first report and across two FX1/FX2 runs. No analyzer regression on the gate evidence.
- **Fixtures deterministic:** copied `tests/soak` to `/tmp`, ran `make_fixtures.py`, `diff -r` against the repo → `FIXTURES-BYTE-IDENTICAL` (no wall clock, no randomness).
- **No new privacy leak in scope:** `docs/validation/` still contains only the documented placeholders; the new fixtures use fictional values (`home-net`, `02:00:…`, `com.example.podcast`). The only live leak is D4, in `.specs`.
- **Tests assert behaviour, not tautologies:** every test runs the real CLI in a subprocess and asserts concrete JSON (rows, plateaus, cliffs, death bracket, classes, per-leg fractions, aliases). The sustained test builds two histories (5 h vs 6 h). Gaps are N4, not tautologies.

## Scope check

- Tracked modifications: **`CURRENT-STATUS.md` only** (`git diff --name-only`; `1 file changed, 3 insertions(+), 1 deletion(-)`).
- No firmware/kernel/manifest/build/patches change; no `release-v1.0.6.json` (manifest list ends at v1.0.5); no D48 files (the `find -iname '*d48*'` hits are donor git pack names and a cacert).
- Untracked additions are docs/tests/specs only (`.specs/`, `docs/releases/v1.0.6.md`, `docs/validation/*`, `tests/soak/`).

## Release recommendation

**Ready with Minor Fixes — do not commit the staged set until D4 is fixed.**

**Blocking (must do before commit):**
1. **D4:** remove the pre-redaction device IPv4 from `.specs/forge-v1.0.6-stageA-report.md:22` and
   `.specs/forge-v1.0.6-stageA-task.md:36` (replace it with `<redacted-ip>`), or exclude those two files
   from the release commit. Then re-run the staged-tree grep, not only `docs/validation/`.

**Recommended (non-blocking):**
2. N2/N3: correct the two release-note statements (T-K1 corroboration wording; 762 lines).
3. N1: decide and document the H1/sidecar app-identifier policy before run 2 commits those artifacts.
4. N4/N5: add the numeric-clear and T-W1-fired tests; document the 300 s/3-interval M-SLEEPCUR rule.
5. D15: add E1–E4 in the release commit (or change "tracked … replaced in place" to "new files redacted before first commit").
6. D16: alias the CURRENT-STATUS UUID if "serial-class" is read broadly; otherwise record owner acceptance.

The seven offline gates are green; the analyzer is now trustworthy on the exact failure modes that
made the first review FAIL. The only thing standing between this tree and a clean release commit is a
two-line privacy redaction.

## Evidence appendix (commands, abbreviated output)

```
$ python3 -m pytest tests/soak/test_soak_analyze.py -q
26 passed in 2.52s
$ python3 -m pytest tests/test_delta_wifi_rejoin.py tests/test_delta_zram.py -q
1 passed, 12 errors in 0.04s          # pre-existing 'tmp' fixture; files unmodified
$ python3 tests/test_delta_wifi_rejoin.py  -> 7/7 PASS
$ python3 tests/test_delta_zram.py        -> 6/6 PASS

$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id run1-replay --out /tmp/karen-reval/run1-a.json   # twice
62845dc82ca29aa3f27db3c16f721882567ebbe70331139bbbc17a389ecae955  (both; cmp clean)
run_class INVALID_START; run_classes ['INVALID_START','FAIL-exhaustion']; rows 41/14/27/0;
stall n=7 level 72 volt 3589; cliff 63->40; offline 04:29:48; death 04:14:18; no_reset true

$ ... --history ~/.hermes/cache/scratch/q5-bst-history.txt
tripwires {'T-G1':'clear','T-HW':'insufficient-data','T-K1':'insufficient-data',
           'T-K1b':'insufficient-data','T-W1':'insufficient-data'}
M-SLEEPCUR {'status':'insufficient-data','fresh_intervals':0,...}
two runs byte-identical 289b1939...

$ ... --history tests/soak/fixtures/history-pass.txt --csv .../history-pass-pulls.csv \
    --h2 .../history-pass-h2.txt
PASS; M-SLEEPCUR 47.89; T-HW fired; T-K1 insufficient-data; h2 crosscheck True
$ ... --history tests/soak/fixtures/history-sparse-volt.txt   -> M-SLEEPCUR/T-HW insufficient-data
$ ... --history tests/soak/fixtures/history-storm.txt         -> T-K1 fired; awake 20.0
$ ... --history tests/soak/fixtures/history-no-volt.txt       -> M-SLEEPCUR/T-HW/T-K1 insufficient

$ ... --exp-s1 --legs exp-s1-transient.csv    --history history-exp-flip.txt    -> (5.0,50.0,5.0)
$ ... --exp-s1 --legs exp-s1-exonerated.csv   --history history-exp-exon.txt    -> (10.0,10.0,10.0)
$ ... --exp-s1 --legs exp-s1-persistent.csv   --history history-exp-persist.txt -> (5.0,50.0,50.0)
$ ... --exp-s1 --legs exp-s1-inconclusive.csv --history history-exp-incon.txt   -> (5.0,10.5,10.5)
# independent parser: A1/B/A2 5.000/50.000/5.000, 10/10/10, 5/50/50, 5/10.500/10.500

$ ... --csv /tmp/karen-reval/endwin-only.csv
INVALID-START-EVIDENCE; a_start null; "A-START: no charging-phase rows (ts<=t0) ..."
$ ... --csv /tmp/karen-reval/split/charging-phase.csv --csv .../end-window.csv \
    --sidecar-dir /tmp/karen-reval/split/sidecars
PASS; t0_source run-header; a_start True anchor 100; P1 172800; P2 2; P3 pass

$ git diff --name-only
CURRENT-STATUS.md
$ git log --all --oneline -- docs/validation/q5-soak-samples-run1-2026-12-16.csv  -> (empty)
$ grep -nE '192\.168' .specs/forge-v1.0.6-stageA-report.md .specs/forge-v1.0.6-stageA-task.md
...:22: ... |192\.168\.1\.xx| ...      # full last octet in file
...:36: ... |192\.168\.1\.xx| ...
```

