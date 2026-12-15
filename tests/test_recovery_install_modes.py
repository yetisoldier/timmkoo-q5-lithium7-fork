#!/usr/bin/env python3
"""Verify that upgrade mode cannot call the factory-reset data operations.

Covers the v1.0.5 spec section 5.7 upgrade-pair gate (spec section 9 case 9)
and the section 5.3 packaging gates this wave couples to it: the five
data-preserving pairs, every refused source/target/pair combination, the
no-wipe/no-PTY flow shape, and the packager's stock-boot refusal, change-map
digest pins and bundled-installer copy integrity.
"""
import contextlib
import gzip
import hashlib
import importlib.util
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'build/install_adb_recovery.py'
spec = importlib.util.spec_from_file_location('q5_installer', PATH)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

# The packager (spec section 5.3) resolves its build/-local imports by name.
BUILD = Path(__file__).resolve().parents[1] / 'build'
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))
package_spec = importlib.util.spec_from_file_location('q5_package_checkpoint', BUILD / 'package_checkpoint.py')
packager = importlib.util.module_from_spec(package_spec)
package_spec.loader.exec_module(packager)


class FakeRecovery:
    def __init__(self):
        self.commands = []
        self.version = '1.0.0'
        self.android = '7.1.2'
        self.packages = True
        self.keys = True
        self.key_hash = 'b' * 64

    def shell(self, command):
        self.commands.append(command)
        if command == 'cat /system/etc/q5-release.json':
            return json.dumps({'name': 'Lithium 7 for Q5 Gen 7 (Q5 Mint)',
                               'android': self.android, 'version': self.version})
        if command.startswith('twrp mount '):
            return 'Mounted'
        if command == 'sha256sum /data/system/packages.xml':
            assert self.packages, 'Missing package database'
            return 'a' * 64 + '  /data/system/packages.xml\n'
        if command.startswith('for key in '):
            return self.key_hash + '  /data/misc/vold/expand_1234-abcd.key\n' if self.keys else ''
        if command == 'twrp format data':
            self.packages = self.keys = False
            return 'Formatted'
        if command == 'twrp wipe cache':
            return 'Wiped'
        if command.startswith('test ! -e /data/system/packages.xml'):
            return 'clean' if not self.packages else ''
        if command.startswith('test ! -d /data/misc/vold'):
            return 'clean' if not self.keys else ''
        raise AssertionError('Unexpected recovery command')


