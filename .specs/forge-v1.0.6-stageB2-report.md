# Forge — v1.0.6 stage B2 report: `--history` channel

Scope: `tests/soak/soak_analyze.py` only (plus this report). The legacy CSV path
(B1) keeps its semantics and keys; the history channel, metrics and tripwires are
added beside it.

## What was added

### CLI / exit codes

- `--history PATH` now works, alone or with `--csv`; `--csv` is no longer
  required.
- Exit codes: `0` verdict produced, `2` `REDACT_REQUIRED`, `3` for the still
  unimplemented stage-B3 flags (`--sidecar-dir`, `--exp-s1`, `--legs`). An
  unreadable input file or a missing `--csv`/`--history` pair exits `1`.
- Both artifacts are privacy-linted with the existing MAC/IPv4/SSID patterns and
  allowlist before any evaluation. A hit in either produces
  `run_class = REDACT_REQUIRED` and exit `2`; the verdict carries metadata only
  (history path/reset/span) and every metric/tripwire is `insufficient-data`.

### History parser

- Reset: last `RESET:TIME:` line, local `YYYY-MM-DD-HH-MM-SS`, with the CSV's
  UTC offset attached when a CSV is present (`-0600` otherwise). The real
  artifact yields `2026-12-15T17:15:40-0600`.
- Offsets: `0`, `+12s625ms`, `+26m27s356ms`, `+1d03h23m55s178ms` parsed as
  cumulative d/h/m/s/ms parts from the reset; events are stably sorted by offset.
- Levels, `volt=`, `+running`/`-running`, bare `+wake_lock`/`-wake_lock` and
  `+wake_lock=<uid>:"<tag>"` tokens (quoted tags may contain spaces).
- Awake spans pair `+running`/`-running`; a dangling open window is closed at
  the span end and a note is added to `reasons`. A repeated `+running` on a line
  while already awake is treated as a state marker, not a new window (this
  build re-emits it; see Deviations).
- `awake`: `total_s`, `fraction_pct`, `windows`, `mean_s`, `median_s`, `max_s`,
  the `{<1m,1-5m,5-15m,15-30m,>30m}` histogram and the wake-reason histogram.
  Wake reason = the tagged wake lock on the same line, else the `stats=0:"…"`
  payload (`battery-level`, `write`, …), else `unknown`.
- `per_hour`: one entry per wall-clock hour from the reset with
  `hour_start_ts`, `awake_s`, `awake_pct`, `level_start`, `level_end`,
  `level_steps`, `volt_start_mv`, `volt_end_mv`, `volt_slope_mv_per_h`.
- `wake_lock_tags`: each tagged open attributed to its tag (un-stripped, e.g.
  `1000:"WifiSuspend"`) with `held_s` and `wakeups`. A comment in
  `_tag_attribution` documents the heuristic: this build only has a bare
  `-wake_lock`, so a tagged open closes at the next bare removal or at the
  enclosing running-window end, whichever comes first; overlapping opens share
  the next removal.

### Metrics (`metrics`, each with `value`/`warn`/`detail`)

- `M-SLEEP`: `100 − awake %`; warn `< 85`.
- `M-AWAKE`: awake %; warn `> 11`; embeds `awake_windows`.
- `M-DRAIN`: per-hour level steps and volt slope; warn on an hour with
  `>= 3` level steps and `|slope| >= 75 mV/h`.
- `M-WL`: per-tag `held_s`, `wakeups`, `max_held_s_per_hour`, plus
  `wake_lock_tags`.
- `M-GAUGE`: history STALL (`level flat >= 4 h` and `>= 30 mV` decay) and CLIFF
  (`>= 15 pt` level-step run against `<= 50 mV` movement); warn on `>= 1` STALL
  or `>= 3` CLIFF.
- `M-SLEEPCUR`: volt-slope back-out over history-verified slept intervals
  `>= 30 min`, `implied mA = |slope| × 2400 / 800`, `value = median`;
  `insufficient-data` when there is no `volt=` trace or no qualifying interval.
- `M-SAMPLER`: `insufficient-data` unless the CSV has a `sampler_connect_s`
  column (then median and warn `> 20 s`).

Legacy/CSV-only runs emit every metric as `{"status": "insufficient-data"}`
(plus the optional M-SAMPLER column case).

### Tripwires

With `--history`, `tripwires` is history-derived; without it, all remain
`insufficient-data` as in B1.

