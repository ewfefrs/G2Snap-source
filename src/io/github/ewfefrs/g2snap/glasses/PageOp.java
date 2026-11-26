package io.github.ewfefrs.g2snap.glasses;

import java.nio.charset.StandardCharsets;

/**
 * How {@link GlassesLink#text} gets a text onto the lens: CREATE the EvenHub page when none is open,
 * REBUILD it when another page type (native list, picture grid) is on screen, else UPDATE the open
 * text container in place ({@link Proto#textUpdate}), which does not flicker. Pure, no Android types.
 * <p>It is not verified that an UPDATE with shorter content clears the old tail, so a text that is
 * shorter (in UTF-8 bytes) than the one on the page is padded with trailing ASCII spaces to the old
 * byte length ({@link #padded}); only if that would pass the char limit is it a REBUILD.
 */
enum PageOp {
    CREATE, REBUILD, UPDATE;

    /** Page types as GlassesLink tracks them (0: none yet, or the firmware closed the page). */
    static final int NONE = 0, LIST = 1, TEXT = 2, IMAGES = 3;

    static PageOp forText(boolean pageOpen, int mode) {
        if (!pageOpen) return CREATE;
        return mode == TEXT ? UPDATE : REBUILD;
    }

    /**
     * The content for an UPDATE over a text of lastBytes UTF-8 bytes: body itself when it is not shorter,
     * else body + trailing ASCII spaces up to lastBytes (invisible, so no old tail stays and nothing
     * flickers). Null when the padded text would pass maxChars chars: then REBUILD instead.
     */
    static String padded(String body, int lastBytes, int maxChars) {
        String b = body == null ? "" : body;
        int missing = lastBytes - b.getBytes(StandardCharsets.UTF_8).length;
        if (missing <= 0) return b;
        if (b.length() + missing > maxChars) return null;
        StringBuilder sb = new StringBuilder(b.length() + missing).append(b);
        for (int i = 0; i < missing; i++) sb.append(' ');
        return sb.toString();
    }
}
