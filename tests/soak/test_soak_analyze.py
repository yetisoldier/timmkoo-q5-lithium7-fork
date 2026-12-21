"""End-to-end tests for the soak analyzer CLI against the C1 fixtures.

Each test runs the real CLI in a subprocess and asserts on the emitted verdict
JSON.  The fixtures and their ground truth live under ``tests/soak/fixtures``
(see its README); this suite pins that documented behaviour without modifying
the analyzer or the fixtures.

Paths are resolved from this file, not the working directory, so the suite
passes from the repo root or from anywhere else.  The only writes are into
``tmp_path``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
ANALYZER = HERE / "soak_analyze.py"
REPO_ROOT = HERE.parent.parent
RUN1_CSV = REPO_ROOT / "docs" / "validation" / "q5-soak-samples-run1-2026-12-16.csv"

# Unit-level pins import the analyzer module directly (shared grammar owner of
# the v1.0.7 duration/H2 repair, spec 12); the CLI subprocess helper below
# stays the e2e channel.
sys.path.insert(0, str(HERE))
import soak_analyze  # noqa: E402  (after the sys.path shim above)

# ISO timestamps in the analyzer output always carry the fixture's UTC offset.
ISO_FMT = "%Y-%m-%dT%H:%M:%S%z"


def _run_cli(*args: object, out: Path | None = None) -> tuple[
        subprocess.CompletedProcess[str], dict]:
    """Run the analyzer with ``args``; return its process and parsed verdict.

    The verdict is read from ``out`` when a file was requested (needed by the
    byte-identity test) and from stdout otherwise.  A REDACT_REQUIRED run still
    writes JSON before exiting 2, so the payload is available for those tests.
    """
    command = [sys.executable, str(ANALYZER), *(str(arg) for arg in args)]
    if out is not None:
        command.extend(["--out", str(out)])
    process = subprocess.run(command, capture_output=True, text=True, check=False)
    raw = out.read_text(encoding="utf-8") if out is not None and out.exists() else process.stdout
    payload = json.loads(raw) if raw.strip() else {}
    return process, payload


def _analyze(*args: object) -> dict:
    """Run a successful (exit 0) analysis and return its verdict JSON."""
    process, payload = _run_cli(*args)
    assert process.returncode == 0, process.stderr
    return payload


def test_run1_replay_pin() -> None:
    """Replay the real run-1 CSV and pin the documented death-bracket verdict."""
    verdict = _analyze("--csv", RUN1_CSV, "--run-id", "q5-soak-run1")

    assert verdict["run_class"] == "INVALID_START"
    assert "FAIL-exhaustion" in verdict["run_classes"]
    assert verdict["start"]["no_reset"] is True

    artifact = verdict["artifact"]
    assert artifact["rows"] == 41
    assert (artifact["rows_online"], artifact["rows_offline"],
            artifact["rows_bad"]) == (14, 27, 0)

    annotations = verdict["annotations"]
    stalls = annotations["stall_plateaus"]
    assert any(plateau["n_samples"] == 7 for plateau in stalls), stalls

    cliffs = annotations["cliff_events"]
    assert any((cliff["level_from"], cliff["level_to"]) == (63, 40)
               for cliff in cliffs), cliffs

    assert annotations["offline_start_ts"] == "2026-12-17T04:29:48-0600"
    death = datetime.strptime(annotations["death_estimate_ts"], ISO_FMT)
    assert (death.hour, death.minute) >= (4, 10)
    assert (death.hour, death.minute) <= (4, 25)

    window_start = datetime.strptime(annotations["death_window"][0], ISO_FMT)
    window_end = datetime.strptime(annotations["death_window"][1], ISO_FMT)
    assert window_start < death < window_end


def test_pass_48h() -> None:
    """The healthy v2 fixture passes P1, P2 and P3."""
    verdict = _analyze("--csv", FIXTURES / "pass-48h.csv")

    assert verdict["run_class"] == "PASS"
    assert verdict["p1"]["ok"] is True
    assert verdict["p2"]["ok"] is True
    assert verdict["p3"]["status"] == "pass"


def test_invalid_start_87() -> None:
    """A run whose charging phase tops out at 87 % is INVALID_START."""
    verdict = _analyze("--csv", FIXTURES / "invalid-start-87.csv")

    assert verdict["run_class"] == "INVALID_START"
    assert "INVALID_START" in verdict["run_classes"]
    assert verdict["start"]["a_start"] is False


def test_missing_grace() -> None:
    """Without the +30/+60 min grace pulls the run cannot pass P2."""
    verdict = _analyze("--csv", FIXTURES / "missing-grace.csv")

    assert verdict["run_class"] != "PASS"
    assert verdict["p2"]["ok"] is False
    assert verdict["p2"]["count"] == 0


def test_clock_diverge() -> None:
    """A realtime 900 s ahead of wall is the S-START-2 clock divergence."""
    verdict = _analyze("--csv", FIXTURES / "clock-diverge.csv")

    assert verdict["run_class"] == "INVALID-CLOCK"
    assert verdict["p1"]["clock_check"] == "invalid"
    assert verdict["p1"]["divergence_s"] == -900


def test_storm_tripwires() -> None:
    """The event storm fires T-K1 and raises the M-DRAIN warning."""
    verdict = _analyze("--history", FIXTURES / "history-storm.txt")

    assert verdict["tripwires"]["T-K1"] == "fired"
    assert verdict["metrics"]["M-DRAIN"]["warn"] is True

    # README ground truth for the same fixture.
    assert verdict["metrics"]["M-AWAKE"]["value"] == pytest.approx(20.0, abs=0.1)
    assert verdict["metrics"]["M-AWAKE"]["warn"] is True
    assert verdict["metrics"]["M-GAUGE"]["warn"] is False
    assert verdict["tripwires"]["T-W1"] == "clear"
    assert verdict["tripwires"]["T-G1"] == "clear"
    assert verdict["tripwires"]["T-HW"] == "insufficient-data"
    assert verdict["tripwires"]["T-K1b"] == "insufficient-data"


def test_gauge_stall_cliff() -> None:
    """The gauge fixture carries one STALL and three CLIFF events; T-G1 fires."""
    verdict = _analyze("--history", FIXTURES / "gauge-stall-cliff.txt")

    gauge = verdict["metrics"]["M-GAUGE"]
    assert gauge["warn"] is True
    assert len(gauge["stall_events"]) >= 1, gauge
    assert len(gauge["cliff_events"]) >= 3, gauge
    assert len(verdict["annotations"]["cliff_events"]) >= 3
    assert verdict["tripwires"]["T-G1"] == "fired"

    # FX1's RK-9 freshness rule leaves this sparse fixture with one fresh
    # interval (the trace has no wake windows to split the run), so the sleep
    # current cannot be a number. The point of the fixture is gauge behaviour.
    assert verdict["metrics"]["M-SLEEPCUR"]["status"] == "insufficient-data"
    assert verdict["tripwires"]["T-HW"] == "insufficient-data"


def test_privacy_csv() -> None:
    """A CSV carrying a MAC/IPv4 exits 2 and is classified REDACT_REQUIRED."""
    process, verdict = _run_cli("--csv", FIXTURES / "privacy-csv.csv")

    assert process.returncode == 2
    assert verdict["run_class"] == "REDACT_REQUIRED"
    assert verdict["run_classes"] == ["REDACT_REQUIRED"]
    assert verdict["privacy_lint"]["ok"] is False
    kinds = {finding["kind"] for finding in verdict["privacy_lint"]["findings"]}
    assert {"mac", "ipv4"} <= kinds


def test_legacy9_shape() -> None:
    """The 9-column legacy shape (no batt_realtime_s) passes via anchor-to-last."""
    verdict = _analyze("--csv", FIXTURES / "legacy9.csv")

    assert verdict["run_class"] == "PASS"
    assert verdict["p1"]["ok"] is True
    assert verdict["p2"]["ok"] is True
    assert verdict["p3"]["status"] == "pass"


def test_history_pass_pulls() -> None:
    """H1 + pull record + H2 cross-check agree on a clean PASS."""
    verdict = _analyze(
        "--history", FIXTURES / "history-pass.txt",
        "--csv", FIXTURES / "history-pass-pulls.csv",
        "--h2", FIXTURES / "history-pass-h2.txt",
        "--run-id", "history-pass",
    )

    assert verdict["run_class"] == "PASS"
    assert verdict["metrics"]["M-AWAKE"]["value"] == pytest.approx(6.0, abs=0.1)
    assert verdict["h2"]["crosscheck_ok"] is True
    assert verdict["tripwires"]["T-K1b"] == "insufficient-data"
    # The fixture has wake-lock tags but no event-family tag: FX1's D2 fix
    # means the missing channel is insufficient-data, never a false clear.
    assert verdict["tripwires"]["T-K1"] == "insufficient-data"
    assert verdict["tripwires"]["T-G1"] == "clear"
    assert verdict["tripwires"]["T-W1"] == "insufficient-data"

    per_hour = verdict["history"]["per_hour"]
    assert len(per_hour) == 48
    # Ground truth from the generator's deterministic windows: hour 0 holds
    # 130 s + 140 s = 270 s (7.5 %) and hour 1 holds one 150 s window (4.17 %).
    assert per_hour[0]["awake_pct"] == pytest.approx(7.5, abs=0.1)
    assert per_hour[1]["awake_pct"] == pytest.approx(4.17, abs=0.1)


def test_sleepcur_numeric_clear() -> None:
    """The clean history yields a numeric sleep current below the T-HW limit.

    FX3 (N4): the pass fixture's ``volt=`` slope over slept intervals implies
    ~4.8 mA, so M-SLEEPCUR is a number and T-HW is ``clear`` -- the numeric
    branch the earlier 47.89 mA fixture left unexercised.
    """
    verdict = _analyze(
        "--history", FIXTURES / "history-pass.txt",
        "--csv", FIXTURES / "history-pass-pulls.csv",
        "--h2", FIXTURES / "history-pass-h2.txt",
        "--run-id", "history-pass",
    )

    sleepcur = verdict["metrics"]["M-SLEEPCUR"]
    assert sleepcur.get("status") != "insufficient-data"
    assert isinstance(sleepcur["value"], (int, float))
    assert 0.0 <= sleepcur["value"] < 15.0
    assert verdict["tripwires"]["T-HW"] == "clear"
    assert verdict["run_class"] == "PASS"


def test_tw1_fired() -> None:
    """A sustained WLAN AHB ISR load fires T-W1."""
    verdict = _analyze("--history", FIXTURES / "history-wlan-storm.txt")

    assert verdict["tripwires"]["T-W1"] == "fired"
    assert verdict["history"]["wake_lock_tags"]['1000:"WLAN AHB ISR"']


def test_observe_flip() -> None:
    """A CSV row inside the silent window flips the run to OBSERVE."""
    verdict = _analyze(
        "--csv", FIXTURES / "observe-soak-row.csv",
        "--sidecar-dir", FIXTURES / "observe-sidecars",
    )

    assert verdict["run_class"] == "OBSERVE"
    for cell in ("p1", "p2", "p3"):
        assert verdict[cell]["status"] == "annulled"
    assert verdict["silence_check"] == "violated"
    assert verdict["observe_evidence"], "A-SILENCE must record its evidence"


@pytest.mark.parametrize(
    ("legs", "history", "expected_verdict", "expected_fractions"),
    [
        ("exp-s1-transient.csv", "history-exp-flip.txt",
         "sampler_convicted_transient", (5.0, 50.0, 5.0)),
        ("exp-s1-exonerated.csv", "history-exp-exon.txt",
         "sampler_exonerated", (10.0, 10.0, 10.0)),
        ("exp-s1-persistent.csv", "history-exp-persist.txt",
         "sampler_persistent_contamination", (5.0, 50.0, 50.0)),
        ("exp-s1-inconclusive.csv", "history-exp-incon.txt",
         "inconclusive", (5.0, 10.5, 10.5)),
    ],
    ids=["transient", "exonerated", "persistent", "inconclusive"],
)
def test_exp_s1_four_outcomes(
        legs: str,
        history: str,
        expected_verdict: str,
        expected_fractions: tuple[float, float, float],
) -> None:
    """The four pre-registered EXP-S1 leg shapes map to the four verdicts."""
    verdict = _analyze(
        "--exp-s1",
        "--legs", FIXTURES / legs,
        "--history", FIXTURES / history,
    )

    assert verdict["verdict"] == expected_verdict
    fractions = tuple(
        verdict["legs"][name]["fraction_pct"] for name in ("A1", "B", "A2")
    )
    # G-B7 requires each leg fraction to 0.1 pt; the inconclusive fixture sits
    # at exactly 10.5 % in B and A2 (above A1 + 5 pt, below 3x A1).
    assert fractions == pytest.approx(expected_fractions, abs=0.1)


def test_history_no_volt() -> None:
    """Missing voltage tokens degrade only M-SLEEPCUR/T-HW, not the rest."""
    verdict = _analyze("--history", FIXTURES / "history-no-volt.txt")

    assert verdict["run_class"] == "PASS"
    assert verdict["metrics"]["M-SLEEPCUR"]["status"] == "insufficient-data"
    assert verdict["tripwires"]["T-HW"] == "insufficient-data"
    # No event-family tag in this fixture: T-K1 is insufficient-data, not clear
    # (FX1 D2). Its absence must never exonerate the known event0 defect.
    assert verdict["tripwires"]["T-K1"] == "insufficient-data"
    assert verdict["tripwires"]["T-G1"] == "clear"
    assert verdict["tripwires"]["T-W1"] == "insufficient-data"
    assert verdict["tripwires"]["T-K1b"] == "insufficient-data"
    assert not any(value == "fired" for value in verdict["tripwires"].values())

    # Nothing else degraded: the awake/level shape is unchanged.
    assert verdict["metrics"]["M-AWAKE"]["value"] == pytest.approx(6.0, abs=0.1)
    assert verdict["metrics"]["M-AWAKE"]["warn"] is False
    assert verdict["metrics"]["M-SLEEP"]["warn"] is False
    assert verdict["metrics"]["M-DRAIN"]["warn"] is False
    assert verdict["metrics"]["M-GAUGE"]["warn"] is False


def test_sparse_volt_insufficient() -> None:
    """One ``volt=`` token in the whole trace cannot yield a sleep current.

    The RK-9 freshness rule needs two fresh readings per slept interval and at
    least three such intervals; a trace that logs the channel once must degrade
    M-SLEEPCUR/T-HW to insufficient-data rather than report 0 mA.
    """
    verdict = _analyze("--history", FIXTURES / "history-sparse-volt.txt")

    assert verdict["metrics"]["M-SLEEPCUR"]["status"] == "insufficient-data"
    assert verdict["tripwires"]["T-HW"] == "insufficient-data"
    # The sparse voltage channel is the only degradation.
    assert verdict["metrics"]["M-AWAKE"]["value"] == pytest.approx(6.0, abs=0.1)
    assert verdict["tripwires"]["T-G1"] == "clear"


def test_no_event_tags_k1_insufficient() -> None:
    """Wake-lock tags without an ``eventN`` tag leave T-K1 insufficient-data."""
    verdict = _analyze("--history", FIXTURES / "history-pass.txt")

    # history-pass carries +wake_lock tags (WifiSuspend and a synthetic app
    # tag) but no event-family tag, so the event0 channel is unobserved.
    assert verdict["history"]["wake_lock_tags"], "fixture must have wake-lock tags"
    assert verdict["tripwires"]["T-K1"] == "insufficient-data"
    assert verdict["tripwires"]["T-K1b"] == "insufficient-data"


def test_v2_no_pre_t0_rows_invalid(tmp_path: Path) -> None:
    """A v2 end-window-only CSV has no start evidence: INVALID-START-EVIDENCE."""
    csv_path = tmp_path / "end-window-only.csv"
    header = (
        "ts_iso,ts_epoch,level_pct,voltage_mv,status,temp_c,batt_realtime_s,"
        "batt_uptime_s,wifi_supplicant,wifi_rssi_dbm,avg_current_raw,"
        "inst_volt_raw,sampler_connect_s,sampler_note"
    )
    rows = [
        "2026-12-04T00:00:00-0600,1796364000,62,3650,3,27.0,172800,,,,,,,",
        "2026-12-04T00:30:00-0600,1796365800,62,3648,3,27.0,174600,,,,,,,",
        "2026-12-04T01:00:00-0600,1796367600,62,3646,3,27.0,176400,,,,,,,",
        "2026-12-04T02:00:00-0600,1796371200,96,4100,2,29.0,,,,,,,,",
    ]
    csv_path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")

    verdict = _analyze("--csv", csv_path)

    assert verdict["start"]["a_start"] is None
    assert "INVALID-START-EVIDENCE" in verdict["run_classes"]
    assert any("no charging-phase rows" in reason for reason in verdict["reasons"])


def test_split_csv_inputs() -> None:
    """A repeated ``--csv`` (charging + end-window split) gives the same PASS."""
    fixture = FIXTURES / "pass-48h.csv"

    single = _analyze("--csv", fixture)
    split = _analyze("--csv", fixture, "--csv", fixture)

    assert single["run_class"] == split["run_class"] == "PASS"
    for cell in ("p1", "p2", "p3", "start"):
        assert split[cell] == single[cell]


def test_verdict_sanitizes_app_ids(tmp_path: Path) -> None:
    """The committed verdict aliases third-party app/uid identifiers."""
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"

    first_process, _ = _run_cli(
        "--history", FIXTURES / "history-pass.txt", "--run-id", "sanitize",
        out=first)
    second_process, _ = _run_cli(
        "--history", FIXTURES / "history-pass.txt", "--run-id", "sanitize",
        out=second)

    assert first_process.returncode == 0, first_process.stderr
    assert second_process.returncode == 0, second_process.stderr
    raw = first.read_text(encoding="utf-8")
    assert "com.example" not in raw
    assert "<app:" in raw
    assert "<uid:" in raw
    # Determinism: the alias numbering depends on first-sighting order only.
    assert first.read_bytes() == second.read_bytes()


def test_ssid_regex_not_bssid() -> None:
    """The SSID lint finds the planted SSID and no bogus BSSID-derived token."""
    process, verdict = _run_cli(
        "--history", FIXTURES / "history-contaminated.txt")

    assert process.returncode == 2
    ssid_findings = [
        finding for finding in verdict["privacy_lint"]["findings"]
        if finding["kind"] == "ssid"
    ]
    assert len(ssid_findings) == 1, ssid_findings
    assert ssid_findings[0]["token"] == "cafe-guest"


def test_app_id_lint(tmp_path: Path) -> None:
    """A non-framework package token in H1 is a REDACT_REQUIRED app_id finding.

    N1: the committed history/sidecar text must not carry third-party package
    names. ``com.example.*`` and the framework prefixes stay allow-listed.
    """
    history = tmp_path / "app-id-history.txt"
    history.write_text(
        "Battery History (1% used, 3KB used of 256KB, 20 strings using 900):\n"
        f"{'0':>10} (10) RESET:TIME: 2026-12-15-17-15-40\n"
        f"{'0':>10} (2) 100 +running "
        '+wake_lock=u0a58:"*job*/de.example.podcast/androidx.work.Job"\n'
        f"{'+1m000ms':>10} (1) 100 -running -wake_lock\n",
        encoding="utf-8",
    )

    process, verdict = _run_cli("--history", history)

    assert process.returncode == 2
    assert verdict["run_class"] == "REDACT_REQUIRED"
    app_findings = [
        finding for finding in verdict["privacy_lint"]["findings"]
        if finding["kind"] == "app_id"
    ]
    assert [finding["token"] for finding in app_findings] == ["de.example.podcast"]


def test_sustained_6h_boundary(tmp_path: Path) -> None:
    """A tag burst shorter than the >= 6 h sustained window does not fire T-K1."""
    def write_history(path: Path, hours: int) -> None:
        lines = [
            "Battery History (1% used, 3KB used of 256KB, 20 strings using 900):",
            f"{'0':>10} (10) RESET:TIME: 2026-12-15-17-15-40",
        ]
        for hour in range(hours):
            start = hour * 3600 + 100
            end = start + 120
            lines.append(
                f"{'+%ds000ms' % start:>10} (2) 100 +running "
                '+wake_lock=1000:"event0-1234"')
            lines.append(
                f"{'+%ds000ms' % end:>10} (1) 100 -running -wake_lock")
        lines.append(f"{'+43200s000ms':>10} (2) 090 stats=0:\"battery-level\"")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    short = tmp_path / "five-hours.txt"
    write_history(short, 5)
    verdict = _analyze("--history", short)
    assert verdict["tripwires"]["T-K1"] == "clear"

    # Contrast: the same burst held for the full six-hour window does fire.
    full = tmp_path / "six-hours.txt"
    write_history(full, 6)
    assert _analyze("--history", full)["tripwires"]["T-K1"] == "fired"


def test_history_privacy() -> None:
    """A contaminated history exits 2 before any rule is evaluated."""
    process, verdict = _run_cli("--history", FIXTURES / "history-contaminated.txt")

    assert process.returncode == 2
    assert verdict["run_class"] == "REDACT_REQUIRED"
    assert verdict["privacy_lint"]["ok"] is False
    assert verdict["p1"]["ok"] is None
    assert all(value == "insufficient-data"
               for value in verdict["tripwires"].values())


def test_garbled_rows_tolerated(tmp_path: Path) -> None:
    """A non-numeric level/voltage row is counted in rows_bad, never raised."""
    csv_path = tmp_path / "garbled.csv"
    csv_path.write_text(
        "ts_iso,ts_epoch,uptime_s,level_pct,voltage_mv,status,temp_c,wifi\n"
        "2026-12-02T00:00:00-0600,1796191200,0,100,4200,3,30.0,home-net\n"
        "2026-12-02T00:30:00-0600,1796193000,0,not-a-level,not-a-volt,3,30.0,home-net\n",
        encoding="utf-8",
    )

    process, verdict = _run_cli("--csv", csv_path)

    assert process.returncode == 0, process.stderr
    assert verdict["artifact"]["rows"] == 2
    assert verdict["artifact"]["rows_bad"] >= 1


def test_determinism(tmp_path: Path) -> None:
    """Two runs over the same input produce byte-identical JSON."""
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    fixture = FIXTURES / "pass-48h.csv"

    first_process, _ = _run_cli("--csv", fixture, "--run-id", "pass-48h", out=first)
    second_process, _ = _run_cli("--csv", fixture, "--run-id", "pass-48h", out=second)

    assert first_process.returncode == 0, first_process.stderr
    assert second_process.returncode == 0, second_process.stderr
    assert first.read_bytes() == second.read_bytes()


# ---------------------------------------------------------------------------
# v1.0.7 shared duration/H2 grammar and awake-semantics pins (spec 12).
# ---------------------------------------------------------------------------

# The real run-2 header line shape (comma clauses, `ms` suffixes): exactly the
# text that exposed defects 1-3. Numbers: realtime 188400.949 s, uptime
# 1382.546 s = 0.7 % (the header's own printed share is uptime/realtime).
_RUN2_H2_LINE = (
    "  Time on battery: 2d 4h 20m 0s 949ms (100.0%) realtime, "
    "23m 2s 546ms (0.7%) uptime"
)
_RUN2_REALTIME_S = 188400.949
_RUN2_UPTIME_S = 1382.546


def test_parse_h2_comma_separator() -> None:
    """The real run-2 line (comma clauses) parses both durations (defect 2)."""
    realtime, uptime = soak_analyze.parse_time_on_battery(_RUN2_H2_LINE)
    assert realtime == pytest.approx(_RUN2_REALTIME_S, abs=1e-6)
    assert uptime == pytest.approx(_RUN2_UPTIME_S, abs=1e-6)

    parsed = soak_analyze.parse_h2(_RUN2_H2_LINE)
    assert parsed["h2_realtime_s"] == pytest.approx(_RUN2_REALTIME_S, abs=1e-6)
    assert parsed["h2_uptime_s"] == pytest.approx(_RUN2_UPTIME_S, abs=1e-6)


def test_parse_h2_semicolon_separator() -> None:
    """The same durations with the legacy `;` separator parse identically."""
    legacy_line = _RUN2_H2_LINE.replace(
        "(100.0%) realtime, ", "(100.0%) realtime; "
    )
    realtime, uptime = soak_analyze.parse_time_on_battery(legacy_line)
    assert realtime == pytest.approx(_RUN2_REALTIME_S, abs=1e-6)
    assert uptime == pytest.approx(_RUN2_UPTIME_S, abs=1e-6)


def test_parse_h2_ms_units() -> None:
    """Milliseconds are summed as fractions of a second, never as minutes."""
    line = ("Time on battery: 1d 0h 0m 2s 949ms (100.0%) realtime, "
            "949ms (0.0%) uptime")
    realtime, uptime = soak_analyze.parse_time_on_battery(line)
    # 949 min would be 56940 s; the shared `_H2_DURATION_PART_RE` puts `ms`
    # first, so 949ms -> 0.949 s.
    assert realtime == pytest.approx(86400.0 + 2.949, abs=1e-6)
    assert uptime == pytest.approx(0.949, abs=1e-6)


def test_parse_h2_screen_off_excluded() -> None:
    """Only the first `Time on battery:` line is read, never the screen-off one."""
    text = (
        "Statistics since last charge:\n"
        "  Time on battery: 2d 0h 0m 0s 0ms (100.0%) realtime, "
        "2h 52m 48s 0ms (6.0%) uptime\n"
        "  Time on battery screen off: 5d 0h 0m 0s 333ms (100.0%) realtime, "
        "4d 0h 0m 0s 222ms (80.0%) uptime\n"
    )
    realtime, uptime = soak_analyze.parse_time_on_battery(text)
    assert realtime == pytest.approx(172800.0, abs=1e-6)
    assert uptime == pytest.approx(10368.0, abs=1e-6)


def test_parse_h2_missing_uptime(tmp_path: Path) -> None:
    """A realtime-only clause keeps uptime `None` and the cross-check `None`."""
    h2_path = tmp_path / "realtime-only-h2.txt"
    h2_path.write_text(
        "Statistics since last charge:\n"
        "  Time on battery: 2d 0h 0m 0s 0ms (100.0%) realtime\n",
        encoding="utf-8",
    )
    verdict = _analyze(
        "--history", FIXTURES / "history-pass.txt",
        "--h2", h2_path,
        "--run-id", "realtime-only",
    )

    h2 = verdict["h2"]
    assert h2["h2_realtime_s"] == pytest.approx(172800.0)
    assert h2["h2_uptime_s"] is None
    assert h2["h2_awake_s"] is None
    assert h2["h2_asleep_s"] is None
    assert h2["crosscheck_ok"] is None
    assert not any(r.startswith("H2 cross-check") for r in verdict["reasons"])


def test_h2_awake_is_uptime() -> None:
    """h2_report: awake == uptime; asleep == realtime - uptime (ADR-v107-B)."""
    report = soak_analyze.h2_report(
        Path("batterystats-header.txt"),
        soak_analyze.parse_h2(_RUN2_H2_LINE),
        1338.5,  # the sliced real-run-2 H1 awake sum
    )

    assert report["h2_awake_s"] == pytest.approx(_RUN2_UPTIME_S, abs=1e-6)
    assert report["h2_asleep_s"] == pytest.approx(187018.403, abs=1e-6)
    # First real-artifact cross-check that ever passes: 44.0 s <= 120 s.
    assert report["crosscheck_ok"] is True
    assert report["delta_s"] == pytest.approx(-44.0, abs=0.05)


def test_history_pass_h2_corrected_convention() -> None:
    """The flipped fixture: H2 uptime (awake) equals the H1 awake sum exactly."""
    verdict = _analyze(
        "--history", FIXTURES / "history-pass.txt",
        "--h2", FIXTURES / "history-pass-h2.txt",
        "--run-id", "history-pass",
    )

    h2 = verdict["h2"]
    assert h2["h2_uptime_s"] == pytest.approx(10368.0)
    assert h2["h2_awake_s"] == pytest.approx(10368.0)
    assert h2["h2_asleep_s"] == pytest.approx(162432.0)
    assert h2["h2_realtime_s"] == pytest.approx(172800.0)
    assert h2["h1_awake_s"] == pytest.approx(10368.0)
    assert h2["delta_s"] == 0.0
    assert h2["crosscheck_ok"] is True
    # The run class is still PASS: the H2 cross-check is annotative either way.
    assert verdict["run_class"] == "PASS"


# ---------------------------------------------------------------------------
# v1.0.7 v2 row-phase eligibility (spec 5.3): charging rows are P3 evidence
# and can never enter the P1/P2 clock comparison (run-2 defect 4, structural
# half). Regression pin for the real run-2 shape, without --revival.
# ---------------------------------------------------------------------------

_FIXTURE_ZONE = timezone(timedelta(hours=-6))


def _fixture_iso(t0_epoch: float, offset_s: float) -> str:
    return datetime.fromtimestamp(
        t0_epoch + offset_s, tz=_FIXTURE_ZONE).strftime("%Y-%m-%dT%H:%M:%S%z")


def _write_run2_shape_post_recharge(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Charging-phase + post-recharge CSVs in the exact run-2 shape.

    Every row is charging-phase or post-recharge charging (status 2/5); the
    first post-recharge row carries the known-corrupt realtime/uptime cells
    the pre-v1.0.7 sampler wrote (kept as recorded, spec 9.2). A sidecar
    run-header supplies t0 (there is no discharging row to anchor on).
    """
    t0_epoch = int(datetime(2026, 12, 2, 0, 0, 0, tzinfo=_FIXTURE_ZONE).timestamp())
    header = (
        "ts_iso,ts_epoch,level_pct,voltage_mv,status,temp_c,batt_realtime_s,"
        "batt_uptime_s,wifi_supplicant,wifi_rssi_dbm,avg_current_raw,"
        "inst_volt_raw,sampler_connect_s,sampler_note\n"
    )
    charging_rows = [
        # 2d 0h real battery-realtime from the pre-reset day, then the reset.
        _fixture_iso(t0_epoch, -7200) + f",{t0_epoch - 7200},100,4225,5,24.0,55580.0,4033.0,completed,-61,751,4225,0.25,charging-phase;policy=0",  # noqa: E501
        _fixture_iso(t0_epoch, -5400) + f",{t0_epoch - 5400},100,4225,5,24.0,55580.0,4033.0,completed,-59,731,4225,0.2,pre-reset-check;policy=0",  # noqa: E501
        _fixture_iso(t0_epoch, -1800) + f",{t0_epoch - 1800},100,4226,5,24.0,0.0,0.0,completed,-58,690,4226,0.21,reset-performed;policy=0",  # noqa: E501
    ]
    post_rows = [
        # t0+53h54m: status 2 (charging), level 3, known-corrupt realtime.
        _fixture_iso(t0_epoch, 194062) + f",{t0_epoch + 194062},3,3603,2,24.0,245340.0,34142.0,completed,-42,870,3603,0.36,p3-recharge",  # noqa: E501
        _fixture_iso(t0_epoch, 194664) + f",{t0_epoch + 194664},5,3656,2,24.0,245340.0,34142.0,completed,-42,922,3656,0.25,p3-recharge",  # noqa: E501
    ]
    charging_path = tmp_path / "charging-phase.csv"
    charging_path.write_text(header + "\n".join(charging_rows) + "\n", encoding="utf-8")
    post_path = tmp_path / "post-recharge.csv"
    post_path.write_text(header + "\n".join(post_rows) + "\n", encoding="utf-8")
    sidecar_dir = tmp_path / "sidecars"
    sidecar_dir.mkdir()
    (sidecar_dir / "run-header.json").write_text(
        json.dumps({
            "t0_unplug_ts": _fixture_iso(t0_epoch, 0),
            "run_id": "charging-rows-excluded",
        }) + "\n",
        encoding="utf-8",
    )
    return charging_path, post_path, sidecar_dir


