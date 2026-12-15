#!/usr/bin/env python3
"""Build the m8 / v1.0.5 SYSTEM DELTA image from the ACTUAL installed v1.0.4 base.

The device runs the v1.0.4 delta image (out/m7/system.img == the v1.0.4
bundle's system.img, byte-pinned), not a nine-input build, so v1.0.5 is built
as a minimal delta on exactly those bytes — the same route build/
84_system_delta_wifi_rejoin.py took against the official v1.0.1 image. This
module (.specs/bob-v1.0.5-zram-modem-lockdown-spec.md §5.1/§5.2, ADR-3) adds
ONLY:

  - the two zram artifacts (§4.1/§4.2, byte-pinned): /etc/q5-zram.sh and
    /etc/init/q5-zram.rc (ADR-2's purely additive system-side pair),
  - the ADR-6 replacement of /etc/q5-wifi-rejoin.sh IN PLACE (content swap
    to the repaired §4.3 artifact; the pinned v1.0.4 -> v1.0.5 digest
    transition old -> new), and
  - exactly the --release-version 1.0.5 release stamps the full builder
    would write (/build.prop, /etc/q5-release.json).

The rejoin rc /etc/init/q5-wifi-rejoin.rc is carried BYTE-IDENTICAL via the
base and is deliberately NOT written by this delta (its mtime equality in the
final comparison proves the delta never touched it). The m5 T2
SettingsProvider APK is verified against its §2.6 pin as a read-only input
premise and must remain byte-identical in the output — every file outside the
allowed set (including it) is immutable.

Everything that writes files, labels them, gates the release or writes the
manifest is REUSED verbatim from build/apply_system_defaults.py (ImageEditor,
write_release_stamps, assert_voice_capable_off, extract_pinned_firmware,
fsck_repair_and_verify, write_manifest), and the full input-vs-output
comparison reuses the 84 machinery exactly the way build/
85_device_partition_compare.py imports it (importlib): per-directory tree
walk, content sha256, security.selinux xattrs and a 4 KiB byte-block
classification. The comparison is a HARD GATE: every path not in the allowed
set must be byte- and metadata-identical, mtime included, or the build aborts.
ONE declared implementation deviation: a local `path_extents` replaces 84's
(whose line-level extent assert cannot parse an honestly fragmented
`(0-1):a-b, (2):c` stat line produced by the m8 delta's grown /etc inode); the
block-classification contract is unchanged — see path_extents and the F2
report.

`run_m7_gates` is intentionally NOT reused wholesale (ADR-3): its gate 1
asserts both m7 paths in the delta's own `changes` map, which can only be true
for files this delta puts() — and the rc arrives via the base. Step 4 pins the
BASELINE rejoin digest at input instead; run_zram_gates (z1–z5, §5.2) and
run_rejoin_gates (z6, §5.2) apply the image-side re-extract/sha equality
against the build/ sources and the §4 pins, mirroring the same constants.

Same mechanism as the 84 builder: debugfs writes into a fresh copy of the
raw ext4 image without mounting, then e2fsck. Never flashes a device, never
runs adb, never modifies the input image. Any abort (wrong pin, failing gate,
comparison violation) leaves NO output image behind.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_system_defaults import (
    HAL, WIFI_FW, RELEASE_STAMPED_PATHS, ImageEditor,
    extract_pinned_firmware, write_release_stamps, assert_voice_capable_off,
    fsck_repair_and_verify, write_manifest, sha)

# The 84 module's comparison machinery, loaded exactly the way
# build/85_device_partition_compare.py loads it (read-only; never modified).
_SPEC84 = importlib.util.spec_from_file_location(
    'delta84', Path(__file__).resolve().parent / '84_system_delta_wifi_rejoin.py')
M84 = importlib.util.module_from_spec(_SPEC84)
_SPEC84.loader.exec_module(M84)

RELEASE_VERSION = '1.0.5'
BASE_RELEASE_VERSION = '1.0.4'
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = ROOT / 'out' / 'Q5-Gen7-Lithium7-v1.0.4'
DEFAULT_OUT = ROOT / 'out' / 'v1.0.5' / 'system.img'

# §4.1/§4.2 pins: the two zram artifacts, the ONLY files this delta adds.
ZRAM_INSTALL = (('q5-zram.sh', '/etc/q5-zram.sh'),
                ('q5-zram.rc', '/etc/init/q5-zram.rc'))
ZRAM_SH_SHA = 'ceb03cf9eadae5ca2c5878c683836bb01b572ed7fc250fcfbd868f31724d50f9'
ZRAM_RC_SHA = 'ef036fbf30f4e1ff78fdf18734091ee3335bcbf17b0bd1465f5f90c31ba5c880'
ADDED_ZRAM_PATHS = tuple(remote for _, remote in ZRAM_INSTALL)
# ADR-6: the rejoin helper script is REPLACED (content rewrite in place); the
# rc is carried byte-identical via the base and is NOT written by this delta.
REJOIN_REMOTE = '/etc/q5-wifi-rejoin.sh'
REJOIN_SOURCE = 'q5-wifi-rejoin.sh'
REJOIN_RC_REMOTE = '/etc/init/q5-wifi-rejoin.rc'
REJOIN_OLD_SHA = '7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a'   # input/baseline pin
REJOIN_NEW_SHA = '2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8'   # §4.3 target pin
REJOIN_RC_SHA = '8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c'    # carried, unchanged
ALLOWED_CHANGED = (frozenset(ADDED_ZRAM_PATHS) | frozenset(RELEASE_STAMPED_PATHS)
                   | frozenset((REJOIN_REMOTE,)))
PARENT_DIRS = frozenset({'/etc', '/etc/init'})
M7_CARRY = {'/etc/q5-wifi-rejoin.sh': REJOIN_NEW_SHA,      # digest TRANSITIONS old -> new
            '/etc/init/q5-wifi-rejoin.rc': REJOIN_RC_SHA}  # unchanged
SETTINGS_PROVIDER_REMOTE = '/priv-app/SettingsProvider/SettingsProvider.apk'
SETTINGS_PROVIDER_SHA = 'c6fc0cc472bba80ce06752fb22bab060d487a3ff1d4f0adf15a76d0c3ece6bab'  # m5 T2 pin, restated

# z2 construct forbids, mirroring run_m7_gates gate 2 (§5.8 constants) minus
# the ADR-6 dumpsys forbids, which concern only the rejoin helper (§5.2 z2).
ZRAM_FORBIDDEN = (r'\bawk\b', r'\bsed\b', r'\[\[', r'\blocal\b', r'\blet\b', '<<<',
                  r'[A-Za-z_][A-Za-z0-9_]*\+?=\(', r'\$\{[A-Za-z_][A-Za-z0-9_]*\[',
                  # failure-safe contract forbids (§5.2 z2): no implicit abort,
                  # no swap teardown/reset, no failing exit status.
                  r'\bset\s+-[A-Za-z]*e', r'\bswapoff\b', r'\bzramctl\b', r'\breset\b',
                  r'\bexit\s+[1-9]')
ZRAM_REQUIRED = ('#!/system/bin/sh', 'set -u', '/dev/block/zram0', '/proc/swaps', 'Q5Zram')
ZRAM_UNIQUE = ('size=402653184', 'off_file=/data/misc/q5-zram.off')

# z6/r2 constants: the updated run_m7_gates gate-2/gate-3/gate-4 sets (§5.8),
# mirrored here against the same §4.3 artifact so there is no second truth.
REJOIN_FORBIDDEN = (r'\bawk\b', r'\bsed\b', r'\[\[', r'\blocal\b', r'\blet\b', '<<<',
                    r'[A-Za-z_][A-Za-z0-9_]*\+?=\(', r'\$\{[A-Za-z_][A-Za-z0-9_]*\[',
                    # ADR-6 forbids (§5.8/§5.2 z6): the dump is never buffered
                    # in a variable nor exec-bound — the stream pipeline only.
                    r'\bwcfg\b', r'\$\(\s*dumpsys', r'`[^`]*dumpsys')
REJOIN_UNIQUE = ('#!/system/bin/sh', 'set -eu',
                 '# Q5 Wi-Fi rejoin helper (m8 / v1.0.5)',
                 'dumpsys wifi 2>/dev/null | while read -r line',
                 'q5-wifi-rejoin.off',
                 'tick=20', 'min_gap=60', 'win=240', 'win_max=3',
                 'backoff=600', 'defer=75')
REJOIN_V1_FORBIDDEN = ('save_config', 'select_network', 'remove_network', 'disable_network',
                       'set_network', 'sta_autoconnect', 'SET STA_AUTOCONNECT', r'wpa_cli.*\bsave\b')


def strip_comments(text) -> str:
    """Comment-stripped body for negative lint (the contract headers themselves
    name the forbidden constructs, so lints must run without them)."""
    return '\n'.join(line for line in text.splitlines()
                     if not line.lstrip().startswith('#'))


def extract_file(image, remote, local) -> str:
    """Read-only debugfs dump of one path (input images are never modified),
    returning the extracted content's sha256."""
    result = M84.readonly_debug(image, f'dump "{remote}" "{local}"')
    local = Path(local)
    assert local.is_file(), \
        (f'ABORT: read-only debugfs dump produced nothing for {remote} '
         f'(debugfs stderr: {result.hard_errors!r})')
    digest = sha(local)
    local.unlink()
    return digest


