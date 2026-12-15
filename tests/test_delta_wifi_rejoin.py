#!/usr/bin/env python3
"""Host tests for build/84_system_delta_wifi_rejoin.py (v1.0.4 system delta,
m7). In the style of tests/test_wifi_rejoin.py: a standalone script with plain
asserts. Covers the delta's abort paths and its minimal-difference policy:

  1. input sha256 mismatch aborts BEFORE any write, and the abort message
      names the recorded v1.0.1 pin;
  2. a tampered result (in-image helper content rewritten after install)
      fails §5.1 gate 1 through the REAL builder gate code (run_m7_gates);
  3. the allowed-difference set check rejects an unexpected extra file (and
      unexpected modifications/removals/shrinking parents), while accepting the
      exact allowed set (m7 files, T2 SettingsProvider replacement, stamps);
  4. the release-stamp code path stamps exactly the builder's four build.prop
      keys and the 7-field /etc/q5-release.json, and aborts on duplicates;
  5. ImageEditor.put() issues the builder's exact debugfs command sequence;
  6. path_extents parses every debugfs `stat` extent/indirect shape seen;
  7. the T2 SettingsProvider pin: the pinned file verifies, and a doctored
      APK (wrong sha / no parsable arsc / missing file) aborts before the
      delta touches the base image.

Needs e2fsprogs (mke2fs/debugfs) on the host; never flashes, never mounts,
never touches a device. The v1.0.1 release image is NOT required.
"""
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / 'build'
sys.path.insert(0, str(BUILD))
from apply_system_defaults import (  # noqa: E402  (the builder under test)
    HAL, WIFI_FW, M7_INSTALL, RELEASE_STAMPED_PATHS, ImageEditor, run_m7_gates,
    write_release_stamps, sha)
import importlib.util  # noqa: E402
_SPEC = importlib.util.spec_from_file_location('delta', BUILD / '84_system_delta_wifi_rejoin.py')
DELTA = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(DELTA)


def make_tiny_image(path: Path) -> None:
    """A 32 MiB ext4 filesystem as a stand-in system image host build."""
    subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-b', '1024', str(path), '32768'],
                   check=True, capture_output=True)


def fake_bundle(tmp: Path, honest_pin: bool = False) -> tuple[Path, Path, Path]:
    """A synthetic v1.0.1 bundle: metadata files + a two-byte input image.
    `honest_pin` records the input's REAL sha so the delta's image pin passes
    and the later checks (SettingsProvider pin) are what actually abort."""
    bundle = tmp / 'bundle'
    bundle.mkdir(parents=True)
    input_image = bundle / 'system.img'
    input_image.write_bytes(b'Q5')
    build_meta = {'input_sha256': '00' * 32,
                  'output_sha256': sha(input_image) if honest_pin else 'aa' * 32,
                  'audio_hal_sha256': HAL,
                  'wifi_firmware_sha256': WIFI_FW,
                  'changes': {'/etc/q5-wifi-address.sh': '87d5e73e01af475e428cf7230f411f36a2bb5b1ad763223998dfb759d12ff9d3',
                              '/build.prop': '30' * 32,
                              '/etc/q5-release.json': '02' * 32},
                  'release_version': '1.0.1',
                  'note': 'fixture'}
    (bundle / 'system-build.json').write_text(json.dumps(build_meta))
    (bundle / 'manifest.json').write_text(
        json.dumps({'system.img': {'bytes': 2, 'sha256': build_meta['output_sha256']}}))
    return bundle, build_meta, input_image


def run_delta(args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(BUILD / '84_system_delta_wifi_rejoin.py')] + args,
                          capture_output=True, text=True, check=False)


