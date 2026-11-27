"""Apply the provider hooks to the executable apktool source (idempotent)."""
from pathlib import Path
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt_text import expand, write_prompts_java

ROOT = Path(__file__).resolve().parents[1]
PKG = 'Lio/github/ewfefrs/g2snap/'
AUTO = PKG + 'automation/'
CORE = PKG + 'core/'


def school_prompt(text):
    template = expand('school-detailed.txt')
    if '{N}' not in template:
        raise ValueError('School prompt must retain the photo-count placeholder')
    start = text.index('.method static constructor <clinit>()V')
    end = text.index('.end method', start)
    body = text[start:end]
    body, count = re.subn(r'(?m)^    const-string v0, "(?:[^"\\]|\\.)*"$',
                         lambda _: '    const-string v0, ' + json.dumps('\n' + template + '\n', ensure_ascii=True), body)
    if count != 1:
        raise ValueError(f'Expected one default prompt constant, found {count}')
    return text[:start] + body + text[end:]


def method(text, signature, body):
    pattern = r'(?m)^\.method ' + re.escape(signature) + r'\n.*?^\.end method'
    text, count = re.subn(pattern, lambda _: '.method ' + signature + '\n' + body.strip('\n') + '\n.end method', text, flags=re.S | re.M)
    if count != 1:
        raise ValueError(f'Expected exactly one method: {signature}, found {count}')
    return text


def patch(path, transform):
    p = ROOT / path
    data = p.read_bytes()
    old = data.decode('utf-8').replace('\r\n', '\n')
    new = transform(old)
    if new != old:
        p.write_text(new, encoding='utf-8', newline='\r\n' if b'\r\n' in data else '\n')


