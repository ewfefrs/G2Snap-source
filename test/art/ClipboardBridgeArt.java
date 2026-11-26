import android.content.ContextWrapper;
import android.content.Intent;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.concurrent.CancellationException;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import kotlin.ResultKt;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.intrinsics.IntrinsicsKt;
import kotlinx.coroutines.Job;
import kotlinx.coroutines.JobKt;

/** Runs the actual APK bridge on ART; no app UI, network, or clipboard access. */
public final class ClipboardBridgeArt {
    static final String PKG = "io.github.ewfefrs.g2snap.automation.";
    static final Class<?> BRIDGE;
    static final Object INSTANCE;
    static final Method READ;
    static final Method DELIVER;
    static final Class<?> CLIP;
    static {
        try {
            BRIDGE = Class.forName(PKG + "ClipboardBridge");
            INSTANCE = BRIDGE.getField("INSTANCE").get(null);
            CLIP = Class.forName(PKG + "Clip");
            READ = BRIDGE.getMethod("read", android.content.Context.class, long.class, Continuation.class);
            Method delivery;
            try { delivery = BRIDGE.getMethod("deliver$app", CLIP, Intent.class); }
            catch (NoSuchMethodException legacy) { delivery = BRIDGE.getMethod("deliver$app", CLIP); }
            DELIVER = delivery;
        } catch (Exception e) { throw new ExceptionInInitializerError(e); }
    }

    static final class End implements Continuation<Object> {
        final Job job = JobKt.Job(null);
        final CountDownLatch completed = new CountDownLatch(1);
        Object value;
        Throwable failure;
        public CoroutineContext getContext() { return job; }
        public void resumeWith(Object result) {
            try { ResultKt.throwOnFailure(result); value = result; }
            catch (Throwable t) { failure = t; }
            finally { completed.countDown(); }
        }
        void await() throws Exception {
            check(completed.await(3, TimeUnit.SECONDS), "Bridge did not resume continuation");
        }
    }

    static class Launch extends ContextWrapper {
        Intent request;
        final CountDownLatch launched = new CountDownLatch(1);
        Launch() { super(null); }
        public String getPackageName() { return "io.github.ewfefrs.g2snap"; }
        public void startActivity(Intent intent) { request = intent; launched.countDown(); /* external launch boundary */ }
    }

    static Object read(Launch launch, End end, long timeout) throws Throwable {
        try { return READ.invoke(INSTANCE, launch, timeout, end); }
        catch (InvocationTargetException e) { throw e.getCause(); }
    }

    static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    static Object clip(String text) throws Exception {
        return CLIP.getConstructor(String.class, long.class).newInstance(text, 123456789L);
    }

    static void deliver(Object clip, Launch launch) throws Exception {
        if (DELIVER.getParameterTypes().length == 2) DELIVER.invoke(INSTANCE, clip, launch.request);
        else DELIVER.invoke(INSTANCE, clip);
    }

