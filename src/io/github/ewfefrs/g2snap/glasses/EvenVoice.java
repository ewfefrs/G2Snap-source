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
import android.util.DisplayMetrics;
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
 * <li>Even is launched and brought to the QuickNote list (tile «QuickNote» tapped with a gesture, the list
 * must appear within {@link #LIST_WAIT_MS}, at most {@link #TILE_TRIES} taps; «Back» out of a note);</li>
 * <li>the list's counter and newest card are the baseline; up to {@link #NOTE_MS} for a new note. The list
 * is never left while waiting (it updates live); at most every {@link #REFRESH_MS} a pull-down swipe
 * refreshes it;</li>
 * <li>the note's text: the card's preview when it is whole, else the opened card's transcript; while Even
 * still makes the note (placeholder title «New note - 07:31», empty or «…» text) it is polled up to
 * {@link #TRANSCRIPT_MS} ({@link EvenVoicePolicy#noteReady});</li>
 * <li>always (also after any failure): Even is force-stopped via its app info («Остановить», the dialog's
 * «Да», verified by the disabled button and by Android's stopped state of the package, checked again after
 * the reconnect), G2 Snap comes back to the front and the glasses reconnect ({@link #CONNECT_TRIES} attempts);
 * an unverified stop shows {@link #EVEN_RUNNING} on the phone (Even's service may take the glasses back);</li>
 * <li>the transcript becomes a chat question ({@link GlassesService#voiceText}); a failure is shown on the
 * glasses ({@link GlassesService#error}) and as a toast.</li>
 * </ol>
 */
final class EvenVoice {
    static final String TAG = "G2SnapFix";
    static final String EVEN = "com.even.sg", MAIN_ACTIVITY = "io.github.ewfefrs.g2snap.MainActivity";
    static final String PREF_NOTE = "voice_last_note";
    static final long SHOW_MS = 1500, RELEASE_MS = 3500, OPEN_MS = 30_000, NOTE_MS = 90_000, REFRESH_MS = 8_000,
            LIST_WAIT_MS = 3_000, TRANSCRIPT_MS = 45_000, STOP_MS = 12_000, CONFIRM_MS = 3_000, POLL_MS = 400,
            TAP_GAP_MS = 1500, RELAUNCH_MS = 6_000, CONNECT_WAIT_MS = 25_000, CONNECT_GAP_MS = 5_000, SETTLE_MS = 600;
    static final int CONNECT_TRIES = 3, TILE_TRIES = 3, STOP_TRIES = 3;
    /** Pull-down refresh inside the list area (1080 px wide screen; clamped into the real one). */
    static final int SWIPE_X = 540, SWIPE_FROM_Y = 700, SWIPE_TO_Y = 1500, SWIPE_MS = 300;

    static final String NO_SERVICE = "Служба G2 Snap выключена. Включите её в настройках специальных возможностей.";
    static final String NO_EVEN = "Приложение Even не установлено";
    static final String NO_LIST = "Не удалось открыть QuickNote";
    static final String NO_NOTE = "Заметка не появилась за 90 с";
    static final String NO_DETAIL = "Не удалось открыть заметку";
    static final String EMPTY = "Заметка пустая";
    static final String NO_STOP = "Не удалось остановить Even — остановите вручную";
    static final String EVEN_RUNNING = "Even не остановлен — очки могут отключаться";
    static final String NOT_BACK = "Очки не вернулись в G2Snap — подключите их цветной кнопкой очков на главном экране";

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
    private long lastTap, lastLaunch, lastEvenSeen, lastSwipe, tileAt;
    private int tileTaps;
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
        Boolean flag = GlassesService.evenStopped(app);                  // null: cannot tell
        log("Even stopped: " + stopped + ", package stopped flag: " + flag);
        try { returnToApp(); } catch (Throwable t) { Log.w(TAG, "voice return", t); }
        boolean back = reconnect();
        Boolean later = GlassesService.evenStopped(app);                 // Even started again meanwhile?
        boolean verified = stopped && !Boolean.FALSE.equals(flag) && !Boolean.FALSE.equals(later);
        log("glasses back: " + back + ", Even stop verified: " + verified + " (flag after reconnect: " + later + ")");
        GlassesLink.diag("voice: Even stopped " + stopped + ", flag " + flag + "/" + later + ", glasses back " + back);
        String warn = !stopped ? NO_STOP : !verified ? EVEN_RUNNING : null;
        if (!back) warn = warn == null ? NOT_BACK : warn + "\n" + NOT_BACK;
        if (text != null) {
            g.voiceText(text);                                           // asked even if the glasses are away: shown on connect
            if (warn != null) toast(warn);
            return;
        }
        if (error == null) error = NO_STOP;
        log("error: " + error);
        g.error(error);                                                  // shown if the glasses are back
        if (warn != null && error.equals(NO_STOP) && !stopped) warn = back ? null : NOT_BACK;   // NO_STOP said once
        toast(warn == null ? error : error + "\n" + warn);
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
        String sinceDate = new SimpleDateFormat("yyyy/MM/dd", Locale.ROOT).format(since);
        String sinceTime = new SimpleDateFormat("HH:mm", Locale.ROOT).format(since);
        boolean already = saved != null && EvenVoicePolicy.isNew(before, saved)
                && EvenVoicePolicy.madeSince(before, sinceDate, sinceTime);
        if (already) log("a note made since the start is already on top");
        else waitNewNote(before);
        return readNote(already ? saved : before, sinceDate, sinceTime);
    }

    /** Brings the QuickNote list to the front and returns its complete baseline. */
    private EvenVoicePolicy.Baseline openList() throws Fail {
        long end = SystemClock.uptimeMillis() + OPEN_MS;
        while (SystemClock.uptimeMillis() < end) {
            Snap s = read(true);
            EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(s.nodes);
            if (b != null) {
                onList();
                if (b.complete()) {
                    lastSeen = b;
                    return b;
                }
            } else {
                navigateToList(s);
            }
            SystemClock.sleep(POLL_MS);
        }
        throw new Fail(NO_LIST);
    }

    /**
     * Waits for a new note on the list. The list stays on screen (Flutter updates it live; leaving it
     * kept the user away from it in the live test); a pull-down swipe at most every {@link #REFRESH_MS}.
     */
    private void waitNewNote(EvenVoicePolicy.Baseline before) throws Fail {
        long now = SystemClock.uptimeMillis(), end = now + NOTE_MS;
        lastSwipe = now;
        while ((now = SystemClock.uptimeMillis()) < end) {
            Snap s = read(true);
            EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(s.nodes);
            if (b != null) {
                onList();
                if (b.complete()) {
                    lastSeen = b;
                    if (EvenVoicePolicy.isNew(b, before)) { log("new note " + b); return; }
                }
                if (now - lastSwipe >= REFRESH_MS && now - lastTap >= TAP_GAP_MS) refresh(s);
            } else {
                navigateToList(s);
            }
            SystemClock.sleep(POLL_MS);
        }
        throw new Fail(NO_NOTE);
    }

    /**
     * The new note's text (reference: the newest card before the question; start: its minute). The card's
     * preview when it is whole, else the opened card's transcript; polled while Even still makes the note.
     */
    private String readNote(EvenVoicePolicy.Baseline reference, String startDate, String startTime) throws Fail {
        long now = SystemClock.uptimeMillis(), end = now + TRANSCRIPT_MS, candidateSince = now;
        String candidate = null, cut = null;
        boolean detailSeen = false, cardSeen = false;
        lastSwipe = now;
        while ((now = SystemClock.uptimeMillis()) < end) {
            Snap s = read(true);
            String title = null, text = null;
            EvenVoicePolicy.Baseline b = EvenVoicePolicy.listBaseline(s.nodes);
            if (b != null) {
                onList();
                EvenVoicePolicy.Node card = EvenVoicePolicy.firstCard(s.nodes);
                EvenVoicePolicy.Baseline top = card == null ? null : EvenVoicePolicy.cardBaseline(s.nodes, card, b.count);
                if (card != null && EvenVoicePolicy.isAsked(top, reference, startDate, startTime)) {
                    cardSeen = true;
                    title = top.title;
                    String preview = EvenVoicePolicy.cardPreview(s.nodes, card);
                    if (EvenVoicePolicy.realText(preview) && !EvenVoicePolicy.truncated(preview)) text = preview;
                    else if (EvenVoicePolicy.realText(preview)) {                               // cut with «…»: the detail has it all
                        cut = preview;
                        tapThrottled(s, card);
                    }
                    else if (now - lastSwipe >= REFRESH_MS && now - lastTap >= TAP_GAP_MS) refresh(s);   // still made
                }
            } else if (EvenVoicePolicy.isDetail(s.nodes)) {
                detailSeen = true;
                title = EvenVoicePolicy.detailTitle(s.nodes);
                String t = EvenVoicePolicy.transcript(s.nodes);
                if (!t.isEmpty()) text = t;
            } else {
                navigateToList(s);
            }
            if (text != null) {
                if (!text.equals(candidate)) { candidate = text; candidateSince = now; }
                if (EvenVoicePolicy.noteReady(title, text, now - candidateSince)) return text;
            }
            SystemClock.sleep(POLL_MS);
        }
        if (candidate != null) { log("note still processed, using its text"); return candidate; }
        if (cut != null) { log("detail not read, using the list preview"); return EvenVoicePolicy.withoutEllipsis(cut); }
        throw new Fail(detailSeen || cardSeen ? EMPTY : NO_DETAIL);
    }

    /** The QuickNote list is on screen: the tile taps start again from zero next time. */
    private void onList() {
        tileTaps = 0;
        tileAt = 0;
    }

    /**
     * One step towards the list: home → «QuickNote» (a gesture tap; the list must appear within
     * {@link #LIST_WAIT_MS}, {@link #TILE_TRIES} taps, then {@link #NO_LIST}); a note → «Back»;
     * Even away for {@link #RELAUNCH_MS} → launch it again.
     */
    private void navigateToList(Snap s) throws Fail {
        long now = SystemClock.uptimeMillis();
        if (s.nodes.isEmpty()) {
            if (now - lastEvenSeen >= RELAUNCH_MS && now - lastLaunch >= RELAUNCH_MS) launchEven();
            return;
        }
        EvenVoicePolicy.Node tile = EvenVoicePolicy.quickNoteTile(s.nodes);
        if (tile != null) {
            if (tileAt != 0 && now - tileAt < LIST_WAIT_MS) return;       // the last tap may still open the list
            if (tileTaps >= TILE_TRIES) throw new Fail(NO_LIST);
            tileTaps++;
            tileAt = now;
            tap(s, tile);
            return;
        }
        EvenVoicePolicy.Node back = EvenVoicePolicy.back(s.nodes);
        if (back != null && (EvenVoicePolicy.isDetail(s.nodes) || now - lastTap >= RELAUNCH_MS)) tapThrottled(s, back);
    }

    /** Pull-down refresh of the list: a swipe inside the list area. */
    private void refresh(Snap s) {
        lastSwipe = SystemClock.uptimeMillis();
        int[] from = EvenVoicePolicy.clamp(SWIPE_X, SWIPE_FROM_Y, s.left, s.top, s.right, s.bottom);
        int[] to = EvenVoicePolicy.clamp(SWIPE_X, SWIPE_TO_Y, s.left, s.top, s.right, s.bottom);
        log("refresh swipe " + from[1] + "→" + to[1]);
        gesture(from[0], from[1], to[0], to[1], SWIPE_MS);
    }

    // ------------------------------------------------------------------ stop Even, come back

    /**
     * Force-stops Even through its app info: «Остановить», then (polled up to {@link #CONFIRM_MS}) the
     * dialog's «Да» / «ОК» / «OK» / «Остановить». True only when the stop is verified: the app info's
     * «Остановить» is disabled (Even is not running).
     */
    private boolean stopEven() {
        try {
            svc.startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + EVEN)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: app details", e);
            return false;
        }
        // Phases: 0 tap «Остановить», 1 confirm in the dialog, 2 verify (the button is disabled).
        long end = SystemClock.uptimeMillis() + STOP_MS, at = 0;
        int phase = 0, taps = 0;
        EvenVoicePolicy.Node stop = null;
        SystemClock.sleep(SETTLE_MS);
        while (SystemClock.uptimeMillis() < end) {
            long now = SystemClock.uptimeMillis();
            Snap s = read(false);
            EvenVoicePolicy.Node button = EvenVoicePolicy.stopButton(s.nodes);
            boolean dialog = EvenVoicePolicy.dialogOpen(s.nodes);
            if (phase == 0) {
                if (dialog) {                                            // a dialog already open: confirm it
                    phase = 1;
                    at = now;
                } else if (button != null) {
                    if (!button.enabled) { log(taps == 0 ? "Even is not running" : "stop verified"); return true; }
                    if (taps >= STOP_TRIES) return false;
                    taps++;
                    click(s, button);
                    stop = button;
                    at = now;
                    phase = 1;
                }
            } else if (phase == 1) {
                EvenVoicePolicy.Node yes = EvenVoicePolicy.confirmStop(s.nodes, stop);
                if (yes != null) {
                    click(s, yes);
                    at = now;
                    phase = 2;
                    log("force stop confirmed");
                } else if (!dialog && button != null && !button.enabled) {
                    log("stopped without a dialog");
                    return true;
                } else if (now - at > CONFIRM_MS) {
                    phase = 0;                                           // no dialog in time: tap «Остановить» again
                }
            } else {
                if (!dialog && button != null && !button.enabled) { log("stop verified"); return true; }
                if (dialog && now - at > 1500) {                         // still open: confirm again
                    EvenVoicePolicy.Node yes = EvenVoicePolicy.confirmStop(s.nodes, stop);
                    if (yes != null) click(s, yes);
                    at = now;
                } else if (!dialog && now - at > CONFIRM_MS) {
                    phase = 0;                                           // still enabled: stop again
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

    /**
     * One reading of the screen: policy nodes and their AccessibilityNodeInfo (same index = node id), and
     * the visible area of the windows read (left, top, right, bottom) for tap points.
     */
    private static final class Snap {
        final List<EvenVoicePolicy.Node> nodes = new ArrayList<>();
        final List<AccessibilityNodeInfo> infos = new ArrayList<>();
        int left, top, right, bottom;
    }

    /** Visible nodes of the application windows: Even's only (evenOnly), or every app's but G2 Snap's. */
    private Snap read(boolean evenOnly) {
        Snap s = new Snap();
        DisplayMetrics dm = svc.getResources().getDisplayMetrics();
        s.right = dm.widthPixels;
        s.bottom = dm.heightPixels;
        List<AccessibilityNodeInfo> roots = new ArrayList<>();
        List<Rect> areas = new ArrayList<>();
        try {
            List<AccessibilityWindowInfo> windows = svc.getWindows();
            if (windows != null) {
                for (AccessibilityWindowInfo w : windows) {
                    if (w.getType() != AccessibilityWindowInfo.TYPE_APPLICATION) continue;
                    AccessibilityNodeInfo r = w.getRoot();
                    if (r == null) continue;
                    Rect area = new Rect();
                    w.getBoundsInScreen(area);
                    roots.add(r);
                    areas.add(area);
                }
            }
            if (roots.isEmpty()) {
                AccessibilityNodeInfo r = svc.getRootInActiveWindow();
                if (r != null) { roots.add(r); areas.add(new Rect()); }
            }
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: windows", e);
        }
        String own = svc.getPackageName();
        Rect b = new Rect();
        boolean area = false;
        for (int k = 0; k < roots.size(); k++) {
            AccessibilityNodeInfo root = roots.get(k);
            CharSequence p = root.getPackageName();
            String pkg = p == null ? "" : p.toString();
            if (evenOnly ? !EVEN.equals(pkg) : own.equals(pkg)) continue;
            Rect a = areas.get(k);
            if (!a.isEmpty()) {
                if (!area) { s.left = a.left; s.top = a.top; s.right = a.right; s.bottom = a.bottom; area = true; }
                else { s.left = Math.min(s.left, a.left); s.top = Math.min(s.top, a.top); s.right = Math.max(s.right, a.right); s.bottom = Math.max(s.bottom, a.bottom); }
            }
            ArrayDeque<AccessibilityNodeInfo> stack = new ArrayDeque<>();
            stack.push(root);
            while (!stack.isEmpty() && s.nodes.size() < 3000) {
                AccessibilityNodeInfo n = stack.pop();
                try {
                    if (n.isVisibleToUser()) {
                        n.getBoundsInScreen(b);
                        s.nodes.add(new EvenVoicePolicy.Node(s.infos.size(), str(n.getText()), str(n.getContentDescription()),
                                b.left, b.top, b.right, b.bottom, n.isClickable(), n.isEnabled()));
                        s.infos.add(n);
                    }
                    for (int i = n.getChildCount() - 1; i >= 0; i--) {             // tree order
                        AccessibilityNodeInfo c = n.getChild(i);
                        if (c != null) stack.push(c);                              // a child can vanish: null (live test NPE)
                    }
                } catch (RuntimeException e) {
                    Log.w(TAG, "voice: node", e);
                }
            }
        }
        if (evenOnly && !s.nodes.isEmpty()) lastEvenSeen = SystemClock.uptimeMillis();
        return s;
    }

    /** An Even tap unless one was made within {@link #TAP_GAP_MS}. True = tapped. */
    private boolean tapThrottled(Snap s, EvenVoicePolicy.Node n) {
        if (SystemClock.uptimeMillis() - lastTap < TAP_GAP_MS) return false;
        tap(s, n);
        return true;
    }

    /**
     * An Even (Flutter) tap: a dispatched gesture at the node's visible center (clipped to the screen;
     * Flutter ignored ACTION_CLICK on the home tile in the live test), ACTION_CLICK only if no gesture.
     */
    private void tap(Snap s, EvenVoicePolicy.Node n) {
        lastTap = SystemClock.uptimeMillis();
        int[] p = EvenVoicePolicy.tapPoint(n, s.left, s.top, s.right, s.bottom);
        log("tap " + n + (p == null ? " off screen" : " at " + p[0] + "," + p[1]));
        if (p != null && gesture(p[0], p[1], p[0], p[1], 60)) return;
        try { s.infos.get(n.id).performAction(AccessibilityNodeInfo.ACTION_CLICK); } catch (RuntimeException ignored) {}
    }

    /** A Settings tap: ACTION_CLICK, or a tap gesture at the node's visible center if the node refuses it. */
    private void click(Snap s, EvenVoicePolicy.Node n) {
        lastTap = SystemClock.uptimeMillis();
        log("tap " + n);
        boolean ok = false;
        try { ok = s.infos.get(n.id).performAction(AccessibilityNodeInfo.ACTION_CLICK); } catch (RuntimeException ignored) {}
        if (ok) return;
        int[] p = EvenVoicePolicy.tapPoint(n, s.left, s.top, s.right, s.bottom);
        if (p != null) gesture(p[0], p[1], p[0], p[1], 60);
    }

    /** A one-stroke gesture (a tap when both points are the same). True = dispatched. */
    private boolean gesture(int x1, int y1, int x2, int y2, long ms) {
        try {
            Path path = new Path();
            path.moveTo(x1, y1);
            if (x1 != x2 || y1 != y2) path.lineTo(x2, y2);
            GestureDescription gd = new GestureDescription.Builder()
                    .addStroke(new GestureDescription.StrokeDescription(path, 0, ms)).build();
            return ((AccessibilityService) svc).dispatchGesture(gd, null, null);
        } catch (RuntimeException e) {
            Log.w(TAG, "voice: gesture", e);
            return false;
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
