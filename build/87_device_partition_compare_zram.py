#!/usr/bin/env python3
"""The m8 decisive acceptance: the v1.0.5 delta must equal what the DEVICE
runs today (a fresh v1.0.4 baseline), plus exactly the m8 additions.

Same structure, byte constants and verdict strings as
build/85_device_partition_compare.py (m7): the raw partition copy
(859,832,320 bytes; the file system occupies the first 761,761,792 bytes;
the journal has NOT been replayed) is treated strictly read-only — it is
COPIED to scratch, the COPY is settled with `e2fsck -f -y` (journal replay),
and the settled copy's file-system region is compared against the rebuilt
m8 delta (out/v1.0.5/system.img, F2's pinned output) with the delta build's
own machinery (per-directory walk_tree, content sha256, security.selinux
xattrs, 4 KiB byte-block classification — all read-only debugfs). Never
flashes, never runs adb, never mounts, never modifies the input partition
or any device.

PASS CONDITION (this script's own policy — bob-v1.0.5-zram-modem-lockdown
spec §5.5): every path identical except

  - the two zram artifacts (/etc/q5-zram.sh, /etc/init/q5-zram.rc), which
    exist ONLY on the delta side and are pinned to their §4 digests,
  - the release stamp files (/build.prop, /etc/q5-release.json) whose
    content differs 1.0.4 -> 1.0.5 (the delta side pinned to the exact
    stamps the F2 delta build produced; content is deterministic across
    rebuilds — only inode mtimes drift, see the F2 report), metadata
    layout identical,
  - /etc/q5-wifi-rejoin.sh, which differs IN CONTENT BY DESIGN: the device
    side MUST carry the v1.0.4 baseline helper (REJOIN_OLD_SHA) and the
    delta side the repaired §4.3 target (REJOIN_NEW_SHA) — the ADR-6 pair;
    mode, uid/gid, nlink and the SELinux label must be identical, mtime is
    free (installed at its own time),
  - /etc/init/q5-wifi-rejoin.rc: content IDENTICAL at its §2.6 pin on BOTH
    sides, metadata layout identical, mtime free,
  - the parent directories /etc and /etc/init (entries of the added/
    rewritten files): no shrink, layout fixed, mtime free,
  - /priv-app/SettingsProvider and its APK: content identical and equal to
    the m5 T2 pin on BOTH sides, metadata layout identical, mtime free
    (each side installed it at its own time),
  - lost+found / file-system bookkeeping (including the settled copy's
    journal/resize extents, which `e2fsck -f -y` rewrote in place).

Anything else must be byte- and metadata-identical, mtime included — the
codec/audio/FM/USB/Wi-Fi firmware and every other existing m1..m7 file.

REQUIRED PREMISES (violations, not assumptions — §5.5), checked on the
settled device copy BEFORE the comparison: the device helper must hash
REJOIN_OLD_SHA and the rc REJOIN_RC_SHA (proves the device baseline is
genuinely v1.0.4 before any v1.0.5 write); the device copy must NOT carry
either zram path; it must NOT already carry the v1.0.5 helper at
REJOIN_NEW_SHA at /etc/q5-wifi-rejoin.sh (a v1.0.5 helper on a
"1.0.4"-stamped device means an unknown write happened — refuse); the m5
T2 SettingsProvider pin must hold on the device side.

ONE declared deviation from the frozen 84 parser (carried over from F2;
.specs/forge-v1.0.5-f2-report.md §4): 87's every extent lookup uses the
LOCALLY CORRECTED `path_extents` imported from build/86_system_delta_zram
(per-extent logical/physical span assert) instead of 84's frozen one,
which aborts on honestly fragmented inodes — e.g. a grown directory with
the single stat line `(0-1):a-b, (2):c` (a standalone extension extent's
logical index N is not a range end). The comparison's metadata and
difference policy is untouched; 84/85 stay frozen. The spec §5.4/§5.5
"Same structure as 85 (imports 84 machinery via importlib)" sentence
remains true except for this one function; a spec-local amendment should
record the corrected parser for 87.
"""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile
import importlib.util

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_system_defaults import RELEASE_STAMPED_PATHS, fsck_repair_and_verify, sha

