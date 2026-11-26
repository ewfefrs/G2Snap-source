# G2Snap: прямой вывод на очки, рисунки и чат — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** G2Snap выводит ответы на очки G2 напрямую по BLE (как «Сечения»), рисует рисунки по блоку `g2draw` от Claude, даёт чат с очков (колесо символов) и голос через штатную заметку Even.

**Architecture:** Новый Java-код в `src/io/github/ewfefrs/g2snap/glasses/` (собирается в `classes8.dex` скриптом `scripts/build-fix.ps1`). Чистая логика (протокол, колесо, очистка/страницы текста, разбор и растеризация рисунка, контроллер экранов очков) — без android.* и с JVM-тестами в `test/` (как существующие Python-тесты, компилирующие Java). Android-часть (BLE-связь, служба очков, хуки в движке и на главном экране, голос через Even) — тонкая, проверяется сборкой, эмулятором где возможно и на телефоне по adb.

**Tech Stack:** Java 11 (javac `--release 11`), Android SDK 36.1 android.jar, d8, apktool, Python `unittest` для запуска JVM-тестов, adb (телефон SM-S918B подключён).

**Spec:** `docs/superpowers/specs/2026-11-26-g2snap-direct-glasses-design.md`

## Global Constraints

- Пакет нового кода: `io.github.ewfefrs.g2snap.glasses`. Исполняемые изменения — только в `src/` и `app-smali/` (+ `scripts/patch_*.py` для хуков); `app-java/` — только для чтения.
- Нейросеть — приложение Claude `com.anthropic.claude` через существующий движок (ProviderClaude/ProviderAnswer); без API и сторонних сервисов речи.
- BLE-протокол — как в «Сечениях» (`D:\EvenStudy-Pause-2026-10-18\figures-android\src\io\github\ewfefrs\g2fig\{G2Link,Proto}.java`): правая дужка, сетка 2×2 плиток 288×144, 4 бит, UUID записи `00002760-08c2-11e1-9073-0e8ac72e5401`, уведомлений `…5402`.
- Экран очков 576×288. Глифы `⌫ ⏎ 🎤 ✓` не рисуются; кириллица, цифры, `× ÷ √ − ●` — рисуются. Подписи колеса: `OK`, `<-`, `_`, `abc`, `123`.
- Рисунок статичный, без вращения. Блок рисунка — ```` ```g2draw ```` с JSON-схемой из спеки (`v,kind,points,segments,dashed,bold,polygons,circles,angles,labels,axes,plots,view`).
- Запасной путь Teleprompt сохраняется: настройка «Вывод на очки: напрямую / через Teleprompt» (по умолчанию «напрямую»).
- Тексты для пользователя — по-русски.
- Сборка: `scripts/build-fix.ps1` с новым именем выхода `G2Snap-2.9-glasses.apk`; существующие APK не перезаписывать.
- Коммиты заканчиваются `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Работа — на ветке `feature/direct-glasses`; незакоммиченные изменения, бывшие в `main` до начала, коммитятся отдельным первым коммитом «chore: snapshot pre-existing work» (ничего не удалять).

## Review Focus

1. Приложение Even не остановлено → очки не находятся: понятная подсказка на телефоне с кнопкой «Остановить Even» (открывает сведения о приложении), а не бесконечный поиск. → Task 7.
2. Ответ на фото пришёл, а очки не подключены → ответ сохраняется как «Последний ответ» и показывается при подключении; если вывод «напрямую» и очков нет 10 с — путь Teleprompt. → Task 6, Task 7.
3. Блок `g2draw` битый/пустой/огромный → текст решения всё равно показан, на месте рисунка «Рисунок не удалось построить». → Task 4.
4. Очень длинный ответ (> 2000 символов, формулы LaTeX/markdown) → очищен и разбит на страницы, каждая ≤ лимита текстового слоя. → Task 3.
5. Голос: заметка не появилась за 60 с, Even не остановился или очки не вернулись → G2Snap всё равно пытается переподключиться и показывает на телефоне и очках, что случилось; очки не остаются «висеть» у Even молча. → Task 8.

