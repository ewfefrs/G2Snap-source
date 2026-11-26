package com.example.g2bridge

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import java.net.BindException
import java.util.concurrent.CopyOnWriteArraySet

enum class BridgeState { STOPPED, STARTING, RUNNING, FAILED }

/** Observable bridge state for the UI; listeners are called on the main thread. */
object BridgeStatus {
    @Volatile var state: BridgeState = BridgeState.STOPPED
        private set
    @Volatile var message: String? = null
        private set
    private val listeners = CopyOnWriteArraySet<() -> Unit>()
    private val main = Handler(Looper.getMainLooper())

    fun set(state: BridgeState, message: String? = null) {
        this.state = state
        this.message = message
        main.post { listeners.forEach { it() } }
    }

    /** Origin of the last WebSocket handshake (null = none sent) and whether it was let in. */
    @Volatile var lastOrigin: String? = null
        private set
    @Volatile var lastOriginAllowed: Boolean = true
        private set
    @Volatile var originSeen: Boolean = false
        private set

    fun setOrigin(origin: String?, allowed: Boolean) {
        lastOrigin = origin
        lastOriginAllowed = allowed
        originSeen = true
        main.post { listeners.forEach { it() } }
    }

    fun addListener(l: () -> Unit) { listeners.add(l) }
    fun removeListener(l: () -> Unit) { listeners.remove(l) }
}

/** Foreground service that owns the WebSocket server, the protocol core and the ChatGPT driver. */
class BridgeService : Service() {
    private var server: WsServer? = null
    @Volatile private var serverToken: Any? = null
    private var driver: ChatGptDriver? = null
    private var core: BridgeCore? = null
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        startInForeground()
        val d = ChatGptDriver(this)
        driver = d
        core = BridgeCore(d) { /* no client yet */ }
        wakeLock = (getSystemService(Context.POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "G2Bridge:server")
            .apply { setReferenceCounted(false); acquire() }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Also retries after a failed bind when the user presses «Запустить мост» again.
        val s = BridgeStatus.state
        if (s != BridgeState.RUNNING && s != BridgeState.STARTING) startServer()
        return START_STICKY
    }

    private fun startServer() {
        stopServer()
        val token = Any()
        serverToken = token
        BridgeStatus.set(BridgeState.STARTING)
        updateNotification("G2 Bridge запускается", "Порт ${WsServer.PORT}…")
        val s = WsServer(
            core!!,
            onStarted = {
                if (serverToken === token) {
                    BridgeStatus.set(BridgeState.RUNNING)
                    updateNotification(TITLE_RUNNING, "Мост для очков: 127.0.0.1:${WsServer.PORT}")
                }
            },
            onFailed = { e ->
                if (serverToken === token) {
                    val msg = if (isBindError(e)) "Порт ${WsServer.PORT} занят — мост не запущен"
                    else "Ошибка сервера — мост не запущен"
                    BridgeStatus.set(BridgeState.FAILED, msg)
                    updateNotification("G2 Bridge не работает", msg)
                }
            },
            allowedOrigins = {
                getSharedPreferences(Prefs.NAME, Context.MODE_PRIVATE)
                    .getStringSet(Prefs.ALLOWED_ORIGINS, null)?.toSet() ?: emptySet()
            },
            onOrigin = { origin, allowed -> BridgeStatus.setOrigin(origin, allowed) },
        )
        server = s
        s.start()
    }

    private fun isBindError(e: Throwable): Boolean {
        var t: Throwable? = e
        while (t != null) {
            if (t is BindException) return true
            if (t.message?.contains("EADDRINUSE") == true) return true
            t = t.cause
        }
        return false
    }

    private fun stopServer() {
        serverToken = null
        try {
            server?.stop(STOP_TIMEOUT_MS)
        } catch (e: Exception) {
            Log.w(TAG, "server stop failed", e)
        }
        server = null
    }

    override fun onDestroy() {
        stopServer()
        BridgeStatus.set(BridgeState.STOPPED)
        driver?.shutdown()
        driver = null
        core = null
        wakeLock?.takeIf { it.isHeld }?.release()
        wakeLock = null
        super.onDestroy()
    }

    private fun buildNotification(title: String, text: String): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
    }

    private fun updateNotification(title: String, text: String) {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(title, text))
    }

    private fun startInForeground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "Мост G2 Bridge", NotificationManager.IMPORTANCE_LOW)
        )
        val notification = buildNotification("G2 Bridge запускается", "Порт ${WsServer.PORT}…")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    companion object {
        private const val TITLE_RUNNING = "G2 Bridge работает"
        private const val CHANNEL_ID = "bridge"
        private const val NOTIFICATION_ID = 1
        private const val STOP_TIMEOUT_MS = 1000
        private const val TAG = "G2Bridge.Service"
    }
}
