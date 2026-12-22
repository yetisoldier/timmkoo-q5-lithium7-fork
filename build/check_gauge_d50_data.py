#!/usr/bin/env python3
"""D50 data-lock gate — OEM Q5-WV8.02 factory gauge tables.

Runs on the prepared post-series d50 kernel tree BEFORE the zImage build
(the d50 block in build/75_kernel_delta_coherent_dma.sh).  It is a data-only
gate: no compiler, no device access.  It fails the build on any of:

  D1  all eight factory arrays exactly equal the pinned OEM JSON rows
      (104 rows/table; four selectors byte-identical in the readback);
  D2  both *_temperature scratch arrays are exactly 104 zero rows;
  D3  table structural contract: DOD nondecreasing 0..100, OEM duplicate
      keys 19/58/96 preserved, strict voltage decrease, and every R row
      voltage equals the same-index battery row voltage;
  D4  exact exhaustive first-match division-precondition proof.  The real
      driver bodies in drivers/power/mediatek/battery_meter.c use
      "first i with (profile[i] <= key <= profile[i+1])" and divide by
      (profile[i+1].voltage - profile[i].voltage) or
      (profile[i+1].percentage - profile[i].percentage).  We enumerate every
      integer DOD/capacity 0..100 and every integer mV in [last,first] and
      assert the first matched segment has non-zero width (negative fixtures
      prove the proof fires);
  D5  cust_battery_meter.h is byte-identical to the D47/D4 pin and all eight
      Q_MAX_* values remain 2000 (Bob final addendum);
  D6  scope: outside the ten managed array regions the header is
      byte-identical to the a106/D47 clone, and the D50 patch's file set is
      exactly the board table header (no defconfig);
  D7  supersession: the table is no longer a verbatim a106 clone.

Old D47 (the a106 clone) fails D1 by construction; --self-test proves that
plus changed-sample, wrong-scratch-length, R-voltage-mismatch and zero-width
negative fixtures are all rejected.

Run:
    python3 build/check_gauge_d50_data.py KERNEL_TREE [--patch PATCH]
    python3 build/check_gauge_d50_data.py KERNEL_TREE --self-test
"""
import argparse
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_gauge_tables_d50 as gen

REL_TABLE = gen.TABLE_REL
REL_A106_TABLE = 'arch/arm/mach-mt6582/a106/power/cust_battery_meter_table.h'
REL_METER = 'arch/arm/mach-mt6582/q5/power/cust_battery_meter.h'
REL_DRIVER = 'drivers/power/mediatek/battery_meter.c'

# D47/D4 meter header pin: D50 must not touch Q_MAX or any other meter define.
D47_METER_SHA256 = 'df09d6dc7d5ad9d4bbeffc2b3eed16bdfbf5769bfca88842c44f31810c02cfe1'
Q_MAX_EXPECTED = 2000
Q_MAX_NAMES = ('Q_MAX_POS_50', 'Q_MAX_POS_25', 'Q_MAX_POS_0', 'Q_MAX_NEG_10',
               'Q_MAX_POS_50_H_CURRENT', 'Q_MAX_POS_25_H_CURRENT',
               'Q_MAX_POS_0_H_CURRENT', 'Q_MAX_NEG_10_H_CURRENT')

BATTERY_TABLES = gen.BATTERY_TABLES
R_TABLES = gen.R_TABLES


def _first_match_index(rows, key, column):
    """Exact copy of the driver's first-match loop (saddles-1 segments)."""
    for i in range(len(rows) - 1):
        low, high = rows[i][column], rows[i + 1][column]
        if column == 0:
            if low <= key <= high:
                return i
        elif low >= key >= high:
            return i
    return None


def _prove_keyed(rows, label):
    """DOD/capacity 0..100: every first match must have non-zero DOD width."""
    for key in range(0, 101):
        i = _first_match_index(rows, key, 0)
        if i is None:
            raise AssertionError(f'{label}: no first match for DOD/capacity {key}')
        if rows[i + 1][0] - rows[i][0] <= 0:
            raise AssertionError(
                f'{label}: zero-width first-match segment for DOD/capacity {key} '
                f'at rows {i}/{i + 1}: {rows[i]} -> {rows[i + 1]}')


def _prove_voltage(rows, label):
    """Every integer mV in [last,first]: first match must have non-zero width."""
    first = rows[0][1]
    last = rows[-1][1]
    if first <= last:
        raise AssertionError(f'{label}: voltage table is not strictly decreasing')
    for voltage in range(last, first + 1):
        i = _first_match_index(rows, voltage, 1)
        if i is None:
            raise AssertionError(f'{label}: no first match for {voltage} mV')
        if rows[i][1] - rows[i + 1][1] <= 0:
            raise AssertionError(
                f'{label}: zero-width first-match voltage segment for {voltage} mV '
                f'at rows {i}/{i + 1}: {rows[i]} -> {rows[i + 1]}')


def prove_no_zero_divisor(battery, r):
    """Return (dod_points, voltage_points) after the exhaustive proof."""
    _prove_keyed(battery, 'battery')
    _prove_voltage(battery, 'battery')
    _prove_voltage(r, 'r')
    return 101, battery[0][1] - battery[-1][1] + 1


