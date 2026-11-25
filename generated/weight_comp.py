#!/usr/bin/env python3
"""Opsz weight compensation — the second half of the optical-size axis.

EXPECTATIONS.md #12 (Cindy, 2026-11-21): "as size decreases the visual
thickness and weight of icons remain consistent, so I would expect lines
to become thicker when size reduces."

The collapse derivation (generated/build_opsz.py) only removes dying
details; it does not thicken strokes. This module derives a
weight-compensated small master: the opsz-16 master has relatively
thicker strokes (2u at opsz 24 -> up to 3u at opsz 16, full
pixel-compensation), so the icon's perceived weight at 16px matches
its weight at 24px.

Mechanism — offset + resample:
  1. Outward-offset the unioned outline by delta (pathops).
  2. Resample the default glyph's contours onto the offset boundary by
     arclength (fill_fix.morph_contour, corner-preserving) — point
     counts and flags are preserved, so the small master is
     point-compatible with the default by construction.
  3. Collapse sub-threshold details on the THICKENED geometry (the
     collapse set is identified on the offset outline: thickening
     shrinks holes, so more of them fall below 1.5u and collapse).

The tension (measured on the full Lucide set, see measure_lucide):
thickening shrinks gaps, and gaps are the dominant dying detail at
16px (31/42). The per-icon offset is therefore capped by a three-way
rule — compensation must not kill anything that would otherwise
survive, and must not fuse any gap outright:
  delta_vis  = (min surviving gap/hole - 1.5u) / 2   [keeps >=1px details]
  delta_fuse = (min gap - 0.5u) / 2                  [gaps stay >= 0.5u]
  delta_topo = largest topology-preserving offset     [resampling needs it]
  delta_applied = min(DELTA_TARGET, delta_vis, delta_fuse, delta_topo)
Gaps/holes below 1.5u are already dying at 16px, so they do not
constrain delta_vis — but delta_fuse still guards them (a 1u gap
fusing to 0 is worse than a faint 1u gap). The 0.5u floor is a chosen
constant: a 0.5u gap still renders as a faint separation at 16px
(0.33px); below that, shapes fuse visually.

Where compensation is impossible (delta < 0.05u), the glyph gets an
identical small master (collapse still applies) — per-glyph
participation, FINDINGS.md §9.

Builds, in generated/fonts/:
  - GeneratedIconsOpszComp-Variable (1-axis opsz, unioned, compensated)
  - GeneratedIconsOpszWghtComp-Variable (2-axis opsz x wght, flat,
    compensated; same absolute delta at bold — see below)
  - LucideOpszCompSample-Variable (1-axis opsz, Lucide sample)

2-axis note: the small-bold master uses the SAME absolute delta target
(0.5u) as small-regular, not the proportional 0.75u (3u -> 4.5u).
Uniform absolute thickening keeps the opsz axis meaning the same at
every weight and avoids over-thickening at small+bold (a 4.5u stroke
on a 16px icon is extra-bold territory). Bold at 16px is therefore
~89% compensated (4u = 2.67px vs 3px at 24px) — the shortfall is
reported, not hidden.

Usage: .venv/bin/python generated/weight_comp.py [--render]
       [--measure] [--skip-lucide] [--delta 0.5] [--workers 4]
"""
import argparse
import json
import math
import os
import subprocess
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_font import (GRID, SCALE, UPM, assign_codepoints,
                        build_font_from_glyphs, contour_bboxes,
                        contour_depths, contour_signed_areas,
                        drop_tiny_contours, paths_to_glyph, save_woff2,
                        union_paths)
from convert import convert_svg, offset_path
from themeability import evaluate_opsz
import variable as varmod
import build_opsz as bo
from fill_fix import morph_contour, _contours_of, _to_svg, _to_font
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.join(ROOT, "generated")
ICON_DIR = os.path.join(GEN_DIR, "icons")
OPSZ_ICON_DIR = os.path.join(GEN_DIR, "opsz-icons")
FONT_DIR = os.path.join(GEN_DIR, "fonts")
RENDER_DIR = os.path.join(GEN_DIR, "renders")
LUCIDE_DIR = os.path.join(ROOT, "node_modules/lucide-static/icons")
THEMEABILITY_JSON = os.path.join(ROOT, "dist", "themeability.json")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NAMES = sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))
OPSZ_NAMES = sorted(f[:-4] for f in os.listdir(OPSZ_ICON_DIR)
                    if f.endswith(".svg")) if os.path.isdir(OPSZ_ICON_DIR) \
    else []
ALL_NAMES = sorted(set(NAMES) | set(OPSZ_NAMES))
OPSZ_SMALL = 16
OPSZ_DEFAULT = 24
OPSZ_MAX = 48
COLLAPSE_THRESHOLD_U = GRID / OPSZ_SMALL  # 1.5u renders at 1px at 16px

# Weight-compensation constants (SVG units on the 24-grid).
DELTA_TARGET = 0.5    # full px-compensation: 2u stroke -> 3u at 16px
VIS_THRESHOLD_U = 1.5  # a feature >= this survives at 16px (renders >= 1px)
GAP_FLOOR_U = 0.5     # gaps never shrink below this (anti-fusion floor)
MIN_DELTA = 0.05      # below this, no compensation (identical master)
TOPO_GRID = 0.05      # grid step for the topology-threshold scan
TOPO_MAX = 0.6        # scan offsets up to this (above DELTA_TARGET)


# ---------------------------------------------------------------------------
# Polyline flattening + segment geometry (SVG units)
# ---------------------------------------------------------------------------

def _quad_point(p0, p1, p2, t):
    mt = 1.0 - t
    return (mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1])


def _sample_point_contour(pts, subdiv=8):
    """Sample a point-pen contour [(pt, segmentType), ...] into a dense
    closed polyline. Handles grouped qCurveTo (consecutive off-curve
    points imply on-curve midpoints), contours starting with
    off-curve points (implied start = midpoint of last/first off),
    and cubics. Mirrors convert._contour_points_to_d's grouping logic,
    but samples instead of emitting SVG d."""
    oncurve = ("move", "line", "curve", "qcurve")
    first_on = next((i for i, (_, t) in enumerate(pts) if t in oncurve),
                    None)
    if first_on is None:
        (x1, y1), _ = pts[-1]
        (x2, y2), _ = pts[0]
        start = ((x1 + x2) / 2, (y1 + y2) / 2)
        ordered = pts
    else:
        start = pts[first_on][0]
        ordered = pts[first_on + 1:] + pts[:first_on]
    poly = [start]
    cur = start
    i = 0
    while i < len(ordered):
        pt, typ = ordered[i]
        if typ == "line":
            poly.append(pt)
            cur = pt
            i += 1
        elif typ is None:
            offs = []
            while i < len(ordered) and ordered[i][1] is None:
                offs.append(ordered[i][0])
                i += 1
            if i < len(ordered):
                end, etyp = ordered[i]
                i += 1
            else:
                end, etyp = start, "qcurve"
            if etyp == "curve" and len(offs) == 2:
                c1, c2 = offs
                for k in range(1, subdiv + 1):
                    t = k / subdiv
                    mt = 1.0 - t
                    poly.append((
                        mt**3 * cur[0] + 3 * mt**2 * t * c1[0]
                        + 3 * mt * t**2 * c2[0] + t**3 * end[0],
                        mt**3 * cur[1] + 3 * mt**2 * t * c1[1]
                        + 3 * mt * t**2 * c2[1] + t**3 * end[1]))
                cur = end
            else:
                prev = cur
                for k, off in enumerate(offs):
                    if k < len(offs) - 1:
                        e = ((off[0] + offs[k + 1][0]) / 2,
                             (off[1] + offs[k + 1][1]) / 2)
                    else:
                        e = end
                    for s in range(1, subdiv + 1):
                        poly.append(_quad_point(prev, off, e, s / subdiv))
                    prev = e
                cur = end
        else:  # on-curve point with no preceding offs: degenerate line
            poly.append(pt)
            cur = pt
            i += 1
    if len(poly) > 1 and math.hypot(poly[0][0] - poly[-1][0],
                                    poly[0][1] - poly[-1][1]) < 1e-9:
        poly.pop()
    return poly


def flatten_contour(contour, subdiv=8):
    """Flatten one pathops contour to a dense closed polyline.

    Route: contour -> temp path -> RecordingPen -> SegmentToPointPen
    -> point list -> sampled polyline. The point pen resolves grouped
    qCurveTo calls (a single qCurveTo segment can carry several quads
    — sampling only its first quad, as a naive segment walk does,
    drops most of a circle) and implied on-curve midpoints. Returns a
    list of (x, y) points, NOT repeating the first point at the end.
    """
    import pathops
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.pointPen import SegmentToPointPen

    class _Collect:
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

        def addComponent(self, *a, **k):
            raise ValueError("components not expected in icon outlines")

    tmp = pathops.Path()
    tmp.addPath(contour)
    rpen = RecordingPen()
    tmp.draw(rpen)
    collect = _Collect()
    spen = SegmentToPointPen(collect)
    for op, args in rpen.value:
        getattr(spen, op)(*args)
    if not collect.contours or not collect.contours[0]:
        return []
    return _sample_point_contour(collect.contours[0], subdiv)


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_dist(b1, b2):
    """Lower bound on the distance between two bboxes' contents."""
    dx = max(b2[0] - b1[2], b1[0] - b2[2], 0.0)
    dy = max(b2[1] - b1[3], b1[1] - b2[3], 0.0)
    return math.hypot(dx, dy)