- `T-K1`: `event\d+`-family tag over `60 s` held or `600` wakeups in any wall
  hour, in at least two wall-hours; `insufficient-data` when the artifact has no
  tagged wake-lock events at all.
- `T-K1b`: `insufficient-data` (needs the kpd drop counter, stage B3 sidecar).
- `T-W1`: `WLAN AHB ISR` `> 4 min/h` or any `MT662x` tag `> 10 min/h`;
  `insufficient-data` when no such tag exists.
- `T-HW`: `M-SLEEPCUR` median `> 15 mA`; `insufficient-data` when M-SLEEPCUR is.
- `T-G1`: `>= 3` CLIFF events.

### Verdict shape

- CSV + history: every B1 key is preserved; `history`, `metrics`, and the
  history-derived `tripwires` are added. `run_class` stays the B1 CSV verdict.
- History-only: B1 keys are preserved (`artifact` with a null path), P1 =
  history span `>= 172800 s`, P2 `not-evaluated`, P3 `not-evaluated`.
  `run_class` is `PASS` (span ok, lint clean, no tripwire fired),
  `FAIL-exhaustion` (span short) or `TRIPWIRE` (span ok but a tripwire fired —
  see Deviations). The `history` object contains
  `{path, reset_ts, span_s, events, awake, per_hour, wake_windows_count,
  wake_lock_tags}`; JSON is `sort_keys=True` throughout.

## Real-artifact smoke run

Command (as requested; the live history artifact was used read-only and is not
committed):

```
$ python3 -m py_compile tests/soak/soak_analyze.py
$ python3 tests/soak/soak_analyze.py \
    --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt \
    --run-id run1-hist --out /tmp/run1-hist.json; echo rc=$?
rc=0
$ python3 -c "import json;d=json.load(open('/tmp/run1-hist.json'));print(d['history']['awake']);print([m for m in d['metrics']]);print(d['tripwires'])"
```

Real output (the `wake_reasons` values are live app/wakelock tags; they are
abbreviated here rather than pasted, see Deviations):

```
{'fraction_pct': 19.55,
 'histogram': {'<1m': 367, '1-5m': 22, '5-15m': 11, '15-30m': 3, '>30m': 3},
 'max_s': 3544.9, 'mean_s': 62.4, 'median_s': 3.1,
 'total_s': 25341.9, 'windows': 406,
 'wake_reasons': '<22 distinct live tags: alarm/NetworkStats/wifi-data/...>'}
['M-AWAKE', 'M-DRAIN', 'M-GAUGE', 'M-SAMPLER', 'M-SLEEP', 'M-SLEEPCUR', 'M-WL']
{'T-G1': 'clear', 'T-HW': 'clear', 'T-K1': 'clear',
 'T-K1b': 'insufficient-data', 'T-W1': 'insufficient-data'}
```

Other figures from the same run:

- reset `2026-12-15T17:15:40-0600`, span `129628.933 s` = `36.01 h`, 1958 events,
  406 wake windows, 28 tagged wake-lock tags.
- `M-SLEEP` 80.45 % (warn), `M-AWAKE` 19.55 % (warn), `M-DRAIN` warn,
  `M-GAUGE` 2 STALL / 1 CLIFF (warn), `M-SLEEPCUR` median 0.0 mA over 11 slept
  intervals (only 15 `volt=` tokens in the artifact, so most intervals are
  flat), `M-SAMPLER insufficient-data` (CSV has no `sampler_connect_s`).
- Combined `run_class` is `INVALID_START` / `FAIL-exhaustion`: the B1 CSV starts
  at level 72 % (post-cliff) and spans only `24231 s`, so the B1 verdict is
  unchanged by the history channel.

This matches the expected shape: reset correct, span ≈ 36 h, awake ≈ 20 %, and
the idle/cliff structure visible in the 406-window histogram.

## Verification performed

- `python3 -m py_compile` passes.
- CSV-only run: all B1 keys and verdict unchanged, all metrics
  `insufficient-data`, all tripwires `insufficient-data`.
- History-only on the 36 h artifact: `FAIL-exhaustion`, P2 `not-evaluated`, all
  required `history` keys present.
- Privacy hit: a copy with a forbidden SSID in /tmp → exit `2`,
  `run_class = REDACT_REQUIRED`, no parsed event content in the verdict.
