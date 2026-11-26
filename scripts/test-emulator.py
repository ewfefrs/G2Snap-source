"""Capture -> immediate auto-send -> chat mock -> Even mock, on emulator only."""
from pathlib import Path
import argparse
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
APP = 'io.github.ewfefrs.g2snap'
sys.stdout.reconfigure(encoding='utf-8')


def adb(*args, check=True):
    result = subprocess.run([str(ADB), '-s', 'emulator-5554', *args], capture_output=True, check=check)
    return result.stdout.decode('utf-8', errors='replace')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--package', default='io.github.ewfefrs.chatmock')
    parser.add_argument('--missing-photos', action='store_true')
    parser.add_argument('--photos', type=int, choices=(1, 2, 3), default=1)
    parser.add_argument('--upload-wait', type=int, default=-1)
    parser.add_argument('--old-photo', action='store_true')
    parser.add_argument('--stalled-upload', action='store_true')
    opts = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+', opts.package), 'Invalid test package'
    before_services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    before_enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    prefs_path = 'shared_prefs/g2snap.xml'
    backup = adb('exec-out', 'run-as', APP, 'cat', prefs_path)
    local = ROOT / 'build/emulator-prefs.xml'
    # Android stores some calibration separators as XML 1.1 control references.
    def safe_ref(m):
        n = int(m[1], 16) if m[1] else int(m[2])
        return ' ' if n < 32 and n not in (9, 10, 13) else m[0]
    settings = ET.fromstring(re.sub(r'&#(?:x([0-9a-fA-F]+)|([0-9]+));', safe_ref, backup))
    for node in list(settings):
        if node.get('name', '').startswith(('sig_DS_', 'learn_DS_')):
            settings.remove(node)
    values = {'pkg_deepseek': opts.package, 'auto_send': True, 'auto_send_sec': 0 if opts.photos == 1 else 2,
              'clear_after': True, 'errors_glasses': False, 'blackout': False,
              'return_app': True, 'go_home': False, 'new_chat': False, 'quiet': 2,
              'prompt_share': True, 'use_share': True, 'collage': False}
    values['upload_wait_' + opts.package] = opts.upload_wait
    values['start_glasses'] = True
    for key, value in values.items():
        old = next((n for n in settings if n.get('name') == key), None)
        if old is not None:
            settings.remove(old)
        kind = 'boolean' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string'
        node = ET.SubElement(settings, kind, name=key)
        if kind == 'string':
            node.text = value
        else:
            node.set('value', str(value).lower())
    local.write_bytes(ET.tostring(settings, encoding='utf-8', xml_declaration=True))
    try:
        # Unbind before stopping the process; never reuse a service cancelled by onUnbind.
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(1)
        adb('shell', 'am', 'force-stop', APP)
        adb('push', str(local), '/data/local/tmp/g2snap-emulator-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-emulator-prefs.xml', prefs_path)
        adb('shell', 'pm', 'grant', APP, 'android.permission.CAMERA')
        adb('logcat', '-c')
        adb('shell', 'settings', 'put', 'secure', 'enabled_accessibility_services', APP + '/' + APP + '.automation.SnapService')
        adb('shell', 'settings', 'put', 'secure', 'accessibility_enabled', '1')
        for _ in range(20):
            if 'Bound services:{Service[label=G2' in adb('shell', 'dumpsys', 'accessibility'):
                break
            time.sleep(0.5)
        adb('shell', 'am', 'force-stop', opts.package)
        adb('shell', 'am', 'start', '-n', opts.package + '/.MainActivity', '--ez', 'ignorePhotos', str(opts.missing_photos).lower(),
            '--ez', 'oldPhoto', str(opts.old_photo).lower(), '--ez', 'uploadForever', str(opts.stalled_upload).lower())
        adb('shell', 'am', 'force-stop', 'com.even.sg')
        print(adb('shell', 'am', 'start', '-W', '-n', APP + '/.MainActivity'), flush=True)
        time.sleep(8)
        status = adb('shell', 'dumpsys', 'accessibility')
        assert 'Bound services:{Service[label=G2' in status, status[status.find('Bound services:'):][:500]
        baseline = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
        # Only the dedicated emulator's test photos are cleared, through the app UI.
        adb('shell', 'input', 'tap', '150', '2180')
        time.sleep(0.5)
        started = time.monotonic()
        for _ in range(opts.photos):
            adb('shell', 'input', 'tap', '540', '2180')
            time.sleep(0.7)
        log = ''
        for _ in range(100 if opts.stalled_upload else 45):
            time.sleep(1)
            log = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
            if log != baseline and ('Готово:' in log or 'ОШИБКА' in log) and 'ИИ-приложение' in log:
                break
        logs = adb('logcat', '-d', '-s', 'CHATMOCK', 'DSMOCK', 'EVENMOCK', 'AndroidRuntime')
        assert log != baseline, 'Engine did not finish within the test deadline; inspect emulator screen and mock logs.'
        scenario = 'stalled-upload' if opts.stalled_upload else 'warm-missing-photos' if opts.old_photo else 'missing-photos' if opts.missing_photos else opts.package
        (ROOT / 'build' / scenario).with_suffix('.log').write_text(log + '\n' + logs, encoding='utf-8')
        elapsed = time.monotonic() - started
        sent = 'SENT prompt=' in logs
        if opts.stalled_upload:
            assert 'не завершилась за отведённое время' in log, log[-1500:]
            assert not sent, 'Send clicked while upload indicator was still visible'
        elif opts.missing_photos:
            assert 'Не удалось подтвердить вложение фото' in log, log[-1500:]
            assert not sent, 'prompt was sent without the missing photo'
        else:
            assert sent and f'photos={opts.photos}' in logs, logs[-1800:]
            assert 'START' in logs and 'Готово' in log, log[-1800:]
        assert 'WRONG VOICE BUTTON' not in logs, 'a voice-mode decoy was clicked'
        assert 'FATAL EXCEPTION' not in logs, logs[-1800:]
        print(f'{opts.package}: PASS, missing={opts.missing_photos}, old_photo={opts.old_photo}, stalled={opts.stalled_upload}, elapsed={elapsed:.1f}s')
        print('\n'.join(line for line in log.splitlines() if '⏱' in line or 'Фото' in line or 'Готово' in line))
    finally:
        try:
            adb('shell', 'am', 'force-stop', APP)
            local.write_text(backup, encoding='utf-8')
            adb('push', str(local), '/data/local/tmp/g2snap-emulator-prefs.xml')
            adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-emulator-prefs.xml', prefs_path)
        finally:
            for key, value in [('enabled_accessibility_services', before_services), ('accessibility_enabled', before_enabled)]:
                if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
                else: adb('shell', 'settings', 'put', 'secure', key, value)


if __name__ == '__main__':
    main()
