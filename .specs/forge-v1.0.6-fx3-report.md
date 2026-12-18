# Forge — v1.0.6 FX3 report (Karen re-validation residuals)

Date: 2026-12-18
Task: `.specs/forge-v1.0.6-fx3-task.md` / `.specs/karen-v1.0.6-revalidation.md` (N1–N5, D15, release-note wording)
Scope: test fixtures, analyzer privacy lint, docs, release note. No firmware, kernel, manifest or build change.

## Summary

All requested residuals are closed:

- **N4 root cause:** `history-pass` is now a genuine clean PASS. Its `volt=` step was reduced from 10 mV to 1 mV per awake window, so the slept-interval slope is ~1.6 mV/h and M-SLEEPCUR is **4.79 mA** (was 47.89 mA / `T-HW fired`). Awake fraction stays exactly 6.0 % and the H2 realtime−uptime matches the H1 awake sum exactly (10368 s, delta 0 s).
- **N4 coverage:** added `test_sleepcur_numeric_clear`, `test_tw1_fired` and the `history-wlan-storm.txt` fixture.
- **N1:** priva-lint now flags package-shaped tokens (`app_id`) outside the documented framework allow-list, in CSV, H1, H2, run-header and sidecar text.
- **N5:** gate doc documents the 300 s endpoint freshness and ≥3-fresh-interval minimum, plus the `insufficient-data`-by-design note for sparse real traces and EXP-S1's role.
- **N2/N3:** release-note T-K1 row reworded (counter/interrupt deltas are operator corroboration) and the line count corrected to the real `wc -l` (**785**).
- **D15:** release note now says the run-1 artifacts are new, untracked files redacted before their first commit (not "replaced in place").
- **Fixtures README:** regenerated from `make_fixtures.py` with the real verdicts/numbers, including the new WLAN fixture and the numeric-clear pass fixture.

