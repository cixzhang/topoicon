#!/usr/bin/env python3
"""Build demo data for the topology morph/transition demo (Phase 2).

Exports resampled loop data for morph pairs (same topological
signature, aligned start points + winding, shared per-loop node
counts chosen from each loop's curvature per the Phase 1 finding)
and precomputed frame sequences for the topology-change events
(tear O->C, tear split, dot merge), plus base loops for the
JS-driven node transforms (hole collapse, dot scale-in).

Usage:
  .venv/bin/python topology/build_demo_data.py
Outputs:
  topology/demo_data.json — all loop/frame data + measured numbers
  topology/demo.html — the interactive page (if demo_template.html
    exists; the JSON is embedded so the page works from file://)
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pathops

from build_font import union_paths
from convert import convert_svg
from topology import (decompose, flatten_contour, resample_closed_corners,
                      resample_error, _nearest_arclength, _point_on_poly,
                      _corner_indices)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
TOPO_DIR = os.path.join(ROOT, "topology")

N_CANDIDATES = [16, 24, 32, 48, 64, 96, 128, 192, 256]
ERR_TOL = 0.05  # max chord/corner-cut error, SVG units (Phase 1 threshold)


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def icon_union(name):
    """(union path, surfaces) for one Lucide icon, via the Phase 1 pipeline."""
    svg = open(os.path.join(ICON_DIR, name + ".svg")).read()
    conv = convert_svg(svg)
    union, _dropped = union_paths(conv["paths"])
    surfaces, problems = decompose(union)
    assert not problems, f"{name}: {problems}"
    return union, surfaces


def surface_loops(union, surface):
    """Flattened loops of one surface: (outer poly, [hole polys])."""
    contours = list(union.contours)
    outer = flatten_contour(contours[surface["outer"]],
                            segment_length=0.05)
    holes = [flatten_contour(contours[h], segment_length=0.05)
             for h in surface["holes"]]
    return outer, holes


def signed_area(poly):
    a = 0.0
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        a += (x2 - x1) * (y2 + y1)
    return a / 2.0


def centroid(poly):
    return (sum(p[0] for p in poly) / len(poly),
            sum(p[1] for p in poly) / len(poly))


def top_center_start(poly):
    """Start point: the loop point nearest to (bbox center x, bbox min y).

    A start-point rule that is defined the same way on both shapes of
    a morph pair (unlike the raw contour start, which is arbitrary).
    """
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    cx = (min(xs) + max(xs)) / 2.0
    return _point_on_poly(poly, _nearest_arclength(poly, (cx, min(ys))))


def choose_n(poly_a, poly_b, start_a, start_b):
    """Smallest candidate n whose corner-preserving resample of BOTH
    loops is within ERR_TOL; falls back to the largest candidate."""
    for n in N_CANDIDATES:
        ra = resample_closed_corners(poly_a, n, start_a)
        rb = resample_closed_corners(poly_b, n, start_b)
        ea = resample_error(poly_a, ra)
        eb = resample_error(poly_b, rb)
        if max(ea, eb) < ERR_TOL:
            return n, ea, eb
    return N_CANDIDATES[-1], ea, eb


def best_shift(a_pts, b_pts):
    """Cyclic shift of B minimizing total squared node distance."""
    n = len(a_pts)
    best_j, best_cost = 0, None
    for j in range(n):
        cost = 0.0
        for i in range(n):
            dx = a_pts[i][0] - b_pts[(i + j) % n][0]
            dy = a_pts[i][1] - b_pts[(i + j) % n][1]
            cost += dx * dx + dy * dy
        if best_cost is None or cost < best_cost:
            best_cost, best_j = cost, j
    return best_j, best_cost


def align_loop_pair(poly_a, poly_b, naive=False):
    """Resample two loops to a shared node count and align them.

    Returns dict with resampled point lists, node count, measured
    errors, shift applied, and mean/max node travel after alignment.
    With naive=True the start points are the raw contour starts and
    no shift search is done (demonstrates the rotation failure).
    """
    # Match winding: flip B's polygon if the signed areas disagree.
    if (signed_area(poly_a) > 0) != (signed_area(poly_b) > 0):
        poly_b = list(reversed(poly_b))
    if naive:
        start_a, start_b = poly_a[0], poly_b[0]
    else:
        start_a = top_center_start(poly_a)
        start_b = top_center_start(poly_b)
    n, ea, eb = choose_n(poly_a, poly_b, start_a, start_b)
    a_pts = resample_closed_corners(poly_a, n, start_a)
    b_pts = resample_closed_corners(poly_b, n, start_b)
    if naive:
        shift = 0
    else:
        shift, _cost = best_shift(a_pts, b_pts)
        b_pts = [b_pts[(i + shift) % n] for i in range(n)]
    dists = [math.hypot(b[0] - a[0], b[1] - a[1])
             for a, b in zip(a_pts, b_pts)]
    return {
        "a": [[round(x, 3), round(y, 3)] for x, y in a_pts],
        "b": [[round(x, 3), round(y, 3)] for x, y in b_pts],
        "nodes": n,
        "err_a": round(ea, 4),
        "err_b": round(eb, 4),
        "shift": shift,
        "mean_travel": round(sum(dists) / len(dists), 3),
        "max_travel": round(max(dists), 3),
        "corners_a": len(_corner_indices(poly_a)),
        "corners_b": len(_corner_indices(poly_b)),
    }


def match_surfaces(surfaces_a, surfaces_b):
    """Match surfaces between two icons of the same signature.

    Sort each icon's surfaces by (holes desc, area desc) and pair by
    position — within a signature the hole counts are the same
    multiset, so this pairs the 1-hole surfaces together, etc.
    """
    key = lambda s: (-len(s["holes"]), -s["area"])
    return list(zip(sorted(surfaces_a, key=key),
                    sorted(surfaces_b, key=key)))


def build_morph_pair(name_a, name_b, naive=False):
    """Aligned resampled loops for one morph pair."""
    union_a, surf_a = icon_union(name_a)
    union_b, surf_b = icon_union(name_b)
    assert len(surf_a) == len(surf_b), (
        f"{name_a} vs {name_b}: surface counts differ")
    surfaces = []
    for sa, sb in match_surfaces(surf_a, surf_b):
        assert len(sa["holes"]) == len(sb["holes"]), (
            f"{name_a} vs {name_b}: hole counts differ on a surface")
        outer_a, holes_a = surface_loops(union_a, sa)
        outer_b, holes_b = surface_loops(union_b, sb)
        # Match holes by centroid (nearest in reading order: y, then x).
        def hole_key(args):
            _idx, poly = args
            cx, cy = centroid(poly)
            return (round(cy, 1), round(cx, 1))
        ha = sorted(enumerate(holes_a), key=hole_key)
        hb = sorted(enumerate(holes_b), key=hole_key)
        outer = align_loop_pair(outer_a, outer_b, naive=naive)
        holes = [align_loop_pair(holes_a[ia], holes_b[ib], naive=naive)
                 for (ia, _), (ib, _) in zip(ha, hb)]
        surfaces.append({"outer": outer, "holes": holes})
    travels = [s["outer"]["mean_travel"] for s in surfaces]
    travels += [h["mean_travel"] for s in surfaces for h in s["holes"]]
    return {
        "a": name_a, "b": name_b, "naive": naive,
        "surfaces": surfaces,
        "mean_travel": round(sum(travels) / len(travels), 3),
    }


# ---------------------------------------------------------------------------
# Transition frames (pathops-computed, topology measured per frame)
# ---------------------------------------------------------------------------

def path_from_polygon(poly):
    p = pathops.Path()
    p.moveTo(*poly[0])
    for pt in poly[1:]:
        p.lineTo(*pt)
    p.close()
    return p


def dagger_path(cx, base_y, tip_y, half_width=0.5, tip_len=1.5):
    """A slit: constant-width shaft with a pointed tip, pointing down.

    Polygon: (cx-hw, base_y) -> (cx+hw, base_y) -> (cx+hw, tip_y-tip_len)
    -> (cx, tip_y) -> (cx-hw, tip_y-tip_len). Grows by moving tip_y.
    """
    shoulder_y = tip_y - tip_len
    return path_from_polygon([
        (cx - half_width, base_y),
        (cx + half_width, base_y),
        (cx + half_width, shoulder_y),
        (cx, tip_y),
        (cx - half_width, shoulder_y),
    ])


def circle_path(cx, cy, r):
    """Circle as 4 cubic beziers (kappa approximation, error ~3e-5 * r)."""
    k = 0.5522847498307936
    p = pathops.Path()
    p.moveTo(cx + r, cy)
    p.cubicTo(cx + r, cy + k * r, cx + k * r, cy + r, cx, cy + r)
    p.cubicTo(cx - k * r, cy + r, cx - r, cy + k * r, cx - r, cy)
    p.cubicTo(cx - r, cy - k * r, cx - k * r, cy - r, cx, cy - r)
    p.cubicTo(cx + k * r, cy - r, cx + r, cy - k * r, cx + r, cy)
    p.close()
    return p


def frame_from_path(path, param, param_label):
    """Decompose + flatten + resample one frame path; measure topology.

    Each loop gets its own node count from the same curvature scan as
    the morph pairs (smallest n with corner-preserving resample error
    < ERR_TOL), since near-threshold frames have tight features a
    fixed count would cut across.
    """
    path = pathops.simplify(path, fix_winding=True)
    surfaces, problems = decompose(path)
    assert not problems, f"frame {param_label}: {problems}"
    contours = list(path.contours)
    loops = []
    errs = []
    nodes_used = []
    for s in surfaces:
        for role, idx in ([("outer", s["outer"])]
                          + [("hole", h) for h in s["holes"]]):
            poly = flatten_contour(contours[idx], segment_length=0.05)
            start = top_center_start(poly)
            n, err = None, None
            for cand in N_CANDIDATES:
                rs = resample_closed_corners(poly, cand, start)
                err = resample_error(poly, rs)
                if err < ERR_TOL:
                    n = cand
                    break
            if n is None:
                n = N_CANDIDATES[-1]
                rs = resample_closed_corners(poly, n, start)
                err = resample_error(poly, rs)
            errs.append(err)
            nodes_used.append(n)
            loops.append({
                "role": role,
                "nodes": n,
                "pts": [[round(x, 3), round(y, 3)] for x, y in rs],
            })
    return {
        "param": param,
        "label": param_label,
        "surfaces": len(surfaces),
        "holes": sum(len(s["holes"]) for s in surfaces),
        "max_resample_err": round(max(errs), 4) if errs else 0.0,
        "nodes": nodes_used,
        "loops": loops,
    }


def build_tear_oc():
    """Tear from the outer boundary into the hole: ring O -> C.

    Ring is the real circle-icon donut (outer r=11, hole r=9, center
    (12,12)). The dagger tip travels down from y=-1 (above the ring)
    to y=12 (center); the topology jumps when the tip crosses the
    hole boundary at y=3.
    """
    union, _surfaces = icon_union("circle")
    frames = []
    for tip_y in [-1.0, 1.5, 2.0, 2.5, 2.9, 3.0, 3.5, 5.0, 8.0, 12.0]:
        tear = dagger_path(12.0, -3.0, tip_y, half_width=0.75)
        cut = pathops.op(union, tear, pathops.PathOp.DIFFERENCE)
        frames.append(frame_from_path(
            cut, tip_y, f"tear tip y={tip_y} (hole edge y=3.0)"))
    return {"param_name": "tear tip y",
            "threshold_note": "topology jumps when the tear tip "
                              "crosses the hole boundary (y=3.0)",
            "frames": frames}


def build_tear_split():
    """Tear across a solid disc, top to bottom: 1 surface -> 2.

    Disc is the circle icon's outer contour (r=11, center (12,12)).
    The dagger tip travels from y=-1 (above) to y=25 (below); the
    topology jumps when the tip crosses the far boundary at y=23.
    """
    union, surfaces = icon_union("circle")
    contours = list(union.contours)
    disc = pathops.Path()
    disc.addPath(contours[surfaces[0]["outer"]])
    disc = pathops.simplify(disc, fix_winding=True)
    frames = []
    for tip_y in [-1.0, 2.0, 6.0, 12.0, 18.0, 22.0, 22.9, 23.0, 23.5, 25.0]:
        tear = dagger_path(12.0, -3.0, tip_y, half_width=0.75)
        cut = pathops.op(disc, tear, pathops.PathOp.DIFFERENCE)
        frames.append(frame_from_path(
            cut, tip_y, f"tear tip y={tip_y} (far edge y=23.0)"))
    return {"param_name": "tear tip y",
            "threshold_note": "topology jumps when the tear tip "
                              "crosses the far boundary (y=23.0)",
            "frames": frames}


def build_dots_merge():
    """Two r=2 dots moving together: 2 surfaces -> 1 at contact (d=4)."""
    frames = []
    for d in [8.0, 6.0, 5.0, 4.5, 4.2, 4.0, 3.8, 3.0, 2.0, 1.0, 0.0]:
        d1 = circle_path(12 - d / 2, 12, 2.0)
        d2 = circle_path(12 + d / 2, 12, 2.0)
        merged, _dropped = union_paths([d1, d2])
        frames.append(frame_from_path(
            merged, d, f"center distance d={d} (contact d=4.0)"))
    return {"param_name": "center distance d",
            "threshold_note": "topology jumps at contact (d=4.0): "
                              "two surfaces union into one",
            "frames": frames}


def build_hole_collapse():
    """Base loops for the JS-driven hole collapse: circle donut.

    The hole loop is scaled toward its centroid by the page; at scale
    0 every hole node sits on the centroid (degenerate loop, zero
    area — still carried in the data as dead weight).
    """
    union, surfaces = icon_union("circle")
    outer, holes = surface_loops(union, surfaces[0])
    assert len(holes) == 1
    hole = holes[0]
    c = centroid(hole)
    r = sum(math.hypot(x - c[0], y - c[1]) for x, y in hole) / len(hole)
    n = 64
    rs_outer = resample_closed_corners(outer, n, top_center_start(outer))
    rs_hole = resample_closed_corners(hole, n, top_center_start(hole))
    return {
        "outer": [[round(x, 3), round(y, 3)] for x, y in rs_outer],
        "hole": [[round(x, 3), round(y, 3)] for x, y in rs_hole],
        "nodes": n,
        "outer_err": round(resample_error(outer, rs_outer), 4),
        "hole_err": round(resample_error(hole, rs_hole), 4),
        "hole_centroid": [round(c[0], 3), round(c[1], 3)],
        "hole_radius": round(r, 3),
        "hole_area": round(math.pi * r * r, 2),
    }


def build_dot_scale_in():
    """Base loops for the JS-driven dot scale-in: circle-dot icon.

    The dot (island surface, depth 2) is scaled from its centroid;
    the ring stays fixed for context.
    """
    union, surfaces = icon_union("circle-dot")
    assert len(surfaces) == 2
    ring = next(s for s in surfaces if s["holes"])
    dot = next(s for s in surfaces if not s["holes"])
    ring_outer, ring_holes = surface_loops(union, ring)
    dot_outer, _ = surface_loops(union, dot)
    n = 64
    rs_ring = resample_closed_corners(ring_outer, n,
                                      top_center_start(ring_outer))
    rs_rhole = resample_closed_corners(ring_holes[0], n,
                                       top_center_start(ring_holes[0]))
    rs_dot = resample_closed_corners(dot_outer, n,
                                     top_center_start(dot_outer))
    c = centroid(dot_outer)
    r = sum(math.hypot(x - c[0], y - c[1]) for x, y in dot_outer) \
        / len(dot_outer)
    return {
        "ring_outer": [[round(x, 3), round(y, 3)] for x, y in rs_ring],
        "ring_hole": [[round(x, 3), round(y, 3)] for x, y in rs_rhole],
        "dot": [[round(x, 3), round(y, 3)] for x, y in rs_dot],
        "nodes": n,
        "dot_centroid": [round(c[0], 3), round(c[1], 3)],
        "dot_radius": round(r, 3),
        "dot_err": round(resample_error(dot_outer, rs_dot), 4),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

MORPH_GROUPS = [
    {"id": "donuts", "signature": "1 surface, [1 hole]",
     "label": "Donuts — single surface with one hole (167 icons)",
     "pairs": [("circle", "square"), ("circle", "heart"),
               ("square", "triangle"), ("hexagon", "octagon")]},
    {"id": "solids", "signature": "1 surface, [0 holes]",
     "label": "Solids — single surface, no hole (114 icons)",
     "pairs": [("x", "plus"), ("check", "chevron-down"),
               ("minus", "check")]},
    {"id": "ring-island", "signature": "2 surfaces, [1, 0] holes",
     "label": "Ring + island — two surfaces (406 icons)",
     "pairs": [("circle-dot", "arrow-down-circle"),
               ("circle-dot", "badge-check")]},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(TOPO_DIR, "demo_data.json"))
    args = ap.parse_args()

    data = {"meta": {
        "err_tol": ERR_TOL,
        "note": "Node counts per loop chosen from curvature: smallest "
                "n in [16,24,32,48,64,96,128,192,256] with corner-preserving "
                "resample error < 0.05u on BOTH loops of a morph pair; "
                "transition frames use the same per-loop scan.",
    }}
    data["morph_groups"] = []
    for g in MORPH_GROUPS:
        group = dict(g)
        group["pairs"] = []
        for a, b in g["pairs"]:
            pair = build_morph_pair(a, b)
            group["pairs"].append(pair)
            nodes = [(s["outer"]["nodes"],
                      [h["nodes"] for h in s["holes"]])
                     for s in pair["surfaces"]]
            errs = [(s["outer"]["err_a"], s["outer"]["err_b"])
                    for s in pair["surfaces"]]
            print(f"morph {a} <-> {b}: nodes={nodes} "
                  f"outer_err={errs} mean_travel={pair['mean_travel']}u")
        data["morph_groups"].append(group)

    # Naive-alignment control: circle <-> square with raw contour
    # starts and no shift search.
    naive = build_morph_pair("circle", "square", naive=True)
    data["naive_control"] = naive
    print(f"naive circle <-> square: mean_travel={naive['mean_travel']}u "
          f"(aligned: "
          f"{data['morph_groups'][0]['pairs'][0]['mean_travel']}u)")

    data["transitions"] = {}
    data["transitions"]["hole_collapse"] = build_hole_collapse()
    hc = data["transitions"]["hole_collapse"]
    print(f"hole collapse: r={hc['hole_radius']}u area={hc['hole_area']}u^2 "
          f"errs outer={hc['outer_err']} hole={hc['hole_err']}")
    data["transitions"]["dot_scale_in"] = build_dot_scale_in()
    ds = data["transitions"]["dot_scale_in"]
    print(f"dot scale-in: r={ds['dot_radius']}u err={ds['dot_err']}")

    for key, builder in (("tear_oc", build_tear_oc),
                         ("tear_split", build_tear_split),
                         ("dots_merge", build_dots_merge)):
        tr = builder()
        data["transitions"][key] = tr
        seq = [(f["param"], f["surfaces"], f["holes"])
               for f in tr["frames"]]
        print(f"{key}: (param, surfaces, holes) = {seq}")

    with open(args.out, "w") as f:
        json.dump(data, f)
    print(f"wrote {args.out} ({os.path.getsize(args.out)} bytes)")

    # Embed into the demo page if the template exists.
    template = os.path.join(TOPO_DIR, "demo_template.html")
    if os.path.exists(template):
        html = open(template).read()
        assert "{{DEMO_DATA_JSON}}" in html
        html = html.replace("{{DEMO_DATA_JSON}}",
                            json.dumps(data, separators=(",", ":")))
        out_html = os.path.join(TOPO_DIR, "demo.html")
        with open(out_html, "w") as f:
            f.write(html)
        print(f"wrote {out_html} ({os.path.getsize(out_html)} bytes)")
    else:
        print(f"no template at {template}; demo.html not built")


if __name__ == "__main__":
    main()
