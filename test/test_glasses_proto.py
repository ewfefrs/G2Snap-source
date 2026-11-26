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
PAGE_OP = ROOT / 'src/io/github/ewfefrs/g2snap/glasses/PageOp.java'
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
    static String utf8(String hex) { return new String(Proto.hex(hex), java.nio.charset.StandardCharsets.UTF_8); }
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
        } else if (a[0].equals("hubEvent")) {
            Proto.Event e = Proto.hubEvent(Proto.hex(a[1]));
            System.out.println(e == null ? "null" : e.kind + "," + e.type + "," + e.index + "," + e.container + "," + e.name);
        } else if (a[0].equals("kbd")) {   // magic create headerHex labelHex...
            String[] labels = new String[a.length - 4];
            for (int i = 0; i < labels.length; i++) labels[i] = utf8(a[4 + i]);
            System.out.println(Proto.toHex(Proto.listWithHeader(Integer.parseInt(a[1]), utf8(a[3]), labels, a[2].equals("1"))));
        } else if (a[0].equals("kbdBad")) {
            int bad = 0;
            try { Proto.listWithHeader(1, "h", new String[0], true); } catch (IllegalArgumentException e) { bad++; }
            try { Proto.listWithHeader(1, "h", new String[21], true); } catch (IllegalArgumentException e) { bad++; }
            System.out.println(bad);
        } else if (a[0].equals("hdr")) {
            System.out.println(Proto.toHex(Proto.headerUpdate(Integer.parseInt(a[1]), utf8(a[2]))));
        } else if (a[0].equals("upd")) {
            System.out.println(Proto.toHex(Proto.textUpdate(Integer.parseInt(a[1]), a.length > 2 ? utf8(a[2]) : null)));
        } else if (a[0].equals("updLong")) {   // 1500 Cyrillic chars: clipped to 1000 chars = 2000 UTF-8 bytes
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < 1500; i++) b.append('ж');
            System.out.println(Proto.toHex(Proto.textUpdate(9, b.toString())));
        } else if (a[0].equals("pageOps")) {   // a fake link: page open flag + mode, as GlassesLink tracks them
            boolean open = false; int mode = PageOp.NONE;
            StringBuilder ops = new StringBuilder();
            for (char c : a[1].toCharArray()) {
                if (c == 't') { ops.append(PageOp.forText(open, mode)).append(' '); open = true; mode = PageOp.TEXT; }
                else if (c == 'm') { open = true; mode = PageOp.LIST; }
                else if (c == 'i') { open = true; mode = PageOp.IMAGES; }
                else if (c == 'x') { open = false; }
            }
            System.out.println(ops.toString().trim());
        } else if (a[0].equals("pageOpsPad")) {   // as GlassesLink.text: "t<n>" n x «ж» (2 bytes each), "a<n>" n x "a"; "m" list; "c" closed
            boolean open = false; int mode = PageOp.NONE, last = 0;
            StringBuilder ops = new StringBuilder();
            for (int k = 1; k < a.length; k++) {
                String c = a[k];
                if (c.startsWith("t") || c.startsWith("a")) {
                    StringBuilder b = new StringBuilder();
                    for (int i = Integer.parseInt(c.substring(1)); i > 0; i--) b.append(c.startsWith("t") ? 'ж' : 'a');
                    String body = Proto.clip(b.toString(), Proto.MAX_TEXT), out = body;
                    PageOp op = PageOp.forText(open, mode);
                    if (op == PageOp.UPDATE) {
                        String pad = PageOp.padded(body, last, Proto.MAX_TEXT);
                        if (pad == null) op = PageOp.REBUILD; else out = pad;
                    }
                    boolean tailSpaces = out.substring(body.length()).trim().isEmpty() && out.startsWith(body);
                    last = out.getBytes(java.nio.charset.StandardCharsets.UTF_8).length;
                    ops.append(op).append(':').append(last).append(tailSpaces ? "" : "!").append(' ');
                    open = true; mode = PageOp.TEXT;
                } else if (c.equals("m")) { open = true; mode = PageOp.LIST; last = 0; }
                else if (c.equals("c")) { open = false; mode = PageOp.NONE; last = 0; }
            }
            System.out.println(ops.toString().trim());
        } else if (a[0].equals("padded")) {
            String p = PageOp.padded(a[1].equals("-") ? null : utf8(a[1]), Integer.parseInt(a[2]), Integer.parseInt(a[3]));
            System.out.println(p == null ? "null" : Proto.toHex(p.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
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


# ---- reference encoder: a line-by-line transcription of EvenStudy v06 g2_protocol.h /
# g2_search_ui.h (nativeListWithHeader, keyboardHeaderUpdate), proven on these glasses.
def enc_varint(v):
    out = bytearray()
    while True:
        b = v & 127
        v >>= 7
        out.append(b | (128 if v else 0))
        if not v:
            return bytes(out)


def enc_uint(f, v):
    return b'' if not v else enc_varint(f << 3) + enc_varint(v)


def enc_msg(f, body):
    return enc_varint((f << 3) | 2) + enc_varint(len(body)) + body


def enc_str(f, s):
    s = s.encode('utf-8')
    return enc_msg(f, s) if s else b''


def enc_wrap(cmd, magic, field, body):
    return enc_uint(1, cmd) + enc_uint(2, magic) + enc_msg(field, body)


def native_list_with_header(magic, content, labels, create):
    rows = enc_uint(1, len(labels)) + enc_uint(3, 1) + b''.join(enc_str(4, l) for l in labels)
    lst = (enc_uint(2, 62) + enc_uint(3, 576) + enc_uint(4, 226) + enc_uint(9, 1) + enc_str(10, 'hud')
           + enc_msg(11, rows) + enc_uint(12, 1))
    header = (enc_uint(3, 576) + enc_uint(4, 62) + enc_uint(8, 4) + enc_uint(9, 2) + enc_str(10, 'query')
              + enc_str(12, content))
    page = enc_uint(1, 2) + enc_msg(2, lst) + enc_msg(3, header)
    if create:
        page += enc_uint(5, 10000)
    return enc_wrap(0 if create else 7, magic, 3 if create else 7, page)


def text_container_update(magic, cid, name, content):
    up = enc_uint(1, cid) + enc_str(2, name) + enc_uint(4, len(content.encode('utf-8'))) + enc_str(5, content)
    return enc_wrap(5, magic, 9, up)


def keyboard_header_update(magic, content):
    up = enc_uint(1, 2) + enc_str(2, 'query') + enc_uint(4, len(content.encode('utf-8'))) + enc_str(5, content)
    return enc_wrap(5, magic, 9, up)


MAIN_KEYS = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9', '+', '−', '×', '÷', '=',
             'Знаки', 'Буквы', 'Стереть', 'Отправить', 'Назад']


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
    real = [NEW, ONCE, PAGE_OP]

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

    # ------------------------------------------------------------- in-place text update (no flicker)
    def upd(self, magic, content=None):
        args = ['upd', str(magic)] + ([content.encode('utf-8').hex()] if content is not None else [])
        return bytes.fromhex(self.run_java(PORT + '.ProtoProbe', *args).strip())

    def test_text_update_hand_encoded_and_reference(self):
        # wrap(cmd 5, magic, field 9, {1 id 1, 2 "text", 4 byte length, 5 UTF-8}) - the text page's container
        self.assertEqual(self.upd(0x24, 'Q'), bytes.fromhex('08 05 10 24 4A 0D 08 01 12 04 74 65 78 74 20 01 2A 01 51'))
        content = 'Вопрос · Claude\n2+2_\n  дальше:[1]2 3 x ( √'
        out = self.upd(77, content)
        self.assertEqual(out, text_container_update(77, 1, 'text', content))
        up = fields(one(fields(out), 9))
        self.assertEqual(one(up, 1), 1)
        self.assertEqual(one(up, 2), b'text')
        self.assertEqual(one(up, 4), len(content.encode('utf-8')))   # UTF-8 bytes, not chars
        self.assertEqual(one(up, 5), content.encode('utf-8'))
        self.assertEqual(self.upd(5, ''), text_container_update(5, 1, 'text', ' '))    # empty -> " ", as the text page
        self.assertEqual(self.upd(5), text_container_update(5, 1, 'text', ' '))

    def test_text_update_names_the_text_page_container(self):
        create, _ = self.text_page('x')
        obj = fields(one(fields(one(fields(create), 3)), 3))
        up = fields(one(fields(self.upd(1, 'y')), 9))
        self.assertEqual((one(obj, 9), one(obj, 10)), (one(up, 1), one(up, 2)))

    def test_text_update_is_clipped_to_1000_chars(self):
        out = bytes.fromhex(self.run_java(PORT + '.ProtoProbe', 'updLong').strip())
        up = fields(one(fields(out), 9))
        self.assertEqual(one(up, 5), ('ж' * 1000).encode('utf-8'))
        self.assertEqual(one(up, 4), 2000)

    def page_ops(self, script):
        return self.run_java(PORT + '.ProtoProbe', 'pageOps', script).split()

    def test_text_page_ops_create_rebuild_update(self):
        self.assertEqual(self.page_ops('tt'), ['CREATE', 'UPDATE'])                 # no page: create, then in place
        self.assertEqual(self.page_ops('mttt'), ['REBUILD', 'UPDATE', 'UPDATE'])    # from the menu: one rebuild
        self.assertEqual(self.page_ops('ttmtt'), ['CREATE', 'UPDATE', 'REBUILD', 'UPDATE'])
        self.assertEqual(self.page_ops('itt'), ['REBUILD', 'UPDATE'])                # from a picture
        self.assertEqual(self.page_ops('ttxtt'), ['CREATE', 'UPDATE', 'CREATE', 'UPDATE'])   # page closed (drop)

    def test_shorter_text_is_padded_update_not_rebuild(self):
        ops = self.run_java(PORT + '.ProtoProbe', 'pageOpsPad', 't10', 't10', 't12', 't11', 'a5', 't11', 'm', 't3', 't2',
                            'c', 't1', 't5').split()
        # bytes after each send: a shorter text keeps the old byte length (trailing spaces), never a REBUILD
        self.assertEqual(ops, ['CREATE:20', 'UPDATE:20', 'UPDATE:24', 'UPDATE:24', 'UPDATE:24', 'UPDATE:24',
                               'REBUILD:6', 'UPDATE:6', 'CREATE:2', 'UPDATE:10'])

    def test_padding_that_passes_the_char_limit_rebuilds(self):
        # 999 x «ж» = 1998 bytes; 990 x «ж» needs 18 spaces -> 1008 chars > 1000: REBUILD with the plain text; 1000 x 'a' cannot grow either
        ops = self.run_java(PORT + '.ProtoProbe', 'pageOpsPad', 't999', 't990', 't990', 'a1000', 'a999').split()
        self.assertEqual(ops, ['CREATE:1998', 'REBUILD:1980', 'UPDATE:1980', 'REBUILD:1000', 'UPDATE:1000'])

    def padded(self, text, last, cap):
        out = self.run_java(PORT + '.ProtoProbe', 'padded', text.encode('utf-8').hex() if text is not None else '-',
                            str(last), str(cap)).strip()
        return None if out == 'null' else bytes.fromhex(out).decode('utf-8')

    def test_padded_pads_with_ascii_spaces_to_the_byte_length(self):
        self.assertEqual(self.padded('Вопрос_', 20, 1000), 'Вопрос_' + ' ' * 7)     # 13 bytes + 7 spaces
        self.assertEqual(self.padded('abc', 3, 1000), 'abc')                         # equal: as is
        self.assertEqual(self.padded('abcdef', 3, 1000), 'abcdef')                   # longer: as is
        self.assertEqual(self.padded(None, 2, 1000), '  ')
        self.assertEqual(self.padded('ab', 10, 10), 'ab' + ' ' * 8)                  # exactly the cap
        self.assertIsNone(self.padded('ab', 11, 10))                                 # over the cap

    def test_link_text_chooses_create_rebuild_update(self):
        src = re.sub(r'(?s)/\*.*?\*/|//[^\n]*', '', LINK.read_text(encoding='utf-8'))
        text = re.search(r'(?s)public void text\(String content\).*?\n    \}', src)[0]
        self.assertIn('PageOp.forText(pageReady, mode)', text)
        self.assertIn('PageOp.padded(body, lastTextBytes, Proto.MAX_TEXT)', text)
        self.assertIn('if (pad == null) op = PageOp.REBUILD; else sent = pad;', text)
        self.assertIn('Proto.textUpdate(m, out)', text)
        self.assertIn('lastTextBytes = out.getBytes(StandardCharsets.UTF_8).length', text)
        self.assertIn('Proto.rebuildText(m, out)', text)
        self.assertIn('Proto.createText(m, out)', text)
        self.assertLess(text.index('PageOp.forText'), text.index('mode = MODE_TEXT'))
        self.assertIn('MODE_LIST = PageOp.LIST, MODE_TEXT = PageOp.TEXT, MODE_IMAGES = PageOp.IMAGES', src)
        self.assertIn('mode = MODE_LIST', re.search(r'(?s)public void menu\(String\[\] items\).*?\n    \}', src)[0])
        self.assertIn('mode = MODE_IMAGES', re.search(r'(?s)public void show\(byte\[\]\[\] tiles, Runnable done\).*?\n    \}', src)[0])
        self.assertIn('pageReady = false', re.search(r'(?s)public void disconnect\(\).*?\n    \}', src)[0])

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

    # ------------------------------------------------------------- keyboard page (EvenStudy nativeListWithHeader)
    def kbd(self, magic, create, header, labels):
        args = [str(magic), '1' if create else '0', header.encode('utf-8').hex()] + [l.encode('utf-8').hex() for l in labels]
        return bytes.fromhex(self.run_java(PORT + '.ProtoProbe', 'kbd', *args).strip())

    def hdr(self, magic, content):
        return bytes.fromhex(self.run_java(PORT + '.ProtoProbe', 'hdr', str(magic), content.encode('utf-8').hex()).strip())

    def test_list_with_header_hand_encoded(self):
        # Hand-encoded from g2_search_ui.h for header "Q", labels "1","2", magic 0x23.
        rows = '08 02 18 01 22 01 31 22 01 32'
        lst = '10 3E 18 C0 04 20 E2 01 48 01 52 03 68 75 64 5A 0A ' + rows + ' 60 01'
        header = '18 C0 04 20 3E 40 04 48 02 52 05 71 75 65 72 79 62 01 51'
        page = '08 02 12 1D ' + lst + ' 1A 13 ' + header
        create = bytes.fromhex('10 23 1A 39 ' + page + ' 28 90 4E')
        rebuild = bytes.fromhex('08 07 10 23 3A 36 ' + page)
        self.assertEqual(self.kbd(0x23, True, 'Q', ['1', '2']), create)
        self.assertEqual(self.kbd(0x23, False, 'Q', ['1', '2']), rebuild)
        self.assertEqual(native_list_with_header(0x23, 'Q', ['1', '2'], True), create)    # the reference agrees
        self.assertEqual(native_list_with_header(0x23, 'Q', ['1', '2'], False), rebuild)

    def test_list_with_header_matches_reference_for_real_keyboards(self):
        header = 'Вопрос: 2+2×√3\nПусто — наберите вопрос'
        letters = ['а', 'б', 'в', 'г', 'д', 'е', 'ё', 'К алфавиту']
        for magic, create, labels in ((0x30, True, MAIN_KEYS), (0x31, False, MAIN_KEYS), (120, False, letters)):
            with self.subTest(magic=magic):
                self.assertEqual(self.kbd(magic, create, header, labels), native_list_with_header(magic, header, labels, create))

    def test_list_with_header_rejects_empty_or_over_20(self):
        self.assertEqual(self.run_java(PORT + '.ProtoProbe', 'kbdBad').strip(), '2')

    def test_header_update_hand_encoded_and_reference(self):
        self.assertEqual(self.hdr(0x24, 'Q'), bytes.fromhex('08 05 10 24 4A 0E 08 02 12 05 71 75 65 72 79 20 01 2A 01 51'))
        content = 'Вопрос: …длинный хвост −×÷√\n'
        out = self.hdr(77, content)
        self.assertEqual(out, keyboard_header_update(77, content))
        up = fields(one(fields(out), 9))
        self.assertEqual(one(up, 4), len(content.encode('utf-8')))   # UTF-8 byte length, not chars

    def hub_event(self, hexstr):
        return self.run_java(PORT + '.ProtoProbe', 'hubEvent', hexstr).strip()

    def test_hub_event_list_carries_container_and_name(self):
        # device 13 { list 1 { container 1, name "hud", index 3 } }, type absent = click
        self.assertEqual(self.hub_event('08 02 10 05 6A 0B 0A 09 08 01 12 03 68 75 64 20 03'), '1,0,3,1,hud')
        self.assertEqual(self.event('08 02 10 05 6A 0B 0A 09 08 01 12 03 68 75 64 20 03'), '1,0,3')   # old API intact
        # text: type is field 3; container/name too (fields 1/2)
        self.assertEqual(self.hub_event('08 02 6A 0B 12 09 08 02 12 03 61 62 63 18 01'), '2,1,-1,2,abc')
        # sys: type field 1, no container, empty name
        self.assertEqual(self.hub_event('08 02 6A 04 1A 02 08 03'), '3,3,-1,0,')
        self.assertEqual(self.hub_event('08 00 10 05'), 'null')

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
                    'public void show(byte[][] tiles, Runnable done)', 'default void sys(int type)'):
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

    def test_event_routing_and_logging(self):
        src = self.link_source()
        self.assertNotIn('public void keyboard(', src)                     # the native-list chat keyboard is gone
        self.assertNotIn('keyboardWanted', src)
        rx = self.method(src, 'private void received(Arm a, byte[] v)')
        self.assertIn('Proto.hubEvent(pb)', rx)
        # every hub event is logged at INFO before any filtering
        self.assertRegex(rx, r'Log\.i\(TAG, "event kind=" \+ ev\.kind \+ " type=" \+ ev\.type \+ " index=" \+ ev\.index\s*'
                             r'\+ " container=" \+ ev\.container \+ " name=" \+ ev\.name\)')
        self.assertLess(rx.index('Log.i(TAG, "event kind='), rx.index('ui.menuPick('))
        self.assertIn('if (ev.kind == 1 && ev.type == 0) ui.menuPick(ev.index);', rx)
        self.assertIn('else if (ev.kind == 2) ui.gesture(ev.type);', rx)
        self.assertIn('else if (ev.kind == 3) ui.sys(ev.type);', rx)        # every sys type (0 tap, 3 double, 9 long)

    def test_page_closed_and_foreground_sys_events(self):
        src = self.link_source()
        rx = self.method(src, 'private void received(Arm a, byte[] v)')
        self.assertIn('if (ev.kind == 3) sysPage(ev.type);', rx)
        self.assertLess(rx.index('sysPage(ev.type)'), rx.index('ui.menuPick('))
        page = self.method(src, 'private void sysPage(int type)')
        closed = re.search(r'(?s)if \(type == 5 \|\| type == 6 \|\| type == 7\) \{(.*?)\n        \}', page)
        self.assertIsNotNone(closed, page)
        self.assertIn('pageReady = false', closed[1])
        self.assertIn('mode = PageOp.NONE', closed[1])
        self.assertIn('h.post(', closed[1])                                  # in order with the page work
        self.assertRegex(page, r'else if \(type == 4\) \{\s*h\.post\(ui::foreground\);')
        self.assertIn('default void foreground() {}', src)
        service = (ROOT / 'src/io/github/ewfefrs/g2snap/glasses/GlassesService.java').read_text(encoding='utf-8')
        self.assertIn('h.post(ui::onForeground)', service)

    def test_acks_are_per_magic_and_update_waits_100ms(self):
        src = self.link_source()
        self.assertNotIn('lastAckMagic', src)
        self.assertNotIn('waitAck(', src)
        self.assertIn('UPDATE_ACK_MS = 100', src)
        text = self.method(src, 'public void text(String content)')
        self.assertIn('boolean ok = waitAcked(m, UPDATE_ACK_MS);', text)
        self.assertIn('Log.i(TAG, "upd ack=" + (ok ? "yes" : "no"));', text)
        self.assertLess(text.index('Proto.textUpdate(m, out)'), text.index('waitAcked(m, UPDATE_ACK_MS)'))
        rx = self.method(src, 'private void received(Arm a, byte[] v)')
        self.assertIn('acked[m] = true', rx)

    def test_bare_sys_tap_quiet_after_page_change_and_images(self):
        src = self.link_source()
        rx = self.method(src, 'private void received(Arm a, byte[] v)')
        self.assertIn('if (ev.kind == 3 && ev.type == 0 && quiet.quiet(SystemClock.uptimeMillis()))', rx)
        self.assertLess(rx.index('quiet.quiet('), rx.index('ui.sys(ev.type)'))
        after = 'quiet.after(SystemClock.uptimeMillis(), QuietWindow.MS)'
        self.assertIn(after, self.method(src, 'private boolean ensurePage(Create create, int newMode)'))   # CREATE
        self.assertIn(after, self.method(src, 'public void menu(String[] items)'))                       # list REBUILD
        text = self.method(src, 'public void text(String content)')
        self.assertIn(after, text[text.index('Proto.rebuildText'):])                                     # text REBUILD
        self.assertNotIn(after, text[text.index('Proto.textUpdate'):text.index('Proto.rebuildText')])   # not on UPDATE
        show = self.method(src, 'public void show(byte[][] tiles, Runnable done)')
        self.assertLess(show.index('quiet.hold()'), show.index('sendTile('))
        self.assertRegex(show, r'finally \{\s*quiet\.release\(SystemClock\.uptimeMillis\(\), QuietWindow\.MS\);')

    def test_taps_routed_from_either_kind_with_one_guard(self):
        service = (ROOT / 'src/io/github/ewfefrs/g2snap/glasses/GlassesService.java').read_text(encoding='utf-8')
        self.assertIn('static final long TAP_DEBOUNCE_MS = 120;', service)
        self.assertIn('tapGuard.accept(0, type, -1, SystemClock.uptimeMillis(), TAP_DEBOUNCE_MS)) ui.onTap(type);', service)
        gesture = service[service.index('public void gesture(final int type)'):service.index('public void sys(final int type)')]
        self.assertIn('if (type == 0 || type == 3) tap(type);', gesture)
        sys_ = service[service.index('public void sys(final int type)'):service.index('public void foreground()')]
        self.assertIn('if (type == 0 || type == 3 || type == 9) tap(type);', sys_)

    def test_hub_event_long_press_type_survives(self):
        # sys { type 9 } (long press) must keep its type: nothing caps it at 3
        self.assertEqual(self.hub_event('08 02 6A 04 1A 02 08 09'), '3,9,-1,0,')
        self.assertEqual(self.event('08 02 6A 04 1A 02 08 09'), '3,9,-1')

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
