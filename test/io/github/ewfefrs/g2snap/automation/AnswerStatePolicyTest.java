package io.github.ewfefrs.g2snap.automation;

import static io.github.ewfefrs.g2snap.automation.AnswerStatePolicy.State.*;

public final class AnswerStatePolicyTest {
    private static int checks;

    private static AnswerStatePolicy policy() {
        return new AnswerStatePolicy(0, 300_000, "previous answer", 1);
    }

    private static void expect(AnswerStatePolicy.State wanted, AnswerStatePolicy.State actual,
                               String why) {
        checks++;
        if (actual != wanted) throw new AssertionError(why + ": expected " + wanted + ", got " + actual);
    }

    private static AnswerStatePolicy.State see(AnswerStatePolicy p, long now,
                                               boolean generating, boolean thinking,
                                               int copies, String digest) {
        return p.observe(now, true, generating, thinking, false, copies, digest, false);
    }

    public static void main(String[] args) {
        longThinkingDoesNotUseIdleTimeout();
        thinkingGapIsNotAnAnswer();
        ordinaryGenerationAndGap();
        completionMustBeStableAfterBusy();
        contentChangesKeepCompletionUnstable();
        staticThinkingCanFinishWithNewAnswer();
        streamingWithoutStopNeedsCompletionEvidence();
        immediateAnswerNeedsFreshCopyAndText();
        occupiedComposerNeverCompletes();
        hiddenWindowPausesIdleAndCompletion();
        oldMessagesDoNotComplete();
        realIdleTimesOut();
        progressResetsIdle();
        explicitErrorsNeedTwoVisibleSamples();
        staleErrorsCannotOverrideCurrentProgress();
        maximumWaitPreservesLongThinking();
        hiddenWindowStillHasOverallWaitLimit();
        nullAndEmptyContentDoNotComplete();
        System.out.println("AnswerStatePolicyTest: " + checks + " checks passed");
    }

    private static void longThinkingDoesNotUseIdleTimeout() {
        AnswerStatePolicy p = policy();
        for (int seconds = 0; seconds <= 720; seconds += 30) {
            expect(THINKING, see(p, seconds * 1000L, true, true, 1, "Thinking..."),
                    "12 minutes of static Thinking is activity, including the old 300-second deadline");
        }
    }

    private static void thinkingGapIsNotAnAnswer() {
        AnswerStatePolicy p = policy();
        expect(THINKING, see(p, 0, true, true, 1, "Reasoning text"), "thinking begins");
        expect(WAITING, see(p, 1000, false, false, 1, "Reasoning text"), "stop disappears briefly");
        expect(WAITING, see(p, 10_000, false, false, 1, "Reasoning text"), "quiet reasoning is not an answer");
        expect(THINKING, see(p, 11_000, true, true, 1, "Reasoning text"), "thinking resumes");
    }

    private static void ordinaryGenerationAndGap() {
        AnswerStatePolicy p = policy();
        expect(GENERATING, see(p, 0, true, false, 0, "A new answer"), "generation begins");
        expect(VERIFYING, see(p, 1000, false, false, 0, "A new answer"), "begin checking stop gap");
        expect(GENERATING, see(p, 2000, true, false, 0, "A new answer"), "generation resets the gap");
        expect(VERIFYING, see(p, 2500, false, false, 0, "A new answer"), "new completion interval");
        expect(VERIFYING, see(p, 3999, false, false, 0, "A new answer"), "offscreen Copy needs stable completion");
        expect(READY, see(p, 4000, false, false, 0, "A new answer"), "offscreen Copy can follow verified generation");
    }

    private static void completionMustBeStableAfterBusy() {
        AnswerStatePolicy p = policy();
        see(p, 0, true, false, 1, "Finished text");
        expect(GENERATING, see(p, 400_000, true, false, 1, "Finished text"), "static generation remains busy");
        expect(VERIFYING, see(p, 400_100, false, false, 1, "Finished text"), "text age cannot skip completion check");
        expect(VERIFYING, see(p, 401_599, false, false, 1, "Finished text"), "completion has its own clock");
        expect(READY, see(p, 401_600, false, false, 1, "Finished text"), "completion clock expires");
    }

    private static void contentChangesKeepCompletionUnstable() {
        AnswerStatePolicy p = policy();
        see(p, 0, true, false, 1, "First");
        see(p, 1000, false, false, 1, "First");
        expect(VERIFYING, see(p, 2000, false, false, 1, "First second"), "text still arriving restarts verification");
        expect(VERIFYING, see(p, 3499, false, false, 1, "First second"), "wait for final text stability");
        expect(READY, see(p, 3500, false, false, 1, "First second"), "stable final text");
    }