def test_input_sha_mismatch_aborts(tmp: Path) -> None:
    bundle, build_meta, input_image = fake_bundle(tmp)
    output = tmp / 'out-mismatch' / 'system.img'
    result = run_delta(['--input', str(input_image), '--out', str(output),
                        '--bundle', str(bundle)])
    join = result.stdout + result.stderr
    assert result.returncode != 0, join
    recorded = build_meta['output_sha256']
    wrong = sha(input_image)
    assert recorded[:16] in join and wrong[:16] in join, join
    assert 'sha mismatch' in join, join
    assert not output.exists(), 'the mismatched build must not create any output'
    # Wrong base bundle (not 1.0.1) also aborts, even with an exact pin match.
    import hashlib
    other = tmp / 'other-bundle'
    other.mkdir()
    matching = other / 'system.img'
    matching.write_bytes(b'ab')
    wanted = hashlib.sha256(matching.read_bytes()).hexdigest()
    (other / 'system-build.json').write_text(
        json.dumps({**build_meta, 'release_version': '1.0.2', 'output_sha256': wanted}))
    (other / 'manifest.json').write_text(json.dumps({'system.img': {'sha256': wanted}}))
    result = run_delta(['--input', str(matching), '--out', str(tmp / 'out-badbase/system.img'),
                        '--bundle', str(other)])
    assert result.returncode != 0
    assert '1.0.1' in result.stdout + result.stderr, result.stdout + result.stderr
    assert not (tmp / 'out-badbase/system.img').exists()


def test_tampered_result_fails_gate(tmp: Path) -> None:
    img = tmp / 'm7-tamper.ext4'
    make_tiny_image(img)
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        editor.mkdir('/etc/init')
        for name, remote in M7_INSTALL:
            editor.put(BUILD / name, remote)
        run_m7_gates(editor)  # the real gate code must pass on a clean install
        # Tamper: rewrite the in-image helper so it no longer matches the source.
        tampered = editor.tmp / 'tampered-helper.sh'
        tampered.write_text((BUILD / 'q5-wifi-rejoin.sh').read_text() + '\necho tampered\n')
        subprocess.run(['debugfs', '-w', '-R', 'rm /etc/q5-wifi-rejoin.sh', str(img)],
                       check=True, capture_output=True)
        subprocess.run(['debugfs', '-w', '-R', f'write "{tampered}" /etc/q5-wifi-rejoin.sh', str(img)],
                       check=True, capture_output=True)
        try:
            run_m7_gates(editor)
            raise SystemExit('run_m7_gates accepted a tampered image')
        except AssertionError as error:
            message = str(error)
            assert 'm7 gate 1' in message and 're-extract sha mismatch' in message, message
        # The manifest-side check of the same gate is exercised too: with an
        # honest changes map but a shifted in-image file the first assert fires
        # (above); with a corrupted changes map it fires second.
        corrupt = ImageEditor(img)
        try:
            corrupt.mkdir('/etc')
            corrupt.mkdir('/etc/init')
            corrupt.put(BUILD / 'q5-wifi-rejoin.sh', '/etc/q5-wifi-rejoin.sh')
            corrupt.put(BUILD / 'q5-wifi-rejoin.rc', '/etc/init/q5-wifi-rejoin.rc')
            corrupt.changes['/etc/q5-wifi-rejoin.sh'] = '0' * 64
            try:
                run_m7_gates(corrupt)
                raise SystemExit('gate 1 accepted a corrupted changes map')
            except AssertionError as error:
                assert 'manifest sha mismatch' in str(error), str(error)
        finally:
            corrupt._scratch.cleanup()
    finally:
        editor._scratch.cleanup()


