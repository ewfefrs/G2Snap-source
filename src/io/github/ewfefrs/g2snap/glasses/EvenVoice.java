package io.github.ewfefrs.g2snap.glasses;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Context;
import android.content.Intent;
import android.graphics.Path;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import android.widget.Toast;

import io.github.ewfefrs.g2snap.automation.JobBus;
import io.github.ewfefrs.g2snap.automation.JobState;
import io.github.ewfefrs.g2snap.automation.SnapService;

import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Voice question through the Even app's QuickNote (the glasses' microphone is Even's). One run at a time,
 * on its own thread, driving Even and Settings with G2 Snap's accessibility service:
 * <ol>
 * <li>the glasses already show {@link GlassesUi#VOICE_TEXT}; after {@link #SHOW_MS} the temples are released;</li>
 * <li>Even is launched and brought to the QuickNote list (tile «QuickNote»; «Back» out of a note);</li>
 * <li>the list's counter and newest card are the baseline; up to {@link #NOTE_MS} for a new note,
 * reopening the list every {@link #REFRESH_MS} (Flutter does not always refresh it);</li>
 * <li>the new card is opened and its full transcript read ({@link EvenVoicePolicy#transcript});</li>
 * <li>always (also after any failure): Even is force-stopped via its app info, G2 Snap comes back to the
 * front and the glasses reconnect ({@link #CONNECT_TRIES} attempts);</li>
 * <li>the transcript becomes a chat question ({@link GlassesService#voiceText}); a failure is shown on the
 * glasses ({@link GlassesService#error}) and as a toast.</li>
 * </ol>
 */
final class EvenVoice {
    static final String TAG = "G2SnapFix";
    static final String EVEN = "com.even.sg", MAIN_ACTIVITY = "io.github.ewfefrs.g2snap.MainActivity";
    static final String PREF_NOTE = "voice_last_note";
    static final long SHOW_MS = 1500, RELEASE_MS = 3500, OPEN_MS = 30_000, NOTE_MS = 90_000, REFRESH_MS = 5_000,
            DETAIL_MS = 10_000, STOP_MS = 12_000, POLL_MS = 400, TAP_GAP_MS = 1500, RELAUNCH_MS = 6_000,
            CONNECT_WAIT_MS = 25_000, CONNECT_GAP_MS = 5_000, SETTLE_MS = 600;
    static final int CONNECT_TRIES = 3;

    static final String NO_SERVICE = "Служба G2 Snap выключена. Включите её в настройках специальных возможностей.";
    static final String NO_EVEN = "Приложение Even не установлено";
    static final String NO_LIST = "Не удалось открыть QuickNote";
    static final String NO_NOTE = "Заметка не появилась за 90 с";
    static final String NO_DETAIL = "Не удалось открыть заметку";
    static final String EMPTY = "Заметка пустая";
    static final String NO_STOP = "Не удалось остановить Even — остановите вручную";
    static final String NOT_BACK = "Очки не вернулись в G2Snap — подключите их кнопкой «Очки»";

    private static final AtomicBoolean RUNNING = new AtomicBoolean();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    /** A voice run is in progress. */
    static boolean running() { return RUNNING.get(); }

    /** Starts a voice run unless one runs or G2 Snap is busy (then the reason goes to the glasses). */
    static void start(Context ctx) {
        final Context app = ctx.getApplicationContext();
        final GlassesService g = GlassesService.get(app);
        final SnapService svc = SnapService.Companion.getInstance();
        if (svc == null) { g.error(NO_SERVICE); return; }
        if (engineBusy()) { g.error(Delivery.BUSY); return; }
        if (!RUNNING.compareAndSet(false, true)) { Log.i(TAG, "voice: already running"); return; }
        Thread t = new Thread(() -> {
            try {
                new EvenVoice(app, g, svc).run();
            } catch (Throwable e) {
                Log.w(TAG, "voice", e);
            } finally {
                RUNNING.set(false);
            }
        }, "g2voice");
        t.setDaemon(true);
        t.start();
    }

    /** A G2 Snap job (photo, resend, chat) is running. */
    static boolean engineBusy() {
        if (Delivery.chatRunning()) return true;
        try {
            return JobBus.INSTANCE != null && JobBus.INSTANCE.getState().getValue() instanceof JobState.Running;
        } catch (Throwable t) {
            return false;
        }
    }

    /** A step failed; the message is the reason shown to the user. */
    private static final class Fail extends Exception {
        Fail(String m) { super(m); }
    }

    private final Context app;
    private final GlassesService g;
    private final SnapService svc;
    private long lastTap, lastLaunch;
    /** The last complete list baseline read (saved for the next run). */
    private EvenVoicePolicy.Baseline lastSeen;

    private EvenVoice(Context app, GlassesService g, SnapService svc) {
        this.app = app;
        this.g = g;
        this.svc = svc;
    }

    private void run() {
        long started = System.currentTimeMillis();
        String text = null, error = null;
        try {
            SystemClock.sleep(SHOW_MS);                                  // «Открываю Even…» reaches the glasses
            if (!g.releaseForEven(RELEASE_MS)) Log.w(TAG, "voice: release timed out");
            launchEven();
            text = question(started);
            log("transcript " + text.length() + " chars");
        } catch (Fail f) {
            error = f.getMessage();
        } catch (Throwable t) {
            Log.w(TAG, "voice run", t);
            error = "Голосовой ввод: " + t.getClass().getSimpleName();
        }
        if (lastSeen != null) {
            try { app.getSharedPreferences(GlassesService.PREFS, 0).edit().putString(PREF_NOTE, lastSeen.save()).apply(); }
            catch (RuntimeException ignored) {}
        }
        boolean stopped = false;
        try { stopped = stopEven(); } catch (Throwable t) { Log.w(TAG, "voice stop", t); }
        log("Even stopped: " + stopped);
        try { returnToApp(); } catch (Throwable t) { Log.w(TAG, "voice return", t); }
        boolean back = reconnect();
        log("glasses back: " + back);
        if (text != null) {
            g.voiceText(text);                                           // asked even if the glasses are away: shown on connect
            String warn = !stopped ? NO_STOP : !back ? NOT_BACK : null;
            if (warn != null) toast(warn);
            return;
        }
        if (error == null) error = NO_STOP;
        log("error: " + error);
        g.error(error);                                                  // shown if the glasses are back
        toast(!stopped && !error.equals(NO_STOP) ? error + "\n" + NO_STOP : !back ? error + "\n" + NOT_BACK : error);
    }

    // ------------------------------------------------------------------ Even

    private void launchEven() throws Fail {
        Intent i = svc.getPackageManager().getLaunchIntentForPackage(EVEN);
        if (i == null) throw new Fail(NO_EVEN);
        i.setFlags((i.getFlags() & ~(Intent.FLAG_ACTIVITY_CLEAR_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)) | Intent.FLAG_ACTIVITY_NEW_TASK);   // inside QuickNote: stay
        svc.startActivity(i);
        lastLaunch = SystemClock.uptimeMillis();
        log("Even launched");
    }

    /** The QuickNote list → a new note → its transcript. */
    private String question(long started) throws Fail {
        EvenVoicePolicy.Baseline before = openList();
        log("baseline " + before);
        EvenVoicePolicy.Baseline saved = EvenVoicePolicy.Baseline.parse(
                app.getSharedPreferences(GlassesService.PREFS, 0).getString(PREF_NOTE, null));
        Date since = new Date(started - 60_000);
        boolean already = saved != null && EvenVoicePolicy.isNew(before, saved)
                && EvenVoicePolicy.madeSince(before, new SimpleDateFormat("yyyy/MM/dd", Locale.ROOT).format(since),
                        new SimpleDateFormat("HH:mm", Locale.ROOT).format(since));
        if (already) log("a note made since the start is already on top");
        else waitNewNote(before);
        return openNewest();
    }

    /** Brings the QuickNote list to the front and returns its complete baseline. */
    private EvenVoicePolicy.Baseline openList() throws Fail {
        long end = SystemClock.uptimeMillis() + OPEN_MS;
        while (SystemClock.uptimeMillis() < end) {
            Snap s = read(true);
            EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(s.nodes);
            if (b != null && b.complete()) {
                lastSeen = b;
                return b;
            }
            if (b == null) navigateToList(s);
            SystemClock.sleep(POLL_MS);
        }
        throw new Fail(NO_LIST);
    }

    /** Waits for a new note on the list, reopening the list every {@link #REFRESH_MS}. */
    private void waitNewNote(EvenVoicePolicy.Baseline before) throws Fail {
        long now = SystemClock.uptimeMillis(), end = now + NOTE_MS, listSince = now;
        boolean onList = true;
        while ((now = SystemClock.uptimeMillis()) < end) {
            Snap s = read(true);
            EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(s.nodes);
            if (b != null) {
                if (!onList) { onList = true; listSince = now; }
                if (b.complete()) {
                    lastSeen = b;
                    if (EvenVoicePolicy.isNew(b, before)) { log("new note " + b); return; }
                }
                if (now - listSince >= REFRESH_MS) {                     // Back + reopen: the list refreshes
                    EvenVoicePolicy.Node back = EvenVoicePolicy.back(s.nodes);
                    if (back != null && tapThrottled(s, back)) listSince = now;
                }
            } else {
                onList = false;
                navigateToList(s);
            }
            SystemClock.sleep(POLL_MS);
        }
        throw new Fail(NO_NOTE);
    }

    /** One step towards the list: home → «QuickNote»; a note → «Back»; Even away → launch it again. */
    private void navigateToList(Snap s) throws Fail {
        long now = SystemClock.uptimeMillis();
        if (s.nodes.isEmpty()) {
            if (now - lastLaunch >= RELAUNCH_MS) launchEven();
            return;
        }
        EvenVoicePolicy.Node tile = EvenVoicePolicy.quickNoteTile(s.nodes);
        if (tile != null) { tapThrottled(s, tile); return; }
        EvenVoicePolicy.Node back = EvenVoicePolicy.back(s.nodes);
        if (back != null && (EvenVoicePolicy.isDetail(s.nodes) || now - lastTap >= RELAUNCH_MS)) tapThrottled(s, back);
    }

    /** Opens the newest card and reads its transcript. */
    private String openNewest() throws Fail {
        long end = SystemClock.uptimeMillis() + DETAIL_MS;
        boolean detailSeen = false;
        while (SystemClock.uptimeMillis() < end) {
            Snap s = read(true);
            if (EvenVoicePolicy.isDetail(s.nodes)) {
                detailSeen = true;
                String t = EvenVoicePolicy.transcript(s.nodes);
                if (!t.isEmpty()) return t;
            } else {
                EvenVoicePolicy.Node card = EvenVoicePolicy.firstCard(s.nodes);
                if (card != null) tapThrottled(s, card);
                else navigateToList(s);
            }
            SystemClock.sleep(POLL_MS);
        }
        throw new Fail(detailSeen ? EMPTY : NO_DETAIL);
    }

    // ------------------------------------------------------------------ stop Even, come back

    /** Force-stops Even through its app info: «Остановить», then the dialog's «Да». True = stopped. */
    private boolean stopEven() {
        try {
            svc.startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + EVEN)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: app details", e);
            return false;
        }
        // Phases: 0 tap «Остановить», 1 confirm in the dialog, 2 the dialog closes.
        long end = SystemClock.uptimeMillis() + STOP_MS, at = 0;
        int phase = 0;
        EvenVoicePolicy.Node stop = null;
        SystemClock.sleep(SETTLE_MS);
        while (SystemClock.uptimeMillis() < end) {
            long now = SystemClock.uptimeMillis();
            Snap s = read(false);
            EvenVoicePolicy.Node button = EvenVoicePolicy.stopButton(s.nodes);
            boolean dialog = EvenVoicePolicy.dialogOpen(s.nodes);
            if (phase == 0) {
                if (button != null) {
                    if (!button.enabled) { log("Even is not running"); return true; }
                    click(s, button);
                    stop = button;
                    at = now;
                    phase = 1;
                }
            } else if (phase == 1) {
                EvenVoicePolicy.Node yes = dialog ? EvenVoicePolicy.confirmStop(s.nodes, stop) : null;
                if (yes != null) {
                    click(s, yes);
                    at = now;
                    phase = 2;
                    log("force stop confirmed");
                } else if (!dialog && button != null && !button.enabled) {
                    return true;                                         // stopped without a dialog
                } else if (!dialog && button != null && now - at > 3000) {
                    click(s, button);                                    // the dialog did not open: tap again
                    at = now;
                }
            } else {
                if (!dialog && (button == null || !button.enabled || now - at > 1500)) return true;
                if (dialog && now - at > 3000) {                         // still open: confirm again
                    EvenVoicePolicy.Node yes = EvenVoicePolicy.confirmStop(s.nodes, stop);
                    if (yes != null) click(s, yes);
                    at = now;
                }
            }
            SystemClock.sleep(POLL_MS);
        }
        return false;
    }

    private void returnToApp() {
        Intent i = new Intent().setClassName(svc.getPackageName(), MAIN_ACTIVITY)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        svc.startActivity(i);
        SystemClock.sleep(SETTLE_MS);
    }

    /** Up to {@link #CONNECT_TRIES} connects, {@link #CONNECT_GAP_MS} apart. True = connected. */
    private boolean reconnect() {
        for (int i = 0; i < CONNECT_TRIES; i++) {
            if (g.connectedNow()) break;
            if (i > 0) SystemClock.sleep(CONNECT_GAP_MS);
            int attempts = g.attemptsEnded();
            if (!g.connectNow()) return false;                            // no Bluetooth permission
            long end = SystemClock.uptimeMillis() + CONNECT_WAIT_MS;
            while (SystemClock.uptimeMillis() < end && !g.connectedNow()) {
                if (g.attemptsEnded() != attempts && !GlassesService.isConnecting()) break;
                SystemClock.sleep(200);
            }
            log("connect attempt " + (i + 1) + ": " + g.connectedNow());
        }
        if (!g.connectedNow()) return false;
        SystemClock.sleep(SETTLE_MS);                                     // GlassesUi.onConnected runs first
        return true;
    }

    // ------------------------------------------------------------------ accessibility

    /** One reading of the screen: policy nodes and their AccessibilityNodeInfo (same index = node id). */
    private static final class Snap {
        final List<EvenVoicePolicy.Node> nodes = new ArrayList<>();
        final List<AccessibilityNodeInfo> infos = new ArrayList<>();
    }

    /** Visible nodes of the application windows: Even's only (evenOnly), or every app's but G2 Snap's. */
    private Snap read(boolean evenOnly) {
        Snap s = new Snap();
        List<AccessibilityNodeInfo> roots = new ArrayList<>();
        try {
            List<AccessibilityWindowInfo> windows = svc.getWindows();
            if (windows != null) {
                for (AccessibilityWindowInfo w : windows) {
                    if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION) continue;
                    AccessibilityNodeInfo r = w.getRoot();
                    if (r != null) roots.add(r);
                }
            }
            if (roots.isEmpty()) {
                AccessibilityNodeInfo r = svc.getRootInActiveWindow();
                if (r != null) roots.add(r);
            }
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: windows", e);
        }
        String own = svc.getPackageName();
        Rect b = new Rect();
        for (AccessibilityNodeInfo root : roots) {
            CharSequence p = root.getPackageName();
            String pkg = p == null ? "" : p.toString();
            if (evenOnly ? !EVEN.equals(pkg) : own.equals(pkg)) continue;
            ArrayDeque<AccessibilityNodeInfo> stack = new ArrayDeque<>();
            stack.push(root);
            while (!stack.isEmpty() && s.nodes.size() < 3000) {
                AccessibilityNodeInfo n = stack.pop();
                if (n == null) continue;
                if (n.isVisibleToUser()) {
                    n.getBoundsInScreen(b);
                    s.nodes.add(new EvenVoicePolicy.Node(s.infos.size(), str(n.getText()), str(n.getContentDescription()),
                            b.left, b.top, b.right, b.bottom, n.isClickable(), n.isEnabled()));
                    s.infos.add(n);
                }
                for (int i = n.getChildCount() - 1; i >= 0; i--) stack.push(n.getChild(i));   // tree order
            }
        }
        return s;
    }

    /** A tap unless one was made within {@link #TAP_GAP_MS}. True = tapped. */
    private boolean tapThrottled(Snap s, EvenVoicePolicy.Node n) {
        if (SystemClock.uptimeMillis() - lastTap < TAP_GAP_MS) return false;
        click(s, n);
        return true;
    }

    /** ACTION_CLICK, or a tap gesture at the node's center if the node refuses it. */
    private void click(Snap s, EvenVoicePolicy.Node n) {
        lastTap = SystemClock.uptimeMillis();
        log("tap " + n);
        boolean ok = false;
        try { ok = s.infos.get(n.id).performAction(AccessibilityNodeInfo.ACTION_CLICK); } catch (RuntimeException ignored) {}
        if (ok) return;
        try {
            Path path = new Path();
            path.moveTo(n.centerX(), n.centerY());
            GestureDescription tap = new GestureDescription.Builder()
                    .addStroke(new GestureDescription.StrokeDescription(path, 0, 60)).build();
            ((AccessibilityService) svc).dispatchGesture(tap, null, null);
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: tap gesture", e);
        }
    }

    private static String str(CharSequence c) { return c == null ? "" : c.toString(); }

    private void toast(final String m) {
        MAIN.post(() -> {
            try { Toast.makeText(app, m, Toast.LENGTH_LONG).show(); } catch (RuntimeException ignored) {}
        });
    }

    private static void log(String m) { Log.i(TAG, "voice: " + m); }
}
