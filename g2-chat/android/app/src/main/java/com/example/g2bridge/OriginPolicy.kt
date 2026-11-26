package com.example.g2bridge

/**
 * Which WebSocket handshakes may drive the bridge, by their `Origin` header.
 *
 * A web page in any browser on the phone can open ws://127.0.0.1:8777, and browsers always send
 * its http(s) Origin. So http(s) origins on public hosts are rejected unless they are in the user's
 * allow-list. Loopback, private (10/8, 172.16/12, 192.168/16), link-local (169.254/16) and `*.local`
 * hosts are allowed: `npm run dev` + `evenhub qr` serves the plugin from the PC's LAN address. A missing Origin (native clients) and non-web origins (`null`, `file://`,
 * app schemes — the Even WebView's origin is not known yet) are allowed.
 */
object OriginPolicy {
    fun normalize(origin: String): String = origin.trim().lowercase().trimEnd('/')

    fun isAllowed(origin: String?, allowList: Set<String>): Boolean {
        if (origin.isNullOrBlank()) return true
        val o = normalize(origin)
        val scheme = o.substringBefore(':', "")
        if (scheme != "http" && scheme != "https") return true
        val rest = o.substringAfter(':').removePrefix("//")
        if (isLocal(hostOf(rest.substringBefore('/')))) return true
        return allowList.any { normalize(it) == o }
    }

    private fun hostOf(authority: String): String =
        if (authority.startsWith("[")) authority.substringBefore(']') + "]" else authority.substringBefore(':')

    /** Loopback, private or link-local address, or an mDNS `*.local` name. */
    private fun isLocal(host: String): Boolean {
        if (host == "localhost" || host == "[::1]") return true
        if (host.endsWith(".local") && host.length > ".local".length) return true
        val ip = ipv4(host) ?: return false
        val (a, b) = ip
        return a == 127 || a == 10 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || (a == 169 && b == 254)
    }

    private fun ipv4(host: String): List<Int>? {
        val parts = host.split('.')
        if (parts.size != 4) return null
        val nums = parts.map { p -> p.takeIf { it.length in 1..3 && it.all(Char::isDigit) }?.toInt() ?: return null }
        return nums.takeIf { n -> n.all { it in 0..255 } }
    }
}