def test_charging_rows_excluded_from_p1(tmp_path: Path) -> None:
    """A post-reboot charging row cannot reach the P1 clock comparison.

    The run-2 defect produced INVALID-CLOCK from this exact shape; the
    eligibility fix makes the v2 P1 candidates empty instead, so the degraded
    (no --revival) invocation fails honestly with the "no end-window row"
    FAIL-exhaustion shape and the charging rows remain P3 evidence
    (not-evaluated until a >= 90 % row exists).
    """
    charging_path, post_path, sidecar_dir = _write_run2_shape_post_recharge(tmp_path)
    verdict = _analyze(
        "--csv", charging_path,
        "--csv", post_path,
        "--sidecar-dir", sidecar_dir,
        "--run-id", "charging-rows-excluded",
    )

    assert "INVALID-CLOCK" not in verdict["run_classes"], verdict["run_classes"]
    assert verdict["run_class"] == "FAIL-exhaustion"
    assert verdict["run_classes"] == ["FAIL-exhaustion"]
    p1 = verdict["p1"]
    assert p1["ok"] is False
    assert p1["status"] == "fail"
    assert p1["clock_check"] == "no-pull"
    assert p1.get("span_s") is None
    assert any("no end-window row at or after t0+48 h (FAIL-exhaustion)"
               in reason for reason in verdict["reasons"])
    # P2 never ran (no first success), P3 still sees the charging rows.
    assert verdict["p2"]["ok"] is None
    assert verdict["p2"]["status"] == "not-evaluated"
    assert verdict["p3"]["status"] == "not-evaluated"
    assert any("P3: no post-soak charging row at >= 90 %"
               in reason for reason in verdict["reasons"])
    # The start evidence is intact: the charging phase still anchors A-START.
    assert verdict["start"]["a_start"] is True
    assert verdict["t0_source"] == "run-header"
    assert verdict["silence_check"] == "clear"


