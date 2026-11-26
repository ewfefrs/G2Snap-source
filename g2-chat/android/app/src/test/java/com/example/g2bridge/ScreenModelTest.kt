package com.example.g2bridge

import org.junit.Assert.*
import org.junit.Test

class ScreenModelTest {
    private fun n(
        text: String? = null, desc: String? = null, editable: Boolean = false,
        clickable: Boolean = false, viewId: String? = null, children: List<Node> = emptyList()
    ) = Node(null, text, desc, viewId, editable, clickable, children)

    private fun root(vararg c: Node) = n(children = c.toList())
    private fun composer(text: String? = null) = n(text = text, editable = true)
    private fun copyBtn() = n(desc = "Copy", clickable = true)

    @Test fun findsEditableComposer_bottomMost() {
        val first = composer("a"); val last = composer("b")
        assertSame(last, findComposer(root(first, n(text = "x"), last)))
    }

    @Test fun composerFallsBackToHint_en_ru() {
        val hint = n(text = "Ask anything")
        assertSame(hint, findComposer(root(n(text = "hi"), hint)))
        val ru = n(desc = "Спросите что-нибудь")
        assertSame(ru, findComposer(root(ru)))
        assertNull(findComposer(root(n(text = "hello"))))
    }

    @Test fun findsSend_variants() {
        for (label in listOf("Send", "Send prompt", "Send message", "Отправить", "отправить сообщение")) {
            val b = n(desc = label, clickable = true)
            assertSame(label, b, findSend(root(composer(), b)))
        }
    }

    @Test fun findSend_returnsClickableAncestor() {
        val inner = n(desc = "Send prompt")
        val outer = n(clickable = true, children = listOf(inner))
        assertSame(outer, findSend(root(outer)))
    }

    @Test fun findSend_ignoresVoiceAndNonClickable() {
        assertNull(findSend(root(n(desc = "Start voice mode", clickable = true), n(desc = "Dictate", clickable = true), n(desc = "Голос", clickable = true))))
        assertNull(findSend(root(n(desc = "Send"))))
    }

    @Test fun isGenerating_stopLabels() {
        assertTrue(isGenerating(root(n(desc = "Stop generating", clickable = true))))
        assertTrue(isGenerating(root(n(text = "Остановить"))))
        assertTrue(isGenerating(root(n(desc = "Stop"))))
        assertFalse(isGenerating(root(n(desc = "Send"), n(text = "Stopwatch tips"))))
    }

    @Test fun findNewChat() {
        val b = n(desc = "New chat", clickable = true)
        assertSame(b, findNewChat(root(b)))
        val ru = n(text = "Новый чат", clickable = true)
        assertSame(ru, findNewChat(root(ru)))
        assertNull(findNewChat(root(n(text = "x"))))
    }

    @Test fun lastAssistant_singleAnswer() {
        val t = root(n(text = "What is 2+2?"), n(text = "4"), copyBtn(), composer())
        assertEquals("4", lastAssistantText(t, "What is 2+2?"))
    }

    @Test fun lastAssistant_multiParagraph() {
        val t = root(
            n(text = "Q"), n(text = "Para one."), n(text = "  Para   two. "), n(text = "Para three."),
            n(desc = "Copy", clickable = true), n(desc = "Read aloud"), composer()
        )
        assertEquals("Para one.\nPara two.\nPara three.", lastAssistantText(t, "Q"))
    }

    @Test fun lastAssistant_duplicateQuestion_takesLast() {
        val t = root(
            n(text = "Hi"), n(text = "Answer A"), copyBtn(),
            n(text = "Other"), n(text = "Answer B"), copyBtn(),
            n(text = "Hi"), n(text = "Answer C"), copyBtn(), composer()
        )
        assertEquals("Answer C", lastAssistantText(t, "Hi"))
    }

    @Test fun lastAssistant_streamingPartial_excludesStopAndHints() {
        val t = root(
            n(text = "Tell me"), n(text = "Once upon"),
            n(text = "Message"), n(desc = "Stop generating", clickable = true), composer()
        )
        assertEquals("Once upon", lastAssistantText(t, "Tell me"))
    }

    @Test fun lastAssistant_nestedAndLongUserText() {
        val long = "This is a very long question that goes on and on and on for quite a while, ok?"
        val shown = long.take(40) + "…"
        val t = root(n(children = listOf(n(text = shown), n(children = listOf(n(text = "Reply"))))), n(text = "Копировать"), composer())
        assertEquals("Reply", lastAssistantText(t, long))
    }

    @Test fun lastAssistant_nullWhenMissingOrEmpty() {
        assertNull(lastAssistantText(root(n(text = "other"), composer()), "Q"))
        assertNull(lastAssistantText(root(n(text = "Q"), copyBtn(), composer()), "Q"))
    }

    @Test fun detector_completesAfterStability() {
        val d = CompletionDetector(1500)
        assertFalse(d.update(0, false, "abc"))
        assertFalse(d.update(1000, false, "abc"))
        assertTrue(d.update(1500, false, "abc"))
    }

    @Test fun detector_generatingBlocks() {
        val d = CompletionDetector(1500)
        assertFalse(d.update(0, true, "abc"))
        assertFalse(d.update(5000, true, "abc"))
        assertFalse(d.update(5001, false, "abc")) // stability restarts after generating ends
        assertTrue(d.update(6501, false, "abc"))
    }

    @Test fun detector_textChangeResets() {
        val d = CompletionDetector(1500)
        d.update(0, false, "a")
        assertFalse(d.update(1400, false, "ab"))
        assertFalse(d.update(2800, false, "ab"))
        assertTrue(d.update(2900, false, "ab"))
    }

    @Test fun detector_neverCompletesOnBlank() {
        val d = CompletionDetector(1500)
        assertFalse(d.update(0, false, null))
        assertFalse(d.update(9000, false, null))
        assertFalse(d.update(9001, false, "  "))
        assertFalse(d.update(20000, false, "  "))
    }
}
