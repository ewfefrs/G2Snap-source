package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Rasterizes a Drawing to 576x288 brightness values 0..15 (0 = off, 15 = brightest) and cuts the
 * result into the 4 BMP tiles (TL, TR, BL, BR) that GlassesLink.show() sends.
 * 3d points are projected by view yaw/pitch (z up); the picture is scaled uniformly to the
 * screen with 16 px margins (2d: to the axes box when axes are given).
 */
final class DrawRaster {
    static final int W = 576, H = 288, MARGIN = 16, TW = 288, TH = 144;
    static final int LINE = 15, FILL = 8, AXIS = 7, TEXT = 15, AXIS_TEXT = 10;
    static final int DASH_ON = 6, DASH_OFF = 4, HATCH = 6, ARC = 14, SCALE = 2, MAX_LABEL = 12;
    /** PICTURE hint (live test 27.11.2026: nobody guessed a tap opens the solution), bottom-right corner. */
    static final String HINT = "тап — решение";
    static final int HINT_BAND = 14, HINT_LEVEL = 10, HINT_SCALE = 2, HINT_RIGHT = 6;

    private DrawRaster() {}

    /** Data -> screen mapping: screen = (ox + u*s, oy - v*s), (u, v) = projected point. */
    static final class Frame {
        final boolean threeD;
        private final double cy, sy, cp, sp;
        double s = 1, ox, oy;

        Frame(Drawing d) {
            threeD = d.threeD;
            double yaw = Math.toRadians(d.yaw), pitch = Math.toRadians(d.pitch);
            cy = Math.cos(yaw); sy = Math.sin(yaw); cp = Math.cos(pitch); sp = Math.sin(pitch);
        }

        /** Projection to the picture plane: yaw turns around the vertical z axis, pitch tilts towards the viewer. */
        double[] uv(double[] p) {
            if (!threeD) return new double[]{p[0], p[1]};
            double u = p[0] * cy + p[1] * sy, depth = -p[0] * sy + p[1] * cy;
            return new double[]{u, p[2] * cp + depth * sp};
        }

        double[] map(double[] p) {
            double[] q = uv(p);
            return new double[]{ox + q[0] * s, oy - q[1] * s};
        }
    }

    static Frame frame(Drawing d) { return frame(d, H); }

    /** The figure fitted into the top {@code h} rows (H, or H - HINT_BAND with the hint). */
    static Frame frame(Drawing d, int h) {
        Frame f = new Frame(d);
        double[] box = {Double.POSITIVE_INFINITY, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY, Double.NEGATIVE_INFINITY};
        if (!d.threeD && d.axesX != null) {
            include(box, d.axesX[0], d.axesY[0]);
            include(box, d.axesX[1], d.axesY[1]);
        } else {
            for (double[] p : d.points.values()) { double[] q = f.uv(p); include(box, q[0], q[1]); }
            for (Drawing.Circle c : d.circles) {
                double[] o = d.points.get(c.c);
                for (double[] q : circle(d, f, o, c.r, 36)) include(box, q[0], q[1]);
            }
            if (!d.threeD) for (Drawing.Plot p : d.plots) {
                double[] xr = p.x != null ? p.x : new double[]{-5, 5};
                double[] ys = new double[201];
                int n = 0;
                for (int k = 0; k <= 200; k++) {
                    double y = p.fn.at(xr[0] + (xr[1] - xr[0]) * k / 200);
                    if (Double.isFinite(y)) ys[n++] = y;
                }
                include(box, xr[0], 0);
                include(box, xr[1], 0);
                if (n > 0) {   // robust y range: 1/x must not squash the picture into a line
                    Arrays.sort(ys, 0, n);
                    include(box, xr[0], ys[(int) ((n - 1) * 0.05)]);
                    include(box, xr[1], ys[(int) ((n - 1) * 0.95)]);
                }
            }
        }
        if (box[0] > box[2]) { box[0] = box[1] = -1; box[2] = box[3] = 1; }
        if (box[2] - box[0] < 1e-9) { box[0] -= 0.5; box[2] += 0.5; }
        if (box[3] - box[1] < 1e-9) { box[1] -= 0.5; box[3] += 0.5; }
        f.s = Math.min((W - 2 * MARGIN) / (box[2] - box[0]), (h - 2 * MARGIN) / (box[3] - box[1]));
        f.ox = W / 2.0 - f.s * (box[0] + box[2]) / 2;
        f.oy = h / 2.0 + f.s * (box[1] + box[3]) / 2;
        return f;
    }

