"""Emulator-only: offline preparation -> Stop -> another run, preserving its photo.

Never selects a phone. Saves/restores Wi-Fi, mobile data, app preferences and
accessibility settings; refuses a pre-existing photo queue. No uninstall/data clear.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('screen_test_io', ROOT/'scripts/test-screen-off.py')
io = importlib.util.module_from_spec(spec)
spec.loader.exec_module(io)
adb, APP = io.adb, io.APP
TAGS = ('G2Snap', 'G2SnapFix', 'CHATMOCK', 'DSMOCK', 'EVENMOCK', 'AndroidRuntime')


def logs():
    return adb('logcat', '-d', '-v', 'epoch', '-s', *TAGS)


def wait_until(predicate, seconds, message):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value: return value
        time.sleep(.05)
    raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', required=True)
    opts = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', opts.label), 'Invalid evidence label'
    assert adb('shell', 'getprop', 'ro.kernel.qemu').strip() == '1', 'Dedicated emulator required'
    assert not adb('shell', 'run-as', APP, 'ls', 'files/photos').strip(), 'Refusing to overwrite a nonempty photo queue'
    out = ROOT/'build/offline-stop'/opts.label
    out.mkdir(parents=True, exist_ok=False)
    backup = adb('exec-out', 'run-as', APP, 'cat', io.PREFS)
    (out/'original-prefs.xml').write_text(backup, encoding='utf-8')
    before = {key: adb('shell', 'settings', 'get', 'global', key).strip()
              for key in ('wifi_on', 'mobile_data')}
    assert all(v in ('0', '1') for v in before.values()), 'Network settings unavailable; no network change made'
    (out/'original-network.json').write_text(json.dumps(before, indent=2), encoding='utf-8')
    services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    apk = adb('shell', 'pm', 'path', APP).strip().splitlines()[0].removeprefix('package:')
    result = {'status': 'failed', 'serial': io.SERIAL,
              'apk_sha256': adb('shell', 'sha256sum', apk).split()[0]}
    fixture = 'G2_OFFLINE_STOP_'+str(time.time_ns())+'.jpg'
    assert re.fullmatch(r'G2_OFFLINE_STOP_\d+\.jpg', fixture)
    queue_file = 'files/photos/'+fixture
    remote_file = '/data/local/tmp/'+fixture
    settings = io.xml(backup)
    values = {'auto_send': False, 'pkg_deepseek': 'io.github.ewfefrs.chatmock',
              'pkg_even': 'com.even.sg', 'errors_glasses': False, 'blackout': False,
              'clear_after': False, 'return_app': False, 'go_home': False,
              'new_chat': False, 'quiet': 2, 'prompt_share': True, 'use_share': True}
    for key, value in values.items():
        for n in list(settings):
            if n.get('name') == key: settings.remove(n)
        kind = 'boolean' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string'
        n = ET.SubElement(settings, kind, name=key)
        if kind == 'string': n.text = value
        else: n.set('value', str(value).lower())
    local = out/'active-prefs.xml'

    def write_prefs(text):
        local.write_text(text, encoding='utf-8')
        adb('push', str(local), '/data/local/tmp/g2-offline-stop-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2-offline-stop-prefs.xml', io.PREFS)

    try:
        result['phase'] = 'setup'
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(.7)
        adb('shell', 'am', 'force-stop', APP)
        write_prefs(ET.tostring(settings, encoding='unicode'))
        adb('push', str(ROOT/'test-tasks/IMG_200000000001.jpg'), remote_file)
        adb('shell', 'run-as', APP, 'cp', remote_file, queue_file)
        adb('shell', 'settings', 'put', 'secure', 'enabled_accessibility_services', APP+'/'+APP+'.automation.SnapService')
        adb('shell', 'settings', 'put', 'secure', 'accessibility_enabled', '1')
        wait_until(lambda: 'Bound services:{Service[label=G2' in adb('shell', 'dumpsys', 'accessibility'),
                   15, 'Accessibility service did not bind')
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'am', 'start', '-W', '-n', APP+'/.MainActivity')
        time.sleep(2)
        adb('shell', 'svc', 'wifi', 'disable')
        adb('shell', 'svc', 'data', 'disable')
        def disconnected():
            snapshot = adb('shell', 'dumpsys', 'connectivity')
            (out/'connectivity-offline.txt').write_text(snapshot, encoding='utf-8')
            m = re.search(r'(?m)^Active default network:\s*(.*)$', snapshot)
            return m is not None and m[1].strip().lower() in ('none', 'null')
        wait_until(disconnected, 8, 'Emulator still has an active default network')
        adb('logcat', '-c')
        stop_times = []
        for run_number in (1, 2):
            result['phase'] = 'offline-run-'+str(run_number)
            adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
            assert io.power_state() == 'Awake', 'Display is not awake'
            adb('shell', 'input', 'tap', '872', '2180')
            wait_until(lambda: len(re.findall(r'G2SnapFix\s*:\s*Нет интернета на телефоне — жду его', logs())) >= run_number,
                       8, 'Run did not enter offline preparation')
            # No uiautomator during a live job; it suppresses accessibility services.
            (out/f'offline-{run_number}.png').write_bytes(adb('exec-out', 'screencap', '-p', binary=True))
            began = time.monotonic()
            adb('shell', 'input', 'tap', '872', '2180')
            wait_until(lambda: logs().count('Остановлено пользователем') >= run_number,
                       3, 'Stop did not cancel the suspended offline wait')
            stop_times.append(round((time.monotonic()-began)*1000, 1))
            wait_until(lambda: logs().count('⏱ Итого') >= run_number, 3, 'Cancelled run did not reach cleanup')
            # Cleanup completion, not an arbitrary old isActive=false, admits the next run.
            time.sleep(.1)
        result['phase'] = 'verification'
        trace = logs()
        engine = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log')
        (out/'engine.log').write_text(engine, encoding='utf-8')
        starts = [m.start() for m in re.finditer(r'Старт: режим=', trace)]
        timings = [m.start() for m in re.finditer(r'⏱ Итого', trace)]
        assert len(starts) == 2 and len(timings) == 2, 'Expected two distinct starts and completed cleanups'
        assert starts[0] < timings[0] < starts[1] < timings[1], 'New run overlapped old cleanup'
        assert trace.count('Остановлено пользователем') == 2, 'Repeated/stale cancellation'
        assert 'SENT prompt=' not in trace and 'EVENMOCK' not in trace, 'Offline cancelled job sent content'
        assert 'FATAL EXCEPTION' not in trace, 'Android crash'
        assert fixture in adb('shell', 'run-as', APP, 'ls', 'files/photos'), 'Stop removed pending photo'
        assert max(stop_times) < 1500, 'Stop is still delayed by suspended polling'
        result.update(status='passed', stop_observed_ms=stop_times, starts=2, stops=2,
                      send_count=0, preserved_test_photo=True)
    except Exception as failure:
        result['error'] = str(failure)
        raise
    finally:
        active_failure = sys.exc_info()[0] is not None
        cleanup_errors = []
        try:
            (out/'trace.log').write_text(logs(), encoding='utf-8')
        except Exception as failure:
            result['diagnostic_error'] = str(failure)
        # Only this script's uniquely named emulator fixture is removed.
        actions = [
            lambda: adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services'),
            lambda: time.sleep(.5),
            lambda: adb('shell', 'am', 'force-stop', APP),
            lambda: adb('shell', 'run-as', APP, 'rm', queue_file, check=False),
            lambda: adb('shell', 'rm', remote_file, check=False),
            lambda: write_prefs(backup),
            lambda: adb('shell', 'svc', 'wifi', 'enable' if before['wifi_on'] == '1' else 'disable'),
            lambda: adb('shell', 'svc', 'data', 'enable' if before['mobile_data'] == '1' else 'disable'),
        ]
        # A failed diagnostic/prefs restore must not prevent network restoration.
        for action in actions:
            try: action()
            except Exception as failure: cleanup_errors.append(str(failure))
        for key, value in [('enabled_accessibility_services', services), ('accessibility_enabled', enabled)]:
            try:
                if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
                else: adb('shell', 'settings', 'put', 'secure', key, value)
            except Exception as failure: cleanup_errors.append(str(failure))
        result['cleanup_errors'] = cleanup_errors
        if cleanup_errors: result['status'] = 'failed'
        (out/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        if cleanup_errors and not active_failure: raise AssertionError('Emulator state restoration failed: '+str(cleanup_errors))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
