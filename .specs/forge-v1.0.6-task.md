# Forge task — v1.0.6: soak gate tooling, analyzer, privacy remediation (no image change)

Read these first, in this order:

1. `.specs/bob-v1.0.6-power-soak-spec.md` — the NORMATIVE design. Pay attention to §4 (gate
   protocol), §5 (tripwires), §6 (exact files to create/edit), §7 (validation baseline),
   §8 (what NOT to change), and **§11 (Addendum 2026-12-18: zero-contact gate, EXP-S1,
   A-SILENCE/OBSERVE, history channel)** — the addendum supersedes §4/§5/§6 where they differ.
2. `.specs/hermes-brief-v1.0.6-soak-watcher-addendum.md` — the evidence behind §11.
3. Existing repo conventions: `tests/`, `docs/validation/`, `docs/releases/v1.0.5.md`,
   `manifests/release-v1.0.5.json` (for the image pins you may quote in N5; copy values from
   the manifest, never retype them).

Implement EXACTLY the §6 tables as amended by §11.6:

- New files: N1 `tests/soak/soak_analyze.py`; N2 `tests/soak/test_soak_analyze.py`;
  N3 `tests/soak/fixtures/*`; N4 `docs/validation/soak-gate-48h.md`; N5 `docs/releases/v1.0.6.md`.
- Edited files: E1, E2, E3, E4 (identifier redaction in place; keep every measurement byte),
  E6 (CURRENT-STATUS.md dated block + stale line pointer).
- Explicitly NOT created: no D48 patch/series/wrapper, no manifest or package changes, no
  device-side logging daemon, no boot/system/logo image change. v1.0.6 images are byte-identical
  to v1.0.5.

Hard requirements:

- Python 3 stdlib only for the analyzer; pytest for tests. No network, no device access, no adb.
- Analyzer must be a CLI with the flags in N1, including `--history`, `--history-dir`/sidecars
  as specified, `--exp-s1 --legs`, `--out`, `--run-id`; module-level named constants with spec
  section citations; never crash on garbled rows.
- The run-1 replay pin (N2 test 1): the redacted run-1 CSV must verdict `INVALID_START` +
  `FAIL-exhaustion`, with the stall/cliff annotations and the death window ≈ 04:10–04:25 and
  `no_reset` flagged.
- Privacy lint is a hard failure on CSV, sidecars and history text: MAC-shaped, IPv4-shaped,
  quoted-SSID tokens ⇒ `REDACT_REQUIRED`; no PASS possible. Documented placeholders are allowed
  (`02:00:00:00:00:00`, `aa:bb:cc:dd:ee:ff`, `home-net`).
- Do NOT touch anything in §8 (D43–D47, kernel, evdev, gauge tables, T2 SettingsProvider,
  rejoin helper/zram/modem lockdown) and do not modify `.specs/` or `.specs` scratch.
- After the edits, run the §6 "Build & self-verification" commands and paste their real output
  in the report. Also run the repo's existing test suite to prove you broke nothing.

Deliverable: `.specs/forge-v1.0.6-report.md` with: files created/edited (paths + line counts),
the commands you ran and their output, every test count, a "deviations from spec" section (one
line each with reason), and anything you could not verify. Report honestly — no claims without
a command output.

Notes:

- The device is charging; do not use adb. Sampler cron is paused; do not resume it.
- If the spec is ambiguous, prefer the stricter reading and record the decision in the report
  under "deviations/decisions" — do not silently change the design.
