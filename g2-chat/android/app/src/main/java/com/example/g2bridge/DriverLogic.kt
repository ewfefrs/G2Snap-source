package com.example.g2bridge

/** Pure decisions used by the accessibility driver (tested on the JVM). */
object EvenApp {
    /** Known/likely package names of the Even Realities app. */
    val CANDIDATES = listOf("com.even.realities", "com.evenrealities.app")

    /** Packages that are never "the app the user came from": ourselves, ChatGPT, system UI, keyboards, launchers. */
    private val EXCLUDED = setOf(
        CHATGPT_PACKAGE, BRIDGE_PACKAGE, "android", "com.android.systemui",
        "com.samsung.android.honeyboard", "com.google.android.inputmethod.latin",
        "com.sec.android.app.launcher", "com.google.android.apps.nexuslauncher", "com.android.launcher3",
        "com.android.settings", "com.samsung.android.app.aodservice",
    )

    /** Whether a foreground package seen by the service may be the one to return to. */
    fun isReturnCandidate(pkg: String?): Boolean = !pkg.isNullOrBlank() && pkg !in EXCLUDED

    /**
     * Package to remember after an ask: the app the request came from ([lastForeground], captured at
     * that ask) whenever it is a valid candidate; otherwise the previously stored value.
     */
    fun updateRemembered(remembered: String?, lastForeground: String?): String? =
        if (isReturnCandidate(lastForeground)) lastForeground else remembered

    /** Package to bring back after the answer: the remembered one if installed, else an installed candidate. */
    fun returnTarget(remembered: String?, installed: (String) -> Boolean): String? =
        remembered?.takeIf { isReturnCandidate(it) && installed(it) } ?: CANDIDATES.firstOrNull(installed)
}

const val CHATGPT_PACKAGE = "com.openai.chatgpt"
const val BRIDGE_PACKAGE = "com.example.g2bridge"

/**
 * Whether `Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES` ([setting], colon-separated
 * `pkg/cls` or `pkg/.cls` entries) contains our service [pkg]/[cls].
 */
fun isAccessibilityServiceEnabled(setting: String?, pkg: String, cls: String): Boolean {
    if (setting.isNullOrBlank()) return false
    return setting.split(':').any { entry ->
        val parts = entry.trim().split('/')
        if (parts.size != 2 || !parts[0].equals(pkg, ignoreCase = true)) return@any false
        val c = if (parts[1].startsWith(".")) pkg + parts[1] else parts[1]
        c.equals(cls, ignoreCase = true)
    }
}

/**
 * Guards against returning a stale answer (e.g. the same question asked again in one chat).
 * Built from a baseline taken just before pressing send: how many user messages matched the question
 * ([baselineCount]) and the answer then shown for it ([baselineAnswer]). An answer is let through only
 * once generation has been observed, or once a new matching user message appeared and the answer
 * differs from the baseline.
 */
class AnswerGate(private val baselineCount: Int, private val baselineAnswer: String?) {
    private var sawGenerating = false

    /** Returns [answer] if it may be considered (fed to [CompletionDetector]), else null. */
    fun filter(generating: Boolean, count: Int, answer: String?): String? {
        if (generating) sawGenerating = true
        if (answer == null) return null
        if (sawGenerating) return answer
        return if (count > baselineCount && answer != baselineAnswer) answer else null
    }
}

/** SharedPreferences names. */
object Prefs {
    const val NAME = "g2bridge"
    const val RETURN_TO_EVEN = "return_to_even"
    const val EVEN_PACKAGE = "even_package"
    /** String set of extra http(s) origins allowed to connect (see [OriginPolicy]); empty by default. */
    const val ALLOWED_ORIGINS = "allowed_origins"
}
