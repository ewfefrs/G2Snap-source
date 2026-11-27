"""GlassesUi: screen controller transitions, driven through a recording fake Out (compiled on the desktop JVM)."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('GlassesUi.java', 'SliderInput.java', 'WordSuggest.java', 'EventGuard.java', 'QuietWindow.java', 'AnswerText.java', 'Drawing.java', 'DrawParser.java',
                                 'DrawRaster.java', 'Font5x7.java', 'Bmp4.java', 'Prompts.java')]
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.util.*;
public class UiDriver {
    static final List<String> log = new ArrayList<>();
    static String[] lastMenu;
    static String lastText;
    static String lastPrompt;
    static final String CHOSEN_NOTE = "\nЭто выбранный вариант — не отвечай ВАРИАНТЫ, сразу реши.";
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static final GlassesUi.Out OUT = new GlassesUi.Out() {
        public void menu(String[] items) { lastMenu = items; log.add("menu"); }
        public void text(String c) { lastText = c; log.add("text"); }
        public void picture(byte[][] t) { log.add("picture:" + t.length); }
        public void askChat(String p) {   // logs the question of a Prompts.chat prompt, else "prompt:" + the whole prompt
            lastPrompt = p;
            String head = Prompts.chat("");
            log.add(p.startsWith(head) && !p.endsWith(CHOSEN_NOTE) ? "ask:" + p.substring(head.length()) : "prompt:" + p);
        }
        public void startVoice() { log.add("voice"); }
        public void disconnect() { log.add("disconnect"); }
    };
    static int count(String s) { int n = 0; for (String l : log) if (l.equals(s) || l.startsWith(s + ":")) n++; return n; }
    static GlassesUi fresh() { log.clear(); lastMenu = null; lastText = null; return new GlassesUi(OUT); }
    static GlassesUi connected() { GlassesUi u = fresh(); u.onConnected(); return u; }
    static int idx(String label) {
        for (int i = 0; i < lastMenu.length; i++) if (lastMenu[i].equals(label)) return i;
        return -1;
    }
    static void pick(GlassesUi u, String label) { u.onMenuPick(idx(label)); }
    static boolean has(String label) { return idx(label) >= 0; }
    static final String CHAT = "Чат", VOICE = "Сказать голосом",
        LAST = "Последний ответ", DRAWING = "Рисунок",
        DISC = "Отключить очки", THINK = "Думаю… (Claude)",
        FAILED = "Рисунок не удалось построить";
    static final String TRIANGLE = "{\"kind\":\"2d\",\"points\":{\"A\":[0,0],\"B\":[6,0],\"C\":[2,3.4641]},\"segments\":[[\"A\",\"B\"],[\"B\",\"C\"],[\"C\",\"A\"]]}";
    static final String WITH_DRAW = "Вот треугольник.\n```g2draw\n" + TRIANGLE + "\n```\nГотово.";
    static final String BAD_DRAW = "Текст ответа.\n```g2draw\n{\"kind\":\n```";
    static final String TWO_DRAW = "Задача 1: решение.\n```g2draw\n" + TRIANGLE + "\n```\nЗадача 2: решение.\n```g2draw\n" + TRIANGLE + "\n```\nИтог.";
    static final String THREE_MIDDLE_BAD = "Задача 1.\n```g2draw\n" + TRIANGLE + "\n```\nЗадача 2.\n```g2draw\n{\"kind\":\n```\nЗадача 3.\n```g2draw\n" + TRIANGLE + "\n```";
    static String longAnswer() {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 60; i++) sb.append("строка ").append(i).append(" с текстом ответа\n");
        return sb.toString();
    }
    static void toChat(GlassesUi u) { pick(u, CHAT); }
    static final String SEND = "Отправить", SPACE = "Пробел", MENU_ITEM = "Меню",
        EMPTY_HINT = "Пусто — наберите вопрос", LONG_HINT = "Слишком длинно";
    static String repeat(String s, int n) { StringBuilder b = new StringBuilder(); for (int i = 0; i < n; i++) b.append(s); return b.toString(); }

    // ---- slider helpers: 'U' swipe up, 'D' swipe down, 'T' tap, 'X' double tap, 'L' long press
    static int idxOf(String[] items, String item) { for (int i = 0; i < items.length; i++) if (items[i].equals(item)) return i; return -1; }
    /** Slider moves from cur to k in a block of n items, then a tap. */
    static String moves(int cur, int k, int n) {
        int down = Math.floorMod(k - cur, n), up = n - down;
        return (down <= up ? repeat("D", down) : repeat("U", up)) + "T";
    }
    /** The fewest gestures that insert item: inside — slider moves + tap, or leave (X) and plan from outside. */
    static String plan(SliderInput.State s, String item) {
        if (!s.inside) return planOutside(s, item);
        String[] here = s.items(s.block);
        int k = idxOf(here, item);
        String best = k >= 0 ? moves(s.slider, k, here.length) : null;
        String out;
        try { out = "X" + planOutside(s.onDouble().state, item); } catch (AssertionError e) { out = null; }
        if (out != null && (best == null || out.length() < best.length())) best = out;
        if (best == null) throw new AssertionError("no block has " + item);
        return best;
    }
    /** The fewest gestures that insert item from an OUTSIDE state (block moves + enter + slider moves + tap). */
    static String planOutside(SliderInput.State s, String item) {
        String best = null;
        for (int b = 0; b < SliderInput.BLOCKS; b++) {
            int k = idxOf(s.items(b), item);
            if (k < 0) continue;
            int n = s.items(b).length, B = SliderInput.BLOCKS;
            int down = Math.floorMod(b - s.block, B), up = B - down;
            String p = down <= up ? repeat("D", down) : repeat("U", up);
            int start = b == SliderInput.LETTER_BLOCK ? s.letter : 0;   // «буквы» opens at the last letter
            p += "T" + moves(start, k, n);
            if (best == null || p.length() < best.length()) best = p;
        }
        if (best == null) throw new AssertionError("no block has " + item);
        return best;
    }
    static SliderInput.Result last;
    static SliderInput.State apply(SliderInput.State s, char g) {
        last = g == 'U' ? s.onSwipe(-1) : g == 'D' ? s.onSwipe(1) : g == 'T' ? s.onTap() : g == 'X' ? s.onDouble() : s.onLong();
        return last.state;
    }
    static SliderInput.State run(SliderInput.State s, String gs) { for (char g : gs.toCharArray()) s = apply(s, g); return s; }
    static int gestures;
    /** Types items into the model with the fewest gestures; counts them in {@link #gestures}. */
    static SliderInput.State type(SliderInput.State s, String... items) {
        for (String it : items) { String p = plan(s, it); gestures += p.length(); s = run(s, p); }
        return s;
    }
    /** The same through GlassesUi: swipes as text-page events, taps as system events. */
    static void ui(GlassesUi u, String gs) {
        for (char g : gs.toCharArray()) {
            if (g == 'U') u.onGesture(1); else if (g == 'D') u.onGesture(2); else if (g == 'T') u.onSys(0);
            else if (g == 'X') u.onSys(3); else if (g == 'L') u.onSys(9);
        }
    }
    static void uiType(GlassesUi u, String... items) { for (String it : items) ui(u, plan(u.chat(), it)); }
    static String[] lines() { return lastText.split("\n", -1); }
    static boolean fits(String screen) {
        String[] ls = screen.split("\n", -1);
        if (ls.length > 10) return false;
        for (String l : ls) if (l.codePointCount(0, l.length()) > 38) return false;
        return true;
    }
    static String blockLine(SliderInput.State s, int b) {
        for (String l : s.render().split("\n", -1)) if (l.length() > 2 && l.substring(2).startsWith(SliderInput.LABELS[b])) return l;
        return null;
    }
    static boolean nextIs(SliderInput.State s, String... items) { return Arrays.equals(s.items(SliderInput.NEXT), items); }
    static SliderInput.State typed(String... items) { return type(SliderInput.initial(), items); }

    public static void main(String[] a) {
        // menu
        GlassesUi u = connected();
        check("connected shows menu", u.screen() == GlassesUi.Screen.MENU && count("menu") == 1);
        check("menu base items", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, DISC}));
        pick(u, VOICE);
        check("voice pick", u.screen() == GlassesUi.Screen.VOICE && count("voice") == 1);
        u.onGesture(0);
        check("voice ignores tap", u.screen() == GlassesUi.Screen.VOICE);
        u.onGesture(3);
        check("voice double -> menu", u.screen() == GlassesUi.Screen.MENU);
        pick(u, DISC);
        check("disconnect pick", count("disconnect") == 1);
        u.onMenuPick(99); u.onMenuPick(-1);
        check("bad index ignored", count("disconnect") == 1 && count("voice") == 1);

        // before connect
        u = fresh();
        u.onAnswer("hello");
        u.onGesture(0); u.onMenuPick(0);
        check("answer before connect only stored", u.lastAnswer().equals("hello") && log.isEmpty());
        u.onConnected();
        check("last answer in menu after connect", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, LAST, DISC}));
        pick(u, LAST);
        check("last answer shown", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith("hello") && lastText.contains("1/1"));

        // ---- SliderInput model: screen
        SliderInput.State s = SliderInput.initial();
        String[] screen0 = s.render().split("\n", -1);
        check("initial screen: inside дальше", Arrays.equals(screen0, new String[]{
            "Вопрос · Claude", "_", "тап — вставить · 2×тап — выйти",
            "  дальше:[1]2 3 x ( √",
            "  цифры: 0 1 2 3 4 5 6 7 8 9 , .",
            "  знаки: + − × ÷ = ( ) ^ √ % / :",
            "  x, ст.: x y ² ³ ^ √ π",
            "  буквы: а б в г д е ё ж з и й к л м …",
            "  действ.: Отправить Пробел Меню"}));
        check("initial fits", fits(s.render()) && screen0.length == 9);
        check("starts inside дальше, slider 0", s.inside && s.block == 0 && s.slider == 0 && s.text.isEmpty());
        s = apply(s, 'D');
        check("slider +1", blockLine(s, 0).equals("  дальше: 1[2]3 x ( √"));
        s = run(s, "UU");
        check("slider wraps back", s.slider == 5 && blockLine(s, 0).equals("  дальше: 1 2 3 x ([√]"));
        s = apply(s, 'D');
        check("slider wraps forward", s.slider == 0);
        s = apply(s, 'X');
        check("double inside leaves block", !s.inside && s.block == 0 && s.text.isEmpty() && last.action == SliderInput.Action.CHANGED
            && s.render().split("\n")[2].equals("тап — войти · 2×тап — меню") && blockLine(s, 0).equals("> дальше: 1 2 3 x ( √"));
        s = apply(s, 'T');
        check("tap outside enters block, slider 0", s.inside && s.block == 0 && s.slider == 0 && last.action == SliderInput.Action.CHANGED
            && blockLine(s, 0).equals("  дальше:[1]2 3 x ( √"));
        s = apply(s, 'X');
        s = apply(s, 'U');
        check("outside up wraps to last block", s.block == 5 && blockLine(s, 5).startsWith("> действ.:"));
        s = apply(s, 'D');
        check("outside down wraps to first", s.block == 0);
        s = run(s, "DD");
        check("outside down moves blocks", s.block == 2 && blockLine(s, 2).startsWith("> знаки:") && blockLine(s, 0).startsWith("  дальше:"));
        s = run(s, "TDT");
        check("insert stays inside дальше at slider 0", s.text.equals("−") && s.inside && s.block == 0 && s.slider == 0
            && blockLine(s, 0).equals("  дальше:[1]2 3 x ( √"));

        // 2+2 with the fewest gestures
        gestures = 0;
        s = typed("2", "+", "2");
        check("2+2 typed", s.text.equals("2+2") && s.tokenCount() == 3);
        check("2+2 in <= 6 gestures", gestures <= 6);
        System.out.println("info:2+2_gestures=" + gestures + " ok");
        SliderInput.Result send = s.onLong();
        check("long press sends", send.action == SliderInput.Action.SEND && send.text.equals("2+2"));

        // context «дальше»
        check("next: empty", nextIs(SliderInput.initial(), "1", "2", "3", "x", "(", "√"));
        check("next: after digit", nextIs(typed("7"), "+", "−", "×", "÷", "=", ")", "0", SEND));
        check("next: after operator", nextIs(typed("7", "×"), "1", "2", "3", "x", "(", "√"));
        check("next: after (", nextIs(typed("("), "1", "2", "3", "x", "(", "√"));
        check("next: after )", nextIs(typed("(", "1", ")"), "+", "−", "×", "÷", "=", ")", "^", SEND));
        check("next: after x", nextIs(typed("x"), "+", "−", "×", "÷", "=", ")", "^", SEND));
        check("next: after comma", nextIs(typed("1", ","), "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"));
        check("next: after letter", nextIs(typed("к"), SPACE, "?", SEND));
        check("next: after ?", nextIs(typed("к", "?"), SPACE, SEND));
        check("next: after space", nextIs(typed("к", SPACE), "1", "2", "3", "x", "(", "√"));
        check("next: after latin", nextIs(typed("q"), SPACE, "?", SEND));

        // erase by token
        s = typed("1", "2", "+");
        s = run(s, "XX");
        check("double outside erases last token", s.text.equals("12") && s.tokenCount() == 2 && !s.inside && s.block == 0);
        s = run(s, "XX");
        check("erase down to empty", s.text.isEmpty() && s.tokenCount() == 0);
        s = apply(s, 'X');
        check("double on empty -> menu", last.action == SliderInput.Action.MENU);
        SliderInput.State multi = new SliderInput.State("2sin😀", new int[]{1, 3, 2}, 0, false, 0, null);
        multi = apply(multi, 'X');
        check("erase a multi-char token (surrogate pair)", multi.text.equals("2sin") && multi.tokenCount() == 2);
        multi = apply(multi, 'X');
        check("erase a 3-char token", multi.text.equals("2") && multi.tokenCount() == 1 && nextIs(multi, "+", "−", "×", "÷", "=", ")", "0", SEND));

        // actions
        s = run(SliderInput.initial(), "XUT");     // действ.: [Отправить]
        s = apply(s, 'T');
        check("Отправить on empty: hint, no send, stays put", last.action == SliderInput.Action.CHANGED && EMPTY_HINT.equals(s.hint)
            && s.render().split("\n")[2].equals(EMPTY_HINT) && s.inside && s.block == 5 && s.slider == 0);
        s = apply(s, 'D');
        check("hint cleared by next gesture", s.hint == null);
        s = SliderInput.initial().onLong().state;
        check("long press on empty: hint", EMPTY_HINT.equals(s.hint));
        s = run(SliderInput.initial(), "XUTDT");    // Пробел on empty
        check("space on empty ignored", s.text.isEmpty() && s.inside && s.block == 0);
        s = type(typed("д", "а"), SPACE, SPACE);
        check("space after letter, never two", s.text.equals("да ") && s.tokenCount() == 3);
        s = type(typed("5"), SEND);
        check("Отправить item in дальше sends", last.action == SliderInput.Action.SEND && last.text.equals("5"));
        s = typed(SPACE, "5", SPACE);
        check("send is trimmed", s.onLong().text.equals("5"));
        s = run(typed("5"), "XUTDDT");          // Меню
        check("Меню -> menu, text kept", last.action == SliderInput.Action.MENU && s.text.equals("5") && s.inside && s.block == 0);
        check("Меню is not inserted", s.tokenCount() == 1);

        // limit and render bounds
        s = SliderInput.initial();
        for (int i = 0; i < 200; i++) s = type(s, "0");
        check("200 code points accepted", s.text.equals(repeat("0", 200)) && s.hint == null);
        SliderInput.State before = s;
        s = type(s, "0");
        check("201st refused with hint", s.text.length() == 200 && LONG_HINT.equals(s.hint) && s.render().split("\n")[2].equals(LONG_HINT));
        check("limit hint keeps the position", s.block == before.block && s.inside && s.slider == SliderInput.NEXT_DIGIT.length - 2);
        String[] ls = s.render().split("\n", -1);
        check("long text tail with ellipsis", ls[1].equals("…" + repeat("0", 36) + "_") && fits(s.render()));
        s = run(SliderInput.initial(), "XDDDDT");          // буквы, inside
        for (int i = 0; i < 40; i++) s = apply(s, 'D');
        String bl = blockLine(s, 4);
        check("letters slider window", bl.contains("[" + SliderInput.LETTERS[40] + "]") && bl.startsWith("  буквы: …") && bl.endsWith(" …")
            && bl.codePointCount(0, bl.length()) <= 38);
        System.out.println("info:letters40=" + bl.replace(' ', '·') + " ok");
        check("letters slider wraps", run(SliderInput.initial(), "XDDDDTU").slider == SliderInput.LETTERS.length - 1);
        java.util.Random rnd = new java.util.Random(7);
        s = SliderInput.initial();
        boolean allFit = true;
        for (int i = 0; i < 5000; i++) {
            char g = "UDDTTX".charAt(rnd.nextInt(6));
            SliderInput.Result r = g == 'U' ? s.onSwipe(-1) : g == 'D' ? s.onSwipe(1) : g == 'T' ? s.onTap() : s.onDouble();
            if (r.action == SliderInput.Action.CHANGED) s = r.state;
            if (!fits(s.render())) { allFit = false; System.out.println("info:overflow=" + s.render().replace("\n", " | ") + " ok"); break; }
        }
        check("random walk: every screen <= 10 lines x 38", allFit);
        check("swipe dir 0 ignored", SliderInput.initial().onSwipe(0).action == SliderInput.Action.NONE);

        // ---- GlassesUi routing on CHAT
        u = connected();
        toChat(u);
        check("chat opens text page", u.screen() == GlassesUi.Screen.CHAT && count("text") == 1 && lastText.equals(SliderInput.initial().render()));
        u.onGesture(3);
        check("text-page double tap acts on chat (leaves дальше)", count("text") == 2 && !u.chat().inside && u.screen() == GlassesUi.Screen.CHAT);
        u.onGesture(0);
        check("text-page tap acts on chat (enters дальше)", count("text") == 3 && u.chat().inside && u.chat().block == 0);
        u.onGesture(2);
        check("text swipe down -> slider inside дальше", count("text") == 4 && lines()[3].equals("  дальше: 1[2]3 x ( √"));
        u.onGesture(1); u.onSys(3);
        check("sys double leaves the first block", !u.chat().inside && lines()[3].startsWith("> дальше:"));
        u.onGesture(2);
        check("text swipe down -> next block", lines()[4].startsWith("> цифры:"));
        u.onGesture(1);
        check("text swipe up -> previous block", lines()[3].startsWith("> дальше:"));
        u.onSys(0);
        check("sys tap enters block", u.chat().inside && lines()[3].equals("  дальше:[1]2 3 x ( √"));
        u.onSys(3);
        check("sys double leaves block", !u.chat().inside && u.screen() == GlassesUi.Screen.CHAT);
        u.onMenuPick(0);
        check("list taps ignored on chat", u.screen() == GlassesUi.Screen.CHAT);
        uiType(u, "2", "+", "2");
        check("ui types 2+2", lines()[1].equals("2+2_"));
        ui(u, "XX");
        check("ui erase token (leave, then erase)", lines()[1].equals("2+_"));
        ui(u, "UTDDT");   // Меню
        check("Меню -> glasses menu", u.screen() == GlassesUi.Screen.MENU);
        u.onMenuPick(0);
        check("reopen keeps text, inside дальше", u.screen() == GlassesUi.Screen.CHAT && lines()[1].equals("2+_") && lines()[3].equals("  дальше:[1]2 3 x ( √"));
        uiType(u, "2");
        u.onSys(9);
        check("long press sends -> thinking", u.screen() == GlassesUi.Screen.THINKING && log.contains("ask:2+2") && lastText.equals(THINK));
        u.onSys(9); u.onSys(0); u.onGesture(2);
        check("thinking ignores input", count("ask") == 1 && u.screen() == GlassesUi.Screen.THINKING);
        u.onSys(3);
        check("sys double on thinking -> menu", u.screen() == GlassesUi.Screen.MENU);
        toChat(u);
        check("text cleared after send", lines()[1].equals("_"));
        u.onSys(3);
        check("double on empty chat first leaves дальше", u.screen() == GlassesUi.Screen.CHAT && !u.chat().inside);
        u.onSys(3);
        check("second double on empty chat -> menu", u.screen() == GlassesUi.Screen.MENU);
        toChat(u);
        ui(u, "XUTT");     // Отправить on empty
        check("empty send hint on glasses", u.screen() == GlassesUi.Screen.CHAT && count("ask") == 1 && lines()[2].equals(EMPTY_HINT));
        uiType(u, "1");
        ui(u, "UT");      // inside дальше after a digit: «Отправить» is the last item
        check("Отправить from дальше sends", log.contains("ask:1") && u.screen() == GlassesUi.Screen.THINKING);

        // send -> thinking -> late answer
        u = connected();
        toChat(u); uiType(u, "1"); u.onSys(9);
        check("send -> thinking", u.screen() == GlassesUi.Screen.THINKING && lastText.equals(THINK) && count("ask") == 1 && log.contains("ask:1"));
        u.onGesture(3);
        check("thinking double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onAnswer("late answer");
        check("answer after leaving thinking is shown and stored", u.screen() == GlassesUi.Screen.ANSWER && u.lastAnswer().equals("late answer"));

        // event guard (GlassesService drops identical events within the window)
        EventGuard g = new EventGuard();
        check("guard: first accepted", g.accept(3, 0, -1, 1000, 120));
        check("guard: same within window dropped", !g.accept(3, 0, -1, 1100, 120));
        check("guard: same after window accepted", g.accept(3, 0, -1, 1121, 120));
        check("guard: other type/kind accepted", g.accept(3, 3, -1, 1122, 120) && g.accept(2, 3, -1, 1123, 120));
        check("guard: other index accepted", g.accept(1, 0, 1, 1124, 350) && g.accept(1, 0, 2, 1125, 350) && !g.accept(1, 0, 2, 1400, 350));

        // thinking -> answer
        u = connected();
        toChat(u); uiType(u, "1"); u.onSys(9);
        u.onAnswer("short");
        check("thinking -> answer", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("1/1"));

        // answer arrives while typing / in menu
        u = connected();
        toChat(u);
        u.onAnswer("photo answer");
        check("answer while typing switches", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith("photo answer"));
        u = connected();
        u.onAnswer("photo answer");
        check("answer in menu switches", u.screen() == GlassesUi.Screen.ANSWER);

        // paging
        u = connected();
        u.onAnswer(longAnswer());
        check("page 1/N", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("1/") && !lastText.contains("1/1"));
        String p1 = lastText;
        int total = Integer.parseInt(p1.substring(p1.lastIndexOf('/') + 1).split(" ")[0]);
        check("footer on last line, 10 lines", p1.split("\n", -1).length == 10 && p1.split("\n", -1)[9].startsWith("1/" + total));
        u.onGesture(1);
        check("up on first page stays", lastText.equals(p1));
        u.onGesture(2);
        check("down -> page 2", lastText.split("\n", -1)[9].startsWith("2/" + total));
        u.onGesture(1);
        check("up -> page 1", lastText.equals(p1));
        u.onGesture(0);
        check("tap -> next page", lastText.split("\n", -1)[9].startsWith("2/" + total));
        for (int i = 0; i < total; i++) u.onGesture(2);
        check("down clamps at last", lastText.split("\n", -1)[9].startsWith(total + "/" + total) && u.screen() == GlassesUi.Screen.ANSWER);
        u.onGesture(0);
        check("tap on last -> menu", u.screen() == GlassesUi.Screen.MENU);
        pick(u, LAST);
        check("last answer restarts at page 1", lastText.equals(p1));
        u.onGesture(3);
        check("answer double -> menu", u.screen() == GlassesUi.Screen.MENU);
        check("multi page total >= 3", total >= 3);

        // pictures
        u = connected();
        u.onAnswer(WITH_DRAW);
        check("drawing -> picture", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 1 && log.contains("picture:4"));
        check("single picture hint: tap only", u.pictureHint(0).equals("тап — решение"));
        u.onGesture(1);
        check("picture: up on the first part stays", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 1);
        u.onSys(9);
        check("long press on picture ignored", u.screen() == GlassesUi.Screen.PICTURE);
        u.onSys(0);   // bare sys taps after image fragments are dropped by the link (QuietWindow), not here
        check("picture sys tap -> its solution page 1", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("1/1")
            && lastText.contains("Вот треугольник") && !lastText.contains("Готово") && !lastText.contains("g2draw")
            && lastText.contains("тап — дальше"));
        u.onSys(0);
        check("tap after the solution -> trailing text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Готово")
            && lastText.contains("тап — меню"));
        u.onGesture(1);
        check("up on the trailing text -> previous text", lastText.contains("Вот треугольник"));
        u.onGesture(1);
        check("up on the solution -> its picture", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 2);
        u.onGesture(2);
        check("picture: down -> next part", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Вот треугольник"));
        u.onSys(0); u.onSys(0);
        check("tap on the last page -> menu", u.screen() == GlassesUi.Screen.MENU);
        check("menu has drawing", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, LAST, DRAWING, DISC}));
        pick(u, DRAWING);
        check("drawing pick shows picture", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 3);
        u.onSys(3);
        check("picture sys double -> menu", u.screen() == GlassesUi.Screen.MENU);
        pick(u, DRAWING); u.onGesture(0);
        check("picture text tap -> answer page 1", u.screen() == GlassesUi.Screen.ANSWER);
        u.onGesture(3);
        u.onAnswer("plain");
        u.onGesture(3);
        check("no drawing in later answer: menu drops it", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, LAST, DISC}));

        // several tasks: one picture per task, each before its own solution
        u = connected();
        u.onAnswer(TWO_DRAW);
        check("two blocks: picture 1 first", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 1);
        check("two blocks: hint 1/2", u.pictureHint(0).equals("1/2  тап — решение") && u.pictureHint(2).equals("2/2  тап — решение"));
        u.onSys(0);
        check("two blocks: task 1 text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Задача 1")
            && !lastText.contains("Задача 2") && lastText.contains("тап — дальше"));
        u.onSys(0);
        check("two blocks: picture 2", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 2);
        u.onSys(0);
        check("two blocks: task 2 text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Задача 2")
            && !lastText.contains("Задача 1"));
        u.onSys(0);
        check("two blocks: trailing text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Итог") && lastText.contains("тап — меню"));
        u.onSys(0);
        check("two blocks: then menu with drawing", u.screen() == GlassesUi.Screen.MENU && has(DRAWING) && has(LAST));
        pick(u, DRAWING);
        check("two blocks: menu drawing opens picture 1", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 3);
        u.onGesture(2); u.onGesture(2);
        check("two blocks: swipes down reach picture 2", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 4);
        u.onGesture(1);
        check("two blocks: swipe up -> task 1 text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Задача 1"));
        u.onGesture(3); pick(u, LAST);
        check("two blocks: last answer opens task 1 text", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("Задача 1"));

        // several tasks, the middle block broken
        u = connected();
        u.onAnswer(THREE_MIDDLE_BAD);
        check("bad middle: picture 1 of 2", u.screen() == GlassesUi.Screen.PICTURE && u.pictureHint(0).equals("1/2  тап — решение"));
        u.onSys(0);
        check("bad middle: task 1 text", lastText.contains("Задача 1") && !lastText.contains(FAILED));
        u.onSys(0);
        check("bad middle: task 2 text with the note on top", u.screen() == GlassesUi.Screen.ANSWER
            && lastText.startsWith(FAILED + "\n") && lastText.contains("Задача 2"));
        u.onSys(0);
        check("bad middle: picture 2 of 2", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 2);
        u.onSys(0);
        check("bad middle: task 3 text, last", lastText.contains("Задача 3") && lastText.contains("тап — меню"));

        // a picture whose solution text comes after it
        u = connected();
        u.onAnswer("```g2draw\n" + TRIANGLE + "\n```\nРешение после рисунка.");
        check("block first: picture, hint tap", u.screen() == GlassesUi.Screen.PICTURE && u.pictureHint(0).equals("тап — решение"));
        u.onSys(0);
        check("block first: then the text", lastText.contains("Решение после рисунка"));
        u = connected();
        u.onAnswer("Только рисунок.\n```g2draw\n" + TRIANGLE + "\n```\n```g2draw\n" + TRIANGLE + "\n```");
        check("picture without text: no tap hint", u.pictureHint(2).equals("2/2"));

        // broken drawing
        u = connected();
        u.onAnswer(BAD_DRAW);
        check("bad drawing -> answer with note", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith(FAILED + "\n")
            && lastText.contains("Текст ответа") && count("picture") == 0);
        u.onGesture(3);
        check("bad drawing: no drawing item", !has(DRAWING) && has(LAST));
        u = connected();
        u.onAnswer("```g2draw\n{\"kind\":\n```");
        check("only bad block still shows note", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith(FAILED));

        // errors
        u = connected();
        u.onError("Claude не ответил");
        check("error message", u.screen() == GlassesUi.Screen.MESSAGE && lastText.startsWith("Claude") && lastText.contains("2×тап — меню"));
        u.onGesture(1);
        check("message ignores swipe", u.screen() == GlassesUi.Screen.MESSAGE);
        u.onGesture(0);
        check("message tap -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onError("x");
        u.onGesture(3);
        check("message double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u = connected();
        toChat(u); uiType(u, "1"); u.onSys(9);
        u.onError("fail");
        check("error during thinking", u.screen() == GlassesUi.Screen.MESSAGE);

        // ---- clarify with options
        String opt = "ВАРИАНТЫ:\n1) Сколько будет 2+2×2?\n\n2. Сколько будет 2+2, если считать в двоичной системе счисления, и как это записать подробно по шагам?\n"
            + "3 — Сколько будет (2+2)²?\nв столбик\n\nлишняя строка\n4) a\n5) b\n6) c";
        List<String> parsed = GlassesUi.parseOptions(opt);
        check("options: 1) 1. 1 — accepted, continuation appended, stray line skipped, max 5", parsed.size() == 5 && parsed.get(0).equals("Сколько будет 2+2×2?")
            && parsed.get(2).equals("Сколько будет (2+2)²? в столбик") && parsed.get(3).equals("a") && parsed.get(4).equals("b"));
        check("options: leading blank lines, markdown header", GlassesUi.parseOptions("\n\n  **ВАРИАНТЫ:**  \n1) x").equals(Arrays.asList("x")));
        check("options: header in line 2 or 3", GlassesUi.parseOptions("Ответ: 4\nВАРИАНТЫ:\n1) x").equals(Arrays.asList("x"))
            && GlassesUi.parseOptions("Вопрос неполный.\n\nНашёл похожие:\n## Варианты\n1) y").equals(Arrays.asList("y")));
        check("options: header after line 3 -> none", GlassesUi.parseOptions("a\nb\nc\nВАРИАНТЫ:\n1) x").isEmpty());
        check("options: header any case, no colon, # / > markdown", GlassesUi.parseOptions("варианты\n1) x").equals(Arrays.asList("x"))
            && GlassesUi.parseOptions("# ВАРИАНТЫ ЗАДАНИЙ\n1) x").equals(Arrays.asList("x"))
            && GlassesUi.parseOptions("> **Варианты:**\n1) x").equals(Arrays.asList("x")));
        check("options: bold numbers **1)** **2.**", GlassesUi.parseOptions("ВАРИАНТЫ:\n**1)** Первое\n**2.** **Второе**\n3) третье**")
            .equals(Arrays.asList("Первое", "Второе", "третье")));
        check("options: multi-line option", GlassesUi.parseOptions("ВАРИАНТЫ:\n1) Найдите x,\nесли 2x = 6\n2) другое\n  продолжение")
            .equals(Arrays.asList("Найдите x, если 2x = 6", "другое продолжение")));
        check("options: unnumbered line before the first option skipped", GlassesUi.parseOptions("ВАРИАНТЫ:\nвыберите:\n1) x").equals(Arrays.asList("x")));
        check("options: a word starting with ВАРИАНТ but not the header", GlassesUi.parseOptions("Вариант 1 подходит\n1) x").isEmpty());
        check("options: header without items -> none", GlassesUi.parseOptions("ВАРИАНТЫ:\nничего").isEmpty() && GlassesUi.parseOptions(null).isEmpty());
        check("options: one item is enough", GlassesUi.parseOptions("ВАРИАНТЫ:\n1 - только это").equals(Arrays.asList("только это")));
        String longTask = parsed.get(1);
        String label = GlassesUi.optionLabel(longTask);
        check("option label <= 64 chars with …", label.codePointCount(0, label.length()) <= 64 && label.endsWith("…") && longTask.startsWith(label.substring(0, label.length() - 1)));
        check("short label untouched", GlassesUi.optionLabel("Сколько будет 2+2×2?").equals("Сколько будет 2+2×2?"));
        u = connected();
        toChat(u); uiType(u, "2"); u.onSys(9);
        String question = "2";
        int menus = count("menu");
        u.onAnswer(opt);
        check("options answer -> OPTIONS list", u.screen() == GlassesUi.Screen.OPTIONS && count("menu") == menus + 1 && lastMenu.length == 6
            && lastMenu[0].equals("Сколько будет 2+2×2?") && lastMenu[1].equals(label) && lastMenu[5].equals("Отмена"));
        System.out.println("info:options_list=" + String.join(" | ", lastMenu).replace(' ', '·') + " ok");
        boolean rowsFit = true;
        for (String row : lastMenu) rowsFit &= row.codePointCount(0, row.length()) <= 64;
        check("option rows <= 64 chars", rowsFit);
        check("full option texts kept", u.options().equals(parsed));
        u.onGesture(1); u.onGesture(2); u.onSys(0); u.onSys(9);
        check("options ignore swipes and bare sys events", u.screen() == GlassesUi.Screen.OPTIONS);
        u.onMenuPick(1);
        check("pick -> thinking, chatChosen with the question and the full text", u.screen() == GlassesUi.Screen.THINKING && lastText.equals(THINK)
            && lastPrompt.equals(Prompts.chatChosen(question, longTask)) && log.get(log.size() - 1).equals("prompt:" + Prompts.chatChosen(question, longTask)));
        check("chatChosen text", Prompts.chatChosen("Сколько будет 2+", "T").equals(Prompts.CHAT + "\n\nИсходный вопрос: Сколько будет 2+"
            + "\n\nВыбранный вариант: T" + CHOSEN_NOTE));
        check("chatChosen without the question", Prompts.chatChosen(null, "T").equals(Prompts.CHAT + "\n\nВыбранный вариант: T" + CHOSEN_NOTE)
            && Prompts.chatChosen("  ", "T").equals(Prompts.chatChosen(null, "T")));
        check("chatChosen says: no options again", CHOSEN_NOTE.contains("не отвечай ВАРИАНТЫ"));
        u.onAnswer("4");
        check("the solved answer shows as text, options gone", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith("4") && u.options() == null);
        u = connected();
        u.onAnswer(opt);
        u.onMenuPick(5);
        check("Отмена -> menu", u.screen() == GlassesUi.Screen.MENU && count("ask") == 0 && count("prompt") == 0);
        pick(u, LAST);
        check("last answer reopens the options", u.screen() == GlassesUi.Screen.OPTIONS && lastMenu.length == 6);
        u.onSys(3);
        check("double tap on options -> menu", u.screen() == GlassesUi.Screen.MENU);
        pick(u, LAST);
        u.onMenuPick(9); u.onMenuPick(-1);
        check("bad option index ignored", u.screen() == GlassesUi.Screen.OPTIONS && count("prompt") == 0);
        u.onMenuPick(0);
        check("first option asks (photo answer: question unknown)", lastPrompt.equals(Prompts.chatChosen(null, "Сколько будет 2+2×2?")));
        u.onAnswer(opt);   // Claude answered ВАРИАНТЫ again for the chosen task: the question stays unknown
        u.onMenuPick(0);
        check("options again keep the original question", lastPrompt.equals(Prompts.chatChosen(null, "Сколько будет 2+2×2?")));
        u = connected();
        toChat(u); uiType(u, "7"); u.onSys(9);
        u.onAnswer(opt);
        u.onMenuPick(2);
        u.onAnswer(opt);
        u.onMenuPick(0);
        check("second ВАРИАНТЫ after a pick still carries the typed question", lastPrompt.equals(Prompts.chatChosen("7", "Сколько будет 2+2×2?")));
        u = connected();
        toChat(u); uiType(u, "8"); u.onSys(9);
        u.onAnswer("4");
        u.onAnswer(opt);   // e.g. a later photo answer: not tied to the chat question
        u.onMenuPick(0);
        check("options of a later answer do not reuse an answered question", lastPrompt.equals(Prompts.chatChosen(null, "Сколько будет 2+2×2?")));
        u = connected();
        u.onAnswer("ВАРИАНТЫ:\nне список");
        check("no parsed option -> normal text", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith("ВАРИАНТЫ:"));
        u = fresh();
        u.onAnswer(opt);
        check("options before connect only stored", log.isEmpty() && u.options().size() == 5);
        u.onConnected(); pick(u, LAST);
        check("options after reconnect via last answer", u.screen() == GlassesUi.Screen.OPTIONS);

        // ---- taps from either kind, on every screen
        u = connected();
        u.onAnswer(longAnswer());
        u.onSys(0);
        check("answer: sys tap -> next page", u.screen() == GlassesUi.Screen.ANSWER && lastText.split("\n", -1)[9].startsWith("2/"));
        u.onGesture(0);
        check("answer: text tap -> next page", lastText.split("\n", -1)[9].startsWith("3/"));
        u.onSys(9);
        check("answer: long press ignored", lastText.split("\n", -1)[9].startsWith("3/"));
        u.onSys(3);
        check("answer: sys double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onError("e");
        u.onSys(0);
        check("message: sys tap -> menu", u.screen() == GlassesUi.Screen.MENU);
        u = connected();
        toChat(u);
        u.onGesture(3); u.onGesture(0);
        check("chat: text double + text tap", u.chat().inside && u.chat().block == 0);
        uiType(u, "5");
        u.onGesture(3); u.onSys(0);   // mixed kinds
        check("chat: text double + sys tap", u.chat().inside && u.chat().block == 0 && u.chat().text.equals("5"));
        u.onGesture(5); u.onSys(4); u.onSys(1);
        check("other event types ignored", u.screen() == GlassesUi.Screen.CHAT && u.chat().text.equals("5") && u.chat().inside);
        u.onTap(9);
        check("chat: long press (any kind) sends", u.screen() == GlassesUi.Screen.THINKING && log.contains("ask:5"));
        u.onGesture(3);
        check("thinking: text double -> menu", u.screen() == GlassesUi.Screen.MENU);
        int n = log.size();
        u.onSys(0); u.onGesture(0); u.onSys(9);
        check("menu: taps of either kind do nothing (list picks only)", u.screen() == GlassesUi.Screen.MENU && log.size() == n);

        // ---- tap guard: keyed on type only, so the text and sys copies of one touch count once
        EventGuard tg = new EventGuard();
        check("tap guard: text tap then sys tap within 120 ms -> one", tg.accept(0, 0, -1, 5000, 120) && !tg.accept(0, 0, -1, 5050, 120));
        check("tap guard: a second touch after 120 ms counts", tg.accept(0, 0, -1, 5170, 120));
        check("tap guard: double tap right after a tap counts", tg.accept(0, 3, -1, 5180, 120) && !tg.accept(0, 3, -1, 5200, 120));

        // ---- quiet window for bare sys taps
        QuietWindow q = new QuietWindow();
        check("quiet: open by default", !q.quiet(0) && !q.quiet(1000));
        q.after(1000, QuietWindow.MS);
        check("quiet: 300 ms after a page change", q.quiet(1000) && q.quiet(1299) && !q.quiet(1300) && QuietWindow.MS == 300);
        q.hold();
        check("quiet: held during an image burst", q.quiet(5000) && q.quiet(99999));
        q.release(100000, QuietWindow.MS);
        check("quiet: 300 ms after the burst ends", q.quiet(100299) && !q.quiet(100300));
        q.after(200000, 300); q.after(200100, 100);
        check("quiet: a shorter window never cuts a longer one", q.quiet(200250));

        // ---- foreground: the current screen is sent again
        u = connected();
        n = count("menu");
        u.onForeground();
        check("foreground on menu -> menu again", count("menu") == n + 1 && u.screen() == GlassesUi.Screen.MENU);
        toChat(u); uiType(u, "3");
        String chatScreen = lastText;
        n = count("text");
        u.onForeground();
        check("foreground on chat -> same input screen", count("text") == n + 1 && lastText.equals(chatScreen) && u.chat().text.equals("3"));
        u.onAnswer(longAnswer());
        u.onGesture(2);
        String page2 = lastText;
        u.onForeground();
        check("foreground on answer -> same page", lastText.equals(page2) && u.screen() == GlassesUi.Screen.ANSWER);
        u.onError("Ошибка сети");
        String msg = lastText;
        u.onAnswer(WITH_DRAW);
        n = count("picture");
        u.onForeground();
        check("foreground on picture -> picture again", count("picture") == n + 1);
        u.onError("Ошибка сети");
        u.onForeground();
        check("foreground on message -> same message", lastText.equals(msg) && u.screen() == GlassesUi.Screen.MESSAGE);
        u.onAnswer(opt);
        n = count("menu");
        u.onForeground();
        check("foreground on options -> options list", count("menu") == n + 1 && u.screen() == GlassesUi.Screen.OPTIONS && lastMenu.length == 6);
        u.onSys(3); toChat(u); uiType(u, "1"); u.onSys(9);
        u.onForeground();
        check("foreground on thinking -> thinking", lastText.equals(THINK) && u.screen() == GlassesUi.Screen.THINKING);
        u.onDisconnected();
        n = log.size();
        u.onForeground();
        check("foreground while disconnected: nothing", log.size() == n);

        // ---- «буквы» remembers the last letter
        s = SliderInput.initial();
        check("letters: first visit starts at а", run(s, "XDDDDT").slider == 0);
        s = type(s, "к");
        int kIdx = idxOf(SliderInput.LETTERS, "к");
        check("letters: remembered after an insert", s.letter == kIdx);
        SliderInput.State entered = run(s, "XDDDDT");
        check("letters: entering starts at the last letter", entered.inside && entered.block == SliderInput.LETTER_BLOCK && entered.slider == kIdx
            && blockLine(entered, SliderInput.LETTER_BLOCK).contains("[к]"));
        s = type(s, "о");
        check("letters: next word letter typed correctly", s.text.equals("ко") && s.letter == idxOf(SliderInput.LETTERS, "о"));
        s = type(s, "5");
        check("letters: other blocks keep it", s.letter == idxOf(SliderInput.LETTERS, "о") && run(s, "XDDDDT").slider == idxOf(SliderInput.LETTERS, "о"));
        check("letters: other blocks still start at 0", run(s, "XDT").slider == 0);
        u = connected();
        toChat(u); uiType(u, "д", "о"); u.onSys(9);
        u.onSys(3); toChat(u);
        check("letters: kept across a send (session)", u.chat().text.isEmpty() && u.chat().letter == idxOf(SliderInput.LETTERS, "о"));
        ui(u, "XDDDDT");
        check("letters: after a send buckets open at the last letter", u.chat().slider == idxOf(SliderInput.LETTERS, "о") && u.chat().block == SliderInput.LETTER_BLOCK);

        // menu ignores gestures
        u = connected();
        n = log.size();
        u.onGesture(0); u.onGesture(1); u.onGesture(3);
        check("menu ignores gestures", u.screen() == GlassesUi.Screen.MENU && log.size() == n);
        // reconnect resets to menu
        u.onConnected();
        check("reconnect -> menu", u.screen() == GlassesUi.Screen.MENU);

        // disconnect: later answers and errors are only stored, nothing goes out
        u = connected();
        toChat(u);
        u.onDisconnected();
        n = log.size();
        u.onAnswer("after drop");
        u.onError("err"); u.onGesture(0); u.onSys(0); u.onSys(9); u.onMenuPick(0);
        check("disconnected answer only stored", log.size() == n && u.lastAnswer().equals("after drop"));
        check("disconnected screen is menu", u.screen() == GlassesUi.Screen.MENU);
        u.onConnected();
        check("reconnect after drop offers last answer", has(LAST) && u.screen() == GlassesUi.Screen.MENU);

        // auto-reconnect: the screen survives the drop and is drawn again
        u = connected();
        u.onAnswer(longAnswer());
        u.onGesture(2);
        String kept = lastText;
        u.onLinkLost();
        n = log.size();
        u.onGesture(2); u.onSys(0); u.onForeground();
        check("link lost: nothing sent, screen kept", log.size() == n && u.screen() == GlassesUi.Screen.ANSWER);
        u.onReconnected();
        check("reconnected: same answer page again", u.screen() == GlassesUi.Screen.ANSWER && lastText.equals(kept) && log.size() == n + 1);
        u = connected();
        u.onAnswer(TWO_DRAW); u.onSys(0); u.onSys(0);
        n = count("picture");
        u.onLinkLost(); u.onReconnected();
        check("reconnected: same picture again", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == n + 1);
        u = connected();
        toChat(u); uiType(u, "7");
        String typing = lastText;
        u.onLinkLost(); u.onReconnected();
        check("reconnected: chat input kept", u.screen() == GlassesUi.Screen.CHAT && lastText.equals(typing) && u.chat().text.equals("7"));
        u.onLinkLost(); u.onDisconnected();
        check("gave up: menu on the next connect", u.screen() == GlassesUi.Screen.MENU);
    }
}
'''


class GlassesUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-glasses-ui-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        d = cls.root / 'src'
        d.mkdir()
        (d / 'UiDriver.java').write_text(DRIVER, encoding='utf-8')
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'),
                                 *map(str, SOURCES), str(d / 'UiDriver.java')],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_ui_checks(self):
        result = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', str(self.root / 'bin'), PKG + '.UiDriver'],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertGreater(len(lines), 50)
        for line in lines:
            name, status = line.rsplit(' ', 1)
            with self.subTest(name):
                self.assertEqual(status, 'ok')


if __name__ == '__main__':
    unittest.main()