EXTENT_LINE = re.compile(r'\((?:ET )?(\d+)(?:-(\d+))?\):\s*(\d+)(?:-(\d+))?')


def path_extents(image, path) -> Set[int]:
    """Physical ext4 blocks of a path (debugfs `stat`, read-only).

    Same machinery contract as 84's path_extents (same stat shapes: range and
    single-block extents, `ET`-flagged and multi-extent lines, and the legacy
    indirect-mapped resize inode), with ONE corrected deviation: extent
    consistency is asserted PER EXTENT — each debugfs extent maps a contiguous
    logical span to a contiguous physical span 1:1, so logical/physical spans
    must be equal. 84's line-level assert treats a standalone `(N):block`
    extent's logical index N as a range end and aborts on honestly fragmented
    inodes; the m8 delta legitimately grows /etc (two new /etc and one new
    /etc/init entry + a rewritten entry), and the post-fsck output inode can
    carry e.g. `(0-1):135240-135241, (2):135244` on one line — 84's parser
    rejects exactly that line while the image is fine. Evidence recorded in
    .specs/forge-v1.0.5-f2-report.md; 84 itself stays frozen (§13).
    """
    text = M84.readonly_debug(image, f'stat "{path}"').clean_stdout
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
            logical_lo = int(found.group(1))
            logical_hi = int(found.group(2)) if found.group(2) else logical_lo
            low = int(found.group(3))
            high = int(found.group(4)) if found.group(4) else low
            blocks.update(range(low, high + 1))
            span_logical = logical_hi - logical_lo + 1
            span_physical = high - low + 1
            assert span_logical == span_physical, \
                f'extent logical/physical span mismatch: {line!r}'
    return blocks


