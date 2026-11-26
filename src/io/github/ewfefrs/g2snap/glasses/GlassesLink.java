package io.github.ewfefrs.g2snap.glasses;

import android.annotation.SuppressLint;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothGatt;
import android.bluetooth.BluetoothGattCallback;
import android.bluetooth.BluetoothGattCharacteristic;
import android.bluetooth.BluetoothGattDescriptor;
import android.bluetooth.BluetoothGattService;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothProfile;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanResult;
import android.content.Context;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/**
 * Direct BLE link to both G2 temples, ported from «Сечения» (g2fig/G2Link, firmware 2.4.0.24).
 * The Even app must be stopped so the temples advertise. Right temple first, MTU 247,
 * 7 auth packets, link heartbeat every 1.2 s on both temples. Pages go to the right temple
 * only as one EvenHub page that is rebuilt between a native list, a keyboard list under a header
 * text, a full-lens text and a 2 x 2 grid of 4-bit BMP tiles. All link work runs on one thread, so writes never overlap.
 * {@link #disconnect()} releases both temples' GATT so the Even app can take them back.
 * <p>Meant to be a process singleton: each instance owns a HandlerThread and the temples
 * accept one link at a time. {@link #close()} ends an instance for good.
 */
@SuppressLint("MissingPermission")
public final class GlassesLink {
    /**
     * Link callbacks. Threads: {@link #status}, {@link #ready} and {@link #lost} may come from
     * the link thread or a Bluetooth binder thread; {@link #gesture} and {@link #menuPick} come
     * from a binder thread and may repeat for one touch (debounce ~400 ms). Never the UI thread:
     * post to it before touching views, and do not block.
     */
    public interface Listener {
        void status(String s);
        /** 0 tap, 1 swipe up, 2 swipe down, 3 double tap (as in the Even Hub SDK). */
        void gesture(int type);
        void menuPick(int index);
        void ready();
        /** The link dropped on its own (not via {@link #disconnect()}); both temples are released. */
        void lost();
        /** A connect attempt ended without a link: 0 Bluetooth off, 1 no temples found, 2 a temple did not connect. */
        default void failed(int kind) {}
    }

    public static final int FAIL_BLUETOOTH = 0, FAIL_NOT_FOUND = 1, FAIL_CONNECT = 2;

    static final String TAG = "G2Glasses";
    static final UUID WRITE = UUID.fromString("00002760-08c2-11e1-9073-0e8ac72e5401");
    static final UUID NOTIFY = UUID.fromString("00002760-08c2-11e1-9073-0e8ac72e5402");
    static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
    static final int MAX_WRITE = 240, FRAGMENT = 3800, WINDOW = 3;   // phone link: full 240-byte writes

    final class Arm {
        final String label; BluetoothGatt gatt; BluetoothGattCharacteristic write; int mtu = 23, seq = 0x40;
        final Semaphore op = new Semaphore(0);
        CountDownLatch connected = new CountDownLatch(1), mtuDone = new CountDownLatch(1), services = new CountDownLatch(1),
                cccd = new CountDownLatch(1), down = new CountDownLatch(1);
        volatile boolean up;
        final Assembler asm = new Assembler();
        Arm(String l) { label = l; }
    }

    private static final int MODE_LIST = 1, MODE_TEXT = 2, MODE_IMAGES = 3, MODE_KEYBOARD = 4;

    private final Context ctx;
    private final Listener ui;
    private final HandlerThread thread = new HandlerThread("g2glasses");
    private final Handler h;
    final Arm R = new Arm("R"), L = new Arm("L");
    private volatile boolean pageReady, wantHeartbeat;
    /** Armed while the link is live; the first drop wins, so lost() fires once per link. */
    final Once live = new Once();
    private volatile int request;              // newer page requests cancel older ones
    private int magic = 20, session = 1;
    private final Object ackLock = new Object();
    private int lastAckCmd = -1, lastAckMagic = -1;
    /**
     * Set on the caller's thread by {@link #keyboard} (cleared by menu/text/show), so list taps are
     * filtered by what the UI asked for: only container 1 "hud" while the keyboard is wanted, never
     * "hud" otherwise (stale key taps must not become menu picks).
     */
    private volatile boolean keyboardWanted;

