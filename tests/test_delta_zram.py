#!/usr/bin/env python3
"""Host tests for build/86_system_delta_zram.py, build/87_device_partition_compare_zram.py
and the shared builder/gate code (m8 / v1.0.5 — spec §9 cases 1–6, F5 wave).

In the style of tests/test_delta_wifi_rejoin.py: a standalone script with plain
asserts. Every case drives the REAL 86/87 modules and the REAL builder/gate
code (importlib loads of the actual build/ files — no paraphrased mocks; the
only monkeypatching is of fixture-module pin constants, following the
established SETTINGS_PROVIDER_SHA pattern of the m7 suite, so a lint fixture
can reach the lint assert through the unchanged real gate code).

Cases (bob-v1.0.5-zram-modem-lockdown-spec.md §9):

  1. 86 aborts (real CLI): wrong input sha (names the v1.0.4 pin, no output);
     wrong base bundle (release_version != 1.0.4); bundle lacking the m7/T2
     change-map pins; bundle carrying REJOIN_NEW_SHA where the v1.0.4 baseline
     belongs; m7 file absent in an honest-pin base (structural premise); base
     image whose rejoin sh extracts to anything but REJOIN_OLD_SHA. All abort
     non-zero with no output.
  2. gates positive/tamper (real run_zram_gates / run_rejoin_gates): clean
     put() of the two zram artifacts + the ADR-6 replacement passes; in-image
     tampers fail z1/r1 by name; corrupted changes maps fail z1/r1 by name;
     an in-image flipped-byte rc fails r3 by name; lint fixtures reintroducing
     `wcfg=` / `$(dumpsys` or dropping the stream marker fail r2 by name
     (fixture-module pin constants patched, the gate code verbatim).
  3. zram negative lint (real z2/z3 through a fixture 86 module): awk/sed/[[
     /local/let/<<</array assignment/reference injected → z2; `set -e`,
     swapoff, zramctl, reset, `exit 1`, wrong size= → z2; rc missing oneshot /
     containing restart / mentioning adbd or ccci → z3. Rejoin row (real 86,
     in-image rc drift): restart-appended / trigger-changed / single flipped
     byte → r3 fires (the rc is pinned).
  4. policy (real 86 evaluate_entries + compose_changes + the 4 KiB block gate
     and SELinux label gate): the allowed set {zram added, stamps rewritten,
     rejoin sh rewritten old→new, parents grown, lost+found} accepts; every
     reject row (unexpected add/remove/modify, m7 rc drift, wrong rejoin
     digest pair incl. same-digest rows, SettingsProvider drift, unchanged
     stamps, parent shrink, metadata layout drift, z5 manifest drifts, a
     differing block outside the allowed set) fires by name. Endgame: the REAL
     86 CLI aborts through the SELinux gate on a label-doctored copy of the
     pinned v1.0.4 base (input label ≠ output label) leaving DELTA REJECTED
     evidence and NO output/manifest; a clean run of the same machinery
     accepted the identical input in F2 (pinned MINIMAL DELTA CONFIRMED).
  5. stamps: write_release_stamps('1.0.5') yields exactly the four 1.0.5
     identity lines + the q5-release.json fields (kernel_profile remains the
     builder's v1.0.4-shaped literal 'D43-R4' — cosmetic debt). The REAL
     pinned delta's stamps are re-extracted and pinned to 87's DELTA_STAMP_SHA.
  6. 87 (real module + real CLI): fabricated entry maps accept the m8 allowed
     set and reject every device-premise/policy row by name; the REAL pinned
     pair (v1.0.4 image wrapped as the 859,832,320-byte partition copy vs the
     pinned F2 delta) confirms DEVICE MATCH (identical 2138, exactly the five
     sanctioned differing paths, 18 accounted blocks — the same verdict shape
     Hera confirmed on the fresh device copy); 87 CLI premise negatives (zram
     present, helper already at REJOIN_NEW_SHA, helper at a foreign digest,
     rc missing, rc at a foreign digest, T2 apk not the pinned file) all
     refuse with the named messages and NO verdict report.

Case 7 (§9 packaging battery) is NOT duplicated here: it landed in
tests/test_recovery_install_modes.py (PackagerGates + UpgradeTargetGate) under
F4/F4b and is verified by the §9-case-8 regression run of this wave. Case 8 is
the regression list executed over the combined tree (see the F5 report).

Needs e2fsprogs (mke2fs/debugfs) and the pinned repo artifacts
(out/m7/system.img, out/v1.0.5/system.img, out/Q5-Gen7-Lithium7-v1.0.4).
Never flashes, never mounts, never touches a device; the only repo reads are
the pinned artifacts; all fixture state lives in a temp dir.
"""
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / 'build'
sys.path.insert(0, str(BUILD))

from apply_system_defaults import (  # noqa: E402  (the real builder under test)
    HAL, WIFI_FW, RELEASE_STAMPED_PATHS, ImageEditor, write_release_stamps, sha)