# ---------------------------------------------------------------------------
# v1.0.7 revival mode (spec 5.4-5.6): history control records, the death
# slice, --revival/--death-procedure/--late-contact, and the fixture packs.
# ---------------------------------------------------------------------------

DEATH_PACK = ["--csv", FIXTURES / "death-revival-charging.csv",
              "--csv", FIXTURES / "death-revival-post-recharge.csv",
              "--history", FIXTURES / "death-revival-history.txt",
              "--h2", FIXTURES / "death-revival-h2.txt",
              "--revival", FIXTURES / "death-revival-battery.txt",
              "--death-procedure",
              "--sidecar-dir", FIXTURES / "death-revival-sidecars",
              "--run-id", "death-revival-fixture"]

LATE_CONTACT_PACK = ["--csv", FIXTURES / "late-contact-charging.csv",
                     "--csv", FIXTURES / "late-contact-post-recharge.csv",
                     "--history", FIXTURES / "late-contact-history.txt",
                     "--h2", FIXTURES / "late-contact-h2.txt",
                     "--revival", FIXTURES / "late-contact-battery.txt",
                     "--late-contact",
                     "--sidecar-dir", FIXTURES / "late-contact-sidecars",
                     "--run-id", "late-contact-fixture"]


def test_death_procedure_run2_shape() -> None:
    """The death fixture pack classifies FAIL-exhaustion from the revived tail.

    The pack mirrors run 2: revival at 2 % (0-5 % band), H2 as the duration
    evidence, the H2 cross-check against the *sliced* H1 awake, and P3
    evaluated separately against the pending and >= 90 % shapes.
    """
    verdict = _analyze(*DEATH_PACK)

    assert verdict["run_class"] == "FAIL-exhaustion"
    assert verdict["run_classes"] == ["FAIL-exhaustion"]
    # A dead device cannot PASS and INVALID-CLOCK cannot occur by construction.
    assert "PASS" not in verdict["run_classes"]
    assert "INVALID-CLOCK" not in verdict["run_classes"]

    death = verdict["death"]
    assert death["revival_level_pct"] == 2
    assert death["revival_voltage_mv"] == 3556
    assert death["band"] == "0-5"
    assert death["classification"] == "FAIL-exhaustion"
    assert death["survived_required_s"] is True  # 180000.944 >= 172800 (annotative)
    assert death["duration_evidence_s"] == pytest.approx(180000.944)
    assert death["terminal"] == {
        "tail_offset_s": pytest.approx(180000.936),
        "tail_level_pct": 0,
        "tail_wall_ts": "2026-12-17T19:15:40-0600",
        "shutdown_offset_s": pytest.approx(180000.944),
        "revival_start_offset_s": pytest.approx(180000.975),
        "revival_wall_ts": "2026-12-17T19:20:00-0600",
    }
    # §9.3's death window: [last on-battery history event, revival START].
    assert verdict["annotations"]["death_window"] == [
        "2026-12-17T19:15:40-0600", "2026-12-17T19:20:00-0600"]

    p1 = verdict["p1"]
    assert p1["ok"] is True
    assert p1["status"] == "pass"
    assert p1["span_s"] == pytest.approx(180000.944)
    assert p1["evidence"] == "revived-h2-realtime"
    assert p1["clock_check"] == "not-evaluated"
    assert "no wall cross-check" in p1["detail"]
    assert verdict["p2"] == {"ok": None, "count": 0, "required": 2,
                             "status": "not-evaluated"}
    # The H2 cross-check compares the sliced H1 awake (10368.6) with uptime.
    assert verdict["h2"]["crosscheck_ok"] is True
    assert verdict["h2"]["delta_s"] == 0.0
    assert verdict["revival"] == {
        "mode": "death", "level_pct": 2, "voltage_mv": 3556, "status": 2,
        "health": 2, "path": str(FIXTURES / "death-revival-battery.txt"),
    }
    assert any("exhaustion band" in reason for reason in verdict["reasons"])


