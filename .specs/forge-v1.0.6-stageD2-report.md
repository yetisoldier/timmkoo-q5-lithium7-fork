# Forge — v1.0.6 stage D2 report: `docs/releases/v1.0.6.md` (N5)

## Scope

Wrote the TEST-build release note at `docs/releases/v1.0.6.md` and this report.
No other file was touched. Pre-existing modified/untracked files in the repo
(`CURRENT-STATUS.md`, other `.specs/*`) are not mine.

## Sources read

- `docs/releases/v1.0.5.md` (structure, tone, matrix style, ✅/⚠️/❌ usage).
- `manifests/release-v1.0.5.json` (image and bundle pins, copied verbatim).
- `.specs/bob-v1.0.6-power-soak-spec.md` line 567 (N5 row; the row is the
  full-width table cell at line 567), §11 lines 771–930 (addendum:
  zero-contact regime, EXP-S1, byte-identical images), §5.1 lines 482–486
  (tripwire thresholds and armed responses).
- `docs/validation/soak-gate-48h.md` §1.1 and §8 (stance and tripwire table).
- `docs/validation/v1.0.5-soak-run1-2026-12-16.json` (`gate_result`,
  `v1.0.6_resolution`) and the redacted run-1 CSV.
- `.specs/forge-v1.0.6-stageD1-report.md` (N4 status).

## What the release note contains

1. Title `# Q5 Lithium 7 — v1.0.6 (Experimental Prerelease / TEST build)`,
   opening TEST-build disclaimer, and the plain statement that the boot,
   system and logo images are byte-identical to v1.0.5 with nothing new to
   flash.
2. A verbatim pin table (bytes + SHA-256) sourced from
   `manifests/release-v1.0.5.json`, plus a note that no v1.0.6 package exists
   and the last packaged artifact is the v1.0.5 bundle.
3. Change summary: the gate protocol document, the analyzer with tests and
   fixtures, the run-1 artifact redaction, and the tripwire table as the only
   path to firmware change; D48/W4/OQ-3 explicitly armed, not implemented.
4. "Why this release exists": run 1 started at 72 %, died ~7 h in, death
   bracketed 03:58–04:29 and estimated ~04:14 on 2026-12-17, classified
   INVALID_START + FAIL-exhaustion; the 48 h result remains unknown.
5. Proven vs. Unknown matrix in the v1.0.5 style, with the seven requested
   rows plus one scope-limiting row.
6. Tripwire table T-K1 / T-K1b / T-W1 / T-HW / T-G1 with thresholds, armed
   responses, the one-design-per-tripwire rule, the non-response rule, and the
   current `insufficient-data` state on run-1 evidence.
7. The single §11 addendum paragraph: zero-contact run-2 regime, history ring
   as recorder, EXP-S1 pre-gate experiment, images unchanged, no other release
   content change.
8. Installation/rollback (nothing to install; supported path remains
   v1.0.4 → v1.0.5; no blind downgrades), known limitations, testing evidence,
   and references.

## Pin self-check (pasted)

Manifest values (read with `json.load`):

```text
boot.img 16777216 510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2
logo.bin 3145728 8dfee5d07788fdcd019d4c9963b05f6f54de0e251d2909a01b612a771eb4ac02
system.img 761761792 d9102e96452340c51b5cd3a559b9a4d50538a745d2fb3e7ad8f6e88bab93c2d9
bundle Q5-Gen7-Lithium7-v1.0.5.zip 332790853 705921fde355a49d0804a739b70fae8fea7c15e02f109b28f20bbb352056f3d4
```

Release-note values (`sed -n '11,16p' docs/releases/v1.0.6.md`):

```text
| Image | Bytes | SHA-256 |
|---|---:|---|
| `boot.img` | 16777216 | `510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2` |
| `logo.bin` | 3145728 | `8dfee5d07788fdcd019d4c9963b05f6f54de0e251d2909a01b612a771eb4ac02` |
| `system.img` | 761761792 | `d9102e96452340c51b5cd3a559b9a4d50538a745d2fb3e7ad8f6e88bab93c2d9` |
```

All three match byte-for-byte. Bundle filename, size and hash in the note match
the manifest too.

Re-checked programmatically (regex-extract the markdown table, compare with
`json.load` of the manifest):

```text
boot.img: match=True
logo.bin: match=True
system.img: match=True
bundle filename in note: True bytes: True sha: True
ALL IMAGE PINS MATCH: True
```

## Heading self-check (pasted)

```text
$ grep -n '^#' docs/releases/v1.0.6.md
1:# Q5 Lithium 7 — v1.0.6 (Experimental Prerelease / TEST build)
7:## Images — byte-identical to v1.0.5
19:## Change Summary
30:## Why this release exists: soak run 1 failed
40:## Proven vs. Unknown Matrix
53:## Tripwires — the only path to firmware change
67:## Run-2 observation regime (2026-12-18 addendum)
71:## Installation & Rollback
79:## Known Limitations
87:## Testing Evidence
94:## References
```

## Evidence run (no files changed)

- `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/soak/test_soak_analyze.py -q`
  → `19 passed in 1.63s`.
- Run-1 replay:
  `soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv`
  → `run_classes: ["INVALID_START", "FAIL-exhaustion"]`, death estimate
  `2026-12-17T04:14:18-0600`, window `03:58:48 .. 04:29:48`, all five
  tripwires `insufficient-data`. These are the numbers quoted in the note.
- Privacy sweep: the only remaining MAC-shaped tokens in the tracked CSVs are
  the documentation placeholders `aa:bb:cc:dd:ee:ff` and
  `02:00:00:00:00:00`; the IPv4-shaped hit is the Apple Music version string
  `4.9.7.2`, not an address. This supports the redaction row.

## Deviations and notes

1. **Extra matrix row.** Added "Analyzer on a Real Gate Artifact" ❌ Unknown
   alongside the requested "Analyzer + Tests" ✅ Proven row, so the ✅ is not
   read as validation against real run-2 data. No requested row was dropped.
2. **Bundle pin included.** The task asked for boot/system/logo pins. I also
   included the v1.0.5 bundle filename/size/hash, clearly labelled as the last
   packaged artifact (not a v1.0.6 package), because "nothing new to flash" is
   stronger with the existing bundle named. No v1.0.6 bundle is implied.
3. **"Images identical" evidence framing.** v1.0.6 produces no new image
   artifacts to hash, so the ✅ rests on the manifest pins plus the spec's
   byte-identical declaration; the note says this explicitly rather than
   implying a fresh build was compared.
4. **Added paragraph placement.** §11's paragraph is a dedicated short section
   ("Run-2 observation regime (2026-12-18 addendum)") containing exactly one
   paragraph, followed by "No other release content changes" in the change
   summary. This keeps the paragraph identifiable without restructuring the
   v1.0.5 pattern.
5. **No new testing.** No on-device work was possible or needed (no image
   change). Only host-side pytest and the analyzer replay were run; the report
   records their exact results.
6. **Tone/emoji.** Only ✅/⚠️/❌ as in v1.0.5; no other emoji. No claim of a
   completed soak, a fired tripwire, or a v1.0.6 package.
