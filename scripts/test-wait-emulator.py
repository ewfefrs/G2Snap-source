"""Behavioral wait/send regressions. Uses only emulator-5554, never a phone.

Build the dedicated mocks with build-chat-mock.ps1 [-DeepSeek], install both,
then run --scenario long-thinking [--package com.deepseek.chat].
--expect-red records the old unsafe behavior without accepting it as a pass.
"""
from pathlib import Path
import argparse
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
SERIAL = 'emulator-5554'
sys.stdout.reconfigure(encoding='utf-8')


def adb(*args, check=True):
    result = subprocess.run([str(ADB), '-s', SERIAL, *args], capture_output=True, check=check)
    return result.stdout.decode('utf-8', errors='replace')


def xml_safe(text):
    def ref(m):
        n = int(m[1], 16) if m[1] else int(m[2])
        return ' ' if n < 32 and n not in (9, 10, 13) else m[0]
    return re.sub(r'&#(?:x([0-9a-fA-F]+)|([0-9]+));', ref, text)


def current_run(before, after):
    pattern = r'^\d{2}:\d{2}:\d{2}\.\d{3}\s+Старт:.*$'
    old = list(re.finditer(pattern, before, re.M))
    new = list(re.finditer(pattern, after, re.M))
    if not new or old and new[-1][0] == old[-1][0]: return ''
    return after[new[-1].start():]