def test_death_p3_pass_and_pending() -> None:
    """P3 pass with the >= 90 % file; not-evaluated with the pending file."""
    pass_verdict = _analyze(*DEATH_PACK)
    pending_args = (
        "--csv", FIXTURES / "death-revival-charging.csv",
        "--csv", FIXTURES / "death-revival-post-recharge-pending.csv",
        "--history", FIXTURES / "death-revival-history.txt",
        "--h2", FIXTURES / "death-revival-h2.txt",
        "--revival", FIXTURES / "death-revival-battery.txt",
        "--death-procedure",
        "--sidecar-dir", FIXTURES / "death-revival-sidecars",
        "--run-id", "death-revival-fixture",
    )
    pending_verdict = _analyze(*pending_args)

    assert pass_verdict["p3"] == {"status": "pass", "level_pct": 96,
                                  "ts": "2026-12-17T21:20:00-0600"}
    assert pending_verdict["p3"]["status"] == "not-evaluated"
    assert pending_verdict["p3"]["level_pct"] is None
    assert any("P3: no post-soak charging row at >= 90 %"
               in reason for reason in pending_verdict["reasons"])


def test_death_procedure_mid_band(tmp_path: Path) -> None:
    """Revival at 12 % (5-20 % gap band) conservatively fails exhaustion."""
    battery = tmp_path / "battery-12pct.txt"
    battery.write_text(
        (FIXTURES / "death-revival-battery.txt").read_text(
            encoding="utf-8").replace("level: 2\n", "level: 12\n"),
        encoding="utf-8",
    )
    verdict = _analyze(
        "--csv", FIXTURES / "death-revival-charging.csv",
        "--csv", FIXTURES / "death-revival-post-recharge.csv",
        "--history", FIXTURES / "death-revival-history.txt",
        "--h2", FIXTURES / "death-revival-h2.txt",
        "--revival", battery,
        "--death-procedure",
        "--run-id", "death-mid-band",
    )

    assert verdict["death"]["band"] == "5-20"
    assert verdict["death"]["classification"] == "FAIL-exhaustion"
    assert verdict["run_class"] == "FAIL-exhaustion"
    assert any("gap band" in reason and "escalation" in reason
               for reason in verdict["reasons"])


