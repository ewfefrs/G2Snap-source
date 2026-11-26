"""GlassesUi: screen controller transitions, driven through a recording fake Out (compiled on the desktop JVM)."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('GlassesUi.java', 'Wheel.java', 'AnswerText.java', 'Drawing.java', 'DrawParser.java',
                                 'DrawRaster.java', 'Font5x7.java', 'Bmp4.java')]
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.util.*;
public class UiDriver {
    static final List<String> log = new ArrayList<>();
    static String[] lastMenu;
    static String lastText;
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static final GlassesUi.Out OUT = new GlassesUi.Out() {
        public void menu(String[] items) { lastMenu = items; log.add("menu"); }
        public void text(String c) { lastText = c; log.add("text"); }
        public void picture(byte[][] t) { log.add("picture:" + t.length); }
        public void askChat(String q) { log.add("ask:" + q); }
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
    static String longAnswer() {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 60; i++) sb.append("строка ").append(i).append(" с текстом ответа\n");
        return sb.toString();
    }
    static void toChat(GlassesUi u) { pick(u, CHAT); }
    static void type(GlassesUi u, int swipes, int dir) { for (int i = 0; i < swipes; i++) u.onGesture(dir); }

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

        // chat input
        u = connected();
        toChat(u);
        check("chat screen", u.screen() == GlassesUi.Screen.CHAT && lastText.contains("[") && lastText.contains("свайп"));
        String[] lines = lastText.split("\n", -1);
        check("chat layout", lines.length == 5 && lines[1].isEmpty() && lines[0].isEmpty());
        check("wheel has no empty glyphs", !lastText.contains("[]") && !lines[2].contains("  "));
        String before = lastText;
        u.onGesture(2);
        check("swipe down moves wheel", !lastText.equals(before));
        u.onGesture(1);
        check("swipe up moves back", lastText.equals(before));
        u.onGesture(0);   // wheel starts on "1": types it
        check("tap types symbol", lastText.split("\n", -1)[0].equals("1"));
        // abc item is last in wheel: swipe up once from start goes backwards through the wheel
        u.onGesture(3);
        check("chat double -> menu", u.screen() == GlassesUi.Screen.MENU);

        // send: initial pos is "1" (index 3); OK is index 0 -> 3 swipes up
        u = connected();
        toChat(u);
        u.onGesture(0);   // text "1"
        type(u, 3, 1);    // to OK
        check("wheel shows OK", lastText.contains("[OK]"));
        u.onGesture(0);
        check("send -> thinking", u.screen() == GlassesUi.Screen.THINKING && lastText.equals(THINK) && count("ask") == 1 && log.contains("ask:1"));
        u.onGesture(0); u.onGesture(0); u.onGesture(1); u.onGesture(2);
        check("double send does not ask twice", count("ask") == 1 && u.screen() == GlassesUi.Screen.THINKING);
        u.onGesture(3);
        check("thinking double -> menu", u.screen() == GlassesUi.Screen.MENU);
        u.onAnswer("late answer");
        check("answer after leaving thinking is shown and stored", u.screen() == GlassesUi.Screen.ANSWER && u.lastAnswer().equals("late answer"));

        // blank send does nothing
        u = connected();
        toChat(u);
        type(u, 3, 1);
        u.onGesture(0);
        check("blank send ignored", u.screen() == GlassesUi.Screen.CHAT && count("ask") == 0);

        // long question
        u = connected();
        toChat(u);
        for (int i = 0; i < 50; i++) u.onGesture(0);
        check("long question tail", lastText.split("\n", -1)[0].length() == 38 && lastText.startsWith("…"));

        // thinking -> answer
        u = connected();
        toChat(u); u.onGesture(0); type(u, 3, 1); u.onGesture(0);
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
        toChat(u); u.onGesture(0); type(u, 3, 1); u.onGesture(0);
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
