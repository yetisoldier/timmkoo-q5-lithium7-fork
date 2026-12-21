# v1.0.7 — Soak-gate tooling repair after run 2 + zero-contact gate amendment

**Bob — Principal Software Architect — 2026-12-20**
**Scope:** measurement tooling and gate protocol only. No firmware, kernel, image,
manifest or packaging change. The v1.0.5 (D47) images in
`manifests/release-v1.0.5.json` stay byte-identical; v1.0.7 produces nothing to
flash.

Companion documents:

- Task: `.specs/bob-v1.0.7-run2-tooling-task.md`
- Summary: `.specs/bob-v1.0.7-run2-tooling-report.md`
- Source-of-truth soak spec: `.specs/bob-v1.0.6-power-soak-spec.md` (two sentences
  amended for consistency, §9 below)
- Gate protocol: `docs/validation/soak-gate-48h.md` (amended by this design, §9)
- Run-2 record: `docs/validation/v1.0.5-soak-run2-2026-12-20.md` (closed by this
  design, §10)

Privacy: this document carries no app packages, uids, MAC, IPv4 or SSID tokens.
Where the evidence requires a placeholder it uses the repository's alias forms
(`<app-N>`, `<uid-N>`, `<device>`).

---

## 1. Executive summary

Soak run 2 (`run2-2026-12-18`, v1.0.5/D47 images, zero-contact profile) produced
no end-window pull: 24 adb attempts between t0+48 h and t0+52 h all failed with
"No route to host". The revived history shows the device **alive for the whole
soak** — 2 d 04 h 20 m on-battery realtime (52 h 20 m), 0.73 % awake, Wi-Fi
supplicant disabled 99.4 % of the time — followed by a clean shutdown at level
000, twenty minutes after the t0+52 h hard stop, and revival at 2 %. The
framework disabled Wi-Fi itself at +18 m 21 s after unplug despite
`wifi_sleep_policy=0`, so the end-window retry was unreachable by construction.

The run exposed four tooling defects:

1. **Sampler duration parse:** the pull script's unit alternation `(d|h|m|s|ms)`
   matches `m` before `ms`, so `949ms` is summed as 949 **minutes**. On the real
   header this turned 188400.949 s realtime into 245340.0 and 1382.546 s uptime
   into 34142.0.
2. **Analyzer H2 clause split:** `parse_h2()` splits the `Time on battery:`
   clauses on `";"`; this ROM prints `realtime, uptime` (comma), so the uptime
   clause swallowed both durations (189783.495 s).
3. **Inverted H2 awake semantics:** `h2_report()` computes `awake = realtime −
   uptime`. On this ROM (and per AOSP semantics) the second clause — uptime — IS
   the awake clock; `realtime − uptime` is the deep-sleep share. The shipped
   fixture `history-pass-h2.txt` encodes the inverted convention.
4. **Death-procedure classification gap:** feeding the post-recharge CSV into
   `--csv` puts a post-reboot charging row into the v2 P1 clock comparison,
   producing `INVALID-CLOCK` instead of the §9.3 history-tail classification
   (`FAIL-exhaustion`; revival 2 % is in the 0–5 % band).

Design outcomes (details §8):

- One shared `Time on battery` grammar lives in the analyzer; the sampler
  imports it. Defects 1–3 collapse into a single parser with regression pins
  built from the real run-2 header line (comma separator, `ms` suffixes).
- The analyzer gains a **revival classification mode** (`--revival` +
  `--death-procedure` / `--late-contact`) implementing §9.3 from the revived H1
  tail, H2 header and revival battery dump — never from a v2 row.
- v2 P1/P2 candidacy is restricted to **on-battery rows**; P3 (charging) rows
  can never enter the P1 clock comparison again (structural fix for defect 4).
- The gate is amended for the observed reality: **an idle Q5 turns its radio
  off ~18 min after screen-off**, so under the zero-contact profile the
  history-at-revival is the *normal* terminal observation channel, not an
  exception. Run 2 closes as **FAIL-exhaustion** with P3 evidence; run 3
  schedules unchanged (≤ 2 attempts/week), with the revival capture immediate at
  the hard stop.
- v1.0.7 is the correct vehicle: a tooling/gate delta on unchanged images,
  exactly parallel to v1.0.6.

---

## 2. Requirements

### 2.1 Inputs and facts (verified against the evidence)

| Fact | Value | Source |
|---|---|---|
| t0 (unplug wall) | 2026-12-18 15:09:59 -0600 (epoch 1797628199) | run-header.json |
| End-window attempts | 24 @ 10 min cadence, all "No route to host" | endwindow-attempts.log |
| Hard stop | 2026-12-20 19:11:12 -0600 (t0+52 h) | same |
| History reset | 2026-12-18-15-09-49 | H1 RESET:TIME |
| H2 realtime (on battery) | 188400.949 s (2 d 4 h 20 m 0.9 s) | revived H2, line verified |
| H2 uptime (awake clock) | 1382.546 s (0.73 %) | revived H2 |
| Deep-sleep share | (realtime − uptime)/realtime = 99.27 % | derived |
| H1 ±running awake, sliced at shutdown | 1338.5 s over 182 windows, 0.71 % | analyzer on truncated real H1 |
| H1↔H2 cross-check delta after fixes | 44.0 s (tolerance 120 s / 5 %) | derived |
| Radio lifetime after unplug | Wi-Fi off at +18 m 21 s; supplicant disabled 99.4 % | H1 tokens |
| Death | level 000, `SHUTDOWN` control record at offset 188400.944 | H1 tail |
| Death wall clock | reset + tail offset = 2026-12-20 19:29:49 -0600 (t0+52 h 19 m) | derived; matches run record |
| Revival | power-on 21:00:15, adb answer 21:01:49, level 2 %, 3556 mV, AC charging | revival capture |
| Charging phase | 100 %, status 5, `reset-performed` row at 15:07:20 | charging-phase.csv |
| Post-recharge evidence so far | level 3 at 21:04:21 (P3 ≥ 90 % pending) | post-recharge.csv |
| Tripwires (sliced history) | T-G1 clear; T-K1/T-K1b/T-W1/T-HW insufficient-data | analyzer on truncated H1 |
| M-SLEEP / M-AWAKE (sliced) | 99.29 % / 0.71 %, no warns | analyzer on truncated H1 |

Observed broken outputs (reproduced 2026-12-20 from the sanitized copies):

- `parse_h2(real H2)` → `h2_realtime_s 188400.949`, `h2_uptime_s 189783.495`
  (both clauses summed), `h2_awake_s −1382.546`, `crosscheck_ok False`
  (delta 2811.5 s).
- Two-CSV + history + H2 + sidecar invocation → `INVALID-CLOCK`, reason
  "P1: realtime 245340 s is ahead of wall by 51278 s".