def test_death_procedure_discontinuity(tmp_path: Path) -> None:
    """Revival > 20 % with a START lacking an earlier SHUTDOWN: FAIL-stability."""
    history = tmp_path / "crash-revival-history.txt"
    history.write_text(
        "".join(line + "\n" for line in
                (FIXTURES / "death-revival-history.txt")
                .read_text(encoding="utf-8").splitlines()
                if "(8) SHUTDOWN" not in line),
        encoding="utf-8",
    )
    battery = tmp_path / "battery-30pct.txt"
    battery.write_text(
        (FIXTURES / "death-revival-battery.txt").read_text(
            encoding="utf-8").replace("level: 2\n", "level: 30\n"),
        encoding="utf-8",
    )
    verdict = _analyze(
        "--csv", FIXTURES / "death-revival-charging.csv",
        "--csv", FIXTURES / "death-revival-post-recharge.csv",
        "--history", history,
        "--h2", FIXTURES / "death-revival-h2.txt",
        "--revival", battery,
        "--death-procedure",
        "--run-id", "death-discontinuity",
    )

    assert verdict["run_class"] == "FAIL-stability"
    assert "FAIL-stability" in verdict["run_classes"]
    assert verdict["death"]["classification"] == "FAIL-stability"
    assert verdict["death"]["band"] == "20-100"
    assert any("boot discontinuity" in reason for reason in verdict["reasons"])


