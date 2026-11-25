#!/usr/bin/env python3
"""Knockout-detail FILL masters for the generated icons.

The first FILL derivation (GENERATION.md §5) collapsed every hole
contour toward its centroid, so at FILL 1 the icons became detail-less
silhouettes: the kite's cross, the lantern's candle, the mushroom's
dots, the ufo's lights and the windmill's door all vanished.

This module derives the fill master differently: internal detail
strokes are preserved as thin negative-space holes cut from the solid
silhouette — the approach real filled icon sets use (fill the shape,
then cut the details back out).

Mechanism — hole-morphs-to-slot: a hole contour in the outline master
morphs into a slot polygon in the fill master. The slot keeps the
hole's winding (holes stay holes), so no winding flip is needed, and
the morph is point-matched by construction (same contour, same point
count, same flags — coordinates resampled onto the slot boundary by
arclength). Mid-interpolation the hole shrinks smoothly toward the
slot. Islands (solid detail inside a hole) collapse to a point inside
the slot, where they are invisible.

Per-icon plans (see PLANS): kite quadrants -> L-slots along the spar
centerlines (needs contour enrichment: 3-point triangles cannot form
an L, so edges are subdivided — collinear points, rendering
unchanged); lantern body hole -> candle capsule, candle island
collapses, handle hole kept open, stand hole collapses; mushroom cap
hole -> two-lobe dumbbell (one contour, thin bridge — two separate
dot holes are impossible from one contour), stem hole collapses;
ufo saucer hole -> three-lobe chain, middle-light island collapses;
windmill tower hole -> door tombstone.

Usage: .venv/bin/python generated/fill_fix.py [--render]
  Rebuilds GeneratedIconsFill-Variable.* (old font saved as
  GeneratedIconsFill-Variable-silhouette.*), writes fill-report.json
  (v2), fill.html (FILL 0/0.25/0.5/0.75/1), fill-fix-compare.html
  (old vs new FILL 1) and fill-detail.html (96px FILL 1 close-up).
"""
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from build_font import (assign_codepoints, build_font_from_glyphs,
                        paths_to_glyph, save_woff2, union_paths,
                        contour_signed_areas, contour_depths,
                        SCALE, UPM)
from convert import convert_svg
import variable as varmod
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.join(ROOT, "generated")
ICON_DIR = os.path.join(GEN_DIR, "icons")
FONT_DIR = os.path.join(GEN_DIR, "fonts")
RENDER_DIR = os.path.join(GEN_DIR, "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NAMES = sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))

# Design constants (SVG units, 24-grid). Line details are cut at 1.5u —
# thinner than the 2u outline stroke, per filled-icon convention.
SLOT_HALF_W = 0.75
DOT_R = 0.9
BRIDGE_HALF_W = 0.05  # 0.1u bridge: subpixel at 96px, still 4 font units


# ---------------------------------------------------------------- geometry
# All geometry in SVG units (y-down). Font conversion happens at the end.

def signed_area(pts):
    a = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        a += (x2 - x1) * (y2 + y1)
    return a / 2.0


def _seg_lengths(poly):
    out = []
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        out.append(math.hypot(x2 - x1, y2 - y1))
    return out


def _point_on_poly(poly, s):
    """Point at arclength s along closed polygon poly (wraps)."""
    lens = _seg_lengths(poly)
    total = sum(lens)
    s = s % total
    for i, ln in enumerate(lens):
        if s <= ln or i == len(lens) - 1:
            t = 0.0 if ln == 0 else s / ln
            (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
            return (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
        s -= ln
    return poly[0]


def _nearest_arclength(poly, pt):
    """Arclength of the point on poly nearest to pt."""
    best_s, best_d2 = 0.0, float("inf")
    acc = 0.0
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy
        if ln2 == 0:
            t, d2 = 0.0, (pt[0] - x1) ** 2 + (pt[1] - y1) ** 2
        else:
            t = max(0.0, min(1.0, ((pt[0] - x1) * dx + (pt[1] - y1) * dy)
                              / ln2))
            px, py = x1 + t * dx, y1 + t * dy
            d2 = (pt[0] - px) ** 2 + (pt[1] - py) ** 2
        if d2 < best_d2:
            best_d2, best_s = d2, acc + t * math.sqrt(ln2)
        acc += math.sqrt(ln2)
    return best_s


def resample_closed(poly, n, start_pt):
    """Resample closed polygon poly at n points by equal arclength,
    starting at the boundary point nearest start_pt."""
    total = sum(_seg_lengths(poly))
    s0 = _nearest_arclength(poly, start_pt)
    return [_point_on_poly(poly, s0 + k * total / n) for k in range(n)]


def _corner_indices(poly, threshold_deg=30.0):
    """Indices of polygon vertices where the direction changes by more
    than threshold_deg — sharp corners that resampling must not cut
    off (cutting a corner leaves an ink triangle in the fill)."""
    m = len(poly)
    out = []
    for i in range(m):
        (x0, y0), (x1, y1), (x2, y2) = (poly[i - 1], poly[i],
                                        poly[(i + 1) % m])
        v1 = (x1 - x0, y1 - y0)
        v2 = (x2 - x1, y2 - y1)
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if l1 == 0 or l2 == 0:
            continue
        cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1])
                            / (l1 * l2)))
        if math.degrees(math.acos(cos)) > threshold_deg:
            out.append(i)
    return out


