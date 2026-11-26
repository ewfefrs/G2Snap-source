"""Emulator-only: kill during countdown, retain photo, reconnect, explicitly resume.

No automatic replay is expected after process death. Never selects a phone or
changes its settings. Refuses a pre-existing photo queue; removes only this run's
new JPEGs and restores preferences/accessibility in finally.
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


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT/'scripts'/filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wait_for_capture(adb, app, seconds=10):
    """Observe producer files until capture; keep bounded queue evidence on failure."""
    deadline = time.monotonic() + seconds
    observations = []
    while time.monotonic() < deadline:
        names = set(adb('shell', 'run-as', app, 'ls', 'files/photos').split())
        if not observations or sorted(names) != observations[-1]:
            observations.append(sorted(names))
            observations = observations[-16:]
        completed = {name for name in names if re.fullmatch(r'IMG_\d+\.jpg', name)}
        if completed: return completed, observations
        time.sleep(.2)
    return set(), observations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', required=True)
    opts = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', opts.label)
    io = load('restart_io', 'test-screen-off.py')
    evidence = load('restart_evidence', 'test-wait-emulator.py')
    adb, app = io.adb, io.APP
    assert adb('shell', 'getprop', 'ro.kernel.qemu').strip() == '1'
    assert not adb('shell', 'run-as', app, 'ls', 'files/photos').strip(), 'Nonempty queue: test refused'
    out = ROOT/'build/restart-regression'/opts.label
    out.mkdir(parents=True, exist_ok=False)
    backup = adb('exec-out', 'run-as', app, 'cat', io.PREFS)
    (out/'original-prefs.xml').write_text(backup, encoding='utf-8')
    settings = io.xml(backup)
    values = {'auto_send': True, 'auto_send_sec': 20, 'clear_after': False,
              'pkg_deepseek': io.CHAT, 'pkg_even': 'com.even.sg', 'blackout': False,
              'return_app': False, 'go_home': False, 'new_chat': False,
              'errors_glasses': False, 'quiet': 2, 'prompt_share': True,
              'use_share': True, 'collage': False, 'upload_wait_'+io.CHAT: 0,
              'prompt': 'RESTART_TEST: Solve 6 * 7. Return Answer: 42 only.'}
    for key, value in values.items():
        for n in list(settings):
            if n.get('name') == key: settings.remove(n)
        kind = 'boolean' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string'
        n = ET.SubElement(settings, kind, name=key)
        if kind == 'string': n.text = value
        else: n.set('value', str(value).lower())
    services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    apk = adb('shell', 'pm', 'path', app).strip().splitlines()[0].removeprefix('package:')
    result = {'status': 'failed', 'apk_sha256': adb('shell', 'sha256sum', apk).split()[0]}
    owned = set()

    def prefs(text):
        local = out/'active-prefs.xml'
        local.write_text(text, encoding='utf-8')
        adb('push', str(local), '/data/local/tmp/g2-restart-prefs.xml')
        adb('shell', 'run-as', app, 'cp', '/data/local/tmp/g2-restart-prefs.xml', io.PREFS)

    def bind():
        adb('shell', 'settings', 'put', 'secure', 'enabled_accessibility_services', app+'/'+app+'.automation.SnapService')
        adb('shell', 'settings', 'put', 'secure', 'accessibility_enabled', '1')
        for _ in range(40):
            if 'Bound services:{Service[label=G2' in adb('shell', 'dumpsys', 'accessibility'): return
            time.sleep(.25)
        raise AssertionError('Service did not reconnect')

    def trace(): return adb('logcat', '-d', '-v', 'epoch', '-s', 'G2Snap', 'G2SnapFix', 'CHATMOCK', 'EVENMOCK', 'AndroidRuntime')

    try:
        result['phase'] = 'capture'
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(.5)
        adb('shell', 'am', 'force-stop', app)
        prefs(ET.tostring(settings, encoding='unicode'))
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'am', 'force-stop', io.CHAT)
        adb('shell', 'am', 'start', '-n', io.CHAT+'/.MainActivity', '--ez', 'ignorePhotos', 'false',
            '--ez', 'oldPhoto', 'false', '--ez', 'uploadForever', 'false', '--ez', 'explicitError', 'false',
            '--ez', 'noAnswer', 'false', '--ei', 'answerDelay', '1500', '--ei', 'acceptDelay', '0')
        adb('shell', 'am', 'force-stop', 'com.even.sg')
        adb('shell', 'am', 'start', '-W', '-n', app+'/.MainActivity')
        bind()
        time.sleep(5)
        baseline = adb('exec-out', 'run-as', app, 'cat', 'files/diag/last-run.log', check=False)
        adb('logcat', '-c')
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'input', 'tap', '540', '2180')
        owned, observations = wait_for_capture(adb, app)
        result['capture_queue_observed'] = observations
        assert len(owned) == 1 and all(re.fullmatch(r'IMG_\d+\.jpg', n) for n in owned), 'Expected one actual new camera JPEG'
        time.sleep(1)
        (out/'countdown.png').write_bytes(adb('exec-out', 'screencap', '-p', binary=True))
        (out/'before-kill.log').write_text(trace(), encoding='utf-8')
        old_pid = adb('shell', 'pidof', app).strip()
        assert old_pid, 'No process to kill'
        result['phase'] = 'restart'
        adb('shell', 'am', 'force-stop', app)
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(.5)
        adb('shell', 'am', 'start', '-W', '-n', app+'/.MainActivity')
        bind()
        new_pid = adb('shell', 'pidof', app).strip()
        assert new_pid and old_pid != new_pid, 'Process was not replaced'
        time.sleep(25)
        before_resume = trace()
        (out/'after-restart.log').write_text(before_resume, encoding='utf-8')
        assert 'SENT prompt=' not in before_resume and 'Старт: режим=' not in before_resume, 'Killed countdown replayed without explicit action'
        assert owned.issubset(set(adb('shell', 'run-as', app, 'ls', 'files/photos').split())), 'Restart lost pending photo'
        (out/'power-after-restart.txt').write_text(adb('shell', 'dumpsys', 'power'), encoding='utf-8')
        result['phase'] = 'explicit-resume'
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'input', 'tap', '872', '2180')
        deadline = time.monotonic()+60
        log = ''
        while time.monotonic() < deadline:
            log = adb('exec-out', 'run-as', app, 'cat', 'files/diag/last-run.log', check=False)
            if evidence.terminal(evidence.current_run(baseline, log)): break
            time.sleep(.5)
        (out/'engine.log').write_text(log, encoding='utf-8')
        run = evidence.current_run(baseline, log)
        final = trace()
        assert evidence.terminal(run) and 'Готово:' in run, 'Explicit resume did not complete a fresh run'
        assert final.count('SENT prompt=') == 1 and final.count('SEND CLICK ') == 1, 'Restart duplicated Send'
        assert 'body=Ответ: 42|Не видно: —' in final, 'Full answer not delivered'
        assert 'FATAL EXCEPTION' not in final, 'Android crash'
        result.update(status='passed', old_pid=old_pid, new_pid=new_pid, preserved_photo=True,
                      replay_without_action=False, explicit_resume_sends=1)
    except Exception as error:
        result['error'] = str(error)
        raise
    finally:
        active_failure = sys.exc_info()[0] is not None
        cleanup_errors = []
        try: (out/'trace.log').write_text(trace(), encoding='utf-8')
        except Exception as error: result['diagnostic_error'] = str(error)
        actions = [lambda: adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services'),
                   lambda: adb('shell', 'am', 'force-stop', app), lambda: prefs(backup)]
        for name in owned:
            if re.fullmatch(r'IMG_\d+\.jpg', name):
                actions.append(lambda n=name: adb('shell', 'run-as', app, 'rm', 'files/photos/'+n, check=False))
        for action in actions:
            try: action()
            except Exception as error: cleanup_errors.append(str(error))
        for key, value in [('enabled_accessibility_services', services), ('accessibility_enabled', enabled)]:
            try:
                if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
                else: adb('shell', 'settings', 'put', 'secure', key, value)
            except Exception as error: cleanup_errors.append(str(error))
        result['cleanup_errors'] = cleanup_errors
        if cleanup_errors: result['status'] = 'failed'
        (out/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        if cleanup_errors and not active_failure: raise AssertionError(str(cleanup_errors))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__': main()
