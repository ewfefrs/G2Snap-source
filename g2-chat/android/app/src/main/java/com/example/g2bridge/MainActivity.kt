package com.example.g2bridge

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.TypedValue
import android.view.View
import android.view.WindowInsets
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast

/** Status screen: accessibility, ChatGPT presence, bridge state, settings and the snapshot tool. */
class MainActivity : Activity() {
    private lateinit var accessibilityText: TextView
    private lateinit var chatGptText: TextView
    private lateinit var bridgeText: TextView
    private lateinit var originText: TextView
    private lateinit var allowOriginButton: Button
    private val statusListener: () -> Unit = { refresh() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pad = dp(16)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        fun label(sizeSp: Float = 18f) = TextView(this).apply {
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp)
            setPadding(0, dp(8), 0, dp(8))
        }.also { root.addView(it) }
        fun button(text: String, onClick: () -> Unit) = Button(this).apply {
            this.text = text
            setOnClickListener { onClick() }
        }.also { root.addView(it) }

        accessibilityText = label()
        button("Открыть настройки") {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        chatGptText = label()
        bridgeText = label()
        button("Запустить мост") { startBridge() }
        button("Остановить мост") { stopService(Intent(this, BridgeService::class.java)) }

        val prefs = getSharedPreferences(Prefs.NAME, Context.MODE_PRIVATE)
        originText = label(14f)
        allowOriginButton = button("Разрешить этот Origin") { allowLastOrigin() }
        Switch(this).apply {
            text = "Возвращать в Even после ответа"
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
            setPadding(0, dp(12), 0, dp(12))
            isChecked = prefs.getBoolean(Prefs.RETURN_TO_EVEN, true)
            setOnCheckedChangeListener { _, on -> prefs.edit().putBoolean(Prefs.RETURN_TO_EVEN, on).apply() }
        }.also { root.addView(it) }

        label(14f).text = "Нажмите «Снимок ChatGPT» и в течение 5 секунд переключитесь на открытый чат " +
            "в ChatGPT — снимок сделается автоматически, придёт уведомление «Снимок сохранён»; " +
            "нажмите его, чтобы отправить файл на ПК."
        button("Снимок ChatGPT") { takeSnapshot() }

        val scroll = ScrollView(this).apply { addView(root) }
        // targetSdk 35 is edge-to-edge: keep content clear of the status and navigation bars.
        scroll.setOnApplyWindowInsetsListener { v, insets ->
            val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            v.setPadding(pad + bars.left, pad + bars.top, pad + bars.right, pad + bars.bottom)
            insets
        }
        scroll.clipToPadding = false
        setContentView(scroll)
    }

    override fun onResume() {
        super.onResume()
        BridgeStatus.addListener(statusListener)
        refresh()
    }

    override fun onPause() {
        BridgeStatus.removeListener(statusListener)
        super.onPause()
    }

    private fun requestNotificationsIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFICATIONS)
        }
    }

    private fun startBridge() {
        requestNotificationsIfNeeded()
        startForegroundService(Intent(this, BridgeService::class.java))
    }

    private fun takeSnapshot() {
        if (G2AccessibilityService.instance == null) {
            Toast.makeText(this, "Сначала включите G2 Bridge в специальных возможностях", Toast.LENGTH_LONG).show()
            return
        }
        requestNotificationsIfNeeded()
        val scheduled = Snapshot.schedule(this)
        Toast.makeText(
            this,
            if (scheduled) "Снимок через 5 секунд — переключитесь на ChatGPT" else "Снимок уже готовится",
            Toast.LENGTH_LONG
        ).show()
    }

    /** Adds the last rejected Origin to the allow-list; the client's next reconnect gets through. */
    private fun allowLastOrigin() {
        val origin = BridgeStatus.lastOrigin ?: return
        val prefs = getSharedPreferences(Prefs.NAME, Context.MODE_PRIVATE)
        val list = prefs.getStringSet(Prefs.ALLOWED_ORIGINS, null)?.toMutableSet() ?: mutableSetOf()
        list += OriginPolicy.normalize(origin)
        prefs.edit().putStringSet(Prefs.ALLOWED_ORIGINS, list).apply()
        Toast.makeText(this, "Origin разрешён", Toast.LENGTH_SHORT).show()
        allowOriginButton.visibility = View.GONE
    }

    private fun refresh() {
        accessibilityText.text = "Специальные возможности: " + if (accessibilityEnabled()) "вкл" else "выкл"
        chatGptText.text = "ChatGPT установлен: " + if (chatGptInstalled()) "да" else "нет"
        bridgeText.text = "Мост: " + when (BridgeStatus.state) {
            BridgeState.RUNNING -> "работает"
            BridgeState.STARTING -> "запускается…"
            BridgeState.FAILED -> BridgeStatus.message ?: "ошибка"
            BridgeState.STOPPED -> "остановлен"
        }
        originText.text = "Последний Origin: " + when {
            !BridgeStatus.originSeen -> "подключений ещё не было"
            else -> (BridgeStatus.lastOrigin ?: "(нет)") + if (BridgeStatus.lastOriginAllowed) "" else " — отклонён"
        }
        allowOriginButton.visibility =
            if (BridgeStatus.originSeen && !BridgeStatus.lastOriginAllowed) View.VISIBLE else View.GONE
    }

    private fun accessibilityEnabled(): Boolean = isAccessibilityServiceEnabled(
        Settings.Secure.getString(contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES),
        packageName,
        G2AccessibilityService::class.java.name,
    )

    private fun chatGptInstalled(): Boolean = try {
        packageManager.getPackageInfo(CHATGPT_PACKAGE, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private companion object {
        const val REQ_NOTIFICATIONS = 1
    }
}
