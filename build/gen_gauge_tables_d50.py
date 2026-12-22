#!/usr/bin/env python3
"""Deterministic D50 OEM Q5-WV8.02 factory gauge-table generator.

The D50 candidate is a *data-only* transplant of the factory calibration read
back from the signed-off Q5-WV8.02 boot image.  It changes exactly ten array
initializers in the Q5 board header:

  * battery_profile_t0..t3   -> the OEM 104-row <DOD,mV> table (all four copies
                               are byte-identical in the OEM readback)
  * r_profile_t0..t3         -> the OEM 104-row <R,mV> table (likewise one copy)
  * battery_profile_temperature, r_profile_temperature
                             -> resized to 104 zero rows (writable runtime
                               scratch buffers; the constructors fill them
                               through fgauge_get_saddles())

Everything else (including all eight Q_MAX_* defines in cust_battery_meter.h)
is untouched.  This first isolated candidate deliberately keeps the installed
Lithium 2000 mAh Q_MAX values (Bob's final addendum to
.specs/hera-d50-oem-implementation.md); the OEM dump's 1800 mAh values are not
a measured rating and are not used here.

Determinism: no wall-clock, randomness, locale or environment input; the JSON
fixture is checked against a pinned SHA-256 and the input header against the
pinned clean-D47 SHA-256.  Emitting the same inputs always produces the same
header and patch bytes.

Run:
    gen_gauge_tables_d50.py D47_HEADER [--json FILE]
        [--header-out FILE] [--patch-out FILE]

The module is importable; build/check_gauge_d50_data.py reuses load_oem_tables,
parse_header and the validity proofs for the data-lock gate.
"""
import argparse
import difflib
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_JSON = REPO / 'patches/kernel/calibration/oem-wv802-gauge-tables.json'
TABLE_REL = 'arch/arm/mach-mt6582/q5/power/cust_battery_meter_table.h'

# Pinned provenance (see patches/kernel/calibration/*.provenance.txt).
PINNED_JSON_SHA256 = 'd41acdcdf57d913edd672102ff7229107bc452416b1edacdc7abb19a87b34329'
PINNED_BOOT_SHA256 = '510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2'
# The pristine D47/a106 clone this generator is allowed to rewrite.
D47_TABLE_SHA256 = 'a3a3eda87934da6b0765639a6223507ff1b2226d547c4a5016886ded22dcabba'

ROW_COUNT = 104
SELECTORS = ('0', '25', '50', '110')
BATTERY_TABLES = ('t0', 't1', 't2', 't3')
R_TABLES = BATTERY_TABLES
# OEM duplicate DOD keys are original and intentional (spec line 5).
DUPLICATE_DOD_KEYS = (19, 58, 96)

FACTORY_ARRAYS = ([('BATTERY_PROFILE_STRUC', f'battery_profile_{t}') for t in BATTERY_TABLES]
                  + [('R_PROFILE_STRUC', f'r_profile_{t}') for t in R_TABLES])
SCRATCH_ARRAYS = [('BATTERY_PROFILE_STRUC', 'battery_profile_temperature'),
                  ('R_PROFILE_STRUC', 'r_profile_temperature')]
REGION_ARRAYS = FACTORY_ARRAYS + SCRATCH_ARRAYS

PATCH_HEADER = """\
# D50 — OEM Q5-WV8.02 factory gauge-table transplant (boot-only calibration
# candidate). Spec: .specs/hera-d50-oem-implementation.md, including Bob's
# final addendum: implement only the table-header gauge data and the 104-row
# scratch sizing on D47; KEEP all eight Q_MAX values at the installed
# Lithium 2000.
# Input (pinned): oem-wv802-gauge-tables.json sha256
#   d41acdcdf57d913edd672102ff7229107bc452416b1edacdc7abb19a87b34329,
#   read back from the installed release image
#   deployment/v1.0.5-rollback-boot.img sha256
#   510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2
#   (Q5-WV8.02, Linux 3.4.67; provenance: adjacent inventory.py /
#   extract_oem_gauge.py over the signed-off OEM readback).
# Change: replaces ONLY the eight factory FGADC arrays with the pinned
#   104-row OEM copies (selectors 110/0/25/50 are byte-identical) and sizes
#   the two writable *_temperature scratch arrays to 104 zero rows. No C
#   code, no defconfig, no cust_battery_meter.h: Q_MAX_* stays 2000 x8.
# Invariants (build/check_gauge_d50_data.py): 104 rows/table; DOD
#   nondecreasing 0..100 with the OEM duplicate keys 19/58/96 preserved;
#   strict voltage decrease; R row voltage equals battery row voltage at
#   every index; exhaustive first-match division precondition proof over
#   DOD/capacity 0..100 and every integer mV in the table range; outside
#   these ten regions the header remains byte-identical to the D47 clone.
# Generator: build/gen_gauge_tables_d50.py (deterministic).
# Revert: drop the last line of build/kernel-d50.series and rebuild d47.
"""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_path(path):
    return sha256_bytes(Path(path).read_bytes())


