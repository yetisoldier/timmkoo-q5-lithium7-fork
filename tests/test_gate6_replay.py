#!/usr/bin/env python3
"""Regression test for m7 gate 6 (the release `changes` scope gate) of
build/apply_system_defaults.py, in the style of tests/test_delta_wifi_rejoin.py:
a standalone script with plain asserts.

It replays the REAL gate code (run_m7_gates — the identical full-build path a
§5.2 nine-input build executes) against the OFFICIAL v1.0.1 release record
(out/release-v1.0.1/bundle/system-build.json, its `changes` map). The record is
relied on only after its sha256 and output_sha256 are asserted against the
pinned values; when the bundle is absent on another machine the same replay
runs from a literal pin of the record's path set, so the suite still runs
there. A record-vs-pin consistency check keeps the literal from drifting.

Regression provenance: the gate-6 allowlist originally carried the recorder as
`/priv-app/Q5AudioRecorder/…` while the builder installs it at
`/app/Q5AudioRecorder/…` (put() tuple) and the official v1.0.1 record lists
exactly those `/app/…` paths — a replay of gate 6 against the official record
aborted with eight stray paths (Karen's m7 validation report §3). The test
pins three properties of the corrected gate:

  1. the official v1.0.1 record's changes map passes gate 6 (plus the two m7
      paths) — every future nine-input full build can pass gate 6;
  2. a stray path outside the allowlist is still rejected, naming exactly the
      stray;
  3. the allowlist stays closed to the OLD mis-locations (/priv-app/Q5Audio
      Recorder/…) — the correction must not widen the gate.

Needs e2fsprogs (mke2fs/debugfs) on the host; never flashes, never mounts,
never touches a device. The v1.0.1 release image is NOT required.
"""
import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / 'build'
sys.path.insert(0, str(BUILD))
from apply_system_defaults import (  # noqa: E402  (the builder under test)
    M7_INSTALL, ImageEditor, run_m7_gates, sha)

# The pinned v1.0.1 release record. Its full-file sha256 and the recorded
# output_sha256 (the image pin build/84 also enforces) must both match before
# the test relies on the record's contents.
BUNDLE_RECORD = REPO / 'out' / 'release-v1.0.1' / 'bundle' / 'system-build.json'
BUNDLE_RECORD_SHA256 = 'ec8e32b252b15b006c50eb1547ea95ed02aacf3bce7a75ede66a328ed607c9a7'
V101_OUTPUT_SHA256 = 'ffaad0d25827287a52aab79853ef373c20d427d539494cebc47f4c1d5b14bbe8'

