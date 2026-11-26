package io.github.ewfefrs.g2snap;

import android.graphics.Rect;
import android.hardware.camera2.CameraCharacteristics;
import android.util.Log;
import android.util.Size;
import android.util.SizeF;
import android.widget.TextView;
import android.widget.Toast;
import android.view.View;
import androidx.camera.camera2.interop.Camera2CameraInfo;
import androidx.camera.core.Camera;
import androidx.camera.core.CameraInfo;
import androidx.camera.core.CameraSelector;
import androidx.camera.core.ImageCapture;
import androidx.camera.core.UseCase;
import androidx.camera.core.ZoomState;
import androidx.camera.lifecycle.ProcessCameraProvider;
import androidx.lifecycle.LifecycleOwner;
import com.google.common.util.concurrent.ListenableFuture;
import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.util.List;
import java.util.WeakHashMap;

/** A small binding adapter: the original preview/capture pair always changes lenses together. */
public final class ZoomCamera {
    private static final String TAG = "G2SnapFix";
    private static final WeakHashMap<MainActivity, Session> sessions = new WeakHashMap<>();
    /** Magnification selected when the app (a new MainActivity) starts. Unsupported
     * devices clamp it to their real minimum (1× without a wide lens). */
    static float startupZoom = .6f;
    private static float wanted = startupZoom;

    private ZoomCamera() {}
    public static float wanted() { return wanted; }

    /** Exact replacement for the inspected ProcessCameraProvider varargs binding call. */
    public static Camera bind(ProcessCameraProvider provider, LifecycleOwner owner,
                              CameraSelector selector, UseCase[] useCases) {
        MainActivity act = (MainActivity) owner;
        // A provider future may complete after this Activity has been replaced. This
        // check must precede the global unbind, otherwise it detaches the new owner.
        if (act.isDestroyed() || act.isFinishing()) {
            throw new IllegalStateException("Camera owner is no longer available");
        }
        Session s = sessions.get(act);
        if (s == null) {
            s = new Session(act);
            sessions.put(act, s);
        }
        s.invalidateZoom(); // Old completion must be stale before the global unbind.
        provider.unbindAll();
        s.provider = provider;
        s.originalSelector = selector;
        s.cases = useCases;
        s.camera = null; // The guarded startup above has unbound the previous camera.
        s.discover();
        s.apply(wanted);
        return s.camera;
    }

    public static boolean supportsHalf(MainActivity act) {
        Session s = sessions.get(act);
        return s != null && s.half();
    }

    public static boolean supportsPointSix(MainActivity act) {
        Session s = sessions.get(act);
        return s != null && s.pointSix();
    }

    public static float minimum(MainActivity act) {
        Session s = sessions.get(act);
        return s == null ? 1f : s.minimum();
    }

    public static float maximum(MainActivity act) {
        Session s = sessions.get(act);
        ZoomState z = s == null ? null : state(s.main);
        return z == null ? 1f : Math.max(1f, Math.min(10f, z.getMaxZoomRatio()));
    }

    public static float setZoom(MainActivity act, float requested) {
        Session s = sessions.get(act);
        if (s != null) s.apply(requested);
        return wanted;
    }

    public static void observe(MainActivity act, Runnable changed) {
        Session s = sessions.get(act);
        if (s == null) { s = new Session(act); sessions.put(act, s); }
        s.changed = new WeakReference<>(changed);
    }

    public static boolean hasZoomError(MainActivity act) {
        Session s = sessions.get(act);
        return s != null && s.zoomError;
    }

    public static boolean canCycleFlash(MainActivity act) {
        Session s = sessions.get(act);
        return s == null || s.camera == null || s.camera.getCameraInfo().hasFlashUnit();
    }

    public static void release(MainActivity act) {
        Session s = sessions.remove(act);
        if (s != null) { s.cancelCapture(); s.invalidateZoom(); }
    }

