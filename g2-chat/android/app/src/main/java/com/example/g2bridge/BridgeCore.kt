package com.example.g2bridge

import java.util.concurrent.CancellationException

/** Something that can put a question into ChatGPT and read the answer back. */
interface ChatDriver {
    /**
     * Asks [text]. [onStatus] may be called with [State] values; [done] is called once. Any thread.
     * A run stopped by [cancel] completes with [java.util.concurrent.CancellationException], which is
     * never reported to the client.
     */
    fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit)
    fun newChat(done: (Result<Unit>) -> Unit)
    fun cancel()
    val ready: Boolean
}

/** Failure with a protocol [ErrorKind]. */
class DriverError(val kind: String) : Exception(kind)

/**
 * Protocol logic, independent of sockets and Android.
 *
 * - One question at a time; a different `ask` while running gets `error busy`.
 * - Outcomes are cached by id: a repeated `ask` with a known id re-sends the reply or error without
 *   asking ChatGPT again (the plugin reconnects after going to the background, and an outcome sent
 *   while it was away is lost). A cancelled run is not cached. The plugin retries with a new id.
 * - Everything goes to the latest `send` given via [onReconnect].
 *
 * Thread-safe: driver callbacks may arrive on any thread.
 */
class BridgeCore(private val driver: ChatDriver, send: (String) -> Unit) {
    private class Job(val id: String) {
        var lastStatus: String? = null
    }

    private val lock = Any()
    private var send: (String) -> Unit = send
    private var current: Job? = null
    /** id → encoded terminal message (reply or error), oldest evicted first. */
    private val outcomes = object : LinkedHashMap<String, String>() {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?) = size > MAX_CACHED
    }

    fun onReconnect(send: (String) -> Unit) {
        synchronized(lock) { this.send = send }
    }

    fun onMessage(json: String) {
        when (val msg = parseInbound(json) ?: return) {
            is Inbound.Ask -> ask(msg)
            is Inbound.Cancel -> cancel(msg.id)
            Inbound.NewChat -> newChat()
            Inbound.Ping -> emit(encodePong(driver.ready))
        }
    }

    private fun ask(msg: Inbound.Ask) {
        val job: Job
        synchronized(lock) {
            outcomes[msg.id]?.let { send(it); return }
            val running = current
            if (running != null) {
                if (running.id == msg.id) {
                    running.lastStatus?.let { send(encodeStatus(msg.id, it)) }
                } else {
                    send(encodeError(msg.id, ErrorKind.BUSY))
                }
                return
            }
            job = Job(msg.id)
            current = job
        }
        // Call the driver outside the lock: it may block or call back from another thread.
        try {
            driver.ask(
                msg.text,
                onStatus = { state ->
                    synchronized(lock) {
                        if (current === job) {
                            job.lastStatus = state
                            send(encodeStatus(job.id, state))
                        }
                    }
                },
                done = { result -> finish(job, result) },
            )
        } catch (e: Exception) {
            finish(job, Result.failure(e))
        }
    }

    private fun finish(job: Job, result: Result<String>) {
        synchronized(lock) {
            if (current !== job) return // cancelled, or done already reported
            current = null
            if (result.exceptionOrNull() is CancellationException) return
            val message = result.fold(
                onSuccess = { encodeReply(job.id, it) },
                onFailure = { encodeError(job.id, kindOf(it)) },
            )
            outcomes[job.id] = message
            send(message)
        }
    }

    private fun cancel(id: String) {
        synchronized(lock) {
            if (current?.id != id) return
            current = null
        }
        driver.cancel()
    }

    private fun newChat() {
        synchronized(lock) {
            if (current != null) {
                send(encodeError(null, ErrorKind.BUSY)); return
            }
        }
        try {
            driver.newChat { result ->
                result.exceptionOrNull()?.takeIf { it !is CancellationException }
                    ?.let { emit(encodeError(null, kindOf(it))) }
            }
        } catch (e: Exception) {
            emit(encodeError(null, kindOf(e)))
        }
    }

    private fun emit(message: String) {
        synchronized(lock) { send(message) }
    }

    private fun kindOf(e: Throwable): String = (e as? DriverError)?.kind ?: ErrorKind.UI_CHANGED

    private companion object {
        const val MAX_CACHED = 32
    }
}
