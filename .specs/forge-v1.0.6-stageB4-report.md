# Forge — v1.0.6 stage B4 report: `--h2` header cross-check

Scope: `tests/soak/soak_analyze.py` plus this report. No other file was
touched. `tests/soak/` is still untracked in this worktree, so `git diff` shows
nothing for the analyzer; the stage-B4 changes are additive and the B1/B2/B3
outputs were diffed byte-for-byte against pre-change baselines (below).

Spec read: `.specs/bob-v1.0.6-power-soak-spec.md` §4.2 H2 / artifact table
(358, 384–386, 875) and §4.3 M-SLEEP cross-check (434), plus the B4 task.

## What changed

### 1. CLI and input handling

- New `--h2 PATH` option: the full `dumpsys batterystats` header captured on the
  end-window pull (artifact H2).
- `main()` reads H2 up front; an unreadable path prints
  `soak_analyze: cannot read <path>` and exits `1`, matching `--csv`/`--history`.
- The H2 text is merged into the same privacy lint as CSV, H1 and sidecars
  (`privacy_lint(h2_text)`). Any finding ⇒ `REDACT_REQUIRED`, exit `2`. In that
  branch the `h2` object carries only its `path` and `null` values, matching the
  metadata-only H1 skeleton — no parsed H2 content leaves a contaminated
  artifact.
- `--h2` is inert in `--exp-s1` mode (that mode returns before H2 handling),
  and `--h2` alone still hits the existing "one of --csv or --history is
  required" guard (exit `1`).

### 2. Parsing and cross-check

- `parse_h2()` finds the first line matching
  `^\s*Time\s+on\s+battery:\s*(.+)$` (case-insensitive). The colon directly
  after `battery` is required, so the separate
  `Time on battery screen off:` header line cannot be mistaken for the key
  line.
- The line is split on `;`; each clause is recognised by its trailing
  `realtime` / `uptime` keyword, and the duration before it is parsed by
  `_parse_h2_duration()`:
  - parenthesised percent clauses are removed before parsing, so a missing
    `(97.4%)` is fine;
  - parts are `d/h/m/s/ms`, any subset, optional/extra whitespace (`ms` is
    matched before `m`, so `839ms` is not read as 839 minutes);
  - an unparseable/missing part stays `None` (no exception).
- `h2_report()` emits the top-level object required by the task:

  ```json
  {"path": "...", "h2_realtime_s": ..., "h2_uptime_s": ...,
   "h2_awake_s": realtime - uptime, "h1_awake_s": ...,
   "delta_s": h1_awake_s - h2_awake_s, "crosscheck_ok": bool|null}
  ```

  `delta_s` is rounded to 0.1 s and normalised from `-0.0` to `0.0`;
  `h2_awake_s` is rounded to millisecond precision. `crosscheck_ok` is `true`
  when `|delta_s| <= 120 s` **or** `|delta_s| <= 5 %` of `h2_awake_s`; `null`
  when H1 or either H2 total is unavailable (so a missing `--history` changes
  nothing else).
- A failed cross-check appends one `verdict["reasons"]` line naming H1 awake,
  H2 realtime−uptime, the delta and the tolerance. It never touches
  `run_class`/`run_classes` (annotative), and P1/P2/P3 are not modified.

### 3. P1 from H2 for legacy CSV shapes

- `evaluate()` gained an optional `h2_realtime_s` parameter. When it is not
  `None` (legacy CSV, i.e. `csv_is_v2()` false, with a parseable H2 line), P1
  spends `h2_realtime_s` instead of `last_online.ts_epoch - anchor.ts_epoch`
  and sets
  `"detail": "P1: span from H2 realtime (CSV carries no batt_realtime_s)"`.
- The failure reason also names the H2 source:
  `P1: on-battery span ... < 172800 s (H2 realtime)`.
- v2 CSVs (header has `batt_realtime_s`) and the history-only path keep their
  P1 logic; H2 only annotates them.
- `_write_payload()` is unchanged: deterministic `json.dumps(..., sort_keys=True,
  indent=2)`.

## Self-check output (pasted)

```
$ python3 -m py_compile tests/soak/soak_analyze.py
py_compile rc=0
$ python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --h2 /tmp/h2.txt --run-id h2-smoke --out /tmp/h2.json && python3 -c "import json;print(json.load(open('/tmp/h2.json'))['h2'])"
{'crosscheck_ok': False, 'delta_s': -78889.3, 'h1_awake_s': 25341.9, 'h2_awake_s': 104231.17, 'h2_realtime_s': 126084.839, 'h2_uptime_s': 21853.669, 'path': '/tmp/h2.txt'}
self-check rc=0
```

