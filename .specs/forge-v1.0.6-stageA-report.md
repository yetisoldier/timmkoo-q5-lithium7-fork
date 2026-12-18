# Forge report — v1.0.6 stage A: privacy redactions E1–E4 + CURRENT-STATUS edit E6

Date: 2026-12-18. Scope: stage A only (E1–E4, E6). N1–N5 intentionally not done.
Spec: `.specs/bob-v1.0.6-power-soak-spec.md` §6 (only sections read: §6 lines 554–612, §11.6 lines 896–910).

## Files edited

- **E1** `docs/validation/q5-soak-samples-run1-2026-12-16.csv` — all 14 wifi-info rows redacted in place: SSID `<redacted-ssid>`→`home-net`, BSSID `<redacted-bssid>`→`aa:bb:cc:dd:ee:ff`, MAC `<redacted-mac>`→`02:00:00:00:00:00`; timestamps, voltages, levels, RSSI, cadence untouched (surgical exact-string replacement; row count still 42, 27 OFFLINE rows intact).
- **E3** `docs/validation/q5-soak-samples.csv` — same three replacements in the single 9-column row; `time_on_battery` string untouched (row count still 2).
- **E2** `docs/validation/v1.0.5-soak-run1-2026-12-16.json` — `device <redacted-ip>:5555`→`device <device>:5555` in `performed_by`; `SSID <redacted-ssid>`→`SSID home-net` in `measurements.wifi`; added top-level member `"v1.0.6_resolution": "spec .specs/bob-v1.0.6-power-soak-spec.md; run classified INVALID_START (72 %) + FAIL-exhaustion; re-run per docs/validation/soak-gate-48h.md"`; all measurements and structure otherwise untouched.
- **E4** `docs/validation/v1.0.5-adb-verification-2026-12-16.json` — `device <redacted-ip>:5555, hostname <redacted-hostname>`→`device <device>:5555, hostname <device-hostname>` in `performed_by`; `wifi.ssid` `"<redacted-ssid>"`→`"home-net"`, `wifi.ip` `"<redacted-ip>"`→`"<device>"`; all measurements untouched.
- **E6** `CURRENT-STATUS.md` — inserted the §6 E6 dated "v1.0.6 (2026-12-18) is a tooling/gate delta…" block (wording verbatim) between the title and the v1.0.4 paragraph; replaced the pending "48-hour stability/battery soak" in the **Pending** bullet with "48-hour stability/battery soak per `docs/validation/soak-gate-48h.md`". `git diff` shows exactly these two changes, no other line touched.

`docs/validation/soak-gate-48h.md` does not exist yet — expected; it is N4, created in the next stage.

## Verification output

```
$ python3 -c "import json;json.load(open('docs/validation/v1.0.5-soak-run1-2026-12-16.json'));json.load(open('docs/validation/v1.0.5-adb-verification-2026-12-16.json'));print('json ok')"
json ok

$ grep -nE '<redacted-ssid>|<redacted-bssid>|<redacted-mac>|<redacted-ip>|<redacted-hostname>' docs/validation/*.csv docs/validation/*.json CURRENT-STATUS.md
(no output — exit 1: zero matches, as required)

$ git diff --stat
 CURRENT-STATUS.md | 4 +++-
 1 file changed, 3 insertions(+), 1 deletion(-)
```

Supporting checks: run1 CSV still 42 lines with 14 occurrences of `SSID: home-net; BSSID: aa:bb:cc:dd:ee:ff; MAC: 02:00:00:00:00:00`; current CSV 2 lines with 1; both valid CSV shape (headers unchanged). `git --no-pager diff CURRENT-STATUS.md` confirms only the two intended hunks.

## Deviations

1. **E6 block formatting**: wording inserted verbatim from §6 E6, but wrapped in `**…**` bold to match the document's established dated-block convention (v1.0.4/v1.0.3 paragraphs are bold).
2. **"line-3" pointer**: the stale "48-hour stability/battery soak" phrase in the current file is on the **Pending** bullet (line 5 pre-edit; the spec's line number predates the v1.0.4 entry). Edited only that phrase; confirmed via diff.
3. **`git diff --stat` covers only CURRENT-STATUS.md** because the four validation files are untracked new files; their integrity is verified via the required grep, JSON validity, and row/placeholder counts above.
4. **E2 member placement**: spec did not mandate a position; `v1.0.6_resolution` appended as the last top-level member (no other structural change).
