package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Splits the ```g2draw {JSON}``` block off an answer and parses it into a Drawing.
 * Own mini JSON parser (no org.json, so it runs on a plain JVM too). Any problem with the
 * drawing is an IllegalArgumentException with a short Russian message.
 */
final class DrawParser {
    static final int MAX_POINTS = 60, MAX_ITEMS = 300, MAX_PLOTS = 8, MAX_JSON = 20000, MAX_DEPTH = 32, MAX_FN = 200;
    private static final String OPEN = "```g2draw", FENCE = "```";

    private DrawParser() {}

    static final class Split {
        final String text;       // the answer without the block
        final String drawJson;   // the block's body, or null when there is no block
        Split(String text, String drawJson) { this.text = text; this.drawJson = drawJson; }
    }

    /** Cuts out the first ```g2draw … ``` block (an unterminated one runs to the end). Kept for compatibility; see {@link #segments}. */
    static Split split(String answer) {
        if (answer == null) return new Split("", null);
        int a = answer.indexOf(OPEN);
        if (a < 0) return new Split(answer, null);
        int body = a + OPEN.length();
        int b = answer.indexOf(FENCE, body);
        String json = (b < 0 ? answer.substring(body) : answer.substring(body, b)).trim();
        String before = answer.substring(0, a).replaceAll("\\s+$", "");
        String after = b < 0 ? "" : answer.substring(b + FENCE.length()).replaceAll("^\\s+", "");
        return new Split(before.isEmpty() || after.isEmpty() ? before + after : before + "\n" + after, json);
    }

    /** One task of an answer: its solution text and the drawing that follows it (null: text only). */
    static final class Segment {
        final String text;       // the solution text before the block (trimmed; may be empty)
        final String drawJson;   // the block's body, or null for the trailing text-only segment
        Segment(String text, String drawJson) { this.text = text; this.drawJson = drawJson; }
    }

    /**
     * Every ```g2draw … ``` block with the text before it (that task's solution), in order. Text after
     * the last block is a final text-only segment; an answer without blocks is one text-only segment
     * (empty list for a blank answer). An unterminated block runs to the end.
     */
    static List<Segment> segments(String answer) {
        List<Segment> out = new ArrayList<>();
        if (answer == null) return out;
        int pos = 0;
        while (true) {
            int a = answer.indexOf(OPEN, pos);
            if (a < 0) break;
            int body = a + OPEN.length();
            int b = answer.indexOf(FENCE, body);
            String json = (b < 0 ? answer.substring(body) : answer.substring(body, b)).trim();
            out.add(new Segment(answer.substring(pos, a).trim(), json));
            if (b < 0) { pos = answer.length(); break; }
            pos = b + FENCE.length();
        }
        String rest = answer.substring(pos).trim();
        if (!rest.isEmpty()) out.add(new Segment(rest, null));
        return out;
    }

    /** The answer's text without any drawing block (segment texts joined by line breaks). */
    static String textOnly(String answer) {
        StringBuilder sb = new StringBuilder();
        for (Segment s : segments(answer)) {
            if (s.text.isEmpty()) continue;
            if (sb.length() > 0) sb.append('\n');
            sb.append(s.text);
        }
        return sb.toString();
    }

    static IllegalArgumentException bad(String message) { return new IllegalArgumentException(message); }

