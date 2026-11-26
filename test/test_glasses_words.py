"""WordSuggest and the «дальше» suggestions of SliderInput (compiled on the desktop JVM)."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('WordSuggest.java', 'SliderInput.java', 'GlassesUi.java', 'EventGuard.java', 'QuietWindow.java', 'AnswerText.java',
                                 'Drawing.java', 'DrawParser.java', 'DrawRaster.java', 'Font5x7.java', 'Bmp4.java', 'Prompts.java')]
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.util.*;
public class WordsDriver {
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static void info(String name, String v) { System.out.println("info:" + name + "=" + v.replace(' ', '·').replace("\n", " | ") + " ok"); }
    static List<String> L(String... s) { return Arrays.asList(s); }
    static boolean fits(String screen) {
        String[] ls = screen.split("\n", -1);
        if (ls.length > 10) return false;
        for (String l : ls) if (l.codePointCount(0, l.length()) > 38) return false;
        return true;
    }
    /** Types item: from outside, go to the block that has it, enter, move, tap (inside: leave first). */
    static SliderInput.State type(SliderInput.State s, String item) {
        if (s.inside) s = s.onDouble().state;
        for (int k = 0; k < SliderInput.BLOCKS; k++) {
            int i = Arrays.asList(s.items(s.block)).indexOf(item);
            if (i >= 0) {
                s = s.onTap().state;   // «буквы» opens at the last letter
                int n = s.items(s.block).length;
                for (int j = Math.floorMod(i - s.slider, n); j > 0; j--) s = s.onSwipe(1).state;
                return s.onTap().state;
            }
            s = s.onSwipe(1).state;
        }
        throw new AssertionError("no block has " + item);
    }
    static SliderInput.State typeAll(SliderInput.State s, String... items) { for (String it : items) s = type(s, it); return s; }
    /** The same through GlassesUi: swipes as text-page events, taps and double taps as system events. */
    static void uiType(GlassesUi u, String... items) {
        for (String item : items) {
            if (u.chat().inside) u.onSys(3);
            boolean done = false;
            for (int k = 0; k < SliderInput.BLOCKS && !done; k++) {
                int i = Arrays.asList(u.chat().items(u.chat().block)).indexOf(item);
                if (i >= 0) {
                    u.onSys(0);
                    int n = u.chat().items(u.chat().block).length;
                    for (int j = Math.floorMod(i - u.chat().slider, n); j > 0; j--) u.onGesture(2);
                    u.onSys(0);
                    done = true;
                } else u.onGesture(2);
            }
            if (!done) throw new AssertionError("no block has " + item);
        }
    }

    public static void main(String[] a) {
        WordSuggest w = new WordSuggest();
        // prefix
        check("prefix: trailing letters", WordSuggest.prefix("2+сло").equals("сло") && WordSuggest.prefix("сло ").isEmpty()
            && WordSuggest.prefix("").isEmpty() && WordSuggest.prefix(null).isEmpty() && WordSuggest.prefix("x2").isEmpty());
        // dictionary
        Set<String> uniq = new HashSet<>();
        boolean shortOk = true;
        for (String d : WordSuggest.DICT) { uniq.add(WordSuggest.norm(d)); if (d.length() > WordSuggest.MAX_WORD) shortOk = false; }
        check("dictionary ~300 words", uniq.size() >= 280);
        check("dictionary words <= 20 letters", shortOk);
        System.out.println("info:dict_unique=" + uniq.size() + " ok");
        List<String> slo = w.complete("сло", 5);
        check("сло -> сложение first", !slo.isEmpty() && slo.get(0).equals("сложение"));
        info("slo", String.join(",", slo));
        check("case-insensitive", w.complete("СЛО", 5).equals(slo) && w.complete("Сло", 5).equals(slo));
        List<String> obe = w.complete("объе", 5);
        check("ё = е, one form per word", obe.contains("объём") && !obe.contains("объем"));
        check("ё in the prefix", w.complete("объё", 5).equals(obe));
        check("< 2 letters: none", w.complete("с", 5).isEmpty() && w.complete("", 5).isEmpty() && w.complete(null, 5).isEmpty());
        check("non-letters: none", w.complete("с2", 5).isEmpty());
        check("max respected", w.complete("по", 5).size() == 5 && w.complete("по", 2).size() == 2);
        check("never the prefix itself", !w.complete("куб", 5).contains("куб") && w.complete("куб", 5).contains("куба"));
        check("dictionary order", w.complete("тр", 5).get(0).equals("треугольник"));

        // learning
        w.learn("Интересная задача про интересную гиперкубическую штуку, кот и пёс.");
        check("learns words >= 4 letters, not dictionary ones", w.learnedCount() == 4);   // интересная интересную гиперкубическую штуку
        check("learned words suggested", w.complete("интерес", 5).equals(L("интересная", "интересную")));
        w.learn("интересную интересную");
        check("frequency first", w.complete("интерес", 5).equals(L("интересную", "интересная")));
        w.learn("задумка");
        check("dictionary before learned", w.complete("зад", 5).equals(L("задача", "задачи", "задумка")));
        w.learn("абвгдеёжзийклмнопрстуфх");   // 23 letters
        check("too long not learned", w.learnedCount() == 5);
        WordSuggest copy = new WordSuggest();
        copy.importText(w.export());
        check("export/import round trip", copy.export().equals(w.export()) && copy.complete("интерес", 5).equals(w.complete("интерес", 5)));
        copy.importText("bad\nx\tnot\n\t5\n12ab\t3\n");
        check("import skips malformed lines", copy.learnedCount() == 5);
        WordSuggest cap = new WordSuggest();
        cap.learn("частый частый частый");
        StringBuilder many = new StringBuilder();
        for (int i = 0; i < 600; i++) many.append("слово").append((char) ('а' + i / 32 % 32)).append((char) ('а' + i % 32)).append(' ');
        cap.learn(many.toString());
        check("cap 500", cap.learnedCount() == WordSuggest.CAP);
        check("cap keeps the frequent word", cap.complete("част", 5).contains("частый"));

        // SliderInput: suggestions first in «дальше»
        WordSuggest dict = new WordSuggest();
        SliderInput.State s = typeAll(SliderInput.initial(dict), "с", "л", "о");
        String[] next = s.items(SliderInput.NEXT);
        check("suggestions first in дальше", next[0].equals("сложение") && Arrays.asList(next).contains(SliderInput.SPACE)
            && next.length == s.suggestions().length + SliderInput.NEXT_WORD.length);
        check("cursor on the first suggestion", s.inside && s.block == SliderInput.NEXT && s.slider == 0);
        check("render fits", fits(s.render()));
        info("screen_slo", s.render());
        SliderInput.State moved = s.onSwipe(1).state;
        info("screen_slo_slider1", moved.render());
        check("slider on suggestions fits", fits(moved.render()));
        SliderInput.Result r = s.onTap();
        check("pick replaces the word + space", r.action == SliderInput.Action.CHANGED && r.state.text.equals("сложение ")
            && r.state.tokenCount() == 1 && r.state.inside && r.state.block == SliderInput.NEXT && r.state.slider == 0);
        check("after the pick: no suggestions, start items", r.state.suggestions().length == 0
            && Arrays.equals(r.state.items(SliderInput.NEXT), SliderInput.NEXT_START));
        SliderInput.State erased = r.state.onDouble().state.onDouble().state;
        check("double tap erases the picked word whole", erased.text.isEmpty() && erased.tokenCount() == 0);
        s = typeAll(SliderInput.initial(dict), "2", "+", "с", "л");
        info("screen_2plus_sl", s.render());
        s = s.onTap().state;
        check("pick after an operator keeps it", s.text.equals("2+сложение ") && s.tokenCount() == 3);
        check("one-letter word: no suggestions", typeAll(SliderInput.initial(dict), "с").suggestions().length == 0);
        check("no source: no suggestions", typeAll(SliderInput.initial(), "с", "л", "о").suggestions().length == 0);
        SliderInput.State multi = new SliderInput.State("2сл", new int[]{2, 1}, SliderInput.NEXT, true, 0, null, dict);
        multi = multi.onTap().state;
        check("token straddling the word keeps its head", multi.text.equals("2сложение ") && multi.tokenCount() == 1);
        StringBuilder longText = new StringBuilder();
        int[] toks = new int[197];
        for (int i = 0; i < 195; i++) { longText.append('0'); toks[i] = 1; }
        longText.append("сл"); toks[195] = 1; toks[196] = 1;
        SliderInput.State full = new SliderInput.State(longText.toString(), toks, SliderInput.NEXT, true, 0, null, dict);
        SliderInput.State refused = full.onTap().state;
        check("pick over the limit: hint, text kept", refused.text.equals(longText.toString()) && SliderInput.LIMIT_HINT.equals(refused.hint));
        java.util.Random rnd = new java.util.Random(11);
        boolean allFit = true;
        WordSuggest rich = new WordSuggest();
        rich.learn("перпендикулярность параллелепипедами интегрирование");
        s = SliderInput.initial(rich);
        for (int i = 0; i < 20000 && allFit; i++) {
            char g = "UDDTTX".charAt(rnd.nextInt(6));
            SliderInput.Result x = g == 'U' ? s.onSwipe(-1) : g == 'D' ? s.onSwipe(1) : g == 'T' ? s.onTap() : s.onDouble();
            if (x.action == SliderInput.Action.CHANGED) s = x.state;
            if (!fits(s.render())) { allFit = false; info("overflow", s.render()); }
        }
        check("random walk with suggestions: every screen <= 10 lines x 38", allFit);

        // GlassesUi learns the questions it sends and offers suggestions
        List<String> asks = new ArrayList<>();
        GlassesUi.Out out = new GlassesUi.Out() {
            public void menu(String[] items) {}
            public void text(String c) {}
            public void picture(byte[][] t) {}
            public void askChat(String q) { asks.add(q); }
            public void startVoice() {}
            public void disconnect() {}
        };
        WordSuggest ws = new WordSuggest();
        GlassesUi u = new GlassesUi(out, ws);
        check("ui uses the given words", u.words() == ws && u.chat().words == ws);
        u.onConnected();
        u.onMenuPick(0);   // Чат
        uiType(u, "к", "о", "т", "я", "т", "а");
        check("ui chat state carries words", u.chat().words == ws && u.chat().text.equals("котята"));
        check("unknown word: no suggestions yet", u.chat().suggestions().length == 0);
        u.onSys(9);
        check("ui sends котята", asks.size() == 1 && u.screen() == GlassesUi.Screen.THINKING);
        check("sent question learned", ws.complete("котя", 5).equals(L("котята")));
        check("fresh input keeps the words", u.chat().words == ws && u.chat().text.isEmpty());
    }
}
'''


class GlassesWordsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-glasses-words-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        d = cls.root / 'src'
        d.mkdir()
        (d / 'WordsDriver.java').write_text(DRIVER, encoding='utf-8')
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'),
                                 *map(str, SOURCES), str(d / 'WordsDriver.java')],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_words_checks(self):
        result = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', str(self.root / 'bin'), PKG + '.WordsDriver'],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertGreater(len(lines), 30)
        for line in lines:
            name, status = line.rsplit(' ', 1)
            with self.subTest(name):
                self.assertEqual(status, 'ok')

    def test_service_persists_learned_words(self):
        src = (GLASSES / 'GlassesService.java').read_text(encoding='utf-8')
        self.assertIn('WORDS = "glasses_words"', src)
        self.assertIn('new GlassesUi(new Out(), words)', src)
        self.assertIn('words.importText(learned)', src)
        self.assertIn('words.learn(DrawParser.split(raw).text)', src)
        self.assertIn('putString(WORDS, words.export())', src)
        ui = (GLASSES / 'GlassesUi.java').read_text(encoding='utf-8')
        self.assertIn('words.learn(r.text);', ui)
        for name in ('WordSuggest.java', 'SliderInput.java', 'GlassesUi.java'):
            self.assertNotIn('import android', (GLASSES / name).read_text(encoding='utf-8'), name)


if __name__ == '__main__':
    unittest.main()