def settings(text):
    text = text.replace('const-string v1, "max_chars"\n\n    const/16 v2, 0xbb8',
                        'const-string v1, "max_chars"\n\n    const/4 v2, 0x0')
    # Unlimited for every run, including installations with an old saved limit.
    text = method(text, 'public final getMaxChars()I', '''
    .locals 1
    const/4 v0, 0x0
    return v0
''')
    text = method(text, 'public final setMaxChars(I)V', f'''
    .locals 2
    iget-object v0, p0, {PKG}Settings;->p:Landroid/content/SharedPreferences;
    invoke-interface {{v0}}, Landroid/content/SharedPreferences;->edit()Landroid/content/SharedPreferences$Editor;
    move-result-object v0
    const-string v1, "max_chars"
    const/4 p1, 0x0
    invoke-interface {{v0, v1, p1}}, Landroid/content/SharedPreferences$Editor;->putInt(Ljava/lang/String;I)Landroid/content/SharedPreferences$Editor;
    invoke-interface {{v0}}, Landroid/content/SharedPreferences$Editor;->apply()V
    return-void
''')
    start = text.index('    .line 47\n')
    end = text.index('    .line 49\n', start)
    part = text[start:end].replace('const/4 v3, 0x5', 'const/4 v3, 0x0').replace('const/16 v4, 0x3c', 'const/16 v4, 0x0')
    # The compiler reuses v4 as the upper bound for quietSec later in the constructor.
    part = part.replace('    # restore quiet upper bound\n    const/16 v4, 0x0\n', '')
    part = part.rstrip() + '\n\n    # restore quiet upper bound\n    const/16 v4, 0x3c\n\n'
    text = text[:start] + part + text[end:]
    if 'getProviderPreferences()' not in text:
        text += f'\n.method public final getProviderPreferences()Landroid/content/SharedPreferences;\n    .locals 1\n    iget-object v0, p0, {PKG}Settings;->p:Landroid/content/SharedPreferences;\n    return-object v0\n.end method\n'
    for name, prefix in [('signature', 'sig_'), ('learned', 'learn_')]:
        text = method(text, f'public final {name}({CORE}Target;){CORE}NodeSignature;', f'''
    .locals 5
    iget-object v0, p0, {PKG}Settings;->p:Landroid/content/SharedPreferences;
    invoke-virtual {{p0}}, {PKG}Settings;->getDeepSeekPackage()Ljava/lang/String;
    move-result-object v1
    invoke-virtual {{p1}}, {CORE}Target;->name()Ljava/lang/String;
    move-result-object v2
    const-string v3, "{prefix}"
    invoke-static {{v0, v1, v2, v3}}, {AUTO}ProviderPreferences;->read(Landroid/content/SharedPreferences;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    sget-object v1, {CORE}NodeSignature;->Companion:{CORE}NodeSignature$Companion;
    invoke-virtual {{v1, v0}}, {CORE}NodeSignature$Companion;->parse(Ljava/lang/String;){CORE}NodeSignature;
    move-result-object v0
    return-object v0
''')
    for name, prefix in [('setSignature', 'sig_'), ('setLearned', 'learn_')]:
        text = method(text, f'public final {name}({CORE}Target;{CORE}NodeSignature;)V', f'''
    .locals 5
    iget-object v0, p0, {PKG}Settings;->p:Landroid/content/SharedPreferences;
    invoke-virtual {{p0}}, {PKG}Settings;->getDeepSeekPackage()Ljava/lang/String;
    move-result-object v1
    invoke-virtual {{p1}}, {CORE}Target;->name()Ljava/lang/String;
    move-result-object v2
    const-string v3, "{prefix}"
    const/4 v4, 0x0
    if-eqz p2, :empty
    invoke-virtual {{p2}}, {CORE}NodeSignature;->serialize()Ljava/lang/String;
    move-result-object v4
    :empty
    invoke-static {{v0, v1, v2, v3, v4}}, {AUTO}ProviderPreferences;->write(Landroid/content/SharedPreferences;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
    return-void
''')
    text = method(text, 'public final getUploadSignal()Z', f'''
    .locals 1
    invoke-static {{p0}}, {AUTO}ProviderPreferences;->getSignal({PKG}Settings;)Z
    move-result v0
    return v0
''')
    text = method(text, 'public final forgetLearned()V', f'''
    .locals 1
    iget-object v0, p0, {PKG}Settings;->p:Landroid/content/SharedPreferences;
    invoke-static {{v0}}, {AUTO}ProviderPreferences;->forgetLearned(Landroid/content/SharedPreferences;)V
    return-void
''')
    return method(text, 'public final setUploadSignal(Z)V', f'''
    .locals 0
    invoke-static {{p0, p1}}, {AUTO}ProviderPreferences;->setSignal({PKG}Settings;Z)V
    return-void
''')


def finder(text):
    for name, hook, has_input in [('sendButton', 'send', True), ('attachButton', 'attach', True), ('newChatButton', 'newChat', False)]:
        args = CORE + 'UiSnapshot;Ljava/lang/String;' + (CORE + 'UiNode;' if has_input else '')
        sig = f'public final {name}({args}){CORE}UiNode;'
        if f'{name}Legacy(' not in text:
            text = text.replace('.method ' + sig, '.method ' + sig.replace(name + '(', name + 'Legacy('), 1)
            regs = 'p0, p1, p2, p3' if has_input else 'p0, p1, p2'
            text += f'\n.method {sig}\n    .locals 1\n    invoke-static {{{regs}}}, {AUTO}ProviderUi;->{hook}({CORE}Finder;{args}){CORE}UiNode;\n    move-result-object v0\n    return-object v0\n.end method\n'
    if 'attachmentsLegacy(' not in text:
        sig = f'public final attachments({CORE}UiSnapshot;Ljava/lang/String;{CORE}UiNode;Ljava/util/Collection;){CORE}Finder$Attachments;'
        text = text.replace('.method ' + sig, '.method ' + sig.replace('attachments(', 'attachmentsLegacy('), 1)
        text += f'\n.method {sig}\n    .locals 1\n    invoke-static {{p0, p1, p2, p3, p4}}, {AUTO}ProviderUi;->attachments({CORE}Finder;{CORE}UiSnapshot;Ljava/lang/String;{CORE}UiNode;Ljava/util/Collection;){CORE}Finder$Attachments;\n    move-result-object v0\n    return-object v0\n.end method\n'
    return text


