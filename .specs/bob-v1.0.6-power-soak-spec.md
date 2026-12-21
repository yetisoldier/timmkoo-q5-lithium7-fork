# Bob Spec — v1.0.6: power / soak response after soak run 1 (v1.0.5, kernel D47)

> Author: Bob (architecture). Release target: **v1.0.6**, a TEST build that is, byte-for-byte,
> the **same boot/system/logo images as the installed v1.0.5** — this milestone ships
> measurement tooling, the normative 48-hour soak gate, and privacy remediation. **No kernel,
> boot-image, system-image, or framework change ships in v1.0.6.**
> Input: `.specs/hermes-brief-v1.0.6-power-soak.md` (Hera; 2026-12-18). Evidence:
> `docs/validation/v1.0.5-soak-run1-2026-12-16.json`,
> `docs/validation/q5-soak-samples-run1-2026-12-16.csv`,
> `docs/validation/q5-soak-samples.csv` (post-fix 9-column sampler sample). Addendum evidence:
> `.specs/hermes-brief-v1.0.6-soak-watcher-addendum.md` (Hera, 2026-12-18) — batterystats-history
> awake-window reconstruction showing the sampler-era device at 57.7–57.8 % awake vs 5.8 % idle.
> **Amended 2026-12-18 by §11 (sampler awake cost):** run 2 is now a **zero-contact gate** (no
> host-initiated device contact from unplug to the end window, R-INSTR/OBSERVE, EXP-S1 pre-gate
> experiment); §11 governs where it conflicts with §§0–10; affected rows are patched in place.
> Implementer: Forge (exact files in §6). Validator: Karen (§7 is the baseline; expand).
> Constraints (owner): minimal change on top of the installed v1.0.5/D47 image; do not redo
> D43–D47; offline spec only, in-repo; no device commands or flashing by specialists; no
> private SSID/MAC/IP/credentials/personal names in tracked files; the release remains a TEST
> build until the hardware soak passes.

---

## 0. Executive summary — the decision, up front

**Q1 — Is a firmware change justified by this evidence? No kernel or image change is
justified *today*; a measurement-grade re-run is.** Every firmware hypothesis the soak
evidence suggests (keypad phantom residual, WLAN ISR residual, evdev accounting artefact,
fuel-gauge ZCV mismatch, modem/zram power cost) is currently **indistinguishable** because
run 1 (a) started at 72 %, (b) accumulated its wakelock and batterystats counters over a
35-hour session that includes ~28 h of uncontrolled pre-soak usage, (c) never measured the
sampler's own wake cost, and (d) had its sleep metric broken by the /proc/uptime
boottime-clock defect (withdrawn claim). Three of the brief's six caveats are measurement
defects, not device defects. Shipping a kernel patch against this record would repeat the
exact failure mode this repo's history warns against (patched blind) and would make the next
soak uninterpretable by changing a variable. What IS justified, and specified here:

- **WS-1 (tooling, in-repo):** a deterministic soak analyzer (`tests/soak/`), the normative
  48 h gate protocol (`docs/validation/soak-gate-48h.md`), and unit tests pinned against the
  run-1 evidence.
- **WS-2 (remediation, in-repo):** privacy redaction of the four run-1-era tracked artifacts
  that contain network identifiers; capture-time redaction is made a hard, machine-checked
  requirement for every future soak artifact.
- **WS-3 (armed contingencies, no code yet):** four numeric tripwires (§5) that convert
  run-2 evidence — sliced per interval, this time — into exactly one of the pre-designed,
  pre-gated escalations: **D48** (evdev wakelock bound, the m5 W2 option), **W4** scoping
  (WOWLAN), **OQ-3** gauge calibration, or a **hardware-leak hunt** (modem/PMIC rails).
  Forge implements a tripwire's design **only if** Karen's run-2 report shows it fired.

**Q2 — The ~20 %/h awake-drain tail is, on the evidence, mostly a fuel-gauge artefact riding
on a real depletion.** Voltage, the one trustworthy column, declined smoothly and slowly
(3589 → 3412 mV over 6.7 h, ~26 mV/h) while `level %` froze byte-identical for 3h07m and
then fell off a cliff (63 → 40 in 31 min). On a healthy light-load Li-ion discharge curve
~3.59 V is already ≈25–35 % of charge, and ~3.41 V is nearly empty: the battery really did
die, but the % curve compresses hours of slow discharge into a "20 %/h tail" because the
MTK FGADC reporting freezes while the SoC is suspended and then resyncs against the D5-cloned
generic MT6582 ZCV table whose mismatch is a documented open risk (bob-m2 OQ-3). The decay
itself — projected 9.8 h from a full charge with the screen off — is real, ~10× worse than a
healthy idle device, and is dominated by **awake fraction**: the session shows 17.3 % awake
against an 82.7 % deep-sleep background, and the totals are numerically consistent with
~300–400 mA screen-off-awake current × awake time, plus single-digit mA sleep current — no
hardware phantom is *required* by the data, though the data does not yet exclude one. The
distinguishing diagnostic is an **interval-resolved current/charge ledger** (§4.2 fields,
§4.4 decision rules) — post-amendment sourced from the batterystats history artifact (H1):
discharge steps and the `volt=` trace regressed against awake seconds derived per wall-hour
from `±running` transitions, so
drain can be regressed against awake seconds per interval: a flat intercept
convicts hardware sleep leakage, a steep slope convicts awake-state consumption, and
per-interval `level`-vs-`voltage` divergence quantifies the gauge artefact.

**Q3 — The 48-hour gate is defined in §4** (observation profile amended 2026-12-18, §11).
Headline rules: clock = batterystats on-battery **realtime** after a mandatory
`dumpsys batterystats reset` issued on the final charging-phase poll, before unplug (never
/proc/uptime); start state = 100 %, charge-complete evidence, policy/Wi-Fi/BT states recorded;
**zero host-initiated contact from unplug to the end window** — the batterystats history ring
is the recorder (§11.3, R-INSTR); PASS = first successful end-window pull at wall ≥ t0+48h00m
reading realtime ≥ 172800 s and still online on two grace pulls +30/+60 min later, then
recharges ≥ 90 %; a device unreachable through the retry window enters the death/revive
procedure and every failure is investigated and classified (exhaustion / stability / OBSERVE —
never silent); level % and gauge-derived numbers are recorded but **annotative, not gating**,
because the gauge is a documented suspect (OQ-3).

**Q4 — What must not change:** D43–D47 (including the D45 glitch filter, the D46 20 ms
window, the D47 MAC); the evdev input core; the fuel-gauge tables and the MTK battery driver;
the m5 T2 SettingsProvider APK; the v1.0.5 rejoin helper, zram, and modem lockdown; the
observation profile mid-run — zero host contact from unplug to the end window (§11); and any
metric derived from /proc/uptime. §8 gives each with its reason.

**Release shape:** v1.0.6 = v1.0.5 images (byte-identical) + this tooling/docs delta. The
device currently installed *is already running the v1.0.6 firmware*. There is nothing to
flash. The build stays TEST-only; the v1.0.6 marker for the pipeline is documentation and
gate records, not a new image hash.

---

## 1. Requirements and constraints (traceability)

| # | Requirement (brief / owner) | Where satisfied |
|---|---|---|
| R1 | Decide if a firmware change is justified; if yes, exact files/functions/change tables/test gates in the Dnn/series/build-script conventions | §3 ADRs; §5 tripwires; §5.4 pre-designed D48 contingency; §6 — the decision is "no firmware change yet", with armed, fully specified escalations |
| R2 | Classify the ~20 %/h tail (real drain / gauge artefact / capacity), and name the on-device diagnostic that distinguishes | §2.2–§2.4 analysis; §4.3 ledger; T-G1/T-HW tripwires |
| R3 | Define the 48 h soak gate objectively: start state, duration basis (uptime vs unplugged time), what is logged, numeric pass/fail | §4 (protocol doc is the normative artifact: `docs/validation/soak-gate-48h.md`, N4 in §6) |
| R4 | State what must NOT change and why | §8 |
| R5 | Minimal change over the actually installed v1.0.5/D47 image; no redo of D43–D47 | §3 ADR-v106-A; the v1.0.6 images ARE the v1.0.5 images (identity) |
| R6 | Offline spec only; no device commands/flashing by specialists; all deliverables in-repo | §6 file list is host-side repo content only; device steps are operator protocol in N4/§7 |
| R7 | No private SSID/MAC/IP/credentials/personal names in tracked files | WS-2 redaction §6 E1–E4; analyzer privacy lint §6 N1 (hard artifact failure) |
| R8 | Release remains TEST until the hardware soak passes | E5 release note; §7 acceptance; no tag, no public asset (unchanged m8 policy) |
| C1 | Handle, not skip, the six numbered caveats (uptime clock, wifi_sleep_policy 2-vs-0, 72 % start, sampler self-effect, zram/modem unmeasured, eventN counts despite D45/D46) | §2.5, one resolution per caveat |
| C2 | Follow kernel delta conventions *if* a kernel change is proposed | §5.4: D48 sketch names `patches/kernel/D48-evdev-wakelock-bound.patch`, `build/kernel-d48.series`, `build/88_kernel_delta_power_soak.sh`, DELTA-NOTES entry — armed, not implemented |

Non-negotiables inherited (all preserved by doing nothing to them): D34 touch I2C coherent DMA,
D36 speaker, D37/D39 Home/bezel & touch firmware selector, D38 jump-label network-panic fix,
D40–D42 camera diagnostics posture, D43/D45/D46 Wi-Fi + phantom-input power work, D47 stable
MAC, zram + modem lockdown + repaired rejoin helper (v1.0.5), m5 T2 SettingsProvider,
the audio HAL / Wi-Fi firmware pins, WebView 119, branding, removed-browser set, adopted
storage. **Nothing that currently works may regress — and in v1.0.6 the primary regression
vector is changing an unconvicted variable before the instrumented re-run can read it out.**

---

## 2. Evidence re-analysis (what run 1 does and does not prove)

### 2.1 The clock and the session boundaries — why run 1 cannot convict any component

- The batterystats session runs 2026-12-15 17:15:40 → device death 2026-12-17 ~04:1x: **35 h
  realtime, 6h04m uptime (17.3 % awake)**, and it contains ~28 h of *pre-soak* idle plus user
  handling, not just the sampler window. All kernel-wakelock rows in the failure record are
  **whole-session integrals**; none can be sliced by time. Karen's m6 record shows the m5 V1
  soak-threshold spot check was never executed on-device (WARN unexecuted), so no D45/D46-era
  *controlled* baseline exists anywhere. Run 1 is therefore evidence of *outcome* (the device
  died far too early), not of *mechanism*.
- /proc/uptime on this kernel counts suspend (verified live 2026-12-18: /proc/uptime 3277.76 s
  vs `date-btime` 3278 s). Any sleep inference from the CSV `up_s` column is invalid; the
  withdrawn "slept 0.1 %" analysis stays withdrawn. Deep sleep is derivable only from
  batterystats realtime-vs-uptime (§4.2). The updated sampler already captures the
  "Time on battery" line (9th column in `q5-soak-samples.csv`); WS-1 normalizes that into two
  numeric columns.

### 2.2 The fuel gauge — the plateau/cliff structure decoded

- The battery thread (`drivers/power/mediatek/battery_common.c` `bat_thread_kthread` →
  `mt_battery_GetBatteryData`) updates voltage/SOC on its timer tick; in suspend the tick
  freezes, so `dumpsys battery` returns frozen values. Seven byte-identical samples
  (21:14→00:21) mean the device was asleep through nearly every poll in that window — **the
  plateau is sleep evidence, not a zero-drain claim** — and when longer wake windows began,
  the FGADC resynced against the D5-cloned generic MT6582 ZCV table and the reported level
  walked 71,71,69,66,63,40,15 in two hours.
- The discharge-step table says the same from the other side: 85 % held 13h44m and 84 % held
  9h13m (the sleeping pre-soak hours), then 71 points fell in 3h35m.
