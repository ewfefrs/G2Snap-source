package io.github.ewfefrs.g2snap.automation;

import io.github.ewfefrs.g2snap.core.*;
import java.util.Locale;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Set;

/** Read-only observations: no coordinate guesses, clicks or app launches. */
public final class ProviderSignals {
    public boolean visible, foreground, generating, thinking, composerOccupied, explicitError, sendAvailable, completedCopy;
    public int copies;
    public String digest;
    /** Claude pop-up on screen; limitMessage is set only when Claude's limit is reached. */
    public ClaudePopups.Kind popup = ClaudePopups.Kind.NONE;
    public String limitMessage;

    public static ProviderSignals read(UiSnapshot s, String pkg, String signature) {
        ProviderSignals result = new ProviderSignals();
        result.foreground = !s.getWindows().isEmpty()
                && pkg.equals(((UiWindow) s.getWindows().get(0)).getPackageName());
        StringBuilder text = new StringBuilder();
        boolean errorText = false, retry = false;
        int errorBottom = -1, lastTextTop = -1, lastCopyTop = -1;
        List<UiNode> feedback = feedbackCards(s, pkg);
        // Claude banners/dialogs (notification promo, limit warning…) are chrome, not answer text.
        Set<Object> popupNodes = Collections.newSetFromMap(new IdentityHashMap<Object, Boolean>());
        if (ProviderPolicy.CLAUDE.equals(pkg)) {
            ClaudePopups.Scan popups = ClaudePopups.scan(popupNodes(s, pkg));
            result.popup = popups.kind;
            result.limitMessage = popups.message;
            for (ClaudePopups.Node m : popups.members) popupNodes.add(m.ref);
        }
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible()
                    || n.getBounds().getBottom() <= 0 || n.getBounds().getTop() >= s.getScreenHeight()) continue;
            result.visible = true;
            boolean feedbackNode = false;
            for (UiNode card : feedback) if (inside(n, card)) { feedbackNode = true; break; }
            if (feedbackNode || popupNodes.contains(n)) continue;
            String label = label(n);
            if (n.getEnabled() && n.clickTarget(3).getClickable()
                    && oneOf(label, "send", "send prompt", "send message", "submit", "отправить", "отправить сообщение", "отправить запрос")) {
                result.sendAvailable = true;
            }
            // Claude exposes the field hint ("Зажмите и говорите") as a child of the field.
            if (!n.getEditable() && insideEditable(n)) continue;
            if (n.getEditable()) {
                String value = clean(n.getText());
                // Accessibility sometimes repeats the empty field's hint as text.
                if (!value.isEmpty() && !value.equals(clean(n.getHint())) && !emptyHint(value)) result.composerOccupied = true;
                continue;
            }
            boolean stop = oneOf(label, "stop", "stop generating", "stop responding", "остановить", "остановить генерацию", "остановить ответ", "停止生成", "停止");
            boolean reasoning = !n.clickTarget(3).getClickable() && (oneOf(label, "thinking", "thinking…", "thinking...", "думаю", "думаю…", "думаю...", "размышляю", "размышляю…", "размышляю...", "正在思考")
                    || label.startsWith("thinking for ") || label.startsWith("думаю уже ") || label.startsWith("размышляю уже "));
            boolean progress = "android.widget.ProgressBar".equals(n.getClassName());
            result.generating |= stop || progress;
            result.thinking |= reasoning;
            boolean copy = oneOf(label, "copy", "copy response", "copy message", "copy text", "копировать", "скопировать", "копировать текст", "копировать ответ", "скопировать ответ", "копировать сообщение", "скопировать сообщение", "复制", "复制回答");
            // Claude's permanent footer disclaimer below the latest answer is chrome, not content.
            if (disclaimer(label)) continue;
            if (copy) { result.copies++; lastCopyTop = Math.max(lastCopyTop, n.getBounds().getTop()); }
            boolean retryLabel = oneOf(label, "retry", "try again", "повторить", "попробовать снова", "повторить попытку", "重试");
            retry |= retryLabel;
            boolean error = label.length() < 240 && (label.startsWith("something went wrong") || label.startsWith("an error occurred")
                    || label.startsWith("network error") || label.startsWith("server is busy") || label.startsWith("the server is busy")
                    || label.startsWith("не удалось получить ответ") || label.startsWith("произошла ошибка")
                    || label.startsWith("ошибка сети") || label.startsWith("сервер занят"));
            if (error) { errorText = true; errorBottom = Math.max(errorBottom, n.getBounds().getBottom()); }
            // Control animations and Copy/Stop transitions are not answer content.
            if (!stop && !reasoning && !progress && !copy && !retryLabel && !n.clickTarget(3).getClickable()
                    && !label.isEmpty() && !emptyHint(label)) {
                text.append(label).append('\n');
                if (!error) lastTextTop = Math.max(lastTextTop, n.getBounds().getTop());
            }
        }
        // A historical error above a newer message must not abort that message.
        result.explicitError = errorText && retry && !result.generating && !result.thinking
                && lastTextTop <= errorBottom && lastCopyTop <= errorBottom;
        result.completedCopy = result.copies > 0 && lastTextTop >= 0 && lastCopyTop >= lastTextTop;
        result.digest = text.toString();
        return result;
    }
    /** A separate ChatGPT Yes/No survey is chrome, not unfinished answer text.
     * Bare matching prose stays content: require the small shared card, both real
     * actionable controls and no Copy inside that card. Never answer/dismiss it.
     */
    private static List<UiNode> feedbackCards(UiSnapshot s, String pkg) {
        List<UiNode> cards = new ArrayList<>();
        if (!ProviderPolicy.CHATGPT.equals(pkg)) return cards;
        for (Object item : s.getNodes()) {
            UiNode question = (UiNode) item;
            if (!pkg.equals(question.getPackageName()) || !question.getVisible()
                    || !oneOf(label(question).replaceAll("\\s+", " "),
                    "нравится стиль общения ассистента?", "как вам разговор? пригодился?")) continue;
            UiNode card = question.getParent();
            for (int depth = 0; card != null && depth < 4; depth++, card = card.getParent()) {
                int height = card.getBounds().getBottom() - card.getBounds().getTop();
                if (!card.getVisible() || card.getScrollable() || height <= 0 || height > s.getScreenHeight() / 4) continue;
                boolean yes = false, no = false, copy = false;
                for (Object candidate : s.getNodes()) {
                    UiNode n = (UiNode) candidate;
                    if (!pkg.equals(n.getPackageName()) || !n.getVisible() || !inside(n, card)) continue;
                    String text = label(n);
                    copy |= oneOf(text, "copy", "copy response", "copy text", "копировать", "скопировать", "копировать ответ", "скопировать ответ");
                    if (n.getEnabled() && n.clickTarget(6).getClickable()) {
                        yes |= oneOf(text, "да", "yes");
                        no |= oneOf(text, "нет", "no");
                    }
                }
                if (yes && no && !copy) { cards.add(card); break; }
            }
        }
        return cards;
    }
    /** The on-screen nodes of {@code pkg} in ClaudePopups' Android-free form (ref = the UiNode). */
    static List<ClaudePopups.Node> popupNodes(UiSnapshot s, String pkg) {
        List<ClaudePopups.Node> out = new ArrayList<>();
        IdentityHashMap<UiNode, ClaudePopups.Node> map = new IdentityHashMap<>();
        List<UiNode> sources = new ArrayList<>();
        for (Object item : s.getNodes()) {
            UiNode n = (UiNode) item;
            if (!pkg.equals(n.getPackageName())) continue;
            Bounds b = n.getBounds();
            ClaudePopups.Node c = new ClaudePopups.Node(n, n.getText(), n.getDesc(), b.getLeft(), b.getTop(), b.getRight(), b.getBottom(),
                    n.getVisible() && b.getBottom() > 0 && b.getTop() < s.getScreenHeight(),
                    n.getClickable(), n.getEnabled(), n.getEditable(), n.getScrollable());
            map.put(n, c);
            sources.add(n);
            out.add(c);
        }
        for (UiNode n : sources) {
            UiNode p = n.getParent();
            if (p != null) map.get(n).parent = map.get(p);
        }
        return out;
    }
    private static boolean insideEditable(UiNode n) {
        UiNode p = n.getParent();
        for (int i = 0; p != null && i < 4; i++, p = p.getParent()) if (p.getEditable()) return true;
        return false;
    }
    static boolean disclaimer(String label) {
        return label.startsWith("claude — это ии") || label.startsWith("claude - это ии")
                || label.startsWith("claude is ai") || label.startsWith("claude can make mistakes");
    }
    private static boolean inside(UiNode node, UiNode card) {
        for (int i = 0; node != null && i < 10; i++, node = node.getParent()) if (node == card) return true;
        return false;
    }
    public static AnswerWatcher.Sample sample(UiSnapshot s, String pkg) {
        ProviderSignals v = read(s, pkg, "");
        return new AnswerWatcher.Sample(v.digest, v.generating || v.thinking, v.copies, v.explicitError);
    }
    static String label(UiNode n) {
        String desc = clean(n.getDesc());
        return desc.isEmpty() ? clean(n.getText()) : desc;
    }
    private static String clean(String s) { return s == null ? "" : s.trim().toLowerCase(Locale.ROOT); }
    private static boolean emptyHint(String s) {
        return oneOf(s, "message", "message chatgpt", "reply to chatgpt", "ask chatgpt", "ask anything", "ask deepseek", "сообщение", "сообщение chatgpt", "ответить chatgpt", "спросить chatgpt", "спросите что угодно", "спросить deepseek", "добавить",
                "зажмите и говорите", "пишите или зажмите и говорите", "общайтесь с claude…", "общайтесь с claude...",
                "ответьте или зажмите, чтобы говорить", "reply to claude…", "reply to claude...", "talk with claude…", "chat with claude");
    }
    private static boolean oneOf(String value, String... options) {
        for (String option : options) if (option.equals(value)) return true;
        return false;
    }
}