def labels(text):
    for kind in ('SEND', 'ATTACH', 'ATTACH_PHOTOS', 'COPY', 'NEW_CHAT'):
        text = method(text, f'public final get{kind}()Ljava/util/List;', f'''
    .locals 2
    sget-object v0, {CORE}UiLabels;->{kind}:Ljava/util/List;
    const-string v1, "{kind}"
    invoke-static {{v0, v1}}, {AUTO}ProviderUi;->labels(Ljava/util/List;Ljava/lang/String;)Ljava/util/List;
    move-result-object v0
    return-object v0
''')
    return text


def runner(text):
    if '# provider pre-send baseline' not in text:
        anchor = f'    invoke-virtual {{v1, v4, v0, v12}}, {CORE}Finder;->promptsInChat({CORE}UiSnapshot;Ljava/lang/String;Ljava/lang/String;)I'
        if text.count(anchor) != 1:
            raise ValueError('Expected the snapshot before the real Send click')
        text = text.replace(anchor, f'''    # provider pre-send baseline
    invoke-static {{v15, v4, v0}}, {AUTO}ProviderMonitor;->beforeSend({AUTO}Runner;{CORE}UiSnapshot;Ljava/lang/String;)V

''' + anchor, 1)
    wait_args = f'Ljava/lang/String;{CORE}AnswerWatcher;Ljava/util/List;Lkotlin/coroutines/Continuation;'
    text = method(text, f'private final waitAnswer({wait_args})Ljava/lang/Object;', f'''
    .locals 1
    invoke-static {{p0, p1, p2, p3, p4}}, {AUTO}ProviderMonitor;->waitForAnswer({AUTO}Runner;{wait_args})Ljava/lang/Object;
    move-result-object v0
    return-object v0
''')
    send_args = 'Ljava/lang/String;Ljava/lang/String;Ljava/util/List;JILkotlin/coroutines/Continuation;'
    text = method(text, f'private final confirmSent({send_args})Ljava/lang/Object;', f'''
    .locals 1
    invoke-static/range {{p0 .. p7}}, {AUTO}ProviderMonitor;->confirmSent({AUTO}Runner;{send_args})Ljava/lang/Object;
    move-result-object v0
    return-object v0
''')
    text = method(text, f'private final sample({CORE}UiSnapshot;Ljava/lang/String;){CORE}AnswerWatcher$Sample;', f'''
    .locals 1
    invoke-static {{p1, p2}}, {AUTO}ProviderSignals;->sample({CORE}UiSnapshot;Ljava/lang/String;){CORE}AnswerWatcher$Sample;
    move-result-object v0
    return-object v0
''')
    copy_args = f'Ljava/lang/String;Ljava/lang/String;{CORE}UiSnapshot;Lkotlin/coroutines/Continuation;'
    if 'copyAnswerOriginal(' not in text:
        old = f'private final copyAnswer({copy_args})Ljava/lang/Object;'
        text = text.replace('.method ' + old, '.method public final copyAnswerOriginal(' + copy_args + ')Ljava/lang/Object;', 1)
        text += f'''\n.method {old}
    .locals 1
    invoke-static {{p0, p1, p2, p3, p4}}, {AUTO}ProviderAnswer;->copy({AUTO}Runner;{copy_args})Ljava/lang/Object;
    move-result-object v0
    return-object v0
.end method
'''
    # ChatGPT's accessibility tree contains only the viewport, never a whole long message.
    start = text.index('.method public final copyAnswerOriginal(')
    end = text.index('.end method', start)
    body = text[start:end]
    # Register allocation varies between builds. Keep the original extractor receiver as arg 1.
    body = re.sub(r'invoke-virtual (\{[^}]+\}), ' + re.escape(CORE) + r'AnswerExtractor;->(complete|extract)\(',
                  lambda m: 'invoke-static ' + m[1] + ', ' + AUTO + 'ProviderAnswer;->' + m[2] + '(' + CORE + 'AnswerExtractor;', body)
    text = text[:start] + body + text[end:]
    if 'ProviderPreferences;->uploadWait' not in text:
        begin = text.index('    const-wide/16 v13, 0x190', text.index('.method private final waitPhotos('))
        end = text.index('    :goto_1', begin)
        text = text[:begin] + f'''    move/from16 v17, v12
    iget-object v11, v0, {AUTO}Runner;->settings:{PKG}Settings;
    invoke-static {{v11, v10}}, {AUTO}ProviderPreferences;->uploadWait({PKG}Settings;I)J
    move-result-wide v14

''' + text[end:]
        # check the result before the old branch can continue with only the prompt
        begin = text.index('    .local v8, "result":Ljava/lang/String;', text.index('.method private final waitPhotos('))
        end = begin + len('    .local v8, "result":Ljava/lang/String;')
        text = text[:end] + f'\n    invoke-static {{v1, v8}}, {AUTO}ProviderPreferences;->checkPhotoResult(Ljava/lang/String;Ljava/lang/String;)V\n' + text[end:]
    # Search controls differ between providers. Only DeepSeek has this known switch.
    # Upgrade an older hook which inspected the suspend argument (null on resumption).
    old_guard = f'    invoke-static/range {{p1 .. p1}}, {AUTO}ProviderPolicy;->isDeepSeek(Ljava/lang/String;)Z'
    new_guard = f'''    move-object/from16 v0, p0
    iget-object v0, v0, {AUTO}Runner;->settings:{PKG}Settings;
    invoke-virtual {{v0}}, {PKG}Settings;->getDeepSeekPackage()Ljava/lang/String;
    move-result-object v0
    invoke-static {{v0}}, {AUTO}ProviderPolicy;->isDeepSeek(Ljava/lang/String;)Z'''
    text = text.replace(old_guard, new_guard)
    start = text.index('.method private final searchOff(')
    locals_end = text.index('\n', text.index('    .locals ', start))
    if ':provider_search' not in text[start:text.index('.end method', start)]:
        text = text[:locals_end] + f'''
    move-object/from16 v0, p0
    iget-object v0, v0, {AUTO}Runner;->settings:{PKG}Settings;
    invoke-virtual {{v0}}, {PKG}Settings;->getDeepSeekPackage()Ljava/lang/String;
    move-result-object v0
    invoke-static {{v0}}, {AUTO}ProviderPolicy;->isDeepSeek(Ljava/lang/String;)Z
    move-result v0
    if-nez v0, :provider_search
    sget-object v0, Lkotlin/Unit;->INSTANCE:Lkotlin/Unit;
    return-object v0
    :provider_search
''' + text[locals_end:]
    start = text.index('.method private final waitPhotos(')
    end = text.index('.end method', start)
    if '# provider expected attachment count' not in text[start:end]:
        at = text.index('\n', text.index('    invoke-direct/range {v0 .. v16}', start))
        text = text[:at] + f'''
    # provider expected attachment count
    move/from16 v2, p3
    iput v2, v0, {AUTO}Runner$waitPhotos$result$1;->$expectedCount:I
''' + text[at:]
    start = text.index('.method static final pressSend$lambda$0(')
    end = text.index('.end method', start)
    if ':provider_ready' not in text[start:end]:
        at = text.index('\n', text.index('    move-result-object v7', start))
        text = text[:at] + f'''
    invoke-static {{p6, p0, v7}}, {AUTO}ProviderUi;->uploadBlocked({CORE}UiSnapshot;Ljava/lang/String;{CORE}UiNode;)Z
    move-result v0
    if-eqz v0, :provider_ready
    const/4 v0, 0x0
    return-object v0
    :provider_ready
''' + text[at:]
    return text


