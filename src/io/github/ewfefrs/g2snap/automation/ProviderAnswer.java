package io.github.ewfefrs.g2snap.automation;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import android.graphics.Path;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CancellationException;
import io.github.ewfefrs.g2snap.core.AnswerExtractor;
import io.github.ewfefrs.g2snap.core.UiNode;
import io.github.ewfefrs.g2snap.core.UiSnapshot;
import kotlin.ResultKt;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlinx.coroutines.Job;
import kotlinx.coroutines.JobKt;

/** Reach a verified end of the conversation before copying the full provider response. */
public final class ProviderAnswer implements Continuation<Object> {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final int CAPTURE = 1, MOVE = 2, COPY = 3, WAIT = 4;
    private final Runner runner;
    private final String pkg, signature;
    private final Continuation<Object> outer;
    private final Job operationJob;
    private final CoroutineContext context;
    private final Runnable timeoutTask = this::expire;
    private long deadline;
    private final Actor actor;
    private String verifiedFooterDigest;
    private long started = SystemClock.elapsedRealtime();
    private int operation, moves, stable, failedJumps, unchangedScrolls;
    private String previous = "";
    private boolean jumped, pendingJump, reachedEnd, afterScroll, finished;
    private boolean useGesture, pendingGesture, afterGesture, afterJump;
    private int unchangedGestures;
    private boolean previousLatestCopy;
    private boolean broughtBack, skippedUnsafe;

    /** Brings a backgrounded provider's task forward; set by ProviderClaude on the phone, by tests on the JVM. */
    public interface Foreground { String bringBack(Runner r, String pkg); }
    public static volatile Foreground foreground;
    private ProviderAnswer(Runner r, String p, String t, UiSnapshot ready, Continuation<Object> c) {
        runner = r; pkg = p; signature = t; outer = c;
        operationJob = JobKt.Job((Job) outer.getContext().get(Job.Key));
        context = outer.getContext().plus(operationJob);
        armDeadline();
        actor = FixVision.field(r, "act");
        ProviderSignals state = ready == null ? null : ProviderSignals.read(ready, p, t);
        verifiedFooterDigest = state != null && state.completedCopy ? state.digest : "";
    }

