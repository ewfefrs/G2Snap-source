"""Exercise provider switching and speed settings through the emulator's actual UI.

No messages or photographs are sent. The original emulator preferences are restored.
"""
from pathlib import Path
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
APP = 'io.github.ewfefrs.g2snap'
PREFS = 'shared_prefs/g2snap.xml'
sys.stdout.reconfigure(encoding='utf-8')


def adb(*args):
    return subprocess.check_output([str(ADB), '-s', 'emulator-5554', *args]).decode('utf-8', errors='replace')


def xml(text):
    # Calibration strings can contain XML 1.1 control references.
    text = re.sub(r'&#(?:x([0-9a-fA-F]+)|([0-9]+));',
                  lambda m: ' ' if (int(m[1], 16) if m[1] else int(m[2])) < 32 else m[0], text)
    return ET.fromstring(text)


def ui():
    time.sleep(.5)
    adb('shell', 'uiautomator', 'dump', '/sdcard/g2snap-settings-test.xml')
    return xml(adb('exec-out', 'cat', '/sdcard/g2snap-settings-test.xml'))


def click(predicate):
    nodes = [n for n in ui().iter('node') if predicate(n)]
    assert len(nodes) == 1, f'Expected one UI control, found {len(nodes)}'
    x1, y1, x2, y2 = map(int, re.findall(r'\d+', nodes[0].get('bounds')))
    adb('shell', 'input', 'tap', str((x1+x2)//2), str((y1+y2)//2))
    time.sleep(.6)


def choose(label):
    click(lambda n: n.get('text', '').startswith('Выбрать приложение:'))
    click(lambda n: n.get('text') == label)


def has_field(value):
    return any(n.get('class') == 'android.widget.EditText' and n.get('text') == value for n in ui().iter('node'))

def button_in_view(label):
    for _ in range(8):
        nodes = [n for n in ui().iter('node') if n.get('text') == label and n.get('clickable') == 'true']
        if nodes:
            click(lambda n: n.get('text') == label and n.get('clickable') == 'true')
            return
        adb('shell', 'input', 'swipe', '540', '1900', '540', '1000', '300')
    raise AssertionError('Button not reachable: ' + label)


def main():
    before_services = adb('shell', 'settings', 'get', 'secure', 'enabled_accessibility_services').strip()
    before_enabled = adb('shell', 'settings', 'get', 'secure', 'accessibility_enabled').strip()
    backup = adb('exec-out', 'run-as', APP, 'cat', PREFS)
    local = ROOT / 'build/settings-test-prefs.xml'

    def write(text):
        local.write_text(text, encoding='utf-8')
        adb('push', str(local), '/data/local/tmp/g2snap-settings-prefs.xml')
        adb('shell', 'run-as', APP, 'cp', '/data/local/tmp/g2snap-settings-prefs.xml', PREFS)

    data = xml(backup)
    values = {'pkg_deepseek': 'com.deepseek.chat', 'auto_send_sec': 60,
              'upload_wait_com.deepseek.chat': 1000, 'upload_wait_com.openai.chatgpt': 250,
              'prompt': 'OLD CUSTOM PROMPT', 'max_chars': 3000}
    for key, value in values.items():
        for n in list(data):
            if n.get('name') == key: data.remove(n)
        n = ET.SubElement(data, 'string' if isinstance(value, str) else 'int', name=key)
        if isinstance(value, str): n.text = value
        else: n.set('value', str(value))
    try:
        adb('shell', 'settings', 'delete', 'secure', 'enabled_accessibility_services')
        time.sleep(1)
        adb('shell', 'am', 'force-stop', APP)
        write(ET.tostring(data, encoding='unicode'))
        adb('logcat', '-c')
        adb('shell', 'am', 'start', '-W', '-n', APP + '/.MainActivity')
        time.sleep(2)
        adb('shell', 'input', 'tap', '89', '207')
        choose('ChatGPT — официальное приложение')
        assert has_field('250'), 'ChatGPT upload setting not loaded'
        click(lambda n: n.get('class') == 'android.widget.EditText' and n.get('text') == '250')
        adb('shell', 'input', 'keyevent', '123')
        adb('shell', 'input', 'keyevent', '67', '67', '67')
        adb('shell', 'input', 'text', '333')
        adb('shell', 'input', 'keyevent', '4')
        choose('DeepSeek')
        assert has_field('1000'), 'DeepSeek setting overwritten by ChatGPT'
        choose('ChatGPT — официальное приложение')
        assert has_field('333'), 'Edited ChatGPT setting lost after switching'
        button_in_view('Отправлять сразу после снимка')
        immediately = {n.get('name'): n.get('value', n.text) for n in xml(adb('exec-out', 'run-as', APP, 'cat', PREFS))}
        assert immediately['auto_send_sec'] == '0' and immediately['auto_send'] == 'true', immediately
        button_in_view('Отправлять через 20 секунд')
        delayed = {n.get('name'): n.get('value', n.text) for n in xml(adb('exec-out', 'run-as', APP, 'cat', PREFS))}
        assert delayed['auto_send_sec'] == '20' and delayed['auto_send'] == 'true', delayed
        assert {k: v for k, v in delayed.items() if k not in ('auto_send_sec', 'auto_send')} == {
            k: v for k, v in immediately.items() if k not in ('auto_send_sec', 'auto_send')
        }, '20-second preset changed unrelated settings'
        button_in_view('Несколько фото: отправлять вручную')
        manual = {n.get('name'): n.get('value', n.text) for n in xml(adb('exec-out', 'run-as', APP, 'cat', PREFS))}
        assert manual['auto_send'] == 'false', 'Series button still sends the first photo automatically'
        button_in_view('Математика подробно, тесты кратко')
        adb('shell', 'input', 'keyevent', '4')
        time.sleep(1)
        stored = {n.get('name'): n.get('value', n.text) for n in xml(adb('exec-out', 'run-as', APP, 'cat', PREFS))}
        assert stored['auto_send_sec'] == '20' and stored['auto_send'] == 'false', stored
        assert stored['pkg_deepseek'] == 'com.openai.chatgpt', stored
        assert stored['upload_wait_com.deepseek.chat'] == '1000', stored
        assert stored['upload_wait_com.openai.chatgpt'] == '333', stored
        assert not stored.get('prompt'), 'Old custom prompt survived the explicit detailed-prompt selection'
        assert stored['max_chars'] == '0', 'Detailed answers are still truncated before reaching the glasses'
        assert 'FATAL EXCEPTION' not in adb('logcat', '-d', '-s', 'AndroidRuntime')
        print('Settings UI: PASS (ChatGPT, separate profiles, persistence, immediate/20-second/manual send, detailed school prompt, no limit)')
    finally:
        try:
            adb('shell', 'am', 'force-stop', APP)
            write(backup)
        finally:
            for key, value in [('enabled_accessibility_services', before_services), ('accessibility_enabled', before_enabled)]:
                if value == 'null': adb('shell', 'settings', 'delete', 'secure', key)
                else: adb('shell', 'settings', 'put', 'secure', key, value)


if __name__ == '__main__':
    main()
