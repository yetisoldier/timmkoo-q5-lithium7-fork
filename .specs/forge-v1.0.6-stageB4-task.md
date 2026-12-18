# Forge task — v1.0.6 stage B4 (small): `--h2` header cross-check

Add to `tests/soak/soak_analyze.py` an optional `--h2 PATH` flag. Keep everything else working
(run-1 legacy verdict unchanged).

`--h2` is the full `dumpsys batterystats` header captured on the end-window pull (artifact H2).
Its key line looks exactly like:

```
  Time on battery: 1d 11h 1m 24s 839ms (97.4%) realtime; 6h 4m 13s 669ms (16.9%) uptime
```

(durations use d/h/m/s/ms parts; both "realtime" and "uptime" appear on the same line).

1. Parse `h2_realtime_s` and `h2_uptime_s` from that line (tolerate extra spaces / missing
   percent clauses). Privacy lint the H2 text with the same patterns (findings ⇒
   REDACT_REQUIRED, exit 2).
2. Cross-check against H1 when `--history` is present: H1 awake_s vs (h2_realtime_s −
   h2_uptime_s). Emit a top-level `h2` object:
   `{"path":..., "h2_realtime_s":..., "h2_uptime_s":..., "h2_awake_s": h2_realtime_s - h2_uptime_s,
     "h1_awake_s": ..., "delta_s": ..., "crosscheck_ok": bool}` with crosscheck_ok true when
   |delta_s| <= 120 s or <= 5 % of h2_awake_s. If it fails, add a reason line and set
   `notes`/`reasons` accordingly — do NOT change run_class (annotative).
3. When the CSV lacks `batt_realtime_s` (legacy shapes) but `--h2` is given, use h2_realtime_s as
   the realtime value for the P1 evaluation (and say so in the p1 detail string).
4. No other behavior change. Deterministic `sort_keys` output preserved.

Self-check (paste output): build a tiny /tmp H2 file with the line above plus the real scratch
history `/home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt`:
```
python3 -m py_compile tests/soak/soak_analyze.py
python3 tests/soak/soak_analyze.py --history /home/yetisoldier/.hermes/cache/scratch/q5-bst-history.txt --h2 /tmp/h2.txt --run-id h2-smoke --out /tmp/h2.json && python3 -c "import json;print(json.load(open('/tmp/h2.json'))['h2'])"
```
Write `.specs/forge-v1.0.6-stageB4-report.md` (what changed, output, deviations). Touch only
`tests/soak/soak_analyze.py` and the report.
