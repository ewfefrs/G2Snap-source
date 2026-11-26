"""Emulator-only capture -> 20-second timer -> Power sleep -> automatic delivery.

Does not change credentials, lock-screen configuration, or the real phone.
Preferences/accessibility state are restored in finally. The emulator must already
have no secure keyguard. Diagnostics are saved even if the baseline fails.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
APP = 'io.github.ewfefrs.g2snap'
CHAT = 'io.github.ewfefrs.chatmock'
SERIAL = 'emulator-5554'
PREFS = 'shared_prefs/g2snap.xml'
sys.stdout.reconfigure(encoding='utf-8')


def adb(*args, check=True, binary=False):
    r = subprocess.run([str(ADB), '-s', SERIAL, *args], capture_output=True, check=check)
    return r.stdout if binary else r.stdout.decode('utf-8', errors='replace')


def xml(text):
    def replace(m):
        n = int(m[1], 16) if m[1] else int(m[2])
        return ' ' if n < 32 and n not in (9, 10, 13) else m[0]
    return ET.fromstring(re.sub(r'&#(?:x([0-9a-fA-F]+)|([0-9]+));', replace, text))


def power_state():
    dump = adb('shell', 'dumpsys', 'power')
    m = re.search(r'mWakefulness=(\w+)', dump)
    return m[1] if m else 'UNKNOWN'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--label', default='baseline')
    parser.add_argument('--natural-idle', action='store_true', help='Let Android sleep after 10 seconds instead of pressing Sleep')
    parser.add_argument('--cancel-countdown', action='store_true', help='Tap the visible countdown cancellation row before sleeping')
    opts = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', opts.label)
    assert adb('shell', 'getprop', 'ro.kernel.qemu').strip() == '1'
    policy = adb('shell', 'dumpsys', 'window', 'policy')
    assert re.search(r'^\s+secure=false\s*$', policy, re.M), 'This scenario requires an already unsecured emulator; do not change PIN'
    out = ROOT / 'build/screen-off' / opts.label
    out.mkdir(parents=True, exist_ok=True)
    (out / 'keyguard-before.txt').write_text(policy, encoding='utf-8')
    keyguard_disabled = adb('shell', 'locksettings', 'get-disabled').strip()
    before_power = power_state()
    before_timeout = adb('shell', 'settings', 'get', 'system', 'screen_off_timeout').strip()
    before_stay_on = adb('shell', 'settings', 'get', 'global', 'stay_on_while_plugged_in').strip()
    before_services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    before_enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    backup = adb('exec-out', 'run-as', APP, 'cat', PREFS)
    (out / 'original-prefs.xml').write_text(backup, encoding='utf-8')
    apk = adb('shell', 'pm', 'path', APP).strip().splitlines()[0].removeprefix('package:')
    apk_hash = adb('shell', 'sha256sum', apk).split()[0]
    settings = xml(backup)
    for n in list(settings):
        if n.get('name', '').startswith(('sig_', 'learn_')): settings.remove(n)
    values = {'pkg_deepseek': CHAT, 'pkg_even': 'com.even.sg', 'auto_send': True,
              'auto_send_sec': 20, 'clear_after': False, 'errors_glasses': False,
              'blackout': True, 'return_app': False, 'go_home': False, 'new_chat': False,
              'quiet': 2, 'timeout': 30, 'prompt_share': True, 'use_share': True,
              'collage': False, 'start_glasses': True, 'max_chars': 0,
              'upload_wait_' + CHAT: 0, 'prompt': 'SCREEN_OFF_FIXTURE: Solve 6 * 7. Return Answer: 42 only.'}
    for key, value in values.items():
        for n in list(settings):
            if n.get('name') == key: settings.remove(n)
        kind = 'boolean' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string'
        n = ET.SubElement(settings, kind, name=key)
        if kind == 'string': n.text = value
        else: n.set('value', str(value).lower())
    local = out / 'active-prefs.xml'

    def write_prefs(content):
        local.write_text(content, encoding='utf-8')
        adb('push', str(local), '/data/local/tmp/g2snap-screen-off-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-screen-off-prefs.xml', PREFS)

    phase = 'setup'
    try:
        if opts.natural_idle:
            adb('shell', 'settings', 'put', 'system', 'screen_off_timeout', '10000')
            adb('shell', 'settings', 'put', 'global', 'stay_on_while_plugged_in', '0')
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(.7)
        adb('shell', 'am', 'force-stop', APP)
        write_prefs(ET.tostring(settings, encoding='unicode'))
        adb('shell', 'pm', 'grant', APP, 'android.permission.CAMERA')
        adb('shell', 'settings', 'put', 'secure', 'enabled_accessibility_services', APP + '/' + APP + '.automation.SnapService')
        adb('shell', 'settings', 'put', 'secure', 'accessibility_enabled', '1')
        for _ in range(30):
            if 'Bound services:{Service[label=G2' in adb('shell', 'dumpsys', 'accessibility'): break
            time.sleep(.5)
        adb('shell', 'am', 'force-stop', CHAT)
        adb('shell', 'am', 'start', '-n', CHAT + '/.MainActivity', '--ez', 'ignorePhotos', 'false',
            '--ez', 'oldPhoto', 'false', '--ez', 'uploadForever', 'false', '--ez', 'oldError', 'false',
            '--ez', 'thinkingStatus', 'false', '--ez', 'explicitError', 'false', '--ez', 'noAnswer', 'false',
            '--ez', 'noStop', 'false', '--ei', 'answerDelay', '1500', '--ei', 'acceptDelay', '0', '--ei', 'stopGapAt', '0')
        adb('shell', 'am', 'force-stop', 'com.even.sg')
        # Natural idle may already have put the emulator to sleep during setup.
        # Wake before bringing up the camera; never treat a stale photo as capture.
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        adb('shell', 'am', 'start', '-W', '-n', APP + '/.MainActivity')
        time.sleep(5)
        # WAKEUP during setup can be a no-op when already awake; CameraX startup
        # may then consume the remaining natural-idle window before either tap.
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        assert power_state() == 'Awake', 'Camera preflight requires an awake display'
        adb('shell', 'input', 'tap', '150', '2180')
        time.sleep(.5)
        existing_photos = set(re.findall(r'IMG_(\d+)\.jpg', adb('shell', 'run-as', APP, 'ls', 'files/photos')))
        baseline = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
        # Keep startup evidence before isolating the current send/capture log.
        (out / 'camera-before-capture.log').write_text(adb('logcat', '-d', '-v', 'threadtime',
                '-s', 'AndroidRuntime', 'G2SnapFix', 'CameraX', 'Camera2CameraImpl', 'Camera2CameraControl'), encoding='utf-8')
        adb('logcat', '-c')
        phase = 'capture'
        adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        assert power_state() == 'Awake', 'Camera capture requires an awake display'
        (out / 'power-before-capture.txt').write_text(adb('shell', 'dumpsys', 'power'), encoding='utf-8')
        started = time.monotonic()
        adb('shell', 'input', 'tap', '540', '2180')
        photo_epoch = None
        while time.monotonic() - started < 5:
            names = adb('shell', 'run-as', APP, 'ls', 'files/photos')
            matches = set(re.findall(r'IMG_(\d+)\.jpg', names)) - existing_photos
            if matches:
                photo_epoch = max(map(int, matches)) / 1000
                break
            time.sleep(.2)
        assert photo_epoch is not None, 'Actual camera capture did not create a test photo'
        captured_at = time.monotonic()
        (out / 'camera-after-capture.log').write_text(adb('logcat', '-d', '-v', 'threadtime',
                '-s', 'AndroidRuntime', 'G2SnapFix', 'CameraX', 'Camera2CameraImpl', 'Camera2CameraControl'), encoding='utf-8')
        phase = 'countdown'
        (out / 'countdown.png').write_bytes(adb('exec-out', 'screencap', '-p', binary=True))
        if opts.cancel_countdown:
            # Countdown row observed in this emulator's 1080x2400 MainActivity.
            adb('shell', 'input', 'tap', '540', '1780')
            time.sleep(.3)
            (out / 'cancel-tapped.png').write_bytes(adb('exec-out', 'screencap', '-p', binary=True))
        if not opts.natural_idle: adb('shell', 'input', 'keyevent', 'KEYCODE_SLEEP')
        slept_at = time.monotonic() - captured_at if not opts.natural_idle else 10
        timeline, logs, log = [], '', baseline
        phase = 'await-delivery'
        while time.monotonic() - started < (32 if opts.cancel_countdown else 65):
            elapsed = time.monotonic() - captured_at
            wake = power_state()
            logs = adb('logcat', '-d', '-v', 'epoch', '-s', 'CHATMOCK', 'EVENMOCK', 'AndroidRuntime')
            log = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
            timeline.append({'seconds_after_capture': round(elapsed, 2), 'wakefulness': wake,
                             'send_count': logs.count('SENT prompt=')})
            if log != baseline and ('Готово:' in log or 'ОШИБКА' in log): break
            time.sleep(1)
        sends = re.findall(r'(?m)^\s*(\d+\.\d+)\s+.*SENT prompt=', logs)
        latency = float(sends[0]) - photo_epoch if sends else None
        errors = []
        before_deadline = [p for p in timeline if slept_at + 1 < p['seconds_after_capture'] < 19]
        if not before_deadline or any(p['wakefulness'] not in ('Asleep', 'Dozing') for p in before_deadline): errors.append('screen did not remain asleep before the 20-second deadline')
        if any(p['send_count'] for p in before_deadline): errors.append('sent before the timer deadline')
        if opts.cancel_countdown:
            if sends: errors.append('Send occurred after countdown cancellation')
            if log != baseline: errors.append('engine ran after countdown cancellation')
            if any(p['wakefulness'] not in ('Asleep', 'Dozing') for p in timeline if p['seconds_after_capture'] > slept_at + 1): errors.append('cancelled countdown woke the screen')
            remaining = adb('shell', 'run-as', APP, 'ls', 'files/photos')
            if not re.search(r'IMG_\d+\.jpg', remaining): errors.append('cancelled countdown removed the photo')
        else:
            if len(sends) != 1: errors.append(f'expected one accepted Send, got {len(sends)}')
            if latency is not None and latency < 20: errors.append('sent less than 20 seconds after the photo timestamp')
            if log == baseline or 'Готово:' not in log: errors.append('full delivery did not finish')
            if 'body=Ответ: 42|Не видно: —' not in logs: errors.append('exact final answer was not delivered to Even')
        if 'FATAL EXCEPTION' in logs: errors.append('Android crash')
        observed_sleep = next((p['seconds_after_capture'] for p in timeline
                               if p['wakefulness'] in ('Asleep', 'Dozing')), None)
        phase = 'verification'
        result = {'status': 'failed' if errors else 'passed', 'apk_sha256': apk_hash, 'natural_idle': opts.natural_idle, 'cancel_countdown': opts.cancel_countdown, 'photo_epoch': photo_epoch,
                  'capture_wait_seconds': round(captured_at - started, 2),
                  'sleep_requested_after_capture_seconds': round(slept_at, 2),
                  'sleep_after_capture_seconds': None if observed_sleep is None else round(observed_sleep, 2),
                  'send_after_photo_seconds': None if latency is None else round(latency, 3),
                  'send_count': len(sends), 'elapsed': round(time.monotonic() - started, 2), 'errors': errors}
        (out / 'engine.log').write_text(log if log != baseline else 'No new engine run completed.', encoding='utf-8')
        (out / 'mock.log').write_text(logs, encoding='utf-8')
        (out / 'timeline.json').write_text(json.dumps(timeline, indent=2), encoding='utf-8')
        (out / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        (out / 'keyguard-after.txt').write_text(adb('shell', 'dumpsys', 'window', 'policy'), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        assert not errors, '\n'.join(errors)
        print('Screen-off timer: PASS', flush=True)
    except Exception as failure:
        # Preflight can fail before the usual report is constructed. Preserve that
        # failure and the camera/window state; do not replace it with a stale run.
        for name, args, binary in [
            ('camera-at-failure.log', ('logcat', '-d', '-v', 'threadtime', '-s', 'AndroidRuntime', 'G2SnapFix', 'CameraX', 'Camera2CameraImpl', 'Camera2CameraControl'), False),
            ('camera-at-failure.txt', ('shell', 'dumpsys', 'media.camera'), False),
            ('window-at-failure.txt', ('shell', 'dumpsys', 'window'), False),
            ('power-at-failure.txt', ('shell', 'dumpsys', 'power'), False),
            ('capture-failure.png', ('exec-out', 'screencap', '-p'), True),
        ]:
            try:
                data = adb(*args, check=False, binary=binary)
                if binary: (out / name).write_bytes(data)
                else: (out / name).write_text(data, encoding='utf-8')
            except Exception:
                pass  # A diagnostic read must not hide the original failure.
        result_path = out / 'result.json'
        result = json.loads(result_path.read_text(encoding='utf-8')) if result_path.exists() else {}
        result.update(status='failed', phase=phase, apk_sha256=apk_hash, error=str(failure))
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        raise
    finally:
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(.5)
        adb('shell', 'am', 'force-stop', APP)
        write_prefs(backup)
        for key, value in [('enabled_accessibility_services', before_services), ('accessibility_enabled', before_enabled)]:
            if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
            else: adb('shell', 'settings', 'put', 'secure', key, value)
        if opts.natural_idle:
            for namespace, key, value in [('system', 'screen_off_timeout', before_timeout), ('global', 'stay_on_while_plugged_in', before_stay_on)]:
                if value == 'null': adb('shell', 'settings', 'delete', namespace, key)
                else: adb('shell', 'settings', 'put', namespace, key, value)
        assert adb('shell', 'locksettings', 'get-disabled').strip() == keyguard_disabled, 'Emulator security settings changed'
        if before_power == 'Awake': adb('shell', 'input', 'keyevent', 'KEYCODE_WAKEUP')
        elif before_power in ('Asleep', 'Dozing'): adb('shell', 'input', 'keyevent', 'KEYCODE_SLEEP')


if __name__ == '__main__': main()
