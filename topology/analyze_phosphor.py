#!/usr/bin/env python3
"""Cross-set validation: Phosphor Icons vs the duotone and fill rules
derived from lucide-extended (a community fork, not a Lucide master).

Phosphor is a designed master: MIT licensed, 1,512 icons, six designed
weights per icon (thin, light, regular, bold, fill, duotone); duotone
is a first-class weight (fill layer at 20% opacity + outline at 100%).
Source: node_modules/@phosphor-icons/core/assets/{regular,duotone,fill}.

Two adaptations to the existing pipeline:
  1. Phosphor draws on a 256x256 grid, not 24x24 — coordinates are
     normalized to the 24-unit working space (scale 24/256) after
     conversion, before any comparison with Lucide numbers.
  2. Phosphor does NOT use SVG strokes — every weight is separately
     drawn filled outlines, so the stroke-expansion step is a no-op
     and the regular weight is the outline analog (its ink is already
     rings-as-filled-shapes).

Phases (all reuse the Lucide pipeline's functions where the logic is
identical; only the SVG ingestion and the duotone split differ):
  A. topology  — decompose the regular weight (mirror of
                 src/topology.py analyze_icon + summarize).
  B. duotone   — map the wash against the regular form's holes/
                 surfaces (port of topology/analyze_duotone.py).
  C. fill      — test Cindy's four fill patterns against Phosphor's
                 designed fill weight (port of topology/fill_rules.py;
                 the pattern tests and aggregate() are reused as-is).

Outputs (all under topology/, separate files — TOPOLOGY.md,
DUOTONE.md, and the Lucide data files are NOT touched):
  phosphor-topology.json, phosphor-duotone-mapping.json,
  phosphor-fill-rules-data.json

Usage:
  .venv/bin/python topology/analyze_phosphor.py [--phase all|topology|duotone|fill]
      [--workers N] [--names ...]
"""
import argparse
import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from build_font import union_paths
from convert import DRAWABLES, _effective, _root_attrs, convert_svg
from themeability import analyze_raw_svg
from topology import decompose, flatten_contour, point_to_poly_distance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHOSPHOR_DIR = os.path.join(
    ROOT, "node_modules", "@phosphor-icons", "core", "assets")
REGULAR_DIR = os.path.join(PHOSPHOR_DIR, "regular")
DUO_DIR = os.path.join(PHOSPHOR_DIR, "duotone")
FILL_DIR = os.path.join(PHOSPHOR_DIR, "fill")

SCALE = 24.0 / 256.0  # Phosphor grid -> 24-unit working space
FLATTEN_U = 0.05
XOR_FAIL_REL = 0.001
DOT_MAX_AREA = 3.5
DOT_MAX_DIM = 2.6


def scale_path(p):
    """Return a copy of pathops path p scaled into 24-unit space."""
    return p.transform(SCALE, 0, 0, SCALE, 0, 0)


def convert_scaled(svg_text):
    """convert_svg + normalize every path to the 24-unit space."""
    conv = convert_svg(svg_text)
    conv["paths"] = [scale_path(p) for p in conv["paths"]]
    return conv


def icon_names():
    """Names shared by all three weights (regular/duotone/fill)."""
    reg = set(f[:-4] for f in os.listdir(REGULAR_DIR)
              if f.endswith(".svg"))
    duo = set(f[:-len("-duotone.svg")] for f in os.listdir(DUO_DIR)
              if f.endswith("-duotone.svg"))
    fil = set(f[:-len("-fill.svg")] for f in os.listdir(FILL_DIR)
              if f.endswith("-fill.svg"))
    return sorted(reg & duo & fil), sorted(reg), sorted(duo), sorted(fil)


# ---------------------------------------------------------------------------
# Phase A: topology of the regular weight (mirror of topology.analyze_icon)
# ---------------------------------------------------------------------------

def _is_dot_like(surface):
    if surface["holes"]:
        return False
    b = surface["bbox"]
    max_dim = max(b[2] - b[0], b[3] - b[1])
    return surface["area"] <= DOT_MAX_AREA and max_dim <= DOT_MAX_DIM


