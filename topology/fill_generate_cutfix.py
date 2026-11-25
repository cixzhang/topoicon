#!/usr/bin/env python3
"""Phase 2 — outline -> filled generator + comparison against masters.

Implements Cindy's four fill patterns as a derivation engine (see
TOPOLOGY.md §14), generates filled icons for the 1,810 shared icons,
and compares each against its lucide-extended master by geometric
diff (XOR area) + structural diff (surface/hole counts).

Generator rules (from the Phase 1 measurements):
  - 0-hole top-level surface: keep as-is.
  - 1-hole surface: fill the hole (P3: 93.0% of masters fill).
  - 2-hole surface: bridge >= 4u -> fill both (75% of wide-bridge
    masters); bridge < 4u -> CUT along the bridge midline (default;
    CUT 149 vs FILL_ONE 141 — the choice is geometrically ambiguous,
    flagged AMBIGUOUS_2HOLE).
  - >=3-hole surface: stay single, fill all holes (57% of masters;
    INVERSION 24% is not predictable from geometry, flagged
    AMBIGUOUS_MULTI).
  - Island (depth >= 2): becomes a hole in the containing filled
    region (P1: 99.0%); its own holes become solid dots (inversion).
    Islands are processed in depth order so deeper islands find
    their parent dots.

Strategy flag (experiment, 2026-11-24): --strategy replaces the
narrow-bridge CUT with FILL_ONE — fill exactly one hole of a
2-hole surface. "fill-one-largest" fills the larger hole by area;
"fill-one-island" fills the hole containing an island when exactly
one does, else the larger. The shipped default stays "baseline"
(CUT); the strategies are measured, not shipped (TOPOLOGY.md §14,
"The FILL_ONE strategy").

The CUT: sample the midline between the two hole polygons (midpoints
of nearest vertex pairs where the holes are within 3u), chain and
binomial-smooth it, extend it to the outer boundary, and thicken to
a 2u channel by stroking the midline (round caps/joins), then
subtract from the outer region. (The first version unioned 12-gon
discs along the raw samples; the 30° facet corners were the jagged
cutout — see TOPOLOGY.md §14, "The jagged cutout".)

Usage: .venv/bin/python topology/fill_generate.py [--workers N]
       [--names a b c] [--out PATH]
Output: topology/fill-generated.json (default)
"""
import argparse
import json
import math
import os
import sys
from collections import Counter
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from fill_rules import (OUTLINE_DIR, EXTENDED_DIR, decompose_form,
                        hole_fates, inter_area, path_area,
                        point_in_poly, point_to_poly_distance,
                        poly_centroid)
from topology import decompose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "topology", "fill-generated.json")

