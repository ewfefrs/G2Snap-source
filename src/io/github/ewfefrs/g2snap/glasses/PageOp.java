package io.github.ewfefrs.g2snap.glasses;

/**
 * How {@link GlassesLink#text} gets a text onto the lens: CREATE the EvenHub page when none is open,
 * REBUILD it when another page type (native list, picture grid) is on screen, else UPDATE the open
 * text container in place ({@link Proto#textUpdate}), which does not flicker. Pure, no Android types.
 * <p>It is not verified that an UPDATE with shorter content clears the old tail, so a text that is
 * shorter (in UTF-8 bytes) than the one on the page is sent as a REBUILD.
 */
enum PageOp {
    CREATE, REBUILD, UPDATE;

    /** Page types as GlassesLink tracks them (0: none yet, or the firmware closed the page). */
    static final int NONE = 0, LIST = 1, TEXT = 2, IMAGES = 3;

    static PageOp forText(boolean pageOpen, int mode) {
        if (!pageOpen) return CREATE;
        return mode == TEXT ? UPDATE : REBUILD;
    }

    /** As {@link #forText(boolean, int)}, but a text shorter than the last one on the page (bytes) is a REBUILD. */
    static PageOp forText(boolean pageOpen, int mode, int lastBytes, int newBytes) {
        PageOp op = forText(pageOpen, mode);
        return op == UPDATE && newBytes < lastBytes ? REBUILD : op;
    }
}