---

### Task 1: Ветка, сохранение прежней работы, сборка

**Files:** Modify: `.gitignore` (добавить `g2-chat/node_modules/`, `g2-chat/dist/`, `g2-chat/*.ehpk`, `g2-chat/android/app/build/`, `g2-chat/android/.gradle/`, `g2-chat/android/local.properties`).

- [ ] **Step 1:** `git checkout -b feature/direct-glasses`; закоммитить ранее незакоммиченные изменения и неотслеживаемые исходники (`src/`, `scripts/`, `test/`, `stubs/`, `docs/`, `g2lock-app/` без apk, `prompts/`, `PATCHES.md`, `ENGINE.md`, `RELIABILITY-AUDIT-2026-10-23.md`, `app-smali/` исходники; **без** `*.apk`, `build/`, `app-smali/build/`, `EgeTracker/`, `interview-prep/`) одним коммитом «chore: snapshot pre-existing work». `g2-chat/` (без артефактов) — отдельным коммитом «chore: add G2 Chat prototype (reference)».
- [ ] **Step 2:** Базовая проверка до изменений: `python -m unittest discover -s test -p 'test_*.py'` — записать число и результат; `scripts/build-fix.ps1 -Out G2Snap-2.9-baseline.apk` собирается (APK не коммитить).
- [ ] **Step 3:** Commit `.gitignore`.

### Task 2: Протокол и BLE-связь с очками (порт из «Сечений»)

**Files:**
- Create: `src/io/github/ewfefrs/g2snap/glasses/Proto.java`, `src/io/github/ewfefrs/g2snap/glasses/GlassesLink.java`
- Test: `test/test_glasses_proto.py` (компилирует `Proto.java` и запускает Java-проверки, по образцу существующих `test/test_*.py`)

**Interfaces:**
- Produces:
  ```java
  final class Proto {   // всё из g2fig/Proto.java + новое:
    static byte[] createText(int magic, String content);      // полноэкранный текстовый слой (захват событий), как text-объект в createPage
    static byte[] rebuildText(int magic, String content);     // CMD_REBUILD с одним текстовым слоем
    static byte[] createList(int magic, String[] items); static byte[] rebuildList(int magic, String[] items);
    static byte[] rebuildImages(int magic); static byte[] image(int magic,int tile,int session,int total,int fragment,byte[] data);
    static int[] parseEvent(byte[] payload);                  // {kind(1 list,2 text,3 sys), eventType, listIndex}
  }
  public final class GlassesLink {
    public interface Listener { void status(String s); void gesture(int type); void menuPick(int index); void ready(); void lost(); }
    public GlassesLink(Context ctx, Listener l);
    public void connect(); public void disconnect();          // disconnect освобождает обе дужки (для голоса через Even)
    public boolean connected();
    public void menu(String[] items); public void text(String content); public void show(byte[][] tiles, Runnable done);
  }
  ```
- Gesture types: 0 тап, 1 свайп вверх, 2 свайп вниз, 3 двойной тап (как SDK).

- [ ] **Step 1:** Скопировать `Proto.java`/`G2Link.java` из «Сечений» в новый пакет (`G2Link` → `GlassesLink`, публичный API выше, `lost()` при разрыве).
- [ ] **Step 2: Тесты** `test_glasses_proto.py`: байты `createList(0x10, {"A","B"})`, `rebuildImages(0x11)`, `image(...)` совпадают с выводом исходного `g2fig/Proto.java` на тех же входах (скомпилировать оба, сравнить); `createText`/`rebuildText` содержат строку UTF-8 и поле размера 576×288 и флаг захвата событий; `parseEvent` разбирает: тап по списку с индексом 2 → `{1,0,2}`, свайп вниз по тексту → `{2,2,…}`, двойной тап → `{3,3,…}`, отсутствующий тип → 0.
- [ ] **Step 3:** Запуск: `python -m unittest test.test_glasses_proto -v` — сначала FAIL (нет классов), затем PASS.
- [ ] **Step 4:** `scripts/build-fix.ps1 -Out G2Snap-2.9-glasses.apk` собирает APK (при необходимости поправить скрипт, чтобы компилировался новый пакет); `dexdump` по `classes8.dex` находит `Lio/github/ewfefrs/g2snap/glasses/GlassesLink;`; все тесты PASS (базовое число из Task 1 + новые).
- [ ] **Step 5:** Commit `feat(glasses): BLE protocol and link ported from Sechenia`.