- Charging-phase-only invocation → `FAIL-exhaustion` ("no end-window row at or
  after t0+48 h") — the correct shape for a pull-free record.

A platform numeric fact that shapes the design: **the batterystats clocks stop
while the device is powered off.** The device was dead 19:29:49 → 21:00:15
(≈ 1.5 h wall), yet history offsets advance only 6.0 s between the SHUTDOWN
record and the post-boot charging events. Therefore a wall-vs-realtime
comparison involving any row captured after a power-off is meaningless, and any
row captured while charging carries a *frozen* on-battery realtime.

### 2.2 Functional requirements

| # | Requirement |
|---|---|
| F1 | `949ms` parses as 0.949 s everywhere durations are parsed (sampler, analyzer, any future consumer — exactly one grammar). |
| F2 | `Time on battery:` clause separation tolerates both `,` and `;`; the `screen off` line is never consumed; a missing clause stays `None`. |
| F3 | Analyzer H2 semantics: **awake = uptime**; **asleep = realtime − uptime**. The H1-awake cross-check compares against uptime. Header, cross-check, fixtures and gate doc agree, and the fixture line matches the real ROM shape (comma). |
| F4 | A §9 death case is classified from the revived history tail + revival level (§9.3 rule ⇒ `FAIL-exhaustion` for 0–5 %), never from a post-replay v2 row's clock comparison. P3 rows are structurally excluded from P1/P2 candidacy. |
| F5 | Post-revival content (charging events, operator interaction) must not pollute soak metrics, tripwires or the H2 cross-check: the analyzer slices the history at the terminal boundary in revival mode. |
| F6 | The revival-mode verdict is deterministic JSON with an explicit `death`/`revival` evidence block; the run-2 verdict reproduces the recorded numbers (§8.4). |
| F7 | Gate protocol amended for the radio-down zero-contact profile (§9): the §9 path is documented as the normal terminal channel; the classes a radio-down run can earn are stated; run-3 consequences stated. |
| F8 | Run 2 closes as `FAIL-exhaustion` with P3 evidence and committed, lint-clean artifacts (§10). |
| F9 | Every existing regression pin keeps passing unchanged (run-1 replay, fixtures, EXP-S1, OBSERVE) — no legacy-path edits. |

### 2.3 Non-functional constraints

- No firmware/kernel/image/manifest changes; `manifests/release-v1.0.5.json`
  untouched; no new package.
- No identifiers (app packages, per-app uids, MAC, IPv4, SSID) in any committed
  file; new/updated committed artifacts pass the analyzer lint and the §4.4
  grep gate.
- Stdlib-only Python; analyzer still single-file; deterministic outputs
  (sorted keys, no wall-clock reads).
- The deliverable of THIS document is a design: file-level change list,
  signatures, test list. No code is written by this spec.

---

## 3. Architecture options considered

Per standing rule, three viable approaches were evaluated for the two structural
questions (grammar ownership; death classification). Verdicts are in the ADRs
(§8); this section records the space.

### 3.1 Duration grammar ownership

| Option | Evaluation |
|---|---|
| O1 — Fix the sampler regex in place (`(ms|d|h|m|s)\b`), keep two parsers | Minimal diff; leaves two copies of one grammar to diverge again (this exact divergence produced defect 1 while the analyzer's copy was correct). Rejected. |
| O2 — **One grammar in the analyzer; the sampler imports it** (adopted) | The analyzer's `Time on battery` parser becomes a public function; the canonical sampler (committed to the repo, §8.6) imports it. One regex, one test surface, zero duplication. Slight coupling accepted: both are host tools in this repo. |
| O3 — CSV contract change: sampler ships the raw `Time on battery` string, analyzer parses (v3 CSV) | Cleanest separation, but changes the committed column contract, the gate doc §4.1, all v2 fixtures and every consumer, for a bug that a shared parser fixes with far less blast radius. Rejected for v1.0.7; may be revisited if a fourth consumer appears. |

### 3.2 Death-case classification

| Option | Evaluation |
|---|---|
| A — Status-quo: classify from whatever v2 rows exist | Produced `INVALID-CLOCK` on the real evidence; mixes a post-reboot charging row into a pre-mortem clock comparison. Rejected. |
| B — Eligibility filter only (charging rows excluded); no revival mode | Yields `FAIL-exhaustion` ("no end-window row") on run 2, but without the revived H1/H2/level the class is an *absence-of-evidence* inference, not the §9.3 history-tail rule; the gate doc's death narrative stays uncodable. Rejected as insufficient. |
| C — **Eligibility filter + explicit revival evaluation mode** (adopted) | The default v2 path gets the structural fix (charging rows can never reach the clock comparison), and `--revival <dump> --death-procedure` evaluates §9.3 from the authoritative post-mortem channels (H1 tail, H2 header, revival level). Matches the gate doc's intent and makes run 2's classification reproducible. |

### 3.3 The radio-down protocol gap (gate amendment options)

| Option | Evaluation |
|---|---|
| (a) **Keep the zero-contact window; the revived history is the normal terminal observation record** (adopted) | Zero changes to the measured system; aligns the doc with observed device behaviour; run 2 becomes classifiable; run 3 proceeds unchanged. Consequences spelled out in §9. |
| (b) Setup change that keeps Wi-Fi up in Doze | **No such toggle is known to exist on this ROM.** `wifi_sleep_policy=0` — the one authorized setup write — demonstrably did not hold (framework disabled Wi-Fi at +18 m 21 s). Anything stronger (a keep-awake wakelock, an app holding a WifiLock) is an on-device software change that violates S-START-3's as-shipped/quiescence contract and contaminates the very sleep record under measurement; a framework change is firmware work reserved for the tripwire path (§8 of the gate doc). Rejected. |
| (c) Alternatives: (c1) USB-cable end-window contact at t0+48 h; (c2) AP-side association logs | c1 is genuinely attractive for cell care and evidence timeliness (a cabled pull freezes the on-battery clock at the pull instant, so wall≈realtime and P1 is cleanly evaluable), but it requires (i) verified USB-adb state as shipped (unknown today — revival contact was wireless), (ii) P2 semantics for a frozen clock, and (iii) relaxation of the new on-battery-only P1 candidacy for a first cabled pull. That is a v1.0.8-class change with its own risks; **deferred with revisit criteria** (§14.2). c2 is admissible only as an operator-side, never-committed, fully-redacted annotation (AP logs are dense identifiers); it is never an analyzer input. Rejected for gating. |

---

## 4. Existing-system analysis (what the code does today)

### 4.1 Duration parsing — two copies, one wrong

- **Analyzer** (`tests/soak/soak_analyze.py`):
  `_H2_DURATION_PART_RE = re.compile(r"(\d+)\s*(ms|d|h|m|s)\b", re.IGNORECASE)`
  with the comment "`ms` must precede `m`". Correct.
- **Sampler** (`pull_v2.py`, and its committed-per-run sanitized copy
  `sampler-script.sanitized.py` — both live in the run directory, outside the
  repo): `re.findall(r"(\d+(?:\.\d+)?)(d|h|m|s|ms)", s)`. Wrong: `m` matches
  before `ms`, the trailing `s` is then unmatchable, `949ms` → 949 × 60 s.
- Repo-wide sweep: no other occurrence of the broken alternation
  (`tests/soak/make_fixtures.py` *generates* offsets, never parses them).

### 4.2 H2 clause split

`parse_h2()` does `match.group("clauses").split(";")`. The real ROM prints

```text
  Time on battery: 2d 4h 20m 0s 949ms (100.0%) realtime, 23m 2s 546ms (0.7%) uptime
  Time on battery screen off: 2d 4h 19m 40s 800ms (99.9%) realtime, 22m 42s 396ms (0.7%) uptime
```

so the whole line is one "clause"; the first keyword hit (`realtime`) parses
correctly, the `uptime` hit parses *the text up to the `uptime` keyword* — which
still contains the realtime duration — summing both (189783.495 s). The
colon-anchored `_H2_TIME_ON_BATTERY_RE` already excludes the `screen off` line;
keep that.

### 4.3 Awake semantics

`h2_report()`: `awake = realtime − uptime`. The v1.0.6 spec's own run-1
re-analysis (§2.1: "35 h realtime, 6h04m uptime (17.3 % awake)") and the gate
doc's §12 warning box ("Android uptime excludes deep sleep") both already treat
**uptime = awake**. The analyzer contradicts its own spec. On the real run-2
numbers: uptime 1382.546 s = 0.7338 % of realtime — the (0.7 %) printed by the
ROM is uptime/realtime, confirming the convention in the header text itself.

Corrected relationships:

| Quantity | Formula |
|---|---|
| Awake (absolute) | `h2_uptime_s` |
| Deep sleep (absolute) | `h2_realtime_s − h2_uptime_s` |
| Sleep share (M-SLEEP cross-check) | `(realtime − uptime)/realtime` |
| H1 cross-check | `|H1 −running awake sum − h2_uptime_s| ≤ 120 s or ≤ 5 % of H2 awake` |

This is why `history-pass-h2.txt` is inverted: its `94.0 % uptime`
(1d 21h 7m 12s) makes `realtime − uptime = 10368 s` equal the H1 awake total
under the buggy convention, while reading as "94 % awake" under the real one.

### 4.4 The v2 clock comparison cannot see "dead, then charged"

`evaluate_v2()` P1 selects any online row with `ts_epoch ≥ t0+172800` regardless
of `status`. The run-2 post-recharge row (`status=2` charging, level 3,
post-reboot) qualifies; its (additionally garbled) realtime 245340 s vs wall
194062 s takes the `divergence < −tolerance` branch → `INVALID-CLOCK`. Two
independent faults meet here: defect 1 inflates the realtime, and the branch
itself can never be valid for a post-power-off row (§2.1, clocks stop while
off). The eligibility fix (charging rows excluded) plus, at a layer above it,
the revival mode, together remove the defect.

### 4.5 The history contains its own death boundary — the parser drops it

The real H1 ends (in sanitized token form) with:

```text
    +2d04h20m00s339ms (2) 000 stats=0:"battery-level"
    +2d04h20m00s936ms (2) 000 stats=0:"shutdown"
    +2d04h20m00s944ms (8) SHUTDOWN
    +2d04h20m00s975ms (8) START
    +2d04h20m00s975ms (10) TIME: 2026-12-20-21-00-15
    +2d04h20m06s925ms (3) 001 status=charging ... +running +plugged +charging
    ... (46 further post-revival charging/operator events)
```

`_HISTORY_EVENT_RE` requires a 1–3-digit level after `(n)`, so the `SHUTDOWN`,
`START` and `TIME:` control records are silently skipped; the events after them
(post-revival, charging) are parsed as ordinary soak events. Today's
consequences are mild (a dangling +running window closed at span end adds ~90 s
of phantom awake; span extends ~91 s past death) but they are exactly enough to
blur the H2 cross-check and per-hour tables on a busier revival. The parser must
surface control records so the evaluator can slice at the death boundary.

---

## 5. System design — analyzer (v1.0.7)

All changes land in `tests/soak/soak_analyze.py`. The legacy CSV path
(`evaluate()`), the EXP-S1 mode, A-SILENCE and the privacy lint are untouched.

### 5.1 Shared duration/H2 grammar (defects 1 + 2)

New constants and one public wrapper:

```python
# Clause separator: this ROM prints "realtime, uptime"; older AOSP prints
# "realtime; uptime". Both split cleanly; percent parentheses are stripped
# downstream. The keyword search, not the separator, assigns semantics.
_H2_CLAUSE_SPLIT_RE = re.compile(r"[;,]")

def parse_time_on_battery(text: str) -> tuple[Optional[float], Optional[float]]:
    """First ``Time on battery:`` line in a batterystats dump/header ->
    ``(realtime_s, uptime_s)``.

    The single shared implementation of the soak duration grammar; the
    analyzer's H2 channel and the v2 sampler both consume it. ``uptime`` is the
    awake clock (Android uptime excludes deep sleep); a missing clause is
    ``None``. The colon-anchored match never selects the
    ``Time on battery screen off:`` line.
    """
```

- `parse_h2()` is reimplemented on top of it: split
  `match.group("clauses")` with `_H2_CLAUSE_SPLIT_RE`, keyword-match
  `realtime`/`uptime` within each clause (existing logic, separator-agnostic),
  `break` after the first matching line.
- The unit regex stays `_H2_DURATION_PART_RE`
  (`(...)(ms|d|h|m|s)\b` — `ms` first). No change needed there; it is pinned by
  new tests (§12).

### 5.2 Awake semantics (defect 3)

- `h2_report()`: `awake = uptime`; new annotative key `h2_asleep_s =
  realtime − uptime` (both `_out_number`, 3-decimal rounding for awake as
  today). `crosscheck_ok` compares `h1_awake_s` against **h2 uptime** with the
  unchanged band (`H2_CROSSCHECK_ABS_S = 120.0` or 5 % of H2 awake).
- The reason string is corrected to name quantities
  ("H2 uptime (awake) ..."). The `--h2` help text, the B4 module comments and
  the JSON skeleton note in the gate doc are updated to match.
- Keys `h2_realtime_s` / `h2_uptime_s` / `h2_awake_s` / `h1_awake_s` /
  `delta_s` keep their names (Karen's tooling and the run-1 pin consume them);
  only the definition of `h2_awake_s` is corrected to equal uptime. This is the
  one deliberate semantic break and it is flagged in the v1.0.7 release note.

### 5.3 v2 row-phase eligibility (defect 4, structural half)

```python
_ON_BATTERY_STATUSES = DISCHARGE_STATUSES  # {3 discharging, 4 not charging}

def _on_battery_row(sample: Sample) -> bool:
    """A v2 end-window/grace candidate must have been captured on battery.
    Charging rows are P3 evidence; their batt_realtime_s is frozen at plug-in
    and stops advancing entirely across a power-off, so they can never carry
    the S-START-2 clock comparison."""
    return sample.status in _ON_BATTERY_STATUSES
```

- P1 `candidates` (rows ≥ t0+48 h) gain `and _on_battery_row(row)`.
- `_v2_grace_row()` gains the same predicate.
- Result on run-2-shaped inputs (no `--revival`): candidates empty →
  `p1.ok False`, `clock_check "no-pull"`, reason "no end-window row at or after
  t0+48 h (FAIL-exhaustion)"; P3 sees the charging rows exactly as before.
- Deliberate non-change: the legacy `evaluate()` P2 ("online samples ≥
  anchor+48h") is untouched. Legacy files are historical evidence
  (run-1 regression pin); no legacy verdict consumes batt_realtime or clocks,
  and the pinned verdicts are invariant under tightening there. Documented
  asymmetry, revisited only if a new legacy-shape file is ever admitted.

### 5.4 History control records and the death slice (defect 4, evidence half)

New parse-level recognition (records that today vanish):

```python
_HISTORY_SHUTDOWN_RE = re.compile(r"^\s*(\S+)\s+\(8\)\s+SHUTDOWN\b")
_HISTORY_START_RE    = re.compile(r"^\s*(\S+)\s+\(8\)\s+START\b")
_HISTORY_TIME_MARK_RE = re.compile(
    r"^\s*(\S+)\s+\(10\)\s+TIME:\s*(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})")
```

`parse_history()` additionally returns
`"control": {"shutdown_offsets_s": [...], "start_offsets_s": [...],
"time_marks": [(offset_s, wall_iso), ...]}` (lists ordered by offset;
multi-boot histories are real). Event parsing is unchanged.

`analyze_history()` gains `slice_at_s: Optional[float] = None`:

- with a slice, events at offsets `> slice_at_s` are dropped **before** window
  pairing; `span_s` = last kept offset; a note records the slice
  ("history: sliced at +188400.9 s on the SHUTDOWN record; 47 post-revival
  event(s) excluded from soak metrics");
- the verdict `history` object gains
  `"termination": {"shutdown_offset_s": …, "sliced_at_s": …,
  "revival_start_offset_s": …, "revival_wall_ts": …} | None`.

### 5.5 Revival evidence input

```python
_REVIVAL_INT_FIELDS = {  # subsets of `dumpsys battery`
    "level_pct":  re.compile(r"^\s*level:\s*(\d+)\s*$", re.MULTILINE),
    "voltage_mv": re.compile(r"^\s*voltage:\s*(\d+)\s*$", re.MULTILINE),
    "status":     re.compile(r"^\s*status:\s*(\d+)\s*$", re.MULTILINE),
    "health":     re.compile(r"^\s*health:\s*(\d+)\s*$", re.MULTILINE),
}

def parse_revival(text: str) -> dict:
    """``dumpsys battery`` capture at first revived contact ->
    {"level_pct": int|None, "voltage_mv": …, "status": …, "health": …}.
    Missing fields stay None; the classification documents the fallback."""
```

CLI (validated in `main()`, exit 1 on misuse):

```
--revival PATH        dumpsys battery capture from the first revived contact
                      (privacy-linted like every other artifact)
--death-procedure     §9 death case: classify from H1 tail + revival level
--late-contact        §9 alive case: device never died; pulls succeed only
                      after plug-in (on-battery clock frozen during charge)
```

`--death-procedure` and `--late-contact` are mutually exclusive and each
requires `--revival` and `--history`. `--revival` without a mode flag ⇒ exit 1
(explicit beats inferred here — the operator is attesting to the §9 state).

### 5.6 `evaluate_revival()` — the §9.3 rule, coded

```python
EXHAUSTION_BAND_MAX_PCT = 5      # §9.3: revival at ~0-5 % => exhaustion
STABILITY_BAND_MIN_PCT = 20      # §9.3: revival > 20 % (+ discontinuity) => stability

def evaluate_revival(
    run_id: str,
    csv_path: Optional[Path],
    samples: list[Sample],          # merged CSVs (charging phase + post-recharge)
    lint: dict,
    t0: dict,
    *,
    kind: str,                      # "death" | "late-contact"
    revival: dict,                  # parse_revival output
    history_object: dict,           # already sliced when kind == "death"
    metrics: dict,
    tripwires: dict,
    parsed_h2: Optional[dict],
    notes: list[str],
) -> dict
```

Shared pieces are factored, not duplicated: the charging-phase A-START block
moves from `evaluate_v2()` into `_v2_start_evidence(pre_rows, t0)` used by both
evaluators (no behaviour change to `evaluate_v2`); P3 keeps the
`evaluate_v2` semantics (charging row ≥ 90 % after t0+48 h).

**Duration evidence.** P1 span = `parsed_h2["h2_realtime_s"]` when an H2 is
supplied (authoritative post-reset on-battery total — the same role the legacy
path already assigns to `--h2`), else the sliced history tail offset. The
verdict names the channel: `"evidence": "revived-h2-realtime" |
"history-tail-offset"`. No wall cross-check is possible across a power-off
(clocks stop while off, §2.1), so `clock_check` is `"not-evaluated"` with an
explanatory detail — never `"invalid"`, never `"death-signature"` from a CSV row.

**Death classification (kind == "death")**, in order:

| # | Condition | Class appended | Notes |
|---|---|---|---|
| D1a | `revival.level_pct ≤ 5` | `FAIL-exhaustion` | §9.3 exhaustion band; run 2 (2 %) lands here. |
| D1b | `5 < level ≤ 20` | `FAIL-exhaustion` + escalation reason | §9.3's gap band closed conservatively: the device died before evidence contact; reason line records the ambiguity and routes to operator/Bob review. |
| D1c | `level > 20` with discontinuity (`START` record with no earlier `SHUTDOWN` in the control list) | `FAIL-stability` | §9.3's crash-shaped case (expdb/last-kmsg collection is operator work). |
| D1d | `level > 20` without discontinuity | `FAIL-stability` + conflict reason | "Device died before contact yet revived above 20 %": contradicts the exhaustion narrative; escalate. |
| D1e | `level None` (unparseable dump) | `FAIL-exhaustion` iff the H1 tail shows level 000 or a `SHUTDOWN` record, else `INCOMPLETE` | Evidence-degraded fallback, explicit in reasons. |

Every death verdict carries:

```json
"death": {
  "revival_level_pct": 2,
  "revival_voltage_mv": 3556,
  "band": "0-5",
  "classification": "FAIL-exhaustion",
  "survived_required_s": true,
  "duration_evidence_s": 188400.949,
  "terminal": {
    "tail_offset_s": 188400.936,
    "tail_level_pct": 0,
    "tail_wall_ts": "2026-12-20T19:29:49-0600",
    "shutdown_offset_s": 188400.944,
    "revival_start_offset_s": 188400.975,
    "revival_wall_ts": "2026-12-20T21:00:15-0600"
  }
}
```

- `survived_required_s` = `duration_evidence_s ≥ 172800` — **annotative**, per
  §5.1 of the gate doc: death before P1 (before evidence contact) classifies
  FAIL-exhaustion regardless of the distance travelled. This field is how the
  verdict preserves the truth that run 2 outlasted 48 h (52 h 20 m) while still
  failing the gate: it died and could never be observed alive.
- `tail_wall_ts` = `reset_dt + tail_offset_s` (history reset is local time,
  DEFAULT_UTC_OFFSET fallback as today). `annotations.death_window` =
  `[tail_wall_ts, revival_wall_ts]` — §9.3's [last history event, run end].
- `p1` block: `{"ok": true|false, "status": "pass", "span_s": 188400.949,
  "required_s": 172800, "evidence": "revived-h2-realtime", "clock_check":
  "not-evaluated", "pull_ts": null}` — the duration question answered
  post-mortem, honestly labelled. `p2`: `{"status": "not-evaluated", "ok":
  null, "count": 0, "required": 2}` (no live pulls can exist in a death case).

**Late-contact classification (kind == "late-contact")** — the device was
alive at the operator's return and answers only after plug-in:

- P1: span from H2 realtime (frozen at plug-in) ≥ 172800.
- P2: two pulls at first-contact +30/+60 min (±10 min) that **answer** with
  `batt_realtime_s` non-decreasing (≥ previous − 60 s). Strict advancement
  cannot be required: the on-battery clock is frozen while charging. A charge
  *full* auto-reset between pulls (realtime drops ≫ 600 s) annuls the
  realtime-advancement criterion for the remaining pulls; answerability still
  required. All of this is reason-line material.
- Classes: P1 ok + P2 ok ⇒ `PASS`; P1 ok + P2 fail ⇒ `FAIL-stability`;
  P1 fail ⇒ `FAIL-exhaustion` (plugged before 48 h — not a 48 h run).
  INVALID-START-EVIDENCE / INVALID_START join via A-START as usual.

**Precedence** in revival mode follows §5.2 of the gate doc as far as it
applies: REDACT_REQUIRED > OBSERVE (A-SILENCE still runs on the merged rows;
post-revival rows land outside the silent window) > INVALID_START /
INVALID-START-EVIDENCE > FAIL-exhaustion > FAIL-stability > PASS.
INVALID-CLOCK cannot occur in revival mode by construction.

**The H2 cross-check in revival mode** uses the sliced H1 awake (§5.4). On the
real run-2 artifacts this yields |1338.5 − 1382.546| = 44.0 s ≤ 120 s ⇒
`crosscheck_ok: true` — the first time the cross-check has ever validated on a
real gate artifact; the run record should say so.

### 5.7 JSON deltas (summary)

| Location | Change |
|---|---|
| `h2` | `h2_awake_s` means uptime (awake); new `h2_asleep_s`; corrected reason text. |
| `history` | new `termination` object (`None` when no control records). |
| top level | new `revival` object `{mode, level_pct, voltage_mv, status, health, path}` when `--revival` given. |
| top level | new `death` object (§5.6) in death mode. |
| `p1` | may carry `"evidence"` (revival modes); `clock_check` gains the literal `"not-evaluated"` usage in revival mode (was informational only). |
| `run_class` enum | unchanged: existing classes only; revival mode emits subsets of them. |

Deterministic output rules unchanged (sorted keys; `_out_number`; byte-identical
repeat runs — the existing `test_determinism` pattern extends to revival mode).

---

## 6. System design — sampler (v1.0.7)

**New file `tests/soak/pull_v2.py`** — the canonical, sanitized v2 sampler,
versioned at last:

- Content = the run-2 `pull_v2.py`, sanitized (`DEV = os.environ.get(
  "Q5_ADB_DEV", "<device>:5555")`, `ADB = os.environ.get("ADB", "adb")`), with
  **its local `parse_time_on_battery`/`secs` deleted** and replaced by
  `from soak_analyze import parse_time_on_battery` (same-directory module;
  `sys.path` shim for direct execution from anywhere — pattern documented in
  the module docstring).
- One grammar, one test surface. The CSV contract (14 columns), the sidecar
  shape and the orchestrator's expectations are unchanged; no adapter needed in
  `endwindow.py` (it shells the script).
- The P3 recharge loop and any host copies switch to the repo script by path.

Gate doc §13 is rewritten around this: the canonical sampler lives in the repo;
a run records the **commit id** of `tests/soak/pull_v2.py` in `run-header.json`;
a per-run copied script is only needed when the run deviates from the canonical
script (then the diff is committed). This closes the hole that let defect 1 ship
in an unversioned file and still preserves §13's audit intent.

---

## 7. Gate protocol amendment (normative text changes)

`docs/validation/soak-gate-48h.md` — version line `(v1.0.6)` → `(v1.0.7)`; every
amended passage carries an "(amended 2026-12-20, v1.0.7)" marker, matching the
document's existing style.

1. **§1.1 stance** — replace with the v1.0.7 stance: unchanged v1.0.5/D47
   images; tooling repairs (duration grammar, H2 semantics, death
   classification); the zero-contact protocol now carries the **radio-down
   amendment**: an idle Q5 disables its Wi-Fi ~18 min after unplug despite
   `wifi_sleep_policy=0` (run-2 evidence), so the end-window retry is expected
   to exhaust and the **§9 revival history is the normal terminal observation
   channel**, not an exception path. The release remains TEST until a gate
   attempt passes.
2. **§4.3 H2 row** — cross-check wording: "against H2 `realtime − uptime`" →
   "**against H2 `uptime` (the awake clock; deep-sleep share is `(realtime −
   uptime)/realtime`)**". Tolerance sentence unchanged.
3. **§4.5 inventory** — add the revival battery dump (`dumpsys battery` at
   first revived contact) and the canonical-sampler commit pin.
4. **§5.1 FAIL-exhaustion row** — append: "In the zero-contact profile the
   end-window pull can be impossible by construction (radio auto-off); such a
   run ALWAYS classifies via §9 from the revived history. Death before evidence
   contact with revival in the 0–5 % band is FAIL-exhaustion **even when the
   history proves ≥ 48 h on battery**; that survival evidence is annotative
   (`death.survived_required_s`), never a PASS path. The gauge is a witness,
   not a defense."
5. **§6 M-SLEEP row** — clarify: cross-check reads "H1 awake sum vs H2 uptime;
   M-SLEEP share from H2 = (realtime − uptime)/realtime".
6. **§9 rewrite** ("Death and revival — amended for the radio-down profile"):
   - §9.1 trigger unchanged (no success by t0+52 h).
   - §9.2 capture rules unchanged (history first, before 100 %) + the revival
     battery dump added to the capture list.
   - §9.3 classification bands, now a normative table: the five D1 rows of
     §5.6 above verbatim (0–5 % ⇒ FAIL-exhaustion; 6–20 % ⇒ FAIL-exhaustion +
     escalation; >20 % + discontinuity ⇒ FAIL-stability; >20 % without ⇒
     FAIL-stability + conflict escalation; unreadable level ⇒ tail-based
     fallback). Death window = [last on-battery history event, revival START].
   - **§9.4 (new) The radio-down observation profile.** States the run-2
     measurement (supplicant disabled 99.4 % of the soak; off at +18 m 21 s);
     states that `wifi_sleep_policy=0` is recorded but known not to hold the
     radio on this build; states that **no further keep-radio-up setup change
     is authorized** (none is known to exist on this ROM, and a stronger
     mechanism would violate S-START-3's as-shipped quiescence); states that
     the retry loop still runs (it is cheap and harmless, and would succeed
     immediately on any build whose radio survives); and instructs the operator
     to be present at the hard stop and run the revival capture **immediately**
     (run 2 lost the device to natural depletion 20 min after the stop;
     "first convenience" means minutes, not hours).
   - **§9.5 (new) The alive case (late-contact).** Device alive at return:
     plug in (radio returns — observed ≈ 90 s after plug-in during run 2's
     revival), history first as always, then pulls. P1 spans from H2 realtime
     (frozen at plug-in); P2 = answerability + non-decreasing realtime at
     +30/+60 min; a charge-full auto-reset ends realtime advancement (P2
     degrades to answerability-only; P1 keeps the pre-reset H2 total). Classes:
     PASS / FAIL-stability as normal. **Operator hazard, documented:** complete
     H1 + H2 + both grace pulls before the charge reaches 100 %.
   - **§9.6 (new) What a radio-down run can earn:** all existing classes, keyed
     on the device's state at first post-stop contact — alive ⇒ PASS /
     FAIL-stability possible; dead ⇒ FAIL-exhaustion (≤ 20 %) / FAIL-stability
     (>20 % with discontinuity); INVALID/OBSERVE/REDACT behave exactly as
     before. Radio-down alone caps nothing; **a dead device cannot PASS**.
7. **§13 sampler copy** — canonical in-repo script + commit pin (§6 above).
8. **§14 verdict skeleton** — add `revival` / `death` / `history.termination` /
   `h2.h2_asleep_s`; correct the H2 cross-check prose.
9. **§15 invocation** — add the revival invocation:

   ```sh
   python3 tests/soak/soak_analyze.py \
       --csv <run>/charging-phase.csv \
       --csv <run>/post-recharge.csv \
       --history <run>/batterystats-history.txt \
       --h2 <run>/batterystats-header.txt \
       --revival <run>/battery-revived.txt --death-procedure \
       --sidecar-dir <run>/sidecars \
       --run-id <run-id> \
       --out <run>/verdict.json
   ```

10. **§12 evidence box** — append a run-2 line: "Run 2 (2026-12-20): idle
    zero-contact Q5 — 99.3 % deep sleep over 52 h 20 m; radio off at +18 m 21 s
    despite policy=0. Do not wait for the radio at the end window; plan the
    revival capture."

Cross-consistency edit to `.specs/bob-v1.0.6-power-soak-spec.md` (source of
truth): the two sentences encoding the inverted convention — §4.2/§4.3 "H2's
realtime − uptime" (≈ line 387) and the M-SLEEP row (≈ line 434) — are amended
to the uptime-is-awake wording with a "(amended 2026-12-20, v1.0.7)" trail, and
the amendment-log table gains one row pointing at this spec. No other v1.0.6
content changes.

---

## 8. Architecture decision records

### ADR-v107-A — one shared duration grammar, owned by the analyzer

- **Problem:** two copies of the `Time on battery` duration grammar; the
  sampler's copy silently parsed `ms` as minutes (defect 1) and its line regex
  was hand-rolled (defect-2-shaped fragility).
- **Decision:** analyzer exposes `parse_time_on_battery()`; `parse_h2()` and
  the canonical sampler both use it. Clause separator generalized to `[;,]`.
- **Alternatives:** O1 fix-in-place (two parsers survive); O3 raw-string CSV
  contract (v3). Rejected per §3.1.
- **Advantages:** defect class eliminated at the root; one test surface; the
  analyzer's (already-correct) unit regex becomes the only copy.
- **Disadvantages:** sampler imports from the analyzer module — host-tool
  coupling inside one repo package.
- **Tradeoffs / rationale:** coupling inside `tests/soak/` is cheap; divergence
  was not hypothetical — it happened.
- **Consequences:** canonical sampler must live in-repo (ADR-v107-D).
- **Revisit criteria:** a third consumer outside `tests/soak/`, or a ROM whose
  header uses an unanticipated clause grammar (then O3 is reconsidered).

### ADR-v107-B — awake = uptime; asleep = realtime − uptime

- **Problem:** `h2_report()` inverted the awake clock; the shipped fixture
  encoded the inversion; run 2's real header proves the correct convention
  (its own printed percentage, 0.7 %, is uptime/realtime).
- **Decision:** `h2_awake_s := h2_uptime_s`; new `h2_asleep_s := realtime −
  uptime`; cross-check vs uptime; fixture flipped; all four texts (header
  parse, cross-check, fixture, gate doc) made to agree and matched to the real
  dumps.
- **Alternatives:** keep analyzer semantics and relabel keys (`h2_asleep_s`
  becoming the cross-check target). Rejected: it would encode a wrong mental
  model into every future consumer and contradicts AOSP semantics, the v1.0.6
  spec's own run-1 arithmetic, and the gate doc §12.
- **Advantages:** matches the ROM and AOSP; makes the cross-check pass on real
  evidence (44.0 s delta on run 2, within 120 s).
- **Disadvantages:** one deliberate semantic break in the `h2_awake_s` key;
  only historical fixture/README text references the old meaning (updated).
- **Revisit criteria:** exposure of a second ROM with genuinely different
  `Time on battery` semantics (then version the grammar per build fingerprint).

### ADR-v107-C — death cases classified by a revival mode, from post-mortem channels

- **Problem:** defect 4 — a post-recharge charging row drove the P1 clock
  comparison to `INVALID-CLOCK`, and no code path implements §9.3.
- **Decision:** (i) v2 P1/P2 candidacy restricted to on-battery rows; (ii)
  `--revival` + `--death-procedure` / `--late-contact` with `evaluate_revival()`;
  (iii) history control records surfaced; death-mode metrics sliced at the
  SHUTDOWN boundary.
- **Alternatives:** A (status quo), B (filter only) — rejected per §3.2.
- **Advantages:** the classification is the gate doc's actual rule; P3 rows are
  excluded structurally rather than by timestamp luck; non-revival invocations
  degrade to the correct "no end-window row" failure.
- **Disadvantages:** new evaluator + flags = new test surface (accepted and
  priced into §12); `--revival` misuse possible — mitigated by CLI validation
  and gate-doc invocation.
- **Revisit criteria:** a build whose radio survives the soak (late-contact
  path becomes the norm); adoption of USB end-window contact (§14.2).
- **Dependencies:** ADR-v107-A (shared parser feeds the sampler columns the
  revived CSV rows carry).

### ADR-v107-D — canonical sampler committed to the repo

- **Problem:** the sampler was unversioned (lived in the run dir); defect 1
  shipped in it; gate §13's per-run copy audited a file whose canonical home
  did not exist.
- **Decision:** `tests/soak/pull_v2.py` (sanitized, repaired) is the canonical
  producer; runs pin its commit id in `run-header.json`; per-run copies only
  for deviations.
- **Alternatives:** keep per-run copies only (auditable but unreviewable in
  advance and proven fragile); move under a new `tools/` tree (rejected:
  `tests/soak/` is where its grammar-owner and tests live).
- **Consequences:** §13 rewritten; run-2's record retroactively references the
  canonical script.
- **Revisit criteria:** a second device family with a different power_supply
  schema (then a `tools/soak/` package is carved out).

### ADR-v107-E — gate amendment keeps zero-contact; §9 becomes the normal terminal channel

- **Problem:** the zero-contact protocol assumed the radio stays up; on this
  build it does not outlive ~18 min of idle.
- **Decision:** option (a) per §3.3; (b) rejected (no known ROM mechanism;
  stronger mechanisms are firmware or contract violations); (c1) USB contact
  deferred with explicit revisit criteria; (c2) AP logs rejected for gating.
- **Advantages:** honest protocol; runs now classify instead of stalling; cell
  care improved by the immediate-revival instruction.
- **Disadvantages:** a PASS via the radio-down profile additionally requires a
  device alive at operator return — a real but documented constraint; the
  first PASS is therefore expected to be a §9.5 late-contact PASS.
- **Consequences for run 3 and the budget:** the ≤ 2 attempts/week cap is
  unchanged; a radio-down run is no longer a wasted attempt (it classifies
  fully); operator presence at the hard stop is now a checklist item; EXP-S1's
  standing role as instrument health-check is unchanged.
- **Revisit criteria:** a build with radio surviving Doze (e.g. after any
  future power-side firmware work), or two consecutive runs where the
  late-contact PASS path fails for procedural reasons (then §9.5's timings are
  re-examined).

### ADR-v107-F — v1.0.7 is the vehicle

- **Decision:** yes. Parallel to v1.0.6 exactly: tooling/gate delta on
  byte-identical images; own release note; CURRENT-STATUS block; no manifest
  touch. Nothing about this repair touches device software, so no other vehicle
  exists that is more honest.
- **Revisit criteria:** a fired tripwire (then a D-series kernel delta opens
  instead, per gate §8).

---

## 9. Implementation specification (for Forge)

### 9.1 File-level change list

| # | Path | Change |
|---|---|---|
| 1 | `tests/soak/soak_analyze.py` | §5.1–§5.6: `_H2_CLAUSE_SPLIT_RE`; `parse_time_on_battery()` (public); `parse_h2()` reimplemented on it; `h2_report()` semantics + `h2_asleep_s` + reason text; `_on_battery_row()` + P1/P2 candidacy; history control-record regexes + `parse_history()` `control` output; `analyze_history(slice_at_s=…)` + `history["termination"]`; `parse_revival()` + `_REVIVAL_INT_FIELDS`; `_v2_start_evidence()` extracted (shared by `evaluate_v2`/`evaluate_revival`, no behaviour change); `evaluate_revival()`; CLI flags `--revival/--death-procedure/--late-contact` with `main()` validation and lint wiring; module docstring stage notes (v1.0.7). |
| 2 | `tests/soak/pull_v2.py` | **New.** Canonical sanitized sampler; imports the grammar (§6). |
| 3 | `tests/soak/test_pull_v2.py` | **New.** Sampler grammar pins (§12). |
| 4 | `tests/soak/test_soak_analyze.py` | New tests appended (§12); existing 29 untouched and green. |
| 5 | `tests/soak/make_fixtures.py` | `write_history_pass()` H2 line flipped to the corrected comma convention (`2d … (100.0%) realtime, 2h 52m 48s 0ms (6.0%) uptime`); new generator functions for the death/late-contact fixture packs; README_TEXT rows + the history-fixture notes corrected (the "94.0 %" note is rewritten). |
| 6 | `tests/soak/fixtures/*` | Regenerated; **modified:** `history-pass-h2.txt`. **New:** `death-revival-history.txt`, `death-revival-h2.txt`, `death-revival-battery.txt`, `death-revival-charging.csv`, `death-revival-post-recharge.csv`, `death-revival-post-recharge-pending.csv`, `death-revival-sidecars/run-header.json`, plus the `late-contact-*` analogues. |
| 7 | `docs/validation/soak-gate-48h.md` | §7 amendment list (ten items). Title line → v1.0.7. |
| 8 | `.specs/bob-v1.0.6-power-soak-spec.md` | Two sentences (H2 cross-check; M-SLEEP row) + one amendment-log row, dated. |
| 9 | `docs/releases/v1.0.7.md` | **New**, mirroring v1.0.6's structure (TEST build; image table copied verbatim from `manifests/release-v1.0.5.json`; "nothing to flash"); change summary = analyzer repair, canonical sampler, revival classification, gate amendment, run-2 closure; proven/unknown matrix updated (48 h soak: run 2 FAIL-exhaustion; still no PASS). |
| 10 | `docs/validation/v1.0.5-soak-run2-2026-12-20.md` | Closed per §10 below. |
| 11 | `docs/validation/v1.0.5-soak-run2-2026-12-20-*.txt/csv/json` | Committed sanitized run-2 artifacts per §10. |
| 12 | `CURRENT-STATUS.md` | New dated block at top (mirrors the v1.0.6 block style). |

Out of scope (explicit): `manifests/*`, `patches/`, `apps/`, `build/`, `out/`,
any image; the legacy `evaluate()` path; EXP-S1; A-SILENCE; thresholds and
tolerances (120 s/5 %, 99 %, 90 %, 300 s, 600 s, ±10 min); the end-window
orchestrator (no defect); historical forge/karen task/report files (they are
records; the fixture README is regenerated instead).

### 9.2 Known-corrupt data note (no rewriting)

The first post-recharge row's `batt_realtime_s=245340.0` /
`batt_uptime_s=34142.0` were written by the buggy sampler and are **kept as
recorded**, annotated known-corrupt in the run record (the corrected values
188400.9 / 1382.5 are derivable from the committed H2). Measurement history is
not rewritten; the P3 loop's later rows are produced by the repaired sampler.

### 9.3 Coding conventions

Stdlib only; module-level named constants with spec-citation comments (as the
file already does: `# spec 9.3`, `# ADR-v107-C`); `_out_number`/`_round` for
JSON numerics; deterministic ordering everywhere; no new third-party imports;
single-file analyzer preserved.

---

## 10. Run-2 closure (decision 4 of the task)

**Class: `FAIL-exhaustion`, with P3 evidence, closes the record.**

Reasoning, aligned with §5.1/§9.3 of the amended gate: end-window exhaustion at
t0+52 h opened the death procedure; the revived history shows the terminal 000 /
SHUTDOWN tail and the revival state is 2 % — inside the 0–5 % exhaustion band ⇒
`FAIL-exhaustion` from the history tail and revival level, never from a v2 row.
The history's duration evidence (52 h 20 m ≥ 48 h) is recorded annotatively
(`death.survived_required_s: true`): the device demonstrably outlasted the soak
requirement and then depleted before any contact could evidence it. The gate
fails the device, not the process; no INVALID or OBSERVE applies (silence was
clear).

**Committed to `docs/validation/`** (all lint-clean; the §4.4 greps and the
analyzer lint are the commit gate):

1. `v1.0.5-soak-run2-2026-12-20-verdict.json` — the v1.0.7 analyzer's
   death-procedure verdict (§8.4 shape; P3 pass once the recharge evidence
   row ≥ 90 % exists — closure waits for it, per gate §15's "do not close
   while P3: not-evaluated").
2. `v1.0.5-soak-run2-2026-12-20-history.txt` — sanitized H1 (alias forms only).
3. `v1.0.5-soak-run2-2026-12-20-header.txt` — sanitized H2.
4. `v1.0.5-soak-run2-2026-12-20-charging-phase.csv` and
   `v1.0.5-soak-run2-2026-12-20-post-recharge.csv` (final, with the ≥ 90 % row).
5. `v1.0.5-soak-run2-2026-12-20-endwindow-attempts.txt` — attempt log with the
   device address aliased to `<device>:5555`.
6. `v1.0.5-soak-run2-2026-12-20-run-header.json` — sanitized run header.
7. The outcome record (file 10 of §9.1) is updated: final class, P3 result,
   analyzer version, pointers to 1–6, the tooling-defects section kept as the
   v1.0.7 motivation, and the "no firmware change follows" statement retained
   (no tripwire fired: T-G1 clear; the rest insufficient-data).

---

## 11. Release vehicle (decision 5 of the task)

v1.0.7 is correct: this is a measurement-tooling and gate-protocol delta on
unchanged v1.0.5/D47 images; v1.0.6 created exactly this vehicle class. The
release note (file 9) states plainly: nothing to flash; the two defects repaired
parse/reclassify host-side artifacts only; run 2 closed FAIL-exhaustion without
a tripwire, so per gate §8 the armed designs (D48/W4/OQ-3) stay armed, not
implemented.

---

## 12. Test plan (new pins; all existing tests must pass untouched)

Unit-level (analyzer):

| Test | Assert |
|---|---|
| `test_parse_h2_comma_separator` | real run-2 line shape ⇒ realtime 188400.949, uptime 1382.546 |
| `test_parse_h2_semicolon_separator` | same durations with `;` ⇒ identical result (backward tolerance) |
| `test_parse_h2_ms_units` | a synthetic fully ms-bearing line (`… 1d 0h 0m 2s 949ms …`) sums milliseconds, not minutes |
| `test_parse_h2_screen_off_excluded` | only the first `Time on battery:` line is read |
| `test_parse_h2_missing_uptime` | uptime `None`; crosscheck `None`, no reason line |
| `test_h2_awake_is_uptime` | `h2_report` on the run-2 numbers ⇒ awake 1382.546, asleep 187018.403 |
| `test_history_slice_at_shutdown` | sliced awake/span exclude post-revival events; `termination` populated; note recorded |
| `test_control_records_multi_boot` | two SHUTDOWN/START pairs ⇒ the last bounds the slice |

Unit-level (sampler, `test_pull_v2.py`):

| Test | Assert |
|---|---|
| `test_sampler_real_run2_line` | the real header line ⇒ (188400.949, 1382.546) |
| `test_sampler_ms_not_minutes` | `"949ms"` ⇒ 0.949; `"11m 20s 915ms"` ⇒ 680.915 |
| `test_sampler_semicolon_shape` | tolerance for the legacy `;` separator |

End-to-end (fixtures):

| Test | Assert |
|---|---|
| `test_history_pass_h2_corrected_convention` | existing history-pass test, now with delta 0 vs uptime 10368 (2h 52m 48s, 6.0 %); `crosscheck_ok` true |
| `test_charging_rows_excluded_from_p1` | run-2-shaped two-CSV invocation WITHOUT `--revival` ⇒ `FAIL-exhaustion` via "no end-window row", `clock_check "no-pull"`; **not** INVALID-CLOCK (the defect-4 regression pin) |
| `test_death_procedure_run2_shape` | the death fixture pack ⇒ `FAIL-exhaustion`; `death.band "0-5"`, `survived_required_s` true, `p1.evidence "revived-h2-realtime"`, `clock_check "not-evaluated"`, h2 crosscheck ok; P3 pass with the ≥ 90 % file; P3 not-evaluated with the pending file |
| `test_death_procedure_mid_band` | revival at 12 % ⇒ FAIL-exhaustion + escalation reason |
| `test_death_procedure_discontinuity` | revival 30 %, START-without-SHUTDOWN ⇒ FAIL-stability |
| `test_late_contact_pass` | alive device, plug at t0+49 h, frozen-realtime pulls at +30/+60 ⇒ PASS |
| `test_revival_cli_validation` | `--death-procedure` without `--revival` (or conflicting flags) ⇒ exit 1 |
| `test_revival_privacy_lint` | contaminated revival dump ⇒ exit 2, REDACT_REQUIRED |
| `test_revival_determinism` | two runs byte-identical |

Real-artifact verification (Karen/operator step, not pytest): run the v1.0.7
analyzer against the sanitized run-2 artifacts with
`--revival …/battery.txt --death-procedure`; expected verdict values per §5.6
(span 188400.949; awake 1338.5; delta 44.0; band 0-5; T-G1 clear; M-SLEEP
99.29).

---

## 13. Validation baseline (for Karen — expand freely)

- **Functional:** F1–F8 pass via §12 plus the untouched existing suite
  (29 tests: run-1 replay pin, PASS/INVALID_START/FAIL-stability fixtures,
  OBSERVE, EXP-S1×4, privacy, determinism).
- **Edge cases:** bare `"ms"`; `"0s"`; hour-only clauses; leading whitespace;
  CRLF; missing screen-off line; level exactly 5 / 6 / 20 / 21 at revival;
  history without RESET:TIME in revival mode (t0 falls back; reason noted);
  SHUTDOWN record absent but `stats=0:"shutdown"` event present (token
  fallback); a planted inside-window row still flips a revival-mode run to
  OBSERVE.
- **Security/privacy:** the §4.4 greps over `docs/validation/`; the analyzer
  lint over every new committed artifact; fixture generator contains no real
  identifiers (only the alias/placeholder forms).
- **Performance/scale:** analyzer memory/time on the 497-event real H1 stays
  trivial (sub-second); fixtures stay ≤ ~100 lines each.
- **Acceptance criteria:** `python3 -m pytest tests/soak -q` green; the real
  run-2 death verdict matches §5.6; privacy gates clean; `git diff
  --stat manifests/ patches/` empty; images unbuilt/unmodified.

---

## 14. Failure analysis, risks, revisits

### 14.1 Failure modes and mitigations

| Risk | Mitigation in this design |
|---|---|
| ROM alters the `Time on battery` grammar | parser returns `None`s; cross-check degrades to annotative; revival P1 falls back to the history tail; never a crash |
| Revival captured after charge-full (evidence erased) | procedural guard already proven in run 2 (watchdog scripts); §9.2 unchanged; analyzer reports `INCOMPLETE` paths rather than inventing numbers |
| Charge-full before grace pulls in late-contact | §9.5 documents the hazard; analyzer annuls realtime-advancement after a detected reset and keeps answerability |
| Sampler re-regresses | canonical in-repo script + shared grammar + `test_pull_v2.py` |
| Fixture convention drifts from the real ROM | regression fixtures built from the real run-2 line shape; convention pins assert against the true numbers |
| Operator forgets `--revival` | CLI validation; gate §15 invocation; and the structural eligibility fix means the degraded invocation still fails correctly |
| Misreading PASS from a dead device | impossible in death mode: classes are FAIL-* only; `survived_required_s` is annotative by construction |

### 14.2 Deferred revisit (USB end-window contact)

Revisit when any of: (i) USB-adb on the shipped build is verified before a run;
(ii) run 3 confirms the Wi-Fi channel again yields no pull and cell care argues
for earlier contact; (iii) a P2 frozen-clock semantics + P1 cabled-pull
eligibility design is requested. At that point a `--cable-contact` variant of
the late-contact branch reuses §5.6 machinery; it is deliberately NOT in
v1.0.7 (unverified transport + eligibility conflict with ADR-v107-C).

---

## 15. Milestones

| # | Milestone | Independently testable? | Builds on |
|---|---|---|---|
| M1 | Analyzer grammar + semantics (§5.1–§5.2) + fixture flip + H2 tests | `pytest` green; defect-2/3 pinned | — |
| M2 | Canonical sampler + its tests (§6) | `pytest tests/soak/test_pull_v2.py` green; defect-1 pinned | M1 (imports the grammar) |
| M3 | Eligibility exclusion + defect-4a regression pin (§5.3) | new e2e test green; existing suite untouched-green | M1 |
| M4 | Revival mode: control records, slice, `evaluate_revival`, CLI, death/late-contact fixtures + tests (§5.4–§5.6) | full suite green; **real-artifact verification** emits the §5.6 run-2 verdict | M1, M3 |
| M5 | Gate amendment, v1.0.6 consistency lines, release note, CURRENT-STATUS, run-2 closure commits (§7, §10, §11) | doc greps clean; lint clean; record complete once P3 ≥ 90 % lands | M4 |

Acceptance per milestone is its test column; overall acceptance is §13.

---

*Prepared by Bob, 2026-12-20. Implementation belongs to Forge; validation
baseline to Karen (expand it). No device software is changed by this design.*