    @SuppressWarnings("unchecked")
    public static Object copy(Runner r, String p, String t, UiSnapshot s, Continuation c) {
        // A Kotlin continuation resumes with null arguments; go straight to its original state machine.
        if (!strict(p)) return r.copyAnswerOriginal(p, t, s, c);
        ProviderAnswer job = new ProviderAnswer(r, p, t, s, c);
        FixVision.log(r, "Проверяю конец ответа и кнопку копирования полного текста");
        MAIN.post(job::capture);
        return IntrinsicsKt.getCOROUTINE_SUSPENDED();
    }
    public static String complete(AnswerExtractor e, UiSnapshot s, String p, String t) {
        return strict(p) ? null : e.complete(s, p, t);
    }
    public static String extract(AnswerExtractor e, UiSnapshot s, String p, String t) {
        // A visible fragment (or a paragraph of the prompt) must never be accepted as a full answer.
        return strict(p) ? null : e.extract(s, p, t);
    }
    private static boolean strict(String p) {
        // Claude too: its screen-text fallback copied only the visible fragment plus
        // the pasted-prompt card titles (S23 Ultra, 16.11.2026).
        return ProviderPolicy.CHATGPT.equals(p) || ProviderPolicy.isDeepSeek(p) || ProviderPolicy.CLAUDE.equals(p);
    }
    @Override public CoroutineContext getContext() { return context; }
    private boolean active() {
        if (finished) return false;
        Job job = (Job) getContext().get(Job.Key);
        if (job != null && !job.isActive()) {
            finish(ResultKt.createFailure(new CancellationException("cancelled during answer copy")));
            return false;
        }
        if (SystemClock.elapsedRealtime() >= deadline) {
            expire();
            return false;
        }
        return true;
    }
    private void armDeadline() {
        deadline = SystemClock.elapsedRealtime() + 25000L;
        MAIN.removeCallbacks(timeoutTask);
        MAIN.postDelayed(timeoutTask, 25000L);
    }
    private void expire() {
        finish(ResultKt.createFailure(new Runner.StepFailed(
                "Не удалось подтвердить копирование полного ответа за 25 секунд. Чат сохранён; откройте конец ответа и повторите передачу.")));
    }
    private void capture() {
        if (!active()) return;
        operation = CAPTURE;
        try { accept(Runner.access$capture(runner, this)); }
        catch (Throwable t) { finish(ResultKt.createFailure(t)); }
    }
    private void finish(Object value) {
        if (finished) return;
        finished = true;
        MAIN.removeCallbacks(timeoutTask);
        operationJob.cancel(null);
        outer.resumeWith(value);
    }
    private void accept(Object value) {
        if (value != IntrinsicsKt.getCOROUTINE_SUSPENDED()) resumeWith(value);
    }
    @Override public void resumeWith(Object value) {
        try {
            ResultKt.throwOnFailure(value);
            if (!active()) return;
            if (operation == COPY) { finish(value); return; }
            if (operation == WAIT) {
                // Thinking time belongs to the monitor, not to the navigation deadline.
                started = SystemClock.elapsedRealtime();
                armDeadline();
                moves = stable = failedJumps = unchangedScrolls = 0;
                previous = "";
                jumped = reachedEnd = pendingJump = afterScroll = false;
                useGesture = pendingGesture = afterGesture = afterJump = false;
                unchangedGestures = 0;
                previousLatestCopy = false;
                ProviderSignals ready = value instanceof UiSnapshot
                        ? ProviderSignals.read((UiSnapshot) value, pkg, signature) : null;
                verifiedFooterDigest = ready != null && ready.completedCopy ? ready.digest : "";
                MAIN.post(this::capture);
                return;
            }
            if (operation == MOVE) {
                if (pendingJump) {
                    if (Boolean.TRUE.equals(value)) jumped = true;
                    else failedJumps++;
                    afterJump = Boolean.TRUE.equals(value);
                } else {
                    // A refused action is not proof that the conversation is at its end.
                    // Try a gesture inside that same conversation and compare its result.
                    if (!Boolean.TRUE.equals(value)) useGesture = true;
                    afterGesture = pendingGesture && Boolean.TRUE.equals(value);
                    afterScroll = true;
                }
                MAIN.postDelayed(this::capture, 300);
                return;
            }
            examine((LiveSnapshot) value);
        } catch (Throwable t) { finish(ResultKt.createFailure(t)); }
    }
    private boolean claude() { return ProviderPolicy.CLAUDE.equals(pkg); }
    /** A control whose own label or tap target is (or overlaps) Claude's disclaimer line. */
    private static boolean unsafe(UiNode n, List<int[]> areas) {
        UiNode t = n.clickTarget(3);
        if (ClaudeScreen.disclaimer(label(n)) || ClaudeScreen.disclaimer(label(t))) return true;
        return ClaudeScreen.overlapsDisclaimer(areas, t.getBounds().getLeft(), t.getBounds().getTop(),
                t.getBounds().getRight(), t.getBounds().getBottom());
    }
    /** ACTION_CLICK on the jump control's own clickable node, re-read from the live tree; never a tap. */
    private static Boolean clickByAction(LiveSnapshot live, UiNode jump) {
        UiNode t = jump.clickTarget(3);
        if (!t.getClickable()) return Boolean.FALSE;
        AccessibilityNodeInfo info = live.info(t);
        return info != null && info.performAction(AccessibilityNodeInfo.ACTION_CLICK);
    }
    private static String label(UiNode n) {
        return ((n.getDesc() == null ? "" : n.getDesc()) + " " + (n.getText() == null ? "" : n.getText()))
                .trim().toLowerCase(Locale.ROOT);
    }
    private static boolean named(UiNode n, String... names) {
        String desc = n.getDesc() == null ? "" : n.getDesc().trim().toLowerCase(Locale.ROOT);
        String text = n.getText() == null ? "" : n.getText().trim().toLowerCase(Locale.ROOT);
        for (String name : names) if (name.equals(desc) || name.equals(text)) return true;
        return false;
    }
    private boolean waitIfNecessary(UiSnapshot s) throws Runner.StepFailed {
        ProviderSignals state = ProviderSignals.read(s, pkg, signature);
        String limit = ProviderMonitor.limitReached(runner, state);
        if (limit != null) throw new Runner.StepFailed(limit);
        // A stray tap (the «Claude — это ИИ…» line opens an info page) or anything else sent Claude to the
        // background in the middle of the copy: bring it back once, the wait below continues.
        if (claude() && !state.foreground && !broughtBack) {
            broughtBack = true;
            Foreground f = foreground;
            String what = f == null ? "не могу вернуть Claude" : f.bringBack(runner, pkg);
            FixVision.log(runner, "Claude ушёл в фон во время копирования — " + what);
        }
        if (state.foreground && state.visible && !state.generating && !state.thinking
                && !state.composerOccupied && !state.explicitError) return false;
        FixVision.log(runner, "Ответ пока не готов к копированию — снова проверяю состояние приложения");
        operation = WAIT;
        // The monitor owns its generation deadline. Do not spend the navigation
        // budget while the provider is still thinking or temporarily backgrounded.
        deadline = Long.MAX_VALUE;
        MAIN.removeCallbacks(timeoutTask);
        accept(ProviderMonitor.waitForAnswer(runner, pkg, null, null, this));
        return true;
    }
    private void examine(LiveSnapshot live) throws Runner.StepFailed {
        UiSnapshot s = live.getSnap();
        if (waitIfNecessary(s)) return;
        if (moves == 0 && previous.isEmpty()) Runner.access$dump(runner, s, "copy-start");
        UiNode jump = null, copy = null, scroll = null;
        long scrollArea = 0;
        StringBuilder fingerprint = new StringBuilder();
        for (Object obj : s.getNodes()) {
            UiNode n = (UiNode) obj;
            if (!pkg.equals(n.getPackageName()) || !n.getVisible() || n.getEditable()) continue;
            if (n.getBounds().getBottom() <= 0 || n.getBounds().getTop() >= s.getScreenHeight()) continue;
            String label = label(n);
            if (named(n, "прокрутить до конца", "перейти к последнему сообщению", "прокрутить вниз", "перейти вниз",
                    "scroll to bottom", "scroll to end", "jump to bottom", "scroll down", "go to bottom")) jump = n;
            if (named(n, "скопировать", "копировать", "копировать текст", "копировать сообщение", "скопировать сообщение",
                    "copy", "copy response", "copy text", "copy message", "复制", "复制回答")
                    && (copy == null || n.getBounds().getBottom() >= copy.getBounds().getBottom())) copy = n;
            int height = Math.min(s.getScreenHeight(), n.getBounds().getBottom()) - Math.max(0, n.getBounds().getTop());
            long area = (long) height * (n.getBounds().getRight() - n.getBounds().getLeft());
            // Use the largest actual scrollable conversation container. Short horizontal
            // toolbars and editable text areas must never receive a scroll action.
            if (n.getScrollable() && height >= s.getScreenHeight() / 4 && area > scrollArea) {
                scroll = n;
                scrollArea = area;
            }
            if (!label.isEmpty()) fingerprint.append(label).append('@').append(n.getBounds().getTop()).append(';');
        }
        // Claude: its footer «Claude — это ИИ, который может ошибаться.» is clickable and opens an info page
        // (live test 27.11.2026: Claude went to the background mid-copy). Nothing overlapping it is used.
        List<int[]> unsafe = claude() ? ClaudeScreen.disclaimerAreas(ProviderSignals.popupNodes(s, pkg))
                : Collections.<int[]>emptyList();
        if (jump != null && claude() && unsafe(jump, unsafe)) {
            if (!skippedUnsafe) FixVision.log(runner, "Кнопка перехода к концу перекрывает строку «Claude — это ИИ…» — не нажимаю её, прокручиваю беседу");
            skippedUnsafe = true;
            jump = null;
        }
        if (copy != null && claude() && unsafe(copy, unsafe)) copy = null;
        String now = fingerprint.toString();
        boolean unchanged = now.equals(previous);
        if (unchanged && afterJump) failedJumps++;
        // Claude scrolls instead of tapping a jump control; one that stays after an idle scroll is stale.
        if (claude() && unchanged && afterScroll && jump != null) failedJumps++;
        afterJump = false;
        // A dead/stale jump control can remain visible after a refused or ignored click.
        // It must not block verification by scrolling the real conversation instead.
        if (failedJumps >= 3) {
            jump = null;
            jumped = false;
        }
        stable = unchanged ? stable + 1 : 0;
        if (!unchanged) {
            unchangedScrolls = unchangedGestures = 0;
            reachedEnd = false;
        } else if (afterScroll) {
            unchangedScrolls++;
            if (afterGesture) unchangedGestures++;
        }
        afterScroll = false;
        afterGesture = false;
        // Some implementations acknowledge scrolls without moving. Verify those with
        // the bounded gesture too, before choosing the final message's Copy control.
        if (unchangedScrolls >= 2) useGesture = true;
        if (unchangedGestures >= 2) reachedEnd = true;
        previous = now;
        // A Copy on an older message is unsafe until the end of the actual conversation
        // is verified. Even a semantic jump must settle before its controls can be used.
        ProviderSignals current = ProviderSignals.read(s, pkg, signature);
        boolean latestCopy = current.completedCopy;
        // A newly exposed footer below all current text proves the end of this
        // completed response. Verify it in place instead of swiping beyond it.
        if (moves > 0 && latestCopy && !previousLatestCopy && !unchanged) reachedEnd = true;
        previousLatestCopy = latestCopy;
        // The monitor has already verified this new response's footer. Do not swipe
        // beyond it: some chat interfaces use bottom overscroll to open a new chat.
        boolean verifiedFooter = latestCopy && !verifiedFooterDigest.isEmpty()
                && current.digest.equals(verifiedFooterDigest);
        if (jump == null && copy != null && latestCopy && stable >= 2 && (jumped || reachedEnd || scroll == null || verifiedFooter)) {
            if (waitIfNecessary(s)) return;
            FixVision.log(runner, "Найдена кнопка копирования полного ответа после " + moves + " переходов");
            operation = COPY;
            accept(runner.copyAnswerOriginal(pkg, signature, s, this));
            return;
        }
        if (SystemClock.elapsedRealtime() - started > 25000 || moves >= 45
                || (stable >= 5 && jump == null && copy == null && (reachedEnd || scroll == null))) {
            throw new Runner.StepFailed("Не найдена кнопка копирования полного ответа. Откройте конец ответа и повторите передачу.");
        }
        if (jump == null && (reachedEnd || (jumped && copy != null) || scroll == null || verifiedFooter)) {
            MAIN.postDelayed(this::capture, 300);
            return;
        }
        if (waitIfNecessary(s)) return;
        moves++;
        if (moves <= 3) FixVision.log(runner, "Навигация ответа: jump=" + (jump != null)
                + "; scroll=" + (scroll == null ? "нет" : scroll.getClassName() + " "
                + scroll.getBounds().getLeft() + "," + scroll.getBounds().getTop() + ","
                + scroll.getBounds().getRight() + "," + scroll.getBounds().getBottom()));
        operation = MOVE;
        // Claude: scrolling the conversation is preferred over tapping a jump control; a jump is used only
        // without a scrollable conversation, and then only by its own ACTION_CLICK (never a coordinate tap).
        pendingJump = jump != null && failedJumps < 3 && (!claude() || scroll == null);
        if (pendingJump) {
            pendingGesture = false;
            if (claude()) accept(clickByAction(live, jump));
            else accept(actor.click(live, jump, this));
        } else {
            AccessibilityNodeInfo info = scroll == null ? null : live.info(scroll);
            if (info == null) {
                MAIN.postDelayed(this::capture, 300);
                return;
            }
            // FORWARD does not specify an axis. Compose can expose that action on a
            // whole-screen pager rather than on the vertical conversation. Use the
            // directional action when advertised, otherwise the bounded vertical path.
            int down = AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_DOWN.getId();
            boolean verticalDown = false;
            for (AccessibilityNodeInfo.AccessibilityAction action : info.getActionList()) {
                if (action.getId() == down) verticalDown = true;
            }
            pendingGesture = useGesture || !verticalDown;
            if (pendingGesture) {
                int top = Math.max(scroll.getBounds().getTop(), s.getScreenHeight() / 10);
                int bottom = Math.min(scroll.getBounds().getBottom(), s.getScreenHeight() * 82 / 100);
                float x = Math.max(1, Math.min(s.getScreenWidth() - 1, scroll.getBounds().getCenterX()));
                // The swipe starts above Claude's disclaimer line, never on it.
                int guard = ClaudeScreen.disclaimerTopAt(unsafe, x);
                if (guard != Integer.MAX_VALUE) bottom = Math.min(bottom, guard - 1);
                if (bottom - top < 120) throw new Runner.StepFailed("Недостаточно места для прокрутки беседы. Откройте чат на весь экран.");
                Path path = new Path();
                path.moveTo(x, bottom - (bottom - top) / 10f);
                path.lineTo(x, top + (bottom - top) / 10f);
                FixVision.log(runner, "Прокручиваю область беседы: действие Android не переместило ответ");
                accept(Actor.access$gesture(actor, path, 260L, this));
            } else accept(actor.can(info, down, this));
        }
    }
}