def analyze_icon_scaled(name, svg_text):
    """Decompose one Phosphor regular SVG. Same record format as
    dist/topology.json (topology.analyze_icon), with the 256->24
    normalization applied at conversion."""
    from topology import surfaces_to_path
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
        conv = convert_scaled(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        rec["failure"] = f"conversion failed: {e}"
        return rec
    paths = conv["paths"]
    rec["warnings"].extend(conv.get("warnings", []))
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        rec["failure"] = "conversion produced empty outlines"
        return rec
    # NOTE: Phosphor packs multiple disjoint shapes into one path
    # element, sometimes with mixed winding directions (e.g.
    # approximate-equals: two bands whose signed areas cancel to
    # ~0). Raw Path.area sums signed contour areas, so the sum
    # undercounts the true ink. Simplify each path first (fix_winding
    # resolves the winding), then take the filled area. The union
    # itself is unaffected — union_paths simplifies too.
    rec["area_shapes_sum"] = round(sum(
        abs(pathops.simplify(p, fix_winding=True).area)
        if p.bounds is not None else 0.0 for p in paths), 3)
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


def _topology_job(job):
    name, path = job
    try:
        svg = open(path).read()
    except OSError as e:
        return {"name": name, "ok": False,
                "failure": f"cannot read SVG: {e}", "surfaces": []}
    try:
        return analyze_icon_scaled(name, svg)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "ok": False,
                "failure": f"analysis crashed: {e}", "surfaces": []}