def resample_closed_corners(poly, n, start_pt, threshold_deg=30.0):
    """Resample closed polygon at n points by arclength, starting near
    start_pt, but ALWAYS including the polygon's sharp corners.
    Falls back to plain arclength resampling when there are no
    corners or more corners than points (smooth shapes don't need
    it; a corner cut off a smooth arc is a sub-pixel chord error)."""
    corners = _corner_indices(poly, threshold_deg)
    if not corners or len(corners) > n:
        return resample_closed(poly, n, start_pt)
    lens = _seg_lengths(poly)
    acc = [0.0]
    for ln in lens:
        acc.append(acc[-1] + ln)
    total = acc[-1]
    k = len(corners)
    c_s = [acc[i] for i in corners]
    # Run j spans from corner j to the next corner (wrapping). For a
    # single corner (k == 1) the run is the whole polygon — the naive
    # (c_s[(j+1) % k] - c_s[j]) % total gives 0 there, which starved
    # the point allocation and crashed the resampler (found by the
    # opsz weight-compensation build: heart's offset outer contour
    # has exactly one sharp corner, the top notch — the bottom cusp
    # is rounded by the offset's round join).
    run_len = []
    for j in range(k):
        nxt = c_s[(j + 1) % k] + (total if j == k - 1 else 0)
        run_len.append(nxt - c_s[j])
    # Each run gets at least 1 point (its start corner); distribute
    # the rest by run length (largest remainder).
    alloc = [1] * k
    extra = n - k
    if extra > 0:
        shares = [extra * rl / total for rl in run_len]
        base = [int(math.floor(s)) for s in shares]
        for j in range(k):
            alloc[j] += base[j]
        left = extra - sum(base)
        order = sorted(range(k), key=lambda j: shares[j] - base[j],
                       reverse=True)
        for j in order[:left]:
            alloc[j] += 1
    # Place points: run j's points start exactly on its corner.
    sampled = []  # (arclength, point)
    for j in range(k):
        for q in range(alloc[j]):
            s = c_s[j] + q * run_len[j] / alloc[j]
            sampled.append((s % total, _point_on_poly(poly, s)))
    # Rotate so the sequence starts at the sampled point nearest
    # start_pt (keeps the plain resampler's start alignment).
    s0 = _nearest_arclength(poly, start_pt)
    best = min(range(n),
               key=lambda i: min(abs(sampled[i][0] - s0),
                                 total - abs(sampled[i][0] - s0)))
    return [sampled[(best + i) % n][1] for i in range(n)]


def morph_contour(src_pts, target_poly):
    """Map src contour points onto target_poly (closed polygon) by
    arclength resampling, preserving rotational direction and aligning
    the start to the source's first point. Sharp corners of the
    target are always included, so the resampled contour traces the
    target exactly instead of cutting its corners. Returns target
    points, one per source point, in order."""
    if signed_area(src_pts) * signed_area(target_poly) < 0:
        target_poly = target_poly[::-1]
    return resample_closed_corners(target_poly, len(src_pts), src_pts[0])


