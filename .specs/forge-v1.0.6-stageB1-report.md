# Forge report — v1.0.6 stage B1: legacy-CSV soak analyzer

Task: implement `tests/soak/soak_analyze.py` (analyzer, legacy CSV path only).
Spec ranges read: §4.1 lines 327–348, §4.3 lines 399–441, N1 lines 559–568,
§6 lines 587–611. No other source file was touched.

## Files

| Path | Change |
|---|---|
| `tests/soak/soak_analyze.py` | new, 450 lines, Python 3 stdlib only |
| `.specs/forge-v1.0.6-stageB1-report.md` | this report |

`tests/soak/` was newly created for the file. `CURRENT-STATUS.md` was already
modified before this task and is untouched.

Behaviour implemented: both CSV shapes (8- and 9-column, extra
`time_on_battery` ignored), `NA`/`OFFLINE` rows as valid rows, garbled or
non-finite numerics counted in `rows_bad` and never raised, privacy lint over
the raw text before evaluation (MAC/IPv4/`SSID:` with the five documented
placeholders), A-START/anchor/`no_reset`, STALL and CLIFF annotations, legacy
OFFLINE bracket (`offline_start − cadence/2`, window `[start − cadence, start]`),
P1/P2/P3, severity-ordered `run_classes` + primary `run_class`, and all five
tripwires `insufficient-data`. `--history`, `--sidecar-dir`, `--exp-s1`,
`--legs` are declared and exit 3 with
`not implemented in this stage (stage B2)`.
Exit codes: 0 verdict produced, 2 `REDACT_REQUIRED`, 3 stage-B2 flag.

## Self-check (verbatim)

```
$ cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
$ python3 -m py_compile tests/soak/soak_analyze.py
(no output)
$ python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id run1-replay --out /tmp/run1-verdict.json; echo rc=$?
rc=0
$ cat /tmp/run1-verdict.json
{
  "annotations": {
    "cliff_events": [
      {
        "drop_pt": 23,
        "from_ts": "2026-12-17T02:56:49-0600",
        "level_from": 63,
        "level_to": 40,
        "to_ts": "2026-12-17T03:27:49-0600",
        "volt_delta_mv": -26
      },
      {
        "drop_pt": 25,
        "from_ts": "2026-12-17T03:27:49-0600",
        "level_from": 40,
        "level_to": 15,
        "to_ts": "2026-12-17T03:58:49-0600",
        "volt_delta_mv": -16
      }
    ],
    "death_estimate_ts": "2026-12-17T04:14:18-0600",
    "death_window": [
      "2026-12-17T03:58:48-0600",
      "2026-12-17T04:29:48-0600"
    ],
    "offline_start_ts": "2026-12-17T04:29:48-0600",
    "stall_plateaus": [
      {
        "end_ts": "2026-12-17T00:21:48-0600",
        "level_pct": 72,
        "n_samples": 7,
        "start_ts": "2026-12-16T21:14:58-0600",
        "voltage_mv": 3589
      }
    ]
  },
  "artifact": {
    "path": "docs/validation/q5-soak-samples-run1-2026-12-16.csv",
    "rows": 41,
    "rows_bad": 0,
    "rows_offline": 27,
    "rows_online": 14
  },
  "p1": {
    "ok": false,
    "required_s": 172800,
    "span_s": 24231
  },
  "p2": {
    "count": 0,
    "ok": false,
    "required": 2,
    "window_start_ts": "2026-12-18T21:14:58-0600"
  },
  "p3": {
    "level_pct": null,
    "status": "not-evaluated"
  },
  "privacy_lint": {
    "findings": [],
    "ok": true
  },
  "reasons": [
    "A-START: first discharging sample at level 72 % < 99 % (INVALID_START)",
    "P1: on-battery span 24231 s < 172800 s",
    "P2: 0 online sample(s) after anchor+172800 s (need 2)",
    "P3: no post-soak charging sample (not-evaluated)",
    "death bracketed 2026-12-17T03:58:48-0600 .. 2026-12-17T04:29:48-0600, before 48 h (FAIL-exhaustion)"
  ],
  "run_class": "INVALID_START",
  "run_classes": [
    "INVALID_START",
    "FAIL-exhaustion"
  ],
  "run_id": "run1-replay",
  "start": {
    "a_start": false,
    "anchor_level_pct": 72,
    "anchor_ts": "2026-12-16T21:14:58-0600",
    "no_reset": true
  },
  "tripwires": {
    "T-G1": "insufficient-data",
    "T-HW": "insufficient-data",
    "T-K1": "insufficient-data",
    "T-K1b": "insufficient-data",
    "T-W1": "insufficient-data"
  }
}
```