### Task 3: Колесо символов и текст ответа (порт из G2 Chat)

**Files:** Create: `src/io/github/ewfefrs/g2snap/glasses/{Wheel.java, AnswerText.java}`; Test: `test/test_glasses_text.py`.

**Interfaces:**
```java
final class Wheel {  // порт g2-chat/src/input/wheel.ts
  enum Action { NONE, SEND, DELETE_ONLY }
  static final class State { final String text; final boolean abc; final int pos; }
  static State initial();                     // num, на '1'
  static State move(State s, int dir);        // по кругу
  static Object[] press(State s);             // {State next, Action}; SEND только при непустом trim(text)
  static String render(State s, int window);  // "[x]" вокруг текущего, подписи OK/<-/_/abc/123, без пустых глифов
}
final class AnswerText {   // порт g2-chat/src/text/{sanitize,paginate}.ts
  static String clean(String raw);            // markdown/LaTeX → простой текст (все правила и тесты sanitize.ts)
  static List<String> pages(String text, int maxChars, int maxLines, int charsPerLine);
}
```
Порядок колеса `num` (без «Голос»): `OK <- 0 1 2 3 4 5 6 7 8 9 + − × ÷ = ( ) . ^ √ % x _ ? abc`; `abc`: `OK <- а…я(с ё) _ a…z 123`.
- [ ] **Step 1: Тесты:** перенести кейсы из `g2-chat/src/input/wheel.test.ts` (кроме mic) и `g2-chat/src/text/{sanitize,paginate}.test.ts` (включая `2\times3`→`2×3`, `\frac12`→`1/2`, `\sqrt[3]{8}`→`3√(8)`, `(2)*(3)*(4)` без изменений, `$5 и $10` без изменений); Review Focus 4: текст 5000 символов → все страницы ≤ `maxChars` (1000) и ≤ 9 строк по 38 символов, склейка без пробелов = исходник.
- [ ] **Step 2:** RED → реализация → GREEN (`python -m unittest test.test_glasses_text -v`).
- [ ] **Step 3:** Commit `feat(glasses): symbol wheel and answer text cleanup/pagination`.

### Task 4: Рисунок `g2draw`: разбор и растеризация в 4 плитки

**Files:** Create: `src/io/github/ewfefrs/g2snap/glasses/{Drawing.java, DrawParser.java, DrawRaster.java, Font5x7.java, Bmp4.java}`; Test: `test/test_glasses_draw.py`.