# The 84 module supplies the comparison machinery exactly the way
# build/85_device_partition_compare.py loads it (read-only; never modified).
_SPEC84 = importlib.util.spec_from_file_location(
    'delta84', Path(__file__).resolve().parent / '84_system_delta_wifi_rejoin.py')
M84 = importlib.util.module_from_spec(_SPEC84)
_SPEC84.loader.exec_module(M84)
# The 86 module supplies the m8 constants AND the locally corrected
# `path_extents` (the F2-documented one-function parser fix for honestly
# fragmented inodes; the device copy is where fragmentation must be expected).
_SPEC86 = importlib.util.spec_from_file_location(
    'delta86', Path(__file__).resolve().parent / '86_system_delta_zram.py')
M86 = importlib.util.module_from_spec(_SPEC86)
_SPEC86.loader.exec_module(M86)

# The device partition's geometry (from the device, not the bundle): full
# partition copy size and the file-system region inside it. The journal is
# replayed by e2fsck on the scratch COPY only.
PARTITION_BYTES = 859_832_320
FS_BYTES = 761_761_792
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PARTITION = Path('/home/yetisoldier/.hermes/cache/scratch/q5-precheck/'
                         'device-system-full.bin')
DEFAULT_DELTA = (ROOT / 'out/v1.0.5/system.img')
DEFAULT_REPORT = (ROOT / 'out/v1.0.5/device-vs-delta-comparison.txt')

REJOIN_REMOTE = M86.REJOIN_REMOTE
REJOIN_RC_REMOTE = M86.REJOIN_RC_REMOTE
SETTINGS_PROVIDER_REMOTE = M86.SETTINGS_PROVIDER_REMOTE
SETTINGS_PARENT = str(Path(SETTINGS_PROVIDER_REMOTE).parent)
# §5.5: the m8 parent-directory allowance is exactly /etc and /etc/init
# (the entries of the added zram files and the replaced helper). The
# SettingsProvider parent directory gets its own content-identical row.
PARENT_DIRS = sorted(M86.PARENT_DIRS)
# The delta's own zram additions, pinned per the §4 artifacts (86 constants).
ZRAM_PIN = {M86.ADDED_ZRAM_PATHS[0]: M86.ZRAM_SH_SHA,
            M86.ADDED_ZRAM_PATHS[1]: M86.ZRAM_RC_SHA}
# The delta's two release stamps must be exactly the 1.0.5 stamps the F2
# delta build wrote (out/v1.0.5/system-build.json `changes`; the stamp
# CONTENT is deterministic across 86 rebuilds of the same pinned v1.0.4
# base — only inode mtimes drift, see the F2 report §5).
DELTA_STAMP_SHA = {
    '/build.prop': '30b2719516d2d7c750bc3beb357269bd3903bd91f36441bdbab4da55cbc43e54',
    '/etc/q5-release.json': '7359eda71039534a5e2995e5e29d66f89226eb3b7a6a057d9b9a8559aa04fd1e',
}
# Every path the security.selinux xattr section pins/evidences: the m8
# changed/added set plus the two content-carried rows (§5.5 label checks).
XATTR_PATHS = tuple(sorted(set(M86.ALLOWED_CHANGED)
                           | {REJOIN_RC_REMOTE, SETTINGS_PROVIDER_REMOTE}))


def metadata(entry):
    """The invariant metadata tuple (mtime excluded; used by the rows whose
    content/metadata must not change — NOT by the size-changing rows)."""
    return (entry.type, entry.mode, entry.uid, entry.gid, entry.nlink, entry.size)