- Voltage, meanwhile, moved continuously: 3589→3586→3578→3539→3475→3454→3428→3412 mV. The
  63→40 step happened over a 26 mV drop; a genuinely new 2400 mAh cell cannot lose 23 % of
  capacity in 26 mV of light-load voltage. **Conclusion: the cliff shape is a gauge-mapping
  artefact (documented risk: bob-m2 OQ-3); the depletion itself is real** (3412 mV and falling
  into the auto-off region; the device powered off for lack of charge, confirmed by the
  2026-12-18 recharge at 3 %, 865 mA accepted).
- batterystats "computed drain 917 mAh vs actual drain 2376–2400 mAh": the "actual" figure is
  itself gauge-derived (level-drop × estimated capacity), so it inherits the same suspect
  mapping. The *independent* hardware-sensed channel on this platform is the MT6323 ISense /
  sense-resistor pair, exposed at sysfs (§4.3) and never logged in run 1 — that omission is
  exactly what WS-1 fixes.

### 2.3 The awake-fraction model — the only model that fits all run-1 totals

Whole-session average current over 35.02 h ≈ 2400 mAh / 35.02 h ≈ **68.5 mA**. Decompose into
awake/asleep: `0.173·Iaw + 0.827·Isl ≈ 68.5 mA`. For any plausible sleep current Isl
(5–10 mA), the screen-off-awake current Iaw lands at **~300–400 mA** — a completely ordinary
MT6582 awake figure with Wi-Fi associated. Run-1 totals need no phantom: **the device burns a
normal rate whenever awake, and it was awake 17 % of the time.** 48-h survival budget:
~2160 mAh usable ⇒ ≤ 45 mA average ⇒ **awake fraction ≤ ~11 %** at the same currents. The
pre-soak window (~28 h, ≈1 pt/h reported) is consistent with a materially lower awake fraction
when no sampler is polling — which is why the sampler's own cost (C-4) must be measured, not
assumed (measured by EXP-S1, §11.3 — the 2026-12-18 history evidence shows the assumption this
spec first made was wrong by ~50 percentage points of awake fraction). Model status: A (awake-fraction-driven) fits; B (constant ~40 mA hardware leak, e.g.
modem power domain left energized with daemons disabled) is equally consistent with the
integrals so far and is excluded or convicted only by interval data (§4.3, tripwire T-HW).

### 2.4 The eventN / WLAN counters on D47 — consistency checks that survive scrutiny

| Row | Run-1 value | Arithmetic reading | Verdict |
|---|---|---|---|
| `WLAN AHB ISR` | 25m32s, 97,118 wakes | mean 15.8 ms per hold — incompatible with the old 100 ms floor, fully consistent with the **D46 20 ms bound**; held-rate 0.73 min/h ≪ the m5 V1 budget (4 min/h) | D46 is **demonstrably active and inside budget** on session average; not the dominant term anymore |
| `MT662x` / `WLAN TX THREAD` | 19m58s/288,659; 5m57s/152,886 | 4.2 ms / 2.3 ms means; 2.1 min/h combined | WLAN family churn exists but is small; the interrupt is masked in the ISR, so wakeup counts track traffic, not a firmware spin |
| `event0` (mtk-kpd) | 3h13m21s, 86,622 wakes | mean hold 134 ms — evdev per-client locks release only when InputReader drains; ~53 % of *uptime* had an event0-class lock held | unresolved — the one row that could still be a generator; §2.6 |
| `event1/3/4` | 87,618 / 87,780 / 87,702 wakes | all within 1.4 % of event0's count; event3+event4 are touch nodes and 36 min of screen-on at GSL-class report rates (~40–67 Hz) accounts for tens of thousands of packets by itself | strongly suggests **mixed accounting + real screen-on traffic**, not four independent idle storms |
| `bluetooth_timer` | 50m17s, **5** wakes | ~10 min average hold per wake — rare, long BT wakes (BT is ON on this build, I11-verified toggle) | bounded; recorded in run-2 header; unchanged in v1.0.6 |
| Fresh-boot /proc/interrupts (2026-12-18) | EINT 214→214 flat; mtk-kpd 0→0 over 5 s | no interrupt storm at rest on D47 + v1.0.5 | consistent with D45 mechanism being dead; 5 s is a weak control — run 2 strengthens it (§4.4) |

### 2.5 Resolution of the six caveats (handled, not skipped)

1. **/proc/uptime includes suspend.** Accepted and made structural: the analyzer (N1) *refuses*
   sleep claims from the CSV uptime column; sleep comes only from batterystats realtime-vs-uptime
   deltas. The withdrawn claim is cited verbatim in the gate doc so no future analysis revives it.
2. **wifi_sleep_policy live=2 vs repo default 0.** Fully resolved, no contradiction: the installed
   SettingsProvider APK is the m5 T2 build (sha-pinned `c6fc0cc4…`, re-asserted by the v1.0.5 delta
   gates) and carries `def_wifi_sleep_policy=0`. SettingsProvider applies a resource default only
   when the Settings.Global key is **unset**; the key on this unit was seeded as `2` at the original
   v1.0.0 first boot (pre-m5 default) and has been carried through every data-preserving upgrade
   since. The resource default cannot override the existing row. Run-1 corollary: association and
   connectivity persisted all night *under policy 2* (sampler polls reached the device every
   ≤ 30 min), so the policy value demonstrably did not gate Wi-Fi availability in run 1 — and a
   napping-radio policy coexisting with early death is one more reason the drain story cannot rest
   on "Wi-Fi stayed on". **Gate standardizes policy = 0** (product intent, observability, and the
   m5 V12 contract) via a one-time operator setup step (§4.1 S-START-3); no image change: the T2
   APK already ships 0 for clean installs, and forcing DB contents from an init service is rejected
   as unsafe (§3 ADR-v106-E).
3. **Start at 72 % invalidates the run.** Accepted: §4.1 defines S-START requirements; run 1's
   canonical classification is recorded as `INVALID_START (72 %) + FAIL (exhaustion, ~04:1x)` —
   both facts are true and both are now machine-checkable (analyzer rule A-START).
4. **Sampler self-effect — now measured; the first estimate is WITHDRAWN (amended 2026-12-18,
   §11).** The 2026-12-18 batterystats-history reconstruction (§11.1) shows the device idling at
   5.8 % awake in ~19 s blips before the sampler, then flipped to 57.7–57.8 % awake in 10–30 min
   windows once ~31-min adb polling ran. The poll is not each wake's trigger (5/97 windows begin
   within 60 s of a sample; median 8.6 min) — ordinary wakes (TIME_TICK, NetworkStats) open the
   windows and then fail to resuspend: a persistent regime flip, not a per-poll tail. The earlier
   "≤ 20 s poll tail / ≤ 0.6 % capacity-equivalent" estimate had no support and is withdrawn.
   Resolution is structural: **run 2 makes zero host-initiated contact between unplug and the end
   window** (S-START-4 as amended; R-INSTR, §5.5), and the pre-registered pre-gate experiment
   **EXP-S1** (§11.3) measures the sampler's causal effect and its recovery, discharging this
   caveat with numbers instead of estimates. Any mid-run contact reclassifies the run OBSERVE.
5. **zram / modem-lockdown battery effect unmeasured.** Accepted as a *measured-after* item: the
   v1.0.5 product state (zram on, ccci daemons off) is the soak baseline, and the §4.3 ledger
   measures the *sum*; if T-HW fires (sleep-leak class), attribution between zram, the powered-but
   -daemonless modem cluster, and PMIC/LDO residuals is done with the documented kill switches in
   *separate*, non-gate runs (zram off-file; modem state is not to be reverted — see §8 item 5).
6. **event0 86,622 wakes / WLAN AHB ISR 97,118 wakes despite D45/D46.** D46 is exonerated by its
   own arithmetic (§2.4). For event0, run 1 cannot distinguish: (a) a residual kpd/PMIC generator
   (D45 would leave fingerprints — the `kpd: dropped N glitch bits` counter and the flat fresh-boot
   mtk-kpd interrupt count both argue against), (b) a different slow stimulus (a sub-Hz matrix
   oscillation that *survives* the 150 ms stability window is possible in principle — the glitch
   filter kills events only when a pulse self-cancels inside 150 ms), or (c) evdev naming/suffix
   aggregation in the collection pipeline (the batterystats rows show suffix-stripped `eventN`
   names while the kernel names these locks `eventN-<tgid>`; whole-session, suffix-summed rows are
   the observed form). The deciding measurements are interval deltas plus the drop counter on a
   physically quiescent device (§4.4, tripwire T-K1). **No kernel patch is justified until run 2
   resolves which of (a)/(b)/(c) is true** (§3 ADR-v106-A/B).

### 2.6 The event0 row specifically

event0's 134 ms mean hold is the shape of *bursts held until a busy InputReader drains*, not of a
free-running 2.9 Hz storm (that was the pre-D45 shape, 6h59m held over 12 h awake at much shorter
mean holds). Hypothesis (c)-style contamination additionally cannot be excluded because the same
magnitude (~87k) appears on three other devices with unrelated hardware. This is why the m5 spec
wrote its revisit rule as a *controlled* 60-min soak threshold ("event0 > 60 s held ⇒ W2") and why
this spec converts it into the per-hour tripwire T-K1 (§5.1) — measured against zero-input windows
on a post-reset session, with the drop counter and /proc/interrupts EINT line as corroborating
channels. If T-K1 fires with the drop counter flat, the correct fix is the **generic bound** (W2,
D48) — which by design covers *any* input generator, known or unknown — not another round of
per-driver whack-a-mole.

---

## 3. Architecture options and decision records

### Option A — Measurement-first tooling release (v1.0.6 = tooling + gate; images identical) — RECOMMENDED

Ship the soak gate protocol, the analyzer, its tests, the privacy remediation, and the tripwire
framework; re-run the soak on the **unmodified** installed v1.0.5/D47 image under controlled
conditions; let the tripwires select at most one follow-up firmware action.

- Advantages: every subsequent kernel/system change is evidence-convicted; the run-1 ambiguities
  are eliminated structurally (reset session, interval deltas, current ledger, defined start);
  zero regression risk to any I-surface; satisfies R5/R6 trivially; produces reusable release
  infrastructure (the gate is needed for every future release regardless of this outcome).
- Disadvantages: one more soak cycle (~3 days) before any drain fix lands; if the device fails
  run 2 the same way, the fix starts later than it could have.
- Tradeoff accepted on evidence discipline: this repo's own history (D30→D34: an unverified DMA
  assumption cost a milestone; m7→v1.0.5: an unprobed `printf` mode shipped a dead repair)
  demonstrates the cost of patching off integrals.

### Option B — Ship D48 (evdev wakelock bound, the m5 W2 option) now, blind

Replace `wake_lock()` at `drivers/input/evdev.c:87` with `wake_lock_timeout()` so no input device
can hold suspend indefinitely, whatever generates its events. Fully specified in §5.4 and gated —
**but not implemented in v1.0.6.**

- Rejected for v1.0.6 (m5 §2's reasoning stands; nothing new has discharged it): it changes input
  semantics for *every* device (touch, accdet, tpd-kpd — the m5 §0 invariant surface I1 touch/Home,
  I9 volume keys while screen-off, I10 power-key suspend cycles; unchanged since: all
  user-confirmed), and on this evidence it might be fixing a defect that no longer exists (§2.6).
  Armed behind tripwire T-K1 with thresholds and gates ready to execute.

### Option C — W4-class WLAN WOWLAN / suspend rework now

`HifAhbPltmSuspend()` is a stub; the full fix is firmware PS negotiation + offload configuration.
- Rejected for v1.0.6: the WLAN family is within budget on D47 (§2.4); days of Wi-Fi regression
  risk against no convicting evidence. Armed behind tripwire T-W1 (m5 §8 R3 escalation, unchanged).

### Option D — Gauge-table / capacity-calibration image now (OQ-3 transplant)

Measure one full charge/discharge curve under known firmware and transplant ZCV points into
`cust_battery_meter_table.h`.
- Rejected for v1.0.6: OQ-3's own procedure needs *measured* device data first (the gate's ledger
  plus one calibration cycle produces exactly that), and a gauge change would *contaminate the very
  witness* the drain investigation depends on. Armed behind tripwire T-G1.

