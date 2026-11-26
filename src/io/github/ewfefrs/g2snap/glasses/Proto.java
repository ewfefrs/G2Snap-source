package io.github.ewfefrs.g2snap.glasses;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * Even G2 wire format, as the EvenStudy ESP32 bridge speaks it to these glasses
 * (firmware 2.4.0.24, verified there): AA 21 envelope with CRC16/CCITT-FALSE over the
 * whole payload on the last fragment, 7 auth packets on service 0x80, link heartbeat
 * 80 00 {08 25}; EvenHub (sid 0xE0, flag 0x20) protobuf messages for image pages
 * (OpenEvenSDK PROTOCOL.md §9).
 */
final class Proto {
    private Proto() {}

    static int crc16(byte[] b) {
        int crc = 0xffff;
        for (byte x : b) {
            crc ^= (x & 0xff) << 8;
            for (int i = 0; i < 8; i++) crc = ((crc & 0x8000) != 0 ? (crc << 1) ^ 0x1021 : crc << 1) & 0xffff;
        }
        return crc;
    }

    static void varint(ByteArrayOutputStream o, long v) {
        do { int b = (int) (v & 127); v >>>= 7; o.write(b | (v != 0 ? 128 : 0)); } while (v != 0);
    }

    static void uintF(ByteArrayOutputStream o, int f, long v) { if (v == 0) return; varint(o, (long) f << 3); varint(o, v); }

    static void msgF(ByteArrayOutputStream o, int f, byte[] m) { varint(o, ((long) f << 3) | 2); varint(o, m.length); o.write(m, 0, m.length); }

    static void bytesF(ByteArrayOutputStream o, int f, byte[] m) { if (m.length > 0) msgF(o, f, m); }

    static void strF(ByteArrayOutputStream o, int f, String s) { bytesF(o, f, s.getBytes(java.nio.charset.StandardCharsets.UTF_8)); }

    /** Envelope fragments; maxWrite = one BLE write (header 8 + data). */
    static List<byte[]> frames(int seq, int sid, int flag, byte[] pb, int maxWrite) {
        int chunk = Math.min(232, maxWrite - 8);
        int total = (pb.length + 2 + chunk - 1) / chunk;
        int crc = crc16(pb);
        List<byte[]> out = new ArrayList<>();
        int off = 0;
        for (int i = 0; i < total; i++) {
            boolean last = i + 1 == total;
            int n = last ? pb.length - off : Math.min(chunk, pb.length - off);
            byte[] p = new byte[8 + n + (last ? 2 : 0)];
            p[0] = (byte) 0xaa; p[1] = 0x21; p[2] = (byte) seq; p[3] = (byte) (n + (last ? 2 : 0));
            p[4] = (byte) total; p[5] = (byte) (i + 1); p[6] = (byte) sid; p[7] = (byte) flag;
            System.arraycopy(pb, off, p, 8, n); off += n;
            if (last) { p[8 + n] = (byte) crc; p[9 + n] = (byte) (crc >> 8); }
            out.add(p);
        }
        return out;
    }

