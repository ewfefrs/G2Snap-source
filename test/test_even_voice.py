"""Voice question via Even QuickNote: EvenVoicePolicy on the real device dumps, GlassesUi voice routing,
EvenVoice / GlassesService wiring (compiled on the desktop JVM)."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk
from test_glasses_ui import SOURCES as UI_SOURCES

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
DUMPS = ROOT / 'docs/device-dumps'
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.io.File;
import java.util.*;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.*;

public class VoiceDriver {
    static void check(String name, boolean ok) { System.out.println(name.replace(' ', '_') + " " + (ok ? "ok" : "FAIL")); }
    static String dir;

    /** uiautomator XML → policy nodes in tree order (text, content-desc, bounds, clickable, enabled). */
    static List<EvenVoicePolicy.Node> dump(String name) throws Exception {
        Document doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(new File(dir, name));
        NodeList all = doc.getElementsByTagName("node");
        List<EvenVoicePolicy.Node> out = new ArrayList<>();
        for (int i = 0; i < all.getLength(); i++) {
            Element e = (Element) all.item(i);
            String[] b = e.getAttribute("bounds").replaceAll("[\\[\\]]", ",").replaceAll(",+", ",").replaceAll("^,|,$", "").split(",");
            out.add(new EvenVoicePolicy.Node(out.size(), e.getAttribute("text"), e.getAttribute("content-desc"),
                Integer.parseInt(b[0]), Integer.parseInt(b[1]), Integer.parseInt(b[2]), Integer.parseInt(b[3]),
                "true".equals(e.getAttribute("clickable")), !"false".equals(e.getAttribute("enabled"))));
        }
        return out;
    }

    static String label(EvenVoicePolicy.Node n) { return n == null ? null : n.label(); }

    static EvenVoicePolicy.Node node(String desc, boolean clickable, int l, int t, int r, int b) {
        return new EvenVoicePolicy.Node(0, "", desc, l, t, r, b, clickable, true);
    }

    // ---- GlassesUi recording Out
    static final List<String> log = new ArrayList<>();
    static String lastText, lastPrompt;
    static final GlassesUi.Out OUT = new GlassesUi.Out() {
        public void menu(String[] items) { log.add("menu"); }
        public void text(String c) { lastText = c; log.add("text"); }
        public void picture(byte[][] t) { log.add("picture"); }
        public void askChat(String p) { lastPrompt = p; log.add("ask"); }
        public void startVoice() { log.add("voice"); }
        public void disconnect() { log.add("disconnect"); }
    };
    static int count(String s) { int n = 0; for (String l : log) if (l.equals(s)) n++; return n; }
    static int menuIndex(String[] items, String item) { for (int i = 0; i < items.length; i++) if (items[i].equals(item)) return i; return -1; }

    public static void main(String[] a) throws Exception {
        dir = a[0];
        policy();
        synthetic();
        live();
        ui();
    }

    static void policy() throws Exception {
        List<EvenVoicePolicy.Node> home = dump("even-home.xml"), list = dump("even-notes-list.xml"),
            detail = dump("even-notes-detail.xml"), info = dump("app-info-stop.xml"), dialog = dump("app-info-stop-dialog.xml");

        EvenVoicePolicy.Node tile = EvenVoicePolicy.quickNoteTile(home);
        check("home QuickNote tile", tile != null && tile.left == 14 && tile.top == 1432 && tile.right == 533 && tile.bottom == 1845);
        check("home is not the list", EvenVoicePolicy.listBaseline(home) == null && EvenVoicePolicy.noteCount(home) == -1);
        check("home is not detail", !EvenVoicePolicy.isDetail(home) && EvenVoicePolicy.transcript(home).isEmpty());
        check("home has no card", EvenVoicePolicy.firstCard(home) == null);
        check("home no stop button", EvenVoicePolicy.stopButton(home) == null);

        check("list counter 3 Notes", EvenVoicePolicy.noteCount(list) == 3);
        EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(list);
        check("list baseline", b != null && b.count == 3 && b.complete());
        check("list first card title", b != null && "Тестовая заметка один".equals(b.title));
        check("list first card date", b != null && "2026/11/10".equals(b.date) && "13:11".equals(b.time));
        EvenVoicePolicy.Node card = EvenVoicePolicy.firstCard(list);
        check("list first card bounds", card != null && card.left == 33 && card.top == 371 && card.clickable);
        check("list has no QuickNote tile", EvenVoicePolicy.quickNoteTile(list) == null);
        EvenVoicePolicy.Node back = EvenVoicePolicy.back(list);
        check("list back", back != null && back.top == 94 && back.right == 158);
        check("list is not detail", !EvenVoicePolicy.isDetail(list) && EvenVoicePolicy.transcript(list).isEmpty());
        check("same list is not new", !EvenVoicePolicy.isNew(b, b));

        check("detail is detail", EvenVoicePolicy.isDetail(detail));
        check("detail transcript", "Сколько сейчас времени?".equals(EvenVoicePolicy.transcript(detail)));
        check("detail back", EvenVoicePolicy.back(detail) != null);
        check("detail is not the list", EvenVoicePolicy.listBaseline(detail) == null);

        EvenVoicePolicy.Node stop = EvenVoicePolicy.stopButton(info);
        check("app info stop button", stop != null && "Остановить".equals(stop.label()) && stop.left == 645 && stop.clickable);
        check("app info no dialog", !EvenVoicePolicy.dialogOpen(info));
        check("app info stop is not a confirm", EvenVoicePolicy.confirmStop(info, stop) == null);
        EvenVoicePolicy.Node yes = EvenVoicePolicy.confirmStop(dialog);
        check("dialog confirm Да", yes != null && "Да".equals(yes.label()) && yes.left == 582);
        check("dialog open", EvenVoicePolicy.dialogOpen(dialog));
        check("dialog title is not a stop button", EvenVoicePolicy.stopButton(dialog) == null);
        List<EvenVoicePolicy.Node> both = new ArrayList<>(info);   // the app info window behind the dialog
        both.addAll(dialog);
        EvenVoicePolicy.Node yes2 = EvenVoicePolicy.confirmStop(both, stop);
        check("dialog over app info confirms Да", yes2 != null && "Да".equals(yes2.label()));
    }

    static void synthetic() {
        EvenVoicePolicy.Baseline three = new EvenVoicePolicy.Baseline(3, "A", "2026/11/10", "13:11");
        check("count up is new", EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(4, "B", "2026/11/27", "07:20"), three));
        check("count up same top still new", EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(4, "A", "2026/11/10", "13:11"), three));
        check("same count new top is new", EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(3, "A", "2026/11/27", "07:20"), three));
        check("deletion is not new", !EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(2, "B", "2026/11/09", "14:12"), three));
        EvenVoicePolicy.Baseline zero = new EvenVoicePolicy.Baseline(0, null, null, null);
        check("empty list complete", zero.complete());
        check("first note is new", EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(1, "A", "2026/11/27", "07:20"), zero));
        check("count without cards incomplete", !new EvenVoicePolicy.Baseline(3, null, null, null).complete());
        check("incomplete never new", !EvenVoicePolicy.isNew(new EvenVoicePolicy.Baseline(4, null, null, null), three));
        check("save parse", three.sameCard(EvenVoicePolicy.Baseline.parse(three.save())) && EvenVoicePolicy.Baseline.parse(three.save()).count == 3);
        check("parse junk", EvenVoicePolicy.Baseline.parse("x|y") == null && EvenVoicePolicy.Baseline.parse(null) == null);
        check("made since same minute", EvenVoicePolicy.madeSince(three, "2026/11/10", "13:11"));
        check("made since later", EvenVoicePolicy.madeSince(three, "2026/11/10", "9:05"));
        check("not made since", !EvenVoicePolicy.madeSince(three, "2026/11/10", "13:12") && !EvenVoicePolicy.madeSince(three, "2026/11/11", "00:00"));

        // Flutter variant: one merged label per card ("title\npreview\ndate\ntime").
        List<EvenVoicePolicy.Node> merged = new ArrayList<>();
        merged.add(node("Back", true, 0, 94, 158, 252));
        merged.add(node("2 Notes", false, 55, 283, 622, 328));
        merged.add(node("Второй\nПревью…\n2026/11/09\n14:12", true, 547, 371, 1047, 842));
        merged.add(node("Семь на восемь\nСколько будет семь…\n2026/11/27\n7:05", true, 33, 371, 533, 842));
        EvenVoicePolicy.Baseline m = EvenVoicePolicy.listBaseline(merged);
        check("merged card title", m != null && "Семь на восемь".equals(m.title) && "2026/11/27".equals(m.date) && "7:05".equals(m.time));
        check("russian counter", EvenVoicePolicy.noteCount(Collections.singletonList(node("5 заметок", false, 0, 0, 1, 1))) == 5);

        List<EvenVoicePolicy.Node> det = new ArrayList<>();
        det.add(node("Back", true, 11, 94, 143, 252));
        det.add(node("Detail", false, 479, 143, 601, 202));
        det.add(node("Pin to top", true, 926, 317, 1014, 405));
        det.add(node("2026/11/27 07:05", false, 690, 2152, 1003, 2197));
        check("empty detail transcript", EvenVoicePolicy.isDetail(det) && EvenVoicePolicy.transcript(det).isEmpty());

        List<EvenVoicePolicy.Node> en = new ArrayList<>();
        en.add(new EvenVoicePolicy.Node(0, "Force stop", "", 600, 2000, 900, 2200, true, true));
        check("english force stop", "Force stop".equals(label(EvenVoicePolicy.stopButton(en))));
        List<EvenVoicePolicy.Node> enDialog = new ArrayList<>();
        enDialog.add(new EvenVoicePolicy.Node(0, "Cancel", "", 100, 2000, 500, 2100, true, true));
        enDialog.add(new EvenVoicePolicy.Node(1, "OK", "", 600, 2000, 900, 2100, true, true));
        check("english dialog OK", "OK".equals(label(EvenVoicePolicy.confirmStop(enDialog))) && EvenVoicePolicy.dialogOpen(enDialog));
        List<EvenVoicePolicy.Node> stopDialog = new ArrayList<>(en);
        stopDialog.add(new EvenVoicePolicy.Node(1, "Отмена", "", 100, 1000, 500, 1100, true, true));
        stopDialog.add(new EvenVoicePolicy.Node(2, "Остановить", "", 600, 1000, 900, 1100, true, true));
        EvenVoicePolicy.Node again = EvenVoicePolicy.confirmStop(stopDialog, en.get(0));
        check("dialog Остановить not the app info button", again != null && again.top == 1000);
        List<EvenVoicePolicy.Node> disabled = new ArrayList<>();
        disabled.add(new EvenVoicePolicy.Node(0, "", "Остановить", 645, 2093, 856, 2251, true, false));
        EvenVoicePolicy.Node d = EvenVoicePolicy.stopButton(disabled);
        check("disabled stop found as disabled", d != null && !d.enabled);
    }

    /** The live test of 27.11.2026 (test/fixtures/voice-2026-11-27/logcat.txt) and the list dump's previews. */
    static void live() throws Exception {
        List<EvenVoicePolicy.Node> list = dump("even-notes-list.xml"), detail = dump("even-notes-detail.xml");
        // placeholder title while Even still makes the note
        check("placeholder New note - 07:31", EvenVoicePolicy.placeholderTitle("New note - 07:31"));
        check("placeholder variants", EvenVoicePolicy.placeholderTitle("new note – 7:05") && EvenVoicePolicy.placeholderTitle("Новая заметка - 23:59"));
        check("real titles are not placeholders", !EvenVoicePolicy.placeholderTitle("Тестовая заметка один")
            && !EvenVoicePolicy.placeholderTitle("New note about 07:31 train") && !EvenVoicePolicy.placeholderTitle(null));
        check("placeholder is not real text", !EvenVoicePolicy.realText("New note - 07:31") && !EvenVoicePolicy.realText("…")
            && !EvenVoicePolicy.realText(" ... ") && !EvenVoicePolicy.realText("") && !EvenVoicePolicy.realText("2026/11/27 07:31"));
        check("real text", EvenVoicePolicy.realText("Сколько сейчас времени?"));

        // previews on the list: cut with «…» (first two cards) or whole (third)
        EvenVoicePolicy.Node first = EvenVoicePolicy.firstCard(list);
        String preview = EvenVoicePolicy.cardPreview(list, first);
        check("first card preview read", preview.startsWith("Можно сначала что нужно подготовить?") && preview.endsWith("кон…"));
        check("first card preview truncated", EvenVoicePolicy.truncated(preview) && EvenVoicePolicy.listTranscript(list, first).isEmpty());
        check("first card title", "Тестовая заметка один".equals(EvenVoicePolicy.cardTitle(list, first)));
        EvenVoicePolicy.Node third = null;
        for (EvenVoicePolicy.Node n : list) if (n.clickable && "Сколько сейчас времени".equals(n.label())) third = n;
        check("whole preview is the transcript", third != null && !EvenVoicePolicy.truncated(EvenVoicePolicy.cardPreview(list, third))
            && "Сколько сейчас времени?".equals(EvenVoicePolicy.listTranscript(list, third)));
        check("not truncated", !EvenVoicePolicy.truncated("Сколько сейчас времени?") && EvenVoicePolicy.truncated("abc...") && !EvenVoicePolicy.truncated(null));
        check("without ellipsis", "Да, кон".equals(EvenVoicePolicy.withoutEllipsis("Да, кон…")) && "x".equals(EvenVoicePolicy.withoutEllipsis("x...")));
        check("detail title", "Сколько сейчас времени".equals(EvenVoicePolicy.detailTitle(detail)));

        // the 4th note as the list showed it at 07:32:41: placeholder title, card partly off-screen
        List<EvenVoicePolicy.Node> four = new ArrayList<>();
        four.add(node("Back", true, 0, 94, 158, 252));
        four.add(node("QuickNote", false, 427, 143, 653, 202));
        four.add(node("4 Notes", false, 55, 283, 622, 328));
        four.add(node("New note - 07:31", true, 848, 475, 1199, 805));
        four.add(node("New note - 07:31", false, 892, 508, 1155, 568));
        four.add(node("…", false, 892, 600, 1155, 700));
        four.add(node("2026/11/27", false, 892, 740, 1100, 785));
        four.add(node("07:31", false, 1110, 740, 1155, 785));
        EvenVoicePolicy.Baseline three = EvenVoicePolicy.listBaseline(list), now = EvenVoicePolicy.listBaseline(four);
        check("fixture: 4th note is new", now != null && now.count == 4 && "New note - 07:31".equals(now.title)
            && "2026/11/27".equals(now.date) && "07:31".equals(now.time) && EvenVoicePolicy.isNew(now, three));
        check("fixture: new note is the asked one", EvenVoicePolicy.isAsked(now, three, "2026/11/27", "07:30"));
        check("fixture: old top card is not the asked one", !EvenVoicePolicy.isAsked(three, three, "2026/11/27", "07:30")
            && !EvenVoicePolicy.isAsked(new EvenVoicePolicy.Baseline(4, "Старая", "2026/11/09", "14:12"), three, "2026/11/27", "07:30"));
        EvenVoicePolicy.Node card4 = EvenVoicePolicy.firstCard(four);
        check("fixture: placeholder card has no transcript yet", card4 != null && EvenVoicePolicy.listTranscript(four, card4).isEmpty()
            && !EvenVoicePolicy.realText(EvenVoicePolicy.cardPreview(four, card4)));
        check("fixture: placeholder not ready", !EvenVoicePolicy.noteReady("New note - 07:31", "…", 60_000)
            && !EvenVoicePolicy.noteReady("New note - 07:31", "Сколько будет семь на восемь", 0));
        check("placeholder ready after stable text", EvenVoicePolicy.noteReady("New note - 07:31", "Сколько будет семь на восемь", EvenVoicePolicy.STABLE_MS));
        check("real title ready at once", EvenVoicePolicy.noteReady("Семь на восемь", "Сколько будет семь на восемь", 0)
            && !EvenVoicePolicy.noteReady("Семь на восемь", "", 0));

        // visible-bounds clamping (1080 × 2340 screen)
        int[] p = EvenVoicePolicy.tapPoint(card4, 0, 0, 1080, 2340);
        check("fixture card tap clamped into the screen", p != null && p[0] == 964 && p[1] == 640);
        EvenVoicePolicy.Node tile = node("QuickNote", true, 14, 1432, 533, 1845);
        int[] t = EvenVoicePolicy.tapPoint(tile, 0, 0, 1080, 2340);
        check("tile tap at its center", t != null && t[0] == 273 && t[1] == 1638);
        check("off-screen node: no tap", EvenVoicePolicy.tapPoint(node("x", true, 1100, 475, 1400, 805), 0, 0, 1080, 2340) == null
            && EvenVoicePolicy.tapPoint(node("x", true, 0, 2400, 500, 2600), 0, 0, 1080, 2340) == null);
        int[] low = EvenVoicePolicy.tapPoint(node("x", true, 0, 2200, 400, 2600), 0, 0, 1080, 2340);
        check("partly below the screen", low != null && low[0] == 200 && low[1] == 2270);
        int[] c = EvenVoicePolicy.clamp(540, 1500, 0, 0, 720, 1280);
        check("swipe clamped", c[0] == 540 && c[1] == 1279);

        // detail screens
        List<EvenVoicePolicy.Node> loading = new ArrayList<>();
        loading.add(node("Back", true, 11, 94, 143, 252));
        loading.add(node("More", true, 937, 107, 1069, 239));
        loading.add(node("New note - 07:31", true, 77, 328, 904, 399));
        loading.add(node("…", false, 77, 476, 1003, 535));
        check("detail without Detail label", EvenVoicePolicy.isDetail(loading) && EvenVoicePolicy.listBaseline(loading) == null);
        check("detail while processing: no transcript", EvenVoicePolicy.transcript(loading).isEmpty()
            && "New note - 07:31".equals(EvenVoicePolicy.detailTitle(loading)));
        check("list is never detail", !EvenVoicePolicy.isDetail(four));
    }

    static void ui() {
        log.clear();
        GlassesUi u = new GlassesUi(OUT);
        u.onConnected();
        String[] menu = {GlassesUi.CHAT, GlassesUi.VOICE, GlassesUi.DISCONNECT};
        u.onMenuPick(menuIndex(menu, GlassesUi.VOICE));
        check("voice pick shows text then starts", u.screen() == GlassesUi.Screen.VOICE && count("voice") == 1
            && GlassesUi.VOICE_TEXT.equals(lastText) && log.indexOf("text") < log.indexOf("voice"));
        u.onForeground();
        check("voice foreground redraws, no second run", count("voice") == 1 && GlassesUi.VOICE_TEXT.equals(lastText));
        u.onDisconnected();                                // EvenVoice releases the glasses
        u.onConnected();                                   // and gets them back
        log.clear();
        u.onVoiceText("  сколько будет семь умножить на восемь  ");
        check("voice text shows question", u.screen() == GlassesUi.Screen.VOICE
            && "Вопрос: сколько будет семь умножить на восемь".equals(lastText) && count("ask") == 0);
        u.onForeground();
        check("question redrawn on foreground", "Вопрос: сколько будет семь умножить на восемь".equals(lastText) && count("voice") == 0);
        u.voiceAsk();
        check("voice ask -> thinking + chat", u.screen() == GlassesUi.Screen.THINKING && GlassesUi.THINKING_TEXT.equals(lastText)
            && count("ask") == 1 && Prompts.chat("сколько будет семь умножить на восемь").equals(lastPrompt));
        u.voiceAsk();
        check("voice ask once", count("ask") == 1);
        u.onAnswer("56");
        check("voice answer shown", u.screen() == GlassesUi.Screen.ANSWER && lastText.startsWith("56"));

        log.clear();
        u.onVoiceText("отмена этого вопроса");
        u.onTap(3);
        u.voiceAsk();
        check("double tap cancels the voice question", u.screen() == GlassesUi.Screen.MENU && count("ask") == 0);

        log.clear();
        u.onVoiceText("   ");
        u.voiceAsk();
        check("blank voice text ignored", log.isEmpty());

        log.clear();
        u.onDisconnected();
        u.onVoiceText("без очков");
        u.voiceAsk();
        check("disconnected voice still asks, nothing drawn", count("ask") == 1 && count("text") == 0
            && Prompts.chat("без очков").equals(lastPrompt));

        log.clear();
        GlassesUi v = new GlassesUi(OUT);
        v.onConnected();
        v.onMenuPick(1);
        v.onError(Delivery_BUSY);
        check("busy error on voice screen", v.screen() == GlassesUi.Screen.MESSAGE && lastText.startsWith(Delivery_BUSY));
    }
    static final String Delivery_BUSY = "G2Snap занят, подождите";
}
'''


class EvenVoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-even-voice-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        d = cls.root / 'src'
        d.mkdir()
        (d / 'VoiceDriver.java').write_text(DRIVER, encoding='utf-8')
        sources = [*map(str, UI_SOURCES), str(GLASSES / 'EvenVoicePolicy.java'), str(d / 'VoiceDriver.java')]
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'), *sources],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def test_policy_and_ui(self):
        result = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', str(self.root / 'bin'), PKG + '.VoiceDriver', str(DUMPS)],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertGreater(len(lines), 40)
        for line in lines:
            name, status = line.rsplit(' ', 1)
            with self.subTest(name):
                self.assertEqual(status, 'ok')

    def test_dumps_present(self):
        for name in ('even-home.xml', 'even-notes-list.xml', 'even-notes-detail.xml', 'app-info-stop.xml', 'app-info-stop-dialog.xml'):
            self.assertTrue((DUMPS / name).is_file(), name)


class EvenVoiceWiringTest(unittest.TestCase):
    def read(self, name):
        return (GLASSES / name).read_text(encoding='utf-8')

    def test_service_starts_even_voice(self):
        s = self.read('GlassesService.java')
        self.assertIn('public void startVoice() { EvenVoice.start(app); }', s)
        self.assertNotIn('пока недоступен', s)
        self.assertRegex(s, r'void voiceText\(final String text\)[\s\S]*ui\.onVoiceText\(text\)[\s\S]*postDelayed\(ui::voiceAsk, VOICE_SHOW_MS\)')

    def test_live_fixture_present(self):
        log = (ROOT / 'test/fixtures/voice-2026-11-27/logcat.txt').read_text(encoding='utf-8')
        self.assertIn('voice: new note 4 notes, top «New note - 07:31» 2026/11/27 07:31', log)
        self.assertIn('voice: tap «New note - 07:31» [848,475][1199,805]', log)
        self.assertIn('EvenVoice.read(EvenVoice.java:383)', log)

    def test_live_fixes_wiring(self):
        v = self.read('EvenVoice.java')
        wait = v[v.index('private void waitNewNote('):v.index('private String readNote(')]
        self.assertNotIn('EvenVoicePolicy.back(', wait)               # never leaves the list while waiting
        self.assertIn('refresh(s)', wait)
        refresh = v[v.index('private void refresh('):v.index('// ------------------------------------------------------------------ stop Even')]
        self.assertIn('gesture(from[0], from[1], to[0], to[1], SWIPE_MS)', refresh)
        self.assertRegex(v, r'SWIPE_X = 540, SWIPE_FROM_Y = 700, SWIPE_TO_Y = 1500, SWIPE_MS = 300')
        self.assertRegex(v, r'LIST_WAIT_MS = 3_000')
        self.assertRegex(v, r'TRANSCRIPT_MS = 45_000')
        self.assertRegex(v, r'TILE_TRIES = 3')
        nav = v[v.index('private void navigateToList('):v.index('private void refresh(')]
        self.assertIn('if (tileTaps >= TILE_TRIES) throw new Fail(NO_LIST);', nav)
        self.assertIn('now - lastEvenSeen >= RELAUNCH_MS', nav)
        tap = v[v.index('private void tap(Snap s'):v.index('private void click(')]
        self.assertLess(tap.index('gesture(p[0], p[1]'), tap.index('ACTION_CLICK'))
        self.assertIn('EvenVoicePolicy.tapPoint(n, s.left, s.top, s.right, s.bottom)', tap)
        read = v[v.index('private Snap read('):v.index('private boolean tapThrottled(')]
        self.assertIn('if (c != null) stack.push(c);', read)
        self.assertNotIn('stack.push(n.getChild(i))', read)
        note = v[v.index('private String readNote('):v.index('private void onList()')]
        for call in ('EvenVoicePolicy.isAsked(', 'EvenVoicePolicy.cardPreview(', 'EvenVoicePolicy.truncated(',
                     'EvenVoicePolicy.transcript(', 'EvenVoicePolicy.noteReady('):
            self.assertIn(call, note)
        stop = v[v.index('private boolean stopEven()'):v.index('private void returnToApp()')]
        self.assertIn('CONFIRM_MS', stop)
        self.assertIn('EvenVoicePolicy.confirmStop(s.nodes, stop)', stop)
        self.assertIn('!button.enabled', stop)
        self.assertNotIn('now - at > 1500)) return true', stop)

    def test_voice_busy_guard_and_recovery(self):
        v = self.read('EvenVoice.java')
        self.assertIn('if (engineBusy()) { g.error(Delivery.BUSY); return; }', v)
        self.assertIn('Delivery.chatRunning()', v)
        self.assertIn('JobState.Running', v)
        self.assertIn('RUNNING.compareAndSet(false, true)', v)
        # stop → return → reconnect run after the try block, whatever happened in it
        body = v[v.index('private void run()'):v.index('// ------------------------------------------------------------------ Even')]
        tail = body[body.index('} catch (Throwable t) {'):]
        self.assertLess(tail.index('stopEven()'), tail.index('returnToApp()'))
        self.assertLess(tail.index('returnToApp()'), tail.index('reconnect()'))
        self.assertLess(tail.index('reconnect()'), tail.index('g.voiceText(text)'))
        for msg in ('Заметка не появилась за 90 с', 'Не удалось открыть QuickNote', 'Не удалось остановить Even — остановите вручную', 'Заметка пустая'):
            self.assertIn(msg, v)
        self.assertIn('ACTION_APPLICATION_DETAILS_SETTINGS', v)
        self.assertIn('"com.even.sg"', v)
        self.assertRegex(v, r'CONNECT_TRIES = 3')
        self.assertRegex(v, r'NOTE_MS = 90_000')
        self.assertRegex(v, r'REFRESH_MS = 8_000')


if __name__ == '__main__':
    unittest.main()
