# Forge task — v1.0.6 (stage A only): privacy redactions E1–E4 + CURRENT-STATUS edit E6

The previous Forge run hit a length limit while planning; this is a small, bounded stage.
Read ONLY §6 "Edited files" (lines ~554–612) and §11.6 (lines ~896–910) of
`.specs/bob-v1.0.6-power-soak-spec.md`. Do not read the whole spec. Do not make a long plan —
make the edits directly, then report.

You are NOT doing N1–N5 in this stage. Only these edits:

1. E1 `docs/validation/q5-soak-samples-run1-2026-12-16.csv`:
   - `SSID: <redacted-ssid>` -> `SSID: home-net`
   - `BSSID: <redacted-bssid>` -> `BSSID: aa:bb:cc:dd:ee:ff`
   - `MAC: <redacted-mac>` -> `MAC: 02:00:00:00:00:00`
   - keep every other byte (timestamps, numbers, quoting) untouched.
2. E3 `docs/validation/q5-soak-samples.csv`: same three replacements.
3. E2 `docs/validation/v1.0.5-soak-run1-2026-12-16.json`:
   - replace `<redacted-ip>:5555` with `<device>:5555`
   - replace the SSID value `<redacted-ssid>` with `home-net` (keep the field structure valid JSON)
   - add a member `"v1.0.6_resolution": "spec .specs/bob-v1.0.6-power-soak-spec.md; run classified INVALID_START (72 %) + FAIL-exhaustion; re-run per docs/validation/soak-gate-48h.md"`
   - keep every measurement untouched; file must stay valid JSON.
4. E4 `docs/validation/v1.0.5-adb-verification-2026-12-16.json`:
   - replace `<redacted-ip>:5555` and `<redacted-ip>` with `<device>:5555` / `<device>`
   - replace `hostname <redacted-hostname>` with `hostname <device-hostname>`
   - replace SSID `<redacted-ssid>` with `home-net`
   - keep every measurement untouched; file must stay valid JSON.
5. E6 `CURRENT-STATUS.md`: insert the dated block at the top (before the v1.0.4 paragraph) exactly
   as quoted in §6 E6 (the "v1.0.6 (2026-12-18) is a tooling/gate delta..." paragraph), and replace
   the stale line-3 mention of the pending "48-hour stability/battery soak" with a pointer to
   `docs/validation/soak-gate-48h.md` (the file may not exist yet; that is expected — it is created
   in the next stage). Leave every other line untouched.

Verify before reporting (run these and paste output):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -c "import json;json.load(open('docs/validation/v1.0.5-soak-run1-2026-12-16.json'));json.load(open('docs/validation/v1.0.5-adb-verification-2026-12-16.json'));print('json ok')"
grep -nE '<redacted-ssid>|<redacted-bssid>|<redacted-mac>|<redacted-ip>|<redacted-hostname>' docs/validation/*.csv docs/validation/*.json CURRENT-STATUS.md
git diff --stat
```
The grep must return nothing.

Write `.specs/forge-v1.0.6-stageA-report.md` with: files edited, a one-line summary per file,
the verification output, and a "deviations" section. Keep it short.