def _assert_factory_equal(actual, expected, name):
    if actual == expected:
        return
    first = next((i for i in range(min(len(actual), len(expected)))
                  if actual[i] != expected[i]), None)
    raise AssertionError(
        f'{name}: not equal to pinned OEM rows (actual {len(actual)} rows, '
        f'expected {len(expected)} rows; first diff at {first}: '
        f'{actual[first] if first is not None else "length"} != '
        f'{expected[first] if first is not None else "length"})')


def check_meter(meter_text):
    if gen.sha256_bytes(meter_text.encode()) != D47_METER_SHA256:
        raise AssertionError('cust_battery_meter.h differs from the D47/D4 pin '
                             '(D50 may not touch Q_MAX or any meter define)')
    found = dict(re.findall(r'^#define\s+(Q_MAX_\w+)\s+(\d+)\s*$', meter_text, re.M))
    missing = sorted(set(Q_MAX_NAMES) - set(found))
    extra = sorted(set(found) - set(Q_MAX_NAMES))
    if missing or extra:
        raise AssertionError(f'Q_MAX define set changed: missing={missing} extra={extra}')
    bad = {name: int(found[name]) for name in Q_MAX_NAMES
           if int(found[name]) != Q_MAX_EXPECTED}
    if bad:
        raise AssertionError(f'Q_MAX values changed from {Q_MAX_EXPECTED}: {bad}')


def check_patch(patch_text):
    files = re.findall(r'^--- a/(.+)$', patch_text, re.M)
    if files != [REL_TABLE]:
        raise AssertionError(f'D50 patch file set {files} != [{REL_TABLE}]')
    if re.search(r'^--- a/arch/arm/configs/', patch_text, re.M):
        raise AssertionError('D50 patch must not touch arch/arm/configs/')


def check_header_pair(q5_text, a106_text, oem):
    q5 = gen.parse_header(q5_text)
    a106 = gen.parse_header(a106_text)

    # D1/D2: exact data lock.
    for struct, name in gen.FACTORY_ARRAYS:
        expected = oem['battery'] if name.startswith('battery_profile_') else oem['r']
        _assert_factory_equal(q5[name], expected, name)
        if len(q5[name]) != gen.ROW_COUNT:
            raise AssertionError(f'{name}: {len(q5[name])} rows != {gen.ROW_COUNT}')
    for struct, name in gen.SCRATCH_ARRAYS:
        _assert_factory_equal(q5[name], [(0, 0)] * gen.ROW_COUNT, name)
        if a106[name]:
            # Sanity: the a106/D47 clone really is the 75-row base we compare
            # against; a drifted base would make the scope gate meaningless.
            if len(a106[name]) != 75:
                raise AssertionError(f'{name}: a106 base has {len(a106[name])} rows, '
                                     f'expected the D47 75-row clone')

    # D3/D4: structural contract and the division-precondition proof.
    for temp in BATTERY_TABLES:
        battery = q5[f'battery_profile_{temp}']
        r = q5[f'r_profile_{temp}']
        gen.validate_oem_tables(battery, r)
    dod_points, voltage_points = prove_no_zero_divisor(
        q5['battery_profile_t2'], q5['r_profile_t2'])

    # D6: scope — everything outside the ten regions equals the a106/D47 clone.
    if gen.sha256_bytes(a106_text.encode()) != gen.D47_TABLE_SHA256:
        raise AssertionError('a106 base table is not the pinned D47 clone')
    if gen.strip_regions(q5_text) != gen.strip_regions(a106_text):
        raise AssertionError('table header changed outside the ten managed arrays')
    # D7: supersession — no longer a verbatim clone.
    if q5_text == a106_text:
        raise AssertionError('D50 not applied: table is still the a106/D47 clone')
    return dod_points, voltage_points


def check_driver_contract(driver_text):
    """Tie the proof assumptions to the real scalar interpolation bodies."""
    if driver_text.count('for (i = 0; i < saddles - 1; i++)') < 4:
        raise AssertionError('battery_meter.c: first-match interpolation loops missing')
    if driver_text.count('((profile_p + i)->voltage) - ((profile_p + i + 1)->voltage)') < 4:
        raise AssertionError('battery_meter.c: voltage-width divisors missing')
    if driver_text.count('((profile_p + i + 1)->percentage) - ((profile_p + i)->percentage)') < 2:
        raise AssertionError('battery_meter.c: percentage-width divisors missing')