def run_zram_gates(editor) -> None:
    """§5.2 zram gates (pattern mirrors run_m7_gates). Any failure aborts.

    z4 by structure (the golden install is the builder's own put() sequence,
    0100644 root:root + u:object_r:system_file:s0; z1 re-extract equality plus
    the comparison label check pin it) and z5 at manifest-composition time."""
    sources = {'/etc/q5-zram.sh': ('q5-zram.sh', ZRAM_SH_SHA),
               '/etc/init/q5-zram.rc': ('q5-zram.rc', ZRAM_RC_SHA)}
    # z1: re-extract both artifacts; sha == build/ source == §4 pin; and the
    # changes-map digest is exactly the source's (manifest JSON serializes it).
    for remote, (name, pin) in sources.items():
        source = Path(__file__).resolve().parent / name
        assert source.is_file(), f'z1: build/{name} missing'
        got_source = sha(source)
        assert got_source == pin, \
            (f'z1: build/{name} does not match its §4 pin: got {got_source}, '
             f'expected {pin}')
        readback = editor.tmp / ('zram-' + name)
        editor.extract(remote, readback)
        got = sha(readback)
        assert got == pin, \
            (f'z1: re-extract sha mismatch for {remote}: got {got}, expected '
             f'{pin} (source {got_source})')
        readback.unlink()
        assert editor.changes.get(remote) == pin, \
            (f'z1: manifest sha mismatch for {remote}: '
             f'{editor.changes.get(remote)!r} != {pin}')
    script_source = Path(__file__).resolve().parent / 'q5-zram.sh'
    script_text = script_source.read_text()
    rc_text = (Path(__file__).resolve().parent / 'q5-zram.rc').read_text()
    # z2: host syntax check plus the failure-safe/POSIX lint. Negative greps
    # run on comment-stripped text: the §4.1 contract header itself names the
    # forbidden constructs ("no `set -e`", "never run swapoff", "awk/sed are
    # not a dependency"), which the verbatim artifact must keep.
    subprocess.run(['bash', '-n', str(script_source)], check=True)
    body = strip_comments(script_text)
    for pattern in ZRAM_FORBIDDEN:
        assert not re.search(pattern, body, re.I), \
            f'z2: forbidden construct {pattern!r}'
    for needle in ZRAM_REQUIRED:
        assert needle in script_text, f'z2: required marker {needle!r} missing'
    for constant in ZRAM_UNIQUE:
        assert script_text.count(constant) == 1, \
            f'z2: {constant!r} not present exactly once'
    # z3: rc lint on the comment-stripped rc.
    rc_body = strip_comments(rc_text)
    assert rc_body.count('service q5-zram ') == 1, 'z3: exactly one service q5-zram line'
    assert rc_body.count('disabled') == 1, 'z3: exactly one disabled'
    assert rc_body.count('oneshot') == 1, 'z3: exactly one oneshot'
    assert rc_body.count('on post-fs-data') == 1, 'z3: exactly one on post-fs-data trigger'
    rc_lines = rc_body.splitlines()
    trigger_index = next(i for i, line in enumerate(rc_lines)
                         if line.strip() == 'on post-fs-data')
    assert any(line.strip() == 'start q5-zram' for line in rc_lines[trigger_index + 1:]), \
        'z3: the on post-fs-data trigger must start q5-zram'
    assert 'seclabel u:r:su:s0' in rc_body, 'z3: seclabel u:r:su:s0 missing'
    for pattern in (r'\brestart\b', 'adbd', 'ccci', 'development_settings',
                    'install_non_market'):
        assert not re.search(pattern, rc_body, re.I), \
            f'z3: forbidden scope-violation string {pattern!r}'
    # z5: enforced by compose_changes() at manifest time.


