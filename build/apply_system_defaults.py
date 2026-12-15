#!/usr/bin/env python3
"""Apply verified Q5 defaults to a COPY of a raw Lithium ext4 system image.

Linux/WSL tools: debugfs, e2fsck. No mounting or device flashing. Pass branding
and Home framework build output directories, built Lineage FM and pinned recorder.
This deliberately preserves the original Lithium audio HAL, not M1a's donor HAL.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile
from patch_arsc_values import read_named_values
from prune_features import prune
from q5_runtime_defaults import normalize_properties, disable_service
from build_wifi_only import build as build_wifi_only

HAL = 'a7cc2dbe2cc2b8fd9c06d86f6f9479670a16e66bacc8941660ac81d6a370463e'
RECORDER = 'eba0e28fe6d502c919218912f077407eef952dc39d8df431df31a28683739cc5'
WIFI_FW = '07dc74f8a1bb0c5c554803a0429309552b50caa0b9a956d7c4718016a8125b53'

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ['input', 'out', 'branding', 'gestures', 'fm', 'recorder', 'media', 'webview', 'signin']:
        p.add_argument('--' + arg, required=True, type=Path)
    p.add_argument('--settingsprovider', type=Path,
                   help='T2-patched SettingsProvider APK carrying def_wifi_sleep_policy=0')
    p.add_argument('--release-version', help='Official Q5 Gen 7 semantic version')
    a = p.parse_args()
    if a.release_version:
        assert re.fullmatch(r'\d+\.\d+\.\d+', a.release_version)
    assert not a.out.exists(), 'Output already exists'
    assert a.input.resolve() != a.out.resolve()
    assert sha(a.recorder) == RECORDER, 'Unexpected Audio Recorder APK'
    signin = json.loads((a.signin.parent / 'plex-signin-manifest.json').read_text())
    assert sha(a.signin) == signin['sha256']
    assert signin['package'] == 'org.q5.plexsignin' and signin['launcher_entry'] is False
    assert signin['https_plex_signin_only'] is True and signin['shared_system_uid'] is False
    for name, expected in signin['source'].items():
        assert sha(Path(__file__).resolve().parents[1] / name) == expected, name
    webview = json.loads((Path(__file__).resolve().parents[1] / 'manifests/webview.json').read_text())
    assert a.webview.stat().st_size == webview['size']
    assert sha(a.webview) == webview['sha256'], 'Unexpected WebView APK'
    fm_manifest = json.loads((a.fm.parent / 'fm-build-manifest.json').read_text())
    assert sha(a.fm) == fm_manifest['sha256'], 'FM build does not match its manifest'
    assert fm_manifest['package'] == 'com.android.fmradio'
    assert fm_manifest['force_software_audio'] is True
    media_manifest = json.loads((a.media / 'media-compat-manifest.json').read_text())
    for name, expected in media_manifest['outputs'].items():
        assert sha(a.media / name) == expected, name
    if a.settingsprovider:
        sleep_policy = read_named_values(a.settingsprovider, 'def_wifi_sleep_policy')
        assert sleep_policy, 'SettingsProvider donor must define def_wifi_sleep_policy'
        assert all(hit['type_name'] == 'integer' and hit['dtype'] == 0x10
                   and hit['value'] == 0 for hit in sleep_policy), \
            'SettingsProvider donor must already read def_wifi_sleep_policy=0 ' \
            '(run the T2 arsc patch first, spec §5.2)'
    a.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(a.input, a.out)
    changes = {}
    def debug(command):
        result = subprocess.run(['debugfs', '-w', '-R', command, str(a.out)],
                                capture_output=True, text=True, check=True)
        return result.stdout + result.stderr
    with tempfile.TemporaryDirectory(prefix='q5-defaults-') as tmp:
        tmp = Path(tmp)
        selinux = tmp / 'selinux-label.bin'
        selinux.write_bytes(b'u:object_r:system_file:s0\0')
        def extract(remote, local):
            debug(f'dump {remote} "{local}"')
            assert local.exists(), remote
        def exists(remote):
            return 'File not found' not in debug('stat ' + remote)
        def label(remote, directory=False):
            debug(f'set_inode_field {remote} mode {"040755" if directory else "0100644"}')
            debug(f'set_inode_field {remote} uid 0')
            debug(f'set_inode_field {remote} gid 0')
            debug(f'ea_set -f "{selinux}" {remote} security.selinux')
            check_label = tmp / 'label-check.bin'
            debug(f'ea_get -f "{check_label}" {remote} security.selinux')
            assert check_label.read_bytes() == selinux.read_bytes(), remote
            check_label.unlink()
        def put(local, remote):
            if exists(remote):
                debug('rm ' + remote)
            debug(f'write "{local.resolve()}" {remote}')
            label(remote)
            check = tmp / 'check'
            extract(remote, check)
            assert sha(check) == sha(local), remote
            check.unlink()
            changes[remote] = sha(local)
        hal = tmp / 'hal.so'
        extract('/lib/hw/audio.primary.mt6582.so', hal)
        assert sha(hal) == HAL, 'Expected tested original Lithium audio HAL'
        wifi_fw = tmp / 'wifi-firmware.bin'
        extract('/etc/firmware/WIFI_RAM_CODE_SOC', wifi_fw)
        assert sha(wifi_fw) == WIFI_FW, 'Expected tested Android 7 Wi-Fi firmware'
        m4u = tmp / 'unchanged-m4u.so'
        extract('/lib/libm4u.so', m4u)
        assert sha(m4u) == media_manifest['inputs']['libm4u.so'], 'Unexpected shared graphics M4U library'
        for base, name in [('app', 'Jelly'), ('app', 'HTMLViewer'),
                           ('app', 'OpenCamera'), ('priv-app', 'XposedInstaller')]:
            apk, directory = f'/{base}/{name}/{name}.apk', f'/{base}/{name}'
            if exists(apk):
                debug('rm ' + apk)
            if exists(directory):
                debug('rmdir ' + directory)
            assert not exists(directory), f'Unexpected contents remain in {directory}'
            changes[directory] = 'removed'
        for local, remote in [
            (a.webview, '/app/webview/webview.apk'),
            (a.branding / 'framework-res.apk', '/framework/framework-res.apk'),
            (a.branding / 'bootanimation.zip', '/media/bootanimation.zip'),
            (a.gestures / 'services.jar', '/framework/services.jar'),
            (a.gestures / 'org.cyanogenmod.platform.jar', '/framework/org.cyanogenmod.platform.jar'),
            (a.gestures / 'CMParts.apk', '/priv-app/CMParts/CMParts.apk'),
            (a.gestures / 'CMSettingsProvider.apk', '/priv-app/CMSettingsProvider/CMSettingsProvider.apk'),
            (a.gestures / 'Lawnchair.apk', '/priv-app/Lawnchair/Lawnchair.apk'),
        ]:
            if remote == '/framework/framework-res.apk':
                wifi_framework = tmp / 'framework-res-wifi.apk'
                build_wifi_only(local, wifi_framework)
                local = wifi_framework
            put(local, remote)
        rild = tmp / 'rild.rc'
        extract('/etc/init/rild.rc', rild)
        rild.write_bytes(disable_service(rild.read_bytes(), 'ril-daemon'))
        put(rild, '/etc/init/rild.rc')
        for name, remote in [('q5-wifi-address.sh', '/etc/q5-wifi-address.sh'),
                             ('q5-wifi-reconnect.sh', '/etc/q5-wifi-reconnect.sh'),
                             ('q5-wifi-address.rc', '/etc/init/q5-wifi-address.rc'),
                             ('q5-wifi-rejoin.sh', '/etc/q5-wifi-rejoin.sh'),
                             ('q5-wifi-rejoin.rc', '/etc/init/q5-wifi-rejoin.rc')]:
            put(Path(__file__).resolve().parent / name, remote)
        # m7 static gates (bob-m7-wifi-reconnect-spec.md §5.1): any failure aborts.
        m7_sources = {'/etc/q5-wifi-rejoin.sh': 'q5-wifi-rejoin.sh',
                      '/etc/init/q5-wifi-rejoin.rc': 'q5-wifi-rejoin.rc'}
        # Gate 1: re-extract both artifacts and compare against the build/ sources, and
        # assert the manifest `changes` keys (the manifest JSON serializes this dict).
        for remote, name in m7_sources.items():
            source = Path(__file__).resolve().parent / name
            readback = tmp / ('m7-' + name)
            extract(remote, readback)
            assert sha(readback) == sha(source), f'm7 gate 1: re-extract sha mismatch for {remote}'
            readback.unlink()
            assert changes.get(remote) == sha(source), f'm7 gate 1: manifest sha mismatch for {remote}'
        script_source = Path(__file__).resolve().parent / 'q5-wifi-rejoin.sh'
        script_text = script_source.read_text()
        rc_text = (Path(__file__).resolve().parent / 'q5-wifi-rejoin.rc').read_text()
        # Gate 2: host syntax check plus device-shell compatibility lint. Negative
        # greps run on comment-stripped text: the spec-mandated contract header itself
        # names the forbidden constructs ("never issues ...", "Pure shell: awk is not
        # a dependency"), which the verbatim §4.1 artifact must keep.
        subprocess.run(['bash', '-n', str(script_source)], check=True)
        body = '\n'.join(line for line in script_text.splitlines()
                         if not line.lstrip().startswith('#'))
        for pattern in (r'\bawk\b', r'\bsed\b', r'\[\[', r'\blocal\b', r'\blet\b', '<<<',
                        r'[A-Za-z_][A-Za-z0-9_]*\+?=\(', r'\$\{[A-Za-z_][A-Za-z0-9_]*\['):
            assert not re.search(pattern, body, re.I), f'm7 gate 2: forbidden construct {pattern!r}'
        for needle in ('set -eu', 'q5-wifi-rejoin.off', '# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)'):
            assert needle in script_text, f'm7 gate 2: required marker {needle!r} missing'
        # Gate 3: forbidden-command lint (V1).
        for pattern in ('save_config', 'select_network', 'remove_network', 'disable_network',
                        'set_network', 'sta_autoconnect', 'SET STA_AUTOCONNECT', r'wpa_cli.*\bsave\b'):
            assert not re.search(pattern, body, re.I), f'm7 gate 3: forbidden supplicant command {pattern!r}'
        for needle in ('enable_network', 'reconnect'):
            assert needle in body, f'm7 gate 3: required order {needle!r} missing'
        # Gate 4: the six bounds constants, each present exactly once.
        for constant in ('tick=20', 'min_gap=60', 'win=240', 'win_max=3',
                         'backoff=600', 'defer=75'):
            assert script_text.count(constant) == 1, f'm7 gate 4: {constant!r} not present exactly once'
        # Gate 5: init-file lint.
        assert rc_text.count('service q5-wifi-rejoin ') == 1, 'm7 gate 5: service line'
        assert rc_text.count('oneshot') == 1, 'm7 gate 5: oneshot'
        for trigger in ('on property:init.svc.p2p_supplicant=running',
                        'on property:init.svc.wpa_supplicant=running',
                        'on property:init.svc.p2p_supplicant=stopped',
                        'on property:init.svc.wpa_supplicant=stopped'):
            assert rc_text.count(trigger) == 1, f'm7 gate 5: trigger {trigger!r}'
        assert not re.search(r'\brestart\b', rc_text, re.I), 'm7 gate 5: restart directive'
        # Gate 6: scope gate — the release `changes` map must stay inside the
        # m6-established set (enumerated; the two dynamic m6 families are permission
        # pruning and the pinned FM/recorder native libs) plus the two m7 paths.
        m6_established = {
            '/app/Jelly', '/app/HTMLViewer', '/app/OpenCamera', '/priv-app/XposedInstaller',
            '/app/webview/webview.apk', '/framework/framework-res.apk',
            '/media/bootanimation.zip', '/framework/services.jar',
            '/framework/org.cyanogenmod.platform.jar',
            '/priv-app/CMParts/CMParts.apk', '/priv-app/CMSettingsProvider/CMSettingsProvider.apk',
            '/priv-app/Lawnchair/Lawnchair.apk', '/etc/init/rild.rc',
            '/etc/q5-wifi-address.sh', '/etc/q5-wifi-reconnect.sh', '/etc/init/q5-wifi-address.rc',
            '/priv-app/SettingsProvider/SettingsProvider.apk',
            '/lib/libMtkOmxVdec.so', '/lib/libstagefright.so', '/lib/libmhalImageCodec.so',
            '/lib/libmmprofile.so', '/lib/libq5.so', '/lib/libvcodec_utility.so', '/lib/libq5omx.so',
            '/etc/media_codecs.xml', '/etc/init/mediacodec.rc',
            '/etc/seccomp_policy/mediacodec-seccomp.policy', '/etc/q5-codec-limits.sh',
            '/app/Q5PlexSignIn/Q5PlexSignIn.apk',
            '/priv-app/Q5FMRadio/Q5FMRadio.apk', '/priv-app/Q5AudioRecorder/Q5AudioRecorder.apk',
            '/priv-app/Q5FMRadio/lib/arm/libq5mintfmjni.so',
            '/priv-app/Q5FMRadio/lib/arm/libfmcust.so',
            '/priv-app/Q5FMRadio/lib/arm/libfmmt6627.so',
            '/build.prop', '/etc/q5-release.json',
        }
        allowed = m6_established | set(m7_sources)
        stray = sorted(path for path in changes
                       if path not in allowed
                       and not (path.startswith('/etc/permissions/') and path.endswith('.xml'))
                       and not path.startswith('/priv-app/Q5FMRadio/lib/arm/')
                       and not path.startswith('/priv-app/Q5AudioRecorder/lib/arm/'))
        assert not stray, f'm7 gate 6: path outside the m6-established set: {stray}'
        assert set(m7_sources) <= set(changes), \
            f'm7 gate 6: m7 paths missing: {sorted(set(m7_sources) - set(changes))}'
        # Gate 7: manifest identity — put() records both shas in `changes`, which the
        # final manifest JSON serializes verbatim (asserted by gate 1). Package step
        # (build/90_package.sh) is unchanged.
        # ARSC guard (§5.4): branding ran on the T1-patched donor, not an unpatched one.
        res_guard = tmp / 'guard-framework-res.apk'
        extract('/framework/framework-res.apk', res_guard)
        voice_capable = read_named_values(res_guard, 'config_voice_capable')
        assert voice_capable, 'framework-res.apk must define config_voice_capable'
        assert all(hit['type_name'] == 'bool' and hit['dtype'] == 0x12
                   and hit['value'] == 0 for hit in voice_capable), \
            'framework-res.apk read back from the image must read config_voice_capable=false'
        if a.settingsprovider:
            put(a.settingsprovider, '/priv-app/SettingsProvider/SettingsProvider.apk')
        for name in ['libMtkOmxVdec.so', 'libstagefright.so', 'libmhalImageCodec.so',
                     'libmmprofile.so', 'libq5.so', 'libvcodec_utility.so']:
            put(a.media / name, '/lib/' + name)
        if exists('/lib/libq5omx.so'):
            debug('rm /lib/libq5omx.so')
        for name, directory in [('media_codecs.xml', '/etc/'),
                                ('mediacodec.rc', '/etc/init/'),
                                ('mediacodec-seccomp.policy', '/etc/seccomp_policy/'),
                                ('q5-codec-limits.sh', '/etc/')]:
            put(a.media / name, directory + name)
        def mkdir(directory):
            if not exists(directory):
                debug('mkdir ' + directory)
            label(directory, directory=True)
        mkdir('/app/Q5PlexSignIn')
        put(a.signin, '/app/Q5PlexSignIn/Q5PlexSignIn.apk')
        for apk, directory, filename in [
            (a.fm, '/priv-app/Q5FMRadio', 'Q5FMRadio.apk'),
            (a.recorder, '/app/Q5AudioRecorder', 'Q5AudioRecorder.apk'),
        ]:
            mkdir(directory)
            put(apk, directory + '/' + filename)
            mkdir(directory + '/lib')
            mkdir(directory + '/lib/arm')
            with zipfile.ZipFile(apk) as z:
                libraries = [n for n in z.namelist() if n.startswith('lib/armeabi-v7a/') and n.endswith('.so')]
                assert libraries, 'Expected ARMv7 native libraries'
                for name in libraries:
                    native = tmp / Path(name).name
                    native.write_bytes(z.read(name))
                    put(native, directory + '/lib/arm/' + native.name)
            if directory.endswith('Q5FMRadio'):
                for obsolete in ['libq5mintfmjni.so', 'libfmcust.so', 'libfmmt6627.so']:
                    unused = directory + '/lib/arm/' + obsolete
                    if exists(unused):
                        debug('rm ' + unused)
                        changes[unused] = 'removed'
        listing = debug('ls -p /etc/permissions')
        for name in sorted(set(re.findall(r'/([^/\n]+\.xml)/', listing))):
            local = tmp / name
            remote = '/etc/permissions/' + name
            extract(remote, local)
            data, removed = prune(local.read_bytes())
            if removed:
                local.write_bytes(data)
                put(local, remote)
        prop = tmp / 'build.prop'
        extract('/build.prop', prop)
        data = normalize_properties(prop.read_text())
        matches = re.findall(r'(?m)^qemu\.hw\.mainkeys=.*$', data)
        assert len(matches) <= 1, 'Review duplicate mainkeys properties'
        data = (re.sub(r'(?m)^qemu\.hw\.mainkeys=.*$', 'qemu.hw.mainkeys=0', data)
                if matches else data.rstrip('\n') + '\nqemu.hw.mainkeys=0\n')
        key = 'persist.af.audio_patch_fm'
        pattern = r'(?m)^' + re.escape(key) + r'=.*$'
        assert len(re.findall(pattern, data)) <= 1
        data = (re.sub(pattern, key + '=1', data) if re.search(pattern, data)
                else data.rstrip('\n') + '\n' + key + '=1\n')
        key = 'ro.radio.noril'
        pattern = r'(?m)^' + re.escape(key) + r'=.*$'
        assert len(re.findall(pattern, data)) <= 1
        data = (re.sub(pattern, key + '=true', data) if re.search(pattern, data)
                else data.rstrip('\n') + '\n' + key + '=true\n')
        if a.release_version:
            properties = {
                'ro.build.display.id': 'Q5 Gen 7 Lithium 7 v' + a.release_version,
                'ro.build.version.incremental': 'q5gen7.' + a.release_version,
                'ro.product.model': 'Q5 Gen 7',
                'ro.modversion': 'Q5 Gen 7 Lithium 7 v' + a.release_version,
            }
            for key, value in properties.items():
                pattern = r'(?m)^' + re.escape(key) + r'=.*$'
                assert len(re.findall(pattern, data)) == 1, key
                data = re.sub(pattern, key + '=' + value, data)
            release = tmp / 'q5-release.json'
            release.write_text(json.dumps({
                'name': 'Lithium 7 for Q5 Gen 7 (Q5 Mint)',
                'version': a.release_version, 'source_ref': 'v' + a.release_version,
                'hardware': 'Mint-style MT6582, 480x800, single front Home circle',
                'android': '7.1.2', 'kernel_profile': 'D43-R4',
            }, indent=2) + '\n', encoding='utf-8')
            put(release, '/etc/q5-release.json')
        prop.write_text(data)
        put(prop, '/build.prop')
        hal.unlink()
        extract('/lib/hw/audio.primary.mt6582.so', hal)
        assert sha(hal) == HAL
    repair = subprocess.run(['e2fsck', '-f', '-y', str(a.out)], capture_output=True, text=True)
    a.out.with_suffix('.fsck.txt').write_text(repair.stdout + repair.stderr)
    assert repair.returncode in [0, 1], 'Output filesystem repair failed'
    subprocess.run(['e2fsck', '-f', '-n', str(a.out)], check=True)
    manifest = {'input_sha256': sha(a.input), 'output_sha256': sha(a.out),
                'audio_hal_sha256': HAL, 'wifi_firmware_sha256': WIFI_FW, 'changes': changes,
                'release_version': a.release_version,
                'note': 'Q5 Gen 7 / Q5 Mint only. Camera omitted per product evidence; see release notes for validation limits.'}
    a.out.with_suffix('.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))

if __name__ == '__main__':
    main()
