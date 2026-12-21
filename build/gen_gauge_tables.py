#!/usr/bin/env python3
"""D49 gauge-table generator (OQ-3, spec .specs/bob-oq3-gauge-spec.md §5.6).

Derives the eight Q5 FGADC runtime tables (battery_profile_t0..t3,
r_profile_t0..t3) from the committed run-2 anchor set
(patches/kernel/calibration/q5-zcv-anchors-run2.csv) and the pristine a106
board header. The same algorithm must produce any D50 refinement (spec §14).

The transform (§5.6, normative):

1. Anchors -> polyline V(DOD): piecewise-linear through the measured
   (t_i/T_total*100, mV) points. DOD is time-linearized (§5.5): capacity-out
   is proportional to wall clock for a deep-sleep-dominated idle discharge.
2. Sample V at the 75 DOD keys of the a106 t2 table (row count and key
   multiset are the runtime row-wise-interpolation contract, spec fact F4).
3. Enforce strict decrease, walking left->right: V[j] = min(V[j], V[j-1]-1 mV),
   rounding first (round-half-even, matching the design-phase derivation).
   This removes flat/duplicate-voltage rows — the a106 duplicate tail
   (e.g. {100,3253},{100,3253}) is a division-by-zero hazard in
   fgauge_read_v_by_d and is deliberately not reproduced.
4. Thermal variants: V_tN[j] = V_t2_raw[j] + (V~_a106,tN(key_j) -
   V~_a106,t2(key_j)), where V~ interpolates each a106 source table as a DOD
   polyline (duplicate tail keys resolved last-row-wins), clamped >= 3000 mV,
   re-monotonized. Preserves the MTK thermal direction (colder => lower OCV)
   without importing a106's row misalignment (ADR-OQ3-3).
5. R tables: R_tN[j] = max(110, round(0.85 * R_a106,tN[j])) mOhm — the a106
   shape scaled to the charge-curve anchor (spec §5.6-5, ±30 % tolerance) —
   with each R row's voltage re-tagged to the new ZCV row voltage (position j
   in the new battery table of the same temperature).
6. Structural contract (§10.3): all eight tables exactly 75 rows, identical
   DOD key multisets (first 0, last 100), strictly decreasing voltages
   battery-side, resistances in [110, 800].

Deterministic: no wall-clock, no randomness, no locale dependence; float ops
are IEEE-754 doubles. Run: gen_gauge_tables.py A106_HEADER [--anchors CSV]
[--out FILE]; the emitted C initializer text goes to stdout without --out.
Also importable: parse_profile_header / load_anchors / generate are used by
build/test_gauge_tables.py for the §10.3-6 value-lock gate.
"""
import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_ANCHORS = REPO / 'patches/kernel/calibration/q5-zcv-anchors-run2.csv'

BATTERY_TABLES = ('t0', 't1', 't2', 't3')
R_TABLES = BATTERY_TABLES
# §5.6-4/§10.3-3: voltage floor for every emitted row (thermal clamp).
VOLTAGE_FLOOR = 3000
# §5.6-5: R-table scale anchor (charge-curve 120-190 mV/A => central 0.85) and floor.
R_SCALE = 0.85
R_FLOOR = 110


def parse_profile_header(text):
    """Parse the eight FGADC tables out of a cust_battery_meter_table.h text."""
    tables = {}
    for temp in BATTERY_TABLES:
        tables[f'battery_profile_{temp}'] = _grab(text, f'battery_profile_{temp}')
        tables[f'r_profile_{temp}'] = _grab(text, f'r_profile_{temp}')
    return tables


def _grab(text, name):
    match = re.search(name + r'\[\]\s*=\s*\{(.*?)\};', text, re.S)
    if match is None:
        raise ValueError(f'table {name} not found')
    pairs = re.findall(r'\{\s*(-?\d+)\s*,\s*(-?\d+)\s*\}', match.group(1))
    if not pairs:
        raise ValueError(f'table {name} parsed with zero rows')
    return [(int(a), int(b)) for a, b in pairs]


