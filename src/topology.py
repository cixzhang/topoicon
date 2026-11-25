#!/usr/bin/env python3
"""Topological surface decomposition of icon outlines.

Cindy's representation (2026-11-23): an icon is a set of EXCLUSIVE
(disjoint, non-overlapping) surfaces. Each surface is bounded by loops
and may have holes. Each surface carries a fixed node count (the
interpolation contract — two states of a surface interpolate iff they
share the same surface/hole structure and the same node counts) and
its own independent attributes (color, fill, stroke, animation).

This module stress-tests that representation against a full icon set:
every icon is converted to filled outlines (src/convert.py), boolean-
unioned into disjoint ink (skia-pathops), and decomposed into surfaces
by contour nesting depth on the unioned path:

  - even depth (0, 2, 4, ...) = a surface's outer loop (depth 0 is a
    top-level surface; depth 2+ is an island inside a hole — a
    separate surface, since it is a separate connected component of
    the ink region);
  - odd depth = a hole of the surface whose outer loop is one depth
    shallower and contains it.

A decomposition is verified by rebuilding the union from the surfaces
and measuring the XOR area against the original union — it must be
~zero, since the decomposition is only a regrouping of contours.

Two claims under test:
  1. "A donut can represent most single-shape icons" — a surface with
     exactly 1 hole is the canonical single shape; outline = ring
     with a big hole, filled = the hole collapsed to zero, so the
     FILL axis IS the hole radius (generalizing the hole-collapse
     derivation in generated/fill_fix.py).
  2. "Solid shapes without holes prevent outline versions but
     simplify things like dots" — 0-hole surfaces cannot gain an
     outline without a topology change, which is fine per the
     per-glyph participation rule (FINDINGS.md §9): dots just do not
     do outline.

Usage:
  .venv/bin/python src/topology.py [--workers N] [--out dist/topology.json]
  .venv/bin/python src/topology.py --names heart circle minus  # quick subset
"""
import argparse
import json
import math
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from build_font import union_paths
from convert import convert_svg
from themeability import analyze_raw_svg

# A surface is "dot-like" when it is a small 0-hole blob: area at most
# DOT_MAX_AREA and bounding-box max dimension at most DOT_MAX_DIM.
# Lucide dots are r=0.5-1 circles (area 0.79-3.14, dim 1-2u); the
# thresholds sit above the largest dot and below the smallest stroke
# band (a 2u-wide band of length >= 2u is >= 4u^2). The full-set area
# histogram (TOPOLOGY.md) shows a natural gap at 3.5-4.0u^2.
DOT_MAX_AREA = 3.5
DOT_MAX_DIM = 2.6
# Reconstruction check: XOR area between the rebuilt surfaces and the
# union, relative to the union area. Above this, the decomposition is
# counted as a failure, not a rounding artifact.
XOR_FAIL_REL = 0.001
# A hole's parent must be unique; a contour whose first point is
# contained by a same-depth contour indicates tangent/ambiguous input.
AMBIGUOUS_EPS = 1e-9


# ---------------------------------------------------------------------------
# Nesting analysis on a unioned path
# ---------------------------------------------------------------------------

def contour_depths(path):
    """Nesting depth per contour of a unioned pathops path.

    Depth = number of other contours containing the contour's first
    point. In a unioned path contours are nested or disjoint (never
    tangent), so this is exact. Even depth = ink (0 outer, 2 island
    inside a hole); odd depth = hole. (Same method as
    themeability._pathops_depths.)
    """
    contours = list(path.contours)
    depths = []
    for i, c in enumerate(contours):
        pt = c.points[0]
        depths.append(sum(1 for j, d in enumerate(contours)
                          if j != i and d.contains(pt)))
    return contours, depths


