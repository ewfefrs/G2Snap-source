package io.github.ewfefrs.g2snap;

/** Camera-independent magnification policy. All ratios are relative to the default rear lens. */
public final class ZoomPolicy {
    private ZoomPolicy() {}

    static boolean positive(float v) { return Float.isFinite(v) && v > 0f; }

    public static float relativeMagnification(float focal, float activeWidth,
                                             float mainFocal, float mainActiveWidth) {
        if (!positive(focal) || !positive(activeWidth) || !positive(mainFocal)
                || !positive(mainActiveWidth)) return Float.NaN;
        float ratio = (focal / activeWidth) / (mainFocal / mainActiveWidth);
        return positive(ratio) ? ratio : Float.NaN;
    }

    public static boolean supportsHalf(float mainMin, float mainMax, float wideRatio,
                                       float wideMin, float wideMax) {
        if (positive(mainMin) && positive(mainMax) && mainMin <= .5f && mainMax >= .5f) return true;
        // Vendor "0.5" optics are rounded: SM-G780F measures about 0.522. Accept up to
        // 0.55 at the native minimum; the controller retains the actual magnification.
        return positive(wideRatio) && wideRatio < 1f && positive(wideMin)
                && positive(wideMax) && wideMax >= wideMin
                && wideRatio * wideMin <= .55f && wideRatio * wideMax >= .5f;
    }

    /** A real path to the 0.6× preset: logical sub-one range, or a wider rear lens whose
     * native zoom range covers 0.6 (SM-G780F: 0.522 lens × 1.15 digital). Never a crop of 1×. */
    public static boolean supportsPointSix(float mainMin, float mainMax, float wideRatio,
                                           float wideMin, float wideMax) {
        if (positive(mainMin) && positive(mainMax) && mainMin <= .6f && mainMax >= .6f) return true;
        // Vendor "0.6" optics may measure slightly above nominal; accept up to 0.61.
        return positive(wideRatio) && wideRatio < 1f && positive(wideMin)
                && positive(wideMax) && wideMax >= wideMin
                && wideRatio * wideMin <= .61f && wideRatio * wideMax >= .6f;
    }

    public static float digitalZoom(float requested, float lensRatio, float min, float max) {
        if (!positive(min) || !positive(max) || max < min) return Float.NaN;
        if (!positive(lensRatio)) return Float.NaN;
        if (!positive(requested)) requested = 1f;
        // The native range wins if a device's minimum itself exceeds the UI cap.
        float hi = Math.max(min, Math.min(max, 10f));
        return Math.max(min, Math.min(hi, requested / lensRatio));
    }
}
