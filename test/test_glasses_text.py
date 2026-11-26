"""Symbol wheel and answer text cleanup/pagination (ports of g2-chat wheel/sanitize/paginate).

Java sources are compiled on the desktop JVM; text goes in and out as UTF-8 hex because
argv/stdout encodings are not reliable on Windows.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
WHEEL = GLASSES / 'Wheel.java'
ANSWER = GLASSES / 'AnswerText.java'
PKG = 'io.github.ewfefrs.g2snap.glasses'

WHEEL_DRIVER = '''package %s;
public class WheelDriver {
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static String join(String[] a) { return String.join("|", a); }
    static String cur(Wheel.State s) { return Wheel.items(s.abc)[s.pos]; }
    static Wheel.State at(boolean abc, String token, String text) {
        String[] it = Wheel.items(abc);
        for (int i = 0; i < it.length; i++) if (it[i].equals(token)) return new Wheel.State(text, abc, i);
        throw new IllegalStateException(token);
    }
    public static void main(String[] a) {
        check("num_order", join(Wheel.items(false)).equals(
            "send|del|0|1|2|3|4|5|6|7|8|9|+|\\u2212|\\u00d7|\\u00f7|=|(|)|.|^|\\u221a|%%|x| |?|mode"));
        StringBuilder abc = new StringBuilder("send|del");
        for (char c : ("\\u0430\\u0431\\u0432\\u0433\\u0434\\u0435\\u0451\\u0436\\u0437\\u0438\\u0439\\u043a\\u043b\\u043c\\u043d\\u043e\\u043f\\u0440\\u0441\\u0442\\u0443\\u0444\\u0445\\u0446\\u0447\\u0448\\u0449\\u044a\\u044b\\u044c\\u044d\\u044e\\u044f"
            + " abcdefghijklmnopqrstuvwxyz").toCharArray()) abc.append('|').append(c);
        check("abc_order", join(Wheel.items(true)).equals(abc + "|mode"));
        Wheel.State init = Wheel.initial();
        check("initial_is_1", cur(init).equals("1") && init.text.isEmpty() && !init.abc);
        int n = Wheel.items(false).length;
        check("wrap_forward", Wheel.move(new Wheel.State("", false, n - 1), 1).pos == 0);
        check("wrap_back", Wheel.move(new Wheel.State("", false, 0), -1).pos == n - 1);
        check("move_keeps_text", Wheel.move(new Wheel.State("ab", false, 5), 1).text.equals("ab"));

        check("del_removes_last", Wheel.press(at(false, "del", "ab")).state.text.equals("a"));
        check("del_empty_safe", Wheel.press(at(false, "del", "")).state.text.equals(""));
        check("del_action", Wheel.press(at(false, "del", "ab")).action == Wheel.Action.DELETE_ONLY);
        check("send_empty_none", Wheel.press(at(false, "send", "")).action == Wheel.Action.NONE);
        check("send_blank_none", Wheel.press(at(false, "send", "  ")).action == Wheel.Action.NONE);
        check("send_text", Wheel.press(at(false, "send", "2+2")).action == Wheel.Action.SEND);
        check("send_keeps_text", Wheel.press(at(false, "send", "2+2")).state.text.equals("2+2"));
        Wheel.State toAbc = Wheel.press(at(false, "mode", "q")).state;
        check("mode_to_abc", toAbc.abc && toAbc.text.equals("q") && cur(toAbc).equals("\\u0430"));
        Wheel.State back = Wheel.press(at(true, "mode", "")).state;
        check("mode_to_num", !back.abc && cur(back).equals("1"));
        Wheel.Result ins = Wheel.press(init);
        check("char_insert_keeps_pos", ins.state.text.equals("1") && ins.state.pos == init.pos && ins.action == Wheel.Action.NONE);
        check("space_inserts", Wheel.press(at(false, " ", "a")).state.text.equals("a "));
        check("minus_inserts", Wheel.press(at(false, "\\u2212", "")).state.text.equals("\\u2212"));
        check("abc_char_inserts", Wheel.press(at(true, "\\u0451", "")).state.text.equals("\\u0451"));

        Wheel.State s = Wheel.initial();
        int gestures = 0;
        for (char ch : "125\\u00d748".toCharArray()) {
            String[] it = Wheel.items(s.abc);
            int len = it.length, target = -1;
            for (int i = 0; i < len; i++) if (it[i].equals(String.valueOf(ch))) target = i;
            int fwd = ((target - s.pos) %% len + len) %% len;
            int dir = fwd <= len - fwd ? 1 : -1;
            int steps = Math.min(fwd, len - fwd);
            for (int k = 0; k < steps; k++) { s = Wheel.move(s, dir); gestures++; }
            s = Wheel.press(s).state;
            gestures++;
        }
        check("typing_125x48", s.text.equals("125\\u00d748"));
        check("typing_gestures_bounded", gestures <= 29);

        String out = Wheel.render(init, 9);
        check("render_brackets_current", out.contains("[1]") && out.indexOf('[') == out.lastIndexOf('['));
        check("render_window_9", out.split(" ").length == 9);
        check("render_window_5", Wheel.render(init, 5).equals("<- 0 [1] 2 3"));
        check("render_window_clamped", Wheel.render(init, 999).split(" ").length == n);
        check("label_OK", Wheel.render(new Wheel.State("", false, 0), 9).contains("[OK]"));
        check("label_del", Wheel.render(new Wheel.State("", false, 1), 9).contains("[<-]"));
        check("label_space", Wheel.render(at(false, " ", ""), 9).contains("[_]"));
        check("label_abc", Wheel.render(new Wheel.State("", false, n - 1), 9).contains("[abc]"));
        check("label_123", Wheel.render(new Wheel.State("", true, Wheel.items(true).length - 1), 9).contains("[123]"));
        boolean clean = true;
        for (boolean ab : new boolean[]{false, true})
            for (int p = 0; p < Wheel.items(ab).length; p++) {
                String r = Wheel.render(new Wheel.State("", ab, p), 9);
                for (String bad : new String[]{"\\u232b", "\\u23ce", "\\ud83c\\udfa4", "\\u2423", "\\u2713", "\\u0413\\u043e\\u043b\\u043e\\u0441"})
                    if (r.contains(bad)) clean = false;
                if (r.contains("  ") || r.startsWith(" ") || r.endsWith(" ")) clean = false;
            }
        check("render_no_blank_or_bad_glyphs", clean);
    }
}
''' % PKG

TEXT_DRIVER = '''package %s;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.List;
public class TextDriver {
    static String hex(String s) {
        StringBuilder b = new StringBuilder();
        for (byte x : s.getBytes(StandardCharsets.UTF_8)) b.append(String.format("%%02x", x & 0xff));
        return b.length() == 0 ? "-" : b.toString();
    }
    static String unhex(String h) {
        if (h.equals("-")) return "";
        byte[] b = new byte[h.length() / 2];
        for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(h.substring(2 * i, 2 * i + 2), 16);
        return new String(b, StandardCharsets.UTF_8);
    }
    public static void main(String[] a) throws IOException {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
        String line;
        while ((line = in.readLine()) != null) {
            String text = unhex(line.trim());
            if (a[0].equals("clean")) System.out.println(hex(AnswerText.clean(text)));
            else if (a[0].equals("math")) System.out.println(hex(AnswerText.toModelMath(text)));
            else {
                List<String> pages = AnswerText.pages(text, Integer.parseInt(a[1]), Integer.parseInt(a[2]), Integer.parseInt(a[3]));
                StringBuilder b = new StringBuilder();
                for (String p : pages) b.append(b.length() == 0 ? "" : " ").append(hex(p));
                System.out.println(b);
            }
        }
    }
}
''' % PKG


def h(s):
    return s.encode('utf-8').hex() or '-'


def unh(x):
    return '' if x == '-' else bytes.fromhex(x).decode('utf-8')


class JavaText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-glasses-text-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        d = cls.root / 'src'
        d.mkdir()
        (d / 'WheelDriver.java').write_text(WHEEL_DRIVER, encoding='utf-8')
        (d / 'TextDriver.java').write_text(TEXT_DRIVER, encoding='utf-8')
        # drivers share the package with the sources (package-private access)
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'),
                                 str(WHEEL), str(ANSWER), str(d / 'WheelDriver.java'), str(d / 'TextDriver.java')],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    @classmethod
    def run_java(cls, name, *args, stdin=''):
        result = subprocess.run([cls.java, '-Dfile.encoding=UTF-8', '-cp', str(cls.root / 'bin'), PKG + '.' + name, *args],
                                input=stdin, capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return result.stdout.splitlines()

    @classmethod
    def batch(cls, mode, inputs, *args):
        out = cls.run_java('TextDriver', mode, *args, stdin=''.join(h(i) + '\n' for i in inputs))
        assert len(out) == len(inputs), out
        return out


class WheelTest(JavaText):
    def test_wheel_checks(self):
        lines = self.run_java('WheelDriver')
        self.assertGreater(len(lines), 30)
        for line in lines:
            name, status = line.rsplit(' ', 1)
            with self.subTest(name):
                self.assertEqual(status, 'ok')


CLEAN_CASES = [
    # basic (sanitize.test.ts: stripMarkdown)
    ('**Ответ:** $6000$', 'Ответ: 6000'),
    ('\\frac{1}{2}', '1/2'),
    ('# Шаги\n1. a', 'Шаги\n1. a'),
    ('```js\nx=1\n```\n* a\n• b\n2 \\cdot 3 and `y`', 'x=1\n- a\n- b\n2 * 3 and y'),
    # LaTeX
    (r'\(\sqrt{x}\)', '√(x)'),
    (r'\frac{\frac{1}{2}}{3}', '(1/2)/3'),
    (r'\frac{1+2}{3}', '(1+2)/3'),
    (r'\dfrac{a}{b+c}', 'a/(b+c)'),
    (r'\sqrt{\frac{1}{4}}', '√(1/4)'),
    (r'\boxed{6000}', '6000'),
    (r'\boxed{\frac{1}{2}}', '1/2'),
    (r'x^{2} \approx 4 \pm 1', 'x^2 ~ 4 +- 1'),
    (r'x^{n+1}', 'x^(n+1)'),
    (r'5 \text{км}', '5 км'),
    (r'\mathrm{a} + \mathbf{b}', 'a + b'),
    (r'\left( x \right)', '(x)'),
    (r'\[ 125 \times 48 \]', '125 × 48'),
    (r'6 \div 2 \cdot 3', '6 ÷ 2 * 3'),
    (r'a \le b \ge c \ne d \to e', 'a <= b >= c != d -> e'),
    (r'a \leq b \geq c \neq d', 'a <= b >= c != d'),
    (r'\alpha{1} = 2', '1 = 2'),
    (r'2\times3 = 6', '2×3 = 6'),
    (r'125\cdot4', '125*4'),
    (r'8\div2\le5', '8÷2<=5'),
    (r'\frac12', '1/2'),
    (r'\frac{1}2', '1/2'),
    (r'\frac1{2}', '1/2'),
    (r'\frac{1+x}2', '(1+x)/2'),
    (r'2\pi r', '2pi r'),
    (r'x \to \infty', 'x -> inf'),
    (r'x \in \mathbb{R}', 'x in R'),
    (r'\sqrt[3]{8}', '3√(8)'),
    ('$x^2$ и $$y$$', 'x^2 и y'),
    ('Ответ: $6000$', 'Ответ: 6000'),
    ('$5 и $10', '$5 и $10'),
    ('стоит $5.', 'стоит $5.'),
    # markdown
    ('*italic* слово', 'italic слово'),
    ('это *курсив*.', 'это курсив.'),
    ('_italic_', 'italic'),
    ('2*3*4', '2*3*4'),
    ('(2)*(3)*(4)', '(2)*(3)*(4)'),
    ('(*курсив*)', '(курсив)'),
    ('|x| = 5', '|x| = 5'),
    ('a | b', 'a | b'),
    ('snake_case_name', 'snake_case_name'),
    ('[link](https://x.y/z)', 'link'),
    ('~~x~~ y', 'x y'),
    ('> quote\n>> deep', 'quote\ndeep'),
    ('x > 5', 'x > 5'),
    ('| a | b |\n|---|:---:|\n| 1 | 2 |', 'a  b\n1  2'),
    ('  padded  \n\tline ', 'padded\nline'),
    ('код: ```\nif (a) { b }\n```\nи `\\n{x}`', 'код: if (a) { b }\nи \\n{x}'),
    ('', ''),
    ('plain text', 'plain text'),
]


class CleanTest(JavaText):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cleaned = cls.batch('clean', [c[0] for c in CLEAN_CASES])

    def test_cases(self):
        for (inp, want), got in zip(CLEAN_CASES, self.cleaned):
            with self.subTest(inp=inp):
                self.assertEqual(unh(got), want)

    def test_to_model_math(self):
        self.assertEqual(unh(self.batch('math', ['125×48÷2−√9'])[0]), '125*48/2-sqrt9')


def make_text():
    words = ['привет', 'мир', 'ответ', 'решение', 'число', 'сумма', 'и', 'в']
    out, length, i = [], 0, 0
    while length < 5000:
        w = 'ы' * 300 if i % 17 == 16 else words[i % len(words)]
        out.append(w)
        length += len(w) + 1
        i += 1
    return ' '.join(out)[:5000]


class PagesTest(JavaText):
    def pages(self, text, max_chars=1000, max_lines=9, cpl=38):
        line = self.batch('pages', [text], str(max_chars), str(max_lines), str(cpl))[0]
        return [unh(p) for p in line.split(' ')]

    def test_empty_text_is_one_empty_page(self):
        self.assertEqual(self.pages(''), [''])
        self.assertEqual(self.pages('  \n '), [''])

    def test_short_text_is_one_page(self):
        self.assertEqual(self.pages('hello world'), ['hello world'])

    def test_5000_chars_review_focus(self):
        text = make_text()
        self.assertGreaterEqual(len(text), 4990)
        pages = self.pages(text)
        self.assertGreater(len(pages), 1)
        for p in pages:
            self.assertGreater(len(p), 0)
            self.assertLessEqual(len(p), 1000)
            lines = p.split('\n')
            self.assertLessEqual(len(lines), 9)
            for l in lines:
                self.assertLessEqual(len(l), 38)
        self.assertEqual(''.join(''.join(pages).split()), ''.join(text.split()))

    def test_lines_per_page(self):
        self.assertEqual(self.pages('a b c d e f g h', 1000, 2, 3), ['a b\nc d', 'e f\ng h'])

    def test_wraps_at_chars_per_line(self):
        self.assertEqual(self.pages('aaa bbb ccc', 1000, 9, 7), ['aaa bbb\nccc'])

    def test_long_word_split_by_chars(self):
        self.assertEqual(self.pages('x' * 10, 1000, 9, 4), ['xxxx\nxxxx\nxx'])

    def test_max_chars_page_cap(self):
        pages = self.pages('aaaa ' * 10, 9, 9, 4)
        for p in pages:
            self.assertLessEqual(len(p), 9)
        self.assertEqual(''.join(''.join(pages).split()), 'aaaa' * 10)

    def test_blank_line_between_paragraphs_kept(self):
        self.assertEqual(self.pages('a\n\nb'), ['a\n\nb'])

    def test_surrogate_pair_not_split(self):
        self.assertEqual(self.pages('\U0001F600' * 5, 1000, 9, 4),
                         ['\U0001F600\U0001F600\n\U0001F600\U0001F600\n\U0001F600'])


if __name__ == '__main__':
    unittest.main()
