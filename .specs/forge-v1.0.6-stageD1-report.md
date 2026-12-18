# Forge — v1.0.6 stage D1 report: `docs/validation/soak-gate-48h.md` (N4)

## Scope

Wrote the normative operator-facing 48-hour soak-gate document at
`docs/validation/soak-gate-48h.md` (724 lines). Created this report only.
No other file was touched. The pre-existing untracked
`.specs/forge-v1.0.6-stageD1-task.md` and the pre-existing modified
`CURRENT-STATUS.md` are not mine.

## Sources read

- `.specs/bob-v1.0.6-power-soak-spec.md` lines 327–468 (§4.1–§4.4), 478–553
  (§5.1, §5.3, §5.5), 771–930 (§11 addendum), and line 566 (N4 row).
- `python3 tests/soak/soak_analyze.py --help` (actual CLI, exit codes, modes).
- Real verdict JSON produced with:
  `python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt --h2 tests/soak/fixtures/history-pass-h2.txt --out /tmp/hp.json`
  — plus a v2 pulls run and the EXP-S1 fixture
  (`--exp-s1 --legs tests/soak/fixtures/exp-s1-transient.csv --history
  tests/soak/fixtures/history-exp-flip.txt`) to confirm the exact keys of
  `p1`/`p2`/`p3`, `tripwires`, `metrics`, `history.awake`, `h2`, and the
  separate EXP-S1 document.
- Existing run-1 record for the exact withdrawn `/proc/uptime` claim quote:
  `docs/validation/v1.0.5-soak-run1-2026-12-16.json`.

## What the document contains

1. Purpose/scope and the v1.0.6 stance (byte-identical v1.0.5/D47 images,
   tooling only, TEST status).
2. Ordered operator checklist: run identity, policy normalization to 0,
   charge-complete evidence, `--charged` capture, reset on the final charging
   poll (≤ 5 min pre-unplug), header snapshot, sampler stop, unplug at recorded
   t0, 48 h of silence, end-window retry (q10 min from t0+48 h to t0+52 h),
   history-first H1 + H2, two grace pulls, recharge/P3.
3. S-START-1..5 table with the exact rule IDs and numbers.
4. Logging contract: all 14 v2 CSV columns, sidecars, H1/H2, never-captured
   identifiers, privacy-at-capture and the repository lint command, plus the
   full run-record inventory.
5. Classification taxonomy and analyzer precedence
   (`REDACT_REQUIRED` > `OBSERVE` > `INVALID-CLOCK` > `INVALID_START` >
   `FAIL-exhaustion` > `FAIL-stability` > `PASS`), with INVALID vs FAIL
   explained and the analyzer's history-only `TRIPWIRE` replay class noted.
6. The §4.4 run-1 diagnostic (slope vs intercept, gauge artefact,
   capacity/calibration) and the annotative metric table with exact bands.
7. Cell care under silence: hardware cutoff, ≤ 2 attempts/week, P3,
   `INVALID-ABORT`.
8. Tripwire table T-K1/T-K1b/T-W1/T-HW/T-G1 as the only path to firmware
   change, with the non-response rule.
9. Death/revival procedure, including history capture **before level 100 %**
   (charge-full auto-reset guard).
10. EXP-S1 procedure and the four-outcome dispatch table.
11. OBSERVE/R-INSTR and A-SILENCE semantics, including P1–P3 annulment and the
    two-consecutive-OBSERVE escalation.
12. Warning box quoting the withdrawn `/proc/uptime` sleep claim, and the
    evidence box with the 2026-12-18 awake-window table quoted verbatim.
13. The sanitized sampler-script copy requirement.
14. A JSON skeleton matching the analyzer's real key names, including
    `run_class`, `run_classes`, `p1`, `p2`, `p3`, `tripwires`, `metrics`,
    `history.awake`, `h2`, `observe_evidence`, and the linked `exp_s1`.
15. Gate invocation and references.

## Accuracy checks

- `wc -l docs/validation/soak-gate-48h.md` → `724 docs/validation/soak-gate-48h.md`.
- Heading list verified with `grep -n '^#'` (16 top-level sections plus the
  subsection headings shown).
- The four awake-window data rows were diffed against spec lines 783–788 and
  match byte-for-byte (including 5.8 %, 22.6 %, 57.7 %, 57.8 % and the window
  shapes).
- The JSON skeleton was extracted and parsed with `json.loads`; all requested
  keys are present and the metric subkeys match the analyzer output
  (`M-GAUGE.stall_events` rather than the annotations key
  `stall_plateaus`).
