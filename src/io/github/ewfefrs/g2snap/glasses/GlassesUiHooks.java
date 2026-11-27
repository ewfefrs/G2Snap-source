package io.github.ewfefrs.g2snap.glasses;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.Intent;
import android.graphics.drawable.GradientDrawable;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Main-screen glasses pill in the top row (after «Последний ответ»): a plain coloured pill with no
 * visible text (contentDescription «Очки» for accessibility only): grey = not connected,
 * amber = connecting, green = connected. Tap connects (asks for "Nearby devices" first on Android 12+), long press
 * disconnects. When no glasses are found, a dialog offers to stop the Even app, which holds them.
 * On the first connect a dialog explains and then asks for the battery-optimisation exemption (so Android
 * does not put G2 Snap to sleep while it owns the glasses), and Android 13+ is asked for notifications
 * (the «очки подключены» / «связь потеряна» notices); each is asked once.
 */
public final class GlassesUiHooks {
    static final String TAG = "G2SnapFix";
    static final String EVEN_PACKAGE = "com.even.sg";
    static final String LABEL = "Очки";
    private static final int GREY = 0xff3a3a3a, GREEN = 0xff2e9e5b, AMBER = 0xff8a6d1f;
    private static final int REQUEST = 0x6732, NOTIFY_REQUEST = 0x6735;
    static final String BATTERY_ASKED = "glasses_battery_asked", NOTIFY_ASKED = "glasses_notify_asked";
    static final String BATTERY_TITLE = "Чтобы очки не отключались";
    static final String BATTERY_TEXT = "Пока очки подключены, G2Snap держит связь с ними в фоне. Android может усыпить "
            + "приложение для экономии батареи — тогда очки отключатся.\n\n"
            + "На следующем экране разрешите G2Snap работать без ограничений батареи.";

    private final Activity act;
    private final TextView pill;
    private final GlassesService glasses;
    private boolean resumed, pendingConnect, destroyed;
    private AlertDialog dialog;

    public static void attach(Activity a) {
        try {
            new GlassesUiHooks(a);
        } catch (Throwable t) {
            Log.w(TAG, "glasses button", t);
        }
    }

    private GlassesUiHooks(Activity a) {
        act = a;
        glasses = GlassesService.get(a);
        TextView anchor = (TextView) a.findViewById(a.getResources().getIdentifier("btnAnswer", "id", a.getPackageName()));
        ViewGroup row = (ViewGroup) anchor.getParent();
        pill = new TextView(a);
        // No visible label (user request 27.11.2026): only the status colour; «Очки» stays for TalkBack.
        pill.setText("");
        pill.setGravity(Gravity.CENTER);
        pill.setTextSize(TypedValue.COMPLEX_UNIT_PX, anchor.getTextSize());
        pill.setMinHeight(anchor.getMinHeight() > 0 ? anchor.getMinHeight() : dp(36));
        pill.setMinWidth(dp(44));
        pill.setPadding(0, anchor.getPaddingTop(), 0, anchor.getPaddingBottom());
        pill.setContentDescription(LABEL);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                anchor.getLayoutParams() != null ? anchor.getLayoutParams().height : ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMarginStart(dp(8));
        lp.gravity = Gravity.CENTER_VERTICAL;
        row.addView(pill, row.indexOfChild(anchor) + 1, lp);
        pill.setOnClickListener(v -> tap());
        pill.setOnLongClickListener(v -> {
            GlassesService.disconnect(act);
            Toast.makeText(act, "Очки отключены. Можно снова открыть приложение Even.", Toast.LENGTH_SHORT).show();
            return true;
        });
        glasses.addWatcher(watcher);
        a.registerActivityLifecycleCallbacks(lifecycle);
        render();
    }

    private final GlassesService.Watcher watcher = new GlassesService.Watcher() {
        @Override public void changed(boolean stopEven) {
            if (destroyed) return;
            render();
            if (stopEven && resumed) showStopEven();
            else if (resumed && GlassesService.isConnected()) askBackgroundOnce();
        }
    };

