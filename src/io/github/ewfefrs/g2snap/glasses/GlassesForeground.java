package io.github.ewfefrs.g2snap.glasses;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

/**
 * Foreground service (type connectedDevice) while G2 Snap owns the glasses, so Android / Samsung do not
 * freeze the process in the background and the link heartbeat keeps running. Ongoing notification
 * {@link #TEXT} with the action {@link #ACTION_LABEL}. Started on connect, stopped on disconnect or when
 * reconnecting gave up ({@link GlassesService}).
 * <p>Never stopped with stopService(): a service started with startForegroundService() that is stopped
 * before it called startForeground() crashes the app. {@link #stop} only clears {@link #wanted}; the
 * service calls startForeground() first and then stops itself.
 */
public final class GlassesForeground extends Service {
    static final String TAG = "G2SnapFix";
    static final String CHANNEL = "g2snap_glasses", ALERT_CHANNEL = "g2snap_glasses_alert";
    static final String ACTION_DISCONNECT = "io.github.ewfefrs.g2snap.glasses.DISCONNECT";
    static final String TEXT = "G2Snap: очки подключены", ACTION_LABEL = "Отключить";
    static final String LOST_TITLE = "Связь с очками потеряна";
    static final String LOST_HINT = "Возможно, очки забрало приложение Even — остановите его";
    static final int ID = 0x6733, LOST_ID = 0x6734;
    static final String MAIN_ACTIVITY = "io.github.ewfefrs.g2snap.MainActivity";

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    /** Main thread only: the link wants the service; the running instance (null: none). */
    private static boolean wanted;
    private static GlassesForeground running;

    /** Starts (or keeps) the foreground service. Any thread. */
    static void start(Context c) {
        final Context app = c.getApplicationContext();
        MAIN.post(() -> {
            wanted = true;
            if (running != null) return;
            try {
                app.startForegroundService(new Intent(app, GlassesForeground.class));
            } catch (RuntimeException e) {   // e.g. ForegroundServiceStartNotAllowedException in the background
                Log.w(TAG, "glasses foreground service", e);
                DiagLog.line("foreground service not started: " + e);
            }
        });
    }

    /** Ends the foreground service (see the class note). Any thread. */
    static void stop() {
        MAIN.post(() -> {
            wanted = false;
            if (running != null) running.finish();
        });
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_DISCONNECT.equals(intent.getAction())) {
            GlassesService.disconnect(this);       // stops this service through stop()
            if (running == null) stopSelf();
            return START_NOT_STICKY;
        }
        try {
            channels(this);
            Notification n = ongoing(this);
            if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
            else startForeground(ID, n);
            running = this;
            DiagLog.line("foreground service on");
        } catch (RuntimeException e) {
            Log.w(TAG, "glasses startForeground", e);
            DiagLog.line("startForeground failed: " + e);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!wanted) finish();                     // stop() came before the service was up
        return START_NOT_STICKY;
    }

    private void finish() {
        running = null;
        try { stopForeground(STOP_FOREGROUND_REMOVE); } catch (RuntimeException ignored) {}
        stopSelf();
        DiagLog.line("foreground service off");
    }

    @Override public void onDestroy() {
        if (running == this) running = null;
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    // ------------------------------------------------------------------ notifications

    static void channels(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm == null) return;
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "Очки", NotificationManager.IMPORTANCE_LOW));
        nm.createNotificationChannel(new NotificationChannel(ALERT_CHANNEL, "Связь с очками", NotificationManager.IMPORTANCE_DEFAULT));
    }

    private static PendingIntent openApp(Context c) {
        Intent i = new Intent().setClassName(c.getPackageName(), MAIN_ACTIVITY)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(c, 1, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static Notification ongoing(Context c) {
        PendingIntent off = PendingIntent.getService(c, 2, new Intent(c, GlassesForeground.class).setAction(ACTION_DISCONNECT),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(c, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                .setContentTitle(TEXT)
                .setContentIntent(openApp(c))
                .setOngoing(true)
                .setShowWhen(false)
                .addAction(new Notification.Action.Builder(null, ACTION_LABEL, off).build())
                .build();
    }

    /** Phone notification after every reconnect attempt failed. */
    static void lostNotice(Context c) {
        try {
            channels(c);
            NotificationManager nm = c.getSystemService(NotificationManager.class);
            if (nm == null) return;
            nm.notify(LOST_ID, new Notification.Builder(c, ALERT_CHANNEL)
                    .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                    .setContentTitle(LOST_TITLE)
                    .setContentText(LOST_HINT)
                    .setStyle(new Notification.BigTextStyle().bigText(LOST_HINT))
                    .setContentIntent(openApp(c))
                    .setAutoCancel(true)
                    .build());
        } catch (RuntimeException e) {
            Log.w(TAG, "glasses lost notice", e);
        }
    }

    static void clearLostNotice(Context c) {
        try {
            NotificationManager nm = c.getSystemService(NotificationManager.class);
            if (nm != null) nm.cancel(LOST_ID);
        } catch (RuntimeException ignored) {}
    }
}
