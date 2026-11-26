package io.github.ewfefrs.g2snap.automation;
public final class Runner {
    static final class Found {
        public Found(LiveSnapshot live, io.github.ewfefrs.g2snap.core.UiNode node) {}
        public LiveSnapshot getLive() { return null; }
    }
    public static Object access$find(Runner r, long timeout, long poll, boolean stable, kotlin.jvm.functions.Function1 locate, kotlin.coroutines.Continuation c) { return null; }
    public static void access$dump(Runner r, io.github.ewfefrs.g2snap.core.UiSnapshot s, String label) {}
    static final class SendCheck { public SendCheck(String unsent, boolean confirmed) {} }
    public static Object access$capture(Runner r, kotlin.coroutines.Continuation c) { return null; }
    public final Object copyAnswerOriginal(String p, String t, io.github.ewfefrs.g2snap.core.UiSnapshot s, kotlin.coroutines.Continuation c) { return null; }
    public final Object stepOrig(String t, kotlin.jvm.functions.Function1 f, kotlin.coroutines.Continuation c) { return null; }
    static final class StepFailed extends Exception { public StepFailed(String m) { super(m); } }
}
