package com.example.g2bridge

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ClipData
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import android.util.Log
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * «Снимок ChatGPT»: after a delay (the user switches to ChatGPT meanwhile) dumps the ChatGPT window
 * tree to `getExternalFilesDir(null)/g2bridge-snapshot.txt` and posts a notification that opens the
 * share sheet with that file.
 */
object Snapshot {
    const val FILE_NAME = "g2bridge-snapshot.txt"
    const val DELAY_MS = 5_000L
    private const val CHANNEL_ID = "snapshot"
    private const val NOTIFICATION_ID = 2
    private const val TAG = "G2Bridge.Snapshot"
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var pending = false

    fun file(context: Context): File = File(context.getExternalFilesDir(null) ?: context.filesDir, FILE_NAME)

    /** Schedules a snapshot in [delayMs]; returns false if one is already pending. */
    fun schedule(context: Context, delayMs: Long = DELAY_MS): Boolean {
        if (pending) return false
        pending = true
        val app = context.applicationContext
        main.postDelayed({ Thread({ take(app) }, "g2bridge-snapshot").start() }, delayMs)
        return true
    }

    private fun take(app: Context) {
        try {
            val svc = G2AccessibilityService.instance
            if (svc == null) {
                notify(app, "Снимок не сделан", "Служба специальных возможностей G2 Bridge выключена", null)
                return
            }
            val root = svc.chatGptRootInfo()
            if (root == null) {
                notify(app, "Снимок не сделан", "ChatGPT не был на экране — откройте чат и повторите", null)
                return
            }
            val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
            val dump = "# G2 Bridge snapshot $stamp, package ${root.packageName}\n" +
                dumpTree(root, InfoAdapter, InfoAdapter::bounds)
            val out = file(app)
            out.writeText(dump)
            Log.i(TAG, "saved ${out.absolutePath} (${dump.length} chars)")
            notify(app, "Снимок сохранён", "Нажмите, чтобы отправить: ${out.name}", shareIntent(app))
        } catch (e: Exception) {
            Log.w(TAG, "snapshot failed", e)
            notify(app, "Снимок не сделан", "Ошибка: ${e.javaClass.simpleName}", null)
        } finally {
            pending = false
        }
    }

    /** Share-sheet intent for the saved snapshot file (text/plain via [SnapshotProvider]). */
    fun shareIntent(context: Context): Intent {
        val uri = SnapshotProvider.uri()
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_SUBJECT, "G2 Bridge: снимок ChatGPT")
            clipData = ClipData.newRawUri(FILE_NAME, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        return Intent.createChooser(send, "Отправить снимок").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    private fun notify(app: Context, title: String, text: String, intent: Intent?) {
        val nm = app.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "Снимки ChatGPT", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val content = PendingIntent.getActivity(
            app, NOTIFICATION_ID, intent ?: Intent(app, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val n = Notification.Builder(app, CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setContentIntent(content)
            .setAutoCancel(true)
            .build()
        try {
            nm.notify(NOTIFICATION_ID, n)
        } catch (e: SecurityException) {
            Log.w(TAG, "no notification permission", e)
        }
    }
}

/** Read-only provider exposing only the snapshot file, so it can be shared without storage permissions. */
class SnapshotProvider : ContentProvider() {
    override fun onCreate(): Boolean = true

    private fun snapshot(): File = Snapshot.file(context!!)

    override fun getType(uri: Uri): String = "text/plain"

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if (mode != "r") throw SecurityException("read-only")
        return ParcelFileDescriptor.open(snapshot(), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun query(
        uri: Uri, projection: Array<out String>?, selection: String?, selectionArgs: Array<out String>?, sortOrder: String?
    ): Cursor {
        val cols = projection ?: arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)
        val f = snapshot()
        val row = cols.map {
            when (it) {
                OpenableColumns.DISPLAY_NAME -> Snapshot.FILE_NAME
                OpenableColumns.SIZE -> f.length()
                else -> null
            }
        }
        return MatrixCursor(cols, 1).apply { addRow(row) }
    }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = 0
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = 0

    companion object {
        const val AUTHORITY = "com.example.g2bridge.snapshot"
        fun uri(): Uri = Uri.parse("content://$AUTHORITY/${Snapshot.FILE_NAME}")
    }
}
