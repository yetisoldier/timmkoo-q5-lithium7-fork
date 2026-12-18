# Forge task — v1.0.6 FX3: close Karen's re-validation residuals (N1–N5, D15 wording, history-pass fixture)

Read `.specs/karen-v1.0.6-revalidation.md` New defects N1–N5 and the "Recommended (non-blocking)"
list. Hera already fixed D4 (the stageA IPv4). Apply these changes only; keep run-1 verdict
byte-identical and the suite green.

1. **history-pass fixture must actually be a clean PASS (N4 root cause).** Today
   `--history history-pass.txt --h2 history-pass-h2.txt` yields `T-HW fired` with M-SLEEPCUR
   47.89 mA. Regenerate it in `make_fixtures.py` so the `volt=` slope over slept intervals
   implies ≤ 5 mA (i.e. ≤ ~1.7 mV/h given implied_mA = slope × 2400/800) while keeping the
   awake fraction at 6.0 % and the H2 line's realtime−uptime matching the H1 awake sum. Then
   `history-pass` (with pulls CSV) must be `run_class PASS` with `T-HW clear` and a numeric
   `M-SLEEPCUR < 15`.
2. **N4 new tests + fixture:** `test_sleepcur_numeric_clear` (T-HW `clear`, M-SLEEPCUR numeric
   and < 15 on history-pass); add `history-wlan-storm.txt` (WLAN AHB ISR held > 4 min per hour,
   or MT662x > 10 min per hour, sustained ≥ 6 h in ≤ 8 h) + `test_tw1_fired` asserting
   `T-W1 fired`.
3. **N1 — app identifiers in committed H1/sidecars.** Extend the privacy lint to flag
   package-like app tokens in history/sidecar text: token pattern `[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+){2,}`
   EXCEPT a documented framework allowlist (prefixes `android.`, `com.android.`, `androidx.`,
   `java.`, `javax.`, `dalvik.`, `kotlin.`, `kotlinx.`, `com.example.` for fixtures). A
   non-allowlisted package token in a history/sidecar/CSV text ⇒ `REDACT_REQUIRED` (exit 2)
   with a finding kind `app_id` naming the token. Update any fixture that trips this (use
   `com.example.*` for synthetic app names). Add `test_app_id_lint` (a history with
   `de.example.podcast/...` ⇒ REDACT_REQUIRED). Update the gate doc (§4.2 logging / privacy and
   §15 end-window commit) with the sanitization step: before committing H1/sidecars, alias
   non-framework app/uid tokens to `<app-N>`/`<uid-N>` and re-run the analyzer; the lint is the
   gate.
4. **N5 — document M-SLEEPCUR's freshness rule** in `docs/validation/soak-gate-48h.md`: the
   300 s endpoint freshness and ≥ 3 fresh-interval minimum, and a note that on sparse real
   traces (tokens ~45–60 min apart) M-SLEEPCUR/T-HW will read `insufficient-data` by design;
   EXP-S1's schema inventory decides whether a denser `volt=` capture is available for run 2.
5. **N2/N3 — release note** `docs/releases/v1.0.6.md`: T-K1 row → the kpd drop-counter and
   `/proc/interrupts` deltas are operator corroboration, not analyzer inputs; fix the
   "soak-gate-48h.md present (724 lines)" to the real line count (check with `wc -l`).
6. **D15 wording** in the release note: say the run-1 artifacts were redacted before their first
   commit (they are untracked new files), not "replaced in place in tracked history".
7. Update `fixtures/README.md` with the regenerated fixtures' real verdicts/numbers.

Verify (paste real output):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py
python3 -m pytest tests/soak/test_soak_analyze.py -q
python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt --csv tests/soak/fixtures/history-pass-pulls.csv --h2 tests/soak/fixtures/history-pass-h2.txt --run-id hp --out /tmp/hp.json && python3 -c "import json;d=json.load(open('/tmp/hp.json'));print(d['run_class'],d['tripwires']['T-HW'],d['metrics']['M-SLEEPCUR'].get('value'))"
python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --run-id real --out /tmp/real.json; echo rc=$?
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id r1 --out /tmp/r1.json && python3 -c "import json;print(json.load(open('/tmp/r1.json'))['run_class'])"
```
Note: the real scratch history WILL now be REDACT_REQUIRED (it carries app package names) —
that is the intended N1 behaviour; record it in the report.

Write `.specs/forge-v1.0.6-fx3-report.md`. Touch only the files named above + the report.
