package com.example.g2bridge

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Driver that records calls and lets the test finish them manually. */
private class FakeDriver(override var ready: Boolean = true) : ChatDriver {
    val asks = mutableListOf<String>()
    var onStatus: ((String) -> Unit)? = null
    var done: ((Result<String>) -> Unit)? = null
    var newChats = 0
    var newChatResult: Result<Unit> = Result.success(Unit)
    var cancels = 0

    override fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit) {
        asks += text
        this.onStatus = onStatus
        this.done = done
    }

    override fun newChat(done: (Result<Unit>) -> Unit) {
        newChats++
        done(newChatResult)
    }

    override fun cancel() {
        cancels++
    }
}

class BridgeCoreTest {
    private val driver = FakeDriver()
    private val out = mutableListOf<String>()
    private val core = BridgeCore(driver) { out += it }

    private fun msgs(list: List<String> = out) = list.map { JSONObject(it) }
    private fun types(list: List<String> = out) = msgs(list).map { it.getString("t") }

    private fun ask(id: String, text: String = "q") =
        core.onMessage("""{"t":"ask","id":"$id","text":"$text"}""")

    @Test fun askSendsStatusesThenReply() {
        ask("a1", "Сколько будет 2+2?")
        assertEquals(listOf("Сколько будет 2+2?"), driver.asks)
        driver.onStatus!!("opening")
        driver.onStatus!!("sending")
        driver.onStatus!!("thinking")
        driver.done!!(Result.success("4"))

        assertEquals(listOf("status", "status", "status", "reply"), types())
        assertEquals(listOf("opening", "sending", "thinking"), msgs().take(3).map { it.getString("state") })
        assertTrue(msgs().all { it.getString("id") == "a1" })
        assertEquals("4", msgs().last().getString("text"))
    }

    @Test fun repeatedAskWithSameIdAfterReplyResendsCachedReply() {
        ask("a1")
        driver.done!!(Result.success("ответ"))
        out.clear()

        ask("a1")
        assertEquals(1, driver.asks.size)
        assertEquals(listOf("reply"), types())
        assertEquals("ответ", msgs().single().getString("text"))
    }

    @Test fun askWhileRunningIsBusyAndFirstStillCompletes() {
        ask("a1")
        ask("a2")
        assertEquals(1, driver.asks.size)
        val busy = msgs().single()
        assertEquals("error", busy.getString("t")); assertEquals("a2", busy.getString("id")); assertEquals("busy", busy.getString("kind"))

        driver.done!!(Result.success("первый"))
        val reply = msgs().last()
        assertEquals("reply", reply.getString("t")); assertEquals("a1", reply.getString("id")); assertEquals("первый", reply.getString("text"))
    }

    @Test fun sameIdWhileRunningDoesNotAskAgainOrReportBusy() {
        ask("a1")
        driver.onStatus!!("thinking")
        out.clear()

        ask("a1")
        assertEquals(1, driver.asks.size)
        assertEquals(listOf("status"), types())          // current progress is re-sent
        assertEquals("thinking", msgs().single().getString("state"))
    }

    @Test fun driverErrorBecomesErrorKind() {
        ask("a1")
        driver.done!!(Result.failure(DriverError("ui_changed")))
        val e = msgs().single()
        assertEquals("error", e.getString("t")); assertEquals("a1", e.getString("id")); assertEquals("ui_changed", e.getString("kind"))

        // errors are cached like replies: the same id gets the same error, ChatGPT is not asked again
        // (the plugin retries with a new id)
        out.clear()
        ask("a1")
        assertEquals(1, driver.asks.size)
        assertEquals("ui_changed", msgs().single().getString("kind"))
        assertEquals("a1", msgs().single().getString("id"))
    }

    @Test fun errorWhileDisconnectedIsReplayedAfterReconnect() {
        ask("a1")
        core.onReconnect { /* socket down: message is lost */ }
        driver.done!!(Result.failure(DriverError("timeout")))

        val second = mutableListOf<String>()
        core.onReconnect { second += it }
        ask("a1")
        assertEquals(1, driver.asks.size)
        val e = msgs(second).single()
        assertEquals("error", e.getString("t")); assertEquals("a1", e.getString("id")); assertEquals("timeout", e.getString("kind"))
    }

    @Test fun cancelledAskIsNotCached() {
        ask("a1")
        driver.done!!(Result.failure(java.util.concurrent.CancellationException()))
        ask("a1")
        assertEquals(2, driver.asks.size)
    }

