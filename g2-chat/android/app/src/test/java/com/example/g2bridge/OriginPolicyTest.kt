package com.example.g2bridge

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OriginPolicyTest {
    private fun allowed(origin: String?, list: Set<String> = emptySet()) = OriginPolicy.isAllowed(origin, list)

    @Test fun missingOriginIsAllowed() {
        assertTrue(allowed(null))
        assertTrue(allowed(""))
        assertTrue(allowed("   "))
    }

    @Test fun nonWebOriginsAreAllowed() {
        assertTrue(allowed("null"))
        assertTrue(allowed("file://"))
        assertTrue(allowed("app://even"))
        assertTrue(allowed("chrome-extension://abc"))
    }

    @Test fun loopbackWebOriginsAreAllowed() {
        assertTrue(allowed("http://localhost:5173"))
        assertTrue(allowed("http://127.0.0.1"))
        assertTrue(allowed("https://127.0.0.5:8443"))
        assertTrue(allowed("http://[::1]:3000"))
        assertTrue(allowed("HTTP://LOCALHOST"))
    }

    @Test fun remoteWebOriginsAreRejected() {
        assertFalse(allowed("https://evil.example"))
        assertFalse(allowed("https://example.com"))
        assertFalse(allowed("http://8.8.8.8"))
        assertFalse(allowed("https://localhost.evil.example"))
        assertFalse(allowed("https://127.0.0.1.evil.example"))
        assertFalse(allowed("http://"))
    }

    @Test fun allowListAdmitsExactWebOrigins() {
        val list = setOf("http://203.0.113.10:5173", "https://Hub.Example/")
        assertTrue(allowed("http://203.0.113.10:5173", list))
        assertTrue(allowed("https://hub.example", list))
        assertFalse(allowed("http://203.0.113.10:5174", list))
        assertFalse(allowed("https://evil.example", list))
    }

    @Test fun privateAndLinkLocalWebOriginsAreAllowed() {
        // `npm run dev` + `evenhub qr` serves the plugin from the PC's LAN address
        assertTrue(allowed("http://192.168.1.5:5173"))
        assertTrue(allowed("http://10.0.0.7:5173"))
        assertTrue(allowed("http://172.16.0.1"))
        assertTrue(allowed("http://172.20.0.1"))
        assertTrue(allowed("http://172.31.255.254"))
        assertTrue(allowed("http://169.254.10.20:5173"))
        assertTrue(allowed("https://my-pc.local:5173"))
    }

    @Test fun lookalikesOfPrivateRangesAreRejected() {
        assertFalse(allowed("http://172.32.0.1"))
        assertFalse(allowed("http://172.15.0.1"))
        assertFalse(allowed("http://192.169.1.5"))
        assertFalse(allowed("http://11.0.0.1"))
        assertFalse(allowed("http://10.0.0.7.evil.example"))
        assertFalse(allowed("http://192.168.1.5.nip.io"))
        assertFalse(allowed("https://local"))
        assertFalse(allowed("https://evil.local.example"))
        assertFalse(allowed("http://192.168.1.300"))
    }

    @Test fun normalizeLowercasesAndDropsTrailingSlash() {
        assertEquals("https://hub.example", OriginPolicy.normalize(" https://Hub.Example/ "))
    }
}
