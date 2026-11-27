package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Screen controller of the glasses UI: decides what the glasses show (menu, chat input, "thinking",
 * picture, paged answer, messages) from gestures and answers. Pure Java, no Android types.
 *
 * Threading: single-threaded by contract. The caller serializes every call (gestures, answers, errors),
 * and {@link Out} is invoked synchronously on the caller's thread.
 *
 * Gestures: text-page events via {@link #onGesture} (0 tap, 1 swipe up, 2 swipe down, 3 double tap),
 * system events via {@link #onSys} (0 tap, 3 double tap, 9 long press), menu list taps via {@link #onMenuPick}.
 * A tap, double tap or long press means the same on every screen whichever kind reports it
 * ({@link #onTap}); the caller drops the copy of one touch reported by both kinds, and the link drops the
 * bare system tap that follows a page change or an image fragment.
 * CHAT is a full-screen text page driven by {@link SliderInput} (EvenStudy blocks + slider).
 * OPTIONS: an answer headed «ВАРИАНТЫ» (the question was incomplete) is a native list of the
 * tasks Claude found + «Отмена»; a pick asks Claude to solve that task, together with the original
 * question ({@link Prompts#chatChosen}).
 * {@link #onForeground}: the glasses came back to this app; the current screen is sent again.
 * VOICE: the pick shows {@link #VOICE_TEXT} and calls {@link Out#startVoice} (Even QuickNote, see EvenVoice);
 * the transcript comes back as {@link #onVoiceText} («Вопрос: …») and is sent by {@link #voiceAsk}
 * (THINKING + {@link Prompts#chat}); a double tap in between cancels it.
 */
final class GlassesUi {
    enum Screen { MENU, CHAT, THINKING, PICTURE, ANSWER, VOICE, MESSAGE, OPTIONS }

    interface Out {
        void menu(String[] items);
        void text(String content);
        void picture(byte[][] tiles);
        /** Starts a chat job with this full prompt ({@link Prompts#chat} / {@link Prompts#chatChosen}). */
        void askChat(String prompt);
        void startVoice();
        void disconnect();
    }

    static final String CHAT = "Чат";
    static final String VOICE = "Сказать голосом";
    static final String LAST = "Последний ответ";
    static final String DRAWING = "Рисунок";
    static final String DISCONNECT = "Отключить очки";
    static final String THINKING_TEXT = "Думаю… (Claude)";
    static final String VOICE_TEXT = "Открываю Even…\nСкажи заметку голосом (QuickNote)";
    static final String QUESTION = "Вопрос: ";
    static final String DRAW_FAILED = "Рисунок не удалось построить";
    static final String MESSAGE_HINT = "2×тап — меню";
    static final String PAGE_HINT = "  свайп — листать";
    static final String LAST_PAGE_HINT = "  тап — меню";
    static final String OPTIONS_HEADER = "ВАРИАНТЫ:", CANCEL = "Отмена";

    static final int MAX_CHARS = 1000, MAX_LINES = 9, CHARS_PER_LINE = 38;
    static final int MAX_OPTIONS = 5, OPTION_CHARS = 64;
    /** "1) task", "1. task", "1 — task" (also "-", "–"), the number optionally in bold: "**1)** task". */
    private static final Pattern OPTION = Pattern.compile("^\\s*(?:\\*\\*)?\\s*\\d{1,2}\\s*(?:\\)|\\.|—|–|-)\\s*(?:\\*\\*)?\\s*(.+?)\\s*$");
    /** Markdown before a header word: "**", "#", ">", "-", "_" and spaces. */
    private static final Pattern LEAD = Pattern.compile("^[\\s*#>_\\-]+");
    static final String OPTIONS_WORD = "ВАРИАНТЫ";
    /** The header «ВАРИАНТЫ» may be any of the first this many non-empty lines. */
    static final int HEADER_LINES = 3;

    private final Out out;
    /** Word suggestions for the chat input; learns every question sent. */
    private final WordSuggest words;
    private Screen screen = Screen.MENU;
    private boolean connected;
    private String[] menuItems = new String[0];
    private SliderInput.State chat;

    private String lastAnswer;
    private List<String> pages = new ArrayList<>();
    private int page;
    private byte[][] tiles;
    /** Full task texts of the last ВАРИАНТЫ answer (null: it was a normal answer). */
    private List<String> options;
    /** The question the next answer belongs to (set when a question is sent), or null. */
    private String asked;
    /** The question the current options were found for ("" if unknown, e.g. a photo answer). */
    private String optionsQuestion = "";
    /** The text of the MESSAGE screen (for {@link #onForeground}). */
    private String message = "";
    /** A voice question shown as «Вопрос: …», waiting for {@link #voiceAsk}; null: none. */
    private String voiceQuestion;
    /** What the VOICE screen shows (for {@link #onForeground}). */
    private String voiceShown = VOICE_TEXT;

    GlassesUi(Out out) {
        this(out, new WordSuggest());
    }

    GlassesUi(Out out, WordSuggest words) {
        this.out = out;
        this.words = words;
        this.chat = SliderInput.initial(words);
    }

    /** The word suggestions source (learned words are persisted by the caller). */
    WordSuggest words() { return words; }

    Screen screen() { return screen; }

    String lastAnswer() { return lastAnswer; }

    /** The task texts of the last ВАРИАНТЫ answer, or null. */
    List<String> options() { return options == null ? null : new ArrayList<>(options); }

    /** The chat input state (kept across menu visits; reset after a send). */
    SliderInput.State chat() { return chat; }

    void onConnected() {
        connected = true;
        showMenu();
    }

    /** The link is gone (dropped or released): nothing is sent until {@link #onConnected}; answers are only stored. */
    void onDisconnected() {
        connected = false;
        screen = Screen.MENU;
    }

    /** A text-page event: 1 / 2 swipes (CHAT, ANSWER), 0 tap and 3 double tap as {@link #onTap}. */
    void onGesture(int type) {
        if (!connected) return;
        if (type == 0 || type == 3) { onTap(type); return; }
        if (type != 1 && type != 2) return;
        if (screen == Screen.CHAT) chatResult(chat.onSwipe(type == 1 ? -1 : 1));
        else if (screen == Screen.ANSWER) answerGesture(type);
    }

    /** A system event: 0 tap, 3 double tap, 9 long press as {@link #onTap}; other types are ignored. */
    void onSys(int type) {
        if (!connected) return;
        if (type == 0 || type == 3 || type == 9) onTap(type);
    }

    /**
     * A tap (0), double tap (3) or long press (9), from a text-page or a system event. CHAT: the input;
     * ANSWER: next page / menu; PICTURE: tap = its text; MESSAGE: tap = menu; everywhere but MENU a double
     * tap opens the menu. MENU and OPTIONS take their taps as list picks ({@link #onMenuPick}).
     */
    void onTap(int type) {
        if (!connected) return;
        switch (screen) {
            case CHAT:
                if (type == 0) chatResult(chat.onTap());
                else if (type == 3) chatResult(chat.onDouble());
                else if (type == 9) chatResult(chat.onLong());
                break;
            case VOICE:
                if (type == 3) { voiceQuestion = null; showMenu(); }   // also cancels a heard question
                break;
            case THINKING: case OPTIONS:
                if (type == 3) showMenu();
                break;
            case PICTURE:
                if (type == 0) showAnswerPage(0);
                else if (type == 3) showMenu();
                break;
            case ANSWER:
                if (type == 0 || type == 3) answerGesture(type);
                break;
            case MESSAGE:
                if (type == 0 || type == 3) showMenu();
                break;
            default: break;   // MENU is driven by onMenuPick
        }
    }

    /** The glasses show this app again (system event 4): send the current screen again (the page may be gone). */
    void onForeground() {
        if (!connected) return;
        switch (screen) {
            case MENU: showMenu(); break;
            case CHAT: out.text(chat.render()); break;
            case THINKING: out.text(THINKING_TEXT); break;
            case PICTURE:
                if (tiles != null) out.picture(tiles); else showAnswerPage(0);
                break;
            case ANSWER: showAnswerPage(page); break;
            case VOICE: out.text(voiceShown); break;   // never a second voice run
            case MESSAGE: out.text(message); break;
            case OPTIONS:
                if (options != null) showOptions(); else showMenu();
                break;
            default: break;
        }
    }

    /** A list tap: a menu item on MENU, a task (or «Отмена») on OPTIONS, ignored elsewhere. */
    void onMenuPick(int index) {
        if (!connected) return;
        if (screen == Screen.OPTIONS) { optionPick(index); return; }
        if (screen != Screen.MENU || index < 0 || index >= menuItems.length) return;
        switch (menuItems[index]) {
            case CHAT:
                chat = chat.reopened();   // typed text kept, «дальше» selected
                screen = Screen.CHAT;
                out.text(chat.render());
                break;
            case VOICE:
                screen = Screen.VOICE;
                voiceQuestion = null;
                voiceShown = VOICE_TEXT;
                out.text(VOICE_TEXT);
                out.startVoice();
                break;
            case LAST:
                if (options != null) showOptions();
                else showAnswerPage(0);
                break;
            case DRAWING:
                if (tiles != null) {
                    screen = Screen.PICTURE;
                    out.picture(tiles);
                }
                break;
            case DISCONNECT: out.disconnect(); break;
            default: break;
        }
    }

    /** A Claude answer (photo, chat or voice). Always remembered; shown at once once the glasses are connected. */
    void onAnswer(String rawAnswer) {
        String raw = rawAnswer == null ? "" : rawAnswer;
        lastAnswer = raw;
        DrawParser.Split split = DrawParser.split(raw);
        tiles = null;
        String note = null;
        String text = AnswerText.clean(split.text);
        if (split.drawJson != null) {
            try {
                // «тап — решение» in the corner only when a tap really opens a solution text.
                tiles = DrawRaster.tiles(DrawRaster.render(DrawParser.parse(split.drawJson), !text.isEmpty()));
            } catch (RuntimeException e) {
                tiles = null;
                note = DRAW_FAILED;
            }
        }
        if (note != null) text = text.isEmpty() ? note : note + "\n" + text;
        pages = AnswerText.pages(text, MAX_CHARS, MAX_LINES, CHARS_PER_LINE);
        page = 0;
        List<String> found = parseOptions(split.text);
        options = found.isEmpty() ? null : found;
        if (options != null) { tiles = null; optionsQuestion = asked == null ? "" : asked; }
        asked = null;
        if (!connected) return;
        if (options != null) {
            showOptions();
        } else if (tiles != null) {
            screen = Screen.PICTURE;
            out.picture(tiles);
        } else {
            showAnswerPage(0);
        }
    }

    /**
     * The transcript of a voice note. Blank: ignored. Connected: VOICE shows «Вопрос: …»; the caller
     * calls {@link #voiceAsk} a moment later. Not connected: kept for {@link #voiceAsk} all the same.
     */
    void onVoiceText(String text) {
        String q = text == null ? "" : text.trim();
        if (q.isEmpty()) return;
        voiceQuestion = q;
        if (!connected) return;
        screen = Screen.VOICE;
        voiceShown = QUESTION + q;
        out.text(voiceShown);
    }

    /**
     * Sends the voice question of {@link #onVoiceText} as a chat question (THINKING while connected).
     * Nothing if there is none (cancelled by a double tap, or already sent).
     */
    void voiceAsk() {
        String q = voiceQuestion;
        voiceQuestion = null;
        if (q == null) return;
        words.learn(q);
        asked = q;
        if (connected) {
            screen = Screen.THINKING;
            out.text(THINKING_TEXT);
        }
        out.askChat(Prompts.chat(q));
    }

    void onError(String message) {
        if (!connected) return;
        screen = Screen.MESSAGE;
        this.message = (message == null ? "" : message) + "\n\n" + MESSAGE_HINT;
        out.text(this.message);
    }

    /**
     * The tasks of a clarify answer. The header is one of the first {@link #HEADER_LINES} non-empty lines
     * that starts with «ВАРИАНТЫ» (any case, colon optional, markdown such as "**", "#" stripped). After it
     * up to {@link #MAX_OPTIONS} lines "1) task" / "1. task" / "1 — task" / "**1)** task"; an unnumbered
     * line right after an option (no blank line between) continues it; other lines are skipped.
     * Empty: a normal answer.
     */
    static List<String> parseOptions(String answer) {
        List<String> out = new ArrayList<>();
        if (answer == null) return out;
        String[] lines = answer.replace("\r", "").split("\n");
        int header = -1;
        for (int i = 0, seen = 0; i < lines.length && seen < HEADER_LINES; i++) {
            if (lines[i].trim().isEmpty()) continue;
            seen++;
            if (isHeader(lines[i])) { header = i; break; }
        }
        if (header < 0) return out;
        boolean open = false;   // the previous line was (part of) an option
        for (int i = header + 1; i < lines.length; i++) {
            String line = lines[i].trim();
            if (line.isEmpty()) { open = false; continue; }
            Matcher m = OPTION.matcher(line);
            if (m.matches()) {
                if (out.size() == MAX_OPTIONS) break;
                String task = unbold(m.group(1));
                open = !task.isEmpty();
                if (open) out.add(task);
            } else if (open) {
                String more = unbold(line);
                if (!more.isEmpty()) out.set(out.size() - 1, out.get(out.size() - 1) + " " + more);
            }
        }
        return out;
    }

    private static boolean isHeader(String line) {
        String s = LEAD.matcher(line.trim()).replaceFirst("");
        return s.regionMatches(true, 0, OPTIONS_WORD, 0, OPTIONS_WORD.length());
    }

    /** Drops "**" at either end of a task line. */
    private static String unbold(String s) {
        String t = s.trim();
        while (t.startsWith("**")) t = t.substring(2).trim();
        while (t.endsWith("**")) t = t.substring(0, t.length() - 2).trim();
        return t;
    }

    /** A list row: at most {@link #OPTION_CHARS} chars, cut with «…». */
    static String optionLabel(String task) {
        String s = task.trim();
        int n = s.codePointCount(0, s.length());
        if (n <= OPTION_CHARS) return s;
        return s.substring(0, s.offsetByCodePoints(0, OPTION_CHARS - 1)).trim() + "…";
    }

    // ------------------------------------------------------------------ screens

    private void showOptions() {
        screen = Screen.OPTIONS;
        String[] items = new String[options.size() + 1];
        for (int i = 0; i < options.size(); i++) items[i] = optionLabel(options.get(i));
        items[options.size()] = CANCEL;
        out.menu(items);
    }

    private void optionPick(int index) {
        if (index < 0 || index > options.size()) return;
        if (index == options.size()) { showMenu(); return; }   // «Отмена»
        String task = options.get(index);
        screen = Screen.THINKING;
        asked = optionsQuestion;   // a second ВАРИАНТЫ answer still belongs to the original question
        out.text(THINKING_TEXT);
        out.askChat(Prompts.chatChosen(optionsQuestion, task));
    }

    private void showMenu() {
        screen = Screen.MENU;
        List<String> items = new ArrayList<>();
        items.add(CHAT);
        items.add(VOICE);
        if (lastAnswer != null) items.add(LAST);
        if (tiles != null) items.add(DRAWING);
        items.add(DISCONNECT);
        menuItems = items.toArray(new String[0]);
        out.menu(menuItems.clone());
    }

    private void chatResult(SliderInput.Result r) {
        chat = r.state;
        switch (r.action) {
            case CHANGED: out.text(chat.render()); break;
            case SEND:
                words.learn(r.text);
                chat = SliderInput.initial(words, r.state.letter);   // «буквы» keeps its last letter
                asked = r.text;
                screen = Screen.THINKING;
                out.text(THINKING_TEXT);
                out.askChat(Prompts.chat(r.text));
                break;
            case MENU: showMenu(); break;
            default: break;
        }
    }

    private void answerGesture(int type) {
        switch (type) {
            case 1: if (page > 0) showAnswerPage(page - 1); break;
            case 2: if (page < pages.size() - 1) showAnswerPage(page + 1); break;
            case 0:
                if (page < pages.size() - 1) showAnswerPage(page + 1);
                else showMenu();
                break;
            case 3: showMenu(); break;
            default: break;
        }
    }

    /** Page text padded to MAX_LINES lines so the "n/m" footer always sits on the last line. */
    private void showAnswerPage(int p) {
        screen = Screen.ANSWER;
        page = Math.max(0, Math.min(p, pages.size() - 1));
        StringBuilder sb = new StringBuilder(pages.get(page));
        int lines = 1;
        for (int i = 0; i < sb.length(); i++) if (sb.charAt(i) == '\n') lines++;
        for (; lines < MAX_LINES; lines++) sb.append('\n');
        boolean last = page == pages.size() - 1;
        sb.append('\n').append(page + 1).append('/').append(pages.size()).append(last ? LAST_PAGE_HINT : PAGE_HINT);
        out.text(sb.toString());
    }
}
