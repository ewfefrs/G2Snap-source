package io.github.ewfefrs.g2snap.automation;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Claude's composer read from a live accessibility tree, without Android types so the JVM
 * tests can drive it with nodes from real dumps. A long prompt becomes a «Вставленное
 * содержимое» card above the field (with its own «Удалить»); sent messages keep a
 * «Вставленный текст» card in the conversation scroll, which has no Delete control.
 */
final class ClaudeComposer {
    private ClaudeComposer() {}

    /** Read-only view of one tree node type (AccessibilityNodeInfo on the phone). */
    interface Tree<N> {
        int childCount(N n);
        N child(N n, int i);
        CharSequence text(N n);
        CharSequence desc(N n);
        /** left, top, right, bottom in screen pixels. */
        int[] bounds(N n);
        boolean visible(N n);
        boolean clickable(N n);
        boolean enabled(N n);
        boolean editable(N n);
        boolean scrollable(N n);
    }

    /** A composer card and the control that removes it. */
    static final class Card<N> {
        final N card, remove;
        Card(N card, N remove) { this.card = card; this.remove = remove; }
    }

    private static final class Item<N> {
        final N node;
        final int parent, depth;
        final int[] b;
        final String label;
        final boolean visible;
        Item(N node, int parent, int depth, int[] b, String label, boolean visible) {
            this.node = node; this.parent = parent; this.depth = depth; this.b = b; this.label = label; this.visible = visible;
        }
    }

    /** Lower case, ё→е, every whitespace run (line breaks, NBSP) collapsed to one space. */
    static String norm(CharSequence s) {
        if (s == null) return "";
        return s.toString().toLowerCase(Locale.ROOT).replace('ё', 'е')
                .replaceAll("[\\s\\u00A0\\u2007\\u202F]+", " ").trim();
    }

    static boolean isPasted(CharSequence s) {
        String t = norm(s);
        return t.equals("вставленное содержимое") || t.equals("вставленный текст")
                || t.equals("pasted content") || t.equals("pasted text");
    }

    static boolean isRemove(CharSequence s) {
        String t = norm(s);
        return t.equals("удалить") || t.equals("убрать") || t.equals("remove") || t.equals("delete")
                || t.equals("удалить вложение") || t.equals("удалить файл")
                || t.equals("remove attachment") || t.equals("remove file");
    }

    static boolean isSend(CharSequence s) {
        String t = norm(s);
        return t.equals("отправить") || t.equals("отправить сообщение") || t.equals("send") || t.equals("send message");
    }

    private static <N> List<Item<N>> flatten(Tree<N> tree, N root) {
        List<Item<N>> out = new ArrayList<>();
        if (root != null) walk(tree, root, -1, 0, out);
        return out;
    }

    private static <N> void walk(Tree<N> tree, N n, int parent, int depth, List<Item<N>> out) {
        if (n == null || depth > 80) return;
        CharSequence d = tree.desc(n);
        String label = norm(d).isEmpty() ? norm(tree.text(n)) : norm(d);
        int[] b = tree.bounds(n);
        out.add(new Item<>(n, parent, depth, b == null ? new int[4] : b, label, tree.visible(n)));
        int self = out.size() - 1;
        for (int i = 0; i < tree.childCount(n); i++) walk(tree, tree.child(n, i), self, depth + 1, out);
    }

    private static <N> boolean pastedItem(Tree<N> tree, Item<N> it) {
        return it.visible && (isPasted(tree.text(it.node)) || isPasted(tree.desc(it.node)));
    }

    private static <N> Item<N> editor(Tree<N> tree, List<Item<N>> items) {
        for (Item<N> it : items) if (tree.editable(it.node)) return it;
        return null;
    }

    /** Self or the nearest clickable ancestor within {@code up} levels; null when none. */
    private static <N> Item<N> clickTarget(Tree<N> tree, List<Item<N>> items, Item<N> it, int up) {
        for (int i = 0; it != null && i <= up; i++, it = it.parent < 0 ? null : items.get(it.parent)) {
            if (tree.clickable(it.node)) return it;
        }
        return null;
    }