BRIDGE_WIDE = 4.0      # 2-hole: bridge >= this -> FILL_BOTH
CUT_HALF_WIDTH = 1.0   # cut channel half-width (2u gap, the stroke)
CUT_MAX_DIST = 3.0     # midline samples only where holes are this close
CUT_STRAIGHTEN = True  # prototype: straighten nearly-straight
# midlines to their TLS line (see straighten_chain). Disable with
# --no-straighten for the baseline comparison run.
CUT_STRAIGHTEN_TOL = 0.35  # max interior residual (u) for straightening
MATCH_XOR = 2.0        # XOR area below this counts as a match


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def path_to_svg_d(p):
    """Serialize a pathops path to an SVG path-data string.

    The segments API yields string verbs ('moveTo', 'lineTo',
    'qCurveTo', 'curveTo', 'closePath') with CONSECUTIVE same-verb
    segments coalesced into one entry:
    - lineTo: each point is a line end.
    - curveTo: points group into (control1, control2, end) triples.
    - qCurveTo: implied-midpoint ends — with points p0..pn, the
      quads are Q(p0, mid(p0,p1)), Q(p1, mid(p1,p2)), ...,
      Q(p_{n-1}, pn) where pn is the final end. A strip with no
      current point (first segment of a contour) is a CLOSED strip:
      it starts at mid(p_last, p_first) and wraps.
    (The first version of this function compared against the
    PathVerb enum and dropped every curve — target rendered blank.)
    """
    if p is None:
        return ""
    parts = []
    try:
        segs = list(p.segments)
    except Exception:
        return ""
    cur = None  # current point (None after close / at start)

    def fmt(pt):
        # 3 decimals (was 2): a contour's start/end points can
        # straddle a rounding boundary at 2 decimals and land 0.01u
        # apart (pyramid: M2.00,17.74 vs L2.00,17.75), manufacturing
        # a phantom closing edge and two ~60 deg corners in any
        # turning-angle analysis of the stored path. At 3 decimals
        # the worst straddle is 0.001u — below any metric threshold.
        return f"{pt[0]:.3f},{pt[1]:.3f}"

    def mid(a, b):
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)

    for verb, pts in segs:
        v = verb if isinstance(verb, str) else getattr(verb, "name",
                                                       str(verb))
        vl = v.lower()
        if vl == "moveto":
            if cur is not None:
                parts.append("Z")
            parts.append("M" + fmt(pts[0]))
            cur = pts[0]
        elif vl == "lineto":
            for pt in pts:
                if pt is None:
                    continue
                # Skip degenerate zero-length segments: Skia emits
                # repeated lineTo points at T-junctions where strokes
                # merge into a body (ruler: lineTo to the same point
                # 3x). They are invisible in rendering but poison
                # turning-angle analysis (atan2 of a zero-length edge
                # is garbage) and bloat the stored paths. Epsilon
                # 0.001u, not exact equality: Skia also emits
                # NEARLY-coincident points (brain: two points 0.0003u
                # apart) that format to the same 3-decimal string.
                # A sub-0.001u edge is geometrically meaningless
                # (100x below the flattening tolerance).
                if (cur is not None
                        and abs(pt[0] - cur[0]) <= 0.001
                        and abs(pt[1] - cur[1]) <= 0.001):
                    continue
                parts.append("L" + fmt(pt))
                cur = pt
        elif vl == "curveto":
            clean = [pt for pt in pts if pt is not None]
            for i in range(0, len(clean) - 2, 3):
                c1, c2, e = clean[i], clean[i + 1], clean[i + 2]
                parts.append(f"C{fmt(c1)} {fmt(c2)} {fmt(e)}")
                cur = e
        elif vl == "qcurveto":
            clean = [pt for pt in pts if pt is not None]
            if len(clean) < 2:
                continue
            if cur is None:
                # Closed strip: start at the wrap midpoint.
                start = mid(clean[-1], clean[0])
                parts.append("M" + fmt(start))
                cur = start
                for i, c in enumerate(clean):
                    e = mid(c, clean[(i + 1) % len(clean)])
                    parts.append(f"Q{fmt(c)} {fmt(e)}")
                    cur = e
            else:
                for i in range(len(clean) - 1):
                    c = clean[i]
                    e = (mid(c, clean[i + 1])
                         if i < len(clean) - 2 else clean[i + 1])
                    parts.append(f"Q{fmt(c)} {fmt(e)}")
                    cur = e
        elif vl == "closepath":
            parts.append("Z")
            cur = None
    if cur is not None:
        parts.append("Z")
    return " ".join(parts)


def disc_path(cx, cy, r, n=48):
    """A disc as a pathops path (n-gon).

    n=48 (was 12): the 12-gon facets were the visible jaggedness in
    the CUT channel — its boundary turned 30° at every vertex.
    A 48-gon has sagitta 0.002u, effectively smooth. (The channel
    itself is now a ribbon, see ribbon_channel; discs remain only
    as the no-chain fallback.)
    """
    p = pathops.Path()
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        if i == 0:
            p.moveTo(x, y)
        else:
            p.lineTo(x, y)
    p.close()
    return p


def smooth_polyline(pts, passes=2):
    """Binomial [1,2,1]/4 smoothing of an open polyline, endpoints
    fixed. Kills the nearest-pair midpoint zigzag (a pure
    alternation is removed in one pass) while keeping the path
    close to the original — the channel is 2u wide in a ~2u bridge,
    so sub-0.1u lateral shifts are harmless."""
    pts = list(pts)
    for _ in range(passes):
        if len(pts) < 3:
            break
        new = [pts[0]]
        for i in range(1, len(pts) - 1):
            new.append(((pts[i - 1][0] + 2 * pts[i][0] + pts[i + 1][0]) / 4,
                        (pts[i - 1][1] + 2 * pts[i][1] + pts[i + 1][1]) / 4))
        new.append(pts[-1])
        pts = new
    return pts


def _tls_line(pts):
    """Total-least-squares line through pts. Returns ((mx, my),
    (dx, dy), max_residual): the centroid, the unit direction of
    the principal axis, and the largest perpendicular distance of
    a point from the line."""
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    dx, dy = math.cos(theta), math.sin(theta)
    res = max(abs((p[0] - mx) * (-dy) + (p[1] - my) * dx)
              for p in pts)
    return (mx, my), (dx, dy), res