class Modes(unittest.TestCase):
    def test_upgrade_preserves_data(self):
        recovery = FakeRecovery()
        before = installer.prepare_upgrade(recovery.shell, '1.0.1')
        installer.finish_data(recovery.shell, False, before)
        self.assertTrue(recovery.packages and recovery.keys)
        self.assertFalse(any('format' in c or 'wipe' in c for c in recovery.commands))

    def test_changed_key_refused(self):
        recovery = FakeRecovery()
        before = installer.prepare_upgrade(recovery.shell, '1.0.1')
        recovery.key_hash = 'c' * 64
        with self.assertRaises(AssertionError):
            installer.finish_data(recovery.shell, False, before)

    def test_unsupported_source_refused(self):
        for field, value in [('version', '0.9.0'), ('android', '4.4.2')]:
            recovery = FakeRecovery()
            setattr(recovery, field, value)
            with self.assertRaises(AssertionError):
                installer.prepare_upgrade(recovery.shell, '1.0.1')

    def test_missing_data_refused(self):
        recovery = FakeRecovery()
        recovery.packages = False
        with self.assertRaises(AssertionError):
            installer.prepare_upgrade(recovery.shell, '1.0.1')

    def test_v105_pair_preserves_data_including_changed_key(self):
        """Spec section 5.7: the work-package pair keeps every preservation guarantee.

        The installed 1.0.4 stamp is accepted for the 1.0.5 bundle target,
        fingerprints are taken before any upgrade step, finish_data never
        formats in upgrade mode, and a flipped adopted-storage key hash after
        the pair still refuses with the do-not-reboot assertion.
        """
        recovery = FakeRecovery()
        recovery.version = '1.0.4'
        before = installer.prepare_upgrade(recovery.shell, '1.0.5')
        self.assertTrue(recovery.packages and recovery.keys)
        installer.finish_data(recovery.shell, False, before)
        self.assertTrue(recovery.packages and recovery.keys)
        self.assertFalse(any('format' in c or 'wipe' in c for c in recovery.commands))
        recovery.key_hash = 'd' * 64
        with self.assertRaises(AssertionError) as raised:
            installer.finish_data(recovery.shell, False, before)
        self.assertIn('do not reboot', str(raised.exception))

    def test_factory_reset_is_explicit(self):
        recovery = FakeRecovery()
        installer.finish_data(recovery.shell, True, None)
        self.assertFalse(recovery.packages or recovery.keys)
        self.assertIn('twrp format data', recovery.commands)
        self.assertIn('twrp wipe cache', recovery.commands)

    def test_missing_upgrade_state_refused(self):
        with self.assertRaises(AssertionError):
            installer.finish_data(FakeRecovery().shell, False, None)

    def test_arguments_are_mutually_exclusive(self):
        for flags in [[], ['--upgrade', '--factory-reset']]:
            with patch('sys.argv', [str(PATH), '--serial', 'test', *flags]):
                with self.assertRaises(SystemExit) as error, contextlib.redirect_stderr(io.StringIO()):
                    installer.main()
                self.assertEqual(error.exception.code, 2)


class TransportFixtureReached(Exception):
    """Raised by the stubbed adb I/O to stop installer.main() deterministically.

    The installer performs its first binary device-facing call (the no-PTY
    transport fixture) only after the upgrade-target gate, the installed-source
    check and the mount-preparation sequence, so reaching this sentinel with
    --upgrade proves the target gate accepted the bundle while stopping the
    flow before any partition write could be attempted.
    """


