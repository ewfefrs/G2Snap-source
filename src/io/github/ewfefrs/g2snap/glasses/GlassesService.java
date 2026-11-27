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
    static final String PREFS = "g2snap", LAST_RAW = "glasses_last_raw", WORDS = "glasses_words";
    /** «Вопрос: …» stays on the glasses this long before a voice question is sent. */
    static final long VOICE_SHOW_MS = 1500;
    /** Same event again within this window = one touch reported twice; CHAT keeps it short so fast repeats work. */
    private static final long DEBOUNCE_MS = 350, CHAT_DEBOUNCE_MS = 120;
    /** A tap / double tap / long press may come as a text-page AND a system event: one per type in this window. */
    static final long TAP_DEBOUNCE_MS = 120;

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
    /** Chat word suggestions; glasses-UI thread only (learned words persisted under {@link #WORDS}). */
    private final WordSuggest words = new WordSuggest();
    private final CopyOnWriteArrayList<Watcher> watchers = new CopyOnWriteArrayList<>();
    private volatile boolean connecting;
    private volatile String status = "";
    /** Bumped whenever a connect attempt ends (success or failure). */
    private volatile int attemptsEnded;
    // ---- glasses-UI thread only
    private String pendingShow;
    private final EventGuard guard = new EventGuard();
    /** Taps keyed on their type only (kind 0), so the text-page and the system copy of one touch count once. */
    private final EventGuard tapGuard = new EventGuard();

    private GlassesService(Context app) {
        this.app = app;
        HandlerThread t = new HandlerThread("g2glasses-ui");
        t.start();
        h = new Handler(t.getLooper());
        ui = new GlassesUi(new Out(), words);
        link = new GlassesLink(app, new Events());
        final String learned = prefs().getString(WORDS, null);
        h.post(() -> words.importText(learned));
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
            words.learn(DrawParser.split(raw).text);   // Claude's words feed the chat suggestions
            saveWords();
        });
    }

    /** Persists the learned chat words; glasses-UI thread. */
    private void saveWords() {
        try { prefs().edit().putString(WORDS, words.export()).apply(); } catch (RuntimeException ignored) {}
    }

    /** An engine error for the glasses (chat or direct-mode job). */
    void error(final String message) {
        h.post(() -> ui.onError(message));
    }

    /**
     * The transcript of a voice note (EvenVoice): «Вопрос: …» on the glasses, then after
     * {@link #VOICE_SHOW_MS} the chat question (a double tap in between cancels it).
     */
    void voiceText(final String text) {
        h.post(() -> {
            ui.onVoiceText(text);
            h.postDelayed(ui::voiceAsk, VOICE_SHOW_MS);
        });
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

        /** One touch may arrive several times: drop an identical event (kind, type, index) within the window. */
        private boolean fresh(int kind, int type, int index) {
            long window = ui.screen() == GlassesUi.Screen.CHAT ? CHAT_DEBOUNCE_MS : DEBOUNCE_MS;
            return guard.accept(kind, type, index, SystemClock.uptimeMillis(), window);
        }

        /** A tap (0), double tap (3) or long press (9) from either kind: once per touch, on every screen. */
        private void tap(int type) {
            if (tapGuard.accept(0, type, -1, SystemClock.uptimeMillis(), TAP_DEBOUNCE_MS)) ui.onTap(type);
        }

        @Override public void gesture(final int type) {
            h.post(() -> {
                if (type == 0 || type == 3) tap(type);
                else if (fresh(2, type, -1)) ui.onGesture(type);
            });
        }

        @Override public void sys(final int type) {
            h.post(() -> {
                if (type == 0 || type == 3 || type == 9) tap(type);
                else if (fresh(3, type, -1)) ui.onSys(type);
            });
        }

        @Override public void foreground() {
            h.post(ui::onForeground);
        }

        @Override public void menuPick(final int index) {
            h.post(() -> { if (fresh(1, 0, index)) ui.onMenuPick(index); });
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
        @Override public void picture(byte[][] tiles) { link.show(tiles, null); }
        @Override public void askChat(String prompt) {
            saveWords();                                     // GlassesUi has just learned the question
            Delivery.startChat(app, prompt);
        }
        @Override public void startVoice() { EvenVoice.start(app); }
        @Override public void disconnect() { disconnectNow(); }
    }
}
