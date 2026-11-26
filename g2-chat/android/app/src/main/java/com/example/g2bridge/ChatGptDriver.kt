package com.example.g2bridge

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import android.view.accessibility.AccessibilityNodeInfo
import java.util.concurrent.CancellationException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicInteger

/**
 * [ChatDriver] that operates the official ChatGPT app through [G2AccessibilityService].
 *
 * Calls never block: all automation runs on one background thread. [cancel] and [shutdown] bump a
 * generation counter that a running job checks on every step. A cancelled job completes with
 * [CancellationException] (silent for the client); after [shutdown] it completes with `no_service`.
 */
class ChatGptDriver(context: Context) : ChatDriver {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences(Prefs.NAME, Context.MODE_PRIVATE)
    private val executor: ExecutorService = Executors.newSingleThreadExecutor { r -> Thread(r, "g2bridge-driver") }
    private val generation = AtomicInteger()
    @Volatile private var shutDown = false

    override val ready: Boolean get() = G2AccessibilityService.instance != null

    override fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit) {
        val gen = generation.get()
        // Captured now, before ChatGPT comes to the front: this is the app the request came from.
        val from = G2AccessibilityService.instance?.lastForegroundPackage
        submit(done) { doAsk(gen, text, from, onStatus) }
    }

    override fun newChat(done: (Result<Unit>) -> Unit) {
        val gen = generation.get()
        val from = G2AccessibilityService.instance?.lastForegroundPackage
        submit(done) { doNewChat(gen, from) }
    }

    override fun cancel() {
        generation.incrementAndGet()
        // Queued behind the running job, which notices the cancel within POLL_MS.
        submit({}) { stopGeneration() }
    }

    fun shutdown() {
        shutDown = true
        generation.incrementAndGet()
        executor.shutdownNow()
    }

    private fun <T> submit(done: (Result<T>) -> Unit, block: () -> T) {
        try {
            executor.execute { done(attempt(block)) }
        } catch (e: RejectedExecutionException) {
            done(Result.failure(DriverError(ErrorKind.NO_SERVICE)))
        }
    }

    private fun <T> attempt(block: () -> T): Result<T> = try {
        Result.success(block())
    } catch (e: DriverError) {
        Result.failure(e)
    } catch (e: CancellationException) {
        Result.failure(if (shutDown) DriverError(ErrorKind.NO_SERVICE) else e)
    } catch (e: InterruptedException) {
        Result.failure(if (shutDown) DriverError(ErrorKind.NO_SERVICE) else CancellationException())
    } catch (e: Exception) {
        Log.w(TAG, "driver failure", e)
        Result.failure(DriverError(ErrorKind.UI_CHANGED))
    }

    // --- flows ---------------------------------------------------------------------------------

    private fun doAsk(gen: Int, question: String, from: String?, onStatus: (String) -> Unit): String {
        checkActive(gen, null)
        val svc = preflight(from)
        onStatus(State.OPENING)
        openChatGpt(svc)
        var cancelled = false
        try {
            val screen = waitFor(gen, svc, OPEN_TIMEOUT_MS) {
                svc.captureChatGpt()?.takeIf { findComposer(it.root) != null }
            } ?: throw DriverError(ErrorKind.UI_CHANGED)
            onStatus(State.SENDING)
            val composer = screen.ref(findComposer(screen.root)!!) ?: throw DriverError(ErrorKind.UI_CHANGED)
            composer.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
            composer.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            val args = Bundle().apply {
                putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, question)
            }
            if (!composer.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
                throw DriverError(ErrorKind.UI_CHANGED)
            }
            // The send button usually appears only once the composer has text.
            val ready = waitFor(gen, svc, SEND_TIMEOUT_MS) {
                svc.captureChatGpt()?.let { s -> findSend(s.root)?.let { s.ref(it) }?.let { s to it } }
            } ?: throw DriverError(ErrorKind.UI_CHANGED)
            val (before, send) = ready
            // Baseline for a repeated question: an old answer to the same text must not count.
            val gate = AnswerGate(countUserMessages(before.root, question), lastAssistantText(before.root, question))
            if (!click(send)) throw DriverError(ErrorKind.UI_CHANGED)
            onStatus(State.THINKING)

            val detector = CompletionDetector()
            val deadline = SystemClock.elapsedRealtime() + ANSWER_TIMEOUT_MS
            var offScreenSince = -1L
            while (true) {
                checkActive(gen, svc)
                val now = SystemClock.elapsedRealtime()
                if (now > deadline) throw DriverError(ErrorKind.TIMEOUT)
                val s = svc.captureChatGpt()
                if (s == null) {
                    if (offScreenSince < 0) offScreenSince = now
                    else if (now - offScreenSince >= OFF_SCREEN_LIMIT_MS) throw DriverError(ErrorKind.UI_CHANGED)
                } else {
                    offScreenSince = -1L
                    val generating = isGenerating(s.root)
                    val text = gate.filter(generating, countUserMessages(s.root, question), lastAssistantText(s.root, question))
                    if (detector.update(now, generating, text)) return text!!
                }
                Thread.sleep(POLL_MS)
            }
        } catch (e: CancellationException) {
            cancelled = true // the queued stop task presses «stop» first, then returns to Even
            throw e
        } finally {
            if (!cancelled && !shutDown) returnToEven(svc)
        }
    }

    private fun doNewChat(gen: Int, from: String?) {
        checkActive(gen, null)
        val svc = preflight(from)
        openChatGpt(svc)
        try {
            val screen = waitFor(gen, svc, OPEN_TIMEOUT_MS) {
                svc.captureChatGpt()?.takeIf { findComposer(it.root) != null }
            } ?: throw DriverError(ErrorKind.UI_CHANGED)
            val button = findNewChat(screen.root)?.let { screen.ref(it) } ?: throw DriverError(ErrorKind.UI_CHANGED)
            if (!click(button)) throw DriverError(ErrorKind.UI_CHANGED)
            Thread.sleep(SETTLE_MS)
        } finally {
            if (!shutDown) returnToEven(svc)
        }
    }

    private fun stopGeneration() {
        val svc = G2AccessibilityService.instance ?: return
        val s = svc.captureChatGpt() ?: return
        if (isGenerating(s.root)) findStop(s.root)?.let { s.ref(it) }?.let { click(it) }
        returnToEven(svc)
    }

    // --- helpers -------------------------------------------------------------------------------

    /** no_service → no_app → locked; also remembers which app the request came from. */
    private fun preflight(from: String?): G2AccessibilityService {
        val svc = G2AccessibilityService.instance ?: throw DriverError(ErrorKind.NO_SERVICE)
        if (app.packageManager.getLaunchIntentForPackage(CHATGPT_PACKAGE) == null) {
            throw DriverError(ErrorKind.NO_APP)
        }
        val keyguard = app.getSystemService(KeyguardManager::class.java)
        val power = app.getSystemService(PowerManager::class.java)
        if (keyguard.isKeyguardLocked || !power.isInteractive) throw DriverError(ErrorKind.LOCKED)
        val remembered = prefs.getString(Prefs.EVEN_PACKAGE, null)
        val updated = EvenApp.updateRemembered(remembered, from)
        if (updated != remembered) prefs.edit().putString(Prefs.EVEN_PACKAGE, updated).apply()
        return svc
    }

    private fun openChatGpt(svc: G2AccessibilityService) {
        val intent = app.packageManager.getLaunchIntentForPackage(CHATGPT_PACKAGE)
            ?: throw DriverError(ErrorKind.NO_APP)
        // The accessibility service context is allowed to start activities from the background.
        svc.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun returnToEven(svc: G2AccessibilityService) {
        if (!prefs.getBoolean(Prefs.RETURN_TO_EVEN, true)) return
        if (G2AccessibilityService.instance !== svc) return // service gone: cannot start activities
        val pm = app.packageManager
        val target = EvenApp.returnTarget(prefs.getString(Prefs.EVEN_PACKAGE, null)) {
            pm.getLaunchIntentForPackage(it) != null
        } ?: return
        try {
            val intent = pm.getLaunchIntentForPackage(target) ?: return
            svc.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: RuntimeException) {
            Log.w(TAG, "cannot return to $target", e)
        }
    }

    /** Clicks [info] or its nearest clickable ancestor. */
    private fun click(info: AccessibilityNodeInfo): Boolean {
        var n: AccessibilityNodeInfo? = info
        var hops = 0
        while (n != null && hops <= MAX_CLICK_HOPS) {
            if (n.isClickable && n.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true
            n = n.parent
            hops++
        }
        return info.performAction(AccessibilityNodeInfo.ACTION_CLICK)
    }

    /** Throws if the job was cancelled, or if the accessibility service [svc] went away. */
    private fun checkActive(gen: Int, svc: G2AccessibilityService?) {
        if (generation.get() != gen) throw CancellationException()
        if (svc != null && G2AccessibilityService.instance !== svc) throw DriverError(ErrorKind.NO_SERVICE)
    }

    /** Polls [probe] every [POLL_MS] until it returns non-null or [timeoutMs] passes. */
    private fun <T> waitFor(gen: Int, svc: G2AccessibilityService, timeoutMs: Long, probe: () -> T?): T? {
        val deadline = SystemClock.elapsedRealtime() + timeoutMs
        while (true) {
            checkActive(gen, svc)
            probe()?.let { return it }
            if (SystemClock.elapsedRealtime() >= deadline) return null
            Thread.sleep(POLL_MS)
        }
    }

    private companion object {
        const val POLL_MS = 200L
        const val OPEN_TIMEOUT_MS = 10_000L
        const val SEND_TIMEOUT_MS = 2_000L
        const val ANSWER_TIMEOUT_MS = 120_000L
        const val OFF_SCREEN_LIMIT_MS = 5_000L
        const val SETTLE_MS = 500L
        const val MAX_CLICK_HOPS = 5
        const val TAG = "G2Bridge.Driver"
    }
}
