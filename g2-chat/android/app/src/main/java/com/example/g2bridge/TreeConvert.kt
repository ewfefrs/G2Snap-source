package com.example.g2bridge

import java.util.IdentityHashMap

/** Read-only view of a platform tree node (AccessibilityNodeInfo on device, fakes in tests). */
interface TreeAdapter<T> {
    fun children(t: T): List<T>
    fun visible(t: T): Boolean
    fun cls(t: T): String?
    fun text(t: T): String?
    fun desc(t: T): String?
    fun viewId(t: T): String?
    fun editable(t: T): Boolean
    fun clickable(t: T): Boolean
}

/** A converted tree plus a way back from each [Node] to the platform node it came from. */
class Converted<T>(val root: Node, private val refs: IdentityHashMap<Node, T>, val truncated: Boolean) {
    /** Platform node for [n]; identity-based, because equal-looking [Node]s are distinct views. */
    fun ref(n: Node): T? = refs[n]
    val size: Int get() = refs.size
}

const val MAX_TREE_DEPTH = 60
const val MAX_TREE_NODES = 3000

/**
 * Converts a platform tree to [Node]s. Only visible-to-user nodes are kept (an invisible node drops
 * its subtree; the root is always kept). Depth is capped at [maxDepth] (root = depth 0) and the total
 * at [maxNodes]; anything beyond is cut and [Converted.truncated] is set.
 */
fun <T> convertTree(
    root: T, a: TreeAdapter<T>, maxDepth: Int = MAX_TREE_DEPTH, maxNodes: Int = MAX_TREE_NODES
): Converted<T> {
    val refs = IdentityHashMap<Node, T>()
    var count = 0
    var truncated = false
    fun build(t: T, depth: Int): Node {
        count++
        val kids = mutableListOf<Node>()
        if (depth >= maxDepth) {
            if (a.children(t).isNotEmpty()) truncated = true
        } else {
            for (c in a.children(t)) {
                if (count >= maxNodes) { truncated = true; break }
                if (!a.visible(c)) continue
                kids.add(build(c, depth + 1))
            }
        }
        val n = Node(a.cls(t), a.text(t), a.desc(t), a.viewId(t), a.editable(t), a.clickable(t), kids)
        refs[n] = t
        return n
    }
    val r = build(root, 0)
    return Converted(r, refs, truncated)
}

private fun oneLine(s: String?): String = (s ?: "").replace("\r", "").replace("\n", "\\n")

/**
 * Text dump of the whole tree (visible or not), one node per line, two spaces per level:
 * `class | text | desc | viewId | editable | clickable | visible | bounds`.
 */
fun <T> dumpTree(
    root: T, a: TreeAdapter<T>, bounds: (T) -> String, maxDepth: Int = 80, maxNodes: Int = 6000
): String {
    val sb = StringBuilder()
    sb.append("# class | text | desc | viewId | editable | clickable | visible | bounds\n")
    var count = 0
    fun walk(t: T, depth: Int) {
        if (count >= maxNodes) return
        count++
        sb.append("  ".repeat(depth))
            .append(oneLine(a.cls(t))).append(" | ")
            .append(oneLine(a.text(t))).append(" | ")
            .append(oneLine(a.desc(t))).append(" | ")
            .append(oneLine(a.viewId(t))).append(" | ")
            .append(if (a.editable(t)) "editable" else "-").append(" | ")
            .append(if (a.clickable(t)) "clickable" else "-").append(" | ")
            .append(if (a.visible(t)) "visible" else "hidden").append(" | ")
            .append(bounds(t)).append('\n')
        if (depth >= maxDepth) {
            if (a.children(t).isNotEmpty()) sb.append("  ".repeat(depth + 1)).append("… (depth cap)\n")
            return
        }
        for (c in a.children(t)) walk(c, depth + 1)
    }
    walk(root, 0)
    if (count >= maxNodes) sb.append("… (node cap $maxNodes reached)\n")
    return sb.toString()
}
