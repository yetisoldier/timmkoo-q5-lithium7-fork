# Forge task — v1.0.6 stage C1b: the history-text fixtures only

Extend `tests/soak/make_fixtures.py` (stage C1a exists: CSV fixtures + README). Add ONLY the
history `.txt` fixtures below and their README rows (append to the existing README table). Do not
write pytest tests; do not touch the CSV fixtures (except adding the new `history-pass` pull CSV
named below). Keep reasoning short; write code.

History text format (must match the real `dumpsys batterystats --history`):
first line `Battery History (1% used, 3KB used of 256KB, 20 strings using 900):`;
then lines like:
```
                    0 (10) RESET:TIME: 2026-12-15-17-15-40
                    0 (2) 100 status=not-charging health=good plug=none temp=240 volt=4180 charge=0 +running +wake_lock
          +12s625ms (2) 100 -top=u0a20:"org.example"
          +26m27s356ms (2) 099
          +26m27s380ms (2) 099 stats=0:"battery-level"
          +5m58s330ms (2) 100 +wake_lock=1000:"WifiSuspend"
          +5m58s334ms (1) 100 -wake_lock
    +1d03h23m55s178ms (4) 083 +running +wake_lock=1000:"*walarm*:android.intent.action.TIME_TICK" volt=4150
```
Rules: offsets cumulative (`0`, `+12s625ms`, `+26m27s356ms`, `+1d03h23m55s178ms`); the 3-digit
field after `(n)` is the level; `+running`/`-running` must balance; `+wake_lock=<uid>:"<tag>"`
opens a tag-attributed window, bare `-wake_lock` closes it; `volt=<mV>` lines only when voltage
changes. Keep each file ≤ 400 lines. Use only allowlisted identifiers (`home-net`,
`aa:bb:cc:dd:ee:ff`, `02:00:00:00:00:00`); app tags should be fictional (`1000:"WifiSuspend"`,
`1000:"*alarm*:android.intent.action.TIME_TICK"`, `u0a58:"*job*/com.example.app"`, and for the
storm fixture `event0-1234`-style suffixed tags plus `1000:"WLAN AHB ISR"`, `1000:"MT662x"`).

Fixtures to add:

1. `history-pass.txt` — 48 h span (last event offset ≥ 172800 s), ~6 % awake overall, ordinary
   short wake windows (seconds to a couple of minutes), level stepping down slowly (~1 pt per
   1.5 h), `volt=` every ~10 mV, wake-lock tags present but small (no tripwire). Must produce
   M-AWAKE ≈ 6 % (±0.1 pt), no tripwire `fired`, T-K1b `insufficient-data`.
   Pair with `history-pass-pulls.csv` (v2 CSV: one charging row at 100 % with
   `sampler_note=reset-performed`, end-window pull row at t0+172800 with `batt_realtime_s` =
   172800 and wall match, two grace pulls at +30/+60 min, recharge row) and
   `history-pass-h2.txt` containing the line
   `  Time on battery: 2d 0h 0m 0s 0ms (100.0%) realtime; 1d 21h 45m 0s 0ms (94.0%) uptime`
   chosen so realtime − uptime matches the H1 awake sum within tolerance.
2. `history-storm.txt` — 48 h with dense awake windows; `event0-<tgid>`-style `+wake_lock` tags
   held > 60 s per wall-hour (or > 600 wakeups per wall-hour) sustained over ≥ 2 h ⇒ T-K1
   fired and M-DRAIN warn (per-hour level steps ≥ 3 with |volt slope| ≥ 75 mV/h); include
   `1000:"WLAN AHB ISR"` / `1000:"MT662x"` tags for T-W1 coverage too if that fits naturally.
3. `gauge-stall-cliff.txt` — ≥ 4 h flat level while `volt=` decays ≥ 30 mV (STALL), plus ≥ 3
   CLIFF runs (level-step Σ ≥ 15 pt against ≤ 50 mV of volt movement) ⇒ M-GAUGE warn,
   T-G1 fired.
4. `history-no-volt.txt` — copy of history-pass with all `volt=` tokens removed ⇒ M-SLEEPCUR
   and T-HW `insufficient-data`, nothing else degraded.
5. `history-contaminated.txt` — short history text embedding a MAC-shaped token
   (`de:ad:be:ef:12:34`) and an `SSID: ` token ⇒ REDACT_REQUIRED (exit 2).

For each fixture run the analyzer and record in the README the actual verdict/metrics. If a
fixture misses its target, adjust until it hits it (report what changed).

Self-check (paste output):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py
python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt --h2 tests/soak/fixtures/history-pass-h2.txt --run-id hp --out /tmp/hp.json; echo rc=$?
python3 -c "import json;d=json.load(open('/tmp/hp.json'));print(d['run_class'],d['tripwires'],d['metrics']['M-AWAKE']['value'],d['h2']['crosscheck_ok'])"
for f in history-storm gauge-stall-cliff history-no-volt history-contaminated; do rc=0; python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/$f.txt --run-id $f --out /tmp/$f.json || rc=$?; echo "$f rc=$rc $(python3 -c "import json;d=json.load(open('/tmp/$f.json'));print(d.get('run_class'),d.get('tripwires'))" 2>/dev/null)"; done
```
Write `.specs/forge-v1.0.6-stageC1b-report.md` with verdicts and deviations. Touch only
`tests/soak/` and the report.