**Interfaces:**
```java
final class DrawParser { static final class Split { final String text; final String drawJson; }
  static Split split(String answer);                 // вырезает первый ```g2draw … ``` блок; text — остальное
  static Drawing parse(String json) throws IllegalArgumentException; }  // свой мини-JSON-парсер (без org.json, чтобы JVM-тест шёл без Android)
final class DrawRaster { static int[] render(Drawing d);   // 576*288 значений 0..15
  static byte[][] tiles(int[] px); }                  // 4 BMP (TL,TR,BL,BR) в формате плиток «Сечений»
```
- Рендер: 3D → проекция по `view` (yaw/pitch, по умолчанию 30/20), затем общий масштаб с полями 16 px; 2D → по `axes` или по ограничивающему прямоугольнику. Линии: обычные 15 (яркость), `dashed` штрих 6/4, `bold` толщина 2; `polygons.fill` — штриховка 45° с шагом 6, яркость 8; подписи — `Font5x7` (A–Z, А–Я, a–z, 0–9, `° ' . , − + = ( ) √ π`), масштаб 2, со смещением от точки наружу; `plots` — функция `fn` (поддержать `+ - * / ^ ( ) x sin cos tan sqrt abs pi e` и числа), шаг 1 px; `angles` — дуга радиуса 14 + подпись.
- Формат BMP: как у `g2fig`/`add_assets.py` (4-bit, 288×144, палитра 16 серых) — сверить байт-в-байт с одной плиткой из `figures-android/assets/figs/v1/p1/q/t0.bmp` по заголовку.
- [ ] **Step 1: Тесты:** `split` находит блок в середине текста и возвращает текст без него; ответ без блока → `drawJson == null`; битый JSON / отсутствует `points` / > 60 точек → `IllegalArgumentException` (Review Focus 3); куб 3D: все 8 вершин внутри 576×288 с полями ≥ 16; пунктир даёт «разрывы» на линии; график `x^2` в осях [-2,2]×[0,4] проходит через пиксель вершины параболы; заголовок BMP = заголовку `t0.bmp` из «Сечений» (первые 118 байт, кроме размера данных если отличается).
- [ ] **Step 2:** RED → реализация → GREEN. Также сохранить в `build/draw-samples/*.png` (через тест-хелпер на чистой Java) превью куба с сечением, треугольника с углом и параболы — для глаз ревьюера.
- [ ] **Step 3:** Commit `feat(glasses): g2draw parser and 4-bit tile renderer`.

### Task 5: Промпты: раздел «Рисунок» и промпт чата

**Files:** Modify: `prompts/school-detailed.txt`; Create: `prompts/chat.txt`, `src/io/github/ewfefrs/g2snap/glasses/Prompts.java`; Test: `test/test_glasses_prompts.py`.