    private static <N> boolean within(List<Item<N>> items, Item<N> it, int ancestor, int levels) {
        for (int i = 0; it != null && i <= levels; i++, it = it.parent < 0 ? null : items.get(it.parent)) {
            if (it.parent == ancestor) return true;
        }
        return false;
    }

    /**
     * Pasted-content cards inside the composer: above the bottom of the field and carrying
     * their own Remove/«Удалить» control (the one nearest the card's top-right corner, so a
     * photo preview's Delete next to it is never taken). History cards have no such control.
     */
    static <N> List<Card<N>> composerCards(Tree<N> tree, N root) {
        List<Item<N>> items = flatten(tree, root);
        if (items.isEmpty()) return Collections.emptyList();
        Item<N> field = editor(tree, items);
        int[] screen = items.get(0).b;
        int pad = Math.max(24, (screen[2] - screen[0]) / 20);
        List<Card<N>> cards = new ArrayList<>();
        List<N> seen = new ArrayList<>();
        for (Item<N> label : items) {
            if (!pastedItem(tree, label)) continue;
            Item<N> card = clickTarget(tree, items, label, 2);
            if (card == null) card = label.parent < 0 ? label : items.get(label.parent);
            int[] a = card.b;
            if (field != null && (a[1] + a[3]) / 2 > field.b[3]) continue;
            if (seen.contains(card.node)) continue;
            // The card's own control sits in the same group, at most three levels up.
            int group = card.parent;
            for (int i = 0; i < 2 && group >= 0 && items.get(group).parent >= 0; i++) group = items.get(group).parent;
            Item<N> best = null;
            long bestScore = Long.MAX_VALUE;
            for (Item<N> r : items) {
                if (!r.visible || !isRemove(r.label) || group < 0 || !within(items, r, group, 4)) continue;
                Item<N> target = clickTarget(tree, items, r, 2);
                if (target == null || !tree.enabled(target.node)) continue;
                int cx = (r.b[0] + r.b[2]) / 2, cy = (r.b[1] + r.b[3]) / 2;
                if (cx < a[0] - pad || cx > a[2] + pad || cy < a[1] - pad || cy > a[3] + pad) continue;
                long dx = cx - a[2], dy = cy - a[1], score = dx * dx + dy * dy;
                if (score < bestScore) { bestScore = score; best = target; }
            }
            if (best == null) continue;
            seen.add(card.node);
            cards.add(new Card<>(card.node, best.node));
        }
        return cards;
    }

    /**
     * Looser composer test for the final check: a pasted label above the field's bottom that is
     * not inside the conversation scroll (a vertical scroll container over a quarter screen tall).
     */
    static <N> boolean cardBelowConversation(Tree<N> tree, N root) {
        List<Item<N>> items = flatten(tree, root);
        Item<N> field = editor(tree, items);
        if (field == null) return false;
        int screenH = items.get(0).b[3] - items.get(0).b[1];
        for (Item<N> label : items) {
            if (!pastedItem(tree, label) || (label.b[1] + label.b[3]) / 2 > field.b[3]) continue;
            boolean history = false;
            for (Item<N> up = label.parent < 0 ? null : items.get(label.parent); up != null;
                 up = up.parent < 0 ? null : items.get(up.parent)) {
                if (tree.scrollable(up.node) && up.b[3] - up.b[1] > screenH / 4) { history = true; break; }
            }
            if (!history) return true;
        }
        return false;
    }

    /** An enabled «Отправить»/Send control. */
    static <N> boolean sendEnabled(Tree<N> tree, N root) {
        List<Item<N>> items = flatten(tree, root);
        for (Item<N> it : items) {
            if (!it.visible || !isSend(it.label)) continue;
            Item<N> target = clickTarget(tree, items, it, 2);
            if (target != null && tree.enabled(target.node) && tree.enabled(it.node)) return true;
        }
        return false;
    }
}
