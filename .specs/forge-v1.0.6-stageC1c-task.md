# Forge task — v1.0.6 stage C1c: the four EXP-S1 fixture sets only

Extend `tests/soak/make_fixtures.py` (C1a + C1b exist). Add ONLY the EXP-S1 fixtures below plus
their README rows. No pytest yet. Keep reasoning short; write code.

EXP-S1 format: boundary CSV with header `leg,start_ts,end_ts` (ISO timestamps, legs `A1`, `B`,
`A2` in order, each 2 h), plus a history text file whose events cover the three legs. The
analyzer is run as:
`python3 tests/soak/soak_analyze.py --exp-s1 --legs <boundary.csv> --history <history.txt> --out <json>`
and must emit `{"mode": "exp-s1", "legs": {...}, "verdict": "<one of the four>", "rule": "..."}`.

Create these four pairs (history text ≤ 400 lines, same history line format as C1b, allowlisted
identifiers only, reset line at the start of A1):

1. `exp-s1-transient.csv` + `history-exp-flip.txt` — A1 ≈ 5 % awake, B ≈ 50 % awake, A2 ≈ 5 %
   awake ⇒ verdict `sampler_convicted_transient`.
2. `exp-s1-exonerated.csv` + `history-exp-exon.txt` — A1 ≈ 10 %, B ≈ 10 %, A2 ≈ 10 %
   ⇒ `sampler_exonerated`.
3. `exp-s1-persistent.csv` + `history-exp-persist.txt` — A1 ≈ 5 %, B ≈ 50 %, A2 ≈ 50 %
   ⇒ `sampler_persistent_contamination`.
4. `exp-s1-inconclusive.csv` + `history-exp-incon.txt` — A1 ≈ 5 %, B ≈ 10 %, A2 ≈ 10 %
   ⇒ `inconclusive`.

The awake fraction of a leg = sum of awake spans in the leg / leg duration (7200 s). Build the
history by emitting `+running` / `-running` pairs whose offsets land inside the legs so the
computed fractions are what each verdict band requires. Run the analyzer on each pair and
confirm the verdict matches the file name; if not, adjust the fixture until it does.

Self-check (paste):
```
cd /home/yetisoldier/projects/timmkoo-q5-lithium7-fork
python3 tests/soak/make_fixtures.py
for t in transient exon persist incon; do
  python3 tests/soak/soak_analyze.py --exp-s1 --legs tests/soak/fixtures/exp-s1-$t.csv --history tests/soak/fixtures/history-exp-$([ $t = transient ] && echo flip || echo $t).txt --out /tmp/exp-$t.json
  python3 -c "import json;d=json.load(open('/tmp/exp-$t.json'));print('$t',d.get('verdict'),{k:round(v.get('fraction_pct',0),1) for k,v in d.get('legs',{}).items()})"
done
```
Write `.specs/forge-v1.0.6-stageC1c-report.md` (verdicts + fractions, deviations). Touch only
`tests/soak/` and the report.
