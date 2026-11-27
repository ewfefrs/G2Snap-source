package io.github.ewfefrs.g2snap.glasses;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;

import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Process singleton that owns the glasses: one {@link GlassesLink}, one {@link GlassesUi} and one
 * HandlerThread ("g2glasses-ui") on which every GlassesUi call runs (GlassesUi is single-threaded by
 * contract; link callbacks arrive on binder threads and the link thread and are posted here).
 * <p>While the glasses are connected it holds a partial wake lock and runs {@link GlassesForeground}
 * (live test 3: the link dropped after a while in the background). A drop that is not ours
 * ({@link GlassesLink.Listener#lost}) outside a voice run is retried {@link #RETRY_MS} later (3 attempts,
 * the wake lock and the service stay meanwhile); the glasses screen is drawn again once the link is back,
 * and when every attempt fails the phone shows {@link GlassesForeground#LOST_TITLE}. Watchers (the
 * main-screen pill) are told about state changes on the main thread.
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
    /** Reconnect delays after a drop: attempt k starts RETRY_MS[k] after the previous one ended. */
    static final long[] RETRY_MS = {2000, 5000, 10000};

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
    /** The running reconnect attempt (0-based), or -1: none. Written on the glasses-UI thread. */
    private volatile int retry = -1;
    /** Bumped by every disconnect / release of ours: a drop reported before it is not retried after it. */
    private volatile int epoch;
    private final Runnable retryNow = this::retryAttempt;
    private PowerManager.WakeLock wake;

    private GlassesService(Context app) {
        this.app = app;
        DiagLog.init(app.getFilesDir());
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
        cancelRetry();
        connecting = false;
        endLink();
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
        cancelRetry();
        connecting = false;
        endLink();
        h.post(ui::onDisconnected);
        notifyWatchers(false);
        return !wasUp || link.disconnectAndWait(ms);
    }

    // ------------------------------------------------------------------ link upkeep

    /** The link is up: wake lock, foreground service, no «lost» notice. Any thread. */
    private void holdLink() {
        synchronized (this) {
            try {
                if (wake == null) {
                    PowerManager pm = (PowerManager) app.getSystemService(Context.POWER_SERVICE);
                    wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "G2Snap:glasses");
                    wake.setReferenceCounted(false);
                }
                if (!wake.isHeld()) wake.acquire();
            } catch (RuntimeException e) {
                Log.w(TAG, "glasses wake lock", e);
            }
        }
        GlassesForeground.start(app);
        GlassesForeground.clearLostNotice(app);
    }

    /** The link is gone for good (our disconnect, a hand-off to Even, reconnecting gave up). Any thread. */
    private void endLink() {
        synchronized (this) {
            try { if (wake != null && wake.isHeld()) wake.release(); } catch (RuntimeException ignored) {}
        }
        GlassesForeground.stop();
    }

    /** Glasses-UI thread: the delay of reconnect attempt {@link #retry} is over. */
    private void retryAttempt() {
        if (retry < 0) return;
        GlassesLink.diag("reconnect: attempt " + (retry + 1) + "/" + RETRY_MS.length);
        link.connect();
    }

    private void cancelRetry() {
        epoch++;
        if (retry >= 0) GlassesLink.diag("reconnect: cancelled");
        retry = -1;
        h.removeCallbacks(retryNow);
    }

    /** Glasses-UI thread: reconnect attempt i after its delay, or give up after the last one. */
    private void scheduleRetry(int i) {
        if (i >= RETRY_MS.length) { giveUp(); return; }
        retry = i;
        connecting = true;                                   // amber pill; a tap does not start a second connect
        status = "Связь с очками потеряна — переподключаю (" + (i + 1) + "/" + RETRY_MS.length + ")…";
        notifyWatchers(false);
        h.removeCallbacks(retryNow);
        h.postDelayed(retryNow, RETRY_MS[i]);
    }

    /** Glasses-UI thread: every reconnect attempt failed. */
    private void giveUp() {
        GlassesLink.diag("reconnect: gave up; Even stopped flag=" + evenStopped(app));
        retry = -1;
        connecting = false;
        ui.onDisconnected();
        endLink();
        GlassesForeground.lostNotice(app);
        status = GlassesForeground.LOST_TITLE + ". " + GlassesForeground.LOST_HINT;
        notifyWatchers(true);                                // the main screen offers to stop Even
    }

    /**
     * True: the Even app is in the stopped state (force-stopped and not started since), so its background
     * service cannot take the glasses. Null: unknown (not installed / not visible).
     */
    static Boolean evenStopped(Context c) {
        try {
            ApplicationInfo ai = c.getPackageManager().getApplicationInfo(GlassesUiHooks.EVEN_PACKAGE, 0);
            return (ai.flags & ApplicationInfo.FLAG_STOPPED) != 0;
        } catch (PackageManager.NameNotFoundException | RuntimeException e) {
            return null;
        }
    }

    /** A fresh Claude answer (photo job, chat or resend): remembered; shown now, or as soon as the glasses connect. */
    void answer(final String raw) {
        if (raw == null) return;
        try { prefs().edit().putString(LAST_RAW, raw).apply(); } catch (RuntimeException ignored) {}
        h.post(() -> {
            ui.onAnswer(raw);
            pendingShow = link.connected() ? null : raw;
            words.learn(DrawParser.textOnly(raw));   // Claude's words feed the chat suggestions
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
            Log.i(TAG, "glasses: connect failed, kind " + kind);
            if (retry >= 0) {                                // a reconnect attempt: the next one, or give up
                attemptsEnded++;
                h.post(() -> { if (retry >= 0) scheduleRetry(retry + 1); });
                return;
            }
            connecting = false;
            attemptsEnded++;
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
            final boolean again = retry >= 0;
            retry = -1;
            connecting = false;
            attemptsEnded++;
            holdLink();
            if (again) GlassesLink.diag("reconnect: back");
            h.post(() -> {
                if (again) ui.onReconnected();               // the screen the glasses showed before the drop
                else ui.onConnected();
                if (pendingShow != null) {           // an answer arrived while the glasses were away
                    String raw = pendingShow;
                    pendingShow = null;
                    ui.onAnswer(raw);
                }
            });
            notifyWatchers(false);
        }

        /** A drop that is not ours: retried unless a voice run (Even hand-off) owns the glasses now. */
        @Override public void lost() {
            final boolean voice = EvenVoice.running();
            GlassesLink.diag("lost: voice run " + voice + ", Even stopped flag=" + evenStopped(app));
            if (voice) {
                connecting = false;
                endLink();
                h.post(ui::onDisconnected);
                notifyWatchers(false);
                return;
            }
            final int at = epoch;
            h.post(() -> {
                if (at != epoch) return;                     // we disconnected meanwhile
                ui.onLinkLost();                             // the screen is kept for the reconnect
                scheduleRetry(0);
            });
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
