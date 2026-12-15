#!/usr/bin/env python3
"""The m7 decisive acceptance: the delta must equal what the DEVICE runs
today, plus the two new m7 files and the 1.0.4 version stamps.

Input: a raw copy of the device's system partition (859,832,320 bytes; the
file system occupies the first 761,761,792 bytes; the journal has NOT been
replayed). The partition bytes are treated strictly read-only: they are
COPIED to scratch, the COPY is settled with `e2fsck -f -y` (which replays
the journal), and the settled copy's file-system region is then compared
against the rebuilt delta (out/m7/system.img) with the delta build's own
machinery (per-directory walk_tree, content sha256, security.selinux
xattrs, 4 KiB byte-block classification — all read-only debugfs). Never
flashes, never runs adb, never mounts, never modifies the input partition
or any device.

PASS CONDITION (this script's own policy — distinct from the delta build's,
whose input is the official v1.0.1 base that still carries the STOCK
SettingsProvider): every path identical except

  - the two new m7 files (/etc/q5-wifi-rejoin.sh, /etc/init/q5-wifi-rejoin.rc),
  - the release stamp files (/build.prop, /etc/q5-release.json → 1.0.4),
  - the parent directory entries of the new files,
  - file-system bookkeeping,
  - /priv-app/SettingsProvider/SettingsProvider.apk: content IDENTICAL
    (the pinned m5 T2 APK on both sides; anything else means the delta
    would have changed what the device runs) — only its mtime and its
    parent directory's mtime may differ, because each side installed it
    at its own time.

Any OTHER difference is written to the report as an exact violation list
and the script exits non-zero — no policy adjustment to make it pass.
"""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Set
import importlib.util

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_system_defaults import RELEASE_STAMPED_PATHS, fsck_repair_and_verify, sha
_SPEC = importlib.util.spec_from_file_location(
    'delta', Path(__file__).resolve().parent / '84_system_delta_wifi_rejoin.py')
DELTA = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(DELTA)

# The device partition's geometry (from the device, not the bundle): full
# partition copy size and the file-system region inside it. The journal is
# replayed by e2fsck on the scratch COPY only.
PARTITION_BYTES = 859_832_320
FS_BYTES = 761_761_792
# The parents of the new/rewritten entries: /etc and /etc/init must hold the
# m7 files' directory entries (growth is possible); the SettingsProvider
# directory's APK entry was rewritten at each side's own install time.
M7_PARENTS = frozenset(str(Path(path).parent) for path in DELTA.ADDED_M7_PATHS)
SETTINGS_PARENT = str(Path(DELTA.SETTINGS_PROVIDER_REMOTE).parent)
PARENT_DIRS = M7_PARENTS | {SETTINGS_PARENT}
# Every path the device-vs-delta comparison is allowed to see as changed
# (content, addition, or stamping) — the report lists their selinux labels.
ALLOWED_PATHS = tuple(sorted((*RELEASE_STAMPED_PATHS, *DELTA.ADDED_M7_PATHS,
                              DELTA.SETTINGS_PROVIDER_REMOTE)))

DEFAULT_PARTITION = Path('/home/yetisoldier/.hermes/cache/scratch/q5-precheck/'
                         'device-system-full.bin')
DEFAULT_DELTA = (Path(__file__).resolve().parents[1] / 'out/m7/system.img')
DEFAULT_REPORT = (Path(__file__).resolve().parents[1] / 'out/m7/device-vs-delta-comparison.txt')


def metadata(entry):
    """The invariant metadata tuple (mtime excluded by the special paths)."""
    return (entry.type, entry.mode, entry.uid, entry.gid, entry.nlink, entry.size)