def straighten_chain(chain, tol=CUT_STRAIGHTEN_TOL):
    """Replace a nearly-straight smoothed midline with its TLS line.

    Diagnosis (TOPOLOGY.md §14, "The curving cutout"): the chain
    ends hook toward the nearest hole corner — corner pairs at the
    sampling threshold (min_d + 1u) have midpoints off the bridge
    axis (ev-charger: the last point sits 0.5u off-axis, d1-d2 =
    +1.0u) — and binomial smoothing fixes the endpoints, so the
    hook survives and the extension projects it (24deg off-axis).
    The midline BODY is straight (ev-charger: y = 7.00, d1-d2 = 0
    exactly, for 6 of 10 points).

    When the chain's interior fits a line within `tol`, the bridge
    is straight and the channel should be too: return the 2-point
    segment between the projections of the original endpoints onto
    the line, so the extension follows the line direction. The
    interior (endpoints dropped) is fitted because the ends are
    exactly the unreliable part. A genuinely curved bridge (home's
    door wrap, ~5u residual) never triggers. Severance is
    unaffected: the channel still spans boundary to boundary; only
    the seam moves, by at most `tol`. Returns (new_chain,
    triggered, max_residual).
    """
    if len(chain) < 3:
        return chain, False, 0.0
    interior = chain[1:-1] if len(chain) >= 5 else chain
    (mx, my), (dx, dy), max_res = _tls_line(interior)
    if max_res > tol:
        return chain, False, max_res

    def proj(p):
        t = (p[0] - mx) * dx + (p[1] - my) * dy
        return (mx + t * dx, my + t * dy)

    return [proj(chain[0]), proj(chain[-1])], True, max_res


def ribbon_channel(chain, half_width=1.0):
    """A smooth cut channel: the midline polyline stroked to a 2u
    capsule with round caps and round joins (Skia's stroker — the
    same tool convert.py's offset_path uses). Round joins handle
    tight midline turns correctly: the first ribbon attempt offset
    the polyline by hand, and its inner side self-intersected at
    turns tighter than the half-width (home's bridge wraps the
    door), leaving micro-spurs. Returns a pathops Path, or None
    when the chain is degenerate or stroking fails."""
    if len(chain) < 2:
        return None
    p = pathops.Path()
    p.moveTo(*chain[0])
    for pt in chain[1:]:
        p.lineTo(*pt)
    try:
        # Path.stroke() mutates in place; p is a fresh path.
        p.stroke(half_width * 2, pathops.LineCap.ROUND_CAP,
                 pathops.LineJoin.ROUND_JOIN, 4.0)
    except Exception:
        return None
    # Stroke generates CONIC verbs for round joins/caps; ops need
    # QUAD (same as offset_path).
    p.convertConicsToQuads()
    try:
        p = pathops.simplify(p, fix_winding=True)
    except Exception:
        pass
    if p is None or p.bounds is None:
        return None
    return p


def op_paths(a, b, op):
    """pathops op with a None-tolerant wrapper."""
    if a is None:
        return b
    if b is None:
        return a
    try:
        return pathops.op(a, b, op)
    except Exception:
        return a


# ---------------------------------------------------------------------------
# The CUT
# ---------------------------------------------------------------------------

def _subsample(poly, spacing=0.5):
    """Resample a polygon's boundary at ~`spacing` arc-length
    intervals, interpolating along edges. (Picking every Nth vertex
    fails: flattened polygons have few vertices on straight runs, so
    index-subsampling repeats the same corners and the midline
    clusters instead of tracing the bridge.)"""
    n = len(poly)
    edges = []
    total = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        length = math.hypot(x2 - x1, y2 - y1)
        edges.append((x1, y1, x2, y2, length))
        total += length
    if total < 1e-9 or not edges:
        return list(poly)
    pts = []
    target = 0.0
    ei = 0
    pos = 0.0
    while target < total:
        while ei < len(edges) and pos + edges[ei][4] < target:
            pos += edges[ei][4]
            ei += 1
        if ei >= len(edges):
            break
        x1, y1, x2, y2, length = edges[ei]
        t = (target - pos) / length if length > 0 else 0.0
        pts.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
        target += spacing
    return pts


