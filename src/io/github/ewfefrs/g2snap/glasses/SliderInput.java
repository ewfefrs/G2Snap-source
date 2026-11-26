package io.github.ewfefrs.g2snap.glasses;

import java.util.Arrays;
import java.util.List;

/**
 * Chat question input for the glasses: the EvenStudy "blocks + slider" mechanic (es_solve_action /
 * es_solve_frame). One full-screen text page lists every non-empty block on its own line; swipes pick a
 * block, a tap enters it, swipes move the slider inside, a tap inserts the item and the cursor goes
 * to item 0 of the «дальше» block (still inside it, as in g2_solve_ui.c), which offers what usually
 * follows the last token. The input starts inside «дальше». Pure and immutable: every gesture returns
 * a new state.
 *
 * <p>Gestures: swipe up/down (−1/+1, wrap) — outside: previous/next non-empty block, inside: slider;
 * tap — outside: enter the block (slider 0; «буквы»: the last letter), inside: insert the item, then inside «дальше» at slider 0;
 * double tap — inside: leave the block, outside: erase the last token, empty text: the glasses menu;
 * long press — send. «Отправить», «Пробел», «Меню» are actions, not text.
 *
 * <p>«дальше» by the class of the last token: start (empty, after a space) and after an operator,
 * «(» or «√»: {@code 1 2 3 x ( √}; after a digit: {@code + − × ÷ = ) 0 Отправить}; after «,» «.»:
 * {@code 0 … 9}; after «)», x, y, π, ², ³, %: {@code + − × ÷ = ) ^ Отправить}; after a letter:
 * {@code Пробел ? Отправить}; after «?»: {@code Пробел Отправить}.
 *
 * <p>«буквы» remembers the last letter inserted: entering the block puts the slider on it (kept across
 * sends, so for the whole session; {@link #initial(WordSuggest, int)}).
 *
 * <p>Word suggestions ({@link WordSuggest}): while the text ends with an unfinished word of 2+ letters,
 * up to 5 full words come first in «дальше»; picking one replaces the unfinished word with the full
 * word + a space as ONE token, so a double tap erases it whole.
 */
final class SliderInput {
    /** NONE: nothing to redraw; CHANGED: redraw {@link State#render()}; SEND: {@link Result#text} is the question; MENU: to the glasses menu. */
    enum Action { NONE, CHANGED, SEND, MENU }

    static final int MAX_CODE_POINTS = 200, WIDTH = 38;
    static final String TITLE = "Вопрос · Claude";
    static final String SEND = "Отправить", SPACE = "Пробел", MENU = "Меню";
    static final String EMPTY_HINT = "Пусто — наберите вопрос", LIMIT_HINT = "Слишком длинно";
    static final String HINT_START = "тап — войти · 2×тап — меню",
            HINT_OUTSIDE = "тап — войти · 2×тап — стереть",
            HINT_INSIDE = "тап — вставить · 2×тап — выйти";

    static final String[] LABELS = {"дальше:", "цифры:", "знаки:", "x, ст.:", "буквы:", "действ.:"};
    static final int NEXT = 0, LETTER_BLOCK = 4, BLOCKS = 6;

    static final String[] DIGITS = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", ",", "."};
    static final String[] SIGNS = {"+", "−", "×", "÷", "=", "(", ")", "^", "√", "%", "/", ":"};
    static final String[] X = {"x", "y", "²", "³", "^", "√", "π"};
    static final String[] LETTERS = letters();
    static final String[] ACTIONS = {SEND, SPACE, MENU};