def test_allowed_difference_policy() -> None:
    E, check = DELTA.Entry, DELTA.evaluate_entries
    input_entries = {'/foo.bin': E(1, '100644', 0, 2000, 10, 1, 'x', 'sha-foo'),
                     '/build.prop': E(2, '100644', 0, 0, 100, 1, 'x', 'sha-old'),
                     '/etc': E(3, '40755', 0, 0, 4096, 3, 'x', ''),
                     '/etc/init': E(11, '40755', 0, 0, 4096, 3, 'x', ''),
                     '/etc/q5-release.json': E(4, '100644', 0, 0, 219, 1, 'x', 'sha-rel'),
                     '/priv-app': E(12, '40755', 0, 0, 4096, 3, 'x', ''),
                     '/priv-app/SettingsProvider': E(13, '40755', 0, 0, 4096, 2, 'x', ''),
                     '/priv-app/SettingsProvider/SettingsProvider.apk':
                         E(14, '100644', 0, 2000, 287212, 1, 'x', 'sha-stock')}
    output_entries = {**input_entries,
                      '/build.prop': E(2, '100644', 0, 0, 200, 1, 'x', 'sha-new'),
                      '/etc/q5-release.json': E(4, '100644', 0, 0, 219, 1, 'x', 'sha-rel-new'),
                      '/etc': E(3, '40755', 0, 0, 8192, 3, 'x', ''),
                      '/etc/init': E(11, '40755', 0, 0, 8192, 3, 'x', ''),
                      '/etc/q5-wifi-rejoin.sh': E(9, '100644', 0, 0, 6962, 1, 'x', 'sha-m7'),
                      '/etc/init/q5-wifi-rejoin.rc': E(10, '100644', 0, 0, 643, 1, 'x', 'sha-rc'),
                      '/priv-app/SettingsProvider/SettingsProvider.apk':
                          E(14, '100644', 0, 2000, 287212, 1, 'x', DELTA.SETTINGS_PROVIDER_SHA)}
    assert DELTA.SETTINGS_PROVIDER_SHA != 'sha-stock'  # fixture sanity
    violations, bookkeeping = check(input_entries, output_entries)
    assert not violations, violations
    assert bookkeeping == [], bookkeeping
    # REQUIRED CASE: an unexpected extra file is rejected.
    with_extra = {**output_entries,
                  '/system/app/Evil/Evil.apk': E(99, '100644', 0, 0, 1, 1, 'x', 'sha-evil')}
    violations_extra, _ = check(input_entries, with_extra)
    assert any('unexpected path ADDED by the delta: /system/app/Evil/Evil.apk' in v
               for v in violations_extra), violations_extra
    # An unexpected modification is rejected.
    with_mod = {**output_entries,
                '/foo.bin': E(1, '100644', 0, 2000, 11, 1, 'x', 'sha-foo2')}
    violations_mod, _ = check(input_entries, with_mod)
    assert any('/foo.bin' in v and 'unexpected change' in v for v in violations_mod), violations_mod
    # An unexpected removal is rejected.
    with_missing = {key: value for key, value in output_entries.items() if key != '/foo.bin'}
    violations_missing, _ = check(input_entries, with_missing)
    assert any('the delta REMOVED a path: /foo.bin' in v for v in violations_missing), violations_missing
    # A parent directory that shrinks is rejected.
    shrunk = {**output_entries, '/etc': E(3, '40755', 0, 0, 2048, 3, 'x', '')}
    violations_shrunk, _ = check(input_entries, shrunk)
    assert any('shrank' in v for v in violations_shrunk), violations_shrunk
    # Release metadata left identical must be rejected (the delta is expected
    # to actually stamp 1.0.4).
    untouched = {**output_entries, '/build.prop': input_entries['/build.prop']}
    violations_same, _ = check(input_entries, untouched)
    assert any('allowed-changed path was left unchanged: /build.prop' in v
               for v in violations_same), violations_same
    # The T2 APK left content-identical is rejected too: against the official
    # v1.0.1 base the replacement must actually replace (the base carries the
    # stock APK — a content-identical base/output pair means the install was
    # skipped or the wrong base was used).
    untouched_apk = {**output_entries,
                     '/priv-app/SettingsProvider/SettingsProvider.apk':
                         input_entries['/priv-app/SettingsProvider/SettingsProvider.apk']}
    violations_apk_same, _ = check(input_entries, untouched_apk)
    assert any('allowed-changed path was left unchanged: '
               '/priv-app/SettingsProvider/SettingsProvider.apk' in v
               for v in violations_apk_same), violations_apk_same
    # The T2 APK's metadata layout must NOT change: a drifted owner is rejected.
    with_gid = {**output_entries,
                '/priv-app/SettingsProvider/SettingsProvider.apk':
                    E(14, '100644', 0, 0, 287212, 1, 'x', DELTA.SETTINGS_PROVIDER_SHA)}
    violations_gid, _ = check(input_entries, with_gid)
    assert any('metadata layout changed for /priv-app/SettingsProvider/'
               'SettingsProvider.apk' in v for v in violations_gid), violations_gid
    # lost+found bookkeeping is recorded, not rejected.
    with_lostfound = {**output_entries,
                      '/lost+found/Junk': E(42, '100644', 0, 0, 12, 1, 'x', 'sha-junk')}
    violations_lf, bookkeeping_lf = check(input_entries, with_lostfound)
    assert violations_lf == [] and bookkeeping_lf == ['/lost+found/Junk'], (violations_lf, bookkeeping_lf)
    # The policy set derives from the builder constants only.
    assert DELTA.ALLOWED_CHANGED == (frozenset(dict(M7_INSTALL).values())
                                     | frozenset(RELEASE_STAMPED_PATHS)
                                     | {DELTA.SETTINGS_PROVIDER_REMOTE})
    assert DELTA.PARENT_DIRS == {'/etc', '/etc/init', '/priv-app/SettingsProvider'}