    private static void staticThinkingCanFinishWithNewAnswer() {
        AnswerStatePolicy p = policy();
        see(p, 0, false, true, 1, "Thinking text");
        expect(VERIFYING, see(p, 2000, false, false, 0, "Actual answer"), "new post-thinking answer starts verification");
        expect(READY, see(p, 3500, false, false, 0, "Actual answer"), "answer after Thinking is ready without visible Copy");
        AnswerStatePolicy q = policy();
        see(q, 0, true, true, 1, "An answer-looking thought");
        expect(VERIFYING, see(q, 2000, false, false, 2, "An answer-looking thought"), "new Copy gives separate completion evidence");
        expect(READY, see(q, 2500, false, false, 2, "An answer-looking thought"), "new Copy confirms completed content");
    }

    private static void streamingWithoutStopNeedsCompletionEvidence() {
        AnswerStatePolicy p = new AnswerStatePolicy(0, 1000, "old", 1);
        for (int i = 0; i < 10; i++) {
            expect(WAITING, see(p, i * 900L, false, false, 1, "Token " + i), "text growth alone is not completion");
        }
        expect(VERIFYING, see(p, 9000, false, false, 2, "Final answer"), "new Copy confirms unobserved generation");
        expect(READY, see(p, 9500, false, false, 2, "Final answer"), "fresh completed answer");
    }

    private static void immediateAnswerNeedsFreshCopyAndText() {
        AnswerStatePolicy p = policy();
        expect(VERIFYING, see(p, 100, false, false, 2, "Instant answer"), "instant answer candidate");
        expect(VERIFYING, see(p, 599, false, false, 2, "Instant answer"), "Copy must stabilize");
        expect(READY, see(p, 600, false, false, 2, "Instant answer"), "instant answer ready after 500 ms");
    }

    private static void occupiedComposerNeverCompletes() {
        AnswerStatePolicy p = policy();
        expect(WAITING, p.observe(0, true, false, false, true, 2, "Instant answer", false), "draft blocks completion");
        expect(WAITING, p.observe(3000, true, false, false, true, 2, "Instant answer", false), "old Copy beside draft is unsafe");
        expect(VERIFYING, see(p, 4000, false, false, 2, "Instant answer"), "empty composer starts verification");
        expect(READY, see(p, 4500, false, false, 2, "Instant answer"), "empty composer and stable completion");
    }

    private static void hiddenWindowPausesIdleAndCompletion() {
        AnswerStatePolicy p = new AnswerStatePolicy(0, 5000, "old", 1);
        see(p, 0, false, false, 1, "old");
        expect(APP_HIDDEN, p.observe(1000, false, false, false, false, 99, "Some other app", true), "hidden window is not provider evidence");
        expect(APP_HIDDEN, p.observe(101_000, false, false, false, false, 99, "Some other app", true), "hidden interval does not time out");
        expect(WAITING, see(p, 102_000, false, false, 1, "old"), "return from another app keeps original baseline");
        expect(WAITING, see(p, 106_999, false, false, 1, "old"), "visible idle time resumes");
        expect(IDLE_TIMEOUT, see(p, 107_000, false, false, 1, "old"), "only observed visible idle accumulates");

        AnswerStatePolicy q = policy();
        see(q, 0, false, false, 2, "new");
        expect(APP_HIDDEN, q.observe(100, false, false, false, false, 0, "", false), "app hides during verification");
        expect(VERIFYING, see(q, 5000, false, false, 2, "new"), "hidden time cannot certify completion");
        expect(READY, see(q, 5500, false, false, 2, "new"), "fresh visible verification completes");
    }

    private static void oldMessagesDoNotComplete() {
        AnswerStatePolicy p = policy();
        expect(WAITING, see(p, 0, false, false, 1, "previous answer"), "old copy and old answer");
        expect(WAITING, see(p, 2000, false, false, 2, "previous answer"), "copy count alone is insufficient");
        expect(WAITING, see(p, 4000, false, false, 1, "Different visible fragment"), "viewport change without cycle evidence is insufficient");
        AnswerStatePolicy q = policy();
        see(q, 0, true, false, 1, "previous answer");
        expect(WAITING, see(q, 5000, false, false, 1, "previous answer"), "busy must not certify unchanged old answer");
    }