def photo_loop(text):
    cls = AUTO + 'Runner$waitPhotos$result$1;'
    if '.field $expectedCount:I' not in text:
        text = text.replace('.field final synthetic $k:I', '.field $expectedCount:I\n\n.field final synthetic $k:I', 1)
        at = text.index('\n', text.index(f'    iput-object v1, v15, {cls}->L$0:'))
        text = text[:at] + f'\n    iget v2, v0, {cls}->$expectedCount:I\n    iput v2, v15, {cls}->$expectedCount:I\n' + text[at:]
    begin = text.index('    .line 336\n', text.index('.method public final invokeSuspend('))
    end = text.index('    .line 337\n', begin)
    # v7 holds the result; following code still needs constants v8=1, v9=0.
    text = text[:begin] + f'''    .line 336
    iget-object v7, v0, {AUTO}Runner$waitPhotos$result$1;->$names:Ljava/util/List;
    invoke-interface {{v7}}, Ljava/util/List;->size()I
    move-result v11
    iget v10, v0, {cls}->$expectedCount:I
    invoke-virtual {{v6}}, {CORE}Finder$Attachments;->getNamed()I
    move-result v8
    invoke-virtual {{v6}}, {CORE}Finder$Attachments;->getThumbs()I
    move-result v9
    iget-object v7, v0, {AUTO}Runner$waitPhotos$result$1;->$pkg:Ljava/lang/String;
    invoke-static {{v7, v8, v9, v10, v11}}, {AUTO}ProviderPolicy;->photosVisible(Ljava/lang/String;IIII)Z
    move-result v7
    const/4 v8, 0x1
    const/4 v9, 0x0

''' + text[end:]
    # Old goto_1 was just the visibility merge point. Keep label for compatibility.
    return text


