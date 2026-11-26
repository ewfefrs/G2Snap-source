package com.example.g2bridge

import org.junit.Assert.*
import org.junit.Test

class TreeConvertTest {
    /** Fake platform node; identity matters, like AccessibilityNodeInfo. */
    class F(
        val text: String? = null, val visible: Boolean = true, val editable: Boolean = false,
        val clickable: Boolean = false, val kids: List<F> = emptyList()
    )

    object A : TreeAdapter<F> {
        override fun children(t: F) = t.kids
        override fun visible(t: F) = t.visible
        override fun cls(t: F) = "View"
        override fun text(t: F) = t.text
        override fun desc(t: F): String? = null
        override fun viewId(t: F): String? = null
        override fun editable(t: F) = t.editable
        override fun clickable(t: F) = t.clickable
    }

    private fun chain(depth: Int): F = if (depth == 0) F("leaf") else F("d$depth", kids = listOf(chain(depth - 1)))

    @Test fun mapsFieldsAndKeepsRefsByIdentity() {
        val a = F("same", clickable = true)
        val b = F("same", clickable = true) // equal-looking Node, different platform node
        val e = F(editable = true)
        val root = F(kids = listOf(a, b, e))
        val c = convertTree(root, A)
        assertEquals(3, c.root.children.size)
        assertSame(a, c.ref(c.root.children[0]))
        assertSame(b, c.ref(c.root.children[1]))
        assertTrue(c.root.children[2].editable)
        assertSame(e, c.ref(findComposer(c.root)!!))
        assertFalse(c.truncated)
    }

    @Test fun skipsInvisibleSubtrees() {
        val root = F(kids = listOf(F("shown"), F("hidden", visible = false, kids = listOf(F("child")))))
        val c = convertTree(root, A)
        assertEquals(listOf("shown"), c.root.children.map { it.text })
    }

    @Test fun capsDepth() {
        val c = convertTree(chain(100), A, maxDepth = 10)
        var n = c.root; var depth = 0
        while (n.children.isNotEmpty()) { n = n.children[0]; depth++ }
        assertEquals(10, depth)
        assertTrue(c.truncated)
    }

    @Test fun capsNodeCount() {
        val root = F(kids = List(50) { F("k$it", kids = List(50) { j -> F("g$j") }) })
        val c = convertTree(root, A, maxNodes = 100)
        assertTrue(c.size <= 100)
        assertTrue(c.truncated)
    }

    @Test fun dumpIncludesHiddenNodesWithIndent() {
        val root = F("r", kids = listOf(F("a\nb", clickable = true), F("h", visible = false)))
        val dump = dumpTree(root, A, { "[0,0][1,1]" })
        val lines = dump.trimEnd().lines()
        assertEquals(4, lines.size)
        assertEquals("View | r |  |  | - | - | visible | [0,0][1,1]", lines[1])
        assertEquals("  View | a\\nb |  |  | - | clickable | visible | [0,0][1,1]", lines[2])
        assertTrue(lines[3].startsWith("  View | h |") && lines[3].contains("hidden"))
    }

    @Test fun findStop_clickableAncestor() {
        val inner = Node(null, null, "Stop generating", null, false, false, emptyList())
        val btn = Node(null, null, null, null, false, true, listOf(inner))
        val root = Node(null, null, null, null, false, false, listOf(btn))
        assertSame(btn, findStop(root))
        assertNull(findStop(Node(null, "hello", null, null, false, true, emptyList())))
    }

    @Test fun countUserMessages_countsNonEditableMatches() {
        fun t(text: String, editable: Boolean = false) = Node(null, text, null, null, editable, false, emptyList())
        val root = Node(null, null, null, null, false, false,
            listOf(t("Привет"), t("ответ"), t(" Привет "), t("Привет", editable = true)))
        assertEquals(2, countUserMessages(root, "Привет"))
        assertEquals(0, countUserMessages(root, "  "))
    }
}