def _midline_chain(samples, end_radius=1.5, walk_radius=3.0):
    """Order unordered midline samples into a chain (nearest-neighbor
    walk from an endpoint). Samples are first clustered (0.8u) —
    the raw midpoints bunch at corners, so unclustered endpoints
    have several neighbours and the end detection fails. Returns
    the ordered list, or None if the samples form a closed loop /
    blob with no clear ends, or if the walk stalls early (a stub
    chain that does not span the sample cloud).

    The two radii are decoupled on purpose, and each is load-bearing:
    - END detection needs the ORIGINAL 1.5u radius. The ends are
      the points with <=1 neighbour within 1.5u. A smaller radius
      invents fake interior ends from uneven cluster spacing (mail
      and calendar regressed at 1.2u); the diameter pair is wrong
      for U-shaped clouds (home's diameter runs corner-to-opposite-
      tip, not tip-to-tip).
    - The WALK needs a GENEROUS 3.0u radius. Greedy cluster centres
      along a line can sit >1.5u apart, which stalled the old
      fixed-radius walk after 3 points on keyboard-music's long
      straight bridge and silently produced a 2u channel stub (the
      cut never severed). The walk always takes the NEAREST
      unvisited point, so the generous radius only bridges genuine
      gaps — it cannot jump across a bend while a nearer along-path
      point exists.
    Validation: the walk must visit >=70% of the clustered points
    AND the chain must span >=80% of the end-to-end distance;
    otherwise the caller falls back to the other grid, then to
    discs.
    """
    if len(samples) < 2:
        return list(samples)
    # Greedy clustering (0.8u): merge each point's neighbourhood
    # into its centroid.
    remaining = list(samples)
    clustered = []
    while remaining:
        seed = remaining.pop(0)
        group = [seed]
        rest = []
        for p in remaining:
            if (p[0] - seed[0]) ** 2 + (p[1] - seed[1]) ** 2 <= 0.8 ** 2:
                group.append(p)
            else:
                rest.append(p)
        remaining = rest
        clustered.append((sum(p[0] for p in group) / len(group),
                          sum(p[1] for p in group) / len(group)))
    samples = clustered
    nbrs = []
    for i, p in enumerate(samples):
        n = sum(1 for j, q in enumerate(samples)
                if i != j and (p[0] - q[0]) ** 2 +
                (p[1] - q[1]) ** 2 <= end_radius ** 2)
        nbrs.append(n)
    ends = [i for i, n in enumerate(nbrs) if n <= 1]
    if len(ends) < 2:
        return None
    # The ends are the two most distant low-neighbour points (a
    # stub chain's interior can fake an extra end; the true ends
    # are the farthest apart).
    best, best_d2 = (ends[0], ends[1]), -1.0
    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            d2 = ((samples[ends[a]][0] - samples[ends[b]][0]) ** 2 +
                  (samples[ends[a]][1] - samples[ends[b]][1]) ** 2)
            if d2 > best_d2:
                best, best_d2 = (ends[a], ends[b]), d2
    end_dist = math.sqrt(best_d2)
    remaining = set(range(len(samples)))
    chain = [best[0]]
    remaining.discard(best[0])
    while remaining:
        last = samples[chain[-1]]
        nearest, nearest_d2 = None, walk_radius ** 2
        for i in remaining:
            q = samples[i]
            d2 = (q[0] - last[0]) ** 2 + (q[1] - last[1]) ** 2
            if d2 < nearest_d2:
                nearest, nearest_d2 = i, d2
        if nearest is None:
            break
        chain.append(nearest)
        remaining.discard(nearest)
    if len(chain) < 0.7 * len(samples):
        return None
    span = math.hypot(samples[chain[-1]][0] - samples[chain[0]][0],
                      samples[chain[-1]][1] - samples[chain[0]][1])
    if span < 0.8 * end_dist:
        return None
    return [samples[i] for i in chain]


def _extend_to_boundary(chain, outer_poly, step=0.8, max_dist=14.0):
    """Extend a midline chain's ends toward the outer boundary (so
    the cut severs the surface instead of becoming an interior slot).
    Returns (start_ext, end_ext): the extra points beyond chain[0]
    (ordered nearest-to-chain first) and beyond chain[-1]."""
    exts = ([], [])
    if len(chain) < 2:
        return exts
    for slot, (end_idx, nb_idx) in enumerate(((0, 1), (-1, -2))):
        end = chain[end_idx]
        prev = chain[nb_idx]
        dx, dy = end[0] - prev[0], end[1] - prev[1]
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        dx, dy = dx / length, dy / length
        x, y = end
        d = 0.0
        while d < max_dist:
            x += dx * step
            y += dy * step
            d += step
            exts[slot].append((x, y))
            if not point_in_poly((x, y), outer_poly):
                break
    return exts


def _ribbon_sane(chan, chain, half_width=1.0):
    """Sanity check for a ribbon channel: its area must be close to
    the capsule area (length x 2w + pi*w^2, the tube formula). A
    midline turn tighter than the half-width makes the offset
    self-intersect and the area collapses — that case falls back
    to discs."""
    if chan is None or chan.bounds is None:
        return False
    length = sum(math.hypot(chain[i + 1][0] - chain[i][0],
                            chain[i + 1][1] - chain[i][1])
                 for i in range(len(chain) - 1))
    expected = length * 2 * half_width + math.pi * half_width ** 2
    area = abs(chan.area)
    return 0.5 * expected <= area <= 1.5 * expected


