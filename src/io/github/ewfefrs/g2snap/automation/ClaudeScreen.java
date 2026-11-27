package io.github.ewfefrs.g2snap.automation;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

/**
 * Which Claude screen is in front (Android-free; tests use real dumps as ClaudePopups.Node lists).
 * <ul>
 * <li>CODE_SESSION: a Claude Code remote session. The user drives development sessions from the same
 * app; G2Snap must never paste, send or tap «Новая сессия» there (that starts a new CODE session).
 * Markers (27.11.2026, fail-0806): «Меню сессии», «Показать использование», «Добавить контекст»,
 * «1 выполняющаяся задача».</li>
 * <li>CHAT: an ordinary chat: a message field plus a chat-only control («Добавить файлы и другое», the
 * «Ответьте Claude…» hint) or the «Claude — это ИИ…» disclaimer, and no Code marker. Claude 1.26 also
 * shows «Подключенный компьютер», «Новая сессия» and «Зажмите и говорите» in normal chats
 * (copy-start, paste-not-confirmed), so those are not Code markers.</li>
 * <li>OTHER: anything else (drawer, chat list, settings, loading).</li>
 * </ul>
 * Also the tap-safety rules: the disclaimer line is clickable and opens an info page, which sends
 * Claude to the background in the middle of a job; nothing that overlaps it may be tapped.
 */
public final class ClaudeScreen {
    private ClaudeScreen() {}

    public enum Kind { CHAT, CODE_SESSION, OTHER }

    /** The job's error when no normal chat can be reached; shown on the glasses as is. */
    public static final String CODE_MODE = "Claude открыт в режиме Code — откройте обычный чат в приложении Claude";

    public static boolean isCodeModeMessage(String m) { return m != null && m.startsWith(CODE_MODE); }

    private static final String[] CODE_CONTROLS = {
            "меню сессии", "session menu", "показать использование", "show usage", "добавить контекст", "add context"};
    private static final Pattern RUNNING = Pattern.compile(
            "\\d+ (выполняющ\\S* задач\\S*|running tasks?|tasks? running)");
    private static final String[] CHAT_CONTROLS = {
            "добавить файлы и другое", "add files and more", "add files & more",
            "ответьте claude…", "ответьте claude...", "reply to claude…", "reply to claude..."};
    private static final String[] DRAWER = {"открыть меню", "open menu", "open drawer", "open navigation drawer", "open navigation menu"};
    private static final String[] NEW_CHAT_ENTRY = {"новый чат", "new chat", "начать новый чат", "start new chat", "start a new chat"};
    private static final String[] CHATS_ENTRY = {"чаты", "chats"};
    /** A control with any of these is never tapped while looking for a normal chat. */
    private static final String[] FORBIDDEN = {"сесси", "session", "code", "код"};

    static String norm(CharSequence s) { return ClaudePopups.norm(s); }

    /** CHAT, CODE_SESSION or OTHER for one screen of Claude's nodes. */
    public static Kind kind(List<ClaudePopups.Node> nodes) {
        boolean chat = false, field = false;
        for (ClaudePopups.Node n : nodes) {
            String d = norm(n.desc), t = norm(n.text);
            // Code markers count even when hidden: a Code session must never pass as a chat.
            if (codeMarker(d) || codeMarker(t)) return Kind.CODE_SESSION;
            if (!n.visible) continue;
            if (n.editable) field = true;
            if (oneOf(d, CHAT_CONTROLS) || oneOf(t, CHAT_CONTROLS) || disclaimer(t) || disclaimer(d)) chat = true;
        }
        return chat && field ? Kind.CHAT : Kind.OTHER;
    }

    static boolean codeMarker(String label) {
        return oneOf(label, CODE_CONTROLS) || RUNNING.matcher(label).matches();
    }

    /** Claude's footer line «Claude — это ИИ, который может ошибаться.» / «Claude can make mistakes…». */
    public static boolean disclaimer(String label) {
        String t = norm(label);
        return t.startsWith("claude — это ии") || t.startsWith("claude - это ии") || t.startsWith("claude – это ии")
                || t.startsWith("claude is ai") || t.startsWith("claude can make mistakes")
                || t.startsWith("claude может ошибаться");
    }

    /** The drawer button «Открыть меню» (clickable target), or null. */
    static ClaudePopups.Node drawerButton(List<ClaudePopups.Node> nodes) {
        for (ClaudePopups.Node n : nodes) {
            if (!n.visible || n.editable || !oneOf(n.label(), DRAWER)) continue;
            ClaudePopups.Node target = target(n);
            if (target != null && !forbiddenTarget(nodes, target)) return target;
        }
        return null;
    }

