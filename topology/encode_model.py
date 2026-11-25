#!/usr/bin/env python3
"""Encode icon sets into the topological icon-model JSON format.

The encoder for the icon format (schema contract:
topology/model/sample-model.json — a 5-icon Lucide sample; the
renderer/animator/demo is built against the same schema in parallel).
This script generalizes the sample builder (/tmp/make_sample_model.py,
since lost) to full sets; --check-sample re-encodes the 5 sample icons
and diffs against sample-model.json to prove the code path matches.

Sets:
  lucide    outline masters for all 2,410 lucide-static icons;
            filled masters for the 1,810 lucide-extended *-filled icons;
            duotone colorings for the 1,602 icons in duotone-mapping.json.
            Outline critical values merged from dist/topology.json.
  phosphor  regular -> outline, fill -> filled, duotone -> coloring
            (1,512 icons; 256-grid normalized to 24-space at 0.09375x,
            per topology/analyze_phosphor.py). Wash geometry extracted
            for new-region/mixed colorings; line_xor_rel recorded.
  heroicons outline 24x24 (stroke) -> outline, solid 24x24 -> filled,
            mini solid 20x20 -> "solid-mini" (scaled 1.2x to 24-space).
            No duotone. Critical null.

Encoding pipeline per master (identical for every set/variant):
  convert.convert_svg -> scale paths -> build_font.union_paths ->
  topology.decompose -> flatten_contour_fixed (segment_length 0.05;
  a local copy of topology.flatten_contour with the closing-cubic
  bug fixed — see "Flatten bug" below) ->
  corner-preserving resample (src/topology.py resample_closed_corners),
  smallest n in [16,24,32,48,64,96,128,192,256] with resample error
  < 0.05u, top-center start point (topology/build_demo_data.py
  top_center_start), coordinates rounded to 2 decimals. Surfaces and
  holes in decompose order; pathops contour order/winding preserved.

Wash modes (Coloring.mode):
  hole-wash        all-voids / some-voids: wash = union of whole hole
                   voids; holes[] bits (coverage >= 0.9); no geometry.
  implied-closure  Phosphor new-region wash whose fill-ratio
                   (wash area / bbox area) is in [0.35, 0.62): the wash
                   closes an open band with a straight edge (arrowhead
                   triangles, caret triangles). Geometry stored.
  plate            Phosphor new-region wash with fill-ratio >= 0.70:
                   a compact backdrop (rect/disc/rounded-rect) behind
                   the mark. Geometry stored.
  new-region/mixed Phosphor new-region washes the fill-ratio proxy
                   cannot place (0.62-0.70 silhouettes, <0.35
                   multi-triangle/wave/slash washes) and all mixed
                   washes keep the wash_class as the mode; geometry
                   still stored. The proxy is PHOSPHOR.md section 4.4's
                   fill-ratio clustering; it declines rather than
                   mislabels.
  Lucide non-hole-wash colorings (1 new-region + 5 mixed, all skew
  artifacts per DUOTONE.md) use mode = wash_class with null geometry.

Flatten bug (found 2026-11-24, fixed locally here):
  src/topology.py flatten_contour misflattens a contour whose CLOSING
  segment is cubic: its wrap-around branch hardcodes the closing
  segment's type as "qcurve", so the two cubic control points are
  flattened as two quadratics through their implied midpoint — a
  wrong curve bulging outward by up to ~0.95u (Phosphor circle:
  flattened points reach r=10.70 vs the true r=9.75; the outlier is
  exactly the midpoint of the two cubic controls). The correct type
  is the start point's own point-pen type (SegmentToPointPen sets it
  to the closing segment's type on closePath; "qcurve" is only right
  for the all-off-curve case). src/topology.py must not be edited
  (task constraint), so this file carries flatten_contour_fixed — an
  otherwise identical copy with that one line fixed — and uses it for
  encoding and validation. The 5-icon sample model was built with the
  buggy version, so --check-sample reports the honest geometry diffs
  the fix causes on the sample icons (field names and nesting are
  unchanged). Note the brief's 15.4u^2 eye-filled calibration figure
  was itself inflated by this bug: eye-filled's flat-vs-stored XOR is
  0.57u^2 and the bulge accounts for nearly all of the curved-vs-
  stored 15.4u^2.

Fidelity validation (--validate, on by default after encoding):
  each encoded master is rebuilt from its stored points (M/L/Z per
  loop -> d_to_pathops) and XORed against the original union path.
  XOR area = (A-B) area + (B-A) area via two DIFFERENCE ops. Two
  booleans are computed: curved-vs-stored (the brief's metric, vs the
  original union) and flat-vs-stored (vs the 0.05u polyline the
  resampler sampled from). When they agree (within 5u^2), the areas
  agree (within 2u^2), and neither exceeds 5u^2, the curved number is
  reported. Otherwise BOTH booleans are distrusted — pathops
  DIFFERENCE can return the area sum for near-coincident shapes, the
  same failure TOPOLOGY.md section 14 attributes to the XOR op
  (heroicons x-circle/backspace: flat-vs-stored 42.2u^2 while the
  areas agree to 0.2u^2 and curved-vs-stored says 2.95/0.8; lucide
  square-arrow-right-enter: curved-vs-stored 241.7u^2 vs flat 0.63;
  Phosphor circle: fixed flat-vs-curved DIFFERENCE returns 427.8u^2
  while sampling says 0.84 — the closer the shapes, the likelier the
  failure, so both booleans can fail together on small icons and
  agree on the wrong huge number, hence the >5u^2 guard) — and the
  icon's XOR is arbitrated by point sampling (sampled_xor_area, a
  0.1u grid over the bbox, no booleans involved). Such icons are
  counted as DIFFERENCE artifacts with all three numbers recorded.
  Calibration: the 0.05u chord tolerance means XOR of a few u^2 is
  EXPECTED; the numbers are reported honestly, not chased to zero.

Outputs (topology/model/):
  {lucide,phosphor,heroicons}-model.json  (compact separators)
  {lucide,phosphor,heroicons}-model.js    (generated FROM the .json so
      the two cannot drift; the file:// demo loads these via <script>
      tags). Each .js registers on the shared registry the demo looks
      for first — window.TOPO_MODELS = window.TOPO_MODELS || {};
      window.TOPO_MODELS.<set> = {...}; — the same shape as
      topology/model/sample-model.js (window.TOPO_MODELS.sample),
      plus the bare window.<SET>_MODEL alias for convenience.

Usage:
  .venv/bin/python topology/encode_model.py [--sets lucide phosphor heroicons]
      [--workers N] [--check-sample] [--validate-only] [--no-validate]
"""
import argparse
import json
import math
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from build_font import union_paths
from convert import convert_svg, d_to_pathops
from topology import (decompose, resample_closed_corners,
                      resample_error, surfaces_to_path,
                      _corner_indices, _nearest_arclength, _point_on_poly,
                      _flatten_cubic, _flatten_quad)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(ROOT, "topology")
MODEL_DIR = os.path.join(TOPO_DIR, "model")

N_CANDIDATES = [16, 24, 32, 48, 64, 96, 128, 192, 256]
ERR_TOL = 0.05      # max resample error, SVG units (sample-model threshold)
FLATTEN_U = 0.05    # flatten segment length, SVG units
COVER_TOL = 0.90    # a hole counts as washed above this coverage
XOR_FAIL_REL = 0.001  # decompose rebuild check (same as src/topology.py)
PHOSPHOR_SCALE = 24.0 / 256.0   # 0.09375x (analyze_phosphor.py)
MINI_SCALE = 24.0 / 20.0        # 1.2x (heroicons 20 -> 24 space)

# Fill-ratio bands for the Phosphor new-region mode split (PHOSPHOR.md
# section 4.4 proxy: triangle washes cluster at 0.4-0.6, plates at
# >= 0.70; measured on the 389 new-region/mixed icons, the triangle
# cluster is 0.35-0.62 and the compact cluster starts at 0.70).
TRIANGLE_BAND = (0.35, 0.62)
PLATE_MIN = 0.70


