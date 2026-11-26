package io.github.ewfefrs.g2snap.glasses;

/**
 * Drops an identical glasses event (same kind, type and index) that repeats within a short window:
 * the firmware may report one touch several times. Single-threaded (the glasses-UI thread).
 */
final class EventGuard {
    private int kind = -1, type = -1, index = Integer.MIN_VALUE;
    private long at;

    /** True if the event is new; false if the same event came less than windowMs ago. */
    boolean accept(int kind, int type, int index, long now, long windowMs) {
        boolean same = kind == this.kind && type == this.type && index == this.index && now - at < windowMs;
        if (same) return false;
        this.kind = kind; this.type = type; this.index = index; at = now;
        return true;
    }
}
