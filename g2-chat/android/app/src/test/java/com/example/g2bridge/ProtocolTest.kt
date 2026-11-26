package com.example.g2bridge

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ProtocolTest {
    @Test fun parsesAsk() {
        assertEquals(Inbound.Ask("a1", "Привет"), parseInbound("""{"t":"ask","id":"a1","text":"Привет"}"""))
    }

    @Test fun parsesNewChatCancelPing() {
        assertEquals(Inbound.NewChat, parseInbound("""{"t":"new-chat"}"""))
        assertEquals(Inbound.Cancel("a1"), parseInbound("""{"t":"cancel","id":"a1"}"""))
        assertEquals(Inbound.Ping, parseInbound("""{"t":"ping"}"""))
    }

    @Test fun garbageIsNull() {
        assertNull(parseInbound("not json"))
        assertNull(parseInbound(""))
        assertNull(parseInbound("[1,2]"))
        assertNull(parseInbound("""{"t":"unknown"}"""))
        assertNull(parseInbound("""{"id":"a1"}"""))
        assertNull(parseInbound("""{"t":"ask","id":"a1"}"""))          // no text
        assertNull(parseInbound("""{"t":"ask","text":"x"}"""))         // no id
        assertNull(parseInbound("""{"t":"ask","id":"","text":"x"}"""))  // empty id
        assertNull(parseInbound("""{"t":"ask","id":5,"text":"x"}"""))   // id not a string
        assertNull(parseInbound("""{"t":"cancel"}"""))
    }

    @Test fun encodesOutbound() {
        val s = JSONObject(encodeStatus("a1", "thinking"))
        assertEquals("status", s.getString("t")); assertEquals("a1", s.getString("id")); assertEquals("thinking", s.getString("state"))

        val r = JSONObject(encodeReply("a1", "Ответ \"в кавычках\"\nстрока"))
        assertEquals("reply", r.getString("t")); assertEquals("a1", r.getString("id"))
        assertEquals("Ответ \"в кавычках\"\nстрока", r.getString("text"))

        val e = JSONObject(encodeError("a1", "busy"))
        assertEquals("error", e.getString("t")); assertEquals("a1", e.getString("id")); assertEquals("busy", e.getString("kind"))

        val en = JSONObject(encodeError(null, "no_service"))
        assertTrue(en.has("id")); assertTrue(en.isNull("id")); assertEquals("no_service", en.getString("kind"))

        val p = JSONObject(encodePong(true))
        assertEquals("pong", p.getString("t")); assertTrue(p.getBoolean("ready"))
        assertFalse(JSONObject(encodePong(false)).getBoolean("ready"))
    }
}