# ---------------------------------------------------------------------------
# Loop resampling (build_demo_data.py top_center_start / choose_n, per loop)
# ---------------------------------------------------------------------------

def top_center_start(poly):
    """Start point: the loop point nearest to (bbox center x, bbox min y).

    A start-point rule defined the same way on every loop (unlike the
    raw contour start, which is arbitrary). Copied from
    topology/build_demo_data.py.
    """
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    cx = (min(xs) + max(xs)) / 2.0
    return _point_on_poly(poly, _nearest_arclength(poly, (cx, min(ys))))


def resample_loop(poly):
    """Resample one flattened loop to its node count.

    Smallest n in N_CANDIDATES whose corner-preserving resample is
    within ERR_TOL; falls back to the largest candidate. Returns
    (points rounded to 2 decimals, n, measured error).
    """
    cache = _poly_cache(poly)
    corners = _corner_indices(poly)
    start = top_center_start(poly)
    for n in N_CANDIDATES:
        rs = _resample_closed_corners_fast(poly, n, start, cache, corners)
        # Selection only needs max-error < tol: early-exit on the first
        # vertex that exceeds it (identical selection, much faster).
        if _resample_error_fast(poly, rs, early_exit=ERR_TOL) < ERR_TOL:
            err = _resample_error_fast(poly, rs)
            return ([[round(x, 2), round(y, 2)] for x, y in rs], n, err)
    rs = _resample_closed_corners_fast(poly, N_CANDIDATES[-1], start,
                                       cache, corners)
    err = _resample_error_fast(poly, rs)
    return ([[round(x, 2), round(y, 2)] for x, y in rs],
            N_CANDIDATES[-1], err)


# ---------------------------------------------------------------------------
# Fast resampling (same math as src/topology.py, cached arclength)
#
# The library resample_closed_corners / resample_error recompute the
# polygon's segment lengths on every point lookup (O(len) per sample,
# O(len*n) per error check with redundant per-pair arithmetic), which
# makes complex icons take seconds per loop. These versions cache the
# cumulative arclength once per loop, binary-search the segment, and
# precompute the resampled segments for the error check. The arithmetic
# is the same, in the same order, so results match the library to float
# noise (verified: /tmp/equiv_test.py compares the fast path against
# the library path loop-for-loop on sampled icons — 0 mismatches.
# --check-sample no longer diffs 0 against sample-model.json, but that
# is the flatten fix, not the resampler: the sample was built with the
# buggy topology.flatten_contour, and the fixed flatten changes
# geometry on closing-cubic contours only.)
# ---------------------------------------------------------------------------

def _poly_cache(poly):
    """(seg_lens, cumulative arclength, total) for a closed polygon.

    Segment lengths via math.hypot, cumulative sums left-to-right —
    exactly topology._seg_lengths + sum(), so total is bit-identical
    to the library's.
    """
    lens = [math.hypot(x2 - x1, y2 - y1)
            for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1])]
    acc = [0.0]
    for ln in lens:
        acc.append(acc[-1] + ln)
    return lens, acc, acc[-1]


def _point_on_poly_fast(poly, cache, s):
    """Point at arclength s (mod total) — topology._point_on_poly.

    Bit-identical to the library: the same sequential walk over the
    same segment lengths, in the same order — only the lengths are
    cached instead of recomputed (with hypot) on every call. (A
    bisect over cumulative sums is faster but accumulates float error
    differently, flipping 2-decimal rounding on ~1.6% of loops.)
    """
    lens, _acc, total = cache
    s %= total
    for (x1, y1), (x2, y2), ln in zip(poly, poly[1:] + poly[:1], lens):
        if s <= ln:
            t = s / ln if ln else 0.0
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
        s -= ln
    return poly[0]


def _nearest_arclength_fast(poly, pt):
    """Arclength of the poly point nearest pt — topology._nearest_arclength.

    Replicates the library loop exactly (math.sqrt per segment for the
    accumulation), only the segment lengths are reused across calls
    via the caller's cache where the library recomputes them.
    """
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


def _resample_closed_fast(poly, n, start_pt, cache):
    """Arclength resample — topology.resample_closed."""
    _lens, _acc, total = cache
    s0 = _nearest_arclength_fast(poly, start_pt)
    return [_point_on_poly_fast(poly, cache, s0 + k * total / n)
            for k in range(n)]


def _allocate_intervals(run_len, total, n):
    """Node counts per corner-to-corner run — topology._allocate_intervals
    (same math; this copy uses the caller's cached arclength)."""
    k = len(run_len)
    m = [n * rl / total for rl in run_len]
    alloc = [max(1, int(math.floor(mj))) for mj in m]
    total_alloc = sum(alloc)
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
            break
        alloc[worst] -= 1
        total_alloc -= 1
    return alloc


def _resample_closed_corners_fast(poly, n, start_pt, cache, corners):
    """Corner-preserving resample — topology.resample_closed_corners,
    with cached arclength and caller-supplied corner indices."""
    _lens, acc, total = cache
    if not corners or len(corners) > n:
        return _resample_closed_fast(poly, n, start_pt, cache)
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
            sampled.append((s % total, _point_on_poly_fast(poly, cache, s)))
    s0 = _nearest_arclength_fast(poly, start_pt)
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


def _resample_error_fast(poly, resampled, early_exit=None):
    """Max distance from ORIGINAL vertices to the resampled polyline —
    topology.resample_error. With early_exit set, returns as soon as
    any vertex exceeds it (the returned value is still > early_exit,
    so tol-comparisons are identical; pass None for the exact max).

    Segment geometry of the resampled polyline is precomputed once
    instead of per (vertex, segment) pair; distances are compared
    squared and sqrt'd once at the end (monotone, same max).
    """
    if not resampled or len(resampled) < 3:
        return float("inf")
    segs = []
    for (x1, y1), (x2, y2) in zip(resampled, resampled[1:] + resampled[:1]):
        dx, dy = x2 - x1, y2 - y1
        segs.append((x1, y1, dx, dy, dx * dx + dy * dy))
    limit2 = early_exit * early_exit if early_exit is not None else None
    best2 = 0.0
    for px, py in poly:
        d2 = float("inf")
        for x1, y1, dx, dy, ln2 in segs:
            if ln2 == 0:
                dd = (px - x1) ** 2 + (py - y1) ** 2
            else:
                t = ((px - x1) * dx + (py - y1) * dy) / ln2
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
                ddx, ddy = px - (x1 + t * dx), py - (y1 + t * dy)
                dd = ddx * ddx + ddy * ddy
            if dd < d2:
                d2 = dd
        if d2 > best2:
            best2 = d2
            if limit2 is not None and best2 > limit2:
                return math.sqrt(best2)
    return math.sqrt(best2)


# ---------------------------------------------------------------------------
# Master encoding
# ---------------------------------------------------------------------------

def scale_path(p, s):
    """Return a copy of pathops path p scaled by s (no-op at 1.0)."""
    if s == 1.0:
        return p
    return p.transform(s, 0, 0, s, 0, 0)


def _decompose_with_test_points(path, test_points):
    """Local copy of topology.decompose using caller-supplied test
    points (one per contour) instead of each contour's first point.

    Only used by the tangent-contour fallback in
    decompose_with_fallback; the standard path always goes through
    topology.decompose unchanged.
    """
    contours = list(path.contours)
    depths = []
    for i, c in enumerate(contours):
        pt = test_points[i]
        depths.append(sum(1 for j, d in enumerate(contours)
                          if j != i and d.contains(pt)))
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
            pt = test_points[i]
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
    assigned = sum(1 + len(s["holes"]) for s in surfaces)
    if assigned != len(contours):
        problems.append(
            f"contour accounting mismatch: {assigned} assigned of "
            f"{len(contours)}")
    return surfaces, problems