def test_settings_provider_pin(tmp: Path) -> None:
    """The T2 SettingsProvider pin: the builder's donor pre-checks on the pinned
    file, and doctored inputs aborting (sha mismatch; donor without the T2
    arsc patch) BEFORE the delta touches the base image."""
    # Happy path on the real pin (present on the build machine; the suite
    # stays self-contained when it is not).
    pin = DELTA.SETTINGS_PROVIDER_LOCAL
    if pin.is_file():
        DELTA.assert_settings_provider_pin(pin)
    # Sha mismatch: the abort names both the got and the expected digests.
    garbage = tmp / 'wrong-sha.apk'
    garbage.write_bytes(b'not-an-apk')
    try:
        DELTA.assert_settings_provider_pin(garbage)
        raise SystemExit('pin check accepted a wrong APK')
    except AssertionError as error:
        message = str(error)
        assert 'SettingsProvider pin mismatch' in message, message
        assert sha(garbage)[:16] in message, message
        assert DELTA.SETTINGS_PROVIDER_SHA[:16] in message, message
    # And through the real CLI: a doctored APK aborts with no output image.
    bundle, _, input_image = fake_bundle(tmp / 'sp-pin', honest_pin=True)
    doctored = tmp / 'doctored-t2.apk'
    doctored.write_bytes(DELTA.SETTINGS_PROVIDER_SHA.encode()[:64])  # ≠ the T2 bytes
    result = run_delta(['--input', str(input_image), '--out', str(tmp / 'out-sp/system.img'),
                        '--settingsprovider', str(doctored), '--bundle', str(bundle)])
    join = result.stdout + result.stderr
    assert result.returncode != 0, join
    assert 'SettingsProvider pin mismatch' in join \
        and 'SettingsProvider pin missing' not in join, join
    assert not (tmp / 'out-sp' / 'system.img').exists(), \
        'the pin-mismatch abort must happen before any write'
    # Same sha, donor without a parsable resources.arsc: the builder's ARSC
    # reader fails fast — install is never reached.
    unsigned = tmp / 'no-t2-patch.apk'
    unsigned.write_bytes(b'doctor')
    saved = DELTA.SETTINGS_PROVIDER_SHA
    DELTA.SETTINGS_PROVIDER_SHA = sha(unsigned)
    try:
        try:
            DELTA.assert_settings_provider_pin(unsigned)
            raise SystemExit('pin check accepted a donor without the T2 arsc patch')
        except (AssertionError, zipfile.BadZipFile):
            pass  # fail-fast abort on the unreadable arsc: install never reached
    finally:
        DELTA.SETTINGS_PROVIDER_SHA = saved
    # A MISSING pin file aborts instead of silently skipping the carry-over.
    try:
        DELTA.assert_settings_provider_pin(tmp / 'absent.apk')
        raise SystemExit('pin check accepted a missing APK')
    except AssertionError as error:
        assert 'SettingsProvider pin missing' in str(error), str(error)


