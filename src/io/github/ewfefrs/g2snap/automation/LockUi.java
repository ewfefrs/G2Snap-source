package io.github.ewfefrs.g2snap.automation;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.security.SecureRandom;
import java.util.Collections;
import java.util.Locale;

/**
 * Glasses lock (owner 2026-11-16): a section at the bottom of the settings.
 * Each button sends one command line to the glasses through the usual
 * Teleprompt path (Mode.EVEN_TEST: no chat, the last answer is not replaced).
 * The «Учёба» extension on the glasses reads the line, never shows it, and
 * while locked ignores every touch and shows nothing.
 *
 *   EVST P <16 hex key>                  pair (accepted only while unlocked)
 *   EVST L|U <8 hex counter> <16 hex mac>  lock / unlock
 *
 * mac = HalfSipHash-2-4 (64-bit output) of the letter and the counter
 * (4 bytes little-endian) under the key. The counter only grows, so a
 * script left in the Even app cannot be replayed.
 */
public final class LockUi {
    private static final String TAG = "glasses-lock";
    private static final String PREFS = "g2snap_lock";
    private LockUi() {}

    private static SharedPreferences prefs(Context a) { return a.getSharedPreferences(PREFS, 0); }
    private static int dp(Activity a, int v) { return Math.round(v * a.getResources().getDisplayMetrics().density); }

    private static TextView text(Activity a, String s, boolean heading) {
        TextView t = new TextView(a);
        t.setText(s);
        t.setTextColor(heading ? Color.WHITE : 0xffbbbbbb);
        t.setTextSize(heading ? 17 : 13);
        t.setPadding(0, dp(a, heading ? 18 : 6), 0, dp(a, 6));
        if (heading) t.setTypeface(null, Typeface.BOLD);
        return t;
    }

