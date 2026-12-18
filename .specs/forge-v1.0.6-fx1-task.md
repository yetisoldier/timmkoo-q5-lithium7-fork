# Forge task — v1.0.6 fixes FX1: analyzer defects from Karen's validation (D1, D2, D3, D5, D6, D7, D10)

Karen's report is `.specs/karen-v1.0.6-report.md` (read the Defects table rows D1, D2, D3, D5,
D6, D7, D10, and the Adversarial Findings 1 and 5). Apply ONLY these analyzer code changes to
`tests/soak/soak_analyze.py`. Tests/fixtures/docs are FX2 — do not touch them here except where
this task says (the analyzer only). Keep the run-1 legacy verdict unchanged (check it before
and after).

## D1 — T-HW/M-SLEEPCUR must not report `clear` on a stale or sparse `volt=` trace
- For a slept interval to count, require a **fresh** `volt=` token at both endpoints: the last
  `volt=` event at or before the interval start, and at or before the interval end, must each be
  within 300 s of that endpoint (new constant `VOLT_FRESHNESS_S = 300`).
- Require at least 3 fresh intervals overall; otherwise `M-SLEEPCUR.status = "insufficient-data"`
  and `T-HW = "insufficient-data"`.
- On the real scratch history (36 h, sparse volt) the result must become `insufficient-data`
  (it currently says 0.0 mA / clear). On `history-pass.txt` (dense volt) it must stay a number.

## D2 — T-K1 must return `insufficient-data` when no event-family tag exists
- `event-family tag` = a wake-lock tag matching `event\d+` (e.g. `event0`, `event0-1234`).
- If there are no event-family tags at all, `T-K1 = "insufficient-data"` (never `clear`).
- T-K1b stays `insufficient-data` (no kpd drop counter parsed in this stage — leave a comment).
- T-W1 rule also becomes sustained (see D5) and stays `insufficient-data` when no WLAN/MT662x
  tags exist.

## D3 — no third-party app identifiers in the emitted verdict JSON
- Before emitting, sanitize wake-reason strings and wake-lock tag names: any token containing a
  dotted package-like name (a substring matching `[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+){2,}`,
  e.g. `com.example.podcast/...`) is replaced by a stable per-run alias `<app:1>`, `<app:2>`…;
  uid forms `u0a<digits>` become `<uid:1>`, `<uid:2>`… (stable mapping, sorted by first sighting
  order). Structural tokens (`event0-1234`, `WLAN AHB ISR`, `*alarm*:android.intent.action.
  TIME_TICK`, `*walarm*:...`, `WifiSuspend`, `NetworkStats`) keep their names — they are not
  app identifiers (the `android.*` framework names are fine).
- Alias mapping is NOT emitted (keeps the output deterministic and anonymous).
- Add a module-level regex constant and a comment citing spec §4.2 ("never captured: account/app
  identifiers").

## D5 — "sustained" thresholds must be ≥ 6 h, not 2 h / 1 h
- `TK1_SUSTAINED_HOURS` → 6 (spec §5 preamble: sustained ≥ 6 h unless stated). T-K1 fires when
  the tag's per-hour held_s > 60 s or wakeups > 600 for ≥ 6 consecutive hours (or 6 of any
  hours in a 48 h run — pick "≥ 6 distinct hours inside a ≤ 8 h window" as the "sustained"
  reading and comment it; make the rule deterministic and documented in one place).
- T-W1: WLAN AHB ISR > 4 min held per wall-hour, or MT662x-family > 10 min per wall-hour,
  sustained the same way (≥ 6 h window; use the same helper).
- Update the constant comments to cite §5.1 + §5 preamble.

## D6 + D7 — v2 A-START evidence, and split charging/end-window CSVs
- Allow `--csv` to be given more than once (argparse `action="append"`); rows from all files are
  merged and sorted by `ts_epoch`. Same for a single `--csv` (unchanged behaviour).
- v2 A-START rule: it must be evaluated from **charging-phase rows** (rows with
  `ts_epoch <= t0`, status 2/5 or the last charging row with `sampler_note` containing
  `reset-performed`). If the merged CSV has NO pre-t0 rows at all ⇒ `a_start = null` and the
  run class becomes `INVALID-START-EVIDENCE` (a new INVALID-<rule> value), with a reason line
  "A-START: no charging-phase rows (ts<=t0) in the supplied CSV(s)" — it must not silently pass.
- Keep the legacy behaviour for legacy shapes (first discharging sample ≥ 99 rule).

## D10 — `_SSID_RE` must not match `BSSID:`
- Fix the pattern so `BSSID:` does not produce a bogus SSID finding (e.g. `(?<!B)SSID:\s*...`
  or a word-boundary lookbehind). Verify on `history-contaminated.txt` that the findings list
  has one ssid finding, not a bogus one built from the BSSID text.

## Verification (paste real output in the report)
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id run1-replay --out /tmp/r1.json && python3 -c "import json;d=json.load(open('/tmp/r1.json'));print(d['run_class'],d['run_classes'],d['annotations']['stall_plateaus'][0]['n_samples'])"
python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --run-id real --out /tmp/real.json && python3 -c "import json;d=json.load(open('/tmp/real.json'));print(d['tripwires'],d['metrics']['M-SLEEPCUR'].get('status'),d['metrics']['M-SLEEPCUR'].get('value'))"
python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt --h2 tests/soak/fixtures/history-pass-h2.txt --run-id hp --out /tmp/hp.json && python3 -c "import json;d=json.load(open('/tmp/hp.json'));print(d['tripwires'],d['metrics']['M-SLEEPCUR'].get('value'))"
grep -c 'com\.\|de\.\|u0a' /tmp/real.json
# split-CSV smoke: feed the same pass-48h.csv twice as two --csv files (must give the same PASS)
python3 tests/soak/soak_analyze.py --csv tests/soak/fixtures/pass-48h.csv --csv tests/soak/fixtures/pass-48h.csv --run-id x --out /tmp/x.json && python3 -c "import json;print(json.load(open('/tmp/x.json'))['run_class'])"
```
The real-history smoke must now show `T-HW insufficient-data`, `T-K1 insufficient-data`, and the
grep count 0 (or only allowlisted framework strings, justify any hit). Do not edit tests,
fixtures or docs — FX2 will fix the tests that currently assert the false clears (expect the
existing pytest suite to fail until FX2; just report which tests fail).

Write `.specs/forge-v1.0.6-fx1-report.md` with what changed, outputs, deviations. Touch only
`tests/soak/soak_analyze.py` and the report.
