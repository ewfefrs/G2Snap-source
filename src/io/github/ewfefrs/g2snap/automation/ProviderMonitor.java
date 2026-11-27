package io.github.ewfefrs.g2snap.automation;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import io.github.ewfefrs.g2snap.Settings;
import io.github.ewfefrs.g2snap.core.*;
import java.util.List;
import java.util.WeakHashMap;
import java.util.concurrent.CancellationException;
import kotlin.ResultKt;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlinx.coroutines.Job;
import kotlinx.coroutines.JobKt;

/** Suspends while observing the provider. A pending request is never sent twice. */
public final class ProviderMonitor implements Continuation<Object> {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final WeakHashMap<Runner, Submission> SUBMISSIONS = new WeakHashMap<>();
    private static final class Submission {
        final String pkg;
        final ProviderSignals before;
        boolean confirmed;
        Submission(String p, ProviderSignals v) { pkg = p; before = v; }
    }
    /** Called on the exact snapshot containing the Send control, before tapping it. */
    public static synchronized void beforeSend(Runner r, UiSnapshot s, String pkg) {
        ProviderSignals v = ProviderSignals.read(s, pkg, "");
        // Claude's limit is reached: do not press Send at all (the step fails, no retry).
        String limit = limitReached(r, v);
        if (limit != null) throw ProviderMonitor.<RuntimeException>sneaky(new Runner.StepFailed(limit));
        SUBMISSIONS.put(r, new Submission(pkg, v));
    }
    /** Claude's limit message for this job (this screen or an earlier capture), recorded once; null otherwise. */
    static String limitReached(Runner r, ProviderSignals v) {
        String limit = v.limitMessage != null ? v.limitMessage : ClaudePopups.limit(r);
        if (limit != null && ClaudePopups.markLimit(r, limit)) FixVision.log(r, "Claude: " + limit + " — останавливаю задание без повторов и без повторной отправки");
        return limit;
    }
    @SuppressWarnings("unchecked")
    private static <T extends Throwable> T sneaky(Throwable t) throws T { throw (T) t; }
    private final Runner runner;
    private final String pkg, signature;
    private final Continuation<Object> outer;
    private final Job captureJob;
    private final CoroutineContext context;
    private final Runnable timeoutTask = this::expire;
    private final long deadline;
    private final boolean confirmingSend;
    private final int promptsBefore;
    private final long started = SystemClock.elapsedRealtime();
    private final AnswerStatePolicy policy;
    private boolean finished;
    private long lastLog;
    private AnswerStatePolicy.State previous;
    private final Submission submission;
    private long completedSince = -1;
    private String completionDigest = "";