    public static void cancelPendingCapture(MainActivity act) {
        Session s = sessions.get(act);
        if (s != null) s.cancelCapture();
    }

    /** The native capture silently returned while its asynchronous startup was pending.
     * Remember one foreground shutter request, not a burst, and expire it after 15s.
     */
    public static boolean beforeCapture(MainActivity act) {
        if (act.isDestroyed() || act.isFinishing() || !act.hasWindowFocus()) return false;
        Session s = sessions.get(act);
        if (s == null) { s = new Session(act); sessions.put(act, s); }
        try {
            if (s.camera != null && s.zoomReady() && field("imageCapture").get(act) != null) return true;
            if (s.pendingCapture) return false;
            View button = (View) field("shutter").get(act);
            if (button == null) return false;
            s.pendingCapture = true;
            s.captureButton = new WeakReference<>(button);
            s.captureDescription = button.getContentDescription();
            button.setEnabled(false);
            button.setAlpha(.5f);
            button.setContentDescription("Камера запускается. Снимок ожидает готовности.");
            button.postDelayed(s.captureTimeout, 15_000);
            Toast.makeText(act, "Камера запускается — снимок будет сделан после готовности.", Toast.LENGTH_SHORT).show();
            Log.i(TAG, "camera shutter waiting for startup");
            // Activation may occur after all bounded onResume retries. A new user
            // shutter gets one fresh confirmation, never an endless background loop.
            if (s.camera != null && s.zoomError && s.zoomFuture == null) {
                try { s.apply(wanted, false); }
                catch (RuntimeException failure) {
                    s.zoomError = true;
                    s.cancelCapture();
                    Log.w(TAG, "camera shutter zoom confirmation failed", failure);
                    Toast.makeText(act, "Камера ещё не готова. Повторите снимок.", Toast.LENGTH_SHORT).show();
                }
                s.changed();
            }
        } catch (ReflectiveOperationException failure) {
            Log.w(TAG, "camera shutter startup guard", failure);
            s.cancelCapture();
        }
        return false;
    }

    private static ZoomState state(CameraInfo info) {
        try {
            Object z = info.getZoomState().getValue();
            return z instanceof ZoomState ? (ZoomState) z : null;
        } catch (RuntimeException e) { return null; }
    }

    private static Field field(String name) throws ReflectiveOperationException {
        Field f = MainActivity.class.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }

