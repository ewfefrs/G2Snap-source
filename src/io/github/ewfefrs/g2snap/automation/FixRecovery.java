package io.github.ewfefrs.g2snap.automation;

import android.accessibilityservice.AccessibilityService;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import io.github.ewfefrs.g2snap.Settings;

import java.util.WeakHashMap;
import java.util.concurrent.CancellationException;

import kotlin.ResultKt;
import kotlin.Unit;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlin.jvm.functions.Function1;
import kotlinx.coroutines.Job;
import kotlinx.coroutines.JobKt;
import kotlinx.coroutines.CancellableContinuationKt;

/**
 * Wraps Runner.step: when a step that only navigates (opening an app, a section, a new
 * chat/script) fails because the app showed an unexpected screen or tab, bring the app
 * back to a known state and run the step once more.
 */
public final class FixRecovery implements Continuation<Object> {
    static final String TAG = "G2SnapFix";
    static final int PER_RUN = 2;

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final WeakHashMap<Object, int[]> USED = new WeakHashMap<>();

    private static final int RELAUNCH_DEEPSEEK = 1, RELAUNCH_EVEN = 2, BACK = 3;

    private final Runner r;
    private final String title;
    private final Function1 fn;
    private final Continuation<Object> outer;
    private final int action;
    private boolean retried;
    private boolean waitingForRetry;

    private FixRecovery(Runner r, String title, Function1 fn, Continuation<Object> outer, int action) {
        this.r = r; this.title = title; this.fn = fn; this.outer = outer; this.action = action;
    }

    static int actionFor(String title) {
        if (title == null) return 0;
        switch (title) {
            case "Открываю DeepSeek":
            case "Открываю ИИ-приложение":
            case "Новый чат":
                return RELAUNCH_DEEPSEEK;
            case "Открываю Even Realities":
            case "Открываю Teleprompt":
                return RELAUNCH_EVEN;
            case "Создаю сценарий":
                return BACK;
            default:
                return 0;
        }
    }

    @SuppressWarnings("unchecked")
    public static Object step(Runner r, String title, Function1 fn, Continuation cont) {
        ensureActive(cont);
        FixGuards.setCurrent(r);
        if ("Вставляю промпт".equals(title)) fn = ProviderClaude.promptStep(r, fn);
        // Claude: reach a normal chat first; never a Claude Code session.
        if ("Новый чат".equals(title)) fn = ProviderClaude.newChatStep(r, fn);
        // Claude's limit was reached earlier in this job: every later step fails at once.
        final String limit = ClaudePopups.limit(r);
        if (limit != null) fn = new Function1() {
            @Override public Object invoke(Object c) { throw FixRecovery.<RuntimeException>sneaky(new Runner.StepFailed(limit)); }
        };
        if ("Открываю DeepSeek".equals(title) || "Открываю ИИ-приложение".equals(title)) {
            SnapService svc = FixVision.field(r, "svc");
            if (svc != null && !FixGuards.online(svc)) return waitForNet(r, title, fn, (Continuation<Object>) cont, svc);
        }
        return withRecovery(r, title, fn, cont);
    }

    /** Initial screen/network waits must expose Stop without consuming a real step.
     * capture() also calls ensureScreen during a step: preserve that step's state.
     */
    public static void prepare(Runner r, Continuation cont) {
        prepare(r, cont, "Подготовка: жду доступного экрана");
    }

    private static void prepare(Runner r, Continuation cont, String title) {
        ensureActive(cont);
        Integer index = FixVision.field(r, "stepIndex");
        // The constructor's currentStep is "Старт"; only stepIndex tells us
        // whether an actual step has begun. stepOrig increments it first.
        if (index == null || index > 0) return;
        Integer total = FixVision.field(r, "totalSteps");
        try {
            java.lang.reflect.Field f = r.getClass().getDeclaredField("currentStep");
            f.setAccessible(true);
            f.set(r, title);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("Cannot expose preparation step", e);
        }
        JobBus.INSTANCE.getState().setValue(new JobState.Running(title, 0, total == null ? 1 : total));
    }

    private static void ensureActive(Continuation cont) {
        Job job = (Job) cont.getContext().get(Job.Key);
        if (job != null) JobKt.ensureActive(job);
    }