    private ProviderMonitor(Runner r, String p, String t, AnswerWatcher baseline,
                            int before, boolean sending, Continuation<Object> continuation) {
        runner = r; pkg = p; signature = t; outer = continuation;
        promptsBefore = before; confirmingSend = sending;
        captureJob = JobKt.Job((Job) outer.getContext().get(Job.Key));
        context = outer.getContext().plus(captureJob);
        long maximum = sending ? 15000L : AnswerStatePolicy.LONG_WAIT_MS;
        deadline = started + maximum;
        MAIN.postDelayed(timeoutTask, maximum);
        Settings settings = FixVision.field(r, "settings");
        String digest = baseline == null ? "" : FixVision.field(baseline, "baselineText");
        Integer copies = baseline == null ? 0 : FixVision.field(baseline, "baselineCopy");
        synchronized (ProviderMonitor.class) { submission = SUBMISSIONS.get(r); }
        if (submission != null && p.equals(submission.pkg)) {
            digest = submission.before.digest;
            copies = submission.before.copies;
        }
        policy = new AnswerStatePolicy(started, Math.max(30, settings.getAnswerTimeoutSec()) * 1000L,
                digest, copies == null ? 0 : copies);
        if (!sending && submission != null && submission.confirmed) policy.sendConfirmed();
    }
    @SuppressWarnings("unchecked")
    public static Object waitForAnswer(Runner r, String pkg, AnswerWatcher baseline, List names, Continuation c) {
        ProviderMonitor monitor = new ProviderMonitor(r, pkg, "", baseline, 0, false, c);
        MAIN.post(monitor::capture);
        return IntrinsicsKt.getCOROUTINE_SUSPENDED();
    }
    @SuppressWarnings("unchecked")
    public static Object confirmSent(Runner r, String pkg, String signature, List names, long mark, int promptsBefore, Continuation c) {
        ProviderMonitor monitor = new ProviderMonitor(r, pkg, signature, null, promptsBefore, true, c);
        MAIN.post(monitor::capture);
        return IntrinsicsKt.getCOROUTINE_SUSPENDED();
    }
    @Override public CoroutineContext getContext() { return context; }
    private boolean active() {
        if (finished) return false;
        Job job = (Job) getContext().get(Job.Key);
        if (job != null && !job.isActive()) {
            fail(new CancellationException("provider observation cancelled"));
            return false;
        }
        if (SystemClock.elapsedRealtime() >= deadline) {
            expire();
            return false;
        }
        return true;
    }
    private void expire() {
        fail(new Runner.StepFailed(confirmingSend
                ? "Не удалось подтвердить отправку. Чат сохранён; проверьте его перед повторной отправкой."
                : "Ожидание длится 30 минут. Чат сохранён; дождитесь ответа в ИИ-приложении и повторите передачу."));
    }
    private void capture() {
        if (!active()) return;
        try {
            Object result = Runner.access$capture(runner, this);
            if (result != IntrinsicsKt.getCOROUTINE_SUSPENDED()) resumeWith(result);
        } catch (Throwable error) { fail(error); }
    }
    @Override public void resumeWith(Object value) {
        if (!active()) return;
        try {
            ResultKt.throwOnFailure(value);
            UiSnapshot s = ((LiveSnapshot) value).getSnap();
            ProviderSignals v = ProviderSignals.read(s, pkg, signature);
            String limit = limitReached(runner, v);
            if (limit != null) throw new Runner.StepFailed(limit);
            long now = SystemClock.elapsedRealtime();
            if (confirmingSend) {
                // An empty editor alone also occurs during loading or a window transition.
                boolean newPrompt = v.foreground && v.visible && !v.composerOccupied
                        && Finder.INSTANCE.promptsInChat(s, pkg, signature) > promptsBefore;
                // On fast responses Stop and the submitted prompt can both be offscreen.
                // Require a known live Send snapshot, disappearance of its draft/control,
                // new completed content and two stable observations; old Copy is insufficient.
                boolean completed = submission != null && pkg.equals(submission.pkg)
                        && submission.before.foreground && submission.before.sendAvailable
                        && v.foreground && v.visible && !v.composerOccupied
                        && !v.sendAvailable && !v.generating && !v.thinking && !v.explicitError
                        && v.completedCopy && !v.digest.equals(submission.before.digest);
                if (!completed) completedSince = -1;
                else if (completedSince < 0 || !completionDigest.equals(v.digest)) {
                    completedSince = now;
                    completionDigest = v.digest;
                }
                boolean verifiedCompletion = completed && now - completedSince >= AnswerStatePolicy.COPY_STABLE_MS;
                if (v.foreground && v.visible && !v.explicitError && (v.generating || v.thinking || newPrompt || verifiedCompletion)) {
                    if (submission != null) submission.confirmed = true;
                    FixVision.log(runner, "Отправка подтверждена состоянием чата; повторное Send не требуется");
                    finish(new Runner.SendCheck(null, true));
                    return;
                }
                if (now - started >= 15000) throw new Runner.StepFailed(
                        "Не удалось подтвердить отправку. Чат сохранён; проверьте его перед повторной отправкой.");
                MAIN.postDelayed(this::capture, 350);
                return;
            }
            AnswerStatePolicy.State state = policy.observe(now, v.foreground && v.visible, v.generating, v.thinking,
                    v.composerOccupied, v.copies, v.digest, v.explicitError, v.completedCopy);
            if (state != previous || now - lastLog >= 15000) {
                String status = message(state);
                FixVision.log(runner, "Состояние ответа: " + state + "; " + status + "; прошло " + (now - started) / 1000 + " с");
                status(status);
                lastLog = now; previous = state;
            }
            switch (state) {
                case READY: finish(s); return;
                case PROVIDER_ERROR: throw new Runner.StepFailed("ИИ-приложение показало ошибку. Чат сохранён; сообщение об ошибке не отправлено в Even.");
                case IDLE_TIMEOUT: throw new Runner.StepFailed("В чате нет признаков работы или нового ответа. Чат сохранён; проверьте соединение и продолжите передачу.");
                case LONG_WAIT: throw new Runner.StepFailed("Ожидание длится 30 минут. Чат сохранён; дождитесь ответа в ИИ-приложении и повторите передачу.");
                default: MAIN.postDelayed(this::capture, state == AnswerStatePolicy.State.APP_HIDDEN ? 1000 : 450);
            }
        } catch (Throwable error) { fail(error); }
    }
    private String message(AnswerStatePolicy.State state) {
        switch (state) {
            case THINKING: return "Модель думает — жду завершения";
            case GENERATING: return "Модель готовит ответ — жду завершения";
            case VERIFYING: return "Проверяю завершение ответа";
            case APP_HIDDEN: return "Откройте чат — ожидание сохранено";
            case READY: return "Ответ готов — копирую целиком";
            default: return "Жду ответ ИИ-приложения";
        }
    }
    private void status(String message) {
        JobState state = JobBus.INSTANCE.getState().getValue();
        if (state instanceof JobState.Running) {
            JobState.Running running = (JobState.Running) state;
            JobBus.INSTANCE.getState().setValue(new JobState.Running(message, running.getIndex(), running.getTotal()));
        }
    }
    private void fail(Throwable error) { finish(ResultKt.createFailure(error)); }
    private void finish(Object value) {
        if (finished) return;
        finished = true;
        MAIN.removeCallbacks(timeoutTask);
        captureJob.cancel(null);
        outer.resumeWith(value);
    }
}
