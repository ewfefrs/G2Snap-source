package io.github.ewfefrs.g2snap.automation;

import io.github.ewfefrs.g2snap.core.UiSnapshot;
import java.util.WeakHashMap;

/** A failed/unfinished request owns its current chat until the user resumes it. */
public final class EngineLifecycle {
    private enum Outcome { DELIVERED, FAILED, CANCELLED }
    // Runner owns one immutable SnapRequest. Values never retain the weak keys.
    private static final WeakHashMap<Runner, Outcome> OUTCOMES = new WeakHashMap<>();
    private EngineLifecycle() {}

    public static synchronized void failed(Runner runner) {
        if (runner != null && OUTCOMES.get(runner) != Outcome.CANCELLED) {
            OUTCOMES.put(runner, Outcome.FAILED);
        }
    }

    public static synchronized void delivered(Runner runner) {
        if (runner != null && OUTCOMES.get(runner) == null) {
            OUTCOMES.put(runner, Outcome.DELIVERED);
        }
    }

    public static synchronized boolean allowNavigation(Runner runner) {
        return runner != null && OUTCOMES.get(runner) == Outcome.DELIVERED;
    }

    /** A preservation decision must also prevent recovery from relaunching the chat. */
    public static synchronized boolean hasFailed(Runner runner) {
        Outcome outcome = OUTCOMES.get(runner);
        return outcome == Outcome.FAILED || outcome == Outcome.CANCELLED;
    }

    public static synchronized boolean allowFinish(Runner runner, boolean cancelled) {
        if (cancelled && runner != null) OUTCOMES.put(runner, Outcome.CANCELLED);
        boolean allowed = allowNavigation(runner);
        if (!allowed) {
            FixVision.log(runner, "Текущий чат сохранён: ответ не передан; новый чат и выход из приложения пропущены");
        }
        return allowed;
    }

    /** Glasses chat / direct mode: show the error on the glasses (reflective, so engine-only tests need no glasses code). */
    private static void glassesFailed(Runner runner, Exception error) {
        try {
            Class.forName("io.github.ewfefrs.g2snap.glasses.Delivery")
                    .getMethod("failed", Object.class, Exception.class).invoke(null, runner, error);
        } catch (Throwable ignored) {
            // glasses code absent or failed: the error stays in G2 Snap as before
        }
    }

    public static boolean suppressErrorReport(Runner runner, Exception error) {
        failed(runner);
        glassesFailed(runner, error);
        FixVision.log(runner, "Ошибка остаётся в G2 Snap: автоматическая отправка ошибки в Even отключена");
        return true;
    }

    public static void checkNewChat(Runner runner, String pkg, UiSnapshot screen) throws Runner.StepFailed {
        if (screen == null || pkg == null) {
            failed(runner);
            throw new Runner.StepFailed("Текущий чат не виден. Откройте ИИ-приложение; новый чат не открыт.");
        }
        ProviderSignals signals = ProviderSignals.read(screen, pkg, "");
        // find() also samples the old window while Apps.launch is bringing this
        // provider forward. Its existing locator will keep waiting on that frame.
        if (signals.visible && (signals.generating || signals.thinking)) {
            failed(runner);
            throw new Runner.StepFailed("В текущем чате ещё идёт ответ. Дождитесь окончания; новый чат не открыт.");
        }
    }
}
