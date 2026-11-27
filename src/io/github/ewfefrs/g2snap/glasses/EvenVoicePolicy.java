package io.github.ewfefrs.g2snap.glasses;

import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure screen logic for the voice question via Even QuickNote (no Android types). The caller flattens
 * the accessibility windows into a {@link Node} list (tree order); the Even app is Flutter, so its
 * labels are content descriptions. Screens (device dumps in docs/device-dumps/):
 * <ul>
 * <li>Even home: clickable tiles «Dashboard», «QuickNote», «Teleprompt»…</li>
 * <li>QuickNote list: «Back», title «QuickNote», counter «N Notes», cards newest first; a card is a
 * clickable node whose desc is the AI title and which holds a date «2026/11/10» and a time «13:11».</li>
 * <li>Note detail: «Back», «Detail», «More», the title (clickable), «Pin to top», the full transcript,
 * «2026/10/08 21:00».</li>
 * <li>App info (Samsung): buttons «Открыть», «Удалить», «Остановить»; then a dialog «Отмена» / «Да».</li>
 * </ul>
 * A new note first shows Even's placeholder title «New note - 07:31» while the transcript and the AI
 * title are made (live test 27.11.2026); a list preview may be cut with «…».
 */
final class EvenVoicePolicy {
    private EvenVoicePolicy() {}

    /** One accessibility node: text, content description, screen bounds, clickable / enabled. */
    static final class Node {
        final int id;
        final String text, desc;
        final int left, top, right, bottom;
        final boolean clickable, enabled;

        Node(int id, String text, String desc, int left, int top, int right, int bottom, boolean clickable, boolean enabled) {
            this.id = id;
            this.text = text == null ? "" : text.trim();
            this.desc = desc == null ? "" : desc.trim();
            this.left = left; this.top = top; this.right = right; this.bottom = bottom;
            this.clickable = clickable;
            this.enabled = enabled;
        }

        /** The content description, or the text if there is none. */
        String label() { return desc.isEmpty() ? text : desc; }

        boolean contains(Node o) {
            return o.left >= left && o.right <= right && o.top >= top && o.bottom <= bottom;
        }

        boolean sameBounds(Node o) {
            return o != null && o.left == left && o.top == top && o.right == right && o.bottom == bottom;
        }

        int centerX() { return (left + right) / 2; }
        int centerY() { return (top + bottom) / 2; }

        @Override public String toString() { return "«" + label() + "» [" + left + "," + top + "][" + right + "," + bottom + "]"; }
    }

    /** What the QuickNote list shows: the note counter (-1 unknown) and the newest card (null fields: none). */
    static final class Baseline {
        final int count;
        final String title, date, time;

        Baseline(int count, String title, String date, String time) {
            this.count = count;
            this.title = title;
            this.date = date;
            this.time = time;
        }

        boolean hasCard() { return title != null; }

        /** Enough to compare against: the counter is read and, unless it is 0, the first card too. */
        boolean complete() { return count >= 0 && (count == 0 || hasCard()); }

        boolean sameCard(Baseline o) {
            return o != null && eq(title, o.title) && eq(date, o.date) && eq(time, o.time);
        }

        /** "count|title|date|time" (for the preferences); {@link #parse} reads it back. */
        String save() { return count + "|" + nz(title) + "|" + nz(date) + "|" + nz(time); }

        static Baseline parse(String s) {
            if (s == null) return null;
            String[] p = s.split("\\|", -1);
            if (p.length != 4) return null;
            try {
                return new Baseline(Integer.parseInt(p[0]), nn(p[1]), nn(p[2]), nn(p[3]));
            } catch (NumberFormatException e) {
                return null;
            }
        }

        @Override public String toString() { return count + " notes, top «" + title + "» " + date + " " + time; }

        private static String nz(String s) { return s == null ? "" : s.replace('|', '/'); }
        private static String nn(String s) { return s.isEmpty() ? null : s; }
    }

