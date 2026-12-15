#!/usr/bin/env python3
"""ADR-6 regression (v1.0.5 §9 case 10): old-helper failure / new-helper pass
on an oversized, real-shaped `dumpsys wifi` fixture.

Reproduces host-side the December device rejoin failure and its repair:

  * the >= 226000-byte fixture dominates both device observations (176573-byte
    dump, 224226-byte variable) and the 131072-byte MAX_ARG_STRLEN class;
  * a single-argument exec of the fixture MUST fail with errno.E2BIG on this
    host — the device's limit class; loud failure otherwise;
  * the ACTUAL v1.0.4 helper, extracted read-only (debugfs dump) from the
    pinned v1.0.4 bundle system.img and sha-asserted `7b58d47c…` BEFORE it
    runs, fails closed on the fixture when printf is forced through the REAL
    external binary (exported bash function wrapper, device realism, no
    host-builtin reliance): zero enable_network, no re-enabled log line,
    `Argument list too long` on stderr;
  * the ACTUAL §4.3 artifact (`build/q5-wifi-rejoin.sh`, sha-asserted
    `2b781fbde…` at test start — direct actual-script harness) repairs the
    same fixture under BOTH the external and the builtin printf environment,
    with the pinned §3.2 golden command prefix intact and `dumpsys wifi`
    consulted exactly once for the single drifted id;
  * on the legacy small fixture BOTH helpers pass under BOTH environments
    — pinning that the failure is size-gated (why prior host tests missed it);
  * fail-closed negatives on the new artifact under the external-printf
    environment: failing/empty dumpsys, a dump without any
    NetworkSelectionStatus block, and framework PERMANENTLY_DISABLED /
    TEMPORARY_DISABLED each yield zero enables and zero reconnects;
  * bounded-memory structural canary: the shipped body never buffers the
    dump (no `wcfg`, no `$( … dumpsys … )` command substitution) and carries
    exactly one `dumpsys wifi 2>/dev/null | while read -r line` stream line.

Harness pattern reuses tests/test_wifi_rejoin.py (mock PATH commands,
/data/misc/wifi redirected into a temp dir, ['bash', helper] exec, JSON
state). The mock's dumpsys events are persisted to the state file BEFORE any
fixture bytes are streamed: framework_enabled consumes the stream inside
`… | grep -q yes`, whose early exit can close the pipe mid-stream and kill the
mock before a post-stream persistence; see the comment in MOCK.
Fixture SSIDs/BSSIDs are `Net-Fixture-*` / `02:28:`-class
placeholders; nothing real enters the tree; every log line stays count-only.
"""
import errno
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / 'build'

# §2.6 baseline/target pins (hard gates; never adjusted silently).
REJOIN_OLD_SHA = '7b58d47c784b6d66179010405f50264fc2738fdb3b46d27bbd9993b9d2a2590a'
REJOIN_NEW_SHA = '2b781fbde4c01f446cd897e82f8ec43613d3181840a53a3e583cdb76c61ce4c8'
# v1.0.4 bundle system image (out/Q5-Gen7-Lithium7-v1.0.4 and out/m7 hold the
# same byte-true v1.0.4 record per spec §2.6) — the old-helper source image.
SYSTEM_V104_SHA = 'b96b2a6e0c0e650d8ac92979b2c57022fcaff6b1babf2b86badd0acd56fe2725'
OLD_IMAGE_CANDIDATES = (REPO / 'out/Q5-Gen7-Lithium7-v1.0.4/system.img',
                        REPO / 'out/m7/system.img')

LARGE_MIN = 226_000   # > 176573 dump, > 224226 variable, > 131072 MAX_ARG_STRLEN
STOP_CLOCK = 200      # same stop as the m7 'rejoin_once' case

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
p = Path(os.environ['Q5_TEST_STATE']); s = json.loads(p.read_text())
name = Path(sys.argv[0]).name; args = sys.argv[1:]