def settings_activity(text):
    start = text.index('.method protected onCreate(Landroid/os/Bundle;)V')
    end = text.index('.end method', start)
    if 'EngineSettingsUi;->attach' not in text[start:end]:
        at = text.rindex('    return-void', start, end)
        text = text[:at] + f'    invoke-static {{p0}}, {AUTO}EngineSettingsUi;->attach(Landroid/app/Activity;)V\n\n' + text[at:]
    start = text.index('.method private final save()V')
    end = text.index('.end method', start)
    if 'EngineSettingsUi;->save' not in text[start:end]:
        at = text.rindex('    return-void', start, end)
        text = text[:at] + f'    invoke-static {{p0}}, {AUTO}EngineSettingsUi;->save(Landroid/app/Activity;)V\n\n' + text[at:]
    return text


patch('app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali', settings)
patch('app-smali/smali_classes2/io/github/ewfefrs/g2snap/core/Finder.smali', finder)
patch('app-smali/smali_classes2/io/github/ewfefrs/g2snap/core/UiLabels.smali', labels)
patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali', runner)
patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner$waitPhotos$result$1.smali', photo_loop)
patch('app-smali/smali_classes5/io/github/ewfefrs/g2snap/SettingsActivity.smali', settings_activity)
patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Share.smali',
      lambda t: t.replace('    const v5, 0x10008001', f'    invoke-static {{v2}}, {AUTO}ProviderPolicy;->shareFlags(Ljava/lang/String;)I\n    move-result v5'))

# Replace visible labels only; binary class names, enum identities and prefs stay stable.
def visible_label(m):
    line = m[0]
    line = line.replace('"pkgИИ-приложение"', '"pkgDeepSeek"').replace('"btnTestИИ-приложение"', '"btnTestDeepSeek"')
    if re.search(r'const-string [^,]+, "(?:pkg|btnTest)DeepSeek"', line):
        return line
    if 'DeepSeek' not in line and 'ИИ-приложение' not in line:
        return line
    line = line.replace('DeepSeek', 'ИИ-приложение')
    line = re.sub(r'\\u([0-9a-fA-F]{4})', lambda u: chr(int(u[1], 16)), line)
    for before, after in [('ответ ИИ-приложение', 'ответ ИИ-приложения'),
                          ('Ответ ИИ-приложение', 'Ответ ИИ-приложения'),
                          ('ИИ-приложение ушёл', 'ИИ-приложение ушло'),
                          ('ИИ-приложение не ответил', 'ИИ-приложение не ответило'),
                          ('ИИ-приложение ответил', 'ИИ-приложение ответило'),
                          ('ИИ-приложение не принял', 'ИИ-приложение не приняло'),
                          ('ИИ-приложение не открылся', 'ИИ-приложение не открылось'),
                          ('ИИ-приложение не установлен', 'ИИ-приложение не установлено'),
                          ('ИИ-приложение не отправил', 'ИИ-приложение не отправило'),
                          ('ИИ-приложение отправил', 'ИИ-приложение отправило'),
                          ('ИИ-приложение занят', 'ИИ-приложение занято'),
                          ('нет ответа ИИ-приложение', 'нет ответа ИИ-приложения'),
                          ('поле ИИ-приложение', 'поле ИИ-приложения'),
                          ('поля ввода ИИ-приложение', 'поля ввода ИИ-приложения'),
                          ('чата ИИ-приложение', 'чата ИИ-приложения')]:
        line = re.sub(re.escape(before) + r'(?![А-Яа-я])', after, line)
    return line

