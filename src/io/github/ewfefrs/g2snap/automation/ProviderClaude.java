package io.github.ewfefrs.g2snap.automation;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.accessibility.AccessibilityNodeInfo;
import io.github.ewfefrs.g2snap.core.UiNode;
import io.github.ewfefrs.g2snap.core.UiSnapshot;
import io.github.ewfefrs.g2snap.core.UiWindow;
import java.lang.ref.WeakReference;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CancellationException;
import kotlin.ResultKt;
import kotlin.Unit;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlin.jvm.functions.Function1;
import kotlinx.coroutines.Job;

/**
 * Claude (com.anthropic.claude) answers Android Share with a "Куда отправить" sheet:
 * "Новый чат", an "always send to a new chat" switch and the recent chats. The engine
 * picks only "Новый чат" — never a recent chat, never the switch (a user setting).
 */
public final class ProviderClaude {
    static final String TAG = "G2SnapFix";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static long lastTapAt;
    private ProviderClaude() {}

    /** The "Новый чат" row of the destination sheet, or null when the sheet is not in front. */
    public static UiNode newChatOption(UiSnapshot s, String pkg) {
        if (!ProviderPolicy.CLAUDE.equals(pkg) || s.getWindows().isEmpty()
                || !pkg.equals(((UiWindow) s.getWindows().get(0)).getPackageName())) return null;
        boolean sheet = false;
        UiNode option = null;
        for (Object o : s.getNodes()) {
            UiNode n = (UiNode) o;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible()) continue;
            String t = label(n);
            if (t.equals("куда отправить") || t.equals("where to send") || t.equals("send to")
                    || t.startsWith("всегда отправлять в новый чат") || t.startsWith("always send to new chat")
                    || t.startsWith("always send to a new chat")) sheet = true;
            if ((t.equals("новый чат") || t.equals("new chat")) && !n.getEditable()) {
                UiNode target = n.clickTarget(3);
                if (target != null && target.getClickable() && target.getEnabled()) option = target;
            }
        }
        return sheet ? option : null;
    }

    /** Runs on every UI capture; taps "Новый чат" at most once per 1.5 s. */
    public static void onCapture(LiveSnapshot live) {
        try {
            UiSnapshot s = live.getSnap();
            UiNode option = newChatOption(s, ProviderPolicy.CLAUDE);
            if (option == null) return;
            long now = SystemClock.elapsedRealtime();
            if (now - lastTapAt < 1500) return;
            AccessibilityNodeInfo info = live.info(option);
            if (info == null || !info.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return;
            lastTapAt = now;
            Log.i(TAG, "Claude share sheet: new chat");
            WeakReference<Runner> ref = FixGuards.currentRef();
            final Runner r = ref == null ? null : ref.get();
            if (r != null) MAIN.post(() -> FixVision.log(r, "Claude спросил, куда отправить фото — выбираю «Новый чат»"));
        } catch (Throwable t) {
            Log.w(TAG, "claude sheet", t);
        }
    }

    /**
     * Claude turns a long committed/pasted text into a "Вставленное содержимое" (Pasted content)
     * card instead of field text, so the original prompt step never verified it and kept retrying
     * (IME, clipboard, menu paste: three duplicate cards). For Claude the prompt is committed once
     * and either that card or the text in the field confirms it; Claude reads the card as part of
     * the message. Other providers keep the original step.
     */
    @SuppressWarnings("unchecked")
    public static Function1 promptStep(Runner r, Function1 original) {
        String pkg = FixVision.field(original, "$pkg");
        String prompt = FixVision.field(original, "$prompt");
        if (!ProviderPolicy.CLAUDE.equals(pkg) || prompt == null || prompt.trim().isEmpty()) return original;
        return new Function1() {
            @Override public Object invoke(Object cont) {
                new PromptEntry(r, prompt.trim(), (Continuation<Object>) cont).start();
                return IntrinsicsKt.getCOROUTINE_SUSPENDED();
            }
        };
    }

    /** AccessibilityNodeInfo seen through ClaudeComposer's Android-free tree view. */
    static final ClaudeComposer.Tree<AccessibilityNodeInfo> TREE = new ClaudeComposer.Tree<AccessibilityNodeInfo>() {
        @Override public int childCount(AccessibilityNodeInfo n) { return n.getChildCount(); }
        @Override public AccessibilityNodeInfo child(AccessibilityNodeInfo n, int i) { return n.getChild(i); }
        @Override public CharSequence text(AccessibilityNodeInfo n) { return n.isShowingHintText() ? null : n.getText(); }
        @Override public CharSequence desc(AccessibilityNodeInfo n) { return n.getContentDescription(); }
        @Override public int[] bounds(AccessibilityNodeInfo n) {
            android.graphics.Rect r = new android.graphics.Rect();
            n.getBoundsInScreen(r);
            return new int[]{r.left, r.top, r.right, r.bottom};
        }
        @Override public boolean visible(AccessibilityNodeInfo n) { return n.isVisibleToUser(); }
        @Override public boolean clickable(AccessibilityNodeInfo n) { return n.isClickable(); }
        @Override public boolean enabled(AccessibilityNodeInfo n) { return n.isEnabled(); }
        @Override public boolean editable(AccessibilityNodeInfo n) { return n.isEditable(); }
        @Override public boolean scrollable(AccessibilityNodeInfo n) { return n.isScrollable(); }
    };

    /**
     * One prompt into one clean composer: a pasted card left by an earlier attempt is removed
     * first (at most 2 s, else the step fails instead of sending stale content), then the prompt
     * is committed exactly once and confirmed by a composer card or the text in the field.
     */
    private static final class PromptEntry implements Runnable {
        private static final long FOCUS_MS = 2500, CONFIRM_MS = 6000, CLEAN_MS = 2000, REMOVE_GAP_MS = 500, POLL_MS = 200;
        private final Runner r;
        private final String prompt;
        private final Continuation<Object> cont;
        private final SnapService svc;
        private long started;
        private long committedAt;
        private long cleanStarted, removeTappedAt;
        private int pastedBefore;
        private boolean done;

        PromptEntry(Runner r, String prompt, Continuation<Object> cont) {
            this.r = r; this.prompt = prompt; this.cont = cont;
            this.svc = FixVision.field(r, "svc");
        }

        void start() {
            started = SystemClock.elapsedRealtime();
            MAIN.post(this);
        }

        @Override public void run() {
            if (done) return;
            try {
                Job job = (Job) cont.getContext().get(Job.Key);
                if (job != null && !job.isActive()) {
                    finish(ResultKt.createFailure(new CancellationException("cancelled during Claude prompt")));
                    return;
                }
                if (svc == null) throw new Runner.StepFailed("Служба недоступна для ввода промпта в Claude");
                AccessibilityNodeInfo root = claudeRoot();
                long now = SystemClock.elapsedRealtime();
                if (committedAt == 0) {
                    if (root != null && fieldHasPrompt(root)) { ok("Промпт уже в поле Claude"); return; }
                    List<ClaudeComposer.Card<AccessibilityNodeInfo>> stale = root == null
                            ? Collections.<ClaudeComposer.Card<AccessibilityNodeInfo>>emptyList()
                            : ClaudeComposer.composerCards(TREE, root);
                    if (!stale.isEmpty()) { clean(stale, now); return; }
                    if (cleanStarted != 0) {
                        FixVision.log(r, "Поле Claude очищено от старой карточки — вставляю промпт");
                        cleanStarted = 0;
                        started = now;   // the focus wait starts after the cleanup
                    }
                    android.accessibilityservice.InputMethod ime = svc.getInputMethod();
                    android.accessibilityservice.InputMethod.AccessibilityInputConnection c =
                            ime == null || !ime.getCurrentInputStarted() ? null : ime.getCurrentInputConnection();
                    if (c == null) {
                        // The service keyboard attaches when Claude's field has input focus.
                        AccessibilityNodeInfo field = root == null ? null : editor(root);
                        if (field != null) field.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                        if (now - started > FOCUS_MS) throw new Runner.StepFailed(
                                "Не удалось открыть поле ввода Claude для промпта. Откройте новый чат Claude и повторите.");
                        MAIN.postDelayed(this, 300);
                        return;
                    }
                    pastedBefore = root == null ? 0 : ClaudeComposer.composerCards(TREE, root).size();
                    c.performContextMenuAction(android.R.id.selectAll);
                    c.commitText(prompt, 1, null);
                    committedAt = now;
                    MAIN.postDelayed(this, POLL_MS);
                    return;
                }
                if (root != null && ClaudeComposer.composerCards(TREE, root).size() > pastedBefore) {
                    ok("Промпт добавлен в Claude как «Вставленное содержимое» (длинный текст Claude прикрепляет файлом)");
                    return;
                }
                if (root != null && fieldHasPrompt(root)) { ok("Промпт в поле Claude"); return; }
                if (now - committedAt > CONFIRM_MS) {
                    if (root != null && ClaudeComposer.cardBelowConversation(TREE, root)
                            && ClaudeComposer.sendEnabled(TREE, root)) {
                        ok("Claude показывает карточку «Вставленное содержимое» в поле и активную «Отправить» — считаю промпт вставленным");
                        return;
                    }
                    throw new Runner.StepFailed(
                            "Claude не принял промпт: нет ни текста в поле, ни карточки «Вставленное содержимое». Повторно не вставляю, чтобы не было дублей.");
                }
                MAIN.postDelayed(this, POLL_MS);
            } catch (Throwable t) {
                finish(ResultKt.createFailure(t));
            }
        }

        /** Taps one card's «Удалить» every REMOVE_GAP_MS until the composer has no pasted card. */
        private void clean(List<ClaudeComposer.Card<AccessibilityNodeInfo>> stale, long now) throws Runner.StepFailed {
            if (cleanStarted == 0) {
                cleanStarted = now;
                FixVision.log(r, "В поле Claude осталась карточка «Вставленное содержимое» от прошлой попытки ("
                        + stale.size() + ") — удаляю, чтобы не отправить лишнее");
            }
            if (now - cleanStarted > CLEAN_MS) throw new Runner.StepFailed(
                    "Не удалось убрать старую карточку «Вставленное содержимое» из поля Claude — не вставляю поверх. Удалите её вручную и повторите.");
            if (now - removeTappedAt >= REMOVE_GAP_MS) {
                stale.get(0).remove.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                removeTappedAt = now;
            }
            MAIN.postDelayed(this, POLL_MS);
        }

        private void ok(String line) {
            FixVision.log(r, line);
            finish(Unit.INSTANCE);
        }

        private void finish(Object value) {
            if (done) return;
            done = true;
            cont.resumeWith(value);
        }

        private AccessibilityNodeInfo claudeRoot() {
            AccessibilityNodeInfo root = svc.getRootInActiveWindow();
            return root != null && root.getPackageName() != null
                    && ProviderPolicy.CLAUDE.contentEquals(root.getPackageName()) ? root : null;
        }

        private boolean fieldHasPrompt(AccessibilityNodeInfo root) {
            AccessibilityNodeInfo field = editor(root);
            CharSequence t = field == null ? null : field.getText();
            if (t == null || field.isShowingHintText()) return false;
            String head = ClaudeComposer.norm(prompt.substring(0, Math.min(20, prompt.length())));
            return ClaudeComposer.norm(t).contains(head);
        }

        /** The first editable node (Claude's message field). */
        private static AccessibilityNodeInfo editor(AccessibilityNodeInfo node) {
            if (node == null) return null;
            if (node.isEditable()) return node;
            for (int i = 0; i < node.getChildCount(); i++) {
                AccessibilityNodeInfo hit = editor(node.getChild(i));
                if (hit != null) return hit;
            }
            return null;
        }
    }

    static boolean isPasted(CharSequence s) {
        return ClaudeComposer.isPasted(s);
    }

    private static String label(UiNode n) {
        String d = n.getDesc();
        String t = d == null || d.trim().isEmpty() ? n.getText() : d;
        return t == null ? "" : t.trim().toLowerCase(Locale.ROOT).replace('ё', 'е');
    }
}
