#!/usr/bin/env python3
"""Trace squareness end-to-end for specific icons.

Rebuilds the generation step by step (per-surface contribution ->
union -> island differences) and classifies each NEW sharp corner
in the final generated boundary:
  - cut-exit: within 0.15u of the cut channel's boundary
  - overlap-crossing: within 0.15u of a crossing between two
    filled surfaces' outer boundaries
  - inherited: also a sharp corner in the outline union boundary
  - other: none of the above
Usage: .venv/bin/python topology/trace_squareness.py name1 name2 ...
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from fill_generate import (BRIDGE_WIDE, _bridge_width, cut_channel,
                           op_paths, path_to_svg_d)
from fill_rules import (OUTLINE_DIR, decompose_form, inter_area,
                        path_area)
from measure_squareness import SHARP, outer_metrics, turning_angles
from topology import decompose, flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAT = 0.02


def sharp_corners_of(path):
    """(x, y, angle) sharp corners on the outer contours of a path."""
    surfaces, _ = decompose(path)
    contours = list(path.contours)
    out = []
    for s in surfaces:
        poly = flatten_contour(contours[s["outer"]], FLAT)
        if len(poly) < 3:
            continue
        angs, poly = turning_angles(poly)
        for (x, y), a in zip(poly, angs):
            if a > SHARP:
                out.append((x, y, a))
    return out


def poly_points(path):
    """All flattened outer-contour points of a path (for proximity)."""
    surfaces, _ = decompose(path)
    contours = list(path.contours)
    pts = []
    for s in surfaces:
        pts.extend(flatten_contour(contours[s["outer"]], FLAT))
    return pts


def seg_intersections(poly_a, poly_b):
    """Crossing points between two closed polylines (brute force)."""
    out = []
    n, m = len(poly_a), len(poly_b)
    for i in range(n):
        ax1, ay1 = poly_a[i]
        ax2, ay2 = poly_a[(i + 1) % n]
        for j in range(m):
            bx1, by1 = poly_b[j]
            bx2, by2 = poly_b[(j + 1) % m]
            d = (ax2 - ax1) * (by2 - by1) - (ay2 - ay1) * (bx2 - bx1)
            if abs(d) < 1e-12:
                continue
            t = ((bx1 - ax1) * (by2 - by1) - (by1 - ay1) * (bx2 - bx1)) / d
            u = ((bx1 - ax1) * (ay2 - ay1) - (by1 - ay1) * (ax2 - ax1)) / d
            if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                out.append((ax1 + t * (ax2 - ax1),
                            ay1 + t * (ay2 - ay1)))
    return out


def near(pt, pts, tol=0.15):
    return any((pt[0] - q[0]) ** 2 + (pt[1] - q[1]) ** 2 <= tol ** 2
               for q in pts)


def dist_to_polyline(pt, poly):
    """Min distance from pt to any segment of a closed polyline."""
    best = float("inf")
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        if length2 < 1e-18:
            d2 = (pt[0] - x1) ** 2 + (pt[1] - y1) ** 2
        else:
            t = max(0.0, min(1.0, ((pt[0] - x1) * dx
                                   + (pt[1] - y1) * dy) / length2))
            px, py = x1 + t * dx, y1 + t * dy
            d2 = (pt[0] - px) ** 2 + (pt[1] - py) ** 2
        best = min(best, d2)
    return math.sqrt(best)


def near_polyline(pt, polys, tol=0.15):
    return any(dist_to_polyline(pt, poly) <= tol for poly in polys)


def trace(name):
    print(f"\n=== {name} ===")
    o_svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
    outline = decompose_form(o_svg)
    assert outline["ok"]
    outline_corners = sharp_corners_of(outline["union"])
    print(f"outline union: {len(outline_corners)} sharp corners")
    # Step 1: per-surface contributions.
    contributions = []  # (rule, path, channel-or-None)
    channels = []
    for s in outline["surfaces"]:
        if s["depth"] != 0:
            continue
        n = len(s["holes"])
        if n == 0:
            contributions.append(("KEEP", s["ink_path"], None))
        elif n == 1:
            contributions.append(("FILL", s["outer_path"], None))
        elif n == 2:
            bw = _bridge_width(s["holes"][0], s["holes"][1])
            if bw >= BRIDGE_WIDE:
                contributions.append(("FILL_BOTH", s["outer_path"],
                                      None))
            else:
                chan = cut_channel(s["holes"][0]["poly"],
                                   s["holes"][1]["poly"],
                                   s["outer_poly"])
                region = s["outer_path"]
                if chan is not None:
                    region = op_paths(region, chan,
                                      pathops.PathOp.DIFFERENCE)
                    channels.append(chan)
                contributions.append(("CUT", region, chan))
        else:
            contributions.append(("MULTI_FILL", s["outer_path"], None))
    # Sharp corners per contribution alone.
    for i, (rule, p, chan) in enumerate(contributions):
        cs = sharp_corners_of(p)
        print(f"  contribution {i} [{rule}]: {len(cs)} sharp corners "
              f"alone")
    # Step 2: union incrementally.
    union = None
    for i, (rule, p, chan) in enumerate(contributions):
        union = op_paths(union, p, pathops.PathOp.UNION)
        cs = sharp_corners_of(union)
        print(f"  after unioning contribution {i} [{rule}]: "
              f"{len(cs)} sharp corners")
    # Step 3: island differences.
    islands = sorted((s for s in outline["surfaces"]
                      if s["depth"] >= 2), key=lambda s: s["depth"])
    for s in islands:
        ov = inter_area(s["outer_path"], union)
        frac = ov / max(path_area(s["outer_path"]), 1e-9)
        if frac < 0.2:
            print("  island DROPPED (overlap "
                  f"{frac:.2f})")
            continue
        union = op_paths(union, s["outer_path"],
                         pathops.PathOp.DIFFERENCE)
        for h in s["holes"]:
            union = op_paths(union, h["path"], pathops.PathOp.UNION)
        cs = sharp_corners_of(union)
        print(f"  after island difference: {len(cs)} sharp corners")
    # Final classification of each new corner.
    final = sharp_corners_of(union)
    chan_polys = []
    for chan in channels:
        surfaces_c, _ = decompose(chan)
        contours_c = list(chan.contours)
        for s in surfaces_c:
            chan_polys.append(
                flatten_contour(contours_c[s["outer"]], FLAT))
    # Pairwise crossings of the filled contributions' outer contours.
    contrib_polys = [poly_points(p) for _r, p, _c in contributions]
    crossings = []
    for i in range(len(contrib_polys)):
        for j in range(i + 1, len(contrib_polys)):
            crossings.extend(seg_intersections(contrib_polys[i],
                                               contrib_polys[j]))
    print(f"  final: {len(final)} sharp corners; "
          f"{len(crossings)} contribution-boundary crossings; "
          f"{len(channels)} cut channels")
    from collections import Counter
    kinds = Counter()
    for (x, y, a) in final:
        if near((x, y), [(cx, cy) for cx, cy, _ in outline_corners]):
            kind = "inherited"
        elif near_polyline((x, y), chan_polys):
            kind = "cut-exit"
        elif near((x, y), crossings):
            kind = "overlap-crossing"
        else:
            kind = "other"
        kinds[kind] += 1
        print(f"    ({x:5.2f},{y:5.2f}) {a:5.1f} deg -> {kind}")
    print(f"  classification: {dict(kinds)}")
    return union


if __name__ == "__main__":
    for name in sys.argv[1:]:
        trace(name)
