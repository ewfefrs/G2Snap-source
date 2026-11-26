"""Let the display sleep during countdown, retaining the CPU wake lock and cleanup.

Importing this module is read-only. The main engine patcher calls apply(root).
Coroutine labels, countdown timing and Runner state/resource handling stay intact.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
AUTO = 'Lio/github/ewfefrs/g2snap/automation/'
SERVICE = AUTO + 'SnapService;'
COUNTDOWN = AUTO + 'SnapService$autoSend$auto$1;'
SETTINGS = 'Lio/github/ewfefrs/g2snap/Settings;'
SMALI = Path('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation')
UNLOCK_MESSAGE = 'Телефон заблокирован — разблокируйте его для продолжения (ожидание до 20 минут)'


def _method(text, signature, change):
    text = text.replace('\r\n', '\n')
    pattern = r'^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    result, count = re.subn(pattern, lambda m: change(m[0]), text, flags=re.M | re.S)
    if count != 1:
        raise ValueError(f'Expected one autosend method: {signature}, found {count}')
    return result


def transform_countdown(text):
    def change(body):
        marker = '# autosend-screen-may-sleep'
        if marker not in body:
            pattern = (r'^    iget-object (v\d+), p[01], ' + re.escape(COUNTDOWN) +
                       r'->this\$0:' + re.escape(SERVICE) + r'\n\s*' +
                       r'invoke-virtual \{\1\}, ' + re.escape(SERVICE) +
                       r'->getKeeper\(\)' + re.escape(AUTO + 'ScreenKeeper;') + r'\n\s*' +
                       r'move-result-object \1\n\s*' +
                       r'invoke-virtual \{\1\}, ' + re.escape(AUTO + 'ScreenKeeper;') +
                       r'->(hold|release)\(\)Z\n')
            removed = []

            def remove(match):
                removed.append(match[2])
                return ('    ' + marker + ': CPU hold keeps the timer alive.\n'
                        if match[2] == 'hold' else '')

            body = re.sub(pattern, remove, body, flags=re.M)
            if removed != ['hold', 'release', 'release']:
                raise ValueError(f'Unexpected countdown keeper operations: {removed}')
        if 'ScreenKeeper;->' in body or 'SnapService;->getKeeper()' in body:
            raise ValueError('Countdown still owns display keeper operations')
        if body.count('SnapService;->cpuHold()V') != 1 or body.count('SnapService;->cpuRelease()V') != 2:
            raise ValueError('Countdown CPU cleanup must retain both finally paths')

        # Delay cancellation already throws on resumption. Make the final handoff
        # explicit too, including a zero-second countdown which never suspends.
        # This is inside try_start_2, so cancellation reaches CPU release finally.
        marker = '# autosend-cancel-before-send'
        if marker not in body:
            anchor = '    :cond_1\n'
            if body.count(anchor) != 1:
                raise ValueError('Expected one countdown-to-send boundary')
            body = body.replace(anchor, anchor + f'''    {marker}
    invoke-static {{v5}}, Lkotlinx/coroutines/JobKt;->ensureActive(Lkotlinx/coroutines/Job;)V

''', 1)
        marker = '# autosend-preference-before-send'
        if marker not in body:
            anchor = f'    invoke-static {{v2, v3}}, {SERVICE}->access$setAutoJob$p({SERVICE}Lkotlinx/coroutines/Job;)V\n'
            if body.count(anchor) != 1:
                raise ValueError('Expected one autoJob detachment boundary')
            # v2 is the service; v6 is scratch here. A disabled preference reaches
            # the existing normal finally, retaining both CPU cleanup paths.
            body = body.replace(anchor, f'''    {marker}
    new-instance v6, {SETTINGS}
    invoke-direct {{v6, v2}}, {SETTINGS}-><init>(Landroid/content/Context;)V
    invoke-virtual {{v6}}, {SETTINGS}->getAutoSend()Z
    move-result v6
    if-eqz v6, :cond_2

''' + anchor, 1)
        return body

    return _method(text, 'public final invokeSuspend(Ljava/lang/Object;)Ljava/lang/Object;', change)


def transform_settings(text):
    def change(body):
        marker = '# autosend-cancel-on-disable'
        if marker in body:
            return body
        anchor = '    return-void\n'
        if body.count(anchor) != 1:
            raise ValueError('Expected one autosend setter exit')
        # Run after the preference write. The setter is shared by the switch and
        # manual-mode preset; enabling must not restart a cancelled countdown.
        return body.replace(anchor, f'''    {marker}
    if-nez p1, :autosend_setting_done
    sget-object v0, {SERVICE}->Companion:{AUTO}SnapService$Companion;
    invoke-virtual {{v0}}, {AUTO}SnapService$Companion;->getInstance(){SERVICE}
    move-result-object v0
    if-eqz v0, :autosend_setting_done
    invoke-virtual {{v0}}, {SERVICE}->cancelAutoSend()V
    :autosend_setting_done

''' + anchor, 1)
    return _method(text, 'public final setAutoSend(Z)V', change)


def transform_runner(text):
    def change(body):
        # Reword the existing diagnostic without replacing JobState.Running:
        # ensureScreen is also called by capture during an existing step.
        # Preserve the PIN wait, screen predicate, blackout handling and labels.
        anchor = '    :cond_6\n'
        at = body.index(anchor) + len(anchor)
        end = body.index('    invoke-virtual {v1, v2}, ' + AUTO + 'RunLog;->line(', at)
        block = body[at:end]
        pattern = r'(    const-string v2, ")([^"\n]*)("\n)'

        def replace(match):
            label = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), match[2])
            if label not in ('Телефон заблокирован — жду разблокировки',
                             'Пауза истекла — разблокируйте телефон для отправки (ожидание до 20 минут)',
                             UNLOCK_MESSAGE):
                raise ValueError('Unexpected unlock-wait diagnostic')
            return match[1] + UNLOCK_MESSAGE + match[3]

        block, count = re.subn(pattern, replace, block)
        if count != 1:
            raise ValueError('Expected one unlock-wait diagnostic')
        return body[:at] + block + body[end:]

    return _method(text, 'private final ensureScreen(Lkotlin/coroutines/Continuation;)Ljava/lang/Object;', change)


def _write(path, transform):
    raw = path.read_bytes()
    old = raw.decode('utf-8').replace('\r\n', '\n')
    new = transform(old)
    if new != old:
        path.write_text(new, encoding='utf-8', newline='\r\n' if b'\r\n' in raw else '\n')


def apply(root=ROOT, include_runner=True):
    folder = Path(root) / SMALI
    _write(folder / 'SnapService$autoSend$auto$1.smali', transform_countdown)
    _write(Path(root) / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali', transform_settings)
    if include_runner:
        _write(folder / 'Runner.smali', transform_runner)


if __name__ == '__main__':
    apply()
    print('Background autosend hooks applied')