- `school-detailed.txt`: новый раздел «РИСУНОК» в конце: добавляй блок ```` ```g2draw ```` **только** если задание требует построения/рисунка (стереометрия, планиметрия с чертежом, «постройте график/сечение», рисунок в условии); точная JSON-схема с примером (правильная треугольная пирамида с сечением), правила: координаты по условию; невидимые рёбра — `dashed`; искомое — `bold`; сечение — `polygons` с `fill:true`; ≤ 40 точек; подписи вершин как в условии; блок — после решения; кроме блока — никакого кода. Сохранить `{N}` и прежние правила.
- `chat.txt`: «Реши/ответь по шагам, кратко, по-русски, обычным текстом без markdown и LaTeX; первой строкой — ответ; если просят построить фигуру/график — добавь блок g2draw по схеме…» (та же схема, общий фрагмент вынести в один файл `prompts/draw-rules.txt`, вставляемый в оба при сборке — `patch_engine.py` уже вставляет `school-detailed.txt`, расширить).
- `Prompts.chat(String question)` возвращает текст промпта чата + вопрос (`"\n\nВопрос: "+question`).
- [ ] **Step 1: Тесты:** `school-detailed.txt` содержит `{N}`, «РИСУНОК», «g2draw», «dashed», «fill»; `chat.txt` содержит «g2draw»; оба содержат один и тот же текст из `draw-rules.txt`; `Prompts.chat("2+2")` заканчивается на `Вопрос: 2+2`; пример JSON в правилах проходит `DrawParser.parse` (Task 4).
- [ ] **Step 2:** RED → GREEN; `scripts/patch_engine.py` вставляет обновлённый промпт (проверка: тест существующего промпта в `test/` проходит).
- [ ] **Step 3:** Commit `feat(prompts): drawing rules and chat prompt`.

### Task 6: Контроллер экранов очков (чистая логика)

**Files:** Create: `src/io/github/ewfefrs/g2snap/glasses/GlassesUi.java`; Test: `test/test_glasses_ui.py`.

**Interfaces:**
```java
final class GlassesUi {
  enum Screen { MENU, CHAT, THINKING, PICTURE, ANSWER, VOICE, MESSAGE }
  interface Out { void menu(String[] items); void text(String content); void picture(byte[][] tiles);
                  void askChat(String question); void startVoice(); void disconnect(); }
  GlassesUi(Out out);
  void onConnected(); void onGesture(int type); void onMenuPick(int index);
  void onAnswer(String rawAnswer);          // и для фото, и для чата
  void onError(String message);             // «Claude не ответил…», «Заметка не найдена» и т.п.
  Screen screen(); String lastAnswer();
}
```
Меню: `["Чат","Сказать голосом","Последний ответ","Рисунок","Отключить очки"]` («Рисунок» — только если в последнем ответе был рисунок; «Последний ответ» — только если он есть).
Переходы: MENU тап→пункт; CHAT: вверх/вниз → `Wheel.move`, тап → `Wheel.press` (SEND → `askChat(text)`, THINKING «Думаю… (Claude)»), двойной → MENU; THINKING: всё игнорируется, кроме двойного → MENU (ответ потом всё равно сохранится); `onAnswer` → `DrawParser.split` → если рисунок разобрался → PICTURE (тап → ANSWER), иначе ANSWER (страницы `AnswerText`; если блок был, но битый — первая строка «Рисунок не удалось построить»); ANSWER: вверх/вниз — страницы, тап — следующая страница/MENU на последней, двойной → MENU; MENU «Сказать голосом» → `startVoice()`; «Отключить очки» → `disconnect()`.
- [ ] **Step 1: Тесты** (поддельный `Out`, записывающий вызовы): все переходы выше; Review Focus 2: `onAnswer` до `onConnected` — сохраняется, после `onConnected` пункт «Последний ответ» есть и показывает его; двойной SEND не шлёт второй `askChat`; рендер страницы ответа содержит номер `1/3`; на экране ввода колесо не содержит пустых глифов.
- [ ] **Step 2:** RED → GREEN. Commit `feat(glasses): glasses screen controller`.

### Task 7: Служба очков и встраивание в G2Snap

**Files:** Create: `src/io/github/ewfefrs/g2snap/glasses/{GlassesService.java, GlassesUiHooks.java, Delivery.java}`; Modify: `app-smali/AndroidManifest.xml` (BLUETOOTH_SCAN `neverForLocation`, BLUETOOTH_CONNECT, служба), `scripts/patch_glasses.py` (новый идемпотентный патчер хуков, вызываемый из `build-fix.ps1`), `src/.../automation/EngineSettingsUi.java` (переключатель «Вывод на очки: напрямую / через Teleprompt», pref `glasses_direct`, по умолчанию true).

**Interfaces:**
```java
public final class Delivery {
  /** Хук перед Runner.toEven: true = ответ выведен напрямую (Teleprompt пропускается). */
  public static boolean deliver(Context ctx, String answer);
}
public final class GlassesService extends Service {   // держит GlassesLink + GlassesUi; askChat → движок
  public static void connect(Context c); public static boolean isConnected();
}
```
- Хуки (минимальные, в smali через `patch_glasses.py`, по образцу `patch_zoom.py`):
  1. В Runner перед шагом доставки в Even (`toEven`): `if (Delivery.deliver(ctx, answer)) → завершить задание успешно`. При `glasses_direct=false` — false. При true и очках не подключённых: `GlassesService.connect`, ждать до 10 с; не подключились → false (Teleprompt) и ответ сохраняется как последний (Review Focus 2).
  2. Главный экран (`MainActivity`, как `FixZoom`): кнопка-«пилюля» «Очки» в верхнем ряду: серый — не подключены, зелёный — подключены; тап → `GlassesService.connect`; если «Очки не найдены» — диалог «Остановите приложение Even» с кнопкой, открывающей `Settings.ACTION_APPLICATION_DETAILS_SETTINGS` для `com.even.sg` (Review Focus 1).
  3. Чат: `askChat(question)` → задание движка с текстом без фото (`SnapRequest` без фото и промптом `Prompts.chat(question)`; выяснить по `app-java/.../Runner.java`, `Sender.java`, какой `Mode` и путь допускает 0 фото; если ни один — добавить в `Delivery`/хуке ветку «текстовое задание» с пропуском шагов вложений). Ответ → `GlassesUi.onAnswer`. Ошибка движка → `onError(текст ошибки движка)`.
- Пакет Even на телефоне: `com.even.sg` (проверено `pm list packages`).
- [ ] **Step 1:** Тесты `test/test_glasses_hooks.py` (как существующие проверки smali-хуков текстом): патчер идемпотентен (двойной запуск не дублирует вызовы), вызов `Delivery.deliver` стоит ровно перед вызовом `toEven`, кнопка «Очки» добавляется в `onCreate` MainActivity; `EngineSettingsUi` содержит «Вывод на очки».
- [ ] **Step 2:** RED → реализация → GREEN; полный набор тестов PASS.
- [ ] **Step 3:** Сборка `scripts/build-fix.ps1 -Out G2Snap-2.9-glasses.apk`; установка на телефон `adb install -r G2Snap-2.9-glasses.apk` (данные сохраняются; хеш записать). Проверка на телефоне (пользователь рядом, Even остановлен): «Очки» → подключение → меню на очках; фото задания с геометрией → на очках рисунок, тап → решение; фото обычного задания → текст; «Чат» → `2+2` → `OK` → ответ. Снимки экрана телефона `adb exec-out screencap -p` в `build/phone-nov26/`.
- [ ] **Step 4:** Commit `feat(glasses): direct glasses output, chat and main-screen button`.

### Task 8: Голос через заметку Even

**Files:** Create: `src/io/github/ewfefrs/g2snap/glasses/{EvenVoice.java, EvenVoicePolicy.java}`, `docs/device-dumps/even-notes-*.xml`, `docs/device-dumps/app-info-stop-*.xml`; Test: `test/test_even_voice.py`.

**Interfaces:**
```java
final class EvenVoicePolicy {   // чистая логика по деревьям доступности (узлы из существующего LiveSnapshot)
  static String newestNote(List<NodeText> notesScreen);         // текст самой новой заметки или null
  static boolean isNew(String note, String previous);
  static NodeRef stopButton(List<NodeText> appInfoScreen);      // «Остановить»/«Принудительно остановить»/«Force stop»
  static NodeRef confirmStop(List<NodeText> dialog);            // «ОК»/«Остановить»
}
final class EvenVoice { void run(Context ctx, GlassesLink link, java.util.function.Consumer<String> onText, java.util.function.Consumer<String> onError); }
```
- [ ] **Step 1: Снимки с телефона** (adb, пользователь рядом): открыть Even → раздел заметок со списком (≥ 1 заметка) → `adb shell uiautomator dump` → `docs/device-dumps/even-notes-list.xml`; открыть одну заметку → `even-notes-detail.xml`; «Сведения о приложении» Even → `app-info-stop.xml`; нажать «Остановить» → диалог → `app-info-stop-dialog.xml` (затем «Отмена»). Подписи/ID — из этих снимков.
- [ ] **Step 2: Тесты** на этих XML (разбор в `NodeText`): `newestNote` возвращает текст верхней/последней заметки; `isNew` false для той же; `stopButton` и `confirmStop` находят кнопки на русском и английском.
- [ ] **Step 3:** `EvenVoice.run`: показать на очках «Открываю Even… Сделай заметку голосом» → `link.disconnect()` → запомнить последнюю заметку (если Even уже открывался — иначе null) → запустить Even (`getLaunchIntentForPackage("com.even.sg")`) → ждать подключения (по экрану Even, до 30 с) → ждать новую заметку (до 60 с, опрос 1 с через службу доступности) → текст → `onText` → остановить Even через «Сведения о приложении» (кнопки из Policy, подтверждение) → вернуться в G2Snap → `link.connect()` с повтором до 3 раз по 5 с. Любая ошибка/тайм-аут → всё равно шаги «остановить Even → подключиться», затем `onError` с причиной (Review Focus 5). Подключить к `GlassesUi.startVoice` → `onText` = `askChat`.
- [ ] **Step 4:** RED → GREEN; сборка, установка, проверка на телефоне: «Сказать голосом» → заметка «сколько будет семь умножить на восемь» → на очках ответ `56`.
- [ ] **Step 5:** Commit `feat(glasses): voice question via Even note`.