# The official v1.0.1 `changes` path set pinned as literals (sorted), derived
# from BUNDLE_RECORD. Digests matter to gate 6 only for the two m7 paths
# (asserted against the build/ sources by gate 1); the recorder family is
# carried with its real v1.0.1 digests as a documentation-grade pin.
V101_RECORD_PATHS = (
    '/app/HTMLViewer',
    '/app/Jelly',
    '/app/OpenCamera',
    '/app/Q5AudioRecorder/Q5AudioRecorder.apk',
    '/app/Q5AudioRecorder/lib/arm/liblame.so',
    '/app/Q5AudioRecorder/lib/arm/liblamejni.so',
    '/app/Q5AudioRecorder/lib/arm/libogg.so',
    '/app/Q5AudioRecorder/lib/arm/libopus.so',
    '/app/Q5AudioRecorder/lib/arm/libopusjni.so',
    '/app/Q5AudioRecorder/lib/arm/libvorbis.so',
    '/app/Q5AudioRecorder/lib/arm/libvorbisjni.so',
    '/app/Q5PlexSignIn/Q5PlexSignIn.apk',
    '/app/webview/webview.apk',
    '/build.prop',
    '/etc/init/mediacodec.rc',
    '/etc/init/q5-wifi-address.rc',
    '/etc/init/rild.rc',
    '/etc/media_codecs.xml',
    '/etc/q5-codec-limits.sh',
    '/etc/q5-release.json',
    '/etc/q5-wifi-address.sh',
    '/etc/q5-wifi-reconnect.sh',
    '/etc/seccomp_policy/mediacodec-seccomp.policy',
    '/framework/framework-res.apk',
    '/framework/org.cyanogenmod.platform.jar',
    '/framework/services.jar',
    '/lib/libMtkOmxVdec.so',
    '/lib/libmhalImageCodec.so',
    '/lib/libmmprofile.so',
    '/lib/libq5.so',
    '/lib/libstagefright.so',
    '/lib/libvcodec_utility.so',
    '/media/bootanimation.zip',
    '/priv-app/CMParts/CMParts.apk',
    '/priv-app/CMSettingsProvider/CMSettingsProvider.apk',
    '/priv-app/Lawnchair/Lawnchair.apk',
    '/priv-app/Q5FMRadio/Q5FMRadio.apk',
    '/priv-app/Q5FMRadio/lib/arm/libfmjni.so',
    '/priv-app/XposedInstaller',
)
V101_RECORDER_SHA256S = {
    '/app/Q5AudioRecorder/Q5AudioRecorder.apk':
        'eba0e28fe6d502c919218912f077407eef952dc39d8df431df31a28683739cc5',
    '/app/Q5AudioRecorder/lib/arm/liblame.so':
        'e2cb845193ccefcf12916cbf955f4c804c8aed401b87a6b41037535a73b82527',
    '/app/Q5AudioRecorder/lib/arm/liblamejni.so':
        '76e85aa3a9042df4f2f43d1f7bc1b0e0dcc5a3ca2af877510d6bf011ded3d811',
    '/app/Q5AudioRecorder/lib/arm/libogg.so':
        'dba40fbbe1b0a5a48b504330c6e08ddb712f8c151cd4f6d0d5434633efcb0271',
    '/app/Q5AudioRecorder/lib/arm/libopus.so':
        '7ab1b1275a4a8a9d5d9efa24b43688da13ac04f4d4ac96d4eb25af415fae3bf0',
    '/app/Q5AudioRecorder/lib/arm/libopusjni.so':
        '70911ba22df95984a18186974bb5cedf99307f9499bb77a357f46998d3c2de24',
    '/app/Q5AudioRecorder/lib/arm/libvorbis.so':
        '01a2cb6d68ffcdf78f12252829fefd19691f83c00d7dc5c282346896f44beda3',
    '/app/Q5AudioRecorder/lib/arm/libvorbisjni.so':
        'f15ae6afadcdab09107427fbd6cecadf12040287d54aa4b8814784e6c7c623c8',
}
DUMMY_SHA = '00' * 32  # gate 6 judges keys, not the values of non-m7 paths


def make_tiny_image(path: Path) -> None:
    """A 32 MiB ext4 filesystem as a stand-in system image host build."""
    subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-b', '1024', str(path), '32768'],
                   check=True, capture_output=True)


def pin_integrity() -> dict | None:
    """Load BUNDLE_RECORD only after asserting the pinned file sha256, the
    recorded output_sha256, and the pinned path set. Returns its `changes`
    map, or None when the bundle is absent (the suite still runs there)."""
    if not BUNDLE_RECORD.is_file():
        return None
    assert sha(BUNDLE_RECORD) == BUNDLE_RECORD_SHA256, \
        f'{BUNDLE_RECORD} changed on disk — refusing to replay against it'
    record = json.loads(BUNDLE_RECORD.read_text())
    assert record['release_version'] == '1.0.1', record['release_version']
    assert record['output_sha256'] == V101_OUTPUT_SHA256, record['output_sha256']
    assert sorted(record['changes']) == list(V101_RECORD_PATHS), \
        'the bundled record path set no longer matches the literal pin in this test'
    for path, digest in V101_RECORDER_SHA256S.items():
        assert record['changes'][path] == digest, \
            f'the recorder pin for {path} no longer matches the bundled record'
    return record['changes']


def fixture_changes() -> dict:
    """The v1.0.1 path set from the literal pin: real digests for the recorder
    family, synthetic digests elsewhere (gate 6 asserts keys; the m7 values
    come from the real put()s and gate 1). Keeps the replay self-contained on
    machines without the out/ bundle."""
    return {path: V101_RECORDER_SHA256S.get(path, DUMMY_SHA)
            for path in V101_RECORD_PATHS}