The `crosscheck_ok: false` is expected: the task's example H2 line (awake
104231.17 s) does not describe the 36 h scratch history (H1 awake 25341.9 s).
The appended reason line in that run is:

```
H2 cross-check: H1 awake 25341.9 s vs H2 realtime-uptime 104231.17 s (delta -78889.3 s; tolerance 120 s or 5 % of H2 awake)
```

`run_class` stayed `FAIL-exhaustion`, i.e. the annotation did not change it.

## Regression evidence

Pre-change baselines were captured to `/tmp/b4/base_*.json` before editing.
After the change the same three commands produced byte-identical JSON
(`diff -q` clean):

- `--csv docs/validation/q5-soak-samples-run1-2026-12-16.csv` (run-1 legacy)
  ⇒ `INVALID_START`, `["INVALID_START", "FAIL-exhaustion"]`, P1 span 24231 s;
- `--history .../q5-bst-history.txt` (history-only) ⇒ `FAIL-exhaustion`,
  wake/awake metrics unchanged;
- `--csv ... --history ...` (combined) ⇒ unchanged.

Additional smokes (all `/tmp`, nothing copied into the repo):

- **Cross-check true (both bands exercised directly):** H2
  `1d 12h 0m 28s 933ms realtime; 1d 4h 58m 7s 33ms uptime` ⇒
  `h2_awake_s 25341.9`, `delta_s 0.0`, `crosscheck_ok true`; no reason line.
  Direct helper checks: 120.0 s passes / 120.5 s fails on a small total;
  500.0 s passes / 501.0 s fails at a 10000 s awake total; a 0 s awake total
  passes at 120 s and fails at 121 s; any missing side ⇒ `null`.
- **Whitespace / missing percent:** extra spaces and both `(xx %)` clauses
  removed still parse to the same `126084.839` / `21853.669`; a preceding
  `Time on battery screen off:` line is ignored.
- **P1 from H2:** run-1 legacy CSV + H2 `2d ... realtime; 1d ... uptime` ⇒
  `p1.ok true`, `p1.span_s 172800`, `p1.detail` names H2, span 24231 s no
  longer used.
- **Privacy:** H2 containing a non-allowlisted MAC (`11:22:33:44:55:66`) ⇒
  `run_class REDACT_REQUIRED`, exit `2`, finding reported, `h2` metadata-only.
- **Unreadable H2** ⇒ exit `1`; **H2 with no key line** ⇒ `h2` all-null object,
  cross-check `null`, verdict unchanged otherwise; **`--h2` with no
  CSV/history** ⇒ exit `1` as before.
- **v2 CSV + H2 + H1:** H2 object attached, v2 P1/P2/P3 and class unchanged.

## Deviations / implementation decisions

1. **`h2` object shape is exactly the task's seven keys.** No extra `note`
   key was added; cross-check diagnostics live in `reasons` so the object stays
   the documented contract. The `REDACT_REQUIRED` case still emits the same
   keys with `null` values (plus `path`) for shape consistency with H1.
2. **P1 uses H2 even when no anchor exists.** H2's realtime is a whole-run
   total anchored at the battery-stats reset, so it is evaluated whenever it
   parses. A missing A-START anchor still yields `INVALID_START` independently;
   this only means the P1 number is not silently withheld.
3. **`h2_awake_s` and `delta_s` rounding.** Millisecond precision for
   `h2_awake_s` and 0.1 s for `delta_s` avoid float noise
   (`104231.17000000001`, `-0.0`) in the JSON; both are still the stated
   arithmetic. `h2_realtime_s` / `h2_uptime_s` are emitted as parsed.
4. **`--h2` is inert with `--exp-s1`.** The EXP-S1 verdict is a separate
   pre-registered output with its own inputs (`--legs`, `--history`); the task
   said "no other behavior change", so H2 is neither linted nor reported there.
   If that mode should lint H2 too, it is a one-line addition.
5. **H2 without a parseable key line is not an error.** It matches the
   best-effort sidecar/H1 philosophy: the verdict is produced, the `h2` object
   is null, and P1 keeps the CSV-based span.

## Notes / unverified

- The real end-window H2 artifact does not exist yet; all H2 smokes are
  synthetic lines plus the real 36 h scratch H1. The task's example line was
  used verbatim for the paste.
- Only the `Time on battery:` totals are parsed; the H2 discharge-step table
  (mentioned in spec 4.2) is not consumed in this stage.
- No pytest fixture was added (the task restricts changes to the analyzer and
  this report), consistent with stage B3's unverified note. A future
  `tests/soak/test_soak_analyze.py` case should pin the true/false bands, the
  missing-percent shape and the privacy path.
- `tests/soak/` remains untracked in this worktree (`git status` shows it as
  `??`); commit handling is outside this task.
