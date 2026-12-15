#!/usr/bin/env python3
"""Verify that upgrade mode cannot call the factory-reset data operations."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'build/install_adb_recovery.py'
spec = importlib.util.spec_from_file_location('q5_installer', PATH)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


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
        before = installer.prepare_upgrade(recovery.shell)
        installer.finish_data(recovery.shell, False, before)
        self.assertTrue(recovery.packages and recovery.keys)
        self.assertFalse(any('format' in c or 'wipe' in c for c in recovery.commands))

    def test_changed_key_refused(self):
        recovery = FakeRecovery()
        before = installer.prepare_upgrade(recovery.shell)
        recovery.key_hash = 'c' * 64
        with self.assertRaises(AssertionError):
            installer.finish_data(recovery.shell, False, before)

    def test_unsupported_source_refused(self):
        for field, value in [('version', '0.9.0'), ('android', '4.4.2')]:
            recovery = FakeRecovery()
            setattr(recovery, field, value)
            with self.assertRaises(AssertionError):
                installer.prepare_upgrade(recovery.shell)

    def test_missing_data_refused(self):
        recovery = FakeRecovery()
        recovery.packages = False
        with self.assertRaises(AssertionError):
            installer.prepare_upgrade(recovery.shell)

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
    """Drive the real installer.main() upgrade-target gate on the host only.

    Builds a minimal bundle directory (sizes equal to the real partition sizes,
    deterministic contents), stubs every adb call with canned recovery answers
    and asserts that --upgrade refuses anything but the tested target releases
    -- via the real assertion, never a copy of it. No real adb, device or flash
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
            return json.dumps(self.RELEASE_STAMP) + '\n'
        if command == 'sha256sum /data/system/packages.xml':
            return 'a' * 64 + '  /data/system/packages.xml\n'
        if command.startswith('for key in '):
            return 'b' * 64 + '  /data/misc/vold/expand_1234-abcd.key\n'
        if command == 'cat /proc/mounts':
            return self.MOUNTS
        raise AssertionError('Unexpected recovery command: ' + command)

    def run_upgrade(self, release_version):
        """Run installer.main() in --upgrade mode against one bundle; return the recovery shell commands seen."""
        (self.bundle / 'system-build.json').write_text(
            json.dumps({'release_version': release_version}) + '\n')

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

    def test_gate_accepts_only_the_tested_targets(self):
        for release_version in ['1.0.1', '1.0.4']:
            with self.subTest(release_version=release_version):
                with self.assertRaises(TransportFixtureReached):
                    self.run_upgrade(release_version)
                # The installed-source check ran (the source gate still holds and
                # data fingerprints were taken), and the flow was stopped at the
                # first binary transport call only — every adb call stayed a
                # shell query (enforced by the stub), none was a device write.
                self.assertIn('cat /system/etc/q5-release.json', self.seen)
                self.assertIn('sha256sum /data/system/packages.xml', self.seen)
                self.assertEqual(self.seen[-1], 'cat /proc/mounts')
                self.assertIn('twrp unmount system', self.seen)

    def test_gate_refuses_untested_targets(self):
        for release_version in ['1.0.5', '1.0.0']:
            with self.subTest(release_version=release_version):
                with self.assertRaises(AssertionError) as raised:
                    self.run_upgrade(release_version)
                self.assertEqual(str(raised.exception),
                                 'Upgrade target must be the tested v1.0.1 or v1.0.4')
                # Refused exactly at the gate: board checks done, but the
                # installed-source check and every later step never started.
                self.assertEqual(len(self.seen), 5)
                self.assertEqual(self.seen[-1], 'cat /etc/recovery.fstab')
                self.assertFalse(any(c.startswith('twrp ') for c in self.seen))
                self.assertNotIn('cat /system/etc/q5-release.json', self.seen)
                self.assertEqual((self.bundle / 'system-build.json').read_text(),
                                 json.dumps({'release_version': release_version}) + '\n')

    def test_upgrade_help_states_the_tested_targets(self):
        with patch('sys.argv', [str(PATH), '--help']), \
                contextlib.redirect_stdout(io.StringIO()) as stdout:
            with self.assertRaises(SystemExit):
                installer.main()
        # argparse wraps help lines at the terminal width; compare unwrapped text.
        text = ' '.join(stdout.getvalue().split())
        self.assertIn('Preserve data; tested v1.0.4 or v1.0.1 over official v1.0.0/v1.0.1 only', text)
        self.assertIn('--factory-reset', text)


if __name__ == '__main__':
    unittest.main()