Run-1 replay is unchanged: `62845dc8…` (same hash as Karen's review). Test suite is green: **29 passed**.

## Changes by item

### 1. `history-pass` clean PASS (N4 root cause)

`tests/soak/make_fixtures.py`, `_pass_events()`: voltage decrement changed
`10 mV` → `1 mV` (still on two of every three window `-running` lines). The
voltage step lands at the start of the following sleep gap, so the gap endpoint
readings differ by 1 mV over ~37 min:

- slope ≈ 1.6 mV/h → `implied_mA = 1.6 × 2400 / 800 ≈ 4.8 mA` (≤ 5 mA, ≤ ~1.7 mV/h)
- 24 fresh slept intervals (≥ 3 required)
- awake window lengths unchanged → awake fraction still **6.0 %**
- H2 line unchanged → `realtime − uptime = 10368 s` equals the H1 awake total
- level decay unchanged → M-SLEEP/M-AWAKE/M-DRAIN/M-GAUGE unaffected
- T-HW now **clear** (numeric 4.79 mA < 15 mA)

### 2. N4 tests + fixture

- `history-wlan-storm.txt` (new, generated): 48 h history whose first 8 h hold
  a `WLAN AHB ISR` lock 300 s (5 min) in each hour, i.e. 8 flagged hours inside
  one 8 h window. A final event at the 48 h mark keeps P1 valid, so the run is
  `TRIPWIRE`, not a short exhaustion trace.
- `test_tw1_fired`: asserts `T-W1 fired` and the tag is present.
- `test_sleepcur_numeric_clear`: asserts M-SLEEPCUR is numeric, `0 ≤ value < 15`,
  `T-HW == "clear"` and the run is `PASS` on the `history-pass` + pulls + H2
  invocation.

### 3. N1 — app identifiers in committed H1/sidecars

`tests/soak/soak_analyze.py`:

- added `_LINT_APP_ID_ALLOWLIST_PREFIXES = ("android.", "com.android.",
  "androidx.", "java.", "javax.", "dalvik.", "kotlin.", "kotlinx.",
  "com.example.")`.
- `privacy_lint()` now adds `{"kind": "app_id", "token": <token>}` for every
  `_APP_PACKAGE_RE` match not starting with an allow-listed prefix.
- The same lint already runs over every CSV, H1, H2, run-header and sidecar
  text before evaluation, so a hit returns `REDACT_REQUIRED` / exit 2.

Existing fixtures are clean: `history-pass.txt` carries only
`com.example.podcast` and `androidx.work.Job` (both allow-listed); the run-1 CSV
has no package-shaped tokens.

`test_app_id_lint` writes a history with `de.example.podcast` and asserts exit 2,
`run_class == REDACT_REQUIRED`, and exactly one `app_id` finding naming that
token.

Gate docs `docs/validation/soak-gate-48h.md`:

- §4.4 adds the `app_id` rule, the `<app-N>`/`<uid-N>` aliasing step and states
  the lint is the gate.
- §15 adds the same sanitization step before committing the end-window H1 and
  sidecars.

### 4. N5 — M-SLEEPCUR freshness documented

`docs/validation/soak-gate-48h.md`:

- M-SLEEPCUR row now states the 300 s endpoint freshness, the ≥ 3 fresh-interval
  minimum and that fewer intervals ⇒ `insufficient-data`, never a number.
- Added a note: on the real run-1 trace `volt=` tokens are ~45–60 min apart, so
  M-SLEEPCUR/T-HW read `insufficient-data` **by design**; EXP-S1's schema
  inventory decides whether run 2 can capture a denser `volt=` trace.

### 5. N2/N3 — release note

`docs/releases/v1.0.6.md`:

- T-K1 row: the kpd drop-counter and `/proc/interrupts` deltas are explicitly
  "operator corroboration, not analyzer inputs".
- Gate-document line count corrected from 724 to the real **785** (`wc -l`).
- Consequential accuracy: test count updated 26 → 29 (`29/29` and "29 passed")
  because FX3 added three tests.

### 6. D15 — release note wording

`docs/releases/v1.0.6.md` item 3 now says the run-1 CSV/JSON/charging CSV/ADB
JSON are new, untracked files whose identifiers were redacted before their first
commit; the first committed version carries only placeholders/aliases.

### 7. `fixtures/README.md`

Regenerated from `make_fixtures.py` (`README_TEXT`), including:

- `history-pass`: 1 mV steps, `M-SLEEPCUR 4.79 mA`, `T-HW clear`.
- new `history-wlan-storm.txt` row (`TRIPWIRE`, `T-W1 fired`, M-AWAKE 1.4 %).
- `app_id` allow-list / lint note.
- FX3 history notes (numeric-clear and WLAN storm).

## Verification (real output)

```
$ python3 tests/soak/make_fixtures.py
(no output; fixtures rewritten)

$ python3 -m pytest tests/soak/test_soak_analyze.py -q
.............................                                            [100%]
29 passed in 2.77s

$ python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt \
    --csv tests/soak/fixtures/history-pass-pulls.csv \
    --h2 tests/soak/fixtures/history-pass-h2.txt --run-id hp --out /tmp/hp.json
  && python3 -c "... print(run_class, T-HW, M-SLEEPCUR.value)"
PASS clear 4.79

$ python3 tests/soak/soak_analyze.py \
    --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt \
    --run-id real --out /tmp/real.json
rc=2
# run_class REDACT_REQUIRED; app_id findings:
# <app-id-B>
# <app-id-D>
# <app-id-E>
# <app-id-F>
# <app-id-G>
# <app-id-A>
# <app-id-C>
# <app-id-H>

$ python3 tests/soak/soak_analyze.py \
    --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id r1 --out /tmp/r1.json
  && python3 -c "print(json.load(open('/tmp/r1.json'))['run_class'])"
INVALID_START

$ # byte identity of the run-1 replay with Karen's run id
$ python3 tests/soak/soak_analyze.py \
    --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id run1-replay --out /tmp/r1a.json && sha256sum /tmp/r1a.json
62845dc82ca29aa3f27db3c16f721882567ebbe70331139bbbc17a389ecae955  /tmp/r1a.json

$ wc -l docs/validation/soak-gate-48h.md
785 docs/validation/soak-gate-48h.md
```

Fixture determinism re-checked by copying `tests/soak`, running
`make_fixtures.py` there and `diff -r` against the repo: `diff rc=0`
(byte-identical).

## Notes / deviations

- **Real scratch history now exits 2 `REDACT_REQUIRED`** on `app_id` findings.
  This is the intended N1 behaviour: the trace contains third-party package
  names (`<app-id-A>`, `<app-id-B>`, etc.). It must be
  aliased to `<app-N>`/`<uid-N>` before it is committed.
- The WLAN fixture is a 48 h trace (final event at 172800 s) rather than an
  8 h trace, so its P1 is valid and its class is `TRIPWIRE`; the sustained
  condition itself remains "≥ 6 flagged hours in ≤ 8 h".
- The release note's test count was updated to 29/29 as a direct consequence of
  adding the three N4 tests; this keeps the note truthful.

## Files touched

- `tests/soak/make_fixtures.py`
- `tests/soak/soak_analyze.py`
- `tests/soak/test_soak_analyze.py`
- `tests/soak/fixtures/` (regenerated: `history-pass.txt`,
  `history-no-volt.txt`, `history-sparse-volt.txt`, new `history-wlan-storm.txt`,
  `README.md`)
- `docs/validation/soak-gate-48h.md`
- `docs/releases/v1.0.6.md`
- `.specs/forge-v1.0.6-fx3-report.md` (this report)
