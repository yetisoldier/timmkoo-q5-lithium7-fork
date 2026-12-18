# Forge task — v1.0.6 stage B2: add the `--history` channel to `tests/soak/soak_analyze.py`

Extend the existing `tests/soak/soak_analyze.py` (stage B1 is in place, 450 lines, legacy CSV
path works — do not regress it). Read ONLY these ranges of `.specs/bob-v1.0.6-power-soak-spec.md`:
lines 349–441 (§4.2 logging + §4.3 metrics numerics), lines 478–487 (§5.1 tripwire table),
lines 771–905 (§11 addendum: evidence, EXP-S1, protocol/channel changes).
Do not read the rest of the spec. Keep planning minimal; write code.

## The real history format (device `dumpsys batterystats --history`)

```
Battery History (8% used, 21KB used of 256KB, 61 strings using 4834):
                    0 (10) RESET:TIME: 2026-12-15-17-15-40
                    0 (2) 100 status=not-charging health=good plug=none temp=240 volt=4234 charge=0 +running +wake_lock +wifi_radio +screen brightness=medium
          +12s625ms (2) 100 -top=u0a20:"org.example.launcher"
          +26m27s356ms (2) 099
          +26m27s380ms (2) 099 stats=0:"battery-level"
          +5m58s330ms (2) 100 +wake_lock=1000:"WifiSuspend"
          +5m58s334ms (1) 100 -wake_lock
    +1d03h23m55s178ms (4) 083 +running +wake_lock=1000:"*walarm*:..." +vol...
```
- Offsets: `0`, `+12s625ms`, `+26m27s356ms`, `+1d03h23m55s178ms` (d/h/m/s/ms parts cumulative).
- Level: the 3-digit field after `(n)`.
- Tokens: `+running` / `-running`, `+wake_lock` / `-wake_lock` / `+wake_lock=<uid>:"<tag>"`,
  `volt=<mV>`, `status=`, `plug=`, `stats=0:"battery-level"`, `temp=`.
- There is no `-wake_lock=<tag>` token on this build: only bare `-wake_lock`. Also there are no
  `volt=` tokens on every line; `volt=` appears only when the voltage changes.

## What to add

1. `--history PATH` flag (may be combined with `--csv`). Privacy lint the history text too with
   the same patterns/allowlist; a hit ⇒ `run_class = REDACT_REQUIRED`, exit 2.
