package io.github.ewfefrs.g2snap.glasses;

/**
 * How {@link GlassesLink#text} gets a text onto the lens: CREATE the EvenHub page when none is open,
 * REBUILD it when another page type (native list, picture grid) is on screen, else UPDATE the open
 * text container in place ({@link Proto#textUpdate}), which does not flicker. Pure, no Android types.
 */
enum PageOp {
    CREATE, REBUILD, UPDATE;

    /** Page types as GlassesLink tracks them (0: none yet). */
    static final int NONE = 0, LIST = 1, TEXT = 2, IMAGES = 3;

    static PageOp forText(boolean pageOpen, int mode) {
        if (!pageOpen) return CREATE;
        return mode == TEXT ? UPDATE : REBUILD;
    }
}