def cut_channel(h1_poly, h2_poly, outer_poly=None):
    """The 2u cut channel along the midline between two hole polygons.

    Midline samples are midpoints of nearest vertex pairs where the
    holes are within (min_distance + 1u) — the bridge zone, adapting
    to wide bridges (lock's is 3.6u). The samples are chained into
    a midline, binomial-smoothed (the raw midpoints zigzag by up
    to ~0.5u), extended at both ends to the outer boundary so the
    cut severs the surface, and built as a smooth channel by
    stroking the midline to a 2u capsule (round caps/joins). (The
    first version unioned 12-gon discs along the raw samples; its
    boundary turned 30° at every vertex — the jagged cutout Cindy
    saw. The stroked boundary turns ~0° on straight runs.) Falls
    back to a union of smooth 48-gon discs when the samples don't
    chain or the ribbon self-intersects. Returns a pathops path
    (or None).
    """
    a = _subsample(h1_poly)
    b = _subsample(h2_poly)
    pairs = []
    min_d2 = float("inf")
    for p in a:
        best, best_d = None, float("inf")
        for q in b:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = q, d
        pairs.append((p, best, best_d))
        min_d2 = min(min_d2, best_d)
    for q in b:
        best, best_d = None, float("inf")
        for p in a:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = p, d
        pairs.append((q, best, best_d))
        min_d2 = min(min_d2, best_d)
    thresh = (math.sqrt(min_d2) + 1.0) ** 2
    samples = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
               for p, q, d2 in pairs if d2 <= thresh]
    # Deduplicate twice: fine (0.4u) for the channel body (accurate
    # seam), coarse (1.0u) for the chaining — the coarse grid merges
    # the parallel sample rows the two holes' sampling directions
    # produce (~0.8u apart), which otherwise defeat end detection.
    def _dedup(grid):
        seen = set()
        out = []
        for x, y in samples:
            key = (round(x / grid), round(y / grid))
            if key not in seen:
                seen.add(key)
                out.append((x, y))
        return out
    uniq = _dedup(0.4)
    if not uniq:
        return None
    # Chain the fine samples first (accurate end tangents); fall
    # back to the coarse grid when the fine chain fails (parallel
    # sample rows defeat end detection — calendar).
    chain = _midline_chain(uniq) or _midline_chain(_dedup(1.0))
    ext = ([], [])
    if chain is not None:
        # Smooth before extending: the raw chain zigzags, and the
        # extension tangents come from its end segments.
        chain = smooth_polyline(chain, passes=2)
        if CUT_STRAIGHTEN:
            # Straighten nearly-straight midlines (the hooked ends
            # otherwise tilt the extension — see straighten_chain).
            chain, _trig, _res = straighten_chain(chain)
        if outer_poly is not None:
            ext = _extend_to_boundary(chain, outer_poly)
            extended = list(reversed(ext[0])) + chain + ext[1]
        else:
            extended = chain
        chan = ribbon_channel(extended, CUT_HALF_WIDTH)
        if chan is not None and _ribbon_sane(chan, extended,
                                             CUT_HALF_WIDTH):
            return chan
    # Fallback (no chain, or the ribbon self-intersected): union of
    # smooth 48-gon discs at the fine samples, extended as before.
    if chain is not None:
        uniq = uniq + ext[0] + ext[1]
    chan = None
    for x, y in uniq:
        chan = op_paths(chan, disc_path(x, y, CUT_HALF_WIDTH),
                        pathops.PathOp.UNION)
    return chan


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def _fill_one_choice(h1, h2, strategy):
    """Which hole of a 2-hole surface to fill (index 0 or 1), + basis.

    "fill-one-largest": the larger hole by area. "fill-one-island":
    the hole containing an island when exactly one does (the kept
    hole never has an island in the 141 FILL_ONE masters, §14 P4),
    else the larger by area. Ties go to hole 0.
    """
    if strategy == "fill-one-island":
        i1, i2 = h1.get("has_island"), h2.get("has_island")
        if i1 and not i2:
            return 0, "island"
        if i2 and not i1:
            return 1, "island"
    return (0, "largest") if h1["area"] >= h2["area"] else (1, "largest")


