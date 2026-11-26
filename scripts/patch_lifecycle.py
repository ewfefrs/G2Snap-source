"""Patch lifecycle decisions only; run() and its resource-release finally stay intact.

Import transform_runner(text) from the main patcher, or execute this script once.
Importing it never writes the checkout.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
AUTO = 'Lio/github/ewfefrs/g2snap/automation/'
CORE = 'Lio/github/ewfefrs/g2snap/core/'
CONT = 'Lkotlin/coroutines/Continuation;'
HOOK = AUTO + 'EngineLifecycle;'
RUNNER = AUTO + 'Runner;'


def _change_method(text, signature, transform):
    pattern = r'(?m)^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    result, count = re.subn(pattern, lambda m: transform(m[0]), text, flags=re.S | re.M)
    if count != 1:
        raise ValueError(f'Expected one lifecycle method: {signature}, found {count}')
    return result


def _entry(body, marker, code):
    if marker in body:
        return body
    # Keep method/parameter annotations ahead of executable instructions.
    annotation = 0
    offset = 0
    for line in body.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith(('.annotation ', '.subannotation ')):
            annotation += 1
        elif stripped in ('.end annotation', '.end subannotation'):
            annotation -= 1
        elif not annotation and stripped and not stripped.startswith(('.', '#')):
            return body[:offset] + f'    # {marker}\n' + code.strip('\n') + '\n\n' + body[offset:]
        offset += len(line)
    raise ValueError('No executable entry for lifecycle hook')


def transform_runner(text):
    """Return patched smali without mutating any file or changing coroutine labels."""
    text = text.replace('\r\n', '\n')
    signatures = {
        'failure': f'private final failure(Ljava/lang/Exception;{CONT})Ljava/lang/Object;',
        'success': f'private final success(Ljava/lang/String;Ljava/lang/String;{CONT})Ljava/lang/Object;',
        'report': f'private final reportOnGlasses(Ljava/lang/Exception;{CONT})Ljava/lang/Object;',
        'finish': f'private final finish(Z{CONT})Ljava/lang/Object;',
        'fresh': f'private final freshDeepSeekChat({CONT})Ljava/lang/Object;',
        'new': f'static final newChat$lambda$0({RUNNER}Ljava/lang/String;{CORE}UiSnapshot;){CORE}UiNode;',
        'screen': f'private final ensureScreen({CONT})Ljava/lang/Object;',
    }
    text = _change_method(text, signatures['screen'], lambda body: _entry(body, 'lifecycle-preparation',
                          f'    invoke-static/range {{p0 .. p1}}, {AUTO}FixRecovery;->prepare({RUNNER}{CONT})V'))
    for key, call in [('failure', 'failed'), ('success', 'delivered')]:
        text = _change_method(text, signatures[key], lambda body, call=call:
                             _entry(body, 'lifecycle-' + call,
                                    f'    invoke-static/range {{p0 .. p0}}, {HOOK}->{call}({RUNNER})V'))

    text = _change_method(text, signatures['report'], lambda body: _entry(body, 'lifecycle-report', f'''
    invoke-static/range {{p0 .. p1}}, {HOOK}->suppressErrorReport({RUNNER}Ljava/lang/Exception;)Z
    move-result v0
    if-eqz v0, :lifecycle_report_continue
    sget-object v0, Lkotlin/Unit;->INSTANCE:Lkotlin/Unit;
    return-object v0
    :lifecycle_report_continue
'''))

    def finish(body):
        body = _entry(body, 'lifecycle-finish', f'''
    invoke-static/range {{p0 .. p1}}, {HOOK}->allowFinish({RUNNER}Z)Z
    move-result v0
    if-nez v0, :lifecycle_finish_continue
    sget-object v0, Lkotlin/Unit;->INSTANCE:Lkotlin/Unit;
    return-object v0
    :lifecycle_finish_continue
''')
        # Recheck the per-run outcome at the post-suspension navigation boundary.
        # Failure and cancellation must keep the original App/Home tail inactive.
        if '# lifecycle-after-fresh' not in body:
            anchor = '    :cond_e\n'
            if body.count(anchor) != 1:
                raise ValueError('Expected one post-fresh-chat navigation junction')
            body = body.replace(anchor, anchor + f'''    # lifecycle-after-fresh
    invoke-static {{v1}}, {HOOK}->allowNavigation({RUNNER})Z
    move-result v13
    if-nez v13, :lifecycle_navigation_continue
    sget-object v13, Lkotlin/Unit;->INSTANCE:Lkotlin/Unit;
    return-object v13
    :lifecycle_navigation_continue
''', 1)
        return body

    text = _change_method(text, signatures['finish'], finish)
    text = _change_method(text, signatures['fresh'], lambda body: _entry(body, 'lifecycle-fresh', f'''
    invoke-static/range {{p0 .. p0}}, {HOOK}->allowNavigation({RUNNER})Z
    move-result v0
    if-nez v0, :lifecycle_fresh_continue
    sget-object v0, Lkotlin/Unit;->INSTANCE:Lkotlin/Unit;
    return-object v0
    :lifecycle_fresh_continue
'''))
    text = _change_method(text, signatures['new'], lambda body: _entry(body, 'lifecycle-new-chat',
                          f'    invoke-static/range {{p0 .. p2}}, {HOOK}->checkNewChat({RUNNER}Ljava/lang/String;{CORE}UiSnapshot;)V'))
    return text


def transform_service(text):
    def busy(body):
        return f'''.method public final getBusy()Z
    .locals 1
    # lifecycle-exclusive-until-completed: cancellation starts cleanup, not ownership release.
    iget-object v0, p0, {AUTO}SnapService;->job:Lkotlinx/coroutines/Job;
    if-eqz v0, :ownership_calibration
    invoke-interface {{v0}}, Lkotlinx/coroutines/Job;->isCompleted()Z
    move-result v0
    if-eqz v0, :ownership_busy
    :ownership_calibration
    iget-object v0, p0, {AUTO}SnapService;->calibrator:{AUTO}Calibrator;
    if-nez v0, :ownership_busy
    const/4 v0, 0x0
    return v0
    :ownership_busy
    const/4 v0, 0x1
    return v0
.end method'''
    return _change_method(text.replace('\r\n', '\n'), 'public final getBusy()Z', busy)


def apply(root=ROOT):
    base = Path(root) / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation'
    for name, transform in [('Runner.smali', transform_runner), ('SnapService.smali', transform_service)]:
        path = base/name
        raw = path.read_bytes()
        old = raw.decode('utf-8').replace('\r\n', '\n')
        new = transform(old)
        if new != old:
            path.write_text(new, encoding='utf-8', newline='\r\n' if b'\r\n' in raw else '\n')


if __name__ == '__main__':
    apply()
    print('Lifecycle outcome hooks applied')