### Option E — Fix the stale `wifi_sleep_policy=2` by firmware (init service writing Settings)

Rejected (§2.5 item 2): the sanitized mechanism is the documented one-time operator `settings put`
at soak setup (plus the already-shipped T2 resource for clean installs). A root-context init service
mutating SettingsProvider state adds a new failure class to fix a two-minute setup task. The policy
is a **declared, recorded constant of the gate** (S-START-3), not a variable.

### Decision records

- **ADR-v106-A** — v1.0.6 carries no kernel/boot/system/framework change; it is the measurement
  release. Rationale: §2.1/§2.5/§2.6; no hypothesis survives contact with a controlled run as more
  probable than a measurement artefact. Consequences: the release remains TEST; drain-fix work
  begins only after a convicted tripwire. Revisit criteria: any single tripwire firing (§5)
  reopens exactly one of the armed options; evidence of a *new* defect class (e.g., death with
  healthy battery per the ledger) reopens this ADR directly.
- **ADR-v106-B** — the escalation for input-class storms, if proven, is the bounded *generic*
  evdev timeout (W2/D48), not further per-driver patches. Rationale: generic bound is the only
  fix whose correctness does not depend on identifying the generator; m5 already scoped its blast
  radius and gates. Consequences: §5.4's change table is pre-agreed so the tripwire response is a
  build step, not a redesign.
- **ADR-v106-C** — sleep/wake truth is batterystats realtime-vs-uptime; /proc/uptime is banned
  from tooling and docs. Consequences: analyzer rule; N4 protocol; sampler column contract.
- **ADR-v106-D** — network identifiers are redacted at capture time and linted at analysis time;
  historical artifacts already tracked are redacted in place (WS-2) with a git-history caveat
  recorded (§7 risk table), not silently rewritten.
- Dependencies: none new. Stdlib Python 3 for the analyzer; pytest for tests (repo pattern);
  the sampler's required behavior is a *contract*; depositing the sanitized sampler script into
  the repo with the run-2 record is required for reproducibility (§6 N4).

---

## 4. System design — the 48-hour soak gate (normative summary; full text ships as N4)

### 4.1 Start state, clock, and run validity

| ID | Rule | Detail / numbers |
|---|---|---|
| S-START-1 | Full charge, evidenced | Device charges on AC to `level==100` **and** (`status==5` FULL, or `voltage ≥ 4150 mV` sustained across two consecutive samples while charging). Capture `dumpsys batterystats --charged` to the run record *before* unplug. |
| S-START-2 | Unplug anchoring (amended 2026-12-18, §11.4) | The `dumpsys batterystats reset` is issued on the **final charging-phase poll, ≤ 5 min before unplug** — there is no adb contact after unplug. The run header records the reset timestamp and the unplug wall time: **t0 = unplug wall time** (on-battery realtime starts counting there; charging time never counts). The soak clock is the post-reset batterystats on-battery *realtime* read at end-window pulls, cross-checked against wall clock: `\|(wall_pull − t0) − realtime\| > 5 min` in a continuous run flags INVALID-CLOCK (tooling bug hunt, not a device verdict); realtime ≪ wallΔ with a truncated history tail is the death signature and classifies FAIL (exhaustion), not INVALID-CLOCK. /proc/uptime and the CSV uptime column are never used for duration or sleep. |
| S-START-3 | Declared runtime configuration (all recorded in the run header) | `settings get global wifi_sleep_policy` — operator normalizes to **0** once at setup if it reads otherwise (one authorized setup step; §2.5-2); Wi-Fi associated on the home network; BT on/off state recorded as-found (no change); zram active as shipped; modem lockdown as shipped; ADB state as shipped; screen off for the whole run; **no second-AP, rejoin, camera, audio, or input testing inside the soak window** (test isolation — run 1's window followed a full settings/recovery session, which contaminated counters). |
| S-START-4 | Observation profile fixed *before* unplug (amended 2026-12-18, §11.4; replaces the 30/60-min two-phase cadence) | **Charging phase:** the existing 9-column sampler (30-min cadence) runs freely — contact while charging cannot corrupt the on-battery clock or doze behavior; connect durations logged (`sampler_connect_s`). **Final charging poll:** performs the batterystats reset (S-START-2), writes the header, stops the sampler. **Unplug → end window: ZERO host-initiated contact** — no adb, no ping/ARP probes, no device-addressed network stimulus (R-INSTR, §5.5); the on-device batterystats history ring is the recorder (capacity: ≈28 KB of 256 KB for 48 h, §11.1). **End window:** one adb attempt per 10 min from t0+172800 until first success, latest t0+52h (t0+52h exhaustion ⇒ death procedure, §4.3); the FIRST command of the first successful pull is the history capture (artifact H1, §4.2); **P2 grace pulls** at first-success +30/+60 min. The sanitized sampler script copy is committed with the run record (charging-phase and EXP-S1 leg-B uses). |
| S-START-5 | Quiescence and radio silence (amended 2026-12-18, §11.4) | No physical input, no screen-on, no cable events during the soak phase — **and no host-initiated contact of any kind from unplug to the end window** (R-INSTR). Any planned interaction ends the run first (start state re-established per S-START-1); any contact inside the silent window reclassifies the run **OBSERVE** via analyzer rule A-SILENCE (§5.5). |

A run violating S-START-1/2/4/5 is recorded as **INVALID** (with the violated criterion named).
INVALID is not FAIL: it gates the *process*, not the device. Run 1 retroactively classifies as
`INVALID_START (72 %)`, `FAIL (exhaustion)` — both recorded by the analyzer on the evidence
files as regression fixture. **Run class OBSERVE (added 2026-12-18, §5.5, R-INSTR):** any
host-initiated contact inside the silent window — detected mechanically by analyzer rule
**A-SILENCE** (any CSV row, sidecar, or sampler log timestamped in (t0, t0+172800 s)) —
reclassifies the run OBSERVE: evidence retained, tripwires evaluate on surviving channels,
but P1–P3 verdicts are annulled (there is no PASS), and §5.3 cannot fire. This is the
"instrument invalidated the run" path the original framework lacked (§11.2 item 3).

### 4.2 What is logged

Per sample — **charging-phase rows and end-window/grace rows only; the soak phase has zero rows
by design (amended 2026-12-18, §11.4). Any soak-phase row flips the run OBSERVE (A-SILENCE).**
The soak-phase record is instead the batterystats **history artifact H1**
(`<run>/batterystats-history.txt`): `dumpsys batterystats --history` is the first command of the
first successful end-window pull, and the ring verifiably holds a reset-anchored 48 h soak
(≈28 KB of 256 KB, §11.1). Per-interval awake fraction is computed from H1's `+running`/
`−running` transitions (a finer channel than the retired 60-min CSV pairs; whole-run totals are
cross-checked against H2 realtime-vs-uptime). CSV v2, analyzer-normative; `NA` allowed for
unavailable optionals:

1. `ts_iso` (with timezone), 2. `ts_epoch`, 3. `level_pct`, 4. `voltage_mv`, 5. `status`
(BatteryManager int verbatim), 6. `temp_c`, 7. `batt_realtime_s` (parsed), 8. `batt_uptime_s`
(parsed), 9. `wifi_supplicant` (state word only), 10. `wifi_rssi_dbm`, 11. `avg_current_raw`
(`/sys/class/power_supply/battery/BatteryAverageCurrent` verbatim), 12. `inst_volt_raw`
(`InstatVolt` verbatim), 13. `sampler_connect_s`, 14. `sampler_note` (e.g. `reset-performed`,
`header-written`, `policy=0`).

Never captured: SSID, BSSID, MAC addresses, IPs, hostnames, serials, account/app identifiers.
(The battery power_supply node on this kernel — verified in
`drivers/power/mediatek/battery_common.c` `battery_props[]` — also offers
`BatterySenseVoltage`/`ISenseVoltage`/`ChargerVoltage`; the sampler logs whichever exist;
absence is `NA`, not an error.)

Per-pull sidecars (`<run>/<ts_epoch>.txt`, best-effort by permission — charging-phase,
end-window, and grace pulls; the soak phase has none, §11.4): the batterystats header block
(first ~60 lines of `dumpsys batterystats`, which includes "Time on battery", estimated
capacity, computed/actual drain, discharge-step table), `/proc/wakelocks` top 25 by total time
with counts, `/proc/interrupts` selected lines (EINT, mtk-kpd, wlan/MT662x family), and — only
if the adb session happens to have root — a `dmesg` tail grepped for `fchr_key_int_handler` and
`kpd: dropped … glitch bits`. Sidecars follow the same privacy lint as the CSV — and so does
the history artifact (history/wakelock tags can embed network identifiers: lint before commit).
**Soak-phase artifacts (added 2026-12-18):** **H1** = `<run>/batterystats-history.txt` (the
`--history` text, first command of the first successful end-window pull — and the first command
on any post-revival contact, before level reaches 100 %, per §4.3); **H2** = the full
`dumpsys batterystats` header captured on the same pull (final realtime/uptime totals and
discharge-step table; the analyzer cross-checks H1's computed awake sum against H2's **uptime**,
which is the awake clock — uptime excludes deep sleep, so the deep-sleep share is
(realtime − uptime)/realtime; amended 2026-12-20, v1.0.7, `.specs/bob-v1.0.7-run2-tooling-spec.md` —
the original "realtime − uptime" wording encoded the inverted convention)).

Pre-run record: device build string, installed-boot identity (D47), the v1.0.5 manifest pins,
kernel `uname -v`, the S-START-3 configuration snapshot, the pre-unplug `--charged` capture
(including the pre/post `/proc/interrupts` and kpd drop-counter snapshots that M-WL/T-K1 use as
their corroborating channels, §11.5).
Post-run: the end-window attempt log, H1/H2, two grace pulls (§4.3 P2), the recharge evidence
(P3), and the analyzer verdict JSON. The pre-gate experiment **EXP-S1** (§11.3) produces its own
record: leg-boundary header (planned + actual host wall times, device `date` readback for skew),
leg-B sampler rows, the single end history pull + schema inventory, and the analyzer's exp
verdict JSON (`docs/validation/v1.0.6-exp-s1-<date>-verdict.json`).

### 4.3 Pass / fail / classification (numeric)

**Gate PASS requires all of:**

| # | Criterion | Threshold |
|---|---|---|
| P1 | Duration, on-battery realtime (amended 2026-12-18) | First successful end-window pull occurs at wall ≥ t0+172800 and reads `batt_realtime_s ≥ 172800` (48h00m), with the S-START-2 continuous-run clock cross-check passing. A device asleep exactly at 48h00m is expected and harmless — the retry protocol reaches it at its next natural wake (healthy-idle model: typically ≤ ~10 min) |
| P2 | Grace liveness (amended 2026-12-18) | Two further successful pulls at first-success +30 min and +60 min, both answering with realtime still advancing (guards "died at 48h01m") |
| P3 | Post-soak cell health | On recharge the device boots normally and reaches `level ≥ 90 %`; recorded |