    @SuppressWarnings("unchecked")
    private static Object withRecovery(Runner r, String title, Function1 fn, Continuation cont) {
        int action = actionFor(title);
        if (action == 0) return r.stepOrig(title, fn, cont);
        return new FixRecovery(r, title, fn, (Continuation<Object>) cont, action).first();
    }

    private Object first() {
        try {
            return r.stepOrig(title, fn, this);
        } catch (Throwable t) {
            if (!canRecover(t)) throw FixRecovery.<RuntimeException>sneaky(t);
            Object paused = recoverThenRetry(t);
            if (paused == IntrinsicsKt.getCOROUTINE_SUSPENDED()) return paused;
            waitingForRetry = false;
            ensureActive(outer);
            return r.stepOrig(title, fn, this);
        }
    }

    @Override public CoroutineContext getContext() {
        return outer.getContext();
    }

    @Override public void resumeWith(Object result) {
        Throwable t = null;
        try {
            ResultKt.throwOnFailure(result);
        } catch (Throwable e) {
            t = e;
        }
        if (waitingForRetry) {
            waitingForRetry = false;
            if (t != null) outer.resumeWith(result);
            else retryNow();
            return;
        }
        if (t != null && canRecover(t)) {
            try {
                Object paused = recoverThenRetry(t);
                if (paused != IntrinsicsKt.getCOROUTINE_SUSPENDED()) {
                    waitingForRetry = false;
                    retryNow();
                }
            } catch (Throwable failure) {
                outer.resumeWith(ResultKt.createFailure(failure));
            }
            return;
        }
        outer.resumeWith(result);
    }

    private boolean canRecover(Throwable t) {
        if (retried || !(t instanceof Runner.StepFailed)) return false;
        Job job = (Job) outer.getContext().get(Job.Key);
        if (job != null && !job.isActive()) return false;
        // A deliberate stop protecting an unfinished chat must never relaunch/clear it.
        if (EngineLifecycle.hasFailed(r)) return false;
        String m = t.getMessage();
        if (m != null && m.contains("интернет")) return false;   // relaunching will not bring the network back
        if (ClaudePopups.isLimitMessage(m) || ClaudePopups.limit(r) != null) return false;   // nor Claude's limit
        if (ProviderClaude.isCodeMode(m)) return false;   // nor a Claude Code session in front
        synchronized (USED) {
            int[] used = USED.get(r);
            if (used == null) { used = new int[1]; USED.put(r, used); }
            if (used[0] >= PER_RUN) return false;
            used[0]++;
        }
        return true;
    }