    @SuppressWarnings("unchecked")
    static Drawing parse(String json) {
        if (json == null || json.trim().isEmpty()) throw bad("Пустой рисунок");
        if (json.length() > MAX_JSON) throw bad("Рисунок слишком большой");
        Object root = new Json(json).document();
        if (!(root instanceof Map)) throw bad("Рисунок — не объект JSON");
        Map<String, Object> m = (Map<String, Object>) root;

        Object pts = m.get("points");
        if (!(pts instanceof Map)) throw bad("В рисунке нет точек");
        Map<String, Object> pm = (Map<String, Object>) pts;
        if (pm.size() > MAX_POINTS) throw bad("Больше " + MAX_POINTS + " точек");

        Object kind = m.get("kind");
        boolean three;
        if (kind == null) {
            Object first = pm.isEmpty() ? null : pm.values().iterator().next();
            three = first instanceof List && ((List<?>) first).size() == 3;
        } else if ("3d".equals(kind)) three = true;
        else if ("2d".equals(kind)) three = false;
        else throw bad("Неизвестный вид рисунка");

        Drawing d = new Drawing(three);
        for (Map.Entry<String, Object> e : pm.entrySet()) {
            double[] c = numbers(e.getValue());
            if (c == null || c.length != (three ? 3 : 2)) throw bad("Неверные координаты точки " + shortName(e.getKey()));
            d.points.put(e.getKey(), c);
        }
        pairs(m.get("segments"), d.segments, d);
        pairs(m.get("dashed"), d.dashed, d);
        pairs(m.get("bold"), d.bold, d);
        for (Object o : list(m.get("polygons"))) {
            Map<String, Object> p = object(o);
            List<Object> names = list(p.get("pts"));
            if (names.size() < 3 || names.size() > MAX_POINTS) throw bad("Неверный многоугольник");
            String[] arr = new String[names.size()];
            for (int i = 0; i < arr.length; i++) arr[i] = name(names.get(i), d);
            d.polygons.add(new Drawing.Poly(arr, Boolean.TRUE.equals(p.get("fill"))));
        }
        for (Object o : list(m.get("circles"))) {
            Map<String, Object> c = object(o);
            double r = number(c.get("r"));
            if (!(r > 0)) throw bad("Неверный радиус окружности");
            d.circles.add(new Drawing.Circle(name(c.get("c"), d), r));
        }
        for (Object o : list(m.get("angles"))) {
            Map<String, Object> a = object(o);
            Object label = a.get("label");
            if (label != null && !(label instanceof String)) throw bad("Неверная подпись угла");
            d.angles.add(new Drawing.Angle(name(a.get("at"), d), name(a.get("from"), d), name(a.get("to"), d), (String) label));
        }
        Object labels = m.get("labels");
        if (labels == null) for (String n : d.points.keySet()) d.labels.put(n, n);
        else {
            if (!(labels instanceof Map)) throw bad("Неверные подписи");
            for (Map.Entry<String, Object> e : ((Map<String, Object>) labels).entrySet()) {
                String n = name(e.getKey(), d);
                if (!(e.getValue() instanceof String)) throw bad("Неверная подпись точки " + shortName(n));
                d.labels.put(n, (String) e.getValue());
            }
        }
        Object axes = m.get("axes");
        if (axes != null) {
            Map<String, Object> ax = object(axes);
            d.axesX = range(ax.get("x"));
            d.axesY = range(ax.get("y"));
            if (d.axesX == null || d.axesY == null) throw bad("Неверные оси");
        }
        List<Object> plots = list(m.get("plots"));
        if (plots.size() > MAX_PLOTS) throw bad("Слишком много графиков");
        for (Object o : plots) {
            Map<String, Object> p = object(o);
            Object src = p.get("fn");
            if (!(src instanceof String)) throw bad("У графика нет формулы");
            double[] x = null;
            if (p.get("x") != null && (x = range(p.get("x"))) == null) throw bad("Неверный интервал графика");
            d.plots.add(new Drawing.Plot(fn((String) src), x));
        }
        Object view = m.get("view");
        if (view != null) {
            Map<String, Object> v = object(view);
            if (v.get("yaw") != null) d.yaw = number(v.get("yaw"));
            if (v.get("pitch") != null) d.pitch = number(v.get("pitch"));
        }
        if (d.points.isEmpty() && d.plots.isEmpty()) throw bad("В рисунке нет точек");
        return d;
    }

    private static String shortName(String n) { return n.length() > 12 ? n.substring(0, 12) : n; }