def test_release_stamps(tmp: Path) -> None:
    img = tmp / 'stamps.ext4'
    make_tiny_image(img)
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        prop = ('ro.build.version.release=7.1.2\n'
                'ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.1\n'
                'ro.build.version.incremental=q5gen7.1.0.1\n'
                'ro.product.model=Q5 Gen 7\n'
                'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.1\n')
        stamped = write_release_stamps(editor, prop, '1.0.4')
        assert stamped == prop.replace('1.0.1', '1.0.4'), stamped
        assert set(editor.changes) == {'/etc/q5-release.json'}, editor.changes
        assert editor.changes['/etc/q5-release.json'] == sha(editor.tmp / 'q5-release.json')
        release = editor.tmp / 'release-readback.json'
        editor.extract('/etc/q5-release.json', release)
        assert json.loads(release.read_text()) == {
            'name': 'Lithium 7 for Q5 Gen 7 (Q5 Mint)', 'version': '1.0.4',
            'source_ref': 'v1.0.4', 'hardware': 'Mint-style MT6582, 480x800, single front Home circle',
            'android': '7.1.2', 'kernel_profile': 'D43-R4'}, release.read_text()
        # Every release key must occur exactly once; duplicates abort.
        duplicate = prop + 'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.1\n'
        probe = ImageEditor(img)
        try:
            probe.mkdir('/etc')
            try:
                write_release_stamps(probe, duplicate, '1.0.4')
                raise SystemExit('write_release_stamps accepted a duplicate key')
            except AssertionError as error:
                assert str(error) == 'ro.modversion', str(error)
            # A missing key aborts too.
            try:
                write_release_stamps(probe, 'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.4\n', '1.0.4')
                raise SystemExit('write_release_stamps accepted missing keys')
            except AssertionError as error:
                assert str(error) == 'ro.build.display.id', str(error)
            # A non-release call leaves the changes map empty and the text alone.
            plain = ImageEditor(img)
            try:
                assert write_release_stamps(plain, prop, None) == prop
                assert plain.changes == {}
            finally:
                plain._scratch.cleanup()
        finally:
            probe._scratch.cleanup()
    finally:
        editor._scratch.cleanup()


def test_put_golden_command_sequence(tmp: Path) -> None:
    """ImageEditor.put() issues the builder's exact debugfs commands, in order,
    for a missing remote (the delta's case: the two m7 paths do not exist yet)."""
    import types
    editor = ImageEditor.__new__(ImageEditor)   # no __init__: command stream only
    editor.image = tmp / 'golden.ext4'
    editor.selinux = tmp / 'selinux-label.bin'
    editor.selinux.write_bytes(b'u:object_r:system_file:s0\0')
    editor.tmp = tmp
    editor.changes = {}
    source = tmp / 'put-source.bin'
    source.write_bytes(b'fixture-bytes')
    state = {'installed': None}
    calls = []

    def debug(command):
        calls.append(command)
        if command.startswith('stat '):
            return '' if state['installed'] else 'File not found by ext2_lookup\n'
        if command.startswith('write '):
            source_path, remote = command.split('"')[1], command.split('"')[2].strip()
            state['installed'] = (remote, Path(source_path).read_bytes())
        if command.startswith('ea_get -f '):
            Path(command.split('"')[1]).write_bytes(editor.selinux.read_bytes())
        if command.startswith('dump '):
            remote = command.split('"')[0][len('dump '):].strip()
            local = command.split('"')[1]
            assert remote == state['installed'][0]
            Path(local).write_bytes(state['installed'][1])
        return ''

    editor.debug = debug
    remote = '/etc/q5-wifi-rejoin.sh'
    editor.put(source, remote)
    expected = [
        f'stat {remote}',
        f'write "{source.resolve()}" {remote}',
        f'set_inode_field {remote} mode 0100644',
        f'set_inode_field {remote} uid 0',
        f'set_inode_field {remote} gid 0',
        f'ea_set -f "{editor.selinux}" {remote} security.selinux',
        f'ea_get -f "{tmp / "label-check.bin"}" {remote} security.selinux',
        f'dump {remote} "{tmp / "check"}"',
    ]
    assert calls == expected, '\n'.join(map(repr, calls))
    assert editor.changes == {remote: sha(source)}
    assert types is not None  # keep the import honest


