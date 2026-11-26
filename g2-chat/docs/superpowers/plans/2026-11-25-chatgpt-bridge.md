# ChatGPT Bridge — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Android-приложение «G2 Bridge» управляет приложением ChatGPT через AccessibilityService; плагин G2 Chat отправляет вопросы в мост по `ws://127.0.0.1:8777` вместо OpenRouter.

**Architecture:** Kotlin-приложение в `android/` (ForegroundService с WebSocket-сервером + AccessibilityService). Логика протокола и разбора дерева доступности — чистые Kotlin-классы с JUnit-тестами на поддельном дереве. Плагин: новый `src/ai/bridge.ts`, остальная логика (колесо, reducer, экраны, sanitize, голос) переиспользуется.

**Tech Stack:** Kotlin, Android SDK (compileSdk 36, minSdk 30), Gradle wrapper (Kotlin DSL), `org.java-websocket:Java-WebSocket`, JUnit 4; плагин — TypeScript/Vitest как раньше.

**Spec:** `docs/2026-11-25-chatgpt-bridge-design.md` (и исходный `docs/2026-11-25-g2-chat-design.md` для ввода/экранов).

## Global Constraints

- Только loopback: сервер слушает `127.0.0.1:8777`, не `0.0.0.0`.
- Пакет ChatGPT: `com.openai.chatgpt`. Пакет моста: `com.example.g2bridge`.
- Протокол JSON (точно): плагин→мост `{t:"ask",id,text}`, `{t:"new-chat"}`, `{t:"cancel",id}`, `{t:"ping"}`; мост→плагин `{t:"status",id,state}` (`opening|sending|thinking`), `{t:"reply",id,text}`, `{t:"error",id,kind}`, `{t:"pong",ready}`. `kind ∈ no_service|no_app|ui_changed|timeout|locked|busy`.
- Ответ хранится по `id` и отдаётся повторно, если плагин переподключился и прислал `ask` с тем же `id` (не отправлять вопрос второй раз).
- Таймауты: ответ ChatGPT 120 с; «стабильный текст» 1.5 с.
- Все селекторы ChatGPT — только в `Selectors.kt`.
- Тексты для пользователя — по-русски.
- JDK: `C:\Program Files\Android\Android Studio\jbr`; SDK: `%LOCALAPPDATA%\Android\Sdk` (в `local.properties`).
- Коммиты заканчиваются `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Плагин ушёл в фон (ChatGPT на переднем плане) и WebSocket порвался — ответ всё равно доходит после переподключения. → тест в Task 1 (Kotlin) и Task 4 (TS).
2. Повторный `ask` с тем же `id` не отправляет вопрос в ChatGPT второй раз. → Task 1.
3. Второй `ask` во время выполнения первого → `error busy`, первый не ломается. → Task 1.
4. Специальные возможности выключены / ChatGPT не установлен → понятная ошибка, а не зависание. → Task 2, Task 3.
5. Ответ ещё печатается (стрим) — мост не возвращает обрывок. → Task 2 (детектор завершения).

---

### Task 1: Android-проект и мост протокола

**Files:** `android/` (settings.gradle.kts, build.gradle.kts, gradle wrapper, app/build.gradle.kts, AndroidManifest.xml), `android/app/src/main/java/com/example/g2bridge/{Protocol.kt, BridgeCore.kt, WsServer.kt, BridgeService.kt, MainActivity.kt}`, tests `android/app/src/test/java/com/example/g2bridge/BridgeCoreTest.kt`.

**Interfaces (produces):**
```kotlin
sealed interface Inbound { data class Ask(val id: String, val text: String); object NewChat; data class Cancel(val id: String); object Ping }
fun parseInbound(json: String): Inbound?          // null on garbage
fun encodeStatus(id: String, state: String): String; fun encodeReply(id: String, text: String): String
fun encodeError(id: String?, kind: String): String; fun encodePong(ready: Boolean): String
interface ChatDriver { fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit); fun newChat(done: (Result<Unit>) -> Unit); fun cancel(); val ready: Boolean }
class DriverError(val kind: String) : Exception(kind)
class BridgeCore(driver: ChatDriver, send: (String) -> Unit) { fun onMessage(json: String); fun onReconnect(send: (String) -> Unit) }
```

- [ ] Gradle wrapper + проект собирается: `cd android; ./gradlew.bat assembleDebug testDebugUnitTest` (JAVA_HOME = JBR).
- [ ] Тесты `BridgeCoreTest` (поддельный driver): ask → status… → reply; повторный ask с тем же id после ответа → тот же reply без второго `driver.ask`; ask во время выполнения → `error busy`; ошибка driver → `error kind`; reconnect во время выполнения → reply уходит в новый `send`; ping → pong(ready); мусорный JSON игнорируется.
- [ ] `WsServer` (Java-WebSocket) на `127.0.0.1:8777`, одно активное соединение (новое заменяет старое → `onReconnect`).
- [ ] `BridgeService` — foreground service (`specialUse`, уведомление «G2 Bridge работает»), держит WsServer и BridgeCore.
- [ ] `MainActivity` — статус: «Специальные возможности: вкл/выкл» (кнопка «Открыть настройки»), «ChatGPT установлен: да/нет», кнопка «Запустить мост». Русский текст.
- [ ] Commit.

### Task 2: Разбор дерева доступности ChatGPT (чистая логика)

**Files:** `Selectors.kt`, `ScreenModel.kt` (+ test `ScreenModelTest.kt`).

**Interfaces (produces):**
```kotlin
data class Node(val cls: String?, val text: String?, val desc: String?, val viewId: String?, val editable: Boolean, val clickable: Boolean, val children: List<Node>)
object Selectors { val sendLabels: List<Regex>; val stopLabels: List<Regex>; val newChatLabels: List<Regex>; val composerHints: List<Regex> }
fun findComposer(root: Node): Node?; fun findSend(root: Node): Node?; fun isGenerating(root: Node): Boolean; fun findNewChat(root: Node): Node?
fun lastAssistantText(root: Node, lastUserText: String): String?   // текст после последнего сообщения пользователя
class CompletionDetector(stableMs: Long = 1500) { fun update(nowMs: Long, generating: Boolean, text: String?): Boolean }  // true = готово
```
- [ ] Тесты на поддельных деревьях (en и ru подписи): находит поле, кнопку отправки (по desc «Send prompt»/«Send»/«Отправить»), stop («Stop»/«Остановить»); `lastAssistantText` берёт только ответ после последнего вопроса; `CompletionDetector` не завершает, пока generating или текст меняется; завершает через 1.5 с стабильности.
- [ ] Селекторы — стартовые догадки, помечены `// TODO: подтвердить снимком с телефона`.
- [ ] Commit.