def evaluate_device_entries(input_entries, output_entries):
    """The §5.5 decisive-acceptance policy: settled device-copy entries vs
    the rebuilt delta image entries. Returns (violations, bookkeeping_paths)."""
    violations = []
    bookkeeping_paths = []

    def bookkeeping(path):
        return path == M84.LOST_FOUND or path.startswith(M84.LOST_FOUND + '/')

    input_only = sorted(set(input_entries) - set(output_entries))
    output_only = sorted(set(output_entries) - set(input_entries))
    for path in input_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        else:
            violations.append(f'the delta REMOVED a path present on the device: {path}')
    missing_zram = [path for path in M86.ADDED_ZRAM_PATHS if path not in output_entries]
    if missing_zram:
        violations.append(f'the delta did not add the zram file(s): {missing_zram}')
    for path in output_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        elif path in ZRAM_PIN:
            # The delta's own additions, pinned by digest.
            got = output_entries[path].sha256
            if got != ZRAM_PIN[path]:
                violations.append(f'the added zram file is not the pinned artifact: '
                                  f'{path}: got {got}, expected {ZRAM_PIN[path]}')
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
        if path == REJOIN_REMOTE:
            # ADR-6 content replacement, accounted BY PIN on each side: the
            # device must carry the v1.0.4 baseline, the delta the §4.3
            # target; mode/uid/gid/nlink identical, mtime free.
            if before.sha256 == M86.REJOIN_NEW_SHA:
                violations.append(
                    f'the device copy already carries the v1.0.5 helper at {REJOIN_REMOTE} '
                    f'({before.sha256}): a v1.0.5 helper on a "1.0.4"-stamped device means '
                    f'an unknown write happened — refuse (expected {M86.REJOIN_OLD_SHA})')
            elif before.sha256 != M86.REJOIN_OLD_SHA:
                violations.append(
                    f'the device helper is not at the v1.0.4 baseline '
                    f'{M86.REJOIN_OLD_SHA}: {REJOIN_REMOTE} reads {before.sha256}')
            if after.sha256 != M86.REJOIN_NEW_SHA:
                violations.append(
                    f'the delta helper is not at the ADR-6 target {M86.REJOIN_NEW_SHA}: '
                    f'{REJOIN_REMOTE} reads {after.sha256}')
            if (before.mode, before.uid, before.gid, before.nlink) \
                    != (after.mode, after.uid, after.gid, after.nlink):
                violations.append(
                    f'rejoin helper metadata layout differs: '
                    f'{before.descriptor()} -> {after.descriptor()}')
        elif path == REJOIN_RC_REMOTE:
            # Carried byte-identical from the v1.0.4 base: pinned on BOTH
            # sides, metadata layout identical, mtime free (§5.5).
            if before.sha256 != M86.REJOIN_RC_SHA or after.sha256 != M86.REJOIN_RC_SHA:
                violations.append(
                    f'rejoin rc digest drift at {REJOIN_RC_REMOTE}: device '
                    f'{before.sha256}, delta {after.sha256}, expected '
                    f'{M86.REJOIN_RC_SHA}')
            elif metadata(before) != metadata(after):
                violations.append(
                    f'rejoin rc metadata layout differs: '
                    f'{before.descriptor()} -> {after.descriptor()}')
        elif path in ZRAM_PIN:
            # Present on BOTH sides: the §5.5 premise is broken (the device
            # must not carry a zram path).
            violations.append(f'unexpected: the device copy already carries {path} '
                              f'— not a v1.0.4 baseline')
        elif path in RELEASE_STAMPED_PATHS:
            # 1.0.4 -> 1.0.5 stamp rewrite by design: the delta side pinned
            # to the exact 1.0.5 stamps, content must differ, metadata
            # layout (size included) must not.
            if before.sha256 == after.sha256:
                violations.append(f'the release stamps were not applied: {path} '
                                  f'(the device copy already carries the delta stamp '
                                  f'content — not a v1.0.4 baseline)')
            if after.sha256 != DELTA_STAMP_SHA[path]:
                violations.append(f'the delta stamp is not the pinned 1.0.5 release '
                                  f'stamp: {path}: got {after.sha256}, expected '
                                  f'{DELTA_STAMP_SHA[path]}')
            if metadata(before) != metadata(after):
                violations.append(f'release stamp metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        elif path == SETTINGS_PROVIDER_REMOTE:
            # The m5 T2 APK the device runs, pinned to its §2.6 digest on
            # BOTH sides; metadata layout identical, mtime free.
            assert before.sha256 is not None and after.sha256 is not None
            if before.sha256 != after.sha256:
                violations.append(
                    'the T2 SettingsProvider is not content-identical between '
                    f'device and delta: {before.size} bytes {before.sha256} -> '
                    f'{after.size} bytes {after.sha256}')
            elif before.sha256 != M86.SETTINGS_PROVIDER_SHA:
                violations.append(
                    'the apk on both sides is not the pinned m5 T2 file '
                    f'({M86.SETTINGS_PROVIDER_SHA}): both read {before.sha256}')
            elif metadata(before) != metadata(after):
                violations.append(f'T2 SettingsProvider metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        elif path == SETTINGS_PARENT:
            # The SettingsProvider parent directory: content identical
            # (no m8 write happened under /priv-app), metadata layout
            # identical, mtime free (each side installed at its own time).
            if metadata(before) != metadata(after):
                violations.append(
                    f'SettingsProvider parent directory content differs or metadata '
                    f'layout drifts: {before.descriptor()} -> {after.descriptor()}')
        elif path in M86.PARENT_DIRS:
            # /etc, /etc/init: entries of the added/rewritten files — no
            # shrink, layout fixed, mtime free (growth may appear from the
            # directory entries the delta legitimately added).
            assert after.type == 'dir' and before.type == 'dir'
            if after.size < before.size:
                violations.append(f'parent directory of an added/rewritten file '
                                  f'shrank: {path}')
            if (before.mode, before.uid, before.gid, before.nlink) \
                    != (after.mode, after.uid, after.gid, after.nlink):
                violations.append(f'parent directory metadata layout differs: '
                                  f'{before.descriptor()} -> {after.descriptor()}')
        else:
            # Everything else (codec/audio/FM/USB/Wi-Fi firmware included):
            # FULLY identical, mtime included — the device's untouched system
            # must be byte- and metadata-equal to the delta's.
            if before != after:
                violations.append(f'unexpected device-vs-delta difference: {path} '
                                  f'({before.descriptor()} -> {after.descriptor()})')
    return violations, bookkeeping_paths


def write_report(report_path, partition, settled_copy, delta, input_entries,
                 output_entries, violations, bookkeeping_paths, buckets,
                 input_selinux, output_selinux, fsck_text, fs_bytes):
    """The decisive-acceptance evidence, the 85 comparison's report shape."""
    lines = ['# m8 v1.0.5 device partition vs the rebuilt delta — the decisive acceptance',
             f'input : {partition}  sha256 {sha(partition)}  '
             f'bytes {Path(partition).stat().st_size}',
             f'settle: {settled_copy} (the COPY after `e2fsck -f -y`; sha256 '
             f'{sha(settled_copy)}; first {fs_bytes} bytes compared)',
             f'output: {delta}  sha256 {sha(delta)}  bytes {Path(delta).stat().st_size}',
             '',
             'input: the journal was settled with `e2fsck -f -y` on the COPY; the',
             '      partition file itself was read directly — never mounted, never modified.',
             'policy: added paths (delta side only, content pinned) = '
             + ', '.join(sorted(ZRAM_PIN)),
             '        stamped paths (content 1.0.4 -> 1.0.5) = '
             + ', '.join(sorted(RELEASE_STAMPED_PATHS)),
             f'        replaced BY PIN (ADR-6) = {REJOIN_REMOTE}: '
             f'{M86.REJOIN_OLD_SHA} (device, v1.0.4 baseline) -> '
             f'{M86.REJOIN_NEW_SHA} (the §4.3 target, 8528 bytes)',
             f'        carried content-identical, mtime free = {REJOIN_RC_REMOTE} '
             f'({M86.REJOIN_RC_SHA}) and {SETTINGS_PROVIDER_REMOTE} '
             f'({M86.SETTINGS_PROVIDER_SHA})',
             f'        {SETTINGS_PARENT}: content identical, metadata layout identical,'
             ' mtime free',
             '        parents of the added/rewritten files (no shrink, layout fixed,'
             ' mtime free) = ' + ', '.join(PARENT_DIRS),
             '        bookkeeping: superblock, free-space counters, block/inode bitmaps,'
             ' inode tables,',
             '        journal, resize inode, settled-copy journal/resize extents, '
             + M84.LOST_FOUND,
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
    lines += ['', '## security.selinux xattr of the added/rewritten/carried paths']
    for path in XATTR_PATHS:
        before = input_selinux.get(path)
        after = output_selinux.get(path)
        if before is None and after is None:
            if path in input_entries or path in output_entries:
                lines.append(f'  {path}: (no label on the side(s) where it exists — '
                             f'reported as a violation above)')
            else:
                lines.append(f'  {path}: (not present on either side)')
        elif before is None:
            lines.append(f'  {path}: new in the output; label {after}')
        elif after is None:
            lines.append(f'  {path}: label {before} (absent in the output)')
        else:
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
            lines.append(f'  {name}: {len(blocks)} block(s) — {M84._spans(sorted(blocks))}')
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
                   help='the rebuilt delta image (default: out/v1.0.5/system.img)')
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
    print('[87] settling the COPY of the device partition (e2fsck -f -y; the '
          'partition input itself is never modified)')
    with tempfile.TemporaryDirectory(prefix='q5-device-compare-zram-') as scratch_name:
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
        # §5.5 required premises on the device copy (violations, not
        # assumptions): a genuinely fresh v1.0.4 baseline, BEFORE the
        # comparison runs.
        for path in sorted(M86.ADDED_ZRAM_PATHS):
            assert not M84.path_exists(device_fs, path), \
                (f'ABORT: the device copy already carries {path} '
                 f'— acceptance premise broken (§5.5)')
        for path in sorted((REJOIN_REMOTE, REJOIN_RC_REMOTE,
                            SETTINGS_PROVIDER_REMOTE, *RELEASE_STAMPED_PATHS)):
            assert M84.path_exists(device_fs, path), \
                f'ABORT: path missing in the device copy: {path}'
        got_helper = M86.extract_file(device_fs, REJOIN_REMOTE, scratch / 'dev-rejoin.sh')
        if got_helper == M86.REJOIN_NEW_SHA:
            raise SystemExit(
                f'ABORT: the device copy already carries the v1.0.5 helper at '
                f'{REJOIN_REMOTE} ({M86.REJOIN_NEW_SHA}): a v1.0.5 helper on a '
                f'"1.0.4"-stamped device means an unknown write happened — refuse '
                f'(§5.5; expected the v1.0.4 baseline {M86.REJOIN_OLD_SHA})')
        assert got_helper == M86.REJOIN_OLD_SHA, \
            (f'ABORT: the device helper is not at the v1.0.4 baseline: got '
             f'{got_helper}, expected {M86.REJOIN_OLD_SHA} (at {REJOIN_REMOTE})')
        got_rc = M86.extract_file(device_fs, REJOIN_RC_REMOTE, scratch / 'dev-rejoin.rc')
        assert got_rc == M86.REJOIN_RC_SHA, \
            (f'ABORT: the device rejoin rc is at an unexpected digest: got '
             f'{got_rc}, expected {M86.REJOIN_RC_SHA} (at {REJOIN_RC_REMOTE})')
        got_apk = M86.extract_file(device_fs, SETTINGS_PROVIDER_REMOTE,
                                   scratch / 'dev-settingsprovider.apk')
        assert got_apk == M86.SETTINGS_PROVIDER_SHA, \
            (f'ABORT: the device SettingsProvider is not the pinned m5 T2 APK: '
             f'got {got_apk}, expected {M86.SETTINGS_PROVIDER_SHA} '
             f'({SETTINGS_PROVIDER_REMOTE})')
        print(f'[87] device baseline pins verified: helper {M86.REJOIN_OLD_SHA}, '
              f'rejoin rc {M86.REJOIN_RC_SHA}, T2 apk {M86.SETTINGS_PROVIDER_SHA}')
        # The same full machinery the delta builds use (read-only).
        input_entries = M84.attach_content_hashes(
            device_fs, M84.walk_tree(device_fs), scratch / 'in')
        output_entries = M84.attach_content_hashes(
            a.delta, M84.walk_tree(a.delta), scratch / 'out')
        violations, bookkeeping_paths = evaluate_device_entries(input_entries, output_entries)
        input_selinux = {path: M84.xattr_selinux(device_fs, path)
                         for path in XATTR_PATHS if path in input_entries}
        output_selinux = {path: M84.xattr_selinux(a.delta, path)
                          for path in XATTR_PATHS if path in output_entries}
        for path in XATTR_PATHS:
            # §5.5 mandates label identity for the carried/rewritten rows;
            # a MISSING label on a side where the path exists is itself a
            # drift (it can only mean in-image surgery), never a silent pass.
            if path not in input_entries and path not in output_entries:
                continue
            if path in input_entries and path in output_entries:
                before = input_selinux.get(path)
                after = output_selinux.get(path)
                if before is None or after is None or before != after:
                    violations.append(f'security.selinux label differs for {path}: '
                                      f'{before} -> {after}')
            # Paths present on one side only (the delta's own zram additions)
            # are recorded in the report and pinned below by the label check.
        # The delta-only zram additions must carry the same system_file label
        # as the release metadata (the 86 builder's z4 label semantics).
        reference_label = next((output_selinux[path]
                                for path in sorted(RELEASE_STAMPED_PATHS)
                                if output_selinux.get(path)), None)
        for path in M86.ADDED_ZRAM_PATHS:
            if path in output_entries:
                label = output_selinux.get(path)
                if label is None or label != reference_label:
                    violations.append(f'{path} must carry the system_file label like '
                                      f'the release metadata ({reference_label!r}); '
                                      f'got {label!r}')
        # Byte-block classification. Extent bookkeeping uses the CORRECTED
        # 86 parser on BOTH sides (the F2 parser-fix scope): the allowed
        # changed/carried paths' data extents from both images, plus the
        # journal/resize flex metadata of both images — the settled copy's
        # journal/resize extents were rewritten in place by `e2fsck -f -y`.
        allowed_extents: set = set()
        for image, entries in ((device_fs, input_entries), (a.delta, output_entries)):
            for path in sorted(set(XATTR_PATHS) | set(M86.PARENT_DIRS)
                               | {SETTINGS_PARENT, M84.LOST_FOUND}):
                if path in entries:
                    allowed_extents |= M86.path_extents(image, path)
        geometry = M84.read_geometry(a.delta)
        # The delta's flex metadata arrives via read_geometry (84's frozen
        # parser — proven clean on the pinned F2 delta); the corrected parser
        # re-derives the flex extents for BOTH sides and unions them in, so
        # fragmented journal/resize inodes can never abort or be missed.
        flex_both = (M86.path_extents(device_fs, '<8>') | M86.path_extents(device_fs, '<7>')
                     | M86.path_extents(a.delta, '<8>') | M86.path_extents(a.delta, '<7>'))
        geometry = geometry._replace(flex_metadata=geometry.flex_metadata | flex_both)
        buckets, block_violations = M84.classify_blocks(
            M84.differing_blocks(device_fs, a.delta), geometry, allowed_extents)
        violations += block_violations
        report = write_report(a.out, a.partition, settled, a.delta,
                              input_entries, output_entries, violations,
                              bookkeeping_paths, buckets, input_selinux,
                              output_selinux, fsck_text, FS_BYTES)
    if violations:
        raise SystemExit(f'[87] DEVICE MATCH REJECTED ({len(violations)} violation(s)); '
                         f'see {report}:\n' + '\n'.join(violations[:10]))
    print(f'[87] comparison report: {report} — DEVICE MATCH CONFIRMED')


if __name__ == '__main__':
    main()
