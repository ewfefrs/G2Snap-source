package io.github.ewfefrs.g2snap.glasses;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

import io.github.ewfefrs.g2snap.automation.Mode;
import io.github.ewfefrs.g2snap.automation.SnapRequest;
import io.github.ewfefrs.g2snap.automation.SnapService;

import java.lang.reflect.Field;
import java.util.Collections;

/**
 * Engine hooks for direct glasses output (smali call sites: scripts/patch_glasses.py).
 * <ul>
 * <li>{@link #deliver}: Runner.run(), right before toEven (Teleprompt). Never blocks: Runner runs on the
 * main thread. Not connected yet: the answer is remembered, a connect starts and a background thread
 * waits up to 10 s; if the glasses still are not there, the answer goes to Teleprompt as a RESEND job.</li>
 * <li>{@link #startChat}/{@link #chatAnswer}/{@link #quietFinish}: a chat question typed on the glasses runs
 * as a text-only DEEPSEEK_TEST job (the existing "test the AI app" path: no photos, no Even delivery).</li>
 * <li>{@link #failed}: EngineLifecycle.suppressErrorReport (every engine error) shows it on the glasses.</li>
 * </ul>
 */
public final class Delivery {
    static final String TAG = "G2SnapFix";
    public static final String PREF_DIRECT = "glasses_direct";
    static final long WAIT_MS = 10_000, POLL_MS = 200;
    static final String BUSY = "G2Snap занят, подождите";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    /** The request of the chat job started from the glasses (identity; one job at a time). */
    private static volatile Object chatReq;
    /** A Teleprompt fallback (RESEND) of this exact answer must not come back to the glasses. */
    private static volatile String teleprompting;
    /** When teleprompting was set; a fallback job that never reached the hook expires after this. */
    private static volatile long telepromptingAt;
    static final long TELEPROMPT_STALE_MS = 3 * 60_000, RELEASE_MS = 3500;
    private static volatile Field reqField, stepField;

    private Delivery() {}

    /** A chat question from the glasses is still running. */
    static boolean chatRunning() { return chatReq != null; }

    public static boolean direct(Context c) {
        return c.getSharedPreferences(GlassesService.PREFS, 0).getBoolean(PREF_DIRECT, true);
    }

    /** Hook before Runner.toEven: true = the answer goes to the glasses directly (Teleprompt is skipped). */
    public static boolean deliver(Context ctx, String answer) {
        try {
            String fallback = teleprompting;
            if (fallback != null && SystemClock.uptimeMillis() - telepromptingAt > TELEPROMPT_STALE_MS) {
                teleprompting = fallback = null;
            }
            if (fallback != null && fallback.equals(answer)) {
                teleprompting = null;
                Log.i(TAG, "glasses: Teleprompt fallback job, no direct delivery");
                return false;
            }
            if (ctx == null || answer == null) return false;
            if (!direct(ctx)) {
                // Teleprompt mode: Even must get the temples back before toEven starts it.
                GlassesService g = GlassesService.peek();
                if (g != null && (g.connectedNow() || GlassesService.isConnecting())) {
                    Log.i(TAG, "glasses: Teleprompt mode, releasing the glasses for Even");
                    g.releaseForEven(RELEASE_MS);
                }
                return false;
            }
            if (!GlassesService.permitted(ctx)) {
                Log.i(TAG, "glasses: no Bluetooth permission, answer goes to Teleprompt");
                return false;
            }
            GlassesService g = GlassesService.get(ctx);
            g.answer(answer);
            if (g.connectedNow()) {
                Log.i(TAG, "glasses: answer shown directly (" + answer.length() + " chars)");
                return true;
            }
            int attempts = g.attemptsEnded();
            g.connectNow();
            waitOrTeleprompt(g, answer, attempts);
            return true;
        } catch (Throwable t) {
            Log.w(TAG, "glasses deliver", t);
            return false;
        }
    }

    /** Background wait (≤10 s) for the link; the job itself has already finished successfully. */
    private static void waitOrTeleprompt(final GlassesService g, final String answer, final int attempts) {
        Thread t = new Thread(() -> {
            long end = SystemClock.uptimeMillis() + WAIT_MS;
            while (SystemClock.uptimeMillis() < end) {
                if (g.connectedNow()) {
                    Log.i(TAG, "glasses: connected, answer shown");
                    return;
                }
                if (g.attemptsEnded() != attempts && !GlassesService.isConnecting()) break;   // the attempt failed
                SystemClock.sleep(POLL_MS);
            }
            if (g.connectedNow()) return;
            // A connect still running would grab the temples the Even app needs for Teleprompt.
            if (!g.releaseForEven(RELEASE_MS)) Log.w(TAG, "glasses: release for Even timed out");
            Log.i(TAG, "glasses: not connected in time, answer goes to Teleprompt");
            teleprompt(answer, 0);
        }, "g2glasses-wait");
        t.setDaemon(true);
        t.start();
    }