    public GlassesLink(Context ctx, Listener l) {
        this.ctx = ctx.getApplicationContext(); ui = l; thread.start(); h = new Handler(thread.getLooper());
    }

    public boolean connected() { return R.up && L.up; }

    // ---------------------------------------------------------------- connect
    public void connect() { h.post(this::doConnect); }

    private void doConnect() {
        if (connected()) { ui.status("Очки уже подключены"); return; }
        live.disarm(); wantHeartbeat = false; pageReady = false;
        h.removeCallbacks(heartbeat);
        close(R); close(L);
        BluetoothManager bm = (BluetoothManager) ctx.getSystemService(Context.BLUETOOTH_SERVICE);
        BluetoothAdapter ad = bm == null ? null : bm.getAdapter();
        if (ad == null || !ad.isEnabled()) { ui.status("Включите Bluetooth"); ui.failed(FAIL_BLUETOOTH); return; }
        BluetoothDevice[] dev = new BluetoothDevice[2];   // 0 = left, 1 = right
        ui.status("Ищу очки…");
        // Paired temples first: when the Even app already holds the link, they do not advertise,
        // but a second GATT client on the same phone can share that link.
        for (BluetoothDevice d : ad.getBondedDevices()) {
            String n = d.getName();
            if (n == null || !n.contains("G2")) continue;
            if (n.contains("_L_")) dev[0] = d; else if (n.contains("_R_")) dev[1] = d;
        }
        Log.d(TAG, "bonded L=" + dev[0] + " R=" + dev[1]);
        if (dev[0] == null || dev[1] == null) scan(ad, dev);
        if (dev[0] == null || dev[1] == null) {
            ui.status("Очки не найдены. Остановите приложение Even (Настройки → Приложения → Even → Остановить) и попробуйте снова.");
            ui.failed(FAIL_NOT_FOUND);
            return;
        }
        for (Arm a : new Arm[]{R, L}) {
            BluetoothDevice d = a == R ? dev[1] : dev[0];
            ui.status("Подключаю " + (a == R ? "правую" : "левую") + " дужку…");
            if (!open(a, d)) {
                ui.status("Не удалось подключить " + (a == R ? "правую" : "левую") + " дужку. Повторите.");
                release(R); release(L);
                ui.failed(FAIL_CONNECT);
                return;
            }
        }
        live.arm();                                          // first: a drop from here on reports lost()
        wantHeartbeat = true;
        h.removeCallbacks(heartbeat);                        // never two heartbeat chains
        h.postDelayed(heartbeat, 1200);
        ui.status("Очки подключены");
        ui.ready();
    }

    private void scan(BluetoothAdapter ad, BluetoothDevice[] dev) {
        BluetoothLeScanner sc = ad.getBluetoothLeScanner();
        if (sc == null) return;
        int[] rssi = {-999, -999};
        ScanCallback cb = new ScanCallback() {
            @Override public void onScanResult(int type, ScanResult r) {
                BluetoothDevice d = r.getDevice();
                String n = r.getScanRecord() != null ? r.getScanRecord().getDeviceName() : null;
                if (n == null) n = d.getName();
                if (n == null || !n.contains("G2")) return;
                int side = n.contains("_L_") ? 0 : n.contains("_R_") ? 1 : -1;
                synchronized (rssi) { if (side >= 0 && r.getRssi() > rssi[side]) { rssi[side] = r.getRssi(); dev[side] = d; } }
            }
        };
        sc.startScan(cb);
        long end = SystemClock.uptimeMillis() + 8000;
        while (SystemClock.uptimeMillis() < end && (dev[0] == null || dev[1] == null)) SystemClock.sleep(200);
        SystemClock.sleep(dev[0] != null && dev[1] != null ? 600 : 0);   // a moment more for the stronger copy
        try { sc.stopScan(cb); } catch (RuntimeException ignored) {}
    }

