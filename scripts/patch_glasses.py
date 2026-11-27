"""Direct glasses output hooks (idempotent). Importing performs no writes.

Runner.run(): right before the Even/Teleprompt delivery (toEven) of a fresh or resent answer,
Delivery.deliver(svc, raw) may take the answer to the glasses; on true the run goes to the
existing success path (label 3, the same one DEEPSEEK_TEST uses) with its own title, so the
Teleprompt steps are skipped. EVEN_TEST (lock commands) never asks Delivery.
DEEPSEEK_TEST branch: Delivery.chatAnswer(runner, raw) hands a chat job's raw answer back.
finish(): a chat job from the glasses does not jump to the settings screen afterwards.
MainActivity.onCreate(): the main-screen «Очки» pill. Manifest: Bluetooth permissions, and the
connectedDevice foreground service (GlassesForeground) with its permissions, notifications and the
battery-optimisation exemption request.
"""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
AUTO = 'Lio/github/ewfefrs/g2snap/automation/'
GL = 'Lio/github/ewfefrs/g2snap/glasses/'
RUNNER = AUTO + 'Runner;'
RUN1 = AUTO + 'Runner$run$1;'
CONT = 'Lkotlin/coroutines/Continuation;'
MAIN = 'Lio/github/ewfefrs/g2snap/MainActivity;'

DIRECT_TITLE = 'Ответ передаётся на очки'   # shown at once, or once they connect; else Teleprompt
OLD_TITLES = ['Ответ на очках (напрямую)']

TO_EVEN = (f'    invoke-static/range {{v1 .. v6}}, {RUNNER}->toEven$default({RUNNER}Ljava/lang/String;'
           f'Ljava/lang/String;{CONT}ILjava/lang/Object;)Ljava/lang/Object;')
DELIVER = f'{GL}Delivery;->deliver(Landroid/content/Context;Ljava/lang/String;)Z'
CHAT_ANSWER = f'{GL}Delivery;->chatAnswer(Ljava/lang/Object;Ljava/lang/String;)V'
QUIET_FINISH = f'{GL}Delivery;->quietFinish(Ljava/lang/Object;)Z'
ATTACH = f'{GL}GlassesUiHooks;->attach(Landroid/app/Activity;)V'

PERMISSIONS = [
    '<uses-permission android:name="android.permission.BLUETOOTH" android:maxSdkVersion="30"/>',
    '<uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30"/>',
    '<uses-permission android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation"/>',
    '<uses-permission android:name="android.permission.BLUETOOTH_CONNECT"/>',
    '<uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>',
    '<uses-permission android:name="android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE"/>',
    '<uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>',
    '<uses-permission android:name="android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS"/>',
]
SERVICE = ('<service android:exported="false" android:foregroundServiceType="connectedDevice" '
           'android:name="io.github.ewfefrs.g2snap.glasses.GlassesForeground"/>')


def smali_string(s):
    return json.dumps(s, ensure_ascii=True)


def _method(text, signature, change):
    pattern = r'(?m)^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    result, count = re.subn(pattern, lambda m: change(m[0]), text, flags=re.S | re.M)
    if count != 1:
        raise ValueError(f'Expected one glasses method {signature}, found {count}')
    return result