# Synthetic networks only; per-case SSIDs and ids are fixtures, never real.
NETS = {
    # rejoin_once shape: id 0 drifted [DISABLED], id 1 undrifted.
    'repair':       [('0', 'Net-A', '[DISABLED]'), ('1', 'Net-B', '')],
    # negative shape: the only daemon network is the drifted one (carried from
    # the m7 suite, so eligibility can never fire).
    'drifted_only': [('0', 'Net-A', '[DISABLED]')],
}

def wpa_state(clock, reconnects):
    if s['case'] == 'repair':
        last = reconnects[-1] if reconnects else None
        return 'COMPLETED' if (last is not None and clock >= last + 5) else 'DISCONNECTED'
    return 'DISCONNECTED'           # negatives: the link never completes

# F1b-correction discipline: a mock that persists mid-script records it here,
# so the end-of-script write below can neither overwrite that intermediate
# state with this invocation's stale startup snapshot nor repeat the write.
# (Every mock invocation handles exactly one command, so the flag is per-call.)
persisted = False

if name == 'getprop':
    print('stopped' if s['clock'] >= s['stop_clock'] else 'running')
elif name == 'sleep':
    assert len(args) == 1 and float(args[0]) > 0
    s['clock'] += int(float(args[0])); s['ticks'] += 1
elif name == 'date':
    assert args == ['+%s']
    print(s['clock'])
elif name == 'log':
    s['logs'].append(' '.join(args))
elif name == 'dumpsys':
    assert args == ['wifi']; s['cmds'].append('dumpsys wifi')
    if s['dump_fail']:
        p.write_text(json.dumps(s)); raise SystemExit(1)
    # F1b correction — state FIRST, bytes SECOND. framework_enabled consumes
    # the stream inside `… | grep -q yes`; when grep matches and the while
    # loop breaks, the read end can close while this writer is still inside
    # its buffered write of the sizable fixture. Depending on scheduling that
    # write either returns a partial count with the tail silently dropped
    # (confirmed by strace: one blocked write resumed as 65536 of 226073) or
    # dies inside the buffered-write retry (BrokenPipeError). In the latter
    # form the mock dies before the end-of-script persistence, and an in-
    # memory `cmds` update no later mock can see (each one re-reads the file)
    # — the observed flake lost exactly the golden (dumpsys, wifi) entry.
    # Persisting before the first stdout byte leaves no window at all.
    p.write_text(json.dumps(s)); persisted = True
    try:
        # The case's dumpsys bytes, streamed to the helper's stdout: the helper
        # either buffers them (v1.0.4 → the measured failure) or streams them
        # (v1.0.5 → pass). Bytes: no text-mode mangling at any size.
        sys.stdout.buffer.write(Path(os.environ['Q5_TEST_DUMPFILE']).read_bytes())
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        # The helper's verdict already came from the bytes it read; the state
        # above is durable. Exit without touching stdout again: the deferred
        # interpreter-exit flush would only repeat the same EPIPE.
        os._exit(0)
elif name == 'wpa_cli':
    assert args[:2] == ['-i', 'wlan0']; args = args[2:]; cmd, rest = args[0], args[1:]
    s['cmds'].append('wpa_cli ' + ' '.join([cmd] + rest))
    # V1: anything outside the helper's contract must fail the run loudly.
    # State is persisted first so the end-of-case verb audit always sees it.
    if cmd not in ('status', 'wps_get_status', 'list_networks', 'get_network',
                   'enable_network', 'reconnect', 'scan_results'):
        p.write_text(json.dumps(s))
        raise AssertionError('Disallowed control command: ' + cmd)
    if cmd == 'status':
        print('wpa_state=' + wpa_state(s['clock'], s['reconnects']))
        print('Freq=2437')
    elif cmd == 'wps_get_status':
        print('PBC Status: Disabled')
    elif cmd == 'list_networks':
        rows = NETS[s['case']]
        out = ['network id\tssid\tbssid\tflags']
        for nid, ssid, default in rows:
            out.append('\t'.join((nid, ssid, 'any', s['flags'].get(nid, default))))
        print('\n'.join(out))
    elif cmd == 'get_network':
        nid, field = rest[0], rest[1]
        assert field in ('key_mgmt', 'scan_ssid'), field
        if field == 'key_mgmt':
            print('WPA-PSK')
        else:
            print('0')
    elif cmd == 'enable_network':
        assert rest[0] in [r[0] for r in NETS.get(s['case'], [])], rest
        s['enables'].append(rest[0])
        s['flags'][rest[0]] = ''          # daemon side disable flag cleared
        print('OK')
    elif cmd == 'scan_results':
        print('bssid / frequency / signal level / flags / ssid')
        print('\t'.join(('02:81:41:5d:0e:12', '2437', '-45',
                         '[WPA2-PSK-CCMP][ESS]', 'Net-A')))
    elif cmd == 'reconnect':
        s['reconnects'].append(s['clock'])
        print('OK')
