# Forge task — v1.0.6 stage D2: `docs/releases/v1.0.6.md` (N5)

Write the TEST-build release note at `docs/releases/v1.0.6.md`, patterned on
`docs/releases/v1.0.5.md` (read it first, plus the manifest `manifests/release-v1.0.5.json` and
`.specs/bob-v1.0.6-power-soak-spec.md` line 567 — the N5 row — and §11 addendum lines 771–930
for the added paragraph).

Content requirements:
1. Title patterned on v1.0.5's ("Q5 Lithium 7 — v1.0.6 (Experimental Prerelease / TEST build)").
   State plainly: experimental TEST build, not stable; **v1.0.6 carries byte-identical boot,
   system and logo images to v1.0.5** — copy the pin values from `manifests/release-v1.0.5.json`
   verbatim (never retype from the spec), and say there is nothing new to flash.
2. Change summary: what v1.0.6 adds — the 48 h soak gate protocol document
   (`docs/validation/soak-gate-48h.md`), the soak analyzer (`tests/soak/soak_analyze.py`) with
   test suite and fixtures, the privacy redaction of the run-1 artifacts, and the tripwire table
   as the only path to firmware change. No firmware/kernel changes; D48/W4/OQ-3 remain armed,
   not implemented.
3. Why: soak run 1 (v1.0.5) failed — started at 72 %, died ~7 h in (~04:1x on 2026-12-17);
   classified INVALID_START (72 %) + FAIL (exhaustion); the 48 h battery/Wi-Fi soak remains
   unknown until a valid run completes.
4. Proven vs. Unknown matrix in the same style as v1.0.5 (rows for: gate protocol document,
   analyzer + tests, redaction, images identical to v1.0.5, 48 h soak still unknown, EXP-S1
   not yet run, run-2 not yet performed).
5. The tripwire table (T-K1, T-K1b, T-W1, T-HW, T-G1) summarized.
6. One added paragraph (per §11): the run-2 observation regime is zero-contact
   (no adb/ping/ARP from unplug to the end window; the device's own batterystats history ring is
   the recorder), the EXP-S1 pre-gate experiment measures the sampler's effect first, and the
   images remain byte-identical. No other release content changes.
7. TEST status restated; link to `docs/validation/soak-gate-48h.md`, the analyzer path, and the
   spec `.specs/bob-v1.0.6-power-soak-spec.md`.

Keep it honest and free of claims not supported by the artifacts. No emoji beyond what v1.0.5
uses in its matrix (match its ✅/⚠️/❌ style).

Self-check: paste the pin values you copied next to the same values from
`manifests/release-v1.0.5.json`, and `grep -n '^#' docs/releases/v1.0.6.md`.
Write `.specs/forge-v1.0.6-stageD2-report.md` (what you wrote, deviations). Touch only
`docs/releases/v1.0.6.md` and the report.
