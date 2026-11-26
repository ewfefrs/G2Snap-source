package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.MatchResult;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Answer text for the glasses (port of g2-chat text/sanitize.ts and text/paginate.ts).
 * {@link #clean} turns markdown/LaTeX into plain text the glasses font can show;
 * {@link #pages} splits it into pages by characters and lines (no font measurement).
 */
final class AnswerText {
    private AnswerText() {}

    /** Regex whitespace: JS {@code \s} is Unicode-aware, Java's is ASCII-only (and the Unicode flag is not portable to Android). */
    private static final String SC = "\\s\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff";
    private static final String S = "[" + SC + "]";
    private static final String NS = "[^" + SC + "]";

    private static Pattern p(String regex) {
        return Pattern.compile(regex);
    }

    private static Pattern pm(String regex) {
        return Pattern.compile(regex, Pattern.MULTILINE);
    }

    private interface Fn {
        String apply(Matcher m);
    }

    private static String sub(String s, Pattern pat, Fn f) {
        Matcher m = pat.matcher(s);
        StringBuffer sb = new StringBuffer();
        while (m.find()) m.appendReplacement(sb, Matcher.quoteReplacement(f.apply(m)));
        m.appendTail(sb);
        return sb.toString();
    }

    /** JS String.trim(): Unicode whitespace and BOM. */
    private static String trim(String s) {
        int a = 0, b = s.length();
        while (a < b && isSpace(s.charAt(a))) a++;
        while (b > a && isSpace(s.charAt(b - 1))) b--;
        return s.substring(a, b);
    }

    private static boolean isSpace(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c) || c == '\ufeff';
    }

    /** Typed question to the model's ASCII math. */
    static String toModelMath(String s) {
        return s.replace('\u00d7', '*').replace('\u00f7', '/').replace("\u221a", "sqrt").replace('\u2212', '-');
    }

    // ---------------------------------------------------------------- clean

    // Only Cyrillic, digits, x / sqrt minus bullets are confirmed to render on the glasses; the rest is ASCII.
    // (?![a-zA-Z]), not \b: commands are often glued to digits (2\times3).
    private static final Object[][] SYMBOLS = {
        {p("\\\\times(?![a-zA-Z])"), "\u00d7"},
        {p("\\\\div(?![a-zA-Z])"), "\u00f7"},
        {p("\\\\cdot(?![a-zA-Z])"), "*"},
        {p("\\\\approx(?![a-zA-Z])"), "~"},
        {p("\\\\pm(?![a-zA-Z])"), "+-"},
        {p("\\\\(?:leq|le)(?![a-zA-Z])"), "<="},
        {p("\\\\(?:geq|ge)(?![a-zA-Z])"), ">="},
        {p("\\\\(?:neq|ne)(?![a-zA-Z])"), "!="},
        {p("\\\\(?:to|rightarrow)(?![a-zA-Z])"), "->"},
        {p("\\\\pi(?![a-zA-Z])"), "pi"},
        {p("\\\\infty(?![a-zA-Z])"), "inf"},
        {p("\\\\in(?![a-zA-Z])"), "in"},
    };

    private static final Pattern SIMPLE_TERM = Pattern.compile("[\\p{L}\\p{N}.,]+");
    private static final Pattern PAREN_TERM = Pattern.compile("\u221a?\\([^()]*\\)");

    /** Leave simple terms bare; bracket compound ones: 1+2 becomes (1+2). */
    private static String group(String x) {
        String t = trim(x);
        if (SIMPLE_TERM.matcher(t).matches() || PAREN_TERM.matcher(t).matches()) return t;
        return "(" + t + ")";
    }

    private static final Pattern DELIMS = p("\\\\[()\\[\\]]");
    private static final Pattern DOLLAR2 = p("(?<!\\\\)\\$\\$([\\s\\S]*?)\\$\\$");
    // $...$ is math only when it hugs its content and is not followed by a digit, so "$5 and $10" stays
    private static final Pattern DOLLAR1 = p("(?<!\\\\)\\$(?=" + NS + ")([^$\\n]*?" + NS + ")\\$(?!\\d)");
    private static final Pattern BEGIN_END = p("\\\\(?:begin|end)\\{[^{}]*\\}");
    private static final Pattern LEFT = p("\\\\left" + S + "*\\\\?([(\\[|.])" + S + "*");
    private static final Pattern RIGHT = p(S + "*\\\\right" + S + "*\\\\?([)\\]|.])");
    // each frac argument is {...} or, TeX-style, one digit/letter: \frac12, \frac{1}2, \frac1{2}
    private static final Pattern FRAC = p(
            "\\\\[dt]?frac" + S + "*(?:\\{([^{}]*)\\}|([0-9a-zA-Z]))" + S + "*(?:\\{([^{}]*)\\}|([0-9a-zA-Z]))");
    private static final Pattern SQRT_N = p("\\\\sqrt\\[([^\\]{}]*)\\]\\{([^{}]*)\\}");
    private static final Pattern SQRT = p("\\\\sqrt\\{([^{}]*)\\}");
    private static final Pattern WRAPPERS = p(
            "\\\\(?:boxed|text|textbf|textit|mathrm|mathbf|mathit|mathbb|mathcal|operatorname|mbox)\\{([^{}]*)\\}");
    private static final Pattern SCRIPT = p("([\\^_])\\{([^{}]*)\\}");
    private static final Pattern DOUBLE_BACKSLASH = p("\\\\\\\\");
    private static final Pattern SPACING = p("\\\\[,;:! ]");
    private static final Pattern COMMAND = p("\\\\[a-zA-Z]+");
    private static final Pattern ESCAPED = p("\\\\([{}%$&#_])");
    private static final Pattern BRACES = p("[{}]");

    private static String latex(String s) {
        String t = s;
        t = DELIMS.matcher(t).replaceAll("");
        t = DOLLAR2.matcher(t).replaceAll("$1");
        t = DOLLAR1.matcher(t).replaceAll("$1");
        t = BEGIN_END.matcher(t).replaceAll("");
        t = sub(t, LEFT, m -> m.group(1).equals(".") ? "" : m.group(1));
        t = sub(t, RIGHT, m -> m.group(1).equals(".") ? "" : m.group(1));
        // brace commands, innermost first
        for (String prev = null; !t.equals(prev); ) {
            prev = t;
            t = sub(t, FRAC, m -> group(first(m.group(1), m.group(2))) + "/" + group(first(m.group(3), m.group(4))));
            t = sub(t, SQRT_N, m -> trim(m.group(1)) + "\u221a(" + trim(m.group(2)) + ")");
            t = sub(t, SQRT, m -> "\u221a(" + trim(m.group(1)) + ")");
            t = WRAPPERS.matcher(t).replaceAll("$1");
            t = sub(t, SCRIPT, m -> m.group(1) + group(m.group(2)));
        }
        for (Object[] sym : SYMBOLS) t = ((Pattern) sym[0]).matcher(t).replaceAll(Matcher.quoteReplacement((String) sym[1]));
        t = DOUBLE_BACKSLASH.matcher(t).replaceAll("\n");
        t = SPACING.matcher(t).replaceAll(" ");
        t = COMMAND.matcher(t).replaceAll("");
        t = ESCAPED.matcher(t).replaceAll("$1");
        t = BRACES.matcher(t).replaceAll("");
        return t;
    }

    private static String first(String a, String b) {
        return a != null ? a : (b != null ? b : "");
    }

    private static final Pattern HEADING = pm("^[ \\t]{0,3}#{1,6}[ \\t]+");
    private static final Pattern QUOTE = pm("^[ \\t]*(?:>[ \\t]?)+");
    private static final Pattern TABLE_SEPARATOR = Pattern.compile("[" + SC + "|:-]+");
    private static final Pattern TABLE_ROW = p(S + "*\\|.*\\|" + S + "*");
    private static final Pattern MULTI_SPACE = p(S + "{2,}");
    private static final Pattern LINK = p("!?\\[([^\\]\\n]*)\\]\\([^)\\n]*\\)");
    private static final Pattern BOLD = p("\\*\\*([^*]+)\\*\\*");
    private static final Pattern BOLD_UNDERSCORE = p("__([^_]+)__");
    private static final Pattern STRIKE = p("~~([^~]*)~~");
    // italic only between whitespace / opening and closing punctuation,
    // so 2*3*4, (2)*(3)*(4) and snake_case survive
    private static final String PRE = "(^|[" + SC + "(\\[\"'\u00ab])";
    private static final String POST = "(?=$|[" + SC + ".,!?:;)\\]\"'\u00bb])";
    private static final Pattern ITALIC_STAR = pm(PRE + "\\*(?=" + NS + ")([^*\\n]*?" + NS + ")\\*" + POST);
    private static final Pattern ITALIC_UNDERSCORE = pm(PRE + "_(?=" + NS + ")([^_\\n]*?" + NS + ")_" + POST);
    private static final Pattern BULLET = pm("^([ \t]*)[*+\u2022-][ \t]+");

    private static String markdown(String s) {
        String t = s;
        t = HEADING.matcher(t).replaceAll("");
        t = QUOTE.matcher(t).replaceAll("");
        // tables: drop separator rows, pipes become spaces
        StringBuilder table = new StringBuilder();
        String[] lines = t.split("\n", -1);
        boolean firstLine = true;
        for (String l : lines) {
            if (l.indexOf('|') >= 0 && l.indexOf('-') >= 0 && TABLE_SEPARATOR.matcher(l).matches()) continue;
            if (TABLE_ROW.matcher(l).matches()) {
                l = MULTI_SPACE.matcher(trim(l.replace('|', ' '))).replaceAll("  ");
            }
            if (!firstLine) table.append('\n');
            table.append(l);
            firstLine = false;
        }
        t = table.toString();
        t = LINK.matcher(t).replaceAll("$1");
        t = BOLD.matcher(t).replaceAll("$1");
        t = BOLD_UNDERSCORE.matcher(t).replaceAll("$1");
        t = STRIKE.matcher(t).replaceAll("$1");
        t = ITALIC_STAR.matcher(t).replaceAll("$1$2");
        t = ITALIC_UNDERSCORE.matcher(t).replaceAll("$1$2");
        t = BULLET.matcher(t).replaceAll("$1- ");
        return t;
    }

    private static final Pattern FENCE = p("```[^\\n]*\\n?([\\s\\S]*?)```");
    private static final Pattern INLINE_CODE = p("`([^`\\n]*)`");
    private static final Pattern PLACEHOLDER = p("\u0000(\\d+)\u0000");

    /** Markdown/LaTeX to plain text. Code is kept verbatim. */
    static String clean(String raw) {
        if (raw == null) return "";
        // code is parked behind placeholders while the rest is cleaned
        final List<String> code = new ArrayList<>();
        String t = sub(raw, FENCE, m -> park(code, stripOneNewline(m.group(1))));
        t = sub(t, INLINE_CODE, m -> park(code, m.group(1)));
        t = markdown(latex(t));
        String[] lines = t.split("\n", -1);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < lines.length; i++) {
            if (i > 0) sb.append('\n');
            sb.append(trim(lines[i]));
        }
        return sub(sb.toString(), PLACEHOLDER, m -> code.get(Integer.parseInt(m.group(1))));
    }

    private static String park(List<String> code, String c) {
        code.add(c);
        return "\u0000" + (code.size() - 1) + "\u0000";
    }

    private static String stripOneNewline(String c) {
        return c.endsWith("\n") ? c.substring(0, c.length() - 1) : c;
    }

    // ---------------------------------------------------------------- pages

    /**
     * Splits text into pages of at most {@code maxLines} lines and {@code maxChars} characters; lines wrap at
     * {@code charsPerLine} (words longer than a line are split by characters). Always returns at least one page
     * (a single empty page for blank text).
     */
    static List<String> pages(String text, int maxChars, int maxLines, int charsPerLine) {
        List<String> pages = new ArrayList<>();
        if (text == null || trim(text).isEmpty()) {
            pages.add("");
            return pages;
        }
        int chars = Math.max(1, maxChars);
        int lineCap = Math.max(1, maxLines);
        List<String> lines = wrap(text, Math.min(Math.max(1, charsPerLine), chars));

        List<String> cur = new ArrayList<>();
        int used = 0;
        for (String line : lines) {
            int add = line.length() + (cur.isEmpty() ? 0 : 1);
            if (cur.size() >= lineCap || used + add > chars) {
                flush(pages, cur);
                used = 0;
                add = line.length();
            }
            used += add;
            cur.add(line);
        }
        flush(pages, cur);
        if (pages.isEmpty()) pages.add("");
        return pages;
    }

    private static void flush(List<String> pages, List<String> cur) {
        String page = String.join("\n", cur);
        if (!trim(page).isEmpty()) pages.add(page);
        cur.clear();
    }

    private static final Pattern WORD_SPLIT = p(S + "+");

    private static List<String> wrap(String text, int width) {
        List<String> out = new ArrayList<>();
        for (String para : text.split("\n", -1)) {
            if (trim(para).isEmpty()) {
                out.add("");
                continue;
            }
            String line = "";
            for (String word : WORD_SPLIT.split(para)) {
                if (word.isEmpty()) continue;
                String cand = line.isEmpty() ? word : line + " " + word;
                if (cand.length() <= width) {
                    line = cand;
                    continue;
                }
                if (!line.isEmpty()) out.add(line);
                // word on its own line; break by characters if too wide
                StringBuilder chunk = new StringBuilder();
                for (int i = 0; i < word.length(); ) {
                    int cp = word.codePointAt(i);
                    int n = Character.charCount(cp);
                    if (chunk.length() > 0 && chunk.length() + n > width) {
                        out.add(chunk.toString());
                        chunk.setLength(0);
                    }
                    chunk.appendCodePoint(cp);
                    i += n;
                }
                line = chunk.toString();
            }
            if (!line.isEmpty()) out.add(line);
        }
        // drop leading/trailing blank lines
        while (!out.isEmpty() && out.get(0).isEmpty()) out.remove(0);
        while (!out.isEmpty() && out.get(out.size() - 1).isEmpty()) out.remove(out.size() - 1);
        return out;
    }
}