    private boolean open(Arm a, BluetoothDevice d) {
        a.connected = new CountDownLatch(1); a.mtuDone = new CountDownLatch(1); a.services = new CountDownLatch(1);
        a.cccd = new CountDownLatch(1); a.down = new CountDownLatch(1);
        for (int attempt = 0; attempt < 3 && !a.up; attempt++) {
            a.gatt = d.connectGatt(ctx, false, callback(a), BluetoothDevice.TRANSPORT_LE);
            if (await(a.connected, 8000) && a.up) break;
            close(a); SystemClock.sleep(400);
            a.connected = new CountDownLatch(1); a.down = new CountDownLatch(1);
        }
        if (!a.up) return false;
        a.gatt.requestConnectionPriority(BluetoothGatt.CONNECTION_PRIORITY_HIGH);
        a.gatt.requestMtu(247); await(a.mtuDone, 3000);
        if (!a.gatt.discoverServices() || !await(a.services, 8000)) return false;
        BluetoothGattCharacteristic notify = null;
        for (BluetoothGattService s : a.gatt.getServices())
            for (BluetoothGattCharacteristic c : s.getCharacteristics()) {
                if (WRITE.equals(c.getUuid())) a.write = c;
                if (NOTIFY.equals(c.getUuid())) notify = c;
            }
        if (a.write == null || notify == null) return false;
        a.gatt.setCharacteristicNotification(notify, true);
        BluetoothGattDescriptor dsc = notify.getDescriptor(CCCD);
        if (dsc != null) { writeDescriptor(a.gatt, dsc, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE); await(a.cccd, 3000); }
        byte[][] auth = Proto.auth(System.currentTimeMillis() / 1000);
        for (int i = 0; i < auth.length; i++) { send(a, 0x80, (i == 0 || i == 3 || i == 4) ? 0 : 0x20, auth[i]); SystemClock.sleep(100); }
        SystemClock.sleep(500);
        return a.up;
    }

    @SuppressWarnings("deprecation")
    private static void writeDescriptor(BluetoothGatt g, BluetoothGattDescriptor d, byte[] v) {
        if (Build.VERSION.SDK_INT >= 33) g.writeDescriptor(d, v);
        else { d.setValue(v); g.writeDescriptor(d); }
    }