def _single_contour_path(contour):
    """A pathops path holding just one contour of a unioned path."""
    p = pathops.Path()
    p.addPath(contour)
    return p


def _region_inside(inner, outer):
    """True if contour-region `inner` lies strictly inside `outer`.

    Boolean test: (inner - outer) empty and (outer - inner) non-empty.
    Exact where point containment is not: contours sharing a vertex
    (heroicons square-3-stack-3d, arrow-down-on-square-stack; Phosphor
    exclude washes) corrupt the first-point test because contains()
    answers True for the shared vertex, so two contours each claim the
    other contains them. Shared boundaries have zero area, so the
    difference test classifies touching contours correctly. The 1e-6
    epsilon is far below the 0.1u^2 sliver floor union_paths enforces.
    """
    diff = pathops.op(inner, outer, pathops.PathOp.DIFFERENCE)
    if diff is not None and diff.bounds is not None \
            and abs(diff.area) > 1e-6:
        return False
    rest = pathops.op(outer, inner, pathops.PathOp.DIFFERENCE)
    return rest is not None and rest.bounds is not None \
        and abs(rest.area) > 1e-6


def _decompose_boolean(path):
    """Decompose via pairwise boolean nesting (exact, O(n^2) ops).

    Same surface/hole assignment as topology.decompose, but nesting
    comes from region containment instead of first-point containment.
    Only used when the point tests fail (shared-vertex contours).
    """
    contours = list(path.contours)
    singles = [_single_contour_path(c) for c in contours]
    n = len(contours)
    inside = [[False] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                inside[i][j] = _region_inside(singles[i], singles[j])
    depths = [sum(row) for row in inside]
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
            parents = [j for j in range(n)
                       if depths[j] == d - 1 and inside[i][j]]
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
    assigned = sum(1 + len(s["holes"]) for s in surfaces)
    if assigned != len(contours):
        problems.append(
            f"contour accounting mismatch: {assigned} assigned of "
            f"{len(contours)}")
    return surfaces, problems


def decompose_with_fallback(path):
    """topology.decompose, with two fallbacks for shared-vertex contours.

    A unioned path can carry contours sharing a vertex with their
    parent (Phosphor graduation-cap / hand-withdraw fills: the tassel
    sliver touches the cap at exactly one point; heroicons
    square-3-stack-3d: stacked squares share vertices), so the
    first-point containment test finds no parent. Level 1 retries with
    each contour's test point nudged 1e-4u toward its centroid. Level 2
    recomputes nesting by pairwise boolean region containment (exact).
    Returns (surfaces, problems, fallback_kind) where fallback_kind is
    None, "nudge", or "boolean".
    """
    surfaces, problems = decompose(path)
    if not problems:
        return surfaces, problems, None
    contours = list(path.contours)
    nudged = []
    for c in contours:
        pts = c.points
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        x0, y0 = pts[0]
        dx, dy = cx - x0, cy - y0
        ln = math.hypot(dx, dy) or 1.0
        nudged.append((x0 + dx / ln * 1e-4, y0 + dy / ln * 1e-4))
    surfaces2, problems2 = _decompose_with_test_points(path, nudged)
    if not problems2:
        return surfaces2, problems2, "nudge"
    surfaces3, problems3 = _decompose_boolean(path)
    if not problems3:
        return surfaces3, problems3, "boolean"
    return surfaces, problems, None


# ---------------------------------------------------------------------------
# Flattening (local fixed copy of src/topology.py flatten_contour)
# ---------------------------------------------------------------------------

def flatten_contour_fixed(contour, segment_length=0.05):
    """Flatten one pathops contour to a polygon (list of (x, y)).

    Identical to topology.flatten_contour except for ONE line: the
    wrap-around branch below. The library version hardcodes the
    closing segment's type as "qcurve"::

        end, etyp = start, "qcurve"

    which misflattens any contour whose closing segment is CUBIC:
    the two cubic controls are flattened as two quadratics through
    their implied midpoint, a wrong curve bulging outward by up to
    ~0.95u (Phosphor circle:outline: flattened points reach r=10.70
    vs the true r=9.75; the outlier is exactly the midpoint of the
    two cubic controls). The correct type is the start point's own
    point-pen type: in the point-pen protocol a point's type names
    the segment ENDING at it, and fontTools' SegmentToPointPen
    .closePath sets the first point's type to the closing segment's
    type when the last point duplicates the first, and to "line" for
    an implied closing line (in which case trailing off-curve points
    can only be quads — a cubic always carries an explicit endpoint
    — so the quad branch is still right). "qcurve" remains correct
    only for the all-off-curve case (first_on is None).
    src/topology.py must not be edited (task constraint), so the fix
    lives here; the sample model was built with the buggy version,
    so --check-sample reports the honest geometry diffs the fix
    causes on the sample icons.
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
                # THE FIX: the closing segment's type is the start
                # point's own point-pen type (see docstring), not
                # always "qcurve".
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


def encode_master_from_union(union):
    """Encode one unioned pathops path as a Master.

    Returns (master, stats, error). master["critical"] is None here;
    callers that have critical values merge them in.
    """
    stats = {"max_resample_err": 0.0, "nodes": [], "used_fallback": False,
             "fallback_kind": None}
    surfaces, problems, fallback_kind = decompose_with_fallback(union)
    if problems:
        return None, stats, "decomposition failed: " + "; ".join(problems)
    stats["used_fallback"] = fallback_kind is not None
    stats["fallback_kind"] = fallback_kind
    # Reconstruction check (same as topology.analyze_icon): the
    # decomposition is only a regrouping of contours, so rebuilding
    # the union from the surfaces must match to ~zero.
    try:
        rebuilt = surfaces_to_path(union, surfaces)
        xor = pathops.op(union, rebuilt, pathops.PathOp.XOR)
        xor_area = abs(xor.area) if xor is not None and xor.bounds else 0.0
        xor_rel = xor_area / abs(union.area)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, stats, f"reconstruction check failed: {e}"
    if xor_rel > XOR_FAIL_REL:
        return None, stats, (
            f"decomposition mismatch: rebuilt surfaces differ from the "
            f"union by {xor_rel:.4f} relative area")
    contours = list(union.contours)
    out_surfaces = []
    for s in surfaces:
        outer_poly = flatten_contour_fixed(contours[s["outer"]], FLATTEN_U)
        if len(outer_poly) < 3:
            return None, stats, "degenerate outer contour"
        outer_pts, n, err = resample_loop(outer_poly)
        stats["max_resample_err"] = max(stats["max_resample_err"], err)
        stats["nodes"].append(n)
        holes = []
        for h in s["holes"]:
            hpoly = flatten_contour_fixed(contours[h], FLATTEN_U)
            if len(hpoly) < 3:
                return None, stats, "degenerate hole contour"
            hpts, n, err = resample_loop(hpoly)
            stats["max_resample_err"] = max(stats["max_resample_err"], err)
            stats["nodes"].append(n)
            holes.append(hpts)
        out_surfaces.append({"outer": outer_pts, "holes": holes,
                             "depth": s["depth"]})
    stats["area_union"] = round(abs(union.area), 3)
    stats["surface_count"] = len(out_surfaces)
    stats["total_holes"] = sum(len(s["holes"]) for s in out_surfaces)
    return {"surfaces": out_surfaces, "critical": None}, stats, None


def encode_master_from_svg(svg_text, scale=1.0):
    """convert -> scale -> union -> encode. Returns (master, stats, err)."""
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, {}, f"conversion failed: {e}"
    paths = [scale_path(p, scale) for p in conv["paths"]]
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        return None, {}, "conversion produced empty outlines"
    try:
        union, _dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, {}, f"union failed: {e}"
    if union is None or union.bounds is None or union.area == 0:
        return None, {}, "union produced empty outlines"
    return encode_master_from_union(union)


def master_union_from_svg(svg_text, scale=1.0):
    """The original union path for one SVG (fidelity-validation input)."""
    conv = convert_svg(svg_text)
    paths = [scale_path(p, scale) for p in conv["paths"]]
    union, _dropped = union_paths(paths)
    return union


# ---------------------------------------------------------------------------
# Colorings
# ---------------------------------------------------------------------------

def flat_hole_parents(master):
    """Surface index per hole, flat in decompose order (surface-major)."""
    parents = []
    for si, s in enumerate(master["surfaces"]):
        parents.extend([si] * len(s["holes"]))
    return parents


def hole_bits_and_verify(name, rec, outline_master):
    """Hole wash bits from hole_coverages, with parent-order verification.

    The flat hole order in the mapping must equal the decompose order
    of the encoded outline master (same surface-major order, same
    parents), and the washed-bit count must equal washed_holes.
    Returns (bits, error).
    """
    cov = rec.get("hole_coverages") or []
    parents = flat_hole_parents(outline_master)
    if len(cov) != len(parents):
        return None, (
            f"duotone verify: {len(cov)} hole_coverages vs "
            f"{len(parents)} holes in the encoded outline")
    if [h["parent"] for h in cov] != parents:
        return None, "duotone verify: hole parent order != decompose order"
    bits = [h["coverage"] >= COVER_TOL for h in cov]
    if sum(bits) != rec.get("washed_holes"):
        return None, (
            f"duotone verify: {sum(bits)} washed bits vs "
            f"washed_holes={rec.get('washed_holes')}")
    return bits, None


def encode_coloring_lucide(name, rec, outline_master):
    """Lucide duotone coloring from a duotone-mapping.json record."""
    bits, err = hole_bits_and_verify(name, rec, outline_master)
    if err:
        return None, err
    wc = rec["wash_class"]
    mode = "hole-wash" if wc in ("all-voids", "some-voids") else wc
    coloring = {
        "base": "outline",
        "mode": mode,
        "wash_class": wc,
        "best_rule": rec.get("best_rule"),
        "holes": bits,
        "wash_geometry": None,
    }
    return coloring, None


def phosphor_wash_mode(wash_class, fill_ratio):
    """Mode for a Phosphor new-region/mixed wash (see module docstring)."""
    if wash_class in ("all-voids", "some-voids"):
        return "hole-wash"
    if wash_class == "mixed":
        return "mixed"
    lo, hi = TRIANGLE_BAND
    if lo <= fill_ratio < hi:
        return "implied-closure"
    if fill_ratio >= PLATE_MIN:
        return "plate"
    return wash_class  # proxy declines: silhouette / multi-triangle / slash


def encode_wash_geometry(wash_union):
    """Decompose a wash union into resampled loops.

    Returns (wash_geometry, fill_ratio, max_err, error). Loops are
    surface-major (outer then its holes, surfaces in decompose order),
    resampled with the same pipeline as master loops; pathops contour
    winding is preserved, so the loops fill correctly under nonzero.
    """
    from analyze_duotone import parea
    b = wash_union.bounds
    bbox_area = (b[2] - b[0]) * (b[3] - b[1])
    fill_ratio = parea(wash_union) / bbox_area if bbox_area else 0.0
    master, stats, err = encode_master_from_union(wash_union)
    if err:
        return None, fill_ratio, 0.0, f"wash geometry: {err}"
    loops = []
    for s in master["surfaces"]:
        loops.append(s["outer"])
        loops.extend(s["holes"])
    return {"loops": loops}, fill_ratio, stats["max_resample_err"], None


def encode_coloring_phosphor(name, rec, duo_svg_text, outline_master):
    """Phosphor duotone coloring from a phosphor-duotone-mapping record.

    Hole bits as in Lucide; wash geometry extracted from the duotone
    SVG's wash elements (fill + opacity < 1) for new-region/mixed
    colorings; line_xor_rel recorded (6.6% of Phosphor icons have a
    redrawn duotone line — the renderer uses the base line for v1).
    Returns (coloring, info, error) where info carries wash stats.
    """
    from analyze_phosphor import (region_from_els_scaled,
                                  split_duotone_phosphor)
    bits, err = hole_bits_and_verify(name, rec, outline_master)
    if err:
        return None, {}, err
    wc = rec["wash_class"]
    info = {"wash_geometry_loops": 0, "wash_fill_ratio": None,
            "wash_extraction_failed": False}
    coloring = {
        "base": "outline",
        "mode": None,  # set below
        "wash_class": wc,
        "best_rule": rec.get("best_rule"),
        "holes": bits,
        "wash_geometry": None,
        "line_xor_rel": rec.get("line_xor_rel"),
    }
    if wc in ("all-voids", "some-voids"):
        coloring["mode"] = "hole-wash"
        return coloring, info, None
    # New-region / mixed: extract the wash geometry from the duotone SVG.
    try:
        wash_els, _line_els, _info, root_attrs = \
            split_duotone_phosphor(duo_svg_text)
        wash = region_from_els_scaled(wash_els, root_attrs) \
            if wash_els else None
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        wash = None
        wash_err = f"wash split/convert failed: {e}"
    else:
        wash_err = None
        if wash is None or wash.bounds is None or wash.area == 0:
            wash_err = "wash region empty"
    if wash_err:
        coloring["mode"] = phosphor_wash_mode(wc, 0.0) \
            if wc == "mixed" else wc
        # Mode without geometry: the fill-ratio classifier needs the
        # wash shape, so an extraction failure falls back to the
        # wash_class itself (mixed stays mixed either way).
        info["wash_extraction_failed"] = True
        info["wash_error"] = wash_err
        return coloring, info, None
    geometry, fill_ratio, max_err, geo_err = encode_wash_geometry(wash)
    info["wash_fill_ratio"] = round(fill_ratio, 3)
    if geo_err:
        coloring["mode"] = wc
        info["wash_extraction_failed"] = True
        info["wash_error"] = geo_err
        return coloring, info, None
    coloring["mode"] = phosphor_wash_mode(wc, fill_ratio)
    coloring["wash_geometry"] = geometry
    info["wash_geometry_loops"] = len(geometry["loops"])
    info["wash_max_resample_err"] = round(max_err, 4)
    return coloring, info, None


# ---------------------------------------------------------------------------
# Per-set inventories + jobs
# ---------------------------------------------------------------------------

def _read(path):
    with open(path) as f:
        return f.read()


def _pkg_version(pkg_path):
    with open(os.path.join(pkg_path, "package.json")) as f:
        return json.load(f)["version"]


LUCIDE_OUTLINE_DIR = os.path.join(
    ROOT, "node_modules", "lucide-static", "icons")
LUCIDE_EXT_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
PHOSPHOR_DIR = os.path.join(
    ROOT, "node_modules", "@phosphor-icons", "core", "assets")
HEROICONS_DIR = os.path.join(ROOT, "node_modules", "heroicons")

SAMPLE_NAMES = ["heart", "eye", "home", "aperture", "lock"]


def lucide_inventory():
    outline = sorted(f[:-4] for f in os.listdir(LUCIDE_OUTLINE_DIR)
                     if f.endswith(".svg"))
    filled = sorted(f[:-len("-filled.svg")]
                    for f in os.listdir(LUCIDE_EXT_DIR)
                    if f.endswith("-filled.svg"))
    with open(os.path.join(TOPO_DIR, "duotone-mapping.json")) as f:
        duo = json.load(f)["records"]
    with open(os.path.join(ROOT, "dist", "topology.json")) as f:
        topo = json.load(f)["records"]
    return outline, set(filled), duo, topo


def phosphor_inventory():
    reg = os.path.join(PHOSPHOR_DIR, "regular")
    duo_d = os.path.join(PHOSPHOR_DIR, "duotone")
    fil = os.path.join(PHOSPHOR_DIR, "fill")
    names = sorted(f[:-4] for f in os.listdir(reg) if f.endswith(".svg"))
    duo_names = set(f[:-len("-duotone.svg")] for f in os.listdir(duo_d)
                    if f.endswith("-duotone.svg"))
    fil_names = set(f[:-len("-fill.svg")] for f in os.listdir(fil)
                    if f.endswith("-fill.svg"))
    with open(os.path.join(TOPO_DIR,
                           "phosphor-duotone-mapping.json")) as f:
        duo = json.load(f)["records"]
    return names, duo_names, fil_names, duo


def heroicons_inventory():
    out = os.path.join(HEROICONS_DIR, "24", "outline")
    sol = os.path.join(HEROICONS_DIR, "24", "solid")
    mini = os.path.join(HEROICONS_DIR, "20", "solid")
    o = sorted(f[:-4] for f in os.listdir(out) if f.endswith(".svg"))
    s = set(f[:-4] for f in os.listdir(sol) if f.endswith(".svg"))
    m = set(f[:-4] for f in os.listdir(mini) if f.endswith(".svg"))
    return o, s, m


def _lucide_critical(topo_rec):
    """Merge the critical block from a dist/topology.json record."""
    c = topo_rec.get("critical") or {}
    return {
        "delta_max_u": c.get("delta_max_topo_u"),
        "delta_binding": c.get("delta_max_binding"),
        "delta_vis_u": c.get("delta_vis_topo_u"),
        "delta_predicted_u": c.get("delta_predicted_u"),
        "deaths": c.get("opsz_schedule"),
    }


def _encode_lucide_job(job):
    name, filled_names, duo_rec, topo_rec = job
    out = {"name": name, "icon": None, "failures": [], "stats": {},
           "duotone": None}
    try:
        svg = _read(os.path.join(LUCIDE_OUTLINE_DIR, name + ".svg"))
    except OSError as e:
        out["failures"].append(f"outline: cannot read SVG: {e}")
        return out
    master, stats, err = encode_master_from_svg(svg)
    if err:
        out["failures"].append(f"outline: {err}")
        return out
    master["critical"] = _lucide_critical(topo_rec) if topo_rec else None
    out["stats"]["outline"] = stats
    variants = {"outline": master}
    if name in filled_names:
        try:
            fsvg = _read(os.path.join(LUCIDE_EXT_DIR,
                                      name + "-filled.svg"))
        except OSError as e:
            out["failures"].append(f"filled: cannot read SVG: {e}")
        else:
            fmaster, fstats, ferr = encode_master_from_svg(fsvg)
            if ferr:
                out["failures"].append(f"filled: {ferr}")
            else:
                variants["filled"] = fmaster
                out["stats"]["filled"] = fstats
    if duo_rec is not None and duo_rec.get("ok"):
        coloring, cerr = encode_coloring_lucide(name, duo_rec, master)
        if cerr:
            out["failures"].append(f"duotone: {cerr}")
        else:
            variants["duotone"] = coloring
            out["duotone"] = {"mode": coloring["mode"],
                              "wash_class": coloring["wash_class"]}
    out["icon"] = {"variants": variants}
    return out


def _encode_phosphor_job(job):
    name, duo_rec = job
    out = {"name": name, "icon": None, "failures": [], "stats": {},
           "duotone": None}
    reg_dir = os.path.join(PHOSPHOR_DIR, "regular")
    fil_dir = os.path.join(PHOSPHOR_DIR, "fill")
    duo_dir = os.path.join(PHOSPHOR_DIR, "duotone")
    try:
        svg = _read(os.path.join(reg_dir, name + ".svg"))
    except OSError as e:
        out["failures"].append(f"outline: cannot read SVG: {e}")
        return out
    master, stats, err = encode_master_from_svg(svg, PHOSPHOR_SCALE)
    if err:
        out["failures"].append(f"outline: {err}")
        return out
    out["stats"]["outline"] = stats
    variants = {"outline": master}
    try:
        fsvg = _read(os.path.join(fil_dir, name + "-fill.svg"))
    except OSError as e:
        out["failures"].append(f"filled: cannot read SVG: {e}")
    else:
        fmaster, fstats, ferr = encode_master_from_svg(fsvg, PHOSPHOR_SCALE)
        if ferr:
            out["failures"].append(f"filled: {ferr}")
        else:
            variants["filled"] = fmaster
            out["stats"]["filled"] = fstats
    if duo_rec is not None and duo_rec.get("ok"):
        try:
            dsvg = _read(os.path.join(duo_dir, name + "-duotone.svg"))
        except OSError as e:
            out["failures"].append(f"duotone: cannot read SVG: {e}")
        else:
            coloring, info, cerr = encode_coloring_phosphor(
                name, duo_rec, dsvg, master)
            if cerr:
                out["failures"].append(f"duotone: {cerr}")
            else:
                variants["duotone"] = coloring
                out["duotone"] = {
                    "mode": coloring["mode"],
                    "wash_class": coloring["wash_class"],
                    "line_xor_rel": coloring["line_xor_rel"],
                    "wash_geometry_loops": info.get("wash_geometry_loops"),
                    "wash_extraction_failed": info.get(
                        "wash_extraction_failed", False),
                    "wash_error": info.get("wash_error"),
                }
    out["icon"] = {"variants": variants}
    return out


def _encode_heroicons_job(job):
    name = job
    out = {"name": name, "icon": None, "failures": [], "stats": {}}
    specs = [
        ("outline", os.path.join(HEROICONS_DIR, "24", "outline",
                                 name + ".svg"), 1.0),
        ("filled", os.path.join(HEROICONS_DIR, "24", "solid",
                                name + ".svg"), 1.0),
        ("solid-mini", os.path.join(HEROICONS_DIR, "20", "solid",
                                    name + ".svg"), MINI_SCALE),
    ]
    variants = {}
    for key, path, scale in specs:
        try:
            svg = _read(path)
        except OSError as e:
            out["failures"].append(f"{key}: cannot read SVG: {e}")
            continue
        master, stats, err = encode_master_from_svg(svg, scale)
        if err:
            out["failures"].append(f"{key}: {err}")
            continue
        variants[key] = master
        out["stats"][key] = stats
    if "outline" not in variants:
        return out
    out["icon"] = {"variants": variants}
    return out


# ---------------------------------------------------------------------------
# Assembly + writing
# ---------------------------------------------------------------------------

def build_set(set_name, workers, names=None):
    """Encode one set. Returns (model_dict, report_dict)."""
    report = {"failures": {}, "modes": {}, "wash_classes": {},
              "wash_extraction_failures": [], "max_resample_err": 0.0,
              "max_resample_err_icon": None, "variant_counts": {},
              "fallback_icons": [], "line_xor_gt_001": 0,
              "partial_hole_icons": []}
    icons = {}
    if set_name == "lucide":
        outline, filled, duo, topo = lucide_inventory()
        use = sorted(set(names)) if names else outline
        jobs = [(n, filled, duo.get(n), topo.get(n)) for n in use]
        fn = _encode_lucide_job
        sources = {"outline": "lucide-static 1.77.0",
                   "filled": "lucide-extended (Lucide 1.73.0)",
                   "duotone": "lucide-extended (Lucide 1.73.0)"}
    elif set_name == "phosphor":
        names_all, duo_names, fil_names, duo = phosphor_inventory()
        use = sorted(set(names)) if names else names_all
        jobs = [(n, duo.get(n)) for n in use]
        fn = _encode_phosphor_job
        ver = _pkg_version(os.path.join(ROOT, "node_modules",
                                        "@phosphor-icons", "core"))
        sources = {"outline": f"@phosphor-icons/core {ver} (regular)",
                   "filled": f"@phosphor-icons/core {ver} (fill)",
                   "duotone": f"@phosphor-icons/core {ver} (duotone)"}
    elif set_name == "heroicons":
        names_all, _s, _m = heroicons_inventory()
        use = sorted(set(names)) if names else names_all
        jobs = list(use)
        fn = _encode_heroicons_job
        ver = _pkg_version(os.path.join(ROOT, "node_modules", "heroicons"))
        sources = {"outline": f"heroicons {ver} (24/outline)",
                   "filled": f"heroicons {ver} (24/solid)",
                   "solid-mini": f"heroicons {ver} (20/solid)"}
    else:
        raise ValueError(f"unknown set {set_name}")
    print(f"[{set_name}] encoding {len(jobs)} icons "
          f"with {workers} workers ...")
    results = []
    with Pool(workers) as pool:
        for i, res in enumerate(pool.imap_unordered(fn, jobs, chunksize=8)):
            results.append(res)
            if (i + 1) % 500 == 0:
                print(f"  ... {i + 1}/{len(jobs)}")
    for res in results:
        name = res["name"]
        if res["failures"]:
            report["failures"][name] = res["failures"]
        if res["icon"] is None:
            continue
        icons[name] = res["icon"]
        for vkey, st in res["stats"].items():
            report["variant_counts"][vkey] = \
                report["variant_counts"].get(vkey, 0) + 1
            if st.get("max_resample_err", 0) > report["max_resample_err"]:
                report["max_resample_err"] = st["max_resample_err"]
                report["max_resample_err_icon"] = f"{name}:{vkey}"
            if st.get("used_fallback"):
                report["fallback_icons"].append(
                    f"{name}:{vkey}({st.get('fallback_kind')})")
        if res.get("duotone"):
            d = res["duotone"]
            report["modes"][d["mode"]] = report["modes"].get(d["mode"], 0) + 1
            wc = d["wash_class"]
            report["wash_classes"][wc] = \
                report["wash_classes"].get(wc, 0) + 1
            report["variant_counts"]["duotone"] = \
                report["variant_counts"].get("duotone", 0) + 1
            if d.get("line_xor_rel") is not None \
                    and d["line_xor_rel"] > 0.01:
                report["line_xor_gt_001"] += 1
            if d.get("wash_extraction_failed"):
                report["wash_extraction_failures"].append(
                    (name, d.get("wash_error")))
    model = {"format": "topo-icon-model", "version": 1, "grid": 24,
             "sources": sources,
             "icons": {n: icons[n] for n in sorted(icons)}}
    report["icons"] = len(icons)
    report["jobs"] = len(jobs)
    return model, report


def write_model(set_name, model):
    """Write the compact .json and the .js wrapper (generated FROM the
    .json file, so the two cannot drift). Returns (json_path, js_path,
    json_bytes, js_bytes).

    The .js registers on the shared registry the demo looks for first
    (window.TOPO_MODELS.<set>), the same shape as sample-model.js,
    and also sets the bare window.<SET>_MODEL alias.
    """
    global_name = {"lucide": "LUCIDE_MODEL",
                   "phosphor": "PHOSPHOR_MODEL",
                   "heroicons": "HEROICONS_MODEL"}[set_name]
    os.makedirs(MODEL_DIR, exist_ok=True)
    json_path = os.path.join(MODEL_DIR, f"{set_name}-model.json")
    js_path = os.path.join(MODEL_DIR, f"{set_name}-model.js")
    with open(json_path, "w") as f:
        json.dump(model, f, separators=(",", ":"))
    with open(json_path) as f:
        json_text = f.read()
    header = (
        f"// Topological icon model: {set_name} — generated wrapper\n"
        f"// around topology/model/{set_name}-model.json for file:// demos.\n"
        "// Generated by topology/encode_model.py; do not hand-edit.\n"
    )
    with open(js_path, "w") as f:
        f.write(header)
        f.write("window.TOPO_MODELS = window.TOPO_MODELS || {};\n")
        f.write(f"window.TOPO_MODELS.{set_name} = {json_text};\n")
        f.write(f"window.{global_name} = window.TOPO_MODELS.{set_name};\n")
    return (json_path, js_path, os.path.getsize(json_path),
            os.path.getsize(js_path))


# ---------------------------------------------------------------------------
# Fidelity validation: rebuild from stored points, XOR vs original union
# ---------------------------------------------------------------------------

def rebuild_path_from_loops(loops):
    """One pathops path from M/L/Z loops (winding preserved)."""
    p = pathops.Path()
    for loop in loops:
        if len(loop) < 3:
            continue
        p.moveTo(*loop[0])
        for pt in loop[1:]:
            p.lineTo(*pt)
        p.close()
    if p.bounds is None:
        return None
    return pathops.simplify(p, fix_winding=True)


def master_loops(master):
    loops = []
    for s in master["surfaces"]:
        loops.append(s["outer"])
        loops.extend(s["holes"])
    return loops


def xor_area_diff(a, b):
    """XOR area as (A-B) + (B-A) via two DIFFERENCE ops.

    pathops' XOR op returns the area SUM for near-coincident shapes
    (TOPOLOGY.md section 14 bug note) — never use it here. Note the
    two-DIFFERENCE form can fail the same way (heroicons x-circle:
    flat-vs-stored 42.2u^2 while the areas agree to 0.2u^2), which is
    why validation arbitrates disagreements with sampled_xor_area.
    """
    total = 0.0
    for x, y in ((a, b), (b, a)):
        d = pathops.op(x, y, pathops.PathOp.DIFFERENCE)
        if d is not None and d.bounds is not None:
            total += abs(d.area)
    return total


def sampled_xor_area(a, b, step=0.1):
    """XOR area estimate by point sampling — no booleans involved.

    Each grid cell over the combined bbox counts iff its center is
    inside exactly one of the two shapes (pathops contains()). The
    estimate is unbiased (cell centers are uniform samples) with a
    standard error of ~0.1u^2 at the 0.1u step for icon-sized shapes
    — ample resolution to arbitrate a boolean that returned the area
    sum (~40-240u^2) against a faithful model (~1u^2). Used only when
    the flat and curved DIFFERENCE numbers disagree (or the area
    guard trips); the boolean path stays the fast primary.
    """
    ab, bb = a.bounds, b.bounds
    x0 = min(ab[0], bb[0])
    y0 = min(ab[1], bb[1])
    x1 = max(ab[2], bb[2])
    y1 = max(ab[3], bb[3])
    diff = 0
    nx = int((x1 - x0) / step)
    ny = int((y1 - y0) / step)
    for ix in range(nx):
        x = x0 + (ix + 0.5) * step
        in_ax = ab[0] <= x <= ab[2]
        in_bx = bb[0] <= x <= bb[2]
        for iy in range(ny):
            y = y0 + (iy + 0.5) * step
            ina = (in_ax and ab[1] <= y <= ab[3]
                   and a.contains((x, y)))
            inb = (in_bx and bb[1] <= y <= bb[3]
                   and b.contains((x, y)))
            if ina != inb:
                diff += 1
    return diff * step * step


def _validate_master_job(job):
    """Rebuild one encoded master from the JSON and XOR vs the original
    union. Also recomputes max resample deviation per loop from the
    original flattened contours. Returns a stats dict.

    Two booleans are computed, both via two DIFFERENCE ops: curved-
    vs-stored (xor_curved, the brief's metric, vs the original union)
    and flat-vs-stored (xor_flat, vs the 0.05u polyline the resampler
    sampled from). When they agree (within 5u^2), the areas agree
    (within 2u^2), and neither exceeds 5u^2, the curved number is
    reported. Otherwise BOTH booleans are distrusted — pathops
    DIFFERENCE can return the area sum for near-coincident shapes,
    the same failure TOPOLOGY.md section 14 attributes to the XOR op
    (heroicons x-circle/backspace: flat 42.2u^2 while the areas agree
    to 0.2u^2; lucide square-arrow-right-enter: curved 241.7u^2 vs
    flat 0.63; both booleans can fail together and agree on the wrong
    huge number, hence the >5u^2 guard) — and the icon's XOR is
    arbitrated by point sampling (sampled_xor_area, no booleans
    involved) and flagged as a DIFFERENCE artifact.
    """
    set_name, name, variant, svg_path, scale, loops = job
    out = {"set": set_name, "name": name, "variant": variant,
           "ok": False, "xor": None, "xor_rel": None, "area": None,
           "xor_flat": None, "xor_curved": None, "xor_sampled": None,
           "area_diff": None, "difference_artifact": False,
           "max_resample_err": None, "failure": None}
    try:
        svg = _read(svg_path)
        union = master_union_from_svg(svg, scale)
        if union is None or union.bounds is None or union.area == 0:
            out["failure"] = "original union empty"
            return out
        out["area"] = abs(union.area)
        rebuilt = rebuild_path_from_loops(loops)
        if rebuilt is None:
            out["failure"] = "rebuild produced empty path"
            return out
        # Flattened union + max resample deviation, in decompose order.
        surfaces, problems, _fb = decompose_with_fallback(union)
        if problems:
            out["failure"] = "validate decompose: " + "; ".join(problems)
            return out
        contours = list(union.contours)
        flat = []
        for s in surfaces:
            flat.append(contours[s["outer"]])
            flat.extend(contours[h] for h in s["holes"])
        if len(flat) != len(loops):
            out["failure"] = (f"loop count mismatch: {len(flat)} original "
                              f"contours vs {len(loops)} stored loops")
            return out
        flat_loops = [flatten_contour_fixed(c, FLATTEN_U) for c in flat]
        max_err = 0.0
        for poly, stored in zip(flat_loops, loops):
            max_err = max(max_err, _resample_error_fast(poly, stored))
        out["max_resample_err"] = max_err
        flat_union = rebuild_path_from_loops(flat_loops)
        if flat_union is None:
            out["failure"] = "flattened union empty"
            return out
        xor_flat = xor_area_diff(flat_union, rebuilt)
        xor_curved = xor_area_diff(union, rebuilt)
        out["xor_flat"] = xor_flat
        out["xor_curved"] = xor_curved
        # Arbitration: the two booleans must agree, the areas must
        # agree, and neither boolean may exceed 5u^2 (both can fail
        # together on near-coincident shapes and agree on the area
        # sum); otherwise at least one boolean lied (see docstring)
        # and the sampled XOR (no booleans) decides.
        area_diff = abs(abs(rebuilt.area) - out["area"])
        out["area_diff"] = area_diff
        if (abs(xor_curved - xor_flat) > 5.0 or area_diff > 2.0
                or min(xor_curved, xor_flat) > 5.0):
            out["xor_sampled"] = sampled_xor_area(union, rebuilt)
            out["xor"] = out["xor_sampled"]
            out["difference_artifact"] = True
        else:
            out["xor"] = xor_curved
        out["xor_rel"] = out["xor"] / out["area"]
        out["ok"] = True
        return out
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        out["failure"] = f"{type(e).__name__}: {e}"
        return out


def _validate_wash_job(job):
    """Rebuild one stored wash_geometry and XOR vs the wash union.

    Same two-boolean + sampling-arbitration comparison as
    _validate_master_job.
    """
    name, duo_path, loops = job
    out = {"name": name, "variant": "wash_geometry", "ok": False,
           "xor": None, "xor_rel": None, "area": None,
           "xor_flat": None, "xor_curved": None, "xor_sampled": None,
           "area_diff": None, "difference_artifact": False,
           "failure": None}
    try:
        from analyze_phosphor import (region_from_els_scaled,
                                      split_duotone_phosphor)
        svg = _read(duo_path)
        wash_els, _l, _i, root_attrs = split_duotone_phosphor(svg)
        wash = region_from_els_scaled(wash_els, root_attrs)
        if wash is None or wash.bounds is None or wash.area == 0:
            out["failure"] = "wash union empty"
            return out
        out["area"] = abs(wash.area)
        rebuilt = rebuild_path_from_loops(loops)
        if rebuilt is None:
            out["failure"] = "rebuild produced empty path"
            return out
        flat_loops = [flatten_contour_fixed(c, FLATTEN_U)
                      for c in wash.contours]
        flat_wash = rebuild_path_from_loops(flat_loops)
        if flat_wash is None:
            out["failure"] = "flattened wash empty"
            return out
        xor_flat = xor_area_diff(flat_wash, rebuilt)
        xor_curved = xor_area_diff(wash, rebuilt)
        out["xor_flat"] = xor_flat
        out["xor_curved"] = xor_curved
        area_diff = abs(abs(rebuilt.area) - out["area"])
        out["area_diff"] = area_diff
        if (abs(xor_curved - xor_flat) > 5.0 or area_diff > 2.0
                or min(xor_curved, xor_flat) > 5.0):
            out["xor_sampled"] = sampled_xor_area(wash, rebuilt)
            out["xor"] = out["xor_sampled"]
            out["difference_artifact"] = True
        else:
            out["xor"] = xor_curved
        out["xor_rel"] = out["xor"] / out["area"]
        out["ok"] = True
        return out
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        out["failure"] = f"{type(e).__name__}: {e}"
        return out


def _percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = min(len(sorted_vals) - 1, max(0, int(q * len(sorted_vals))))
    return sorted_vals[idx]


def _summarize_validation(results):
    ok = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    xors = sorted(r["xor"] for r in ok)
    rels = sorted(r["xor_rel"] for r in ok)
    errs = sorted(r["max_resample_err"] for r in ok
                  if r.get("max_resample_err") is not None)
    worst = sorted(ok, key=lambda r: -r["xor"])[:5]
    artifacts = [r for r in ok if r.get("difference_artifact")]
    return {
        "n": len(results), "ok": len(ok), "failed": len(failed),
        "failures": {f"{r['name']}:{r['variant']}": r["failure"]
                     for r in failed},
        "difference_artifacts": len(artifacts),
        "difference_artifact_icons": [
            (r["name"], r["variant"], round(r["xor_flat"], 2),
             round(r["xor_curved"], 2), round(r["xor_sampled"], 2))
            for r in artifacts],
        "xor_mean": sum(xors) / len(xors) if xors else None,
        "xor_median": _percentile(xors, 0.5),
        "xor_p90": _percentile(xors, 0.9),
        "xor_max": max(xors) if xors else None,
        "xor_rel_mean": sum(rels) / len(rels) if rels else None,
        "xor_rel_max": max(rels) if rels else None,
        "max_resample_err": max(errs) if errs else None,
        "worst": [(r["name"], r["variant"], round(r["xor"], 3),
                   round(r["xor_rel"], 4)) for r in worst],
    }


def validate_set(set_name, workers):
    """Validate one written model JSON against its source SVGs."""
    json_path = os.path.join(MODEL_DIR, f"{set_name}-model.json")
    with open(json_path) as f:
        model = json.load(f)
    jobs = []
    wash_jobs = []
    for name, icon in model["icons"].items():
        for vkey, variant in icon["variants"].items():
            if vkey == "duotone":
                wg = variant.get("wash_geometry")
                if wg is not None:
                    duo_path = os.path.join(
                        PHOSPHOR_DIR, "duotone", name + "-duotone.svg")
                    wash_jobs.append((name, duo_path, wg["loops"]))
                continue
            if set_name == "lucide":
                if vkey == "outline":
                    path = os.path.join(LUCIDE_OUTLINE_DIR, name + ".svg")
                    scale = 1.0
                else:  # filled
                    path = os.path.join(LUCIDE_EXT_DIR,
                                        name + "-filled.svg")
                    scale = 1.0
            elif set_name == "phosphor":
                if vkey == "outline":
                    path = os.path.join(PHOSPHOR_DIR, "regular",
                                        name + ".svg")
                else:
                    path = os.path.join(PHOSPHOR_DIR, "fill",
                                        name + "-fill.svg")
                scale = PHOSPHOR_SCALE
            else:  # heroicons
                if vkey == "outline":
                    path = os.path.join(HEROICONS_DIR, "24", "outline",
                                        name + ".svg")
                    scale = 1.0
                elif vkey == "filled":
                    path = os.path.join(HEROICONS_DIR, "24", "solid",
                                        name + ".svg")
                    scale = 1.0
                else:  # solid-mini
                    path = os.path.join(HEROICONS_DIR, "20", "solid",
                                        name + ".svg")
                    scale = MINI_SCALE
            jobs.append((set_name, name, vkey, path, scale,
                         master_loops(variant)))
    print(f"[{set_name}] validating {len(jobs)} masters "
          f"+ {len(wash_jobs)} wash geometries ...")
    results = []
    with Pool(workers) as pool:
        for res in pool.imap_unordered(_validate_master_job, jobs,
                                       chunksize=8):
            results.append(res)
    summary = _summarize_validation(results)
    by_variant = {}
    for vkey in sorted({r["variant"] for r in results}):
        by_variant[vkey] = _summarize_validation(
            [r for r in results if r["variant"] == vkey])
    summary["by_variant"] = by_variant
    if wash_jobs:
        wresults = []
        with Pool(workers) as pool:
            for res in pool.imap_unordered(_validate_wash_job, wash_jobs,
                                           chunksize=8):
                wresults.append(res)
        summary["wash_geometry"] = _summarize_validation(wresults)
    return summary


# ---------------------------------------------------------------------------
# Sample check: re-encode the 5 sample icons and diff vs sample-model.json
# ---------------------------------------------------------------------------

def check_sample(workers):
    """Prove this encoder reproduces topology/model/sample-model.json."""
    model, report = build_set("lucide", workers, names=SAMPLE_NAMES)
    sample_path = os.path.join(MODEL_DIR, "sample-model.json")
    with open(sample_path) as f:
        sample = json.load(f)
    diffs = []

    def walk(a, b, path):
        if type(a) is not type(b):
            diffs.append(f"{path}: type {type(a).__name__} vs "
                         f"{type(b).__name__}")
            return
        if isinstance(a, dict):
            if set(a) != set(b):
                diffs.append(f"{path}: keys {sorted(set(a) ^ set(b))} differ")
                return
            for k in a:
                walk(a[k], b[k], f"{path}.{k}")
        elif isinstance(a, list):
            if len(a) != len(b):
                diffs.append(f"{path}: length {len(a)} vs {len(b)}")
                return
            for i, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f"{path}[{i}]")
        elif a != b:
            diffs.append(f"{path}: {a!r} vs {b!r}")

    walk(model, sample, "$")
    print(f"sample check: {len(diffs)} differences")
    for d in diffs[:20]:
        print(f"  {d}")
    if len(diffs) > 20:
        print(f"  ... and {len(diffs) - 20} more")
    return diffs


# ---------------------------------------------------------------------------
# Reporting + driver
# ---------------------------------------------------------------------------

def _fmt(v, digits=3):
    return f"{v:.{digits}f}" if v is not None else "n/a"


def print_report(set_name, report, val_summary=None):
    print(f"\n=== {set_name} ===")
    print(f"icons encoded: {report['icons']}/{report['jobs']}")
    print(f"variants: {report['variant_counts']}")
    print(f"max resample err (encode): "
          f"{_fmt(report['max_resample_err'], 4)}u "
          f"at {report['max_resample_err_icon']}")
    if report["modes"]:
        print(f"duotone modes: {report['modes']}")
    if report["wash_classes"]:
        print(f"wash classes: {report['wash_classes']}")
    if report["line_xor_gt_001"]:
        print(f"line_xor_rel > 0.01: {report['line_xor_gt_001']}")
    if report["fallback_icons"]:
        print(f"tangent-contour fallback used: {report['fallback_icons']}")
    if report["wash_extraction_failures"]:
        print(f"wash extraction failures "
              f"({len(report['wash_extraction_failures'])}): "
              f"{report['wash_extraction_failures'][:5]}")
    if report["failures"]:
        print(f"failures ({len(report['failures'])} icons):")
        for n, reasons in sorted(report["failures"].items())[:10]:
            print(f"  {n}: {'; '.join(reasons)}")
        if len(report["failures"]) > 10:
            print(f"  ... and {len(report['failures']) - 10} more")
    if val_summary:
        print(f"validation: {val_summary['ok']}/{val_summary['n']} masters ok")
        print(f"  XOR area u^2: mean {_fmt(val_summary['xor_mean'])} "
              f"median {_fmt(val_summary['xor_median'])} "
              f"p90 {_fmt(val_summary['xor_p90'])} "
              f"max {_fmt(val_summary['xor_max'])}")
        print(f"  XOR rel: mean {_fmt(val_summary['xor_rel_mean'], 4)} "
              f"max {_fmt(val_summary['xor_rel_max'], 4)}")
        print(f"  max resample deviation: "
              f"{_fmt(val_summary['max_resample_err'], 4)}u")
        print(f"  worst 5: {val_summary['worst']}")
        if val_summary["difference_artifacts"]:
            print(f"  DIFFERENCE artifacts "
                  f"({val_summary['difference_artifacts']}, flat/curved "
                  f"booleans disagreed by >5u^2, areas by >2u^2, or both "
                  f"booleans >5u^2; sampled XOR reported; tuples are "
                  f"(name, variant, flat, curved, sampled)): "
                  f"{val_summary['difference_artifact_icons']}")
        for vkey, vs in sorted(val_summary["by_variant"].items()):
            print(f"  [{vkey}] n={vs['n']} mean XOR {_fmt(vs['xor_mean'])} "
                  f"median {_fmt(vs['xor_median'])} "
                  f"p90 {_fmt(vs['xor_p90'])} max {_fmt(vs['xor_max'])} "
                  f"rel_max {_fmt(vs['xor_rel_max'], 4)}")
        if "wash_geometry" in val_summary:
            wg = val_summary["wash_geometry"]
            print(f"  [wash_geometry] n={wg['n']} ok={wg['ok']} "
                  f"mean XOR {_fmt(wg['xor_mean'])} "
                  f"max {_fmt(wg['xor_max'])} "
                  f"rel_max {_fmt(wg['xor_rel_max'], 4)} "
                  f"worst {wg['worst']}")
        if val_summary["failures"]:
            print(f"  validation failures: {val_summary['failures']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sets", nargs="*", default=["lucide", "phosphor",
                                                  "heroicons"],
                    choices=["lucide", "phosphor", "heroicons"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--check-sample", action="store_true",
                    help="re-encode the 5 sample icons and diff vs "
                         "sample-model.json (no files written)")
    ap.add_argument("--validate-only", action="store_true",
                    help="validate already-written model JSONs, no encoding")
    ap.add_argument("--no-validate", action="store_true",
                    help="skip validation after encoding")
    args = ap.parse_args()
    if args.check_sample:
        diffs = check_sample(args.workers)
        sys.exit(1 if diffs else 0)
    for set_name in args.sets:
        if not args.validate_only:
            model, report = build_set(set_name, args.workers)
            json_path, js_path, jb, jsb = write_model(set_name, model)
            print(f"[{set_name}] wrote {json_path} ({jb} bytes)")
            print(f"[{set_name}] wrote {js_path} ({jsb} bytes)")
        else:
            report = {"icons": None, "jobs": None, "variant_counts": {},
                      "max_resample_err": None,
                      "max_resample_err_icon": None, "modes": {},
                      "wash_classes": {}, "line_xor_gt_001": 0,
                      "fallback_icons": [], "wash_extraction_failures": [],
                      "failures": {}}
            with open(os.path.join(MODEL_DIR,
                                   f"{set_name}-model.json")) as f:
                model = json.load(f)
            report["icons"] = len(model["icons"])
            report["jobs"] = len(model["icons"])
            for icon in model["icons"].values():
                for vkey in icon["variants"]:
                    report["variant_counts"][vkey] = \
                        report["variant_counts"].get(vkey, 0) + 1
        val = None
        if not args.no_validate:
            val = validate_set(set_name, args.workers)
        print_report(set_name, report, val)


if __name__ == "__main__":
    main()
