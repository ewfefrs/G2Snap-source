package com.example.g2bridge

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.graphics.Rect
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/**
 * Accessibility service: reads the ChatGPT window for [ChatGptDriver], remembers the last foreground
 * app (to return to Even after an answer) and serves as the context for starting activities from the
 * background. Its node methods may be called from any thread.
 */
class G2AccessibilityService : AccessibilityService() {
    /** Last foreground package that could be "the app the user came from" (see [EvenApp.isReturnCandidate]). */
    @Volatile var lastForegroundPackage: String? = null
        private set

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        Log.i(TAG, "connected")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString()
        if (EvenApp.isReturnCandidate(pkg)) lastForegroundPackage = pkg
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        if (instance === this) instance = null
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    /** Root of an on-screen ChatGPT window: the active window first, then any interactive window. */
    fun chatGptRootInfo(): AccessibilityNodeInfo? {
        try {
            rootInActiveWindow?.takeIf { it.packageName?.toString() == CHATGPT_PACKAGE }?.let { return it }
            for (w in windows) {
                w.root?.takeIf { it.packageName?.toString() == CHATGPT_PACKAGE }?.let { return it }
            }
        } catch (e: RuntimeException) {
            Log.w(TAG, "window query failed", e)
        }
        return null
    }

    /** Visible ChatGPT tree converted to [Node]s, or null when ChatGPT is not on screen. */
    fun captureChatGpt(): Converted<AccessibilityNodeInfo>? {
        val root = chatGptRootInfo() ?: return null
        return try {
            convertTree(root, InfoAdapter)
        } catch (e: RuntimeException) {
            Log.w(TAG, "tree read failed", e) // nodes can vanish mid-walk
            null
        }
    }

    companion object {
        @Volatile var instance: G2AccessibilityService? = null
            private set
        private const val TAG = "G2Bridge.A11y"
    }
}

/** [TreeAdapter] over live accessibility nodes. */
object InfoAdapter : TreeAdapter<AccessibilityNodeInfo> {
    override fun children(t: AccessibilityNodeInfo): List<AccessibilityNodeInfo> =
        (0 until t.childCount).mapNotNull { t.getChild(it) }
    override fun visible(t: AccessibilityNodeInfo) = t.isVisibleToUser
    override fun cls(t: AccessibilityNodeInfo) = t.className?.toString()
    override fun text(t: AccessibilityNodeInfo) = t.text?.toString()
    override fun desc(t: AccessibilityNodeInfo) = t.contentDescription?.toString()
    override fun viewId(t: AccessibilityNodeInfo): String? = t.viewIdResourceName
    override fun editable(t: AccessibilityNodeInfo) = t.isEditable
    override fun clickable(t: AccessibilityNodeInfo) = t.isClickable

    fun bounds(t: AccessibilityNodeInfo): String = Rect().also { t.getBoundsInScreen(it) }.toShortString()
}