    static void cancellation() throws Throwable {
        End end = new End();
        check(read(new Launch(), end, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected suspended read");
        end.job.cancel(new CancellationException("operator-stop"));
        end.await();
        check(end.failure instanceof CancellationException,
              "Cancellation became a successful empty clipboard result: failure=" + end.failure + ", value=" + end.value);
    }

    static void success() throws Throwable {
        End end = new End();
        Launch launch = new Launch();
        check(read(launch, end, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected suspended read");
        Object clip = clip("owned test answer");
        deliver(clip, launch);
        end.await();
        check(end.failure == null && end.value == clip, "Delivery lost or changed the clipboard result");
    }

    static void timeout() throws Throwable {
        End end = new End();
        check(read(new Launch(), end, 80) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected suspended read");
        end.await();
        check(end.failure == null && end.value == null, "Read timeout must remain a bounded empty result");
    }

    static void launchFailure() throws Throwable {
        End end = new End();
        Object result = read(new Launch() {
            public void startActivity(Intent intent) { throw new SecurityException("owned denied launch"); }
        }, end, 2000);
        check(result == null, "Launch rejection should return a recoverable empty result");
    }

    static void lateDelivery(boolean cancel, boolean empty) throws Throwable {
        End old = new End();
        Launch oldLaunch = new Launch();
        check(read(oldLaunch, old, cancel ? 2000 : 80) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected old suspended read");
        if (cancel) old.job.cancel(new CancellationException("old stop"));
        old.await();
        check(cancel ? old.failure instanceof CancellationException : old.failure == null && old.value == null,
              "Old request did not terminate as expected");
        End next = new End();
        Launch nextLaunch = new Launch();
        try {
            check(read(nextLaunch, next, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected next suspended read");
            deliver(empty ? null : clip("late old answer"), oldLaunch);
            check(!next.completed.await(100, TimeUnit.MILLISECONDS),
                  "Late old reader completed a different request with " + (empty ? "null" : "old text"));
            Object expected = clip("current owned answer");
            deliver(expected, nextLaunch);
            next.await();
            check(next.failure == null && next.value == expected, "Current delivery lost after ignoring stale reader");
        } finally {
            next.job.cancel(new CancellationException("test cleanup"));
        }
    }

    static void oldCleanup() throws Throwable {
        End old = new End(), next = new End();
        Launch oldLaunch = new Launch(), nextLaunch = new Launch();
        try {
            check(read(oldLaunch, old, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected old suspended read");
            check(read(nextLaunch, next, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected next suspended read");
            old.job.cancel(new CancellationException("old stop"));
            old.await();
            Object expected = clip("current survives old cleanup");
            deliver(expected, nextLaunch);
            next.await();
            check(next.failure == null && next.value == expected, "Old cleanup erased a newer request");
        } finally {
            old.job.cancel(new CancellationException("test cleanup"));
            next.job.cancel(new CancellationException("test cleanup"));
        }
    }

    static void deliveryRacesNewRead() throws Throwable {
        End old = new End(), next = new End();
        Launch oldLaunch = new Launch(), nextLaunch = new Launch();
        CountDownLatch inspected = new CountDownLatch(1), release = new CountDownLatch(1);
        CountDownLatch admissionAttempted = new CountDownLatch(1);
        java.util.concurrent.atomic.AtomicReference<Throwable> failure = new java.util.concurrent.atomic.AtomicReference<>();
        Thread delivery = null, reader = null;
        try {
            check(read(oldLaunch, old, 5000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected old suspended read");
            Intent blocked = new Intent(oldLaunch.request) {
                public String getStringExtra(String key) {
                    inspected.countDown();
                    try { check(release.await(3, TimeUnit.SECONDS), "Delivery race gate timed out"); }
                    catch (InterruptedException e) { throw new AssertionError(e); }
                    return super.getStringExtra(key);
                }
            };
            delivery = new Thread(() -> {
                try {
                    check(DELIVER.getParameterTypes().length == 2, "Legacy reader has no request identity");
                    DELIVER.invoke(INSTANCE, clip("old answer in flight"), blocked);
                } catch (Throwable t) { failure.set(t); }
            });
            delivery.start();
            check(inspected.await(1, TimeUnit.SECONDS), "Delivery did not inspect request identity");
            reader = new Thread(() -> {
                try {
                    admissionAttempted.countDown();
                    check(read(nextLaunch, next, 5000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected next suspended read");
                }
                catch (Throwable t) { failure.set(t); }
            });
            reader.start();
            check(admissionAttempted.await(1, TimeUnit.SECONDS), "New read thread never attempted admission");
            // Require actual contention or actual admission, not a scheduling delay.
            long admissionDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(1);
            while (nextLaunch.launched.getCount() != 0 && reader.getState() != Thread.State.BLOCKED
                   && failure.get() == null && System.nanoTime() < admissionDeadline) Thread.sleep(1);
            check(nextLaunch.launched.getCount() == 0 || reader.getState() == Thread.State.BLOCKED,
                  "New read neither entered nor contended before delivery release");
            release.countDown();
            delivery.join(1000);
            reader.join(1000);
            check(!delivery.isAlive() && !reader.isAlive(), "Concurrent delivery/admission did not terminate");
            check(failure.get() == null, "Concurrent operation threw: " + failure.get());
            check(!next.completed.await(100, TimeUnit.MILLISECONDS), "In-flight old delivery completed the newly admitted read");
            old.await();
            check(old.failure == null && old.value != null, "Old delivery was lost before next admission");
            Object expected = clip("new answer after raced admission");
            deliver(expected, nextLaunch);
            next.await();
            check(next.failure == null && next.value == expected, "New answer lost after raced admission");
        } finally {
            release.countDown();
            old.job.cancel(new CancellationException("test cleanup"));
            next.job.cancel(new CancellationException("test cleanup"));
            if (delivery != null) delivery.join(1000);
            if (reader != null) reader.join(1000);
        }
    }

    static String trace() throws Exception {
        try { return (String) Class.forName(PKG + "ClipboardTrace").getMethod("summary").invoke(null); }
        catch (ClassNotFoundException absent) { return ""; }
    }

    static void traceFailureModes() throws Throwable {
        End timeout = new End();
        check(read(new Launch(), timeout, 80) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected timeout suspension");
        timeout.await();
        check(trace().contains("timeout_before_create"), "Trace cannot distinguish no Reader launch from an empty clipboard");
        End cancelled = new End();
        check(read(new Launch(), cancelled, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected cancellation suspension");
        cancelled.job.cancel(new CancellationException("owned secret cancellation message"));
        cancelled.await();
        check(trace().contains("cancelled"), "Trace lost cancellation cause");
        launchFailure();
        check(trace().contains("bridge_failure:SecurityException"), "Trace lost launch rejection class");
        success();
        check(!trace().contains("owned test answer") && !trace().contains("owned secret"),
              "Trace leaked content while sensitive requests are still retained");
    }

    static void traceReadBeforeNullReturn() throws Throwable {
        End end = new End();
        Launch launch = new Launch();
        check(read(launch, end, 80) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected suspended read");
        // Reader can observe a value and be preempted before actual deferred delivery.
        Class.forName(PKG + "ClipboardTrace").getMethod("mark", Intent.class, String.class)
                .invoke(null, launch.request, "read_value");
        end.await();
        String latest = trace().substring(trace().lastIndexOf('['));
        check(latest.contains("read_value") && latest.contains("returned_null_after_read"),
              "Trace treats observed read plus null timeout as a delivered empty result: " + latest);
    }

    static void traceBoundedNoContent() throws Throwable {
        for (int n = 0; n < 40; n++) {
            End end = new End();
            read(new Launch() {
                public void startActivity(Intent intent) { throw new SecurityException("owned secret clipboard text"); }
            }, end, 2000);
        }
        String summary = trace();
        check(summary.contains("bridge_failure:SecurityException"), "Trace is missing entirely");
        check(summary.length() < 8192, "Trace grew without a bound");
        check(!summary.contains("owned secret") && !summary.contains("owned test answer"), "Trace leaked content or exception message");
        End end = new End();
        Launch launch = new Launch();
        check(read(launch, end, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected event-bound suspended read");
        Method mark = Class.forName(PKG + "ClipboardTrace").getMethod("mark", Intent.class, String.class);
        for (int n = 0; n < 30; n++) mark.invoke(null, launch.request, "reader_focused");
        end.job.cancel(new CancellationException("owned secret final cancellation"));
        end.await();
        java.util.regex.Matcher blocks = java.util.regex.Pattern.compile("\\[([^]]*)\\]").matcher(trace());
        int requests = 0, newestEvents = 0;
        while (blocks.find()) {
            requests++;
            String block = blocks.group(1);
            newestEvents = block.substring(block.indexOf(':') + 1).trim().split("\\s+").length;
            check(newestEvents <= 12, "Per-request event history exceeded its cap");
        }
        check(requests == 8 && newestEvents == 12, "Request/event eviction bounds were not exercised");
        check(!trace().contains("owned secret"), "Retained final cancellation message leaked");
    }

    static void savedCancellationTrace() throws Throwable {
        java.io.File root = new java.io.File("/data/local/tmp/g2-clipboard-save-" + java.util.UUID.randomUUID());
        check(root.mkdir(), "Cannot create owned diagnostic directory");
        java.io.File report = new java.io.File(root, "diag/last-run.log");
        try {
            Launch context = new Launch() {
                public java.io.File getFilesDir() { return root; }
            };
            Class<?> logger = Class.forName(PKG + "RunLog");
            Object log = logger.getConstructor(android.content.Context.class).newInstance(context);
            Method save = logger.getMethod("save");
            logger.getMethod("line", String.class).invoke(log, "OWNED cancellation report");
            save.invoke(log);
            String initial = new String(java.nio.file.Files.readAllBytes(report.toPath()), java.nio.charset.StandardCharsets.UTF_8);
            check(!initial.contains("ClipboardTrace"), "New report imported unrelated old trace");
            End end = new End();
            check(read(context, end, 2000) == IntrinsicsKt.getCOROUTINE_SUSPENDED(), "Expected suspended cancellation read");
            String request = context.request.getStringExtra("g2snap.clipboard.request");
            end.job.cancel(new CancellationException("owned secret saved cancellation"));
            end.await();
            save.invoke(log);
            String saved = new String(java.nio.file.Files.readAllBytes(report.toPath()), java.nio.charset.StandardCharsets.UTF_8);
            check(saved.contains(request) && saved.contains("cancelled:CancellationException"), "Saved report omitted the cancelled request trace");
            check(!saved.contains("owned secret"), "Saved report leaked cancellation message");
            save.invoke(log);
            String again = new String(java.nio.file.Files.readAllBytes(report.toPath()), java.nio.charset.StandardCharsets.UTF_8);
            check(saved.equals(again), "Saving unchanged report duplicated trace events");
        } finally {
            check(!report.exists() || report.delete(), "Cannot remove owned report");
            java.io.File diag = new java.io.File(root, "diag");
            check(!diag.exists() || diag.delete(), "Cannot remove owned report directory");
            check(root.delete(), "Cannot remove owned test directory");
        }
    }

    public static void main(String[] args) throws Throwable {
        String[] cases = {"cancel", "success-after-cancel", "timeout", "success-after-timeout", "launch-failure", "success-after-launch-failure",
                          "late-text-after-timeout", "late-null-after-cancel", "old-cleanup-keeps-new-read", "delivery-races-new-read",
                          "trace-failure-modes", "trace-bounded-no-content", "trace-read-before-null-return", "saved-cancellation-trace"};
        int failures = 0;
        for (String name : cases) {
            try {
                if (name.equals("cancel")) cancellation();
                else if (name.equals("timeout")) timeout();
                else if (name.equals("launch-failure")) launchFailure();
                else if (name.equals("late-text-after-timeout")) lateDelivery(false, false);
                else if (name.equals("late-null-after-cancel")) lateDelivery(true, true);
                else if (name.equals("old-cleanup-keeps-new-read")) oldCleanup();
                else if (name.equals("delivery-races-new-read")) deliveryRacesNewRead();
                else if (name.equals("trace-failure-modes")) traceFailureModes();
                else if (name.equals("trace-bounded-no-content")) traceBoundedNoContent();
                else if (name.equals("trace-read-before-null-return")) traceReadBeforeNullReturn();
                else if (name.equals("saved-cancellation-trace")) savedCancellationTrace();
                else success();
                // Check before a later read can replace the static pending request.
                java.lang.reflect.Field pending = BRIDGE.getDeclaredField("pending");
                pending.setAccessible(true);
                check(pending.get(null) == null, "Completed read retained its pending request");
                System.out.println("PASS " + name);
            } catch (Throwable t) {
                failures++;
                System.out.println("FAIL " + name + ": " + t);
            }
        }
        if (failures != 0) {
            System.out.println("CLIPBOARD_ART_FAIL " + failures);
            System.exit(1);
        }
        System.out.println("CLIPBOARD_ART_PASS " + cases.length);
        System.exit(0);
    }
}
