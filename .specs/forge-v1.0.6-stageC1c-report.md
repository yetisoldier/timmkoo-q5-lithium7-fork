# Forge report — v1.0.6 stage C1c (EXP-S1 fixtures)

## Scope

Extended `tests/soak/make_fixtures.py` with the four EXP-S1 boundary/history
pairs and their README rows. No pytest was added. Only `tests/soak/` and this
report were touched.

## Fixtures and confirmed verdicts

Boundary format: `leg,start_ts,end_ts`; legs `A1`, `B`, `A2` each 7200 s from
the history reset `2026-12-15T17:15:40-0600`.

| boundary | history | A1 awake | B awake | A2 awake | analyzer verdict |
|---|---|---:|---:|---:|---|
| `exp-s1-transient.csv` | `history-exp-flip.txt` | 5.0 % | 50.0 % | 5.0 % | `sampler_convicted_transient` |
| `exp-s1-exonerated.csv` | `history-exp-exon.txt` | 10.0 % | 10.0 % | 10.0 % | `sampler_exonerated` |
| `exp-s1-persistent.csv` | `history-exp-persist.txt` | 5.0 % | 50.0 % | 50.0 % | `sampler_persistent_contamination` |
| `exp-s1-inconclusive.csv` | `history-exp-incon.txt` | 5.0 % | 10.5 % | 10.5 % | `inconclusive` |

Self-check output:

```
transient sampler_convicted_transient {'A1': 5.0, 'A2': 5.0, 'B': 50.0}
exon sampler_exonerated {'A1': 10.0, 'A2': 10.0, 'B': 10.0}
persist sampler_persistent_contamination {'A1': 5.0, 'A2': 50.0, 'B': 50.0}
incon inconclusive {'A1': 5.0, 'A2': 10.5, 'B': 10.5}
```

History files are 51–91 lines (limit 400), deterministic, and use only the
allow-listed fictional identifiers (no new identifiers were introduced).

## Deviations

1. **Inconclusive B fraction is 10.5 %, not 10.0 %.** `_exp_verdict` checks
   exoneration first as `B <= A1 + 5 pt`; with A1 = 5.0 % that limit is exactly
   10.0 %, so a B of 10.0 % would be `sampler_exonerated`. B was moved to
   10.5 % (756 s), which is still ≈10 %, remains below `3 x A1` = 15.0 %, and
   yields `inconclusive`.
2. **Short boundary aliases.** The supplied self-check expands to
   `exp-s1-exon.csv`, `exp-s1-persist.csv`, `exp-s1-incon.csv`, while the task
   named the descriptive files. The generator emits both spellings for those
   three boundaries as byte-identical copies, so the self-check and the
   requested names agree. History filenames already match the self-check.

## Verification

* `python3 tests/soak/make_fixtures.py` runs clean and is byte-for-byte
  reproducible (SHA-256 diff of all fixture files before/after a second run).
* Each canonical and short-name boundary pair reaches the filename/table verdict.
* README updated with the EXP-S1 invocation, table and notes.