def run_rejoin_gates(editor) -> None:
    """§5.2 z6 / ADR-6 gates on the REPLACED helper (r1–r4). r4 is by
    structure: keep-mode/owner/label are the builder's put() semantics,
    asserted by r1 plus the comparison label/metadata checks (as for z4)."""
    # r1: re-extract the replaced helper; sha == build/ source == §4.3 target
    # pin; changes-map digest exactly the target pin.
    source = Path(__file__).resolve().parent / REJOIN_SOURCE
    assert source.is_file(), f'r1: build/{REJOIN_SOURCE} missing'
    got_source = sha(source)
    assert got_source == REJOIN_NEW_SHA, \
        (f'r1: build/{REJOIN_SOURCE} does not match the §4.3 target pin: got '
         f'{got_source}, expected {REJOIN_NEW_SHA}')
    readback = editor.tmp / 'rejoin-helper.sh'
    editor.extract(REJOIN_REMOTE, readback)
    got = sha(readback)
    assert got == REJOIN_NEW_SHA, \
        (f'r1: re-extract sha mismatch for {REJOIN_REMOTE}: got {got}, expected '
         f'{REJOIN_NEW_SHA} (source {got_source})')
    readback.unlink()
    assert editor.changes.get(REJOIN_REMOTE) == REJOIN_NEW_SHA, \
        (f'r1: manifest sha mismatch for {REJOIN_REMOTE}: '
         f'{editor.changes.get(REJOIN_REMOTE)!r} != {REJOIN_NEW_SHA}')
    # r2: bash -n, then the §5.8 marker/forbid set on the comment-stripped
    # body (m7 gate-2 constructs PLUS the ADR-6 no-buffer forbids), the
    # bounds constants each exactly once, and the V1 forbidden-command lint.
    subprocess.run(['bash', '-n', str(source)], check=True)
    script_text = source.read_text()
    assert script_text.splitlines()[0] == '#!/system/bin/sh', \
        'r2: the first line must be the /system/bin/sh shebang'
    for marker in REJOIN_UNIQUE:
        assert script_text.count(marker) == 1, \
            f'r2: {marker!r} not present exactly once'
    body = strip_comments(script_text)
    for pattern in REJOIN_FORBIDDEN:
        assert not re.search(pattern, body, re.I), \
            f'r2: forbidden construct {pattern!r}'
    for pattern in REJOIN_V1_FORBIDDEN:
        assert not re.search(pattern, body, re.I), \
            f'r2: forbidden supplicant command {pattern!r}'
    for needle in ('enable_network', 'reconnect'):
        assert needle in body, f'r2: required order {needle!r} missing'
    # r3: the in-image rc re-extracts to the carried pin and is byte-equal to
    # build/q5-wifi-rejoin.rc — the file this delta NEVER writes.
    rc_source = Path(__file__).resolve().parent / 'q5-wifi-rejoin.rc'
    assert sha(rc_source) == REJOIN_RC_SHA, \
        (f'r3: build/q5-wifi-rejoin.rc does not match its §2.6 pin: '
         f'{sha(rc_source)} != {REJOIN_RC_SHA}')
    rc_readback = editor.tmp / 'rejoin-carried.rc'
    editor.extract(REJOIN_RC_REMOTE, rc_readback)
    got_rc = sha(rc_readback)
    assert got_rc == REJOIN_RC_SHA, \
        (f'r3: in-image {REJOIN_RC_REMOTE} sha mismatch: got {got_rc}, expected '
         f'{REJOIN_RC_SHA} (the carried rc must stay byte-identical)')
    assert rc_readback.read_bytes() == rc_source.read_bytes(), \
        'r3: the in-image rejoin rc is not byte-equal to build/q5-wifi-rejoin.rc'
    rc_readback.unlink()


