#!/usr/bin/env python3
"""Run the real m7 rejoin helper with deterministic control-socket replies.

Covers bob-m7-wifi-reconnect-spec.md §3.2 in order: state gates, WPS guard,
drift repair restricted to framework-enabled networks, eligibility, the
in-range gate, the rolling window bounds (1 per 60 s, 3 per 240 s, the
600 s back-off after 3 non-completing orders), the kill switch, the
75 s startup deference window, and the init file's shape. The harness
rejects every wpa_cli verb outside the helper's contract, so any
credential-mutating command fails the run (spec V1). The daemon-side
network flags and wpa_state transition like a real supplicant; the clock
only advances via mocked `sleep`, which keeps every decision deterministic.
"""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

MOCK = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
p = Path(os.environ['Q5_TEST_STATE']); s = json.loads(p.read_text())
name = Path(sys.argv[0]).name; args = sys.argv[1:]

# Synthetic networks only; per-case SSIDs and ids are fixtures, never real.
NETS = {
    'rejoin_once':      [('0', 'Net-A', '[DISABLED]'), ('1', 'Net-B', '')],
    'framework_permanent': [('0', 'Net-A', '[DISABLED]')],
    'framework_temporary': [('0', 'Net-A', '[DISABLED]')],
    'dumpsys_fail':     [('0', 'Net-A', '[DISABLED]')],
    'parse_missing':    [('0', 'Net-A', '[DISABLED]')],
    'temp_excluded':    [('0', 'Net-A', '[DISABLED]'), ('1', 'Net-B', ''),
                         ('2', 'Net-C', '[TEMP-DISABLED]')],
    'enterprise':       [('0', 'Net-A', '')],
    'wps_auth':         [('0', 'Net-A', '')],
    'out_of_range':     [('0', 'Net-A', '')],
    'hidden':           [('0', 'Net-A', '')],
    'empty_cache':      [('0', 'Net-A', '')],
    'bounds':           [('0', 'Net-A', '')],
    'rejoin_twice':     [('0', 'Net-A', '')],
    'connected':        [('0', 'Net-A', '')],
    'wps_active':       [('0', 'Net-A', '')],
    'kill_switch':      [('0', 'Net-A', '')],
    'down_at_start':    [],
}

def wpa_state(case, clock, reconnects):
    last = reconnects[-1] if reconnects else None
    if case == 'connected':
        return 'COMPLETED'
    if case == 'rejoin_twice':
        if not reconnects:
            return 'DISCONNECTED'
        if len(reconnects) == 1 and clock >= 200:
            return 'DISCONNECTED'   # link lost again; supplicant scans
        return 'COMPLETED' if (last is not None and clock >= last + 5) else 'DISCONNECTED'
    if case in ('rejoin_once', 'temp_excluded', 'hidden', 'empty_cache'):
        return 'COMPLETED' if (last is not None and clock >= last + 5) else 'DISCONNECTED'
    return 'DISCONNECTED'           # auth keeps failing / never ordered one