    static final Pattern COUNTER = Pattern.compile("^(\\d+)\\s+(?:notes?|заметк\\S*|заметок)$", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
    static final Pattern DATE = Pattern.compile("(\\d{4}/\\d{1,2}/\\d{1,2})");
    static final Pattern TIME = Pattern.compile("(?<![\\d:])(\\d{1,2}:\\d{2})(?![\\d:])");
    static final Pattern DATE_TIME = Pattern.compile("^\\d{4}/\\d{1,2}/\\d{1,2}(?:\\s+\\d{1,2}:\\d{2})?$|^\\d{1,2}:\\d{2}$");
    static final String QUICKNOTE = "QuickNote", BACK = "Back", DETAIL = "Detail", MORE = "More", PIN = "Pin to top";
    /** List / detail controls that are never a card or the transcript. */
    private static final String[] CONTROLS = {BACK, DETAIL, MORE, PIN, QUICKNOTE, "Sort", "Date updated", "Create note"};
    static final String[] STOP = {"остановить", "принудительно остановить", "force stop", "stop"};
    static final String[] CONFIRM = {"да", "ок", "ok", "yes"};

    // ------------------------------------------------------------------ Even screens

    /** The counter «N Notes» of the QuickNote list, or -1 (not on the list). */
    static int noteCount(List<Node> nodes) {
        for (Node n : nodes) {
            Matcher m = COUNTER.matcher(n.label());
            if (m.matches()) return Integer.parseInt(m.group(1));
        }
        return -1;
    }

    /** The QuickNote list's counter and newest card, or null when the list is not on screen. */
    static Baseline listBaseline(List<Node> nodes) {
        int count = noteCount(nodes);
        if (count < 0) return null;
        Node card = firstCard(nodes);
        if (card == null) return new Baseline(count, null, null, null);
        return cardBaseline(nodes, card, count);
    }

    /** The baseline of one card (title, date, time) with the given counter. */
    static Baseline cardBaseline(List<Node> nodes, Node card, int count) {
        String title = firstLine(card.desc);
        String date = null, time = null;
        Matcher d = DATE.matcher(card.desc), t = TIME.matcher(card.desc);   // merged labels: "title\n…\n2026/11/10\n13:11"
        if (d.find()) date = d.group(1);
        if (t.find()) time = t.group(1);
        for (Node n : nodes) {
            if (n == card || !card.contains(n)) continue;
            String l = n.label();
            if (title == null || title.isEmpty()) { if (!l.isEmpty() && !isDateTime(l)) title = firstLine(l); }
            if (date == null) { Matcher m = DATE.matcher(l); if (m.find() && isDateTime(l)) date = m.group(1); }
            if (time == null && l.matches("^\\d{1,2}:\\d{2}$")) time = l;
        }
        return new Baseline(count, title == null ? "" : title, date, time);   // a card with no label still counts
    }

    /**
     * A new note since before: the counter went up, or (same counter, or either unknown) the newest card
     * changed. A lower counter is a deletion, never a new note. Both must be {@link Baseline#complete}.
     */
    static boolean isNew(Baseline now, Baseline before) {
        if (now == null || before == null || !now.complete() || !before.complete()) return false;
        if (!now.hasCard()) return false;
        if (now.count > before.count) return true;
        if (now.count < before.count) return false;
        return before.hasCard() && !now.sameCard(before);
    }

    /**
     * The newest card was made at or after the minute the voice question started (local "yyyy/MM/dd"
     * and "HH:mm", as Even shows them). Used when a note may already be there on the first read.
     */
    static boolean madeSince(Baseline now, String startDate, String startTime) {
        if (now == null || now.date == null || now.time == null || startDate == null || startTime == null) return false;
        return key(now.date, now.time).compareTo(key(startDate, startTime)) >= 0;
    }

    /** The newest note card: a clickable node holding a date, topmost, then leftmost. Null: none. */
    static Node firstCard(List<Node> nodes) {
        Node best = null;
        for (Node c : nodes) {
            if (!c.clickable || isControl(c.label())) continue;
            boolean dated = DATE.matcher(c.desc).find();
            if (!dated) {
                for (Node n : nodes) {
                    if (n != c && c.contains(n) && isDateTime(n.label()) && DATE.matcher(n.label()).find()) { dated = true; break; }
                }
            }
            if (!dated) continue;
            if (best == null || c.top < best.top || (c.top == best.top && c.left < best.left)) best = c;
        }
        return best;
    }

    /** Note detail screen: «Detail» or «Pin to top» is shown, or «Back» + «More» without the list counter. */
    static boolean isDetail(List<Node> nodes) {
        boolean back = false, more = false;
        for (Node n : nodes) {
            String l = n.label();
            if (l.equals(DETAIL) || l.equals(PIN)) return true;
            if (l.equals(BACK)) back = true;
            if (l.equals(MORE)) more = true;
        }
        return back && more && noteCount(nodes) < 0;
    }

    // ------------------------------------------------------------------ a new note's text

    /** A transcript unchanged this long counts as final even while the title is still Even's placeholder. */
    static final long STABLE_MS = 8_000;
    /** Even's title until its AI title is made: «New note - 07:31». */
    static final Pattern PLACEHOLDER = Pattern.compile("^(?:new note|новая заметка)\\s*[-–—]?\\s*\\d{1,2}:\\d{2}$",
            Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);

    /** «New note - 07:31»: Even is still making the note (title, and maybe the transcript). */
    static boolean placeholderTitle(String title) {
        return title != null && PLACEHOLDER.matcher(title.trim()).matches();
    }

    /** A list preview cut by Flutter: it ends with «…» or «...». */
    static boolean truncated(String text) {
        if (text == null) return false;
        String t = text.trim();
        return t.endsWith("…") || t.endsWith("...");
    }

    /** The text without a trailing «…» / «...» (a cut preview used as a last resort). */
    static String withoutEllipsis(String text) {
        String t = text == null ? "" : text.trim();
        while (t.endsWith("…") || t.endsWith(".")) t = t.substring(0, t.length() - 1).trim();
        return t;
    }

    /** Real note text: not empty, not only dots / «…», not a placeholder title, not a date or time. */
    static boolean realText(String text) {
        if (text == null) return false;
        String t = text.trim();
        if (t.replace("…", "").replace(".", "").trim().isEmpty()) return false;
        return !placeholderTitle(t) && !isDateTime(t);
    }

    /** The card's title: the first line of its desc, else its first non-date label inside. "" if none. */
    static String cardTitle(List<Node> nodes, Node card) {
        String t = cardBaseline(nodes, card, 0).title;
        return t == null ? "" : t;
    }

    /**
     * The card's transcript preview: the longest label inside the card other than the title and the
     * date / time (merged desc "title\npreview\ndate\ntime": the lines between). "" if none.
     */
    static String cardPreview(List<Node> nodes, Node card) {
        String title = cardTitle(nodes, card);
        String best = "";
        String[] lines = card.desc.split("\n");
        if (lines.length > 1) {
            StringBuilder b = new StringBuilder();
            for (int i = 1; i < lines.length; i++) {
                String l = lines[i].trim();
                if (l.isEmpty() || isDateTime(l)) continue;
                if (b.length() > 0) b.append('\n');
                b.append(l);
            }
            best = b.toString();
        }
        for (Node n : nodes) {
            if (n == card || !card.contains(n)) continue;
            String l = n.label();
            if (l.isEmpty() || isDateTime(l) || l.equals(title) || isControl(l)) continue;
            if (l.length() > best.length()) best = l;
        }
        return best;
    }

    /** The card's preview when it is the whole note text (real, not cut with «…»), else "". */
    static String listTranscript(List<Node> nodes, Node card) {
        String p = cardPreview(nodes, card);
        return realText(p) && !truncated(p) ? p : "";
    }

    /** The detail screen's title (the topmost clickable label that is not a control), or "". */
    static String detailTitle(List<Node> nodes) {
        Node best = null;
        for (Node n : nodes) {
            String l = n.label();
            if (!n.clickable || l.isEmpty() || isControl(l) || isDateTime(l)) continue;
            if (best == null || n.top < best.top) best = n;
        }
        return best == null ? "" : firstLine(best.label());
    }

    /**
     * The note is done: real text and either a real title (Even's AI title replaces the placeholder
     * after the transcript) or text unchanged for {@link #STABLE_MS} (no title yet: e.g. offline).
     */
    static boolean noteReady(String title, String text, long stableMs) {
        if (!realText(text)) return false;
        boolean titled = title != null && !title.trim().isEmpty() && !placeholderTitle(title);
        return titled || stableMs >= STABLE_MS;
    }

    /**
     * Where to tap a node: the center of its bounds clipped to the visible screen area
     * (screenLeft..screenRight × screenTop..screenBottom), or null when nothing of it is on screen.
     * Grid cards can be partly off-screen (seen: [848,475][1199,805] on a 1080 px wide screen).
     */
    static int[] tapPoint(Node n, int screenLeft, int screenTop, int screenRight, int screenBottom) {
        int l = Math.max(n.left, screenLeft), t = Math.max(n.top, screenTop);
        int r = Math.min(n.right, screenRight), b = Math.min(n.bottom, screenBottom);
        if (r <= l || b <= t) return null;
        return new int[]{(l + r) / 2, (t + b) / 2};
    }

    /** A point clamped into the screen area (for swipes): {x, y}. */
    static int[] clamp(int x, int y, int screenLeft, int screenTop, int screenRight, int screenBottom) {
        return new int[]{Math.max(screenLeft, Math.min(screenRight - 1, x)), Math.max(screenTop, Math.min(screenBottom - 1, y))};
    }

    /**
     * The card on the list is the note asked now, not an older one shown first while the grid
     * animates: a different card from the reference (the list before the question) and, when the
     * card's date and time are read, made at or after the start minute.
     */
    static boolean isAsked(Baseline card, Baseline reference, String startDate, String startTime) {
        if (card == null || !card.hasCard()) return false;
        if (reference != null && reference.hasCard() && card.sameCard(reference)) return false;
        return card.date == null || card.time == null || madeSince(card, startDate, startTime);
    }

    /**
     * The full transcript on the note detail screen: the longest label that is not a control
     * («Back», «Detail», «More», «Pin to top»), not a date/time and not clickable (the title is a
     * clickable button). "" if there is none, or not on the detail screen.
     */
    static String transcript(List<Node> nodes) {
        if (!isDetail(nodes)) return "";
        String best = "";
        for (Node n : nodes) {
            String l = n.label();
            if (n.clickable || !realText(l) || isControl(l)) continue;   // «…» while Even still transcribes
            if (l.length() > best.length()) best = l;
        }
        return best;
    }

    /** Even home: the clickable «QuickNote» tile, or null. */
    static Node quickNoteTile(List<Node> nodes) {
        for (Node n : nodes) {
            if (n.clickable && firstLine(n.label()).equalsIgnoreCase(QUICKNOTE)) return n;
        }
        return null;
    }

    /** The clickable «Back» button (list or detail), or null. */
    static Node back(List<Node> nodes) {
        for (Node n : nodes) {
            if (n.clickable && n.label().equalsIgnoreCase(BACK)) return n;
        }
        return null;
    }

    // ------------------------------------------------------------------ app info (Settings)

    /** App info: the clickable «Остановить» / «Принудительно остановить» / «Force stop» / «Stop» button, or null. */
    static Node stopButton(List<Node> nodes) {
        return clickable(nodes, STOP, null);
    }

    /**
     * The force-stop dialog's confirm button: «Да» / «ОК» / «OK» / «Yes» first, else a «Остановить» /
     * «Force stop» button other than the app-info one (avoid: the stop button tapped before, may be null).
     */
    static Node confirmStop(List<Node> nodes, Node avoid) {
        Node yes = clickable(nodes, CONFIRM, null);
        return yes != null ? yes : clickable(nodes, STOP, avoid);
    }

    static Node confirmStop(List<Node> nodes) { return confirmStop(nodes, null); }

    /** A dialog's cancel button «Отмена» / «Cancel» is shown (the force-stop dialog is open). */
    static boolean dialogOpen(List<Node> nodes) {
        return clickable(nodes, new String[]{"отмена", "cancel"}, null) != null;
    }

    // ------------------------------------------------------------------ helpers

    private static Node clickable(List<Node> nodes, String[] words, Node avoid) {
        for (String w : words) {
            for (Node n : nodes) {
                if (!n.clickable || n.sameBounds(avoid)) continue;
                if (norm(n.label()).equals(w)) return n;
            }
            // A clickable parent without a label whose child carries it (Settings buttons).
            for (Node n : nodes) {
                if (n.clickable || !norm(n.label()).equals(w)) continue;
                Node parent = clickableAround(nodes, n);
                if (parent != null && !parent.sameBounds(avoid) && parent.label().isEmpty()) return parent;
            }
        }
        return null;
    }

    /** The smallest clickable node whose bounds hold n, or null. */
    private static Node clickableAround(List<Node> nodes, Node n) {
        Node best = null;
        for (Node c : nodes) {
            if (!c.clickable || c == n || !c.contains(n)) continue;
            if (best == null || area(c) < area(best)) best = c;
        }
        return best;
    }

    private static long area(Node n) { return (long) (n.right - n.left) * (n.bottom - n.top); }

    static String norm(String s) {
        return s == null ? "" : s.trim().toLowerCase(Locale.ROOT).replace('ё', 'е');
    }

    private static boolean isControl(String label) {
        for (String c : CONTROLS) if (c.equalsIgnoreCase(label)) return true;
        return COUNTER.matcher(label).matches();
    }

    static boolean isDateTime(String label) { return DATE_TIME.matcher(label.trim()).matches(); }

    private static String firstLine(String s) {
        if (s == null) return null;
        int nl = s.indexOf('\n');
        return (nl < 0 ? s : s.substring(0, nl)).trim();
    }

    /** "yyyy/MM/dd HH:mm" with zero-padded fields, comparable as a string. */
    private static String key(String date, String time) {
        String[] d = date.split("/"), t = time.split(":");
        if (d.length != 3 || t.length != 2) return "";
        return d[0] + "/" + pad(d[1]) + "/" + pad(d[2]) + " " + pad(t[0]) + ":" + pad(t[1]);
    }

    private static String pad(String s) { return s.length() == 1 ? "0" + s : s; }

    private static boolean eq(String a, String b) { return a == null ? b == null : a.equals(b); }
}