def generate(outline, strategy="baseline"):
    """Outline decomposition -> (filled union path, decisions).

    decisions: per-surface {surface, n_holes, depth, rule, detail}.
    Rules: KEEP (0-hole), FILL (1-hole), FILL_BOTH (2-hole wide
    bridge), CUT (2-hole narrow bridge), FILL_ONE (2-hole narrow
    bridge under --strategy fill-one-*, fills exactly one hole),
    MULTI_FILL (>=3 holes), ISLAND_HOLE / ISLAND_DOT (islands).
    strategy: "baseline" (shipped default), "fill-one-largest",
    "fill-one-island".
    """
    union = None
    decisions = []
    top_level = [s for s in outline["surfaces"] if s["depth"] == 0]
    islands = sorted(
        (s for s in outline["surfaces"] if s["depth"] >= 2),
        key=lambda s: s["depth"])
    surf_index = {id(s): i for i, s in enumerate(outline["surfaces"])}
    for s in top_level:
        si = surf_index[id(s)]
        n = len(s["holes"])
        if n == 0:
            union = op_paths(union, s["ink_path"],
                             pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": 0,
                              "depth": 0, "rule": "KEEP"})
        elif n == 1:
            union = op_paths(union, s["outer_path"],
                             pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": 1,
                              "depth": 0, "rule": "FILL"})
        elif n == 2:
            h1, h2 = s["holes"]
            bw = _bridge_width(h1, h2)
            if bw >= BRIDGE_WIDE:
                union = op_paths(union, s["outer_path"],
                                 pathops.PathOp.UNION)
                decisions.append({"surface": si, "n_holes": 2,
                                  "depth": 0, "rule": "FILL_BOTH",
                                  "bridge_width": round(bw, 2)})
            else:
                if strategy in ("fill-one-largest", "fill-one-island"):
                    fi, basis = _fill_one_choice(h1, h2, strategy)
                    kept = h2 if fi == 0 else h1
                    filled = h1 if fi == 0 else h2
                    region = op_paths(s["outer_path"], kept["path"],
                                      pathops.PathOp.DIFFERENCE)
                    union = op_paths(union, region,
                                     pathops.PathOp.UNION)
                    decisions.append({
                        "surface": si, "n_holes": 2, "depth": 0,
                        "rule": "FILL_ONE",
                        "bridge_width": round(bw, 2),
                        "filled_hole": fi, "basis": basis,
                        "filled_area": round(filled["area"], 2),
                        "kept_area": round(kept["area"], 2)})
                else:
                    chan = cut_channel(h1["poly"], h2["poly"],
                                       s["outer_poly"])
                    region = s["outer_path"]
                    if chan is not None:
                        region = op_paths(region, chan,
                                          pathops.PathOp.DIFFERENCE)
                    union = op_paths(union, region,
                                     pathops.PathOp.UNION)
                    decisions.append({"surface": si, "n_holes": 2,
                                      "depth": 0, "rule": "CUT",
                                      "bridge_width": round(bw, 2),
                                      "cut": chan is not None})
        else:
            union = op_paths(union, s["outer_path"],
                             pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": n,
                              "depth": 0, "rule": "MULTI_FILL"})
    # Islands, shallowest first: each becomes a hole in the filled
    # region containing it; its own holes become solid dots.
    for s in islands:
        si = surf_index[id(s)]
        # Does the island overlap the current filled union at all?
        ov = inter_area(s["outer_path"], union)
        frac = ov / max(path_area(s["outer_path"]), 1e-9)
        if frac < 0.2:
            decisions.append({"surface": si,
                              "n_holes": len(s["holes"]),
                              "depth": s["depth"],
                              "rule": "ISLAND_DROPPED",
                              "overlap": round(frac, 3)})
            continue
        union = op_paths(union, s["outer_path"],
                         pathops.PathOp.DIFFERENCE)
        n_dots = 0
        for h in s["holes"]:
            union = op_paths(union, h["path"],
                             pathops.PathOp.UNION)
            n_dots += 1
        decisions.append({"surface": si,
                          "n_holes": len(s["holes"]),
                          "depth": s["depth"],
                          "rule": "ISLAND_HOLE", "dots": n_dots})
    return union, decisions


def _bridge_width(h1, h2):
    """Min distance between two hole polygons (vertex-level)."""
    best = float("inf")
    for p in _subsample(h1["poly"], 0.5):
        d = point_to_poly_distance(p, h2["poly"])
        if d < best:
            best = d
    return best


# ---------------------------------------------------------------------------
# Comparison + delta categorization
# ---------------------------------------------------------------------------