def load_anchors(path):
    """Read the committed anchor CSV -> (T_total seconds, [(t_s, volt_mv)]).

    The dod_pt column is a 2-dp display value (Appendix A form); the DOD the
    transform uses is recomputed from t_s/T_total (§5.5) and cross-checked
    against it, so a hand-edit of either column cannot pass silently.
    """
    t_total = None
    anchors = []
    for raw_line in Path(path).read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith('t_s,'):
            continue
        if line.startswith('#'):
            match = re.search(r'T_total_s=(\d+(?:\.\d+)?)', line)
            if match:
                t_total = float(match.group(1))
            continue
        t_s, volt, dod_pt = line.split(',')
        anchors.append((float(t_s), int(volt), float(dod_pt)))
    if t_total is None:
        raise ValueError(f'{path}: missing T_total_s metadata comment')
    if len(anchors) < 2:
        raise ValueError(f'{path}: {len(anchors)} anchors is not a curve')
    if anchors[0][0] != 0.0:
        raise ValueError(f'{path}: first anchor must be the unplug point (t=0)')
    for (t0, _, _), (t1, _, _) in zip(anchors, anchors[1:]):
        if t1 <= t0:
            raise ValueError(f'{path}: anchor times not strictly increasing')
        if t1 > t_total + 0.5:
            raise ValueError(f'{path}: anchor {t1} beyond T_total {t_total}')
    for t_s, _volt, dod_pt in anchors:
        expected = t_s / t_total * 100.0
        if abs(expected - dod_pt) > 0.0051:  # 2-dp rounding bound
            raise ValueError(f'{path}: dod_pt {dod_pt} disagrees with t_s '
                             f'(t_s/T_total*100 = {expected:.4f})')
    terminal = anchors[-1]
    if abs(terminal[0] / t_total * 100.0 - 100.0) > 0.01:
        raise ValueError(f'{path}: terminal anchor is not the T_total crossing')
    return t_total, [(t, v) for t, v, _ in anchors]


def _polyline(table):
    """(keys, volts) with duplicate-DOD tail keys resolved last-row-wins (§5.6-4)."""
    keys, volts = [], []
    for dod, volt in table:
        if keys and dod == keys[-1]:
            volts[-1] = volt
        else:
            keys.append(dod)
            volts.append(volt)
    return keys, volts


def _interp(keys, volts, dod):
    """Piecewise-linear evaluation; clamped outside the polyline domain."""
    if dod <= keys[0]:
        return float(volts[0])
    if dod >= keys[-1]:
        return float(volts[-1])
    for i in range(len(keys) - 1):
        if keys[i] <= dod <= keys[i + 1]:
            if keys[i + 1] == keys[i]:
                return float(volts[i + 1])
            return volts[i] + (volts[i + 1] - volts[i]) * (dod - keys[i]) / (keys[i + 1] - keys[i])
    raise AssertionError('unreachable: dod inside domain must hit a segment')


def _v_at_anchors(anchor_points, dod):
    """V(DOD) through the measured anchors (§5.6-1), clamped at the ends."""
    if dod <= anchor_points[0][0]:
        return float(anchor_points[0][1])
    if dod >= anchor_points[-1][0]:
        return float(anchor_points[-1][1])
    for (d0, v0), (d1, v1) in zip(anchor_points, anchor_points[1:]):
        if d0 <= dod <= d1:
            return v0 + (v1 - v0) * (dod - d0) / (d1 - d0)
    raise AssertionError('unreachable')


def _monotonize(rows):
    """§5.6-3: round, then strictly decrease walking left->right (min(V, prev-1))."""
    out = []
    prev = None
    for dod, volt in rows:
        volt = int(round(volt))
        if prev is not None and volt >= prev:
            volt = prev - 1
        volt = max(volt, VOLTAGE_FLOOR)
        out.append((dod, volt))
        prev = out[-1][1]
    return out


def generate(a106_tables, anchors, t_total):
    """The §5.6 transform -> the eight tables, keyed by their C names."""
    if not a106_tables or len(a106_tables) != 8:
        raise ValueError('need all eight a106 source tables')
    anchor_points = [(t / t_total * 100.0, v) for t, v in anchors]

    keys = [dod for dod, _volt in a106_tables['battery_profile_t2']]
    a106_polylines = {f'battery_profile_{temp}': _polyline(a106_tables[f'battery_profile_{temp}'])
                      for temp in BATTERY_TABLES}

    def measured_raw(dod):
        return _v_at_anchors(anchor_points, dod)

    # t2 first (the measured curve), then t2 + interpolated a106 thermal deltas.
    raw = {'t2': [(dod, measured_raw(dod)) for dod in keys]}
    for temp in ('t0', 't1', 't3'):
        src_keys, src_volts = a106_polylines[f'battery_profile_{temp}']
        ref_keys, ref_volts = a106_polylines['battery_profile_t2']
        raw[temp] = [(dod, measured_raw(dod)
                      + _interp(src_keys, src_volts, dod)
                      - _interp(ref_keys, ref_volts, dod))
                     for dod in keys]

    tables = {}
    for temp in BATTERY_TABLES:
        tables[f'battery_profile_{temp}'] = _monotonize(raw[temp])

    # R tables: a106 R scale x 0.85 with a 110 mOhm floor, voltages re-tagged to
    # the new ZCV rows positionally (a106 convention: R row voltage == battery
    # profile row voltage).
    for temp in R_TABLES:
        src = a106_tables[f'r_profile_{temp}']
        new_rows = tables[f'battery_profile_{temp}']
        if len(src) != len(new_rows):
            raise ValueError(f'r_profile_{temp}: a106 source has {len(src)} rows, '
                             f'expected the 75-row battery profile')
        tables[f'r_profile_{temp}'] = [
            (max(R_FLOOR, int(round(resistance * R_SCALE))), volt)
            for (resistance, _src_volt), (_dod, volt) in zip(src, new_rows)
        ]
    return tables