    static byte[] hex(String s) {
        s = s.replaceAll("[^0-9A-Fa-f]", "");
        byte[] b = new byte[s.length() / 2];
        for (int i = 0; i < b.length; i++) b[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return b;
    }

    /** The 7 auth payloads (service 0x80); flag 0x00 for #0, #3, #4, else 0x20. */
    static byte[][] auth(long unixSeconds) {
        ByteArrayOutputStream t = new ByteArrayOutputStream(); varint(t, unixSeconds);
        String ts = toHex(t.toByteArray());
        String txid = "E8FFFFFFFFFFFFFFFF01";
        return new byte[][]{
            hex("08 04 10 0C 1A 04 08 01 10 04"), hex("08 05 10 0E 22 02 08 02"),
            hex("08 80 01 10 0F 82 08 11 08" + ts + "10" + txid), hex("08 04 10 10 1A 04 08 01 10 04"),
            hex("08 04 10 11 1A 04 08 01 10 04"), hex("08 05 10 12 22 02 08 01"),
            hex("08 80 01 10 13 82 08 11 08" + ts + "10" + txid)};
    }

    static String toHex(byte[] b) { StringBuilder s = new StringBuilder(); for (byte x : b) s.append(String.format("%02X", x & 0xff)); return s.toString(); }

    static final byte[] LINK_HEARTBEAT = {8, 0x25};
    /** App-launch prelude (sid 0x01), already framed; once per session before the first CREATE. */
    static final byte[] PRELUDE = hex("AA 21 92 13 01 01 01 20 08 02 10 9C 01 22 0A 1A 08 12 06 12 04 08 00 10 00 A1 42");

    static final int CMD_CREATE = 0, CMD_EVENT = 2, CMD_IMAGE = 3, CMD_SHUTDOWN = 9, CMD_HEARTBEAT = 12;

    /** CREATE: a full-lens text layer that takes the taps + the 2 x 2 grid of 288 x 144 image tiles. */
    static byte[] createPage(int magic, boolean withLayer) {
        ByteArrayOutputStream c = new ByteArrayOutputStream();
        uintF(c, 1, withLayer ? 5 : 4);
        if (withLayer) {
            ByteArrayOutputStream t = new ByteArrayOutputStream();
            uintF(t, 3, 576); uintF(t, 4, 288); uintF(t, 9, 1); strF(t, 10, "layer"); uintF(t, 11, 1); strF(t, 12, " ");
            msgF(c, 3, t.toByteArray());
        }
        int[][] pos = {{0, 0}, {288, 0}, {0, 144}, {288, 144}};
        for (int i = 0; i < 4; i++) {
            ByteArrayOutputStream im = new ByteArrayOutputStream();
            uintF(im, 1, pos[i][0]); uintF(im, 2, pos[i][1]); uintF(im, 3, 288); uintF(im, 4, 144);
            uintF(im, 5, 10 + i); strF(im, 6, "t" + i);
            msgF(c, 4, im.toByteArray());
        }
        uintF(c, 5, 10000);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_CREATE); uintF(w, 2, magic); msgF(w, 3, c.toByteArray());
        return w.toByteArray();
    }

    static final int CMD_REBUILD = 7;

    /** Full-lens native list (firmware scrolls it; a tap reports the item index). */
    private static byte[] listObj(String[] items) {
        ByteArrayOutputStream it = new ByteArrayOutputStream();
        uintF(it, 1, items.length); uintF(it, 3, 1);
        for (String s : items) strF(it, 4, s.isEmpty() ? "·" : s);
        ByteArrayOutputStream l = new ByteArrayOutputStream();
        uintF(l, 3, 576); uintF(l, 4, 288); uintF(l, 9, 1); strF(l, 10, "menu");
        msgF(l, 11, it.toByteArray()); uintF(l, 12, 1);
        return l.toByteArray();
    }

