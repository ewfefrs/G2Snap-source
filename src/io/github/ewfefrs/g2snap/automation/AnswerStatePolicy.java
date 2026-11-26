package io.github.ewfefrs.g2snap.automation;

/** Pure state policy; Android observation and actions live in the caller. */
public final class AnswerStatePolicy {
    public static final long LONG_WAIT_MS = 30L * 60L * 1000L;
    public static final long COMPLETION_STABLE_MS = 1500L;
    public static final long COPY_STABLE_MS = 500L;
    public enum State {
        WAITING, THINKING, GENERATING, VERIFYING, READY, APP_HIDDEN,
        IDLE_TIMEOUT, PROVIDER_ERROR, LONG_WAIT
    }

    private final long startedAt;
    private final long idleTimeoutMs;
    private final String baselineDigest;
    private final int baselineCopies;
    private long previousAt;
    private boolean previousVisible;
    private long idleElapsed;
    private String lastDigest;
    private int lastCopies;
    private boolean sawBusy;
    private boolean sawThinking;
    private String lastThinkingDigest;
    private long stableSince = -1L;
    private boolean verifyingCopy;
    private int errorSamples;
    private boolean sendConfirmed;

    /** A verified submission may finish before the first observation sees Stop. */
    public void sendConfirmed() { sendConfirmed = true; }

    /** Times must use the same monotonic clock as observe(), normally elapsedRealtime(). */
    public AnswerStatePolicy(long startedAt, long idleTimeoutMs,
                             String baselineDigest, int baselineCopies) {
        this.startedAt = startedAt;
        this.idleTimeoutMs = Math.max(1L, idleTimeoutMs);
        this.baselineDigest = clean(baselineDigest);
        this.baselineCopies = Math.max(0, baselineCopies);
        previousAt = startedAt;
        lastDigest = this.baselineDigest;
        lastCopies = this.baselineCopies;
    }

    public State observe(long now, boolean providerVisible, boolean generating,
                         boolean thinking, boolean composerOccupied, int copies,
                         String digest, boolean explicitError) {
        return observe(now, providerVisible, generating, thinking, composerOccupied,
                copies, digest, explicitError, copies > 0);
    }

    public State observe(long now, boolean providerVisible, boolean generating,
                         boolean thinking, boolean composerOccupied, int copies,
                         String digest, boolean explicitError, boolean latestCompletedCopy) {
        now = Math.max(previousAt, now);
        long elapsed = now - previousAt;
        boolean continuouslyVisible = previousVisible && providerVisible;
        previousAt = now;
        previousVisible = providerVisible;

        // The overall ceiling also bounds hidden-app waits and their retained wake lock.
        if (now - startedAt >= LONG_WAIT_MS) {
            stableSince = -1L;
            return State.LONG_WAIT;
        }

        // Never interpret another app's labels, Copy controls or text as provider progress.
        if (!providerVisible) {
            stableSince = -1L;
            errorSamples = 0;
            return State.APP_HIDDEN;
        }

        String currentDigest = clean(digest);
        copies = Math.max(0, copies);
        boolean textChanged = !currentDigest.equals(lastDigest);
        boolean copyChanged = copies != lastCopies;
        boolean progress = textChanged || copies > lastCopies;
        lastDigest = currentDigest;
        lastCopies = copies;

        if (generating || thinking || progress) idleElapsed = 0L;
        else if (continuouslyVisible) idleElapsed += elapsed;

        // Earlier failed messages can remain visible beside a new generation. Current
        // activity wins; only consecutive idle observations can confirm a provider error.
        errorSamples = explicitError && !generating && !thinking && !progress
                ? errorSamples + 1 : 0;
        if (errorSamples >= 2) {
            stableSince = -1L;
            return State.PROVIDER_ERROR;
        }
        if (thinking || generating) {
            sawBusy = true;
            stableSince = -1L;
            if (thinking) {
                sawThinking = true;
                lastThinkingDigest = currentDigest;
                return State.THINKING;
            }
            return State.GENERATING;
        }

        boolean freshText = !currentDigest.isEmpty() && !currentDigest.equals(baselineDigest);
        boolean freshCopy = latestCompletedCopy
                && (copies > baselineCopies || sendConfirmed && copies > 0) && freshText;
        // A hidden/throbbing Stop control can disappear between reasoning phases. The
        // exact last reasoning text must not become an answer merely because it is quiet.
        boolean answerAfterThinking = !sawThinking || !currentDigest.equals(lastThinkingDigest);
        boolean finishedCycle = sawBusy && freshText && answerAfterThinking
                && (copies == 0 || latestCompletedCopy);

        if (!composerOccupied && !explicitError && (freshCopy || finishedCycle)) {
            // Start this clock when busy actually disappears, even when the final text
            // has already been unchanged for minutes. Streaming changes restart it.
            if (stableSince < 0L || textChanged || copyChanged || verifyingCopy != freshCopy) {
                stableSince = now;
                verifyingCopy = freshCopy;
            }
            long needed = freshCopy ? COPY_STABLE_MS : COMPLETION_STABLE_MS;
            return now - stableSince >= needed ? State.READY : State.VERIFYING;
        }

        stableSince = -1L;
        return idleElapsed >= idleTimeoutMs ? State.IDLE_TIMEOUT : State.WAITING;
    }

    private static String clean(String digest) {
        return digest == null ? "" : digest.trim();
    }
}
