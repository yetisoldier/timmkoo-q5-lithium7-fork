# Forge task — v1.0.6 stage C1: N3 fixtures (+ deterministic generator + README)

Create the synthetic fixtures for the analyzer test suite. Do NOT write the pytest suite yet
(stage C2). Read ONLY `.specs/bob-v1.0.6-power-soak-spec.md` lines 559–568 (N1–N5 rows) and
lines 587–611 (self-verification commands/expectations). Look at the analyzer CLI as needed
(`tests/soak/soak_analyze.py --help`, and its module docstring).

## Files to create

- `tests/soak/make_fixtures.py` — a deterministic (no randomness, no wall clock) generator that
  writes every fixture file below from code. Running `python3 tests/soak/make_fixtures.py` from
  the repo root must reproduce byte-identical fixtures.
- `tests/soak/fixtures/*` — the generated files (≤ 120 rows per CSV, ≤ 400 lines per history
  text).
- `tests/soak/fixtures/README.md` — one table: file name, what it exercises, the exact expected
  analyzer output (run_class, tripwires, key metrics to ±0.1 pt), and which N2 test uses it.

## Required fixture set

CSV shapes (use fictional identifiers only: `SSID: soak-test-net`, documentation MAC
`02:00:00:00:00:01`, placeholder BSSID `aa:bb:cc:dd:ee:ff`; never a real MAC/IP):
1. `pass-48h.csv` — v2 14-column header (§4.2), charging-phase rows reaching 100 % (status 5),
   an end-window pull row at t0+172800 with `batt_realtime_s` ≥ 172800 and matching wall clock,
   two grace pulls at +30/+60 min with realtime advancing, then a post-soak recharge row
   (level ≥ 90, status 2). Must verdict PASS with P1/P2/P3 ok.
2. `invalid-start-87.csv` — first discharging sample at level 87 ⇒ INVALID_START.
3. `missing-grace.csv` — v2 run with P1 ok and no grace pulls ⇒ P2 fail (run not PASS).
4. `clock-diverge.csv` — v2 run where `|wall − batt_realtime_s|` > 300 s but realtime does not
   lag wall (not the death shape) ⇒ INVALID-CLOCK (see the analyzer's INVALID-CLOCK rule).
5. `storm.csv` — synthetic history-driven storm: a history fixture `history-storm.txt` with
   dense awake windows and `event0-<tgid>` style `+wake_lock` tags (> 60 s held per wall-hour or
   > 600 wakeups per wall-hour sustained ≥ 2 h) ⇒ T-K1 fired, M-DRAIN warn.
6. `gauge-stall-cliff.txt` (history) — a history text with a ≥ 4 h flat-level plateau while
   `volt=` decays ≥ 30 mV (STALL) plus a level-step run of ≥ 15 pt against ≤ 50 mV of volt
   movement repeated ≥ 3 times (CLIFF) ⇒ M-GAUGE warn and T-G1 fired. A matching small CSV is
   optional.
7. `privacy-csv.csv` — a small legacy CSV with a planted real-looking MAC
   (`de:ad:be:ef:12:34`) and IPv4 (`203.0.113.9`) ⇒ REDACT_REQUIRED, exit 2.
8. `legacy9.csv` — 9-column shape (`…,wifi,time_on_battery` with the raw "Time on battery: …"
   string), small, with a valid 100 % start and two grace samples after 48 h (to exercise the
   9-column ingestion path).
9. `observe-soak-row.csv` — a v2 run that is otherwise complete (P1/P2/P3 ok) but has ONE CSV
   row inside the silent window (between t0 and t0+172800) ⇒ via A-SILENCE the verdict is
   OBSERVE with P1–P3 annulled; pair it with a sidecar dir fixture `fixtures/observe-sidecars/`
   containing a `run-header.json` (`t0_unplug_ts`) and one `<epoch>.txt` sidecar.
10. `history-pass.txt` — 48 h synthetic history at ≈ 6 % awake: reset line, `±running` spans,
    `+wake_lock`/`-wake_lock` tag events, `volt=` lines every ~10 mV of change, level steps.
    Paired with `history-pass-pulls.csv` (v2 CSV: charging row, end-window pull row,
    +30/+60 grace rows, recharge row) and `history-pass-h2.txt` (H2 header line with realtime/
    uptime whose realtime − uptime matches the H1 awake sum within tolerance) ⇒ PASS, M-AWAKE
    ≈ 6 % (±0.1 pt), tripwires clear (T-K1b stays insufficient-data).
11. `history-no-volt.txt` — same shape as history-pass but with no `volt=` tokens ⇒ M-SLEEPCUR
    and T-HW `insufficient-data`, everything else degrades nothing.
12. `history-contaminated.txt` — a short history text embedding a MAC-shaped token and an
    `SSID: ` token ⇒ REDACT_REQUIRED.
13. EXP-S1 set (boundary CSV `leg,start_ts,end_ts` + history) for the four §11.3 outcomes:
    `exp-s1-transient.csv` + `history-exp-flip.txt` (A1 ≈ 5 %, B ≈ 50 %, A2 ≈ 5 %);
    `exp-s1-exonerated.csv` + `history-exp-exon.txt` (A1 ≈ 10 %, B ≈ 10 %, A2 ≈ 10 %);
    `exp-s1-persistent.csv` + `history-exp-persist.txt` (A1 ≈ 5 %, B ≈ 50 %, A2 ≈ 50 %);
    `exp-s1-inconclusive.csv` + `history-exp-incon.txt` (A1 ≈ 5 %, B ≈ 10 %, A2 ≈ 10 %).
14. `history-obs-tags.txt` — optional small history fixture that includes `event0-<tgid>` style
    and `WLAN AHB ISR` / `MT662x` style tag names for the tripwire reconstruction tests (can be
    folded into history-storm.txt; keep either way, just document where they are).

Every fixture must pass the analyzer's privacy lint EXCEPT the two contaminated ones. Use
`python3 tests/soak/soak_analyze.py` on each fixture to confirm its verdict and record the real
numbers in the README (do not hand-write expected numbers: run the analyzer and paste what it
actually reports; if a fixture does not produce its intended verdict, adjust the fixture until
it does).

Also create `tests/soak/fixtures/history-sample-format.txt`? Not needed.

Self-check (paste):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py && git status --short tests/soak
for f in tests/soak/fixtures/*.csv; do echo "== $f"; python3 tests/soak/soak_analyze.py --csv "$f" --run-id "$(basename $f .csv)" --out /tmp/fx.json; echo rc=$?; python3 -c "import json;d=json.load(open('/tmp/fx.json'));print(d.get('run_class'),d.get('run_classes'),d.get('tripwires'))" 2>/dev/null; done
```
Write `.specs/forge-v1.0.6-stageC1-report.md`: the fixture list with its verdicts, deviations,
unverified. Touch only files under `tests/soak/` and the report.