def line_intersect(p1, p2, p3, p4):
    """Intersection of lines p1-p2 and p3-p4 (as infinite lines)."""
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-12:
        return None
    px = ((x1 * y2 - y1 * x2) * (x3 - x4)
          - (x1 - x2) * (x3 * y4 - y3 * x4)) / den
    py = ((x1 * y2 - y1 * x2) * (y3 - y4)
          - (y1 - y2) * (x3 * y4 - y3 * x4)) / den
    return (px, py)


def _arc_via(center, r, p_start, p_via, p_end, n):
    """Sample the circular arc from p_start to p_end passing near
    p_via. Returns n points INCLUDING start AND end."""
    cx, cy = center

    def ang(p):
        return math.atan2(p[1] - cy, p[0] - cx)

    def norm(a):
        while a > math.pi:
            a -= 2 * math.pi
        while a <= -math.pi:
            a += 2 * math.pi
        return a

    a0, av, a1 = ang(p_start), ang(p_via), ang(p_end)
    d0v, dv1 = norm(av - a0), norm(a1 - av)
    if d0v * dv1 < 0:
        # Via point not on a single sweep; fall back to the shorter arc.
        total = norm(a1 - a0)
    else:
        total = d0v + dv1
    if n < 2:
        return [p_start, p_end]
    return [(cx + r * math.cos(a0 + total * k / (n - 1)),
             cy + r * math.sin(a0 + total * k / (n - 1)))
            for k in range(n)]


def _dedupe(pts, eps=1e-9):
    """Drop consecutive duplicate points (and a trailing point equal
    to the first) from a polygon point list."""
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > eps:
            out.append(p)
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0],
                                   out[0][1] - out[-1][1]) <= eps:
        out.pop()
    return out


def capsule_poly(cx, y0, y1, half_w, n_arc=6):
    """Vertical capsule polygon: x in [cx-half_w, cx+half_w],
    y in [y0, y1], semicircular caps. Order: down the left side,
    around the bottom, up the right side, around the top."""
    top_c, bot_c = (cx, y0 + half_w), (cx, y1 - half_w)
    pts = []
    pts += [(cx - half_w, y0 + half_w + (y1 - y0 - 2 * half_w) * k / 2)
            for k in range(2)]
    pts += _arc_via(bot_c, half_w, (cx - half_w, y1 - half_w),
                    (cx, y1), (cx + half_w, y1 - half_w), n_arc)
    pts += [(cx + half_w, y1 - half_w - (y1 - y0 - 2 * half_w) * k / 2)
            for k in range(2)]
    pts += _arc_via(top_c, half_w, (cx + half_w, y0 + half_w),
                    (cx, y0), (cx - half_w, y0 + half_w), n_arc)
    return _dedupe(pts)


def tombstone_poly(cx, y_top, y_bot, half_w, n_arc=6):
    """Vertical slot with a round top and flat bottom."""
    top_c = (cx, y_top + half_w)
    pts = [(cx - half_w, y_bot), (cx - half_w, y_top + half_w)]
    pts += _arc_via(top_c, half_w, (cx - half_w, y_top + half_w),
                    (cx, y_top), (cx + half_w, y_top + half_w), n_arc)
    pts += [(cx + half_w, y_bot)]
    return _dedupe(pts)