    private static void include(double[] box, double u, double v) {
        box[0] = Math.min(box[0], u); box[1] = Math.min(box[1], v);
        box[2] = Math.max(box[2], u); box[3] = Math.max(box[3], v);
    }

    /** Circle points in the projection plane: 2d around o, 3d horizontal (z = const) around o. */
    private static List<double[]> circle(Drawing d, Frame f, double[] o, double r, int n) {
        List<double[]> out = new ArrayList<>();
        for (int k = 0; k <= n; k++) {
            double t = 2 * Math.PI * k / n;
            out.add(f.uv(d.threeD ? new double[]{o[0] + r * Math.cos(t), o[1] + r * Math.sin(t), o[2]}
                                  : new double[]{o[0] + r * Math.cos(t), o[1] + r * Math.sin(t)}));
        }
        return out;
    }

    static Map<String, double[]> project(Drawing d) { return project(d, frame(d)); }

    private static Map<String, double[]> project(Drawing d, Frame f) {
        Map<String, double[]> out = new LinkedHashMap<>();
        for (Map.Entry<String, double[]> e : d.points.entrySet()) out.put(e.getKey(), f.map(e.getValue()));
        return out;
    }

    /** 576*288 brightness values 0..15, row-major from the top-left. */
    static int[] render(Drawing d) { return render(d, false); }

    /**
     * With {@code hint} the bottom HINT_BAND rows are reserved: the figure and its labels stay above
     * them and «тап — решение» is drawn in the bottom-right corner (brightness HINT_LEVEL).
     */
    static int[] render(Drawing d, boolean hint) { return render(d, hint ? HINT : null); }

    /**
     * With a non-empty {@code hint} the bottom HINT_BAND rows are reserved and the hint (e.g. «тап — решение»,
     * «2/3  тап — решение») is drawn right-aligned in that band; null or empty: the figure uses all rows.
     */
    static int[] render(Drawing d, String hint) {
        boolean band = hint != null && !hint.isEmpty();
        int h = band ? H - HINT_BAND : H;
        Frame f = frame(d, h);
        int[] px = new int[W * H];
        Map<String, double[]> sc = project(d, f);
        if (!d.threeD && d.axesX != null) axes(px, d, f);
        for (Drawing.Poly p : d.polygons) if (p.fill) hatch(px, screen(sc, p.pts));
        if (!d.threeD) for (Drawing.Plot p : d.plots) plot(px, d, f, p);
        for (String[] s : d.segments) line(px, sc.get(s[0]), sc.get(s[1]), LINE, 1, false);
        for (String[] s : d.bold) line(px, sc.get(s[0]), sc.get(s[1]), LINE, 2, false);
        for (String[] s : d.dashed) line(px, sc.get(s[0]), sc.get(s[1]), LINE, 1, true);
        for (Drawing.Poly p : d.polygons)
            for (int i = 0; i < p.pts.length; i++) {
                String a = p.pts[i], b = p.pts[(i + 1) % p.pts.length];
                if (!isDashed(d, a, b)) line(px, sc.get(a), sc.get(b), LINE, 1, false);
            }
        for (Drawing.Circle c : d.circles) {
            double[] o = d.points.get(c.c);
            double rpx = c.r * f.s;
            int n = (int) Math.max(24, Math.min(720, Math.ceil(2 * Math.PI * rpx / 3)));
            List<double[]> pts = circle(d, f, o, c.r, n);
            for (int k = 1; k < pts.size(); k++) {
                double[] a = pts.get(k - 1), b = pts.get(k);
                line(px, f.ox + a[0] * f.s, f.oy - a[1] * f.s, f.ox + b[0] * f.s, f.oy - b[1] * f.s, LINE, 1, false);
            }
        }
        for (Drawing.Angle a : d.angles) angle(px, sc.get(a.at), sc.get(a.from), sc.get(a.to), a.label, h);
        labels(px, d, sc, h);
        if (band) {
            java.util.Arrays.fill(px, h * W, W * H, 0);   // nothing of the figure inside the band
            int tw = Font5x7.width(hint, HINT_SCALE);
            Font5x7.draw(px, W, H, hint, Math.max(0, W - HINT_RIGHT - tw), h, HINT_SCALE, HINT_LEVEL);
        }
        return px;
    }