def decompose(path):
    """Split a unioned path into surfaces.

    Returns (surfaces, problems) where each surface is a dict:
      outer: contour index of the outer loop
      holes: list of contour indices of its holes
      area: |outer area| - sum(|hole areas|)
      bbox: outer loop bbox
      nodes: control-point count of the outer loop
      hole_nodes: control-point counts of the hole loops
      depth: nesting depth of the outer loop (0 top-level, 2+ island)
    problems: list of strings (empty on a clean decomposition).
    """
    contours, depths = contour_depths(path)
    problems = []
    surfaces = []
    by_index = {}
    for i, (c, d) in enumerate(zip(contours, depths)):
        if d % 2 == 0:
            s = {"outer": i, "holes": [], "depth": d,
                 "area": abs(c.area), "bbox": list(c.bounds),
                 "nodes": len(c.points), "hole_nodes": []}
            surfaces.append(s)
            by_index[i] = s
    for i, (c, d) in enumerate(zip(contours, depths)):
        if d % 2 == 1:
            # Parent: the even-depth contour at depth d-1 containing
            # this hole's first point. Must be exactly one.
            pt = c.points[0]
            parents = [j for j, (cj, dj) in enumerate(zip(contours, depths))
                       if dj == d - 1 and cj.contains(pt)]
            if not parents:
                problems.append(f"hole contour {i} has no parent surface")
                continue
            if len(parents) > 1:
                problems.append(
                    f"hole contour {i} has {len(parents)} candidate "
                    "parents (ambiguous nesting)")
            parent = min(parents, key=lambda j: abs(contours[j].area))
            s = by_index[parent]
            s["holes"].append(i)
            s["hole_nodes"].append(len(c.points))
            s["area"] -= abs(c.area)
    # Sanity: every contour assigned exactly once.
    assigned = sum(1 + len(s["holes"]) for s in surfaces)
    if assigned != len(contours):
        problems.append(
            f"contour accounting mismatch: {assigned} assigned of "
            f"{len(contours)}")
    return surfaces, problems


def surfaces_to_path(path, surfaces):
    """Rebuild a pathops path from a decomposition (outer + hole
    contours, re-added in original contour order)."""
    contours = list(path.contours)
    order = []
    for s in surfaces:
        order.append(s["outer"])
        order.extend(s["holes"])
    rebuilt = pathops.Path()
    for i in sorted(order):
        rebuilt.addPath(contours[i])
    rebuilt = pathops.simplify(rebuilt, fix_winding=True)
    return rebuilt


# ---------------------------------------------------------------------------
# Node-count normalization (secondary measurement)
# ---------------------------------------------------------------------------

