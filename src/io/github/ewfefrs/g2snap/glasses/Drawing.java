package io.github.ewfefrs.g2snap.glasses;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** A parsed, validated g2draw picture (see DrawParser): every referenced name exists, every number is finite. */
final class Drawing {
    static final class Poly {
        final String[] pts; final boolean fill;
        Poly(String[] pts, boolean fill) { this.pts = pts; this.fill = fill; }
    }

    static final class Circle {
        final String c; final double r;
        Circle(String c, double r) { this.c = c; this.r = r; }
    }

    static final class Angle {
        final String at, from, to, label;   // label may be null
        Angle(String at, String from, String to, String label) { this.at = at; this.from = from; this.to = to; this.label = label; }
    }

    static final class Plot {
        final DrawParser.Fn fn; final double[] x;   // x: [from, to] or null (whole axes range)
        Plot(DrawParser.Fn fn, double[] x) { this.fn = fn; this.x = x; }
    }

    final boolean threeD;
    final Map<String, double[]> points = new LinkedHashMap<>();
    final List<String[]> segments = new ArrayList<>(), dashed = new ArrayList<>(), bold = new ArrayList<>();
    final List<Poly> polygons = new ArrayList<>();
    final List<Circle> circles = new ArrayList<>();
    final List<Angle> angles = new ArrayList<>();
    final Map<String, String> labels = new LinkedHashMap<>();
    final List<Plot> plots = new ArrayList<>();
    double[] axesX, axesY;                  // both set or both null
    double yaw = 30, pitch = 20;            // degrees, 3d only

    Drawing(boolean threeD) { this.threeD = threeD; }
}
