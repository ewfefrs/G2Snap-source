package io.github.ewfefrs.g2snap.glasses;

/**
 * When a bare system tap (sys type 0) is not a touch: the firmware sends one after a page change
 * (CREATE / REBUILD) and after every image fragment. {@link #after} opens a quiet window of ms from now;
 * {@link #hold} keeps it open (an image burst runs) until {@link #release}, which opens one more window.
 * Thread-safe (written on the link thread, read on a binder thread). Pure, no Android types.
 */
final class QuietWindow {
    static final long MS = 300;
    private long until = Long.MIN_VALUE;
    private boolean held;

    synchronized void after(long now, long ms) { until = Math.max(until, now + ms); }

    synchronized void hold() { held = true; }

    synchronized void release(long now, long ms) { held = false; after(now, ms); }

    /** True while a bare sys tap at now is to be dropped. */
    synchronized boolean quiet(long now) { return held || now < until; }
}
