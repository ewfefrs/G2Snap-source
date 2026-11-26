package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.List;

/**
 * Screen controller of the glasses UI: decides what the glasses show (menu, chat keyboard, "thinking",
 * picture, paged answer, messages) from gestures and answers. Pure Java, no Android types.
 *
 * Threading: single-threaded by contract. The caller serializes every call (gestures, answers, errors),
 * and {@link Out} is invoked synchronously on the caller's thread.
 *
 * Gestures: 0 tap, 1 swipe up, 2 swipe down, 3 double tap. List taps arrive through {@link #onMenuPick}
 * because the menu and the chat keyboard are native lists on the glasses (the firmware scrolls them);
 * on CHAT they are key presses, elsewhere menu picks.
 */
final class GlassesUi {
    enum Screen { MENU, CHAT, THINKING, PICTURE, ANSWER, VOICE, MESSAGE }

    interface Out {
        void menu(String[] items);
        void text(String content);
        /** The chat keyboard page: a native list of keys under a header with the typed text (create or rebuild). */
        void keyboard(String header, String[] labels);
        /** Replaces only the keyboard header (the list keeps its focused row); no-op off the keyboard page. */
        void header(String content);
        void picture(byte[][] tiles);
        void askChat(String question);
        void startVoice();
        void disconnect();
    }

    static final String CHAT = "Чат";
    static final String VOICE = "Сказать голосом";
    static final String LAST = "Последний ответ";
    static final String DRAWING = "Рисунок";
    static final String DISCONNECT = "Отключить очки";
    static final String THINKING_TEXT = "Думаю… (Claude)";
    static final String DRAW_FAILED = "Рисунок не удалось построить";
    static final String MESSAGE_HINT = "2×тап — меню";
    static final String PAGE_HINT = "  свайп — листать";
    static final String LAST_PAGE_HINT = "  тап — меню";

    static final int MAX_CHARS = 1000, MAX_LINES = 9, CHARS_PER_LINE = 38;

    private final Out out;
    private Screen screen = Screen.MENU;
    private boolean connected;
    private String[] menuItems = new String[0];
    private ChatKeyboard.State keyboard = ChatKeyboard.initial();

    private String lastAnswer;
    private List<String> pages = new ArrayList<>();
    private int page;
    private byte[][] tiles;

    GlassesUi(Out out) {
        this.out = out;
    }

    Screen screen() { return screen; }

    String lastAnswer() { return lastAnswer; }

    void onConnected() {
        connected = true;
        showMenu();
    }

    /** The link is gone (dropped or released): nothing is sent until {@link #onConnected}; answers are only stored. */
    void onDisconnected() {
        connected = false;
        screen = Screen.MENU;
    }

    void onGesture(int type) {
        if (!connected) return;
        switch (screen) {
            case CHAT:   // swipes scroll the native key list in the firmware; key taps come via onMenuPick
                if (type == 3) showMenu();
                break;
            case THINKING: case VOICE:
                if (type == 3) showMenu();
                break;
            case PICTURE:
                if (type == 0) showAnswerPage(0);
                else if (type == 3) showMenu();
                break;
            case ANSWER: answerGesture(type); break;
            case MESSAGE:
                if (type == 0 || type == 3) showMenu();
                break;
            default: break;   // MENU is driven by onMenuPick
        }
    }

    /** A list tap: a key on CHAT, a menu item on MENU, ignored elsewhere. */
    void onMenuPick(int index) {
        if (!connected) return;
        if (screen == Screen.CHAT) { chatKey(index); return; }
        if (screen != Screen.MENU || index < 0 || index >= menuItems.length) return;
        switch (menuItems[index]) {
            case CHAT:
                keyboard = ChatKeyboard.typed(keyboard.text);   // typed text kept, main keys
                screen = Screen.CHAT;
                out.keyboard(keyboard.header(), keyboard.labels());
                break;
            case VOICE:
                screen = Screen.VOICE;
                out.startVoice();
                break;
            case LAST: showAnswerPage(0); break;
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
        if (split.drawJson != null) {
            try {
                tiles = DrawRaster.tiles(DrawRaster.render(DrawParser.parse(split.drawJson)));
            } catch (RuntimeException e) {
                tiles = null;
                note = DRAW_FAILED;
            }
        }
        String text = AnswerText.clean(split.text);
        if (note != null) text = text.isEmpty() ? note : note + "\n" + text;
        pages = AnswerText.pages(text, MAX_CHARS, MAX_LINES, CHARS_PER_LINE);
        page = 0;
        if (!connected) return;
        if (tiles != null) {
            screen = Screen.PICTURE;
            out.picture(tiles);
        } else {
            showAnswerPage(0);
        }
    }

    void onError(String message) {
        if (!connected) return;
        screen = Screen.MESSAGE;
        out.text((message == null ? "" : message) + "\n\n" + MESSAGE_HINT);
    }

    // ------------------------------------------------------------------ screens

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

    private void chatKey(int index) {
        ChatKeyboard.Result r = keyboard.select(index);
        keyboard = r.state;
        switch (r.action) {
            case CHANGED: case LIMIT: case EMPTY:
                out.header(keyboard.header());
                break;
            case KEYSET_CHANGED:
                out.keyboard(keyboard.header(), keyboard.labels());
                break;
            case SEND: {
                String question = keyboard.question();
                keyboard = ChatKeyboard.initial();
                screen = Screen.THINKING;
                out.text(THINKING_TEXT);
                out.askChat(question);
                break;
            }
            case BACK: showMenu(); break;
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