- All thresholds were cross-checked against the spec and
  `tests/soak/soak_analyze.py` constants: 172800 s, 300 s clock tolerance,
  ±600 s grace tolerance, P3 ≥ 90 %, 2 min / 5 % H2 cross-check, M-SLEEP 85 %,
  M-AWAKE 11 %, M-DRAIN 3 steps + 75 mV/h, M-GAUGE 4 h/30 mV and 15 pt/50 mV,
  T-K1 60 s/600 wakeups, T-W1 4 min/10 min, T-HW 15 mA, T-G1 3 CLIFF/70 % of
  2400 mAh, EXP-S1 3× / +5 pt / 3 h repeat.

## Deviations and notes

1. **`exp_s1` placement.** The analyzer emits the EXP-S1 result as a separate
   `--exp-s1` document (`mode`, `legs`, `verdict`, `rule`), not as a key in the
   gate verdict. The skeleton nests that document under `exp_s1` and the text
   states it is copied into the run record; this satisfies the N4 requirement
   without pretending the gate invocation produces it.
2. **Extra skeleton keys.** I included `artifact`, `start`, `privacy_lint`,
   `t0_ts`, `t0_epoch`, `t0_source`, `silence_check`, `annotations` and
   `reasons` in addition to the requested keys, because the real analyzer
   output emits them. The block is explicitly marked `_skeleton`.
3. **9-column vs 14-column sampler.** S-START-4 names the existing 9-column
   charging sampler while §4.2 specifies the 14-column v2 contract. The
   document notes that the analyzer accepts the 9-column legacy charging shape,
   that v2 is the extended contract, and that end-window/grace rows use v2.
   This avoids an implied contradiction without changing the spec.
4. **A-START proxy.** The analyzer fails a first discharging sample below 99 %;
   the document states this is a proxy and that the operator must still record
   the stricter S-START-1 (level 100 plus FULL/4150 mV) evidence.
5. **Withdrawn-claim quote source.** The exact withdrawn-claim quote comes from
   the run-1 record (outside the assigned spec read ranges); the spec's
   correction ("sleep is batterystats realtime-vs-uptime only") is used
   alongside it. No spec range was read beyond the assigned sections, except
   the run-1 evidence file for this quote.
6. **PASS/P3 nuance.** The analyzer raises PASS on P1+P2 and reports P3
   separately. The document requires P3 evidence before closing the run, so
   `P3: not-evaluated` is not treated as a completed gate.

## Self-check output (pasted)

```text
$ wc -l docs/validation/soak-gate-48h.md
724 docs/validation/soak-gate-48h.md

$ grep -n '^#' docs/validation/soak-gate-48h.md
1:# Q5 Lithium 7 — 48-hour soak gate (v1.0.6)
17:## 1. Purpose and scope
34:### 1.1 v1.0.6 stance
49:## 2. Start state (S-START-1..5)
70:## 3. Operator checklist
75:### Phase A — setup and charge
92:### Phase B — final charging poll (≤ 5 min before unplug)
107:### Phase C — the silent window
113:### Phase D — end window and grace pulls
132:### Phase E — post-run cell health
140:## 4. What is logged
142:### 4.1 CSV v2 columns
178:### 4.2 Sidecars
190:### 4.3 H1 and H2
201:### 4.4 What is never captured
223:### 4.5 Run record inventory
239:## 5. Verdict classification
241:### 5.1 The classes
265:### 5.2 Precedence
294:## 6. What one run decides (the run-1 diagnostic)
333:## 7. Cell care under radio silence
347:## 8. Tripwires — the only path to firmware change
371:## 9. Death and revival
396:## 10. EXP-S1 pre-gate experiment
403:### 10.1 Preconditions and setup
412:### 10.2 Legs
420:### 10.3 Single end pull
442:### 10.4 Decision table (operator dispatch)
456:## 11. OBSERVE / R-INSTR and A-SILENCE
486:## 12. Warnings and standing evidence
525:## 13. Sampler script copy
538:## 14. Verdict JSON skeleton
694:## 15. Gate invocation
713:## 16. References
```

The awake-window table rows in the document were compared with the spec and
matched exactly:

```text
| Idle, Dec 15 17:15 → Dec 16 19:42 (no sampler) | 5.8 % (93 of 1586 min) | 292 short blips (~19 s mean; mean spacing ≈ 5.4 min) |
| Owner-active, Dec 16 19:42 → 21:15 | 22.6 % (21 of 93 min) | 15 windows |
| Sampler running, 21:15 → 00:42 | 57.7 % (119 of 207 min) | 11 long windows, 10–30 min each |
| Cliff, 00:42 → 04:17 | 57.8 % (124 of 215 min) | 85 short windows ~0.7 min, ~1 % drop per cycle |
```

No emoji were used. No tests were run because this stage is documentation-only.