def run_checks(root, patch=None, oem_path=gen.DEFAULT_JSON):
    root = Path(root)
    oem = gen.load_oem_tables(oem_path)
    q5_text = (root / REL_TABLE).read_text()
    a106_text = (root / REL_A106_TABLE).read_text()
    meter_text = (root / REL_METER).read_text()
    driver_text = (root / REL_DRIVER).read_text()

    dod_points, voltage_points = check_header_pair(q5_text, a106_text, oem)
    check_meter(meter_text)
    check_driver_contract(driver_text)
    if patch is not None:
        check_patch(Path(patch).read_text())

    print(f'PASS D1: eight factory arrays == pinned OEM JSON 104-row copies '
          f'({"/".join(gen.SELECTORS)} identical)')
    print('PASS D2: battery_profile_temperature + r_profile_temperature = 104 zero rows')
    print('PASS D3: DOD nondecreasing 0..100, duplicates 19/58/96 preserved, '
          'voltages strictly decreasing, R row voltages aligned')
    print(f'PASS D4: exhaustive first-match division proof: {dod_points} DOD/capacity '
          f'keys + {voltage_points} integer mV per battery/R table, no zero-width segment')
    print(f'PASS D5: cust_battery_meter.h == D47/D4 pin; Q_MAX_* = '
          f'{Q_MAX_EXPECTED} x{len(Q_MAX_NAMES)}')
    print('PASS D6: table byte-identical to the a106/D47 clone outside the ten '
          'regions' + (f'; patch file set == {REL_TABLE}' if patch else ''))
    print('PASS D7: D50 supersedes the verbatim a106 table clone')
    print('PASS: D50 data-lock gate (D1-D7)')


def _write_tree(root, table_text, a106_text, meter_text, driver_text):
    root = Path(root)
    (root / REL_TABLE).parent.mkdir(parents=True, exist_ok=True)
    (root / REL_A106_TABLE).parent.mkdir(parents=True, exist_ok=True)
    (root / REL_METER).parent.mkdir(parents=True, exist_ok=True)
    (root / REL_DRIVER).parent.mkdir(parents=True, exist_ok=True)
    (root / REL_TABLE).write_text(table_text)
    (root / REL_A106_TABLE).write_text(a106_text)
    (root / REL_METER).write_text(meter_text)
    (root / REL_DRIVER).write_text(driver_text)


def _expect_rejected(root, label, patch=None):
    try:
        run_checks(root, patch=patch)
    except AssertionError:
        print(f'PASS negative fixture rejected: {label}')
        return
    raise AssertionError(f'negative fixture NOT rejected: {label}')


def self_test(root):
    root = Path(root)
    oem = gen.load_oem_tables()
    q5_text = (root / REL_TABLE).read_text()
    a106_text = (root / REL_A106_TABLE).read_text()
    meter_text = (root / REL_METER).read_text()
    driver_text = (root / REL_DRIVER).read_text()

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        _write_tree(tmp, q5_text, a106_text, meter_text, driver_text)
        run_checks(tmp)  # positive control

        # Old D47 (verbatim a106 clone) must fail the D50 data equality gate.
        _write_tree(tmp, a106_text, a106_text, meter_text, driver_text)
        _expect_rejected(tmp, 'old D47/a106 clone (D1 data equality)')

        # Changed sample: one factory voltage off by 1 mV.
        rows = list(oem['battery'])
        rows[0] = (rows[0][0], rows[0][1] + 1)
        mutated = gen.replace_region(q5_text, 'BATTERY_PROFILE_STRUC',
                                     'battery_profile_t0', rows)
        _write_tree(tmp, mutated, a106_text, meter_text, driver_text)
        _expect_rejected(tmp, 'changed battery sample')

        # Wrong scratch length: 103 zero rows instead of 104.
        mutated = gen.replace_region(q5_text, 'BATTERY_PROFILE_STRUC',
                                     'battery_profile_temperature', [(0, 0)] * 103)
        _write_tree(tmp, mutated, a106_text, meter_text, driver_text)
        _expect_rejected(tmp, 'wrong scratch length (103)')

        # R voltage mismatch: R row voltage no longer equals battery row voltage.
        rows = list(oem['r'])
        rows[5] = (rows[5][0], rows[5][1] + 1)
        mutated = gen.replace_region(q5_text, 'R_PROFILE_STRUC',
                                     'r_profile_t0', rows)
        _write_tree(tmp, mutated, a106_text, meter_text, driver_text)
        _expect_rejected(tmp, 'R voltage mismatch')

        # Zero-width first-match fixtures must trip the proof itself.
        try:
            prove_no_zero_divisor([(0, 4000), (0, 3900), (100, 3800)],
                                  [(1, 4000), (1, 3900), (1, 3800)])
        except AssertionError:
            print('PASS negative fixture rejected: zero-width DOD first match')
        else:
            raise AssertionError('zero-width DOD fixture NOT rejected')
        try:
            prove_no_zero_divisor([(0, 4000), (50, 4000), (100, 3800)],
                                  [(1, 4000), (1, 4000), (1, 3800)])
        except AssertionError:
            print('PASS negative fixture rejected: zero-width voltage first match')
        else:
            raise AssertionError('zero-width voltage fixture NOT rejected')

    print('PASS: D50 data-lock self-test (positive control + six negatives)')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('kernel', type=Path, help='prepared post-series d50 kernel tree')
    parser.add_argument('--patch', type=Path, default=None,
                        help='D50 patch to scope-check (optional)')
    parser.add_argument('--self-test', action='store_true',
                        help='run the positive control and negative fixtures')
    args = parser.parse_args(argv)
    if args.self_test:
        self_test(args.kernel)
    else:
        run_checks(args.kernel, patch=args.patch)


if __name__ == '__main__':
    main()
