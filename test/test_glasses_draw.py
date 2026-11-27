"""g2draw: answer split, mini-JSON parsing with limits, 576x288 16-grey rendering, 4 BMP tiles.

Java sources are compiled on the desktop JVM. The tile header is compared with a real tile of
«Сечения» (skipped when that folder is absent). Preview PNGs for reviewers go to build/draw-samples/.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('Drawing.java', 'DrawParser.java', 'DrawRaster.java', 'Font5x7.java', 'Bmp4.java')]
SECHENIA_TILE = Path('D:/EvenStudy-Pause-2026-10-18/figures-android/assets/figs/v1/p1/q/t0.bmp')
SAMPLES = ROOT / 'build/draw-samples'
PKG = 'io.github.ewfefrs.g2snap.glasses'

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.io.*;
import java.nio.file.*;
import java.util.*;
public class DrawDriver {
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    static String q(String s) { return s.replace('\'', '"'); }
    static Drawing P(String s) { return DrawParser.parse(q(s)); }
    static String err(String s) {
        try { DrawParser.parse(s == null ? null : q(s)); return null; }
        catch (IllegalArgumentException e) { return e.getMessage(); }
        catch (Throwable e) { return "WRONG " + e; }
    }
    static boolean ru(String m) {
        if (m == null || m.startsWith("WRONG") || m.length() > 80) return false;
        for (char c : m.toCharArray()) if (c >= '\u0400' && c <= '\u04ff') return true;
        return false;
    }
    static int at(int[] px, int x, int y) { return x < 0 || y < 0 || x >= 576 || y >= 288 ? 0 : px[y * 576 + x]; }
    static int near(int[] px, double x, double y) {
        int m = 0, cx = (int) Math.round(x), cy = (int) Math.round(y);
        for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++) m = Math.max(m, at(px, cx + dx, cy + dy));
        return m;
    }
    static final String CUBE = "{'kind':'3d','points':{'A':[0,0,0],'B':[1,0,0],'C':[1,1,0],'D':[0,1,0],"
        + "'A1':[0,0,1],'B1':[1,0,1],'C1':[1,1,1],'D1':[0,1,1]},"
        + "'segments':[['A','B'],['B','C'],['A','A1'],['B','B1'],['C','C1'],['A1','B1'],['B1','C1'],['C1','D1'],['D1','A1']],"
        + "'dashed':[['A','D'],['D','C'],['D','D1']]";
    static final String CUBE_SECTION = CUBE + ",'polygons':[{'pts':['A1','C1','B'],'fill':true}]}";
    static final String TRIANGLE = "{'kind':'2d','points':{'A':[0,0],'B':[6,0],'C':[2,3.4641]},"
        + "'segments':[['A','B'],['B','C'],['C','A']],'angles':[{'at':'A','from':'B','to':'C','label':'60\u00b0'}]}";
    static final String PARABOLA = "{'kind':'2d','points':{'V':[1,-1]},'labels':{'V':'V'},"
        + "'axes':{'x':[-2,4],'y':[-2,4]},'plots':[{'fn':'x^2-2*x','x':[-1,3]}]}";

    static int[] runs(int[] px, int y, int x0, int x1, boolean lit) {   // [count, maxLen] of lit/unlit runs
        int count = 0, max = 0, len = 0;
        for (int x = x0; x <= x1; x++) {
            boolean l = at(px, x, y) > 0;
            if (l == lit) { if (len == 0) count++; len++; max = Math.max(max, len); } else len = 0;
        }
        return new int[]{count, max};
    }
    static int column(int[] px, int x, int y, int val) {
        int n = 0;
        for (int dy = -4; dy <= 4; dy++) if (at(px, x, y + dy) == val) n++;
        return n;
    }

    public static void main(String[] a) throws Exception {
        if (a.length > 0 && a[0].equals("tiles")) { writeTiles(a[1]); return; }
        if (a.length > 0 && a[0].equals("png")) { writePngs(a[1]); return; }

        // split
        DrawParser.Split s = DrawParser.split("\u0420\u0435\u0448\u0435\u043d\u0438\u0435\n```g2draw\n{\"a\":1}\n```\n\u041e\u0442\u0432\u0435\u0442: 5");
        check("split_middle", "{\"a\":1}".equals(s.drawJson) && s.text.equals("\u0420\u0435\u0448\u0435\u043d\u0438\u0435\n\u041e\u0442\u0432\u0435\u0442: 5"));
        s = DrawParser.split("just text");
        check("split_none", s.drawJson == null && s.text.equals("just text"));
        s = DrawParser.split(null);
        check("split_null", s.drawJson == null && s.text.isEmpty());
        s = DrawParser.split("a\n```g2draw\n{\"x\"");
        check("split_unterminated", "{\"x\"".equals(s.drawJson) && s.text.equals("a"));
        s = DrawParser.split("```g2draw {} ``` b ```g2draw {\"k\":2} ```");
        check("split_first_only", "{}".equals(s.drawJson) && s.text.startsWith("b ```g2draw"));

        // segments: one per block (the text before it), then the trailing text
        java.util.List<DrawParser.Segment> sg = DrawParser.segments("t1\n```g2draw\n{\"a\":1}\n```\nt2\n```g2draw\n{\"b\":2}\n```\ntail");
        check("segments_two_blocks", sg.size() == 3 && sg.get(0).text.equals("t1") && "{\"a\":1}".equals(sg.get(0).drawJson)
            && sg.get(1).text.equals("t2") && "{\"b\":2}".equals(sg.get(1).drawJson) && sg.get(2).text.equals("tail") && sg.get(2).drawJson == null);
        sg = DrawParser.segments("just text");
        check("segments_none", sg.size() == 1 && sg.get(0).text.equals("just text") && sg.get(0).drawJson == null);
        check("segments_blank", DrawParser.segments(null).isEmpty() && DrawParser.segments("  ").isEmpty());
        sg = DrawParser.segments("```g2draw {} ``` b ```g2draw {\"k\":2} ```");
        check("segments_no_tail", sg.size() == 2 && sg.get(0).text.isEmpty() && "{}".equals(sg.get(0).drawJson)
            && sg.get(1).text.equals("b") && "{\"k\":2}".equals(sg.get(1).drawJson));
        sg = DrawParser.segments("a\n```g2draw\n{\"x\"");
        check("segments_unterminated", sg.size() == 1 && sg.get(0).text.equals("a") && "{\"x\"".equals(sg.get(0).drawJson));
        check("text_only", DrawParser.textOnly("t1\n```g2draw\n{}\n```\nt2\n```g2draw\n{}\n```\ntail").equals("t1\nt2\ntail"));

        // errors (Review Focus 3): IllegalArgumentException with a short Russian message
        check("err_broken_json", ru(err("{")));
        check("err_empty", ru(err("")) && ru(err(null)));
        check("err_not_object", ru(err("[1,2]")));
        check("err_trailing", ru(err("{'points':{'A':[0,0]}} x")));
        check("err_missing_points", ru(err("{'kind':'2d','segments':[]}")));
        check("err_empty_points", ru(err("{'kind':'2d','points':{}}")));
        StringBuilder many = new StringBuilder("{'points':{");
        for (int i = 0; i < 61; i++) many.append(i == 0 ? "" : ",").append("'P").append(i).append("':[").append(i).append(",0]");
        check("err_61_points", ru(err(many + "}}")));
        StringBuilder sixty = new StringBuilder("{'points':{");
        for (int i = 0; i < 60; i++) sixty.append(i == 0 ? "" : ",").append("'P").append(i).append("':[").append(i).append(",1]");
        check("ok_60_points", err(sixty + "}}") == null);
        String unk = err("{'points':{'A':[0,0],'B':[1,0]},'segments':[['A','Z']]}");
        check("err_unknown_point", ru(unk) && unk.contains("Z"));
        check("err_unknown_in_polygon", ru(err("{'points':{'A':[0,0]},'polygons':[{'pts':['A','Q','R'],'fill':true}]}")));
        check("err_unknown_in_angle", ru(err("{'points':{'A':[0,0],'B':[1,0]},'angles':[{'at':'A','from':'B','to':'X'}]}")));
        check("err_unknown_label", ru(err("{'points':{'A':[0,0]},'labels':{'W':'W'}}")));
        check("err_infinite_coord", ru(err("{'points':{'A':[1e999,0]}}")));
        check("err_nan_literal", ru(err("{'points':{'A':[NaN,0]}}")));
        check("err_string_coord", ru(err("{'points':{'A':['1',0]}}")));
        check("err_3d_arity", ru(err("{'kind':'3d','points':{'A':[1,2]}}")));
        check("err_bad_kind", ru(err("{'kind':'4d','points':{'A':[1,2]}}")));
        check("err_bad_fn", ru(err("{'points':{},'plots':[{'fn':'x+'}]}")));
        check("err_unknown_fn", ru(err("{'points':{},'plots':[{'fn':'foo(x)'}]}")));
        check("err_bad_axes", ru(err("{'points':{'A':[0,0]},'axes':{'x':[3,1],'y':[0,1]}}")));
        check("err_deep_nesting", ru(err("{'points':{'A':[0,0]},'z':" + "[".repeat(5000) + "}")));

        // mini JSON: escapes, negatives, exponents, nesting, unknown keys ignored
        Drawing j = P("{'v':1,'extra':{'n':[[1,{'q':null}],true,false]},'points':{'A':[-1.5e-1,2E+1]},'labels':{'A':'\\u0410\\\"\\\\\\/'}}");
        check("json_numbers", j.points.get("A")[0] == -0.15 && j.points.get("A")[1] == 20.0 && !j.threeD);
        check("json_escapes", "\u0410\"\\/".equals(j.labels.get("A")));
        check("kind_inferred_3d", P("{'points':{'A':[0,0,1]}}").threeD);
        check("default_labels_are_names", "B".equals(P("{'points':{'A':[0,0],'B':[1,1]}}").labels.get("B")));
        Drawing v = P("{'kind':'3d','points':{'A':[0,0,0]},'view':{'yaw':45,'pitch':10}}");
        check("view_parsed", v.yaw == 45 && v.pitch == 10);
        check("view_default", P(CUBE + "}").yaw == 30 && P(CUBE + "}").pitch == 20);
        check("plots_only_allowed", err("{'points':{},'axes':{'x':[-1,1],'y':[-1,1]},'plots':[{'fn':'x'}]}") == null);

        // expression evaluator
        check("fn_poly", DrawParser.fn("x^2-2*x").at(3) == 3);
        check("fn_sin_pi", Math.abs(DrawParser.fn("sin(pi/2)").at(0) - 1) < 1e-12);
        check("fn_unary_minus_pow", DrawParser.fn("-x^2").at(2) == -4);
        check("fn_pow_right_assoc", DrawParser.fn("2^3^2").at(0) == 512);
        check("fn_sqrt_abs", DrawParser.fn("sqrt(abs(-16))").at(0) == 4);
        check("fn_implicit_mult", DrawParser.fn("2x+1").at(3) == 7 && DrawParser.fn("3(x+1)").at(1) == 6);
        check("fn_e_cos_tan", Math.abs(DrawParser.fn("e").at(0) - Math.E) < 1e-12 && DrawParser.fn("cos(0)+tan(0)").at(5) == 1);
        check("fn_unicode_minus", DrawParser.fn("x\u22121").at(3) == 2);
        check("fn_div_zero_nonfinite", Double.isInfinite(DrawParser.fn("1/x").at(0)));
        boolean fnErr = false;
        try { DrawParser.fn("((x)"); } catch (IllegalArgumentException e) { fnErr = ru(e.getMessage()); }
        check("fn_unbalanced_error", fnErr);

        // cube: all vertices inside 576x288 with margins >= 16, filling the screen
        Drawing cube = P(CUBE_SECTION);
        Map<String, double[]> sc = DrawRaster.project(cube);
        boolean inside = sc.size() == 8;
        double minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
        for (double[] p : sc.values()) {
            inside &= p[0] >= 16 - 1e-6 && p[0] <= 560 + 1e-6 && p[1] >= 16 - 1e-6 && p[1] <= 272 + 1e-6;
            minX = Math.min(minX, p[0]); maxX = Math.max(maxX, p[0]); minY = Math.min(minY, p[1]); maxY = Math.max(maxY, p[1]);
        }
        check("cube_inside_margins", inside);
        check("cube_fills_screen", Math.abs(maxX - minX - 544) < 1 || Math.abs(maxY - minY - 256) < 1);
        check("cube_top_above_bottom", sc.get("A1")[1] < sc.get("A")[1]);
        check("cube_D_behind_A", sc.get("D")[1] < sc.get("A")[1] && sc.get("D")[0] > sc.get("A")[0]);
        int[] cpx = DrawRaster.render(cube);
        boolean lit = true;
        for (double[] p : sc.values()) lit &= near(cpx, p[0], p[1]) == 15;
        check("cube_vertices_lit", lit);
        check("cube_has_hatch", Arrays.stream(cpx).filter(x -> x == 8).count() > 100);
        boolean range = cpx.length == 576 * 288;
        for (int x : cpx) range &= x >= 0 && x <= 15;
        check("render_range_0_15", range);
        check("background_zero", cpx[0] == 0 && cpx[575] == 0 && cpx[576 * 287] == 0 && cpx[576 * 288 - 1] == 0);

        // PICTURE hint «тап — решение» (live test 27.11.2026): bottom band reserved, hint bottom-right
        check("hint_off_unchanged", Arrays.equals(DrawRaster.render(cube, false), cpx));
        int[] hpxT = DrawRaster.render(cube, true);
        int band = 288 - DrawRaster.HINT_BAND, hintPx = 0, maxBand = 0, minHx = 576, maxHx = 0;
        for (int yy = band; yy < 288; yy++) for (int xx = 0; xx < 576; xx++) {
            int v0 = at(hpxT, xx, yy);
            if (v0 > 0) { hintPx++; maxBand = Math.max(maxBand, v0); minHx = Math.min(minHx, xx); maxHx = Math.max(maxHx, xx); }
        }
        int hintW = Font5x7.width(DrawRaster.HINT, DrawRaster.HINT_SCALE);
        check("hint_drawn", hintPx > 80);
        check("hint_brightness_10", maxBand == DrawRaster.HINT_LEVEL && DrawRaster.HINT_LEVEL == 10);
        check("hint_bottom_right", minHx >= 576 - DrawRaster.HINT_RIGHT - hintW && maxHx < 576 - DrawRaster.HINT_RIGHT + 1 && minHx > 288);
        boolean hintGlyphs = true;
        for (int k = 0; k < DrawRaster.HINT.length(); k++) {
            char ch = DrawRaster.HINT.charAt(k);
            if (ch != ' ') hintGlyphs &= Font5x7.has(ch);
        }
        check("hint_text_and_hintGlyphs", DrawRaster.HINT.equals("\u0442\u0430\u043f \u2014 \u0440\u0435\u0448\u0435\u043d\u0438\u0435") && hintGlyphs);
        DrawRaster.Frame hfr = DrawRaster.frame(cube, band);
        boolean above = true, litH = true;
        for (double[] p0 : cube.points.values()) {
            double[] q = hfr.map(p0);
            above &= q[1] <= band - 16 + 1e-6;
            litH &= near(hpxT, q[0], q[1]) == 15;
        }
        check("hint_figure_above_band", above && litH);
        int figureInBand = 0;
        for (int yy = band; yy < 288; yy++) for (int xx = 0; xx < 576 - DrawRaster.HINT_RIGHT - hintW; xx++) if (at(hpxT, xx, yy) > 0) figureInBand++;
        check("hint_band_clear_of_figure", figureInBand == 0);
        // several pictures: «k/N  тап — решение» in the same band; a string hint equals the boolean one
        check("hint_string_same", Arrays.equals(DrawRaster.render(cube, DrawRaster.HINT), hpxT)
            && Arrays.equals(DrawRaster.render(cube, (String) null), cpx) && Arrays.equals(DrawRaster.render(cube, ""), cpx));
        String kn = "2/3  " + DrawRaster.HINT;
        int[] kpx = DrawRaster.render(cube, kn);
        int kMin = 576, kGlyph = 1;
        for (int yy = band; yy < 288; yy++) for (int xx = 0; xx < 576; xx++) if (at(kpx, xx, yy) > 0) kMin = Math.min(kMin, xx);
        for (char ch : "2/3".toCharArray()) kGlyph &= Font5x7.has(ch) ? 1 : 0;
        int knW = Font5x7.width(kn, DrawRaster.HINT_SCALE);
        check("hint_k_of_n_wider_left", kGlyph == 1 && kMin < minHx && kMin >= 576 - DrawRaster.HINT_RIGHT - knW);

        // dashed vs solid vs bold
        String two = "{'points':{'A':[0,0],'B':[10,0],'C':[0,3]},'labels':{},'segments':[['A','C']],";
        Drawing dd = P(two + "'dashed':[['A','B']]}");
        Map<String, double[]> dsc = DrawRaster.project(dd);
        int y = (int) Math.round(dsc.get("A")[1]), xa = (int) Math.round(dsc.get("A")[0]) + 3, xb = (int) Math.round(dsc.get("B")[0]) - 3;
        int[] dpx = DrawRaster.render(dd);
        int[] gaps = runs(dpx, y, xa, xb, false), dashes = runs(dpx, y, xa, xb, true);
        check("dashed_has_gaps", gaps[0] >= 10 && gaps[1] <= 5 && dashes[1] <= 7 && dashes[0] >= 10);
        int[] spx = DrawRaster.render(P(two + "'segments':[['A','B'],['A','C']]}"));
        check("solid_no_gaps", runs(spx, y, xa, xb, false)[0] == 0);
        int mid = (xa + xb) / 2;
        check("solid_width_1", column(spx, mid, y, 15) == 1);
        int[] bpx = DrawRaster.render(P(two + "'bold':[['A','B']]}"));
        check("bold_width_2", column(bpx, mid, y, 15) == 2);

        // parabola x^2 in axes [-2,2]x[0,4] passes through the vertex pixel
        Drawing par = P("{'points':{},'axes':{'x':[-2,2],'y':[0,4]},'plots':[{'fn':'x^2'}]}");
        DrawRaster.Frame f = DrawRaster.frame(par);
        int[] ppx = DrawRaster.render(par);
        double[] vtx = f.map(new double[]{0, 0});
        check("parabola_vertex", near(ppx, vtx[0], vtx[1]) == 15);
        double[] p1 = f.map(new double[]{1, 1}), p2 = f.map(new double[]{-1.5, 2.25});
        check("parabola_points", near(ppx, p1[0], p1[1]) == 15 && near(ppx, p2[0], p2[1]) == 15);
        double[] ax = f.map(new double[]{-1.5, 0});
        check("axis_dimmer", at(ppx, (int) Math.round(ax[0]), (int) Math.round(ax[1])) == DrawRaster.AXIS && DrawRaster.AXIS < 15);
        double[] off = f.map(new double[]{1, 3});
        check("parabola_not_elsewhere", near(ppx, off[0], off[1]) == 0);

        // 1/x and tan: gaps break the polyline (no vertical spike across the asymptote)
        Drawing hyp = P("{'points':{},'axes':{'x':[-3,3],'y':[-3,3]},'plots':[{'fn':'1/x'},{'fn':'tan(x)','x':[-3,3]}]}");
        int[] hpx = DrawRaster.render(hyp);
        DrawRaster.Frame hf = DrawRaster.frame(hyp);
        int zeroCol = (int) Math.round(hf.map(new double[]{0, 0})[0]);
        int bright = 0;
        for (int yy = 30; yy < 258; yy++) if (at(hpx, zeroCol, yy) == 15) bright++;
        check("asymptote_gap", bright < 12);
        double[] h1 = hf.map(new double[]{1, 1});
        check("hyperbola_drawn", near(hpx, h1[0], h1[1]) == 15);

        // fill hatch: 45 degrees, step 6, brightness 8; no fill -> no hatch
        String sq = "{'points':{'A':[0,0],'B':[4,0],'C':[4,4],'D':[0,4]},'polygons':[{'pts':['A','B','C','D'],'fill':";
        int[] fpx = DrawRaster.render(P(sq + "true}]}"));
        Map<String, double[]> fsc = DrawRaster.project(P(sq + "true}]}"));
        int x0 = (int) fsc.get("A")[0] + 4, x1 = (int) fsc.get("B")[0] - 4, y0 = (int) fsc.get("C")[1] + 4, y1 = (int) fsc.get("A")[1] - 4;
        int hatch = 0, total = 0;
        boolean diag = true;
        for (int yy = y0; yy <= y1; yy++) for (int xx = x0; xx <= x1; xx++) {
            total++;
            int pv = at(fpx, xx, yy);
            if (pv == 8) { hatch++; diag &= at(fpx, xx + 1, yy - 1) == 8 || xx + 1 > x1 || yy - 1 < y0; }
            else if (pv != 0) diag = false;
        }
        double ratio = hatch / (double) total;
        check("hatch_density", ratio > 0.12 && ratio < 0.22);
        check("hatch_45deg", diag);
        check("outline_bright", near(fpx, (fsc.get("A")[0] + fsc.get("B")[0]) / 2, fsc.get("A")[1]) == 15);
        check("no_fill_no_hatch", Arrays.stream(DrawRaster.render(P(sq + "false}]}"))).noneMatch(x -> x == 8));

        // labels and font
        boolean glyphs = true;
        String need = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
            + "\u0410\u0411\u0412\u0413\u0414\u0415\u0401\u0416\u0417\u0418\u0419\u041a\u041b\u041c\u041d\u041e\u041f"
            + "\u0420\u0421\u0422\u0423\u0424\u0425\u0426\u0427\u0428\u0429\u042a\u042b\u042c\u042d\u042e\u042f"
            + "\u00b0'.,\u2212-+=()\u221a\u03c0/ ";
        for (int i = 0; i < need.length(); i++) if (!Font5x7.has(need.charAt(i))) { glyphs = false; System.out.println("missing " + need.charAt(i)); }
        check("font_has_required", glyphs);
        check("font_lowercase_cyrillic", Font5x7.has('\u044f') && Font5x7.has('\u0451'));
        check("font_missing_glyph", !Font5x7.has('@') && !Font5x7.has(0x1F600));
        int[] tpx = new int[576 * 288];
        Font5x7.draw(tpx, 576, 288, "@\ud83d\ude00", 10, 10, 2, 15);
        check("missing_glyph_draws_nothing", Arrays.stream(tpx).allMatch(x -> x == 0));
        Font5x7.draw(tpx, 576, 288, "I", 570, 280, 2, 15);   // clipped at the edge, no exception
        check("font_scale_2_width", Font5x7.width("AB", 2) == 22 && Font5x7.width("", 2) == 0);
        int[] lp = DrawRaster.render(P("{'points':{'A':[0,0],'B':[1,0],'C':[0,1]},'labels':{'A':'@\u0410','B':'B'}}"));
        Map<String, double[]> lsc = DrawRaster.project(P("{'points':{'A':[0,0],'B':[1,0],'C':[0,1]}}"));
        int around = 0;
        for (int yy = -40; yy <= 40; yy++) for (int xx = -40; xx <= 40; xx++)
            if (at(lp, (int) lsc.get("B")[0] + xx, (int) lsc.get("B")[1] + yy) == 15) around++;
        check("label_drawn_near_point", around > 20);

        // angle arc radius 14 on the bisector
        Drawing tri = P(TRIANGLE);
        Map<String, double[]> tsc = DrawRaster.project(tri);
        int[] tri_px = DrawRaster.render(tri);
        double[] A = tsc.get("A"), B = tsc.get("B"), C = tsc.get("C");
        double bx = (B[0] - A[0]) / Math.hypot(B[0] - A[0], B[1] - A[1]) + (C[0] - A[0]) / Math.hypot(C[0] - A[0], C[1] - A[1]);
        double by = (B[1] - A[1]) / Math.hypot(B[0] - A[0], B[1] - A[1]) + (C[1] - A[1]) / Math.hypot(C[0] - A[0], C[1] - A[1]);
        double bl = Math.hypot(bx, by);
        check("angle_arc", near(tri_px, A[0] + 14 * bx / bl, A[1] + 14 * by / bl) == 15);
        check("angle_arc_not_r20", near(tri_px, A[0] + 20 * bx / bl, A[1] + 20 * by / bl) == 0);

        // circles (2d) render around the center
        Drawing circ = P("{'points':{'O':[0,0],'P':[2,0]},'labels':{},'circles':[{'c':'O','r':2}]}");
        DrawRaster.Frame cf = DrawRaster.frame(circ);
        int[] cpx2 = DrawRaster.render(circ);
        double[] top = cf.map(new double[]{0, 2}), ctr = cf.map(new double[]{0, 0});
        check("circle_drawn", near(cpx2, top[0], top[1]) == 15 && near(cpx2, ctr[0], ctr[1]) == 0);
        check("circle_fits", top[1] >= 15);

        // tiles: 4 x (118 + 144*144), TL TR BL BR, bottom-up rows, high nibble = left pixel
        byte[][] t = DrawRaster.tiles(cpx);
        boolean sizes = t.length == 4;
        for (byte[] b : t) sizes &= b.length == 118 + 144 * 144;
        check("tile_sizes", sizes);
        boolean same = sizes;
        for (int k = 0; k < 4 && same; k++) {
            int ox = (k % 2) * 288, oy = (k / 2) * 144;
            for (int r = 0; r < 144; r++) for (int x = 0; x < 288; x++) {
                int bv = t[k][118 + r * 144 + x / 2] & 0xff;
                int nib = x % 2 == 0 ? bv >> 4 : bv & 15;
                if (nib != cpx[(oy + 143 - r) * 576 + ox + x]) same = false;
            }
        }
        check("tiles_roundtrip", same);
        boolean badLen = false;
        try { DrawRaster.tiles(new int[10]); } catch (IllegalArgumentException e) { badLen = true; }
        check("tiles_bad_length", badLen);
    }

    static void writeTiles(String dir) throws IOException {
        byte[][] t = DrawRaster.tiles(DrawRaster.render(P(CUBE_SECTION)));
        for (int i = 0; i < 4; i++) Files.write(Paths.get(dir, "t" + i + ".bmp"), t[i]);
    }

    static void writePngs(String dir) throws IOException {
        Files.createDirectories(Paths.get(dir));
        String[][] samples = {{"cube-section", CUBE_SECTION}, {"triangle-angle", TRIANGLE}, {"parabola", PARABOLA}};
        for (String[] smp : samples) {
            int[] px = DrawRaster.render(P(smp[1]));
            java.awt.image.BufferedImage img = new java.awt.image.BufferedImage(576, 288, java.awt.image.BufferedImage.TYPE_INT_RGB);
            for (int yy = 0; yy < 288; yy++) for (int xx = 0; xx < 576; xx++) img.setRGB(xx, yy, (px[yy * 576 + xx] * 17) << 8);
            javax.imageio.ImageIO.write(img, "png", Paths.get(dir, smp[0] + ".png").toFile());
        }
    }
}
'''


class DrawTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac, cls.java = jdk()
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-glasses-draw-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        d = cls.root / 'src'
        d.mkdir()
        (d / 'DrawDriver.java').write_text(DRIVER, encoding='utf-8')
        result = subprocess.run([cls.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.root / 'bin'),
                                 *map(str, SOURCES), str(d / 'DrawDriver.java')],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    @classmethod
    def run_java(cls, *args):
        result = subprocess.run([cls.java, '-Xss512k', '-Dfile.encoding=UTF-8', '-cp', str(cls.root / 'bin'),
                                 PKG + '.DrawDriver', *args],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return result.stdout.splitlines()

    def test_picture_hint_only_with_solution_text(self):
        ui = (ROOT / 'src' / 'io/github/ewfefrs/g2snap/glasses/GlassesUi.java').read_text(encoding='utf-8')
        # «тап — решение» only when the next part is a text (behaviour: test_glasses_ui «hint» checks)
        hint = ui[ui.index('String pictureHint(int i)'):]
        hint = hint[:hint.index('\n    }\n')]
        self.assertIn('!parts.get(i + 1).picture() ? DrawRaster.HINT', hint)
        self.assertIn('DrawRaster.render(pt.drawing, pictureHint(i))', ui)

    def test_draw_checks(self):
        lines = self.run_java()
        self.assertGreater(len(lines), 60)
        for line in lines:
            name, status = line.rsplit(' ', 1)
            with self.subTest(name):
                self.assertEqual(status, 'ok')

    def test_tile_header_matches_sechenia(self):
        if not SECHENIA_TILE.exists():
            self.skipTest('«Сечения» tile not available: ' + str(SECHENIA_TILE))
        out = self.root / 'tiles'
        out.mkdir(exist_ok=True)
        self.run_java('tiles', str(out))
        ref = SECHENIA_TILE.read_bytes()
        for i in range(4):
            ours = (out / f't{i}.bmp').read_bytes()
            self.assertEqual(len(ours), len(ref))
            self.assertEqual(ours[:118].hex(), ref[:118].hex())

    def test_preview_pngs(self):
        self.run_java('png', str(SAMPLES))
        for name in ('cube-section', 'triangle-angle', 'parabola'):
            p = SAMPLES / (name + '.png')
            self.assertTrue(p.exists(), p)
            self.assertGreater(p.stat().st_size, 500)


if __name__ == '__main__':
    unittest.main()