    static byte[] createList(int magic, String[] items) {
        ByteArrayOutputStream c = new ByteArrayOutputStream();
        uintF(c, 1, 1); msgF(c, 2, listObj(items)); uintF(c, 5, 10000);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_CREATE); uintF(w, 2, magic); msgF(w, 3, c.toByteArray());
        return w.toByteArray();
    }

    static byte[] rebuildList(int magic, String[] items) {
        ByteArrayOutputStream r = new ByteArrayOutputStream();
        uintF(r, 1, 1); msgF(r, 2, listObj(items));
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_REBUILD); uintF(w, 2, magic); msgF(w, 7, r.toByteArray());
        return w.toByteArray();
    }

    /** Rebuild into the picture page: a text layer that takes the taps + the 2 x 2 image grid. */
    static byte[] rebuildImages(int magic) {
        ByteArrayOutputStream r = new ByteArrayOutputStream();
        uintF(r, 1, 5);
        ByteArrayOutputStream t = new ByteArrayOutputStream();
        uintF(t, 3, 576); uintF(t, 4, 288); uintF(t, 9, 1); strF(t, 10, "layer"); uintF(t, 11, 1); strF(t, 12, " ");
        msgF(r, 3, t.toByteArray());
        int[][] pos = {{0, 0}, {288, 0}, {0, 144}, {288, 144}};
        for (int i = 0; i < 4; i++) {
            ByteArrayOutputStream im = new ByteArrayOutputStream();
            uintF(im, 1, pos[i][0]); uintF(im, 2, pos[i][1]); uintF(im, 3, 288); uintF(im, 4, 144);
            uintF(im, 5, 10 + i); strF(im, 6, "t" + i);
            msgF(r, 4, im.toByteArray());
        }
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_REBUILD); uintF(w, 2, magic); msgF(w, 7, r.toByteArray());
        return w.toByteArray();
    }

    /** Text container content limit (characters). */
    static final int MAX_TEXT = 1000;

    /** At most max chars (null = ""), never splitting a surrogate pair. */
    static String clip(String s, int max) {
        if (s == null) return "";
        if (s.length() <= max) return s;
        int end = max;
        if (Character.isHighSurrogate(s.charAt(end - 1))) end--;
        return s.substring(0, end);
    }

    /**
     * Full-lens text container (TextContainerProperty: 3 width, 4 height, 9 id, 10 name,
     * 11 isEventCapture, 12 content) that also takes the taps and swipes. Same layout as the
     * capture layer of {@link #createPage}, but carrying real content.
     */
    private static byte[] textObj(String content) {
        ByteArrayOutputStream t = new ByteArrayOutputStream();
        uintF(t, 3, 576); uintF(t, 4, 288); uintF(t, 9, TEXT_ID); strF(t, 10, TEXT_NAME); uintF(t, 11, 1);
        strF(t, 12, content == null || content.isEmpty() ? " " : content);
        return t.toByteArray();
    }

    /** CREATE: a page holding just one full-lens text container. */
    static byte[] createText(int magic, String content) {
        ByteArrayOutputStream c = new ByteArrayOutputStream();
        uintF(c, 1, 1); msgF(c, 3, textObj(content)); uintF(c, 5, 10000);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_CREATE); uintF(w, 2, magic); msgF(w, 3, c.toByteArray());
        return w.toByteArray();
    }

    /** REBUILD the open page into one full-lens text container. */
    static byte[] rebuildText(int magic, String content) {
        ByteArrayOutputStream r = new ByteArrayOutputStream();
        uintF(r, 1, 1); msgF(r, 3, textObj(content));
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_REBUILD); uintF(w, 2, magic); msgF(w, 7, r.toByteArray());
        return w.toByteArray();
    }

    static final int CMD_UPGRADE = 5, MAX_LIST_ITEMS = 20;

    /**
     * Keyboard page, byte-for-byte EvenStudy v06 nativeListWithHeader: a native list (id 1 "hud",
     * y 62, 576 x 226, takes the events; firmware scrolls it, a tap reports the index) under a
     * text header (id 2 "query", 576 x 62, padding 4). CREATE (cmd 0, field 3, startup 10000)
     * when no page is open, else REBUILD (cmd 7, field 7). 1..20 labels, none empty.
     */
    static byte[] listWithHeader(int magic, String header, String[] labels, boolean create) {
        if (labels == null || labels.length == 0 || labels.length > MAX_LIST_ITEMS)
            throw new IllegalArgumentException("1.." + MAX_LIST_ITEMS + " labels");
        ByteArrayOutputStream rows = new ByteArrayOutputStream();
        uintF(rows, 1, labels.length); uintF(rows, 3, 1);
        for (String s : labels) strF(rows, 4, s);
        ByteArrayOutputStream list = new ByteArrayOutputStream();
        uintF(list, 2, 62); uintF(list, 3, 576); uintF(list, 4, 226); uintF(list, 9, 1); strF(list, 10, "hud");
        msgF(list, 11, rows.toByteArray()); uintF(list, 12, 1);
        ByteArrayOutputStream head = new ByteArrayOutputStream();
        uintF(head, 3, 576); uintF(head, 4, 62); uintF(head, 8, 4); uintF(head, 9, 2); strF(head, 10, "query");
        strF(head, 12, header == null ? "" : header);
        ByteArrayOutputStream page = new ByteArrayOutputStream();
        uintF(page, 1, 2); msgF(page, 2, list.toByteArray()); msgF(page, 3, head.toByteArray());
        if (create) uintF(page, 5, 10000);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, create ? CMD_CREATE : CMD_REBUILD); uintF(w, 2, magic); msgF(w, create ? 3 : 7, page.toByteArray());
        return w.toByteArray();
    }

    /**
     * EvenStudy keyboardHeaderUpdate: replaces only the header text (container 2 "query") with a
     * textContainerUpgrade (cmd 5, field 9; offset 0, length = UTF-8 bytes), so the list keeps its
     * focused row.
     */
    static byte[] headerUpdate(int magic, String content) {
        byte[] c = (content == null ? "" : content).getBytes(java.nio.charset.StandardCharsets.UTF_8);
        ByteArrayOutputStream up = new ByteArrayOutputStream();
        uintF(up, 1, 2); strF(up, 2, "query"); uintF(up, 4, c.length); bytesF(up, 5, c);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_UPGRADE); uintF(w, 2, magic); msgF(w, 9, up.toByteArray());
        return w.toByteArray();
    }

    /** The full-lens text container of {@link #createText} / {@link #rebuildText}: id and name. */
    static final int TEXT_ID = 1;
    static final String TEXT_NAME = "text";

    /**
     * Replaces the content of the open full-lens text page in place (textContainerUpgrade, cmd 5,
     * field 9: 1 container id, 2 name, 4 UTF-8 byte length, 5 UTF-8 content), the same encoding as
     * {@link #headerUpdate}. No REBUILD, so the lens does not flicker. Content is clipped to
     * {@link #MAX_TEXT} chars; empty content becomes " " as in {@link #textObj}.
     */
    static byte[] textUpdate(int magic, String content) {
        String s = clip(content, MAX_TEXT);
        byte[] c = (s.isEmpty() ? " " : s).getBytes(java.nio.charset.StandardCharsets.UTF_8);
        ByteArrayOutputStream up = new ByteArrayOutputStream();
        uintF(up, 1, TEXT_ID); strF(up, 2, TEXT_NAME); uintF(up, 4, c.length); bytesF(up, 5, c);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_UPGRADE); uintF(w, 2, magic); msgF(w, 9, up.toByteArray());
        return w.toByteArray();
    }

    static byte[] image(int magic, int tile, int session, int total, int fragment, byte[] data) {
        ByteArrayOutputStream im = new ByteArrayOutputStream();
        uintF(im, 1, 10 + tile); strF(im, 2, "t" + tile); uintF(im, 3, session); uintF(im, 4, total);
        uintF(im, 6, fragment); uintF(im, 7, data.length); bytesF(im, 8, data);
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_IMAGE); uintF(w, 2, magic); msgF(w, 5, im.toByteArray());
        return w.toByteArray();
    }

    static byte[] hubHeartbeat(int magic) {
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_HEARTBEAT); uintF(w, 2, magic); msgF(w, 14, new byte[0]);
        return w.toByteArray();
    }

    static byte[] shutdown(int magic) {
        ByteArrayOutputStream w = new ByteArrayOutputStream();
        uintF(w, 1, CMD_SHUTDOWN); uintF(w, 2, magic); msgF(w, 11, new byte[0]);
        return w.toByteArray();
    }

    // ---- parsing -------------------------------------------------------------
    static final class Field { int num, wire; long value; byte[] data; }

    static List<Field> fields(byte[] b) {
        List<Field> out = new ArrayList<>();
        int[] pos = {0};
        while (pos[0] < b.length) {
            long tag = readVarint(b, pos);
            if (tag < 0) return out;
            Field f = new Field(); f.num = (int) (tag >>> 3); f.wire = (int) (tag & 7);
            if (f.wire == 0) f.value = readVarint(b, pos);
            else if (f.wire == 2) {
                int n = (int) readVarint(b, pos);
                if (n < 0 || pos[0] + n > b.length) return out;
                f.data = java.util.Arrays.copyOfRange(b, pos[0], pos[0] + n); pos[0] += n;
            } else if (f.wire == 1) pos[0] += 8;
            else if (f.wire == 5) pos[0] += 4;
            else return out;
            out.add(f);
        }
        return out;
    }

    static long readVarint(byte[] b, int[] pos) {
        long v = 0;
        for (int i = 0; i < 10 && pos[0] < b.length; i++) {
            int x = b[pos[0]++] & 0xff;
            v |= (long) (x & 127) << (7 * i);
            if ((x & 128) == 0) return v;
        }
        return -1;
    }

    static long num(List<Field> fs, int n, long def) { for (Field f : fs) if (f.num == n && f.wire == 0) return f.value; return def; }

    static byte[] sub(List<Field> fs, int n) { for (Field f : fs) if (f.num == n && f.wire == 2) return f.data; return null; }

    /** EvenHub event: returns {kind (1 list, 2 text, 3 sys), eventType} or null. Missing type = 0 (click). */
    static int[] event(byte[] pb) { return parseEvent(pb); }

    /**
     * EvenHub event: {kind (1 list, 2 text, 3 sys), eventType (0 tap, 1 swipe up, 2 swipe down,
     * 3 double tap; missing = 0), listIndex (list only, else -1)}, or null if pb is not an event.
     */
    static int[] parseEvent(byte[] pb) {
        Event e = hubEvent(pb);
        return e == null ? null : new int[]{e.kind, e.type, e.index};
    }

    /** A parsed EvenHub event (EvenStudy g2_protocol.h parseHub). */
    static final class Event {
        /** 1 list, 2 text, 3 sys. */
        final int kind;
        /** 0 tap (missing), 1 swipe up, 2 swipe down, 3 double tap, ... */
        final int type;
        /** List item index (list only, missing = 0), else -1. */
        final int index;
        /** Container id (list/text: field 1, missing = 0; sys: 0). */
        final int container;
        /** Container name (list/text: field 2; sys or missing: ""). */
        final String name;

        Event(int kind, int type, int index, int container, String name) {
            this.kind = kind; this.type = type; this.index = index; this.container = container; this.name = name;
        }
    }

    /**
     * EvenHub event with its container: list {1 container, 2 name, 4 index, 5 type}, text
     * {1 container, 2 name, 3 type}, sys {1 type}; null if pb is not an event.
     */
    static Event hubEvent(byte[] pb) {
        if (pb == null) return null;
        List<Field> fs = fields(pb);
        if (num(fs, 1, -1) != CMD_EVENT) return null;
        byte[] dev = sub(fs, 13);
        if (dev == null) return null;
        List<Field> ds = fields(dev);
        for (int kind = 1; kind <= 3; kind++) {
            byte[] s = sub(ds, kind);
            if (s == null) continue;
            List<Field> es = fields(s);
            int type = (int) num(es, kind == 1 ? 5 : kind == 2 ? 3 : 1, 0);
            if (kind == 3) return new Event(3, type, -1, 0, "");
            byte[] name = sub(es, 2);
            return new Event(kind, type, kind == 1 ? (int) num(es, 4, 0) : -1, (int) num(es, 1, 0),
                    name == null ? "" : new String(name, java.nio.charset.StandardCharsets.UTF_8));
        }
        return null;
    }
}