**Device unreachable through the whole end window** (retry protocol of S-START-4 exhausts at
t0+52h) triggers the death procedure, never silent failure (classification amended 2026-12-18 —
under R-INSTR there are no soak-phase contacts to classify, so failure surfaces at the end
window): recharge at first convenience; the FIRST contact after revival **pulls
`dumpsys batterystats --history` before level reaches 100 %** (a charge-full auto-reset would
erase the evidence); history tail ending mid-run with revival at ≈0–5 % ⇒ **FAIL
(exhaustion)**, death window = [last history event, run end]; revived at > 20 % with a
session/boot discontinuity ⇒ **FAIL (stability)** — collect expdb/last-kmsg evidence if any
(this platform's expdb previously yielded the D38 panic), escalate to Bob; end-window contact
failures with the device provably alive (host-side network incident) ⇒ annotated and absorbed
by the retry protocol. Death before P1 ⇒ FAIL (exhaustion) regardless of the % last shown —
the gauge is a witness, not a defense.

**Cell care under radio silence (replaces the live protective abort, 2026-12-18, §11.4):**
there is no mid-run telemetry by design, so the old voltage/level-triggered abort cannot fire.
Damage is bounded instead: the hardware cutoff ends any exhaustion run; at most **two** gate
attempts per week stand; P3 verifies post-run cell health. One full-discharge excursion per
failed attempt is accepted and recorded; repeated excursions beyond the weekly limit are not.
Operator-sense anomalies (swelling, heat, smell) ⇒ abort, recharge, classify INVALID-ABORT.

**Annotative metrics — recorded in the verdict JSON with WARN/TRIPWIRE bands, never gating P1–P3
in v1.0.6** (the gauge's documented OQ-3 unreliability makes %-based gating dishonest):

| # | Metric | Derivation (amended 2026-12-18, §11.4 — history-sourced) | WARN if |
|---|---|---|---|
| M-SLEEP | deep-sleep share | per wall-hour and cumulative from H1 `+running`/`−running` intervals; whole-run cross-check = **H1 awake sum vs H2 uptime (the awake clock; the H2 deep-sleep share is (realtime − uptime)/realtime)** (amended 2026-12-20, v1.0.7, `.specs/bob-v1.0.7-run2-tooling-spec.md`) | cumulative < 85 % |
| M-AWAKE *(new)* | awake fraction / window shape | per wall-hour `+running` share from H1; verdict carries an `awake_windows` object (count, length distribution, wake-reason histogram) | cumulative > 11 % (the §2.3 48 h budget). Annotative — P1–P3 gate on survival, not on how it survived |
| M-DRAIN | interval drain | H1 discharge-step durations and level steps, with the `volt=` trace where recorded; per-hour level-step count and volt slope | any soak-hour with ≥ 3 level steps (≈ ≥ 3 pt/h) confirmed by volt slope ≥ 75 mV/h (storm signature); level-only speed-ups are gauge-flagged instead |
| M-WL | wakelock deltas | per wall-hour held-s and counts per tag reconstructed from H1 `+wake_lock`/`−wake_lock` events (tags un-stripped — sidesteps the §2.6/RK-6 rollup); corroborated by the pre/post-header `/proc/interrupts` and kpd drop-counter deltas | tripwire table §5.1 |
| M-GAUGE | gauge behavior flags | STALL: level flat ≥ 4 h while `volt=` decays ≥ 30 mV (or H1 shows continued discharge activity); CLIFF: a level-step run of Σ ≥ 15 pt against ≤ 50 mV of volt movement | ≥ 1 STALL or ≥ 3 CLIFF annotations |
| M-SAMPLER | sampler cost | **zero during the soak by construction (R-INSTR)**; charging/end connect durations still logged from the sampler's own records. The withdrawn ≤ 0.6 % estimate (§2.5-4) is replaced by EXP-S1's measured leg effects, reported in the run record | legacy bands (median `sampler_connect_s` > 20 s, estimate > 250 mAh) apply to the charging phase only |
| M-SLEEPCUR | sleep current | primary: **voltage-slope back-out over history-verified asleep intervals ≥ 30 min** (needs the `volt=` trace — schema discovered by EXP-S1, RK-9); the sysfs `avg_current_raw` channel exists only on charging/end-window rows and cannot see soak sleep | > tripwire T-HW threshold; report `insufficient-data` if the volt channel granularity fails (routes V-TRIP → §11.3 run-3 fallback) |

### 4.4 Deciding the run-1 question (the diagnostic that Q2 asked for)

The §4.2 ledger separates the three competing explanations mechanically, from one unmodified
device, in one run:

- **Slope vs intercept (real drain vs hardware leak):** regress per-interval charge cost
  (discharge-step energy from H1 level steps, with the **voltage-slope back-out over
  history-verified slept-through intervals** as the gauge-independent channel) against
  per-interval awake seconds — exact, from H1 `±running` transitions (the retired CSV
  `Δbatt_uptime` pairs survive only on charging/end rows; channels amended 2026-12-18, §11.4).
  A large zero-awake intercept
  ⇒ constant hardware leak (modem power domain, PMIC/LDO residuals — T-HW). Slope-dominated
  ⇒ awake-state consumption; then M-WL and M-SLEEP name the wakelock family (T-K1/T-W1).
- **Gauge artefact (is the 20 %/h tail real?):** compare the level-step energy across every
  CLIFF-flagged window with the volt trajectory (H1 `volt=` trace plus the charging/end
  anchors). Volt slope flat while level free-falls ⇒
  artefact; volt collapsing in proportion ⇒ real load. The run-1 data pattern (26 mV drop on
  the 63→40 step) predicts "artefact-shaped cliff, real depletion" — and the 2026-12-18 history
  evidence already displays the same shape from the awake side (≈58 % awake at 0.6 pt/h, then
  ≈58 % awake at ~48 pt/h, §11.1) — run 2's uncontaminated history proves or kills it.
- **Capacity/calibration:** the pre-unplug `--charged` capture plus one full controlled
  charge/discharge cycle (performed as a **separate** procedure after the gate, per OQ-3 —
  never inside the gate run) yield the learned/estimated capacity; vs 2400 mAh nominal ⇒ cell
  health statement; feeds T-G1 and recalibrates every future %-based expectation.

---

## 5. Tripwire framework (the only path from run 2 to firmware)

All thresholds measured on the post-reset session, quiescent windows only (no screen-on, no
input, no cable), sustained ≥ 6 h unless stated. Karen's run-2 verdict evaluates each; exactly
one armed design executes per fired tripwire; none fired ⇒ no firmware work, release decision
per §7. *(Amended 2026-12-18: per-interval channels derive from the history artifact H1 — the
zero-contact run is one long quiescent window; channel wording per row below; §11.5 normative.
OBSERVE-class runs (§5.5) still evaluate tripwires on surviving channels.)*

### 5.1 Tripwire table

| ID | Fires when (run-2 evidence) | Armed response | Owner of next spec |
|---|---|---|---|
| T-K1 | `event0*` family (from H1 `±wake_lock` tag reconstruction — un-stripped `eventN-<tgid>` names): > **60 s held per wall-hour** OR > **600 wakeups per wall-hour**, sustained, with the pre/post-header kpd glitch-drop counter delta flat and the mtk-kpd /proc/interrupts delta flat or slow (channels amended 2026-12-18) | **D48** (§5.4, W2 evdev bound) via the standard kernel-delta pipeline | Bob sign-off on the fired-tripwire record, then Forge |
| T-K1b | as T-K1 but the drop counter **advances** (D45 filter visibly killing bits) | no image change: a `kpd_glitch_ms` module-param field experiment run (param is 0644), then re-gate | Bob |
| T-W1 | `WLAN AHB ISR` > **4 min held per wall-hour** sustained (m5 V1 budget verbatim), or MT662x-family held > **10 min per wall-hour** (both from H1 tag reconstruction), with matching elevated interval drain | **W4** WOWLAN/suspend-integration scoping spec | Bob |
| T-HW | history-verified slept-through intervals (≥ 30 min): **voltage-slope back-out > 15 mA**-equivalent (M-SLEEPCUR primary channel, post-amendment; the sysfs `avg_current_raw` median is unreadable during soak silence and no longer the primary). Channel absent or too coarse ⇒ `insufficient-data` routing per V-TRIP → the §11.3 armed run-3 fallback | hardware-leak attribution plan: PMIC/modem power-domain audit; zram kill-switch and modem-state attribution reruns *outside* the gate (§8 item 5 rules) | Bob |
| T-G1 | ≥ 3 CLIFF flags (from history-derived M-GAUGE), or learned capacity < 70 % of 2400 mAh nominal on the calibration cycle | **OQ-3** gauge calibration transplant (D49-class kernel series entry) and/or battery-health advisory; gate interpretation recalibrated | Bob |

### 5.2 Rejected-but-listed escalation: "just patch the gauge now"

A gauge lie that *flatters* the device would be dangerous (gate PASS on a dying cell). The M-GAUGE
bands only ever annotate; they cannot create a PASS. OQ-3 runs only under T-G1 with measured data.

### 5.3 Non-response rule

If run 2 PASSES with M-SLEEP ≥ 85 % and no tripwire: the drain defect is declared *not
reproduced under controlled conditions*; the D48/W4/OQ-3 armed designs are archived with this
spec; the release decision proceeds on the gate result (§7). **OBSERVE-class runs (R-INSTR,
§5.5) cannot invoke this rule — an OBSERVE run has no PASS.**

### 5.4 D48 contingency sketch (armed, NOT implemented in v1.0.6)

*Only executed if T-K1 fires.* Kernel delta conventions, following the D45/D46/D47 pattern:

- `patches/kernel/D48-evdev-wakelock-bound.patch` — single-hunk patch following the existing
  header-comment style (defect, mechanism, fix, invariants, revert criterion). Content:
  `drivers/input/evdev.c`, `__pass_event()` — replace the unconditional
  `wake_lock(&client->wake_lock)` with a bounded `wake_lock_timeout(&client->wake_lock, T)`
  where `T = msecs_to_jiffies(250)`; the normal early `wake_unlock` on reader-drain
  (evdev.c:440–442) is unchanged, so well-behaved delivery is bit-identical and only
  undrained storms are capped at 250 ms per packet. Add `static int evdev_wl_bound_ms = 250;`
  as a `module_param(..., 0644)` so the bound is field-tunable and `=0` restores the
  pre-D48 semantics (bounded→0 = revert-without-reflash, the same escape-hatch convention as
  `kpd_glitch_ms`).
- `build/kernel-d48.series` = `build/kernel-d47.series` **plus** `D48-evdev-wakelock-bound.patch`.
- `build/88_kernel_delta_power_soak.sh` — thin wrapper, six lines, modeling on
  `build/83_kernel_delta_stable_mac.sh`: `export Q5_KERNEL_TAG=d48`, exec the shared
  `75_kernel_delta_coherent_dma.sh`; extend that script's tag case list and gates to `d48`
  (re-run ALL d47 invariants: D45/D46/D47 gate blocks, `build/test_kpd_filter.py`,
  `build/test_touch_key_protocol.py`, jump-label/RODATA asserts, defconfig diff EMPTY).
- `patches/kernel/DELTA-NOTES.md` — add the D48 entry: invariants (1) `wake_lock_timeout`
  present in `__pass_event`, (2) the reader-drain `wake_unlock` untouched, (3) module param
  present with default 250, (4) zero changes outside evdev.c, (5) all d47 gates re-run green;
  rationale cites this spec + ADR-v106-B; revert criterion = param 0 or series rollback.
- Host test: extend the existing extraction-harness pattern with
  `build/test_evdev_wakelock_bound.py`: synthetic clients assert (a) drained-before-timeout ⇒
  zero residual hold, (b) never-drained ⇒ hold ≤ bound, (c) real key delivery ordering
  unchanged, (d) param 0 ⇒ legacy shape. Device gates after any D48 flash: touch/Home/bezel
   (I1), screen-off music + volume keys (I9), power-key cycles ×20 (I10) — Karen reuses the m5
   gate rows verbatim.

### 5.5 Instrument-invalidation path — R-INSTR / OBSERVE (added 2026-12-18, §11)

The pre-amendment framework had no path for "the instrument itself invalidates the run". It now
does, as a first-class run classification rather than an afterthought:

- **R-INSTR:** any host-initiated contact with the device between unplug (t0) and the end
  window (t0 + 172800 s) — adb, ping/ARP probes, or any network stimulus addressed to the
  device — reclassifies the run **OBSERVE**. Detection is mechanical: analyzer rule
  **A-SILENCE** flags any CSV row, sidecar, or sampler log timestamped inside the silent
  window; no attestation is required or accepted.
- **OBSERVE semantics:** evidence is retained in full; tripwires (§5.1) evaluate on surviving
  channels (the history ring is usually still intact); P1/P2/P3 gate verdicts are annulled —
  there is no PASS, so the §5.3 non-response rule cannot fire; the run record names the contact
  and its likely-contaminated span. OBSERVE is distinct from INVALID: INVALID = process rules
  broken at setup; OBSERVE = setup was valid, the observation channel itself intruded.
- **Escalation:** two consecutive OBSERVE runs ⇒ the *instrument/process* is defective, not
  the device — escalate to Bob before any third attempt (mirror of the §7.3 two-FAIL rule).
- **Standing instrument health check:** EXP-S1 (§11.3) is the pre-registered experiment any
  future instrumentation proposal must survive; a sampler design without an EXP-S1-class
  characterization has no place in a gate run.

---

## 6. Implementation specification (Forge — implement EXACTLY this)

No kernel tree, boot image, system image, framework binary, or device is touched. All paths are
repo-relative. Python 3 stdlib only for the analyzer; pytest for tests (repo pattern).

### New files

| Path | Content (normative) |
|---|---|
| N1 `tests/soak/soak_analyze.py` | CLI: `python3 tests/soak/soak_analyze.py --csv <samples.csv> [--sidecar-dir <dir>] --run-id <id> --out <verdict.json> [--budget-json <run header>]`. Ingests all three CSV shapes: run-1 8-column, current 9-column (raw "Time on battery" string), and v2 normalized (§4.2). Emits the verdict JSON: run class (PASS / FAIL-exhaustion / FAIL-stability / INVALID-<rule>), P1/P2/P3 rows with measured values, M-SLEEP/M-DRAIN/M-WL/M-GAUGE/M-SAMPLER/M-SLEEPCUR tables with WARN/TRIPWIRE flags (§4.3, §5.1), classification of every OFFLINE run (legacy CSV-era files — the v2 path uses the end-window protocol, below), and a `tripwires` object {T-K1, T-K1b, T-W1, T-HW, T-G1: fired|clear|insufficient-data}. Rules: start-validity (A-START: first discharging sample with `level ≥ 99`; else INVALID_START), clock anchoring on the `reset-performed` note or the first discharging sample (reset absent in legacy files ⇒ anchor at first status-4 sample, flagged `no_reset`), stall/cliff annotation, OFFLINE-window death estimation (first OFFLINE ts − half cadence, **legacy CSV path only** — the v2 death bracket comes from the H1 tail per S-START-2/§4.3), P2 grace check on the two samples after 172800 s (legacy) resp. the two grace pulls after first-success (v2), protective-abort annotation (legacy; v2 runs bounded-damage cell care per §4.3 as amended). **Privacy lint is a hard failure:** the CSV and every sidecar are scanned for MAC-shaped (6×2 hex), IPv4-shaped, and quoted-SSID-shaped tokens before verdicting; contamination ⇒ artifact verdict `REDACT_REQUIRED`, no PASS possible. Parsing constants (48×3600, 172800; thresholds from §4.3/§5.1) are module-level named constants with spec section citations in comments. Non-finite/garbled rows are tolerated and counted (`rows_bad`), never crash. **Addendum channels (2026-12-18, §11.6):** `--history <batterystats-history.txt>` ingests artifact H1 (parser for `+running`/`−running`, wake-reason entries, `+wake_lock`/`−wake_lock` tag events, `volt=` traces where present, and the discharge-step/level summary blocks) and derives per-wall-hour awake tables, the `awake_windows` object, and history-sourced M-SLEEP/M-AWAKE/M-DRAIN/M-WL/M-GAUGE/M-SLEEPCUR per §4.3 as amended, with per-channel `insufficient-data` when a block is absent (e.g. no `volt=` ⇒ M-SLEEPCUR/T-HW insufficient-data). Rule **A-SILENCE**: any CSV row, sidecar, or sampler log timestamped in the silent window (t0, t0+172800 s) ⇒ run class OBSERVE (§5.5), verdicts P1–P3 annulled in the JSON. End-window evaluation: P1 from the first successful pull ≥ t0+172800 (realtime ≥ 172800 + S-START-2 clock cross-check with the death-signature distinction), P2 from the +30/+60 grace pulls, death-bracket classification from the H1 tail. `--exp-s1 --legs <boundary-csv>` slices a history artifact into EXP-S1 legs (A1/B/A2) and emits the exp verdict {`sampler_convicted_transient` | `sampler_exonerated` | `sampler_persistent_contamination` | `inconclusive`} with per-leg awake fractions and window-length distributions per the §11.3 decision table. Privacy lint covers history files (tags embed identifiers — MAC/IPv4/SSID patterns). All amended constants cite §11 with the §4/§5 section they supersede. |
| N2 `tests/soak/test_soak_analyze.py` | pytest suite: (1) the run-1 redacted CSV at `docs/validation/q5-soak-samples-run1-2026-12-16.csv` MUST verdict `INVALID_START` + `FAIL-exhaustion` with death window ≈ 04:1x and `no_reset` flagged — this is the regression pin that keeps the analyzer honest against the only real evidence file today; (2) synthetic full PASS fixture (48 h at 60-min cadence, healthy sleep %, two grace samples); (3) synthetic INVALID fixtures (87 %-start; missing grace; clock divergence > 5 min); (4) synthetic storm fixture firing M-DRAIN/T-K1; (5) synthetic gauge fixture producing STALL + CLIFF annotations and T-G1; (6) privacy fixture with a planted MAC/IP ⇒ `REDACT_REQUIRED`; (7) 9-column legacy-shape fixture; (8) synthetic history PASS fixture (48 h at ~6 % awake, end-window pull set, two grace pulls) — asserts P1/P2 from H1+H2 and per-hour M-AWAKE to ±0.1 pt against the fixture's ground truth; (9) synthetic OBSERVE fixture — one planted soak-phase CSV row flips the class via A-SILENCE with P1–P3 annulled; (10) EXP-S1 fixtures ×4 — transient-flip, exonerated, persistent-contamination, and inconclusive leg shapes, each producing its named verdict; (11) history fixture without `volt=` ⇒ M-SLEEPCUR/T-HW `insufficient-data`; (12) privacy-contaminated history fixture ⇒ `REDACT_REQUIRED`. Fixtures live under `tests/soak/fixtures/`. |
| N3 `tests/soak/fixtures/*` | Small synthetic CSVs (≤ 120 rows each) + two sidecar text files; all identifiers fictional-reserved (`SSID: soak-test-net` style, documentation MAC `02:00:00:00:00:01`). **Added 2026-12-18:** synthetic `batterystats --history` text fixtures (≤ 400 lines each: `±running` spans, wake-reason entries, `±wake_lock` tag events — including `event0-<tgid>`-style suffixed tags, with and without `volt=` lines), EXP-S1 leg-boundary CSVs, and a contaminated history fixture for the lint test. |
| N4 `docs/validation/soak-gate-48h.md` | The normative protocol document: §4.1–§4.4 of this spec rewritten operator-facing; the operator checklist (charge-complete evidence, `--charged` capture, unplug, `batterystats reset`, policy check/normalize to 0, header snapshot); start-state table S-START-1..5; logging contract (columns, sidecars, H1/H2 artifacts, privacy-at-capture); classification taxonomy incl. INVALID vs FAIL; cell-care (bounded-damage) and attempts-per-week rule; the withdrawn /proc/uptime claim quoted as a warning; the requirement that a sanitized copy of the sampler script be committed with every run record; sample verdict JSON skeleton (updated: `awake_windows`, `exp_s1`, `tripwires`, run-class enum incl. OBSERVE). **Added 2026-12-18 (§11):** the zero-contact gate procedure (reset on the final charging poll ≤ 5 min pre-unplug; sampler stop; unplug at recorded wall t0; end-window retry protocol q10 min from t0+48h to t0+52h; history-first pull order; grace pulls; death/revive capture-before-100-% rule; bounded-damage cell-care rule replacing the live protective abort); the EXP-S1 procedure (precondition ≥ 80 % charge; on-battery legs A1 2 h / B 2 h with the run-1-cadence sampler as treatment / A2 2 h recovery; single end pull with schema inventory and device `date` readback; the §11.3 decision table as operator-facing dispatch); the OBSERVE/R-INSTR taxonomy with A-SILENCE; and an evidence box quoting the 2026-12-18 awake-window table verbatim, so no future operator reintroduces polling "because nothing looked wrong". |
| N5 `docs/releases/v1.0.6.md` | TEST-build release note, patterned on `docs/releases/v1.0.5.md`: states plainly that v1.0.6 carries the **identical boot/system/logo bytes as v1.0.5** (Forge copies the pin values from `manifests/release-v1.0.5.json` — never retyped from this spec), that soak run 1 failed and why, what v1.0.6 adds (gate protocol + analyzer + redaction), the tripwire table as the only path to firmware change, and the TEST status restated. **Added 2026-12-18:** one added paragraph — the run-2 observation regime is zero-contact per the sampler-awake-cost addendum (§11, EXP-S1 pre-gate experiment), images remain byte-identical, and no other release content changes. |

### Edited files

| Path | Edit (exact) |
|---|---|
| E1 `docs/validation/q5-soak-samples-run1-2026-12-16.csv` | Redact network identifiers in place: SSID value → `home-net`; BSSID → `aa:bb:cc:dd:ee:ff` (documentation placeholder); the device MAC → `02:00:00:00:00:00` placeholder **except** where a row is a D47 *fixture input* (none in this CSV — the D47 fixture lives in `build/test_wifi_mac.py`, which this spec does not change; see §9 risk RK-4). All other bytes (timestamps, voltages, levels, RSSI, cadence) untouched — the row data is evidence. Header comment row not added (CSV consumers rely on the exact header); the redaction is recorded in E6 and N4. |
| E2 `docs/validation/v1.0.5-soak-run1-2026-12-16.json` | Redact the device IP/host identifiers; SSID → role alias; keep every measurement. Add one new member `"v1.0.6_resolution": "spec .specs/bob-v1.0.6-power-soak-spec.md; run classified INVALID_START (72 %) + FAIL-exhaustion; re-run per docs/validation/soak-gate-48h.md"`. No other structural change. |
| E3 `docs/validation/q5-soak-samples.csv` | Same identifier redaction as E1. |
| E4 `docs/validation/v1.0.5-adb-verification-2026-12-16.json` | Redact SSID/IP/hostname/serial-class fields to role aliases; measurements untouched. |
| E5 (is N5) | — |
| E6 `CURRENT-STATUS.md` | Insert a new dated block at the top, before the v1.0.4 paragraph: "v1.0.6 (2026-12-18) is a tooling/gate delta on the unchanged v1.0.5/D47 images (no flash implied): soak run 1 failed (death ~7 h from a 72 % start); the causes are unresolved on whole-session integrals; the controlled 48 h re-run protocol, analyzer, and armed tripwires live in `docs/validation/soak-gate-48h.md` and `.specs/bob-v1.0.6-power-soak-spec.md`. Corrects two records: (a) the /proc/uptime-derived sleep claim remains withdrawn — sleep is batterystats realtime-vs-uptime only; (b) the live `wifi_sleep_policy=2` is a userdata-seeded stale row from the pre-m5 default — the installed T2 SettingsProvider does carry `def_wifi_sleep_policy=0`; resource defaults do not override existing Settings.Global rows. The release remains a TEST build." Replace the stale line-3 statement about the pending "48-hour stability/battery soak" with a pointer to the same gate doc. Leave every other line untouched. |

### Explicitly NOT created

No `patches/kernel/D48-*.patch`, no `build/kernel-d48.series`, no `build/88_*.sh`, no DELTA-NOTES
entry, no manifest changes, no package. §5.4 content exists so that a fired T-K1 is a build step,
not a design exercise — Forge creates those files **only** on Bob's sign-off quoting a fired
tripwire line from Karen's run-2 verdict.

### Build & self-verification (Forge runs, offline)

```
python3 -m pytest tests/soak/test_soak_analyze.py -q      # all pass (incl. history/EXP-S1/OBSERVE pins)
python3 tests/soak/soak_analyze.py --csv docs/validation/q5-soak-samples-run1-2026-12-16.csv \
    --run-id run1-replay --out /tmp/run1-verdict.json      # INVALID_START + FAIL-exhaustion
python3 tests/soak/soak_analyze.py --history tests/soak/fixtures/history-pass.txt \
    --run-id hist-fixture --out /tmp/h1.json               # PASS, ~6% awake, tripwires clear
python3 tests/soak/soak_analyze.py --exp-s1 \
    --legs tests/soak/fixtures/exp-s1-legs.csv \
    --history tests/soak/fixtures/history-exp-flip.txt \
    --out /tmp/exp.json                                    # sampler_convicted_transient
grep -RInE '([0-9a-f]{2}:){5}[0-9a-f]{2}|192\.168\.' docs/validation/  # only the documented
                                                          # placeholder/alias forms may remain
                                                          # (CSV, sidecars, AND history .txt
                                                          #  artifacts — same lint scope)
```

Analyzer output on run 1 must reproduce: 14 online rows, first 7 byte-identical (level,voltage)
STALL annotation, CLIFF annotation on the 63→40 transition, OFFLINE run starting 04:29:48,
estimated death within the 04:10–04:25 window class, and the start-validity INVALID_START flag —
all asserted in N2 test 1.

---

## 7. Validation specification (Karen baseline — expand freely)

### 7.1 Offline gates (pre-anything; Forge runs, Karen replays)

| Gate | Pass condition |
|---|---|
| G-B1 | N2 pytest suite fully green, including the run-1 replay pin |
| G-B2 | Analyzer verdict on the redacted run-1 evidence reproduces §6's required findings, byte-stable across repeat runs |
| G-B3 | Privacy: identifier-token grep over `docs/validation/` (E1–E4) shows only placeholder/alias forms; the analyzer's privacy lint independently flags a contaminated fixture (N2 test 6) |
| G-B4 | N4 protocol document reviewed against §4: every S-START row, column, tolerance, and classification present and identical in value to this spec |
| G-B5 | `docs/releases/v1.0.6.md` states image identity with v1.0.5 and carries the pins copied from `manifests/release-v1.0.5.json`; TEST status explicit; no new artifact hashes invented |
| G-B6 | `CURRENT-STATUS.md` E6 edit present; all prior content intact (diff shows exactly one block insertion + one line rewrite) |
| G-B7 *(added 2026-12-18)* | History + EXP-S1 pins: analyzer on the synthetic history fixtures reproduces per-leg and whole-run awake fractions to ±0.1 pt against fixture ground truth; each EXP-S1 fixture verdict matches its label; the OBSERVE fixture is classified by A-SILENCE with no human input; the `volt=`-absent fixture yields `insufficient-data` on M-SLEEPCUR/T-HW and nothing else degrades |

### 7.2 Run-2 execution gates (device-side protocol; operator performs; Karen reviews artifacts)

| Gate | Pass condition |
|---|---|
| V-START | Run header contains every S-START-1..5 artifact: `--charged` capture, reset timestamp (reset ≤ 5 min pre-unplug, on the final charging poll), policy=0 readback, Wi-Fi/BT/zram/modem/ADB states, sampler script copy (sanitized), fixed observation-profile declaration (zero-contact), sampler-stopped evidence (last charging-phase row ≤ t0; header records unplug wall t0) — the pre-amendment "fixed cadence declaration" is superseded, §11 |
| V-RUN *(rewritten 2026-12-18)* | (i) Charging-phase rows are complete through the S-START-1 charge-complete evidence; (ii) **A-SILENCE:** zero CSV rows / sidecars / sampler logs timestamped in (t0, t0+172800) — any row ⇒ OBSERVE, not FAIL; (iii) H1 integrity: timestamps monotonic, `±running` balanced, spans t0 → first end pull, gaps > 60 min flagged with cause; (iv) privacy lint clean across CSV, sidecars, H1, H2 |
| V-END *(rewritten 2026-12-18)* | End-window protocol evidence committed (attempt log, first-success wall time, history-first pull order, grace pulls at +30/+60); P1, P2, P3 evaluated by the analyzer from artifacts only (no hand-computed overrides); verdict JSON committed as `docs/validation/v1.0.6-soak-run2-<date>-verdict.json` with the CSV, sidecars, H1, and H2 |
| V-EXP *(added 2026-12-18)* | EXP-S1 record committed (leg boundaries incl. device `date` skew check, leg-B sampler rows, end history pull, schema inventory); Karen reproduces the exp verdict from artifacts; the §11.3 dispatch row for the obtained verdict is followed — exoneration makes (b)-class cadence eligible for run 3 ONLY, never retroactively for run 2 |
| V-TRIP | The verdict's `tripwires` object is copied into Karen's report verbatim; for each `fired`, the corresponding §5.1 response is queued and nothing else is; for each `insufficient-data`, the missing channel is named and the sampler contract extended for run 3 |
| V-CLASS | Any FAIL carries the exhaustion/stability/INVALID classification with its evidence rows; no bare "failed" verdicts |

### 7.3 Edge and failure cases Karen must include

- End-window host failure (host reboot/network loss during the retry window) ⇒ attempts resume
  on host recovery; only the t0+52h exhaustion of retries triggers the death procedure. There
  are no soak-phase contacts to lose (R-INSTR) — the pre-amendment sampler-host case is retired.
- Device asleep at exactly 48h00m ⇒ expected and harmless: the retry protocol reaches it at its
  next natural wake (healthy-idle model: typically ≤ ~10 min; P(no wake within 60 min) ≈
  1.5×10⁻⁵ under the pre-sampler baseline); P1 reads realtime from the successful pull
  regardless of which attempt succeeded.
- Any contact with the device inside the silent window (operator habit, forgotten cron job,
  router tool) ⇒ run classified **OBSERVE** (R-INSTR, A-SILENCE); evidence kept; no PASS/FAIL;
  two consecutive ⇒ escalate to Bob as an instrument/process defect (§5.5).
- EXP-S1 verdict dispatch (§11.3): transient-conviction ⇒ proceed to the gate as designed;
  exoneration ⇒ the gate STILL runs zero-contact — (b)-class cadence becomes eligible for run 3
  only; persistent contamination ⇒ any adb contact is evidence-destroying on this unit — Bob
  spec is required before any further instrumentation; inconclusive ⇒ repeat EXP-S1 once at
  3 h/leg, then treat as convicted.
- Device died mid-soak and sat unreachable ⇒ the retry window exhausts ⇒ death procedure;
  history pulled before level 100 % on revival (charge-full auto-reset guard); classification
  from the H1 tail. Death-discovery latency (up to ~52 h) is the accepted price of an
  uncontaminated gate (RK-11).
- Device auto-off in the final hour ⇒ FAIL (exhaustion) — P2 grace exists precisely so a
  borderline PASS cannot be argued.
- Gauge reports 100 % for > 6 h into the soak (implausible hold, read from H1/end pulls) ⇒
  STALL-class annotation and
  T-G1 evaluation; the PASS/FAIL itself is unaffected (survival gate).
- Owner interaction with the device mid-run (screen on, cable, keys) ⇒ run ends, classified
  INVALID_QUIESCE; start again per S-START.
- Two consecutive FAIL-exhaustion runs with M-SLEEP ≥ 85 % and no tripwire fired ⇒ escalate to
  Bob: the armed designs did not aim at the defect; new evidence channels (e.g., expdb, PM sleep
  statistics) get spec'd before any third attempt.

### 7.4 Acceptance criteria (v1.0.6)

1. G-B1..G-B6 pass (plus G-B7 for the history/EXP-S1 channels, added 2026-12-18).
2. EXP-S1 and run 2 executed under N4 (as amended, §11) with V-EXP/V-START/V-RUN/V-END evidence
   committed and privacy-clean.
3. The release decision follows the verdict: P1–P3 PASS **and** no unresolved FAIL class ⇒ the
   v1.0.5-image line (now also "v1.0.6") may leave TEST status on the soak criterion; any FAIL ⇒
   exactly one armed §5.1 response is authorized, or §7.3's escalation. Release stays TEST until
   then, and the second-network/rejoin gate from m8 (G10, unaffected by this spec) remains open
   and scheduled *outside* any soak window.

---

## 8. What must NOT be changed, and why (Q4, normative)

1. **D43–D47 kernel chain — no reopens, no "improvements".** Each delta has its own revert
   criteria; none are met. D46's numbers are internally consistent (§2.4); D45's mechanism is
   gate-asserted in-tree and the fresh-boot interrupt control is flat; D47 is unrelated to drain.
   Touching the chain contaminates run-2 attribution.
2. **The evdev input core.** W2/D48 stays armed-not-executed until T-K1; its blast radius
   (touch, accdet, tpd-kpd; I1/I9/I10) is exactly the m5 §2 rejection, unchanged by run 1.
3. **Fuel-gauge tables, the MTK battery driver, and the batterystats pipeline.** The gauge is a
   witness in an open investigation; calibrating it now (Option D) destroys evidence and risks a
   flattering lie (§5.2). OQ-3 runs only under T-G1 on measured data.
4. **The m5 T2 SettingsProvider APK and the Settings.Global row by firmware.** The APK already
   ships the intended default; the live `2` is a stale seeded row (§2.5-2) normalized by one
   documented operator step, not by init-service DB writes (Option E rejection).
5. **Rejoin helper, zram, modem lockdown.** The rejoin script's 20 s poll and all rate bounds are
   contract-protected (m7 V1–V5) and sleep-safe (plain `sleep` does not wake suspend); zram and
   modem states are the v1.0.5 product baseline **and** the soak subject — no A/B toggling inside
   a gate run; attribution reruns use the documented zram kill-switch after a FAIL, and the modem
   lockdown is not reverted under any circumstance (it is a shipped safety posture).
6. **The observation profile mid-run** (amended 2026-12-18 — was "sampler cadence or column
   contract mid-run"). Zero host-initiated contact from unplug to the end window is itself the
   instrument contract (R-INSTR); any contact forks the dataset and reclassifies the run OBSERVE
   (§5.5). The profile is fixed at S-START-4 as amended (§11.4); the CSV v2 column contract
   stands for the phases that still have rows (charging, end window, grace).
7. **Any metric derived from /proc/uptime.** Banned from tooling and documents (ADR-v106-C); the
   CSV uptime column is a heartbeat/presence signal only.
8. **Second-network / rejoin testing inside the soak window.** G10 remains required (inherited
   m8 gate) but runs in its own session; run 1's counter contamination by a recovery session in
   the preceding window is precisely what this rule prevents.
9. **No new device-side logging daemon in the image.** The §4.2 sampler+sidecar contract reaches
   every signal this investigation needs; an always-on logger would change the system under test.
10. **Release infrastructure.** No tag, no public asset, no package — v1.0.6 adds no flashable
    artifact; `build/` packaging/delta scripts are untouched this milestone.

---

## 9. Risks and open items

| # | Risk | Mitigation / note |
|---|---|---|
| RK-1 | Run 2 fails the same way and we've spent days to learn "awake fraction too high" | The tripwire framework guarantees the failure *produces the next spec's evidence* (slope/intercept + wakelock deltas + current ledger) — the cost is bounded and the failure is productive either way |
| RK-2 | The 15 mA / 60 s·h⁻¹ / 600 wakes·h⁻¹ thresholds are misfitted to this hardware | Thresholds derive from the m5 V1 budgets and the run-1 integrals (§2.4); each is re-tunable by Bob-only amendment with recorded evidence — they are gates on *action*, not on truth |
| RK-3 | Cell wear from repeated full discharges skews capacity and risks the unit | Protective abort (§4.3), ≤ 2 gate attempts/week, calibration cycle only after the gate |
| RK-4 | Git history retains pre-redaction identifiers, and one D47 host-test fixture (`build/test_wifi_mac.py`) intentionally embeds a unit-identifying CID/MAC pair | In-place redaction now (E1–E4) + capture-time lint going forward; history rewrite and the D47 fixture's privacy tradeoff are recorded here as the owner's explicit future decision — not silently done in this milestone |
| RK-5 | `BatteryAverageCurrent` semantics (sign/units/refresh rate) on this kernel are unverified at spec time | Logged verbatim as raw counts and used for *relative* regression only; the voltage-slope channel cross-checks; units are annotated in N4 as provisional pending the run-2 ledger |
| RK-6 | The eventN equal-count riddle may be pure collection-side aggregation (suffix stripping) | The analyzer computes per-interval deltas from /proc/wakelocks sidecars (unstripped names), sidestepping the batterystats rollup entirely where permitted |
| RK-7 | A D48 need might surface for a *different* input device than event0 | ADR-v106-B's generic bound covers all input devices by construction — this is why the bound, not another per-driver patch, is the armed response |
| RK-8 | 48 h from 100 % may simply be beyond this unit's degraded cell | T-G1 + the calibration cycle quantify it; the product decision then moves to the owner with numbers (hours-of-idle budget), not folklore |
| RK-9 *(2026-12-18)* | History on this 5.x/MTK build may not record `volt=` or per-tag `±wake_lock` events at usable granularity, starving M-SLEEPCUR/T-HW (and weakening M-WL) | EXP-S1's end pull includes a schema inventory *before* the gate commits to channels; insufficiency ⇒ `insufficient-data` → V-TRIP → §11.3's armed run-3 fallback (dedicated short pull-pair windows outside any gate; in-gate cadence polling stays rejected) |
| RK-10 *(2026-12-18)* | The 256 KB history ring overflows mid-gate, silently dropping the oldest intervals | Measured 21 KB per 36 h ⇒ a reset-anchored 48 h soak uses ≈ 28 KB (≈ 11 %, §11.1); the analyzer asserts H1 monotonic continuity from t0 and reports truncation; a truncated H1 still yields whole-run totals via H2, so the run stays evaluable with degraded per-interval detail |
| RK-11 *(2026-12-18)* | A mid-run death is discovered only at the end window, up to ~52 h later: the cell sits depleted and diagnostics wait | Accepted as the price of an uncontaminated gate; bounded by the hardware cutoff + ≤ 2 attempts/week + P3; the death/revive capture-before-100-% rule preserves the evidence; no contact-based alternative survives the §11.1 findings |
| RK-12 *(2026-12-18)* | An EXP-S1 exoneration pressures the schedule into re-adding polling to run 2 mid-flight | Dispatch is pre-registered (§11.3/V-EXP): exoneration makes (b)-class cadence eligible for run 3 ONLY; §8-6 forbids mid-run profile changes; this row is the paper trail |

---

## 10. ADR index

- **ADR-v106-A** — §3: v1.0.6 is a measurement release on unchanged images; tripwires arm all
  firmware responses. Alternatives rejected: B (blind D48), C (WOWLAN now), D (gauge transplant
  now), E (settings-via-service).
- **ADR-v106-B** — §3/§5.4: input-class storms, if proven, are answered by the bounded generic
  evdev timeout (D48/W2), not per-driver patches.
- **ADR-v106-C** — §4.1/§8.7: batterystats realtime-vs-uptime is the only sleep/duration truth;
  /proc/uptime banned.
- **ADR-v106-D** — §4.2/§6 (E1–E4)/§9 RK-4: redact at capture, lint at analysis, remediate tracked
  history in place, leave history-rewrite and the D47 fixture to an explicit owner decision.
- **ADR-v106-F** — §11.9 (2026-12-18): run-2 observation is **zero-contact** — no host→device
  traffic from unplug to the end window (R-INSTR/OBSERVE, A-SILENCE); the batterystats history
  ring is the recorder (H1/H2); EXP-S1 is the pre-registered instrument-effect experiment;
  (b)-class cadence polling armed as a run-3-only fallback behind EXP-S1 exoneration.
  Alternatives rejected for the gate: in-gate long-cadence polling (measured 10–30 min tails
  break the ≤ 11 % awake budget at any cadence ≤ 4 h), the run-1 regime (convicted),
  device-side daemon (changes the system under test), ping/ARP liveness monitoring (itself an
  uncharacterized wake channel), routine mid-run reads (restart-the-sampler ambiguity).
- **ADR-v106-G** *(amendment-log row, added 2026-12-20, v1.0.7)* — the H2 awake convention is
  corrected to **uptime = awake** in this spec (§4.2 storage text + §4.3 M-SLEEP row above);
  run 2 (52 h 20 m, 0.73 % awake, radio auto-off at +18 m 21 s, revival at 2 %) exposed the
  inverted wording and the sampler's `ms`→minutes parsing defect. Normative design, decision
  records and the radio-down gate amendment (§9.4–§9.6 of the gate doc) live in
  `.specs/bob-v1.0.7-run2-tooling-spec.md`; no other section of this spec is changed by it.

---

*(End of spec §§0–10 — Final Review Checklist: owner questions Q1–Q4 answered §0/§4/§8 with full
reasoning §2/§3 ✓; all six mandated caveats resolved individually (§2.5) ✓; existing
functionality preserved by construction — zero firmware deltas (R5) ✓; alternatives evaluated
with tradeoffs (§3, five options) ✓; kernel-delta conventions followed for the armed
contingency only — series/wrapper/DELTA-NOTES/host-test/gates all named (§5.4, C2) ✓;
observability: the soak gate IS the observability design (§4.2–§4.4) ✓; risks §9 ✓; Forge
guidance exact-file-level (§6, with NOT-created list) ✓; Karen baseline with edge cases (§7) ✓;
release stays TEST until the hardware soak passes (R8) ✓. **Amended 2026-12-18 by §11 below;
where §11 conflicts with §§0–10, §11 governs** — affected rows are patched in place and cite §11.)*

---

## 11. Addendum 2026-12-18 — sampler awake cost (Hera addendum; normative)

Evidence source: `.specs/hermes-brief-v1.0.6-soak-watcher-addendum.md` (Hera, 2026-12-18),
which reports a `dumpsys batterystats --history` reconstruction of the installed device
(session reset 2026-12-15 17:15:40, history read 2026-12-18 ~08:00). This addendum
**supersedes** §2.5 caveat 4's sampler-cost estimate, §4.1 S-START-4's two-phase cadence, and
the small-poll-tail assumption inside §4.3 M-SAMPLER, and it **adds** the instrument-
invalidation path absent from §5. All affected §§0–10 lines have been patched in place; this
section carries the full reasoning.

### 11.1 New evidence — what the history says

| Period | Awake fraction | Wake-window shape |
|---|---|---|
| Idle, Dec 15 17:15 → Dec 16 19:42 (no sampler) | 5.8 % (93 of 1586 min) | 292 short blips (~19 s mean; mean spacing ≈ 5.4 min) |
| Owner-active, Dec 16 19:42 → 21:15 | 22.6 % (21 of 93 min) | 15 windows |
| Sampler running, 21:15 → 00:42 | 57.7 % (119 of 207 min) | 11 long windows, 10–30 min each |
| Cliff, 00:42 → 04:17 | 57.8 % (124 of 215 min) | 85 short windows ~0.7 min, ~1 % drop per cycle |

- At 9 of 14 run-1 sample instants the device was inside an awake window.
- Only 5 of 97 post-sampler wake windows began within 60 s of a sample (median 8.6 min from the
  nearest sample): **the poll does not trigger each wake — ordinary wakes (TIME_TICK,
  NetworkStats, `stats=0:"write"`) start the windows; they then stay open 10–30 min instead of
  resuspending.** The sampler's effect (if causal) is a persistent regime flip, not a per-poll
  wake tail. Correlation is strong but the mechanism (adbd-side state, WLAN path disturbance,
  something else that changed at 21:15) is unproven — which is exactly what EXP-S1 (§11.3)
  exists to settle.
- Run-1 sampler profile: `adb connect` + 3 `adb shell` calls every ~31 min.
- Hera's caveat stands and is adopted: awake fraction alone does not explain the cliff
  (≈58 % awake cost 0.6 pt/h before 00:42, ≈48 pt/h during 03:01–04:16). A second factor —
  the gauge-mapping story of §2.2 / §4.4 — still requires the interval ledger, now sourced
  from the history artifact (§11.4).
- History capacity check: 36 h of history = 21 KB of the 256 KB ring ⇒ a 48 h soak,
  reset-anchored at pre-unplug, uses ≈ 28 KB (≈ 11 % of the ring). Zero-poll recording fits
  with ~8× margin; the analyzer asserts continuity anyway (RK-10).

### 11.2 What is invalidated or withdrawn

1. **§2.5 caveat 4's estimate — WITHDRAWN.** "≤ 20 s poll tails", "60-min cadence costs
   ≤ ~0.6 % capacity-equivalent": no support. Observed post-poll awake windows were
   10–30 min; at 60-min cadence that projects to 20–50 % awake — the instrument alone would
   spend the entire ≤ 11 % awake budget (§2.3) up to ~4× over. Even a 2 h cadence spends up to
   25 %. **No in-gate adb cadence is compatible with the budget now that tails are measured,
   not assumed.** §2.5-4 and §4.3 M-SAMPLER are patched accordingly.
2. **S-START-4's two-phase 30/60-min cadence** — replaced (§11.4) by the zero-contact profile.
3. **The framework's missing path** — the §5 tripwire set had no answer to "the instrument
   itself invalidates the run". Added as **R-INSTR / run class OBSERVE** (§5.5, analyzer rule
   A-SILENCE).
4. Not invalidated, but channel-changed: M-SLEEP/M-DRAIN/M-WL/M-SLEEPCUR derivations, the
   §4.4 slope/intercept inputs, and the T-K1/T-W1/T-HW/T-G1 evidence channels — all re-sourced
   from the history artifact (H1) instead of soak-phase CSV rows, because there are no longer
   soak-phase contacts (§11.4/§11.5).
5. Not changed: §2.1–§2.4 analysis, ADR-v106-A..E, the D48/W4/OQ-3 armed designs, the ≤ 11 %
   budget, the PASS/FAIL philosophy (survival gate; gauge annotative), the protective posture
   of §8 (§8-6 reworded to the new profile).

### 11.3 Run-2 observation design — the (a)/(b)/(c) decision

**Decision: adopt (a) as the gate. Promote (c) to a pre-registered pre-gate experiment
(EXP-S1). Retain (b) only as an armed, re-shaped run-3 fallback — never inside a gate run.**

- **(a) zero-contact gate — CHOSEN.** From unplug to the end window: no adb, no ping/ARP
  probes, no network stimulus addressed to the device. The device's own batterystats history
  ring is the recorder (capacity verified, §11.1), read once first on the first successful
  end-window pull. Every signal §4 needs survives: awake/asleep intervals and wake reasons are
  *finer* in history than in the old 60-min CSV pairs; wakelock tags are un-stripped there
  (this also discharges RK-6 positively); level/discharge steps and (schema permitting) the
  `volt=` trace feed M-DRAIN/M-GAUGE/M-SLEEPCUR. The one real sacrifice is mid-run visibility
  (protective abort) — replaced by bounded-damage rules (§4.3 as amended: hardware cutoff +
  ≤ 2 attempts/week + P3).
- **(c) — EXP-S1 "sampler-effect characterization" — CHOSEN as the pre-gate experiment**
  (this is the promised "measured, not assumed" discharge of caveat C-4, §2.5-4). Three legs
  on battery, screen off, quiescent, no batterystats reset (legs are sliced by wall-clock
  boundaries from the single end pull):
  A1: 2 h, sampler job disabled. B: 2 h, the existing sampler at the run-1 cadence (~31 min;
  the treatment we must explain). A2: 2 h recovery, sampler disabled again.
  One end pull captures `--history` **plus a schema inventory** (does history on this build
  record `volt=`, per-tag `±wake_lock`, wake reasons? — decides RK-9 before the gate commits
  to channels) plus a device `date` readback to bound host/device clock skew for leg slicing.
  Pre-registered verdicts from per-leg awake fractions and window-length distributions:
  | EXP-S1 outcome | Bands (A1 is baseline) | Dispatch |
  |---|---|---|
  | `sampler_convicted_transient` | B ≥ 3× A1 awake (run-1 showed ≈ 10×) and A2 ≤ A1 + 5 pt | Zero-poll gate vindicated; mechanism note to §9; proceed to the 48 h gate |
  | `sampler_exonerated` | B ≤ A1 + 5 pt | Something else flipped at 21:15 in run 1 — new hypothesis required, but **run 2 still runs zero-contact** (the profile is fixed; §8-6) |
  | `sampler_persistent_contamination` | B ≥ 3× A1 and A2 > A1 + 5 pt | Any adb contact is evidence-destroying on this unit; the run-3 fallback below is VOID; Bob spec required before any further instrumentation |
  | `inconclusive` | otherwise | Repeat EXP-S1 once at 3 h/leg; still inconclusive ⇒ treat as convicted |
  EXP-S1 costs ≈ 6 h wall and 2–4 % cell — bounded, reversible, and it permanently converts
  "the sampler *appears to*" into a number.
- **(b) — long-cadence in-gate polling — REJECTED for the gate**, retained in re-shaped armed
  form for run 3: even at 4 h cadence the measured tail envelope (≤ 30 min) eats up to 12–25 %
  of the awake budget *and* the unknown persistent mechanism (§11.1) could flip the whole run.
  Armed fallback (exercised only if a channel starves): **short dedicated pull-pair windows
  outside any gate** (2 h on battery, pull at both ends, asleep-interval current from the
  volt-slope between them, contact tails quarantined) +, if EXP-S1 exonerated, cadence polling
  with a per-interval M-AWAKE gate becomes eligible **for run 3 only** — dispatch is
  pre-registered here so exoneration cannot pressure run 2 mid-flight (RK-12).

### 11.4 Protocol changes (patched into §4 in place; summary)

| Item | Before | Now (normative) |
|---|---|---|
| S-START-2 | `batterystats reset` on the first discharging sample, after unplug | Reset issued on the **final charging-phase poll, ≤ 5 min before unplug** (no adb after unplug). t0 = unplug wall time; soak clock = on-battery realtime at end-window pulls; cross-check `\|wallΔ − realtime\| ≤ 5 min` for continuous runs (death signature ⇒ FAIL-exhaustion; other divergence ⇒ INVALID-CLOCK) |
| S-START-4 | 30/60-min two-phase cadence | **Zero-contact soak.** Charging phase sampled freely (harmless there); sampler stopped before unplug; end window = one attempt per 10 min from t0+172800 until first success, latest t0+52h; **first command of the first successful pull is the history capture**; grace pulls at first-success +30/+60 min |
| S-START-5 | Physical quiescence | Quiescence **and radio silence** (R-INSTR) — soak phase has zero CSV rows by design; any row ⇒ A-SILENCE ⇒ OBSERVE |
| Soak record | Per-interval CSV + sidecars | Artifact **H1** = `batterystats --history` (first pull), **H2** = full batterystats header on the same pull (realtime/uptime totals, discharge-step table; cross-checks H1); sidecars exist on charging/end pulls only |
| P1 | Online with realtime ≥ 172800 at the last scheduled sample | First successful end-window pull at wall ≥ t0+172800 reading realtime ≥ 172800 (a device asleep at 48h00m is expected; retry reaches it at its next natural wake — healthy model: typically ≤ ~10 min) |
| P2 | Two grace samples at +30/+60 | Two successful pulls at first-success +30/+60 with realtime advancing |
| Protective abort | Live voltage/level triggers | Not possible under silence ⇒ bounded-damage rules (hardware cutoff, ≤ 2 attempts/week, P3 health check, operator-sense INVALID-ABORT) |
| Death handling | OFFLINE-row classification | Unreachable through t0+52h ⇒ death procedure → **capture history before level 100 % on revive** (charge-full auto-reset guard) → classify from history tail |
| M-SLEEP / M-AWAKE | Δuptime/Δrealtime pairs / — | M-SLEEP from H1 `±running` per wall-hour + H2 cross-check; **M-AWAKE added**: per-hour awake fraction + `awake_windows` object (count, length distribution, wake-reason histogram), WARN > 11 % cumulative, annotative |
| M-DRAIN / M-GAUGE | CSV Δlevel/Δvoltage per interval | From H1 discharge steps + `volt=` trace (thresholds restated in §4.3) |
| M-WL / M-SLEEPCUR | Sidecar deltas / sysfs current on slept intervals | M-WL from H1 `±wake_lock` tag events + pre/post header `/proc/interrupts`/drop-counter deltas; M-SLEEPCUR primary = volt-slope back-out over history-verified asleep intervals (sysfs current unreadable during soak silence) |
| M-SAMPLER | Poll-tail estimate | Zero during soak by construction; the withdrawn estimate is replaced by EXP-S1's measured leg effects in the run record |

### 11.5 Tripwire channel changes (patched into §5 in place; summary)

T-K1 thresholds unchanged; evidence = H1 `±wake_lock` tag reconstruction (un-stripped
`eventN-<tgid>` names) + pre/post-header drop-counter and `/proc/interrupts` deltas (whole-run
quiescence makes whole-run deltas per-interval-meaningful). T-W1 likewise from H1 tags. T-HW
primary = M-SLEEPCUR volt-slope; `insufficient-data` (volt trace absent/coarse —RK-9) routes
through V-TRIP to the §11.3 run-3 fallback. T-G1 reads CLIFF flags from history-derived
M-GAUGE; calibration cycle unchanged. New §5.5 (R-INSTR/OBSERVE) supplies the missing
instrument-invalidation path; §5.3's non-response rule cannot fire on an OBSERVE run (no PASS
exists); two consecutive OBSERVE runs escalate to Bob as a process defect.

### 11.6 Forge / Karen deltas (patched into §6/§7 in place; summary)

- N1 analyzer: `--history` parser + per-hour awake tables + `awake_windows` + history-derived
  metrics; rule **A-SILENCE (⇒ OBSERVE)**; end-window P1/P2 with the S-START-2 cross-check;
  death-bracket classification; `--exp-s1` leg-slicing mode emitting the EXP-S1 verdict;
  privacy lint extended to history text (tags embed identifiers).
- N2/N3: history fixtures, OBSERVE fixture, EXP-S1 four-outcome fixtures, `volt=`-absent
  fixture, contaminated-history fixture. N4: zero-contact gate procedure + EXP-S1 procedure +
  OBSERVE taxonomy + the 2026-12-18 table quoted verbatim as the standing warning. N5: one
  added paragraph. E1–E6 unchanged.
- Karen: new G-B7 (history/EXP-S1 pins); V-RUN rewritten around A-SILENCE + H1 integrity;
  V-END rewritten around the end-window protocol; new V-EXP; §7.3 edge cases re-pointed
  (asleep-at-48h is normal; OBSERVE trigger; EXP-S1 dispatch; death-discovery latency);
  §7.4 gains EXP-S1.

### 11.7 Live state and sequencing (2026-12-18)

- The paused run-2 sampler (**job 4a9f74644d37**, 30-min cadence, 9 columns as run-1 era) is
  the convicted regime. **It must not resume as soak instrumentation.** Its only remaining
  sanctioned use is as the EXP-S1 leg-B treatment; after leg B it is stopped permanently. The
  script itself (9-column output) remains the sanctioned producer for charging-phase and
  end-window rows and is committed, sanitized, with each run record (unchanged contract).
- Device is charging at ~16 % (3778 mV, status 2 at 07:53). Sequence: charge toward full →
  Forge lands N1–N5 (amended) + E1–E6 → Karen replays G-B1..G-B7 → EXP-S1 (needs ≥ 80 % at
  start; ~6 h) → recharge to S-START-1 evidence → reset on the final charging poll, sampler
  stopped → unplug (t0) → 48 h of silence → end window → verdict. Earliest gate verdict ≈
  3.5 days after Forge lands. No device-side change at any step (§8-9 stands).

### 11.8 What v1.0.6 must still ship (reconfirmed; tooling + docs only, images identical)

1. Byte-identical v1.0.5/D47 boot/system/logo images — nothing to flash; the TEST status
   stands until the gate (as amended) passes.
2. N1 analyzer + N2 tests + N3 fixtures — now including the history channel, A-SILENCE/OBSERVE,
   and EXP-S1 evaluation specified in §6/§11.6; the run-1 replay pin is untouched by this
   amendment (run-1 evidence files are CSV-era and still verdict `INVALID_START` +
   `FAIL-exhaustion`).
3. N4 normative gate document — zero-contact profile + EXP-S1 + OBSERVE taxonomy.
4. N5 release note + E1–E4 in-place redactions + E6 CURRENT-STATUS block — unchanged in scope.
5. The §5.4 D48 armed contingency remains armed-not-implemented; the NOT-created list of §6 is
   unchanged: no D48 patch/series/wrapper, no manifest/package changes, no new device-side
   logging daemon.
6. On execution: run-2 record (H1/H2, charging CSV, end-window rows, header, sanitized sampler
   copy, verdict JSON) + EXP-S1 record under `docs/validation/`, privacy-clean.

### 11.9 ADR-v106-F — observation strategy: zero-contact gate + pre-registered instrument experiment

- **Problem:** the run-1-era sampler is measurably correlated with a 5.8 % → 57.7 % awake
  flip (10–30 min windows); the old design priced the instrument at ≤ 0.6 % capacity. An
  instrument that spends 2–4× the awake budget invalidates the gate it serves.
- **Decision:** run-2 gate = zero host-initiated contact from unplug to end window (R-INSTR,
  OBSERVE class, A-SILENCE enforcement); batterystats history ring H1 + header H2 as the
  recorder; EXP-S1 as the pre-registered controlled measurement of the instrument's effect;
  cadence polling eligible at most for run 3, behind EXP-S1 exoneration, outside gate runs.
- **Alternatives considered:** in-gate long-cadence polling (reject: measured tails break the
  budget at any cadence ≤ 4 h; the persistent-flip mechanism is unresolved); status-quo 30/60
  (convicted); device-side logging daemon (reject: §8-9 — changes the system under test and the
  images must stay identical); ping/ARP liveness monitor (reject: AP buffering + DTIM delivery
  is itself an uncharacterized wake channel — exactly the defect class being excised);
  mid-run single read (reject as routine contact: under the persistent-mechanism hypothesis it
  is indistinguishable from restarting the sampler; allowed only as operator-sense emergency
  abort ⇒ INVALID-ABORT).
- **Advantages:** the gate measures the device, not the device-plus-instrument; H1 gives
  *better* channels than the deleted CSV rows (fine-grained ±running, wake reasons, un-stripped
  wakelock tags); C-4 is discharged with measured leg numbers; the missing §5 path exists;
  future instrumentation gets a standing health-check (EXP-S1 pattern).
- **Disadvantages / tradeoffs accepted:** no mid-run telemetry ⇒ protective abort replaced by
  bounded-damage rules; death discovery deferred up to ~52 h (RK-11); sysfs-current channel
  unreadable during soak ⇒ T-HW depends on the `volt=` trace, with an `insufficient-data`
  route if the trace is absent (RK-9); EXP-S1 adds ~6 h + one recharge to the schedule.
- **Rationale:** the same discipline as ADR-v106-A — do not let measurement machinery rewrite
  the quantity being measured; and the ring-capacity arithmetic (§11.1) shows the zero-contact
  design is not merely safe but cheap.
- **Consequences:** §2.5-4, §4.1–§4.4, §5.1/§5.3/§5.5, §6, §7, §8-6, §9 patched; ADR index
  updated; N1/N2/N3/N4 scope extended (history parser, EXP-S1 mode, fixtures).
- **Revisit criteria:** EXP-S1 exoneration re-opens (b) for run 3 only; RK-9/RK-10 trigger on
  schema/ring insufficiency; any new evidence that a *non-contact* factor flipped at 21:15 in
  run 1 re-opens the mechanism question (not the gate design).
- **Dependencies:** none new — analyzer remains Python 3 stdlib; the history artifact is an
  adb `dumpsys` text capture like every existing sidecar.