    /** The 4 tiles TL, TR, BL, BR as 4-bit BMPs (288x144). */
    static byte[][] tiles(int[] px) {
        if (px == null || px.length != W * H) throw new IllegalArgumentException("Нужно 576×288 точек");
        byte[][] t = new byte[4][];
        for (int k = 0; k < 4; k++) t[k] = Bmp4.encode(px, W, (k % 2) * TW, (k / 2) * TH, TW, TH);
        return t;
    }

    private static boolean isDashed(Drawing d, String a, String b) {
        for (String[] s : d.dashed) if (s[0].equals(a) && s[1].equals(b) || s[0].equals(b) && s[1].equals(a)) return true;
        return false;
    }

    private static double[][] screen(Map<String, double[]> sc, String[] names) {
        double[][] out = new double[names.length][];
        for (int i = 0; i < names.length; i++) out[i] = sc.get(names[i]);
        return out;
    }

    private static void set(int[] px, int x, int y, int v) {
        if (x >= 0 && y >= 0 && x < W && y < H && px[y * W + x] < v) px[y * W + x] = v;
    }

    private static void line(int[] px, double[] a, double[] b, int v, int width, boolean dash) {
        line(px, a[0], a[1], b[0], b[1], v, width, dash);
    }

    /** Clipped line; dashes are measured from the start point (6 on, 4 off); width 2 adds a parallel pixel. */
    private static void line(int[] px, double x0, double y0, double x1, double y1, int v, int width, boolean dash) {
        double dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy);
        if (!Double.isFinite(len) || !Double.isFinite(x0) || !Double.isFinite(y0)) return;
        double t0 = 0, t1 = 1;   // Liang-Barsky against the screen plus 2 px
        double[] p = {-dx, dx, -dy, dy}, q = {x0 + 2, W + 1 - x0, y0 + 2, H + 1 - y0};
        for (int k = 0; k < 4; k++) {
            if (p[k] == 0) { if (q[k] < 0) return; continue; }
            double r = q[k] / p[k];
            if (p[k] < 0) { if (r > t1) return; if (r > t0) t0 = r; }
            else { if (r < t0) return; if (r < t1) t1 = r; }
        }
        double sx = x0 + dx * t0, sy = y0 + dy * t0, ex = x0 + dx * t1, ey = y0 + dy * t1;
        int n = (int) Math.ceil(Math.max(Math.abs(ex - sx), Math.abs(ey - sy)));
        boolean flat = Math.abs(dx) >= Math.abs(dy);
        for (int k = 0; k <= n; k++) {
            double t = n == 0 ? 0 : (double) k / n;
            if (dash && len * (t0 + (t1 - t0) * t) % (DASH_ON + DASH_OFF) >= DASH_ON) continue;
            int x = (int) Math.round(sx + (ex - sx) * t), y = (int) Math.round(sy + (ey - sy) * t);
            set(px, x, y, v);
            if (width > 1) { if (flat) set(px, x, y + 1, v); else set(px, x + 1, y, v); }
        }
    }

    /** 45-degree hatching (lines x + y = 6k) inside the polygon, brightness 8. */
    private static void hatch(int[] px, double[][] poly) {
        double minX = W, minY = H, maxX = -1, maxY = -1;
        for (double[] p : poly) {
            minX = Math.min(minX, p[0]); maxX = Math.max(maxX, p[0]);
            minY = Math.min(minY, p[1]); maxY = Math.max(maxY, p[1]);
        }
        int x0 = Math.max(0, (int) Math.floor(minX)), x1 = Math.min(W - 1, (int) Math.ceil(maxX));
        int y0 = Math.max(0, (int) Math.floor(minY)), y1 = Math.min(H - 1, (int) Math.ceil(maxY));
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
                if ((x + y) % HATCH == 0 && inside(poly, x, y)) set(px, x, y, FILL);
    }

    private static boolean inside(double[][] poly, double x, double y) {
        boolean in = false;
        for (int i = 0, j = poly.length - 1; i < poly.length; j = i++) {
            double[] a = poly[i], b = poly[j];
            if ((a[1] > y) != (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) in = !in;
        }
        return in;
    }

    /** y = fn(x) sampled every screen column; non-finite or far-off points and jumps > H break the line. */
    private static void plot(int[] px, Drawing d, Frame f, Drawing.Plot p) {
        double[] xr = p.x != null ? p.x : d.axesX != null ? d.axesX : new double[]{-5, 5};
        int c0 = Math.max(0, (int) Math.ceil(f.ox + xr[0] * f.s - 1e-9));
        int c1 = Math.min(W - 1, (int) Math.floor(f.ox + xr[1] * f.s + 1e-9));
        boolean prev = false;
        double prevY = 0;
        for (int c = c0; c <= c1; c++) {
            double y = f.oy - p.fn.at((c - f.ox) / f.s) * f.s;
            boolean ok = Double.isFinite(y) && y > -3 * H && y < 4 * H;
            if (ok && prev && Math.abs(y - prevY) <= H) line(px, c - 1, prevY, c, y, LINE, 1, false);
            else if (ok) set(px, c, (int) Math.round(y), LINE);
            prev = ok;
            prevY = y;
        }
    }

    private static void axes(int[] px, Drawing d, Frame f) {
        double ax0 = d.axesX[0], ax1 = d.axesX[1], ay0 = d.axesY[0], ay1 = d.axesY[1];
        double y0 = Math.max(ay0, Math.min(ay1, 0)), x0 = Math.max(ax0, Math.min(ax1, 0));
        double[] l = f.map(new double[]{ax0, y0}), r = f.map(new double[]{ax1, y0});
        double[] b = f.map(new double[]{x0, ay0}), t = f.map(new double[]{x0, ay1});
        line(px, l, r, AXIS, 1, false);
        line(px, r[0], r[1], r[0] - 6, r[1] - 3, AXIS, 1, false);
        line(px, r[0], r[1], r[0] - 6, r[1] + 3, AXIS, 1, false);
        line(px, b, t, AXIS, 1, false);
        line(px, t[0], t[1], t[0] - 3, t[1] + 6, AXIS, 1, false);
        line(px, t[0], t[1], t[0] + 3, t[1] + 6, AXIS, 1, false);
        Font5x7.draw(px, W, H, "x", (int) r[0] - 10, (int) r[1] - 18, SCALE, AXIS_TEXT);
        Font5x7.draw(px, W, H, "y", (int) t[0] + 6, (int) t[1] - 4, SCALE, AXIS_TEXT);

        double step = niceStep(ax1 - ax0);
        for (double v = Math.ceil(ax0 / step) * step; v < ax1 - step * 1e-6; v += step) {
            if (Math.abs(v - x0) < step * 1e-6) continue;
            double[] p = f.map(new double[]{v, y0});
            line(px, p[0], p[1] - 3, p[0], p[1] + 3, AXIS, 1, false);
            if (step * f.s >= 18) {
                String s = num(v);
                Font5x7.draw(px, W, H, s, (int) Math.round(p[0]) - Font5x7.width(s, 1) / 2, (int) Math.round(p[1]) + 5, 1, AXIS_TEXT);
            }
        }
        step = niceStep(ay1 - ay0);
        for (double v = Math.ceil(ay0 / step) * step; v < ay1 - step * 1e-6; v += step) {
            if (Math.abs(v - y0) < step * 1e-6) continue;
            double[] p = f.map(new double[]{x0, v});
            line(px, p[0] - 3, p[1], p[0] + 3, p[1], AXIS, 1, false);
            if (step * f.s >= 12) {
                String s = num(v);
                Font5x7.draw(px, W, H, s, (int) Math.round(p[0]) - 5 - Font5x7.width(s, 1), (int) Math.round(p[1]) - 3, 1, AXIS_TEXT);
            }
        }
    }

    private static double niceStep(double range) {
        double raw = range / 6, mag = Math.pow(10, Math.floor(Math.log10(raw)));
        for (double m : new double[]{1, 2, 5, 10}) if (m * mag >= raw) return m * mag;
        return 10 * mag;
    }

    private static String num(double v) {
        double r = Math.round(v * 100) / 100.0;
        if (r == Math.rint(r)) return Long.toString((long) r);
        String s = Double.toString(r);
        return s.length() > 6 ? s.substring(0, 6) : s;
    }

    /** Arc of radius 14 from the 'from' ray to the 'to' ray (the smaller angle) and the label beyond it; 90° gets a square. */
    private static void angle(int[] px, double[] c, double[] from, double[] to, String label, int h) {
        double a1 = Math.atan2(from[1] - c[1], from[0] - c[0]), a2 = Math.atan2(to[1] - c[1], to[0] - c[0]);
        double sweep = a2 - a1;
        while (sweep > Math.PI) sweep -= 2 * Math.PI;
        while (sweep <= -Math.PI) sweep += 2 * Math.PI;
        double mid = a1 + sweep / 2;
        if (label != null && label.trim().equals("90°")) {
            double k = ARC * 0.7;
            double[] p = {c[0] + k * Math.cos(a1), c[1] + k * Math.sin(a1)}, q = {c[0] + k * Math.cos(a2), c[1] + k * Math.sin(a2)};
            double[] m = {p[0] + q[0] - c[0], p[1] + q[1] - c[1]};
            line(px, p, m, LINE, 1, false);
            line(px, q, m, LINE, 1, false);
            return;
        }
        int n = Math.max(2, (int) Math.ceil(Math.abs(sweep) * ARC / 2));
        for (int k = 1; k <= n; k++) {
            double t0 = a1 + sweep * (k - 1) / n, t1 = a1 + sweep * k / n;
            line(px, c[0] + ARC * Math.cos(t0), c[1] + ARC * Math.sin(t0), c[0] + ARC * Math.cos(t1), c[1] + ARC * Math.sin(t1), LINE, 1, false);
        }
        if (label == null || label.isEmpty()) return;
        String s = clip(label);
        int tw = Font5x7.width(s, SCALE), th = Font5x7.GH * SCALE;
        double r = ARC + 6 + 0.5 * Math.hypot(tw, th);
        text(px, s, c[0] + r * Math.cos(mid), c[1] + r * Math.sin(mid), h);
    }

    /** Point labels pushed away from the picture's centre, plus a small dot at each labelled point. */
    private static void labels(int[] px, Drawing d, Map<String, double[]> sc, int h) {
        double cx = 0, cy = 0;
        for (double[] p : sc.values()) { cx += p[0]; cy += p[1]; }
        if (!sc.isEmpty()) { cx /= sc.size(); cy /= sc.size(); }
        for (Map.Entry<String, String> e : d.labels.entrySet()) {
            double[] p = sc.get(e.getKey());
            int x = (int) Math.round(p[0]), y = (int) Math.round(p[1]);
            set(px, x, y, LINE); set(px, x - 1, y, LINE); set(px, x + 1, y, LINE); set(px, x, y - 1, LINE); set(px, x, y + 1, LINE);
            String s = clip(e.getValue());
            if (s.isEmpty()) continue;
            double dx = p[0] - cx, dy = p[1] - cy, len = Math.hypot(dx, dy);
            if (len < 1) { dx = 1; dy = -1; len = Math.sqrt(2); }
            int tw = Font5x7.width(s, SCALE), th = Font5x7.GH * SCALE;
            double r = 4 + 0.5 * Math.hypot(tw, th);
            text(px, s, p[0] + r * dx / len, p[1] + r * dy / len, h);
        }
    }

    private static String clip(String s) {
        s = s.trim();
        return s.codePointCount(0, s.length()) > MAX_LABEL ? s.substring(0, s.offsetByCodePoints(0, MAX_LABEL)) : s;
    }

    /** Text centred at (x, y), kept fully on screen above row h. */
    private static void text(int[] px, String s, double x, double y, int h) {
        int tw = Font5x7.width(s, SCALE), th = Font5x7.GH * SCALE;
        int left = (int) Math.round(x - tw / 2.0), top = (int) Math.round(y - th / 2.0);
        left = Math.max(0, Math.min(W - tw, left));
        top = Math.max(0, Math.min(h - th, top));
        Font5x7.draw(px, W, H, s, left, top, SCALE, TEXT);
    }
}