Two consecutive runs produced byte-identical JSON (`diff -q` clean), confirming
the deterministic `sort_keys=True` output.

## Expected vs measured (run-1 replay)

| Expected | Measured |
|---|---|
| rows 41 / online 14 / offline 27 / bad 0 | 41 / 14 / 27 / 0 |
| privacy lint clean | `{"ok": true, "findings": []}` |
| one stall plateau, true length | 7 samples, 72 % / 3589 mV, 21:14:58 → 00:21:48 |
| cliff 63→40, volt_delta −26 mV | present, `drop_pt` 23, `volt_delta_mv` −26 |
| offline_start 2026-12-17T04:29:48-0600 | exact |
| death estimate inside 04:10–04:25 | 04:14:18-0600 (window 03:58:48–04:29:48) |
| `run_classes` has INVALID_START **and** FAIL-exhaustion | `["INVALID_START","FAIL-exhaustion"]` |
| `no_reset` true | true |
| primary `run_class` | `INVALID_START` (severity order) |

On the plateau: file lines 2–8 (data rows 1–7) are 72 %/3589 mV; data row 8 is
71 %/3586 mV, so the identical run is **7** samples. The prompt's "8 … check the
data" parenthetical is the reason for reporting 7.

## Additional edge-path checks (ad-hoc, `/tmp`, not committed)

| Case | Result |
|---|---|
| 9-column PASS fixture, 50 h discharge + OFFLINE + recharge 95 % | rc 0, `run_class` PASS, P1/P2/P3 pass, `rows_bad 0` |
| 4 rows with `NaN`, `inf`, `banana` numerics | rc 0, `rows_bad 3`, no crash |
| planted MAC `aa:bb:cc:dd:ee:01` | rc 2, `REDACT_REQUIRED` |
| planted IPv4 `10.1.2.3` | rc 2, `REDACT_REQUIRED` |
| planted `SSID: real-home` | rc 2, `REDACT_REQUIRED`, token `real-home` |
| documented placeholders only (`home-net`, `aa:bb:…:ff`, `02:00:…`, `<device>`) | rc 0, clean |
| each of `--history/--sidecar-dir/--exp-s1/--legs` | rc 3, stage-B2 message |

## Deviations / decisions

1. **Line count 450** — at the top of the requested 250–450 range; functionality
   was not traded for it.
2. **Two cliff events on run 1.** The rule (`drop ≥ 15 pt` and `|ΔV| ≤ 50 mV`)
   also matches the next step 40→15 (−16 mV). Both are genuine annotations;
   63→40 is the expected one.
3. **Exit code 3** for a supplied stage-B2 flag (the contract fixed only 2 for
   redaction); the message is the required one.
4. **`p3` JSON** is `{"status": "pass"|"fail"|"not-evaluated", "level_pct": …}`;
   the no-data case is exactly `"not-evaluated"`.
5. **`FAIL-stability`** is emitted only when there is no exhaustion and P2 or P3
   fails; `PASS` otherwise. Severity order is REDACT > INVALID_START >
   FAIL-exhaustion > FAIL-stability > PASS.
6. **`rows_bad`**: a non-OFFLINE row whose core numeric is `NA` counts bad; a
   row with `NA` level (or `OFFLINE` wifi) is an offline row, never bad.
7. **Privacy**: findings are unique `{kind, token}` pairs; the placeholder allow
   list is case-insensitive; a quoted SSID token has surrounding quotes stripped.
   `rows_*` counts are still emitted on a redacted verdict, but start/P1–P3/
   annotations stay null because no rule is evaluated.
8. **Not declared:** `--budget-json` (mentioned in spec N1) is outside the
   stage-B1 CLI contract and omitted.

## Unverified / not in scope

- The pytest suite (N2) is stage B2 and was not written; the 9-column and PASS
  paths were verified only with throwaway `/tmp` fixtures.
- `--history` ingestion, A-SILENCE/OBSERVE, EXP-S1 legs, sidecars and the
  history-sourced M-tables are intentionally absent (stage B2).
- No firmware, docs or existing test files were modified.
