package com.example.g2bridge

import android.util.Log
import org.java_websocket.WebSocket
import org.java_websocket.drafts.Draft
import org.java_websocket.exceptions.InvalidDataException
import org.java_websocket.framing.CloseFrame
import org.java_websocket.handshake.ClientHandshake
import org.java_websocket.handshake.ServerHandshakeBuilder
import org.java_websocket.server.WebSocketServer
import java.net.InetSocketAddress

/**
 * WebSocket server on 127.0.0.1:[port] only (never 0.0.0.0).
 * [onStarted] fires once listening; [onFailed] on a server-level error (e.g. port in use).
 * Keeps one active connection: a new one replaces the old and is handed to [BridgeCore.onReconnect].
 * Handshakes are checked by [OriginPolicy] against [allowedOrigins]; every Origin is reported to
 * [onOrigin] (shown in the app) so the user can tell which origin the Even WebView uses.
 */
class WsServer(
    private val core: BridgeCore,
    port: Int = PORT,
    private val onStarted: () -> Unit = {},
    private val onFailed: (Exception) -> Unit = {},
    private val allowedOrigins: () -> Set<String> = { emptySet() },
    private val onOrigin: (origin: String?, allowed: Boolean) -> Unit = { _, _ -> },
) :
    WebSocketServer(InetSocketAddress(HOST, port)) {

    @Volatile private var active: WebSocket? = null

    init {
        isReuseAddr = true
        connectionLostTimeout = 30
    }

    override fun onWebsocketHandshakeReceivedAsServer(
        conn: WebSocket,
        draft: Draft,
        request: ClientHandshake,
    ): ServerHandshakeBuilder {
        val origin = request.getFieldValue("Origin").takeIf { it.isNotBlank() }?.take(MAX_ORIGIN_LEN)
        val allowed = OriginPolicy.isAllowed(origin, allowedOrigins())
        Log.i(TAG, "handshake origin=${origin ?: "(none)"} allowed=$allowed")
        onOrigin(origin, allowed)
        if (!allowed) throw InvalidDataException(CloseFrame.POLICY_VALIDATION, "origin not allowed")
        return super.onWebsocketHandshakeReceivedAsServer(conn, draft, request)
    }

    override fun onOpen(conn: WebSocket, handshake: ClientHandshake) {
        val old: WebSocket?
        synchronized(this) {
            old = active
            active = conn
            core.onReconnect { msg -> if (conn.isOpen) conn.send(msg) }
        }
        if (old != null && old !== conn) old.close(CLOSE_REPLACED, "replaced")
        Log.i(TAG, "client connected")
    }

    override fun onMessage(conn: WebSocket, message: String) {
        if (conn !== active) return // a replaced connection must not drive the bridge
        core.onMessage(message)
    }

    override fun onClose(conn: WebSocket, code: Int, reason: String?, remote: Boolean) {
        synchronized(this) { if (active === conn) active = null }
        Log.i(TAG, "client closed: $code $reason")
    }

    override fun onError(conn: WebSocket?, ex: Exception) {
        // conn == null means the server itself failed (e.g. port already in use).
        Log.e(TAG, "websocket error (conn=${conn != null})", ex)
        if (conn == null) onFailed(ex)
    }

    override fun onStart() {
        Log.i(TAG, "listening on $HOST:$port")
        onStarted()
    }

    companion object {
        const val HOST = "127.0.0.1"
        const val PORT = 8777
        private const val CLOSE_REPLACED = 4000
        private const val MAX_ORIGIN_LEN = 200
        private const val TAG = "G2Bridge.Ws"
    }
}
