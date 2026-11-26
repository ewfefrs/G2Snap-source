"""Preserve the native coroutine labels and add a verified Share/prompt boundary."""
from pathlib import Path

AUTO = 'Lio/github/ewfefrs/g2snap/automation/'
CORE = 'Lio/github/ewfefrs/g2snap/core/'


def transform_opening(text):
    old = ('    invoke-static/range {v4 .. v13}, ' + AUTO +
           'Runner;->find$default(' + AUTO + 'Runner;JJZLkotlin/jvm/functions/Function1;'
           'Lkotlin/coroutines/Continuation;ILjava/lang/Object;)Ljava/lang/Object;')
    if 'ProviderShare;->find(' in text:
        return text
    if text.count(old) != 1:
        raise ValueError('Expected one native shared-opening boundary')
    return text.replace(old, f'''    # Verify shared photos before replacing a restored composer draft.
    iget-object v14, v0, {AUTO}Runner$deepSeek$2;->$pkg:Ljava/lang/String;
    iget-object v15, v0, {AUTO}Runner$deepSeek$2;->$files:Ljava/util/List;
    iget-boolean v2, v0, {AUTO}Runner$deepSeek$2;->$shareMode:Z
    move/from16 v16, v2
    invoke-static/range {{v4 .. v16}}, {AUTO}ProviderShare;->find({AUTO}Runner;JJZLkotlin/jvm/functions/Function1;Lkotlin/coroutines/Continuation;ILjava/lang/Object;Ljava/lang/String;Ljava/util/List;Z)Ljava/lang/Object;''')


def transform_diagnostic(text):
    old = ('    invoke-static {v1, v8}, ' + AUTO +
           'ProviderPreferences;->checkPhotoResult(Ljava/lang/String;Ljava/lang/String;)V')
    if '# Restore provider after coroutine resumption' in text:
        return text
    if text.count(old) != 1:
        raise ValueError('Expected one attachment-result check')
    return text.replace(old, f'''    # Restore provider after coroutine resumption (p1 is then null).
    move-object/from16 v1, p0
    iget-object v1, v1, {AUTO}Runner;->settings:Lio/github/ewfefrs/g2snap/Settings;
    invoke-virtual {{v1}}, Lio/github/ewfefrs/g2snap/Settings;->getDeepSeekPackage()Ljava/lang/String;
    move-result-object v1
{old}''')


def apply(root):
    base = Path(root)/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation'
    changes = []
    for name, transform in [('Runner$deepSeek$2.smali', transform_opening), ('Runner.smali', transform_diagnostic)]:
        path = base/name
        original = path.read_bytes()
        text = original.decode('utf-8').replace('\r\n', '\n')
        updated = transform(text)
        if updated != text:
            changes.append((path, updated, '\r\n' if b'\r\n' in original else '\n'))
    for path, updated, newline in changes:
        path.write_text(updated, encoding='utf-8', newline=newline)


if __name__ == '__main__':
    apply(Path(__file__).resolve().parents[1])