    private static float[] optics(CameraInfo info) {
        try {
            Camera2CameraInfo c = Camera2CameraInfo.from(info);
            float[] focal = c.getCameraCharacteristic(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS);
            SizeF physical = c.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_PHYSICAL_SIZE);
            Size pixels = c.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_PIXEL_ARRAY_SIZE);
            Rect active = c.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE);
            if (focal == null || focal.length == 0 || physical == null || pixels == null
                    || active == null || pixels.getWidth() <= 0 || active.width() <= 0
                    || active.width() > pixels.getWidth()) return null;
            return new float[]{focal[0], physical.getWidth() * active.width() / pixels.getWidth()};
        } catch (RuntimeException e) { return null; }
    }

    private static final class Session {
        final WeakReference<MainActivity> owner;
        ProcessCameraProvider provider;
        CameraSelector originalSelector;
        UseCase[] cases;
        CameraInfo main, wide, selected;
        Camera camera;
        float wideRatio = Float.NaN;
        boolean wideFailed;
        Integer savedFlash;
        long zoomEpoch;
        float confirmedZoom = 1f;
        boolean zoomError;
        ListenableFuture zoomFuture;
        WeakReference<Runnable> changed;
        boolean pendingCapture;
        WeakReference<View> captureButton;
        CharSequence captureDescription;
        final Runnable captureTimeout = new Runnable() {
            @Override public void run() {
                if (!pendingCapture) return;
                MainActivity act = owner.get();
                cancelCapture();
                Log.i(TAG, "camera pending shutter expired");
                if (act != null && !act.isDestroyed() && act.hasWindowFocus()) {
                    Toast.makeText(act, "Камера ещё не готова. Повторите снимок.", Toast.LENGTH_SHORT).show();
                }
            }
        };
        final Runnable captureWhenReady = new Runnable() {
            @Override public void run() {
                if (!pendingCapture) return;
                MainActivity act = owner.get();
                if (act == null || act.isDestroyed() || act.isFinishing() || !act.hasWindowFocus()) {
                    cancelCapture();
                    return;
                }
                if (camera == null || !zoomReady()) return;
                cancelCapture(); // Clear ownership before native capture; never deliver twice.
                try {
                    java.lang.reflect.Method capture = MainActivity.class.getDeclaredMethod("capture");
                    capture.setAccessible(true);
                    Log.i(TAG, "camera delivering pending shutter");
                    capture.invoke(act);
                } catch (ReflectiveOperationException failure) {
                    Log.w(TAG, "camera pending shutter failed", failure);
                    Toast.makeText(act, "Не удалось сделать снимок. Повторите вручную.", Toast.LENGTH_SHORT).show();
                }
            }
        };

        Session(MainActivity act) {
            owner = new WeakReference<>(act);
            // One session per Activity: every app launch starts at the default zoom, while
            // leaving for DeepSeek/Even and returning keeps the user's choice.
            wanted = startupZoom;
        }

        boolean zoomReady() { return zoomFuture == null && !zoomError; }

        void invalidateZoom() {
            zoomEpoch++;
            ListenableFuture previous = zoomFuture;
            zoomFuture = null;
            if (previous != null && !previous.isDone()) previous.cancel(false);
        }

        void changed() {
            Runnable callback = changed == null ? null : changed.get();
            if (callback != null) callback.run();
        }

        void dispatchCapture() {
            View button = captureButton == null ? null : captureButton.get();
            if (pendingCapture && button != null) button.post(captureWhenReady);
        }

        void cancelCapture() {
            pendingCapture = false;
            View button = captureButton == null ? null : captureButton.get();
            if (button != null) {
                button.removeCallbacks(captureTimeout);
                button.removeCallbacks(captureWhenReady);
                button.setEnabled(true);
                button.setAlpha(1f);
                button.setContentDescription(captureDescription);
            }
            captureButton = null;
            captureDescription = null;
        }

        void publishCamera(MainActivity act) throws ReflectiveOperationException {
            field("camera").set(act, camera);
            for (UseCase useCase : cases) {
                if (useCase instanceof ImageCapture) field("imageCapture").set(act, useCase);
            }
            dispatchCapture();
        }

        void discover() {
            main = wide = null;
            wideRatio = Float.NaN;
            try {
                List<CameraInfo> infos = provider.getAvailableCameraInfos();
                List<CameraInfo> defaults = originalSelector.filter(infos);
                if (defaults.isEmpty()) return;
                main = defaults.get(0);
                float[] primary = optics(main);
                for (CameraInfo info : infos) {
                    try {
                        Camera2CameraInfo c = Camera2CameraInfo.from(info);
                        Log.i(TAG, "zoom camera id=" + c.getCameraId() + " facing=" + info.getLensFacing()
                                + " intrinsic=" + info.getIntrinsicZoomRatio());
                        if (wideFailed || info == main || info.getLensFacing() != CameraSelector.LENS_FACING_BACK
                                || primary == null) continue;
                        float[] o = optics(info);
                        if (o == null) continue;
                        float ratio = ZoomPolicy.relativeMagnification(o[0], o[1], primary[0], primary[1]);
                        ZoomState z = state(info);
                        if (z != null && (ZoomPolicy.supportsHalf(1f, 1f, ratio,
                                z.getMinZoomRatio(), z.getMaxZoomRatio())
                                || ZoomPolicy.supportsPointSix(1f, 1f, ratio,
                                z.getMinZoomRatio(), z.getMaxZoomRatio()))
                                && (wide == null || Math.abs(ratio - .5f) < Math.abs(wideRatio - .5f))) {
                            wide = info;
                            wideRatio = ratio;
                            Log.i(TAG, "zoom wide id=" + c.getCameraId() + " effectiveMagnification=" + ratio);
                        }
                    } catch (RuntimeException e) { Log.w(TAG, "zoom camera metadata", e); }
                }
            } catch (RuntimeException e) { Log.w(TAG, "zoom discovery", e); }
        }

        boolean half() {
            ZoomState m = state(main), w = state(wide);
            return m != null && ZoomPolicy.supportsHalf(m.getMinZoomRatio(), m.getMaxZoomRatio(),
                    wideFailed ? Float.NaN : wideRatio, w == null ? 1f : w.getMinZoomRatio(),
                    w == null ? 1f : w.getMaxZoomRatio());
        }

        boolean pointSix() {
            ZoomState m = state(main), w = state(wide);
            return m != null && ZoomPolicy.supportsPointSix(m.getMinZoomRatio(), m.getMaxZoomRatio(),
                    wideFailed ? Float.NaN : wideRatio, w == null ? 1f : w.getMinZoomRatio(),
                    w == null ? 1f : w.getMaxZoomRatio());
        }

        float minimum() { return half() ? .5f : pointSix() ? .6f : 1f; }

        void apply(float requested) { apply(requested, true); }

        void apply(float requested, boolean recoverAsync) {
            MainActivity act = owner.get();
            if (act == null || provider == null || cases == null) return;
            zoomEpoch++; // Invalidate before unbind/control can synchronously cancel an old future.
            if (!ZoomPolicy.positive(requested)) requested = 1f;
            float lowest = minimum();
            requested = Math.max(lowest, Math.min(maximum(act), requested));
            ZoomState m = state(main);
            boolean logical = m != null && m.getMinZoomRatio() <= Math.max(.5f, requested);
            CameraInfo target = requested < 1f && !logical && lowest < 1f ? wide : main;
            float ratio = target != null && target == wide ? wideRatio : 1f;
            CameraInfo previous = selected;
            float previousWanted = confirmedZoom;
            try {
                // Resolve the focus/capture camera field before unbinding anything.
                field("camera");
                if (camera == null || selected != target) {
                    if (camera != null) provider.unbindAll();
                    camera = provider.bindToLifecycle((LifecycleOwner) act,
                            target == null ? originalSelector : target.getCameraSelector(), cases);
                    selected = target;
                    publishCamera(act);
                }
                flash(act);
                ZoomState z = state(camera.getCameraInfo());
                if (z != null) {
                    float nativeZoom = ZoomPolicy.digitalZoom(requested, ratio,
                            z.getMinZoomRatio(), z.getMaxZoomRatio());
                    if (ZoomPolicy.positive(nativeZoom)) {
                        requestZoom(act, nativeZoom, ratio, recoverAsync);
                        if (previous != selected || requested == .5f || requested == .6f) {
                            Log.i(TAG, "zoom effectiveMagnification=" + wanted
                                    + " nativeDigitalZoom=" + nativeZoom + " lensMagnification=" + ratio);
                        }
                    }
                }
            } catch (Exception e) {
                Log.w(TAG, "zoom bind/apply; restoring camera", e);
                // Restoring a different crop must not release an already queued
                // shutter. Cancel before publishing or confirming the rollback.
                if (pendingCapture) {
                    cancelCapture();
                    if (!act.isDestroyed() && !act.isFinishing() && act.hasWindowFocus()) {
                        Toast.makeText(act, "Не удалось применить увеличение. Снимок отменён — повторите после восстановления камеры.",
                                Toast.LENGTH_SHORT).show();
                    }
                }
                if (wide != null && target == wide) wideFailed = true;
                // A failed wide binding cannot leave preview/capture detached. Restore the old
                // lens when possible; an initial/resume failure returns to the original rear lens.
                CameraInfo restore = previous != null && previous != target ? previous : main;
                try {
                    provider.unbindAll();
                    camera = provider.bindToLifecycle((LifecycleOwner) act,
                            restore == null ? originalSelector : restore.getCameraSelector(), cases);
                    selected = restore;
                    publishCamera(act);
                    flash(act);
                    float restoredRatio = restore != null && restore == wide ? wideRatio : 1f;
                    ZoomState z = state(camera.getCameraInfo());
                    if (z != null) {
                        float nativeZoom = ZoomPolicy.digitalZoom(previousWanted, restoredRatio,
                                z.getMinZoomRatio(), z.getMaxZoomRatio());
                        requestZoom(act, nativeZoom, restoredRatio, false);
                    }
                } catch (Exception rollback) {
                    camera = null;
                    try { field("camera").set(act, null); } catch (ReflectiveOperationException ignored) {}
                    throw new IllegalStateException("Unable to restore camera after lens change", rollback);
                }
            }
        }

        void requestZoom(MainActivity act, float digital, float ratio, boolean recoverAsync) {
            final Camera requestedCamera = camera;
            final long epoch = ++zoomEpoch;
            final float effective = digital * ratio;
            wanted = effective; // User intent; only future success makes it confirmed.
            final ListenableFuture future = requestedCamera.getCameraControl().setZoomRatio(digital);
            if (future == null) throw new IllegalStateException("Camera returned no zoom result");
            zoomFuture = future;
            future.addListener(() -> {
                MainActivity current = owner.get();
                if (current == null || current.isDestroyed() || current.isFinishing()
                        || sessions.get(current) != this || camera != requestedCamera || epoch != zoomEpoch) return;
                zoomFuture = null;
                try {
                    future.get(); // Listener runs only after completion, never blocks the UI.
                    confirmedZoom = effective;
                    wanted = effective;
                    zoomError = false;
                    dispatchCapture();
                } catch (Exception failure) {
                    if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
                    zoomError = true;
                    boolean cancelledShutter = pendingCapture;
                    if (cancelledShutter) cancelCapture();
                    Log.w(TAG, "zoom asynchronous request rejected", failure);
                    // A background/closed camera is not a reason to reopen it. Keep the
                    // requested value for onResume, but do not treat it as capture-ready.
                    if (!current.hasWindowFocus()) return;
                    wanted = confirmedZoom;
                    if (cancelledShutter || recoverAsync) {
                        Toast.makeText(current, cancelledShutter
                                        ? "Не удалось применить увеличение. Снимок отменён — повторите после восстановления камеры."
                                        : "Не удалось применить увеличение. Восстанавливаем камеру.",
                                Toast.LENGTH_SHORT).show();
                    }
                    if (recoverAsync) {
                        try { apply(confirmedZoom, false); }
                        catch (RuntimeException rollback) {
                            zoomError = true;
                            Log.w(TAG, "zoom asynchronous recovery failed", rollback);
                        }
                    }
                }
                changed();
            }, act.getMainExecutor());
        }

        void flash(MainActivity act) throws ReflectiveOperationException {
            Field mode = field("flashMode");
            boolean available = camera.getCameraInfo().hasFlashUnit();
            int requested = mode.getInt(act);
            if (!available) {
                if (savedFlash == null) savedFlash = requested;
                requested = ImageCapture.FLASH_MODE_OFF;
                mode.setInt(act, requested);
            } else if (savedFlash != null) {
                requested = savedFlash;
                mode.setInt(act, requested);
                savedFlash = null;
            }
            for (UseCase useCase : cases) {
                if (useCase instanceof ImageCapture) ((ImageCapture) useCase).setFlashMode(requested);
            }
            TextView button = (TextView) field("flashBtn").get(act);
            if (button != null) {
                button.setEnabled(available);
                button.setAlpha(available ? 1f : .4f);
            }
        }
    }
}
