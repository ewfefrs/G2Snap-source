package com.example.g2bridge

import org.junit.Assert.*
import org.junit.Test

class DriverLogicTest {
    @Test fun returnCandidate_excludesSelfChatGptSystem() {
        assertFalse(EvenApp.isReturnCandidate(null))
        assertFalse(EvenApp.isReturnCandidate(""))
        assertFalse(EvenApp.isReturnCandidate(CHATGPT_PACKAGE))
        assertFalse(EvenApp.isReturnCandidate(BRIDGE_PACKAGE))
        assertFalse(EvenApp.isReturnCandidate("com.android.systemui"))
        assertFalse(EvenApp.isReturnCandidate("com.samsung.android.honeyboard"))
        assertFalse(EvenApp.isReturnCandidate("com.sec.android.app.launcher"))
        assertTrue(EvenApp.isReturnCandidate("com.even.realities"))
        assertTrue(EvenApp.isReturnCandidate("com.some.other"))
    }

    @Test fun updateRemembered_latestValidRequestSourceWins() {
        assertEquals("com.x", EvenApp.updateRemembered(null, "com.x"))
        assertEquals("com.y", EvenApp.updateRemembered("com.x", "com.y"))
        assertEquals("com.x", EvenApp.updateRemembered("com.even.realities", "com.x"))
        assertEquals("com.even.realities", EvenApp.updateRemembered("com.x", "com.even.realities"))
    }

    @Test fun updateRemembered_invalidOrMissingSourceKeepsStored() {
        assertEquals("com.x", EvenApp.updateRemembered("com.x", CHATGPT_PACKAGE))
        assertEquals("com.x", EvenApp.updateRemembered("com.x", BRIDGE_PACKAGE))
        assertEquals("com.x", EvenApp.updateRemembered("com.x", null))
        assertNull(EvenApp.updateRemembered(null, "com.android.systemui"))
    }

    @Test fun answerGate_sameQuestionAgain_oldAnswerRejectedUntilNewOne() {
        val gate = AnswerGate(baselineCount = 1, baselineAnswer = "old")
        assertNull(gate.filter(generating = false, count = 1, answer = "old")) // nothing sent yet
        assertNull(gate.filter(generating = false, count = 2, answer = "old")) // new message, answer not yet new
        assertEquals("new", gate.filter(generating = false, count = 2, answer = "new"))
    }

    @Test fun answerGate_generationSeenAcceptsAnswer() {
        val gate = AnswerGate(baselineCount = 1, baselineAnswer = "same")
        assertNull(gate.filter(generating = false, count = 1, answer = "same"))
        assertEquals("same", gate.filter(generating = true, count = 1, answer = "same"))
        // stays open after generation ends (identical answer to an identical question is legitimate)
        assertEquals("same", gate.filter(generating = false, count = 1, answer = "same"))
    }

    @Test fun answerGate_freshQuestion() {
        val gate = AnswerGate(baselineCount = 0, baselineAnswer = null)
        assertNull(gate.filter(generating = false, count = 0, answer = null))
        assertEquals("a", gate.filter(generating = false, count = 1, answer = "a"))
        assertNull(gate.filter(generating = true, count = 1, answer = null))
    }

    @Test fun returnTarget_prefersInstalledRemembered_thenCandidates() {
        val installed = setOf("com.x", "com.evenrealities.app")
        assertEquals("com.x", EvenApp.returnTarget("com.x") { it in installed })
        assertEquals("com.evenrealities.app", EvenApp.returnTarget("com.gone") { it in installed })
        assertEquals("com.evenrealities.app", EvenApp.returnTarget(null) { it in installed })
        // ChatGPT is never a return target, even if somehow remembered.
        assertEquals("com.even.realities", EvenApp.returnTarget(CHATGPT_PACKAGE) { true })
        assertNull(EvenApp.returnTarget(null) { false })
    }

    @Test fun accessibilityEnabled_parsesSetting() {
        val pkg = "com.example.g2bridge"
        val cls = "com.example.g2bridge.G2AccessibilityService"
        assertFalse(isAccessibilityServiceEnabled(null, pkg, cls))
        assertFalse(isAccessibilityServiceEnabled("", pkg, cls))
        assertTrue(isAccessibilityServiceEnabled("$pkg/$cls", pkg, cls))
        assertTrue(isAccessibilityServiceEnabled("a.b/a.b.S:$pkg/.G2AccessibilityService", pkg, cls))
        assertFalse(isAccessibilityServiceEnabled("$pkg/.OtherService", pkg, cls))
        assertFalse(isAccessibilityServiceEnabled("other.pkg/$cls", pkg, cls))
    }
}