    private BluetoothGattCallback callback(Arm a) {
        return new BluetoothGattCallback() {
            @Override public void onConnectionStateChange(BluetoothGatt g, int status, int state) {
                a.up = state == BluetoothProfile.STATE_CONNECTED;
                a.connected.countDown();
                if (!a.up) { a.down.countDown(); dropped(a); }
            }
            @Override public void onMtuChanged(BluetoothGatt g, int mtu, int status) { a.mtu = mtu; a.mtuDone.countDown(); }
            @Override public void onServicesDiscovered(BluetoothGatt g, int status) { a.services.countDown(); }
            @Override public void onDescriptorWrite(BluetoothGatt g, BluetoothGattDescriptor d, int status) { a.cccd.countDown(); }
            @Override public void onCharacteristicWrite(BluetoothGatt g, BluetoothGattCharacteristic c, int status) { a.op.release(); }
            @Override public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic c, byte[] v) { received(a, v); }
            @SuppressWarnings("deprecation")
            @Override public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic c) {
                if (Build.VERSION.SDK_INT < 33) { byte[] v = c.getValue(); if (v != null) received(a, v.clone()); }
            }
        };
    }

    /** A temple dropped while the link was in use: report once, release both temples. */
    private void dropped(Arm a) {
        if (!live.fire()) return;                            // connecting, our own disconnect(), or the other temple won
        wantHeartbeat = false; pageReady = false;
        ++request;                                           // cancel queued pages
        ui.status("Связь с " + (a == R ? "правой" : "левой") + " дужкой потеряна. Нажмите «Подключить».");
        ui.lost();
        // lost() may have called connect(): that doConnect runs first and, if it re-armed,
        // owns the new heartbeat and GATTs. Only a still-dead link is cleaned up here.
        h.post(() -> {
            if (!live.armed()) {
                h.removeCallbacks(heartbeat);
                release(R); release(L);
            }
        });
    }

    private static boolean await(CountDownLatch l, long ms) {
        try { return l.await(ms, TimeUnit.MILLISECONDS); } catch (InterruptedException e) { return false; }
    }

    private void close(Arm a) {
        a.up = false;
        if (a.gatt != null) { try { a.gatt.disconnect(); a.gatt.close(); } catch (RuntimeException ignored) {} }
        a.gatt = null; a.write = null; a.asm.reset();
    }

    /** Clean release: disconnect, wait for the stack to confirm, then close the GATT client. */
    private void release(Arm a) {
        BluetoothGatt g = a.gatt;
        if (g != null && a.up) {
            try { g.disconnect(); } catch (RuntimeException ignored) {}
            await(a.down, 1500);
        }
        close(a);
    }

    // ---------------------------------------------------------------- write
    @SuppressWarnings("deprecation")
    private int writeOnce(Arm a, byte[] p) {
        if (Build.VERSION.SDK_INT >= 33) return a.gatt.writeCharacteristic(a.write, p, BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE);
        a.write.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE);
        a.write.setValue(p);
        return a.gatt.writeCharacteristic(a.write) ? BluetoothGatt.GATT_SUCCESS : BluetoothGatt.GATT_FAILURE;
    }

    private boolean write(Arm a, byte[] p) {
        if (!a.up || a.gatt == null || a.write == null) return false;
        a.op.drainPermits();
        int rc;
        try {
            rc = writeOnce(a, p);
            for (int i = 0; rc != BluetoothGatt.GATT_SUCCESS && i < 20 && a.up; i++) {   // stack busy: retry shortly
                SystemClock.sleep(10);
                rc = writeOnce(a, p);
            }
        } catch (RuntimeException e) { Log.w(TAG, "write failed", e); return false; }
        if (rc != BluetoothGatt.GATT_SUCCESS) return false;
        try { a.op.tryAcquire(300, TimeUnit.MILLISECONDS); } catch (InterruptedException ignored) {}
        return true;
    }

    private boolean send(Arm a, int sid, int flag, byte[] pb) {
        int max = Math.min(Math.max(a.mtu - 3, 20), MAX_WRITE);
        List<byte[]> fr = Proto.frames(a.seq, sid, flag, pb, max);
        a.seq = (a.seq + 1) & 0xff;
        for (byte[] p : fr) {
            if (!write(a, p)) return false;
            SystemClock.sleep(fr.size() > 1 ? 4 : 10);
        }
        return true;
    }

    private final Runnable heartbeat = new Runnable() {
        @Override public void run() {
            if (!wantHeartbeat) return;
            if (R.up) send(R, 0x80, 0x00, Proto.LINK_HEARTBEAT);
            if (L.up) send(L, 0x80, 0x00, Proto.LINK_HEARTBEAT);
            if (pageReady && R.up) send(R, 0xE0, 0x20, Proto.hubHeartbeat(nextMagic()));
            h.postDelayed(this, 1200);
        }
    };

    private int nextMagic() {
        magic = magic >= 120 ? 1 : magic + 1;
        synchronized (ackLock) { acked[magic] = false; }
        return magic;
    }

    // ---------------------------------------------------------------- receive
    private void received(Arm a, byte[] v) {
        byte[][] out = new byte[1][]; int[] sidFlag = new int[2];
        if (!a.asm.feed(v, out, sidFlag)) return;
        if (sidFlag[0] != 0xE0 || a != R) return;
        byte[] pb = out[0];
        Proto.Event ev = Proto.hubEvent(pb);
        if (ev != null) {
            // Only touches on our page count: a list tap, the text layer (kind 2), or a system double tap.
            // A bare system event (kind 3, no type) follows every image fragment: not a tap.
            if (ev.kind == 1 && ev.type == 0) {
                boolean hud = ev.container == 1 && "hud".equals(ev.name);
                if (hud == keyboardWanted) ui.menuPick(ev.index);
                else Log.d(TAG, "list tap of " + ev.container + "/" + ev.name + " dropped");
            }
            else if (ev.kind == 2 || (ev.kind == 3 && ev.type == 3)) ui.gesture(ev.type);
            return;
        }
        List<Proto.Field> fs = Proto.fields(pb);
        synchronized (ackLock) {
            lastAckCmd = (int) Proto.num(fs, 1, -1); lastAckMagic = (int) Proto.num(fs, 2, -1);
            if (lastAckMagic >= 0 && lastAckMagic < acked.length) acked[lastAckMagic] = true;
            ackLock.notifyAll();
        }
    }

    private final boolean[] acked = new boolean[128];

    /** Waits until magic m was acknowledged at some point after it was handed out. */
    private boolean waitAcked(int m, long ms) {
        long end = SystemClock.uptimeMillis() + ms;
        synchronized (ackLock) {
            while (!acked[m]) {
                long left = end - SystemClock.uptimeMillis();
                if (left <= 0) return false;
                try { ackLock.wait(left); } catch (InterruptedException e) { return false; }
            }
        }
        return true;
    }

    private boolean waitAck(int m, long ms) {
        long end = SystemClock.uptimeMillis() + ms;
        synchronized (ackLock) {
            while (lastAckMagic != m) {
                long left = end - SystemClock.uptimeMillis();
                if (left <= 0) return false;
                try { ackLock.wait(left); } catch (InterruptedException e) { return false; }
            }
        }
        return true;
    }

    // ---------------------------------------------------------------- pages
    private volatile int mode;
    private boolean warmedUp;

    private interface Create { byte[] build(int magic); }

    /** Opens the EvenHub page once: prelude + CREATE. Returns false if it was already open. */
    private boolean ensurePage(Create create, int newMode) {
        if (pageReady) return false;
        ui.status("Открываю страницу на очках…");
        write(R, Proto.PRELUDE); SystemClock.sleep(400);
        int m = nextMagic();
        send(R, 0xE0, 0x20, create.build(m));
        waitAck(m, 2500);                 // createOK is often silent: go on regardless
        pageReady = true; mode = newMode; warmedUp = false;
        SystemClock.sleep(300);
        send(R, 0xE0, 0x20, Proto.hubHeartbeat(nextMagic()));
        return true;
    }

    /** Shows a native list menu on the glasses (tap = item index, double tap = gesture 3). */
    public void menu(String[] items) {
        final String[] copy = items == null || items.length == 0 ? new String[]{"…"} : items.clone();
        keyboardWanted = false;
        final int my = ++request;
        h.post(() -> {
            if (my != request || !connected()) return;
            if (!ensurePage(m -> Proto.createList(m, copy), MODE_LIST)) {
                int m = nextMagic();
                send(R, 0xE0, 0x20, Proto.rebuildList(m, copy));
                waitAck(m, 2000);
            }
            mode = MODE_LIST;
            if (my == request) ui.status("Меню на очках");
        });
    }

    /** Shows a full-lens text that takes taps and swipes (reported via {@link Listener#gesture}). */
    public void text(String content) {
        final String body = Proto.clip(content, Proto.MAX_TEXT);
        keyboardWanted = false;
        final int my = ++request;
        h.post(() -> {
            if (my != request || !connected()) return;
            if (!ensurePage(m -> Proto.createText(m, body), MODE_TEXT)) {
                int m = nextMagic();
                send(R, 0xE0, 0x20, Proto.rebuildText(m, body));
                waitAck(m, 2000);
            }
            mode = MODE_TEXT;
            if (my == request) ui.status("Текст на очках");
        });
    }

    /**
     * Shows the chat keyboard (EvenStudy nativeListWithHeader): a native list of keys (1..20; the
     * firmware scrolls it, a tap reports the row via {@link Listener#menuPick}) under a header text.
     * Opens the page if none is open, else rebuilds it.
     */
    public void keyboard(String header, String[] labels) {
        final String head = Proto.clip(header, Proto.MAX_TEXT);
        final String[] keys = labels == null || labels.length == 0 ? new String[]{"…"}
                : Arrays.copyOf(labels, Math.min(labels.length, Proto.MAX_LIST_ITEMS));
        keyboardWanted = true;
        final int my = ++request;
        h.post(() -> {
            if (my != request || !connected()) return;
            if (!ensurePage(m -> Proto.listWithHeader(m, head, keys, true), MODE_KEYBOARD)) {
                int m = nextMagic();
                send(R, 0xE0, 0x20, Proto.listWithHeader(m, head, keys, false));
                waitAck(m, 2000);
            }
            mode = MODE_KEYBOARD;
            if (my == request) ui.status("Клавиатура на очках");
        });
    }

    /**
     * Replaces only the keyboard header text (textContainerUpgrade), so the list keeps its focused row.
     * A no-op unless the keyboard page is on the glasses, or when a newer page was asked for meanwhile.
     * Never cancels a queued {@link #keyboard} call.
     */
    public void header(String content) {
        final String body = Proto.clip(content, Proto.MAX_TEXT);
        final int at = request;
        h.post(() -> {
            if (at != request || !connected() || !pageReady || mode != MODE_KEYBOARD) return;
            int m = nextMagic();
            send(R, 0xE0, 0x20, Proto.headerUpdate(m, body));
            waitAck(m, 1000);
        });
    }

    /** Shows a picture given as its 4 BMP tiles (TL, TR, BL, BR); a newer call cancels this one. */
    public void show(byte[][] tiles, Runnable done) {
        keyboardWanted = false;
        final int my = ++request;
        h.post(() -> {
            if (my != request) return;
            if (!connected()) { ui.status("Сначала подключите очки"); return; }
            if (tiles == null || tiles.length < 4) { ui.status("Нет картинки"); return; }
            ensurePage(m -> Proto.createList(m, new String[]{"…"}), MODE_LIST);
            if (mode != MODE_IMAGES) {
                int m = nextMagic();
                send(R, 0xE0, 0x20, Proto.rebuildImages(m));
                waitAck(m, 2000);
                mode = MODE_IMAGES;
                SystemClock.sleep(200);
                if (!warmedUp) { sendTile(0, blankTile(), my); warmedUp = true; }   // first burst after a page change is dropped
            }
            ui.status("Отправляю на очки…");
            for (int t = 0; t < 4; t++) {
                if (my != request) return;
                if (!sendTile(t, tiles[t], my)) { if (my == request) ui.status("Не удалось отправить картинку, повторите."); return; }
                send(R, 0xE0, 0x20, Proto.hubHeartbeat(nextMagic()));
            }
            if (my == request) { ui.status("На очках"); if (done != null) done.run(); }
        });
    }

    private final int[] sent = new int[WINDOW];

    private boolean sendTile(int t, byte[] bmp, int my) {
        session += 2;
        int frags = (bmp.length + FRAGMENT - 1) / FRAGMENT;
        if (frags == 0) return true;
        for (int i = 0; i < frags; i++) {
            if (my != request) return false;
            byte[] part = Arrays.copyOfRange(bmp, i * FRAGMENT, Math.min(bmp.length, (i + 1) * FRAGMENT));
            int m = nextMagic();
            if (i >= WINDOW) waitAcked(sent[i % WINDOW], 1500);   // at most WINDOW fragments in flight
            sent[i % WINDOW] = m;
            if (!send(R, 0xE0, 0x20, Proto.image(m, t, session, bmp.length, i, part))) return false;
        }
        waitAcked(sent[(frags - 1) % WINDOW], 1500);              // the tile is complete
        return true;
    }

    private static byte[] blankTile() {
        int w = 288, hh = 144, stride = ((w + 1) / 2 + 3) & ~3, off = 14 + 40 + 64;
        byte[] b = new byte[off + stride * hh];
        b[0] = 'B'; b[1] = 'M'; le32(b, 2, b.length); le32(b, 10, off); le32(b, 14, 40); le32(b, 18, w); le32(b, 22, hh);
        b[26] = 1; b[28] = 4; le32(b, 34, stride * hh); le32(b, 46, 16); le32(b, 50, 16);
        for (int i = 0; i < 16; i++) { b[54 + 4 * i] = b[55 + 4 * i] = b[56 + 4 * i] = (byte) (i * 17); }
        return b;
    }

    private static void le32(byte[] b, int o, int v) { b[o] = (byte) v; b[o + 1] = (byte) (v >> 8); b[o + 2] = (byte) (v >> 16); b[o + 3] = (byte) (v >> 24); }

    /** Closes the page and releases both temples' GATT clients, so the Even app can reconnect. */
    public void disconnect() {
        live.disarm();                                       // a drop from here on is ours
        ++request;                                           // drop queued pages
        h.post(() -> {
            boolean wasUp = R.up || L.up || R.gatt != null || L.gatt != null;
            live.disarm();                                   // from here a drop is ours, not "lost"
            wantHeartbeat = false;
            h.removeCallbacks(heartbeat);
            if (pageReady && R.up) send(R, 0xE0, 0x20, Proto.shutdown(nextMagic()));
            pageReady = false;
            release(R); release(L);
            if (wasUp) ui.status("Очки отключены. Можно снова открыть приложение Even.");
        });
    }

    /** {@link #disconnect()} and wait until both temples are released (or ms passed). Not on the link thread. */
    public boolean disconnectAndWait(long ms) {
        disconnect();
        CountDownLatch done = new CountDownLatch(1);
        h.post(done::countDown);                             // runs after the release posted by disconnect()
        return await(done, ms);
    }

    /**
     * Ends this instance: {@link #disconnect()}, then stops the link thread once that is done.
     * Calls made afterwards are ignored. Use it only when the process-wide link is torn down.
     */
    public void close() {
        disconnect();
        h.post(thread::quitSafely);
    }

    /** Reassembles AA-framed notifications (one message may span several packets). */
    static final class Assembler {
        private final ByteArrayOutputStream pending = new ByteArrayOutputStream();
        private int seq, sid, flag, total, next;
        void reset() { pending.reset(); total = next = 0; }
        boolean feed(byte[] p, byte[][] out, int[] sidFlag) {
            if (p.length < 8 || (p[0] & 0xff) != 0xaa || ((p[1] & 0xff) != 0x12 && (p[1] & 0xff) != 0x21) || (p[3] & 0xff) != p.length - 8
                    || p[4] == 0 || p[5] == 0 || (p[5] & 0xff) > (p[4] & 0xff)) { reset(); return false; }
            if (p[5] == 1) { reset(); seq = p[2] & 0xff; total = p[4] & 0xff; sid = p[6] & 0xff; flag = p[7] & 0xff; next = 1; }
            if (total == 0 || (p[2] & 0xff) != seq || (p[5] & 0xff) != next) { reset(); return false; }
            pending.write(p, 8, p.length - 8);
            if (next++ < total) return false;
            byte[] all = pending.toByteArray();
            reset();
            if (all.length < 2) return false;
            out[0] = Arrays.copyOf(all, all.length - 2);    // the last two bytes are the CRC
            sidFlag[0] = sid; sidFlag[1] = flag;
            Log.d(TAG, "rx sid=" + Integer.toHexString(sid) + " " + Proto.toHex(out[0]));
            return true;
        }
    }
}