    /** A drawer/chat-list entry to a normal chat. */
    static final class Entry {
        final ClaudePopups.Node target;
        /** «Новый чат» (true) or the «Чаты» list (false). */
        final boolean newChat;
        final String label;
        Entry(ClaudePopups.Node target, boolean newChat, String label) {
            this.target = target; this.newChat = newChat; this.label = label;
        }
    }

    /** «Новый чат» first, else «Чаты»; exact labels only, never a control mentioning a session or Code. */
    static Entry chatEntry(List<ClaudePopups.Node> nodes) {
        Entry chats = null;
        for (ClaudePopups.Node n : nodes) {
            if (!n.visible || n.editable) continue;
            String l = n.label();
            boolean fresh = oneOf(l, NEW_CHAT_ENTRY), list = oneOf(l, CHATS_ENTRY);
            if (!fresh && !list) continue;
            ClaudePopups.Node target = target(n);
            if (target == null || forbiddenTarget(nodes, target)) continue;
            if (fresh) return new Entry(target, true, l);
            if (chats == null) chats = new Entry(target, false, l);
        }
        return chats;
    }

    /**
     * Claude's top-bar new-chat button («Новая сессия» since 1.26, formerly «Новый чат»), only on a
     * CHAT screen: in a Code session the same «Новая сессия» starts a new Code session.
     */
    static ClaudePopups.Node newChatButton(List<ClaudePopups.Node> nodes, int screenHeight) {
        if (kind(nodes) != Kind.CHAT) return null;
        for (ClaudePopups.Node n : nodes) {
            if (!n.visible || n.editable || (n.top + n.bottom) / 2 > screenHeight / 5) continue;
            if (!ProviderPolicy.claudeNewChat(n.label())) continue;
            ClaudePopups.Node target = target(n);
            if (target != null && target.enabled) return target;
        }
        return null;
    }

    /** The node itself or its nearest clickable ancestor (≤ 3 levels), or null. */
    static ClaudePopups.Node target(ClaudePopups.Node n) {
        ClaudePopups.Node x = n;
        for (int i = 0; x != null && i <= 3; i++, x = x.parent) if (x.clickable) return x.enabled ? x : null;
        return null;
    }

    /** True when the target or anything inside it mentions a session or Code. */
    static boolean forbiddenTarget(List<ClaudePopups.Node> nodes, ClaudePopups.Node target) {
        for (ClaudePopups.Node n : nodes) {
            if (n != target && !inside(n, target)) continue;
            if (forbidden(n.all())) return true;
        }
        return false;
    }

    static boolean forbidden(String label) {
        String t = norm(label);
        for (String f : FORBIDDEN) if (t.contains(f)) return true;
        return false;
    }

    private static boolean inside(ClaudePopups.Node n, ClaudePopups.Node ancestor) {
        ClaudePopups.Node p = n.parent;
        for (int i = 0; p != null && i < 12; i++, p = p.parent) if (p == ancestor) return true;
        return false;
    }

    // ---- tap safety (the disclaimer line) ----

    /** Bounds {l, t, r, b} of every visible disclaimer node and of its clickable wrapper. */
    public static List<int[]> disclaimerAreas(List<ClaudePopups.Node> nodes) {
        List<int[]> out = new ArrayList<>();
        for (ClaudePopups.Node n : nodes) {
            if (!n.visible || !(disclaimer(n.text) || disclaimer(n.desc))) continue;
            out.add(new int[]{n.left, n.top, n.right, n.bottom});
            ClaudePopups.Node x = n.parent;
            for (int i = 0; x != null && i < 3; i++, x = x.parent) {
                if (x.clickable) { out.add(new int[]{x.left, x.top, x.right, x.bottom}); break; }
            }
        }
        return out;
    }

    /** True when the rectangle shares any pixel with a disclaimer area (touching edges do not count). */
    public static boolean overlapsDisclaimer(List<int[]> areas, int l, int t, int r, int b) {
        for (int[] a : areas) if (l < a[2] && a[0] < r && t < a[3] && a[1] < b) return true;
        return false;
    }

    /** True when the point lies inside a disclaimer area. */
    public static boolean insideDisclaimer(List<int[]> areas, float x, float y) {
        for (int[] a : areas) if (x >= a[0] && x < a[2] && y >= a[1] && y < a[3]) return true;
        return false;
    }

    /** The highest top of a disclaimer area crossing the vertical line x, or Integer.MAX_VALUE. */
    public static int disclaimerTopAt(List<int[]> areas, float x) {
        int top = Integer.MAX_VALUE;
        for (int[] a : areas) if (x >= a[0] && x < a[2]) top = Math.min(top, a[1]);
        return top;
    }

    private static boolean oneOf(String label, String[] values) {
        for (String v : values) if (v.equals(label)) return true;
        return false;
    }
}