def load_oem_tables(path=DEFAULT_JSON, verify_hash=True):
    """Load and validate the pinned OEM JSON -> {'battery': rows, 'r': rows}.

    The four raw selector copies must be byte-identical; the canonical copy,
    in the fixed SELECTORS order, is returned.  Validation is deliberately
    independent of the header gate so a bad fixture can never be laundered
    into a plausible-looking patch.
    """
    path = Path(path)
    data = path.read_bytes()
    digest = sha256_bytes(data)
    if verify_hash and digest != PINNED_JSON_SHA256:
        raise ValueError(f'{path}: sha256 {digest} != pinned {PINNED_JSON_SHA256}')
    doc = json.loads(data)

    if doc.get('row_count_per_table') != ROW_COUNT:
        raise ValueError(f'{path}: row_count_per_table {doc.get("row_count_per_table")} '
                         f'!= {ROW_COUNT}')
    by_selector = doc.get('tables_by_raw_selector') or {}
    if tuple(sorted(by_selector)) != tuple(sorted(SELECTORS)):
        raise ValueError(f'{path}: selectors {sorted(by_selector)} != {sorted(SELECTORS)}')

    canonical = by_selector[SELECTORS[0]]
    canonical_battery = [tuple(row) for row in canonical['depth_of_discharge_and_mv']]
    canonical_r = [tuple(row) for row in canonical['resistance_and_mv']]
    for selector in SELECTORS[1:]:
        other = by_selector[selector]
        if [tuple(row) for row in other['depth_of_discharge_and_mv']] != canonical_battery:
            raise ValueError(f'{path}: selector {selector} battery table differs from '
                             f'selector {SELECTORS[0]} (OEM copies must be identical)')
        if [tuple(row) for row in other['resistance_and_mv']] != canonical_r:
            raise ValueError(f'{path}: selector {selector} R table differs from '
                             f'selector {SELECTORS[0]} (OEM copies must be identical)')

    validate_oem_tables(canonical_battery, canonical_r)
    return {'battery': canonical_battery, 'r': canonical_r}


def validate_oem_tables(battery, r):
    """Structural contract the runtime interpolation relies on."""
    for name, rows in (('battery', battery), ('r', r)):
        if len(rows) != ROW_COUNT:
            raise ValueError(f'{name}: {len(rows)} rows != {ROW_COUNT}')
        for dod, value in rows:
            if not isinstance(dod, int) or not isinstance(value, int):
                raise ValueError(f'{name}: non-integer row {(dod, value)!r}')

    dod_keys = [dod for dod, _ in battery]
    if any(b < a for a, b in zip(dod_keys, dod_keys[1:])):
        raise ValueError('battery: DOD keys decrease (must never decrease)')
    if dod_keys[0] != 0 or dod_keys[-1] != 100:
        raise ValueError(f'battery: DOD span {dod_keys[0]}..{dod_keys[-1]} != 0..100')
    counts = {key: dod_keys.count(key) for key in set(dod_keys)}
    duplicates = tuple(sorted(k for k, n in counts.items() if n > 1))
    if duplicates != DUPLICATE_DOD_KEYS:
        raise ValueError(f'battery: duplicate DOD keys {duplicates} != '
                         f'expected OEM {DUPLICATE_DOD_KEYS}')
    if any(n != 2 for n in counts.values() if n > 1):
        raise ValueError('battery: a DOD key is triplicated')

    volts = [v for _, v in battery]
    bad = [i for i in range(len(volts) - 1) if volts[i] <= volts[i + 1]]
    if bad:
        raise ValueError(f'battery: voltages not strictly decreasing at rows {bad[:5]}')

    for i, ((res, r_volt), (_dod, b_volt)) in enumerate(zip(r, battery)):
        if r_volt != b_volt:
            raise ValueError(f'r row {i}: voltage {r_volt} != battery row voltage '
                             f'{b_volt} (OEM rows are aligned)')
        if not 1 <= res <= 100000:
            raise ValueError(f'r row {i}: implausible resistance {res}')


def parse_header(text):
    """Extract the ten D50-managed arrays from a board table header."""
    tables = {}
    for struct, name in REGION_ARRAYS:
        match = re.search(rf'{struct}\s+{name}\[\]\s*=\s*\{{(.*?)\}};', text, re.S)
        if match is None:
            raise ValueError(f'table {name} not found')
        pairs = re.findall(r'\{\s*(-?\d+)\s*,\s*(-?\d+)\s*\}', match.group(1))
        if not pairs:
            raise ValueError(f'table {name} parsed with zero rows')
        tables[name] = [(int(a), int(b)) for a, b in pairs]
    return tables


