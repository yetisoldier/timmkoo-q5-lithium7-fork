#!/usr/bin/env python3
"""Q5 soak gate v1.0.7 -- canonical v2 pull producer (charging-phase /
end-window / grace pulls) on unchanged v1.0.5/D47 images (ADR-v107-D).

This is the sanitized, repaired copy of the run-2 sampler; it is the canonical
producer (spec 6 / ADR-v107-D): a run records this file's commit id in
`run-header.json`, and a per-run copied script is only committed when a run
deviates from it (then the diff is committed too). It is a host-side tool;
one invocation = one adb session = one v2 CSV row + one sidecar.

Duration grammar: `batt_realtime_s`/`batt_uptime_s` are parsed by the
analyzer's single shared `Time on battery` implementation
(`soak_analyze.parse_time_on_battery`, ADR-v107-A -- the pre-v1.0.7 local
copy parsed `ms` as minutes and let defect 1 ship in an unversioned file;
there must be exactly one grammar, one test surface).

Direct execution from anywhere: the sibling analyzer module is resolved via
this file's directory (not the process CWD), so cron/orchestrator launches
work regardless of working directory.

Usage: pull_v2.py OUT_CSV NOTE [SIDECAR_DIR]

Privacy: this script carries no device address, host path or credentials; the
adb destination and binary come from the environment (`Q5_ADB_DEV`, `ADB`).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime as dt
from pathlib import Path
import time

ADB = os.environ.get("ADB", "adb")
DEV = os.environ.get("Q5_ADB_DEV", "<device>:5555")

# Same-directory import of the grammar owner (ADR-v107-A): resolve this
# file's directory once, then import the analyzer. Works both as a script
# (`python3 tests/soak/pull_v2.py ...`) and as an imported module.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from soak_analyze import parse_time_on_battery  # noqa: E402

HEADER = ("ts_iso,ts_epoch,level_pct,voltage_mv,status,temp_c,batt_realtime_s,"
          "batt_uptime_s,wifi_supplicant,wifi_rssi_dbm,avg_current_raw,"
          "inst_volt_raw,sampler_connect_s,sampler_note")


def adb(*args, timeout=25):
    try:
        r = subprocess.run([ADB, "-s", DEV, *args], capture_output=True, text=True,
                           timeout=timeout)
        return r.stdout
    except Exception:
        return ""


def main():
    if len(sys.argv) < 3:
        print("usage: pull_v2.py OUT_CSV NOTE [SIDECAR_DIR]")
        return 1
    out_csv, note = sys.argv[1], sys.argv[2]
    sidecar_dir = sys.argv[3] if len(sys.argv) > 3 else None

    t_start = time.monotonic()
    # A missing adb binary must not surface as a raw FileNotFoundError
    # traceback (validation round 2, I2): the operator gets one clean line
    # naming the offending binary and no CSV row is written.
    try:
        subprocess.run([ADB, "connect", DEV], capture_output=True, timeout=10)
    except FileNotFoundError:
        print(f"pull_v2.py: adb binary not found: {ADB} "
              f"(device destination {DEV}; set ADB and Q5_ADB_DEV in the "
              "environment); no row written", file=sys.stderr)
        return 1
    batt = adb("shell", "dumpsys", "battery")
    connect_s = round(time.monotonic() - t_start, 2)

    def field(name, default="NA"):
        m = re.search(r"^\s*%s:\s*(.*?)\s*$" % name, batt, re.M)
        return m.group(1) if m else default

    level = field("level")
    voltage = field("voltage")
    status = field("status")
    temp_raw = field("temperature")
    temp_c = "NA"
    if temp_raw not in ("NA", ""):
        try:
            temp_c = "%.1f" % (int(temp_raw) / 10.0)
        except ValueError:
            pass

    bstats = adb("shell", "dumpsys", "batterystats")
    re_s, up_s = parse_time_on_battery(bstats)
    batt_realtime = "%.1f" % re_s if re_s is not None else "NA"
    batt_uptime = "%.1f" % up_s if up_s is not None else "NA"

    wifi = adb("shell", "dumpsys", "wifi")
    m_state = re.search(r"Supplicant state:\s*([A-Z_]+)", wifi)
    m_rssi = re.search(r"RSSI:\s*(-?\d+)", wifi)
    suppl = m_state.group(1).lower() if m_state else "NA"
    rssi = m_rssi.group(1) if m_rssi else "NA"

    def readfile(path):
        out = adb("shell", "cat", path).strip()
        return out if out else "NA"

    avg_cur = readfile("/sys/class/power_supply/battery/BatteryAverageCurrent")
    inst_volt = readfile("/sys/class/power_supply/battery/InstatVolt")

    now = dt.datetime.now().astimezone()
    ts_iso = now.strftime("%Y-%m-%dT%H:%M:%S%z")
    ts_epoch = int(now.timestamp())

    row = [ts_iso, str(ts_epoch), level, voltage, status, temp_c,
           batt_realtime, batt_uptime, suppl, rssi, avg_cur, inst_volt,
           str(connect_s), note.replace(",", ";")]
    new_file = not os.path.exists(out_csv)
    with open(out_csv, "a") as fh:
        if new_file:
            fh.write(HEADER + "\n")
        fh.write(",".join(row) + "\n")

    if sidecar_dir:
        os.makedirs(sidecar_dir, exist_ok=True)
        # Header block: the "Statistics since last charge" section (carries the
        # Time on battery line that H2/verdict parsing uses), else first 60 lines.
        lines = bstats.splitlines()
        start = next((i for i, l in enumerate(lines)
                      if l.startswith("Statistics since last charge")), None)
        if start is None:
            header_block = "\n".join(lines[:60])
        else:
            header_block = "\n".join(lines[max(0, start - 30):start + 120])
        intr = adb("shell", "cat", "/proc/interrupts")
        sel = [l for l in intr.splitlines()
               if any(k in l.lower() for k in ("eint", "kpd", "wlan", "mt662x", "wmt"))]
        with open(os.path.join(sidecar_dir, "%d.txt" % ts_epoch), "w") as fh:
            fh.write("# pull %s note=%s\n" % (ts_iso, note))
            fh.write("# sampler_connect_s=%s\n\n" % connect_s)
            fh.write(header_block)
            fh.write("\n\n# /proc/interrupts selected\n")
            fh.write("\n".join(sel[:80]))
            fh.write("\n")
    print(ts_iso, "level", level, "volt", voltage, "status", status,
          "realtime", batt_realtime, "uptime", batt_uptime, "wifi", suppl, rssi,
          "conn_s", connect_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
