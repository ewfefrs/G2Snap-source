package io.github.ewfefrs.g2snap.automation;

import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Claude's banners, dialogs and sheets over a job (Android-free; tests use plain node lists).
 * <ul>
 * <li>DISMISSABLE: notification promo («Получайте уведомления об ответах Claude»), upgrade/Pro
 * offers, rating prompts, «Что нового», and limit WARNINGS («Вы приближаетесь к недельному
 * лимиту», «Осталось 3 сообщения до 18:00»). Closed with their own «Закрыть»/«Не сейчас»…
 * button; a warning never fails a job.</li>
 * <li>LIMIT_REACHED: «Вы достигли лимита… до 18:00», «limit reached», «out of messages»…
 * The job stops at once with {@link #limitMessage}: no retries, no second Send.</li>
 * </ul>
 * Text inside the conversation scroll (the user's prompt, an old reply that mentions «достигли лимита»)
 * counts only in an in-chat pop-up card with a close or a pop-up action of its own.
 * A dismiss control is taken only from the pop-up's own group and only from an allowlist;
 * anything that enables, buys, subscribes or upgrades is never touched.
 */
public final class ClaudePopups {
    private ClaudePopups() {}

    public enum Kind { NONE, DISMISSABLE, LIMIT_REACHED }

    /** Start of every limit error: Delivery/glasses show such a reason as is. */
    public static final String LIMIT_PREFIX = "Лимит Claude исчерпан";

    /** One accessibility node; {@code ref} is the platform node (UiNode/AccessibilityNodeInfo). */
    public static final class Node {
        public final Object ref;
        public final String text, desc;
        public final int left, top, right, bottom;
        public final boolean visible, clickable, enabled, editable, scrollable;
        public Node parent;
        public Node(Object ref, String text, String desc, int left, int top, int right, int bottom,
                    boolean visible, boolean clickable, boolean enabled, boolean editable, boolean scrollable) {
            this.ref = ref; this.text = text; this.desc = desc;
            this.left = left; this.top = top; this.right = right; this.bottom = bottom;
            this.visible = visible; this.clickable = clickable; this.enabled = enabled;
            this.editable = editable; this.scrollable = scrollable;
        }
        String label() {
            String d = norm(desc);
            return d.isEmpty() ? norm(text) : d;
        }
        String all() { return (norm(desc) + " " + norm(text)).trim(); }
    }

    /** What one screen shows. */
    static final class Scan {
        Kind kind = Kind.NONE;
        Node trigger, dismiss;
        /** The close control's own label («Закрыть»), for the run log. */
        String dismissText, message;
        final Set<Node> members = Collections.newSetFromMap(new IdentityHashMap<Node, Boolean>());
    }

    private static final int MAX_LABEL = 260;
    private static final String[] LIMIT_PHRASES = {
            "достигли лимита", "достигнут лимит", "достигли своего лимита", "достигли недельного лимита",
            "достигли дневного лимита", "лимит исчерпан", "лимит сообщений исчерпан", "исчерпали лимит",
            "исчерпали свой лимит", "закончились сообщения", "сообщения закончились", "нет доступных сообщений",
            "limit reached", "reached your limit", "reached the limit", "reached your usage limit",
            "reached your message limit", "reached your weekly limit", "reached your daily limit",
            "out of messages", "out of free messages", "you've hit your", "you have hit your", "usage limit reached",
            "you've run out of", "you have run out of"};
    private static final String[] WARNING = {
            "приближаетесь к", "приближаетесь к лимиту", "approaching", "почти исчерпали", "almost reached",
            "nearing your", "close to your"};
    private static final String[] PROMO_PHRASES = {
            "получайте уведомления", "включите уведомления", "включить уведомления", "уведомления об ответах",
            "get notified", "turn on notifications", "enable notifications",
            "перейдите на pro", "перейти на pro", "оформите pro", "попробуйте pro", "попробуйте claude pro",
            "перейдите на max", "обновите тариф", "обновите план", "upgrade to", "try claude pro", "try pro",
            "get claude pro", "get more usage", "больше сообщений с",
            "оцените claude", "оцените приложение", "нравится claude", "вам нравится claude",
            "rate claude", "rate the app", "enjoying claude", "how are you liking",
            "что нового", "новое в claude", "what's new", "new in claude"};
    private static final String[] DISMISS = {
            "закрыть", "не сейчас", "позже", "понятно", "ок", "ok", "окей", "got it", "not now", "dismiss",
            "close", "×", "✕", "x", "отмена", "cancel", "нет, спасибо", "no thanks", "no, thanks", "maybe later",
            "напомнить позже", "закрыть баннер", "закрыть уведомление", "close banner", "close dialog",
            "dismiss banner", "закрыть диалог"};
    /** Any of these inside a control means it changes settings or spends money: never click it. */
    private static final String[] FORBIDDEN = {
            "включить", "включи", "оформить", "upgrade", "subscribe", "подписк", "купить", "buy", "оплат",
            "pay", "продолжить с pro", "continue with pro", "перейти на", "попробовать", "try ", "enable",
            "turn on", "allow", "разрешить", "настройк", "settings", "оценить", "rate ", "обновить план",
            "get pro", "get max", "pro", "max", "plan", "тариф"};
    /** Controls that only pop-ups have (a subset of FORBIDDEN without «попробовать», «settings»…). */
    private static final String[] POPUP_ACTIONS = {
            "включить", "оформить", "upgrade", "subscribe", "подписк", "купить", "buy", "enable", "turn on",
            "продолжить с pro", "continue with pro", "перейти на", "оценить", "get pro", "get max", "pro", "max", "тариф"};
    private static final Pattern CLOCK = Pattern.compile("(?<![\\d:])(\\d{1,2})[:.](\\d{2})(?:\\s*([ap])\\.?\\s?m\\.?)?(?![\\d])");
    private static final Pattern ZERO_LEFT = Pattern.compile("(осталось|осталась|остался) 0(?!\\d)|(?<![\\d.,])0 messages? (left|remaining)");
    private static final Pattern CLOCK_12 = Pattern.compile("(?<![\\d:])(\\d{1,2})\\s*([ap])\\.?\\s?m\\b");

    /** Lower case, ё→е, typographic apostrophes → ', whitespace runs → one space. */
    static String norm(CharSequence s) {
        if (s == null) return "";
        return s.toString().toLowerCase(Locale.ROOT).replace('ё', 'е').replace('’', '\'')
                .replace('ʼ', '\'').replaceAll("[\\s\\u00A0\\u2007\\u202F]+", " ").trim();
    }

    public static Kind classify(List<Node> nodes) { return scan(nodes).kind; }

    /** The pop-up's own close control (clickable target), or null. */
    public static Node dismissButton(List<Node> nodes) { return scan(nodes).dismiss; }

    /** «Лимит Claude исчерпан[ до 18:00]» when the limit is reached, else null. */
    public static String limitMessage(List<Node> nodes) { return scan(nodes).message; }

    public static boolean isLimitMessage(String reason) { return reason != null && reason.startsWith(LIMIT_PREFIX); }

    static Scan scan(List<Node> nodes) {
        Scan out = new Scan();
        if (nodes == null || nodes.isEmpty()) return out;
        boolean send = sendUsable(nodes);
        int screenTop = Integer.MAX_VALUE, screenBottom = Integer.MIN_VALUE;
        for (Node n : nodes) { screenTop = Math.min(screenTop, n.top); screenBottom = Math.max(screenBottom, n.bottom); }
        int screenH = Math.max(1, screenBottom - screenTop);
        Node limit = null, warning = null;
        List<Node> triggers = new ArrayList<>();
        for (Node n : nodes) {
            if (!n.visible || n.editable || insideEditable(n)) continue;
            String t = n.all();
            if (t.isEmpty() || t.length() > MAX_LABEL) continue;
            int k = kindOf(t, send);
            if (k == NO) continue;
            // Inside the conversation scroll every signal (even «достигли лимита») is message text —
            // the user's prompt or an old reply — unless it sits in an in-chat pop-up card with a
            // pop-up control of its own (a close, «Включить», «Оформить Pro»…).
            if (inScroll(n)) {
                if (popupCard(nodes, n, screenH) == null) continue;
            } else if (k == PROMO || k == TIMED) {
                // Weak signals (a promo phrase, a time without a limit phrase) count only inside a real
                // pop-up: a group with its own control, or a banner outside the conversation scroll.
                boolean popup = group(nodes, n, screenH) != null || k == TIMED;
                if (!popup) continue;
            }
            if (k == LIMIT || k == TIMED) { if (limit == null) limit = n; triggers.add(n); }
            else if (k == WARN || k == PROMO) { if (warning == null) warning = n; triggers.add(n); }
        }
        if (triggers.isEmpty()) return out;
        for (Node trigger : triggers) {
            Node group = group(nodes, trigger, screenH);
            out.members.add(trigger);
            if (group != null) for (Node n : nodes) if (inside(n, group)) out.members.add(n);
            Node close = out.dismiss == null && limit == null && group != null ? closeIn(nodes, group, trigger) : null;
            if (close != null) { out.dismiss = target(close); out.dismissText = close.label(); }
        }
        if (limit != null) {
            out.kind = Kind.LIMIT_REACHED;
            out.trigger = limit;
            out.message = message(nodes, limit, screenH);
            out.dismiss = null;
            out.dismissText = null;
        } else {
            out.kind = Kind.DISMISSABLE;
            out.trigger = warning;
        }
        return out;
    }

    private static final int NO = 0, LIMIT = 1, TIMED = 2, WARN = 3, PROMO = 4;

    private static int kindOf(String t, boolean send) {
        boolean limitWord = t.contains("лимит") || t.contains("limit");
        boolean usageWord = limitWord || t.contains("сообщени") || t.contains("message") || t.contains("usage");
        if (usageWord) {
            for (String w : WARNING) if (t.contains(w)) return WARN;
            if (remaining(t)) return WARN;
        }
        for (String l : LIMIT_PHRASES) if (t.contains(l)) return LIMIT;
        if (usageWord && ZERO_LEFT.matcher(t).find()) return LIMIT;
        boolean until = t.contains("until ") || t.contains("сбросится") || t.contains("resets") || t.contains("снова доступн")
                || t.contains("доступны снова") || t.contains("доступно снова") || t.contains("available again")
                || (t.contains("до ") && clock(t) != null);
        if (usageWord && until && !send) return TIMED;
        for (String p : PROMO_PHRASES) if (t.contains(p)) return PROMO;
        return NO;
    }

    /** «Осталось 3 сообщения», «2 messages remaining», «1 message left». */
    private static boolean remaining(String t) {
        boolean msg = t.contains("сообщени") || t.contains("message") || t.contains("лимит") || t.contains("limit");
        // «Осталось 0 сообщений» / "0 messages remaining" is the limit itself, not a warning.
        if (ZERO_LEFT.matcher(t).find()) return false;
        return msg && (t.contains("осталось") || t.contains("осталась") || t.contains("остался") || t.contains("remaining")
                || t.matches(".*\\b\\d+ messages? left.*") || t.contains("messages left") || t.contains("message left"));
    }

    private static boolean sendUsable(List<Node> nodes) {
        for (Node n : nodes) {
            if (!n.visible) continue;
            String l = n.label();
            if (!(l.equals("отправить") || l.equals("отправить сообщение") || l.equals("send") || l.equals("send message"))) continue;
            Node target = target(n);
            if (target != null && target.enabled && n.enabled) return true;
        }
        return false;
    }

    /**
     * The pop-up container: the nearest ancestor (≤ 5 levels, not the whole screen, not the
     * conversation scroll) that holds an allowed close control; otherwise the nearest small
     * non-scroll ancestor (≤ 3 levels, ≤ a third of the screen) with any control of its own.
     */
    private static Node group(List<Node> nodes, Node trigger, int screenH) {
        Node p = trigger.parent;
        for (int i = 0; p != null && i < 5; i++, p = p.parent) {
            if (p.parent == null || p.scrollable || p.bottom - p.top >= screenH * 95 / 100) break;
            if (closeIn(nodes, p, trigger) != null) return p;
        }
        p = trigger.parent;
        for (int i = 0; p != null && i < 3; i++, p = p.parent) {
            if (p.parent == null || p.scrollable || p.bottom - p.top > screenH / 3) break;
            for (Node n : nodes) if (n != trigger && n.visible && n.clickable && inside(n, p) && !inside(trigger, n)) return p;
        }
        return null;
    }

    /**
     * An in-chat pop-up card around {@code trigger}: the nearest small non-scroll ancestor (≤ 3 levels,
     * ≤ a third of the screen) holding a clickable control (not around the trigger) labelled with an
     * allowlisted close or a pop-up action (enable / upgrade / subscribe…). Message bubbles carry only
     * Copy / Share / Retry controls, so their text never becomes a pop-up. Null: none.
     */
    private static Node popupCard(List<Node> nodes, Node trigger, int screenH) {
        Node p = trigger.parent;
        for (int i = 0; p != null && i < 3; i++, p = p.parent) {
            if (p.parent == null || p.scrollable || p.bottom - p.top > screenH / 3) break;
            for (Node c : nodes) {
                if (c == trigger || !c.visible || !c.clickable || !inside(c, p) || inside(trigger, c)) continue;
                for (Node l : nodes) {
                    if (!inside(l, c)) continue;
                    String label = l.label();
                    if (!label.isEmpty() && (dismissLabel(label) || popupAction(label))) return p;
                }
            }
        }
        return null;
    }

    /** An allowlisted close label inside {@code group} (its clickable target carries no forbidden word), or null. */
    private static Node closeIn(List<Node> nodes, Node group, Node trigger) {
        for (Node n : nodes) {
            if (!n.visible || !inside(n, group) || !dismissLabel(n.label())) continue;
            Node target = target(n);
            if (target == null || !target.enabled || !target.visible) continue;
            if (target == group || inside(trigger, target) || forbiddenInside(nodes, target)) continue;
            return n;
        }
        return null;
    }

    static boolean dismissLabel(String label) {
        String l = norm(label);
        if (forbidden(l)) return false;
        for (String d : DISMISS) if (d.equals(l)) return true;
        return false;
    }

    static boolean forbidden(String label) { return matches(label, FORBIDDEN); }

    /** A pop-up card's own action («Включить», «Оформить Pro», «Upgrade», «Оценить»…), never a message control. */
    static boolean popupAction(String label) { return matches(label, POPUP_ACTIONS); }

    private static boolean matches(String label, String[] words) {
        String l = " " + norm(label) + " ";
        for (String f : words) {
            String w = f.trim();
            // Short Latin words (pro, max, plan, pay, buy) must match as whole words.
            if (w.length() <= 4 && w.matches("[a-z]+")) {
                if (l.matches(".*(^|[^a-z])" + w + "([^a-z]|$).*")) return true;
            } else if (l.contains(f)) return true;
        }
        return false;
    }

    private static boolean forbiddenInside(List<Node> nodes, Node target) {
        for (Node n : nodes) if (inside(n, target) && forbidden(n.all())) return true;
        return false;
    }

    /** Self or the nearest clickable ancestor within 3 levels. */
    private static Node target(Node n) {
        for (int i = 0; n != null && i <= 3; i++, n = n.parent) if (n.clickable) return n;
        return null;
    }

    private static boolean inside(Node n, Node ancestor) {
        for (int i = 0; n != null && i < 16; i++, n = n.parent) if (n == ancestor) return true;
        return false;
    }

    /** Inside the conversation scroll (a scrollable ancestor). */
    private static boolean inScroll(Node n) {
        for (Node p = n.parent; p != null; p = p.parent) if (p.scrollable) return true;
        return false;
    }

    private static boolean insideEditable(Node n) {
        Node p = n.parent;
        for (int i = 0; p != null && i < 4; i++, p = p.parent) if (p.editable) return true;
        return false;
    }

    private static String message(List<Node> nodes, Node trigger, int screenH) {
        String time = clock(trigger.all());
        if (time == null) {
            Node group = group(nodes, trigger, screenH);
            Node scope = group != null ? group : trigger.parent;
            if (scope != null && group == null && scope.bottom - scope.top > screenH / 3) scope = null;
            if (scope != null) for (Node n : nodes) {
                if (!n.visible || !inside(n, scope)) continue;
                String t = n.all();
                if (t.length() <= MAX_LABEL && (time = clock(t)) != null) break;
            }
        }
        return time == null ? LIMIT_PREFIX : LIMIT_PREFIX + " до " + time;
    }

    /** "18:00" from «до 18:00», "18:00" from "until 6:00 PM"/"until 6 PM"; null without a time. */
    static String clock(String t) {
        if (t == null) return null;
        Matcher m = CLOCK.matcher(t);
        while (m.find()) {
            int h = Integer.parseInt(m.group(1)), min = Integer.parseInt(m.group(2));
            if (min > 59) continue;
            if (m.group(3) != null) h = h12(h, m.group(3));
            if (h > 23) continue;
            return String.format(Locale.ROOT, "%02d:%02d", h, min);
        }
        m = CLOCK_12.matcher(t);
        if (m.find()) {
            int h = h12(Integer.parseInt(m.group(1)), m.group(2));
            if (h <= 23) return String.format(Locale.ROOT, "%02d:00", h);
        }
        return null;
    }

    private static int h12(int h, String ap) {
        if (h > 12) return 99;
        if ("p".equals(ap)) return h == 12 ? 12 : h + 12;
        return h == 12 ? 0 : h;
    }

    // Limit reached during a job, per Runner (a new job has a new Runner).
    private static final WeakHashMap<Object, String> LIMITED = new WeakHashMap<>();

    /** Records the limit for this job; true the first time. */
    static boolean markLimit(Object runner, String message) {
        if (runner == null) return false;
        synchronized (LIMITED) {
            if (LIMITED.containsKey(runner)) return false;
            LIMITED.put(runner, message == null ? LIMIT_PREFIX : message);
            return true;
        }
    }

    /** The limit message recorded for this job, or null. */
    static String limit(Object runner) {
        if (runner == null) return null;
        synchronized (LIMITED) { return LIMITED.get(runner); }
    }
}