    static final String[] NEXT_START = {"1", "2", "3", "x", "(", "√"};
    static final String[] NEXT_DIGIT = {"+", "−", "×", "÷", "=", ")", "0", SEND};
    static final String[] NEXT_DECIMAL = {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9"};
    static final String[] NEXT_CLOSE = {"+", "−", "×", "÷", "=", ")", "^", SEND};
    static final String[] NEXT_WORD = {SPACE, "?", SEND};
    static final String[] NEXT_OTHER = {SPACE, SEND};

    private static String[] letters() {
        String ru = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя", en = "abcdefghijklmnopqrstuvwxyz";
        String[] out = new String[ru.length() + en.length()];
        for (int i = 0; i < ru.length(); i++) out[i] = String.valueOf(ru.charAt(i));
        for (int i = 0; i < en.length(); i++) out[ru.length() + i] = String.valueOf(en.charAt(i));
        return out;
    }

    private SliderInput() {}

    static State initial() { return initial(null); }

    /** The empty input, inside «дальше»; words (null: none) offers word suggestions. */
    static State initial(WordSuggest words) { return initial(words, 0); }

    /** The empty input that keeps the remembered «буквы» position (an index into {@link #LETTERS}). */
    static State initial(WordSuggest words, int letter) { return new State("", new int[0], NEXT, true, 0, null, words, letter); }

    static final class State {
        final String text;
        /** Lengths (chars) of the inserted tokens, oldest first; they add up to text.length(). */
        private final int[] tokens;
        final int block;
        final boolean inside;
        final int slider;
        /** Error hint (empty send, too long), else null. */
        final String hint;
        /** Word suggestions source, or null (no suggestions). */
        final WordSuggest words;
        /** Index in {@link #LETTERS} of the last letter inserted: entering «буквы» starts there. */
        final int letter;

        State(String text, int[] tokens, int block, boolean inside, int slider, String hint) {
            this(text, tokens, block, inside, slider, hint, null);
        }

        State(String text, int[] tokens, int block, boolean inside, int slider, String hint, WordSuggest words) {
            this(text, tokens, block, inside, slider, hint, words, 0);
        }

        State(String text, int[] tokens, int block, boolean inside, int slider, String hint, WordSuggest words, int letter) {
            this.text = text; this.tokens = tokens; this.block = block; this.inside = inside; this.slider = slider; this.hint = hint;
            this.words = words; this.letter = Math.floorMod(letter, LETTERS.length);
        }

        /** The same text, suggestions source and remembered letter at another position. */
        private State at(String text, int[] tokens, int block, boolean inside, int slider, String hint) {
            return new State(text, tokens, block, inside, slider, hint, words, letter);
        }

        /** Full words for the unfinished word at the end of the text (none without a source). */
        String[] suggestions() {
            if (words == null) return new String[0];
            List<String> s = words.complete(WordSuggest.prefix(text), WordSuggest.MAX);
            return s.toArray(new String[0]);
        }

        int tokenCount() { return tokens.length; }

        /** The same text, inside «дальше» at slider 0, no hint (reopening the chat). */
        State reopened() { return at(text, tokens, NEXT, true, 0, null); }

        /** The last token, or null when the text is empty. */
        String lastToken() {
            if (tokens.length == 0) return null;
            return text.substring(text.length() - tokens[tokens.length - 1]);
        }

        /** Items of block b (empty array: the block is hidden). */
        String[] items(int b) {
            switch (b) {
                case NEXT: {
                    String[] s = suggestions(), n = next(lastToken());
                    if (s.length == 0) return n.clone();
                    String[] all = Arrays.copyOf(s, s.length + n.length);
                    System.arraycopy(n, 0, all, s.length, n.length);
                    return all;
                }
                case 1: return DIGITS.clone();
                case 2: return SIGNS.clone();
                case 3: return X.clone();
                case 4: return LETTERS.clone();
                case 5: return ACTIONS.clone();
                default: return new String[0];
            }
        }

        // ------------------------------------------------------------ gestures

        /** dir −1 swipe up, +1 swipe down. */
        Result onSwipe(int dir) {
            if (dir == 0) return new Result(this, Action.NONE, null);
            int step = dir > 0 ? 1 : -1;
            if (!inside) {
                int b = block;
                for (int k = 0; k < BLOCKS; k++) {
                    b = Math.floorMod(b + step, BLOCKS);
                    if (items(b).length > 0) break;
                }
                return changed(at(text, tokens, b, false, 0, null));
            }
            int n = items(block).length;
            int s = n == 0 ? 0 : Math.floorMod(slider + step, n);
            return changed(at(text, tokens, block, true, s, null));
        }

        Result onTap() {
            String[] items = items(block);
            if (!inside) {
                if (items.length == 0) return changed(at(text, tokens, NEXT, false, 0, null));
                return changed(at(text, tokens, block, true, block == LETTER_BLOCK ? letter : 0, null));
            }
            if (items.length == 0) return changed(at(text, tokens, block, false, 0, null));
            int k = Math.floorMod(slider, items.length);
            String item = items[k];
            if (block == NEXT && k < suggestions().length) return complete(item);
            switch (item) {
                case SEND: return send();
                case MENU: return new Result(reopened(), Action.MENU, null);
                case SPACE:
                    if (text.isEmpty() || text.endsWith(" ")) return changed(at(text, tokens, NEXT, true, 0, null));
                    return insert(" ");
                default: {
                    Result r = insert(item);
                    if (block != LETTER_BLOCK || r.state.hint != null) return r;
                    State t = r.state;   // remember the letter for the next visit to «буквы»
                    return changed(new State(t.text, t.tokens, t.block, t.inside, t.slider, null, t.words, k));
                }
            }
        }

        Result onDouble() {
            if (inside) return changed(at(text, tokens, block, false, 0, null));
            if (tokens.length == 0) return new Result(reopened(), Action.MENU, null);
            int cut = tokens[tokens.length - 1];
            return changed(at(text.substring(0, text.length() - cut), Arrays.copyOf(tokens, tokens.length - 1), NEXT, false, 0, null));
        }

        Result onLong() { return send(); }

        private Result send() {
            String q = text.trim();
            if (q.isEmpty()) return changed(at(text, tokens, block, inside, slider, EMPTY_HINT));   // stays put
            return new Result(at(text, tokens, NEXT, false, 0, null), Action.SEND, q);
        }

        private Result insert(String item) {
            int n = text.codePointCount(0, text.length()) + item.codePointCount(0, item.length());
            if (n > MAX_CODE_POINTS) return changed(at(text, tokens, block, inside, slider, LIMIT_HINT));   // stays put
            int[] t = Arrays.copyOf(tokens, tokens.length + 1);
            t[tokens.length] = item.length();
            return changed(at(text + item, t, NEXT, true, 0, null));   // «дальше», still inside
        }

        /**
         * A picked suggestion: the unfinished word (its trailing letters) is replaced by word + " " as one
         * token. Tokens covering those letters are dropped; a non-letter head of the first one is kept in the
         * new token.
         */
        private Result complete(String word) {
            int cut = WordSuggest.prefix(text).length(), len = text.length();
            int drop = 0, sum = 0;
            while (sum < cut && drop < tokens.length) { sum += tokens[tokens.length - 1 - drop]; drop++; }
            String base = text.substring(0, len - sum);
            String token = text.substring(len - sum, len - cut) + word + " ";
            String out = base + token;
            if (out.codePointCount(0, out.length()) > MAX_CODE_POINTS) return changed(at(text, tokens, block, inside, slider, LIMIT_HINT));
            int[] t = Arrays.copyOf(tokens, tokens.length - drop + 1);
            t[t.length - 1] = token.length();
            return changed(at(out, t, NEXT, true, 0, null));
        }

        private static Result changed(State s) { return new Result(s, Action.CHANGED, null); }

        // ------------------------------------------------------------ screen

        /** The whole screen: title, typed text + «_», hint line, one line per non-empty block (≤ 38 chars each). */
        String render() {
            StringBuilder sb = new StringBuilder(TITLE).append('\n');
            int n = text.codePointCount(0, text.length());
            if (n + 1 <= WIDTH) sb.append(text);
            else sb.append('…').append(text.substring(text.offsetByCodePoints(0, n - (WIDTH - 2))));
            sb.append("_\n");
            sb.append(hint != null ? hint : inside ? HINT_INSIDE : tokens.length == 0 ? HINT_START : HINT_OUTSIDE);
            for (int b = 0; b < BLOCKS; b++) {
                String[] items = items(b);
                if (items.length == 0) continue;
                boolean here = b == block;
                sb.append('\n').append(line((here && !inside ? "> " : "  ") + LABELS[b], items,
                        here && inside ? Math.floorMod(slider, items.length) : -1));
            }
            return sb.toString();
        }
    }

    /**
     * label + items: " a" each, the current one as "[a]" (the next one then loses its space, so the line
     * keeps its width as the slider moves). Cut to a window around the current item (or from the first
     * one) with " …" on a cut side so the line fits {@link #WIDTH}.
     */
    static String line(String head, String[] items, int cur) {
        int n = items.length;
        String[] piece = new String[n];
        for (int i = 0; i < n; i++)
            piece[i] = i == cur ? "[" + items[i] + "]" : (cur >= 0 && i == cur + 1 ? "" : " ") + items[i];
        int budget = WIDTH - cps(head);
        int anchor = Math.max(cur, 0), s = anchor, e = anchor + 1;
        boolean grew = true;
        while (grew) {
            grew = false;
            if (e < n && width(piece, s, e + 1, n) <= budget) { e++; grew = true; }
            if (s > 0 && width(piece, s - 1, e, n) <= budget) { s--; grew = true; }
        }
        StringBuilder sb = new StringBuilder(head);
        if (s > 0) sb.append(" …");
        for (int i = s; i < e; i++) sb.append(piece[i]);
        if (e < n) sb.append(" …");
        return sb.toString();
    }

    private static int width(String[] piece, int s, int e, int n) {
        int w = (s > 0 ? 2 : 0) + (e < n ? 2 : 0);
        for (int i = s; i < e; i++) w += cps(piece[i]);
        return w;
    }

    private static int cps(String s) { return s.codePointCount(0, s.length()); }

    /** «дальше» items for the last token (null: empty text). */
    static String[] next(String last) {
        if (last == null || last.endsWith(" ")) return NEXT_START;   // also a picked word: "сложение "
        if (last.length() == 1) {
            char c = last.charAt(0);
            if (c >= '0' && c <= '9') return NEXT_DIGIT;
            if (c == ',' || c == '.') return NEXT_DECIMAL;
            if ("+−×÷=^/:(√".indexOf(c) >= 0) return NEXT_START;
            if (")xyπ²³%".indexOf(c) >= 0) return NEXT_CLOSE;
            if (c == '?') return NEXT_OTHER;
            if (Character.isLetter(c)) return NEXT_WORD;
        }
        return NEXT_OTHER;
    }

    /** Outcome of a gesture: the next state, what the caller must do, and the question for SEND. */
    static final class Result {
        final State state;
        final Action action;
        final String text;

        Result(State state, Action action, String text) {
            this.state = state; this.action = action; this.text = text;
        }
    }
}