    private static List<Object> list(Object o) {
        if (o == null) return new ArrayList<>();
        if (!(o instanceof List)) throw bad("Неверный формат рисунка");
        @SuppressWarnings("unchecked") List<Object> l = (List<Object>) o;
        if (l.size() > MAX_ITEMS) throw bad("Слишком много элементов рисунка");
        return l;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> object(Object o) {
        if (!(o instanceof Map)) throw bad("Неверный формат рисунка");
        return (Map<String, Object>) o;
    }

    private static String name(Object o, Drawing d) {
        if (!(o instanceof String)) throw bad("Неверное имя точки");
        if (!d.points.containsKey(o)) throw bad("Неизвестная точка " + shortName((String) o));
        return (String) o;
    }

    private static void pairs(Object o, List<String[]> out, Drawing d) {
        for (Object item : list(o)) {
            List<Object> p = list(item);
            if (p.size() != 2) throw bad("Отрезок — это две точки");
            out.add(new String[]{name(p.get(0), d), name(p.get(1), d)});
        }
    }

    private static double number(Object o) {
        if (!(o instanceof Double) || !Double.isFinite((Double) o)) throw bad("Неверное число в рисунке");
        return (Double) o;
    }

    private static double[] numbers(Object o) {
        if (!(o instanceof List)) return null;
        List<?> l = (List<?>) o;
        if (l.size() > 3) return null;
        double[] r = new double[l.size()];
        for (int i = 0; i < r.length; i++) {
            Object v = l.get(i);
            if (!(v instanceof Double) || !Double.isFinite((Double) v)) return null;
            r[i] = (Double) v;
        }
        return r;
    }

    private static double[] range(Object o) {
        double[] r = numbers(o);
        return r != null && r.length == 2 && r[0] < r[1] ? r : null;
    }

    /** Minimal JSON reader: objects (LinkedHashMap), arrays (ArrayList), strings, Double, Boolean, null. */
    private static final class Json {
        private final String s;
        private int i, depth;

        Json(String s) { this.s = s; }

        Object document() {
            Object v = value();
            ws();
            if (i != s.length()) throw bad("Неверный JSON рисунка");
            return v;
        }

        private IllegalArgumentException err() { return bad("Неверный JSON рисунка"); }

        private void ws() {
            while (i < s.length() && (s.charAt(i) == ' ' || s.charAt(i) == '\n' || s.charAt(i) == '\r' || s.charAt(i) == '\t')) i++;
        }

        private Object value() {
            ws();
            if (i >= s.length()) throw err();
            char c = s.charAt(i);
            if (c == '{') return object();
            if (c == '[') return array();
            if (c == '"') return string();
            if (c == '-' || (c >= '0' && c <= '9')) return number();
            if (s.startsWith("true", i)) { i += 4; return Boolean.TRUE; }
            if (s.startsWith("false", i)) { i += 5; return Boolean.FALSE; }
            if (s.startsWith("null", i)) { i += 4; return null; }
            throw err();
        }

        private Map<String, Object> object() {
            if (++depth > MAX_DEPTH) throw err();
            i++;
            Map<String, Object> m = new LinkedHashMap<>();
            ws();
            if (i < s.length() && s.charAt(i) == '}') { i++; depth--; return m; }
            while (true) {
                ws();
                if (i >= s.length() || s.charAt(i) != '"') throw err();
                String key = string();
                ws();
                if (i >= s.length() || s.charAt(i) != ':') throw err();
                i++;
                m.put(key, value());
                ws();
                if (i >= s.length()) throw err();
                char c = s.charAt(i++);
                if (c == '}') break;
                if (c != ',') throw err();
            }
            depth--;
            return m;
        }

        private List<Object> array() {
            if (++depth > MAX_DEPTH) throw err();
            i++;
            List<Object> l = new ArrayList<>();
            ws();
            if (i < s.length() && s.charAt(i) == ']') { i++; depth--; return l; }
            while (true) {
                l.add(value());
                ws();
                if (i >= s.length()) throw err();
                char c = s.charAt(i++);
                if (c == ']') break;
                if (c != ',') throw err();
            }
            depth--;
            return l;
        }

        private String string() {
            i++;
            StringBuilder b = new StringBuilder();
            while (true) {
                if (i >= s.length()) throw err();
                char c = s.charAt(i++);
                if (c == '"') return b.toString();
                if (c < 0x20) throw err();
                if (c != '\\') { b.append(c); continue; }
                if (i >= s.length()) throw err();
                char e = s.charAt(i++);
                switch (e) {
                    case '"': case '\\': case '/': b.append(e); break;
                    case 'b': b.append('\b'); break;
                    case 'f': b.append('\f'); break;
                    case 'n': b.append('\n'); break;
                    case 'r': b.append('\r'); break;
                    case 't': b.append('\t'); break;
                    case 'u':
                        if (i + 4 > s.length()) throw err();
                        int cp = 0;
                        for (int k = 0; k < 4; k++) {
                            int h = Character.digit(s.charAt(i++), 16);
                            if (h < 0) throw err();
                            cp = cp * 16 + h;
                        }
                        b.append((char) cp);
                        break;
                    default: throw err();
                }
            }
        }

        private Double number() {
            int start = i;
            if (s.charAt(i) == '-') i++;
            if (digits() == 0) throw err();
            if (i < s.length() && s.charAt(i) == '.') { i++; if (digits() == 0) throw err(); }
            if (i < s.length() && (s.charAt(i) == 'e' || s.charAt(i) == 'E')) {
                i++;
                if (i < s.length() && (s.charAt(i) == '+' || s.charAt(i) == '-')) i++;
                if (digits() == 0) throw err();
            }
            return Double.parseDouble(s.substring(start, i));
        }

        private int digits() {
            int start = i;
            while (i < s.length() && s.charAt(i) >= '0' && s.charAt(i) <= '9') i++;
            return i - start;
        }
    }

    /** y = f(x) for plots.fn; may return NaN or infinity (the renderer skips such points). */
    interface Fn { double at(double x); }

    /** Compiles a formula: numbers, x, + - * / ^, unary minus, ( ), sin cos tan sqrt abs, pi, e; "2x" means 2*x. */
    static Fn fn(String src) {
        if (src == null || src.trim().isEmpty() || src.length() > MAX_FN) throw bad("Неверная формула графика");
        return new Expr(src).parse();
    }

    private static final class Expr {
        private final String s;
        private int i, depth;

        Expr(String s) { this.s = s; }

        private IllegalArgumentException err() { return bad("Неверная формула графика"); }

        Fn parse() {
            Fn f = sum();
            ws();
            if (i != s.length()) throw err();
            return f;
        }

        private void ws() { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; }

        private boolean eat(char c) {
            ws();
            if (i < s.length() && s.charAt(i) == c) { i++; return true; }
            return false;
        }

        private Fn sum() {
            Fn a = product();
            while (true) {
                if (eat('+')) { Fn l = a, r = product(); a = x -> l.at(x) + r.at(x); }
                else if (eat('-') || eat('−')) { Fn l = a, r = product(); a = x -> l.at(x) - r.at(x); }
                else return a;
            }
        }

        private Fn product() {
            Fn a = unary();
            while (true) {
                if (eat('*') || eat('×') || eat('·')) { Fn l = a, r = unary(); a = x -> l.at(x) * r.at(x); }
                else if (eat('/') || eat('÷')) { Fn l = a, r = unary(); a = x -> l.at(x) / r.at(x); }
                else if (startsFactor()) { Fn l = a, r = power(); a = x -> l.at(x) * r.at(x); }
                else return a;
            }
        }

        private boolean startsFactor() {
            ws();
            if (i >= s.length()) return false;
            char c = s.charAt(i);
            return Character.isLetterOrDigit(c) || c == '(' || c == '.' || c == 'π';
        }

        private Fn unary() {
            if (++depth > 60) throw err();
            Fn r;
            if (eat('-') || eat('−')) { Fn u = unary(); r = x -> -u.at(x); }
            else if (eat('+')) r = unary();
            else r = power();
            depth--;
            return r;
        }

        private Fn power() {
            Fn b = primary();
            if (eat('^')) { Fn e = unary(); return x -> Math.pow(b.at(x), e.at(x)); }
            return b;
        }

        private Fn primary() {
            ws();
            if (i >= s.length()) throw err();
            char c = s.charAt(i);
            if (Character.isDigit(c) || c == '.') {
                int start = i;
                while (i < s.length() && (Character.isDigit(s.charAt(i)) || s.charAt(i) == '.')) i++;
                double v;
                try { v = Double.parseDouble(s.substring(start, i)); } catch (NumberFormatException e) { throw err(); }
                return x -> v;
            }
            if (c == '(') {
                i++;
                if (++depth > 60) throw err();
                Fn f = sum();
                depth--;
                if (!eat(')')) throw err();
                return f;
            }
            if (c == 'π') { i++; return x -> Math.PI; }
            if (!Character.isLetter(c)) throw err();
            int start = i;
            while (i < s.length() && Character.isLetter(s.charAt(i))) i++;
            String id = s.substring(start, i);
            switch (id) {
                case "x": return x -> x;
                case "pi": return x -> Math.PI;
                case "e": return x -> Math.E;
                case "sin": { Fn a = arg(); return x -> Math.sin(a.at(x)); }
                case "cos": { Fn a = arg(); return x -> Math.cos(a.at(x)); }
                case "tan": case "tg": { Fn a = arg(); return x -> Math.tan(a.at(x)); }
                case "sqrt": { Fn a = arg(); return x -> Math.sqrt(a.at(x)); }
                case "abs": { Fn a = arg(); return x -> Math.abs(a.at(x)); }
                default:
                    if (id.charAt(0) == 'x') { i = start + 1; return x -> x; }   // "xx" = x*x via implicit product
                    throw bad("Неизвестное в формуле: " + (id.length() > 10 ? id.substring(0, 10) : id));
            }
        }

        private Fn arg() {
            if (!eat('(')) throw err();
            if (++depth > 60) throw err();
            Fn f = sum();
            depth--;
            if (!eat(')')) throw err();
            return f;
        }
    }
}