def categorize(name, outline, filled_master, decisions, gen_union,
               xor_area, phase1, added_area=0.0):
    """Assign the delta cause for one icon.

    Compares the generator's per-surface decisions against the
    master's per-surface outcomes (from Phase 1 data) and attributes
    the XOR to the largest contributor.
    """
    if xor_area < MATCH_XOR:
        return "MATCH", None
    rec = phase1.get(name, {}) if phase1 else {}
    # Per-surface outcome comparison.
    two_outcomes = {t["surface"]: t["outcome"]
                    for t in rec.get("two_hole", [])}
    # The master's filled hole per 2-hole surface (FILL_ONE only):
    # the per_hole entry whose verdict is FILLED. Lets the FILL_ONE
    # strategies distinguish "right choice, wrong hole" from a
    # correct fill.
    two_filled = {}
    for t in rec.get("two_hole", []):
        filled = [i for i, ph in enumerate(t.get("per_hole", []))
                  if ph.get("verdict") == "FILLED"]
        two_filled[t["surface"]] = filled[0] if len(filled) == 1 \
            else None
    multi_modes = {m["surface"]: m["mode"]
                   for m in rec.get("multi_hole", [])}
    multi_kept = {m["surface"]: m["n_kept"]
                  for m in rec.get("multi_hole", [])}
    one_verdicts = {o["surface"]: o["verdict"]
                    for o in rec.get("one_hole", [])}
    island_verdicts = {i["surface"]: i["verdict"]
                       for i in rec.get("islands", [])}
    causes = []
    for d in decisions:
        si, rule = d["surface"], d["rule"]
        if rule == "CUT" and two_outcomes.get(si) in (
                "FILL_ONE", "FILL_BOTH", "KEEP_BOTH"):
            causes.append(("AMBIGUOUS_2HOLE",
                           f"surface {si}: generated CUT, master "
                           f"{two_outcomes[si]}"))
        elif rule == "FILL_BOTH" and two_outcomes.get(si) in (
                "CUT", "FILL_ONE", "KEEP_BOTH", "SPLIT_OTHER"):
            causes.append(("AMBIGUOUS_2HOLE",
                           f"surface {si}: generated FILL_BOTH, master "
                           f"{two_outcomes[si]}"))
        elif rule == "FILL_ONE" and two_outcomes.get(si) in (
                "CUT", "FILL_BOTH", "KEEP_BOTH", "SPLIT_OTHER"):
            causes.append(("AMBIGUOUS_2HOLE",
                           f"surface {si}: generated FILL_ONE, master "
                           f"{two_outcomes[si]}"))
        elif rule == "FILL_ONE" and two_outcomes.get(si) == "FILL_ONE" \
                and two_filled.get(si) is not None \
                and d.get("filled_hole") is not None \
                and d["filled_hole"] != two_filled[si]:
            causes.append(("AMBIGUOUS_2HOLE",
                           f"surface {si}: generated FILL_ONE (wrong "
                           f"hole), master FILL_ONE"))
        elif rule == "MULTI_FILL" and multi_modes.get(si) in (
                "INVERSION", "SPLIT"):
            causes.append(("AMBIGUOUS_MULTI",
                           f"surface {si}: generated SINGLE, master "
                           f"{multi_modes[si]}"))
        elif rule == "MULTI_FILL" and multi_kept.get(si, 0) > 0:
            causes.append(("RULE_GAP_P3KEPT",
                           f"surface {si}: master kept "
                           f"{multi_kept[si]} hole(s) (small details)"))
        elif rule == "FILL" and one_verdicts.get(si) == "KEPT":
            causes.append(("RULE_GAP_P3KEPT",
                           f"surface {si}: master kept the hole "
                           f"(semantic detail)"))
        elif rule == "FILL" and one_verdicts.get(si) == "VOID":
            causes.append(("REDRAW",
                           f"surface {si}: master restructured the "
                           f"hole region"))
        elif rule == "ISLAND_HOLE" and island_verdicts.get(si) in (
                "VANISHED", "INK"):
            causes.append(("REDRAW",
                           f"surface {si}: master dropped/absorbed "
                           f"the island ({island_verdicts[si]})"))
        elif rule == "ISLAND_DROPPED":
            causes.append(("RULE_GAP_CUT",
                           f"surface {si}: island lost (no parent "
                           f"region — CUT removed it)"))
    if not causes:
        if added_area >= 5.0:
            return "REDRAW", (
                f"master added {added_area:.0f}u² of content the "
                f"outline has no counterpart for")
        # Delta with no per-surface explanation: redrawn boundaries,
        # grooves, or seam placement.
        return "REDRAW_OTHER", (
            "no per-surface rule mismatch; likely redrawn boundaries, "
            "grooves, or seam placement")
    # Priority: the first cause is the largest structural mismatch
    # (decisions are in surface order; 2-hole/multi dominate XOR).
    return causes[0][0], "; ".join(c[1] for c in causes[:3])