class UpgradeTargetGate(unittest.TestCase):
    """Drive the real installer.main() upgrade gates on the host only.

    Builds a minimal bundle directory (sizes equal to the real partition sizes,
    deterministic contents), stubs every adb call with canned recovery answers
    and asserts that --upgrade accepts exactly the five tested source->target
    pairs (spec section 9 case 9) and refuses every other target or pair --
    via the real assertions, never copies of them. No real adb, device or flash
    is ever touched: the binary-transport stage is stubbed out.
    """

    RELEASE_STAMP = {'name': 'Lithium 7 for Q5 Gen 7 (Q5 Mint)',
                     'android': '7.1.2', 'version': '1.0.0'}
    DUMCHAR = ('preloader  0x40000  0x0  0x40000  1  1\n'
               'bootimg  0x1000000  0x1d80000  0x1000000  1  1\n'
               'logo  0x300000  0x4400000  0x300000  1  1\n'
               'android  0x33400000  0x5100000  0x33400000  1  1\n'
               'misc  0x80000  0x3850000  0x80000  1  1\n')
    FSTAB = '/dev/block/mmcblk0p7 /data ext4 rw,data=journal 0 0\n'
    MOUNTS = 'rootfs / rootfs ro,seclabel 0 0\n/tmp /tmp tmpfs rw 0 0\n'
    BOARD_CHECKS = ['id', 'getprop ro.board.platform', 'getprop ro.twrp.version',
                    'cat /proc/dumchar_info', 'cat /etc/recovery.fstab']
    POSITIVE_PAIRS = [('1.0.0', '1.0.1'), ('1.0.1', '1.0.1'),
                      ('1.0.0', '1.0.4'), ('1.0.1', '1.0.4'),
                      ('1.0.4', '1.0.5')]
    REFUSED_PAIRS = [('1.0.0', '1.0.5'), ('1.0.1', '1.0.5'),
                     ('1.0.4', '1.0.1'), ('1.0.4', '1.0.4'),
                     ('1.0.5', '1.0.1')]

    @classmethod
    def setUpClass(cls):
        cls.bundle = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        images = {
            'boot.img': bytes(range(256)) * (0x1000000 // 256),
            'system.img': bytes(range(256)) * 16,  # exact 4096-byte blocks
            'logo.bin': bytes(range(256)) * (0x300000 // 256),
        }
        manifest = {}
        for name, content in images.items():
            (cls.bundle / name).write_bytes(content)
            manifest[name] = {'bytes': len(content),
                              'sha256': hashlib.sha256(content).hexdigest()}
        (cls.bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')

    def _recovery_shell(self, command):
        if command == 'id':
            return 'uid=0(root) gid=0(root) groups=0(root)\n'
        if command == 'getprop ro.board.platform':
            return 'mt6582\n'
        if command == 'getprop ro.twrp.version':
            return '3.7.0-12\n'
        if command == 'cat /proc/dumchar_info':
            return self.DUMCHAR
        if command == 'cat /etc/recovery.fstab':
            return self.FSTAB
        if command.startswith('twrp mount ') or command.startswith('twrp unmount '):
            return 'Mounted\n'
        if command == 'cat /system/etc/q5-release.json':
            return json.dumps(self.stamp) + '\n'
        if command == 'sha256sum /data/system/packages.xml':
            return 'a' * 64 + '  /data/system/packages.xml\n'
        if command.startswith('for key in '):
            return 'b' * 64 + '  /data/misc/vold/expand_1234-abcd.key\n'
        if command == 'cat /proc/mounts':
            return self.MOUNTS
        raise AssertionError('Unexpected recovery command: ' + command)

    def run_upgrade(self, release_version, installed_version='1.0.0'):
        """Run installer.main() in --upgrade mode against one bundle; return the recovery shell commands seen."""
        (self.bundle / 'system-build.json').write_text(
            json.dumps({'release_version': release_version}) + '\n')
        self.stamp = dict(self.RELEASE_STAMP, version=installed_version)

        def stubbed_check_output(cmd, *args, **kwargs):
            self.assertEqual(cmd[:4], ['adb', '-s', 'test', 'shell'], cmd)
            command = cmd[4]
            self.seen.append(command)
            return self._recovery_shell(command)

        def refuse_device_io(*args, **kwargs):
            raise TransportFixtureReached('stub stopped the flow before any device I/O')

        self.seen = []
        with patch.object(installer.subprocess, 'check_output',
                          side_effect=stubbed_check_output), \
                patch.object(installer.subprocess, 'run', side_effect=refuse_device_io), \
                patch.object(installer.subprocess, 'Popen', side_effect=refuse_device_io):
            with patch('sys.argv', [str(PATH), '--directory', str(self.bundle),
                                    '--serial', 'test', '--upgrade']):
                installer.main()
        return self.seen

    def test_gate_accepts_all_five_tested_pairs(self):
        """Spec section 5.7: exactly the five proven data-preserving pairs flow on.

        Replaces test_gate_accepts_only_the_tested_targets; the former blanket
        refusal of target 1.0.5 moves here as the single work-package pair row
        (installed 1.0.4 -> bundle 1.0.5).
        """
        for source, target in self.POSITIVE_PAIRS:
            with self.subTest(source=source, target=target):
                with self.assertRaises(TransportFixtureReached):
                    self.run_upgrade(target, installed_version=source)
                # The installed-source check ran (the pair gate held for this
                # row and data fingerprints were taken), and the flow was
                # stopped at the first binary transport call only — every adb
                # call stayed a shell query (enforced by the stub), none was a
                # device write, and nothing ever touched a wipe/format path.
                self.assertIn('cat /system/etc/q5-release.json', self.seen)
                self.assertIn('sha256sum /data/system/packages.xml', self.seen)
                self.assertIn('twrp unmount system', self.seen)
                self.assertEqual(self.seen[-1], 'cat /proc/mounts')
                self.assertFalse(any('format' in c or 'wipe' in c for c in self.seen))

    def test_gate_refuses_untested_targets(self):
        for release_version in ['1.0.0', '1.0.6', '2.0.0']:
            with self.subTest(release_version=release_version):
                with self.assertRaises(AssertionError) as raised:
                    self.run_upgrade(release_version)
                self.assertEqual(str(raised.exception),
                                 'Upgrade target must be a tested v1.0.1, v1.0.4 or v1.0.5')
                # Refused exactly at the gate: the five board checks ran, but
                # no twrp command and no installed-identity read ever started.
                self.assertEqual(self.seen, self.BOARD_CHECKS)
                self.assertFalse(any(c.startswith('twrp ') for c in self.seen))
                self.assertNotIn('cat /system/etc/q5-release.json', self.seen)
                self.assertEqual((self.bundle / 'system-build.json').read_text(),
                                 json.dumps({'release_version': release_version}) + '\n')

    def test_gate_refuses_untested_source_target_pairs(self):
        """Valid targets with unproven sources refuse before any /data access.

        Includes the no-downgrade rows (1.0.4 -> 1.0.1/1.0.4), old -> 1.0.5,
        and 1.0.5 as an installed source. A refusal here raises AssertionError
        at the pair gate; if TransportFixtureReached ever fired instead, the
        assertRaises context above would propagate it and fail the case.
        """
        for source, target in self.REFUSED_PAIRS:
            with self.subTest(source=source, target=target):
                with self.assertRaises(AssertionError) as raised:
                    self.run_upgrade(target, installed_version=source)
                self.assertEqual(str(raised.exception),
                                 'Unsupported upgrade path %s -> %s' % (source, target))
                # The installed-identity check ran, but refusal preceded any
                # /data access: no mount data, no fingerprint commands, and
                # the flow never reached the transport sentinel.
                self.assertIn('cat /system/etc/q5-release.json', self.seen)
                self.assertNotIn('twrp mount data', self.seen)
                self.assertFalse(any('packages.xml' in c or 'expand_' in c for c in self.seen))

    def test_upgrade_help_states_the_tested_targets(self):
        with patch('sys.argv', [str(PATH), '--help']), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaises(SystemExit):
                installer.main()
        # argparse wraps help lines at the terminal width; compare unwrapped text.
        text = ' '.join(stdout.getvalue().split())
        self.assertIn('Preserve data; tested v1.0.5 over v1.0.4, or v1.0.4/v1.0.1 over official v1.0.0/v1.0.1 only', text)
        self.assertIn('--factory-reset', text)


class PackagerGates(unittest.TestCase):
    """Drive the real packager main() on host-only fixtures (spec section 9 case 7).

    The boot inputs are the REAL pinned artifacts, never paraphrases: the
    published-stock modem state is the read-only pinned d47 boot
    (out/boot-d47.img, section 2.6 pin; its init.modem.rc is asserted against
    the section 2.2 pin), and the R4 wifi-only state is produced by the real
    build/patch_wifi_only_boot.py into a scratch path (deterministic per
    section 5.6, so the container sha is asserted against the section 5.6
    pin). The system side reuses the real shipped changes maps from the
    v1.0.4/v1.0.5 bundle records beside a small ext4-magic fixture image, and
    the scatter fixture is the v1.0.1 bundle scatter copy. No device, no
    flash, and no artifact outside the case temp dir is produced.
    """

    BOOT_PIN = '96e0418ea791b9a06a18bb35843c802285f284fa9f0b0beb29327d1c01a95694'
    STOCK_MODEM_PIN = '272bc3996cee92197debfa8c0979c9433ff0c1ce037df5cb0a9b98db8a2d8a58'
    R4_BOOT_PIN = '510c6a57bcbc563a17f6041129dadaa3cd3a1e35688b9529c725cff042e76cf2'
    BASELINE_REJOIN = '7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a'
    M8_CHANGES = {
        '/etc/q5-wifi-rejoin.sh': '2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8',
        '/etc/init/q5-wifi-rejoin.rc': '8deab61574a6fdce10252fae90f90aa006cf75919bea4e990c9fb30b5923332c',
        '/etc/q5-zram.sh': 'ceb03cf9eadae5ca2c5878c683836bb01b572ed7fc250fcfbd868f31724d50f9',
        '/etc/init/q5-zram.rc': 'ef036fbf30f4e1ff78fdf18734091ee3335bcbf17b0bd1465f5f90c31ba5c880',
    }

    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls._case = itertools.count()
        scatter_src = packager.ROOT / 'out/release-v1.0.1/bundle/MT6582_Android_scatter.txt'
        boot_d47 = packager.ROOT / 'out/boot-d47.img'
        missing = [str(path) for path in (scatter_src, boot_d47)
                   if not path.exists()]
        if missing:
            raise unittest.SkipTest('pinned packaging fixtures absent: %s '
                                    '(a run skip here is a build-machine gate failure)' % ', '.join(missing))
        cls.scatter = cls.root / 'MT6582_Android_scatter.txt'
        shutil.copyfile(scatter_src, cls.scatter)
        cls.boot_d47 = boot_d47
        with boot_d47.open('rb') as stream:
            boot_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        assert boot_digest == cls.BOOT_PIN, \
            'out/boot-d47.img sha256 %s does not match the section 2.6 pin %s' % (boot_digest, cls.BOOT_PIN)
        # Fixture premise: the stock boot really carries the pinned published-stock
        # init.modem.rc (section 2.2), so the refusal case models the real state.
        cls._assert_modem_pin(boot_d47, cls.STOCK_MODEM_PIN)
        # The R4 boot is produced by the real patcher per section 5.6; its
        # container sha is a hard gate, asserted here and never waived.
        cls.boot_r4 = cls.root / 'boot-r4.img'
        clean_env = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
        result = subprocess.run(
            [sys.executable, str(packager.ROOT / 'build/patch_wifi_only_boot.py'),
             str(boot_d47), str(cls.boot_r4)],
            cwd=str(packager.ROOT), capture_output=True, text=True, env=clean_env)
        assert result.returncode == 0, \
            'patch_wifi_only_boot failed on the pinned d47 boot:\n' + result.stderr
        with cls.boot_r4.open('rb') as stream:
            r4_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        assert r4_digest == cls.R4_BOOT_PIN, \
            'patched R4 boot sha256 %s does not match the section 5.6 pin %s' % (r4_digest, cls.R4_BOOT_PIN)

    @staticmethod
    def _assert_modem_pin(boot_path, expected):
        boot = boot_path.read_bytes()
        _, ksz, _, rsz, _, _, _, _, page, _, _ = struct.unpack_from('<8s10I', boot)
        roff = page + (ksz + page - 1) // page * page
        ramdisk = gzip.decompress(boot[roff + 512:roff + rsz])
        modem = next(data for name, data, *_ in packager.entries(ramdisk)
                     if name.lstrip('./') == 'init.modem.rc')
        assert hashlib.sha256(modem).hexdigest() == expected, \
            'init.modem.rc sha256 mismatch against %s' % expected

    def base_manifest(self, release_version):
        """Real shipped changes map for the requested release (fixture premise)."""
        source = {'1.0.4': 'out/Q5-Gen7-Lithium7-v1.0.4/system-build.json',
                  '1.0.5': 'out/v1.0.5/system-build.json'}[release_version]
        path = packager.ROOT / source
        if not path.exists():
            raise unittest.SkipTest('pinned release record absent: %s '
                                    '(a run skip here is a build-machine gate failure)' % path)
        return json.loads(path.read_text())

    def run_package(self, release_version, boot, changes=None, work=None):
        """Run packager.main() once against fresh fixture paths.

        Returns (stdout text, bundle dir, work dir). Every invocation gets its
        own work dir because both the fixture files (system.json beside the
        image) and the refusing-to-overwrite output dir live there.
        """
        if work is None:
            work = self.root / ('case-%04d' % next(self._case))
        assert not work.exists(), 'fixture work dir must be fresh: %s' % work
        work.mkdir()
        system_img = work / 'system.img'
        blob = bytearray(4096)
        blob[1080:1082] = b'\x53\xef'  # raw ext4 s_magic offset
        system_img.write_bytes(bytes(blob))
        manifest = self.base_manifest(release_version)
        manifest['output_sha256'] = packager.sha(system_img)
        if changes is not None:
            manifest['changes'] = changes
        (work / 'system.json').write_text(json.dumps(manifest, indent=2) + '\n')  # packager reads <image>.json
        (work / 'logo.bin').write_bytes(bytes(0x300000))
        bundle = work / 'bundle'
        argv = ['package_checkpoint.py', '--boot', str(boot), '--system', str(system_img),
                '--logo', str(work / 'logo.bin'), '--scatter', str(self.scatter),
                '--out', str(bundle)]
        if release_version:
            argv += ['--release-version', release_version]
        stdout = io.StringIO()
        with patch('sys.argv', argv), contextlib.redirect_stdout(stdout):
            packager.main()
        return stdout.getvalue(), bundle, work

    def assert_bundle_complete(self, bundle, work, release_version):
        self.assertTrue((bundle / 'manifest.json').exists(), 'manifest.json missing')
        self.assertTrue((bundle / 'SHA256SUMS').exists(), 'SHA256SUMS missing')
        self.assertTrue((work / 'bundle.zip').exists(), 'archive missing')
        bundled = json.loads((bundle / 'system-build.json').read_text())
        self.assertEqual(bundled['release_version'], release_version)
        self.assertEqual(bundled['output_sha256'], packager.sha(bundle / 'system.img'))
        # Section 5.3 item 4 positive: the real copyfile path ran and the
        # bundle installer is byte-for-byte the gated build/ source.
        self.assertEqual(packager.sha(bundle / 'install-adb-recovery.py'),
                         packager.sha(packager.ROOT / 'build/install_adb_recovery.py'),
                         'Bundled installer differs from build source')
        self.assertIn('install-adb-recovery.py', (bundle / 'SHA256SUMS').read_text())

    def test_v104_pinned_stock_boot_packages_with_warning(self):
        """Historical behavior preserved: 1.0.4 + exact published-stock modem
        boot warns and packages; the change-map pins do not fire below 1.0.5."""
        stdout, bundle, work = self.run_package('1.0.4', self.boot_d47)
        self.assertIn('WARNING: boot init.modem.rc is the published-stock state', stdout)
        self.assert_bundle_complete(bundle, work, '1.0.4')
        shipped = json.loads((bundle / 'system-build.json').read_text())['changes']
        # The historical map still carries the baseline helper and no zram rows
        # and packages fine: the v1.0.5 gates are version-gated, not global.
        self.assertEqual(shipped['/etc/q5-wifi-rejoin.sh'], self.BASELINE_REJOIN)
        self.assertNotIn('/etc/q5-zram.sh', shipped)
        self.assertNotIn('/etc/init/q5-zram.rc', shipped)

    def test_v105_r4_boot_passes_with_pinned_m8_map(self):
        """v1.0.5 + R4 wifi-only boot + the real four-entry change map packages.

        The positive backstop of the section 5.3 item-3 pins: the map the m8
        delta actually produces passes, and the bundle carries the ADR-6
        target helper (never the baseline).
        """
        stdout, bundle, work = self.run_package('1.0.5', self.boot_r4)
        self.assertNotIn('WARNING', stdout)
        self.assert_bundle_complete(bundle, work, '1.0.5')
        shipped = json.loads((bundle / 'system-build.json').read_text())['changes']
        self.assertEqual(shipped['/etc/q5-wifi-rejoin.sh'], self.M8_CHANGES['/etc/q5-wifi-rejoin.sh'])
        self.assertEqual(shipped['/etc/q5-zram.sh'], self.M8_CHANGES['/etc/q5-zram.sh'])

    def test_v105_refuses_published_stock_modem_boot(self):
        """Section 5.3 site 2: stock modem-enabled boot is a hard failure for 1.0.5+."""
        work = self.root / ('case-%04d' % next(self._case))
        with self.assertRaises(AssertionError) as raised:
            self.run_package('1.0.5', self.boot_d47, work=work)
        self.assertEqual(str(raised.exception),
                         'v1.0.5+ requires the wifi-only (R4) boot: apply '
                         'build/patch_wifi_only_boot.py to the pinned d47 base')
        # The refusal fires before any output path is created: nothing packaged.
        self.assertFalse((work / 'bundle').exists())
        self.assertFalse((work / 'bundle.zip').exists())

    def test_v105_change_map_digest_pins(self):
        """Section 5.3 site 3: baseline helper, missing entries and wrong digests
        all abort by name before any bundle artifact is produced."""
        base = self.base_manifest('1.0.5')['changes']
        stale_helper = dict(base)
        stale_helper['/etc/q5-wifi-rejoin.sh'] = self.BASELINE_REJOIN
        missing_entry = dict(base)
        del missing_entry['/etc/init/q5-zram.rc']
        wrong_digest = dict(base)
        wrong_digest['/etc/q5-zram.sh'] = '0' * 64
        for changed, path in [(stale_helper, '/etc/q5-wifi-rejoin.sh'),
                              (missing_entry, '/etc/init/q5-zram.rc'),
                              (wrong_digest, '/etc/q5-zram.sh')]:
            with self.subTest(path=path):
                work = self.root / ('case-%04d' % next(self._case))
                with self.assertRaises(AssertionError) as raised:
                    self.run_package('1.0.5', self.boot_r4, changes=changed, work=work)
                self.assertIn('v1.0.5 change-map pin mismatch for %s' % path,
                              str(raised.exception))
                self.assertFalse((work / 'bundle').exists())
                self.assertFalse((work / 'bundle.zip').exists())

    def test_v105_bundled_installer_copy_integrity(self):
        """Section 5.3 item 4: a corrupted bundle copy aborts before
        manifest/SHA256SUMS generation, naming the divergence."""
        real_copyfile = shutil.copyfile

        def corrupting_copyfile(src, dst, **kwargs):
            real_copyfile(src, dst, **kwargs)
            if Path(dst).name == 'install-adb-recovery.py':
                with open(dst, 'r+b') as stream:
                    first = stream.read(1)
                    stream.seek(0)
                    stream.write(bytes([first[0] ^ 0xFF]))
            return dst

        work = self.root / ('case-%04d' % next(self._case))
        with patch('shutil.copyfile', corrupting_copyfile):
            with self.assertRaises(AssertionError) as raised:
                self.run_package('1.0.5', self.boot_r4, work=work)
        self.assertEqual(str(raised.exception),
                         'Bundled install-adb-recovery.py differs from build/install_adb_recovery.py')
        bundle = work / 'bundle'
        self.assertTrue(bundle.exists(), 'the corrupted copy was staged in the output dir')
        self.assertNotEqual(packager.sha(bundle / 'install-adb-recovery.py'),
                            packager.sha(packager.ROOT / 'build/install_adb_recovery.py'),
                            'the fixture corruption did not actually run')
        self.assertFalse((bundle / 'manifest.json').exists(), 'manifest generated despite tamper')
        self.assertFalse((bundle / 'SHA256SUMS').exists(), 'SHA256SUMS generated despite tamper')
        self.assertFalse((work / 'bundle.zip').exists(), 'archive produced despite tamper')


if __name__ == '__main__':
    unittest.main()