def dumpsys_block(case, clock):
    blocks = {
        'rejoin_once': [('0', 'ENABLED', True), ('1', 'ENABLED', False)],
        'temp_excluded': [('0', 'ENABLED', True), ('1', 'ENABLED', False),
                          ('2', 'ENABLED', False)],
        'framework_permanent': [('0', 'PERMANENTLY_DISABLED', True)],
        'framework_temporary': [('0', 'TEMPORARY_DISABLED', True)],
    }
    if case not in blocks:
        return 'Configured networks\n No blocks for this case.\n'
    out = ['Configured networks']
    for nid, status, legacy in blocks[case]:
        out.append('* ID: ' + nid + ' SSID: "Net-Fixture-' + nid +
                   '" Provider: none BSSID: any FQDN: null REALM: null')
        if legacy:
            out.append('- DSBLE')
        out.append(' NetworkSelectionStatus NETWORK_SELECTION_' + status)
        out.append(' creatorUid=1000')
    return '\n'.join(out) + '\n'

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
    if s['case'] == 'dumpsys_fail':
        p.write_text(json.dumps(s)); raise SystemExit(1)
    print(dumpsys_block(s['case'], s['clock']), end='')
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
        print('wpa_state=' + wpa_state(s['case'], s['clock'], s['reconnects']))
        print('Freq=2437')
    elif cmd == 'wps_get_status':
        print('PBC Status: ' + ('Active' if s['case'] == 'wps_active' else 'Disabled'))
    elif cmd == 'list_networks':
        rows = NETS[s['case']]
        out = ['network id\tssid\tbssid\tflags']
        for nid, ssid, default in rows:
            out.append('\t'.join((nid, ssid, 'any', s['flags'].get(nid, default))))
        print('\n'.join(out))
    elif cmd == 'get_network':
        nid, field = rest[0], rest[1]
        assert field in ('key_mgmt', 'scan_ssid'), field
        if s['case'] == 'enterprise':
            print('RSN-EAP(IEEE8021X)' if field == 'key_mgmt' else '0')
        elif s['case'] == 'wps_auth':
            print('WPS' if field == 'key_mgmt' else '0')
        elif field == 'key_mgmt':
            print('WPA-PSK')
        else:
            print('1' if s['case'] == 'hidden' else '0')
    elif cmd == 'enable_network':
        assert rest[0] in [r[0] for r in NETS.get(s['case'], [])], rest
        s['enables'].append(rest[0])
        s['flags'][rest[0]] = ''          # daemon side disable flag cleared
        print('OK')
    elif cmd == 'scan_results':
        if s['case'] == 'empty_cache':
            pass                          # completely empty BSS cache
        elif s['case'] in ('out_of_range', 'hidden'):
            print('bssid / frequency / signal level / flags / ssid')
            print('\t'.join(('02:81:41:5d:0e:11', '2437', '-50',
                             '[WPA2-PSK-CCMP][ESS]', 'Other-Net')))
        else:
            print('bssid / frequency / signal level / flags / ssid')
            print('\t'.join(('02:81:41:5d:0e:12', '2437', '-45',
                             '[WPA2-PSK-CCMP][ESS]', 'Net-A')))
    elif cmd == 'reconnect':
        s['reconnects'].append(s['clock'])
        print('OK')
else:
    raise AssertionError(name)
