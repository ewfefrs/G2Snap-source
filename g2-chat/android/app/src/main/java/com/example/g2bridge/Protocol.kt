package com.example.g2bridge

import org.json.JSONException
import org.json.JSONObject

/**
 * Wire protocol between the G2 Chat plugin and the bridge (JSON over ws://127.0.0.1:8777).
 *
 * plugin -> bridge: {t:"ask",id,text} {t:"new-chat"} {t:"cancel",id} {t:"ping"}
 * bridge -> plugin: {t:"status",id,state} {t:"reply",id,text} {t:"error",id,kind} {t:"pong",ready}
 */
sealed interface Inbound {
    data class Ask(val id: String, val text: String) : Inbound
    object NewChat : Inbound
    data class Cancel(val id: String) : Inbound
    object Ping : Inbound
}

/** Status states sent while a question is being processed. */
object State {
    const val OPENING = "opening"
    const val SENDING = "sending"
    const val THINKING = "thinking"
}

/** Error kinds understood by the plugin. */
object ErrorKind {
    const val NO_SERVICE = "no_service"
    const val NO_APP = "no_app"
    const val UI_CHANGED = "ui_changed"
    const val TIMEOUT = "timeout"
    const val LOCKED = "locked"
    const val BUSY = "busy"
}

/** Parses a message from the plugin; returns null for anything malformed or unknown. */
fun parseInbound(json: String): Inbound? {
    val o = try {
        JSONObject(json)
    } catch (e: JSONException) {
        return null
    }
    fun str(key: String): String? = o.opt(key) as? String
    fun id(): String? = str("id")?.takeIf { it.isNotEmpty() }
    return when (str("t")) {
        "ask" -> {
            val id = id() ?: return null
            val text = str("text") ?: return null
            Inbound.Ask(id, text)
        }
        "new-chat" -> Inbound.NewChat
        "cancel" -> Inbound.Cancel(id() ?: return null)
        "ping" -> Inbound.Ping
        else -> null
    }
}

fun encodeStatus(id: String, state: String): String =
    JSONObject().put("t", "status").put("id", id).put("state", state).toString()

fun encodeReply(id: String, text: String): String =
    JSONObject().put("t", "reply").put("id", id).put("text", text).toString()

fun encodeError(id: String?, kind: String): String =
    JSONObject().put("t", "error").put("id", id ?: JSONObject.NULL).put("kind", kind).toString()

fun encodePong(ready: Boolean): String =
    JSONObject().put("t", "pong").put("ready", ready).toString()