def run_topology(names, workers):
    from topology import summarize
    jobs = [(n, os.path.join(REGULAR_DIR, n + ".svg")) for n in names]
    print(f"[topology] analyzing {len(jobs)} regular icons "
          f"with {workers} workers ...")
    records = {}
    with Pool(workers) as pool:
        for rec in pool.imap_unordered(_topology_job, jobs, chunksize=8):
            records[rec["name"]] = rec
    summary = summarize(records)
    data = {"summary": summary,
            "records": {n: records[n] for n in sorted(records)}}
    out = os.path.join(ROOT, "topology", "phosphor-topology.json")
    with open(out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {out}")
    print(f"ok: {summary['ok']}/{summary['total']} "
          f"failed: {summary['failed']}")
    print(f"surfaces: {summary['surfaces_total']} total; "
          f"single-surface icons: {summary['single_surface_icons']} "
          f"({summary['single_surface_1hole']} 1-hole, "
          f"{summary['single_surface_0hole']} 0-hole, "
          f"{summary['single_surface_multi_hole']} multi-hole)")
    print(f"holes per surface: {summary['holes_per_surface']}")
    if summary["failed"]:
        for n, reason in summary["failures"].items():
            print(f"  FAIL {n}: {reason}")
    return data


# ---------------------------------------------------------------------------
# Phase B: duotone (port of topology/analyze_duotone.py)
# ---------------------------------------------------------------------------

from analyze_duotone import (XOR_TOL, COVER_TOL, iou, parea, safe_op,
                             union_many, xor_frac)

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def split_duotone_phosphor(svg_text):
    """Split a Phosphor duotone SVG into wash and line elements.

    Phosphor has no strokes: wash = fill + opacity < 1 (the 20%
    layer); line = fill + opacity == 1 (the regular-weight paths).
    Returns (wash_els, line_els, wash_info, root_attrs).
    """
    root = ET.fromstring(svg_text)
    root_attrs = _root_attrs(svg_text)
    wash_els, line_els, wash_info = [], [], []
    for el in root.iter():
        t = el.tag.rsplit("}", 1)[-1]
        if t not in DRAWABLES:
            continue
        fill = _effective(el, root_attrs, "fill", "black")
        try:
            opacity = float(_effective(el, root_attrs, "opacity", "1"))
        except ValueError:
            opacity = 1.0
        has_fill = fill.strip().lower() != "none"
        if has_fill and opacity < 1:
            wash_els.append(el)
            wash_info.append({
                "type": t,
                "d": el.get("d") if t == "path" else None,
                "fill_rule": el.get("fill-rule"),
                "opacity": opacity,
            })
        elif has_fill:
            line_els.append(el)
    return wash_els, line_els, wash_info, root_attrs


def _sub_svg_phosphor(els, root_attrs):
    """Wrap elements in an SVG that keeps the source root attrs.

    Phosphor paths inherit fill="currentColor" from the root — the
    Lucide version's fill="none" root would drop them. viewBox stays
    0 0 256 256 (picosvg does not apply viewBox scaling); the 24-unit
    normalization happens on the pathops paths after conversion.
    """
    attrs = " ".join(
        f'{k}="{v}"' for k, v in root_attrs.items() if k != "class")
    inner = "".join(ET.tostring(e, encoding="unicode") for e in els)
    return f'<svg xmlns="{SVG_NS}" {attrs}>{inner}</svg>'


def region_from_els_scaled(els, root_attrs):
    """Convert a list of SVG elements to one unioned region path,
    normalized to the 24-unit working space."""
    if not els:
        return None
    conv = convert_scaled(_sub_svg_phosphor(els, root_attrs))
    paths = conv["paths"]
    if not paths:
        return None
    union, _ = union_paths(paths)
    return union


def _norm_d(d):
    if d is None:
        return None
    return " ".join(d.split())


def analyze_duotone_job(job):
    """Port of analyze_duotone.analyze_job for Phosphor. Same record
    format as duotone-mapping.json; same rules, classes, tolerances."""
    name, regular_path, duo_path = job
    rec = {"name": name, "ok": False, "failure": None}
    try:
        regular_svg = open(regular_path).read()
        duo_svg = open(duo_path).read()
    except OSError as e:
        rec["failure"] = f"cannot read SVG: {e}"
        return rec
    try:
        # --- Regular (outline-analog) geometry. ---
        conv = convert_scaled(regular_svg)
        ink, _ = union_paths(conv["paths"])
        if ink is None or parea(ink) == 0:
            rec["failure"] = "regular union empty"
            return rec
        surfaces, problems = decompose(ink)
        if problems:
            rec["failure"] = "decompose: " + "; ".join(problems)
            return rec
        contours = list(ink.contours)
        surf_regions = []
        hole_data = []
        for si, s in enumerate(surfaces):
            outer = contours[s["outer"]]
            reg = outer
            for h in s["holes"]:
                reg = safe_op(reg, contours[h],
                              pathops.PathOp.DIFFERENCE)
            surf_regions.append(reg)
            for h in s["holes"]:
                hole_data.append((si, contours[h],
                                  parea(contours[h])))
        island_outers = [contours[s["outer"]] for s in surfaces
                         if s["depth"] > 0]
        hole_voids = []
        for si, hp, _ in hole_data:
            contained = []
            for io in island_outers:
                ipts = list(io.contours)[0].points
                if ipts and hp.contains(ipts[0]):
                    contained.append(io)
            strict = hp
            for io in contained:
                strict = safe_op(strict, io, pathops.PathOp.DIFFERENCE)
            loose = safe_op(hp, ink, pathops.PathOp.DIFFERENCE)
            hole_voids.append((si, strict, loose))
        h_all = union_many([hp for _, hp, _ in hole_data])
        h_strict = union_many([v for _, v, _ in hole_voids])
        h_loose = union_many([v for _, _, v in hole_voids])

        # --- Duotone split. ---
        wash_els, line_els, wash_info, root_attrs = \
            split_duotone_phosphor(duo_svg)
        if not wash_els:
            rec["failure"] = "no wash elements found"
            return rec
        wash = region_from_els_scaled(wash_els, root_attrs)
        if wash is None or parea(wash) == 0:
            rec["failure"] = "wash region empty"
            return rec
        line = region_from_els_scaled(line_els, root_attrs)
        # Visible wash = W - L (the duotone line layer), NOT W - I:
        # the wash is drawn under the line, so what you see is the
        # wash minus the line. For 1,411/1,510 icons the line matches
        # the regular weight (XOR <= 0.01; 1,343 exactly 0.0) and the
        # distinction is moot; for the 99 icons where
        # Phosphor redrew the line for duotone (line_xor > 0.01),
        # W - L is the true visible wash. (Checked: using W - I
        # instead reclassifies 16 icons, all from some/all-voids to
        # mixed — the boolean/half icons, whose redrawn line exposes
        # wash over regular-ink regions.)
        vis = safe_op(wash, line, pathops.PathOp.DIFFERENCE) \
            if line is not None else safe_op(
                wash, ink, pathops.PathOp.DIFFERENCE)

        # --- Mapping metrics (identical to analyze_duotone.py). ---
        w_area = parea(wash)
        v_area = parea(vis)
        ink_overlap = (parea(safe_op(wash, ink,
                                     pathops.PathOp.INTERSECTION))
                       / w_area)
        v_in_holes = (parea(safe_op(vis, h_all,
                                    pathops.PathOp.INTERSECTION))
                      / v_area) if v_area else 0.0
        v_in_strict = (parea(safe_op(vis, h_strict,
                                     pathops.PathOp.INTERSECTION))
                       / v_area) if v_area else 0.0
        void_cov = (parea(safe_op(vis, h_strict,
                                  pathops.PathOp.INTERSECTION))
                    / parea(h_strict)) if parea(h_strict) else 0.0
        hole_cov = []
        for si, strict, _ in hole_voids:
            a = parea(strict)
            c = (parea(safe_op(vis, strict,
                               pathops.PathOp.INTERSECTION)) / a
                 if a else 0.0)
            hole_cov.append({"parent": si, "area": round(a, 3),
                             "coverage": round(c, 4)})
        washed_holes = sum(1 for h in hole_cov if h["coverage"] >= COVER_TOL)
        best_surface_iou = 0.0
        best_surface = None
        for si, sr in enumerate(surf_regions):
            v = iou(wash, sr)
            if v > best_surface_iou:
                best_surface_iou, best_surface = v, si
        wash_vs_ink_iou = iou(wash, ink)
        if v_area < 0.5:
            cls = "no-visible-wash"
        elif v_in_strict >= 0.95 and void_cov >= 0.95:
            cls = "all-voids"
        elif v_in_strict >= 0.95:
            cls = "some-voids"
        elif v_in_holes >= 0.95:
            cls = "hole-interior"
        elif (1.0 - v_in_holes) >= 0.5:
            cls = "new-region"
        else:
            cls = "mixed"
        regular_ds = set()
        rroot = ET.fromstring(regular_svg)
        for el in rroot.iter():
            if el.tag.rsplit("}", 1)[-1] == "path" and el.get("d"):
                regular_ds.add(_norm_d(el.get("d")))
        line_ds = set(_norm_d(el.get("d")) for el in line_els
                      if el.tag.rsplit("}", 1)[-1] == "path"
                      and el.get("d"))
        wash_ds = [_norm_d(w["d"]) for w in wash_info if w["d"]]
        wash_matches_regular = sum(1 for d in wash_ds
                                   if d in regular_ds)
        wash_matches_line = sum(1 for d in wash_ds if d in line_ds)
        line_xor = xor_frac(line, ink) if line is not None else None

        # --- Rule scores (same rule set as analyze_duotone.py). ---
        def score(pred):
            return round(xor_frac(pred, vis), 4) if v_area else None
        surf_areas = [parea(r) for r in surf_regions]
        largest_surf = max(range(len(surfaces)),
                           key=lambda i: surf_areas[i]) \
            if surfaces else None
        most_holed = max(range(len(surfaces)),
                         key=lambda i: (len(surfaces[i]["holes"]),
                                        surf_areas[i])) \
            if surfaces else None
        rules = {}
        rules["all_strict_voids"] = score(h_strict)
        rules["all_loose_voids"] = score(h_loose)
        if hole_voids:
            largest_void = max(hole_voids, key=lambda hv: parea(hv[1]))[1]
            rules["largest_void"] = score(largest_void)
        else:
            rules["largest_void"] = None
        if largest_surf is not None:
            lv = union_many([v for si, v, _ in hole_voids
                             if si == largest_surf])
            rules["voids_of_largest_surface"] = score(lv)
        else:
            rules["voids_of_largest_surface"] = None
        if most_holed is not None:
            mv = union_many([v for si, v, _ in hole_voids
                             if si == most_holed])
            rules["voids_of_most_holed_surface"] = score(mv)
        else:
            rules["voids_of_most_holed_surface"] = None
        d0 = union_many([v for si, v, _ in hole_voids
                         if surfaces[si]["depth"] == 0])
        rules["depth0_voids"] = score(d0)
        per_surf = []
        for si in range(len(surfaces)):
            voids = [v for s2, v, _ in hole_voids if s2 == si]
            if voids:
                per_surf.append(max(voids, key=parea))
        rules["largest_void_per_surface"] = score(union_many(per_surf))
        isl = union_many([v for si, v, _ in hole_voids
                          if surfaces[si]["depth"] > 0])
        rules["island_voids"] = score(isl)
        if hole_voids:
            smallest_void = min(hole_voids, key=lambda hv: parea(hv[1]))[1]
            rules["smallest_void"] = score(smallest_void)
        else:
            rules["smallest_void"] = None
        by_size_desc = sorted(hole_voids, key=lambda hv: -parea(hv[1]))
        by_size_asc = sorted(hole_voids, key=lambda hv: parea(hv[1]))
        for k in range(2, 7):
            if len(hole_voids) >= k:
                rules[f"k{k}_largest"] = score(union_many(
                    [v for _, v, _ in by_size_desc[:k]]))
                rules[f"k{k}_smallest"] = score(union_many(
                    [v for _, v, _ in by_size_asc[:k]]))
            else:
                rules[f"k{k}_largest"] = None
                rules[f"k{k}_smallest"] = None
        scored = {k: v for k, v in rules.items() if v is not None}
        best_rule = min(scored, key=scored.get) if scored else None

        rec.update({
            "ok": True,
            "surface_count": len(surfaces),
            "total_holes": sum(len(s["holes"]) for s in surfaces),
            "regions": len(surfaces) + sum(len(s["holes"])
                                           for s in surfaces),
            "holes_per_surface": [len(s["holes"]) for s in surfaces],
            "wash_paths": len(wash_els),
            "wash_element_types": sorted(
                {w["type"] for w in wash_info}),
            "wash_uses_fill_rule": any(w["fill_rule"] for w in wash_info),
            "wash_area": round(w_area, 3),
            "visible_wash_area": round(v_area, 3),
            "ink_overlap_frac": round(ink_overlap, 4),
            "wash_in_hole_interior_frac": round(v_in_holes, 4),
            "wash_in_strict_void_frac": round(v_in_strict, 4),
            "wash_new_frac": round(1.0 - v_in_holes, 4),
            "strict_void_coverage": round(void_cov, 4),
            "strict_void_area": round(parea(h_strict), 3),
            "hole_coverages": hole_cov,
            "washed_holes": washed_holes,
            "wash_class": cls,
            "best_surface_iou": round(best_surface_iou, 4),
            "best_surface": best_surface,
            "wash_vs_ink_iou": round(wash_vs_ink_iou, 4),
            "wash_paths_matching_outline": wash_matches_regular,
            "wash_paths_matching_line": wash_matches_line,
            "line_xor_rel": (round(line_xor, 4)
                             if line_xor is not None else None),
            "rule_scores": rules,
            "best_rule": best_rule,
            "best_rule_score": scored.get(best_rule),
        })
        return rec
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        import traceback
        rec["failure"] = f"{type(e).__name__}: {e}"
        rec["traceback"] = traceback.format_exc()[-800:]
        return rec


def run_duotone(names, workers):
    from analyze_duotone import summarize as duo_summarize
    jobs = [(n, os.path.join(REGULAR_DIR, n + ".svg"),
             os.path.join(DUO_DIR, n + "-duotone.svg")) for n in names]
    print(f"[duotone] analyzing {len(jobs)} duotone icons "
          f"with {workers} workers ...")
    records = {}
    with Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(
                analyze_duotone_job, jobs, chunksize=8)):
            records[rec["name"]] = rec
            if (i + 1) % 300 == 0:
                print(f"  {i + 1}/{len(jobs)}")
    summary = duo_summarize(records)
    data = {"summary": summary,
            "records": {n: records[n] for n in sorted(records)}}
    out = os.path.join(ROOT, "topology", "phosphor-duotone-mapping.json")
    with open(out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {out}")
    print(f"ok: {summary['ok']}/{summary['total']} "
          f"failed: {summary['failed']}")
    print(f"single-surface duotone: {summary['single_surface_duotone']}")
    print(f"min regions: {summary['min_regions']}")
    print(f"wash classes: {summary['wash_class_distribution']}")
    print(f"rule hits: {summary['rule_hits_xor_lt_0.05']}")
    print(f"best rule reproduces: {summary['best_rule_reproduces']}")
    if summary["failed"]:
        for n, reason in list(summary["failures"].items())[:10]:
            print(f"  FAIL {n}: {reason}")
    return data


# ---------------------------------------------------------------------------
# Phase C: fill (port of topology/fill_rules.py)
# ---------------------------------------------------------------------------

from fill_rules import (aggregate as fill_aggregate,
                        classify_filled_holes, contour_path, hole_fates,
                        path_area, point_in_poly, poly_centroid,
                        test_islands, test_multi_hole_surfaces,
                        test_one_hole_surfaces, test_two_hole_surfaces,
                        _hole_summary, _surf_summary)


def decompose_form_scaled(svg_text):
    """fill_rules.decompose_form with the 256->24 normalization.
    Same form dict shape, so the fill_rules pattern tests run as-is."""
    form = {"ok": False, "failure": None, "surfaces": [], "holes": []}
    try:
        conv = convert_scaled(svg_text)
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


def analyze_fill_pair(job):
    """Port of fill_rules.analyze_pair: regular vs designed fill."""
    from collections import Counter
    name, r_path, f_path = job
    rec = {"name": name, "ok": False, "failure": None}
    try:
        r_svg = open(r_path).read()
        f_svg = open(f_path).read()
    except OSError as e:
        rec["failure"] = f"cannot read SVG: {e}"
        return rec
    outline = decompose_form_scaled(r_svg)
    if not outline["ok"]:
        rec["failure"] = "regular: " + outline["failure"]
        return rec
    filled = decompose_form_scaled(f_svg)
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


def run_fill(names, workers):
    jobs = [(n, os.path.join(REGULAR_DIR, n + ".svg"),
             os.path.join(FILL_DIR, n + "-fill.svg")) for n in names]
    print(f"[fill] analyzing {len(jobs)} regular/fill pairs "
          f"with {workers} workers ...")
    records = {}
    with Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(
                analyze_fill_pair, jobs, chunksize=4)):
            records[rec["name"]] = rec
            if (i + 1) % 300 == 0:
                print(f"  ... {i + 1}/{len(jobs)}")
    agg = fill_aggregate(records)
    data = {"aggregate": agg,
            "records": {n: records[n] for n in sorted(records)}}
    out = os.path.join(ROOT, "topology", "phosphor-fill-rules-data.json")
    with open(out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {out}")
    print(f"icons: {agg['icons']} ok: {agg['ok']}")
    print(f"P1 verdicts: {agg['p1_verdicts']}")
    print(f"P2 outcomes: {agg['p2_outcomes']}")
    print(f"P3 verdicts: {agg['p3_verdicts']}")
    print(f"P4 fill-one total: {agg['p4_fill_one_total']}")
    print(f"filled-hole classes: {agg['filled_hole_classes']}")
    return data


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", default="all",
                    choices=["all", "topology", "duotone", "fill"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", nargs="*", default=None)
    args = ap.parse_args()
    shared, reg, duo, fil = icon_names()
    print(f"regular: {len(reg)}; duotone: {len(duo)}; fill: {len(fil)}; "
          f"shared: {len(shared)}")
    if set(reg) != set(duo) or set(reg) != set(fil):
        print(f"  regular-only: {sorted(set(reg) - set(duo) - set(fil))[:10]}")
        print(f"  duotone-only: {sorted(set(duo) - set(reg))[:10]}")
        print(f"  fill-only: {sorted(set(fil) - set(reg))[:10]}")
    names = sorted(set(args.names)) if args.names else shared
    if args.phase in ("all", "topology"):
        run_topology(names, args.workers)
    if args.phase in ("all", "duotone"):
        run_duotone(names, args.workers)
    if args.phase in ("all", "fill"):
        run_fill(names, args.workers)


if __name__ == "__main__":
    main()