def lobe_chain_poly(centers, r, bridge_half_w, n_arc=12):
    """Dumbbell / multi-lobe slot: disks of radius r at centers,
    joined by bridge corridors of width 2*bridge_half_w. One closed
    polygon (the bridges keep it a single contour)."""
    k = len(centers)
    w = bridge_half_w
    s = math.sqrt(max(r * r - w * w, 0.0))
    dirs, norms = [], []
    for i in range(k - 1):
        dx = centers[i + 1][0] - centers[i][0]
        dy = centers[i + 1][1] - centers[i][1]
        ln = math.hypot(dx, dy)
        d = (dx / ln, dy / ln)
        dirs.append(d)
        norms.append((-d[1], d[0]))

    def attach(i, j, side):
        """Attach point on circle i facing circle j, on `side` (+1/-1)
        of the bridge normal."""
        if j > i:
            d, n = dirs[i], norms[i]
            sgn = 1.0
        else:
            d, n = dirs[j], norms[j]
            sgn = -1.0
        cx, cy = centers[i]
        return (cx + sgn * s * d[0] + side * w * n[0],
                cy + sgn * s * d[1] + side * w * n[1])

    pts = []
    # Lobe 0 far arc: +w attach -> -w attach via the far side.
    d0 = dirs[0]
    far0 = (centers[0][0] - d0[0] * r, centers[0][1] - d0[1] * r)
    pts += _arc_via(centers[0], r, attach(0, 1, +1), far0,
                    attach(0, 1, -1), n_arc)
    # -w side: bridges + middle-lobe side arcs.
    for i in range(k - 1):
        # Bridge i, -w edge: lobe i -w attach -> lobe i+1 -w attach.
        # (The -w attach of lobe i+1 facing i is its start; the arc
        #  that follows begins there, so just add the edge endpoint.)
        pts.append(attach(i + 1, i, -1))
        if i + 1 < k - 1:
            # Middle lobe i+1, -w side arc: facing-i attach -> facing
            # i+2 attach, via the -w side.
            n_avg = ((norms[i][0] + norms[i + 1][0]) / 2,
                     (norms[i][1] + norms[i + 1][1]) / 2)
            ln = math.hypot(*n_avg) or 1.0
            n_avg = (n_avg[0] / ln, n_avg[1] / ln)
            via = (centers[i + 1][0] - n_avg[0] * r,
                   centers[i + 1][1] - n_avg[1] * r)
            pts += _arc_via(centers[i + 1], r, attach(i + 1, i, -1), via,
                            attach(i + 1, i + 2, -1), n_arc // 2)
    # Last lobe far arc: -w attach -> +w attach via the far side.
    d_last = dirs[-1]
    far_last = (centers[-1][0] + d_last[0] * r,
                centers[-1][1] + d_last[1] * r)
    pts += _arc_via(centers[-1], r, attach(k - 1, k - 2, -1), far_last,
                    attach(k - 1, k - 2, +1), n_arc)
    # +w side back: bridges + middle-lobe side arcs, reversed.
    for i in range(k - 2, -1, -1):
        pts.append(attach(i, i + 1, +1))
        if i > 0:
            n_avg = ((norms[i - 1][0] + norms[i][0]) / 2,
                     (norms[i - 1][1] + norms[i][1]) / 2)
            ln = math.hypot(*n_avg) or 1.0
            n_avg = (n_avg[0] / ln, n_avg[1] / ln)
            via = (centers[i][0] + n_avg[0] * r,
                   centers[i][1] + n_avg[1] * r)
            pts += _arc_via(centers[i], r, attach(i, i + 1, +1), via,
                            attach(i, i - 1, +1), n_arc // 2)
    return _dedupe(pts)


def kite_l_slot(tri, h_c, v_c, half_w):
    """L-slot polygon for one kite quadrant.

    tri: the quadrant triangle's 3 vertices (SVG units). The slot runs
    along the two spar centerlines (y=h_c, x=v_c) on the quadrant's
    side of each, 2*half_w wide, ending at the diamond inner edge
    (the line through the triangle's two diamond-edge vertices).
    Returns 6 vertices in boundary order.
    """
    # C = vertex nearest the spar crossing; A, B = the other two.
    order = sorted(tri, key=lambda p: (p[0] - v_c) ** 2 + (p[1] - h_c) ** 2)
    C, A, B = order[0], order[1], order[2]
    s_h = 1.0 if C[1] > h_c else -1.0  # H arm is below/above centerline
    s_v = 1.0 if C[0] > v_c else -1.0  # V arm is right/left of centerline
    y_far = h_c + s_h * half_w  # H arm's outer edge
    x_far = v_c + s_v * half_w  # V arm's outer edge
    # Diamond inner edge line passes through A and B.
    h0 = line_intersect(A, B, (0, h_c), (1, h_c))        # H top edge end
    h1 = line_intersect(A, B, (0, y_far), (1, y_far))    # H bottom edge end
    v0 = line_intersect(A, B, (v_c, 0), (v_c, 1))        # V far edge end
    v1 = line_intersect(A, B, (x_far, 0), (x_far, 1))    # V near edge end
    return [h0, (v_c, h_c), v0, v1, (x_far, y_far), h1]


# ---------------------------------------------------------------- glyph ops

def _to_svg(pt):
    return (pt[0] / SCALE, (UPM - pt[1]) / SCALE)


def _to_font(pt):
    return (int(round(pt[0] * SCALE)), int(round(UPM - pt[1] * SCALE)))


def _contours_of(glyph):
    ends = list(glyph.endPtsOfContours)
    coords = list(glyph.coordinates)
    flags = list(glyph.flags)
    out, start = [], 0
    for end in ends:
        out.append(([(coords[i][0], coords[i][1]) for i in range(start, end + 1)],
                    [flags[i] for i in range(start, end + 1)]))
        start = end + 1
    return out


def enrich_glyph(glyph, subdiv):
    """Subdivide line segments of the given contours (contour index ->
    subdivisions per edge). Only segments between two on-curve points
    are split, so rendering is unchanged (collinear points). Returns a
    new Glyph with the same flags pattern extended."""
    contours = _contours_of(glyph)
    new_coords, new_flags, new_ends = [], [], []
    for ci, (pts, fl) in enumerate(contours):
        n = subdiv.get(ci, 1)
        out_pts, out_fl = [], []
        m = len(pts)
        for i in range(m):
            p0, f0 = pts[i], fl[i]
            p1, f1 = pts[(i + 1) % m], fl[(i + 1) % m]
            out_pts.append(p0)
            out_fl.append(f0)
            if n > 1 and f0 == 1 and f1 == 1:
                for k in range(1, n):
                    t = k / n
                    out_pts.append((p0[0] + (p1[0] - p0[0]) * t,
                                    p0[1] + (p1[1] - p0[1]) * t))
                    out_fl.append(1)
        new_coords.extend((int(round(x)), int(round(y))) for x, y in out_pts)
        new_flags.extend(out_fl)
        new_ends.append(len(new_coords) - 1)
    g = Glyph()
    g.coordinates = GlyphCoordinates(new_coords)
    g.endPtsOfContours = new_ends
    g.flags = bytearray(new_flags)
    g.numberOfContours = len(new_ends)
    g.program = glyph.program
    return g


def collapse_contour(pts):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(cx, cy)] * len(pts)


# ---------------------------------------------------------------- plans
# Per icon: contour identification + action. Contours are identified by
# (depth, area, point count) with assertions, not by raw index alone.

def _identify(glyph):
    """Return per-contour (depth, area_u2, n_points, bbox_svg)."""
    depths = contour_depths(glyph)
    areas = contour_signed_areas(glyph)
    out = []
    for ci, (pts, _fl) in enumerate(_contours_of(glyph)):
        spts = [_to_svg(p) for p in pts]
        xs = [p[0] for p in spts]
        ys = [p[1] for p in spts]
        out.append({"depth": depths[ci],
                    "area": areas[ci] / SCALE ** 2,
                    "n": len(pts),
                    "bbox": (min(xs), min(ys), max(xs), max(ys)),
                    "centroid": (sum(xs) / len(xs), sum(ys) / len(ys))})
    return out


def plan_kite(glyph):
    """Quadrant triangles -> L-slots (enrich 3 -> 12 pts each)."""
    info = _identify(glyph)
    contours = _contours_of(glyph)
    actions, subdiv = {}, {}
    for ci, inf in enumerate(info):
        if inf["depth"] == 0:
            actions[ci] = ("keep",)
        elif inf["depth"] == 1 and inf["n"] == 3:
            tri = [_to_svg(p) for p in contours[ci][0]]
            actions[ci] = ("kite_slot", tri)
            subdiv[ci] = 4
        else:
            raise ValueError(f"kite: unexpected contour {ci}: {inf}")
    return actions, subdiv


def plan_lantern(glyph):
    info = _identify(glyph)
    actions = {}
    for ci, inf in enumerate(info):
        if inf["depth"] == 0:
            actions[ci] = ("keep",)
        elif inf["depth"] == 2:
            actions[ci] = ("collapse", "candle island")
        elif inf["depth"] == 1 and abs(inf["area"]) > 20:
            actions[ci] = ("slot", capsule_poly(12, 11, 15, SLOT_HALF_W),
                           "body hole -> candle capsule")
        elif inf["depth"] == 1 and inf["bbox"][1] < 8:
            actions[ci] = ("keep", "handle hole kept open")
        elif inf["depth"] == 1:
            actions[ci] = ("collapse", "stand hole")
        else:
            raise ValueError(f"lantern: unexpected contour {ci}: {inf}")
    return actions, {}


def plan_mushroom(glyph):
    info = _identify(glyph)
    actions = {}
    for ci, inf in enumerate(info):
        if inf["depth"] == 0:
            actions[ci] = ("keep",)
        elif inf["depth"] == 1 and abs(inf["area"]) > 30:
            actions[ci] = ("slot", lobe_chain_poly(
                [(8.5, 9.5), (15.5, 9.5)], DOT_R, BRIDGE_HALF_W),
                "cap hole -> two-dot dumbbell")
        elif inf["depth"] == 1:
            actions[ci] = ("collapse", "stem hole")
        else:
            raise ValueError(f"mushroom: unexpected contour {ci}: {inf}")
    return actions, {}


def plan_ufo(glyph):
    info = _identify(glyph)
    actions = {}
    for ci, inf in enumerate(info):
        if inf["depth"] == 0:
            actions[ci] = ("keep",)
        elif inf["depth"] == 1:
            actions[ci] = ("slot", lobe_chain_poly(
                [(7.5, 14.5), (12, 15), (16.5, 14.5)], DOT_R,
                BRIDGE_HALF_W), "saucer hole -> three-light chain")
        elif inf["depth"] == 2:
            actions[ci] = ("collapse", "middle light island")
        else:
            raise ValueError(f"ufo: unexpected contour {ci}: {inf}")
    return actions, {}


def plan_windmill(glyph):
    info = _identify(glyph)
    actions = {}
    for ci, inf in enumerate(info):
        if inf["depth"] == 0:
            actions[ci] = ("keep",)
        elif inf["depth"] == 1:
            actions[ci] = ("slot", tombstone_poly(12, 17, 19.7, SLOT_HALF_W),
                           "tower hole -> door tombstone")
        else:
            raise ValueError(f"windmill: unexpected contour {ci}: {inf}")
    return actions, {}


PLANS = {"kite": plan_kite, "lantern": plan_lantern,
         "mushroom": plan_mushroom, "ufo": plan_ufo,
         "windmill": plan_windmill}


def derive_fill_glyph(glyph, name):
    """Return (enriched_outline_glyph, fill_glyph) for one icon."""
    plan_fn = PLANS[name]
    actions, subdiv = plan_fn(glyph)
    enriched = enrich_glyph(glyph, subdiv) if subdiv else glyph
    econtours = _contours_of(enriched)
    new_coords = []
    report = {}
    for ci, (pts, fl) in enumerate(econtours):
        act = actions[ci]
        spts = [_to_svg(p) for p in pts]
        if act[0] == "keep":
            tgt = spts
            report[ci] = f"keep ({act[1] if len(act) > 1 else 'outer'})"
        elif act[0] == "collapse":
            tgt = collapse_contour(spts)
            report[ci] = f"collapse ({act[1]})"
        elif act[0] == "slot":
            tgt = morph_contour(spts, act[1])
            report[ci] = f"slot: {act[2]}"
        elif act[0] == "kite_slot":
            slot = kite_l_slot(act[1], 10.5, 12, SLOT_HALF_W)
            tgt = morph_contour(spts, slot)
            report[ci] = "slot: quadrant -> L-slot along spars"
        else:
            raise ValueError(f"unknown action {act}")
        new_coords.extend(_to_font(p) for p in tgt)
    g = Glyph()
    g.coordinates = GlyphCoordinates(new_coords)
    g.endPtsOfContours = list(enriched.endPtsOfContours)
    g.flags = bytearray(enriched.flags)
    g.numberOfContours = enriched.numberOfContours
    g.program = enriched.program
    return enriched, g, report


# ---------------------------------------------------------------- build

def build_fill_font():
    """Derive knockout FILL masters, save the old silhouette font, and
    build the new variable FILL font. Returns (stats, report)."""
    import shutil
    import build_proof as bp

    # Preserve the old (silhouette) FILL font for before/after renders.
    for stem in ("GeneratedIconsFill-Variable.woff2",
                 "GeneratedIconsFill-Variable.ttf",
                 "GeneratedIconsFill-Filled.ttf",
                 "GeneratedIconsFill-Outline.ttf"):
        src = os.path.join(FONT_DIR, stem)
        dst = os.path.join(
            FONT_DIR, stem.replace("GeneratedIconsFill",
                                   "GeneratedIconsFill-silhouette", 1))
        if os.path.exists(src) and not os.path.exists(dst):
            shutil.copy2(src, dst)
            print(f"  saved old {stem} -> {os.path.basename(dst)}")

    icons = bp.load_icons()
    codepoints = assign_codepoints(NAMES)
    m_union, fill_glyphs, report = {}, {}, {}
    for n, svg in icons.items():
        r = convert_svg(svg, stroke_width=2, linejoin="round",
                        linecap="round")
        u, _ = union_paths(r["paths"])
        g = paths_to_glyph([u] if u is not None else r["paths"],
                           canonicalize=True)
        enriched, fill_g, rep = derive_fill_glyph(g, n)
        m_union[n] = enriched
        fill_glyphs[n] = fill_g
        report[n] = rep
    comp, incompat = varmod.compat_report(m_union, fill_glyphs)
    print(f"  FILL compat: {len(comp)}/{len(m_union)} "
          f"(incompatible: {incompat})")
    if incompat:
        raise SystemExit(f"FILL masters incompatible: {incompat}")
    fill_path, stats = varmod.build_variable_font(
        "GeneratedIconsFill",
        [(0, "Outline", m_union), (1, "Filled", fill_glyphs)],
        codepoints, FONT_DIR, axis_tag="FILL", axis_name="Fill",
        axis_min=0, axis_max=1, axis_default=0)
    print(f"  variable FILL built; frozen: {stats['frozen']}")
    with open(os.path.join(GEN_DIR, "fill-report.json"), "w") as f:
        json.dump({"version": 2,
                   "method": "knockout slots (hole-morphs-to-slot)",
                   "actions": report,
                   "compatible": comp, "incompatible": incompat,
                   "slot_width": 2 * SLOT_HALF_W,
                   "dot_radius": DOT_R,
                   "bridge_width": 2 * BRIDGE_HALF_W}, f, indent=1)
    return stats, report


STYLE = ("body { font-family: system-ui, sans-serif; margin: 32px; "
         "color: #111; } h1 { font-size: 20px; } "
         "h2 { font-size: 16px; margin-top: 36px; } "
         "p { max-width: 760px; } "
         "table { border-collapse: collapse; } "
         "td, th { border: 1px solid #ddd; padding: 8px 14px; "
         "text-align: center; vertical-align: middle; } "
         "td.name { text-align: left; font-family: monospace; "
         "font-size: 13px; } td svg { width: 48px; height: 48px; } "
         ".gen { font-size: 48px; } .gen-big { font-size: 96px; }")


def _span(name, family, fill=None, cls="gen"):
    style = f"font-family:{family};"
    if fill is not None:
        style += f"font-variation-settings:'FILL' {fill};"
    return f'<span class="{cls} gen-{name}" style="{style}"></span>'


def write_pages():
    """fill.html (5 FILL values), fill-fix-compare.html (old vs new
    FILL 1), fill-detail.html (96px close-up). Returns render list."""
    import build_proof as bp
    icons = bp.load_icons()

    # FILL interpolation, 5 values.
    rows = []
    for n in NAMES:
        cells = "".join(
            f"<td>{_span(n, 'GeneratedIconsFill', v)}</td>"
            for v in (0, 0.25, 0.5, 0.75, 1))
        rows.append(f"<tr><td class=\"name\">{n}</td>{cells}</tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Generated icons — variable FILL (knockout detail)</title>
<link rel="stylesheet" href="generated.css">
<style>{STYLE}</style></head><body>
<h1>Generated icons — variable FILL (0 outline → 1 filled)</h1>
<p>Fill masters preserve internal detail as knockout holes: the kite's
cross, the lantern's candle, the mushroom's dots, the ufo's lights and
the windmill's door stay visible at FILL 1. The lantern's handle hole
stays open by design.</p>
<table><tr><th>icon</th><th>FILL 0</th><th>FILL 0.25</th><th>FILL 0.5</th>
<th>FILL 0.75</th><th>FILL 1</th></tr>{''.join(rows)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "fill.html"), "w") as f:
        f.write(html)

    # Before/after: old silhouette FILL 1 vs new knockout FILL 1.
    rows = []
    for n in NAMES:
        rows.append(
            f"<tr><td class=\"name\">{n}</td>"
            f"<td>{_span(n, 'GeneratedIconsFill', 0)}</td>"
            f"<td>{_span(n, 'GeneratedIconsFillOld', 1)}</td>"
            f"<td>{_span(n, 'GeneratedIconsFill', 1)}</td></tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>FILL fix — before / after</title>
<link rel="stylesheet" href="generated.css">
<style>
@font-face {{
  font-family: 'GeneratedIconsFillOld';
  src: url('../fonts/GeneratedIconsFill-silhouette-Variable.woff2')
       format('woff2');
  font-display: block;
}}
{STYLE}</style></head><body>
<h1>FILL fix — before / after (FILL 1)</h1>
<p>Left: outline (FILL 0). Middle: old hole-collapse FILL 1 — solid
silhouettes, detail lost. Right: new knockout FILL 1 — detail
preserved as negative space.</p>
<table><tr><th>icon</th><th>FILL 0 (outline)</th>
<th>OLD FILL 1 (silhouette)</th><th>NEW FILL 1 (knockout)</th></tr>
{''.join(rows)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "fill-fix-compare.html"), "w") as f:
        f.write(html)

    # 96px close-up of the new FILL 1 (slot detail) + FILL 0.5.
    rows = []
    for n in NAMES:
        rows.append(
            f"<tr><td class=\"name\">{n}</td>"
            f"<td>{_span(n, 'GeneratedIconsFill', 0.5, 'gen gen-big')}</td>"
            f"<td>{_span(n, 'GeneratedIconsFill', 1, 'gen gen-big')}</td>"
            "</tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>FILL fix — 96px detail</title>
<link rel="stylesheet" href="generated.css">
<style>{STYLE}</style></head><body>
<h1>FILL fix — 96px close-up</h1>
<p>FILL 0.5 (mid-interpolation) and FILL 1 at 96px: check the kite's
cross meeting at the centre, the mushroom's dumbbell bridge, and the
ufo's three lights.</p>
<table><tr><th>icon</th><th>FILL 0.5</th><th>FILL 1</th></tr>
{''.join(rows)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "fill-detail.html"), "w") as f:
        f.write(html)
    print(f"wrote {RENDER_DIR}/fill.html, fill-fix-compare.html, "
          f"fill-detail.html")
    return [("fill.html", "generated-fill.png", 700),
            ("fill-fix-compare.html", "fill-fix-compare.png", 700),
            ("fill-detail.html", "fill-detail.png", 900)]


def render_pages(pages):
    for page, out, h in pages:
        subprocess.run(
            [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
             "--hide-scrollbars",
             f"--screenshot={os.path.join(RENDER_DIR, out)}",
             "--window-size=900," + str(h),
             "file://" + os.path.join(RENDER_DIR, page)],
            check=True, capture_output=True)
        print(f"  rendered {out}")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()
    os.makedirs(FONT_DIR, exist_ok=True)
    os.makedirs(RENDER_DIR, exist_ok=True)
    stats, _report = build_fill_font()
    print(f"  GeneratedIconsFill-Variable.woff2 "
          f"{os.path.getsize(os.path.join(FONT_DIR, 'GeneratedIconsFill-Variable.woff2'))}B")
    pages = write_pages()
    if args.render:
        render_pages(pages)


if __name__ == "__main__":
    main()
