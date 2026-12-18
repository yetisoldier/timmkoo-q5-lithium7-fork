# Forge task — v1.0.6 stage B: analyzer N1 (`tests/soak/soak_analyze.py`) only

Read ONLY these line ranges of `.specs/bob-v1.0.6-power-soak-spec.md` (use `sed -n 'A,Bp'` or a
read with offset/limit, not the whole file):
- §4.1–§4.4: lines 327–468 (start state, logging, pass/fail numerics, run-1 diagnostic)
- §5.1: lines 478–487 (tripwire thresholds)
- §6 N1 row: lines 559–568 (and the §6 build/self-verification: 587–611)
- §11 addendum: lines 771–960 (zero-contact gate, A-SILENCE/OBSERVE, history channel, EXP-S1)

Also read: `docs/validation/q5-soak-samples-run1-2026-12-16.csv` (the redacted 8-column run-1
trace), `docs/validation/q5-soak-samples.csv` (the 9-column shape), and
`.specs/forge-v1.0.6-stageA-report.md` (context only).

Deliverable: `tests/soak/soak_analyze.py`, stdlib only (Python 3), implementing the N1
contract as amended by §11.6. This stage does NOT write tests or fixtures (those are stage C).

Priority order (get these right first):
1. CLI flags: `--csv`, `--history`, `--sidecar-dir`, `--run-id`, `--out`, `--exp-s1` + `--legs`,
   plus `--budget-json` accepted (optional).
2. Legacy CSV path that ingests run-1's 8-column file and the 9-column file, applies A-START
   (first discharging sample level ≥ 99; else INVALID_START), clock anchoring with `no_reset`
   flag, STALL/CLIFF annotations, OFFLINE death bracket (first OFFLINE ts − half cadence),
   P1/P2/P3 and the run class (PASS / FAIL-exhaustion / FAIL-stability / INVALID-<rule> /
   OBSERVE / REDACT_REQUIRED) + `tripwires` object {T-K1, T-K1b, T-W1, T-HW, T-G1}.
3. Privacy lint over CSV, sidecars and history text (MAC-shaped, IPv4-shaped, quoted-SSID
   tokens) → `REDACT_REQUIRED`; documented placeholders allowed: `home-net`, `aa:bb:cc:dd:ee:ff`,
   `02:00:00:00:00:00`, `<device>`.
4. `--history` parser: `±running`, `±wake_lock` tag events, wake reasons, `volt=` traces when
   present, discharge-step/level summary blocks; per-wall-hour awake table, `awake_windows`
   object, history-derived M-SLEEP/M-AWAKE/M-DRAIN/M-WL/M-GAUGE/M-SLEEPCUR with
   `insufficient-data` per missing channel. Rule A-SILENCE: any CSV/sidecar/sampler-log row in
   the silent window (t0, t0+172800 s) ⇒ run class OBSERVE with P1–P3 annulled.
5. `--exp-s1 --legs <boundary-csv>`: slice a history artifact into A1/B/A2 legs and emit the
   EXP-S1 verdict from the §11.3 decision table.

Rules: module-level named constants with spec section citations; never crash on garbled rows
(count `rows_bad`); JSON output must be deterministic; no network/device access; do not modify
any other file (no tests, no docs, no spec).

Keep your planning short — do not write a long plan or long prose. Write the file to disk
incrementally (write a first version, then patch/extend), and commit nothing.

Self-check to run and paste in the report:
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv --run-id run1-replay --out /tmp/run1-verdict.json
cat /tmp/run1-verdict.json
```
Expected on run 1: run class `INVALID_START` + `FAIL-exhaustion`, `no_reset` flagged, STALL
(level/voltage identical first 7 samples) and CLIFF (63→40) annotations, OFFLINE starting
2026-12-17T04:29:48, death bracket inside 04:10–04:25.

Write `.specs/forge-v1.0.6-stageB-report.md`: files written, the command output, line count,
deviations from spec (one line each), anything unverified.
