package io.github.ewfefrs.g2snap.glasses;

/**
 * Symbol wheel for typing a question with a single scroll gesture (port of g2-chat input/wheel.ts,
 * without the mic item). Pure and immutable: every call returns new state.
 *
 * Item order, num: OK <- 0..9 + − × ÷ = ( ) . ^ √ % x _ ? abc.
 * Item order, abc: OK <- а..я (with ё) _ a..z 123.
 */
final class Wheel {
    enum Action { NONE, SEND, DELETE_ONLY }

    static final class State {
        final String text;
        final boolean abc;
        final int pos;

        State(String text, boolean abc, int pos) {
            this.text = text;
            this.abc = abc;
            this.pos = pos;
        }
    }

    /** Outcome of {@link #press}: the next state plus what the caller must do. */
    static final class Result {
        final State state;
        final Action action;

        Result(State state, Action action) {
            this.state = state;
            this.action = action;
        }
    }

    // Item tokens: a one-char string is a literal char; the rest are controls.
    static final String SEND = "send";
    static final String DEL = "del";
    static final String MODE = "mode";

    private static final String[] NUM = build("0123456789+\u2212\u00d7\u00f7=().^\u221a%x ?");
    private static final String[] ABC = build("\u0430\u0431\u0432\u0433\u0434\u0435\u0451\u0436\u0437\u0438\u0439\u043a\u043b\u043c\u043d\u043e\u043f\u0440\u0441\u0442\u0443\u0444\u0445\u0446\u0447\u0448\u0449\u044a\u044b\u044c\u044d\u044e\u044f"
            + " abcdefghijklmnopqrstuvwxyz");

    private static String[] build(String chars) {
        String[] out = new String[chars.length() + 3];
        out[0] = SEND;
        out[1] = DEL;
        for (int i = 0; i < chars.length(); i++) out[2 + i] = String.valueOf(chars.charAt(i));
        out[out.length - 1] = MODE;
        return out;
    }

    private Wheel() {}

    /** Wheel items of a mode (tokens: SEND, DEL, MODE or a single literal char). */
    static String[] items(boolean abc) {
        return abc ? ABC : NUM;
    }

    private static int indexOfChar(boolean abc, String ch) {
        String[] items = items(abc);
        for (int i = 0; i < items.length; i++) if (items[i].equals(ch)) return i;
        return -1;
    }

    static State initial() {
        return new State("", false, indexOfChar(false, "1"));
    }

    static State move(State s, int dir) {
        int n = items(s.abc).length;
        int step = dir < 0 ? -1 : 1;
        return new State(s.text, s.abc, ((s.pos + step) % n + n) % n);
    }

    /** SEND only when the text is not blank; DELETE_ONLY marks a pressed "<-" (callers may repaint just the text). */
    static Result press(State s) {
        String item = items(s.abc)[s.pos];
        switch (item) {
            case SEND:
                return new Result(s, s.text.trim().isEmpty() ? Action.NONE : Action.SEND);
            case DEL:
                String t = s.text;
                if (!t.isEmpty()) t = t.substring(0, t.length() - 1);
                return new Result(new State(t, s.abc, s.pos), Action.DELETE_ONLY);
            case MODE: {
                boolean toAbc = !s.abc;
                return new Result(new State(s.text, toAbc, indexOfChar(toAbc, toAbc ? "\u0430" : "1")), Action.NONE);
            }
            default:
                return new Result(new State(s.text + item, s.abc, s.pos), Action.NONE);
        }
    }

    private static String label(String item, boolean abc) {
        switch (item) {
            case SEND: return "OK";
            case DEL: return "<-";
            case MODE: return abc ? "123" : "abc";
            case " ": return "_";
            default: return item;
        }
    }

    /** "[x]" around the current item, {@code window} items in total (clamped to the wheel size). */
    static String render(State s, int window) {
        String[] items = items(s.abc);
        int n = items.length;
        int count = Math.max(1, Math.min(window, n));
        int before = (count - 1) / 2;
        StringBuilder out = new StringBuilder();
        for (int k = -before; k < count - before; k++) {
            String l = label(items[((s.pos + k) % n + n) % n], s.abc);
            if (out.length() > 0) out.append(' ');
            out.append(k == 0 ? "[" + l + "]" : l);
        }
        return out.toString();
    }
}
