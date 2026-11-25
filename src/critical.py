#!/usr/bin/env python3
"""Critical values for weight and optical-size adjustment, derived from
the topological surface representation (Phase 3).

Cindy's framing: "rebuilding the optical calculations in topological
space." The empirical weight-compensation build
(generated/weight_comp.py) operates on geometry with a probe oracle
guarding against topological side effects (extra 16px deaths). Rebuilt
in topological space, the limits become computable in advance from the
structure, and the probe oracle becomes VERIFICATION rather than the
mechanism.

The rules (all in SVG units on the 24u grid; S = render size in px):

  R1  hole death under offset. A hole of inradius r (largest inscribed
      circle radius) closes when the outward offset reaches r.
      delta_hole = r.
  R2  gap closure / surface merge. Two ink regions separated by a
      background gap of width w merge when the outward offset reaches
      w/2 (each side grows by delta). delta_gap = w/2. A "gap" and a
      "merge" are the same event seen from different loop pairs: every
      background loop pair is a gap between two surfaces, so events
      are deduplicated per unordered surface pair (the minimum over
      its loop pairs).
  R3  notch closure (split). A notch (a background pocket in a single
      contour) whose mouth has width w and whose pocket inradius
      exceeds w/2 encloses a NEW HOLE when the offset reaches w/2 --
      the contour count rises (the empirical probe's "split"). A
      V-notch or a corner never encloses a hole (its pocket vanishes
      before its mouth closes: r_pocket <= w/2), so only
      pocket-verified notches count. delta_notch = w/2.
  R4  topology-preserving weight offset.
      delta_max_topo = min(hole inradii, gap half-widths,
      notch half-widths). Any offset below this preserves the
      surface/hole structure exactly.
  R5  visibility (a SIZE rule, not a topology rule). A feature of
      width w stays >= 1px at render size S iff (w - 2*delta)*S/24
      >= 1, i.e. delta <= (w - 24/S)/2. At S = 16px:
      delta_vis = min over surviving features of (w - 1.5)/2, with
      w = 2r for holes (inradius diameter -- the honest waist, unlike
      the bbox min-dim the empirical build used) and w = gap width
      for gaps. Features already below 1.46u do not constrain
      delta_vis (they die anyway); they are handled by collapse.
      The aliveness threshold is 1.46u, not 1.5u: it is the probe's
      grow-test threshold (2 x 0.73u -- evaluate_opsz grows by
      t/2 - 0.02), so a feature at 1.47-1.49u is alive by the
      verification convention and binds delta_vis to ~0. The
      (w - 1.5)/2 formula itself stays exact.
      Notch mouths do not participate: narrowing a mouth does not
      kill the notch (the pocket survives); only closing it matters,
      and that is topology (R3), not visibility.
  R6  opsz as a schedule. Each feature has a known death size, the
      render size at which it drops below 1px:
        hole:   S_death = 24 / (2r)
        gap:    S_death = 24 / w
        notch:  S_death = 24 / (2 * r_pocket)   (the POCKET dies; a
                sub-pixel mouth only makes the notch read as a hole)
        island: S_death = 24 / (2r_island)   (island ink width)
      At each size threshold the corresponding event fires: collapse
      the hole, close the gap (merge the surfaces), drop the island.
      Sorting the death sizes gives the icon's opsz schedule.
      Death COUNTS at a size S use the probe's 0.04u margin
      (a feature counts as dying iff w < 24/S - 0.04, matching
      evaluate_opsz's grow-by-t/2-0.02 convention); the death
      sizes themselves are exact.

Measurement notes (honest precision):
  - Inradii are computed GEOMETRICALLY from the structure: a
    coarse-to-fine grid search over the region (distance to the
    nearest flattened boundary segment). Grid: adaptive L1 step
    (<= 0.25u), refined to 0.01u. Flattening tolerance 0.02u. Total
    precision ~ +/-0.03u; verified against the offset probe
    (verify_inradius) -- see the measured agreement in
    topology/RULES-section.md.
  - Gap widths are exact min segment-segment distances on flattened
    polygons (flattening 0.02u); a background/ink midpoint test
    (union.contains) separates gaps from walls, as in
    weight_comp.min_gap.
  - Notches are pocket-verified (R3): the pocket inradius must
    exceed the mouth half-width, else the candidate is a corner or
    a V-notch and is rejected. The pocket test is what separates
    the 11 split-bound icons from every cornered icon in the set.
  - Self-gaps are measured ONLY as pocket-verified notches. A
    U-notch whose pocket is degenerate (parallel walls: r_pocket ==
    w/2) encloses only a point-hole and is not counted -- matching
    the empirical probe, which drops zero-area contours.

Usage:
  .venv/bin/python src/critical.py [--workers N] [--names ...]
      [--out dist/critical.json] [--merge] [--verify] [--crosscheck]
  --merge loads dist/topology.json, adds a "critical" key to each
  record, and saves it back (preserving all existing content).
  --verify runs the inradius/gap/notch verification against the
  offset probe (verification only -- never the mechanism).
  --crosscheck compares the topological predictions against
  generated/opsz-comp-lucide.json (empirical v3).
"""
import argparse
import json
import math
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from build_font import union_paths
from convert import convert_svg, offset_path
from themeability import evaluate_opsz
from topology import contour_depths, decompose, flatten_contour

GRID = 24
# Flattening tolerance for critical geometry (SVG units). The polygon
# is within ~this of the true curve everywhere; chord sagitta on
# convex faces can bias gap widths up by <= 2x this and inradii down
# by <= this. Verified empirically (verify_inradius).
FLATTEN_U = 0.02
# Inradius grid: adaptive L1 (<= 0.25u), L2 0.05u, L3 0.01u.
INRADIUS_L1_MAX = 0.25
INRADIUS_L2 = 0.05
INRADIUS_L3 = 0.01
# Collapse threshold (16px, 1px = 1.5u) and ink-share guard, mirroring
# generated/build_opsz.py.
COLLAPSE_THRESHOLD_U = 1.5
MAX_COLLAPSE_INK_SHARE = 0.25
# Weight-compensation constants, mirroring generated/weight_comp.py.
DELTA_TARGET = 0.5
GAP_FLOOR_U = 0.5
MIN_DELTA = 0.05
# Notch search cap: only mouths below this can bind delta <= 1.0u or
# die above 12px. (Empirical delta_topo is capped at 0.6u.)
NOTCH_SEARCH_U = 2.0
# A notch counts only if its pocket inradius exceeds its mouth
# half-width by more than this margin. At r_pocket == w/2 the
# enclosed hole is a degenerate point (parallel-wall U-notch); the
# margin is the grid precision, so notches within it are
# indistinguishable from degenerate.
NOTCH_MARGIN_U = 0.02
# Visibility aliveness threshold (R5): a feature is alive at 16px
# iff its width is >= 2 x 0.73u, the probe's grow-test threshold
# (evaluate_opsz grows by t/2 - OPSZ_GROW_EPS = 0.73u). Features in
# [1.46, 1.5) are alive by the verification convention and bind
# delta_vis to ~0; below 1.46 they are already dying.
VIS_ALIVE_U = 1.46
# Death-count margin (R6): a feature counts as dying at size S iff
# its width is < 24/S - 0.04, matching the probe's grow convention
# (2 x OPSZ_GROW_EPS). Features at exactly the threshold survive.
DEATH_MARGIN_U = 0.04


# ---------------------------------------------------------------------------
# Segment geometry (ported from generated/weight_comp.py so src/ stays
# self-contained; segment-segment distance is the gap primitive)
# ---------------------------------------------------------------------------

