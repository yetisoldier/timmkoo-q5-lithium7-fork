#!/usr/bin/env python3
"""Host test for the D49 gauge tables — the §10.3 table contract (OQ-3).

Parses the PATCHED board headers out of the prepared kernel tree and fails
the build unless every gate below holds (spec §10.3):

  G1  battery_profile_t0..t3: 75 rows each; DOD key multisets identical across
      all four and equal to the committed key list (the pristine a106 t2 keys,
      0,2,3,5,6,8,10,11,13,...); first key 0, last key 100.
  G2  voltages strictly decrease row-to-row within each battery table (no
      flats, no duplicate-voltage rows — kills the upstream div-zero hazard).
  G3  endpoints: t2 row0 in [4210, 4240] mV; t2 last row in [3300, 3410] mV;
      every t0..t3 row in [3000, 4245] mV.
  G4  thermal ordering per row. NOTE (recorded deviation): the spec's literal
      band "{t0,t1} <= t2 <= t3 within ±2 mV" is unsatisfiable even against
      Appendix B itself — the a106 donor polylines cross in the knee/tail and
      at isolated keys (measured: t0-t2 = +3 at DOD keys 6,65..78; t2-t3 = +3
      at keys 46,54,59; t2-t3 up to +22 in the 100-DOD tail), and the §5.6-3
      strict-decrease walk reshapes the tail rows on top of that. What
      Appendix B verifiably satisfies, and what §5.6-4/ADR-OQ3-3 actually
      construct, is the donor-following envelope implemented here:
        G4a every tN-t2 row delta (tN in {t0,t1,t3}) within [-80, +30] mV;
        G4b top shelf (DOD <= 13, where §6.2 states the direction): t3 >=
            t2 + 3 (the §6.2 "+5..9 mV" warmer band with a 2 mV rounding
            margin) and t0, t1 <= t2 + 3 (colder never hotter, bounded by
            the donor maximum — see the COLD_TOP_SHELF_MAX comment below).
  G5  r_profile_t0..t3: 75 rows; resistances in [110, 800]; every R row's
      voltage equals the same-index battery row voltage of its temperature
      (the retag contract).
  G6  VALUE-LOCK: re-run the §5.6 generator (build/gen_gauge_tables.py) from
      the committed anchor CSV and the pristine a106 header parsed from this
      same prepared tree's a106/ copy, and require the emitted eight tables
      to equal the patched header's eight tables exactly (the anti-typo gate).
  G7  NTC table (both variants) and the two 75-row *_temperature zero buffers
      untouched vs the a106 file (brace-section extraction; per-name
      extraction counts are pinned — 2 NTC variants, 1+1 zero buffers — so
      a regex drift can never degrade this gate into a vacuous pass, Karen
      OQ-3 D-2).
  G8  q5/power/cust_battery_meter.h: FG_METER_RESISTANCE 0, CUST_R_SENSE 200
      in the #else branch, CAR_TUNE_VALUE 94, AGING_TUNING_VALUE 103,
      CUST_TRACKING_POINT 14, wake thresholds 3600/3500/5400/300/30 unchanged
      from the a106/D4 state; all eight Q_MAX_* defines equal and in {2000}
      (uniform rule, §6.3) — until the CAL-1 decision rule changes it.
  G9  no other content delta in either file vs a106 + D4: the table header is
      byte-identical to a106 outside the eight array-initializer regions, and
      cust_battery_meter.h equals a106 with EXACTLY the D4.patch hunk applied
      (proven by applying D4.patch to a fresh copy of the a106 file). A
      line-oriented difference summary is printed for the build log.

Run:  python3 build/test_gauge_tables.py <prepared-kernel-tree>
(the build chain runs it before the zImage build; spec §10.2-3).
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_gauge_tables as gen

REL_TABLE = 'arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h'
REL_METER = 'arch/arm/mach-mt6582/q5/power/cust_battery_meter.h'
REL_A106_TABLE = 'arch/arm/mach-mt6582/a106/power/cust_battery_meter_table.h'
REL_A106_METER = 'arch/arm/mach-mt6582/a106/power/cust_battery_meter.h'

ARRAYS = [('BATTERY_PROFILE_STRUC', f'battery_profile_{t}') for t in gen.BATTERY_TABLES] + \
         [('R_PROFILE_STRUC', f'r_profile_{t}') for t in gen.R_TABLES]

# G4 envelope bounds (see docstring NOTE) and top-shelf direction constants.
THERMAL_DELTA_MIN = -80
THERMAL_DELTA_MAX = 30
TOP_SHELF_MAX_DOD = 13
T3_TOP_SHELF_MIN = 3    # §6.2 "+5..9 mV" warmer band minus 2 mV rounding margin
# Colder-never-hotter on the top shelf, bounded by the donor itself: the a106
# t0/t2 polylines cross at DOD keys 5-6 (t0 up to +3 mV above t2 there), so a
# literal "tN <= t2" fails on Appendix B; +3 is the measured donor maximum.
COLD_TOP_SHELF_MAX = 3


def _strip_array_regions(text):
    """Remove the eight array initializer regions (decl line -> closing };)."""
    for struct, name in ARRAYS:
        pattern = rf'{struct} {name}\[\] =\n\{{.*?\n\}};'
        text, n = re.subn(pattern, f'REGION({name})\n', text, flags=re.S)
        if n != 1:
            raise AssertionError(f'{name}: expected exactly 1 array region, found {n}')
    return text


def _extract_regions(text, struct, name):
    # `=\s*\{` matches both initializer styles: same-line `= {` (the NTC
    # variants) and next-line `=\n{` (the zero-buffer tables). The old `= \{`
    # form only matched the NTC style, so the zero-buffer comparison silently
    # compared 0 regions on both sides and passed vacuously (Karen OQ-3 D-2).
    # Callers pin the expected extraction count, so a pattern drift that
    # extracts 0 regions now fails loudly instead of comparing empty to empty.
    return re.findall(rf'{struct} {name}\[\] =\s*\{{(.*?)\}};', text, re.S)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('kernel', type=Path, help='prepared kernel tree (post-series)')
    args = parser.parse_args()

    q5_table_text = (args.kernel / REL_TABLE).read_text()
    a106_table_text = (args.kernel / REL_A106_TABLE).read_text()
    q5_meter_text = (args.kernel / REL_METER).read_text()
    a106_meter_text = (args.kernel / REL_A106_METER).read_text()

    # The tree MUST already carry the D49 patch — fail loudly on an unpatched
    # tree (the D5-era verbatim clone) instead of emitting confusing gate errors.
    if q5_table_text == a106_table_text:
        raise AssertionError('D49 not applied: q5 table is still the verbatim a106 clone')

    q5 = gen.parse_profile_header(q5_table_text)
    a106 = gen.parse_profile_header(a106_table_text)

    # ---------------------------------------------------------------- G1
    keys = None
    for temp in gen.BATTERY_TABLES:
        rows = q5[f'battery_profile_{temp}']
        assert len(rows) == 75, f'battery_profile_{temp}: {len(rows)} rows != 75'
        table_keys = [d for d, _ in rows]
        if keys is None:
            keys = table_keys
        assert table_keys == keys, f'battery_profile_{temp}: DOD keys misaligned'
        assert keys[0] == 0 and keys[-1] == 100, f'battery_profile_{temp}: key span {keys[0]}..{keys[-1]}'
    a106_keys = [d for d, _ in a106['battery_profile_t2']]
    assert keys == a106_keys, 'patched key multiset != committed (a106 t2) key list'
    assert keys[:9] == [0, 2, 3, 5, 6, 8, 10, 11, 13], 'committed key list prefix changed'
    print(f'PASS G1: 75 rows x4, keys == committed a106-t2 list '
          f'(0..98 distinct + 100 x{keys.count(100)}), span 0..100')

    # ---------------------------------------------------------------- G2
    for temp in gen.BATTERY_TABLES:
        volts = [v for _, v in q5[f'battery_profile_{temp}']]
        bad = [i for i in range(74) if volts[i] <= volts[i + 1]]
        assert not bad, f'battery_profile_{temp}: not strictly decreasing at rows {bad[:5]}'
    print('PASS G2: strict voltage decrease in battery_profile_t0..t3 '
          '(no flats, no duplicate-voltage rows)')

    # ---------------------------------------------------------------- G3
    t2_first, t2_last = q5['battery_profile_t2'][0][1], q5['battery_profile_t2'][-1][1]
    assert 4210 <= t2_first <= 4240, f't2 row0 {t2_first} outside [4210, 4240]'
    assert 3300 <= t2_last <= 3410, f't2 last row {t2_last} outside [3300, 3410]'
    for temp in gen.BATTERY_TABLES:
        out = [(d, v) for d, v in q5[f'battery_profile_{temp}'] if not 3000 <= v <= 4245]
        assert not out, f'battery_profile_{temp}: rows outside [3000, 4245]: {out[:3]}'
    print(f'PASS G3: t2 endpoints {t2_first}..{t2_last} in band; all rows in [3000, 4245]')

    # ---------------------------------------------------------------- G4
    # See module docstring NOTE: envelope + top-shelf direction (the spec's
    # literal per-row band contradicts Appendix B; deviation recorded in the
    # Forge report §"Deviations").
    for name in ('t0', 't1', 't3'):
        deltas = [vn - v2 for (_d, vn), (_e, v2)
                  in zip(q5[f'battery_profile_{name}'], q5['battery_profile_t2'])]
        bad = [j for j, d in enumerate(deltas) if not THERMAL_DELTA_MIN <= d <= THERMAL_DELTA_MAX]
        assert not bad, f'thermal envelope: battery_profile_{name} vs t2 rows {bad[:5]}'
    shelf = [j for j, d in enumerate(keys) if d <= TOP_SHELF_MAX_DOD]
    t3_up = [q5['battery_profile_t3'][j][1] - q5['battery_profile_t2'][j][1] for j in shelf]
    assert all(d >= T3_TOP_SHELF_MIN for d in t3_up), f't3 top-shelf deltas {t3_up} < {T3_TOP_SHELF_MIN}'
    for name in ('t0', 't1'):
        over = [j for j in shelf if q5[f'battery_profile_{name}'][j][1]
                > q5['battery_profile_t2'][j][1] + COLD_TOP_SHELF_MAX]
        assert not over, f'{name} hotter than t2 at top shelf rows {over}'
    print(f'PASS G4: thermal envelope [-80,+30] over all rows; top shelf DOD<=13 '
          f't3-t2 = {t3_up[0]}..{t3_up[-1]} >= {T3_TOP_SHELF_MIN}, t0/t1 <= t2+{COLD_TOP_SHELF_MAX}')

    # ---------------------------------------------------------------- G5
    for temp in gen.R_TABLES:
        rows = q5[f'r_profile_{temp}']
        assert len(rows) == 75, f'r_profile_{temp}: {len(rows)} rows != 75'
        out = [r for r, _ in rows if not 110 <= r <= 800]
        assert not out, f'r_profile_{temp}: resistances outside [110, 800]: {out[:5]}'
        for i, ((r, volt), (_d, b_volt)) in enumerate(zip(rows, q5[f'battery_profile_{temp}'])):
            assert volt == b_volt, (f'r_profile_{temp} row {i}: R voltage {volt} != battery '
                                    f'row voltage {b_volt} (retag contract)')
    print('PASS G5: r_profile_t0..t3 75 rows each, R in [110, 800], voltages retagged')

    # ---------------------------------------------------------------- G6
    t_total, anchors = gen.load_anchors(gen.DEFAULT_ANCHORS)
    expected = gen.generate(a106, anchors, t_total)
    for name, rows in expected.items():
        assert q5[name] == rows, (f'value-lock: {name} differs from the §5.6 '
                                  f're-derivation (first diff row '
                                  f'{next((i, q5[name][i], rows[i]) for i in range(75) if q5[name][i] != rows[i])})')
    print(f'PASS G6: value-lock — all eight tables equal the §5.6 re-derivation '
          f'from {gen.DEFAULT_ANCHORS.name} + pristine a106 ({len(anchors)} anchors)')

    # ---------------------------------------------------------------- G7
    # Karen OQ-3 D-2: the per-name extraction counts are pinned below, so a
    # pattern drift that extracts 0 regions on both sides can never again
    # degrade G7 into a vacuous `[] == []` pass (the zero buffers were hit
    # exactly that way by the old same-line-brace-only pattern).
    for struct, name, expected in (
            ('BATT_TEMPERATURE', 'Batt_Temperature_Table', 2),           # NTC_10/NTC_47 variants
            ('BATTERY_PROFILE_STRUC', 'battery_profile_temperature', 1),  # zero buffer
            ('R_PROFILE_STRUC', 'r_profile_temperature', 1)):            # zero buffer
        a106_regions = _extract_regions(a106_table_text, struct, name)
        q5_regions = _extract_regions(q5_table_text, struct, name)
        assert len(a106_regions) == len(q5_regions) == expected, \
            (f'G7: {name}: extracted {len(a106_regions)} a106 / {len(q5_regions)} '
             f'q5 region(s), expected {expected}')
        assert q5_regions == a106_regions, (f'G7: {name} region(s) changed vs a106 '
                                            f'({len(a106_regions)} -> {len(q5_regions)})')
    print('PASS G7: NTC table (both variants) + battery/r_profile_temperature '
          'zero buffers (2+1+1 regions extracted) byte-identical to a106')

    # ---------------------------------------------------------------- G8
    def define(name):
        m = re.search(rf'^#define {re.escape(name)}\s+(\d+)', q5_meter_text, re.M)
        assert m, f'cust_battery_meter.h: {name} not found'
        return int(m.group(1))

    checks = {
        'FG_METER_RESISTANCE': 0,
        'CAR_TUNE_VALUE': 94,
        'AGING_TUNING_VALUE': 103,
        'CUST_TRACKING_POINT': 14,
        'VBAT_NORMAL_WAKEUP': 3600,
        'VBAT_LOW_POWER_WAKEUP': 3500,
        'NORMAL_WAKEUP_PERIOD': 5400,
        'LOW_POWER_WAKEUP_PERIOD': 300,
        'CLOSE_POWEROFF_WAKEUP_PERIOD': 30,
    }
    for name, want in checks.items():
        got = define(name)
        assert got == want, f'cust_battery_meter.h: {name} = {got}, expected {want}'
    else_branch = re.search(r'#else\s*\n(#define CUST_R_SENSE\s+200)\s*\n#endif', q5_meter_text)
    assert else_branch, 'cust_battery_meter.h: CUST_R_SENSE 200 not in the #else branch'
    qmax = [define(f'Q_MAX_{suffix}') for suffix in
            ('POS_50', 'POS_25', 'POS_0', 'NEG_10',
             'POS_50_H_CURRENT', 'POS_25_H_CURRENT', 'POS_0_H_CURRENT', 'NEG_10_H_CURRENT')]
    assert all(v == qmax[0] for v in qmax), f'Q_MAX uniform rule violated: {qmax}'
    assert qmax[0] in (2000,), f'Q_MAX common value {qmax[0]} not in the allowed set {{2000}}'
    print(f'PASS G8: meter parameters unchanged (FG_METER_RESISTANCE 0, R_SENSE 200 '
          f'in #else, CAR_TUNE 94, AGING 103, TRACKING 14, wake 3600/3500/5400/300/30); '
          f'Q_MAX_* uniform {qmax[0]}')

    # ---------------------------------------------------------------- G9
    a106_table_stripped = _strip_array_regions(a106_table_text)
    q5_table_stripped = _strip_array_regions(q5_table_text)
    assert a106_table_stripped == q5_table_stripped, \
        'G9: table header differs from a106 outside the eight initializer regions'
    # meter.h: exactly the D4 hunk — apply D4.patch onto a fresh a106 copy.
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        meter_dir = td / 'arch/arm/mach-mt6582/q5/power'
        meter_dir.mkdir(parents=True)
        (meter_dir / 'cust_battery_meter.h').write_text(a106_meter_text)
        subprocess.run(['patch', '-p1', '--batch', '--quiet', '-i',
                        str(Path(__file__).resolve().parents[1] / 'patches/kernel/D4.patch'),
                        '-d', str(td)], check=True)
        d4_expected = (meter_dir / 'cust_battery_meter.h').read_text()
    assert q5_meter_text == d4_expected, \
        'G9: cust_battery_meter.h is not exactly a106 + D4.patch'
    print('PASS G9: table header byte-identical to a106 outside the eight arrays; '
          'meter header == a106 + D4.patch exactly')

    # ------------------------------------------------- §10.3-9 difference summary
    print('D49 table delta summary (build-log form):')
    for temp in gen.BATTERY_TABLES:
        for kind in ('battery_profile', 'r_profile'):
            name = f'{kind}_{temp}'
            old0, oldz = a106[name][0], a106[name][-1]
            new0, newz = q5[name][0], q5[name][-1]
            print(f'  {name}: ({old0[0]},{old0[1]})..({oldz[0]},{oldz[1]}) -> '
                  f'({new0[0]},{new0[1]})..({newz[0]},{newz[1]}), 75 rows')
    print('  cust_battery_meter.h: D4 Q_MAX uniform 2000 comment+defines only; '
          'wake/tracking constants byte-identical to a106')
    print('PASS: D49 gauge tables satisfy the §10.3 contract (G1-G9)')


if __name__ == '__main__':
    main()
