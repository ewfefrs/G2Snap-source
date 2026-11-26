package io.github.ewfefrs.g2snap.glasses;

/**
 * Chat question keyboard for the glasses, shown as a native list (the firmware scrolls it with
 * swipes; a tap reports the row) under a text header with the typed text — the EvenStudy
 * WordKeyboard mechanic. Pure and immutable: every select returns a new state.
 *
 * Key sets: MAIN (digits, operators, Знаки, Буквы, Стереть, Отправить, Назад), SIGNS,
 * LETTERS (five letter groups) and GROUP n (that group's letters; picking one stays there).
 */
final class ChatKeyboard {
    enum Level { MAIN, SIGNS, LETTERS, GROUP }

    /**
     * CHANGED: only the text/hint changed (update the header); KEYSET_CHANGED: other keys
     * (rebuild the list); SEND: {@link State#question()} is ready; BACK: leave to the menu;
     * LIMIT / EMPTY: refused, the header carries the hint; IGNORED: not a key.
     */
    enum Action { CHANGED, KEYSET_CHANGED, SEND, BACK, LIMIT, EMPTY, IGNORED }

    static final int MAX_CODE_POINTS = 200, HEADER_TAIL = 70;

    static final String SIGNS_KEY = "Знаки", LETTERS_KEY = "Буквы", DEL = "Стереть", SEND = "Отправить",
            BACK = "Назад", SPACE = "Пробел", TO_DIGITS = "К цифрам", TO_ABC = "К алфавиту";
    static final String PREFIX = "Вопрос: ", EMPTY_HINT = "Пусто — наберите вопрос", LIMIT_HINT = "Слишком длинно";

    private static final String[] MAIN = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
        "+", "−", "×", "÷", "=", SIGNS_KEY, LETTERS_KEY, DEL, SEND, BACK};
    private static final String[] SIGNS = {"(", ")", ".", ",", "^", "√", "%", "x", "y", "/", ":", "?", SPACE, TO_DIGITS};
    private static final String[] GROUPS = {"абвгдеё", "жзийклм", "нопрсту", "фхцчшщъ", "ыьэюя"};
    private static final String[] LETTERS = {"А—Ё", "Ж—М", "Н—У", "Ф—Ъ", "Ы—Я", SPACE, DEL, TO_DIGITS, SEND};

    private ChatKeyboard() {}

    static State initial() { return new State("", Level.MAIN, 0, null); }

    /** MAIN key set with the given text (reopening the chat keeps what was typed). */
    static State typed(String text) { return new State(text == null ? "" : text, Level.MAIN, 0, null); }

    static final class State {
        final String text;
        final Level level;
        /** Letter group 0..4 when level is GROUP. */
        final int group;
        /** Header hint after a refused key, else null. */
        final String hint;

        State(String text, Level level, int group, String hint) {
            this.text = text; this.level = level; this.group = group; this.hint = hint;
        }

        /** The list rows of this key set (at most 20). */
        String[] labels() {
            switch (level) {
                case SIGNS: return SIGNS.clone();
                case LETTERS: return LETTERS.clone();
                case GROUP: {
                    String g = GROUPS[group];
                    String[] out = new String[g.length() + 1];
                    for (int i = 0; i < g.length(); i++) out[i] = String.valueOf(g.charAt(i));
                    out[g.length()] = TO_ABC;
                    return out;
                }
                default: return MAIN.clone();
            }
        }

        /** The trimmed question. */
        String question() { return text.trim(); }

        /** "Вопрос: " + the last 70 code points (… when cut) + "\n" + hint (or nothing). */
        String header() {
            int n = text.codePointCount(0, text.length());
            String shown = n <= HEADER_TAIL ? text : "…" + text.substring(text.offsetByCodePoints(0, n - HEADER_TAIL));
            return PREFIX + shown + "\n" + (hint == null ? "" : hint);
        }

        Result select(int index) {
            String[] keys = labels();
            if (index < 0 || index >= keys.length) return new Result(this, Action.IGNORED);
            String key = keys[index];
            switch (key) {
                case SIGNS_KEY: return keyset(Level.SIGNS, 0);
                case LETTERS_KEY: case TO_ABC: return keyset(Level.LETTERS, 0);
                case TO_DIGITS: return keyset(Level.MAIN, 0);
                case BACK: return new Result(new State(text, level, group, null), Action.BACK);
                case DEL: {
                    if (text.isEmpty()) return changed(text);
                    return changed(text.substring(0, text.offsetByCodePoints(text.length(), -1)));
                }
                case SPACE:
                    if (text.isEmpty() || text.endsWith(" ")) return changed(text);
                    return append(" ");
                case SEND:
                    if (question().isEmpty()) return new Result(new State(text, level, group, EMPTY_HINT), Action.EMPTY);
                    return new Result(new State(text, level, group, null), Action.SEND);
                default:
                    if (level == Level.LETTERS) return keyset(Level.GROUP, index);   // a letter group
                    return append(key);
            }
        }

        private Result keyset(Level to, int toGroup) {
            return new Result(new State(text, to, toGroup, null), Action.KEYSET_CHANGED);
        }

        private Result changed(String t) {
            return new Result(new State(t, level, group, null), Action.CHANGED);
        }

        private Result append(String s) {
            int n = text.codePointCount(0, text.length()) + s.codePointCount(0, s.length());
            if (n > MAX_CODE_POINTS) return new Result(new State(text, level, group, LIMIT_HINT), Action.LIMIT);
            return changed(text + s);
        }
    }

    /** Outcome of {@link State#select}: the next state plus what the caller must show. */
    static final class Result {
        final State state;
        final Action action;

        Result(State state, Action action) {
            this.state = state;
            this.action = action;
        }
    }
}