def compose_changes(base_changes, editor_changes) -> Dict[str, str]:
    """z5 manifest identity (§5.1 step 8 / §5.2): the final `changes` map
    equals the v1.0.4 map with EXACTLY the two zram additions, the two stamp
    digest updates, and the rejoin sh digest transition (old -> new; the rc
    digest unchanged). Any other key or value drift aborts."""
    changes = dict(base_changes)
    for remote, digest in sorted(editor_changes.items()):
        if remote in ADDED_ZRAM_PATHS:
            assert remote not in base_changes, \
                f'z5: {remote} cannot already be a v1.0.4 changes key'
        else:
            assert remote in RELEASE_STAMPED_PATHS or remote == REJOIN_REMOTE, \
                f'z5: unexpected delta changes key: {remote}'
        changes[remote] = digest
    drift = {key: (base_changes.get(key), changes.get(key))
             for key in sorted(set(base_changes) | set(changes))
             if base_changes.get(key) != changes.get(key)}
    expected_drift = {
        ADDED_ZRAM_PATHS[0]: (None, ZRAM_SH_SHA),
        ADDED_ZRAM_PATHS[1]: (None, ZRAM_RC_SHA),
        '/build.prop': (base_changes['/build.prop'], changes['/build.prop']),
        '/etc/q5-release.json': (base_changes['/etc/q5-release.json'],
                                 changes['/etc/q5-release.json']),
        REJOIN_REMOTE: (REJOIN_OLD_SHA, REJOIN_NEW_SHA),
    }
    for remote in RELEASE_STAMPED_PATHS:
        assert base_changes[remote] != changes[remote], \
            f'z5: stamp digest unchanged: {remote}'
    assert drift == expected_drift, \
        ('z5: the manifest changes map is not the pinned v1.0.4 -> v1.0.5 '
         'overlay. unexpected drift: '
         + '; '.join(f'{key}: {pair[0]!r} -> {pair[1]!r}'
                     for key, pair in sorted(drift.items()))
         + '. expected exactly: '
         + '; '.join(f'{key}: {pair[0]!r} -> {pair[1]!r}'
                     for key, pair in sorted(expected_drift.items())))
    assert changes[REJOIN_REMOTE] == M7_CARRY[REJOIN_REMOTE] \
        and changes[REJOIN_RC_REMOTE] == M7_CARRY[REJOIN_RC_REMOTE], \
        'z5: the final m7 carry-over digests are not the pinned pair'
    return changes


def evaluate_entries(input_entries, output_entries) -> Tuple[list, list]:
    """Path-level m8 policy check (§5.1 step 7). Returns
    (violations, bookkeeping_paths).

    Allowed: the two zram files (added; the builder's own artifacts), the
    release stamps and /etc/q5-wifi-rejoin.sh (content REWRITTEN — the rejoin
    helper's content swap is pinned BY DIGEST on both sides: input must hash
    the v1.0.4 baseline, output the §4.3 target), the parent directories of
    the added/replaced files (may only grow — their directory entries), and
    the lost+found subtree (bookkeeping). Everything else must be byte- and
    metadata-identical, mtime included — the rejoin rc included, whose mtime
    equality proves the delta never touched it.
    """
    violations = []
    bookkeeping_paths = []

    def bookkeeping(path):
        return path == M84.LOST_FOUND or path.startswith(M84.LOST_FOUND + '/')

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
    missing_zram = [path for path in ADDED_ZRAM_PATHS if path not in output_entries]
    if missing_zram:
        violations.append(f'the delta did not add the zram file(s): {missing_zram}')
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
        if path == REJOIN_REMOTE:
            # ADR-6 content replacement, accounted BY PIN — the transition
            # must be exactly old -> new, never same-digest "rewrites".
            if before.sha256 != REJOIN_OLD_SHA or after.sha256 != REJOIN_NEW_SHA:
                violations.append(
                    f'rejoin helper replacement is not the pinned transition '
                    f'{REJOIN_OLD_SHA} -> {REJOIN_NEW_SHA}: input {before.sha256}, '
                    f'output {after.sha256} ({path})')
            violations.extend(layout_violations(path, before, after))
        elif path in RELEASE_STAMPED_PATHS:
            # Rewritten by design: content must change, metadata layout must not.
            if before.type == 'file' and before.sha256 == after.sha256:
                violations.append(f'allowed-changed path was left unchanged: {path}')
            violations.extend(layout_violations(path, before, after))
        elif path in PARENT_DIRS:
            # Directory entries for the new/rewritten files: only growth allowed.
            if after.type != 'dir' or after.size < before.size:
                violations.append(f'parent directory of an added/rewritten file shrank: {path}')
            violations.extend(layout_violations(path, before, after))
        else:
            # Everything else: FULLY identical — mtime included (the rejoin rc,
            # the m5 T2 SettingsProvider APK and every other file).
            if before != after:
                violations.append(f'unexpected change: {path} '
                                  f'({before.descriptor()} -> {after.descriptor()})')
    return violations, bookkeeping_paths