def evaluate_device_entries(input_entries, output_entries):
    """The decisive-acceptance policy: settled device-copy entries vs the
    rebuilt delta image entries. Returns (violations, bookkeeping_paths)."""
    violations = []
    bookkeeping_paths = []

    def bookkeeping(path):
        return path == DELTA.LOST_FOUND or path.startswith(DELTA.LOST_FOUND + '/')

    input_only = sorted(set(input_entries) - set(output_entries))
    output_only = sorted(set(output_entries) - set(input_entries))
    for path in input_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        else:
            violations.append(f'the delta REMOVED a path present on the device: {path}')
    for path in output_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        elif path in DELTA.ADDED_M7_PATHS:
            continue  # the delta's own artifacts, expected to be added
        else:
            violations.append(f'unexpected path added by the delta: {path}')
    for path in sorted(set(input_entries) & set(output_entries)):
        before, after = input_entries[path], output_entries[path]
        if bookkeeping(path):
            bookkeeping_paths.append(path)
            continue
        if before.type != after.type:
            violations.append(f'type changed for {path}: {before.type} -> {after.type}')
            continue
        if path == DELTA.SETTINGS_PROVIDER_REMOTE:
            # The m5 T2 APK the device runs: the delta must carry EXACTLY it —
            # content identical, metadata layout identical, mtime free (each
            # side installed the file at its own time).
            assert before.sha256 is not None and after.sha256 is not None
            if before.sha256 != after.sha256:
                violations.append(
                    'the T2 SettingsProvider the device runs was NOT carried over: '
                    f'{before.size} bytes {before.sha256} -> {after.size} bytes {after.sha256}')
            elif before.sha256 != DELTA.SETTINGS_PROVIDER_SHA:
                violations.append(
                    'the apk on both sides is not the pinned m5 T2 file '
                    f'({DELTA.SETTINGS_PROVIDER_SHA}): both read {before.sha256}')
            elif metadata(before) != metadata(after):
                violations.append(f'T2 SettingsProvider metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        elif path in RELEASE_STAMPED_PATHS:
            # The 1.0.4 stamps: content must differ (1.0.1 -> 1.0.4), metadata
            # layout must not.
            if before.sha256 == after.sha256:
                violations.append(f'the release stamps were not applied: {path}')
            elif metadata(before) != metadata(after):
                violations.append(f'release stamp metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        elif path in DELTA.ADDED_M7_PATHS:
            # Present on BOTH sides: the acceptance premise is broken.
            violations.append(f'unexpected: the device copy already carries {path}')
        elif path in PARENT_DIRS:
            # Directory entries of the new/rewritten files: no shrink, layout
            # fixed, mtime free (both sides rewrote entries at their own time).
            assert after.type == 'dir' and before.type == 'dir'
            if after.size < before.size:
                violations.append(f'parent directory of a new/rewritten file shrank: {path}')
            elif metadata(before) != metadata(after):
                violations.append(f'parent directory metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        else:
            # Everything else: FULLY identical, mtime included — the device's
            # untouched system must be byte- and metadata-equal to the delta's.
            if before != after:
                violations.append(f'unexpected device-vs-delta difference: {path} '
                                  f'({before.descriptor()} -> {after.descriptor()})')
    return violations, bookkeeping_paths


def write_report(report_path, partition, settled_copy, delta, input_entries,
                 output_entries, violations, bookkeeping_paths, buckets,
                 input_selinux, output_selinux, fsck_text, fs_bytes):
    """The decisive-acceptance evidence, the delta comparison's report shape."""
    lines = ['# m7 device partition vs the rebuilt delta — the decisive acceptance',
             f'input : {partition}  sha256 {sha(partition)}  '
             f'bytes {Path(partition).stat().st_size}',
             f'settle: {settled_copy} (the COPY after `e2fsck -f -y`; sha256 '
             f'{sha(settled_copy)}; first {fs_bytes} bytes compared)',
             f'output: {delta}  sha256 {sha(delta)}  bytes {Path(delta).stat().st_size}',
             '',
             'input: the journal was settled with `e2fsck -f -y` on the COPY; the',
             '      partition file itself was read directly — never mounted, never modified.',
             'policy: content-identical by design = ' + DELTA.SETTINGS_PROVIDER_REMOTE,
             '        stamped paths (content 1.0.1 -> 1.0.4) = '
             + ', '.join(sorted(RELEASE_STAMPED_PATHS)),
             '        added by the delta = ' + ', '.join(sorted(DELTA.ADDED_M7_PATHS)),
             '        parents reflecting new/rewritten entries (mtime free) = '
             + ', '.join(sorted(PARENT_DIRS)),
             '        bookkeeping: superblock, free-space counters, block/inode bitmaps,'
             ' inode tables, journal, resize inode, ' + DELTA.LOST_FOUND,
             '        everything else: FULLY identical (mode/uid/gid/size/nlink/'
             'sha256 AND mtime).']
    identical = 0
    changed = []
    for path in sorted(set(input_entries) | set(output_entries)):
        before, after = input_entries.get(path), output_entries.get(path)
        if before is not None and after is not None and before == after:
            identical += 1
            lines.append(f'  =   {before.descriptor()}  {path}')
        else:
            changed.append(path)
            if before is not None:
                lines.append(f'  IN  {before.descriptor()}  {path}')
            if after is not None:
                lines.append(f'  OUT {after.descriptor()}  {path}')
    lines += ['', f'summary: identical paths {identical}, '
              f'differing/added/removed {len(changed)}']
    if changed:
        lines.append('differing paths: ' + ', '.join(changed))
    lines += ['', '## security.selinux xattr of the replaced/stamped/added paths']
    for path in ALLOWED_PATHS:
        before = input_selinux.get(path)
        after = output_selinux.get(path)
        if before is None and after is None:
            lines.append(f'  {path}: (not present on either side)')
        elif before is None:
            lines.append(f'  {path}: new in the output; label {after}')
        else:
            assert after is not None, path
            lines.append(f'  {path}: {before} (identical to output: {before == after})')
    lines += ['', '## e2fsck -f -y on the settled COPY (journal replay; partition untouched)']
    fsck_lines = fsck_text.splitlines() or ['(no output)']
    lines += [f'  {line}' for line in fsck_lines]
    lines += ['', '## lost+found / bookkeeping subtree']
    lines += sorted(f'  {path}' for path in set(bookkeeping_paths)) or ['  (untouched)']
    lines += ['', '## byte-block classification (4 KiB blocks)']
    blocks_accounted = 0
    for name, blocks in buckets.items():
        if blocks:
            blocks_accounted += len(blocks)
            lines.append(f'  {name}: {len(blocks)} block(s) — {DELTA._spans(sorted(blocks))}')
    if blocks_accounted:
        lines.append(f'  differing blocks total: {blocks_accounted}, all accounted for above')
    else:
        lines.append('  no differing blocks')
    lines += ['', '## verdict']
    lines += ['  VIOLATION: ' + value for value in violations]
    lines.append(f'  result: {"DEVICE MATCH CONFIRMED" if not violations else "DEVICE MATCH REJECTED"}')
    report_path.write_text('\n'.join(lines) + '\n')
    return report_path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--partition', type=Path, default=DEFAULT_PARTITION,
                   help='raw copy of the device system partition (read-only input)')
    p.add_argument('--delta', type=Path, default=DEFAULT_DELTA,
                   help='the rebuilt delta image (default: out/m7/system.img)')
    p.add_argument('--out', type=Path, default=DEFAULT_REPORT,
                   help='comparison report path')
    a = p.parse_args()
    assert Path(a.partition).stat().st_size == PARTITION_BYTES, \
        ('the partition copy must be the raw device system partition '
         f'({PARTITION_BYTES} bytes); got {Path(a.partition).stat().st_size}')
    assert Path(a.delta).stat().st_size == FS_BYTES, \
        f'the delta image must be {FS_BYTES} bytes; got {Path(a.delta).stat().st_size}'
    assert a.partition.resolve() != a.delta.resolve()
    assert a.out.parent.is_dir(), f'missing report directory: {a.out.parent}'
    print('[85] settling the COPY of the device partition (e2fsck -f -y; the '
          'partition input itself is never modified)')
    with tempfile.TemporaryDirectory(prefix='q5-device-compare-') as scratch_name:
        scratch = Path(scratch_name)
        settled = scratch / 'device-settled.bin'
        shutil.copyfile(a.partition, settled)
        # The builder's own e2fsck pass (repair + read-only re-verify),
        # recorded next to the scratch copy and saved beside the report.
        fsck_repair_and_verify(settled)
        fsck_text = settled.with_suffix('.fsck.txt').read_text()
        (a.out.parent / 'device-copy.fsck.txt').write_text(fsck_text)
        # Comparable file: the settled copy's file-system region only (the
        # partition carries trailing space beyond fs_bytes).
        device_fs = scratch / 'device-fs.bin'
        remaining = FS_BYTES
        with settled.open('rb') as source, device_fs.open('wb') as target:
            while remaining:
                block_chunk = source.read(min(remaining, 32 * 1024 * 1024))
                if not block_chunk:
                    break
                target.write(block_chunk)
                remaining -= len(block_chunk)
        assert device_fs.stat().st_size == FS_BYTES, \
            (f'the settled copy yielded only {FS_BYTES - remaining} of '
             f'{FS_BYTES} file-system bytes')
        # Structural premise: the device must NOT already carry the m7 files.
        for path in DELTA.ADDED_M7_PATHS:
            assert not DELTA.path_exists(device_fs, path), \
                f'the device copy already carries {path} — acceptance premise broken'
        # The same full machinery the delta build uses (read-only).
        input_entries = DELTA.attach_content_hashes(
            device_fs, DELTA.walk_tree(device_fs), scratch / 'in')
        output_entries = DELTA.attach_content_hashes(
            a.delta, DELTA.walk_tree(a.delta), scratch / 'out')
        violations, bookkeeping_paths = evaluate_device_entries(input_entries, output_entries)
        input_selinux = {path: DELTA.xattr_selinux(device_fs, path) for path in ALLOWED_PATHS
                         if path in input_entries}
        output_selinux = {path: DELTA.xattr_selinux(a.delta, path) for path in ALLOWED_PATHS
                          if path in output_entries}
        for path in ALLOWED_PATHS:
            if path in input_selinux and path in output_selinux \
                    and input_selinux[path] != output_selinux[path]:
                violations.append(f'security.selinux label differs for {path}: '
                                  f'{input_selinux[path]} -> {output_selinux[path]}')
        allowed_extents: Set[int] = set()
        for image, entries in ((device_fs, input_entries), (a.delta, output_entries)):
            for path in sorted(ALLOWED_PATHS + tuple(sorted(PARENT_DIRS))
                               + (DELTA.LOST_FOUND,)):
                if path in entries:
                    allowed_extents |= DELTA.path_extents(image, path)
        geometry = DELTA.read_geometry(a.delta)
        # The settled copy's journal/resize extents belong to the bookkeeping
        # bucket as well: e2fsck replay rewrote that flex metadata in place.
        flex_settled = (DELTA.path_extents(device_fs, '<8>')
                        | DELTA.path_extents(device_fs, '<7>'))
        geometry = geometry._replace(flex_metadata=geometry.flex_metadata | flex_settled)
        buckets, block_violations = DELTA.classify_blocks(
            DELTA.differing_blocks(device_fs, a.delta), geometry, allowed_extents)
        violations += block_violations
        report = write_report(a.out, a.partition, settled, a.delta,
                              input_entries, output_entries, violations,
                              bookkeeping_paths, buckets, input_selinux,
                              output_selinux, fsck_text, FS_BYTES)
    if violations:
        raise SystemExit(f'[85] DEVICE MATCH REJECTED ({len(violations)} violation(s)); '
                         f'see {report}:\n' + '\n'.join(violations[:10]))
    print(f'[85] comparison report: {report} — DEVICE MATCH CONFIRMED')


if __name__ == '__main__':
    main()
