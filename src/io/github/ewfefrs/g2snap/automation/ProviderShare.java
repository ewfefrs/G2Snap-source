package io.github.ewfefrs.g2snap.automation;

import android.content.Context;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import io.github.ewfefrs.g2snap.PhotoStore;
import io.github.ewfefrs.g2snap.core.*;
import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CancellationException;
import kotlin.ResultKt;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlin.jvm.functions.Function1;
import kotlinx.coroutines.Job;
import kotlinx.coroutines.JobKt;

/** Verify Android Share delivery before prompt entry can replace a restored draft. */
public final class ProviderShare implements Continuation<Object> {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private final Runner runner;
    private final String pkg;
    private final List<File> files;
    private final List<String> names = new ArrayList<>();
    private final Continuation<Object> outer;
    private final Job captureJob;
    private final CoroutineContext context;
    private final Runnable timeoutTask = this::expire;
    private boolean opening = true, finished, retried;
    private long started, deadline = Long.MAX_VALUE;

    @SuppressWarnings("unchecked")
    private ProviderShare(Runner r, String p, List<File> f, Continuation c) {
        runner = r; pkg = p; files = new ArrayList<>(f); outer = c;
        captureJob = JobKt.Job((Job) outer.getContext().get(Job.Key));
        context = outer.getContext().plus(captureJob);
        for (File file : files) names.add(file.getName());
    }

    @SuppressWarnings("unchecked")
    public static Object find(Runner runner, long timeout, long poll, boolean stable,
                              Function1 locate, Continuation continuation, int mask, Object ignored,
                              String pkg, List<File> files, boolean shareMode) {
        long actualPoll = (mask & 2) != 0 ? 250L : poll;
        boolean actualStable = (mask & 4) != 0 || stable;
        if (!shareMode || !ProviderPolicy.CHATGPT.equals(pkg) || files == null || files.isEmpty()) {
            return Runner.access$find(runner, timeout, actualPoll, actualStable, locate, continuation);
        }
        ProviderShare job = new ProviderShare(runner, pkg, files, continuation);
        // Always resume asynchronously: the native caller has already stored its label.
        MAIN.post(() -> {
            if (!job.active()) return;
            try { job.accept(Runner.access$find(runner, timeout, actualPoll, actualStable, locate, job)); }
            catch (Throwable t) { job.finish(ResultKt.createFailure(t)); }
        });
        return IntrinsicsKt.getCOROUTINE_SUSPENDED();
    }

    @Override public CoroutineContext getContext() { return context; }
    private boolean active() {
        if (finished) return false;
        Job job = (Job) getContext().get(Job.Key);
        if (job != null && !job.isActive()) {
            finish(ResultKt.createFailure(new CancellationException("cancelled during shared photo verification")));
            return false;
        }
        if (SystemClock.elapsedRealtime() >= deadline) {
            expire();
            return false;
        }
        return true;
    }
    private void expire() {
        finish(ResultKt.createFailure(new Runner.StepFailed(
                "ChatGPT не показал переданное фото за отведённое время. Отправка запроса остановлена; чат сохранён.")));
    }
    private void finish(Object value) {
        if (finished) return;
        finished = true;
        MAIN.removeCallbacks(timeoutTask);
        // A native capture may be suspended on screen readiness. Stop that child too;
        // it must neither retain its wait nor deliver a second completion later.
        captureJob.cancel(null);
        outer.resumeWith(value);
    }
    private void accept(Object value) {
        if (value != IntrinsicsKt.getCOROUTINE_SUSPENDED()) resumeWith(value);
    }
    private void capture() {
        if (!active()) return;
        try { accept(Runner.access$capture(runner, this)); }
        catch (Throwable t) { finish(ResultKt.createFailure(t)); }
    }
    @Override public void resumeWith(Object value) {
        try {
            ResultKt.throwOnFailure(value);
            if (!active()) return;
            if (opening) {
                opening = false;
                if (value == null) { finish(null); return; }
                started = SystemClock.elapsedRealtime();
                deadline = started + 11000L; // 3 s initial delivery + at most 8 s recovery.
                MAIN.postDelayed(timeoutTask, 11000L);
                examine(((Runner.Found) value).getLive());
            } else examine((LiveSnapshot) value);
        } catch (Throwable t) { finish(ResultKt.createFailure(t)); }
    }
    private void examine(LiveSnapshot live) throws Runner.StepFailed {
        UiSnapshot snap = live.getSnap();
        ProviderSignals state = ProviderSignals.read(snap, pkg, "");
        UiNode input = Finder.INSTANCE.chatInput(snap, pkg);
        boolean foreground = !snap.getWindows().isEmpty()
                && pkg.equals(((UiWindow) snap.getWindows().get(0)).getPackageName());
        if (!foreground || !state.visible || input == null || state.generating || state.thinking || state.explicitError) {
            throw new Runner.StepFailed("Не могу проверить прикреплённое фото: откройте свободный чат ChatGPT. Текущий чат сохранён.");
        }
        Finder.Attachments attached = Finder.INSTANCE.attachments(snap, pkg, input, names);
        int thumbs = attached.getThumbs(), named = attached.getNamed();
        if (ProviderPolicy.photosVisible(pkg, named, thumbs, files.size(), names.size())) {
            finish(new Runner.Found(live, input));
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (!retried && now - started >= 3000L) {
            // Never replay a partially accepted batch: that would duplicate attachments.
            if (thumbs != 0 || named != 0) {
                throw new Runner.StepFailed("ChatGPT прикрепил не все фото. Вложения сохранены; проверьте их перед повторной отправкой.");
            }
            if (!active()) return;
            Context context = FixVision.field(runner, "svc");
            if (context == null) throw new Runner.StepFailed("Служба недоступна для повторной передачи фото.");
            PhotoStore store = new PhotoStore(context);
            List<Uri> uris = new ArrayList<>();
            for (File file : files) uris.add(store.uri(file));
            retried = true;
            FixVision.log(runner, "ChatGPT не прикрепил фото при открытии — повторяю только передачу файла (1 раз)");
            if (!Share.INSTANCE.send(context, pkg, uris, null)) {
                throw new Runner.StepFailed("ChatGPT не принял повторную передачу фото. Чат сохранён.");
            }
        }
        MAIN.postDelayed(this::capture, 250L);
    }
}