2. Parser: reset timestamp (RESET:TIME line, local time, format `YYYY-MM-DD-HH-MM-SS`; attach the
   CSV's UTC offset if a CSV is present, otherwise `-0600`), events list sorted by offset.
3. Awake model: awake spans from `+running` / `-running` (pair them; unbalanced ⇒ close with
   `insufficient-data` note in `reasons`). Compute:
   - `awake` object: total_s, fraction_pct of span, windows count, mean/median/max window length,
     length histogram buckets `{"<1m","1-5m","5-15m","15-30m",">30m"}`, wake-reason histogram
     (reason = the `+wake_lock=<uid>:"<tag>"` tag if one appears in the same event line as the
     `+running`, else the first token on the line, e.g. `write`, `battery-level`, `unknown`).
   - `per_hour`: one entry per wall-clock hour (from reset): hour_start_ts, awake_s, awake_pct,
     level_start, level_end, level_steps, volt_start_mv, volt_end_mv, volt_slope_mv_per_h.
   - `wake_lock_tags`: for each `+wake_lock=<uid>:"<tag>"` attribute the wake window it opens
     (from that event to the matching `-wake_lock`, or the enclosing running window's end) to
     that tag: {held_s, wakeups}; tag string un-stripped, e.g. `1000:"WifiSuspend"`. Document
     in a comment that this is an attribution heuristic because the build has no tagged removal.
4. Metrics under a new top-level `metrics` object (each metric: value fields + `warn` bool + a
   one-line `detail`). Legacy CSV-only runs set every history-sourced metric to
   `{"status": "insufficient-data"}`; with `--history` they become real:
   - M-SLEEP: value = 100 − awake fraction (%); warn if < 85.
   - M-AWAKE: value = awake fraction (%); warn if > 11; embed `awake_windows`.
   - M-DRAIN: per-hour level-step count and volt slope; warn if any hour has ≥ 3 level steps
     AND volt slope ≥ 75 mV/h.
   - M-WL: per-tag held_s per wall-hour (max over hours) plus `wake_lock_tags`.
   - M-GAUGE: STALL = level flat ≥ 4 h while volt decays ≥ 30 mV over the same window;
     CLIFF = a level-step run with Σ drop ≥ 15 pt against ≤ 50 mV of volt movement.
     Report `stall_events`, `cliff_events`; warn if ≥ 1 STALL or ≥ 3 CLIFF.
   - M-SLEEPCUR: over each history-verified slept interval ≥ 30 min, slope_mv_per_h =
     (volt_end − volt_start) / hours; implied mA = slope × 2400 / 800 (nominal 2400 mAh over an
     800 mV span, §4.3); value = median implied mA; `insufficient-data` if there is no `volt=`
     trace or no slept interval ≥ 30 min (this is the RK-9 routing).
   - M-SAMPLER: `{"status": "insufficient-data"}` unless CSV rows carry a `sampler_connect_s`
     column.
5. Tripwires when `--history` is present (else keep all `insufficient-data`):
   - T-K1: fired if any event-family tag has held_s per wall-hour > 60 s or wakeups per
     wall-hour > 600, sustained over ≥ 2 hours; clear otherwise; `insufficient-data` if no
     `±wake_lock` tag events at all.
   - T-K1b: same tags but needs the kpd drop counter — no sidecar data in this stage ⇒
     `insufficient-data`.
   - T-W1: fired if `WLAN AHB ISR` held > 4 min per wall-hour or any `MT662x` tag > 10 min per
     wall-hour; `insufficient-data` when such tags are absent.
   - T-HW: fired if M-SLEEPCUR median implied mA > 15; else clear; `insufficient-data` if
     M-SLEEPCUR is insufficient-data.
   - T-G1: fired if ≥ 3 CLIFF events; clear otherwise.
6. History-only mode (`--history` without `--csv`): P1 = history span ≥ 172800 s; P2 =
   `not-evaluated` (no pull records yet); run_class = `PASS` if span ≥ 172800 and privacy clean
   and no tripwire `fired` (metrics only annotate), `FAIL-exhaustion` if span < 172800,
   `REDACT_REQUIRED` on lint hit. Add `history` object to the verdict:
   {path, reset_ts, span_s, events, awake, per_hour, wake_windows_count, wake_lock_tags}.
   Keep every B1 key intact and deterministic (`sort_keys`).
7. Exit codes: 0 verdict produced, 2 REDACT_REQUIRED, 3 for still-unimplemented stage-B3 flags
   (`--sidecar-dir`, `--exp-s1`, `--legs` only — `--history` must now work).

## Self-check (paste real output in the report)

Run the analyzer on the real history artifact you have at
`/home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt` (do NOT commit this file — it
contains live identifiers; use it read-only for a smoke run only):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --run-id run1-hist --out /tmp/run1-hist.json; echo rc=$?
python3 -c "import json;d=json.load(open('/tmp/run1-hist.json'));print(d['history']['awake']);print([m for m in d['metrics']]);print(d['tripwires'])"
```
Expected (sanity, from Hera's earlier reconstruction): reset 2026-12-15T17:15:40-0600, span
≈36 h, awake fraction overall roughly 20 %, and the idleness shape visible in `awake`. Numbers
do not have to match exactly — report what you get and any parsing surprises.

Write `.specs/forge-v1.0.6-stageB2-report.md`: what you added, output, deviations, unverified.
Touch no file other than `tests/soak/soak_analyze.py` and the report.
