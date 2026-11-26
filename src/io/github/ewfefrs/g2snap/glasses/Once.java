package io.github.ewfefrs.g2snap.glasses;

import java.util.concurrent.atomic.AtomicBoolean;

/**
 * A latch that is armed while the link is live and fires at most once per arming, even
 * when both temples report their drop at the same moment from different binder threads.
 */
final class Once {
    private final AtomicBoolean armed = new AtomicBoolean();

    /** The link came up: the next {@link #fire()} wins. */
    void arm() { armed.set(true); }

    /** Exactly one caller per arming gets true; it also disarms. */
    boolean fire() { return armed.compareAndSet(true, false); }

    /** Our own disconnect: no later drop may fire. */
    void disarm() { armed.set(false); }

    boolean armed() { return armed.get(); }
}