def replay_gates(tmp: Path, changes_map: dict) -> None:
    """Build a stand-in image carrying the two REAL m7 artifacts, overlay the
    release `changes` map, and run the REAL builder gate code — run_m7_gates,
    the exact function main() calls between the wifi-script installs and the
    ARSC guard in a §5.2 full build. Returns quietly on success; the builder's
    own AssertionError propagates on any gate failure."""
    img = tmp / 'gate6-replay.ext4'
    make_tiny_image(img)
    editor = ImageEditor(img)
    try:
        editor.mkdir('/etc')
        editor.mkdir('/etc/init')
        for name, remote in M7_INSTALL:
            editor.put(BUILD / name, remote)
        # put() must have recorded exactly the two m7 paths: the overlay below
        # is then purely the release record's changes map, and gate 1 still
        # re-asserts the m7 values against the build/ sources.
        assert editor.changes == {remote: sha(BUILD / name)
                                  for name, remote in M7_INSTALL}, editor.changes
        editor.changes.update(changes_map)
        run_m7_gates(editor)
    finally:
        editor._scratch.cleanup()


def stray_list(error: AssertionError) -> list:
    """Extract the exact stray-path list gate 6 aborted with."""
    match = re.search(r'm7 gate 6: path outside the m6-established set: (\[.*\])',
                      str(error))
    assert match, str(error)
    return ast.literal_eval(match.group(1))


def test_official_record_and_fixture_replay(tmp: Path) -> None:
    """Gate 6 accepts the official v1.0.1 changes map (pinned integrity) plus
    the two m7 paths — the exact premise every future §5.2 full build needs."""
    record_changes = pin_integrity()
    if record_changes is not None:
        replay_gates(tmp, dict(record_changes))
        print('official v1.0.1 record replayed: OK; ', end='')
    else:
        print('(v1.0.1 bundle record absent: fixture pin covers this machine); ', end='')
    # The literal-pin fixture replays identically, bundle present or not.
    replay_gates(tmp, fixture_changes())


def test_stray_path_still_rejected(tmp: Path) -> None:
    """A path outside the allowlist aborts gate 6 with exactly that stray
    listed — the allowlist did not become open."""
    # One evil extra file on top of the honest map: gate 6 must name it — and
    # only it — through the real gate code.
    evil = '/system/app/Evil/Evil.apk'
    base = fixture_changes()
    try:
        replay_gates(tmp, {**base, evil: DUMMY_SHA})
        raise SystemExit('gate 6 accepted a stray path outside the m6-established set')
    except AssertionError as error:
        assert stray_list(error) == [evil], str(error)
        assert 'm7 gate 6' in str(error) and evil in str(error), str(error)
    # When the official record is available, the same negative holds on top of
    # the real map.
    record_changes = pin_integrity()
    if record_changes is not None:
        try:
            replay_gates(tmp, {**record_changes, evil: DUMMY_SHA})
            raise SystemExit('gate 6 accepted a stray on the official map')
        except AssertionError as error:
            assert stray_list(error) == [evil], str(error)


def test_old_recorder_locations_rejected(tmp: Path) -> None:
    """The allowlist stays closed: the OLD mis-locations under
    /priv-app/Q5AudioRecorder/ are NOT accepted after the correction — the fix
    moved the two entries, it did not widen the gate to both spellings."""
    stale = ['/priv-app/Q5AudioRecorder/Q5AudioRecorder.apk',
             '/priv-app/Q5AudioRecorder/lib/arm/liblame.so']
    try:
        replay_gates(tmp, {**fixture_changes(), stale[0]: DUMMY_SHA, stale[1]: DUMMY_SHA})
        raise SystemExit('gate 6 accepted the obsolete /priv-app recorder paths')
    except AssertionError as error:
        assert stray_list(error) == sorted(stale), str(error)


def main():
    with tempfile.TemporaryDirectory(prefix='q5-gate6-tests-') as name:
        tmp = Path(name)
        print('1/3 official v1.0.1 release record + literal-pin fixture: gate 6 accepts '
              'the 39-record change set + the m7 paths ... ', end='', flush=True)
        test_official_record_and_fixture_replay(tmp)
        print('PASS')
        print('2/3 stray path outside the allowlist still rejected '
              '(fixture + official record bases) ... ', end='', flush=True)
        test_stray_path_still_rejected(tmp)
        print('PASS')
        print('3/3 obsolete /priv-app/Q5AudioRecorder/... locations rejected '
              '(allowlist stays closed) ... ', end='', flush=True)
        test_old_recorder_locations_rejected(tmp)
        print('PASS')
    print('PASS: gate 6 (m7 scope gate) replays the official v1.0.1 release record '
          'cleanly, rejects strays, and stays closed to the old /priv-app recorder '
          'mis-locations')


if __name__ == '__main__':
    main()