- Stage-B3 flags (`--sidecar-dir`, and by the same branch `--exp-s1`/`--legs`) →
  exit `3`.
- Determinism: two runs on the same inputs are byte-identical apart from
  `run_id`.
- Synthetic histories (in /tmp) exercised: 50 h history-only `PASS`, 50 h with a
  fired T-K1 → `TRIPWIRE`, T-K1 fired, T-W1 fired, T-G1 fired (3 CLIFF), T-HW
  fired through a synthetic 30 mA-equivalent sleep slope.

## Deviations / interpretations

1. **Repeated `+running` is a state marker.** The real build re-emits
   `+running` on event lines during a long awake window (three consecutive lines
   around +1d03h30m, many in the 00:42–04:17 cliff). Pairing each `+running` as
   a new transition produced 407 windows and an unbalanced-pairing note. The
   parser now treats a start while already awake as a no-op; the real artifact
   yields 406 windows, one dangling window closed at span end, and the note is
   kept.
2. **Wake reason fallback.** Taking the literal first raw token gave meaningless
   reasons (`volt`, `top`, `fg`, `job`). The examples in the task
   (`battery-level`, `write`) are `stats=0:"…"` payloads, so the fallback is
   tagged wake lock → `stats=` payload → `unknown`.
3. **DRAIN slope sign.** A discharging volt trace falls, so the per-hour slope
   is negative; the warn check uses `|slope| >= 75 mV/h` (the spec's storm
   signature). The signed slope is still reported in `per_hour`/`M-DRAIN`.
4. **SLEEPCUR sign.** The given formula has no minus sign; applying it to a
   falling trace would always give a negative "mA" and T-HW could never fire.
   The reported `value`/`implied_ma` is the positive magnitude
   (`|slope| × 2400 / 800`), with the signed `slope_mv_per_h` kept per interval.
   This matches T-HW's "> 15 mA-equivalent".
5. **CLIFF run segmentation.** The spec does not define where one level-step run
   ends. A run is broken when consecutive steps are more than 15 min apart
   (`GAUGE_CLIFF_MAX_STEP_GAP_S = 900`); on the real artifact this isolates the
   ~70 s-per-step cliff (67 pt against ~42 mV → one CLIFF) instead of merging all
   36 h of decreasing steps into one run. Without this, no CLIFF is detected.
6. **T-K1 "sustained".** Implemented as at least two wall-hours over the
   threshold, not necessarily consecutive; the task says "sustained over ≥ 2
   hours" without defining adjacency.
7. **History-only run class when a tripwire fires.** The task only defines
   PASS/FAIL-exhaustion/REDACT_REQUIRED. With span ok but a tripwire fired,
   `run_class` is `TRIPWIRE` (the only branch not covered by the stated PASS
   condition). This class is an assumption, not a spec-defined taxonomy name.
8. **`history.events` is a count** (integer), not the event list, keeping the
   verdict compact and deterministic.
9. **CSV-only `metrics` key is new.** B1 keys/values are intact; the B1 verdict
   simply gains the `metrics` object (all history-sourced entries insufficient).
10. **Unreadable input exits 1**, not the old stage-B1 code 3, so 3 means only
    "stage-B3 flag".
11. **Live identifiers are not pasted** into this report: the real history's
    `wake_reasons` contain app/wakelock tags (app identifiers are on the spec's
    never-captured list). The numeric shape is reported instead.

## Unverified / known limitations

- T-K1, T-W1, T-G1 and T-HW were exercised only on synthetic histories; the real
  36 h artifact happens to be quiet on all of them, so no real fired-tripwire
  evidence exists yet.
- T-K1b is intentionally `insufficient-data` (no sidecar/kpd drop-counter).
- M-SLEEPCUR on the real artifact is effectively uninformative: only 15
  `volt=` events exist and most slept intervals have no voltage movement
  (median 0.0 mA). The RK-9 routing is implemented, but the granularity question
  remains for EXP-S1.
- The tagged-removal attribution is a heuristic by construction (no
  `-wake_lock=<tag>` on this build); overlapping wake locks inflate `held_s`.
- History-only P2 (grace pulls) is deferred as specified; history-only never
  evaluates P3.
- The 48 h PASS path was verified only with a synthetic 50 h history; the real
  artifact is 36 h and therefore `FAIL-exhaustion`.
- No EXP-S1 leg slicing, sidecar parsing, or OBSERVE/A-SILENCE rule was added;
  those remain stage B3.