def self_checks(tables):
    """The §5.6-6/§10.3 structural contract; prints one PASS line per check."""
    lines = []
    battery = {temp: tables[f'battery_profile_{temp}'] for temp in BATTERY_TABLES}
    for temp, rows in battery.items():
        if len(rows) != 75:
            raise AssertionError(f'battery_profile_{temp}: {len(rows)} rows != 75')
    key_sets = [tuple(d for d, _ in rows) for rows in battery.values()]
    if any(key_sets[i] != key_sets[0] for i in range(1, 4)):
        raise AssertionError('battery_profile_t0..t3 DOD key multisets differ')
    keys = key_sets[0]
    if keys[0] != 0 or keys[-1] != 100:
        raise AssertionError(f'DOD keys must span 0..100, got {keys[0]}..{keys[-1]}')
    lines.append(f'PASS 75 rows x4 battery tables, aligned DOD keys '
                 f'(0..{keys[-2]}, ... x{keys.count(100)}x100, first 0, last 100)')
    for temp, rows in battery.items():
        volts = [v for _, v in rows]
        if any(a <= b for a, b in zip(volts, volts[1:])):
            raise AssertionError(f'battery_profile_{temp}: voltages not strictly decreasing')
    lines.append('PASS strict voltage decrease in all four battery tables')
    for temp, rows in tables.items():
        lo = min(v for _, v in rows)
        hi = max(v for _, v in rows)
        lines.append(f'PASS { "battery" if temp.startswith("battery") else "r" }_profile'
                     f'_{temp.split("_")[-1]}: 75 rows, {lo}..{hi}')
    for temp in R_TABLES:
        rows = tables[f'r_profile_{temp}']
        if len(rows) != 75:
            raise AssertionError(f'r_profile_{temp}: {len(rows)} rows != 75')
        bad = [r for r, _ in rows if not R_FLOOR <= r <= 800]
        if bad:
            raise AssertionError(f'r_profile_{temp}: resistances outside [110, 800]: {bad}')
        battery_rows = tables[f'battery_profile_{temp}']
        for (r, volt), (_d, b_volt) in zip(rows, battery_rows):
            if volt != b_volt:
                raise AssertionError(f'r_profile_{temp}: R row voltage {volt} != battery '
                                     f'row voltage {b_volt} (retag contract)')
    lines.append('PASS r_profile_t0..t3: 75 rows, R in [110, 800], voltages retagged')
    print('\n'.join(lines))


def emit(tables):
    """Render the eight array bodies as C row initializers (tab-separated)."""
    out = []
    for temp in BATTERY_TABLES:
        for dod, volt in tables[f'battery_profile_{temp}']:
            out.append(f'{{\t{dod}\t,\t{volt}\t}},\n')
        out.append('\n')
    for temp in R_TABLES:
        for resistance, volt in tables[f'r_profile_{temp}']:
            out.append(f'{{\t{resistance}\t,\t{volt}\t}},\n')
        out.append('\n')
    return ''.join(out).rstrip('\n') + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('a106_header', type=Path,
                        help='pristine a106 cust_battery_meter_table.h (prepared tree copy)')
    parser.add_argument('--anchors', type=Path, default=DEFAULT_ANCHORS,
                        help='committed anchor CSV (default: %(default)s)')
    parser.add_argument('--out', type=Path, default=None,
                        help='write the initializers here instead of stdout')
    args = parser.parse_args(argv)

    a106_tables = parse_profile_header(args.a106_header.read_text())
    t_total, anchors = load_anchors(args.anchors)
    tables = generate(a106_tables, anchors, t_total)
    self_checks(tables)
    text = emit(tables)
    if args.out is None:
        sys.stdout.write(text)
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
        print(f'wrote {args.out}')


if __name__ == '__main__':
    main()
