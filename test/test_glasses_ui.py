"""GlassesUi: screen controller transitions, driven through a recording fake Out (compiled on the desktop JVM)."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('GlassesUi.java', 'ChatKeyboard.java', 'AnswerText.java', 'Drawing.java', 'DrawParser.java',
                                 'DrawRaster.java', 'Font5x7.java', 'Bmp4.java')]
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.util.*;
public class UiDriver {
    static final List<String> log = new ArrayList<>();
    static String[] lastMenu;
    static String lastText;
    static String[] lastKeys;
    static String lastHeader;
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static final GlassesUi.Out OUT = new GlassesUi.Out() {
        public void menu(String[] items) { lastMenu = items; log.add("menu"); }
        public void text(String c) { lastText = c; log.add("text"); }
        public void keyboard(String h, String[] k) { lastHeader = h; lastKeys = k; log.add("keyboard"); }
        public void header(String c) { lastHeader = c; log.add("header"); }
        public void picture(byte[][] t) { log.add("picture:" + t.length); }
        public void askChat(String q) { log.add("ask:" + q); }
        public void startVoice() { log.add("voice"); }
        public void disconnect() { log.add("disconnect"); }
    };
    static int count(String s) { int n = 0; for (String l : log) if (l.equals(s) || l.startsWith(s + ":")) n++; return n; }
    static GlassesUi fresh() { log.clear(); lastMenu = null; lastText = null; lastKeys = null; lastHeader = null; return new GlassesUi(OUT); }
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
    static String longAnswer() {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 60; i++) sb.append("строка ").append(i).append(" с текстом ответа\n");
        return sb.toString();
    }
    static void toChat(GlassesUi u) { pick(u, CHAT); }
    static int keyIdx(String label) {
        for (int i = 0; i < lastKeys.length; i++) if (lastKeys[i].equals(label)) return i;
        throw new AssertionError("no key " + label + " in " + Arrays.toString(lastKeys));
    }
    static void key(GlassesUi u, String label) { u.onMenuPick(keyIdx(label)); }
    static void keys(GlassesUi u, String... labels) { for (String l : labels) key(u, l); }
    static String line1() { return lastHeader.split("\n", -1)[0]; }
    static String line2() { return lastHeader.split("\n", -1)[1]; }
    static final String SEND = "Отправить", DEL = "Стереть", SPACE = "Пробел", TO_DIGITS = "К цифрам",
        TO_ABC = "К алфавиту", BACK = "Назад", SIGNS_KEY = "Знаки", LETTERS_KEY = "Буквы",
        EMPTY_HINT = "Пусто — наберите вопрос", LONG_HINT = "Слишком длинно";
    static final String[] MAIN = {"0","1","2","3","4","5","6","7","8","9","+","\u2212","\u00d7","\u00f7","=",
        SIGNS_KEY, LETTERS_KEY, DEL, SEND, BACK};
    static final String[] SIGNS = {"(",")",".",",","^","\u221a","%","x","y","/",":","?",SPACE,TO_DIGITS};
    static final String[] LETTERS = {"А—Ё","Ж—М","Н—У","Ф—Ъ","Ы—Я",SPACE,DEL,TO_DIGITS,SEND};
    static final String[] GROUP2 = {"ж","з","и","й","к","л","м",TO_ABC};
    static String repeat(String s, int n) { StringBuilder b = new StringBuilder(); for (int i = 0; i < n; i++) b.append(s); return b.toString(); }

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

        // chat keyboard: native list + header (EvenStudy mechanic)
        u = connected();
        toChat(u);
        check("chat opens keyboard", u.screen() == GlassesUi.Screen.CHAT && count("keyboard") == 1 && count("text") == 0);
        check("main keys", Arrays.equals(lastKeys, MAIN) && lastKeys.length <= 20);
        check("initial header", lastHeader.equals("Вопрос: \n"));
        keys(u, "2", "+", "2");
        check("digits update header only", count("keyboard") == 1 && count("header") == 3 && line1().equals("Вопрос: 2+2"));
        u.onGesture(0); u.onGesture(1); u.onGesture(2);
        check("swipes and taps as gestures ignored", u.screen() == GlassesUi.Screen.CHAT && count("header") == 3 && count("keyboard") == 1);
        keys(u, "\u2212", "\u00d7", "\u00f7", "=");
        check("real operator glyphs", line1().equals("Вопрос: 2+2\u2212\u00d7\u00f7="));
        keys(u, DEL, DEL);
        check("erase last two", line1().equals("Вопрос: 2+2\u2212\u00d7") && count("keyboard") == 1);
        key(u, SIGNS_KEY);
        check("signs keyset", count("keyboard") == 2 && Arrays.equals(lastKeys, SIGNS) && line1().equals("Вопрос: 2+2\u2212\u00d7"));
        keys(u, "\u221a", "x", SPACE, SPACE, "?");
        check("signs type, one space", line1().equals("Вопрос: 2+2\u2212\u00d7\u221ax ?") && count("keyboard") == 2);
        key(u, TO_DIGITS);
        check("back to digits", count("keyboard") == 3 && Arrays.equals(lastKeys, MAIN));
        key(u, LETTERS_KEY);
        check("letters keyset", count("keyboard") == 4 && Arrays.equals(lastKeys, LETTERS));
        key(u, "Ж—М");
        check("group keyset", count("keyboard") == 5 && Arrays.equals(lastKeys, GROUP2));
        keys(u, "й", "к");
        check("letters stay on group", count("keyboard") == 5 && Arrays.equals(lastKeys, GROUP2) && line1().endsWith("?йк"));
        key(u, TO_ABC);
        check("to alphabet", count("keyboard") == 6 && Arrays.equals(lastKeys, LETTERS));
        key(u, "А—Ё");
        check("first group", Arrays.equals(lastKeys, new String[]{"а","б","в","г","д","е","ё",TO_ABC}));
        key(u, TO_ABC); key(u, "Ы—Я");
        check("last group", Arrays.equals(lastKeys, new String[]{"ы","ь","э","ю","я",TO_ABC}));
        key(u, TO_ABC); key(u, "Н—У");
        check("third group", Arrays.equals(lastKeys, new String[]{"н","о","п","р","с","т","у",TO_ABC}));
        key(u, TO_ABC); key(u, "Ф—Ъ");
        check("fourth group", Arrays.equals(lastKeys, new String[]{"ф","х","ц","ч","ш","щ","ъ",TO_ABC}));
        key(u, TO_ABC);
        keys(u, DEL, SPACE);
        check("letters erase + space", line1().equals("Вопрос: 2+2\u2212\u00d7\u221ax ?й "));
        key(u, TO_DIGITS);
        u.onGesture(3);
        check("chat double -> menu", u.screen() == GlassesUi.Screen.MENU && count("menu") == 2);
        u.onMenuPick(0);   // a list tap on MENU is a menu pick again
        check("reopen chat keeps text, main keys", u.screen() == GlassesUi.Screen.CHAT && Arrays.equals(lastKeys, MAIN)
            && line1().equals("Вопрос: 2+2\u2212\u00d7\u221ax ?й "));
        key(u, BACK);
        check("Назад -> menu", u.screen() == GlassesUi.Screen.MENU);
        toChat(u);
        key(u, LETTERS_KEY);
        key(u, SEND);
        check("send from letters", u.screen() == GlassesUi.Screen.THINKING && log.contains("ask:2+2\u2212\u00d7\u221ax ?й"));
        u.onMenuPick(0); u.onMenuPick(18);
        check("taps while thinking ignored", count("ask") == 1 && u.screen() == GlassesUi.Screen.THINKING);
        u.onGesture(3);
        toChat(u);
        check("text cleared after send", lastHeader.equals("Вопрос: \n") && Arrays.equals(lastKeys, MAIN));

        // send: digits then Отправить
        u = connected();
        toChat(u);
        keys(u, "1", SEND);
        check("send -> thinking", u.screen() == GlassesUi.Screen.THINKING && lastText.equals(THINK) && count("ask") == 1 && log.contains("ask:1"));
        u.onGesture(0); u.onGesture(0); u.onGesture(1); u.onGesture(2);
        check("double send does not ask twice", count("ask") == 1 && u.screen() == GlassesUi.Screen.THINKING);
        u.onGesture(3);
        check("thinking double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onAnswer("late answer");
        check("answer after leaving thinking is shown and stored", u.screen() == GlassesUi.Screen.ANSWER && u.lastAnswer().equals("late answer"));

        // empty send: hint in header, nothing asked; next key clears the hint
        u = connected();
        toChat(u);
        key(u, SEND);
        check("empty send hint", u.screen() == GlassesUi.Screen.CHAT && count("ask") == 0 && lastHeader.equals("Вопрос: \n" + EMPTY_HINT));
        key(u, SIGNS_KEY); key(u, SPACE);
        check("space on empty text ignored", line1().equals("Вопрос: ") && line2().isEmpty());
        key(u, TO_DIGITS); key(u, DEL);
        check("erase on empty safe", line1().equals("Вопрос: "));
        key(u, "7");
        check("hint cleared by next key", lastHeader.equals("Вопрос: 7\n"));

        // long question: header tail, 200 limit
        u = connected();
        toChat(u);
        for (int i = 0; i < 75; i++) key(u, "5");
        check("header tail 70 with ellipsis", line1().equals("Вопрос: …" + repeat("5", 70)));
        for (int i = 0; i < 125; i++) key(u, "6");
        check("200 chars accepted", line2().isEmpty() && line1().equals("Вопрос: …" + repeat("6", 70)));
        key(u, "7");
        check("201st refused with hint", line2().equals(LONG_HINT) && line1().endsWith("6"));
        key(u, SIGNS_KEY); key(u, SPACE);
        check("space at limit refused", line2().equals(LONG_HINT) && line1().endsWith("6"));
        key(u, TO_DIGITS); key(u, SEND);
        check("long send is all 200", log.contains("ask:" + repeat("5", 75) + repeat("6", 125)));

        // pure model
        ChatKeyboard.State s = ChatKeyboard.initial();
        check("model initial", s.text.isEmpty() && s.level == ChatKeyboard.Level.MAIN && Arrays.equals(s.labels(), MAIN));
        check("model bad index ignored", s.select(-1).action == ChatKeyboard.Action.IGNORED && s.select(20).action == ChatKeyboard.Action.IGNORED);
        check("model digit changed", s.select(3).action == ChatKeyboard.Action.CHANGED && s.select(3).state.text.equals("3"));
        check("model keyset", s.select(15).action == ChatKeyboard.Action.KEYSET_CHANGED && s.select(15).state.level == ChatKeyboard.Level.SIGNS);
        check("model back", s.select(19).action == ChatKeyboard.Action.BACK);
        check("model empty", s.select(18).action == ChatKeyboard.Action.EMPTY);
        ChatKeyboard.State emoji = ChatKeyboard.typed("a\uD83D\uDE00");
        check("model erase whole code point", emoji.select(17).state.text.equals("a"));
        check("model send", ChatKeyboard.typed(" 2+2 ").select(18).action == ChatKeyboard.Action.SEND
            && ChatKeyboard.typed(" 2+2 ").select(18).state.question().equals("2+2"));
        ChatKeyboard.State letters = s.select(16).state;
        ChatKeyboard.State group = letters.select(0).state;
        check("model group", group.level == ChatKeyboard.Level.GROUP && group.group == 0 && group.labels().length == 8);
        check("model letter stays", group.select(6).state.text.equals("ё") && group.select(6).state.level == ChatKeyboard.Level.GROUP
            && group.select(6).action == ChatKeyboard.Action.CHANGED);
        check("model limit counts code points", ChatKeyboard.typed(repeat("\uD83D\uDE00", 200)).select(1).action == ChatKeyboard.Action.LIMIT);

        // thinking -> answer
        u = connected();
        toChat(u); keys(u, "1", SEND);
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
        u.onGesture(1); u.onGesture(2);
        check("picture ignores swipes", u.screen() == GlassesUi.Screen.PICTURE);
        u.onGesture(0);
        check("picture tap -> answer page 1", u.screen() == GlassesUi.Screen.ANSWER && lastText.contains("1/1")
            && lastText.contains("Готово") && !lastText.contains("g2draw"));
        u.onGesture(3);
        check("menu has drawing", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, LAST, DRAWING, DISC}));
        pick(u, DRAWING);
        check("drawing pick shows picture", u.screen() == GlassesUi.Screen.PICTURE && count("picture") == 2);
        u.onGesture(3);
        check("picture double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onAnswer("plain");
        u.onGesture(3);
        check("no drawing in later answer: menu drops it", Arrays.equals(lastMenu, new String[]{CHAT, VOICE, LAST, DISC}));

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
        toChat(u); keys(u, "1", SEND);
        u.onError("fail");
        check("error during thinking", u.screen() == GlassesUi.Screen.MESSAGE);

        // menu ignores gestures
        u = connected();
        int n = log.size();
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
        u.onError("err"); u.onGesture(0); u.onMenuPick(0);
        check("disconnected answer only stored", log.size() == n && u.lastAnswer().equals("after drop"));
        check("disconnected screen is menu", u.screen() == GlassesUi.Screen.MENU);
        u.onConnected();
        check("reconnect after drop offers last answer", has(LAST) && u.screen() == GlassesUi.Screen.MENU);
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
