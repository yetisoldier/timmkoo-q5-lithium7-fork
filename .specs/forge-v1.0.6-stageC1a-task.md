# Forge task — v1.0.6 stage C1a: fixture generator + the CSV-shape fixtures only

Keep this tight: write `tests/soak/make_fixtures.py` that generates ONLY the CSV-shape fixtures
below (plus `tests/soak/fixtures/README.md` entries for them). History fixtures and EXP-S1
fixtures are separate later stages — do not create them now. Do not write pytest tests yet.

Allowed identifier tokens in fixtures (the analyzer's privacy lint allowlist): `home-net`,
`aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`, `<device>`, `<device-hostname>`. Everything else
fictional; never a real MAC/IP. For legacy-shape wifi strings use
`"mWifiInfo SSID: home-net; BSSID: aa:bb:cc:dd:ee:ff; MAC: 02:00:00:00:00:00; Supplicant state: COMPLETED; RSSI: -51"`.
v2 rows carry the state word only in `wifi_supplicant` (e.g. `COMPLETED`).

v2 CSV header (exactly, §4.2): `ts_iso,ts_epoch,level_pct,voltage_mv,status,temp_c,batt_realtime_s,batt_uptime_s,wifi_supplicant,wifi_rssi_dbm,avg_current_raw,inst_volt_raw,sampler_connect_s,sampler_note`

Fixtures to generate (deterministic; no random, no wall clock; ≤ 120 rows each; timestamps in
`-0600`):

1. `pass-48h.csv` — charging-phase rows reaching level 100 (status 5) with `sampler_note`
   `reset-performed` and `header-written` on the last charging row; t0 = the unplug moment
   (first discharging row); a zero-row soak phase; end-window pull row at ≈ t0+172800 s with
   `batt_realtime_s` ≈ 172800 and wall-clock match within 300 s; two grace pulls at +30/+60 min
   with realtime advancing; recharge row level 96 status 2. Target: PASS, P1/P2/P3 ok.
2. `invalid-start-87.csv` — first discharging row at level 87 ⇒ INVALID_START.
3. `missing-grace.csv` — like pass-48h but with no grace pulls (P1 ok, P2 fails).
4. `clock-diverge.csv` — like pass-48h but the pull row has `batt_realtime_s` lagging the wall
   delta by ~15 min while realtime still grows (i.e. not the death shape) ⇒ INVALID-CLOCK per
   the analyzer's rule (confirm what the analyzer actually returns and adjust the fixture so it
   returns INVALID-CLOCK).
5. `privacy-csv.csv` — small legacy-shape CSV with a planted MAC `de:ad:be:ef:12:34` and IPv4
   `203.0.113.9` in the wifi field ⇒ REDACT_REQUIRED, exit 2.
6. `legacy9.csv` — 9-column shape `ts_iso,ts_epoch,uptime_s,level_pct,voltage_mv,status,temp_c,
   wifi,time_on_battery`; start at 100 % discharging, 48 h of sparse rows, two grace samples at
   ≥ 172800 s, recharge at the end. (Legacy has no `batt_realtime_s`; P1 uses the anchor-to-last
   span rule.)
7. `observe-soak-row.csv` + `fixtures/observe-sidecars/run-header.json` + one sidecar
   `fixtures/observe-sidecars/<epoch>.txt`: a v2 run otherwise complete (P1/P2/P3 ok) with ONE
   CSV row strictly inside (t0, t0+172800) ⇒ A-SILENCE ⇒ OBSERVE, P1–P3 annulled.
   run-header.json = `{"t0_unplug_ts": "<iso>", "run_id": "observe-fixture", "policy": 0, "notes": "fixture"}`;
   the sidecar text can be a few dummy lines of a batterystats header (no identifiers).

Rules: run the analyzer on each fixture to confirm the verdict, and record in
`tests/soak/fixtures/README.md` the file name, purpose, the analyzer's actual verdict
(run_class, run_classes, P rows, tripwires), and the N2 test it will feed. If a fixture does not
produce its intended verdict, adjust the fixture until it does (and say so in the report).
`python3 tests/soak/make_fixtures.py` re-run must reproduce byte-identical files.

Keep reasoning short. Self-check (paste output):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py
for f in pass-48h invalid-start-87 missing-grace clock-diverge privacy-csv legacy9 observe-soak-row; do
  rc=0; python3 tests/soak/soak_analyze.py --csv tests/soak/fixtures/$f.csv --run-id $f --out /tmp/$f.json $( [ $f = observe-soak-row ] && echo --sidecar-dir tests/soak/fixtures/observe-sidecars ) || rc=$?
  echo "$f rc=$rc $(python3 -c "import json;d=json.load(open('/tmp/$f.json'));print(d.get('run_class'),d.get('run_classes'))" 2>/dev/null)"; done
```
Write `.specs/forge-v1.0.6-stageC1a-report.md` (what you created, verdicts, deviations). Touch
only `tests/soak/` and the report.