for folder in ('smali_classes2', 'smali_classes4', 'smali_classes5'):
    for p in (ROOT / 'app-smali' / folder / 'io/github/ewfefrs/g2snap').rglob('*.smali'):
        patch(p.relative_to(ROOT), lambda t: re.sub(r'(?m)^(    const-string [^\n]+)$', visible_label, t))

DRAW_NOTE = 'К промпту автоматически добавляются правила рисунков для очков'


def settings_layout(t):
    t = t.replace('Сколько максимум ждать ответ ИИ-приложение, секунд', 'Пауза без признаков работы, секунд (Thinking продолжает ожидание)')
    t = t.replace('Ответ готов, если текст на экране не меняется столько секунд', 'Готовность проверяется автоматически по состоянию чата. Thinking и генерация ожидаются до 30 минут; ошибки остаются в G2 Snap.')
    t = t.replace('android:id="@id/quiet" android:inputType=', 'android:id="@id/quiet" android:visibility="gone" android:inputType=')
    t = t.replace('android:id="@id/swErrorsGlasses" android:text=', 'android:id="@id/swErrorsGlasses" android:visibility="gone" android:text=')
    t = t.replace('в конце отправки открывается новый чат', 'после успешной передачи открывается новый чат')
    # Keep resource IDs stable: only visible text is translated to provider-neutral labels.
    t = t.replace('@id/pkgИИ-приложение', '@id/pkgDeepSeek').replace('@id/btnTestИИ-приложение', '@id/btnTestDeepSeek')
    t = re.sub(r'android:text="([^"]*)"', lambda m: 'android:text="' + m[1].replace('DeepSeek', 'ИИ-приложение') + '"', t)
    t = t.replace('Пакет ИИ-приложение', 'Пакет ИИ-приложения').replace('Промпт для ИИ-приложение', 'Промпт для ИИ-приложения')
    t = t.replace('чате ИИ-приложение', 'чате ИИ-приложения')
    note = '<TextView android:text="' + DRAW_NOTE + '" style="@style/Hint" />'
    if note not in t:
        anchor = '<Button android:id="@id/btnResetPrompt"'
        at = t.index(anchor)
        line_start = t.rindex('\n', 0, at) + 1
        indent = t[line_start:at]
        t = t[:line_start] + indent + note + '\n' + t[line_start:]
    t = t.replace('Выключать «Поиск» в ИИ-приложение', 'Выключать «Поиск» в DeepSeek')
    return t.replace('Через сколько секунд после последнего снимка отправлять', 'Пауза после последнего снимка, секунд (0 — сразу)')

patch('app-smali/res/layout/activity_settings.xml', settings_layout)
patch('app-smali/res/values/strings.xml', lambda t: t.replace('G2 Snap: DeepSeek → очки', 'G2 Snap: ИИ → очки')
      .replace('в DeepSeek', 'в ИИ-приложении')
      .replace('Служба работает только после нажатия «Отправить» (или во время обучения кнопок)',
               'Служба работает при ручной и автоматической отправке или во время обучения кнопок'))