def terminal(run):
    ending = re.search(r'Готово:|ОШИБКА', run)
    return ending is not None and 'Итого' in run[ending.end():]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--package', choices=['io.github.ewfefrs.chatmock', 'com.deepseek.chat'], default='io.github.ewfefrs.chatmock')
    parser.add_argument('--scenario', choices=['long-thinking', 'old-error-thinking', 'stop-gap', 'no-stop', 'explicit-error', 'delayed-send', 'delayed-copy', 'empty-copy', 'background', 'instant'], default='long-thinking')
    parser.add_argument('--expect-red', action='store_true')
    parser.add_argument('--label', default='')
    opts = parser.parse_args()
    assert adb('shell', 'getprop', 'ro.kernel.qemu').strip() == '1', 'Dedicated emulator required'
    assert re.fullmatch(r'[A-Za-z0-9_-]*', opts.label), 'Invalid output label'
    out = ROOT / 'build/wait-regression' / (opts.package + '-' + opts.scenario + '-' + (opts.label or ('red' if opts.expect_red else 'green')))
    out.mkdir(parents=True, exist_ok=True)
    apk_path = adb('shell', 'pm', 'path', APP).strip().splitlines()[0].removeprefix('package:')
    (out / 'installed-apk-sha256.txt').write_text(adb('shell', 'sha256sum', apk_path), encoding='utf-8')
    services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    prefs_path = 'shared_prefs/g2snap.xml'
    backup = adb('exec-out', 'run-as', APP, 'cat', prefs_path)
    (out / 'original-prefs.xml').write_text(backup, encoding='utf-8')
    settings = ET.fromstring(xml_safe(backup))
    for node in list(settings):
        if node.get('name', '').startswith(('sig_DS_', 'learn_DS_', 'loop_', 'pending_')):
            settings.remove(node)
    values = {
        'pkg_deepseek': opts.package, 'pkg_even': 'com.even.sg',
        'auto_send': True, 'auto_send_sec': 0, 'clear_after': True,
        'errors_glasses': True, 'blackout': False, 'return_app': False,
        'go_home': False, 'new_chat': True, 'quiet': 2, 'timeout': 30,
        'prompt_share': True, 'use_share': True, 'collage': False,
        'start_glasses': True, 'max_chars': 0, 'upload_wait_' + opts.package: 0,
        'prompt': 'TEST_WAIT_SENTINEL: Solve 6 * 7. Return Answer: 42 only.',
    }
    for key, value in values.items():
        for old in list(settings):
            if old.get('name') == key:
                settings.remove(old)
        kind = 'boolean' if isinstance(value, bool) else 'int' if isinstance(value, int) else 'string'
        node = ET.SubElement(settings, kind, name=key)
        if kind == 'string': node.text = value
        else: node.set('value', str(value).lower())
    local = out / 'test-prefs.xml'
    local.write_bytes(ET.tostring(settings, encoding='utf-8', xml_declaration=True))
    extras = {'thinkingStatus': True, 'noStop': False, 'explicitError': False, 'oldError': False,
              'noAnswer': False, 'answerDelay': 45000, 'stopGapAt': 0,
              'stopGapDuration': 4000, 'acceptDelay': 0, 'hideSubmittedPrompt': False, 'copyAfterBlur': 0}
    if opts.scenario == 'instant': extras.update(noStop=True, answerDelay=0, hideSubmittedPrompt=True)
    if opts.scenario == 'delayed-copy': extras.update(noStop=True, answerDelay=0, hideSubmittedPrompt=True, copyAfterBlur=400)
    if opts.scenario == 'empty-copy': extras.update(noStop=True, answerDelay=0, hideSubmittedPrompt=True, copyAfterBlur=-1)
    if opts.scenario == 'stop-gap': extras.update(answerDelay=16000, stopGapAt=3000)
    if opts.scenario == 'no-stop': extras.update(noStop=True, answerDelay=12000)
    if opts.scenario == 'explicit-error': extras.update(explicitError=True, answerDelay=4000)
    if opts.scenario == 'delayed-send': extras.update(acceptDelay=3500, answerDelay=5000)
    if opts.scenario == 'background': extras.update(answerDelay=15000)
    if opts.scenario == 'old-error-thinking': extras.update(oldError=True)
    try:
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(0.7)
        adb('shell', 'am', 'force-stop', APP)
        adb('push', str(local), '/data/local/tmp/g2snap-wait-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-wait-prefs.xml', prefs_path)
        adb('shell', 'pm', 'grant', APP, 'android.permission.CAMERA')
        adb('shell', 'settings', 'put', 'secure', 'enabled_accessibility_services', APP + '/' + APP + '.automation.SnapService')
        adb('shell', 'settings', 'put', 'secure', 'accessibility_enabled', '1')
        for _ in range(30):
            if 'Bound services:{Service[label=G2' in adb('shell', 'dumpsys', 'accessibility'): break
            time.sleep(0.5)
        adb('shell', 'am', 'force-stop', opts.package)
        start = ['shell', 'am', 'start', '-W', '-n', opts.package + '/.MainActivity']
        for key, value in extras.items():
            start += ['--ez' if isinstance(value, bool) else '--ei', key, str(value).lower()]
        (out / 'fixture-launch.txt').write_text(adb(*start), encoding='utf-8')
        adb('shell', 'am', 'force-stop', 'com.even.sg')
        adb('shell', 'am', 'start', '-W', '-n', APP + '/.MainActivity')
        time.sleep(5)
        adb('shell', 'input', 'tap', '150', '2180')  # clear only emulator test photos
        time.sleep(0.5)
        baseline = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
        adb('logcat', '-c')
        started = time.monotonic()
        adb('shell', 'input', 'tap', '540', '2180')
        log, logs = '', ''
        hidden_at = None
        while time.monotonic() - started < 100:
            time.sleep(1)
            log = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
            logs = adb('logcat', '-d', '-v', 'threadtime', '-s', 'CHATMOCK', 'DSMOCK', 'EVENMOCK', 'AndroidRuntime')
            if opts.scenario == 'background' and hidden_at is None and 'SENT prompt=' in logs:
                adb('shell', 'input', 'keyevent', 'KEYCODE_HOME')
                hidden_at = time.monotonic()
            if hidden_at is not None and time.monotonic() - hidden_at > 7:
                foreground = adb('shell', 'dumpsys', 'activity', 'activities')
                assert not re.search(r'(?:mResumedActivity|topResumedActivity).*' + re.escape(opts.package), foreground), 'Engine hot-launched background chat'
                (out / 'background-activity.txt').write_text(foreground, encoding='utf-8')
                adb('shell', 'am', 'start', '-n', opts.package + '/.MainActivity')
                hidden_at = float('inf')
            if terminal(current_run(baseline, log)) and 'ИИ-приложение' in current_run(baseline, log):
                break
        elapsed = time.monotonic() - started
        # The saved run can precede cleanup; give the old implementation time to expose NEW CHAT/error delivery.
        time.sleep(3)
        logs = adb('logcat', '-d', '-v', 'threadtime', '-s', 'CHATMOCK', 'DSMOCK', 'EVENMOCK', 'AndroidRuntime')
        (out / 'engine.log').write_text(log, encoding='utf-8')
        (out / 'mock.log').write_text(logs, encoding='utf-8')
        answer = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-answer.txt', check=False)
        (out / 'answer.txt').write_text(answer, encoding='utf-8')
        run = current_run(baseline, log)
        sent = logs.count('SENT prompt=')
        sends_clicked = logs.count('SEND CLICK ')
        copied = logs.count('COPY pressed')
        answer_pos, even_pos = logs.find('ANSWER shown'), logs.find('EVENMOCK')
        errors = []
        if not run: errors.append('no fresh native Start header for this test')
        if not terminal(run): errors.append('engine did not terminate with cleanup total before test deadline')
        if sent != 1: errors.append(f'expected one accepted send, got {sent}')
        if sends_clicked != 1: errors.append(f'expected one Send click, got {sends_clicked}')
        if 'FATAL EXCEPTION' in logs: errors.append('Android crash')
        if opts.scenario == 'delayed-copy':
            if copied != 1: errors.append('expected exactly one Copy click for delayed clipboard fixture')
            if 'COPY deferred until reader focus' not in logs or 'COPY clipboard ready' not in logs:
                errors.append('delayed clipboard boundary was not exercised')
            if not opts.expect_red and run.count('Буфер ещё не готов — повторно читаю без нового нажатия') != 1:
                errors.append('delayed clipboard did not exercise exactly one native re-read')
        if opts.scenario in ('explicit-error', 'empty-copy'):
            if 'ОШИБКА' not in run or 'ИИ-приложение' not in run: errors.append('no terminal provider failure in the new run')
            if opts.scenario == 'explicit-error' and 'ERROR shown' not in logs: errors.append('error fixture did not run')
            if opts.scenario == 'empty-copy':
                if copied != 1 or 'COPY remains empty' not in logs: errors.append('empty clipboard fixture did not run exactly once')
                if 'Буфер после «Копировать»: -1 симв., свежий=null' not in run: errors.append('missing actual empty clipboard evidence')
                if run.count('Буфер ещё не готов — повторно читаю без нового нажатия') != 1:
                    errors.append('empty clipboard did not exercise exactly one native re-read')
            if even_pos >= 0: errors.append('provider error was delivered to Even')
            if 'NEW CHAT' in logs: errors.append('chat erased after provider error')
            if opts.scenario == 'explicit-error' and copied: errors.append('copied an explicit provider error')
            if 'Готово:' in run: errors.append('error treated as success')
            remaining = adb('shell', 'run-as', APP, 'ls', 'files/photos', check=False)
            (out / 'remaining-photos.txt').write_text(remaining, encoding='utf-8')
            if not re.search(r'\.jpe?g\b', remaining, re.I): errors.append('pending photo removed after error')
        else:
            if answer_pos < 0: errors.append('finished before real answer appeared')
            if copied > 1: errors.append(f'answer copied repeatedly, got {copied}')
            if 'body=Ответ: 42|Не видно: —' not in logs: errors.append('exact final answer was not delivered')
            if even_pos < 0 or answer_pos < 0 or even_pos < answer_pos: errors.append('Even opened before final answer or never opened')
            if 'Готово:' not in run: errors.append('engine did not complete successfully')
            if opts.scenario in ('long-thinking', 'old-error-thinking') and elapsed < 45: errors.append('Thinking cut off at configured timeout')
            if opts.scenario == 'old-error-thinking' and 'oldError=true' not in logs: errors.append('historical-error fixture did not run')
            if 'OLD ERROR RETRY CLICKED' in logs: errors.append('retried a historical provider error')
            if opts.scenario == 'stop-gap' and 'STOP GAP END' not in logs: errors.append('stopped during transient Stop gap')
        report = {'scenario': opts.scenario, 'package': opts.package, 'elapsed': round(elapsed, 1),
                  'send_clicks': sends_clicked, 'sends': sent, 'copies': copied, 'errors': errors}
        if opts.scenario in ('delayed-copy', 'empty-copy'):
            report['clipboard_rereads'] = run.count('Буфер ещё не готов — повторно читаю без нового нажатия')
        (out / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
        if opts.expect_red:
            assert sent == 1, 'The fixture never reached answer waiting; cannot count this as a wait regression'
            if opts.scenario == 'delayed-copy':
                assert 'Буфер после «Копировать»: -1 симв., свежий=null' in run, 'Missing actual null first-read evidence'
                assert terminal(run) and 'ОШИБКА' in run and even_pos < 0, 'Expected terminal copy failure without error delivery'
                assert 'COPY deferred until reader focus' in logs and 'COPY clipboard ready' in logs, 'Delay fixture did not execute'
            assert errors, 'Baseline unexpectedly passed; regression not reproduced'
            print('RED reproduced; evidence saved in ' + str(out))
        else:
            assert not errors, '\n'.join(errors) + '\n' + log[-2500:]
            print('PASS ' + str(out))
    finally:
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(0.5)
        adb('shell', 'am', 'force-stop', APP)
        local.write_text(backup, encoding='utf-8')
        adb('push', str(local), '/data/local/tmp/g2snap-wait-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-wait-prefs.xml', prefs_path)
        for key, value in [('enabled_accessibility_services', services), ('accessibility_enabled', enabled)]:
            if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
            else: adb('shell', 'settings', 'put', 'secure', key, value)


if __name__ == '__main__': main()