def _pt_seg(p, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    ln2 = vx * vx + vy * vy
    if ln2 == 0:
        return a, math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy)
                     / ln2))
    q = (a[0] + t * vx, a[1] + t * vy)
    return q, math.hypot(p[0] - q[0], p[1] - q[1])


def _seg_seg(p1, p2, p3, p4):
    """Minimum distance between segments p1-p2 and p3-p4.

    Returns (distance, closest point on p1-p2, closest point on p3-p4).
    """
    def _orient(o, p, q):
        v = (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    o1, o2 = _orient(p1, p2, p3), _orient(p1, p2, p4)
    o3, o4 = _orient(p3, p4, p1), _orient(p3, p4, p2)
    if o1 != o2 and o3 != o4:
        m = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
        return 0.0, m, m
    cands = []
    for p, a, b, flip in ((p1, p3, p4, False), (p2, p3, p4, False),
                          (p3, p1, p2, True), (p4, p1, p2, True)):
        q, d = _pt_seg(p, a, b)
        cands.append((d, (q, p) if flip else (p, q)))
    d, (q1, q2) = min(cands, key=lambda c: c[0])
    return d, q1, q2


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_dist(b1, b2):
    """Lower bound on the distance between two bboxes' contents."""
    dx = max(b2[0] - b1[2], b1[0] - b2[2], 0.0)
    dy = max(b2[1] - b1[3], b1[1] - b2[3], 0.0)
    return math.hypot(dx, dy)


def _seg_bboxes(poly):
    """Per-segment bboxes of a closed polygon (for pruning)."""
    return [_bbox([poly[i], poly[(i + 1) % len(poly)]])
            for i in range(len(poly))]


def _point_seg_dist2(px, py, x1, y1, x2, y2):
    """Squared distance from a point to a segment (inline-hot)."""
    vx, vy = x2 - x1, y2 - y1
    ln2 = vx * vx + vy * vy
    if ln2 == 0:
        dx, dy = px - x1, py - y1
        return dx * dx + dy * dy
    t = ((px - x1) * vx + (py - y1) * vy) / ln2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    dx = px - (x1 + t * vx)
    dy = py - (y1 + t * vy)
    return dx * dx + dy * dy


def poly_nearest_dist(pt, poly, seg_boxes, cap=float("inf")):
    """Distance from pt to the nearest segment of a closed polygon.

    Bbox-pruned brute force: segments whose bbox is farther than the
    current best cannot hold the nearest point.
    """
    px, py = pt
    best2 = cap * cap
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        b = seg_boxes[i]
        dx = max(b[0] - px, px - b[2], 0.0)
        dy = max(b[1] - py, py - b[3], 0.0)
        if dx * dx + dy * dy >= best2:
            continue
        d2 = _point_seg_dist2(px, py, x1, y1, x2, y2)
        if d2 < best2:
            best2 = d2
    return math.sqrt(best2)


# ---------------------------------------------------------------------------
# Inradius: largest inscribed circle of a region, by coarse-to-fine grid
# ---------------------------------------------------------------------------

def _grid_search_inradius(bbox, contains, dist_fn, step):
    """One grid pass: max dist_fn over grid points inside the region.

    Returns (best_r, best_pt) or (0.0, None) if no grid point is
    inside.
    """
    x0, y0, x1, y1 = bbox
    nx = max(1, int(round((x1 - x0) / step)))
    ny = max(1, int(round((y1 - y0) / step)))
    sx = (x1 - x0) / nx if nx else 0.0
    sy = (y1 - y0) / ny if ny else 0.0
    best_r, best_pt = 0.0, None
    for i in range(nx + 1):
        px = x0 + i * sx
        for j in range(ny + 1):
            py = y0 + j * sy
            if not contains((px, py)):
                continue
            d = dist_fn((px, py))
            if d > best_r:
                best_r, best_pt = d, (px, py)
    return best_r, best_pt


def inradius(poly, contains, seg_boxes=None, extra_boundaries=None):
    """Largest inscribed circle radius of a region bounded by `poly`.

    contains(pt): True iff pt is inside the region (pathops contains
    on the region's contour, or a pocket polygon's contains).
    Distance is measured to the segments of `poly` plus any
    `extra_boundaries` (list of (poly, seg_boxes) -- e.g. an island
    surface's holes, which also bound its ink region's erosion).

    Coarse-to-fine: adaptive L1 step (<= 0.25u, smaller for narrow
    regions so at least one grid point lands inside -- halved and
    retried if no grid point is inside, for thin rings/crescents),
    then 0.05u and 0.01u refinement around the best point. Precision
    ~ +/-0.03u including the 0.02u flattening tolerance.
    """
    if len(poly) < 3:
        return 0.0, None
    if seg_boxes is None:
        seg_boxes = _seg_bboxes(poly)
    bounds = [(poly, seg_boxes)] + list(extra_boundaries or [])

    def dist_fn(pt):
        return min(poly_nearest_dist(pt, p, b) for p, b in bounds)

    bbox = _bbox(poly)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    mindim = min(w, h)
    if mindim <= 0:
        return 0.0, None
    step1 = min(INRADIUS_L1_MAX, max(0.02, mindim / 8.0))
    r, pt = 0.0, None
    step = step1
    while pt is None and step >= 0.02:
        r, pt = _grid_search_inradius(bbox, contains, dist_fn, step)
        if pt is None:
            step /= 2
    if pt is None:
        # No grid point inside even at 0.02u (pathological sliver):
        # fall back to the polygon centroid.
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        if contains((cx, cy)):
            r, pt = dist_fn((cx, cy)), (cx, cy)
        else:
            return 0.0, None
    for step, half in ((INRADIUS_L2, step1 + INRADIUS_L2),
                       (INRADIUS_L3, INRADIUS_L2 + INRADIUS_L3)):
        box = (pt[0] - half, pt[1] - half, pt[0] + half, pt[1] + half)
        r2, pt2 = _grid_search_inradius(box, contains, dist_fn, step)
        if pt2 is not None and r2 >= r:
            r, pt = r2, pt2
    return r, pt


# ---------------------------------------------------------------------------
# Loop-pair distances (gaps / merges) + self-gaps (notches)
# ---------------------------------------------------------------------------

def pair_min_distance(poly_i, poly_j, boxes_i, boxes_j):
    """Exact min segment-segment distance between two polygons.

    Returns (distance, closest point on i, closest point on j).
    Bbox-pruned double loop (same approach as weight_comp.min_gap).
    """
    best = (float("inf"), None, None)
    bi = _bbox(poly_i)
    bj = _bbox(poly_j)
    if _bbox_dist(bi, bj) >= best[0]:
        return best
    for a in range(len(poly_i)):
        a1, a2 = poly_i[a], poly_i[(a + 1) % len(poly_i)]
        ab = boxes_i[a]
        for b in range(len(poly_j)):
            b1, b2 = poly_j[b], poly_j[(b + 1) % len(poly_j)]
            if _bbox_dist(ab, boxes_j[b]) >= best[0]:
                continue
            d, q1, q2 = _seg_seg(a1, a2, b1, b2)
            if d < best[0]:
                best = (d, q1, q2)
    return best


def loop_pair_distances(polys, seg_boxes, union_path, loop_surface,
                        loop_role):
    """Background distances between every pair of loops.

    Returns (gaps, min_outer_outer) where gaps is a list of dicts,
    one per unordered SURFACE pair (the minimum over its loop pairs
    -- R2): the two surfaces merge when the offset reaches half this
    distance. `loop_surface[i]` is the surface index owning contour
    i, `loop_role[i]` is "outer" or "hole". Pairs whose closest-point
    midpoint lies in INK are walls, not gaps, and are skipped. `kind`
    records the binding loop pair: "merge" for outer-outer, "gap"
    otherwise (same event, different bounding loops).
    min_outer_outer is the minimum over ALL outer-outer background
    pairs (not just binding ones) -- the merge distance in the
    brief's loop-type sense.
    """
    n = len(polys)
    by_pair = {}
    min_outer_outer = float("inf")
    for i in range(n):
        for j in range(i + 1, n):
            si, sj = loop_surface[i], loop_surface[j]
            if si == sj:
                continue  # Same surface: outer/hole and hole/hole
                # pairs are walls (ink between them) -- except where
                # a background channel runs between them, which is
                # a notch of the outer contour at a SMALLER distance
                # and is caught by find_notches instead. Either way
                # the pair cannot bind delta_max_topo.
            d, q1, q2 = pair_min_distance(polys[i], polys[j],
                                          seg_boxes[i], seg_boxes[j])
            if d == float("inf") or d < 1e-9:
                continue
            mid = ((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
            try:
                inside = union_path.contains(mid)
            except Exception:
                inside = False
            if inside:
                continue  # wall, not a gap
            if loop_role[i] == "outer" and loop_role[j] == "outer":
                min_outer_outer = min(min_outer_outer, d)
            key = (min(si, sj), max(si, sj))
            kind = ("merge" if loop_role[i] == "outer"
                    and loop_role[j] == "outer" else "gap")
            if key not in by_pair or d < by_pair[key]["width_u"]:
                by_pair[key] = {"surfaces": [si, sj], "loops": [i, j],
                                "kind": kind, "width_u": d}
    gaps = sorted(by_pair.values(), key=lambda g: g["width_u"])
    return gaps, (min_outer_outer if min_outer_outer != float("inf")
                  else None)


def _point_on_poly(poly, acc, total, s):
    """Point at arclength s along a closed polygon (acc = cumulative
    lengths, total = perimeter)."""
    s %= total
    # Linear scan is fine: pockets are small.
    for i in range(len(poly)):
        if acc[i] <= s <= acc[i + 1]:
            seg = acc[i + 1] - acc[i]
            t = (s - acc[i]) / seg if seg else 0.0
            (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
    return poly[0]


def _pocket_inradius(arc_pts, pocket_poly, threshold=None):
    """Inradius of a notch pocket, eroded by the ARC only.

    The pocket is bounded by the short arc (ink walls) and the mouth
    chord (open background). Erosion is bounded by the arc alone:
    the mouth is not a wall. Returns (r_pocket, center).

    If `threshold` is given, returns early (without refinement) when
    the coarse grid already proves r_pocket <= threshold: the true
    maximum exceeds the grid maximum by at most half a grid diagonal
    (distance is 1-Lipschitz), so r_L1 + step*sqrt(2)/2 <= threshold
    is a rigorous rejection.
    """
    if len(pocket_poly) < 3 or len(arc_pts) < 2:
        return 0.0, None
    pocket_path = pathops.Path()
    pocket_path.moveTo(*pocket_poly[0])
    for p in pocket_poly[1:]:
        pocket_path.lineTo(*p)
    pocket_path.close()
    contains = lambda pt: pocket_path.contains(pt)
    # Distance to the arc segments only (open polyline: the closing
    # segment arc[-1]->arc[0] is the mouth chord, not a wall).
    arc_segs = list(zip(arc_pts, arc_pts[1:]))
    arc_seg_boxes = [_bbox([a, b]) for a, b in arc_segs]

    def dist_fn(pt):
        px, py = pt
        best2 = float("inf")
        for k, ((x1, y1), (x2, y2)) in enumerate(arc_segs):
            b = arc_seg_boxes[k]
            dx = max(b[0] - px, px - b[2], 0.0)
            dy = max(b[1] - py, py - b[3], 0.0)
            if dx * dx + dy * dy >= best2:
                continue
            d2 = _point_seg_dist2(px, py, x1, y1, x2, y2)
            if d2 < best2:
                best2 = d2
        return math.sqrt(best2)

    bbox = _bbox(pocket_poly)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    mindim = min(w, h)
    if mindim <= 0:
        return 0.0, None
    step1 = min(INRADIUS_L1_MAX, max(0.02, mindim / 8.0))
    r, pt = _grid_search_inradius(bbox, contains, dist_fn, step1)
    if pt is None:
        return 0.0, None
    if threshold is not None and r + step1 * math.sqrt(2) / 2 <= threshold:
        return r, pt  # rigorously below threshold: no refinement
    for step, half in ((INRADIUS_L2, step1 + INRADIUS_L2),
                       (INRADIUS_L3, INRADIUS_L2 + INRADIUS_L3)):
        box = (pt[0] - half, pt[1] - half, pt[0] + half, pt[1] + half)
        r2, pt2 = _grid_search_inradius(box, contains, dist_fn, step)
        if pt2 is not None and r2 >= r:
            r, pt = r2, pt2
    return r, pt


def find_notches(poly, union_path, loop_index, is_hole=False):
    """Pocket-verified notches (self-gaps) of one contour (R3).

    Candidates: non-adjacent segment pairs closer than
    NOTCH_SEARCH_U whose closest-point midpoint lies in background.
    A candidate is a real notch iff its pocket inradius exceeds its
    mouth half-width by more than NOTCH_MARGIN_U (the mouth closes
    before the pocket vanishes, enclosing a new hole at delta =
    mouth/2). Corners and V-notches fail this test and are rejected.
    The short arc must be at least 1.2x the mouth width (a pocket
    holding a circle of diameter > mouth needs a longer arc -- a
    safe necessary bound; the tight bound is ~1.41x).

    On a HOLE contour the same geometry is a WAIST: the waist
    closes at delta = mouth/2 and splits the hole into two -- but
    only if BOTH sides survive, so both arcs' pockets are tested.
    (On an outer contour the other side is the unbounded outside,
    which always survives.) Candidates are deduplicated against
    accepted notches (one entry per 0.5u neighbourhood). Returns a
    list of dicts sorted by mouth width.
    """
    m = len(poly)
    if m < 6:
        return []
    boxes = _seg_bboxes(poly)
    acc = [0.0]
    for i in range(m):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % m]
        acc.append(acc[-1] + math.hypot(x2 - x1, y2 - y1))
    total = acc[-1]
    # Candidate pairs (bbox-pruned against the search cap).
    cands = []
    for i in range(m):
        a1, a2 = poly[i], poly[(i + 1) % m]
        ab = boxes[i]
        for j in range(i + 2, m):
            if i == 0 and j == m - 1:
                continue  # adjacent (wraps around)
            if _bbox_dist(ab, boxes[j]) >= NOTCH_SEARCH_U:
                continue
            b1, b2 = poly[j], poly[(j + 1) % m]
            d, q1, q2 = _seg_seg(a1, a2, b1, b2)
            if d >= NOTCH_SEARCH_U or d < 1e-9:
                continue
            mid = ((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
            try:
                inside = union_path.contains(mid)
            except Exception:
                inside = False
            if inside:
                continue  # ink between the segments: a wall
            cands.append((d, i, j, q1, q2, mid))
    cands.sort(key=lambda c: c[0])
    notches = []
    for d, i, j, q1, q2, mid in cands:
        # Spatial dedupe against ACCEPTED notches only (one entry
        # per 0.5u neighbourhood). Deduplicating against rejected
        # candidates too would let a nearby rejected corner block a
        # real notch mouth.
        if any(math.hypot(mid[0] - n["mid"][0],
                          mid[1] - n["mid"][1]) < 0.5
               for n in notches):
            continue
        # The two arcs between segments i and j: forward (from the
        # end of i to the start of j) and wrap-around.
        fwd = acc[j] - acc[i + 1]
        back = total - (acc[j + 1] - acc[i])
        fwd_pts = [q1] + [poly[k % m]
                         for k in range(i + 1, j + 1)] + [q2]
        fwd_len = fwd + math.hypot(q1[0] - poly[i + 1][0],
                                   q1[1] - poly[i + 1][1]) \
            + math.hypot(q2[0] - poly[j][0], q2[1] - poly[j][1])
        back_pts = [q2] + [poly[k % m]
                          for k in range(j + 1, m + i + 1)] + [q1]
        back_len = back + math.hypot(q2[0] - poly[(j + 1) % m][0],
                                     q2[1] - poly[(j + 1) % m][1]) \
            + math.hypot(q1[0] - poly[i][0], q1[1] - poly[i][1])
        if fwd_len <= back_len:
            short_pts, short_len = fwd_pts, fwd_len
            long_pts = back_pts
        else:
            short_pts, short_len = back_pts, back_len
            long_pts = fwd_pts
        if short_len < 1.2 * d:
            continue  # arc too short to wrap a pocket circle
        thresh = d / 2 + NOTCH_MARGIN_U
        r_short, _c = _pocket_inradius(short_pts, short_pts,
                                       threshold=thresh)
        if r_short <= thresh:
            continue  # corner, V-notch, or degenerate U-notch
        if is_hole:
            # Waist: the other side must survive too.
            r_long, _c2 = _pocket_inradius(long_pts, long_pts,
                                           threshold=thresh)
            if r_long <= thresh:
                continue
            r_pocket = min(r_short, r_long)
        else:
            r_pocket = r_short
        notches.append({"loop": loop_index, "width_u": d,
                        "pocket_inradius_u": r_pocket,
                        "delta_split_u": d / 2, "mid": mid,
                        "is_hole_waist": is_hole})
    notches.sort(key=lambda n: n["width_u"])
    for n in notches:
        del n["mid"]
    return notches


# ---------------------------------------------------------------------------
# Collapse targets (mirror of generated/build_opsz.find_collapse_targets)
# ---------------------------------------------------------------------------

def collapse_target_contours(contours, depths, total_ink):
    """Contour indices that collapse at 16px and must not constrain
    delta_topo: holes/islands with bbox min-dim < 1.5u, excluding
    guard-blocked ones (ink share > 25%)."""
    n = len(contours)
    drop = set()
    for i, c in enumerate(contours):
        b = c.bounds
        if b is None:
            continue
        min_dim = min(b[2] - b[0], b[3] - b[1])
        if min_dim >= COLLAPSE_THRESHOLD_U:
            continue
        kind = "hole" if depths[i] % 2 == 1 else "island"
        if kind == "island" and (n <= 1
                                 or abs(c.area) / total_ink >= 0.5):
            continue
        if abs(c.area) / total_ink > MAX_COLLAPSE_INK_SHARE:
            continue  # guard-blocked: kept
        drop.add(i)
    return drop


def remove_contours(path, indices):
    """A copy of a pathops path without the given contour indices."""
    kept = pathops.Path()
    for i, c in enumerate(path.contours):
        if i not in indices:
            kept.addPath(c)
    return kept


# ---------------------------------------------------------------------------
# Per-icon critical values
# ---------------------------------------------------------------------------

def _round3(v):
    return round(v, 3) if v is not None else None


def critical_values(union_path):
    """All critical values of a unioned outline, from structure only.

    Returns a dict with per-hole inradii, per-island widths,
    per-surface-pair gaps, pocket-verified notches, delta_max_topo,
    the 16px visibility cap delta_vis_topo, the fuse cap, and the
    opsz schedule (death sizes). No probe oracle is used here.
    """
    contours = list(union_path.contours)
    surfaces, problems = decompose(union_path)
    if problems:
        return {"error": "decomposition failed: " + "; ".join(problems)}
    depths = contour_depths(union_path)[1]
    total_ink = abs(union_path.area) or 1.0
    polys = [flatten_contour(c, segment_length=FLATTEN_U)
             for c in contours]
    seg_boxes = [_seg_bboxes(p) if len(p) >= 3 else [] for p in polys]
    loop_surface = {}
    loop_role = {}
    for si, s in enumerate(surfaces):
        loop_surface[s["outer"]] = si
        loop_role[s["outer"]] = "outer"
        for h in s["holes"]:
            loop_surface[h] = si
            loop_role[h] = "hole"

    # --- holes: inradius + death size (R1, R6) ---
    holes = []
    for si, s in enumerate(surfaces):
        for hi, h in enumerate(s["holes"]):
            poly = polys[h]
            if len(poly) < 3:
                continue
            contains = contours[h].contains
            r, c_in = inradius(poly, contains, seg_boxes[h])
            b = contours[h].bounds
            holes.append({
                "surface": si, "hole": hi,
                "inradius_u": _round3(r),
                "incenter_u": ([_round3(c_in[0]), _round3(c_in[1])]
                               if c_in is not None else None),
                "width_u": _round3(2 * r),
                "death_size_px": _round3(GRID / (2 * r)) if r > 0 else None,
                "bbox_min_dim_u": _round3(min(b[2] - b[0], b[3] - b[1])),
            })
    holes.sort(key=lambda h: h["inradius_u"])

    # --- islands: small surfaces' ink width + death size (R6) ---
    # The probe's island definition: even-depth contour, < 50% of the
    # ink, union has > 1 contour. Width = 2x inradius of the ink
    # region (outer loop minus its holes).
    islands = []
    if len(surfaces) > 1:
        for si, s in enumerate(surfaces):
            if s["area"] / total_ink >= 0.5:
                continue
            outer = s["outer"]
            opoly = polys[outer]
            if len(opoly) < 3:
                continue
            hole_contours = [contours[h] for h in s["holes"]]

            def _inside_ink(pt, _o=contours[outer],
                            _hs=hole_contours):
                if not _o.contains(pt):
                    return False
                return not any(h.contains(pt) for h in _hs)

            extra = [(polys[h], seg_boxes[h]) for h in s["holes"]
                     if len(polys[h]) >= 3]
            r, _c = inradius(opoly, _inside_ink, seg_boxes[outer],
                             extra_boundaries=extra)
            islands.append({
                "surface": si, "depth": s["depth"],
                "width_u": _round3(2 * r),
                "death_size_px": _round3(GRID / (2 * r)) if r > 0 else None,
            })
    islands.sort(key=lambda v: v["width_u"])

    # --- surface-pair gaps / merges (R2) ---
    gaps, min_outer_outer = loop_pair_distances(
        polys, seg_boxes, union_path, loop_surface, loop_role)
    for g in gaps:
        g["width_u"] = _round3(g["width_u"])
        g["death_size_px"] = _round3(GRID / g["width_u"])
        g["delta_merge_u"] = _round3(g["width_u"] / 2)

    # --- pocket-verified notches (R3) ---
    notches = []
    for i, poly in enumerate(polys):
        if len(poly) < 6:
            continue
        for n in find_notches(poly, union_path, i,
                              is_hole=(depths[i] % 2 == 1)):
            n["surface"] = loop_surface[i]
            n["width_u"] = _round3(n["width_u"])
            n["pocket_inradius_u"] = _round3(n["pocket_inradius_u"])
            n["delta_split_u"] = _round3(n["delta_split_u"])
            # The notch dies when its POCKET vanishes, not when its
            # mouth narrows: a sub-pixel mouth only makes the notch
            # read as a hole. Death size from the pocket width.
            n["pocket_width_u"] = _round3(2 * n["pocket_inradius_u"])
            n["death_size_px"] = _round3(
                GRID / n["pocket_width_u"]) \
                if n["pocket_width_u"] > 0 else None
            notches.append(n)
    notches.sort(key=lambda n: n["width_u"])

    # --- delta_max_topo (R4) ---
    cands = []
    if holes:
        cands.append((min(h["inradius_u"] for h in holes), "hole"))
    if gaps:
        cands.append((min(g["width_u"] for g in gaps) / 2, "gap"))
    if notches:
        cands.append((min(n["width_u"] for n in notches) / 2, "notch"))
    if cands:
        delta_max, binding = min(cands, key=lambda c: c[0])
    else:
        delta_max, binding = None, "none"

    # --- delta_vis_topo at 16px (R5): surviving features only ---
    # Holes and gaps only. Notch mouths do NOT participate: narrowing
    # a mouth does not kill the notch (the pocket behind it survives
    # and still renders); only closing the mouth matters, and that is
    # a topology event (R3, delta_max_topo), not a visibility event.
    # (Second-order note: a notch pocket itself erodes under offset,
    # and a pocket narrower than 1.5u after offset renders filled --
    # but the probe does not count that either, since no contour
    # changes; the pocket-erosion window is narrow and no Lucide
    # notch pocket binds delta_vis in practice. See RULES-section.)
    vis_caps = []
    for h in holes:
        if h["width_u"] >= VIS_ALIVE_U:
            vis_caps.append((h["width_u"] - COLLAPSE_THRESHOLD_U) / 2)
    for g in gaps:
        if g["width_u"] >= VIS_ALIVE_U:
            vis_caps.append((g["width_u"] - COLLAPSE_THRESHOLD_U) / 2)
    delta_vis = min(vis_caps) if vis_caps else None

    # --- delta_fuse_topo: 0.5u floor on every gap (chosen constant) ---
    all_gap_widths = [g["width_u"] for g in gaps]
    delta_fuse = ((min(all_gap_widths) - GAP_FLOOR_U) / 2
                  if all_gap_widths else None)

    # --- opsz schedule (R6): every feature's death size, sorted ---
    events = []
    for h in holes:
        if h["death_size_px"] is not None:
            events.append({"size_px": h["death_size_px"], "kind": "hole",
                           "surface": h["surface"], "hole": h["hole"],
                           "width_u": h["width_u"]})
    for g in gaps:
        events.append({"size_px": g["death_size_px"], "kind": g["kind"],
                       "surfaces": g["surfaces"],
                       "width_u": g["width_u"]})
    for n in notches:
        events.append({"size_px": n["death_size_px"], "kind": "notch",
                       "surface": n["surface"],
                       "width_u": n["pocket_width_u"]})
    for v in islands:
        if v["death_size_px"] is not None:
            events.append({"size_px": v["death_size_px"], "kind": "island",
                           "surface": v["surface"],
                           "width_u": v["width_u"]})
    events.sort(key=lambda e: -e["size_px"])

    def _deaths_at(size):
        # The probe's margin: a feature at exactly the threshold
        # survives (it renders as a faint 1px line), so deaths are
        # counted strictly below t - 0.04. Notches die by pocket.
        t = GRID / size - DEATH_MARGIN_U
        return {
            "holes": sum(1 for h in holes
                         if h["width_u"] < t),
            "gaps": sum(1 for g in gaps if g["width_u"] < t),
            "notches": sum(1 for n in notches
                           if n["pocket_width_u"] < t),
            "islands": sum(1 for v in islands if v["width_u"] < t),
        }

    return {
        "holes": holes,
        "islands": islands,
        "gaps": gaps,
        "notches": notches,
        "min_hole_inradius_u": _round3(min(
            (h["inradius_u"] for h in holes), default=None)),
        "min_gap_u": _round3(min(
            (g["width_u"] for g in gaps), default=None)),
        "min_merge_u": _round3(min_outer_outer),
        "min_notch_u": _round3(min(
            (n["width_u"] for n in notches), default=None)),
        "delta_max_topo_u": _round3(delta_max),
        "delta_max_binding": binding,
        "delta_vis_topo_u": _round3(delta_vis),
        "delta_fuse_topo_u": _round3(delta_fuse),
        "opsz_schedule": events,
        "deaths_at_16px": _deaths_at(16),
        "deaths_at_12px": _deaths_at(12),
    }


def analyze_critical(name, svg_text):
    """Per-icon critical values + the topological delta prediction.

    Returns {"name", "ok", "critical"}; on failure {"name", "ok":
    False, "failure"}. The prediction delta_predicted_u is computed
    purely from structure (R4+R5+fuse floor) and is cross-checked
    against the empirical delta_applied by crosscheck().
    """
    rec = {"name": name, "ok": False, "failure": None}
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"conversion failed: {e}"
        return rec
    paths = conv["paths"]
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        rec["failure"] = "conversion produced empty outlines"
        return rec
    try:
        union, _dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"union failed: {e}"
        return rec
    if union is None or union.bounds is None or union.area == 0:
        rec["failure"] = "union produced empty outlines"
        return rec
    crit = critical_values(union)
    if "error" in crit:
        rec["failure"] = crit["error"]
        return rec
    # Collapse-adjusted variant: the fair comparison for the empirical
    # delta_topo, which was measured on the union with sub-1.5u
    # details removed (they die anyway and must not constrain delta).
    contours = list(union.contours)
    depths = contour_depths(union)[1]
    drop = collapse_target_contours(contours, depths, abs(union.area))
    if drop:
        adjusted = remove_contours(union, drop)
        if adjusted is not None and adjusted.bounds is not None:
            crit_adj = critical_values(adjusted)
            delta_surv = crit_adj.get("delta_max_topo_u")
        else:
            delta_surv = None
    else:
        delta_surv = crit["delta_max_topo_u"]
    crit["delta_max_topo_surviving_u"] = delta_surv
    crit["collapse_targets_dropped"] = len(drop)
    # Topological prediction of the empirical delta_applied:
    # min(target, vis, fuse, topo-on-surviving), MIN_DELTA floor.
    caps = [DELTA_TARGET]
    if crit["delta_vis_topo_u"] is not None:
        caps.append(crit["delta_vis_topo_u"])
    if crit["delta_fuse_topo_u"] is not None:
        caps.append(crit["delta_fuse_topo_u"])
    if delta_surv is not None:
        caps.append(delta_surv)
    delta_pred = max(0.0, round(min(caps), 2))
    if delta_pred < MIN_DELTA:
        delta_pred = 0.0
    crit["delta_predicted_u"] = delta_pred
    crit["method"] = {
        "flatten_u": FLATTEN_U,
        "inradius_grid_u": [INRADIUS_L1_MAX, INRADIUS_L2, INRADIUS_L3],
        "precision_u": "+/-0.03 (grid 0.01 + flattening 0.02)",
        "notch_search_u": NOTCH_SEARCH_U,
    }
    rec["critical"] = crit
    rec["ok"] = True
    return rec


# ---------------------------------------------------------------------------
# Set-level driver
# ---------------------------------------------------------------------------

def _analyze_job(job):
    name, path = job
    try:
        svg = open(path).read()
    except OSError as e:
        return {"name": name, "ok": False,
                "failure": f"cannot read SVG: {e}"}
    try:
        return analyze_critical(name, svg)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "ok": False,
                "failure": f"analysis crashed: {e}"}


def analyze_set(jobs, workers=4):
    """Analyze a list of (name, svg_path). Returns {name: record}."""
    records = {}
    with Pool(workers) as pool:
        for rec in pool.imap_unordered(_analyze_job, jobs, chunksize=8):
            records[rec["name"]] = rec
    return records


# ---------------------------------------------------------------------------
# Verification against the offset probe (verification, not mechanism)
# ---------------------------------------------------------------------------

def _erosion_empty(hole_path, delta):
    """True iff eroding the hole region by delta leaves nothing.

    NOTE: pathops regenerates a small artifact loop when a region is
    eroded PAST zero (the circular-hole artifact in GENERATION.md
    §9: a circle eroded to exactly zero is empty, but eroding
    further regrows a loop that grows with delta). Emptiness is
    therefore NOT monotonic in delta, so callers must scan upward
    for the FIRST empty delta, never binary-search. Multi-lobed
    regions may have NO empty window at all (one lobe's artifact
    regrows before the last lobe dies) -- see _death_by_trend.
    """
    try:
        eroded = offset_path(hole_path, -delta)
    except Exception:
        return True
    if eroded is None or eroded.bounds is None:
        return True
    return not any(abs(c.area) > 1e-9 for c in eroded.contours)


def _death_by_trend(hole_path, guess, center, span=0.25, step=0.01):
    """Death offset by trend-tracking (multi-lobe fallback).

    Tracks the eroded component nearest the incenter `center` as
    delta varies: a true remnant SHRINKS with delta, an artifact
    loop GROWS. The death is the delta where that component's area
    is minimal. Scans [guess-span, guess+span] in `step` increments
    and returns the argmin (precision ~step).
    """
    best_d, best_a = None, float("inf")
    d = max(0.0, guess - span)
    while d <= guess + span + 1e-9:
        try:
            eroded = offset_path(hole_path, -d)
        except Exception:
            eroded = None
        area = 0.0
        if eroded is not None and eroded.bounds is not None:
            nearest, nearest_d2 = None, float("inf")
            for c in eroded.contours:
                if abs(c.area) <= 1e-9:
                    continue
                b = c.bounds
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                d2 = (cx - center[0]) ** 2 + (cy - center[1]) ** 2
                if d2 < nearest_d2:
                    nearest, nearest_d2 = c, d2
            if nearest is not None and nearest_d2 <= 1.0:
                area = abs(nearest.area)
        if area < best_a:
            best_a, best_d = area, d
        d = round(d + step, 10)
    return round(best_d, 3) if best_d is not None else round(guess, 3)


def hole_death_offset(hole_path, guess=None, center=None, tol=0.005):
    """The outward offset at which a hole dies, by erosion probe.

    Erodes the hole region (offset_path with negative delta): the
    hole dies when its erosion is empty, i.e. at delta = inradius.
    Scans upward in 0.01u steps from just below `guess` (the
    computed inradius, when given) for the FIRST empty erosion,
    then bisects within the last bracket. The scan (not a binary
    search) is essential: pathops regrows an artifact loop past
    zero, so emptiness is not monotonic in delta. If no empty
    erosion is found (multi-lobed hole: one lobe's artifact regrows
    before the last lobe dies), falls back to trend-tracking around
    the incenter (see _death_by_trend).
    Returns the largest delta with a non-empty erosion (within tol).
    """
    b = hole_path.bounds
    hi_cap = max(b[2] - b[0], b[3] - b[1]) / 2 + 0.1
    start = max(0.0, (guess - 0.3) if guess is not None else 0.0)
    # Scan upward for the first empty erosion.
    prev_good = start
    d = round(start + 0.01, 10)
    first_empty = None
    limit = (guess + 1.0) if guess is not None else hi_cap
    while d <= min(limit, hi_cap) + 1e-9:
        if _erosion_empty(hole_path, d):
            first_empty = d
            break
        prev_good = d
        d = round(d + 0.01, 10)
    if first_empty is None:
        # Guess was far off (or the hole is huge): full scan from 0.
        prev_good, d = 0.0, 0.01
        while d <= hi_cap + 1e-9:
            if _erosion_empty(hole_path, d):
                first_empty = d
                break
            prev_good = d
            d = round(d + 0.01, 10)
    if first_empty is None:
        # No empty window (multi-lobed hole): trend-tracking fallback.
        if guess is not None and center is not None:
            return _death_by_trend(hole_path, guess, center)
        return round(hi_cap, 3)
    # Bisect within (prev_good, first_empty]: the artifact loop only
    # appears above the true death, outside this 0.01 bracket.
    lo, hi = prev_good, first_empty
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if _erosion_empty(hole_path, mid):
            hi = mid
        else:
            lo = mid
    return round(lo, 3)


def verify_inradius(icon_dir, sample_names, verbose=True):
    """Compare computed hole inradii against probe-measured death
    offsets on a sample of icons. Returns a list of per-hole rows
    (name, surface, hole, inradius_computed, death_offset_probe,
    abs_error).
    """
    rows = []
    for name in sample_names:
        svg = open(os.path.join(icon_dir, name + ".svg")).read()
        union, _ = union_paths(convert_svg(svg)["paths"])
        surfaces, _ = decompose(union)
        contours = list(union.contours)
        crit = critical_values(union)
        for h in crit["holes"]:
            hole_path = pathops.Path()
            hole_path.addPath(contours[
                surfaces[h["surface"]]["holes"][h["hole"]]])
            center = tuple(h["incenter_u"]) \
                if h.get("incenter_u") else None
            death = hole_death_offset(hole_path, guess=h["inradius_u"],
                                      center=center)
            err = abs(death - h["inradius_u"])
            rows.append({"icon": name, "surface": h["surface"],
                         "hole": h["hole"],
                         "inradius_computed": h["inradius_u"],
                         "death_offset_probe": death,
                         "abs_error": round(err, 3)})
            if verbose:
                print(f"  {name} s{h['surface']}h{h['hole']}: "
                      f"computed={h['inradius_u']:.3f} "
                      f"probe={death:.3f} err={err:.3f}")
    return rows


def merge_offset(surfaces_path, lo=0.0, hi=2.0, tol=0.005, scan=0.02):
    """The outward offset at which two surfaces merge (contour count
    of the two-surface path drops). Scans upward for the FIRST drop
    (counts are not monotonic -- a later split can raise them again)
    and bisects within that bracket."""
    base_n = len(list(surfaces_path.contours))

    def _n(delta):
        try:
            off = offset_path(surfaces_path, delta)
        except Exception:
            return -1
        if off is None or off.bounds is None:
            return -1
        return len(list(off.contours))

    prev_good, d = lo, lo + scan
    first_bad = None
    while d <= hi + 1e-9:
        if 0 <= _n(d) < base_n:
            first_bad = d
            break
        prev_good = d
        d = round(d + scan, 10)
    if first_bad is None:
        return None
    lo, hi = prev_good, first_bad
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if 0 <= _n(mid) < base_n:
            hi = mid
        else:
            lo = mid
    return round(lo, 3)


def split_offset(union_path, lo=0.0, hi=2.0, tol=0.005, scan=0.02):
    """Binary-search the outward offset at which a contour splits
    (contour count rises -- a notch encloses a new hole).

    The contour count is NOT monotonic in delta (merges later drop
    it), so this scans upward in `scan` steps to find the FIRST rise
    and then bisects within that bracket -- the same shape as
    weight_comp.safe_offset_topology.
    """
    base_n = len([c for c in union_path.contours
                  if abs(c.area) > 1e-4])

    def _n(delta):
        try:
            off = offset_path(union_path, delta)
        except Exception:
            return -1
        if off is None or off.bounds is None:
            return -1
        return len([c for c in off.contours if abs(c.area) > 1e-4])

    prev_good, d = lo, lo + scan
    first_bad = None
    while d <= hi + 1e-9:
        if _n(d) > base_n:
            first_bad = d
            break
        prev_good = d
        d = round(d + scan, 10)
    if first_bad is None:
        return None
    lo, hi = prev_good, first_bad
    while hi - lo > tol:
        mid = (lo + hi) / 2
        if _n(mid) > base_n:
            hi = mid
        else:
            lo = mid
    return round(lo, 3)


# ---------------------------------------------------------------------------
# Cross-check against the empirical weight-compensation results
# ---------------------------------------------------------------------------

def crosscheck(records, empirical_path):
    """Compare topological predictions against generated/
    opsz-comp-lucide.json (empirical v3). Returns a summary dict of
    measured agreement/divergence numbers.
    """
    emp = json.load(open(empirical_path))["reports"]
    rows = []
    for name, rec in records.items():
        if not rec.get("ok") or name not in emp:
            continue
        c = rec["critical"]
        e = emp[name]
        rows.append((name, c, e))
    n = len(rows)

    def _cmp(key_c, key_e, tol=0.02):
        agree = sum(1 for _n, c, e in rows
                    if c.get(key_c) is not None
                    and e.get(key_e) is not None
                    and abs(c[key_c] - e[key_e]) <= tol)
        both = sum(1 for _n, c, e in rows
                   if c.get(key_c) is not None
                   and e.get(key_e) is not None)
        return agree, both

    # 1. delta_max_topo_surviving vs empirical delta_topo (capped
    # at 0.6 in the empirical scan). Compare min(computed, 0.6).
    topo_agree = topo_both = 0
    topo_diff = []
    for name, c, e in rows:
        t = c.get("delta_max_topo_surviving_u")
        if t is None:
            t = 0.6  # no topology event: empirical reads 0.6/none
        t = min(t, 0.6)
        topo_both += 1
        if abs(t - e["delta_topo"]) <= 0.02:
            topo_agree += 1
        else:
            topo_diff.append((name, t, e["delta_topo"],
                              e["topo_binding"]))
    # 2. delta_max_topo_surviving vs empirical delta_applied: the
    # topology of the SURVIVING features should allow >= the applied
    # delta for nearly all icons. (The raw delta_max_topo can be
    # below delta_applied when the binding feature is a dying detail
    # the empirical build collapses -- that is expected, not a
    # divergence; it is reported separately below.)
    topo_allows = sum(
        1 for _n, c, e in rows
        if c.get("delta_max_topo_surviving_u") is None
        or c["delta_max_topo_surviving_u"] + 0.02 >= e["delta_applied"])
    raw_allows = sum(
        1 for _n, c, e in rows
        if c.get("delta_max_topo_u") is None
        or c["delta_max_topo_u"] + 0.02 >= e["delta_applied"])
    # 3. delta_predicted vs empirical delta_applied.
    pred_agree = sum(1 for _n, c, e in rows
                     if abs(c["delta_predicted_u"]
                            - e["delta_applied"]) <= 0.02)
    pred_diff = [(name, c["delta_predicted_u"], e["delta_applied"],
                  e["binder"]) for name, c, e in rows
                 if abs(c["delta_predicted_u"]
                        - e["delta_applied"]) > 0.02]
    # 4. delta_vis_topo vs the empirical visibility cap, split by
    # which empirical rule bound it. The JSON's delta_vis is
    # min(bbox delta_vis, delta_probe), so the bbox value is only
    # recoverable when delta_vis < delta_probe (bbox-bound group);
    # when delta_vis == delta_probe the probe capped it (probe-bound
    # group -- wedge holes and split-enclosed holes). The empirical
    # value is inherently <= 0.5 (the probe caps at DELTA_TARGET),
    # so the topological value is capped at 0.5 before comparing.
    # Tolerance 0.03u covers the probe's 0.02 grow-epsilon
    # (exact-1px survival convention) plus grid precision.
    vis_bbox_agree = vis_bbox_n = 0
    vis_probe_agree = vis_probe_n = 0
    vis_diff = []
    for name, c, e in rows:
        v = c.get("delta_vis_topo_u")
        if v is None:
            # No constraining feature: unbounded above the target,
            # equivalent to 0.5 for this comparison.
            v = DELTA_TARGET
        else:
            v = min(v, DELTA_TARGET)
        ev, ep = e.get("delta_vis"), e.get("delta_probe")
        if ev is None or ep is None:
            continue
        if ev < ep - 1e-9:
            # Bbox-bound: delta_vis IS the bbox value.
            vis_bbox_n += 1
            if v is not None and abs(v - ev) <= 0.03:
                vis_bbox_agree += 1
            else:
                vis_diff.append((name, "bbox", v, ev, e["binder"]))
        else:
            # Probe-bound: delta_vis == delta_probe.
            vis_probe_n += 1
            if v is not None and abs(v - ep) <= 0.03:
                vis_probe_agree += 1
            else:
                vis_diff.append((name, "probe", v, ep, e["binder"]))
    # 5. min_gap: topological vs empirical (exact seg-seg both).
    gap_agree, gap_both = _cmp("min_gap_u", "min_gap", tol=0.05)
    gap_diffs = sorted(
        ((abs(c["min_gap_u"] - e["min_gap"]), name, c["min_gap_u"],
          e["min_gap"]) for name, c, e in rows
         if c.get("min_gap_u") is not None
         and e.get("min_gap") is not None),
        reverse=True)[:10]
    # 6. The 2u-gap cluster: icons at empirical delta 0.25 -- what
    # gap half-widths do they actually have?
    cluster = [(name, c, e) for name, c, e in rows
               if abs(e["delta_applied"] - 0.25) < 1e-9]
    cluster_gap = sorted(c["min_gap_u"] for _n, c, _e in cluster
                         if c.get("min_gap_u") is not None)
    cluster_vis = [c.get("delta_vis_topo_u") for _n, c, _e in cluster]
    # 7. Death counts at 16px/12px vs the probe's 42 / 331.
    d16 = {"holes": 0, "gaps": 0, "notches": 0, "islands": 0}
    d12 = {"holes": 0, "gaps": 0, "notches": 0, "islands": 0}
    for _n, c, _e in rows:
        for k in d16:
            d16[k] += c["deaths_at_16px"][k]
            d12[k] += c["deaths_at_12px"][k]
    # 8. Topo-bound icons (empirical binder == topo): do we match?
    topo_bound = [(name, c.get("delta_max_topo_surviving_u"),
                   e["delta_applied"], e["topo_binding"])
                  for name, c, e in rows if e["binder"] == "topo"]
    # 9. Probe-bound icons: does delta_vis_topo reproduce the probe
    # cap (the wedge-hole correction)?
    probe_bound = [(name, c.get("delta_vis_topo_u"),
                    e["delta_probe"], e["delta_applied"])
                   for name, c, e in rows if e["binder"] == "probe"]
    probe_repro = sum(1 for _n, v, p, _a in probe_bound
                      if v is not None and abs(min(v, DELTA_TARGET) - p)
                      <= 0.05)
    return {
        "n_compared": n,
        "topo_delta": {"agree_le_0.02": topo_agree, "n": topo_both,
                       "divergent": sorted(
                           topo_diff, key=lambda r: -abs(r[1] - r[2]))},
        "topo_allows_applied": {"n": topo_allows, "total": n},
        "topo_raw_allows_applied": {"n": raw_allows, "total": n},
        "delta_predicted": {"agree_le_0.02": pred_agree, "n": n,
                            "divergent": sorted(
                                pred_diff,
                                key=lambda r: -abs(r[1] - r[2]))},
        "delta_vis_topo_vs_empirical": {
            "bbox_bound": {"agree_le_0.03": vis_bbox_agree,
                           "n": vis_bbox_n},
            "probe_bound": {"agree_le_0.03": vis_probe_agree,
                            "n": vis_probe_n},
            "divergent": sorted(
                vis_diff,
                key=lambda r: -abs((r[2] or 0) - r[3]))},
        "min_gap": {"agree_le_0.05": gap_agree, "n": gap_both,
                    "worst_diffs": [(nm, a, b) for _d, nm, a, b
                                    in gap_diffs]},
        "delta_025_cluster": {
            "n": len(cluster),
            "min_gap_median": (cluster_gap[len(cluster_gap) // 2]
                               if cluster_gap else None),
            "min_gap_p10": (cluster_gap[len(cluster_gap) // 10]
                            if cluster_gap else None),
            "min_gap_p90": (cluster_gap[9 * len(cluster_gap) // 10]
                            if cluster_gap else None),
            "n_gap_in_1.95_2.05": sum(
                1 for g in cluster_gap if 1.95 <= g <= 2.05),
            "delta_vis_topo_eq_0.25": sum(
                1 for v in cluster_vis
                if v is not None and abs(v - 0.25) <= 0.03),
        },
        "deaths_topological": {"at_16px": d16, "at_12px": d12,
                               "probe_16px": {"holes": 11, "gaps": 31,
                                              "islands": 0},
                               "probe_12px_total": 331},
        "topo_bound_icons": topo_bound,
        "probe_bound_icons": {"n": len(probe_bound),
                              "vis_topo_reproduces_probe_le_0.05":
                                  probe_repro,
                              "rows": probe_bound},
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="Critical values for weight/opsz adjustment, "
                    "derived from the topological representation.")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", nargs="*", default=None)
    ap.add_argument("--icon-dir", default=None)
    ap.add_argument("--out", default=None,
                    help="write per-icon critical records here "
                         "(default: dist/critical.json)")
    ap.add_argument("--merge", action="store_true",
                    help="merge the 'critical' key into "
                         "dist/topology.json (preserving content)")
    ap.add_argument("--topology", default=None,
                    help="dist/topology.json path (default: "
                         "dist/topology.json)")
    ap.add_argument("--verify", action="store_true",
                    help="run the inradius verification sample")
    ap.add_argument("--verify-names", nargs="*", default=None)
    ap.add_argument("--crosscheck", action="store_true",
                    help="cross-check against the empirical v3 JSON")
    ap.add_argument("--empirical", default=None,
                    help="empirical JSON path (default: "
                         "generated/opsz-comp-lucide.json)")
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    icon_dir = args.icon_dir or os.path.join(
        root, "node_modules", "lucide-static", "icons")
    topo_path = args.topology or os.path.join(root, "dist",
                                              "topology.json")
    emp_path = args.empirical or os.path.join(
        root, "generated", "opsz-comp-lucide.json")

    if args.verify:
        names = args.verify_names or [
            "heart", "ship-wheel", "circle", "target", "settings",
            "home", "cherry", "land-plot", "citrus", "eye", "film",
            "globe-off", "palmtree", "loader-circle", "donut",
            "circle-dot", "bike", "beer-off", "bug-off", "qr-code"]
        print(f"verifying inradii on {len(names)} icons ...")
        rows = verify_inradius(icon_dir, names)
        errs = [r["abs_error"] for r in rows]
        print(f"holes verified: {len(rows)}")
        if errs:
            print(f"mean abs error: {sum(errs) / len(errs):.4f}u  "
                  f"max: {max(errs):.4f}u  "
                  f"n > 0.03: {sum(1 for e in errs if e > 0.03)}")
        out = os.path.join(root, "topology", "renders",
                           "inradius-verification.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w") as f:
            json.dump(rows, f, indent=1)
        print(f"wrote {out}")
        return

    if args.names:
        names = sorted(set(args.names))
    else:
        names = sorted(f[:-4] for f in os.listdir(icon_dir)
                       if f.endswith(".svg"))
    jobs = [(n, os.path.join(icon_dir, n + ".svg")) for n in names]
    print(f"computing critical values for {len(jobs)} icons "
          f"with {args.workers} workers ...")
    t0 = time.time()
    records = analyze_set(jobs, workers=args.workers)
    elapsed = time.time() - t0
    ok = sum(1 for r in records.values() if r.get("ok"))
    print(f"ok: {ok}/{len(records)} in {elapsed:.1f}s")
    for n, r in sorted(records.items()):
        if not r.get("ok"):
            print(f"  FAILED {n}: {r['failure']}")
    out_path = args.out or os.path.join(root, "dist", "critical.json")
    with open(out_path, "w") as f:
        json.dump({"elapsed_s": round(elapsed, 1),
                   "records": {n: records[n] for n in sorted(records)}},
                  f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")

    if args.merge:
        data = json.load(open(topo_path))
        merged = 0
        for n, rec in records.items():
            if n in data["records"] and rec.get("ok"):
                data["records"][n]["critical"] = rec["critical"]
                merged += 1
        with open(topo_path, "w") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        print(f"merged 'critical' into {merged} records in {topo_path}")

    if args.crosscheck:
        print("cross-checking against the empirical v3 results ...")
        result = crosscheck(records, emp_path)
        cc_path = os.path.join(root, "topology", "renders",
                               "crosscheck.json")
        os.makedirs(os.path.dirname(cc_path), exist_ok=True)
        with open(cc_path, "w") as f:
            json.dump(result, f, indent=1)
        print(f"wrote {cc_path}")
        t = result["topo_delta"]
        print(f"delta_topo agreement (<=0.02u): "
              f"{t['agree_le_0.02']}/{t['n']}")
        print(f"topo allows applied delta: "
              f"{result['topo_allows_applied']['n']}/"
              f"{result['topo_allows_applied']['total']}")
        p = result["delta_predicted"]
        print(f"delta_predicted agreement (<=0.02u): "
              f"{p['agree_le_0.02']}/{p['n']}")
        v = result["delta_vis_topo_vs_empirical"]
        print(f"delta_vis_topo agreement (<=0.03u): bbox-bound "
              f"{v['bbox_bound']['agree_le_0.03']}/{v['bbox_bound']['n']}, "
              f"probe-bound "
              f"{v['probe_bound']['agree_le_0.03']}/{v['probe_bound']['n']}")
        g = result["min_gap"]
        print(f"min_gap agreement (<=0.05u): {g['agree_le_0.05']}/{g['n']}")
        print(f"deaths at 16px (topological): "
              f"{result['deaths_topological']['at_16px']} "
              f"(probe: holes 11, gaps 31, islands 0)")
        print(f"deaths at 12px (topological): "
              f"{result['deaths_topological']['at_12px']} "
              f"(probe total: 331)")


if __name__ == "__main__":
    main()