    private static void realIdleTimesOut() {
        AnswerStatePolicy p = policy();
        see(p, 0, false, false, 1, "previous answer");
        expect(WAITING, see(p, 299_999, false, false, 1, "previous answer"), "idle before deadline");
        expect(IDLE_TIMEOUT, see(p, 300_000, false, false, 1, "previous answer"), "idle at deadline");
    }

    private static void progressResetsIdle() {
        AnswerStatePolicy p = new AnswerStatePolicy(0, 5000, "old", 0);
        see(p, 0, false, false, 0, "old");
        expect(WAITING, see(p, 4999, false, false, 0, "partial"), "progress resets idle clock");
        expect(WAITING, see(p, 9998, false, false, 0, "partial"), "new idle interval");
        expect(IDLE_TIMEOUT, see(p, 9999, false, false, 0, "partial"), "stalled partial answer times out without false completion");
    }

    private static void explicitErrorsNeedTwoVisibleSamples() {
        AnswerStatePolicy p = policy();
        expect(WAITING, p.observe(0, true, false, false, false, 1, "previous answer", true), "first explicit error may be a transient frame");
        expect(PROVIDER_ERROR, p.observe(250, true, false, false, false, 1, "previous answer", true), "confirmed provider error");
        AnswerStatePolicy q = policy();
        q.observe(0, true, false, false, false, 1, "previous answer", true);
        see(q, 250, false, false, 1, "previous answer");
        expect(WAITING, q.observe(500, true, false, false, false, 1, "previous answer", true), "error samples must be consecutive");
    }

    private static void staleErrorsCannotOverrideCurrentProgress() {
        AnswerStatePolicy p = policy();
        expect(THINKING, p.observe(0, true, true, true, false, 1, "Thinking", true),
                "old error beside current Thinking does not cancel work");
        expect(THINKING, p.observe(250, true, true, true, false, 1, "Thinking", true),
                "repeated old error cannot override positive Thinking");
        expect(GENERATING, p.observe(500, true, true, false, false, 1, "Actual answer", true),
                "old error cannot override generation either");
        expect(WAITING, p.observe(750, true, false, false, false, 1, "Actual answer", true),
                "error confirmation begins only after activity stops");
        expect(PROVIDER_ERROR, p.observe(1000, true, false, false, false, 1, "Actual answer", true),
                "actual persistent idle error still stops waiting");

        AnswerStatePolicy q = policy();
        expect(WAITING, q.observe(0, true, false, false, false, 1, "Token 1", true),
                "text progress resets stale error confirmation without a Stop control");
        expect(WAITING, q.observe(250, true, false, false, false, 1, "Token 1 2", true),
                "continued streaming is positive progress despite an old error");
        expect(WAITING, q.observe(500, true, false, false, false, 1, "Token 1 2", true),
                "first idle error sample follows progress");
        expect(PROVIDER_ERROR, q.observe(750, true, false, false, false, 1, "Token 1 2", true),
                "two idle error samples confirm a real stalled provider error");
    }

    private static void maximumWaitPreservesLongThinking() {
        AnswerStatePolicy p = policy();
        see(p, 0, true, true, 1, "Thinking");
        expect(THINKING, see(p, 1_799_999, true, true, 1, "Thinking"), "30-minute ceiling is deliberate and independent of idle timeout");
        expect(LONG_WAIT, see(p, 1_800_000, true, true, 1, "Thinking"), "ceiling returns a distinct state, never a fake answer");
    }

    private static void hiddenWindowStillHasOverallWaitLimit() {
        AnswerStatePolicy p = policy();
        see(p, 0, true, true, 1, "Thinking");
        expect(APP_HIDDEN, p.observe(1000, false, false, false, false, 0, "", false),
                "hidden provider remains paused before the overall limit");
        expect(APP_HIDDEN, p.observe(1_799_999, false, false, false, false, 0, "", false),
                "hidden provider may wait until the overall limit");
        expect(LONG_WAIT, p.observe(1_800_000, false, false, false, false, 0, "", false),
                "hidden provider must stop waiting at 30 minutes to release the wake lock");
    }

    private static void nullAndEmptyContentDoNotComplete() {
        AnswerStatePolicy p = new AnswerStatePolicy(0, 300_000, null, 0);
        see(p, 0, true, false, 0, null);
        expect(WAITING, see(p, 5000, false, false, 1, ""), "empty UI cannot be an answer");
        expect(WAITING, see(p, 6000, false, false, 1, "  "), "whitespace cannot be an answer");
    }
}
