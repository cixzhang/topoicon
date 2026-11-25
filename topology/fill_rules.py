#!/usr/bin/env python3
"""Phase 1: test Cindy's four outline -> filled conversion patterns
against the real Lucide data (TOPOLOGY.md §14).

Patterns (Cindy, 2026-11-23):
  P1  Islands become holes — an island surface inside a hole in the
      outline form becomes a hole in the filled form.
  P2  A surface with two holes needs a cut out between what used to
      be a bridge — the ink bridge between the two holes inverts to
      a gap separating two filled regions.
  P3  Single-hole surfaces could lose their hole — donut -> disc.
  P4  Some surfaces with two holes might only fill one hole — the
      conversion is per-hole, not per-surface.

Method: decompose the filled set (lucide-extended, -filled.svg) with
the same pipeline as Phase 1 (convert -> union -> decompose), then
compare outline vs filled structures for the shared icons with
GEOMETRIC matching (pathops intersection areas), not just counts.
Counts alone mislead: e.g. target keeps holes structurally, but the
filled holes are thin grooves, not the original voids.

Outputs:
  topology/fill-rules-data.json — per-icon records + aggregates
Usage:
  .venv/bin/python topology/fill_rules.py [--workers N] [--names ...]
"""
import argparse
import json
import math
import os
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pathops

from build_font import union_paths
from convert import convert_svg
from topology import decompose, flatten_contour, point_to_poly_distance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
OUT_PATH = os.path.join(ROOT, "topology", "fill-rules-data.json")
FLATTEN_U = 0.05


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def contour_path(contour):
    """A standalone pathops Path holding one contour."""
    p = pathops.Path()
    p.addPath(contour)
    return p


def path_area(p):
    if p is None:
        return 0.0
    try:
        return abs(p.area)
    except Exception:
        return 0.0


def inter_area(a, b):
    """Intersection area of two pathops paths (0.0 on failure)."""
    if a is None or b is None:
        return 0.0
    try:
        r = pathops.op(a, b, pathops.PathOp.INTERSECTION)
    except Exception:
        return 0.0
    return path_area(r)


def inter_path(a, b):
    """Intersection of two pathops paths as a path (None on failure)."""
    if a is None or b is None:
        return None
    try:
        return pathops.op(a, b, pathops.PathOp.INTERSECTION)
    except Exception:
        return None


def immediate_parent(outline, si):
    """The (surface_idx, hole_idx) of the hole directly containing
    surface si — the immediate parent in the nesting tree. (The
    stored parent_hole points at the OUTERMOST container: target's
    depth-4 center ring has parent_hole (0, 0), but its immediate
    parent is the depth-2 middle ring.)"""
    s = outline["surfaces"][si]
    if s["depth"] < 2:
        return None
    c = poly_centroid(s["outer_poly"])
    for pt in (s["outer_poly"][0], c):
        for sj, t in enumerate(outline["surfaces"]):
            if t["depth"] != s["depth"] - 2:
                continue
            for hj, h in enumerate(t["holes"]):
                if point_in_poly(pt, h["poly"]):
                    return (sj, hj)
    return None


def poly_centroid(poly):
    """Area-weighted centroid (shoelace). Falls back to vertex mean."""
    a2 = 0.0
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        a2 += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(a2) < 1e-9:
        return (sum(p[0] for p in poly) / n,
                sum(p[1] for p in poly) / n)
    return (cx / (3 * a2), cy / (3 * a2))