    private void tap() {
        if (GlassesService.isConnected()) {
            Toast.makeText(act, "Очки подключены. Долгое нажатие — отключить.", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!GlassesService.permitted(act)) {
            pendingConnect = true;
            if (Build.VERSION.SDK_INT >= 31) {
                act.requestPermissions(new String[]{Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT}, REQUEST);
            }
            return;
        }
        connect();
    }

    private void connect() {
        GlassesService.connect(act);
        Toast.makeText(act, "Подключаю очки… Приложение Even должно быть остановлено.", Toast.LENGTH_SHORT).show();
        render();
    }

    private void render() {
        boolean on = GlassesService.isConnected(), busy = !on && GlassesService.isConnecting();
        pill.setText("");
        pill.setContentDescription(LABEL);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(on ? GREEN : busy ? AMBER : GREY);
        bg.setCornerRadius(dp(18));
        pill.setBackground(bg);
    }

    private void showStopEven() {
        if (dialog != null && dialog.isShowing()) return;
        dialog = new AlertDialog.Builder(act)
                .setTitle("Не удалось подключить очки")
                .setMessage("Остановите приложение Even, чтобы G2Snap подключился к очкам: пока Even работает, очки заняты им.\n\n"
                        + "Откроются сведения о приложении Even: нажмите «Остановить», вернитесь в G2Snap и снова нажмите цветную кнопку очков вверху.")
                .setPositiveButton("Остановить Even", (d, w) -> openEvenDetails())
                .setNegativeButton("Отмена", null)
                .show();
    }

    private void openEvenDetails() {
        try {
            act.startActivity(new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + EVEN_PACKAGE)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) {
            Log.w(TAG, "even details", e);
            Toast.makeText(act, "Откройте Настройки → Приложения → Even → Остановить", Toast.LENGTH_LONG).show();
        }
    }

    /** First connect: explain, then ask for the battery-optimisation exemption; then notifications. Once each. */
    private void askBackgroundOnce() {
        if (dialog != null && dialog.isShowing()) return;
        android.content.SharedPreferences p = act.getSharedPreferences(GlassesService.PREFS, 0);
        PowerManager pm = (PowerManager) act.getSystemService(android.content.Context.POWER_SERVICE);
        boolean exempt = pm == null || pm.isIgnoringBatteryOptimizations(act.getPackageName());
        if (!exempt && !p.getBoolean(BATTERY_ASKED, false)) {
            p.edit().putBoolean(BATTERY_ASKED, true).apply();
            dialog = new AlertDialog.Builder(act)
                    .setTitle(BATTERY_TITLE)
                    .setMessage(BATTERY_TEXT)
                    .setPositiveButton("Продолжить", (d, w) -> requestBatteryExemption())
                    .setNegativeButton("Не сейчас", (d, w) -> askNotificationsOnce())
                    .show();   // after «Продолжить» the notification question comes on the next resume
            return;
        }
        askNotificationsOnce();
    }

    @android.annotation.SuppressLint("BatteryLife")
    private void requestBatteryExemption() {
        try {
            act.startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:" + act.getPackageName())));
        } catch (RuntimeException e) {
            Log.w(TAG, "battery exemption", e);
            try {
                act.startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            } catch (RuntimeException ignored) {
                Toast.makeText(act, "Настройки → Приложения → G2Snap → Батарея → Без ограничений", Toast.LENGTH_LONG).show();
            }
        }
    }

    private void askNotificationsOnce() {
        if (Build.VERSION.SDK_INT < 33 || destroyed) return;
        if (act.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        android.content.SharedPreferences p = act.getSharedPreferences(GlassesService.PREFS, 0);
        if (p.getBoolean(NOTIFY_ASKED, false)) return;
        p.edit().putBoolean(NOTIFY_ASKED, true).apply();
        act.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFY_REQUEST);
    }

    private int dp(int v) {
        return Math.round(v * act.getResources().getDisplayMetrics().density);
    }

    private final Application.ActivityLifecycleCallbacks lifecycle = new Application.ActivityLifecycleCallbacks() {
        @Override public void onActivityResumed(Activity a) {
            if (a != act) return;
            resumed = true;
            render();
            if (GlassesService.isConnected() && !pendingConnect) askBackgroundOnce();
            if (pendingConnect) {           // back from the permission dialog
                pendingConnect = false;
                if (GlassesService.permitted(act)) connect();
                else Toast.makeText(act, "Без разрешения «Устройства поблизости» G2Snap не подключится к очкам.", Toast.LENGTH_LONG).show();
            }
        }
        @Override public void onActivityPaused(Activity a) { if (a == act) resumed = false; }
        @Override public void onActivityCreated(Activity a, Bundle b) {}
        @Override public void onActivityStarted(Activity a) {}
        @Override public void onActivityStopped(Activity a) {}
        @Override public void onActivitySaveInstanceState(Activity a, Bundle b) {}
        @Override public void onActivityDestroyed(Activity a) {
            if (a != act) return;
            destroyed = true;
            glasses.removeWatcher(watcher);
            act.unregisterActivityLifecycleCallbacks(this);
            if (dialog != null && dialog.isShowing()) dialog.dismiss();
        }
    };
}
