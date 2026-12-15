#!/usr/bin/env python3
"""Build the m7 / v1.0.4 SYSTEM DELTA image from the official v1.0.1 base.

Hera's route for this release, same idea as the kernel-delta scripts
(build/82_kernel_delta_power_audio.sh, build/83_kernel_delta_stable_mac.sh):
the §5.2 full nine-input build cannot run on this machine, so start from the
official v1.0.1 released system image (byte-for-byte the pinned bundle's
system-build.json and manifest.json) and add ONLY:

  the two m7 artifacts plus exactly the --release-version 1.0.4 release
  stamps the full builder would write.
 And ONE more deliberate difference the
device itself established: the device's system partition carries the m5
T2-patched /priv-app/SettingsProvider/SettingsProvider.apk
(def_wifi_sleep_policy=0; the T2 output sha of .specs/karen-m5-report.md),
installed after the official v1.0.1 image was flashed and running on the
device for weeks. The delta re-installs exactly that pinned APK via the
builder's own --settingsprovider code path (put(): label + sha readback,
owner/mode re-set to the replaced file's values) — a v1.0.4 without it would
silently revert the m5 sleep-policy fix on the device.

Everything that writes files, labels them, gates the release or writes the
manifest is REUSED verbatim from build/apply_system_defaults.py (ImageEditor,
M7_INSTALL, run_m7_gates, write_release_stamps, assert_voice_capable_off,
extract_pinned_firmware, fsck_repair_and_verify, write_manifest) so the delta
and any future full build cannot drift apart. Same mechanism as the builder:
debugfs writes into the raw ext4 image without mounting, then e2fsck. Never
flashes a device, never runs adb, never modifies the input image.

The build ends with a complete input-vs-output comparison (every path present
in either image, with type/size/mode/uid/gid and a content sha256 for regular
files, plus a byte-level block classification) — the evidence that nothing
changed beyond the delta. The build aborts unless the only differences are
the two m7 files, the T2 SettingsProvider replacement (same path, content
swapped to the pinned m5 APK; same mode/owner as the file it replaces), the
release-stamped metadata files the builder updates, and file-system
bookkeeping (superblock, free-space counters, bitmaps, inode tables, journal,
resize inode, lost+found).
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, NamedTuple, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_system_defaults import (
    HAL, WIFI_FW, M7_INSTALL, RELEASE_STAMPED_PATHS, ImageEditor,
    extract_pinned_firmware, run_m7_gates, write_release_stamps,
    assert_voice_capable_off, fsck_repair_and_verify, write_manifest,
    read_named_values, sha)

RELEASE_VERSION = '1.0.4'
BASE_RELEASE_VERSION = '1.0.1'

# The device's one deliberate difference against the official v1.0.1 image:
# the m5 T2-patched SettingsProvider, extracted from the device partition and
# pinned (out/m5-settingsprovider/, sha recorded as the m5 T2 output in
# .specs/karen-m5-report.md). The delta must install EXACTLY this file, so the
# pinned sha is asserted on its input before anything touches the base image.
SETTINGS_PROVIDER_REMOTE = '/priv-app/SettingsProvider/SettingsProvider.apk'
SETTINGS_PROVIDER_SHA = 'c6fc0cc472bba80ce06752fb22bab060d487a3ff1d4f0adf15a76d0c3ece6bab'
SETTINGS_PROVIDER_LOCAL = (Path(__file__).resolve().parents[1]
                           / 'out/m5-settingsprovider/SettingsProvider-t2.apk')

# The allowed non-bookkeeping difference set, derived from the builder's own
# single-source-of-truth constants (never re-enumerated here):
#  - the two m7 artifacts (ADDED by this delta),
#  - the T2 SettingsProvider replacement (REPLACED by this delta; the builder
#    records it under the same /priv-app path its --settingsprovider run does),
#  - exactly the release-metadata files the full builder stamps for
#    --release-version (RELEASE_STAMPED_PATHS).
ADDED_M7_PATHS = tuple(remote for _, remote in M7_INSTALL)
ALLOWED_CHANGED = (frozenset(ADDED_M7_PATHS) | frozenset(RELEASE_STAMPED_PATHS)
                   | frozenset({SETTINGS_PROVIDER_REMOTE}))
# Parent directories of the added/replaced files (their directory entries are
# the mechanism by which a new file exists and a replacement rewrites its
# entry, so their data blocks may change; nothing else about them may change).
PARENT_DIRS = frozenset(str(Path(path).parent)
                        for path in ADDED_M7_PATHS + (SETTINGS_PROVIDER_REMOTE,))
# File-system bookkeeping that may appear as a real path (subtree allowed).
LOST_FOUND = '/lost+found'

LS_LINE = re.compile(r'^\s*(?P<inode>\d+)\s+(?P<mode>\d{5,6})\s*\((?P<nlink>\d+)\)\s+'
                     r'(?P<uid>\d+)\s+(?P<gid>\d+)\s+(?P<size>\d+)\s+'
                     r'(?P<mtime>\d{2}-\S{3}-\d{4}\s+\d{2}:\d{2})\s+(?P<name>.+?)\s*$')
EXTENT_LINE = re.compile(r'\((?:ET )?(\d+)(?:-(\d+))?\):\s*(\d+)(?:-(\d+))?')


class Entry(NamedTuple):
    inode: int
    raw_mode: str
    uid: int
    gid: int
    size: int
    nlink: int
    mtime: str
    sha256: Optional[str] = None   # regular files only

    @property
    def mode(self) -> str:
        return self.raw_mode.zfill(6)

    @property
    def type(self) -> str:
        kind = self.mode[:2]
        return {'10': 'file', '04': 'dir', '12': 'symlink', '02': 'chardev',
                '06': 'blockdev', '01': 'fifo', '14': 'socket'}.get(kind, 'other')

    @property
    def perms(self) -> str:
        return self.mode[-3:]

    def descriptor(self) -> str:
        content = f' {self.sha256}' if self.type == 'file' else ''
        return f'{self.type:<7} {self.perms} {self.uid}:{self.gid} {self.nlink} {self.size:>10}{content}'


class DebugOutput(NamedTuple):
    stdout: str
    stderr: str

    @property
    def hard_errors(self) -> str:
        """stderr without the always-present version banner."""
        return '\n'.join(line for line in self.stderr.splitlines()
                         if line and not line.startswith('debugfs 1.'))

    @property
    def clean_stdout(self) -> str:
        """stdout for parsers; asserts that stderr carried no hard error."""
        assert not self.hard_errors, f'debugfs hard stderr: {self.hard_errors!r}'
        return self.stdout


def readonly_debug(image, command) -> DebugOutput:
    """Read-only debugfs access (no -w, no mount): safe on the pinned input.
    debugfs prints its version banner to stderr; errors like `File not found`
    also land on stderr, so parsers consume `stdout` only and existence checks
    concatenate both streams."""
    result = subprocess.run(['debugfs', '-R', command, str(image)],
                            capture_output=True, text=True, check=True)
    return DebugOutput(result.stdout, result.stderr)


def batch_debug(image, command_file: Path) -> DebugOutput:
    result = subprocess.run(['debugfs', '-f', str(command_file), str(image)],
                            capture_output=True, text=True, check=True)
    return DebugOutput(result.stdout, result.stderr)


def path_exists(image, path) -> bool:
    result = readonly_debug(image, f'stat "{path}"')
    return 'File not found' not in (result.stdout + result.stderr)


def assert_settings_provider_pin(apk: Path) -> None:
    """The builder's --settingsprovider donor pre-checks, before the delta
    touches anything: the APK must be EXACTLY the pinned m5 T2 output (the
    file the device has run since m5), must read def_wifi_sleep_policy=0
    through the builder's own ARSC reader, and must exist. Any mismatch is an
    abort: a wrong APK would silently change what the device runs."""
    assert apk.is_file(), f'SettingsProvider pin missing: {apk}'
    got = sha(apk)
    assert got == SETTINGS_PROVIDER_SHA, \
        (f'ABORT: SettingsProvider pin mismatch: got {got}, expected '
         f'{SETTINGS_PROVIDER_SHA} ({apk})')
    hits = read_named_values(apk, 'def_wifi_sleep_policy')
    assert hits, 'SettingsProvider donor must define def_wifi_sleep_policy'
    assert all(hit['type_name'] == 'integer' and hit['dtype'] == 0x10
               and hit['value'] == 0 for hit in hits), \
        'SettingsProvider donor must already read def_wifi_sleep_policy=0 ' \
        '(run the T2 arsc patch first, spec §5.2)'
    print(f'[84] SettingsProvider pin verified: sha256 {got}')


def ls_entry(match) -> Entry:
    """Entry from the LS_LINE named groups (shared by tree walk and lookups)."""
    return Entry(int(match['inode']), match['mode'],
                 int(match['uid']), int(match['gid']),
                 int(match['size']), int(match['nlink']),
                 match['mtime'])


def directory_entry(image, remote) -> Optional[Entry]:
    """One path's entry from a per-directory `debugfs ls -l` (read-only), or
    None when the path does not exist."""
    directory, _, name = remote.rpartition('/')
    for line in readonly_debug(image, f'ls -l "{directory}"').stdout.splitlines():
        match = LS_LINE.match(line)
        if match and match.group('name') == name:
            return ls_entry(match)
    return None


def walk_tree(image) -> Dict[str, Entry]:
    """Complete path inventory of an image: every path with type/size/mode/
    uid/gid, from per-directory `debugfs ls -l` walks (read-only)."""
    entries: Dict[str, Entry] = {}
    pending = ['/']
    while pending:
        directory = pending.pop()
        for line in readonly_debug(image, f'ls -l "{directory}"').stdout.splitlines():
            match = LS_LINE.match(line)
            if not match:
                if line.strip():
                    raise SystemExit(f'{__file__}: unparseable debugfs "ls -l" line: {line!r}')
                continue
            name = match.group('name')
            if name in ('.', '..'):
                continue
            assert '/' not in name, f'ls -l returned a name with a slash: {name!r}'
            path = directory.rstrip('/') + '/' + name
            entries[path] = ls_entry(match)
            if entries[path].type == 'dir':
                pending.append(path)
    return entries


def attach_content_hashes(image, entries, scratch: Path) -> Dict[str, Entry]:
    """Content sha256 for every regular file: ONE batched read-only debugfs
    `dump` script per image, then hash the extracted scratch files."""
    scratch.mkdir(parents=True, exist_ok=True)
    files = sorted(path for path, entry in entries.items() if entry.type == 'file')
    def local(index):
        return scratch / f'dump-{index:06d}.bin'
    command_file = scratch / 'dump-commands.txt'
    command_file.write_text(''.join(f'dump "{path}" "{local(index)}"\n'
                                    for index, path in enumerate(files)))
    batch_debug(image, command_file)
    missing = [path for index, path in enumerate(files) if not local(index).exists()]
    assert not missing, f'batch dump did not produce {missing[:5]} (debugfs failure)'
    for index, path in enumerate(files):
        entries[path] = entries[path]._replace(sha256=sha(local(index)))
    return entries


def path_extents(image, path) -> Set[int]:
    """Physical ext4 blocks of a path (debugfs `stat`, read-only), for the
    byte-level block classification. Handles range and single-block extents
    (`(0-2):33304-33306`, `(0):14943`), `ET`-flagged and multi-extent lines,
    and legacy indirect-mapped inodes (the resize inode's `stat <7>` has no
    EXTENTS section; its output is an indirect block map)."""
    text = readonly_debug(image, f'stat "{path}"').clean_stdout
    blocks: Set[int] = set()
    if 'EXTENTS:' not in text:
        for found in re.findall(r'\((?:DIND|EIND|IND):(\d+)\)', text):
            blocks.add(int(found))
        for found in re.finditer(r'\((?:\d+(?:-\d+)?)\):(\d+)(?:-(\d+))?', text):
            low = int(found.group(1))
            high = int(found.group(2)) if found.group(2) else low
            blocks.update(range(low, high + 1))
        return blocks
    section = text.split('EXTENTS:', 1)[-1].split('INDIRECT BLOCKS', 1)[0]
    for line in section.splitlines():
        for found in EXTENT_LINE.finditer(line):
            low = int(found.group(3))
            high = int(found.group(4)) if found.group(4) else low
            blocks.update(range(low, high + 1))
            if found.group(1) or found.group(2):
                logical = int(found.group(2)) if found.group(2) else int(found.group(1))
                span = high - low + 1
                assert logical + 1 <= span, f'extent logical/physical mismatch: {line!r}'
    return blocks


def xattr_selinux(image, path) -> Optional[str]:
    match = re.search(r'security\.selinux \((\d+)\) = "([^"]*)"',
                      readonly_debug(image, f'stat "{path}"').clean_stdout)
    return match.group(2) if match else None


def evaluate_entries(input_entries, output_entries):
    """Path-level policy check. Returns (violations, bookkeeping_paths).

    Allowed: the two m7 files (added; everything else about them must be the
    builder's artifacts), the T2 SettingsProvider replacement (content
    rewritten to the pinned m5 APK on the path it replaces, metadata layout
    unchanged), the release-stamped metadata (content rewritten, metadata
    layout identical), the parent directories of the added/replaced files
    (may only grow — the directory entries for the new/rewritten files), and
    the lost+found subtree (bookkeeping). Everything else must be byte- and
    metadata-identical.
    """
    violations = []
    bookkeeping_paths = []

    def bookkeeping(path):
        return path == LOST_FOUND or path.startswith(LOST_FOUND + '/')

    def layout_violations(path, before, after):
        found = []
        if before.perms != after.perms or before.uid != after.uid \
                or before.gid != after.gid or before.nlink != after.nlink:
            found.append(f'metadata layout changed for {path}: '
                         f'({before.mode} {before.uid}:{before.gid}) '
                         f'-> ({after.mode} {after.uid}:{after.gid})')
        return found

    input_only = sorted(set(input_entries) - set(output_entries))
    output_only = sorted(set(output_entries) - set(input_entries))
    for path in input_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        else:
            violations.append(f'the delta REMOVED a path: {path}')
    missing_m7 = [path for path in ADDED_M7_PATHS if path not in output_entries]
    if missing_m7:
        violations.append(f'the delta did not add the m7 file(s): {missing_m7}')
    for path in output_only:
        if bookkeeping(path):
            bookkeeping_paths.append(path)
        elif path not in ALLOWED_CHANGED:
            violations.append(f'unexpected path ADDED by the delta: {path}')
    for path in sorted(set(input_entries) & set(output_entries)):
        before, after = input_entries[path], output_entries[path]
        if bookkeeping(path):
            bookkeeping_paths.append(path)
            continue
        if before.type != after.type:
            violations.append(f'type changed for {path}: {before.type} -> {after.type}')
            continue
        if path in ALLOWED_CHANGED:
            # Rewritten by design: content must change, metadata layout must not.
            if before.type == 'file' and before.sha256 == after.sha256:
                violations.append(f'allowed-changed path was left unchanged: {path}')
            violations.extend(layout_violations(path, before, after))
        elif path in PARENT_DIRS:
            # Directory entries for the new/rewritten files: only growth allowed.
            if after.type != 'dir' or after.size < before.size:
                violations.append(f'parent directory of an added file shrank: {path}')
            violations.extend(layout_violations(path, before, after))
        else:
            if before.mode != after.mode or before.uid != after.uid \
                    or before.gid != after.gid or before.size != after.size \
                    or before.nlink != after.nlink or before.sha256 != after.sha256:
                violations.append(
                    f'unexpected change: {path} '
                    f'({before.descriptor()} -> {after.descriptor()})')
    return violations, bookkeeping_paths


def differing_blocks(input_image, output_image) -> Set[int]:
    """Byte-level block diff of two same-size images (4 KiB granularity)."""
    size = Path(input_image).stat().st_size
    assert Path(output_image).stat().st_size == size, 'input/output size differ'
    differing: Set[int] = set()
    block_size = 4096
    block = 0
    with Path(input_image).open('rb') as before, Path(output_image).open('rb') as after:
        while True:
            chunk_before = before.read(32 * 1024 * 1024)
            chunk_after = after.read(32 * 1024 * 1024)
            if not chunk_before and not chunk_after:
                break
            if chunk_before != chunk_after:
                for offset in range(0, len(chunk_before), block_size):
                    if chunk_before[offset:offset + block_size] != chunk_after[offset:offset + block_size]:
                        differing.add(block + offset // block_size)
            block += len(chunk_before) // block_size
    return differing


class Geometry(NamedTuple):
    block_size: int
    block_count: int
    inodes_per_group: int
    super_gdt: Set[int]      # primary + backup superblocks, group descriptors
    bitmaps: Set[int]        # block/inode bitmaps
    inode_tables: Set[int]   # inode table spans
    flex_metadata: Set[int]  # journal inode 8, resize inode 7 (bookkeeping)


def read_geometry(image) -> Geometry:
    text = subprocess.run(['dumpe2fs', str(image)], capture_output=True,
                          text=True).stdout
    get = lambda pattern: (re.findall(pattern, text) or ['0'])[0]
    super_gdt, bitmaps, tables = set(), set(), set()
    for start, _lo, descriptors_end in re.findall(
            r'(?:Primary|Backup) superblock at (\d+), Group descriptors at (\d+)-(\d+)', text):
        super_gdt.update(range(int(start), int(descriptors_end) + 1))
    for low, high in re.findall(r'Reserved GDT blocks at (\d+)-(\d+)', text):
        super_gdt.update(range(int(low), int(high) + 1))
    for bitmap in re.findall(r'Block bitmap at (\d+) ', text):
        bitmaps.add(int(bitmap))
    for bitmap in re.findall(r'Inode bitmap at (\d+) ', text):
        bitmaps.add(int(bitmap))
    for low, high in re.findall(r'Inode table at (\d+)-(\d+) ', text):
        tables.update(range(int(low), int(high) + 1))
    return Geometry(int(get(r'Block size:\s+(\d+)')),
                    int(get(r'Block count:\s+(\d+)')),
                    int(get(r'Inodes per group:\s+(\d+)')),
                    super_gdt, bitmaps, tables,
                    path_extents(image, '<8>') | path_extents(image, '<7>'))


def classify_blocks(differing: Set[int], geometry: Geometry, allowed_extents: Set[int]):
    """Assign every differing 4 KiB block: file-system bookkeeping, data of the
    allowed changed files, or a violation. Returns (buckets, violations)."""
    buckets: Dict[str, Set[int]] = {'superblock/gdt bookkeeping': set(),
                                    'block/inode bitmap bookkeeping': set(),
                                    'inode table bookkeeping': set(),
                                    'journal/resize bookkeeping': set(),
                                    'data of the allowed changed files': set()}
    violations = []
    regions = (('superblock/gdt bookkeeping', geometry.super_gdt),
               ('block/inode bitmap bookkeeping', geometry.bitmaps),
               ('inode table bookkeeping', geometry.inode_tables),
               ('journal/resize bookkeeping', geometry.flex_metadata),
               ('data of the allowed changed files', allowed_extents))
    for block in sorted(differing):
        for name, region in regions:
            if block in region:
                buckets[name].add(block)
                break
        else:
            violations.append(f'differing block outside the allowed set: {block}')
    return buckets, violations


def _spans(blocks):
    spans = []
    start = previous = blocks[0]
    for block in blocks[1:]:
        if block == previous + 1:
            previous = block
            continue
        spans.append(f'{start}-{previous}' if start != previous else str(start))
        start = previous = block
    spans.append(f'{start}-{previous}' if start != previous else str(start))
    return ', '.join(spans)


def write_report(report_path, input_image, output_image, input_entries,
                 output_entries, allowed_changed_paths, violations,
                 bookkeeping_paths, buckets, input_selinux, output_selinux):
    """The comparison evidence: every path present in either image, with the
    per-image type/size/mode/uid/gid and regular-file content sha256."""
    lines = ['# m7 v1.0.4 system delta — full image comparison',
             f'input : {input_image}  sha256 {sha(input_image)}  bytes {Path(input_image).stat().st_size}',
             f'output: {output_image}  sha256 {sha(output_image)}  bytes {Path(output_image).stat().st_size}',
             '',
             'policy: allowed changed paths = ' + ', '.join(sorted(ALLOWED_CHANGED)),
             '        allowed to grow (directory entries of the added files) = '
             + ', '.join(sorted(PARENT_DIRS)),
             '        bookkeeping: superblock, free-space counters, block/inode bitmaps,'
             ' inode tables, journal, resize inode, ' + LOST_FOUND,
             '']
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
    lines += ['', '## security.selinux xattr of the changed paths']
    for path in sorted(allowed_changed_paths):
        before = input_selinux.get(path)
        after = output_selinux.get(path)
        if path not in input_entries:
            lines.append(f'  {path}: new in the output; label {after}')
        else:
            assert before is not None and after is not None, path
            lines.append(f'  {path}: {before} (identical to output: {before == after})')
    lines += ['', '## lost+found / bookkeeping subtree']
    lines += sorted(f'  {path}' for path in set(bookkeeping_paths)) or ['  (untouched)']
    lines += ['', '## byte-block classification (4 KiB blocks)']
    blocks_accounted = 0
    for name, blocks in buckets.items():
        if blocks:
            blocks_accounted += len(blocks)
            lines.append(f'  {name}: {len(blocks)} block(s) — {_spans(sorted(blocks))}')
    if blocks_accounted:
        lines.append(f'  differing blocks total: {blocks_accounted}, all accounted for above')
    else:
        lines.append('  no differing blocks')
    lines += ['', '## verdict']
    lines += ['  VIOLATION: ' + value for value in violations]
    lines.append(f'  result: {"MINIMAL DELTA CONFIRMED" if not violations else "DELTA REJECTED"}')
    report_path.write_text('\n'.join(lines) + '\n')
    return report_path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ['input', 'out']:
        p.add_argument('--' + arg, required=True, type=Path)
    p.add_argument('--bundle', type=Path,
                   help='v1.0.1 release bundle dir (default: the input image directory)')
    p.add_argument('--settingsprovider', type=Path, default=None,
                   help='T2-patched SettingsProvider APK to carry over '
                        f'(default: the pinned {SETTINGS_PROVIDER_LOCAL.name})')
    p.add_argument('--release-version', default=RELEASE_VERSION,
                   help=f'only {RELEASE_VERSION} is defined for this delta')
    a = p.parse_args()
    release = a.release_version
    assert re.fullmatch(r'\d+\.\d+\.\d+', release), release
    assert release == RELEASE_VERSION, f'this delta ships {RELEASE_VERSION} (got {release})'
    apk = a.settingsprovider or SETTINGS_PROVIDER_LOCAL
    bundle = a.bundle or a.input.parent
    build_meta = json.loads((bundle / 'system-build.json').read_text())
    bundle_manifest = json.loads((bundle / 'manifest.json').read_text())
    v101_changes = build_meta['changes']
    # The delta is defined against the official v1.0.1 bundle only.
    assert build_meta['release_version'] == BASE_RELEASE_VERSION, \
        (f'this delta is defined against the official {BASE_RELEASE_VERSION} '
         f'system image only; the bundle says {build_meta["release_version"]}')
    assert bundle_manifest['system.img']['sha256'] == build_meta['output_sha256'], \
        'bundle metadata disagree on the v1.0.1 image pin'
    assert build_meta['audio_hal_sha256'] == HAL and build_meta['wifi_firmware_sha256'] == WIFI_FW, \
        'bundle firmware pins disagree with the builder constants'
    assert '/build.prop' in v101_changes and '/etc/q5-release.json' in v101_changes, \
        'the v1.0.1 changes map must carry the release-metadata entries'
    # 1 — verify the input's sha256 FIRST; abort on any mismatch.
    input_sha = sha(a.input)
    assert input_sha == build_meta['output_sha256'], \
        (f'ABORT: input sha mismatch: got {input_sha}, expected '
         f'{build_meta["output_sha256"]} ({a.input}; is this the official '
         f'{BASE_RELEASE_VERSION} system image?)')
    print(f'[84] input verified: sha256 {input_sha}')
    # 1b — the m5 T2 SettingsProvider pin (abort BEFORE any write unless the
    # APK is byte-for-byte the file the device has run since m5).
    assert_settings_provider_pin(apk)
    # Structural preconditions on the base (abort before any write): it must
    # NOT already carry the m7 artifacts, and must contain what the delta
    # rewrites or what the v1.0.1 changes map claims installed.
    assert not path_exists(a.input, ADDED_M7_PATHS[0]) \
        and not path_exists(a.input, ADDED_M7_PATHS[1]), \
        'the v1.0.1 base already contains the m7 files — minimal-delta premise broken'
    for path in sorted((*RELEASE_STAMPED_PATHS, SETTINGS_PROVIDER_REMOTE)):
        assert path_exists(a.input, path), f'path missing in the base: {path}'
    for path, digest in sorted(v101_changes.items()):
        if digest == 'removed' or path in RELEASE_STAMPED_PATHS:
            continue
        assert path_exists(a.input, path), f'v1.0.1 changes entry missing in the base: {path}'
    # The entry the T2 APK replaces: its mode/uid/gid must be carried over.
    replaced = directory_entry(a.input, SETTINGS_PROVIDER_REMOTE)
    assert replaced is not None and replaced.type == 'file', \
        f'base lacks the regular file the T2 SettingsProvider replaces: {SETTINGS_PROVIDER_REMOTE}'
    assert replaced.sha256 is None  # ls has no hashes; content identity is a put() readback
    # 2 — fresh work copy; install the two m7 files, the T2 SettingsProvider
    # replacement and the release stamps via the builder's own primitives
    # (0644 root:root + selinux label + sha round-trip + changes record).
    assert not a.out.exists(), 'Output already exists'
    assert a.input.resolve() != a.out.resolve()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(a.input, a.out)
    with ImageEditor(a.out) as editor:
        for name, remote in M7_INSTALL:
            editor.put(Path(__file__).resolve().parent / name, remote)
        prop = editor.tmp / 'build.prop'
        editor.extract('/build.prop', prop)
        stamped = write_release_stamps(editor, prop.read_text(), release)  # builder's release code path
        prop.write_text(stamped)
        editor.put(prop, '/build.prop')
        # 3 — every §5.1 gate runs on the RESULT; any failure aborts.
        run_m7_gates(editor)
        assert_voice_capable_off(editor)
        hal_sha, wifi_sha = extract_pinned_firmware(editor)
        # 3b — the m5 T2 SettingsProvider, via the builder's own
        # --settingsprovider code path (put(): rm + write, selinux label,
        # content readback, changes record). The replaced file's metadata is
        # re-set on the fresh inode (put() writes 0644 root:root; the file it
        # replaces carries its own owner/mode) and asserted by readback.
        editor.put(apk, SETTINGS_PROVIDER_REMOTE)
        editor.debug(f'set_inode_field {SETTINGS_PROVIDER_REMOTE} mode 0{replaced.mode}')
        editor.debug(f'set_inode_field {SETTINGS_PROVIDER_REMOTE} uid {replaced.uid}')
        editor.debug(f'set_inode_field {SETTINGS_PROVIDER_REMOTE} gid {replaced.gid}')
        installed = directory_entry(a.out, SETTINGS_PROVIDER_REMOTE)
        assert installed is not None, 'the T2 SettingsProvider install vanished'
        assert (installed.mode, installed.uid, installed.gid, installed.nlink) \
            == (replaced.mode, replaced.uid, replaced.gid, replaced.nlink), \
            (f'T2 SettingsProvider metadata does not match the file it replaces: '
             f'{(installed.mode, installed.uid, installed.gid, installed.nlink)} vs '
             f'{(replaced.mode, replaced.uid, replaced.gid, replaced.nlink)}')
    fsck_repair_and_verify(a.out)
    # The two pins computed on the new image must equal the v1.0.1 values.
    assert hal_sha == build_meta['audio_hal_sha256'], \
        f'audio HAL changed on the delta image: {hal_sha}'
    assert wifi_sha == build_meta['wifi_firmware_sha256'], \
        f'Wi-Fi firmware changed on the delta image: {wifi_sha}'
    # 4 — full comparison evidence: path tree + content hashes + byte blocks.
    with tempfile.TemporaryDirectory(prefix='q5-delta-') as scratch_name:
        scratch = Path(scratch_name)
        input_entries = attach_content_hashes(a.input, walk_tree(a.input), scratch / 'in')
        output_entries = attach_content_hashes(a.out, walk_tree(a.out), scratch / 'out')
        violations, bookkeeping_paths = evaluate_entries(input_entries, output_entries)
        input_selinux = {path: xattr_selinux(a.input, path) for path in sorted(ALLOWED_CHANGED)
                         if path in input_entries}
        output_selinux = {path: xattr_selinux(a.out, path) for path in sorted(ALLOWED_CHANGED)
                          if path in output_entries}
        # Rewritten metadata files: label must be identical in both images.
        for path in sorted(ALLOWED_CHANGED & input_entries.keys() & output_entries.keys()):
            if input_selinux.get(path) != output_selinux.get(path):
                violations.append(f'security.selinux label differs for {path}: '
                                  f'{input_selinux.get(path)} -> {output_selinux.get(path)}')
        # Added m7 files: must carry the same system_file label as the metadata.
        reference_label = next((output_selinux[path] for path in sorted(RELEASE_STAMPED_PATHS)
                                if output_selinux.get(path)), None)
        for path in ADDED_M7_PATHS:
            label = output_selinux.get(path)
            if label is None or label != reference_label:
                violations.append(f'm7 file {path} must carry the system_file label like the '
                                  f'release metadata ({reference_label!r}); got {label!r}')
        allowed_extents: Set[int] = set()
        for path in sorted(ALLOWED_CHANGED | PARENT_DIRS | {LOST_FOUND}):
            if path in input_entries:
                allowed_extents |= path_extents(a.input, path)
            if path in output_entries:
                allowed_extents |= path_extents(a.out, path)
        geometry = read_geometry(a.out)
        buckets, block_violations = classify_blocks(differing_blocks(a.input, a.out),
                                                    geometry, allowed_extents)
        violations += block_violations
        report = write_report(a.out.parent / 'system-delta-comparison.txt', a.input, a.out,
                              input_entries, output_entries, ALLOWED_CHANGED,
                              violations, bookkeeping_paths, buckets,
                              input_selinux, output_selinux)
    assert not violations, (f'ABORT: the delta is not minimal ({len(violations)} violation(s)); '
                            f'see {report}:\n' + '\n'.join(violations[:10]))
    print(f'[84] comparison report: {report} — MINIMAL DELTA CONFIRMED')
    # 5 — release metadata: the v1.0.1 changes plus the two additions, with the
    # two release-stamped entries updated to exactly what this delta wrote
    # (same semantics the builder records for a --release-version run).
    changes = dict(v101_changes)
    for remote, digest in editor.changes.items():
        if remote not in v101_changes:
            assert remote in ALLOWED_CHANGED, f'unexpected delta changes entry: {remote}'
        changes[remote] = digest
    manifest = write_manifest(a.out, a.input, hal_sha, wifi_sha, changes, release,
                              path=a.out.parent / 'system-build.json')
    (a.out.parent / 'system.img.sha256').write_text(f"{manifest['output_sha256']}  system.img\n")
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