def write_report(report_path, input_image, output_image, input_entries,
                 output_entries, violations, bookkeeping_paths, buckets,
                 input_selinux, output_selinux):
    """The comparison evidence: every path present in either image, with the
    per-image type/size/mode/uid/gid and regular-file content sha256."""
    lines = ['# m8 v1.0.5 system delta — full image comparison',
             f'input : {input_image}  sha256 {sha(input_image)}  bytes {Path(input_image).stat().st_size}',
             f'output: {output_image}  sha256 {sha(output_image)}  bytes {Path(output_image).stat().st_size}',
             '',
             'policy: added paths = ' + ', '.join(sorted(ADDED_ZRAM_PATHS)),
             '        rewritten-content paths (metadata layout identical) = '
             + ', '.join(sorted(RELEASE_STAMPED_PATHS)),
             f'        replaced BY PIN (ADR-6) = {REJOIN_REMOTE}: '
             f'{REJOIN_OLD_SHA} -> {REJOIN_NEW_SHA} (the §4.3 target, 8528 bytes)',
             f'        carried byte-identical from the base (NEVER written; '
             f'mtime equality enforced) = {REJOIN_RC_REMOTE} ({REJOIN_RC_SHA})',
             f'        immutable carry-over asserted at input = {SETTINGS_PROVIDER_REMOTE} '
             f'({SETTINGS_PROVIDER_SHA})',
             '        allowed to grow (directory entries of the added/rewritten files) = '
             + ', '.join(sorted(PARENT_DIRS)),
             '        bookkeeping: superblock, free-space counters, block/inode bitmaps,'
             ' inode tables, journal, resize inode, ' + M84.LOST_FOUND,
             '        everything else: byte- and metadata-identical, mtime included.',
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
    lines += ['', '## security.selinux xattr of the changed/added paths']
    for path in sorted(ALLOWED_CHANGED):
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
            lines.append(f'  {name}: {len(blocks)} block(s) — {M84._spans(sorted(blocks))}')
    if blocks_accounted:
        lines.append(f'  differing blocks total: {blocks_accounted}, all accounted for above')
    else:
        lines.append('  no differing blocks')
    lines += ['', '## verdict']
    lines += ['  VIOLATION: ' + value for value in violations]
    lines.append(f'  result: {"MINIMAL DELTA CONFIRMED" if not violations else "DELTA REJECTED"}')
    report_path.write_text('\n'.join(lines) + '\n')
    return report_path


def check_bundle(bundle, input_image) -> Tuple[dict, dict]:
    """§5.1 steps 2–4: bundle metadata pins, the input image pin, and the
    read-only structural premises. Aborts BEFORE any write."""
    build_meta = json.loads((bundle / 'system-build.json').read_text())
    bundle_manifest = json.loads((bundle / 'manifest.json').read_text())
    base_changes = build_meta['changes']
    assert build_meta['release_version'] == BASE_RELEASE_VERSION, \
        (f'this delta is defined against the installed {BASE_RELEASE_VERSION} '
         f'system image only; the bundle says {build_meta["release_version"]}')
    assert bundle_manifest['system.img']['sha256'] == build_meta['output_sha256'], \
        'bundle metadata disagree on the v1.0.4 image pin'
    assert build_meta['audio_hal_sha256'] == HAL and build_meta['wifi_firmware_sha256'] == WIFI_FW, \
        'bundle firmware pins disagree with the builder constants'
    assert '/build.prop' in base_changes and '/etc/q5-release.json' in base_changes, \
        'the v1.0.4 changes map must carry the release-metadata entries'
    # The m7 v1.0.4 baseline entries (the input side of the ADR-6 pin pair):
    # a bundle already claiming the target digest is not a v1.0.4 base.
    assert base_changes.get(REJOIN_REMOTE) == REJOIN_OLD_SHA, \
        (f'ABORT: the bundle changes map must carry the v1.0.4 BASELINE rejoin '
         f'helper digest {REJOIN_OLD_SHA} at {REJOIN_REMOTE}; got '
         f'{base_changes.get(REJOIN_REMOTE)!r} (an input at {REJOIN_NEW_SHA} or '
         f'at any other digest aborts: the delta applies to the v1.0.4 '
         f'baseline exactly once)')
    assert base_changes.get(REJOIN_RC_REMOTE) == REJOIN_RC_SHA, \
        (f'ABORT: the bundle changes map must carry the carried rejoin rc '
         f'digest {REJOIN_RC_SHA} at {REJOIN_RC_REMOTE}; got '
         f'{base_changes.get(REJOIN_RC_REMOTE)!r}')
    assert base_changes.get(SETTINGS_PROVIDER_REMOTE) == SETTINGS_PROVIDER_SHA, \
        (f'ABORT: the bundle changes map must carry the m5 T2 SettingsProvider '
         f'pin {SETTINGS_PROVIDER_SHA} at {SETTINGS_PROVIDER_REMOTE}; got '
         f'{base_changes.get(SETTINGS_PROVIDER_REMOTE)!r}')
    # 3 — verify the input's sha256 FIRST; abort on any mismatch.
    input_sha = sha(input_image)
    assert input_sha == build_meta['output_sha256'], \
        (f'ABORT: input sha mismatch: got {input_sha}, expected '
         f'{build_meta["output_sha256"]} ({input_image}; is this the installed '
         f'{BASE_RELEASE_VERSION} system image?)')
    print(f'[86] input verified: sha256 {input_sha}')
    # 4 — read-only structural premises on the input: the m7 paths PRESENT,
    # the zram paths ABSENT, and the stamped/SettingsProvider paths PRESENT.
    for path in sorted(ADDED_ZRAM_PATHS):
        assert not M84.path_exists(input_image, path), \
            f'ABORT: the {BASE_RELEASE_VERSION} base already contains {path} — minimal-delta premise broken'
    for path in sorted((*M7_CARRY, *RELEASE_STAMPED_PATHS, SETTINGS_PROVIDER_REMOTE)):
        assert M84.path_exists(input_image, path), \
            f'ABORT: path missing in the {BASE_RELEASE_VERSION} base: {path}'
    with tempfile.TemporaryDirectory(prefix='q5-delta-zram-premise-') as scratch_name:
        scratch = Path(scratch_name)
        got_baseline = extract_file(input_image, REJOIN_REMOTE, scratch / 'base-rejoin.sh')
        assert got_baseline == REJOIN_OLD_SHA, \
            (f'ABORT: the base image rejoin helper is at an unexpected digest: got '
             f'{got_baseline}, expected the v1.0.4 baseline {REJOIN_OLD_SHA} (at '
             f'{REJOIN_REMOTE}; an input already at the target {REJOIN_NEW_SHA} or '
             f'at any other digest aborts: the delta applies to the v1.0.4 '
             f'baseline exactly once)')
        got_rc = extract_file(input_image, REJOIN_RC_REMOTE, scratch / 'base-rejoin.rc')
        assert got_rc == REJOIN_RC_SHA, \
            (f'ABORT: the base image rejoin rc is at an unexpected digest: got '
             f'{got_rc}, expected the carried pin {REJOIN_RC_SHA} (at '
             f'{REJOIN_RC_REMOTE})')
        got_apk = extract_file(input_image, SETTINGS_PROVIDER_REMOTE,
                               scratch / 'base-settingsprovider.apk')
        assert got_apk == SETTINGS_PROVIDER_SHA, \
            (f'ABORT: the base SettingsProvider is not the pinned m5 T2 APK: got '
             f'{got_apk}, expected {SETTINGS_PROVIDER_SHA} '
             f'({SETTINGS_PROVIDER_REMOTE})')
    print(f'[86] baseline pins verified: rejoin sh {REJOIN_OLD_SHA}, '
          f'rejoin rc {REJOIN_RC_SHA}, T2 SettingsProvider {SETTINGS_PROVIDER_SHA}')
    return build_meta, base_changes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, default=None,
                   help=f'{BASE_RELEASE_VERSION} base system image '
                        f'(default: <bundle>/system.img)')
    p.add_argument('--bundle', type=Path, default=DEFAULT_BUNDLE,
                   help=f'the pinned {BASE_RELEASE_VERSION} release bundle dir '
                        f'(default: {DEFAULT_BUNDLE})')
    p.add_argument('--out', type=Path, default=DEFAULT_OUT,
                   help=f'output image; must not exist (default: {DEFAULT_OUT})')
    a = p.parse_args()
    input_image = a.input or (a.bundle / 'system.img')
    assert input_image.is_file(), f'ABORT: input image missing: {input_image}'
    # 1 — preflight BEFORE anything is created or written: the output path
    # must be absent (failures must not clobber or leave a plausible image).
    assert not a.out.exists(), f'ABORT: Output already exists: {a.out}'
    assert input_image.resolve() != a.out.resolve(), 'ABORT: output equals input'
    build_meta, base_changes = check_bundle(a.bundle, input_image)
    try:
        # 2/5 — fresh work copy; install the two zram artifacts, the ADR-6
        # rejoin replacement and the release stamps via the builder's own
        # primitives (0100644 root:root + selinux label + sha round-trip +
        # changes record). The copy is inside the cleanup scope so even a
        # half-written work copy can never survive an abort.
        a.out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(input_image, a.out)
        with ImageEditor(a.out) as editor:
            for name, remote in ZRAM_INSTALL:
                editor.put(Path(__file__).resolve().parent / name, remote)
            editor.put(Path(__file__).resolve().parent / REJOIN_SOURCE, REJOIN_REMOTE)
            prop = editor.tmp / 'build.prop'
            editor.extract('/build.prop', prop)
            stamped = write_release_stamps(editor, prop.read_text(), RELEASE_VERSION)
            prop.write_text(stamped)
            editor.put(prop, '/build.prop')
            # 5 — every §5.1/§5.2 gate runs on the RESULT; any failure aborts.
            run_zram_gates(editor)
            run_rejoin_gates(editor)
            # m8 scope gate: this delta may legitimately write NOTHING else.
            stray = sorted(set(editor.changes) - ALLOWED_CHANGED)
            assert not stray, f'ABORT: the m8 delta wrote outside the allowed set: {stray}'
            missing = sorted(set(ADDED_ZRAM_PATHS + (REJOIN_REMOTE,)) - set(editor.changes))
            assert not missing, f'ABORT: the m8 delta failed to write its own artifacts: {missing}'
            assert_voice_capable_off(editor)
            hal_sha, wifi_sha = extract_pinned_firmware(editor)
        # 6 — the builder's e2fsck pass on the output, then the firmware pins.
        fsck_repair_and_verify(a.out)
        assert hal_sha == build_meta['audio_hal_sha256'], \
            (f'ABORT: audio HAL changed on the delta image: {hal_sha} != '
             f'{build_meta["audio_hal_sha256"]}')
        assert wifi_sha == build_meta['wifi_firmware_sha256'], \
            (f'ABORT: Wi-Fi firmware changed on the delta image: {wifi_sha} != '
             f'{build_meta["wifi_firmware_sha256"]}')
        # 7 — full comparison evidence: path tree + content hashes + selinux
        # xattrs + byte blocks (the 84 machinery).
        with tempfile.TemporaryDirectory(prefix='q5-delta-zram-') as scratch_name:
            scratch = Path(scratch_name)
            input_entries = M84.attach_content_hashes(
                input_image, M84.walk_tree(input_image), scratch / 'in')
            output_entries = M84.attach_content_hashes(
                a.out, M84.walk_tree(a.out), scratch / 'out')
            violations, bookkeeping_paths = evaluate_entries(input_entries, output_entries)
            input_selinux = {path: M84.xattr_selinux(input_image, path)
                             for path in sorted(ALLOWED_CHANGED) if path in input_entries}
            output_selinux = {path: M84.xattr_selinux(a.out, path)
                              for path in sorted(ALLOWED_CHANGED) if path in output_entries}
            # Rewritten metadata files: label must be identical in both images.
            for path in sorted(ALLOWED_CHANGED & input_entries.keys() & output_entries.keys()):
                if input_selinux.get(path) != output_selinux.get(path):
                    violations.append(f'security.selinux label differs for {path}: '
                                      f'{input_selinux.get(path)} -> {output_selinux.get(path)}')
            # Added zram files and the replaced rejoin script must carry the
            # same system_file label as the release metadata (z4/r4).
            reference_label = next((output_selinux[path]
                                    for path in sorted(RELEASE_STAMPED_PATHS)
                                    if output_selinux.get(path)), None)
            for path in (*ADDED_ZRAM_PATHS, REJOIN_REMOTE):
                label = output_selinux.get(path)
                if label is None or label != reference_label:
                    violations.append(f'{path} must carry the system_file label like '
                                      f'the release metadata ({reference_label!r}); '
                                      f'got {label!r}')
            allowed_extents: Set[int] = set()
            for path in sorted(ALLOWED_CHANGED | PARENT_DIRS | {M84.LOST_FOUND}):
                if path in input_entries:
                    allowed_extents |= path_extents(input_image, path)
                if path in output_entries:
                    allowed_extents |= path_extents(a.out, path)
            geometry = M84.read_geometry(a.out)
            buckets, block_violations = M84.classify_blocks(
                M84.differing_blocks(input_image, a.out), geometry, allowed_extents)
            violations += block_violations
            report = write_report(a.out.parent / 'system-delta-comparison.txt',
                                  input_image, a.out, input_entries, output_entries,
                                  violations, bookkeeping_paths, buckets,
                                  input_selinux, output_selinux)
        assert not violations, \
            (f'ABORT: the delta is not minimal ({len(violations)} violation(s)); '
             f'see {report}:\n' + '\n'.join(violations[:10]))
        print(f'[86] comparison report: {report} — MINIMAL DELTA CONFIRMED')
        # 8 — release metadata: the v1.0.4 changes with EXACTLY the two zram
        # additions, the two stamp digest updates and the pinned rejoin sh
        # digest transition (compose_changes asserts the exact drift set, z5).
        changes = compose_changes(base_changes, editor.changes)
        manifest = write_manifest(a.out, input_image, hal_sha, wifi_sha, changes,
                                  RELEASE_VERSION,
                                  path=a.out.parent / 'system-build.json')
        (a.out.parent / 'system.img.sha256').write_text(
            f"{manifest['output_sha256']}  system.img\n")
        print(json.dumps(manifest, indent=2))
    except BaseException:
        # Failures must not leave a plausible final image (§8-F7): remove the
        # half-built image and its fsck log; the comparison report of a
        # REJECTED delta stays on disk as evidence for review.
        for path in (a.out, a.out.with_suffix('.fsck.txt')):
            Path(path).unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    main()