def analyze_one(args):
    name, phase1, strategy = args
    rec = {"name": name, "ok": False}
    try:
        o_svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
        f_svg = open(os.path.join(EXTENDED_DIR,
                                  name + "-filled.svg")).read()
    except OSError as e:
        rec["failure"] = str(e)
        return rec
    outline = decompose_form(o_svg)
    master = decompose_form(f_svg)
    if not outline["ok"] or not master["ok"]:
        rec["failure"] = (outline.get("failure")
                          or master.get("failure"))
        return rec
    gen_union, decisions = generate(outline, strategy)
    # Geometric diff: XOR of the generated and master unions.
    # NOTE: pathops' XOR op miscomputes when the shapes nearly
    # coincide — it returns the sum of the areas (diamond: 596.6
    # instead of 0.23). Compute XOR as (A-B) ∪ (B-A) instead; the
    # two differences are disjoint, so the area is their sum.
    xor_area = 0.0
    xor_path = None
    try:
        d1 = pathops.op(gen_union, master["union"],
                        pathops.PathOp.DIFFERENCE)
        d2 = pathops.op(master["union"], gen_union,
                        pathops.PathOp.DIFFERENCE)
        xor_area = path_area(d1) + path_area(d2)
        xor_path = pathops.op(d1, d2, pathops.PathOp.UNION)
    except Exception:
        pass
    # Structural diff: decompose the generated union directly.
    master_struct = (len(master["surfaces"]), len(master["holes"]))
    try:
        gen_surfaces, _problems = decompose(gen_union)
        gen_struct = (len(gen_surfaces),
                      sum(len(s["holes"]) for s in gen_surfaces))
    except Exception:
        gen_struct = (None, None)
    struct_match = gen_struct == master_struct
    # Added content: master island surfaces (depth >= 2) that are
    # NOT an outline island (stayed) and NOT a filled hole's
    # conversion (a dot filling >= 80% of its hole — target's discs,
    # eye's pupil dot). What remains is new ink the outline has no
    # counterpart for (search's lens disc: it fills only 51% of a
    # surviving hole). (Master-minus-outline-union is NOT the
    # measure: every filled hole counts as "added" by it, which is
    # the whole point of filling.)
    added_area = 0.0
    try:
        fates, _conv = hole_fates(outline, master)
        for ms in master["surfaces"]:
            if ms["depth"] < 2:
                continue
            c = poly_centroid(ms["outer_poly"])
            # An outline island at this location? (stayed island)
            stayed = False
            for s in outline["surfaces"]:
                if s["depth"] < 2:
                    continue
                ov = inter_area(ms["outer_path"], s["outer_path"])
                if ov / max(ms["area"], 1e-9) >= 0.5:
                    stayed = True
                    break
            if stayed:
                continue
            containing = None
            for si, s in enumerate(outline["surfaces"]):
                for hi, h in enumerate(s["holes"]):
                    if point_in_poly(c, h["poly"]):
                        containing = (si, hi, h)
                        break
                if containing:
                    break
            if containing is None:
                added_area += ms["area"]
            else:
                si, hi, h = containing
                fills = ms["area"] / max(h["area"], 1e-9)
                if (fates.get((si, hi), {}).get("verdict") != "FILLED"
                        or fills < 0.8):
                    added_area += ms["area"]
    except Exception:
        pass
    category, detail = categorize(
        name, outline, master, decisions, gen_union, xor_area, phase1,
        added_area)
    rec.update({
        "ok": True,
        "xor_area": round(xor_area, 2),
        "gen_surfaces": gen_struct[0],
        "gen_holes": gen_struct[1],
        "master_surfaces": master_struct[0],
        "master_holes": master_struct[1],
        "struct_match": struct_match,
        "added_area": round(added_area, 2),
        "category": category,
        "category_detail": detail,
        "decisions": decisions,
        "gen_path": path_to_svg_d(gen_union),
        "xor_path": path_to_svg_d(xor_path),
        "master_path": path_to_svg_d(master["union"]),
    })
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", nargs="*")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--strategy", default="baseline",
                    choices=["baseline", "fill-one-largest",
                             "fill-one-island"],
                    help="2-hole narrow-bridge strategy; baseline "
                    "(CUT) is the shipped default")
    ap.add_argument("--no-straighten", action="store_true",
                    help="disable the cut-channel straightening "
                    "prototype (baseline comparison run)")
    args = ap.parse_args()
    if args.no_straighten:
        globals()["CUT_STRAIGHTEN"] = False
    phase1 = {}
    p1_path = os.path.join(ROOT, "topology", "fill-rules-data.json")
    if os.path.exists(p1_path):
        phase1 = json.load(open(p1_path))["records"]
    if args.names:
        names = args.names
    else:
        names = sorted(
            f[:-len("-filled.svg")]
            for f in os.listdir(EXTENDED_DIR)
            if f.endswith("-filled.svg"))
    print(f"generating {len(names)} icons "
          f"(strategy={args.strategy}) ...", file=sys.stderr)
    with Pool(args.workers) as pool:
        records = pool.map(analyze_one,
                           [(n, phase1, args.strategy)
                            for n in names])
    ok = [r for r in records if r.get("ok")]
    cats = Counter(r["category"] for r in ok)
    matches = sum(1 for r in ok if r["category"] == "MATCH")
    struct = sum(1 for r in ok if r["struct_match"])
    xors = sorted(r["xor_area"] for r in ok)
    agg = {
        "icons": len(records),
        "ok": len(ok),
        "failed": {r["name"]: r.get("failure") for r in records
                   if not r.get("ok")},
        "match": matches,
        "match_rate": round(matches / max(len(ok), 1), 4),
        "struct_match": struct,
        "struct_match_rate": round(struct / max(len(ok), 1), 4),
        "categories": dict(cats),
        "xor_median": xors[len(xors) // 2] if xors else None,
        "xor_mean": round(sum(xors) / max(len(xors), 1), 2),
        "xor_p90": xors[int(0.9 * len(xors))] if xors else None,
        "xor_max": xors[-1] if xors else None,
    }
    out = {"aggregate": agg,
           "records": {r["name"]: r for r in records}}
    with open(args.out, "w") as f:
        json.dump(out, f)
    print(json.dumps(agg, indent=1, sort_keys=True))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
