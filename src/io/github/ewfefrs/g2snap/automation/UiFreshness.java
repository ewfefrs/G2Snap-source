package io.github.ewfefrs.g2snap.automation;

import android.accessibilityservice.AccessibilityService;
import android.os.Build;

/** Keep a cached invisible renderer from hiding a newly completed response. */
public final class UiFreshness {
    private UiFreshness() {}

    public static boolean descend(int depth) {
        // A rendering parent can be invisible in Android's tree while its virtual
        // response/Copy children are visible. Keep each child's own visibility;
        // do not prune the subtree based on the parent. The caller retains its budget.
        return depth < 90;
    }

    public static void beforeCapture(AccessibilityService service) {
        // Clear once per capture, not per node: prefetching still accelerates traversal.
        // This is a read-side cache only; app state and UI are not changed.
        if (service != null && Build.VERSION.SDK_INT >= 33) service.clearCache();
    }
}