def test_late_contact_pass() -> None:
    """Alive device, plug at t0+49 h, frozen-realtime grace pulls: PASS."""
    verdict = _analyze(*LATE_CONTACT_PACK)

    assert verdict["run_class"] == "PASS"
    assert verdict["run_classes"] == ["PASS"]
    p1 = verdict["p1"]
    assert p1["ok"] is True
    assert p1["evidence"] == "revived-h2-realtime"
    assert p1["span_s"] == pytest.approx(176400.0)
    assert p1["clock_check"] == "not-evaluated"
    p2 = verdict["p2"]
    assert p2["ok"] is True
    assert p2["count"] == 2
    # The on-battery clock is frozen while charging: both grace pulls carry
    # the plug-in total.
    assert p2["pulls"] == [
        {"ts": "2026-12-17T18:45:50-0600", "batt_realtime_s": 176400},
        {"ts": "2026-12-17T19:15:50-0600", "batt_realtime_s": 176400},
    ]
    assert verdict["p3"]["status"] == "pass"
    assert verdict["h2"]["crosscheck_ok"] is True
    # The device never died: no control records, no termination, no death.
    assert verdict["history"]["termination"] is None
    assert "death" not in verdict


def test_history_slice_at_shutdown() -> None:
    """The death slice keeps the soak metrics out of the post-revival tail."""
    verdict = _analyze(*DEATH_PACK)
    history = verdict["history"]

    # The sliced span is the last kept event offset (the stats=shutdown
    # event), one event before the SHUTDOWN record itself.
    assert history["span_s"] == pytest.approx(180000.936)
    assert history["events"] == 148  # 145 soak events + 3 collapse-tail events
    assert history["wake_windows_count"] == 73  # 72 soak windows + the 000 burst
    assert history["awake"]["total_s"] == pytest.approx(10368.6)
    assert history["termination"] == {
        "shutdown_offset_s": pytest.approx(180000.944),
        "sliced_at_s": pytest.approx(180000.944),
        "revival_start_offset_s": pytest.approx(180000.975),
        "revival_wall_ts": "2026-12-17T19:20:00-0600",
    }
    assert any(
        "history: sliced at +180000.9 s on the SHUTDOWN record; 9 post-revival "
        "event(s) excluded from soak metrics" in reason
        for reason in verdict["reasons"])