def point_in_poly(pt, poly):
    """Ray-casting point-in-polygon (boundary counts as inside)."""
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (
                x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def point_in_surface(pt, surf):
    """Inside the surface's ink: inside outer, outside every hole."""
    if not point_in_poly(pt, surf["outer_poly"]):
        return False
    return not any(point_in_poly(pt, h["poly"])
                   for h in surf["holes"])


def point_in_form(pt, form):
    """Inside any surface's ink of a decomposed form."""
    return any(point_in_surface(pt, s) for s in form["surfaces"])


# ---------------------------------------------------------------------------
# Decomposition with geometry
# ---------------------------------------------------------------------------

def decompose_form(svg_text):
    """Convert + union + decompose one icon form, keeping geometry.

    Returns a dict: {ok, failure, union (pathops Path),
    surfaces: [{outer_poly, holes: [{poly, area, bbox, centroid,
    inradius, eff_radius, roundness}], area, bbox, centroid, depth,
    dot_like, outer_path, hole_paths, ink_path}], holes: flat list of
    hole dicts with parent surface index}.
    """
    form = {"ok": False, "failure": None, "surfaces": [], "holes": []}
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        form["failure"] = f"conversion failed: {e}"
        return form
    paths = conv["paths"]
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        form["failure"] = "conversion produced empty outlines"
        return form
    try:
        union, _dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        form["failure"] = f"union failed: {e}"
        return form
    if union is None or union.bounds is None or union.area == 0:
        form["failure"] = "union produced empty outlines"
        return form
    surfaces, problems = decompose(union)
    if problems:
        form["failure"] = "decomposition failed: " + "; ".join(problems)
        return form
    contours = list(union.contours)
    form["union"] = union
    form["area_union"] = round(abs(union.area), 3)
    for si, s in enumerate(surfaces):
        outer_poly = flatten_contour(contours[s["outer"]], FLATTEN_U)
        holes = []
        for hi, hidx in enumerate(s["holes"]):
            hc = contours[hidx]
            hpoly = flatten_contour(hc, FLATTEN_U)
            harea = abs(hc.area)
            hb = hc.bounds
            hcent = poly_centroid(hpoly)
            holes.append({
                "poly": hpoly,
                "path": contour_path(hc),
                "area": round(harea, 3),
                "bbox": [round(v, 3) for v in hb],
                "centroid": [round(v, 3) for v in hcent],
                "inradius": round(
                    point_to_poly_distance(hcent, hpoly), 3),
                "eff_radius": round(math.sqrt(harea / math.pi), 3),
                "roundness": round(
                    harea / max((hb[2] - hb[0]) * (hb[3] - hb[1]),
                                1e-9), 3),
                "parent_surface": si,
                "hole_index": hi,
            })
            form["holes"].append(holes[-1])
        # Ink path: outer + hole contours in one path (nonzero winding).
        ink = pathops.Path()
        ink.addPath(contours[s["outer"]])
        for hidx in s["holes"]:
            ink.addPath(contours[hidx])
        b = s["bbox"]
        form["surfaces"].append({
            "outer_poly": outer_poly,
            "outer_path": contour_path(contours[s["outer"]]),
            "ink_path": ink,
            "holes": holes,
            "area": round(s["area"], 3),
            "bbox": [round(v, 3) for v in b],
            "centroid": [round(v, 3) for v in
                         poly_centroid(outer_poly)],
            "depth": s["depth"],
            "dot_like": s["area"] <= 3.5 and not s["holes"] and
                        max(b[2] - b[0], b[3] - b[1]) <= 2.6,
        })
    # Map each island surface to its parent hole (centroid inside).
    for si, s in enumerate(form["surfaces"]):
        s["parent_hole"] = None
        if s["depth"] >= 2:
            c = tuple(s["centroid"])
            for h in form["holes"]:
                if point_in_poly(c, h["poly"]):
                    s["parent_hole"] = (
                        h["parent_surface"], h["hole_index"])
                    break
    for h in form["holes"]:
        h["has_island"] = any(
            s.get("parent_hole") == (h["parent_surface"],
                                     h["hole_index"])
            for s in form["surfaces"])
        h["island_area"] = round(sum(
            s["area"] for s in form["surfaces"]
            if s.get("parent_hole") == (h["parent_surface"],
                                        h["hole_index"])), 3)
    form["ok"] = True
    return form


def _surf_summary(s):
    return {"holes": len(s["holes"]), "area": s["area"],
            "bbox": s["bbox"], "depth": s["depth"],
            "dot_like": s["dot_like"]}


def _hole_summary(h):
    return {"area": h["area"], "bbox": h["bbox"],
            "centroid": h["centroid"], "inradius": h["inradius"],
            "eff_radius": h["eff_radius"], "roundness": h["roundness"],
            "has_island": h["has_island"],
            "island_area": h["island_area"]}


# ---------------------------------------------------------------------------
# Pattern tests (geometric)
# ---------------------------------------------------------------------------

def test_islands(outline, filled, fates):
    """P1: each outline island -> HOLE / INK / STAYED / VANISHED /
    VOID / MIXED in the filled form.

    The parent hole's fate disambiguates: an island region inside a
    SURVIVING parent hole VANISHED (the artist dropped it); inside
    a FILLED parent hole it BECAME a hole (pattern 1) or was
    absorbed as ink. An island still sitting in a surviving parent
    hole as ink STAYED an island.
    """
    results = []
    for si, s in enumerate(outline["surfaces"]):
        if s["depth"] < 2:
            continue
        island_path = s["outer_path"]
        iarea = path_area(island_path)
        if iarea <= 0:
            continue
        hole_ov = 0.0
        for h in filled["holes"]:
            hole_ov = max(hole_ov,
                          inter_area(island_path, h["path"]) / iarea)
        ink_ov = inter_area(island_path, filled["union"]) / iarea
        parent = immediate_parent(outline, si)
        parent_fate = fates.get(parent) if parent else None
        parent_survived = bool(
            parent_fate and parent_fate["verdict"] == "KEPT")
        # The island's own holes (if any): filled -> solid dot?
        own = []
        for hi, h in enumerate(s["holes"]):
            f = fates.get((si, hi), {})
            own.append({"hole_area": h["area"],
                        "hole_survival": f.get("survival"),
                        "ink_overlap": f.get("ink_overlap"),
                        "verdict": f.get("verdict")})
        own_filled = any(o["verdict"] == "FILLED" for o in own)
        own_kept = any(o["verdict"] == "KEPT" for o in own)
        if hole_ov >= 0.5 and own and own_filled and not own_kept:
            # Band -> void AND own holes -> ink: the island INVERTED
            # (target's rings, eye's pupil: band becomes the cutout,
            # the hole becomes the solid dot inside it).
            verdict = "INVERTED"
        elif hole_ov >= 0.5 and own_filled and own_kept:
            verdict = "PARTIAL"
        elif hole_ov >= 0.5 and parent_survived:
            verdict = "VANISHED"
        elif hole_ov >= 0.5:
            # Band -> void and own holes stayed void (merged into
            # the same hole — circle-play's triangle): the island
            # became one hole.
            verdict = "HOLE"
        elif ink_ov >= 0.5 and parent_survived:
            verdict = "STAYED"
        elif ink_ov >= 0.5:
            verdict = "INK"
        elif ink_ov <= 0.2 and hole_ov <= 0.2:
            verdict = "VOID"
        else:
            verdict = "MIXED"
        results.append({
            "surface": si, "area": round(iarea, 3),
            "bbox": s["bbox"], "depth": s["depth"],
            "parent_hole": list(parent) if parent else None,
            "parent_hole_verdict": parent_fate["verdict"]
            if parent_fate else None,
            "hole_overlap": round(hole_ov, 3),
            "ink_overlap": round(ink_ov, 3),
            "verdict": verdict, "own_holes": own,
        })
    return results


def _filled_surfaces_overlapping(region_path, filled, min_frac=0.3):
    """Filled surfaces mostly inside a region: returns their indices
    plus each one's overlap fraction of its own area."""
    out = []
    for fi, fs in enumerate(filled["surfaces"]):
        ov = inter_area(fs["ink_path"], region_path)
        frac = ov / max(fs["area"], 1e-9)
        if frac >= min_frac:
            out.append((fi, round(frac, 3)))
    return out


def converted_form(outline_surface, filled):
    """The filled surface overlapping the outline surface's outer
    region most (by ink area). Returns (index, overlap fraction of
    the outer region), or (None, frac) when no filled surface
    overlaps at least 0.2 of the outer region.

    Ink overlap (not outer overlap): outer overlap lets an ANCESTOR
    win by containment (target's middle ring: the outer disc's
    outer region contains the middle ring's entirely). Ink overlap
    picks the filled surface that IS this outline surface. Its one
    failure — islands that became holes have ~zero ink overlap with
    their converted form — is handled by hole_fates' parent
    fallback, not here.

    Hole fates are measured against the converted form's holes ONLY:
    measuring against every filled hole lets an ANCESTOR's big hole
    masquerade as a surviving hole (target's rings: the outer
    disc's hole contains the middle ring's hole region entirely,
    but the middle ring's hole actually filled — it became the
    middle disc).
    """
    outer = outline_surface["outer_path"]
    oarea = path_area(outer)
    best, best_ov = None, 0.0
    for fi, fs in enumerate(filled["surfaces"]):
        ov = inter_area(fs["ink_path"], outer)
        if ov > best_ov:
            best, best_ov = fi, ov
    frac = best_ov / max(oarea, 1e-9)
    return (best, round(frac, 3)) if frac >= 0.2 else (None,
                                                       round(frac, 3))


def hole_fates(outline, filled):
    """Fate of every outline hole in the filled form.

    Survival is measured against the converted form's holes only
    (see converted_form). Returns (fates, conv) where fates maps
    (surface_idx, hole_idx) -> {survival, structural, ink_overlap,
    verdict, converted_form, converted_overlap} and conv maps
    surface_idx -> (converted_form_idx, overlap_frac).
    """
    conv = {}
    # Depth order: parents before islands, so the parent fallback
    # can reuse the parent's converted form.
    order = sorted(range(len(outline["surfaces"])),
                   key=lambda si: outline["surfaces"][si]["depth"])
    for si in order:
        s = outline["surfaces"][si]
        ci, cfrac = converted_form(s, filled)
        if ci is None:
            parent = immediate_parent(outline, si)
            if parent is not None:
                pci, pcfrac = conv.get(parent[0], (None, 0.0))
                if pci is not None:
                    # The island became a hole in the parent's
                    # converted form (circle-play's triangle): the
                    # island's region is void there, so ink overlap
                    # found nothing. Inherit the parent's form so
                    # the island's own holes get a real fate instead
                    # of VOID.
                    ci, cfrac = pci, pcfrac
        conv[si] = (ci, cfrac)
    fates = {}
    for si, s in enumerate(outline["surfaces"]):
        ci, cfrac = conv[si]
        for hi, h in enumerate(s["holes"]):
            survival = 0.0
            raw_survival = 0.0
            structural = False
            if ci is not None:
                for fh in filled["surfaces"][ci]["holes"]:
                    ov_path = inter_path(h["path"], fh["path"])
                    ov_area = path_area(ov_path)
                    ov = ov_area / max(h["area"], 1e-9)
                    raw_survival = max(raw_survival, ov)
                    # Shadow correction: nested filled surfaces sit
                    # inside the converted form's holes (target's
                    # center disc inside the middle disc's hole;
                    # search's lens disc inside the frame's hole).
                    # Only the VOID part of the overlap counts as
                    # survival — the nested ink is the hole filling.
                    shadow = (inter_area(ov_path, filled["union"])
                              if ov_path is not None else 0.0)
                    void_area = ov_area - shadow
                    survival = max(
                        survival, void_area / max(h["area"], 1e-9))
                    if void_area >= 1.0:
                        structural = True
            ink_ov = inter_area(h["path"], filled["union"]) / max(
                h["area"], 1e-9)
            if survival >= 0.5:
                verdict = "KEPT"
            elif ink_ov >= 0.5:
                verdict = "FILLED"
            elif ink_ov <= 0.2 and not structural:
                verdict = "VOID"
            else:
                verdict = "PARTIAL"
            fates[(si, hi)] = {
                "survival": round(survival, 3),
                "raw_survival": round(raw_survival, 3),
                "structural": structural,
                "ink_overlap": round(ink_ov, 3),
                "verdict": verdict,
                "converted_form": ci,
                "converted_overlap": cfrac,
            }
    return fates, conv


def classify_filled_holes(outline, filled):
    """Classify every filled hole by what it overlaps in the outline
    form: KEPT (an outline hole), ISLAND (an outline island's outer
    region — pattern 1), SLOT (outline ink — a bridge cut), OTHER
    (none of the above — redraw). Returns a list aligned with
    filled['holes'] of {cls, best_overlap}."""
    classes = []
    for fh in filled["holes"]:
        farea = max(fh["area"], 1e-9)
        best = {"KEPT": 0.0, "ISLAND": 0.0, "SLOT": 0.0}
        for h in outline["holes"]:
            best["KEPT"] = max(
                best["KEPT"], inter_area(fh["path"], h["path"]) / farea)
        for s in outline["surfaces"]:
            if s["depth"] >= 2:
                best["ISLAND"] = max(
                    best["ISLAND"],
                    inter_area(fh["path"], s["outer_path"]) / farea)
            best["SLOT"] = max(
                best["SLOT"],
                inter_area(fh["path"], s["ink_path"]) / farea)
        cls = max(best, key=best.get)
        if best[cls] < 0.3:
            cls = "OTHER"
        classes.append({"cls": cls,
                        "best_overlap": round(best[cls], 3)
                        if cls != "OTHER" else 0.0})
    return classes


def _closest_pair_mid(poly_a, poly_b):
    """Midpoint of the min-distance vertex pair between two polygons,
    plus the distance and the endpoints. Vertex-level precision is
    enough for the bridge/gap proximity test."""
    best_d = float("inf")
    best_pair = (poly_a[0], poly_b[0])
    for p in poly_a:
        d = point_to_poly_distance(p, poly_b)
        if d < best_d:
            q = min(poly_b, key=lambda v: (v[0] - p[0]) ** 2 +
                    (v[1] - p[1]) ** 2)
            best_d = d
            best_pair = (p, q)
    (x1, y1), (x2, y2) = best_pair
    return ((x1 + x2) / 2, (y1 + y2) / 2), best_d, best_pair


def _hole_survival(hole, filled):
    """Legacy helper (kept for the multi-hole test's fallback):
    max overlap of an outline hole with any filled hole."""
    best = 0.0
    for fh in filled["holes"]:
        best = max(best, inter_area(hole["path"], fh["path"]) / max(
            hole["area"], 1e-9))
    return best


def test_one_hole_surfaces(outline, filled, fates):
    """P3: each outline 1-hole surface — does the hole fill?
    Uses the converted-form hole fates (see hole_fates)."""
    results = []
    for si, s in enumerate(outline["surfaces"]):
        if len(s["holes"]) != 1:
            continue
        h = s["holes"][0]
        f = fates[(si, 0)]
        results.append({
            "surface": si, "area": s["area"], "depth": s["depth"],
            "hole": _hole_summary(h),
            "hole_ratio": round(h["area"] / max(
                path_area(s["outer_path"]), 1e-9), 3),
            "survival": f["survival"],
            "raw_survival": f["raw_survival"],
            "structural_survival": f["structural"],
            "ink_overlap": f["ink_overlap"],
            "converted_form": f["converted_form"],
            "converted_overlap": f["converted_overlap"],
            "verdict": f["verdict"],
        })
    return results


def test_two_hole_surfaces(outline, filled, fates, hole_classes):
    """P2 + P4: each outline 2-hole surface — cut, fill one, fill
    both, keep both, or other?

    CUT test (pattern 2): the filled form has >= 2 surfaces
    overlapping this surface's outer region, AND the gap between
    the two largest lies on the bridge — the midpoint of the
    min-distance segment between the two filled surfaces is within
    2.5u of the midpoint of the min-distance segment between the
    two outline holes. The bridge midpoint (not the hole-centroid
    midpoint, which falls inside the big hole for home) is the
    right anchor: it is the ink band separating the holes.
    """
    results = []
    for si, s in enumerate(outline["surfaces"]):
        if len(s["holes"]) != 2:
            continue
        h1, h2 = s["holes"]
        per_hole = []
        for hi, h in enumerate((h1, h2)):
            f = fates[(si, hi)]
            per_hole.append({
                "hole": _hole_summary(h),
                "survival": f["survival"],
                "raw_survival": f["raw_survival"],
                "structural_survival": f["structural"],
                "ink_overlap": f["ink_overlap"],
                "verdict": f["verdict"],
            })
        overlapping = _filled_surfaces_overlapping(s["outer_path"],
                                                   filled)
        bridge_mid, bridge_w, bridge_pair = _closest_pair_mid(
            h1["poly"], h2["poly"])
        gap_mid = gap_w = gap_pair = None
        if len(overlapping) >= 2:
            # The two largest overlapping filled surfaces.
            ov_sorted = sorted(
                overlapping,
                key=lambda t: filled["surfaces"][t[0]]["area"],
                reverse=True)
            a = filled["surfaces"][ov_sorted[0][0]]
            b = filled["surfaces"][ov_sorted[1][0]]
            gap_mid, gap_w, gap_pair = _closest_pair_mid(
                a["outer_poly"], b["outer_poly"])
        # The gap lies on the bridge when some point of the gap
        # segment sits in the outline surface's ink AND within 3u
        # of both hole polygons. Sampling the segment (not just its
        # midpoint): for a wide gap the midpoint can land in void
        # (brain's hemispheres, columns) even though the gap
        # crosses the bridge. (The midpoint-to-midpoint test fails
        # for home: the bridge wraps the door on three sides, so
        # the closest-pair bridge midpoint lands on a side edge,
        # not under the gap.)
        gap_on_bridge = False
        gap_d1 = gap_d2 = None
        if gap_mid is not None:
            (x1, y1), (x2, y2) = gap_pair
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                pt = (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
                d1 = point_to_poly_distance(pt, h1["poly"])
                d2 = point_to_poly_distance(pt, h2["poly"])
                if (point_in_surface(pt, s) and d1 <= 3.0
                        and d2 <= 3.0):
                    gap_on_bridge = True
                    gap_d1, gap_d2 = d1, d2
                    break
            if gap_d1 is None:
                gap_d1 = point_to_poly_distance(gap_mid, h1["poly"])
                gap_d2 = point_to_poly_distance(gap_mid, h2["poly"])
        # Bridge severed test (the primary CUT test): sample the
        # bridge segment (closest pair between the hole polygons);
        # the bridge is cut if some sample is outline ink that is
        # void in the filled form. The gap-proximity test fails
        # when the closest gap pair lands at an arbitrary point
        # along a uniform channel (brain's hemispheres: the closest
        # pair is at the top edge, outside the ink band) — but the
        # bridge segment itself is where the cut must pass.
        bridge_cut = False
        (bx1, by1), (bx2, by2) = bridge_pair
        for t in (0.2, 0.4, 0.5, 0.6, 0.8):
            pt = (bx1 + t * (bx2 - bx1), by1 + t * (by2 - by1))
            if point_in_surface(pt, s) and not point_in_form(pt,
                                                             filled):
                bridge_cut = True
                break
        n_lost = sum(1 for p in per_hole if p["verdict"] == "FILLED")
        n_kept = sum(1 for p in per_hole if p["verdict"] == "KEPT")
        if len(overlapping) >= 2 and bridge_cut and n_kept == 0:
            outcome = "CUT"
        elif len(overlapping) >= 2 and bridge_cut:
            outcome = "CUT_KEEP"
        elif len(overlapping) >= 2:
            outcome = "SPLIT_OTHER"
        elif n_lost == 1 and n_kept == 1:
            outcome = "FILL_ONE"
        elif n_lost == 2:
            outcome = "FILL_BOTH"
        elif n_kept == 2:
            outcome = "KEEP_BOTH"
        else:
            outcome = "OTHER"
        # New holes (slots) in the filled form over this region:
        # filled holes classified SLOT whose area overlaps the
        # surface's outer region.
        n_slots = 0
        for fh, hc in zip(filled["holes"], hole_classes):
            if hc["cls"] != "SLOT":
                continue
            ov = inter_area(fh["path"], s["outer_path"])
            if ov / max(fh["area"], 1e-9) >= 0.5:
                n_slots += 1
        results.append({
            "surface": si, "area": s["area"], "depth": s["depth"],
            "per_hole": per_hole,
            "n_filled_overlapping": len(overlapping),
            "overlapping": overlapping,
            "bridge_mid": [round(v, 2) for v in bridge_mid],
            "bridge_width": round(bridge_w, 3),
            "gap_mid": ([round(v, 2) for v in gap_mid]
                        if gap_mid else None),
            "gap_width": round(gap_w, 3) if gap_w is not None else None,
            "gap_on_bridge": gap_on_bridge,
            "bridge_cut": bridge_cut,
            "gap_dist_hole1": (round(gap_d1, 3)
                               if gap_d1 is not None else None),
            "gap_dist_hole2": (round(gap_d2, 3)
                               if gap_d2 is not None else None),
            "n_slots": n_slots,
            "outcome": outcome,
        })
    return results


def test_multi_hole_surfaces(outline, filled, fates, hole_classes):
    """Generalization: outline surfaces with >= 3 holes — how many
    holes fill, does the surface split, and is it a split (ink-side)
    or an inversion (hole-side)? Also records the hole-area
    coefficient of variation (uniform holes vs varied holes — the
    hypothesis for why grid-3x3 inverts but film does not)."""
    results = []
    for si, s in enumerate(outline["surfaces"]):
        if len(s["holes"]) < 3:
            continue
        n_lost = n_kept = 0
        for hi in range(len(s["holes"])):
            v = fates[(si, hi)]["verdict"]
            if v == "FILLED":
                n_lost += 1
            elif v == "KEPT":
                n_kept += 1
        overlapping = _filled_surfaces_overlapping(s["outer_path"],
                                                   filled)
        # Split vs inversion: do the overlapping filled surfaces sit
        # on the outline ink or on the outline holes?
        ink_side = hole_side = 0.0
        for fi, _frac in overlapping:
            fs = filled["surfaces"][fi]
            ink_side += inter_area(fs["ink_path"], s["ink_path"])
            for h in s["holes"]:
                hole_side += inter_area(fs["ink_path"], h["path"])
        if len(overlapping) >= 2:
            mode = ("INVERSION" if hole_side > ink_side else "SPLIT")
        elif len(overlapping) == 1:
            mode = "SINGLE"
        else:
            mode = "NONE"
        areas = [h["area"] for h in s["holes"]]
        mean_a = sum(areas) / len(areas)
        var_a = sum((a - mean_a) ** 2 for a in areas) / len(areas)
        cv = math.sqrt(var_a) / mean_a if mean_a else 0.0
        n_slots = 0
        for fh, hc in zip(filled["holes"], hole_classes):
            if hc["cls"] != "SLOT":
                continue
            ov = inter_area(fh["path"], s["outer_path"])
            if ov / max(fh["area"], 1e-9) >= 0.5:
                n_slots += 1
        results.append({
            "surface": si, "area": s["area"], "n_holes": len(s["holes"]),
            "n_lost": n_lost, "n_kept": n_kept,
            "n_filled_overlapping": len(overlapping),
            "mode": mode,
            "ink_side_area": round(ink_side, 2),
            "hole_side_area": round(hole_side, 2),
            "hole_area_cv": round(cv, 3),
            "hole_area_min": round(min(areas), 2),
            "hole_area_max": round(max(areas), 2),
            "n_slots": n_slots,
        })
    return results


# ---------------------------------------------------------------------------
# Per-icon driver
# ---------------------------------------------------------------------------

def analyze_pair(job):
    name, o_path, f_path = job
    rec = {"name": name, "ok": False, "failure": None}
    try:
        o_svg = open(o_path).read()
        f_svg = open(f_path).read()
    except OSError as e:
        rec["failure"] = f"cannot read SVG: {e}"
        return rec
    outline = decompose_form(o_svg)
    if not outline["ok"]:
        rec["failure"] = "outline: " + outline["failure"]
        return rec
    filled = decompose_form(f_svg)
    if not filled["ok"]:
        rec["failure"] = "filled: " + filled["failure"]
        return rec
    rec["ok"] = True
    rec["outline"] = {
        "surface_count": len(outline["surfaces"]),
        "total_holes": len(outline["holes"]),
        "area_union": outline["area_union"],
        "surfaces": [_surf_summary(s) for s in outline["surfaces"]],
    }
    rec["filled"] = {
        "surface_count": len(filled["surfaces"]),
        "total_holes": len(filled["holes"]),
        "area_union": filled["area_union"],
        "surfaces": [_surf_summary(s) for s in filled["surfaces"]],
    }
    fates, _conv = hole_fates(outline, filled)
    hole_classes = classify_filled_holes(outline, filled)
    rec["filled_hole_classes"] = dict(
        Counter(hc["cls"] for hc in hole_classes))
    rec["islands"] = test_islands(outline, filled, fates)
    rec["one_hole"] = test_one_hole_surfaces(outline, filled, fates)
    rec["two_hole"] = test_two_hole_surfaces(outline, filled, fates,
                                             hole_classes)
    rec["multi_hole"] = test_multi_hole_surfaces(outline, filled,
                                                 fates, hole_classes)
    return rec


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

def aggregate(records):
    agg = {}
    ok = [r for r in records.values() if r.get("ok")]
    agg["icons"] = len(records)
    agg["ok"] = len(ok)
    agg["failed"] = {n: r["failure"] for n, r in records.items()
                     if not r.get("ok")}
    # P1
    isl = [i for r in ok for i in r["islands"]]
    agg["p1_islands_total"] = len(isl)
    agg["p1_verdicts"] = dict(Counter(i["verdict"] for i in isl))
    agg["p1_icons_with_islands"] = sum(
        1 for r in ok if r["islands"])
    own = [o for i in isl for o in i["own_holes"]]
    agg["p1_island_own_holes"] = len(own)
    agg["p1_island_own_hole_verdicts"] = dict(
        Counter(o["verdict"] for o in own))
    # P3
    one = [o for r in ok for o in r["one_hole"]]
    agg["p3_one_hole_total"] = len(one)
    agg["p3_verdicts"] = dict(Counter(o["verdict"] for o in one))
    agg["p3_structural_survival"] = sum(
        1 for o in one if o["structural_survival"])
    # Survival distribution (0.1 bins).
    bins = Counter()
    for o in one:
        bins[round(min(o["survival"], 0.99) // 0.1) / 10] += 1
    agg["p3_survival_hist"] = {str(k): v for k, v in sorted(bins.items())}
    # P3 by island presence.
    for key in ("with_island", "without_island"):
        sub = [o for o in one
               if o["hole"]["has_island"] == (key == "with_island")]
        agg[f"p3_{key}"] = {"n": len(sub), "verdicts": dict(
            Counter(o["verdict"] for o in sub))}
    # P2 + P4
    two = [t for r in ok for t in r["two_hole"]]
    agg["p2_two_hole_total"] = len(two)
    agg["p2_outcomes"] = dict(Counter(t["outcome"] for t in two))
    agg["p2_icons_with_two_hole"] = sum(1 for r in ok if r["two_hole"])
    # P4 paired analysis: in FILL_ONE cases, which hole filled?
    fill_one = [t for t in two if t["outcome"] == "FILL_ONE"]
    agg["p4_fill_one_total"] = len(fill_one)
    feats = defaultdict(lambda: {"lost_smaller": 0, "lost_larger": 0,
                                 "tie": 0})
    for t in fill_one:
        lost = kept = None
        for p in t["per_hole"]:
            if p["verdict"] == "FILLED":
                lost = p
            elif p["verdict"] == "KEPT":
                kept = p
        if lost is None or kept is None:
            continue
        lh, kh = lost["hole"], kept["hole"]
        for fname, lv, kv in (
                ("area", lh["area"], kh["area"]),
                ("inradius", lh["inradius"], kh["inradius"]),
                ("eff_radius", lh["eff_radius"], kh["eff_radius"]),
                ("roundness", lh["roundness"], kh["roundness"]),
                ("centroid_y", lh["centroid"][1], kh["centroid"][1]),
                ("centroid_x", lh["centroid"][0], kh["centroid"][0]),
                ("bbox_w", lh["bbox"][2] - lh["bbox"][0],
                 kh["bbox"][2] - kh["bbox"][0]),
                ("bbox_h", lh["bbox"][3] - lh["bbox"][1],
                 kh["bbox"][3] - kh["bbox"][1])):
            if abs(lv - kv) < 1e-9:
                feats[fname]["tie"] += 1
            elif lv < kv:
                feats[fname]["lost_smaller"] += 1
            else:
                feats[fname]["lost_larger"] += 1
        # Island presence: does the lost or kept hole hold an island?
        if lh["has_island"] and not kh["has_island"]:
            feats["has_island"]["lost_smaller"] += 0  # placeholder
            feats["has_island"]["lost_has_island"] = feats[
                "has_island"].get("lost_has_island", 0) + 1
        elif kh["has_island"] and not lh["has_island"]:
            feats["has_island"]["kept_has_island"] = feats[
                "has_island"].get("kept_has_island", 0) + 1
        elif lh["has_island"] and kh["has_island"]:
            feats["has_island"]["both"] = feats["has_island"].get(
                "both", 0) + 1
        else:
            feats["has_island"]["neither"] = feats["has_island"].get(
                "neither", 0) + 1
    agg["p4_paired_features"] = dict(feats)
    # Multi-hole generalization.
    multi = [m for r in ok for m in r["multi_hole"]]
    agg["multi_total"] = len(multi)
    agg["multi_modes"] = dict(Counter(m["mode"] for m in multi))
    agg["multi_holes_lost_dist"] = {
        f"{nh}h/{nl}lost": c for (nh, nl), c in Counter(
            (m["n_holes"], m["n_lost"]) for m in multi).items()}
    # Hole-area CV by mode (uniform vs varied holes hypothesis).
    for mode in ("INVERSION", "SPLIT", "SINGLE", "NONE"):
        sub = [m["hole_area_cv"] for m in multi if m["mode"] == mode]
        if sub:
            agg[f"multi_cv_{mode}"] = {
                "n": len(sub),
                "median": round(sorted(sub)[len(sub) // 2], 3),
                "mean": round(sum(sub) / len(sub), 3)}
    # Filled-hole classes (corpus totals).
    cls_tot = Counter()
    for r in ok:
        cls_tot.update(r.get("filled_hole_classes", {}))
    agg["filled_hole_classes"] = dict(cls_tot)
    # CUT geometry: gap widths and bridge widths.
    cuts = [t for t in two if t["outcome"] == "CUT"]
    gaps = sorted(t["gap_width"] for t in cuts
                  if t["gap_width"] is not None)
    if gaps:
        agg["cut_gap_width"] = {
            "n": len(gaps), "min": gaps[0], "median": gaps[len(gaps) // 2],
            "max": gaps[-1],
            "mean": round(sum(gaps) / len(gaps), 3)}
    bridges = sorted(t["bridge_width"] for t in two)
    if bridges:
        agg["two_hole_bridge_width"] = {
            "n": len(bridges), "min": bridges[0],
            "median": bridges[len(bridges) // 2], "max": bridges[-1]}
    agg["two_hole_with_slots"] = sum(
        1 for t in two if t["n_slots"] > 0)
    agg["multi_with_slots"] = sum(
        1 for m in multi if m["n_slots"] > 0)
    # P3 by depth (top-level vs island surfaces).
    for key, depth_pred in (("top_level", lambda d: d == 0),
                            ("island", lambda d: d >= 2)):
        sub = [o for o in one if depth_pred(o["depth"])]
        agg[f"p3_{key}"] = {"n": len(sub), "verdicts": dict(
            Counter(o["verdict"] for o in sub))}
    # P3 hole-size split: lost vs kept hole areas.
    lost_areas = sorted(o["hole"]["area"] for o in one
                        if o["verdict"] == "FILLED")
    kept_areas = sorted(o["hole"]["area"] for o in one
                        if o["verdict"] == "KEPT")
    for label, arr in (("lost", lost_areas), ("kept", kept_areas)):
        if arr:
            agg[f"p3_hole_area_{label}"] = {
                "n": len(arr), "min": arr[0],
                "median": arr[len(arr) // 2], "max": arr[-1],
                "mean": round(sum(arr) / len(arr), 2)}
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", nargs="*", default=None)
    ap.add_argument("--out", default=OUT_PATH)
    args = ap.parse_args()
    filled_names = sorted(
        f[:-len("-filled.svg")] for f in os.listdir(EXTENDED_DIR)
        if f.endswith("-filled.svg"))
    outline_names = set(
        f[:-4] for f in os.listdir(OUTLINE_DIR) if f.endswith(".svg"))
    shared = sorted(n for n in filled_names if n in outline_names)
    print(f"filled variants: {len(filled_names)}; "
          f"shared with outline set: {len(shared)}; "
          f"filled-only: {len(filled_names) - len(shared)}")
    if args.names:
        shared = [n for n in shared if n in set(args.names)]
    jobs = [(n, os.path.join(OUTLINE_DIR, n + ".svg"),
             os.path.join(EXTENDED_DIR, n + "-filled.svg"))
            for n in shared]
    print(f"analyzing {len(jobs)} pairs with {args.workers} workers ...")
    records = {}
    with Pool(args.workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(
                analyze_pair, jobs, chunksize=4)):
            records[rec["name"]] = rec
            if (i + 1) % 300 == 0:
                print(f"  ... {i + 1}/{len(jobs)}")
    agg = aggregate(records)
    data = {"aggregate": agg,
            "records": {n: records[n] for n in sorted(records)}}
    with open(args.out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {args.out}")
    print(json.dumps(agg, indent=1, sort_keys=True,
                     default=str)[:6000])


if __name__ == "__main__":
    main()