def load_module(name, filename):
    """Load a real build/ module from its actual path (no sys.modules entry,
    like build/85 does for 84)."""
    spec = importlib.util.spec_from_file_location(name, BUILD / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The real modules under test (each independently loaded; 86 and 87 also load
# the 84 machinery internally the same way, so this mirrors the production flow).
M84 = load_module('zram84', '84_system_delta_wifi_rejoin.py')
M86 = load_module('zram86', '86_system_delta_zram.py')
M87 = load_module('zram87', '87_device_partition_compare_zram.py')

# §2.6 / §5.5 pins (hard gates of this wave and of the F5 task).
V104_IMAGE = REPO / 'out/m7/system.img'          # = the v1.0.4 bundle system.img
V104_SHA = 'b96b2a6e0c0e650d8ac92979b2c57022fcaff6b1babf2b86badd0acd56fe2725'
V104_BUNDLE = REPO / 'out/Q5-Gen7-Lithium7-v1.0.4'
DELTA_IMAGE = REPO / 'out/v1.0.5/system.img'     # the pinned F2 output (read-only here)
DELTA_SHA = 'd9102e96452340c51b5cd3a559b9a4d50538a745d2fb3e7ad8f6e88bab93c2d9'
PARTITION_BYTES = 859_832_320

# Donor bytes (pinned §2.6 content) read ONCE from the pinned v1.0.4 image.
DONORS = {
    '/etc/q5-wifi-rejoin.sh': M86.REJOIN_OLD_SHA,                       # v1.0.4 baseline helper
    '/etc/init/q5-wifi-rejoin.rc': M86.REJOIN_RC_SHA,                  # carried rc
    '/priv-app/SettingsProvider/SettingsProvider.apk': M86.SETTINGS_PROVIDER_SHA,  # m5 T2
}


def donor_local(remote):
    return remote.strip('/').replace('/', '_')


RUN_TIMEOUT = 900  # bounded subprocess timeout (s) for every CLI run


def debugfs_dump(image, remote, local):
    result = subprocess.run(['debugfs', '-R', f'dump "{remote}" "{local}"', str(image)],
                            capture_output=True, text=True, timeout=RUN_TIMEOUT)
    assert result.returncode == 0, (remote, result.stderr)


def debugfs_write(image, local, remote):
    result = subprocess.run(['debugfs', '-w', '-R', f'write "{local}" "{remote}"', str(image)],
                            capture_output=True, text=True, timeout=RUN_TIMEOUT)
    assert result.returncode == 0, (remote, result.stderr)


def debugfs_rm(image, remote):
    result = subprocess.run(['debugfs', '-w', '-R', f'rm "{remote}"', str(image)],
                            capture_output=True, text=True, timeout=RUN_TIMEOUT)
    assert result.returncode == 0, (remote, result.stderr)


def extract_donors(tmp):
    """One cached, pin-verified copy of the pinned v1.0.4 bytes used as fixture
    content. Synthetic fixtures carry the REAL pinned baseline bytes so the
    86/87 pin asserts see exactly what they would see on the device."""
    cache = tmp / 'donors'
    cache.mkdir(parents=True, exist_ok=True)
    for remote, pin in DONORS.items():
        local = cache / donor_local(remote)
        if not local.is_file():
            debugfs_dump(V104_IMAGE, remote, local)
            assert sha(local) == pin, (remote, sha(local), pin)
    return cache


def make_ext4(path, blocks):
    """ext4 with 4096-byte blocks — the real system images' granularity. The
    comparison/block machinery indexes 4 KiB blocks, so fixtures MUST use the
    same fs block size for the geometry numbers to line up."""
    subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-b', '4096', str(path), str(blocks)],
                   check=True, capture_output=True)


def flipped_bytes(source, index):
    data = bytearray(Path(source).read_bytes())
    data[index % len(data)] ^= 0x01   # a guaranteed single-byte content change
    return bytes(data)


def run_86(args):
    return subprocess.run([sys.executable, str(BUILD / '86_system_delta_zram.py'), *args],
                          capture_output=True, text=True, timeout=RUN_TIMEOUT)


def run_87(args):
    return subprocess.run([sys.executable, str(BUILD / '87_device_partition_compare_zram.py'), *args],
                          capture_output=True, text=True, timeout=RUN_TIMEOUT)


def build_v104_shaped_image(tmp, tag, omit=(), tamper_rejoin=False):
    """A small synthetic v1.0.4-shaped base: only the paths 86's §5.1 step 4
    premises require (m7 pair, T2 apk, stamps; zram pair ABSENT), with the
    REAL pinned baseline bytes at the m7/T2 paths. Used for the abort/premise
    cases that stop at `check_bundle`, so builder-side content (HAL, Wi-Fi
    firmware, framework-res) is intentionally not included."""
    img = tmp / f'v104-{tag}.img'
    make_ext4(img, 4096)  # 16 MiB
    donors = extract_donors(tmp)
    prop = tmp / f'prop-{tag}.bin'
    prop.write_text('ro.build.version.release=7.1.2\n'
                    'ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.4\n'
                    'ro.build.version.incremental=q5gen7.1.0.4\n'
                    'ro.product.model=Q5 Gen 7\n'
                    'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.4\n')
    release = tmp / f'rel-{tag}.bin'
    release.write_text(json.dumps({'name': 'fixture', 'version': '1.0.4'}, indent=2) + '\n')
    editor = ImageEditor(img)
    try:
        for d in ('/etc', '/etc/init', '/priv-app', '/priv-app/SettingsProvider'):
            editor.mkdir(d)
        editor.put(prop, '/build.prop')
        editor.put(release, '/etc/q5-release.json')
        if '/etc/q5-wifi-rejoin.sh' not in omit:
            if tamper_rejoin:
                tampered = tmp / f'tampered-helper-{tag}.sh'
                tampered.write_bytes(flipped_bytes(BUILD / 'q5-wifi-rejoin.sh', 512))
                editor.put(tampered, '/etc/q5-wifi-rejoin.sh')
            else:
                editor.put(donors / donor_local('/etc/q5-wifi-rejoin.sh'), '/etc/q5-wifi-rejoin.sh')
        if '/etc/init/q5-wifi-rejoin.rc' not in omit:
            editor.put(donors / donor_local('/etc/init/q5-wifi-rejoin.rc'), '/etc/init/q5-wifi-rejoin.rc')
        if '/priv-app/SettingsProvider/SettingsProvider.apk' not in omit:
            editor.put(donors / donor_local('/priv-app/SettingsProvider/SettingsProvider.apk'),
                       '/priv-app/SettingsProvider/SettingsProvider.apk')
    finally:
        editor._scratch.cleanup()
    return img, prop.read_text(), release.read_text()


def make_honest_bundle(bundle_dir, input_image, prop_text, release_text,
                       rejoin_sha=None, rc_sha=None, apk_sha=None):
    """A v1.0.4 bundle whose image pin is HONEST (output_sha256 == sha(input))
    and whose m7/T2 change-map pins are the v1.0.4 baselines — the input side
    of the source/target pin pair, per §5.1 step 2."""
    bundle_dir.mkdir(parents=True, exist_ok=True)
    build_meta = {'input_sha256': '00' * 32,
                  'output_sha256': sha(input_image),
                  'audio_hal_sha256': HAL,
                  'wifi_firmware_sha256': WIFI_FW,
                  'release_version': M86.BASE_RELEASE_VERSION,
                  'note': 'fixture: honest v1.0.4-shaped bundle',
                  'changes': {
                      '/build.prop': hashlib.sha256(prop_text.encode()).hexdigest(),
                      '/etc/q5-release.json': hashlib.sha256(release_text.encode()).hexdigest(),
                      M86.REJOIN_REMOTE: rejoin_sha or M86.REJOIN_OLD_SHA,
                      M86.REJOIN_RC_REMOTE: rc_sha or M86.REJOIN_RC_SHA,
                      '/priv-app/SettingsProvider/SettingsProvider.apk':
                          apk_sha or M86.SETTINGS_PROVIDER_SHA,
                  }}
    (bundle_dir / 'system-build.json').write_text(json.dumps(build_meta, indent=2))
    (bundle_dir / 'manifest.json').write_text(
        json.dumps({'system.img': {'sha256': build_meta['output_sha256']}}))
    return build_meta


def make_fixture_build_dir(tmp, overrides=None):
    """A fixture copy of build/ (byte-real builder modules + artifacts) so the
    REAL 86 gate code reads MODIFIED source files (lint fixtures) through its
    own Path(__file__). Nothing in build/ is ever written."""
    fix = Path(tempfile.mkdtemp(prefix='fixture86-', dir=str(tmp)))
    for name in ('86_system_delta_zram.py', '84_system_delta_wifi_rejoin.py',
                 'apply_system_defaults.py', 'q5-zram.sh', 'q5-zram.rc',
                 'q5-wifi-rejoin.sh', 'q5-wifi-rejoin.rc'):
        shutil.copyfile(BUILD / name, fix / name)
    for name, text in (overrides or {}).items():
        (fix / name).write_text(text)
    spec = importlib.util.spec_from_file_location(f'fixture-{fix.name}', fix / '86_system_delta_zram.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return fix, module


def expect_failure(callable_, *fragments, label=''):
    """Run a real gate/call expecting an AssertionError whose message names
    every required fragment. Regex fragments are accepted verbatim OR in the
    message's repr rendering (the gates print `{pattern!r}`, which doubles
    backslashes)."""
    try:
        callable_()
    except AssertionError as error:
        message = str(error)
        for fragment in fragments:
            if fragment in message or fragment.replace('\\', '\\\\') in message:
                continue
            raise AssertionError(f'{label}: missing {fragment!r} in: {message}') from error
        return message
    raise SystemExit(f'{label}: the real gate code accepted the fixture it must reject (no AssertionError)')


# ----------------------------------------------------------------------------------
# pinned preflight: exact source/image pins (G1) + manifest/rejoin transition evidence
# ----------------------------------------------------------------------------------

def preflight(tmp):
    for name, pin in (('q5-zram.sh', M86.ZRAM_SH_SHA),
                      ('q5-zram.rc', M86.ZRAM_RC_SHA),
                      ('q5-wifi-rejoin.sh', M86.REJOIN_NEW_SHA),
                      ('q5-wifi-rejoin.rc', M86.REJOIN_RC_SHA)):
        assert sha(BUILD / name) == pin, f'{name} does not match its §4 pin'
    assert sha(V104_IMAGE) == V104_SHA, 'out/m7/system.img is not the pinned v1.0.4 image'
    assert sha(DELTA_IMAGE) == DELTA_SHA, 'out/v1.0.5/system.img is not the pinned F2 delta'
    bundle_meta = json.loads((V104_BUNDLE / 'system-build.json').read_text())
    assert bundle_meta['release_version'] == '1.0.4'
    assert bundle_meta['changes'][M86.REJOIN_REMOTE] == M86.REJOIN_OLD_SHA, \
        'the v1.0.4 bundle must carry the baseline helper digest'
    delta_meta = json.loads((REPO / 'out/v1.0.5/system-build.json').read_text())
    assert delta_meta['release_version'] == '1.0.5'
    assert delta_meta['output_sha256'] == DELTA_SHA
    assert delta_meta['changes'][M86.REJOIN_REMOTE] == M86.REJOIN_NEW_SHA
    assert delta_meta['changes']['/etc/q5-zram.sh'] == M86.ZRAM_SH_SHA
    assert delta_meta['changes']['/etc/init/q5-zram.rc'] == M86.ZRAM_RC_SHA
    # the ADR-6 transition, proven at the artifact level: BOTH images' helper bytes
    cache = tmp / 'preflight'
    cache.mkdir()
    old = cache / 'helper-v104.sh'
    new = cache / 'helper-v105.sh'
    debugfs_dump(V104_IMAGE, '/etc/q5-wifi-rejoin.sh', old)
    debugfs_dump(DELTA_IMAGE, '/etc/q5-wifi-rejoin.sh', new)
    assert sha(old) == M86.REJOIN_OLD_SHA and old.stat().st_size == 6962
    assert sha(new) == M86.REJOIN_NEW_SHA and new.stat().st_size == 8528
    # the real delta's stamps are exactly the digests 87 pins (§5.5)
    stamps = {path: cache / ('stamp' + path.replace('/', '_'))
              for path in M87.DELTA_STAMP_SHA}
    for path, local in stamps.items():
        debugfs_dump(DELTA_IMAGE, path, local)
        assert sha(local) == M87.DELTA_STAMP_SHA[path], path
    release = json.loads(stamps['/etc/q5-release.json'].read_text())
    assert release['version'] == '1.0.5' and len(release) == 6, release


# ----------------------------------------------------------------------------------
# case 1 — 86 aborts (real CLI): wrong input/base/un-honest bundles, structural
# premises, baseline-content premise; all non-zero with NO output image
# ----------------------------------------------------------------------------------

def test_case1_aborts(tmp):
    out_root = tmp / 'case1'
    out_root.mkdir()

    def run(args, tag):
        out = out_root / tag / 'system.img'
        result = run_86(['--input', args['input'], '--bundle', args['bundle'],
                         '--out', str(out)])
        joined = result.stdout + result.stderr
        # any abort must be non-zero and leave NO output (and no side artifacts)
        assert result.returncode != 0, f'{tag}: expected non-zero exit: {joined[-1500:]}'
        assert not out.exists(), f'{tag}: abort left an output image'
        return joined

    # honest v1.0.4-shaped fixture base + bundle
    base = tmp / 'case1-fixtures'
    base.mkdir()
    img, prop_text, release_text = build_v104_shaped_image(base, 'main')
    bundle = make_honest_bundle(base / 'bundle', img, prop_text, release_text)

    # (a) wrong input sha: the abort names BOTH digests and the 1.0.4 pin
    garbage = base / 'garbage.bin'
    garbage.write_bytes(b'not-an-image')
    joined = run({'input': str(garbage), 'bundle': str(base / 'bundle')}, 'wrong-sha')
    assert 'input sha mismatch' in joined, joined[-1500:]
    assert sha(garbage)[:16] in joined, joined[-1500:]
    assert bundle['output_sha256'][:16] in joined, joined[-1500:]
    assert '1.0.4' in joined, joined[-1500:]

    # (b) wrong base bundle: release_version != 1.0.4 aborts even with a pin match
    wrong_meta = dict(bundle)
    wrong_meta['release_version'] = '1.0.2'
    wrong_meta['output_sha256'] = sha(garbage)
    wrong_bundle = base / 'bundle-102'
    wrong_bundle.mkdir()
    (wrong_bundle / 'system-build.json').write_text(json.dumps(wrong_meta))
    (wrong_bundle / 'manifest.json').write_text(json.dumps({'system.img': {'sha256': sha(garbage)}}))
    joined = run({'input': str(garbage), 'bundle': str(wrong_bundle)}, 'wrong-base')
    assert 'the installed 1.0.4 system image only' in joined, joined[-1500:]
    assert '1.0.2' in joined, joined[-1500:]

    # (c) bundles lacking the m7/T2 change-map pins abort by name
    for key, fragment in (
            (M86.SETTINGS_PROVIDER_REMOTE, 'm5 T2 SettingsProvider pin'),
            (M86.REJOIN_REMOTE, 'BASELINE rejoin helper digest'),
            ('/build.prop', 'the v1.0.4 changes map must carry the release-metadata entries')):
        trimmed = {k: v for k, v in bundle['changes'].items() if k != key}
        tag = key.strip('/').replace('/', '-')
        broken = base / f'bundle-no-{tag}'
        broken.mkdir()
        (broken / 'system-build.json').write_text(json.dumps({**bundle, 'changes': trimmed}))
        (broken / 'manifest.json').write_text(json.dumps({'system.img': {'sha256': bundle['output_sha256']}}))
        joined = run({'input': str(img), 'bundle': str(broken)}, f'no-{tag}')
        assert fragment in joined, f'{key}: {joined[-1500:]}'

    # (d) a bundle already carrying REJOIN_NEW_SHA at the baseline slot is not
    # a v1.0.4 base — abort names the baseline, exactly once
    already_meta = {**bundle,
                    'changes': {**bundle['changes'], M86.REJOIN_REMOTE: M86.REJOIN_NEW_SHA}}
    already = base / 'bundle-at-target'
    already.mkdir()
    (already / 'system-build.json').write_text(json.dumps(already_meta))
    (already / 'manifest.json').write_text(json.dumps({'system.img': {'sha256': bundle['output_sha256']}}))
    joined = run({'input': str(img), 'bundle': str(already)}, 'bundle-at-target')
    assert 'BASELINE rejoin helper digest' in joined, joined[-1500:]
    assert M86.REJOIN_NEW_SHA[:16] in joined, joined[-1500:]

    # (e) honest-pin base whose rc (an m7 file) is absent: structural premise abort
    img_no_rc, prop_text2, release_text2 = build_v104_shaped_image(base, 'no-rc',
                                                                  omit=('/etc/init/q5-wifi-rejoin.rc',))
    make_honest_bundle(base / 'bundle-no-rc', img_no_rc, prop_text2, release_text2)
    joined = run({'input': str(img_no_rc), 'bundle': str(base / 'bundle-no-rc')}, 'm7-missing')
    assert 'path missing in the 1.0.4 base: /etc/init/q5-wifi-rejoin.rc' in joined, joined[-1500:]

    # (f) honest-pin base whose helper extracts to a foreign digest: the
    # baseline-content premise aborts by name
    img_tampered, prop_text3, release_text3 = build_v104_shaped_image(base, 'tamper',
                                                                     tamper_rejoin=True)
    make_honest_bundle(base / 'bundle-tamper', img_tampered, prop_text3, release_text3)
    joined = run({'input': str(img_tampered), 'bundle': str(base / 'bundle-tamper')},
                 'helper-not-baseline')
    assert 'the base image rejoin helper is at an unexpected digest' in joined, joined[-1500:]
    assert M86.REJOIN_OLD_SHA[:16] in joined, joined[-1500:]


# ----------------------------------------------------------------------------------
# case 2 — z-gates/r-gates positive on a clean put(); in-image tampers and
# corrupted maps fail z1/r1/r3 by name; r2 lint fixtures fail by name
# ----------------------------------------------------------------------------------

REJOIN_FIXTURE_BODY = """\
tick=20
min_gap=60
win=240
win_max=3
backoff=600
defer=75
off_file=/data/misc/wifi/q5-wifi-rejoin.off
wpa_cli enable_network 0
wpa_cli reconnect
"""


def rejoin_fixture(extra_body='', drop_stream_marker=False):
    text = '#!/system/bin/sh\nset -eu\n# Q5 Wi-Fi rejoin helper (m8 / v1.0.5)\n'
    if not drop_stream_marker:
        text += 'dumpsys wifi 2>/dev/null | while read -r line; do :; done\n'
    text += REJOIN_FIXTURE_BODY + extra_body
    return text


def test_case2_gates(tmp):
    img = tmp / 'case2-gates.img'
    make_ext4(img, 4096)
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        editor.mkdir('/etc/init')
        for name, remote in ((*M86.ZRAM_INSTALL,
                              (M86.REJOIN_SOURCE, M86.REJOIN_REMOTE),
                              ('q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE))):
            editor.put(BUILD / name, remote)

        # positive: the real gate code accepts the clean put() set
        M86.run_zram_gates(editor)
        M86.run_rejoin_gates(editor)
        assert editor.changes['/etc/q5-zram.sh'] == M86.ZRAM_SH_SHA
        assert editor.changes[M86.REJOIN_REMOTE] == M86.REJOIN_NEW_SHA

        # z1 in-image tamper → 're-extract sha mismatch' names the zram path
        tampered = editor.tmp / 'tampered-zram.sh'
        tampered.write_bytes(flipped_bytes(BUILD / 'q5-zram.sh', 300))
        debugfs_rm(img, '/etc/q5-zram.sh')
        debugfs_write(img, str(tampered), '/etc/q5-zram.sh')
        expect_failure(lambda: M86.run_zram_gates(editor),
                       'z1', 're-extract sha mismatch', '/etc/q5-zram.sh', label='z1-tamper')
        editor.put(BUILD / 'q5-zram.sh', '/etc/q5-zram.sh')  # restore via the builder path

        # z1 corrupted changes map → 'manifest sha mismatch' names the zram path
        real = editor.changes['/etc/q5-zram.sh']
        editor.changes['/etc/q5-zram.sh'] = '0' * 64
        expect_failure(lambda: M86.run_zram_gates(editor),
                       'z1', 'manifest sha mismatch', '/etc/q5-zram.sh', label='z1-map')
        editor.changes['/etc/q5-zram.sh'] = real

        # r1 in-image single-byte tamper → named failure on the rejoin path
        tampered_helper = editor.tmp / 'tampered-rejoin.sh'
        tampered_helper.write_bytes(flipped_bytes(BUILD / 'q5-wifi-rejoin.sh', 4096))
        debugfs_rm(img, M86.REJOIN_REMOTE)
        debugfs_write(img, str(tampered_helper), M86.REJOIN_REMOTE)
        expect_failure(lambda: M86.run_rejoin_gates(editor),
                       'r1', 're-extract sha mismatch', M86.REJOIN_REMOTE, label='r1-tamper')
        editor.put(BUILD / 'q5-wifi-rejoin.sh', M86.REJOIN_REMOTE)

        # r1 corrupted changes map → named failure
        real = editor.changes[M86.REJOIN_REMOTE]
        editor.changes[M86.REJOIN_REMOTE] = 'f' * 64
        expect_failure(lambda: M86.run_rejoin_gates(editor),
                       'r1', 'manifest sha mismatch', M86.REJOIN_REMOTE, label='r1-map')
        editor.changes[M86.REJOIN_REMOTE] = real

        # r3 in-image flipped-byte rc → named failure; then byte-drift again
        flipped = editor.tmp / 'flipped-rejoin.rc'
        flipped.write_bytes(flipped_bytes(BUILD / 'q5-wifi-rejoin.rc', 200))
        debugfs_rm(img, M86.REJOIN_RC_REMOTE)
        debugfs_write(img, str(flipped), M86.REJOIN_RC_REMOTE)
        expect_failure(lambda: M86.run_rejoin_gates(editor),
                       'r3', 'in-image', 'sha mismatch', M86.REJOIN_RC_REMOTE, label='r3-flip')
        editor.put(BUILD / 'q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE)  # restore
        M86.run_rejoin_gates(editor)  # gates green again on the restored image

        # r2 lint fixtures through the fixture 86 module (pin constant patched to
        # the fixture's own digest — the gate code itself verbatim, m7-suite style)
        fix, module = make_fixture_build_dir(tmp, {'q5-wifi-rejoin.sh': rejoin_fixture()})
        module.REJOIN_NEW_SHA = sha(fix / 'q5-wifi-rejoin.sh')
        lint_img = tmp / 'case2-lint-fixed.img'
        make_ext4(lint_img, 4096)
        lint_editor = ImageEditor(lint_img)
        try:
            lint_editor.mkdir('/etc')
            lint_editor.mkdir('/etc/init')
            lint_editor.put(fix / 'q5-wifi-rejoin.sh', M86.REJOIN_REMOTE)
            lint_editor.put(fix / 'q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE)
            module.run_rejoin_gates(lint_editor)  # the fixture passes r1/r2/r3 shape checks

            for extra, fragments in (
                    ('wcfg=never-a-variable\n', ('r2', 'forbidden construct', '\\bwcfg\\b')),
                    ('state=$(dumpsys wifi 2>/dev/null)\n',
                     ('r2', 'forbidden construct', 'dumpsys')),
            ):
                bad_fix, bad_module = make_fixture_build_dir(
                    tmp, {'q5-wifi-rejoin.sh': rejoin_fixture(extra_body=extra)})
                bad_module.REJOIN_NEW_SHA = sha(bad_fix / 'q5-wifi-rejoin.sh')
                bad_img = tmp / f'case2-r2-{extra.split("=")[0]}.img'
                make_ext4(bad_img, 4096)
                bad_editor = ImageEditor(bad_img)
                try:
                    bad_editor.mkdir('/etc')
                    bad_editor.mkdir('/etc/init')
                    bad_editor.put(bad_fix / 'q5-wifi-rejoin.sh', M86.REJOIN_REMOTE)
                    bad_editor.put(bad_fix / 'q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE)
                    expect_failure(lambda b=bad_module, e=bad_editor: b.run_rejoin_gates(e),
                                   *fragments, label=f'r2-lint {extra!r}')
                finally:
                    bad_editor._scratch.cleanup()
                shutil.rmtree(bad_fix)

            no_marker_fix, no_marker_module = make_fixture_build_dir(
                tmp, {'q5-wifi-rejoin.sh': rejoin_fixture(drop_stream_marker=True)})
            no_marker_module.REJOIN_NEW_SHA = sha(no_marker_fix / 'q5-wifi-rejoin.sh')
            no_marker_img = tmp / 'case2-r2-nomarker.img'
            make_ext4(no_marker_img, 4096)
            marker_editor = ImageEditor(no_marker_img)
            try:
                marker_editor.mkdir('/etc')
                marker_editor.mkdir('/etc/init')
                marker_editor.put(no_marker_fix / 'q5-wifi-rejoin.sh', M86.REJOIN_REMOTE)
                marker_editor.put(no_marker_fix / 'q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE)
                expect_failure(lambda: no_marker_module.run_rejoin_gates(marker_editor),
                               'r2', 'not present exactly once',
                               'dumpsys wifi 2>/dev/null | while read -r line',
                               label='r2 missing stream marker')
            finally:
                marker_editor._scratch.cleanup()
            shutil.rmtree(no_marker_fix)
            shutil.rmtree(fix)
        finally:
            lint_editor._scratch.cleanup()
    finally:
        editor._scratch.cleanup()


# ----------------------------------------------------------------------------------
# case 3 — z2/z3 negative lint matrix (real z2/z3 through a fixture 86 module so a
# mutated SOURCE reaches the lint) + the rejoin rc drift rows (real 86, in-image)
# ----------------------------------------------------------------------------------

ZRAM_SCRIPT_MUTATIONS = (
    ('awk', "echo awk-probe\n", 'forbidden construct', '\\bawk\\b'),
    ('sed', "echo sed-probe\n", 'forbidden construct', '\\bsed\\b'),
    ('[[', "if [[ \"$x\" = \"$y\" ]]; then :; fi\n", 'forbidden construct', '\\[\\['),
    ('local', "fixture_fn() { local x=1; }\n", 'forbidden construct', '\\blocal\\b'),
    ('let', "let fixture_var=1+1\n", 'forbidden construct', '\\blet\\b'),
    ('<<<', "cat <<<'fixture-herestring'\n", 'forbidden construct', '<<<'),
    ('array-assign', "fixture_arr=(1 2 3)\n", 'forbidden construct', '=\\('),
    ('array-ref', "echo ${fixture_arr_ref[0]}\n", 'forbidden construct', '\\$\\{'),
    ('set -e', "set -e\n", 'forbidden construct', 'set\\s+-[A-Za-z]*e'),
    ('swapoff', "echo swapoff-probe\n", 'forbidden construct', '\\bswapoff\\b'),
    ('zramctl', "echo zramctl-probe\n", 'forbidden construct', '\\bzramctl\\b'),
    ('reset', "reset=1\n", 'forbidden construct', '\\breset\\b'),
    ('exit 1', "exit 1\n", 'forbidden construct', '\\bexit\\s+[1-9]'),
    ('wrong-size', None, 'not present exactly once', 'size=402653184'),
)

ZRAM_RC_MUTATIONS = (
    ('oneshot', 'remove-oneshot', 'z3', 'exactly one oneshot'),
    ('restart', "restart q5-zram\n", 'z3', 'forbidden scope-violation string', '\\brestart\\b'),
    ('adbd', "adbd-probe=1\n", 'z3', 'forbidden scope-violation string', 'adbd'),
    ('ccci', "ccci-probe=1\n", 'z3', 'forbidden scope-violation string', 'ccci'),
)


def test_case3_lint(tmp):
    real_script = (BUILD / 'q5-zram.sh').read_text()
    zram_rc = (BUILD / 'q5-zram.rc').read_text()
    rejoin_rc = (BUILD / 'q5-wifi-rejoin.rc').read_text()

    # z2: every construct injection fires through the REAL gate code
    for label, patch, *fragments in ZRAM_SCRIPT_MUTATIONS:
        if patch is None:
            text = real_script.replace('size=402653184', 'size=402653185')
        else:
            text = real_script + patch
        fix, module = make_fixture_build_dir(tmp, {'q5-zram.sh': text})
        module.ZRAM_SH_SHA = sha(fix / 'q5-zram.sh')  # fixture pin so z1 passes; z2 is what must fire
        img = tmp / f'case3-z2-{label.replace(" ", "-")}.img'
        make_ext4(img, 4096)
        editor = ImageEditor(img)
        try:
            editor.mkdir('/etc')
            editor.mkdir('/etc/init')
            editor.put(fix / 'q5-zram.sh', '/etc/q5-zram.sh')
            editor.put(fix / 'q5-zram.rc', '/etc/init/q5-zram.rc')
            msg = expect_failure(lambda m=module, e=editor: m.run_zram_gates(e),
                                 *fragments, label=f'z2 {label}')
            assert 'z2' in msg, msg
        finally:
            editor._scratch.cleanup()
            shutil.rmtree(fix)

    # z3: the rc lint fires through the REAL gate code
    for label, patch, *fragments in ZRAM_RC_MUTATIONS:
        text = zram_rc.replace('    oneshot\n', '') if patch == 'remove-oneshot' else zram_rc + patch
        fix, module = make_fixture_build_dir(tmp, {'q5-zram.rc': text})
        module.ZRAM_RC_SHA = sha(fix / 'q5-zram.rc')
        img = tmp / f'case3-z3-{label}.img'
        make_ext4(img, 4096)
        editor = ImageEditor(img)
        try:
            editor.mkdir('/etc')
            editor.mkdir('/etc/init')
            editor.put(fix / 'q5-zram.sh', '/etc/q5-zram.sh')
            editor.put(fix / 'q5-zram.rc', '/etc/init/q5-zram.rc')
            expect_failure(lambda m=module, e=editor: m.run_zram_gates(e),
                           *fragments, label=f'z3 {label}')
        finally:
            editor._scratch.cleanup()
            shutil.rmtree(fix)

    # rejoin row: ANY byte drift of the pinned in-image rejoin rc fires r3
    # (restart directive, changed trigger line, single flipped byte)
    rc_drifts = {
        'restart': (rejoin_rc + 'restart q5-wifi-rejoin\n').encode(),
        'trigger': rejoin_rc.replace('on property:init.svc.p2p_supplicant=running',
                                     'on property:init.svc.p2p_supplicant=stopped').encode(),
        'flip': flipped_bytes(BUILD / 'q5-wifi-rejoin.rc', 350),
    }
    for label, drifted_bytes in rc_drifts.items():
        img = tmp / f'case3-rc-{label}.img'
        make_ext4(img, 4096)
        editor = ImageEditor(img)
        try:
            editor.mkdir('/etc')
            editor.mkdir('/etc/init')
            editor.put(BUILD / 'q5-wifi-rejoin.sh', M86.REJOIN_REMOTE)
            editor.put(BUILD / 'q5-wifi-rejoin.rc', M86.REJOIN_RC_REMOTE)
            drifted = editor.tmp / f'drifted-{label}.rc'
            drifted.write_bytes(drifted_bytes)
            debugfs_rm(img, M86.REJOIN_RC_REMOTE)
            debugfs_write(img, str(drifted), M86.REJOIN_RC_REMOTE)
            expect_failure(lambda e=editor: M86.run_rejoin_gates(e),
                           'r3', 'sha mismatch', M86.REJOIN_RC_REMOTE, label=f'r3 rc {label}')
        finally:
            editor._scratch.cleanup()


# ----------------------------------------------------------------------------------
# case 4 — the m8 policy: real evaluate_entries/compose_changes/classify_blocks,
# the SELinux gate falsified end-to-end through the REAL 86 CLI
# ----------------------------------------------------------------------------------

T2 = M86.SETTINGS_PROVIDER_SHA


def policy_maps():
    """Realistic v1.0.4→v1.0.5 entry maps using the REAL pins (device-side
    stamps carry the recorded v1.0.4 digests from the F3/F2 evidence)."""
    def entry(inode, size, sha256, mtime='24-12-14'):
        return M84.Entry(inode, '100644', 0, 0, size, 1, mtime, sha256)

    def dentry(inode, size, nlink, mtime='24-12-14'):
        return M84.Entry(inode, '40755', 0, 0, size, nlink, mtime, '')

    input_entries = {
        '/foo.bin': entry(1, 10, 'sha-foo'),
        '/app/SomeApp.apk': entry(2, 500, 'sha-app'),
        '/build.prop': entry(3, 10897, '1a8e631f96af8c193f9ac3f28bc05eefbef92c2395c5506d1f6e3f76a01e49c0'),
        '/etc': dentry(4, 4096, 3),
        '/etc/init': dentry(5, 4096, 3),
        '/etc/q5-release.json': entry(6, 219, '76faca3f64493edf041e67066a05a7461ad2d9e06df357006cb71a8d327e4c97'),
        M86.REJOIN_REMOTE: entry(9, 6962, M86.REJOIN_OLD_SHA, '25-12-15'),
        M86.REJOIN_RC_REMOTE: entry(10, 643, M86.REJOIN_RC_SHA, '25-12-15'),
        '/priv-app/SettingsProvider': dentry(11, 4096, 2),
        '/priv-app/SettingsProvider/SettingsProvider.apk': entry(12, 285345, T2),
    }
    output_entries = {
        **input_entries,
        '/build.prop': M84.Entry(3, '100644', 0, 0, 10897, 1, '25-12-15',
                                 M87.DELTA_STAMP_SHA['/build.prop']),
        '/etc/q5-release.json': M84.Entry(6, '100644', 0, 0, 219, 1, '25-12-15',
                                          M87.DELTA_STAMP_SHA['/etc/q5-release.json']),
        M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 8528, 1, '25-12-15', M86.REJOIN_NEW_SHA),
        # dir nlink counts subdirectories only — the m8 delta adds file entries,
        # so /etc and /etc/init keep their nlink (size may grow)
        '/etc': dentry(4, 8192, 3),
        '/etc/init': dentry(5, 8192, 3),
    }
    for remote, size, digest in ((M86.ADDED_ZRAM_PATHS[0], 2613, M86.ZRAM_SH_SHA),
                                 (M86.ADDED_ZRAM_PATHS[1], 489, M86.ZRAM_RC_SHA)):
        output_entries[remote] = M84.Entry(20 + len(remote), '100644', 0, 0, size, 1, '25-12-15', digest)
    return input_entries, output_entries


def test_case4_policy(tmp):
    evaluate = M86.evaluate_entries
    input_entries, output_entries = policy_maps()

    # acceptance: exactly {zram added, stamps rewritten, rejoin old→new,
    # parents grown, lost+found} is allowed — and lost+found is bookkeeping
    accepted = {**output_entries, '/lost+found/orphan-0':
                M84.Entry(99, '100644', 0, 0, 12, 1, 'x', 'sha-orphan')}
    violations, bookkeeping = evaluate(input_entries, accepted)
    assert not violations, violations
    assert bookkeeping == ['/lost+found/orphan-0'], bookkeeping

    # falsifications — every reject row fires through the same real evaluator;
    # rows are (label, input-mutator, output-mutator, expected fragment)
    rows = (
        ('unexpected addition', None,
         lambda e: {**e, '/system/app/Evil/Evil.apk': M84.Entry(77, '100644', 0, 0, 1, 1, 'x', 'sha-evil')},
         'unexpected path ADDED by the delta: /system/app/Evil/Evil.apk'),
        ('unexpected removal', None,
         lambda e: {k: v for k, v in e.items() if k != '/foo.bin'},
         'the delta REMOVED a path: /foo.bin'),
        ('unexpected modification', None,
         lambda e: {**e, '/foo.bin': M84.Entry(1, '100644', 0, 2000, 10, 1, 'x', 'sha-foo2')},
         'unexpected change: /foo.bin'),
        ('m7 rc content drift', None,
         lambda e: {**e, M86.REJOIN_RC_REMOTE: M84.Entry(10, '100644', 0, 0, 643, 1, '25-12-15', 'sha-drift')},
         'unexpected change: /etc/init/q5-wifi-rejoin.rc'),
        ('rejoin pair old→old (same-digest rewrite)', None,
         lambda e: {**e, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 6962, 1, '25-12-15', M86.REJOIN_OLD_SHA)},
         'rejoin helper replacement is not the pinned transition'),
        # new→new: the INPUT already carries the v1.0.5 helper (a re-run), so
        # the pinned-transition check fires on the input side
        ('rejoin pair new→new',
         lambda d: {**d, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 8528, 1, '25-11-01', M86.REJOIN_NEW_SHA)}, None,
         'rejoin helper replacement is not the pinned transition'),
        ('rejoin pair old→tampered', None,
         lambda e: {**e, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 7700, 1, '25-12-15', 'sha-tamper')},
         'rejoin helper replacement is not the pinned transition'),
        ('rejoin metadata layout drift', None,
         lambda e: {**e, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 2000, 8528, 1, '25-12-15', M86.REJOIN_NEW_SHA)},
         'metadata layout changed for /etc/q5-wifi-rejoin.sh'),
        ('SettingsProvider content drift', None,
         lambda e: {**e, '/priv-app/SettingsProvider/SettingsProvider.apk':
                    M84.Entry(12, '100644', 0, 0, 285345, 1, '25-12-15', 'sha-apk-drift')},
         'unexpected change: /priv-app/SettingsProvider/SettingsProvider.apk'),
        ('unchanged stamps', None,
         lambda e: {**e, '/build.prop': input_entries['/build.prop'], '/etc/q5-release.json':
                    input_entries['/etc/q5-release.json']},
         'allowed-changed path was left unchanged: /build.prop'),
        ('parent directory shrink', None,
         lambda e: {**e, '/etc': M84.Entry(4, '40755', 0, 0, 2048, 3, 'x', '')},
         'parent directory of an added/rewritten file shrank: /etc'),
        ('parent metadata layout drift', None,
         lambda e: {**e, '/etc/init': M84.Entry(5, '40755', 0, 2000, 8192, 4, 'x', '')},
         'metadata layout changed for /etc/init'),
        ('zram additions missing', None,
         lambda e: {k: v for k, v in e.items() if k not in M86.ADDED_ZRAM_PATHS},
         'the delta did not add the zram file(s)'),
    )
    for label, mutate_in, mutate_out, fragment in rows:
        device = mutate_in(input_entries) if mutate_in else input_entries
        delta = mutate_out(output_entries) if mutate_out else output_entries
        violations, _ = evaluate(device, delta)
        assert any(fragment in v for v in violations), f'{label}: {violations}'

    # z5 — compose_changes (manifest identity, real code): the pinned overlay
    base_changes = {'/build.prop': 'a' * 64, '/etc/q5-release.json': 'b' * 64,
                    '/etc/q5-wifi-address.sh': 'c' * 64,
                    M86.REJOIN_REMOTE: M86.REJOIN_OLD_SHA,
                    M86.REJOIN_RC_REMOTE: M86.REJOIN_RC_SHA,
                    '/priv-app/SettingsProvider/SettingsProvider.apk': T2}
    editor_changes = {'/etc/q5-zram.sh': M86.ZRAM_SH_SHA,
                      '/etc/init/q5-zram.rc': M86.ZRAM_RC_SHA,
                      '/build.prop': 'd' * 64,
                      '/etc/q5-release.json': 'e' * 64,
                      M86.REJOIN_REMOTE: M86.REJOIN_NEW_SHA}
    composed = M86.compose_changes(dict(base_changes), dict(editor_changes))
    # the old→new helper digest transition is asserted IN the composed map
    assert composed[M86.REJOIN_REMOTE] == M86.REJOIN_NEW_SHA
    assert composed[M86.REJOIN_RC_REMOTE] == M86.REJOIN_RC_SHA
    assert composed['/etc/q5-zram.sh'] == M86.ZRAM_SH_SHA
    assert composed['/etc/init/q5-zram.rc'] == M86.ZRAM_RC_SHA
    assert composed['/etc/q5-wifi-address.sh'] == 'c' * 64  # carried v1.0.4 entries untouched
    # the drift must be EXACTLY the five pinned pairs
    drift = {k: pair for k, pair in
             ((k, (base_changes.get(k), composed.get(k)))
              for k in set(base_changes) | set(composed))
             if base_changes.get(k) != composed.get(k)}
    assert drift == {
        '/etc/q5-zram.sh': (None, M86.ZRAM_SH_SHA),
        '/etc/init/q5-zram.rc': (None, M86.ZRAM_RC_SHA),
        '/build.prop': ('a' * 64, 'd' * 64),
        '/etc/q5-release.json': ('b' * 64, 'e' * 64),
        M86.REJOIN_REMOTE: (M86.REJOIN_OLD_SHA, M86.REJOIN_NEW_SHA),
    }, drift
    # z5 falsifications
    expect_failure(lambda: M86.compose_changes({**base_changes, '/etc/q5-zram.sh': 'z' * 64}, dict(editor_changes)),
                   'z5', 'cannot already be a v1.0.4 changes key', label='z5 zram-in-base')
    expect_failure(lambda: M86.compose_changes(dict(base_changes), {**editor_changes, '/etc/evil': 'x' * 64}),
                   'z5', 'unexpected delta changes key: /etc/evil', label='z5 stray key')
    expect_failure(lambda: M86.compose_changes(dict(base_changes),
                                              {**editor_changes, '/build.prop': base_changes['/build.prop']}),
                   'z5', 'stamp digest unchanged: /build.prop', label='z5 stamp unchanged')
    expect_failure(lambda: M86.compose_changes(dict(base_changes),
                                              {**editor_changes, M86.REJOIN_REMOTE: M86.REJOIN_OLD_SHA}),
                   'z5', 'not the pinned v1.0.4 -> v1.0.5 overlay', label='z5 rejoin not-transition')
    expect_failure(lambda: M86.compose_changes(dict(base_changes),
                                              {k: v for k, v in editor_changes.items()
                                               if k != '/etc/q5-zram.sh'}),
                   'z5', 'not the pinned v1.0.4 -> v1.0.5 overlay', label='z5 missing zram addition')

    # the constants the policy set is derived from (mirrors the m7 suite)
    assert M86.ALLOWED_CHANGED == (frozenset(M86.ADDED_ZRAM_PATHS)
                                   | frozenset(RELEASE_STAMPED_PATHS)
                                   | frozenset((M86.REJOIN_REMOTE,)))
    assert M86.PARENT_DIRS == frozenset({'/etc', '/etc/init'})

    # the 4 KiB block gate (the exact machinery 86 calls): acceptance and
    # falsification of the classification
    geometry = M84.Geometry(4096, 32768, 2048,
                            {1, 2, 3},          # superblock/GDT
                            {7, 8, 9},          # bitmaps
                            {10, 11, 12},       # inode tables
                            {100})              # journal/resize flex
    allowed_extents = {50}
    buckets, block_violations = M84.classify_blocks(
        {1, 7, 10, 100, 50}, geometry, allowed_extents)
    assert not block_violations, block_violations
    assert buckets['superblock/gdt bookkeeping'] == {1}
    assert buckets['block/inode bitmap bookkeeping'] == {7}
    assert buckets['inode table bookkeeping'] == {10}
    assert buckets['journal/resize bookkeeping'] == {100}
    assert buckets['data of the allowed changed files'] == {50}
    buckets, block_violations = M84.classify_blocks({1, 424242}, geometry, allowed_extents)
    assert block_violations == ['differing block outside the allowed set: 424242'], block_violations

    # SELinux/metadata gate falsification END-TO-END through the REAL 86 CLI:
    # a label-doctored copy of the pinned v1.0.4 base must abort at the
    # comparison's label rows with DELTA REJECTED evidence and NO output image.
    work = tmp / 'v104-foreign-label.img'
    shutil.copyfile(V104_IMAGE, work)
    foreign = tmp / 'foreign-label.bin'
    foreign.write_bytes(b'u:object_r:foreign_data:s0\0')
    result = subprocess.run(['debugfs', '-w', '-R',
                             f'ea_set -f "{foreign}" /build.prop security.selinux', str(work)],
                            capture_output=True, text=True, timeout=RUN_TIMEOUT)
    assert result.returncode == 0, result.stderr
    # honest fixture bundle carrying the REAL v1.0.4 changes map for the doctored input
    real_meta = json.loads((V104_BUNDLE / 'system-build.json').read_text())
    bundle = tmp / 'case4-label-bundle'
    bundle.mkdir()
    (bundle / 'system-build.json').write_text(json.dumps(
        {**real_meta, 'output_sha256': sha(work),
         'note': 'fixture: honest pin for the label-doctored copy of the pinned v1.0.4 base'}))
    (bundle / 'manifest.json').write_text(json.dumps({'system.img': {'sha256': sha(work)}}))
    out = tmp / 'case4-label-out' / 'system.img'
    result = run_86(['--input', str(work), '--bundle', str(bundle), '--out', str(out)])
    joined = result.stdout + result.stderr
    assert result.returncode != 0, joined[-1500:]
    assert 'security.selinux label differs for /build.prop' in joined, joined[-1500:]
    assert 'the delta is not minimal' in joined, joined[-1500:]
    assert not out.exists(), 'the aborted label rejection must leave no output image'
    assert not (out.parent / 'system-build.json').exists()
    assert not (out.parent / 'system.img.sha256').exists()
    report = out.parent / 'system-delta-comparison.txt'
    evidence = report.read_text()
    assert 'result: DELTA REJECTED' in evidence, evidence[-1200:]
    assert 'security.selinux label differs for /build.prop' in evidence


# ----------------------------------------------------------------------------------
# case 5 — stamps: write_release_stamps('1.0.5') + the pinned real delta stamps
# ----------------------------------------------------------------------------------

def test_case5_stamps(tmp):
    img = tmp / 'case5-stamps.img'
    make_ext4(img, 4096)
    prop = ('ro.build.version.release=7.1.2\n'
            'ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.4\n'
            'ro.build.version.incremental=q5gen7.1.0.4\n'
            'ro.product.model=Q5 Gen 7\n'
            'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.4\n')
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        stamped = write_release_stamps(editor, prop, '1.0.5')
        for line, expected in (
                ('ro.build.display.id', 'ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.5'),
                ('ro.build.version.incremental', 'ro.build.version.incremental=q5gen7.1.0.5'),
                ('ro.modversion', 'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.5')):
            assert stamped.count(expected) == 1, (line, stamped)
        assert stamped.count('ro.product.model=Q5 Gen 7') == 1
        assert 'v1.0.4' not in stamped, stamped
        release = editor.tmp / 'release-readback.json'
        editor.extract('/etc/q5-release.json', release)
        parsed = json.loads(release.read_text())
        assert list(parsed) == ['name', 'version', 'source_ref', 'hardware', 'android',
                                'kernel_profile'], parsed
        assert parsed['version'] == '1.0.5' and parsed['source_ref'] == 'v1.0.5'
        assert parsed['android'] == '7.1.2'
        # the spec's documented cosmetic debt: kernel_profile remains the builder's
        # v1.0.4-shaped literal — expect exactly the v1.0.4-shaped field value
        assert parsed['kernel_profile'] == 'D43-R4', parsed
        assert editor.changes == {'/etc/q5-release.json': sha(release)}, editor.changes
    finally:
        editor._scratch.cleanup()


# ----------------------------------------------------------------------------------
# case 6 — 87: fabricated entry maps (policy + premises), the REAL pinned pair
# end-to-end, and the premise CLI negatives
# ----------------------------------------------------------------------------------

def device_maps():
    """Fabricated settled-device-copy vs delta entry maps using the pins and
    the §5.5 rows (labels/timestamps synthetic; metadata layout as specified)."""
    def entry(inode, size, sha256, mtime='24-12-14'):
        return M84.Entry(inode, '100644', 0, 0, size, 1, mtime, sha256)

    def dentry(inode, size, nlink, mtime='24-12-14'):
        return M84.Entry(inode, '40755', 0, 0, size, nlink, mtime, '')

    device = {
        '/foo.bin': entry(1, 10, 'sha-foo'),
        '/app/SomeApp.apk': entry(2, 500, 'sha-app'),
        '/build.prop': entry(3, 10897, 'sha-v104-prop', '24-12-14'),
        '/etc': dentry(4, 4096, 3, '24-12-14'),
        '/etc/init': dentry(5, 4096, 3, '24-12-14'),
        '/etc/q5-release.json': entry(6, 219, 'sha-v104-rel', '24-12-14'),
        M86.REJOIN_REMOTE: entry(9, 6962, M86.REJOIN_OLD_SHA, '25-11-01'),
        M86.REJOIN_RC_REMOTE: entry(10, 643, M86.REJOIN_RC_SHA, '25-12-01'),
        '/priv-app/SettingsProvider': dentry(11, 4096, 2, '24-12-14'),
        '/priv-app/SettingsProvider/SettingsProvider.apk': entry(12, 285345, T2, '24-12-14'),
    }
    delta = {
        **device,
        '/build.prop': M84.Entry(3, '100644', 0, 0, 10897, 1, '25-12-15',
                                 M87.DELTA_STAMP_SHA['/build.prop']),
        '/etc/q5-release.json': M84.Entry(6, '100644', 0, 0, 219, 1, '25-12-15',
                                          M87.DELTA_STAMP_SHA['/etc/q5-release.json']),
        M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 8528, 1, '25-12-15', M86.REJOIN_NEW_SHA),
        M86.REJOIN_RC_REMOTE: M84.Entry(10, '100644', 0, 0, 643, 1, '25-12-01', M86.REJOIN_RC_SHA),
        '/etc': dentry(4, 8192, 3, '25-12-15'),
        '/etc/init': dentry(5, 8192, 3, '25-12-15'),
    }
    for remote, size, digest in ((M86.ADDED_ZRAM_PATHS[0], 2613, M86.ZRAM_SH_SHA),
                                 (M86.ADDED_ZRAM_PATHS[1], 489, M86.ZRAM_RC_SHA)):
        delta[remote] = M84.Entry(20 + len(remote), '100644', 0, 0, size, 1, '25-12-15', digest)
    return device, delta


def test_case6_87(tmp):
    evaluate = M87.evaluate_device_entries
    device, delta = device_maps()

    # acceptance: the m8 allowed set — device-old/delta-new rejoin row included
    accepted_delta = {**delta, '/lost+found/orphan-0': M84.Entry(99, '100644', 0, 0, 12, 1, 'x', 'sha-orphan')}
    violations, bookkeeping = evaluate(device, accepted_delta)
    assert not violations, violations
    assert bookkeeping == ['/lost+found/orphan-0'], bookkeeping

    rows = (
        ('device missing an m7 file (rc)',
         lambda d: {k: v for k, v in d.items() if k != M86.REJOIN_RC_REMOTE}, None,
         'unexpected path added by the delta: /etc/init/q5-wifi-rejoin.rc'),
        ('device helper already at REJOIN_NEW_SHA',
         lambda d: {**d, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 8528, 1, '25-11-01', M86.REJOIN_NEW_SHA)}, None,
         'unknown write happened'),
        ('device helper at a foreign digest',
         lambda d: {**d, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 6900, 1, '25-11-01', 'sha-tamper')}, None,
         'the device helper is not at the v1.0.4 baseline'),
        ('delta helper not at REJOIN_NEW_SHA (old→old)',
         None,
         lambda e: {**e, M86.REJOIN_REMOTE: M84.Entry(9, '100644', 0, 0, 6962, 1, '25-12-15', M86.REJOIN_OLD_SHA)},
         'the delta helper is not at the ADR-6 target'),
        ('rc digest drift on the device side',
         lambda d: {**d, M86.REJOIN_RC_REMOTE: M84.Entry(10, '100644', 0, 0, 643, 1, '25-12-01', 'sha-rc-drift')}, None,
         'rejoin rc digest drift at /etc/init/q5-wifi-rejoin.rc'),
        ('rc digest drift on the delta side',
         None,
         lambda e: {**e, M86.REJOIN_RC_REMOTE: M84.Entry(10, '100644', 0, 0, 643, 1, '25-12-01', 'sha-rc-drift')},
         'rejoin rc digest drift at /etc/init/q5-wifi-rejoin.rc'),
        ('rc metadata layout drift',
         lambda d: {**d, M86.REJOIN_RC_REMOTE: M84.Entry(10, '100644', 0, 2000, 643, 1, '25-12-01', M86.REJOIN_RC_SHA)}, None,
         'rejoin rc metadata layout differs'),
        ('device already carries a zram path',
         lambda d: {**d, '/etc/q5-zram.sh': M84.Entry(30, '100644', 0, 0, 2613, 1, 'x', M86.ZRAM_SH_SHA)}, None,
         'unexpected: the device copy already carries /etc/q5-zram.sh'),
        ('zram additions missing on the delta side',
         None,
         lambda e: {k: v for k, v in e.items() if k not in M86.ADDED_ZRAM_PATHS},
         'the delta did not add the zram file(s)'),
        ('delta zram addition not the pinned artifact',
         None,
         lambda e: {**e, M86.ADDED_ZRAM_PATHS[0]: M84.Entry(20, '100644', 0, 0, 2613, 1, 'x', 'sha-not-pin')},
         'the added zram file is not the pinned artifact'),
        ('T2 apk content drift (device side)',
         lambda d: {**d, '/priv-app/SettingsProvider/SettingsProvider.apk':
                    M84.Entry(12, '100644', 0, 0, 285345, 1, '24-12-14', 'sha-apk-drift')}, None,
         'the T2 SettingsProvider is not content-identical'),
        ('T2 apk not the pinned file on both sides',
         lambda d: {**d, '/priv-app/SettingsProvider/SettingsProvider.apk':
                    M84.Entry(12, '100644', 0, 0, 285345, 1, '24-12-14', 'sha-both')},
         lambda e: {**e, '/priv-app/SettingsProvider/SettingsProvider.apk':
                    M84.Entry(12, '100644', 0, 0, 285345, 1, '24-12-14', 'sha-both')},
         'not the pinned m5 T2 file'),
        ('stamps not applied (device already 1.0.5)',
         lambda d: {**d, '/build.prop': M84.Entry(3, '100644', 0, 0, 10897, 1, '24-12-14', M87.DELTA_STAMP_SHA['/build.prop'])}, None,
         'the release stamps were not applied: /build.prop'),
        ('delta stamp not the pinned 1.0.5 stamp',
         None,
         lambda e: {**e, '/etc/q5-release.json': M84.Entry(6, '100644', 0, 0, 219, 1, '25-12-15', 'sha-not-the-pin')},
         'the delta stamp is not the pinned 1.0.5 release stamp'),
        ('stamp metadata layout drift',
         lambda d: {**d, '/build.prop': M84.Entry(3, '100644', 0, 0, 10896, 1, '24-12-14', 'sha-v104-prop2')}, None,
         'release stamp metadata layout differs'),
        ('/etc parent shrink', None,
         lambda e: {**e, '/etc': M84.Entry(4, '40755', 0, 0, 2048, 3, '25-12-15', '')},
         'parent directory of an added/rewritten file shrank: /etc'),
        ('SettingsProvider parent layout drift',
         lambda d: {**d, '/priv-app/SettingsProvider': M84.Entry(11, '40755', 0, 0, 8192, 2, 'x', '')}, None,
         'SettingsProvider parent directory content differs or metadata layout drifts'),
        ('stray path added',
         lambda d: d,
         lambda e: {**e, '/system/app/Evil/Evil.apk': M84.Entry(77, '100644', 0, 0, 1, 1, 'x', 'sha-evil')},
         'unexpected path added by the delta: /system/app/Evil/Evil.apk'),
        ('device path removed',
         lambda d: {**d, '/other.bin': M84.Entry(2, '100644', 0, 0, 3, 1, 'x', 'sha-x')}, None,
         'the delta REMOVED a path present on the device: /other.bin'),
        ('full-identity file drift',
         lambda d: {**d, '/foo.bin': M84.Entry(1, '100644', 0, 2000, 10, 1, 'x', 'sha-foo-device')}, None,
         'unexpected device-vs-delta difference: /foo.bin'),
    )
    for label, mutate_device, mutate_delta, fragment in rows:
        d = mutate_device(device) if mutate_device else device
        e = mutate_delta(delta) if mutate_delta else delta
        violations, _ = evaluate(d, e)
        assert any(fragment in v for v in violations), f'{label}: {violations}'

    # 87 CLI negatives on the premise gate (§5.5): six refusals, each names its
    # message and writes NO verdict report
    premise_base = tmp / 'case6-premises'
    premise_base.mkdir()
    region = tmp / 'premise-region.img'
    make_ext4(region, 4096)
    donors = extract_donors(tmp)
    editor = ImageEditor(region)
    try:
        editor.mkdir('/etc')
        editor.mkdir('/etc/init')
        editor.mkdir('/priv-app')
        editor.mkdir('/priv-app/SettingsProvider')
        prop = tmp / 'premise-prop.bin'
        prop.write_text('ro.build.version.release=7.1.2\n'
                        'ro.build.display.id=Q5 Gen 7 Lithium 7 v1.0.4\n'
                        'ro.build.version.incremental=q5gen7.1.0.4\n'
                        'ro.product.model=Q5 Gen 7\n'
                        'ro.modversion=Q5 Gen 7 Lithium 7 v1.0.4\n')
        release = tmp / 'premise-rel.bin'
        release.write_text(json.dumps({'name': 'fixture', 'version': '1.0.4'}, indent=2) + '\n')
        editor.put(prop, '/build.prop')
        editor.put(release, '/etc/q5-release.json')
        editor.put(donors / donor_local('/etc/q5-wifi-rejoin.sh'), M86.REJOIN_REMOTE)
        editor.put(donors / donor_local('/etc/init/q5-wifi-rejoin.rc'), M86.REJOIN_RC_REMOTE)
        editor.put(donors / donor_local('/priv-app/SettingsProvider/SettingsProvider.apk'),
                   '/priv-app/SettingsProvider/SettingsProvider.apk')
    finally:
        editor._scratch.cleanup()

    def wrap_partition(region_path, name):
        partition = tmp / f'{name}.bin'
        shutil.copyfile(region_path, partition)
        with partition.open('r+b') as stream:
            stream.truncate(PARTITION_BYTES)  # trailing partition space reads as zeros
        assert partition.stat().st_size == PARTITION_BYTES
        return partition

    variants = (
        ('zram-present',
         lambda region: debugfs_write(region, str(BUILD / 'q5-zram.sh'), '/etc/q5-zram.sh'),
         'acceptance premise broken', '/etc/q5-zram.sh'),
        ('helper-at-target',
         lambda region: (debugfs_rm(region, M86.REJOIN_REMOTE),
                         debugfs_write(region, str(BUILD / 'q5-wifi-rejoin.sh'), M86.REJOIN_REMOTE)),
         'unknown write happened', M86.REJOIN_NEW_SHA[:16]),
        ('helper-foreign',
         lambda region: (debugfs_rm(region, M86.REJOIN_REMOTE),
                         debugfs_write(region, str(BUILD / 'q5-zram.sh'), M86.REJOIN_REMOTE)),
         'the device helper is not at the v1.0.4 baseline', M86.REJOIN_OLD_SHA[:16]),
        ('rc-missing',
         lambda region: debugfs_rm(region, M86.REJOIN_RC_REMOTE),
         'path missing in the device copy: /etc/init/q5-wifi-rejoin.rc'),
        ('rc-foreign',
         lambda region: (debugfs_rm(region, M86.REJOIN_RC_REMOTE),
                         debugfs_write(region, str(BUILD / 'q5-zram.rc'), M86.REJOIN_RC_REMOTE)),
         'the device rejoin rc is at an unexpected digest', M86.REJOIN_RC_SHA[:16]),
        ('apk-foreign',
         lambda region: (debugfs_rm(region, '/priv-app/SettingsProvider/SettingsProvider.apk'),
                         debugfs_write(region, str(BUILD / 'q5-zram.sh'),
                                       '/priv-app/SettingsProvider/SettingsProvider.apk')),
         'the device SettingsProvider is not the pinned m5 T2 APK'),
    )
    for label, surgery, *fragments in variants:
        region_work = premise_base / f'region-{label}.img'
        shutil.copyfile(region, region_work)
        surgery(region_work)
        partition = wrap_partition(region_work, f'partition-{label}')
        report = premise_base / f'report-{label}' / 'device-vs-delta-comparison.txt'
        report.parent.mkdir(parents=True, exist_ok=True)
        result = run_87(['--partition', str(partition), '--delta', str(DELTA_IMAGE),
                         '--out', str(report)])
        joined = result.stdout + result.stderr
        assert result.returncode != 0, f'{label}: expected refusal: {joined[-1200:]}'
        for fragment in fragments:
            assert fragment in joined, f'{label}: missing {fragment!r}: {joined[-1200:]}'
        assert not report.exists(), f'{label}: a refused premise must not write a verdict report'
        region_work.unlink()
        partition.unlink()

    # THE decisive acceptance: the REAL pinned pair — the v1.0.4 image wrapped
    # as the 859,832,320-byte partition copy vs the pinned F2 delta. Same
    # verdict shape Hera confirmed on the fresh device copy (§5.5/G6).
    partition = wrap_partition(V104_IMAGE, 'partition-real-pair')
    report_dir = tmp / 'case6-real-pair'
    report_dir.mkdir()
    result = run_87(['--partition', str(partition), '--delta', str(DELTA_IMAGE),
                     '--out', str(report_dir / 'device-vs-delta-comparison.txt')])
    joined = result.stdout + result.stderr
    assert result.returncode == 0, joined[-2000:]
    assert 'device baseline pins verified' in joined, joined[-800:]
    evidence = (report_dir / 'device-vs-delta-comparison.txt').read_text()
    for fragment in ('DEVICE MATCH CONFIRMED',
                     'summary: identical paths 2138, differing/added/removed 5',
                     'differing paths: /build.prop, /etc/init/q5-zram.rc, /etc/q5-release.json, '
                     '/etc/q5-wifi-rejoin.sh, /etc/q5-zram.sh',
                     'differing blocks total: 18, all accounted for above',
                     'replaced BY PIN (ADR-6) = /etc/q5-wifi-rejoin.sh',
                     '## security.selinux xattr'):
        assert fragment in evidence, fragment
    assert '/build.prop' in evidence and 'u:object_r:system_file:s0' in evidence
    # the carried rc + T2 rows must appear as identical labels in the report
    assert f'{M86.REJOIN_RC_REMOTE}: u:object_r:system_file:s0\\000 (identical to output: True)' in evidence
    assert ('/priv-app/SettingsProvider/SettingsProvider.apk: u:object_r:system_file:s0\\000 '
            '(identical to output: True)') in evidence
    partition.unlink()


# ----------------------------------------------------------------------------------

def main():
    started = time.time()
    with tempfile.TemporaryDirectory(prefix='q5-delta-zram-tests-') as name:
        tmp = Path(name)
        print(f'q5-delta-zram tests — workspace {tmp}', flush=True)
        print('0/preflight artifact+image pins, manifests, real old→new helper bytes ... ',
              end='', flush=True)
        preflight(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('1/6 86 aborts (wrong input sha, wrong base, un-honest change maps, '
              'missing m7 file, foreign baseline helper) ... ', end='', flush=True)
        test_case1_aborts(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('2/6 real z-gates/r-gates positive, z1/r1/r3 tampers + corrupted maps, '
              'r2 lint fixtures (wcfg / $(dumpsys / missing stream marker) ... ',
              end='', flush=True)
        test_case2_gates(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('3/6 z2/z3 negative lint matrix (14 z2 rows, 4 z3 rows) + r3 rc drift rows ... ',
              end='', flush=True)
        test_case3_lint(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('4/6 real 86 policy accept/falsify (evaluate_entries, z5 compose_changes, '
              '4 KiB block gate) + SELinux gate falsified end-to-end via the real 86 CLI ... ',
              end='', flush=True)
        test_case4_policy(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('5/6 stamps: write_release_stamps("1.0.5") identity lines + release JSON '
              '(kernel_profile cosmetic debt) ... ', end='', flush=True)
        test_case5_stamps(tmp)
        print('PASS', flush=True)
        print(f'  ({time.time() - started:.1f}s elapsed)', flush=True)

        print('6/6 real 87: entry-map policy rows, 6 premise CLI refusals, and the REAL '
              'pinned pair end-to-end (DEVICE MATCH CONFIRMED, 2138/5/18) ... ',
              end='', flush=True)
        test_case6_87(tmp)
        print('PASS', flush=True)
    print(f'PASS: v1.0.5 F5 cases 1–6 green in {time.time() - started:.1f}s — 86/87/builder/gate '
          'code exercised through their real modules and CLIs '
          '(aborts, gates, tamper/lint falsification, policy, stamps, decisive acceptance)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