def test_control_records_multi_boot(tmp_path: Path) -> None:
    """Two SHUTDOWN/START pairs: the LAST shutdown bounds the slice."""
    history = tmp_path / "multi-boot.txt"
    history.write_text(
        "Battery History (0% used, 0KB used of 256KB, 0 strings using 0):\n"
        f"{'0':>10} (10) RESET:TIME: 2026-12-15-17-15-40\n"
        f"{'0':>10} (2) 100 +running\n"
        "+1h00m00s000ms (1) 100 -running\n"
        "+2h00m00s000ms (8) SHUTDOWN\n"
        "+2h00m00s050ms (8) START\n"
        "+2h00m00s050ms (10) TIME: 2026-12-15-19-15-50\n"
        "+5h00m00s000ms (2) 095 +running\n"
        "+9h00m00s000ms (8) SHUTDOWN\n"
        "+9h00m00s050ms (8) START\n"
        "+9h00m00s050ms (10) TIME: 2026-12-16-02-15-50\n"
        "+9h30m00s000ms (3) 093 +running\n"
        "+20h00m00s000ms (1) 093 -running\n",
        encoding="utf-8",
    )
    battery = tmp_path / "battery-low.txt"
    battery.write_text((FIXTURES / "death-revival-battery.txt").read_text(
        encoding="utf-8"), encoding="utf-8")

    verdict = _analyze(
        "--history", history,
        "--revival", battery,
        "--death-procedure",
        "--run-id", "multi-boot",
    )
    termination = verdict["history"]["termination"]

    assert termination["shutdown_offset_s"] == pytest.approx(32400.0)
    assert termination["sliced_at_s"] == pytest.approx(32400.0)
    assert termination["revival_start_offset_s"] == pytest.approx(32400.05)
    assert termination["revival_wall_ts"] == "2026-12-16T02:15:50-0600"
    # The slice drops the post-third-boot events; the span ends at the last
    # kept event (t0+5 h).
    assert verdict["history"]["span_s"] == pytest.approx(18000.0)
    assert any("2 post-revival event(s)" in reason
               for reason in verdict["reasons"])