def _flatten_quad(p0, p1, p2, tol, out):
    """Append the flattened points of quadratic p0-p1-p2 to out
    (excluding p0, including p2), subdividing until the control point
    is within tol of the chord."""
    (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
    # Distance from the control point to the chord p0-p2.
    dx, dy = x2 - x0, y2 - y0
    ln2 = dx * dx + dy * dy
    if ln2 == 0:
        dist = math.hypot(x1 - x0, y1 - y0)
    else:
        t = max(0.0, min(1.0, ((x1 - x0) * dx + (y1 - y0) * dy) / ln2))
        dist = math.hypot(x1 - (x0 + t * dx), y1 - (y0 + t * dy))
    if dist <= tol:
        out.append(p2)
        return
    mx01 = ((x0 + x1) / 2, (y0 + y1) / 2)
    mx12 = ((x1 + x2) / 2, (y1 + y2) / 2)
    mid = ((mx01[0] + mx12[0]) / 2, (mx01[1] + mx12[1]) / 2)
    _flatten_quad(p0, mx01, mid, tol, out)
    _flatten_quad(mid, mx12, p2, tol, out)


def _flatten_cubic(p0, p1, p2, p3, tol, out):
    """Append the flattened points of cubic p0-p1-p2-p3 to out
    (excluding p0, including p3)."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p0, p1, p2, p3
    dx, dy = x3 - x0, y3 - y0
    ln2 = dx * dx + dy * dy

    def _dist(px, py):
        if ln2 == 0:
            return math.hypot(px - x0, py - y0)
        t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / ln2))
        return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))

    if max(_dist(x1, y1), _dist(x2, y2)) <= tol:
        out.append(p3)
        return
    m01 = ((x0 + x1) / 2, (y0 + y1) / 2)
    m12 = ((x1 + x2) / 2, (y1 + y2) / 2)
    m23 = ((x2 + x3) / 2, (y2 + y3) / 2)
    m012 = ((m01[0] + m12[0]) / 2, (m01[1] + m12[1]) / 2)
    m123 = ((m12[0] + m23[0]) / 2, (m12[1] + m23[1]) / 2)
    mid = ((m012[0] + m123[0]) / 2, (m012[1] + m123[1]) / 2)
    _flatten_cubic(p0, m01, m012, mid, tol, out)
    _flatten_cubic(mid, m123, m23, p3, tol, out)


def flatten_contour(contour, segment_length=0.05):
    """Flatten one pathops contour to a polygon (list of (x, y)).

    Manual de Casteljau subdivision (fontTools has no flattenPen in
    this version): curves are split until every control point is
    within segment_length of its chord, so the polygon is within
    ~segment_length of the true curve everywhere.

    The contour is read through SegmentToPointPen (as in
    convert.pathops_to_d), which resolves pathops' quirks: grouped
    qCurveTo calls with a trailing None sentinel, contours that start
    with off-curve points and no moveTo, and implicit on-curve points
    between consecutive off-curve points.
    """
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.pointPen import SegmentToPointPen

    class _CollectPointPen:
        def __init__(self):
            self.contours = []
            self._cur = None

        def beginPath(self, identifier=None, **kwargs):
            self._cur = []

        def endPath(self):
            self.contours.append(self._cur)
            self._cur = None

        def addPoint(self, pt, segmentType=None, smooth=False, name=None,
                     **kwargs):
            self._cur.append((pt, segmentType))

        def addComponent(self, glyphName, transformation, identifier=None,
                         **kwargs):
            raise ValueError("components not expected in icon outlines")

    rpen = RecordingPen()
    contour.draw(rpen)
    collect = _CollectPointPen()
    spen = SegmentToPointPen(collect)
    for op, args in rpen.value:
        getattr(spen, op)(*args)
    if not collect.contours or not collect.contours[0]:
        return []
    pts = collect.contours[0]
    # Rotate so the contour starts at an on-curve point (or the
    # implied midpoint when all points are off-curve).
    oncurve = ("move", "line", "curve", "qcurve")
    first_on = next((i for i, (_, t) in enumerate(pts) if t in oncurve),
                    None)
    if first_on is None:
        (x1, y1), _ = pts[-1]
        (x2, y2), _ = pts[0]
        start = ((x1 + x2) / 2, (y1 + y2) / 2)
        rest = pts
    else:
        start = pts[first_on][0]
        rest = pts[first_on + 1:] + pts[:first_on]
    out = [start]
    cur = start
    j = 0
    while j < len(rest):
        pt, typ = rest[j]
        if typ == "line":
            out.append(pt)
            cur = pt
            j += 1
        elif typ is None:
            offs = []
            while j < len(rest) and rest[j][1] is None:
                offs.append(rest[j][0])
                j += 1
            if j < len(rest):
                end, etyp = rest[j]
                j += 1
            else:
                # THE FIX (2026-11-24): the closing segment's type is
                # the start point's own point-pen type, not always
                # "qcurve". In the point-pen protocol a point's type
                # names the segment ENDING at it, and SegmentToPointPen
                # .closePath sets the first point's type to the closing
                # segment's type. Hardcoding "qcurve" misflattened any
                # contour whose closing segment is cubic: the two cubic
                # controls were flattened as two quadratics through
                # their implied midpoint, a wrong curve bulging outward
                # by up to ~0.95u (Phosphor circle: r=10.70 vs true
                # 9.75). "qcurve" remains correct only for the
                # all-off-curve case (first_on is None).
                end = start
                etyp = (pts[first_on][1] if first_on is not None
                        else "qcurve")
            if etyp == "curve" and len(offs) == 2:
                _flatten_cubic(cur, offs[0], offs[1], end,
                               segment_length, out)
            else:
                prev = cur
                for k, o in enumerate(offs):
                    if k < len(offs) - 1:
                        nx, ny = offs[k + 1]
                        mid = ((o[0] + nx) / 2, (o[1] + ny) / 2)
                        _flatten_quad(prev, o, mid, segment_length, out)
                        prev = mid
                    else:
                        _flatten_quad(prev, o, end, segment_length, out)
            cur = end
        else:  # on-curve point with no preceding off-curves: degenerate
            out.append(pt)
            cur = pt
            j += 1
    # Drop a duplicated closing point.
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _seg_lengths(poly):
    return [math.hypot(x2 - x1, y2 - y1)
            for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1])]


def _point_on_poly(poly, s):
    total = sum(_seg_lengths(poly))
    s %= total
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        ln = math.hypot(x2 - x1, y2 - y1)
        if s <= ln:
            t = s / ln if ln else 0.0
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
        s -= ln
    return poly[0]


def _nearest_arclength(poly, pt):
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
    """Resample a closed polygon at n points by equal arclength."""
    total = sum(_seg_lengths(poly))
    s0 = _nearest_arclength(poly, start_pt)
    return [_point_on_poly(poly, s0 + k * total / n) for k in range(n)]


def _corner_indices(poly, threshold_deg=30.0):
    """Vertices where the direction changes by more than threshold_deg.

    Sharp corners that resampling must not cut off — cutting a corner
    leaves an ink triangle in the fill (the kite spar-crossing bug in
    generated/fill_fix.py). Same threshold as fill_fix.
    """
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


def _allocate_intervals(run_len, total, n):
    """Allocate node counts per corner-to-corner run so resampled nodes
    stay uniformly spaced by arclength. Port of animator.js
    allocateIntervals (2026-11-24): largest remainder against the ideal
    interval counts m[j] = n * run_len[j] / total, with a 0.75x-step
    guard that refuses an extra interval when it would push a run's gap
    below 0.75x the nominal step. The old rule (1 + floor((n - k) *
    run_len / total)) over-allocated short runs by ~1 interval (a
    1.18-step run got 2 nodes, 0.59x spacing). A run shorter than one
    step still gets exactly 1 node (its corner); its gap is then the
    corner-to-corner distance itself — geometrically forced.
    """
    k = len(run_len)
    m = [n * rl / total for rl in run_len]
    alloc = [max(1, int(math.floor(mj))) for mj in m]
    total_alloc = sum(alloc)
    # Largest fractional part first; ties by larger ideal count, then
    # run index, so the result is deterministic.
    order = sorted(range(k),
                   key=lambda j: (-(m[j] - math.floor(m[j])), -m[j], j))
    guard = 0.75
    while total_alloc < n:
        placed = False
        for j in order:
            if total_alloc >= n:
                break
            if alloc[j] + 1 <= m[j] / guard:
                alloc[j] += 1
                total_alloc += 1
                placed = True
        if not placed:
            # No run can take another interval under the guard: give
            # the rest to the longest runs.
            by_len = sorted(range(k), key=lambda j: -m[j])
            bi = 0
            while total_alloc < n:
                alloc[by_len[bi % k]] += 1
                total_alloc += 1
                bi += 1
    while total_alloc > n:
        worst, worst_excess = -1, float("-inf")
        for j in range(k):
            if alloc[j] > 1 and alloc[j] - m[j] > worst_excess:
                worst_excess = alloc[j] - m[j]
                worst = j
        if worst < 0:
            break  # every run is at 1; cannot remove more
        alloc[worst] -= 1
        total_alloc -= 1
    return alloc


def resample_closed_corners(poly, n, start_pt, threshold_deg=30.0):
    """Arclength resample that ALWAYS includes the polygon's sharp
    corners. Falls back to plain resampling when there are no corners
    or more corners than points. (Port of generated/fill_fix.py's
    resample_closed_corners, kept here so src/ stays self-contained.)
    """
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
    run_len = []
    for j in range(k):
        nxt = c_s[(j + 1) % k] + (total if j == k - 1 else 0)
        run_len.append(nxt - c_s[j])
    alloc = _allocate_intervals(run_len, total, n)
    sampled = []
    for j in range(k):
        for q in range(alloc[j]):
            s = c_s[j] + q * run_len[j] / alloc[j]
            sampled.append((s % total, _point_on_poly(poly, s)))
    s0 = _nearest_arclength(poly, start_pt)
    # Rotate so the node nearest the start point comes first. Ties are
    # exact on symmetric loops (the top-center start sits midway between
    # two samples), and the last-ulp float noise in s0 differs between
    # the JS and Python decoders, so a plain argmin flips the rotation
    # between them (life-buoy outline loop 5: 0.99u crosscheck dev).
    # Break near-ties (within 1e-9u, far below the step) toward the
    # smallest sampled index, which is identical in both decoders.
    dists = [min(abs(sampled[i][0] - s0),
                 total - abs(sampled[i][0] - s0)) for i in range(n)]
    best_d = min(dists)
    best = next(i for i in range(n) if dists[i] <= best_d + 1e-9)
    return [sampled[(best + i) % n][1] for i in range(n)]


def point_to_poly_distance(pt, poly):
    """Distance from a point to the nearest segment of a polygon."""
    best = float("inf")
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy
        if ln2 == 0:
            d2 = (pt[0] - x1) ** 2 + (pt[1] - y1) ** 2
        else:
            t = max(0.0, min(1.0, ((pt[0] - x1) * dx + (pt[1] - y1) * dy)
                              / ln2))
            d2 = (pt[0] - (x1 + t * dx)) ** 2 + (pt[1] - (y1 + t * dy)) ** 2
        best = min(best, d2)
    return math.sqrt(best)


def resample_error(poly, resampled):
    """Max distance from ORIGINAL polygon vertices to the resampled
    polyline (one-sided Hausdorff distance, SVG units).

    The direction matters: resampled points lie exactly ON the
    original polygon by construction (arclength sampling), so the
    reverse distance is trivially zero. What the resampler can lose
    is a sharp corner of the original — the original corner vertex
    then sits far from the resampled chord. That is the error this
    measures (the kite spar-crossing bug in generated/fill_fix.py was
    exactly this: a cut corner left an ink triangle in the fill).
    """
    if not resampled or len(resampled) < 3:
        return float("inf")
    return max(point_to_poly_distance(p, resampled) for p in poly)


# ---------------------------------------------------------------------------
# Per-icon analysis
# ---------------------------------------------------------------------------

def _is_dot_like(surface):
    if surface["holes"]:
        return False
    b = surface["bbox"]
    max_dim = max(b[2] - b[0], b[3] - b[1])
    return surface["area"] <= DOT_MAX_AREA and max_dim <= DOT_MAX_DIM


def analyze_icon(name, svg_text):
    """Decompose one icon SVG into surfaces. Returns a record dict."""
    rec = {"name": name, "ok": False, "failure": None, "warnings": [],
           "surfaces": [], "surface_count": 0, "total_holes": 0,
           "max_depth": None, "area_union": None, "area_shapes_sum": None,
           "dropped_slivers": 0, "xor_rel": None,
           "self_intersecting_shapes": 0}
    try:
        raw = analyze_raw_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"raw SVG analysis failed: {e}"
        return rec
    rec["shapes"] = sum(raw["kinds"].values())
    rec["kinds"] = raw["kinds"]
    rec["open_paths"] = raw["open_paths"]
    rec["closed_paths"] = raw["closed_paths"]
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"conversion failed: {e}"
        return rec
    paths = conv["paths"]
    rec["warnings"].extend(conv.get("warnings", []))
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        rec["failure"] = "conversion produced empty outlines"
        return rec
    rec["area_shapes_sum"] = round(sum(abs(p.area) for p in paths), 3)
    # Self-intersection diagnostic: a source shape whose simplify()
    # changes its contour count intersects itself (e.g. a figure-8
    # stroke) — the union resolves it, but the source topology is
    # ambiguous, so the decomposition of that shape is a choice the
    # boolean op made, not a fact of the drawing.
    for p in paths:
        try:
            before = len(list(p.contours))
            after = len(list(pathops.simplify(p).contours))
            if after != before:
                rec["self_intersecting_shapes"] += 1
        except Exception:  # noqa: BLE001 - diagnostic only
            pass
    if rec["self_intersecting_shapes"]:
        rec["warnings"].append(
            f"{rec['self_intersecting_shapes']} self-intersecting source "
            "shape(s): union resolved them")
    try:
        union, dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"union failed: {e}"
        return rec
    if union is None or union.bounds is None or union.area == 0:
        rec["failure"] = "union produced empty outlines"
        return rec
    rec["dropped_slivers"] = dropped
    if dropped:
        rec["warnings"].append(
            f"union dropped {dropped} sub-0.1u^2 sliver contour(s)")
    rec["area_union"] = round(abs(union.area), 3)
    # Sanity check against gross boolean failure (e.g. the union
    # returning a bounding box). The union area must be <= the sum of
    # shape areas mathematically, but simplify/fix_winding introduce
    # small numerical deviations (tag: +0.036%) — so the check is a
    # 1% relative bound, and the excess itself is recorded as a
    # diagnostic (see area_excess_rel in the summary).
    excess_rel = ((abs(union.area) - rec["area_shapes_sum"])
                  / max(rec["area_shapes_sum"], 1e-9))
    rec["area_excess_rel"] = round(excess_rel, 6)
    if excess_rel > 0.01:
        rec["failure"] = (
            f"union area {rec['area_union']} exceeds sum of shape areas "
            f"{rec['area_shapes_sum']} by {excess_rel:.2%} (boolean op "
            "produced ink)")
        return rec
    surfaces, problems = decompose(union)
    if problems:
        rec["failure"] = "decomposition failed: " + "; ".join(problems)
        return rec
    # Reconstruction check: rebuild the union from the surfaces and
    # XOR against the original union. The decomposition is only a
    # regrouping of contours, so this must be ~zero.
    try:
        rebuilt = surfaces_to_path(union, surfaces)
        xor = pathops.op(union, rebuilt, pathops.PathOp.XOR)
        xor_area = abs(xor.area) if xor is not None and xor.bounds else 0.0
        rec["xor_rel"] = round(xor_area / abs(union.area), 6)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"reconstruction check failed: {e}"
        return rec
    if rec["xor_rel"] > XOR_FAIL_REL:
        rec["failure"] = (
            f"decomposition mismatch: rebuilt surfaces differ from the "
            f"union by {rec['xor_rel']:.4f} relative area")
        return rec
    rec["max_depth"] = max(s["depth"] for s in surfaces)
    for s in surfaces:
        rec["surfaces"].append({
            "holes": len(s["holes"]),
            "area": round(s["area"], 3),
            "bbox": [round(v, 3) for v in s["bbox"]],
            "nodes": s["nodes"],
            "hole_nodes": s["hole_nodes"],
            "depth": s["depth"],
            "dot_like": _is_dot_like(s),
        })
    rec["surface_count"] = len(surfaces)
    rec["total_holes"] = sum(len(s["holes"]) for s in surfaces)
    rec["ok"] = True
    return rec


# ---------------------------------------------------------------------------
# Set-level driver + summary
# ---------------------------------------------------------------------------

def _analyze_job(job):
    name, path = job
    try:
        svg = open(path).read()
    except OSError as e:
        return {"name": name, "ok": False,
                "failure": f"cannot read SVG: {e}", "surfaces": []}
    try:
        return analyze_icon(name, svg)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "ok": False,
                "failure": f"analysis crashed: {e}", "surfaces": []}


def analyze_set(jobs, workers=4):
    """Analyze a list of (name, svg_path). Returns {name: record}."""
    records = {}
    with Pool(workers) as pool:
        for rec in pool.imap_unordered(_analyze_job, jobs, chunksize=8):
            records[rec["name"]] = rec
    return records


def summarize(records):
    """Aggregate {name: record} into counts + distributions."""
    from collections import Counter
    total = len(records)
    ok = [r for r in records.values() if r.get("ok")]
    failed = {n: r["failure"] for n, r in records.items()
              if not r.get("ok")}
    fail_reasons = Counter()
    for f in failed.values():
        fail_reasons[f.split(":")[0].split(" (")[0]] += 1
    surface_counts = Counter(r["surface_count"] for r in ok)
    hole_counts = Counter()
    surfaces_total = 0
    dot_like = 0
    islands = 0
    max_depths = Counter()
    for r in ok:
        surfaces_total += r["surface_count"]
        max_depths[r["max_depth"]] += 1
        for s in r["surfaces"]:
            hole_counts[s["holes"]] += 1
            if s["dot_like"]:
                dot_like += 1
            if s["depth"] > 0:
                islands += 1
    single = [r for r in ok if r["surface_count"] == 1]
    single_1hole = [r for r in single if r["total_holes"] == 1]
    single_0hole = [r for r in single if r["total_holes"] == 0]
    single_multi = [r for r in single if r["total_holes"] >= 2]
    # Donut claim, second reading: icons drawn as ONE source shape.
    one_shape = [r for r in ok if r["shapes"] == 1]
    one_shape_1surf_1hole = [r for r in one_shape
                             if r["surface_count"] == 1
                             and r["total_holes"] == 1]
    one_shape_1surf_0hole = [r for r in one_shape
                             if r["surface_count"] == 1
                             and r["total_holes"] == 0]
    one_shape_multi = [r for r in one_shape if r["surface_count"] > 1]
    # 0-hole surfaces: area histogram (for the dot threshold check).
    zero_hole_areas = sorted(round(s["area"], 2) for r in ok
                             for s in r["surfaces"] if s["holes"] == 0)
    warnings = Counter()
    slivers = 0
    self_int = 0
    max_excess = None
    max_xor = None
    for r in ok:
        slivers += r.get("dropped_slivers", 0)
        self_int += r.get("self_intersecting_shapes", 0)
        ex = r.get("area_excess_rel")
        if ex is not None:
            max_excess = ex if max_excess is None else max(max_excess, ex)
        xr = r.get("xor_rel")
        if xr is not None:
            max_xor = xr if max_xor is None else max(max_xor, xr)
        for w in r.get("warnings", []):
            warnings[w.split(":")[0].split(" (")[0]] += 1
    return {
        "total": total,
        "ok": len(ok),
        "failed": len(failed),
        "failures": dict(sorted(failed.items())),
        "fail_reasons": dict(fail_reasons),
        "surfaces_total": surfaces_total,
        "surfaces_per_icon": {str(k): v
                              for k, v in sorted(surface_counts.items())},
        "holes_per_surface": {str(k): v
                              for k, v in sorted(hole_counts.items())},
        "dot_like_surfaces": dot_like,
        "island_surfaces": islands,
        "max_depths": {str(k): v for k, v in sorted(max_depths.items())},
        "single_surface_icons": len(single),
        "single_surface_1hole": len(single_1hole),
        "single_surface_0hole": len(single_0hole),
        "single_surface_multi_hole": len(single_multi),
        "one_shape_icons": len(one_shape),
        "one_shape_1surf_1hole": len(one_shape_1surf_1hole),
        "one_shape_1surf_0hole": len(one_shape_1surf_0hole),
        "one_shape_multi_surface": len(one_shape_multi),
        "zero_hole_surface_areas_sorted": zero_hole_areas,
        "icons_dropping_slivers": sum(
            1 for r in ok if r.get("dropped_slivers")),
        "slivers_dropped_total": slivers,
        "icons_with_self_intersecting_shapes": sum(
            1 for r in ok if r.get("self_intersecting_shapes")),
        "self_intersecting_shapes_total": self_int,
        "warnings": dict(warnings),
        "max_area_excess_rel": max_excess,
        "max_xor_rel": max_xor,
    }


def main():
    ap = argparse.ArgumentParser(
        description="Decompose Lucide outline icons into topological "
                    "surfaces.")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=None,
                    help="output JSON path (default: dist/topology.json)")
    ap.add_argument("--names", nargs="*", default=None,
                    help="analyze only these icons (default: full set)")
    ap.add_argument("--icon-dir", default=None,
                    help="icon directory (default: "
                         "node_modules/lucide-static/icons)")
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    icon_dir = args.icon_dir or os.path.join(
        root, "node_modules", "lucide-static", "icons")
    out_path = args.out or os.path.join(root, "dist", "topology.json")
    if args.names:
        names = sorted(set(args.names))
    else:
        names = sorted(f[:-4] for f in os.listdir(icon_dir)
                       if f.endswith(".svg"))
    jobs = [(n, os.path.join(icon_dir, n + ".svg")) for n in names]
    print(f"analyzing {len(jobs)} icons with {args.workers} workers ...")
    records = analyze_set(jobs, workers=args.workers)
    summary = summarize(records)
    data = {"summary": summary,
            "records": {n: records[n] for n in sorted(records)}}
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")
    print(f"ok: {summary['ok']}/{summary['total']} "
          f"failed: {summary['failed']}")
    print(f"surfaces: {summary['surfaces_total']} total; "
          f"single-surface icons: {summary['single_surface_icons']} "
          f"({summary['single_surface_1hole']} 1-hole, "
          f"{summary['single_surface_0hole']} 0-hole, "
          f"{summary['single_surface_multi_hole']} multi-hole)")
    print(f"holes per surface: {summary['holes_per_surface']}")
    if summary["failed"]:
        print("failures:")
        for n, reason in summary["failures"].items():
            print(f"  {n}: {reason}")


if __name__ == "__main__":
    main()
