package io.github.ewfefrs.g2snap.glasses;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Process singleton that owns the glasses: one {@link GlassesLink}, one {@link GlassesUi} and one
 * HandlerThread ("g2glasses-ui") on which every GlassesUi call runs (GlassesUi is single-threaded by
 * contract; link callbacks arrive on binder threads and the link thread and are posted here).
 * <p>Not an Android Service: the process already runs at high priority while G2 Snap's accessibility
 * service is bound, and a GATT client needs no foreground service. Watchers (the main-screen pill)
 * are told about state changes on the main thread.
 */
public final class GlassesService {
    static final String TAG = "G2SnapFix";
    static final String PREFS = "g2snap", LAST_RAW = "glasses_last_raw";
    private static final long DEBOUNCE_MS = 350;

    /** Main-thread notifications for the phone UI. */
    public interface Watcher {
        /**
         * State changed (connecting / connected / disconnected). stopEven: the last connect attempt failed
         * (no temples found, or a temple did not connect): the Even app most likely holds the glasses.
         */
        void changed(boolean stopEven);
    }

    private static volatile GlassesService instance;

    public static GlassesService get(Context c) {
        GlassesService s = instance;
        if (s != null) return s;
        synchronized (GlassesService.class) {
            if (instance == null) instance = new GlassesService(c.getApplicationContext());
            return instance;
        }
    }

    /** The singleton if it was ever created, else null (never creates it). */
    static GlassesService peek() { return instance; }

    public static void connect(Context c) { get(c).connectNow(); }

    public static void disconnect(Context c) { get(c).disconnectNow(); }

    public static boolean isConnected() {
        GlassesService s = instance;
        return s != null && s.link.connected();
    }

    public static boolean isConnecting() {
        GlassesService s = instance;
        return s != null && s.connecting;
    }

    /** Android 12+: "Nearby devices" (BLUETOOTH_SCAN + BLUETOOTH_CONNECT); earlier versions need nothing at runtime. */
    public static boolean permitted(Context c) {
        if (Build.VERSION.SDK_INT < 31) return true;
        return c.checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED
                && c.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    final Context app;
    private final Handler h, main = new Handler(Looper.getMainLooper());
    private final GlassesLink link;
    private final GlassesUi ui;
    private final CopyOnWriteArrayList<Watcher> watchers = new CopyOnWriteArrayList<>();
    private volatile boolean connecting;
    private volatile String status = "";
    /** Bumped whenever a connect attempt ends (success or failure). */
    private volatile int attemptsEnded;
    // ---- glasses-UI thread only
    private String pendingShow;
    private int lastGesture = -1, lastPick = -1;
    private long lastGestureAt, lastPickAt;

    private GlassesService(Context app) {
        this.app = app;
        HandlerThread t = new HandlerThread("g2glasses-ui");
        t.start();
        h = new Handler(t.getLooper());
        ui = new GlassesUi(new Out());
        link = new GlassesLink(app, new Events());
        final String saved = prefs().getString(LAST_RAW, null);
        if (saved != null) h.post(() -> ui.onAnswer(saved));   // remembered, offered as «Последний ответ»
    }

    private SharedPreferences prefs() { return app.getSharedPreferences(PREFS, 0); }

    public String status() { return status; }

    int attemptsEnded() { return attemptsEnded; }

    boolean connectedNow() { return link.connected(); }

    /** Starts a connect unless one runs or the link is up. False without Bluetooth permission. */
    public boolean connectNow() {
        if (!permitted(app)) {
            status = "Нет разрешения «Устройства поблизости»";
            notifyWatchers(false);
            return false;
        }
        if (link.connected() || connecting) return true;
        connecting = true;
        status = "Ищу очки…";
        notifyWatchers(false);
        link.connect();
        return true;
    }

    public void disconnectNow() {
        connecting = false;
        link.disconnect();
        h.post(ui::onDisconnected);
        notifyWatchers(false);
    }

    /**
     * Releases the temples and waits (≤ ms) until the release is done, so the Even app can take them
     * (Teleprompt). Returns at once if the link was never up. Not on the link thread.
     */
    boolean releaseForEven(long ms) {
        boolean wasUp = link.connected() || connecting;
        connecting = false;
        h.post(ui::onDisconnected);
        notifyWatchers(false);
        return !wasUp || link.disconnectAndWait(ms);
    }

    /** A fresh Claude answer (photo job, chat or resend): remembered; shown now, or as soon as the glasses connect. */
    void answer(final String raw) {
        if (raw == null) return;
        try { prefs().edit().putString(LAST_RAW, raw).apply(); } catch (RuntimeException ignored) {}
        h.post(() -> {
            ui.onAnswer(raw);
            pendingShow = link.connected() ? null : raw;
        });
    }

    /** An engine error for the glasses (chat or direct-mode job). */
    void error(final String message) {
        h.post(() -> ui.onError(message));
    }

    public void addWatcher(Watcher w) { watchers.addIfAbsent(w); }

    public void removeWatcher(Watcher w) { watchers.remove(w); }

    private void notifyWatchers(final boolean notFound) {
        main.post(() -> { for (Watcher w : watchers) w.changed(notFound); });
    }

    private final class Events implements GlassesLink.Listener {
        @Override public void status(String s) {
            status = s;
            Log.i(TAG, "glasses: " + s);
            notifyWatchers(false);
        }

        @Override public void failed(int kind) {
            connecting = false;
            attemptsEnded++;
            Log.i(TAG, "glasses: connect failed, kind " + kind);
            notifyWatchers(kind != GlassesLink.FAIL_BLUETOOTH);
        }

        @Override public void gesture(final int type) {
            h.post(() -> {
                long now = SystemClock.uptimeMillis();
                if (type == lastGesture && now - lastGestureAt < DEBOUNCE_MS) return;   // one touch, several events
                lastGesture = type; lastGestureAt = now;
                ui.onGesture(type);
            });
        }

        @Override public void menuPick(final int index) {
            h.post(() -> {
                long now = SystemClock.uptimeMillis();
                if (index == lastPick && now - lastPickAt < DEBOUNCE_MS) return;
                lastPick = index; lastPickAt = now;
                ui.onMenuPick(index);            // menu item or chat key: GlassesUi routes by screen
            });
        }

        @Override public void ready() {
            connecting = false;
            attemptsEnded++;
            h.post(() -> {
                ui.onConnected();
                if (pendingShow != null) {           // an answer arrived while the glasses were away
                    String raw = pendingShow;
                    pendingShow = null;
                    ui.onAnswer(raw);
                }
            });
            notifyWatchers(false);
        }

        @Override public void lost() {
            connecting = false;
            h.post(ui::onDisconnected);
            notifyWatchers(false);
        }
    }

    /** GlassesUi output; runs on the glasses-UI thread. The link posts the BLE work to its own thread. */
    private final class Out implements GlassesUi.Out {
        @Override public void menu(String[] items) { link.menu(items); }
        @Override public void text(String content) { link.text(content); }
        @Override public void keyboard(String header, String[] labels) { link.keyboard(header, labels); }
        @Override public void header(String content) { link.header(content); }
        @Override public void picture(byte[][] tiles) { link.show(tiles, null); }
        @Override public void askChat(String question) { Delivery.startChat(app, question); }
        @Override public void startVoice() {
            link.text("Голосовой ввод пока недоступен.\n\n" + GlassesUi.MESSAGE_HINT);
        }
        @Override public void disconnect() { disconnectNow(); }
    }
}