def test_death_slice_falls_back_to_shutdown_event(tmp_path: Path) -> None:
    """No (8) SHUTDOWN control record: the slice uses the shutdown token.

    Spec 5.4 extension (v1.0.7 validation round 2, L1): an alternate ROM
    history can carry only the ``stats=0:"shutdown"`` event. The death slice
    must then bound at that event's offset — the same boundary the control
    record marks — instead of leaving the post-revival rows in the soak
    metrics (Karen E26: 497 events, awake 1429.0, M-SLEEP 99.24).
    """
    # The control record stripped from the death fixture: the only shutdown
    # evidence left is the stats event one offset before it.
    text = (FIXTURES / "death-revival-history.txt").read_text(encoding="utf-8")
    stripped = "\n".join(
        line for line in text.splitlines() if "(8) SHUTDOWN" not in line)
    history = tmp_path / "history-no-shutdown-record.txt"
    history.write_text(stripped + "\n", encoding="utf-8")
    pack = list(DEATH_PACK)
    pack[pack.index("--history") + 1] = history
    verdict = _analyze(*pack)

    # The fallback reproduces the control-record boundary: the kept event
    # set, span and awake totals match test_history_slice_at_shutdown.
    history_obj = verdict["history"]
    assert history_obj["events"] == 148  # 157 total - 9 post-revival
    assert history_obj["span_s"] == pytest.approx(180000.936)
    assert history_obj["awake"]["total_s"] == pytest.approx(10368.6)
    assert any(
        'sliced at +180000.9 s on the stats=0:"shutdown" event; 9 post-revival'
        in reason for reason in verdict["reasons"])
    # No control records remain, so no termination can be claimed.
    assert history_obj["termination"] is None
    death = verdict["death"]
    assert death["classification"] == "FAIL-exhaustion"  # level 2, D1a intact
    assert death["band"] == "0-5"
    assert death["terminal"]["shutdown_offset_s"] is None
    assert death["terminal"]["tail_offset_s"] == pytest.approx(180000.936)


def test_revival_cli_validation(tmp_path: Path) -> None:
    """Mode flags require --revival + --history; conflicting uses exit 1."""
    cases = [
        ["--death-procedure"],
        ["--late-contact"],
        ["--revival", FIXTURES / "death-revival-battery.txt"],
        ["--death-procedure", "--revival",
         FIXTURES / "death-revival-battery.txt"],
        ["--late-contact", "--revival",
         FIXTURES / "death-revival-battery.txt"],
    ]
    for case in cases:
        process, _ = _run_cli(*case)
        assert process.returncode == 1, case
        assert process.stderr, case

    conflicting = _run_cli(
        "--history", FIXTURES / "death-revival-history.txt",
        "--revival", FIXTURES / "death-revival-battery.txt",
        "--death-procedure", "--late-contact",
    )
    assert conflicting[0].returncode == 1
    # --revival without a mode flag is an error even with valid inputs
    # (explicit beats inferred).
    orphan = _run_cli(
        "--history", FIXTURES / "death-revival-history.txt",
        "--csv", FIXTURES / "death-revival-charging.csv",
        "--revival", FIXTURES / "death-revival-battery.txt",
    )
    assert orphan[0].returncode == 1


def test_exp_s1_conflicts_with_revival_mode() -> None:
    """--exp-s1 with any revival-mode flag exits 1; EXP-S1 never runs (D7).

    The build Karen validated (2026-12-20, her M1) dispatched EXP-S1 with
    exit 0 and silently dropped the revival flags when a complete revival
    arg set was present. The guard must reject every combination of
    --exp-s1 with --death-procedure, --late-contact or --revival, so each
    case carries a complete revival arg set: without the guard the two
    mode-flag cases would emit an EXP-S1 verdict with exit 0.
    """
    complete = [
        "--exp-s1",
        "--legs", FIXTURES / "exp-s1-transient.csv",
        "--history", FIXTURES / "death-revival-history.txt",
        "--revival", FIXTURES / "death-revival-battery.txt",
    ]
    cases = [
        [*complete, "--death-procedure"],
        [*complete, "--late-contact"],
        complete,  # --exp-s1 x --revival without a mode flag
    ]
    for case in cases:
        process, payload = _run_cli(*case)
        assert process.returncode == 1, (case, payload)
        # Nothing may be written: a wrong-shape EXP-S1 verdict was the
        # validated defect, so none of the inputs may be read at all.
        assert payload == {}, case
        assert "--exp-s1 cannot be combined" in process.stderr, case


def test_revival_privacy_lint(tmp_path: Path) -> None:
    """A contaminated revival dump exits 2 with REDACT_REQUIRED."""
    battery = tmp_path / "battery-contaminated.txt"
    battery.write_text(
        (FIXTURES / "death-revival-battery.txt").read_text(encoding="utf-8")
        + "  MAC: de:ad:be:ef:12:34\n",
        encoding="utf-8",
    )
    process, verdict = _run_cli(
        "--history", FIXTURES / "death-revival-history.txt",
        "--csv", FIXTURES / "death-revival-charging.csv",
        "--revival", battery,
        "--death-procedure",
        "--run-id", "revival-lint",
    )

    assert process.returncode == 2
    assert verdict["run_class"] == "REDACT_REQUIRED"
    assert verdict["privacy_lint"]["ok"] is False
    assert any(finding["kind"] == "mac"
               for finding in verdict["privacy_lint"]["findings"])


def test_revival_determinism(tmp_path: Path) -> None:
    """Two revival-mode runs are byte-identical."""
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"

    first_process, _ = _run_cli(*DEATH_PACK, out=first)
    second_process, _ = _run_cli(*DEATH_PACK, out=second)

    assert first_process.returncode == 0, first_process.stderr
    assert second_process.returncode == 0, second_process.stderr
    assert first.read_bytes() == second.read_bytes()