### Task 3: AccessibilityService-драйвер

**Files:** `ChatGptDriver.kt` (реализует `ChatDriver`), `G2AccessibilityService.kt`, `res/xml/accessibility_config.xml`, `Snapshot.kt`, manifest/strings.

- [ ] Service: `typeAllMask`, `flagReportViewIds|flagRetrieveInteractiveWindows`, `canRetrieveWindowContent=true`, `packageNames` не ограничивать (нужен и Even app). Описание на русском, что делает сервис.
- [ ] `ChatGptDriver.ask`: нет сервиса → `no_service`; нет пакета → `no_app`; `KeyguardManager.isKeyguardLocked` → `locked`; открыть ChatGPT → ждать окно (10 с) → `findComposer` → `ACTION_SET_TEXT` → `findSend` → `ACTION_CLICK` (не нашли → `ui_changed`) → цикл 200 мс: `isGenerating` + `lastAssistantText` → `CompletionDetector` → done; 120 с → `timeout`. После ответа вернуть Even app на передний план (launch intent пакета, из которого пришёл последний запрос — запомнить пакет Even при старте; настраиваемо, по умолчанию вкл).
- [ ] `newChat`: открыть ChatGPT, `findNewChat` → click.
- [ ] `Snapshot.kt`: кнопка «Снимок ChatGPT» в MainActivity → дамп дерева активного окна ChatGPT в `Download/g2bridge-snapshot.txt` (класс, text, desc, viewId, флаги, отступы).
- [ ] `assembleDebug` проходит; APK в `android/app/build/outputs/apk/debug/`.
- [ ] Commit.

### Task 4: Плагин — клиент моста вместо OpenRouter

**Files:** create `src/ai/bridge.ts` (+ test); modify `src/main.ts`, `src/app/*` (убрать модели), `src/glasses/pages.ts`, `src/phone/settings.ts`, `src/storage.ts`, `app.json`, README. Delete `src/ai/openrouter.ts`, `src/ai/models.ts` (перенести `ChatError`/`ChatErrorKind`/`errorText` в `src/ai/errors.ts`).

**Interfaces (produces):**
```ts
type BridgeErrorKind = 'no_bridge' | 'no_service' | 'no_app' | 'ui_changed' | 'timeout' | 'locked' | 'busy'
// ChatErrorKind становится BridgeErrorKind | 'network' (сохранить для голоса Groq: 'no_key' | 'bad_key' | 'rate_limit' | 'network' | 'timeout')
class BridgeClient { constructor(opts: { url?: string; WebSocketImpl?: typeof WebSocket }); ask(id: string, text: string, onStatus?: (s: string) => void, signal?: AbortSignal): Promise<string>; newChat(): Promise<void>; status(): 'connected' | 'connecting' | 'down' }
const FORMAT_HINT: string   // «Отвечай по-русски, кратко, обычным текстом без markdown и LaTeX. Для примеров — первой строкой ответ, затем 1–3 шага.»
```
- [ ] Тесты с поддельным WebSocket: ask → reply; обрыв во время ожидания → переподключение (1 с, 2 с, … до 5 с) → повторный `ask` с тем же id → reply; моста нет 10 с → `no_bridge`; `error kind` → reject `ChatError(kind)`; abort → `cancel` отправлен, reject AbortError; первый вопрос нового чата получает `FORMAT_HINT + "\n\n" + text`, следующие — нет.
- [ ] `app.json`: whitelist `["ws://127.0.0.1:8777", "https://api.groq.com"]` (OpenRouter убрать).
- [ ] Меню: «Новый чат», «Продолжить» (пункт «Модель» убрать); «Новый чат» шлёт `new-chat`. Шапка: «ChatGPT». Ожидание: «Думаю… (ChatGPT)».
- [ ] Тексты ошибок: `no_bridge` «Открой G2 Bridge на телефоне», `no_service` «Включи G2 Bridge в Спец. возможностях», `no_app` «ChatGPT не найден на телефоне», `ui_changed` «Интерфейс ChatGPT изменился», `timeout` «ChatGPT долго отвечает, тап — повторить», `locked` «Разблокируй телефон, тап — повторить», `busy` «Подожди, ChatGPT ещё отвечает». Retryable: timeout, locked, no_bridge.
- [ ] Телефонная страница: блок «Мост G2 Bridge: подключён/нет» вместо ключа OpenRouter; ключ Groq остаётся.
- [ ] `npx vitest run`, `npx tsc --noEmit`, `npm run build`, `npx evenhub pack app.json dist -o g2-chat.ehpk`.
- [ ] README: установка APK, включение спец. возможностей, «Снимок ChatGPT», риски.
- [ ] Commit.
