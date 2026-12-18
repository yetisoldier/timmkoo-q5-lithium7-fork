# Forge report -- v1.0.6 stage C1b: history-text fixtures

## Scope

Extended `tests/soak/make_fixtures.py` with the stage C1b history fixtures and
the matching README rows. No pytest tests were added. The stage C1a CSV
fixtures were left unchanged; the only new CSV is the requested
`history-pass-pulls.csv`.

Files added under `tests/soak/fixtures/`:

| file | lines | purpose |
|---|---:|---|
| `history-pass.txt` | 147 | healthy 48 h H1 history |
| `history-pass-h2.txt` | 3 | H2 header cross-check for the pass run |
| `history-pass-pulls.csv` | 7 | v2 pull record paired with the pass history |
| `history-storm.txt` | 387 | event-family wake-lock storm |
| `gauge-stall-cliff.txt` | 54 | STALL + three CLIFF runs |
| `history-no-volt.txt` | 147 | `history-pass` with all `volt=` tokens removed |
| `history-contaminated.txt` | 4 | planted MAC + SSID (privacy lint) |

The generator remains deterministic (no randomness, no wall clock). All new
non-contaminated fixtures pass the analyzer's privacy lint; the contaminated
fixture intentionally fails it.

## Fixture design

* **history-pass** -- reset `2026-12-15-17-15-40-0600`; 72 short wake windows
  (130/140/150/156 s, 2400 s apart) summing to exactly 10368 s = 6.0 % of
  172800 s; level 100 -> 68 at 1 pt/1.5 h; 10 mV voltage steps (4180 -> 3700).
  Voltage steps sit on window `-running` lines so the >= 30 min sleep gaps stay
  flat, keeping the back-out sleep current at 0.0 mA and T-HW clear.
* **history-storm** -- 192 windows (180 s every 900 s, 20.0 % awake);
  `event0-1234` held 180 s per window (720 s/h), so T-K1 fires after two
  sustained hours. The first two hours drop 3 level pt per hour against
  180 mV/h, so M-DRAIN warns. `1000:"WLAN AHB ISR"` and `1000:"MT662x"` appear
  once every 12 h at 180 s, under their limits: T-W1 is evaluated and clear.
* **gauge-stall-cliff** -- level flat at 100 for 4.5 h while voltage decays
  36 mV (one STALL), plus three separate 15 pt cliff runs, each against 2 mV
  (three CLIFFs), then a slow tail to 48 h.
* **history-no-volt** -- same event stream as `history-pass` with every
  `volt=` token omitted, so M-SLEEPCUR and T-HW become `insufficient-data`
  and nothing else changes.
* **history-contaminated** -- short history containing `de:ad:be:ef:12:34`
  and `SSID: cafe-guest`, neither on the allow-list.

## Actual analyzer verdicts

| fixture | run_class | key metrics | tripwires |
|---|---|---|---|
| `history-pass.txt` + `history-pass-h2.txt` | `PASS` | M-AWAKE 6.0 %, M-SLEEP 94.0 %, M-SLEEPCUR 0.0 mA, no STALL/CLIFF, H2 cross-check `True` | T-K1 clear, T-K1b `insufficient-data`, T-W1 `insufficient-data`, T-HW clear, T-G1 clear; none fired |
| `history-pass-pulls.csv` | `PASS` | P1 pass (wall/realtime 172800 s), P2 pass (2 pulls), P3 pass (96 %) | all `insufficient-data` (CSV-only) |
| `history-storm.txt` | `TRIPWIRE` | M-AWAKE 20.0 % (warn), M-DRAIN warn, M-GAUGE clear | T-K1 **fired**, T-W1 clear, T-G1 clear, T-HW/T-K1b `insufficient-data` |
| `gauge-stall-cliff.txt` | `TRIPWIRE` | M-GAUGE warn (1 STALL, 3 CLIFF), M-SLEEPCUR 12.5 mA | T-G1 **fired**, T-HW clear, T-K1/T-W1/T-K1b `insufficient-data` |
| `history-no-volt.txt` | `PASS` | M-AWAKE 6.0 %, M-SLEEPCUR `insufficient-data` | T-HW `insufficient-data`; T-K1 clear, T-W1/T-K1b `insufficient-data`, T-G1 clear; none fired |
| `history-contaminated.txt` | `REDACT_REQUIRED` (exit 2) | not evaluated | all `insufficient-data`; no rules run |

## Deviations

1. **H2 uptime duration corrected.** The task sketch showed
   `1d 21h 45m 0s 0ms (94.0%) uptime`. 94.0 % of two days is 162432 s, which
   is `1d 21h 7m 12s`, not `1d 21h 45m`. The latter is 95.3 % and yields a
   8100 s realtime-uptime delta, which cannot cross-check a 6.0 % awake total
   (10368 s). The generated H2 line is
   `2d 0h 0m 0s 0ms (100.0%) realtime; 1d 21h 7m 12s 0ms (94.0%) uptime`,
   so realtime - uptime = 10368 s and `crosscheck_ok` is `True`. The 94.0 %
   share from the sketch is preserved.
2. **history-storm WLAN/MT662x tags are under threshold** (180 s per hour) so
   they give T-W1 coverage without adding an unrequested `fired` tripwire; the
   storm's required fired tripwire is T-K1.
3. **history-pass sleep current is 0.0 mA** by construction (voltage steps are
   kept inside awake windows). This keeps T-HW clear as required; it is a
   synthetic-healthy fixture, not a calibrated battery model.

## Self-check output

```
rc=0
PASS {'T-G1': 'clear', 'T-HW': 'clear', 'T-K1': 'clear', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'} 6.0 True
history-storm rc=0 TRIPWIRE {'T-G1': 'clear', 'T-HW': 'insufficient-data', 'T-K1': 'fired', 'T-K1b': 'insufficient-data', 'T-W1': 'clear'}
gauge-stall-cliff rc=0 TRIPWIRE {'T-G1': 'fired', 'T-HW': 'clear', 'T-K1': 'insufficient-data', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'}
history-no-volt rc=0 PASS {'T-G1': 'clear', 'T-HW': 'insufficient-data', 'T-K1': 'clear', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'}
history-contaminated rc=2 REDACT_REQUIRED {'T-G1': 'insufficient-data', 'T-HW': 'insufficient-data', 'T-K1': 'insufficient-data', 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'}
```

`history-pass`: `run_class=PASS`, `M-AWAKE=6.0`, `h2.crosscheck_ok=True`,
`tripwires.T-K1b=insufficient-data`, no tripwire `fired`.

Determinism verified: running `make_fixtures.py` twice produced identical
SHA-256 sums for every fixture.