else:
    raise AssertionError(name)
if not persisted:
    p.write_text(json.dumps(s))
'''

# Device realism: on the Q5, printf resolves to the EXTERNAL /system/bin/printf,
# so every printf performs a real execve whose arguments cross the kernel's
# per-argument limit. The wrapper forces that exact behavior on the host: the
# exported function takes precedence over bash's builtin. NOT a reliance on
# host builtins — the opposite: it removes them for printf.
WRAPPER = r'''#!/bin/bash
printf() { /usr/bin/printf "$@"; }
export -f printf
exec bash "$@"
'''

GOLDEN_PREFIX = [('wpa_cli', 'status'), ('wpa_cli', 'wps_get_status'),
                 ('wpa_cli', 'list_networks'), ('dumpsys', 'wifi'),
                 ('wpa_cli', 'enable_network 0'),
                 ('wpa_cli', 'list_networks'),
                 ('wpa_cli', 'get_network 0 key_mgmt'),
                 ('wpa_cli', 'get_network 1 key_mgmt'),
                 ('wpa_cli', 'scan_results'),
                 ('wpa_cli', 'get_network 0 scan_ssid'),
                 ('wpa_cli', 'reconnect')]

ALLOWED_WPA_VERBS = frozenset(('status', 'wps_get_status', 'list_networks',
                               'get_network', 'enable_network', 'reconnect',
                               'scan_results'))

LOG_SECRETS = ('Net-A', 'Net-B', 'Net-Fixture', '02:81:41', '02:28:')

# Inert fixture parts. Header and filler must never carry the parser marker
# strings (asserted at build time below); filler is history/journal-shaped.
HEADER_LINES = ('WifiService dump (wifi)\n'
                'mWifiEnabled=true\n'
                'mLatestScoreReport:\n')
FILLER_LINES = (
    '  [11:56:13.123456] WifiScoreReport: score=60 rssi=-45 pktCnt=123 speed=78',
    ' ScoreUpdate: networkId=0 freq=2437 score=60 speed=78',
    '  ConnectivityReport: state=VALIDATED score=60',
    '  L2Metrics: beaconCnt=10 rssi=-45 pktCnt=123',
)


def configure_networks_block(statuses, bssids):
    entries = ['Configured networks']
    for nid, status in statuses:
        entries.append('* ID: %s SSID: "Net-Fixture-%s" Provider: none BSSID: %s'
                       ' FQDN: null REALM: null' % (nid, nid, bssids[nid]))
        entries.append(' NetworkSelectionStatus NETWORK_SELECTION_' + status)
        entries.append(' creatorUid=1000 hasEverConnected=true')
    return '\n'.join(entries) + '\n'


def build_large_dump(statuses, bssids):
    """Real-shaped oversized dump: state header, the `Configured networks`
    block, then inert history/journal filler until the total is >= LARGE_MIN.
    Deliberate synthetic fixtures only; nothing real enters the tree."""
    text = HEADER_LINES + configure_networks_block(statuses, bssids)
    index = 0
    while len(text) < LARGE_MIN:
        text += FILLER_LINES[index % len(FILLER_LINES)] + '\n'
        index += 1
    # The marker strings exist ONLY inside the configured-networks block.
    for forbidden in ('ID: ', ' SSID: ', 'NetworkSelectionStatus',
                      'NETWORK_SELECTION_'):
        for line in HEADER_LINES.splitlines() + list(FILLER_LINES):
            assert forbidden not in line, (forbidden, line)
    assert len(text) >= LARGE_MIN, len(text)
    ids = text.count('* ID: ')
    statuses_count = text.count('NetworkSelectionStatus NETWORK_SELECTION_')
    assert ids == len(statuses) == statuses_count, (ids, statuses_count)
    return text


def build_small_dump():
    """The legacy small `Configured networks` fixture shape, carried verbatim
    from tests/test_wifi_rejoin.py (rejoin_once: both ids ENABLED, the legacy
    '- DSBLE' line for id 0)."""
    lines = ['Configured networks']
    for nid, status, legacy in (('0', 'ENABLED', True), ('1', 'ENABLED', False)):
        lines.append('* ID: ' + nid + ' SSID: "Net-Fixture-' + nid
                     + '" Provider: none BSSID: any FQDN: null REALM: null')
        if legacy:
            lines.append('- DSBLE')
        lines.append(' NetworkSelectionStatus NETWORK_SELECTION_' + status)
        lines.append(' creatorUid=1000')
    return '\n'.join(lines) + '\n'


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract_old_helper():
    """The v1.0.4 helper bytes, read-only extracted from the pinned v1.0.4
    bundle image. Returns the extracted path, or None when no bundle image
    exists on this machine (loud SKIP for the old-failure half)."""
    present = [path for path in OLD_IMAGE_CANDIDATES if path.is_file()]
    if not present:
        print('SKIP(old-failure half): no pinned v1.0.4 bundle image found at any of '
              + ', '.join(str(path) for path in OLD_IMAGE_CANDIDATES)
              + ' — this SKIP is a G7 release-gate failure on the build machine;'
                ' every remaining gate still runs')
        return None
    # Identity-check the image itself BEFORE trusting anything from it; a
    # present-but-unidentified image is never used (never adjust the pin).
    image = None
    for candidate in present:
        digest = sha256_file(candidate)
        assert digest == SYSTEM_V104_SHA, \
            'unexpected v1.0.4 image digest %s for %s (expected %s)' % (
                digest, candidate, SYSTEM_V104_SHA)
        image = candidate
        break
    extracted = image.parent / ('.q5-wifi-rejoin-v104-extract-%d.tmp' % os.getpid())
    subprocess.run(['debugfs', '-R', 'dump /etc/q5-wifi-rejoin.sh %s' % extracted,
                    str(image)], check=True, capture_output=True)
    digest = sha256_file(extracted)
    # Pin the bytes BEFORE they ever run.
    assert digest == REJOIN_OLD_SHA, \
        'extracted v1.0.4 helper digest %s != baseline pin %s' % (digest, REJOIN_OLD_SHA)
    return extracted


def prepare_helper(raw, tmp, name):
    """Materialize a helper with the /data/misc/wifi constants redirected into
    the temp dir (m7-suite harness pattern); the tracked source bytes are
    never touched."""
    assert '/data/misc/wifi/' in raw
    helper = raw.replace('/data/misc/wifi/', str(tmp) + '/')
    assert '/data/misc/wifi' not in helper
    path = tmp / name
    path.write_text(helper)
    return path


def run_helper(tmp, helper_path, label, dump_path, external):
    env = dict(os.environ,
               PATH=str(tmp / 'mock-bin') + ':' + os.environ['PATH'],
               Q5_TEST_STATE=str(tmp / ('state-%s.json' % label)),
               Q5_TEST_DUMPFILE=str(dump_path))
    command = (['bash', str(tmp / 'wrapped-bash.sh'), str(helper_path)]
               if external else ['bash', str(helper_path)])
    proc = subprocess.run(command, env=env, timeout=120, capture_output=True,
                          text=True, check=False)
    recorded = json.loads((tmp / ('state-%s.json' % label)).read_text())
    return proc, recorded


def shared_run_asserts(recorded, proc):
    assert proc.returncode == 0, (recorded['label'], proc.returncode, proc.stderr)
    # V1 verb audit — only contract verbs were ever issued.
    verbs = {entry.split()[1] for entry in recorded['cmds']
             if entry.startswith('wpa_cli ')}
    assert verbs <= ALLOWED_WPA_VERBS, \
        (recorded['label'], verbs - ALLOWED_WPA_VERBS)
    # Count-only logging: no SSID or BSSID fixture may reach a log line.
    logged = ' '.join(recorded['logs'])
    for secret in LOG_SECRETS:
        assert secret not in logged, (recorded['label'], secret)


def prefix_of(cmds, length):
    got = []
    for entry in cmds[:length]:
        if entry == 'dumpsys wifi':
            got.append(('dumpsys', 'wifi'))
        else:
            got.append(('wpa_cli', entry.split(' ', 1)[1]))
    return got


def main():
    # ---- artifact identity (direct actual-script harness) -----------------
    shipped = BUILD / 'q5-wifi-rejoin.sh'
    shipped_bytes = shipped.read_bytes()
    shipped_sha = hashlib.sha256(shipped_bytes).hexdigest()
    assert shipped_sha == REJOIN_NEW_SHA, shipped_sha
    assert len(shipped_bytes) == 8528, len(shipped_bytes)
    assert shipped_bytes.startswith(b'#!/system/bin/sh\n')
    subprocess.run(['bash', '-n', str(shipped)], check=True)

    # ---- bounded-memory structural canary on the shipped bytes -----------
    body = '\n'.join(line for line in shipped_bytes.decode().splitlines()
                     if not line.lstrip().startswith('#'))
    assert not re.search(r'\bwcfg\b', body, re.I), 'whole-dump variable returned'
    assert not re.search(r'\$\(\s*dumpsys', body, re.I), 'dumpsys command substitution'
    assert not re.search(r'`[^`]*dumpsys', body, re.I), 'backtick dumpsys substitution'
    assert body.count('dumpsys wifi 2>/dev/null | while read -r line') == 1

    # ---- mechanism proof prerequisites ------------------------------------
    external_printf = Path('/usr/bin/printf')
    assert external_printf.is_file(), 'the externalization canary needs /usr/bin/printf'

    # ---- fixtures ----------------------------------------------------------
    large_repair = build_large_dump(
        statuses=(('0', 'ENABLED'), ('1', 'ENABLED')),
        bssids={'0': '02:28:aa:5f:cd:01', '1': '02:28:aa:5f:cd:02'})
    large_permanent = build_large_dump(
        statuses=(('0', 'PERMANENTLY_DISABLED'), ('1', 'ENABLED')),
        bssids={'0': '02:28:aa:5f:cd:01', '1': '02:28:aa:5f:cd:02'})
    large_temporary = build_large_dump(
        statuses=(('0', 'TEMPORARY_DISABLED'), ('1', 'ENABLED')),
        bssids={'0': '02:28:aa:5f:cd:01', '1': '02:28:aa:5f:cd:02'})
    assert 'NETWORK_SELECTION_PERMANENTLY_DISABLED' in large_permanent
    assert 'NETWORK_SELECTION_TEMPORARY_DISABLED' in large_temporary
    assert large_permanent.count('NETWORK_SELECTION_ENABLED') == 1
    assert large_temporary.count('NETWORK_SELECTION_ENABLED') == 1
    for oversized in (large_repair, large_permanent, large_temporary):
        assert len(oversized) >= LARGE_MIN, len(oversized)
    small_repair = build_small_dump()

    old_helper_path = extract_old_helper()
    old_helper_raw = old_helper_path.read_text() if old_helper_path else None

    report = []
    with tempfile.TemporaryDirectory(prefix='q5-wifi-rejoin-large-') as tmpdir:
        tmp = Path(tmpdir)
        mock_dir = tmp / 'mock-bin'
        mock_dir.mkdir()
        for command in ('getprop', 'sleep', 'date', 'log', 'dumpsys', 'wpa_cli'):
            target = mock_dir / command
            target.write_text(MOCK)
            target.chmod(0o755)
        wrapper = tmp / 'wrapped-bash.sh'
        wrapper.write_text(WRAPPER)
        wrapper.chmod(0o755)

        new_helper = prepare_helper(shipped_bytes.decode(), tmp, 'new-rejoin.sh')
        old_helper = (prepare_helper(old_helper_raw, tmp, 'old-rejoin.sh')
                      if old_helper_raw else None)

        dumps = {'large': large_repair, 'small': small_repair,
                 'large_permanent': large_permanent,
                 'large_temporary': large_temporary,
                 'missing_block': 'Configured networks\n No blocks for this case.\n'}
        dump_files = {}
        for name, text in dumps.items():
            path = tmp / ('dump-%s.txt' % name)
            path.write_text(text)
            dump_files[name] = path

        def fresh(label, nets, dump_fail):
            (tmp / 'q5-wifi-rejoin.off').unlink(missing_ok=True)
            (tmp / 'q5-wifi-rejoin.state').unlink(missing_ok=True)
            (tmp / ('state-%s.json' % label)).write_text(json.dumps({
                'case': nets, 'clock': 0, 'ticks': 0, 'cmds': [], 'logs': [],
                'enables': [], 'reconnects': [], 'flags': {},
                'stop_clock': STOP_CLOCK, 'dump_fail': dump_fail,
                'label': label}))

        def repair_case(which, external, dump):
            label = 'repair-%s-%s-%s' % (which, dump, 'ext' if external else 'int')
            fresh(label, 'repair', False)
            helper = new_helper if which == 'new' else old_helper
            proc, recorded = run_helper(tmp, helper, label, dump_files[dump],
                                        external)
            shared_run_asserts(recorded, proc)
            assert recorded['reconnects'] == [75], (label, recorded['reconnects'])
            assert recorded['enables'] == ['0'], (label, recorded['enables'])
            assert prefix_of(recorded['cmds'], len(GOLDEN_PREFIX)) == GOLDEN_PREFIX, \
                (label, prefix_of(recorded['cmds'], len(GOLDEN_PREFIX)))
            assert all(entry == 'wpa_cli status'
                       for entry in recorded['cmds'][11:]), (label, recorded['cmds'])
            assert recorded['cmds'].count('dumpsys wifi') == 1, (label, recorded['cmds'])
            assert any('re-enabled 1 framework-enabled network(s)' in entry
                       for entry in recorded['logs']), (label, recorded['logs'])
            assert 'wpa_cli get_network 1 scan_ssid' not in recorded['cmds'], label
            assert recorded['ticks'] <= 150, (label, recorded['ticks'])
            report.append('%s: orders=[75] enables=[0] dumpsys=1' % label)

        # ---- external-printf canary (the wrapping must actually be live) ---
        typed = subprocess.run(['bash', str(wrapper), '-c', 'type -t printf'],
                               capture_output=True, text=True)
        assert typed.stdout.strip() == 'function', typed.stdout
        # The probe buffers the fixture into a shell variable first (like the
        # v1.0.4 helper) and only then replays it: with the externalized
        # printf the second step crosses the per-argument limit and dies, in
        # the exact device manner. The outer exec args stay tiny, so this is
        # an in-shell behavior check, not a spawn failure.
        probe = subprocess.run(
            ['bash', str(wrapper), '-c',
             'buffer=$(cat "$1"); printf \'%s\\n\' "$buffer" > /dev/null',
             'probe', str(dump_files['large'])],
            capture_output=True, text=True)
        assert probe.returncode != 0, 'external-printf canary unexpectedly succeeded'
        assert 'Argument list too long' in probe.stderr, probe.stderr

        # ---- mechanism proof: single-arg exec of the fixture dies E2BIG ---
        try:
            subprocess.run([str(external_printf), '%s\\n', large_repair],
                           capture_output=True)
            raise AssertionError('E2BIG not raised: this host does not model the '
                                 'device per-argument limit (MAX_ARG_STRLEN class); '
                                 'the test can no longer reproduce it')
        except OSError as exc:
            assert exc.errno == errno.E2BIG, (exc.errno, exc.strerror)

        # ---- new-script pass on the oversized fixture, BOTH printf envs ----
        repair_case('new', external=True, dump='large')
        repair_case('new', external=False, dump='large')

        # ---- small-dump control: both helpers, BOTH printf envs ------------
        repair_case('new', external=True, dump='small')
        repair_case('new', external=False, dump='small')
        if old_helper is not None:
            repair_case('old', external=True, dump='small')
            repair_case('old', external=False, dump='small')

            # ---- old-script failure on the oversized fixture ---------------
            label = 'fail-old-large-ext'
            fresh(label, 'repair', False)
            proc, recorded = run_helper(tmp, old_helper, label,
                                        dump_files['large'], True)
            shared_run_asserts(recorded, proc)
            assert prefix_of(recorded['cmds'], 4) == GOLDEN_PREFIX[:4], \
                (label, recorded['cmds'][:4])
            assert recorded['enables'] == [], (label, recorded['enables'])
            assert recorded['reconnects'] == [], (label, recorded['reconnects'])
            assert not any('re-enabled' in entry for entry in recorded['logs']), \
                (label, recorded['logs'])
            assert recorded['cmds'].count('dumpsys wifi') >= 1, label
            assert len(recorded['cmds']) >= 4, label          # reached the snapshot
            assert 'Argument list too long' in proc.stderr, \
                (label, 'missing external-printf failure on stderr', proc.stderr)
            report.append(label + ': old helper fails closed; stderr carries the '
                                 'device error; zero enables, zero reconnects')

        # ---- fail-closed negatives on the NEW artifact (external env) ------
        negatives = (
            ('neg-dumpsys-fail', 'drifted_only', 'small', True),
            ('neg-missing-block', 'drifted_only', 'missing_block', False),
            ('neg-framework-permanent', 'drifted_only', 'large_permanent', False),
            ('neg-framework-temporary', 'drifted_only', 'large_temporary', False),
        )
        for label, nets, dump, fail in negatives:
            fresh(label, nets, fail)
            proc, recorded = run_helper(tmp, new_helper, label, dump_files[dump],
                                        True)
            shared_run_asserts(recorded, proc)
            assert recorded['enables'] == [], (label, recorded['enables'])
            assert recorded['reconnects'] == [], (label, recorded['reconnects'])
            assert 'dumpsys wifi' in recorded['cmds'], label   # consulted, fail closed
            assert 'wpa_cli scan_results' not in recorded['cmds'], label
            assert 'wpa_cli enable_network' not in ' '.join(recorded['cmds']), label
            report.append(label + ': zero enables, zero reconnects, fail closed')

    for line in report:
        print('case-10 run: %s' % line)
    fixture_note = ('repair fixture %d bytes' % len(large_repair.encode()))
    print('PASS: case-10 ADR-6 regression — %s, E2BIG mechanism proven on this '
          'host, external-printf wrapping live (type + probe), old v1.0.4 helper '
          '(%s) failing closed under the oversized fixture with the device error '
          'on stderr, new §4.3 helper repairing it under BOTH printf environments '
          'with the golden §3.2 prefix and one dumpsys per drifted id, both '
          'helpers passing the small control, fail-closed negatives green '
          '(empty dumpsys / missing block / PERMANENTLY-/TEMPORARY_DISABLED), '
          'structural no-buffer canary, verb audit and count-only logs clean'
          % (fixture_note,
             'extracted from the pinned bundle image and RAN' if old_helper_path
             else 'SKIP — no v1.0.4 bundle image found on this machine'))


if __name__ == '__main__':
    main()