def render_rows(rows):
    """Render a C initializer body (leading newline; caller supplies the last)."""
    return '\n' + '\n'.join(f'{{\t{a}\t,\t{b}\t}},' for a, b in rows)


def replace_region(text, struct, name, rows):
    """Replace exactly one array initializer, leaving the rest byte-identical."""
    pattern = rf'({struct}\s+{name}\[\]\s*=\s*\{{)(.*?)(\n\}};)'
    new_text, count = re.subn(
        pattern,
        lambda match: match.group(1) + render_rows(rows) + match.group(3),
        text,
        count=1,
        flags=re.S,
    )
    if count != 1:
        raise ValueError(f'{name}: expected exactly 1 array region, replaced {count}')
    return new_text


def strip_regions(text):
    """Replace every managed initializer with a marker (scope comparison)."""
    for struct, name in REGION_ARRAYS:
        pattern = rf'{struct}\s+{name}\[\]\s*=\s*\{{.*?\}};'
        text, count = re.subn(pattern, f'REGION({name})', text, count=1, flags=re.S)
        if count != 1:
            raise ValueError(f'{name}: expected exactly 1 array region, stripped {count}')
    return text


def build_header(d47_text, oem, verify_base=True):
    """Return the D50 header: ten arrays replaced, nothing else changed."""
    if verify_base:
        digest = sha256_bytes(d47_text.encode())
        if digest != D47_TABLE_SHA256:
            raise ValueError(f'input header sha256 {digest} != pinned D47 '
                             f'{D47_TABLE_SHA256}')

    new_text = d47_text
    for struct, name in FACTORY_ARRAYS:
        source = oem['battery'] if name.startswith('battery_profile_') else oem['r']
        new_text = replace_region(new_text, struct, name, source)
    for struct, name in SCRATCH_ARRAYS:
        new_text = replace_region(new_text, struct, name, [(0, 0)] * ROW_COUNT)

    if strip_regions(new_text) != strip_regions(d47_text):
        raise AssertionError('header changed outside the ten managed arrays')
    return new_text


def build_patch(d47_text, d50_text, header=PATCH_HEADER):
    """Emit a deterministic unified diff suitable for `patch -p1`."""
    diff = difflib.unified_diff(
        d47_text.splitlines(keepends=True),
        d50_text.splitlines(keepends=True),
        fromfile='a/' + TABLE_REL,
        tofile='b/' + TABLE_REL,
        n=3,
    )
    body = ''.join(diff)
    if not body:
        raise ValueError('header is unchanged; refusing to emit an empty D50 patch')
    return header + body


def report(oem, path=DEFAULT_JSON):
    """Human/build-log summary of the pinned input and its contract."""
    battery = oem['battery']
    r = oem['r']
    lines = [
        f'PASS pinned OEM JSON {path} sha256 {PINNED_JSON_SHA256}',
        f'PASS selectors {"/".join(SELECTORS)}: identical 104-row battery and R copies',
        f'PASS battery DOD span {battery[0][0]}..{battery[-1][0]}, duplicate keys '
        f'{DUPLICATE_DOD_KEYS}, voltage {battery[0][1]}..{battery[-1][1]} mV strictly decreasing',
        f'PASS R aligned row-by-row to battery voltage, resistance '
        f'{min(v for v, _ in r)}..{max(v for v, _ in r)} mOhm',
    ]
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('d47_header', type=Path,
                        help='clean D47 board table header to rewrite')
    parser.add_argument('--json', type=Path, default=DEFAULT_JSON,
                        help='pinned OEM JSON (default: %(default)s)')
    parser.add_argument('--header-out', type=Path, default=None,
                        help='write the generated D50 header here')
    parser.add_argument('--patch-out', type=Path, default=None,
                        help='write the D50 patch here')
    parser.add_argument('--no-verify-base', action='store_true',
                        help='skip the pinned clean-D47 SHA-256 assertion')
    args = parser.parse_args(argv)

    oem = load_oem_tables(args.json)
    d47_text = args.d47_header.read_text()
    d50_text = build_header(d47_text, oem, verify_base=not args.no_verify_base)
    patch = build_patch(d47_text, d50_text)

    print(report(oem, args.json))
    print(f'PASS header scope: only the eight factory + two scratch arrays changed')
    print(f'PASS generated header sha256 {sha256_bytes(d50_text.encode())}')
    print(f'PASS generated patch sha256 {sha256_bytes(patch.encode())}')

    if args.header_out is not None:
        args.header_out.parent.mkdir(parents=True, exist_ok=True)
        args.header_out.write_text(d50_text)
        print(f'wrote {args.header_out}')
    if args.patch_out is not None:
        args.patch_out.parent.mkdir(parents=True, exist_ok=True)
        args.patch_out.write_text(patch)
        print(f'wrote {args.patch_out}')
    if args.header_out is None and args.patch_out is None:
        sys.stdout.write(d50_text)


if __name__ == '__main__':
    main()