    @Test fun synchronousDriverErrorIsCachedById() {
        val throwing = object : ChatDriver {
            override val ready = true
            var calls = 0
            override fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit) {
                calls++; throw DriverError("no_service")
            }
            override fun newChat(done: (Result<Unit>) -> Unit) {}
            override fun cancel() {}
        }
        val sent = mutableListOf<String>()
        val c = BridgeCore(throwing) { sent += it }
        c.onMessage("""{"t":"ask","id":"x","text":"q"}""")
        c.onMessage("""{"t":"ask","id":"x","text":"q"}""")
        assertEquals(1, throwing.calls)
        assertEquals(listOf("no_service", "no_service"), sent.map { JSONObject(it).getString("kind") })
    }

    @Test fun reconnectDuringRunSendsReplyToNewConnection() {
        ask("a1")
        driver.onStatus!!("sending")
        val second = mutableListOf<String>()
        core.onReconnect { second += it }

        driver.onStatus!!("thinking")
        driver.done!!(Result.success("дошло"))

        assertEquals(listOf("status"), types())                 // old connection got only the first status
        assertEquals(listOf("status", "reply"), types(second))
        assertEquals("дошло", msgs(second).last().getString("text"))

        // plugin re-asks after reconnect -> cached reply, no second driver.ask
        val third = mutableListOf<String>()
        core.onReconnect { third += it }
        ask("a1")
        assertEquals(1, driver.asks.size)
        assertEquals("дошло", msgs(third).single().getString("text"))
    }

    @Test fun pingAnswersPongWithReadiness() {
        core.onMessage("""{"t":"ping"}""")
        driver.ready = false
        core.onMessage("""{"t":"ping"}""")
        assertEquals(listOf("pong", "pong"), types())
        assertEquals(listOf(true, false), msgs().map { it.getBoolean("ready") })
    }

    @Test fun garbageIsIgnored() {
        core.onMessage("garbage{")
        core.onMessage("""{"t":"ask"}""")
        core.onMessage("""{"t":"what"}""")
        assertTrue(out.isEmpty())
        assertTrue(driver.asks.isEmpty())
    }

    @Test fun cancelStopsDriverAndIgnoresLateResult() {
        ask("a1")
        core.onMessage("""{"t":"cancel","id":"a1"}""")
        assertEquals(1, driver.cancels)
        driver.done!!(Result.success("поздно"))
        assertTrue(out.isEmpty())

        ask("a2")                      // not busy any more
        assertEquals(2, driver.asks.size)
    }

    @Test fun cancelOfOtherIdIsIgnored() {
        ask("a1")
        core.onMessage("""{"t":"cancel","id":"zzz"}""")
        assertEquals(0, driver.cancels)
        driver.done!!(Result.success("ok"))
        assertEquals("reply", types().single())
    }

    @Test fun newChatCallsDriverAndReportsFailure() {
        core.onMessage("""{"t":"new-chat"}""")
        assertEquals(1, driver.newChats)
        assertTrue(out.isEmpty())

        driver.newChatResult = Result.failure(DriverError("no_app"))
        core.onMessage("""{"t":"new-chat"}""")
        val e = msgs().single()
        assertEquals("error", e.getString("t")); assertTrue(e.isNull("id")); assertEquals("no_app", e.getString("kind"))
    }

    @Test fun cancelledNewChatIsNotReportedAsError() {
        driver.newChatResult = Result.failure(java.util.concurrent.CancellationException())
        core.onMessage("""{"t":"new-chat"}""")
        assertTrue(out.isEmpty())
    }

    @Test fun cancelledAskResultIsSilent() {
        ask("a1")
        driver.done!!(Result.failure(java.util.concurrent.CancellationException()))
        assertTrue(out.isEmpty())
        ask("a2") // core is free again
        assertEquals(listOf("q", "q"), driver.asks)
    }

    @Test fun newChatWhileRunningIsBusy() {
        ask("a1")
        core.onMessage("""{"t":"new-chat"}""")
        assertEquals(0, driver.newChats)
        assertEquals("busy", msgs().single().getString("kind"))
    }

    @Test fun driverThrowingSynchronouslyIsReportedAndFreesCore() {
        val throwing = object : ChatDriver {
            override val ready = true
            var calls = 0
            override fun ask(text: String, onStatus: (String) -> Unit, done: (Result<String>) -> Unit) {
                calls++; throw DriverError("no_service")
            }
            override fun newChat(done: (Result<Unit>) -> Unit) {}
            override fun cancel() {}
        }
        val sent = mutableListOf<String>()
        val c = BridgeCore(throwing) { sent += it }
        c.onMessage("""{"t":"ask","id":"x","text":"q"}""")
        c.onMessage("""{"t":"ask","id":"y","text":"q"}""")
        assertEquals(2, throwing.calls)
        assertEquals(listOf("no_service", "no_service"), sent.map { JSONObject(it).getString("kind") })
    }

    @Test fun duplicateDoneIsIgnored() {
        ask("a1")
        val d = driver.done!!
        d(Result.success("one"))
        d(Result.failure(DriverError("timeout")))
        assertEquals(listOf("reply"), types())
    }
}