def test_path_extents_parsing(tmp: Path) -> None:
    """path_extents covers every debugfs `stat` shape seen on the real images:
    single-block extents, ranges, the single-line journal, and the legacy
    indirect resize inode (which has NO EXTENTS section)."""
    img = tmp / 'extents.ext4'
    make_tiny_image(img)
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        one = editor.tmp / 'one.bin'
        one.write_bytes(b'x' * 100)                      # single data block
        multi = editor.tmp / 'multi.bin'
        multi.write_bytes(b'y' * (1024 * 2 + 700))       # spans 3 blocks
        for local, remote in ((one, '/etc/one.bin'), (multi, '/etc/multi.bin')):
            editor.put(local, remote)
        one_blocks, multi_blocks = (sorted(DELTA.path_extents(img, p))
                                    for p in ('/etc/one.bin', '/etc/multi.bin'))
        # make_tiny_image: 32 MiB / 1 KiB blocks = 32768 physical blocks.
        assert len(one_blocks) == 1, one_blocks                 # `(0):NNN` form
        assert len(multi_blocks) == 3 and multi_blocks[1:] == [multi_blocks[0] + 1,
                                                              multi_blocks[0] + 2], multi_blocks
        assert one_blocks[0] not in multi_blocks, (one_blocks, multi_blocks)
        journal = DELTA.path_extents(img, '<8>')
        assert journal, 'journal extent blocks not parsed'
        # The resize inode is legacy indirect on this mke2fs layout (no EXTENTS
        # section); the guarded stat keeps the fixture premise explicit.
        stat = DELTA.readonly_debug(img, 'stat "<7>"').clean_stdout
        assert 'EXTENTS:' not in stat, 'fixture assumption changed: <7> is extents-based'
        resize = DELTA.path_extents(img, '<7>')
        assert resize, 'legacy indirect blocks of the resize inode <7> not parsed'
        assert all(block < 32768 for block in journal | resize), (journal, resize)
    finally:
        editor._scratch.cleanup()


def main():
    with tempfile.TemporaryDirectory(prefix='q5-delta-tests-') as name:
        tmp = Path(name)
        print('1/7 input-sha-mismatch abort + wrong-base abort ... ', end='', flush=True)
        test_input_sha_mismatch_aborts(tmp)
        print('PASS')
        print('2/7 tampered result fails real gate 1 ... ', end='', flush=True)
        test_tampered_result_fails_gate(tmp)
        print('PASS')
        print('3/7 allowed-difference policy (extra/change/removal/shrink/lost+found'
              '/Replaced APK) ... ', end='', flush=True)
        test_allowed_difference_policy()
        print('PASS')
        print('4/7 release-stamp code path + duplicate/missing-key aborts ... ', end='', flush=True)
        test_release_stamps(tmp)
        print('PASS')
        print('5/7 put() golden debugfs command sequence ... ', end='', flush=True)
        test_put_golden_command_sequence(tmp)
        print('PASS')
        print('6/7 path_extents parsing (single-block/range/journal/legacy-indirect) ... ', end='', flush=True)
        test_path_extents_parsing(tmp)
        print('PASS')
        print('7/7 T2 SettingsProvider pin (m5 carry-over): aborts + pinned file verifies ... ',
              end='', flush=True)
        test_settings_provider_pin(tmp)
        print('PASS')
    print('PASS: delta-script aborts (input pin, wrong base, tampered image/gates,'
          ' T2 SettingsProvider pin), allowed-difference policy, builder release-stamp'
          ' code path, builder put() golden sequence, extent parsing')


if __name__ == '__main__':
    main()