def photo_prompt(text):
    # A custom prompt saved in Settings has no drawing rules: Prompts.photo appends them.
    return method(school_prompt(text), 'public final build(Ljava/lang/String;I)Ljava/lang/String;', f'''
    .locals 1
    .param p1, "template"    # Ljava/lang/String;
    .param p2, "photoCount"    # I
    const-string v0, "template"
    invoke-static {{p1, v0}}, Lkotlin/jvm/internal/Intrinsics;->checkNotNullParameter(Ljava/lang/Object;Ljava/lang/String;)V
    invoke-static {{p1, p2}}, {PKG}glasses/Prompts;->photo(Ljava/lang/String;I)Ljava/lang/String;
    move-result-object v0
    return-object v0
''')


patch('app-smali/smali_classes2/io/github/ewfefrs/g2snap/core/Prompt.smali', photo_prompt)
write_prompts_java()
def fresh_capture(text):
    signature = '.method public static final captureNow(Landroid/accessibilityservice/AccessibilityService;ILjava/util/Set;)Lio/github/ewfefrs/g2snap/automation/LiveSnapshot;'
    start = text.index(signature)
    end = text.index('.end method', start)
    body = text[start:end]
    if '# fresh accessibility capture' in body:
        return text
    anchor = '    move-object/from16 v1, p0\n'
    if body.count(anchor) != 1:
        raise ValueError('Expected one capture service entry')
    body = body.replace(anchor, f'''    # fresh accessibility capture
    invoke-static/range {{p0 .. p0}}, {AUTO}UiFreshness;->beforeCapture(Landroid/accessibilityservice/AccessibilityService;)V

''' + anchor, 1)
    return text[:start] + body + text[end:]

patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/LiveKt.smali', fresh_capture)

def virtual_descendants(text):
    start = text.index('.method private static final convert(')
    end = text.index('.end method', start)
    body = text[start:end]
    if '# visible virtual descendants' in body:
        return text
    anchor = '''    const/16 v0, 0x5a

    if-ge v3, v0, :cond_3

    invoke-virtual {v1}, Landroid/view/accessibility/AccessibilityNodeInfo;->isVisibleToUser()Z

    move-result v0

    if-eqz v0, :cond_3'''
    if body.count(anchor) != 1:
        raise ValueError('Expected one subtree visibility guard')
    body = body.replace(anchor, f'''    # visible virtual descendants
    invoke-static {{v3}}, {AUTO}UiFreshness;->descend(I)Z
    move-result v0
    if-eqz v0, :cond_3''', 1)
    return text[:start] + body + text[end:]

patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/LiveKt.smali', virtual_descendants)

def display_ready(text):
    return method(text, 'private final screenUsable()Z', f'''
    .locals 1
    iget-object v0, p0, {AUTO}Runner;->power:Landroid/os/PowerManager;
    invoke-virtual {{v0}}, Landroid/os/PowerManager;->isInteractive()Z
    move-result v0
    if-eqz v0, :display_unusable
    iget-object v0, p0, {AUTO}Runner;->keyguard:Landroid/app/KeyguardManager;
    invoke-virtual {{v0}}, Landroid/app/KeyguardManager;->isKeyguardLocked()Z
    move-result v0
    if-nez v0, :display_unusable
    iget-object v0, p0, {AUTO}Runner;->svc:{AUTO}SnapService;
    invoke-static {{v0}}, {AUTO}ScreenReadiness;->displayOn(Landroid/content/Context;)Z
    move-result v0
    return v0
    :display_unusable
    const/4 v0, 0x0
    return v0
''')

patch('app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali', display_ready)
print('Provider engine hooks applied')

from patch_lifecycle import apply as apply_lifecycle
apply_lifecycle(ROOT)
print('Lifecycle outcome hooks applied')

from patch_autosend import apply as apply_autosend
apply_autosend(ROOT)
print('Background autosend hooks applied')

from patch_zoom import apply as apply_zoom
apply_zoom(ROOT)
print('Wide-angle camera hooks applied')

from patch_share import apply as apply_share
apply_share(ROOT)
print('Verified shared-photo boundary applied')
