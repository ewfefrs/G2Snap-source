package com.example.g2bridge

/** Упрощённый узел дерева доступности (без android.*), чтобы логика тестировалась на JVM. */
data class Node(
    val cls: String?,
    val text: String?,
    val desc: String?,
    val viewId: String?,
    val editable: Boolean,
    val clickable: Boolean,
    val children: List<Node>
)

private val WS = Regex("\\s+")
private fun norm(s: String?): String = (s ?: "").trim().replace(WS, " ")

private fun Node.preOrder(out: MutableList<Node> = mutableListOf()): MutableList<Node> {
    out.add(this); children.forEach { it.preOrder(out) }; return out
}

private fun Node.labels(): List<String> = listOf(norm(text), norm(desc)).filter { it.isNotEmpty() }

private fun Node.matchesAny(list: List<Regex>): Boolean =
    labels().any { l -> list.any { it.matches(l) } }

fun findComposer(root: Node): Node? {
    val all = root.preOrder()
    return all.lastOrNull { it.editable } ?: all.lastOrNull { it.matchesAny(Selectors.composerHints) }
}

fun findSend(root: Node): Node? {
    fun walk(n: Node, clickableAncestor: Node?): Node? {
        val anc = if (n.clickable) n else clickableAncestor
        if (n.matchesAny(Selectors.sendLabels) && !n.matchesAny(Selectors.voiceLabels)) {
            anc?.let { return it }
        }
        for (c in n.children) walk(c, anc)?.let { return it }
        return null
    }
    return walk(root, null)
}

fun isGenerating(root: Node): Boolean = root.preOrder().any { it.matchesAny(Selectors.stopLabels) }

fun findNewChat(root: Node): Node? = root.preOrder().firstOrNull { it.matchesAny(Selectors.newChatLabels) }

private const val PREFIX_LEN = 40

/** Predicate for non-editable nodes showing the user's message [userText]; null for blank text. */
private fun userMessageMatcher(userText: String): ((Node) -> Boolean)? {
    val user = norm(userText)
    if (user.isEmpty()) return null
    return { n ->
        if (n.editable) false else {
            val t = norm(n.text)
            t.isNotEmpty() && (t == user || (user.length > PREFIX_LEN && t.startsWith(user.take(PREFIX_LEN))))
        }
    }
}

/** How many user messages on screen match [userText] (same rule as [lastAssistantText]). */
fun countUserMessages(root: Node, userText: String): Int {
    val isUser = userMessageMatcher(userText) ?: return 0
    return root.preOrder().count(isUser)
}

fun lastAssistantText(root: Node, lastUserText: String): String? {
    val isUser = userMessageMatcher(lastUserText) ?: return null
    val all = root.preOrder()
    val idx = all.indexOfLast(isUser)
    if (idx < 0) return null
    val parts = mutableListOf<String>()
    for (n in all.drop(idx + 1)) {
        if (n.editable) break
        if (n.matchesAny(Selectors.actionLabels)) break
        val t = norm(n.text)
        if (t.isEmpty()) continue
        if (n.matchesAny(Selectors.stopLabels) || n.matchesAny(Selectors.sendLabels) ||
            n.matchesAny(Selectors.voiceLabels) || n.matchesAny(Selectors.composerHints) ||
            n.matchesAny(Selectors.newChatLabels)
        ) continue
        parts.add(t)
    }
    return parts.joinToString("\n").ifEmpty { null }
}

class CompletionDetector(private val stableMs: Long = 1500) {
    private var lastText: String? = null
    private var since: Long = 0

    /** true = ответ готов. */
    fun update(nowMs: Long, generating: Boolean, text: String?): Boolean {
        if (generating || text.isNullOrBlank()) {
            lastText = null
            return false
        }
        if (text != lastText) {
            lastText = text
            since = nowMs
            return false
        }
        return nowMs - since >= stableMs
    }
}

/** Кнопка «остановить генерацию» (кликабельный предок узла с подписью из [Selectors.stopLabels]). */
fun findStop(root: Node): Node? {
    fun walk(n: Node, clickableAncestor: Node?): Node? {
        val anc = if (n.clickable) n else clickableAncestor
        if (n.matchesAny(Selectors.stopLabels)) anc?.let { return it }
        for (c in n.children) walk(c, anc)?.let { return it }
        return null
    }
    return walk(root, null)
}
