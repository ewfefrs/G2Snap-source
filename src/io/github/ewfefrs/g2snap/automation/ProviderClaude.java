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
import java.util.ArrayList;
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
    private static long lastDismissAt;
    static final long DISMISS_GAP_MS = 1500;
    private ProviderClaude() {}

    static {
        // Copy step: Claude sent to the background (e.g. by a stray tap) is brought back once.
        ProviderAnswer.foreground = new ProviderAnswer.Foreground() {
            @Override public String bringBack(Runner r, String pkg) { return bringToFront(r, pkg); }
        };
    }

    /** Brings the provider's existing task forward (the current chat stays), like FixRecovery's relaunch. */
    static String bringToFront(Runner r, String pkg) {
        SnapService svc = FixVision.field(r, "svc");
        if (svc == null || pkg == null) return "не могу вернуть " + ProviderPolicy.displayName(pkg);
        try {
            android.content.Intent i = svc.getPackageManager().getLaunchIntentForPackage(pkg);
            if (i == null) return ProviderPolicy.displayName(pkg) + " не установлен";
            i.setFlags((i.getFlags() & ~(android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK
                    | android.content.Intent.FLAG_ACTIVITY_CLEAR_TOP | android.content.Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED))
                    | android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
            svc.startActivity(i);
            return "возвращаю " + ProviderPolicy.displayName(pkg) + " на передний план, чат сохраняется";
        } catch (Throwable t) {
            Log.w(TAG, "bring back", t);
            return "не удалось вернуть " + ProviderPolicy.displayName(pkg);
        }
    }

    /** FixRecovery: a Code-mode failure is final (relaunching shows the same Code session). */
    public static boolean isCodeMode(String message) { return ClaudeScreen.isCodeModeMessage(message); }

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
            popups(live, s);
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
     * Claude pop-ups during a job (ClaudePopups): a banner/dialog with its own «Закрыть»/«Не сейчас»
     * is closed (at most once per 1.5 s); a reached limit is recorded for this job, and the next
     * observation (monitor, copy, prompt, every later step) fails with its message, no retries.
     */
    static void popups(final LiveSnapshot live, UiSnapshot s) {
        if (s == null || s.getWindows().isEmpty()
                || !ProviderPolicy.CLAUDE.equals(((UiWindow) s.getWindows().get(0)).getPackageName())) return;
        if (!(JobBus.INSTANCE.getState().getValue() instanceof JobState.Running)) return;
        WeakReference<Runner> ref = FixGuards.currentRef();
        Runner r = ref == null ? null : ref.get();
        if (r == null) return;
        act(r, ClaudePopups.scan(ProviderSignals.popupNodes(s, ProviderPolicy.CLAUDE)), new Click() {
            @Override public boolean click(ClaudePopups.Node n) {
                AccessibilityNodeInfo info = live.info((UiNode) n.ref);
                return info != null && info.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            }
        });
    }

    interface Click { boolean click(ClaudePopups.Node n); }

    static final int NOTHING = 0, DISMISSED = 1, LIMIT = 2;

    /** Applies one scan: closes a dismissable pop-up (rate-limited) or records a reached limit. */
    static int act(final Runner r, ClaudePopups.Scan scan, Click click) {
        if (scan.kind == ClaudePopups.Kind.LIMIT_REACHED) {
            if (ClaudePopups.markLimit(r, scan.message)) {
                final String line = "Claude: " + scan.message + " — останавливаю задание без повторов и без повторной отправки";
                Log.i(TAG, line);
                MAIN.post(() -> FixVision.log(r, line));
            }
            return LIMIT;
        }
        if (scan.kind != ClaudePopups.Kind.DISMISSABLE || scan.dismiss == null) return NOTHING;
        long now = SystemClock.elapsedRealtime();
        synchronized (ProviderClaude.class) {
            if (now - lastDismissAt < DISMISS_GAP_MS) return NOTHING;
            lastDismissAt = now;
        }
        if (!click.click(scan.dismiss)) return NOTHING;
        String what = scan.trigger == null ? "" : scan.trigger.label();
        if (what.length() > 60) what = what.substring(0, 60) + "…";
        final String line = "Claude показал «" + what + "» — нажимаю «" + scan.dismissText + "»";
        Log.i(TAG, line);
        MAIN.post(() -> FixVision.log(r, line));
        return DISMISSED;
    }

    /** A live AccessibilityNodeInfo tree in ClaudePopups' form (ref = the AccessibilityNodeInfo). */
    static List<ClaudePopups.Node> popupNodes(AccessibilityNodeInfo root) {
        List<ClaudePopups.Node> out = new ArrayList<>();
        if (root != null) walk(root, null, 0, out);
        return out;
    }

    private static void walk(AccessibilityNodeInfo n, ClaudePopups.Node parent, int depth, List<ClaudePopups.Node> out) {
        if (n == null || depth > 80 || out.size() >= 4000) return;
        int[] b = TREE.bounds(n);
        CharSequence text = TREE.text(n), desc = TREE.desc(n);
        ClaudePopups.Node c = new ClaudePopups.Node(n, text == null ? null : text.toString(), desc == null ? null : desc.toString(),
                b[0], b[1], b[2], b[3], TREE.visible(n), TREE.clickable(n), TREE.enabled(n), TREE.editable(n), TREE.scrollable(n));
        c.parent = parent;
        out.add(c);
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), c, depth + 1, out);
    }

    /**
     * The «Новый чат» step for Claude: first make sure a normal chat (ClaudeScreen.CHAT) is in front.
     * A Claude Code session (or any other screen) is left through the drawer («Открыть меню» ->
     * «Новый чат» / «Чаты»), tapping exact labels only and never anything about a session or Code;
     * after a drawer «Новый чат» the step is done. On a CHAT screen the original step runs (its
     * «Новая сессия» is gated on CHAT in ProviderUi). No CHAT within 8 s: the job fails with
     * ClaudeScreen.CODE_MODE and nothing is typed.
     */
    @SuppressWarnings("unchecked")
    public static Function1 newChatStep(Runner r, Function1 original) {
        String pkg = FixVision.field(original, "$pkg");
        if (!ProviderPolicy.CLAUDE.equals(pkg)) return original;
        return new Function1() {
            @Override public Object invoke(Object cont) {
                new ChatGate(r, original, (Continuation<Object>) cont).start();
                return IntrinsicsKt.getCOROUTINE_SUSPENDED();
            }
        };
    }

    private static final class ChatGate implements Runnable {
        private static final long LIMIT_MS = 8000, TAP_GAP_MS = 900, POLL_MS = 300;
        private final Runner r;
        private final Function1 original;
        private final Continuation<Object> cont;
        private final SnapService svc;
        private long started, tappedAt;
        private int drawerTaps, entryTaps;
        private boolean done, navigated, logged;

        ChatGate(Runner r, Function1 original, Continuation<Object> cont) {
            this.r = r; this.original = original; this.cont = cont;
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
                    finish(ResultKt.createFailure(new CancellationException("cancelled during Claude new chat")));
                    return;
                }
                if (svc == null) throw new Runner.StepFailed("Служба недоступна для открытия чата Claude");
                long now = SystemClock.elapsedRealtime();
                AccessibilityNodeInfo root = svc.getRootInActiveWindow();
                boolean claude = root != null && root.getPackageName() != null
                        && ProviderPolicy.CLAUDE.contentEquals(root.getPackageName());
                List<ClaudePopups.Node> nodes = claude ? popupNodes(root) : Collections.<ClaudePopups.Node>emptyList();
                if (claude) {
                    int popup = act(r, ClaudePopups.scan(nodes), new Click() {
                        @Override public boolean click(ClaudePopups.Node n) {
                            return ((AccessibilityNodeInfo) n.ref).performAction(AccessibilityNodeInfo.ACTION_CLICK);
                        }
                    });
                    String limit = ClaudePopups.limit(r);
                    if (popup == LIMIT || limit != null) throw new Runner.StepFailed(limit != null ? limit : ClaudePopups.LIMIT_PREFIX);
                    if (popup == DISMISSED) { MAIN.postDelayed(this, 400); return; }
                }
                ClaudeScreen.Kind kind = claude ? ClaudeScreen.kind(nodes) : ClaudeScreen.Kind.OTHER;
                if (kind == ClaudeScreen.Kind.CHAT) {
                    if (navigated) {
                        FixVision.log(r, "Открыт новый обычный чат Claude — продолжаю");
                        finish(Unit.INSTANCE);
                        return;
                    }
                    if (logged) FixVision.log(r, "Claude показывает обычный чат — открываю новый");
                    runOriginal();
                    return;
                }
                if (!logged) {
                    logged = true;
                    FixVision.log(r, kind == ClaudeScreen.Kind.CODE_SESSION
                            ? "Claude открыт в сессии Claude Code — туда не пишу, ищу обычный чат через меню"
                            : "Claude не показывает обычный чат — ищу его через меню");
                }
                if (now - started > LIMIT_MS) {
                    Log.i(TAG, "Claude chat gate: no CHAT after " + (now - started) + " ms, kind=" + kind);
                    throw new Runner.StepFailed(ClaudeScreen.CODE_MODE);
                }
                if (claude && now - tappedAt >= TAP_GAP_MS) {
                    ClaudeScreen.Entry entry = ClaudeScreen.chatEntry(nodes);
                    if (entry != null && entryTaps < 3) {
                        if (click(entry.target)) {
                            entryTaps++;
                            tappedAt = now;
                            if (entry.newChat) navigated = true;
                            FixVision.log(r, "Нажимаю «" + entry.label + "» в меню Claude");
                        }
                    } else if (entry == null && drawerTaps < 2) {
                        ClaudePopups.Node drawer = ClaudeScreen.drawerButton(nodes);
                        if (drawer != null && click(drawer)) {
                            drawerTaps++;
                            tappedAt = now;
                            FixVision.log(r, "Нажимаю «Открыть меню» в Claude");
                        }
                    }
                }
                MAIN.postDelayed(this, POLL_MS);
            } catch (Throwable t) {
                finish(ResultKt.createFailure(t));
            }
        }

        private static boolean click(ClaudePopups.Node target) {
            return ((AccessibilityNodeInfo) target.ref).performAction(AccessibilityNodeInfo.ACTION_CLICK);
        }

        private void runOriginal() {
            done = true;
            Object value;
            try {
                value = original.invoke(cont);
            } catch (Throwable t) {
                cont.resumeWith(ResultKt.createFailure(t));
                return;
            }
            if (value != IntrinsicsKt.getCOROUTINE_SUSPENDED()) cont.resumeWith(value);
        }

        private void finish(Object value) {
            if (done) return;
            done = true;
            cont.resumeWith(value);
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
                if (root != null && popup(root, now)) return;
                if (committedAt == 0) {
                    // Never touch a Claude Code session: no cleanup taps, no paste (checked on every poll).
                    ClaudeScreen.Kind kind = root == null ? ClaudeScreen.Kind.OTHER : ClaudeScreen.kind(popupNodes(root));
                    if (kind == ClaudeScreen.Kind.CODE_SESSION) {
                        FixVision.log(r, "Claude показывает сессию Claude Code — промпт не вставляю");
                        throw new Runner.StepFailed(ClaudeScreen.CODE_MODE);
                    }
                    if (kind != ClaudeScreen.Kind.CHAT) {
                        if (now - started > FOCUS_MS) throw new Runner.StepFailed(ClaudeScreen.CODE_MODE);
                        MAIN.postDelayed(this, 300);
                        return;
                    }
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
                    // Re-checked on the very tree the paste goes into.
                    if (root == null || ClaudeScreen.kind(popupNodes(root)) != ClaudeScreen.Kind.CHAT) {
                        MAIN.postDelayed(this, 300);
                        return;
                    }
                    pastedBefore = ClaudeComposer.composerCards(TREE, root).size();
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

        /**
         * A pop-up can cover the field: it is closed (true: poll again shortly). Claude's limit stops
         * the job before anything is pasted.
         */
        private boolean popup(AccessibilityNodeInfo root, long now) throws Runner.StepFailed {
            int popup = act(r, ClaudePopups.scan(popupNodes(root)), new Click() {
                @Override public boolean click(ClaudePopups.Node n) {
                    return ((AccessibilityNodeInfo) n.ref).performAction(AccessibilityNodeInfo.ACTION_CLICK);
                }
            });
            String limit = ClaudePopups.limit(r);
            if (popup == LIMIT || limit != null) throw new Runner.StepFailed(limit != null ? limit : ClaudePopups.LIMIT_PREFIX);
            if (popup != DISMISSED) return false;
            if (committedAt == 0) started = now;   // the focus wait restarts after the pop-up is gone
            MAIN.postDelayed(this, 400);
            return true;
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