    /** Teleprompt fallback: the existing RESEND job, retried while the finished job is still cleaning up. */
    private static void teleprompt(final String answer, final int tries) {
        MAIN.post(() -> {
            SnapService svc = SnapService.Companion.getInstance();
            if (svc == null) { Log.w(TAG, "glasses: service gone, Teleprompt fallback dropped"); return; }
            teleprompting = answer;
            telepromptingAt = SystemClock.uptimeMillis();
            boolean started;
            try {
                started = svc.start(new SnapRequest(Mode.RESEND, Collections.emptyList(), "", answer));
            } catch (Throwable t) {
                Log.w(TAG, "glasses teleprompt", t);
                started = false;
            }
            if (started) return;
            teleprompting = null;
            if (tries < 60) MAIN.postDelayed(() -> teleprompt(answer, tries + 1), 1000);
            else Log.w(TAG, "glasses: service stayed busy, Teleprompt fallback dropped");
        });
    }

    // ------------------------------------------------------------------ chat

    /** A question from the glasses: text-only job through the AI app; prompt is complete (Prompts.chat / chatChosen). */
    static void startChat(final Context ctx, final String prompt) {
        MAIN.post(() -> {
            GlassesService g = GlassesService.get(ctx);
            SnapService svc = SnapService.Companion.getInstance();
            if (svc == null) {
                g.error("Служба G2 Snap выключена. Включите её в настройках специальных возможностей.");
                return;
            }
            SnapRequest req = new SnapRequest(Mode.DEEPSEEK_TEST, Collections.emptyList(), prompt, null);
            chatReq = req;
            boolean started;
            try {
                started = svc.start(req);
            } catch (Throwable t) {
                Log.w(TAG, "glasses chat", t);
                started = false;
            }
            if (!started) {
                chatReq = null;
                g.error(BUSY);
            } else {
                Log.i(TAG, "glasses: chat question sent (" + prompt.length() + " chars of prompt)");
            }
        });
    }

    /** Hook on the DEEPSEEK_TEST success branch of Runner.run(): the raw answer of our chat job. */
    public static void chatAnswer(Object runner, String raw) {
        try {
            Object req = field(runner, "req");
            GlassesService g = GlassesService.peek();
            if (req == null || req != chatReq || g == null) return;
            g.answer(raw);
            Log.i(TAG, "glasses: chat answer (" + (raw == null ? 0 : raw.length()) + " chars)");
        } catch (Throwable t) {
            Log.w(TAG, "glasses chat answer", t);
        }
    }

    /** Hook in Runner.finish(): true = our chat job, so stay where we are instead of opening the settings. */
    public static boolean quietFinish(Object runner) {
        try {
            Object req = field(runner, "req");
            if (req == null || req != chatReq) return false;
            chatReq = null;
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** Called from EngineLifecycle.suppressErrorReport for every engine error. */
    public static void failed(Object runner, Exception error) {
        try {
            GlassesService g = GlassesService.peek();
            if (g == null) return;
            Object req = field(runner, "req");
            String reason = error == null ? "" : error.getMessage();
            if (reason == null || reason.isEmpty()) reason = error == null ? "неизвестная ошибка" : error.getClass().getSimpleName();
            String step = field(runner, "currentStep");
            String message = "Ошибка" + (step == null || step.isEmpty() ? "" : " на шаге \"" + step + "\"") + ":\n" + reason;
            // «Лимит Claude исчерпан до 18:00» is the whole story: show it as is.
            if (io.github.ewfefrs.g2snap.automation.ClaudePopups.isLimitMessage(reason)) message = reason;
            // «Claude открыт в режиме Code — откройте обычный чат…» likewise.
            if (io.github.ewfefrs.g2snap.automation.ClaudeScreen.isCodeModeMessage(reason)) message = reason;
            if (req instanceof SnapRequest && ((SnapRequest) req).getMode() == Mode.RESEND) teleprompting = null;   // the fallback job ended
            if (req != null && req == chatReq) {
                g.error(message);   // chatReq stays: quietFinish clears it and keeps finish() off the settings screen
                return;
            }
            Mode mode = req instanceof SnapRequest ? ((SnapRequest) req).getMode() : null;
            if ((mode == Mode.FULL || mode == Mode.RESEND) && direct(g.app) && g.connectedNow()) g.error(message);
        } catch (Throwable t) {
            Log.w(TAG, "glasses failed", t);
        }
    }

    @SuppressWarnings("unchecked")
    private static <T> T field(Object runner, String name) throws ReflectiveOperationException {
        if (runner == null) return null;
        Field f = "req".equals(name) ? reqField : stepField;
        if (f == null || f.getDeclaringClass() != runner.getClass()) {
            f = runner.getClass().getDeclaredField(name);
            f.setAccessible(true);
            if ("req".equals(name)) reqField = f; else stepField = f;
        }
        return (T) f.get(runner);
    }
}