def _run(body):
    for old in OLD_TITLES:   # earlier builds of this hook
        tail = '\n    goto :glasses_direct_success\n'
        body = body.replace('    const-string v3, ' + smali_string(old) + tail,
                            '    const-string v3, ' + smali_string(DIRECT_TITLE) + tail)
    # 1. Direct delivery right before toEven.
    if '# glasses-direct-delivery' not in body:
        anchor = (f'    :cond_d\n    :try_start_c\n    iput-object v13, v4, {RUN1}->L$0:Ljava/lang/Object;\n')
        if body.count(anchor) != 1 or body.count(TO_EVEN) != 1:
            raise ValueError('Unexpected toEven layout in Runner.run; refusing partial glasses patch')
        between = body[body.index(anchor):body.index(TO_EVEN)]
        if any('invoke' in l and 'nullOutSpilledVariable' not in l for l in between.splitlines()):
            raise ValueError('Unexpected calls between the Teleprompt branch and toEven')
        hook = f'''    :cond_d
    :try_start_c
    # glasses-direct-delivery
    iget-object v3, v1, {RUNNER}->req:{AUTO}SnapRequest;
    invoke-virtual {{v3}}, {AUTO}SnapRequest;->getMode(){AUTO}Mode;
    move-result-object v3
    sget-object v5, {AUTO}Mode;->EVEN_TEST:{AUTO}Mode;
    if-eq v3, v5, :glasses_teleprompt
    iget-object v3, v1, {RUNNER}->svc:{AUTO}SnapService;
    invoke-static {{v3, v0}}, {DELIVER}
    move-result v3
    if-eqz v3, :glasses_teleprompt
    const-string v3, {smali_string(DIRECT_TITLE)}
    goto :glasses_direct_success
    :glasses_teleprompt
    iput-object v13, v4, {RUN1}->L$0:Ljava/lang/Object;
'''
        body = body.replace(anchor, hook, 1)
    # 2. Chat answers (DEEPSEEK_TEST) and the shared success entry used by direct delivery.
    if '# glasses-chat-answer' not in body:
        m = re.search(r'(    sget-object v5, ' + re.escape(AUTO) + r'Mode;->DEEPSEEK_TEST:' + re.escape(AUTO)
                      + r'Mode;\n\n    if-ne v3, v5, :cond_d\n\n    \.line \d+\n)(    const-string v3, "(?:[^"\\]|\\.)*"\n)', body)
        if not m or body.count(':cond_d\n') < 1:
            raise ValueError('Unexpected DEEPSEEK_TEST success layout; refusing partial glasses patch')
        body = body[:m.start()] + m[1] + f'''    # glasses-chat-answer
    invoke-static {{v1, v0}}, {CHAT_ANSWER}

''' + m[2] + '    :glasses_direct_success\n' + body[m.end():]
    if body.count('# glasses-direct-delivery') != 1 or body.count('    :glasses_direct_success\n') != 1 \
            or body.count('# glasses-chat-answer') != 1 or body.count(DELIVER) != 1:
        raise ValueError('Glasses run() hooks are not exactly once')
    return body


def _finish(body):
    if '# glasses-chat-finish' in body:
        return body
    needle = (f'    const-class v3, Lio/github/ewfefrs/g2snap/SettingsActivity;\n\n'
              f'    invoke-direct {{v1, v3}}, {RUNNER}->openApp(Ljava/lang/Class;)V\n')
    if body.count(needle) != 1:
        raise ValueError('Unexpected settings return in Runner.finish; refusing partial glasses patch')
    return body.replace(needle, f'''    # glasses-chat-finish
    invoke-static {{v1}}, {QUIET_FINISH}
    move-result v3
    if-nez v3, :glasses_chat_finish
{needle}    :glasses_chat_finish
''', 1)


def transform_runner(text):
    text = text.replace('\r\n', '\n')
    text = _method(text, f'public final run({CONT})Ljava/lang/Object;', _run)
    return _method(text, f'private final finish(Z{CONT})Ljava/lang/Object;', _finish)


def transform_main(text):
    text = text.replace('\r\n', '\n')

    def create(body):
        call = f'    invoke-static {{p0}}, {ATTACH}\n'
        if call in body:
            return body
        needle = f'    invoke-direct {{p0}}, {MAIN}->setupTapToFocus()V\n'
        if body.count(needle) != 1:
            raise ValueError('Unexpected MainActivity.onCreate layout; refusing glasses button patch')
        return body.replace(needle, needle + '\n    # glasses-button\n' + call, 1)

    return _method(text, 'protected onCreate(Landroid/os/Bundle;)V', create)


def transform_manifest(text):
    anchor = '<uses-permission android:name="android.permission.CAMERA"/>'
    if anchor not in text:
        raise ValueError('Manifest has no CAMERA permission anchor')
    nl = '\r\n' if '\r\n' in text else '\n'
    missing = [p for p in PERMISSIONS if p not in text]
    if missing:
        text = text.replace(anchor, anchor + ''.join(nl + '    ' + p for p in missing), 1)
    if SERVICE not in text:
        end = '    </application>'
        if text.count(end) != 1:
            raise ValueError('Manifest has no single </application>')
        text = text.replace(end, '        ' + SERVICE + nl + end, 1)
    return text


def _write(path, transform):
    raw = path.read_bytes()
    old = raw.decode('utf-8')
    crlf = b'\r\n' in raw
    new = transform(old)
    if new.replace('\r\n', '\n') != old.replace('\r\n', '\n'):
        new = new.replace('\r\n', '\n')
        path.write_text(new, encoding='utf-8', newline='\r\n' if crlf else '\n')


def apply(root=ROOT):
    root = Path(root)
    _write(root / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali', transform_runner)
    _write(root / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/MainActivity.smali', transform_main)
    _write(root / 'app-smali/AndroidManifest.xml', transform_manifest)


if __name__ == '__main__':
    apply()
    print('Direct glasses hooks applied')