    private static Button button(Activity a, String s) {
        Button b = new Button(a);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextColor(0xffb3ffc3);
        b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(0xff252c29));
        b.setLayoutParams(new LinearLayout.LayoutParams(-1, dp(a, 52)));
        return b;
    }

    /** Appends the section at the very end of the settings list. */
    public static void attach(final Activity a, LinearLayout root) {
        if (root.findViewWithTag(TAG) != null) return;
        LinearLayout box = new LinearLayout(a);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setTag(TAG);
        box.addView(text(a, "Блокировка очков", true));
        final TextView status = text(a, statusText(a), false);
        box.addView(status);
        Button pair = button(a, "Привязать очки к телефону");
        pair.setOnClickListener(v -> new AlertDialog.Builder(a).setTitle("Привязка очков")
                .setMessage("Очки должны быть разблокированы, включены и подключены к приложению Even. "
                        + "На каждой дужке один раз откройте меню. После этого очки будут слушаться только этого телефона.")
                .setPositiveButton("Привязать", (d, w) -> {
                    send(a, "EVST P " + hex(key(a)));
                    prefs(a).edit().putBoolean("paired", true).apply();
                    status.setText(statusText(a));
                })
                .setNegativeButton("Отмена", null).show());
        box.addView(pair);
        Button lock = button(a, "Заблокировать очки");
        lock.setOnClickListener(v -> command(a, 'L', status));
        box.addView(lock);
        Button unlock = button(a, "Разблокировать очки");
        unlock.setOnClickListener(v -> command(a, 'U', status));
        box.addView(unlock);
        box.addView(text(a, "Заблокированные очки не реагируют на касания дужек и кольца и ничего не показывают. "
                + "После перезагрузки очков коснитесь дужки один раз, затем нажмите «Разблокировать».", false));
        root.addView(box);
    }

    private static String statusText(Context a) {
        return prefs(a).getBoolean("paired", false) ? "Очки привязаны к этому телефону." : "Очки ещё не привязаны.";
    }

    private static void command(Activity a, char op, TextView status) {
        command(a, op);
        status.setText(statusText(a));
    }

    /** Emergency lock (launcher entry «G2 Lock», e.g. on the side key's double press). */
    public static void lockNow(Context a) { command(a, 'L'); }

    private static boolean command(Context a, char op) {
        if (!prefs(a).getBoolean("paired", false)) {
            Toast.makeText(a, "Сначала привяжите очки в настройках G2 Snap", Toast.LENGTH_LONG).show();
            return false;
        }
        // The number is spent before sending: a lost command only skips it.
        long counter = (prefs(a).getLong("counter", 0) + 1) & 0xffffffffL;
        prefs(a).edit().putLong("counter", counter).commit();
        return send(a, line(key(a), op, (int) counter));
    }

    /** One command line; split like a wrapped script line, which the glasses skip. */
    static String line(byte[] key, char op, int counter) {
        byte[] m = {(byte) op, (byte) counter, (byte) (counter >>> 8), (byte) (counter >>> 16), (byte) (counter >>> 24)};
        byte[] mac = halfSipHash64(key, m);
        return String.format(Locale.ROOT, "EVST %c %08X %s %s", op, counter,
                hex(java.util.Arrays.copyOfRange(mac, 0, 4)), hex(java.util.Arrays.copyOfRange(mac, 4, 8)));
    }

    private static byte[] key(Context a) {
        String k = prefs(a).getString("key", null);
        if (k == null || k.length() != 16) {
            byte[] b = new byte[8];
            new SecureRandom().nextBytes(b);
            k = hex(b);
            prefs(a).edit().putString("key", k).putLong("counter", 0).commit();
        }
        byte[] out = new byte[8];
        for (int i = 0; i < 8; i++) out[i] = (byte) Integer.parseInt(k.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    private static boolean send(Context a, String text) {
        SnapService svc = SnapService.Companion.getInstance();
        if (svc == null) {
            Toast.makeText(a, "Включите службу G2 Snap в специальных возможностях", Toast.LENGTH_LONG).show();
        } else if (!svc.start(new SnapRequest(Mode.EVEN_TEST, Collections.emptyList(), "", text))) {
            Toast.makeText(a, "Служба занята — дождитесь конца отправки", Toast.LENGTH_LONG).show();
        } else {
            Toast.makeText(a, "Отправляю команду на очки…", Toast.LENGTH_SHORT).show();
            return true;
        }
        return false;
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format(Locale.ROOT, "%02x", x & 0xff));
        return s.toString();
    }

    private static int le32(byte[] b, int at) {
        return (b[at] & 0xff) | (b[at + 1] & 0xff) << 8 | (b[at + 2] & 0xff) << 16 | (b[at + 3] & 0xff) << 24;
    }

    /** HalfSipHash-2-4, 8-byte output (reference: Aumasson); same as g2_lock.c on the glasses. */
    static byte[] halfSipHash64(byte[] key, byte[] m) {
        int k0 = le32(key, 0), k1 = le32(key, 4);
        int[] v = {k0, k1 ^ 0xee, 0x6c796765 ^ k0, 0x74656462 ^ k1};
        int whole = m.length / 4 * 4;
        for (int i = 0; i < whole; i += 4) absorb(v, le32(m, i));
        int b = (m.length & 0xff) << 24;
        for (int i = whole; i < m.length; i++) b |= (m[i] & 0xff) << (8 * (i - whole));
        absorb(v, b);
        byte[] out = new byte[8];
        v[2] ^= 0xee; rounds(v, 4); put(out, 0, v[1] ^ v[3]);
        v[1] ^= 0xdd; rounds(v, 4); put(out, 4, v[1] ^ v[3]);
        return out;
    }

    private static void absorb(int[] v, int m) { v[3] ^= m; rounds(v, 2); v[0] ^= m; }

    private static void rounds(int[] v, int n) {
        while (n-- > 0) {
            v[0] += v[1]; v[1] = Integer.rotateLeft(v[1], 5); v[1] ^= v[0]; v[0] = Integer.rotateLeft(v[0], 16);
            v[2] += v[3]; v[3] = Integer.rotateLeft(v[3], 8); v[3] ^= v[2];
            v[0] += v[3]; v[3] = Integer.rotateLeft(v[3], 7); v[3] ^= v[0];
            v[2] += v[1]; v[1] = Integer.rotateLeft(v[1], 13); v[1] ^= v[2]; v[2] = Integer.rotateLeft(v[2], 16);
        }
    }

    private static void put(byte[] out, int at, int x) {
        out[at] = (byte) x; out[at + 1] = (byte) (x >>> 8); out[at + 2] = (byte) (x >>> 16); out[at + 3] = (byte) (x >>> 24);
    }
}