    private Object recoverThenRetry(Throwable t) {
        retried = true;
        SnapService svc = FixVision.field(r, "svc");
        Settings settings = FixVision.field(r, "settings");
        String what;
        long delay;
        switch (action) {
            case RELAUNCH_DEEPSEEK:
                String pkg = settings == null ? null : settings.getDeepSeekPackage();
                what = relaunch(svc, pkg, ProviderPolicy.displayName(pkg), true);
                delay = 2500;
                break;
            case RELAUNCH_EVEN:
                what = relaunch(svc, settings == null ? null : settings.getEvenPackage(), "Even Realities", false);
                delay = 2500;
                break;
            default:
                if (svc != null) svc.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK);
                what = "жму «Назад»";
                delay = 1200;
                break;
        }
        FixVision.log(r, "Сбой на шаге «" + title + "»: " + t.getMessage() + " — " + what + " и повторяю шаг");
        waitingForRetry = true;
        return pause(delay, this);
    }

    /** A real cancellable suspension: Stop removes the Handler task immediately.
     * tryResume also makes a dequeued callback harmless after cancellation.
     */
    private static Object pause(final long delay, Continuation<Object> cont) {
        return CancellableContinuationKt.<Object>suspendCancellableCoroutine(c -> {
            final Runnable wake = new Runnable() {
                @Override public void run() {
                    Object token = c.tryResume(Unit.INSTANCE, null);
                    if (token != null) c.completeResume(token);
                }
            };
            c.invokeOnCancellation(t -> { MAIN.removeCallbacks(wake); return Unit.INSTANCE; });
            if (!MAIN.postDelayed(wake, delay)) {
                Object token = c.tryResumeWithException(new IllegalStateException("Recovery handler unavailable"));
                if (token != null) c.completeResume(token);
            }
            // Cancellation may have run between registering and posting the task.
            if (!c.isActive()) MAIN.removeCallbacks(wake);
            return Unit.INSTANCE;
        }, cont);
    }

    private void retryNow() {
        Job job = (Job) outer.getContext().get(Job.Key);
        if (job != null && !job.isActive()) {
            outer.resumeWith(ResultKt.createFailure(new CancellationException("cancelled during recovery")));
            return;
        }
        Object res;
        try {
            res = r.stepOrig(title, fn, this);
        } catch (Throwable t) {
            outer.resumeWith(ResultKt.createFailure(t));
            return;
        }
        if (res != IntrinsicsKt.getCOROUTINE_SUSPENDED()) outer.resumeWith(res);
    }

    /**
     * No internet before talking to DeepSeek: wait for it (polling, not blocking), then run the
     * step; give up with a clear error instead of sending into the void and waiting minutes.
     */
    private static Object waitForNet(final Runner r, final String title, final Function1 fn,
                                     final Continuation<Object> outer, final SnapService svc) {
        prepare(r, outer, "Подготовка: жду интернет");
        FixVision.log(r, "Нет интернета на телефоне — жду его до " + FixGuards.OFFLINE_GIVE_UP_MS / 1000 + " с");
        return new NetworkWait(r, title, fn, outer, svc).next();
    }

    private static final class NetworkWait implements Continuation<Object> {
        final Runner runner;
        final String title;
        final Function1 fn;
        final Continuation<Object> outer;
        final SnapService svc;
        final long start = android.os.SystemClock.elapsedRealtime();

        NetworkWait(Runner runner, String title, Function1 fn, Continuation<Object> outer, SnapService svc) {
            this.runner = runner; this.title = title; this.fn = fn; this.outer = outer; this.svc = svc;
        }

        @Override public CoroutineContext getContext() { return outer.getContext(); }

        Object next() {
            Object paused = pause(1000, this);
            return paused == IntrinsicsKt.getCOROUTINE_SUSPENDED() ? paused : poll();
        }

        Object poll() {
            ensureActive(outer);
            if (!FixGuards.online(svc)) {
                if (android.os.SystemClock.elapsedRealtime() - start < FixGuards.OFFLINE_GIVE_UP_MS) return next();
                try {
                    java.lang.reflect.Field f = runner.getClass().getDeclaredField("currentStep");
                    f.setAccessible(true);
                    f.set(runner, title);
                } catch (ReflectiveOperationException ignored) {}
                throw FixRecovery.<RuntimeException>sneaky(new Runner.StepFailed(
                        "Нет интернета на телефоне — включите Wi-Fi или мобильные данные"));
            }
            FixVision.log(runner, "Интернет появился — продолжаю");
            return withRecovery(runner, title, fn, outer);
        }

        @Override public void resumeWith(Object result) {
            Object value;
            try {
                ResultKt.throwOnFailure(result);
                value = poll();
            } catch (Throwable failure) {
                outer.resumeWith(ResultKt.createFailure(failure));
                return;
            }
            if (value != IntrinsicsKt.getCOROUTINE_SUSPENDED()) outer.resumeWith(value);
        }
    }

    /** Provider retries bring its task forward; only Even keeps its old reset behavior. */
    private static String relaunch(SnapService svc, String pkg, String name, boolean preserveTask) {
        if (svc == null || pkg == null) return "не могу перезапустить " + name;
        try {
            Intent i = svc.getPackageManager().getLaunchIntentForPackage(pkg);
            if (i == null) return name + " не установлен";
            if (preserveTask) {
                i.setFlags((i.getFlags() & ~(Intent.FLAG_ACTIVITY_CLEAR_TASK |
                        Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)) |
                        Intent.FLAG_ACTIVITY_NEW_TASK);
            } else {
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
            }
            svc.startActivity(i);
            return preserveTask ? "возвращаю " + name + " на передний план, сохраняя текущий чат" :
                    "перезапускаю " + name + " с главного экрана";
        } catch (Throwable e) {
            Log.w(TAG, "relaunch", e);
            return "не удалось перезапустить " + name;
        }
    }

    @SuppressWarnings("unchecked")
    private static <T extends Throwable> T sneaky(Throwable t) throws T {
        throw (T) t;
    }
}
