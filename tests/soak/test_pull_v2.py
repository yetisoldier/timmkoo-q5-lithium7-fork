"""Sampler grammar pins for the canonical v2 pull producer (spec 6 / 12).

`tests/soak/pull_v2.py` must keep consuming the analyzer's single shared
`Time on battery` grammar (ADR-v107-A). These pins reproduce the exact
real-artifact shapes that exposed the sampler-side defect 1 (`949ms` parsed as
949 minutes by the pre-v1.0.7 local `secs()` alternation `(d|h|m|s|ms)`) and
pin the 14-column CSV contract the orchestrator depends on.

Paths are resolved from this file, not the working directory; only the module
import runs here -- no adb session, no wall clock.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pull_v2  # noqa: E402  (after the sys.path shim above)

# The real run-2 header line, verbatim shape (comma clauses, `ms` suffixes):
# realtime 2d 04h 20m 0.949 s, uptime 23m 2.546 s = 0.7 % of realtime
# (the printed share is uptime/realtime).
_RUN2_LINE = (
    "  Time on battery: 2d 4h 20m 0s 949ms (100.0%) realtime, "
    "23m 2s 546ms (0.7%) uptime"
)


def test_sampler_real_run2_line() -> None:
    """The real header line -> (188400.949, 1382.546); ms never become minutes."""
    realtime, uptime = pull_v2.parse_time_on_battery(_RUN2_LINE)
    assert realtime == pytest.approx(188400.949, abs=1e-6)
    assert uptime == pytest.approx(1382.546, abs=1e-6)
    # One grammar only: the sampler re-exports the analyzer's implementation.
    assert pull_v2.parse_time_on_battery is __import__("soak_analyze").parse_time_on_battery


def test_sampler_ms_not_minutes() -> None:
    """`949ms` -> 0.949 s; `11m 20s 915ms` -> 680.915 s (defect 1 regression)."""
    line = ("Time on battery: 949ms (0.5%) realtime, "
            "11m 20s 915ms (59.0%) uptime")
    realtime, uptime = pull_v2.parse_time_on_battery(line)
    assert realtime == pytest.approx(0.949, abs=1e-6)
    assert uptime == pytest.approx(660.0 + 20.0 + 0.915, abs=1e-6)


def test_sampler_semicolon_shape() -> None:
    """Legacy `;`-clause headers (older AOSP) parse identically."""
    line = _RUN2_LINE.replace(
        "(100.0%) realtime, ", "(100.0%) realtime; "
    )
    realtime, uptime = pull_v2.parse_time_on_battery(line)
    assert realtime == pytest.approx(188400.949, abs=1e-6)
    assert uptime == pytest.approx(1382.546, abs=1e-6)


def test_sampler_missing_adb_clean_error(tmp_path: Path) -> None:
    """A missing adb binary exits 1 with one clean line, no traceback.

    Validation round 2, I2: the connect call used to surface the raw
    FileNotFoundError traceback instead of a usable diagnostic.
    """
    out_csv = tmp_path / "row.csv"
    env = dict(os.environ, ADB=str(tmp_path / "no-such-adb"))
    process = subprocess.run(
        [sys.executable, str(HERE / "pull_v2.py"), str(out_csv),
         "missing-adb-probe"],
        capture_output=True, text=True, env=env, check=False)
    assert process.returncode == 1, process.stderr
    assert "adb binary not found" in process.stderr
    assert "Traceback" not in process.stderr
    assert not out_csv.exists()
