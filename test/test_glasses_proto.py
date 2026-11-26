"""Direct-glasses wire format: the G2Snap port must speak byte-for-byte like «Сечения».

Compiles src/.../glasses/Proto.java and the original g2fig/Proto.java (firmware 2.4.0.24,
verified on the user's glasses) on the desktop JVM and compares their output.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NEW = ROOT / 'src/io/github/ewfefrs/g2snap/glasses/Proto.java'
ONCE = ROOT / 'src/io/github/ewfefrs/g2snap/glasses/Once.java'
LINK = ROOT / 'src/io/github/ewfefrs/g2snap/glasses/GlassesLink.java'
ORIGINAL = Path('D:/EvenStudy-Pause-2026-10-18/figures-android/src/io/github/ewfefrs/g2fig/Proto.java')

# Same driver body for both packages: every builder, on fixed inputs, as one hex line each.
DRIVER = '''package %s;
public class ProtoDriver {
    static String h(byte[] b) { return Proto.toHex(b); }
    public static void main(String[] a) {
        byte[] data = new byte[300];
        for (int i = 0; i < data.length; i++) data[i] = (byte) (i * 7 + 3);
        System.out.println("createList " + h(Proto.createList(0x10, new String[]{"A", "B"})));
        System.out.println("createListRu " + h(Proto.createList(0x12, new String[]{"Вариант 1", "", "Назад"})));
        System.out.println("rebuildList " + h(Proto.rebuildList(0x13, new String[]{"A", "B", "C"})));
        System.out.println("rebuildImages " + h(Proto.rebuildImages(0x11)));
        System.out.println("image " + h(Proto.image(0x14, 2, 7, 16502, 1, data)));
        System.out.println("imageEmpty " + h(Proto.image(0x15, 0, 1, 0, 0, new byte[0])));
        System.out.println("createPage " + h(Proto.createPage(0x16, true)));
        System.out.println("createPageBare " + h(Proto.createPage(0x17, false)));
        System.out.println("hubHeartbeat " + h(Proto.hubHeartbeat(0x18)));
        System.out.println("shutdown " + h(Proto.shutdown(0x19)));
        System.out.println("prelude " + h(Proto.PRELUDE));
        System.out.println("linkHeartbeat " + h(Proto.LINK_HEARTBEAT));
        byte[][] auth = Proto.auth(1764115200L);
        for (int i = 0; i < auth.length; i++) System.out.println("auth" + i + " " + h(auth[i]));
        int k = 0;
        for (byte[] f : Proto.frames(0x41, 0xE0, 0x20, data, 110)) System.out.println("frame" + (k++) + " " + h(f));
        System.out.println("crc " + Proto.crc16(data));
    }
}
'''

# Only for the port: new builders, the content clip and the event parser.
PROBE = '''package io.github.ewfefrs.g2snap.glasses;
public class ProtoProbe {
    public static void main(String[] a) {
        if (a[0].equals("text")) {   // content arrives as UTF-8 hex: argv is not UTF-8 on Windows
            String content = new String(Proto.hex(a[1]), java.nio.charset.StandardCharsets.UTF_8);
            System.out.println("createText " + Proto.toHex(Proto.createText(0x21, content)));
            System.out.println("rebuildText " + Proto.toHex(Proto.rebuildText(0x22, content)));
        } else if (a[0].equals("clip")) {
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < 999; i++) b.append('x');
            b.appendCodePoint(0x1F600).append("tail");      // the emoji straddles char 1000
            System.out.println(Proto.clip(b.toString(), Proto.MAX_TEXT).length() + " " + Proto.clip("short", Proto.MAX_TEXT)
                    + " [" + Proto.clip(null, Proto.MAX_TEXT) + "] " + Proto.MAX_TEXT);
        } else if (a[0].equals("once")) {      // many binder threads race on one drop
            Once once = new Once();
            int extra = 0;
            for (int round = 0; round < 200; round++) {
                once.arm();
                java.util.concurrent.atomic.AtomicInteger wins = new java.util.concurrent.atomic.AtomicInteger();
                java.util.concurrent.CountDownLatch go = new java.util.concurrent.CountDownLatch(1);
                Thread[] ts = new Thread[8];
                for (int i = 0; i < ts.length; i++) {
                    ts[i] = new Thread(() -> { try { go.await(); } catch (InterruptedException e) { return; } if (once.fire()) wins.incrementAndGet(); });
                    ts[i].start();
                }
                go.countDown();
                for (Thread t : ts) try { t.join(); } catch (InterruptedException e) { throw new AssertionError(e); }
                if (wins.get() != 1) extra++;
            }
            Once d = new Once();
            boolean unarmed = d.fire();
            d.arm(); d.disarm();
            boolean afterDisarm = d.fire();
            d.arm();
            boolean rearmed = d.fire(), second = d.fire();
            System.out.println(extra + " " + unarmed + " " + afterDisarm + " " + rearmed + " " + second);
        } else if (a[0].equals("event")) {
            int[] e = Proto.parseEvent(Proto.hex(a[1]));
            System.out.println(e == null ? "null" : e[0] + "," + e[1] + "," + e[2]);
        }
    }
}
'''


def varint(b, i):
    v = s = 0
    while True:
        x = b[i]; i += 1
        v |= (x & 127) << s; s += 7
        if not x & 128:
            return v, i


def fields(b):
    """Minimal protobuf reader: [(field, value-int-or-bytes)]."""
    out, i = [], 0
    while i < len(b):
        tag, i = varint(b, i)
        num, wire = tag >> 3, tag & 7
        if wire == 0:
            v, i = varint(b, i)
        elif wire == 2:
            n, i = varint(b, i)
            v, i = b[i:i + n], i + n
        else:
            raise AssertionError('unexpected wire type %d' % wire)
        out.append((num, v))
    return out


def one(fs, num):
    found = [v for n, v in fs if n == num]
    if len(found) != 1:
        raise AssertionError('field %d occurs %d times in %r' % (num, len(found), fs))
    return found[0]


def jdk():
    bundled = Path('C:/Program Files/Android/Android Studio/jbr/bin')
    javac = str(bundled / 'javac.exe') if (bundled / 'javac.exe').exists() else shutil.which('javac')
    java = str(bundled / 'java.exe') if (bundled / 'java.exe').exists() else shutil.which('java')
    if not javac or not java:
        raise unittest.SkipTest('JDK required for glasses protocol tests')
    return javac, java


class JavaCase(unittest.TestCase):
    """Compiles generated sources {package: {file: text}} plus real ones into a temp dir."""
    generated = {}
    real = []

    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-glasses-proto-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        sources = [str(p) for p in cls.real]
        for pkg, files in cls.generated.items():
            d = cls.root / 'src' / pkg.replace('.', '/')
            d.mkdir(parents=True, exist_ok=True)
            for name, text in files.items():
                (d / name).write_text(text, encoding='utf-8')
                sources.append(str(d / name))
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'), *sources],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def run_java(self, cls, *args):
        result = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', str(self.root / 'bin'), cls, *args],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def driver(self, pkg):
        lines = self.run_java(pkg + '.ProtoDriver').split()
        return dict(zip(lines[0::2], lines[1::2]))


PORT = 'io.github.ewfefrs.g2snap.glasses'
ORIG = 'io.github.ewfefrs.g2fig'


class OriginalParityTest(JavaCase):
    """Byte-exact against «Сечения»; skipped (alone) when the original checkout is absent."""
    generated = {ORIG: {'ProtoDriver.java': DRIVER % ORIG}, PORT: {'ProtoDriver.java': DRIVER % PORT}}
    real = [ORIGINAL, NEW]

    @classmethod
    def setUpClass(cls):
        if not ORIGINAL.exists():
            raise unittest.SkipTest('original «Сечения» Proto.java not available')
        super().setUpClass()

    # ------------------------------------------------------------- byte-exact port
    def test_port_matches_original_byte_for_byte(self):
        original = self.driver(ORIG)
        port = self.driver(PORT)
        self.assertGreater(len(original), 20)
        self.assertEqual(sorted(original), sorted(port))
        for key in original:
            self.assertEqual(original[key], port[key], key)

    def test_named_builders_match_original(self):
        original = self.driver(ORIG)
        port = self.driver(PORT)
        for key in ('createList', 'rebuildImages', 'image'):
            self.assertEqual(original[key], port[key], key)
        # Sanity: the list really carries its items "A" and "B" (field 4 strings).
        self.assertIn('220141220142', port['createList'].upper())


class GlassesProtoTest(JavaCase):
    """The port on its own: new builders, clip, parseEvent, once-guard, link wiring."""
    generated = {PORT: {'ProtoProbe.java': PROBE}}
    real = [NEW, ONCE]

    # ------------------------------------------------------------- text pages
    def text_page(self, content):
        out = dict(line.split(' ', 1) for line in self.run_java(
            'io.github.ewfefrs.g2snap.glasses.ProtoProbe', 'text', content.encode('utf-8').hex()).splitlines())
        return bytes.fromhex(out['createText']), bytes.fromhex(out['rebuildText'])

    def check_text_object(self, obj, content):
        fs = fields(obj)
        self.assertEqual(one(fs, 3), 576)                       # width
        self.assertEqual(one(fs, 4), 288)                       # height
        self.assertEqual(one(fs, 11), 1)                        # isEventCapture
        self.assertEqual(one(fs, 12), content.encode('utf-8'))  # content, UTF-8
        self.assertIsInstance(one(fs, 9), int)                  # container id
        self.assertIsInstance(one(fs, 10), bytes)               # container name

    def test_create_text_is_full_screen_capture_layer(self):
        content = 'Ответ: x = 5\nПроверка ✓'
        create, _ = self.text_page(content)
        self.assertIn(content.encode('utf-8'), create)
        fs = fields(create)
        self.assertEqual([v for n, v in fs if n == 1], [])   # CMD_CREATE = 0: proto3 omits it, as in createList
        self.assertEqual(one(fs, 2), 0x21)       # magic
        page = fields(one(fs, 3))
        self.assertEqual(one(page, 1), 1)        # one container
        self.assertEqual([n for n, _ in page if n in (2, 4)], [])   # no list, no images
        self.check_text_object(one(page, 3), content)

    def test_rebuild_text_is_rebuild_with_one_text_layer(self):
        content = 'Second page'
        _, rebuild = self.text_page(content)
        self.assertIn(content.encode('utf-8'), rebuild)
        fs = fields(rebuild)
        self.assertEqual(one(fs, 1), 7)          # CMD_REBUILD
        self.assertEqual(one(fs, 2), 0x22)
        page = fields(one(fs, 7))
        self.assertEqual(one(page, 1), 1)
        self.assertEqual([n for n, _ in page if n in (2, 4)], [])
        self.check_text_object(one(page, 3), content)

    def test_text_content_is_clipped_to_1000_chars(self):
        out = self.run_java('io.github.ewfefrs.g2snap.glasses.ProtoProbe', 'clip').split()
        self.assertEqual(out, ['999', 'short', '[]', '1000'])   # never half an emoji
        self.assertIn('Proto.clip(content, Proto.MAX_TEXT)', LINK.read_text(encoding='utf-8'))

    # ------------------------------------------------------------- events
    def event(self, hexstr):
        return self.run_java('io.github.ewfefrs.g2snap.glasses.ProtoProbe', 'event', hexstr).strip()

    def test_parse_event_list_tap_with_index(self):
        # cmd 2, magic 5, device event 13 { list 1 { index 4 = 2 } } — type absent = click
        self.assertEqual(self.event('08 02 10 05 6A 04 0A 02 20 02'), '1,0,2')

    def test_parse_event_text_swipe_down(self):
        kind, typ, _ = self.event('08 02 6A 04 12 02 18 02').split(',')
        self.assertEqual((kind, typ), ('2', '2'))

    def test_parse_event_system_double_tap(self):
        kind, typ, _ = self.event('08 02 6A 04 1A 02 08 03').split(',')
        self.assertEqual((kind, typ), ('3', '3'))

    def test_parse_event_missing_type_is_click(self):
        kind, typ, _ = self.event('08 02 6A 02 12 00').split(',')
        self.assertEqual((kind, typ), ('2', '0'))
        kind, typ, _ = self.event('08 02 6A 02 1A 00').split(',')
        self.assertEqual((kind, typ), ('3', '0'))

    def test_parse_event_ignores_non_events(self):
        self.assertEqual(self.event('08 00 10 05'), 'null')           # an ack, not an event
        self.assertEqual(self.event('08 02 10 05'), 'null')           # event without device data
        self.assertEqual(self.event(''), 'null')

    # ------------------------------------------------------------- link API surface
    def test_link_public_api(self):
        self.assertTrue(LINK.exists(), 'missing GlassesLink.java')
        src = re.sub(r'(?s)/\*.*?\*/|//[^\n]*', '', LINK.read_text(encoding='utf-8'))
        self.assertIn('public final class GlassesLink', src)
        self.assertRegex(src, r'public interface Listener\s*\{[^}]*void status\(String s\);[^}]*void gesture\(int type\);'
                              r'[^}]*void menuPick\(int index\);[^}]*void ready\(\);[^}]*void lost\(\);')
        for sig in ('public GlassesLink(Context ctx, Listener l)', 'public void connect()', 'public void disconnect()',
                    'public boolean connected()', 'public void menu(String[] items)', 'public void text(String content)',
                    'public void show(byte[][] tiles, Runnable done)'):
            self.assertIn(sig, src)
        # disconnect() must release both temples, not just stop the heartbeat.
        body = re.search(r'(?s)public void disconnect\(\)\s*\{.*?\n    \}', src)[0]
        self.assertIn('release(R)', body)
        self.assertIn('release(L)', body)

    # ------------------------------------------------------------- review fixes
    def link_source(self):
        return re.sub(r'(?s)/\*.*?\*/|//[^\n]*', '', LINK.read_text(encoding='utf-8'))

    def method(self, src, header):
        return re.search(r'(?s)' + re.escape(header) + r'.*?\n    \}', src)[0]

    def test_once_fires_exactly_once_under_races(self):
        # 200 rounds x 8 threads: never 0 or 2 winners; unarmed/disarmed never fire; re-arm works once.
        self.assertEqual(self.run_java(PORT + '.ProtoProbe', 'once').split(), ['0', 'false', 'false', 'true', 'false'])

    def test_lost_is_guarded_by_once(self):
        src = self.link_source()
        dropped = self.method(src, 'private void dropped(Arm a)')
        self.assertRegex(dropped, r'if \(!live\.fire\(\)\) return;')
        self.assertLess(dropped.index('live.fire()'), dropped.index('ui.lost()'))
        self.assertNotIn('pageReady ||', dropped)
        self.assertIn('live.arm()', self.method(src, 'private void doConnect()'))
        self.assertIn('live.disarm()', self.method(src, 'public void disconnect()'))

    def test_single_heartbeat_chain(self):
        src = self.link_source()
        connect = self.method(src, 'private void doConnect()')
        self.assertEqual(connect.count('h.postDelayed(heartbeat'), 1)
        self.assertLess(connect.rindex('h.removeCallbacks(heartbeat)'), connect.index('h.postDelayed(heartbeat'))
        self.assertIn('h.removeCallbacks(heartbeat)', self.method(src, 'private void dropped(Arm a)'))
        self.assertIn('h.removeCallbacks(heartbeat)', self.method(src, 'public void disconnect()'))

    def test_drop_release_leaves_a_reconnected_link_alone(self):
        # lost() may call connect(): doConnect then runs before the release task, arms and
        # posts a fresh heartbeat. The task must touch neither, so both live in the guard.
        dropped = self.method(self.link_source(), 'private void dropped(Arm a)')
        task = re.search(r'(?s)h\.post\(\(\) -> \{(.*?)\n        \}\);', dropped)[1]
        guard = re.search(r'(?s)if \(!live\.armed\(\)\) \{(.*?)\n            \}', task)
        self.assertIsNotNone(guard, task)
        self.assertIn('h.removeCallbacks(heartbeat)', guard[1])
        self.assertIn('release(R)', guard[1])
        self.assertIn('release(L)', guard[1])
        self.assertEqual(task.count('h.removeCallbacks(heartbeat)'), 1, task)

    def test_link_is_armed_before_heartbeat_starts(self):
        # A drop between "heartbeat on" and "armed" would otherwise be silently swallowed.
        connect = self.method(self.link_source(), 'private void doConnect()')
        self.assertLess(connect.index('live.arm()'), connect.index('wantHeartbeat = true'))

    def test_close_quits_link_thread_and_listener_threads_documented(self):
        close = self.method(self.link_source(), 'public void close()')
        self.assertIn('disconnect();', close)
        self.assertIn('quitSafely', close)
        raw = LINK.read_text(encoding='utf-8')
        doc = raw[:raw.index('public interface Listener')].rsplit('/**', 1)[1]
        self.assertIn('binder thread', doc)
        self.assertIn('UI thread', doc)
        self.assertIn('singleton', raw)


if __name__ == '__main__':
    unittest.main()
