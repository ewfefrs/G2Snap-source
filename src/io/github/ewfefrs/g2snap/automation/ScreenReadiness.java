package io.github.ewfefrs.g2snap.automation;

import android.content.Context;
import android.hardware.display.DisplayManager;
import android.view.Display;

/** A phone can be interactive while proximity has physically switched its panel off. */
public final class ScreenReadiness {
    private ScreenReadiness() {}

    public static boolean displayOn(Context context) {
        DisplayManager manager = (DisplayManager) context.getSystemService(Context.DISPLAY_SERVICE);
        Display display = manager == null ? null : manager.getDisplay(Display.DEFAULT_DISPLAY);
        if (display == null) return true; // Preserve the original power/keyguard checks if unknown.
        int state = display.getState();
        return state == Display.STATE_ON || state == Display.STATE_UNKNOWN;
    }
}