def _seg_seg(p1, p2, p3, p4):
    """Minimum distance between segments p1-p2 and p3-p4.

    Returns (distance, closest point on p1-p2, closest point on p3-p4).
    """
    def _pt_seg(p, a, b):
        vx, vy = b[0] - a[0], b[1] - a[1]
        ln2 = vx * vx + vy * vy
        if ln2 == 0:
            return a, math.hypot(p[0] - a[0], p[1] - a[1])
        t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy)
                         / ln2))
        q = (a[0] + t * vx, a[1] + t * vy)
        return q, math.hypot(p[0] - q[0], p[1] - q[1])

    def _seg_intersect(a, b, c, d):
        def _orient(o, p, q):
            v = (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
            return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
        o1, o2 = _orient(a, b, c), _orient(a, b, d)
        o3, o4 = _orient(c, d, a), _orient(c, d, b)
        return o1 != o2 and o3 != o4

    if _seg_intersect(p1, p2, p3, p4):
        # Crossing segments: distance 0; midpoint of the crossing is
        # ill-defined — return the first segment's midpoint.
        m = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
        return 0.0, m, m
    cands = []
    for p, a, b, flip in ((p1, p3, p4, False), (p2, p3, p4, False),
                          (p3, p1, p2, True), (p4, p1, p2, True)):
        q, d = _pt_seg(p, a, b)
        cands.append((d, (q, p) if flip else (p, q)))
    d, (q1, q2) = min(cands, key=lambda c: c[0])
    return d, q1, q2


# ---------------------------------------------------------------------------
# Gap inventory: the minimum gap, and the minimum SURVIVING gap
# ---------------------------------------------------------------------------

def min_gap(union_path, subdiv=4):
    """Minimum inter-contour gap of a unioned outline, and the minimum
    gap that survives at 16px (>= VIS_THRESHOLD_U).

    Pairs are pruned by bbox distance; exact minima come from
    segment-segment distance on flattened polylines. A close pair is
    a GAP only if the midpoint of the closest segment pair lies
    OUTSIDE the union (Path.contains) — otherwise it is a wall
    (ink between two holes, or a contour and its own hole).

    Self-gaps (a contour nearly touching itself — a U-notch) are NOT
    measured here: the grow probe misses them too, and segment-level
    self-distance is O(m^2) per contour. Noted as a limitation; the
    renders are the backstop.

    Returns dict with min_gap (or None if < 2 contours), min_gap_pair,
    min_surviving_gap (smallest gap >= VIS_THRESHOLD_U, or None).
    """
    contours = list(union_path.contours)
    n = len(contours)
    if n < 2:
        return {"min_gap": None, "min_gap_pair": None,
                "min_surviving_gap": None}
    polys = [flatten_contour(c, subdiv) for c in contours]
    boxes = [_bbox(p) for p in polys]
    best = (float("inf"), None)       # (distance, pair)
    best_surv = (float("inf"), None)  # smallest gap >= threshold
    for i in range(n):
        for j in range(i + 1, n):
            if _bbox_dist(boxes[i], boxes[j]) >= best[0]:
                continue
            pi, pj = polys[i], polys[j]
            # Segment-level exact minimum, with per-segment bbox prune.
            local_best = (float("inf"), None, None)
            for a in range(len(pi)):
                a1, a2 = pi[a], pi[(a + 1) % len(pi)]
                ab = _bbox([a1, a2])
                for b in range(len(pj)):
                    b1, b2 = pj[b], pj[(b + 1) % len(pj)]
                    if _bbox_dist(ab, _bbox([b1, b2])) >= local_best[0]:
                        continue
                    d, q1, q2 = _seg_seg(a1, a2, b1, b2)
                    if d < local_best[0]:
                        local_best = (d, q1, q2)
            d, q1, q2 = local_best
            if d == float("inf"):
                continue
            # Gap or wall? The midpoint of the closest pair lies in
            # background for a gap, in ink for a wall.
            mid = ((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
            try:
                inside = union_path.contains(mid)
            except Exception:
                inside = False
            if inside:
                continue
            if d < best[0]:
                best = (d, (i, j))
            if d >= VIS_THRESHOLD_U and d < best_surv[0]:
                best_surv = (d, (i, j))
    return {
        "min_gap": (round(best[0], 3) if best[0] != float("inf") else None),
        "min_gap_pair": best[1],
        "min_surviving_gap": (round(best_surv[0], 3)
                              if best_surv[0] != float("inf") else None),
    }


def min_hole(union_path):
    """Minimum hole min-dim (bbox) and minimum SURVIVING hole min-dim
    (>= VIS_THRESHOLD_U). Holes are odd-depth contours (see
    themeability._pathops_depths)."""
    contours = list(union_path.contours)
    depths = bo._pathops_depths(contours)
    best, best_surv = float("inf"), float("inf")
    for i, c in enumerate(contours):
        if depths[i] % 2 != 1:
            continue
        b = c.bounds
        d = min(b[2] - b[0], b[3] - b[1])
        best = min(best, d)
        if d >= VIS_THRESHOLD_U:
            best_surv = min(best_surv, d)
    return {
        "min_hole": (round(best, 3) if best != float("inf") else None),
        "min_surviving_hole": (round(best_surv, 3)
                               if best_surv != float("inf") else None),
    }


def remove_contours(path, indices):
    """A copy of a pathops path without the given contour indices."""
    import pathops
    kept = pathops.Path()
    for i, c in enumerate(path.contours):
        if i not in indices:
            kept.addPath(c)
    return kept


def safe_offset_topology(path, max_delta=TOPO_MAX, grid=TOPO_GRID):
    """Largest outward offset (<= max_delta) that preserves the
    contour count — i.e. no hole closes, no gap merges, no contour
    splits. Grid scan (step `grid`) finds the first changing offset,
    then bisection refines it to ~0.01u. Returns (delta_safe,
    delta_first_change, binding) where binding is 'hole' | 'gap' |
    'split' | 'collapse' | 'none' (no change up to max_delta).

    The binding is read off the first changing offset: fewer holes ->
    a hole closed; fewer outer contours -> a gap (or island) merged;
    more contours -> a split; offset None -> the whole icon collapsed.
    """
    import pathops
    base = list(path.contours)
    n0 = len(base)
    depths0 = bo._pathops_depths(base)
    holes0 = sum(1 for d in depths0 if d % 2 == 1)

    def _probe(delta):
        try:
            off = offset_path(path, delta)
        except Exception:
            return None, "collapse"
        if off is None or off.bounds is None:
            return None, "collapse"
        cs = [c for c in off.contours if abs(c.area) > 1e-4]
        return cs, None

    def _binding(cs):
        if cs is None:
            return "collapse"
        if len(cs) > n0:
            return "split"
        depths = bo._pathops_depths(cs)
        holes = sum(1 for d in depths if d % 2 == 1)
        if holes < holes0:
            return "hole"
        return "gap"

    # Grid scan for the first change.
    prev_good = 0.0
    first_bad = None
    d = grid
    while d <= max_delta + 1e-9:
        cs, err = _probe(d)
        if err is not None or len(cs) != n0:
            first_bad = d
            break
        prev_good = d
        d = round(d + grid, 10)
    if first_bad is None:
        return max_delta, None, "none"
    # Bisect within (prev_good, first_bad] to ~0.01u.
    lo, hi = prev_good, first_bad
    while hi - lo > 0.01:
        mid = (lo + hi) / 2
        cs, err = _probe(mid)
        if err is not None or len(cs) != n0:
            hi = mid
        else:
            lo = mid
    cs_bad, _ = _probe(hi)
    return round(lo, 2), round(hi, 2), _binding(cs_bad)


def probe_safe_delta(union_path, delta_target=DELTA_TARGET, step=0.1,
                     base_lost=None):
    """Largest offset in [0, delta_target] at which the 16px probe
    loses no additional detail vs the default union (Rule V, enforced
    by the probe itself).

    The bbox-based delta_vis overestimates the true waist of
    wedge/crescent holes (ship-wheel's 8 wedge holes read 3.0u by
    bbox but taper to a point — thickening by 0.5u kills all 8 at
    16px). The probe IS the definition of "dies at 16px", so it
    catches those. Grid scan (0.1u steps) + 3 bisection rounds
    (~0.01u precision); conservative on the probe's +/-1 noise (stops
    at the first violation — a noise +1 caps delta slightly low
    rather than risking a real death).
    """
    if base_lost is None:
        base_lost = evaluate_opsz(union_path).get("details_lost_16", 0)
    lo = 0.0
    d = step
    while d <= delta_target + 1e-9:
        off = offset_path(union_path, d)
        if off is None or off.bounds is None:
            break
        lost = evaluate_opsz(off).get("details_lost_16", 0)
        if lost > base_lost:
            break
        lo = d
        d += step
    if lo >= delta_target - 1e-9:
        return delta_target
    hi = min(lo + step, delta_target)
    for _ in range(3):
        mid = (lo + hi) / 2
        off = offset_path(union_path, mid)
        if off is None or off.bounds is None:
            hi = mid
            continue
        lost = evaluate_opsz(off).get("details_lost_16", 0)
        if lost <= base_lost:
            lo = mid
        else:
            hi = mid
    return round(lo, 2)


def compensated_delta(union_path, delta_target=DELTA_TARGET):
    """The three-way capped offset for one icon's unioned outline.

    Returns a dict with delta_applied, delta_vis, delta_fuse,
    delta_topo (+ binding), min_gap, min_surviving_gap,
    min_surviving_hole, and which rule bound the result.
    """
    gaps = min_gap(union_path)
    holes = min_hole(union_path)
    # delta_vis: keep every >=1px feature >= 1px after thickening.
    vis_caps = []
    if gaps["min_surviving_gap"] is not None:
        vis_caps.append((gaps["min_surviving_gap"] - VIS_THRESHOLD_U) / 2)
    if holes["min_surviving_hole"] is not None:
        vis_caps.append((holes["min_surviving_hole"] - VIS_THRESHOLD_U) / 2)
    delta_vis = min(vis_caps) if vis_caps else float("inf")
    # delta_probe: the probe-oracle cap — the probe IS the definition
    # of "dies at 16px", so it catches wedge/crescent holes whose bbox
    # min-dim overestimates their true waist. min() with the bbox
    # rule: the probe's gaps residual can mask a real gap death in
    # rare cases (circular-hole artifact), so the bbox rule stays as
    # a backstop.
    base_lost = evaluate_opsz(union_path).get("details_lost_16", 0)
    delta_probe = probe_safe_delta(union_path, delta_target,
                                   base_lost=base_lost)
    delta_vis = min(delta_vis, delta_probe)
    # delta_fuse: no gap below the 0.5u floor.
    delta_fuse = ((gaps["min_gap"] - GAP_FLOOR_U) / 2
                  if gaps["min_gap"] is not None else float("inf"))
    # delta_topo on the collapse-adjusted union: details that collapse
    # anyway (sub-1.5u holes/islands) must not constrain compensation.
    targets = bo.find_collapse_targets(union_path)
    drop = {t["contour"] for t in targets if not t["guard_blocked"]}
    adjusted = (remove_contours(union_path, drop) if drop else union_path)
    delta_topo, first_change, binding = safe_offset_topology(adjusted)
    delta_applied = min(delta_target, delta_vis, delta_fuse, delta_topo)
    delta_applied = max(0.0, round(delta_applied, 2))
    if delta_applied < MIN_DELTA:
        delta_applied = 0.0
    # Post-check: verify the probe at the EXACT applied delta. The
    # grid scan tests 0.1u steps and the probe's lost count is a step
    # function with +/-1 noise, so a narrow violation can hide between
    # grid points (34 icons in the v2 run). Step down 0.01u at a time
    # while the probe reports extra deaths; give up at 0.
    verify_trim = 0.0
    if delta_applied > 0:
        pre_check = delta_applied
        while delta_applied > 0:
            off = offset_path(union_path, delta_applied)
            if off is None or off.bounds is None:
                break
            lost = evaluate_opsz(off).get("details_lost_16", 0)
            if lost <= base_lost:
                break
            delta_applied = max(0.0, round(delta_applied - 0.01, 2))
        if delta_applied < MIN_DELTA:
            delta_applied = 0.0
        verify_trim = round(pre_check - delta_applied, 2)
    # Which rule bound it?
    binder = "target"
    if verify_trim > 0:
        binder = "probe"
    elif delta_applied == 0.0 and min(delta_vis, delta_fuse,
                                      delta_topo) <= 0:
        binder = ("vis" if delta_vis <= 0 else
                  "fuse" if delta_fuse <= 0 else "topo")
    elif delta_applied < delta_target:
        cands = [("vis", delta_vis), ("fuse", delta_fuse),
                 ("topo", delta_topo)]
        binder = min(cands, key=lambda c: c[1])[0]
        if binder == "vis" and delta_probe < min(vis_caps or [float("inf")]):
            binder = "probe"
    return {
        "delta_applied": delta_applied,
        "delta_vis": (round(delta_vis, 3)
                      if delta_vis != float("inf") else None),
        "delta_probe": delta_probe,
        "probe_verify_trim": verify_trim,
        "delta_fuse": (round(delta_fuse, 3)
                       if delta_fuse != float("inf") else None),
        "delta_topo": delta_topo,
        "topo_first_change": first_change,
        "topo_binding": binding,
        "min_gap": gaps["min_gap"],
        "min_surviving_gap": gaps["min_surviving_gap"],
        "min_hole": holes["min_hole"],
        "min_surviving_hole": holes["min_surviving_hole"],
        "binder": binder,
        "collapse_targets": len(targets),
    }


# ---------------------------------------------------------------------------
# Contour matching (glyph <-> pathops) + resampling
# ---------------------------------------------------------------------------

def _glyph_boxes_svg(glyph):
    """Per-contour bbox in SVG units (y-down, 24-grid)."""
    out = []
    for (x0, y0, x1, y1) in contour_bboxes(glyph):
        out.append((x0 / SCALE, (UPM - y1) / SCALE,
                    x1 / SCALE, (UPM - y0) / SCALE))
    return out


def _box_center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def match_contours(glyph_boxes, path_boxes, max_dist=1.0,
                   glyph_depths=None, path_depths=None):
    """Greedy 1:1 matching between glyph contours and pathops contours.

    Score = bbox-centre distance + |sqrt(bbox area) difference|. The
    size term disambiguates concentric contours (bullseye's rings all
    share the centre (12, 12) — centre distance alone pairs them
    arbitrarily). When depths are given, only same-depth contours may
    match (a hole never matches an outer contour). Returns (pairs,
    unmatched_glyph, unmatched_path) with pairs as (glyph_idx,
    path_idx).
    """
    def _size(b):
        return math.sqrt(max((b[2] - b[0]) * (b[3] - b[1]), 0.0))

    cands = []
    for gi, gb in enumerate(glyph_boxes):
        gc = _box_center(gb)
        gs = _size(gb)
        for pi, pb in enumerate(path_boxes):
            if (glyph_depths is not None and path_depths is not None
                    and glyph_depths[gi] != path_depths[pi]):
                continue
            pc = _box_center(pb)
            d = math.hypot(gc[0] - pc[0], gc[1] - pc[1])
            if d > max_dist:
                continue
            score = d + abs(gs - _size(pb))
            cands.append((score, gi, pi))
    cands.sort()
    used_g, used_p, pairs = set(), set(), []
    for _score, gi, pi in cands:
        if gi in used_g or pi in used_p:
            continue
        used_g.add(gi)
        used_p.add(pi)
        pairs.append((gi, pi))
    unmatched_g = [i for i in range(len(glyph_boxes)) if i not in used_g]
    unmatched_p = [i for i in range(len(path_boxes)) if i not in used_p]
    return pairs, unmatched_g, unmatched_p


def _contour_min_dim_svg(glyph, ci):
    b = _glyph_boxes_svg(glyph)[ci]
    return min(b[2] - b[0], b[3] - b[1])


def _contour_area_u2(glyph, ci):
    return abs(contour_signed_areas(glyph)[ci]) / SCALE ** 2


def resample_glyph_onto(glyph, target_path):
    """Resample each contour of `glyph` onto the matching contour of
    `target_path` (a pathops path) by arclength (corner-preserving).
    Point counts and flags are preserved, so the result is
    point-compatible with `glyph` by construction.

    Contours are matched by bbox centre (offsetting does NOT preserve
    contour order). A glyph contour with no target counterpart is
    COLLAPSED (all points -> bbox centre) if it is small
    (min-dim < 1.5u — it died under thickening); otherwise the whole
    resample FAILS (returns None) — a large contour must not vanish
    silently. A target contour with no glyph counterpart (a split)
    also fails the resample.

    Returns (new_glyph, info) or (None, info).
    """
    target_contours = list(target_path.contours)
    target_boxes = [c.bounds for c in target_contours]
    glyph_boxes = _glyph_boxes_svg(glyph)
    pairs, unmatched_g, unmatched_p = match_contours(
        glyph_boxes, target_boxes,
        glyph_depths=contour_depths(glyph),
        path_depths=bo._pathops_depths(target_contours))
    info = {"matched": len(pairs), "unmatched_glyph": unmatched_g,
            "unmatched_target": unmatched_p, "collapsed": [],
            "pairs": dict(pairs)}
    if unmatched_p:
        info["failure"] = (f"{len(unmatched_p)} target contour(s) with "
                           "no glyph counterpart (split?)")
        return None, info
    # Unmatched glyph contours: collapse if small, else fail.
    collapse_idx = set()
    for gi in unmatched_g:
        if _contour_min_dim_svg(glyph, gi) < COLLAPSE_THRESHOLD_U:
            collapse_idx.add(gi)
            info["collapsed"].append(gi)
        else:
            info["failure"] = (f"glyph contour {gi} (min-dim "
                               f"{_contour_min_dim_svg(glyph, gi):.2f}u) "
                               "has no offset counterpart")
            return None, info
    pair_map = dict(pairs)
    target_polys = {pi: flatten_contour(target_contours[pi], subdiv=8)
                    for _gi, pi in pairs}
    contours = _contours_of(glyph)
    new_coords = []
    for ci, (pts, _fl) in enumerate(contours):
        spts = [_to_svg(p) for p in pts]
        if ci in collapse_idx:
            xs = [p[0] for p in spts]
            ys = [p[1] for p in spts]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            tgt = [(cx, cy)] * len(spts)
        else:
            tgt = morph_contour(spts, target_polys[pair_map[ci]])
        new_coords.extend(_to_font(p) for p in tgt)
    g = Glyph()
    g.coordinates = GlyphCoordinates(new_coords)
    g.endPtsOfContours = list(glyph.endPtsOfContours)
    g.flags = bytearray(glyph.flags)
    g.numberOfContours = glyph.numberOfContours
    g.program = glyph.program
    return g, info


# ---------------------------------------------------------------------------
# Compensated small-master derivation (unioned + flat)
# ---------------------------------------------------------------------------

def _collapse_on_target(small_glyph, default_glyph, target_path,
                        pair_map):
    """Collapse sub-threshold details in `small_glyph`, with targets
    identified on `target_path` (the thickened geometry) and mapped to
    glyph contours via pair_map (glyph_idx -> target-path contour idx,
    inverted here). Guards as in build_opsz. Returns (glyph, report).
    """
    targets = bo.find_collapse_targets(target_path)
    path_to_glyph = {pi: gi for gi, pi in pair_map.items()}
    mask = [False] * default_glyph.numberOfContours
    collapsed = []
    for t in targets:
        if t["guard_blocked"]:
            continue
        gi = path_to_glyph.get(t["contour"])
        if gi is None:
            continue
        mask[gi] = True
        collapsed.append(t)
    mask = bo._apply_last_contour_guard(mask, small_glyph)
    collapsed = [t for t in collapsed
                 if mask[path_to_glyph[t["contour"]]]]
    out = bo.collapse_contours_toward_centroid(small_glyph, mask, scale=0.0)
    report = {
        "collapsed": len(collapsed),
        "collapsed_detail": [
            f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
            for t in collapsed],
        "holes_collapsed": sum(1 for t in collapsed if t["kind"] == "hole"),
        "islands_collapsed": sum(1 for t in collapsed
                                 if t["kind"] == "island"),
        "guard_blocked": sum(1 for t in targets if t["guard_blocked"]),
        "targets": len(targets),
    }
    return out, report


def derive_compensated_small_master(svg_text, delta_target=DELTA_TARGET,
                                    **params):
    """Derive the weight-compensated small master on UNIONED masters
    (1-axis opsz font). Default = unioned glyph; small = unioned glyph
    resampled onto the outward-offset outline (delta from the
    three-way rule), with sub-threshold details collapsed on the
    THICKENED geometry. Returns (small_glyph, default_glyph, report).
    """
    paths = convert_svg(svg_text, **params)["paths"]
    union_path, _dropped = union_paths(paths)
    default_glyph = paths_to_glyph([union_path], canonicalize=True)
    comp = compensated_delta(union_path, delta_target)
    delta = comp["delta_applied"]
    report = {"contours": default_glyph.numberOfContours,
              "delta_applied": delta, "delta_vis": comp["delta_vis"],
              "delta_fuse": comp["delta_fuse"],
              "delta_topo": comp["delta_topo"],
              "topo_binding": comp["topo_binding"],
              "min_gap": comp["min_gap"],
              "min_surviving_gap": comp["min_surviving_gap"],
              "binder": comp["binder"],
              "fallback": None, "resample_collapsed": []}
    if delta > 0:
        target_path = offset_path(union_path, delta)
        if target_path is None:
            target_path = union_path
            delta = 0.0
            report["fallback"] = "offset collapsed the icon"
            report["delta_applied"] = 0.0
    else:
        target_path = union_path
    if delta > 0:
        small_glyph, res_info = resample_glyph_onto(default_glyph,
                                                    target_path)
        if small_glyph is None:
            # Topology surprise despite the delta cap: collapse-only.
            small_glyph = default_glyph
            target_path = union_path
            report["fallback"] = res_info.get("failure", "resample failed")
            report["delta_applied"] = 0.0
            delta = 0.0
        else:
            report["resample_collapsed"] = res_info["collapsed"]
            pair_map = res_info["pairs"]
    if delta == 0:
        small_glyph = default_glyph
        # Identity matching (target == default): pair by index, but
        # verify with bbox centres — glyph order should match path
        # order (build_opsz relies on it); fall back to matching.
        target_boxes = [c.bounds for c in target_path.contours]
        glyph_boxes = _glyph_boxes_svg(default_glyph)
        pairs, _ug, _up = match_contours(
            glyph_boxes, target_boxes,
            glyph_depths=contour_depths(default_glyph),
            path_depths=bo._pathops_depths(list(target_path.contours)))
        pair_map = dict(pairs)
    small_glyph, coll_rep = _collapse_on_target(
        small_glyph, default_glyph, target_path, pair_map)
    report.update(coll_rep)
    # Ink change at the compensated size (offset area vs default area).
    try:
        off_area = abs(target_path.area)
        def_area = abs(union_path.area)
        report["ink_ratio"] = round(off_area / def_area, 3) \
            if def_area else None
    except Exception:
        report["ink_ratio"] = None
    report["varies"] = (delta > 0 or coll_rep["collapsed"] > 0
                        or len(report["resample_collapsed"]) > 0)
    return small_glyph, default_glyph, report


def _matches(target_box, flat_box, tol=0.1):
    return (flat_box[0] >= target_box[0] - tol
            and flat_box[1] >= target_box[1] - tol
            and flat_box[2] <= target_box[2] + tol
            and flat_box[3] <= target_box[3] + tol)


def derive_compensated_small_master_flat(svg_text, delta_target=DELTA_TARGET,
                                        **params):
    """Derive the weight-compensated small master on FLAT (union=False)
    masters (2-axis opsz x wght font). Each shape is offset by delta
    (measured on the union — the visually safe offset, kept consistent
    across representations) and its contours resampled onto the offset
    shape; collapse targets come from the OFFSET UNION, mapped to flat
    contours by bbox containment. Returns (small, default, report).
    """
    paths = convert_svg(svg_text, **params)["paths"]
    union_path, _dropped = union_paths(paths)
    default_glyph = bo.glyph_from_shapes(paths, canonicalize=True)
    comp = compensated_delta(union_path, delta_target)
    delta = comp["delta_applied"]
    report = {"contours": default_glyph.numberOfContours,
              "delta_applied": delta, "delta_vis": comp["delta_vis"],
              "delta_fuse": comp["delta_fuse"],
              "delta_topo": comp["delta_topo"],
              "topo_binding": comp["topo_binding"],
              "min_gap": comp["min_gap"],
              "min_surviving_gap": comp["min_surviving_gap"],
              "binder": comp["binder"],
              "fallback": None, "resample_collapsed": []}
    shape_glyphs = bo.shape_glyphs(paths, canonicalize=True)
    ranges = []
    off = 0
    for g in shape_glyphs:
        ranges.append((off, g.numberOfContours))
        off += g.numberOfContours

    offset_shapes = paths
    pair_map = None  # global flat glyph idx -> offset flat glyph idx
    if delta > 0:
        offset_shapes = [offset_path(p, delta) or p for p in paths]
        offset_glyphs = bo.shape_glyphs(offset_shapes, canonicalize=True)
        # Offset shapes may have FEWER contours than their default
        # shapes (offsetting closes small holes — mushroom's dot
        # annuli). Track the offset shapes' own contour starts; using
        # the default starts for offset indices corrupts the mapping
        # for every shape after the first hole-closing one.
        offset_ranges = []
        o_off = 0
        for g in offset_glyphs:
            offset_ranges.append((o_off, g.numberOfContours))
            o_off += g.numberOfContours
        resampled_shapes = []
        pair_map = {}
        failed = None
        for si, (sg, og) in enumerate(zip(shape_glyphs, offset_glyphs)):
            start, _cnt = ranges[si]
            o_start, _ocnt = offset_ranges[si]
            # Match this shape's contours by bbox centre + size + depth.
            s_boxes = _glyph_boxes_svg(sg)
            o_boxes = _glyph_boxes_svg(og)
            pairs, ug, up = match_contours(
                s_boxes, o_boxes,
                glyph_depths=contour_depths(sg),
                path_depths=contour_depths(og))
            if up:
                failed = (f"shape {si}: offset gained {len(up)} "
                          "contour(s) (split?)")
                break
            collapse_idx = set()
            for gi in ug:
                if _contour_min_dim_svg(sg, gi) < COLLAPSE_THRESHOLD_U:
                    collapse_idx.add(gi)
                    report["resample_collapsed"].append(start + gi)
                else:
                    failed = (f"shape {si}: contour {gi} lost under "
                              "offsetting")
                    break
            if failed:
                break
            # Resample this shape's glyph onto its offset shape. The
            # target polylines are the EXACT flattened pathops contours
            # of the offset shape (not the glyph's quadratic control
            # polygon — the true curve lies inside the control polygon,
            # which would under-thicken curved strokes). Offset glyph
            # contours are in offset-shape contour order
            # (paths_to_glyph preserves order).
            o_path_contours = list(offset_shapes[si].contours)
            o_polys = {}
            for _gi, oi in pairs:
                o_polys[oi] = flatten_contour(o_path_contours[oi],
                                              subdiv=8)
            s_contours = _contours_of(sg)
            new_coords = []
            for ci, (pts, _fl) in enumerate(s_contours):
                spts = [_to_svg(p) for p in pts]
                if ci in collapse_idx:
                    xs = [p[0] for p in spts]
                    ys = [p[1] for p in spts]
                    cx = (min(xs) + max(xs)) / 2
                    cy = (min(ys) + max(ys)) / 2
                    tgt = [(cx, cy)] * len(spts)
                else:
                    tgt = morph_contour(spts, o_polys[dict(pairs)[ci]])
                new_coords.extend(_to_font(p) for p in tgt)
            g = Glyph()
            g.coordinates = GlyphCoordinates(new_coords)
            g.endPtsOfContours = list(sg.endPtsOfContours)
            g.flags = bytearray(sg.flags)
            g.numberOfContours = sg.numberOfContours
            g.program = sg.program
            resampled_shapes.append(g)
            for gi, oi in pairs:
                pair_map[start + gi] = o_start + oi
        if failed:
            small_glyph = default_glyph
            offset_shapes = paths
            pair_map = None
            report["fallback"] = failed
            report["delta_applied"] = 0.0
            delta = 0.0
        else:
            small_glyph = bo.merge_glyphs(resampled_shapes)
    if delta == 0:
        small_glyph = default_glyph
        pair_map = {i: i for i in range(default_glyph.numberOfContours)}

    # Collapse: targets on the OFFSET UNION -> offset flat contours
    # (bbox containment) -> default flat contours (pair_map).
    if delta > 0:
        offset_union, _ = union_paths(offset_shapes)
    else:
        offset_union = union_path
    targets = bo.find_collapse_targets(offset_union)
    offset_flat_boxes = []
    for p in offset_shapes:
        for c in p.contours:
            offset_flat_boxes.append(c.bounds)
    # Every offset flat contour is matched (unmatched offset contours
    # fail the resample above), so the flat-box count equals the
    # pair-map size — NOT the default glyph's contour count (holes
    # that closed under offsetting are absent here by design).
    assert len(offset_flat_boxes) == len(pair_map), \
        ("flat contour count mismatch (offset shapes vs pair map): "
         f"{len(offset_flat_boxes)} != {len(pair_map)}")
    union_contours = list(offset_union.contours)
    mask = [False] * default_glyph.numberOfContours
    collapsed = []
    gap_targets = []
    inv_pair = {oi: gi for gi, oi in pair_map.items()}
    for t in targets:
        if t["guard_blocked"]:
            continue
        tbox = union_contours[t["contour"]].bounds
        matched = [i for i, fb in enumerate(offset_flat_boxes)
                   if _matches(tbox, fb)]
        if matched:
            for oi in matched:
                gi = inv_pair.get(oi)
                if gi is not None:
                    mask[gi] = True
            collapsed.append(t)
        else:
            gap_targets.append(t)
    mask = bo._apply_last_contour_guard(mask, small_glyph)
    collapsed = [t for t in collapsed
                 if any(mask[inv_pair[oi]]
                        for oi, fb in enumerate(offset_flat_boxes)
                        if _matches(union_contours[t["contour"]].bounds, fb)
                        and inv_pair.get(oi) is not None)]
    small_glyph = bo.collapse_contours_toward_centroid(
        small_glyph, mask, scale=0.0)
    report.update({
        "collapsed": len(collapsed),
        "collapsed_detail": [
            f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
            for t in collapsed],
        "holes_collapsed": sum(1 for t in collapsed if t["kind"] == "hole"),
        "islands_collapsed": sum(1 for t in collapsed
                                 if t["kind"] == "island"),
        "guard_blocked": sum(1 for t in targets if t["guard_blocked"]),
        "targets": len(targets),
        "derivation_gap": len(gap_targets),
        "gap_detail": [
            f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
            for t in gap_targets],
        "flat_contours_collapsed": sum(mask),
    })
    report["varies"] = (delta > 0 or sum(mask) > 0
                        or len(report["resample_collapsed"]) > 0)
    return small_glyph, default_glyph, report


# ---------------------------------------------------------------------------
# Full-set measurement (part 2)
# ---------------------------------------------------------------------------

def measure_icon(job):
    """Measure one Lucide icon's compensation headroom.

    job: (name, svg_path, stroke_width). Returns a report dict with the
    three-way delta, the binding rule, ink change, and the probe
    before/after (validating that compensation kills no additional
    16px detail — the Rule V contract).
    """
    name, path, stroke_width = job
    try:
        svg = open(path).read()
    except OSError as e:
        return {"name": name, "error": f"cannot read: {e}"}
    try:
        paths = convert_svg(svg, stroke_width=stroke_width,
                            linejoin="round", linecap="round")["paths"]
        union_path, _ = union_paths(paths)
        if union_path is None or union_path.bounds is None:
            return {"name": name, "error": "empty union"}
        comp = compensated_delta(union_path, DELTA_TARGET)
        # Probe before/after: does compensation kill extra 16px detail?
        probe_before = evaluate_opsz(union_path)
        delta = comp["delta_applied"]
        ink_ratio = None
        probe_after = None
        if delta > 0:
            off = offset_path(union_path, delta)
            if off is not None and off.bounds is not None:
                ink_ratio = round(abs(off.area) / abs(union_path.area), 3)
                probe_after = evaluate_opsz(off)
        # Bold headroom: delta_topo on the bold (stroke 3) union — how
        # gap-limited is small+bold?
        bold_paths = convert_svg(svg, stroke_width=3, linejoin="round",
                                 linecap="round")["paths"]
        bold_union, _ = union_paths(bold_paths)
        bold_topo = None
        bold_binding = None
        if bold_union is not None and bold_union.bounds is not None:
            targets_b = bo.find_collapse_targets(bold_union)
            drop_b = {t["contour"] for t in targets_b
                      if not t["guard_blocked"]}
            adj_b = (remove_contours(bold_union, drop_b) if drop_b
                     else bold_union)
            bold_topo, _fc, bold_binding = safe_offset_topology(adj_b)
        return {
            "name": name,
            "delta_applied": comp["delta_applied"],
            "binder": comp["binder"],
            "delta_vis": comp["delta_vis"],
            "delta_probe": comp["delta_probe"],
            "probe_verify_trim": comp["probe_verify_trim"],
            "delta_fuse": comp["delta_fuse"],
            "delta_topo": comp["delta_topo"],
            "topo_binding": comp["topo_binding"],
            "min_gap": comp["min_gap"],
            "min_surviving_gap": comp["min_surviving_gap"],
            "min_hole": comp["min_hole"],
            "min_surviving_hole": comp["min_surviving_hole"],
            "collapse_targets": comp["collapse_targets"],
            "ink_ratio": ink_ratio,
            "lost16_before": probe_before.get("details_lost_16"),
            "gaps16_before": probe_before.get("gaps_16"),
            "lost16_after": (probe_after.get("details_lost_16")
                             if probe_after else None),
            "gaps16_after": (probe_after.get("gaps_16")
                             if probe_after else None),
            "bold_delta_topo": bold_topo,
            "bold_topo_binding": bold_binding,
        }
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "error": f"measurement failed: {e}"}


def measure_lucide(workers=4, limit=None):
    """Measure compensation headroom on the full Lucide set."""
    import glob
    files = sorted(glob.glob(os.path.join(LUCIDE_DIR, "*.svg")))
    jobs = [(os.path.basename(f)[:-4], f, 2) for f in files]
    if limit:
        jobs = jobs[:limit]
    reports = {}
    with Pool(workers) as pool:
        for rep in pool.imap_unordered(measure_icon, jobs, chunksize=8):
            reports[rep["name"]] = rep
    return reports


def summarize_measurement(reports):
    """Aggregate per-icon measurements into the part-2 numbers."""
    from collections import Counter
    ok = {n: r for n, r in reports.items() if "error" not in r}
    errors = sorted(n for n, r in reports.items() if "error" in r)
    total = len(ok)
    deltas = [r["delta_applied"] for r in ok.values()]
    full = sum(1 for d in deltas if d >= DELTA_TARGET - 1e-9)
    partial = sum(1 for d in deltas if 0.05 <= d < DELTA_TARGET - 1e-9)
    none = sum(1 for d in deltas if d < 0.05)
    meaningful = sum(1 for d in deltas if d >= 0.25)
    binders = Counter(r["binder"] for r in ok.values())
    topo_bindings = Counter(r["topo_binding"] for r in ok.values())
    # Delta histogram (0.05u bins).
    hist = Counter()
    for d in deltas:
        hist[round(d, 2)] += 1
    # Ink increase at delta_applied.
    inks = [r["ink_ratio"] for r in ok.values() if r["ink_ratio"]]
    inks.sort()
    # Probe validation: additional 16px deaths caused by compensation.
    extra_lost = Counter()
    extra_gaps = Counter()
    for r in ok.values():
        if r["lost16_after"] is not None and r["lost16_before"] is not None:
            extra_lost[r["lost16_after"] - r["lost16_before"]] += 1
        if r["gaps16_after"] is not None and r["gaps16_before"] is not None:
            extra_gaps[r["gaps16_after"] - r["gaps16_before"]] += 1
    # Bold headroom: how many icons can take 0.5u at bold?
    bold_topos = [r["bold_delta_topo"] for r in ok.values()
                  if r["bold_delta_topo"] is not None]
    bold_full = sum(1 for t in bold_topos if t >= DELTA_TARGET - 1e-9)
    bold_half = sum(1 for t in bold_topos if 0.25 <= t < DELTA_TARGET - 1e-9)
    bold_none = sum(1 for t in bold_topos if t < 0.05)
    bold_bindings = Counter(r["bold_topo_binding"] for r in ok.values())
    # Min-gap distribution (what binds, in gap terms).
    gaps = [r["min_gap"] for r in ok.values() if r["min_gap"] is not None]
    gaps.sort()
    no_gap = total - len(gaps)
    return {
        "total": total, "errors": errors,
        "delta_applied": {
            "full_0.50": full, "partial_0.05_0.49": partial,
            "none_lt_0.05": none, "meaningful_ge_0.25": meaningful,
            "full_pct": round(100.0 * full / total, 1) if total else 0,
            "meaningful_pct": round(100.0 * meaningful / total, 1)
            if total else 0,
            "histogram": {f"{k:.2f}": v for k, v in sorted(hist.items())},
        },
        "binders": dict(binders),
        "topo_bindings": dict(topo_bindings),
        "ink_ratio": {
            "n": len(inks),
            "median": inks[len(inks) // 2] if inks else None,
            "mean": round(sum(inks) / len(inks), 3) if inks else None,
            "p10": inks[len(inks) // 10] if inks else None,
            "p90": inks[9 * len(inks) // 10] if inks else None,
        },
        "probe_extra_lost16": {str(k): v for k, v in
                               sorted(extra_lost.items())},
        "probe_extra_gaps16": {str(k): v for k, v in
                               sorted(extra_gaps.items())},
        "bold_topo": {
            "n": len(bold_topos),
            "full_ge_0.50": bold_full, "partial_0.25_0.49": bold_half,
            "none_lt_0.05": bold_none,
            "bindings": dict(bold_bindings),
        },
        "min_gap": {
            "n_with_gaps": len(gaps), "n_without_gaps": no_gap,
            "median": gaps[len(gaps) // 2] if gaps else None,
            "p10": gaps[len(gaps) // 10] if gaps else None,
            "lt_1u": sum(1 for g in gaps if g < 1.0),
            "in_1_1.5u": sum(1 for g in gaps if 1.0 <= g < 1.5),
            "in_1.5_2.5u": sum(1 for g in gaps if 1.5 <= g < 2.5),
            "ge_2.5u": sum(1 for g in gaps if g >= 2.5),
        },
    }


# ---------------------------------------------------------------------------
# Font builds (part 3)
# ---------------------------------------------------------------------------

def _load_icons(names, dirs):
    icons = {}
    for n in names:
        for d in dirs:
            p = os.path.join(d, n + ".svg")
            if os.path.exists(p):
                icons[n] = open(p).read()
                break
    return icons


def build_generated_comp(args):
    """1-axis opsz (unioned) + 2-axis opsz x wght (flat), compensated,
    for the 5 generated icons + 4 opsz demo icons."""
    icons = _load_icons(ALL_NAMES, [ICON_DIR, OPSZ_ICON_DIR])
    codepoints = assign_codepoints(sorted(icons))
    print(f"generated + opsz demo icons: {sorted(icons)}")

    # 1-axis opsz on UNIONED masters, compensated.
    default_glyphs, small_glyphs, reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_compensated_small_master(
            svg, delta_target=args.delta,
            stroke_width=2, linejoin="round", linecap="round")
        default_glyphs[n] = default
        small_glyphs[n] = small
        reports[n] = rep
        print(f"  {n}: delta {rep['delta_applied']} ({rep['binder']}), "
              f"collapsed {rep['collapsed']}, "
              f"ink x{rep['ink_ratio']}, fallback={rep['fallback']}")
    comp, incompat = varmod.compat_report(default_glyphs, small_glyphs)
    print(f"  opsz-comp compat (unioned): {len(comp)}/{len(icons)} "
          f"(incompatible: {incompat})")
    var_path, stats = varmod.build_variable_font(
        "GeneratedIconsOpszComp",
        [(OPSZ_SMALL, "Small", small_glyphs),
         (OPSZ_DEFAULT, "Regular", default_glyphs),
         (OPSZ_MAX, "Large", default_glyphs)],
        codepoints, FONT_DIR, axis_tag="opsz", axis_name="Optical Size",
        axis_min=OPSZ_SMALL, axis_max=OPSZ_MAX, axis_default=OPSZ_DEFAULT)
    print(f"  1-axis opsz-comp built; frozen: {stats['frozen']}")
    woff2 = os.path.join(FONT_DIR, "GeneratedIconsOpszComp-Variable.woff2")
    print(f"  GeneratedIconsOpszComp-Variable.woff2 "
          f"{os.path.getsize(woff2)}B")

    # 2-axis opsz x wght on FLAT masters, compensated. The small-bold
    # master uses the SAME absolute delta target (not the proportional
    # 0.75u) — uniform absolute thickening, no over-thickening.
    flat_default, flat_small, flat_reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_compensated_small_master_flat(
            svg, delta_target=args.delta,
            stroke_width=2, linejoin="round", linecap="round")
        flat_default[n] = default
        flat_small[n] = small
        flat_reports[n] = rep
        print(f"  flat {n}: delta {rep['delta_applied']} "
              f"({rep['binder']}), collapsed {rep['collapsed']}, "
              f"gap {rep['derivation_gap']}, fallback={rep['fallback']}")
    bold_glyphs, small_bold_glyphs, bold_reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small_bold, bold, rep = derive_compensated_small_master_flat(
            svg, delta_target=args.delta,
            stroke_width=3, linejoin="round", linecap="round")
        bold_glyphs[n] = bold
        small_bold_glyphs[n] = small_bold
        bold_reports[n] = rep
        print(f"  flat-bold {n}: delta {rep['delta_applied']} "
              f"({rep['binder']}), collapsed {rep['collapsed']}, "
              f"fallback={rep['fallback']}")
    comp_b, incompat_b = varmod.compat_report(flat_default, bold_glyphs)
    comp_sb, incompat_sb = varmod.compat_report(flat_default,
                                                small_bold_glyphs)
    comp_fs, incompat_fs = varmod.compat_report(flat_default, flat_small)
    print(f"  wght compat (bold vs default, flat): {len(comp_b)}/{len(icons)} "
          f"(incompatible: {incompat_b})")
    print(f"  small-bold compat: {len(comp_sb)}/{len(icons)} "
          f"(incompatible: {incompat_sb})")
    print(f"  flat small compat: {len(comp_fs)}/{len(icons)} "
          f"(incompatible: {incompat_fs})")
    axes = [
        {"tag": "opsz", "name": "Optical Size",
         "minimum": OPSZ_SMALL, "maximum": OPSZ_MAX,
         "default": OPSZ_DEFAULT},
        {"tag": "wght", "name": "Weight",
         "minimum": 300, "maximum": 700, "default": 400},
    ]
    var2_path, stats2 = bo.build_variable_font_2axis(
        "GeneratedIconsOpszWghtComp",
        [({"Optical Size": OPSZ_DEFAULT, "Weight": 400}, "Regular",
          flat_default),
         ({"Optical Size": OPSZ_SMALL, "Weight": 400}, "Small",
          flat_small),
         ({"Optical Size": OPSZ_DEFAULT, "Weight": 700}, "Bold",
          bold_glyphs),
         ({"Optical Size": OPSZ_SMALL, "Weight": 700}, "SmallBold",
          small_bold_glyphs)],
        codepoints, FONT_DIR, axes,
        {"Optical Size": OPSZ_DEFAULT, "Weight": 400})
    print(f"  2-axis opsz+wght comp built; frozen: {stats2['frozen']}")
    woff2b = os.path.join(FONT_DIR,
                          "GeneratedIconsOpszWghtComp-Variable.woff2")
    print(f"  GeneratedIconsOpszWghtComp-Variable.woff2 "
          f"{os.path.getsize(woff2b)}B")

    with open(os.path.join(GEN_DIR, "opsz-comp-report.json"), "w") as f:
        json.dump({"generated_union": reports, "generated_flat": flat_reports,
                   "bold_flat": bold_reports,
                   "codepoints": {n: hex(c)
                                  for n, c in codepoints.items()},
                   "opsz_compat": comp, "opsz_incompatible": incompat,
                   "wght_compat": comp_b, "wght_incompatible": incompat_b,
                   "small_bold_compat": comp_sb,
                   "small_bold_incompatible": incompat_sb,
                   "flat_small_compat": comp_fs,
                   "flat_small_incompatible": incompat_fs,
                   "delta_target": args.delta},
                  f, indent=1)
    return {"codepoints": codepoints, "reports": reports,
            "flat_reports": flat_reports, "bold_reports": bold_reports,
            "icons": icons}


def select_lucide_comp_sample(measurement, limit=24):
    """Pick a Lucide sample showing every compensation band: full,
    vis-capped (the 2u-gap cluster), fuse-capped, topo-capped,
    collapse+comp, no-comp, and probe violators (compensation killed
    extra detail — the honest limit). Prefers recognizable names."""
    reports = measurement["reports"]
    ok = {n: r for n, r in reports.items() if "error" not in r}

    def band(r):
        if r["delta_applied"] < 0.05:
            return "none"
        if (r.get("lost16_after") is not None
                and r.get("lost16_before") is not None
                and r["lost16_after"] > r["lost16_before"]):
            return "violator"
        if r["binder"] == "target":
            return "full"
        return r["binder"]  # vis / fuse / topo

    bands = {"full": [], "vis": [], "fuse": [], "topo": [],
             "probe": [], "none": [], "violator": [], "collapse": []}
    for n, r in sorted(ok.items()):
        bands[band(r)].append(n)
        if r["collapse_targets"] > 0 and band(r) != "violator":
            bands["collapse"].append(n)
    # Recognizable names first within each band.
    prefer = ["heart", "tag", "search", "settings", "home", "star", "sun",
              "moon", "bell", "camera", "mail", "user", "lock", "eye",
              "qr-code", "eye-off", "mic-off", "video-off", "scissors",
              "scissors-square", "square-scissors", "carton-off",
              "globe-off", "save-off", "fingerprint", "wand", "grid",
              "layout-grid", "calendar", "clock", "music", "image",
              "ship-wheel", "citrus", "barrel", "candy-cane", "train-track",
              "package-open", "circle-pile", "palmtree", "plane", "bike",
              "bot-off", "languages", "land-plot", "house-cog"]
    rank = {n: i for i, n in enumerate(prefer)}
    for b in bands:
        bands[b].sort(key=lambda n: (rank.get(n, 999), n))
    # Quotas: full 5, vis 5, fuse 3, topo 2, probe 3, collapse 2,
    # none 2, violator 2 (backfill from full/vis if a band is short).
    quotas = [("full", 5), ("vis", 5), ("fuse", 3), ("topo", 2),
              ("probe", 3), ("collapse", 2), ("none", 2), ("violator", 2)]
    sample, labels = [], {}
    for b, q in quotas:
        for n in bands[b]:
            if len([x for x in sample if labels.get(x) == b]) >= q:
                break
            if n not in sample:
                sample.append(n)
                labels[n] = b
    # Backfill to limit from full, then vis, then any.
    for b in ("full", "vis", "probe", "fuse", "topo", "collapse"):
        for n in bands[b]:
            if len(sample) >= limit:
                break
            if n not in sample:
                sample.append(n)
                labels[n] = b
        if len(sample) >= limit:
            break
    return sample[:limit], labels


def build_lucide_sample_comp(args, measurement):
    names, labels = select_lucide_comp_sample(measurement,
                                              args.lucide_limit)
    print(f"Lucide opsz-comp sample ({len(names)}):")
    for n in names:
        r = measurement["reports"][n]
        print(f"  {n}: band={labels[n]} delta={r['delta_applied']} "
              f"({r['binder']}) min_gap={r['min_gap']}")
    icons = {}
    for n in names:
        p = os.path.join(LUCIDE_DIR, n + ".svg")
        if os.path.exists(p):
            icons[n] = open(p).read()
    codepoints = assign_codepoints(sorted(icons))
    default_glyphs, small_glyphs, reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_compensated_small_master(
            svg, delta_target=args.delta,
            stroke_width=2, linejoin="round", linecap="round")
        default_glyphs[n] = default
        small_glyphs[n] = small
        rep["band"] = labels[n]
        reports[n] = rep
        print(f"  {n}: delta {rep['delta_applied']} ({rep['binder']}), "
              f"collapsed {rep['collapsed']}, ink x{rep['ink_ratio']}, "
              f"fallback={rep['fallback']}")
    comp, incompat = varmod.compat_report(default_glyphs, small_glyphs)
    print(f"  opsz-comp compat (Lucide sample, unioned): "
          f"{len(comp)}/{len(icons)} (incompatible: {incompat})")
    var_path, stats = varmod.build_variable_font(
        "LucideOpszCompSample",
        [(OPSZ_SMALL, "Small", small_glyphs),
         (OPSZ_DEFAULT, "Regular", default_glyphs),
         (OPSZ_MAX, "Large", default_glyphs)],
        codepoints, FONT_DIR, axis_tag="opsz", axis_name="Optical Size",
        axis_min=OPSZ_SMALL, axis_max=OPSZ_MAX, axis_default=OPSZ_DEFAULT)
    print(f"  Lucide sample opsz-comp font built; frozen: {stats['frozen']}")
    woff2 = os.path.join(FONT_DIR, "LucideOpszCompSample-Variable.woff2")
    print(f"  LucideOpszCompSample-Variable.woff2 {os.path.getsize(woff2)}B")
    with open(os.path.join(GEN_DIR, "opsz-comp-lucide-sample.json"),
              "w") as f:
        json.dump({"sample": names, "labels": labels, "reports": reports,
                   "codepoints": {n: hex(c)
                                  for n, c in codepoints.items()},
                   "opsz_compat": comp, "opsz_incompatible": incompat,
                   "delta_target": args.delta}, f, indent=1)
    return {"codepoints": codepoints, "reports": reports, "icons": icons}


# ---------------------------------------------------------------------------
# 2-axis verification (instancer at corners + centre)
# ---------------------------------------------------------------------------

def verify_2axis_comp(font_path, names):
    """Instantiate the compensated 2-axis font at the four corners +
    centre; report bbox growth (stroke thickening proxy) and ink area
    per icon. The opsz axis should grow the bbox by ~2*delta at 16px
    vs 24px, at both weights; wght should grow it further at 700."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    def measure(location):
        font = TTFont(font_path)
        instantiateVariableFont(font, location, inplace=True)
        glyf = font["glyf"]
        out = {}
        for name in names:
            g = glyf[name]
            boxes = contour_bboxes(g)
            areas = contour_signed_areas(g)
            xs = [b[0] for b in boxes] + [b[2] for b in boxes]
            ys = [b[1] for b in boxes] + [b[3] for b in boxes]
            out[name] = {
                "w_u": round((max(xs) - min(xs)) * GRID / UPM, 2),
                "h_u": round((max(ys) - min(ys)) * GRID / UPM, 2),
                "ink_u2": round(abs(sum(areas)) / SCALE ** 2, 1),
            }
        return out

    locs = ({"opsz": 24, "wght": 400}, {"opsz": 16, "wght": 400},
            {"opsz": 24, "wght": 700}, {"opsz": 16, "wght": 700},
            {"opsz": 20, "wght": 550})
    results = {}
    for loc in locs:
        results[f"opsz{loc['opsz']}_wght{loc['wght']}"] = measure(loc)
        print(f"  --- opsz={loc['opsz']} wght={loc['wght']} ---")
        for name, m in results[f"opsz{loc['opsz']}_wght{loc['wght']}"].items():
            print(f"    {name}: bbox {m['w_u']}x{m['h_u']}u "
                  f"ink {m['ink_u2']}u2")
    return results


# ---------------------------------------------------------------------------
# Renders
# ---------------------------------------------------------------------------

def _chrome_screenshot(html_path, png_path, width, height):
    # --disable-lcd-text: grayscale anti-aliasing only. Without it,
    # Chromium subpixel-renders the glyphs (ClearType-style RGB
    # fringes) and the 8-12x NEAREST magnification turns the fringes
    # into huge color blocks.
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--hide-scrollbars",
         "--no-sandbox", "--disable-lcd-text",
         "--force-device-scale-factor=1",
         f"--window-size={width},{height}",
         f"--screenshot={png_path}", f"file://{html_path}"],
        check=True, capture_output=True)
    return png_path


def _magnify(src, dst, factor):
    from PIL import Image
    im = Image.open(src)
    im.resize((im.width * factor, im.height * factor),
              Image.NEAREST).save(dst)


def _delta_note(rep):
    """One-line label for a row: delta + binder + what happened."""
    d = rep["delta_applied"]
    if d <= 0:
        base = "no compensation (no headroom)"
    elif d >= DELTA_TARGET - 1e-9:
        base = f"delta {d}u — full compensation (2u → 3u stroke)"
    else:
        base = (f"delta {d}u — capped by {rep['binder']} "
                f"(2u → {2 + 2 * d:.1f}u stroke)")
    extras = []
    if rep.get("collapsed"):
        extras.append(f"{rep['collapsed']} detail(s) collapsed: "
                      f"{', '.join(rep['collapsed_detail'])}")
    if rep.get("resample_collapsed"):
        extras.append(f"{len(rep['resample_collapsed'])} contour(s) died "
                      "under thickening")
    if rep.get("fallback"):
        extras.append(f"fallback: {rep['fallback']}")
    if rep.get("band"):
        extras.append(f"band: {rep['band']}")
    return base + ("; " + "; ".join(extras) if extras else "")


def render_comp_proof(gen, sample):
    """Side-by-side 16px renders (opsz 24 = no compensation vs opsz 16
    = compensated) for the generated/demo icons and the Lucide sample.
    Screenshotted at device scale factor 1, magnified 8x with PIL."""
    os.makedirs(RENDER_DIR, exist_ok=True)
    gen_cps = gen["codepoints"]
    sample_cps = sample["codepoints"] if sample else {}

    def char(cp):
        return f"&#x{cp:04x};"

    demo_order = [n for n in ("bullseye", "bullseye-14", "square-target",
                             "bar-stripes")
                  if n in gen_cps]
    demo_order += [n for n in NAMES if n in gen_cps]
    rows = []
    for n in demo_order:
        c = char(gen_cps[n])
        rep = gen["reports"][n]
        rows.append(
            f'<div class="row"><div class="name">{n}<span>'
            f"{_delta_note(rep)}</span></div>"
            f'<div class="cell"><span class="ic uncomp">{c}</span>'
            f'<label>opsz 24 @16px</label></div>'
            f'<div class="cell"><span class="ic comp">{c}</span>'
            f'<label>opsz 16 @16px</label></div></div>')
    for n, rep in (sample["reports"].items() if sample else []):
        c = char(sample_cps[n])
        rows.append(
            f'<div class="row"><div class="name">{n} (Lucide)<span>'
            f"{_delta_note(rep)}</span></div>"
            f'<div class="cell"><span class="ic2 uncomp">{c}</span>'
            f'<label>opsz 24 @16px</label></div>'
            f'<div class="cell"><span class="ic2 comp">{c}</span>'
            f'<label>opsz 16 @16px</label></div></div>')

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "OpszCompGen";
  src: url("../fonts/GeneratedIconsOpszComp-Variable.woff2"); }}
@font-face {{ font-family: "OpszCompLucide";
  src: url("../fonts/LucideOpszCompSample-Variable.woff2"); }}
body {{ margin: 0; padding: 24px; font-family: sans-serif; background: #fff;
  color: #111; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
p {{ font-size: 13px; color: #555; margin: 0 0 16px; }}
.row {{ display: flex; align-items: center; gap: 24px;
  border-top: 1px solid #eee; padding: 10px 0; }}
.name {{ width: 280px; font-size: 14px; font-weight: 600; }}
.name span {{ display: block; font-weight: 400; font-size: 11px;
  color: #777; margin-top: 2px; }}
.cell {{ text-align: center; width: 110px; }}
.cell label {{ display: block; font-size: 11px; color: #777;
  margin-top: 6px; }}
.ic, .ic2 {{ font-size: 16px; line-height: 1; }}
.ic {{ font-family: "OpszCompGen"; }} .ic2 {{ font-family: "OpszCompLucide"; }}
.uncomp {{ font-variation-settings: "opsz" 24; }}
.comp {{ font-variation-settings: "opsz" 16; }}
</style></head><body>
<h1>Optical size, weight-compensated: 16px, with and without</h1>
<p>Left: the variable font at opsz 24 rendered at 16px (thin strokes —
the problem). Right: the same font at opsz 16 rendered at 16px
(thickened strokes — the fix). Screenshotted at device scale factor 1,
magnified 8&times;.</p>
{''.join(rows)}
</body></html>"""
    html_path = os.path.join(RENDER_DIR, "opsz-comp-proof.html")
    with open(html_path, "w") as f:
        f.write(html)
    n_rows = len(rows)
    height = 120 + n_rows * 72
    png = os.path.join(RENDER_DIR, "opsz-comp-proof-1x.png")
    _chrome_screenshot(html_path, png, 780, height)
    # Trim trailing whitespace (the height estimate overshoots: rows
    # vary with 1-3 line notes) before magnifying. PIL-only: invert
    # and use getbbox to find the content extent.
    from PIL import Image, ImageOps
    im1x = Image.open(png).convert("L")
    inv = ImageOps.invert(im1x).point(lambda v: 255 if v > 5 else 0)
    bbox = inv.getbbox()
    if bbox:
        last = min(bbox[3] + 12, im1x.height)  # small bottom margin
        im1x.crop((0, 0, im1x.width, last)).save(png)
    mag = os.path.join(RENDER_DIR, "opsz-comp-proof-8x.png")
    _magnify(png, mag, 8)
    print(f"  render: {mag} ({os.path.getsize(mag)}B)")
    return mag


def render_weight_proof(gen, sample):
    """Masters at 48px (opsz 24 vs opsz 16 — the thickening, directly
    visible) + an interpolation strip (opsz 16->24) + a
    font-optical-sizing auto check (auto vs explicit at 16px)."""
    os.makedirs(RENDER_DIR, exist_ok=True)
    gen_cps = gen["codepoints"]
    sample_cps = sample["codepoints"] if sample else {}

    def char(cp):
        return f"&#x{cp:04x};"

    # Masters strip: a few icons at 48px, opsz 24 vs 16.
    strip_icons = [n for n in ("kite", "heart", "bullseye-14", "windmill")
                   if n in gen_cps or n in sample_cps]
    cells = []
    for n in strip_icons:
        fam, cps = (("OpszCompGen", gen_cps) if n in gen_cps
                    else ("OpszCompLucide", sample_cps))
        c = char(cps[n])
        cells.append(
            f'<div class="cell"><span class="big {fam.lower()}" '
            f'style="font-variation-settings: \'opsz\' 24">{c}</span>'
            f'<label>{n} opsz 24</label></div>'
            f'<div class="cell"><span class="big {fam.lower()}" '
            f'style="font-variation-settings: \'opsz\' 16">{c}</span>'
            f'<label>{n} opsz 16</label></div>')
    # Interpolation strip: kite at opsz 16..24, rendered at 48px.
    kchar = char(gen_cps["kite"]) if "kite" in gen_cps else ""
    interp = []
    for opsz in (16, 18, 20, 22, 24):
        interp.append(
            f'<div class="cell"><span class="big opszcompgen" '
            f'style="font-variation-settings: \'opsz\' {opsz}">{kchar}</span>'
            f'<label>opsz {opsz}</label></div>')
    # Auto check: heart at 16px, auto vs explicit opsz 16 vs explicit 24.
    hchar = char(sample_cps["heart"]) if "heart" in sample_cps else ""
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "OpszCompGen";
  src: url("../fonts/GeneratedIconsOpszComp-Variable.woff2"); }}
@font-face {{ font-family: "OpszCompLucide";
  src: url("../fonts/LucideOpszCompSample-Variable.woff2"); }}
body {{ margin: 0; padding: 24px; font-family: sans-serif; background: #fff;
  color: #111; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
h2 {{ font-size: 16px; margin: 28px 0 8px; }}
p {{ font-size: 13px; color: #555; margin: 0 0 16px; }}
.strip {{ display: flex; gap: 24px; flex-wrap: wrap; }}
.cell {{ text-align: center; width: 110px; }}
.cell label {{ display: block; font-size: 11px; color: #777;
  margin-top: 6px; }}
.big {{ font-size: 48px; line-height: 1; }}
.opszcompgen {{ font-family: "OpszCompGen"; }}
.opszcomplucide {{ font-family: "OpszCompLucide"; }}
.small {{ font-size: 16px; line-height: 1; font-family: "OpszCompLucide"; }}
.auto {{ font-optical-sizing: auto; }}
.exp16 {{ font-variation-settings: "opsz" 16; }}
.exp24 {{ font-variation-settings: "opsz" 24; }}
</style></head><body>
<h1>Weight compensation: the masters</h1>
<p>48px renders of the opsz 24 master (2u strokes) vs the opsz 16 master
(thickened strokes). The small master should read visibly heavier.</p>
<div class="strip">{''.join(cells)}</div>
<h2>Interpolation: kite, opsz 16 &rarr; 24 (rendered at 48px)</h2>
<div class="strip">{''.join(interp)}</div>
<h2>font-optical-sizing: auto at 16px (heart)</h2>
<p>auto should match explicit opsz 16 exactly, and differ from opsz 24.</p>
<div class="strip">
<div class="cell"><span class="small auto">{hchar}</span>
<label>auto @16px</label></div>
<div class="cell"><span class="small exp16">{hchar}</span>
<label>explicit 16 @16px</label></div>
<div class="cell"><span class="small exp24">{hchar}</span>
<label>explicit 24 @16px</label></div>
</div>
</body></html>"""
    html_path = os.path.join(RENDER_DIR, "opsz-comp-weight.html")
    with open(html_path, "w") as f:
        f.write(html)
    png = os.path.join(RENDER_DIR, "opsz-comp-weight.png")
    _chrome_screenshot(html_path, png, 780, 560)
    print(f"  render: {png} ({os.path.getsize(png)}B)")
    return png


def check_optical_sizing_auto(sample):
    """Pixel-compare auto vs explicit opsz 16 at 16px (heart) on a
    dedicated page with known geometry. Returns the differing-pixel
    counts."""
    from PIL import Image
    sample_cps = sample["codepoints"] if sample else {}
    hchar = f"&#x{sample_cps['heart']:04x};" if "heart" in sample_cps else ""
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "OpszCompLucide";
  src: url("../fonts/LucideOpszCompSample-Variable.woff2"); }}
body {{ margin: 0; padding: 0; background: #fff; }}
.small {{ font-size: 16px; line-height: 16px;
  font-family: "OpszCompLucide"; }}
.auto {{ font-optical-sizing: auto; }}
.exp16 {{ font-variation-settings: "opsz" 16; }}
.exp24 {{ font-variation-settings: "opsz" 24; }}
span {{ position: absolute; top: 0; }}
#auto {{ left: 0; }} #exp16 {{ left: 32px; }} #exp24 {{ left: 64px; }}
</style></head><body><span class="small auto" id="auto">{hchar}</span><span class="small exp16" id="exp16">{hchar}</span><span class="small exp24" id="exp24">{hchar}</span></body></html>"""
    hp = os.path.join(RENDER_DIR, "opsz-comp-auto.html")
    with open(hp, "w") as f:
        f.write(html)
    png = os.path.join(RENDER_DIR, "opsz-comp-auto-1x.png")
    _chrome_screenshot(hp, png, 96, 16)
    im = Image.open(png).convert("L")
    regions = [im.crop((k * 32, 0, k * 32 + 16, 16)) for k in range(3)]

    def diff(a, b):
        pa, pb = list(a.getdata()), list(b.getdata())
        return sum(1 for x, y in zip(pa, pb) if abs(x - y) > 8)
    auto_vs_16 = diff(regions[0], regions[1])
    auto_vs_24 = diff(regions[0], regions[2])
    print(f"  auto check: auto-vs-explicit16 differing px: {auto_vs_16}; "
          f"auto-vs-explicit24: {auto_vs_24}")
    return {"auto_vs_16": auto_vs_16, "auto_vs_24": auto_vs_24}


def render_samesize(gen, sample):
    """Perceived-weight comparison at the SAME magnification (8x):
    16px compensated vs 16px uncompensated vs the 24px reference.
    Same magnification — not same display size — because weight is
    stroke thickness in SCREEN pixels: a compensated 16px stroke
    (3u = 2px) must match the 24px stroke (2u = 2px), and equal
    magnification is what makes equal screen pixels equal on the
    page. (Magnifying to the same cell size instead would make the
    16px stroke look 1.5x thicker than the 24px stroke even when
    they are the same 2px on screen.) The 16px icons are smaller on
    the page — that is the point: same weight, smaller icon."""
    os.makedirs(RENDER_DIR, exist_ok=True)
    gen_cps = gen["codepoints"]
    sample_cps = sample["codepoints"] if sample else {}
    # Full-comp + vis-capped + probe-capped, from whichever font has
    # them (the Lucide sample's vis quota fills before qr-code/eye-off,
    # so pick from the actual sample members).
    picks = []
    for n in ("heart", "tag", "settings", "sun"):
        if n in sample_cps:
            picks.append((n, "OpszCompLucide", sample_cps[n]))
    for n in ("kite",):
        if n in gen_cps:
            picks.append((n, "OpszCompGen", gen_cps[n]))

    def page(font_size, setting, suffix):
        rows = []
        for n, fam, cp in picks:
            rows.append(
                f'<div class="row"><div class="name">{n}</div>'
                f'<div class="cell"><span class="ic {fam.lower()}" '
                f'style="font-size:{font_size}px;'
                f"font-variation-settings:'opsz' {setting}\">"
                f"&#x{cp:04x};</span></div></div>")
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "OpszCompGen";
  src: url("../fonts/GeneratedIconsOpszComp-Variable.woff2"); }}
@font-face {{ font-family: "OpszCompLucide";
  src: url("../fonts/LucideOpszCompSample-Variable.woff2"); }}
body {{ margin: 0; padding: 12px; font-family: sans-serif; background: #fff; }}
.row {{ display: flex; align-items: center; gap: 16px; height: {font_size + 16}px; }}
.name {{ width: 90px; font-size: 13px; }}
.cell {{ width: {font_size + 8}px; text-align: center; }}
.ic {{ line-height: 1; }}
.opszcompgen {{ font-family: "OpszCompGen"; }}
.opszcomplucide {{ font-family: "OpszCompLucide"; }}
</style></head><body>{''.join(rows)}</body></html>"""
        hp = os.path.join(RENDER_DIR, f"opsz-comp-ss-{suffix}.html")
        with open(hp, "w") as f:
            f.write(html)
        png = os.path.join(RENDER_DIR, f"opsz-comp-ss-{suffix}-1x.png")
        _chrome_screenshot(hp, png, 260, 12 + len(picks) * (font_size + 16))
        return png

    png16 = page(16, 16, "16comp")   # 16px, compensated
    png16u = page(16, 24, "16uncomp")  # 16px, uncompensated
    png24 = page(24, 24, "24ref")    # 24px reference (default weight)
    # Composite at the SAME 8x magnification: the 16px icons render
    # at 128px, the 24px at 192px, each centred in a 192px cell.
    # Strokes are directly comparable across columns.
    from PIL import Image
    im16 = Image.open(png16)
    im16u = Image.open(png16u)
    im24 = Image.open(png24)
    n = len(picks)
    rh16, rh24 = 32, 40  # row heights (font_size + 16)
    mag = 8
    cell = 192  # cell width; 16px icons occupy 128px, centred
    W = 90 + 3 * (cell + 16) + 24
    H = 60 + n * (cell + 12)
    from PIL import ImageDraw
    out = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(out)
    draw.text((12, 12), "Same magnification (8x): 16px compensated | "
                        "16px uncompensated | 24px reference",
              fill="black")
    draw.text((12, 32), "Strokes are directly comparable: a compensated "
                        "16px stroke (3u = 2px) should match the 24px "
                        "stroke (2u = 2px).", fill="#555")
    draw.text((12, 48), "The 16px icons are smaller — same weight, "
                        "smaller icon.", fill="#555")
    for i, (name, _fam, _cp) in enumerate(picks):
        y0 = 60 + i * (cell + 12)
        draw.text((12, y0 + cell // 2), name, fill="black")
        # The em box is centred in its cell: 16px rows have 24px cells
        # and 32px rows; 24px rows have 32px cells and 40px rows. The
        # cell's left edge is x=118 (12 padding + 90 name + 16 gap),
        # so the em box starts at x=122 in both.
        top16 = 12 + i * rh16 + 8
        top24 = 12 + i * rh24 + 8
        c16 = im16.crop((122, top16, 122 + 16, top16 + 16))
        c16u = im16u.crop((122, top16, 122 + 16, top16 + 16))
        c24 = im24.crop((122, top24, 122 + 24, top24 + 24))
        m16 = c16.resize((16 * mag, 16 * mag), Image.NEAREST)
        m16u = c16u.resize((16 * mag, 16 * mag), Image.NEAREST)
        m24 = c24.resize((24 * mag, 24 * mag), Image.NEAREST)
        x = 102
        for m in (m16, m16u, m24):
            # Centre the magnified icon in its 192px cell.
            ox = x + (cell - m.width) // 2
            oy = y0 + (cell - m.height) // 2
            out.paste(m, (ox, oy))
            x += cell + 16
    dst = os.path.join(RENDER_DIR, "opsz-comp-samesize.png")
    out.save(dst)
    print(f"  render: {dst} ({os.path.getsize(dst)}B)")
    return dst


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--skip-lucide", action="store_true")
    ap.add_argument("--lucide-limit", type=int, default=24)
    ap.add_argument("--delta", type=float, default=DELTA_TARGET)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-verify", action="store_true")
    args = ap.parse_args()

    measurement = None
    meas_path = os.path.join(GEN_DIR, "opsz-comp-lucide.json")
    if args.measure or not os.path.exists(meas_path):
        print("measuring Lucide compensation headroom...")
        reports = measure_lucide(workers=args.workers)
        summary = summarize_measurement(reports)
        with open(meas_path, "w") as f:
            json.dump({"summary": summary, "reports": reports}, f, indent=1)
        measurement = {"summary": summary, "reports": reports}
        print(f"  measured {summary['total']} icons, "
              f"{len(summary['errors'])} errors")
        print(f"  full-comp: {summary['delta_applied']['full_0.50']} "
              f"({summary['delta_applied']['full_pct']}%), meaningful: "
              f"{summary['delta_applied']['meaningful_ge_0.25']} "
              f"({summary['delta_applied']['meaningful_pct']}%)")
    else:
        with open(meas_path) as f:
            measurement = json.load(f)

    gen = build_generated_comp(args)
    sample = None
    if not args.skip_lucide and measurement is not None:
        sample = build_lucide_sample_comp(args, measurement)
    if not args.skip_verify:
        print("verifying 2-axis compensated font...")
        verify_2axis_comp(
            os.path.join(FONT_DIR,
                         "GeneratedIconsOpszWghtComp-Variable.ttf"),
            ["kite", "heart", "bullseye-14", "bar-stripes"]
            if "heart" in gen["codepoints"] else
            ["kite", "bullseye-14", "bar-stripes", "mushroom"])
    if args.render:
        render_comp_proof(gen, sample)
        render_weight_proof(gen, sample)
        check_optical_sizing_auto(sample)
        render_samesize(gen, sample)


if __name__ == "__main__":
    main()