p.write_text(json.dumps(s))
'''

EXPECTED = {
    # case: (stop_clock, reconnects, enables)
    'rejoin_once': (200, [75], ['0']),
    'temp_excluded': (200, [75], ['0']),
    'hidden': (200, [75], []),
    'empty_cache': (200, [75], []),
    'out_of_range': (200, [], []),
    'framework_permanent': (200, [], []),
    'framework_temporary': (200, [], []),
    'dumpsys_fail': (200, [], []),
    'parse_missing': (200, [], []),
    'enterprise': (200, [], []),
    'wps_auth': (200, [], []),
    'wps_active': (200, [], []),
    'connected': (300, [], []),
    'bounds': (900, [75, 145, 215, 845], []),
    'rejoin_twice': (260, [75, 201], []),
    'kill_switch': (200, [], []),
    'down_at_start': (0, [], []),
}

# V1: the helper's full contract surface. Anything else (save_config,
# select_network, set_network, disable_network, remove_network, sta_autoconnect,
# reassociate, ...) must never appear in the recorded command stream.
ALLOWED_WPA_VERBS = frozenset(('status', 'wps_get_status', 'list_networks',
                               'get_network', 'enable_network', 'reconnect',
                               'scan_results'))


def main():
    repo = Path(__file__).resolve().parents[1]
    script = repo / 'build/q5-wifi-rejoin.sh'
    raw = script.read_text()
    init = script.with_name('q5-wifi-rejoin.rc').read_text()

    # Init file: names, service class and property triggers (task item 5).
    services = re.findall(r'^service (\S+) ', init, re.M)
    assert services == ['q5-wifi-rejoin'], services
    assert init.count('service q5-wifi-rejoin /system/bin/sh /system/etc/q5-wifi-rejoin.sh') == 1
    for directive in ('class main', 'user root', 'group root system wifi',
                      'seclabel u:r:su:s0', 'disabled', 'oneshot'):
        assert init.count(directive) == 1, directive
    triggers = ['on property:init.svc.p2p_supplicant=running',
                'on property:init.svc.wpa_supplicant=running',
                'on property:init.svc.p2p_supplicant=stopped',
                'on property:init.svc.wpa_supplicant=stopped']
    for trigger in triggers:
        assert init.count(trigger) == 1, trigger
    assert all(s in services for s in re.findall(r'^\s+(?:start|stop) (\S+)', init, re.M))
    assert not re.search(r'\brestart\b', init), 'restart directive in init file'

    # The "never" list lives in the script header comment; the verbatim artifact
    # must carry it (spec §4.1: comment block is part of the artifact).
    for line in ('# Q5 Wi-Fi rejoin helper (m7 / v1.0.4)',
                 'never issues save_config/select_network/set_network/disable_network/',
                 'remove_network; never touches STA_AUTOCONNECT; never holds a wakelock;',
                 'at most 1 reconnect per 60 s, 3 per rolling 240 s, plus 600 s backoff after'):
        assert line in raw, line

    results = []
    with tempfile.TemporaryDirectory(prefix='q5-wifi-rejoin-') as tmpdir:
        tmp = Path(tmpdir)
        for command in ['getprop', 'sleep', 'date', 'log', 'dumpsys', 'wpa_cli']:
            target = tmp / command
            target.write_text(MOCK)
            target.chmod(0o755)
        # The state/off files live under /data/misc/wifi on the device; point the
        # constants at the temp dir so the harness stays host-only. Fail loudly if
        # the constants change shape.
        for constant in ('/data/misc/wifi/q5-wifi-rejoin.off',
                         '/data/misc/wifi/q5-wifi-rejoin.state'):
            assert constant in raw, constant
        helper = raw.replace('/data/misc/wifi/', str(tmp) + '/')
        assert '/data/misc/wifi' not in helper
        helper_path = tmp / 'q5-wifi-rejoin.sh'
        helper_path.write_text(helper)
        for case, (stop_clock, want_orders, want_enables) in EXPECTED.items():
            (tmp / 'q5-wifi-rejoin.off').unlink(missing_ok=True)
            (tmp / 'q5-wifi-rejoin.state').unlink(missing_ok=True)
            if case == 'kill_switch':
                (tmp / 'q5-wifi-rejoin.off').write_text('')
            state = tmp / 'state.json'
            state.write_text(json.dumps({
                'case': case, 'clock': 0, 'ticks': 0, 'cmds': [], 'logs': [],
                'enables': [], 'reconnects': [], 'flags': {}, 'stop_clock': stop_clock}))
            env = dict(os.environ, PATH=str(tmp) + ':' + os.environ['PATH'],
                       Q5_TEST_STATE=str(state))
            proc = subprocess.run(['bash', str(helper_path)], env=env,
                                  timeout=120, check=False)
            assert proc.returncode == 0, (case, proc.returncode)
            result = json.loads(state.read_text())
            orders, enables = result['reconnects'], result['enables']
            assert orders == want_orders, (case, orders)
            assert enables == want_enables, (case, enables)

            # Per-tick decision procedure of §3.2, in order, on the golden case:
            # status, WPS guard, enumerate, dumpsys once, enable, re-enumerate,
            # eligibility (key_mgmt), in-range (scan_results + scan_ssid), order.
            if case == 'rejoin_once':
                prefix = [('wpa_cli', 'status'), ('wpa_cli', 'wps_get_status'),
                          ('wpa_cli', 'list_networks'), ('dumpsys', 'wifi'),
                          ('wpa_cli', 'enable_network 0'),
                          ('wpa_cli', 'list_networks'),
                          ('wpa_cli', 'get_network 0 key_mgmt'),
                          ('wpa_cli', 'get_network 1 key_mgmt'),
                          ('wpa_cli', 'scan_results'),
                          ('wpa_cli', 'get_network 0 scan_ssid'),
                          ('wpa_cli', 'reconnect')]
                got = []
                for entry in result['cmds'][:11]:
                    if entry == 'dumpsys wifi':
                        got.append(('dumpsys', 'wifi'))
                    else:
                        got.append(('wpa_cli', entry.split(' ', 1)[1]))
                assert got == prefix, (case, got)
                assert all(entry == 'wpa_cli status'
                           for entry in result['cmds'][11:]), (case, result['cmds'][11:])
                assert 'wpa_cli get_network 1 scan_ssid' not in result['cmds'], case
                assert any('re-enabled 1 framework-enabled network(s)' in entry
                           for entry in result['logs']), result['logs']

            if case in ('framework_permanent', 'framework_temporary', 'dumpsys_fail',
                        'parse_missing'):
                assert 'dumpsys wifi' in result['cmds'], case        # consulted, fail closed
                assert 'wpa_cli scan_results' not in result['cmds'], case
            if case == 'temp_excluded':
                assert 'wpa_cli get_network 2' not in ' '.join(result['cmds']), case
            if case in ('enterprise', 'wps_auth'):
                assert 'wpa_cli get_network 0 key_mgmt' in result['cmds'], case
                assert 'wpa_cli scan_results' not in result['cmds'], case
            if case == 'out_of_range':
                assert 'wpa_cli list_networks' in result['cmds'], case
                assert 'wpa_cli scan_results' in result['cmds'], case
            if case == 'hidden':
                assert 'wpa_cli get_network 0 scan_ssid' in result['cmds'], case
            if case == 'wps_active':
                assert 'wpa_cli wps_get_status' in result['cmds'], case
                assert 'wpa_cli list_networks' not in result['cmds'], case
            if case == 'connected':
                assert result['cmds'] and all(c == 'wpa_cli status' for c in result['cmds']), case
            if case == 'wps_active' or case == 'kill_switch':
                assert 'wpa_cli list_networks' not in result['cmds'], case
            if case == 'down_at_start':
                assert result['cmds'] == [] and result['ticks'] == 0, case
            if case == 'kill_switch':
                assert 'kill-switch present; exiting' in ' '.join(result['logs']), case
            # scan_results is only reachable past the drift/eligibility gates.
            reach_scan = ('wpa_cli scan_results' in result['cmds'])
            assert reach_scan == (case in ('empty_cache', 'out_of_range', 'hidden',
                                           'rejoin_once', 'temp_excluded', 'bounds',
                                           'rejoin_twice')), (case, reach_scan)

            # Rolling-window bounds: gaps >= 60 s; <= 3 orders in any 240 s window;
            # >= 600 s back-off after the 3rd non-completing order.
            for a, b in zip(orders, orders[1:]):
                assert b - a >= 60, (case, 'min_gap', a, b)
            for index in range(len(orders)):
                window = [t for t in orders if orders[index] <= t < orders[index] + 240]
                assert len(window) <= 3, (case, 'win_max', window)
            if case == 'bounds':
                assert orders == [75, 145, 215, 845], orders
                assert orders[3] - orders[2] >= 600, orders
                assert sum('reconnect issued' in entry for entry in result['logs']) == 4
                assert any('no completion after 3 orders; backing off 600s' in entry
                           for entry in result['logs']), result['logs']
            if case == 'rejoin_twice':
                assert orders[1] - orders[0] >= 120, orders   # survived COMPLETED period

            # Audit every wpa_cli verb actually issued in this case — including any
            # the helper would have suppressed with 2>/dev/null (the mock records
            # the verb before raising). This is the dynamic half of the V1 lint.
            verbs = {entry.split()[1] for entry in result['cmds']
                     if entry.startswith('wpa_cli ')}
            assert verbs <= ALLOWED_WPA_VERBS, (case, sorted(verbs - ALLOWED_WPA_VERBS))

            # Count-only logging: no SSID or other device fixture in any log line.
            logged = ' '.join(result['logs'])
            for secret in ('Net-A', 'Net-B', 'Net-C', 'Other-Net', '02:81:41'):
                assert secret not in logged, (case, secret)

            assert result['ticks'] <= 150, (case, result['ticks'])
            results.append((case, orders, enables))
    print('PASS: rejoin §3.2 order, fail-closed drift/parse/enterprise/WPS/out-of-range,'
          ' bounds 1/60 s + 3/240 s + 600 s back-off, [TEMP-DISABLED] and framework'
          ' gates, empty-cache/hidden eligibility, kill switch, quiet while connected,'
          ' init file shape, count-only logging')


if __name__ == '__main__':
    main()
