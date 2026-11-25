#!/usr/bin/env python3
"""Duotone / color-split analysis in the topological icon model.

Tests Cindy's hypothesis (2026-11-23): duotone / color splits only
apply when there is more than one surface. Maps each duotone wash back
to the outline structure (whole surfaces? hole regions? new regions?),
tests which wash placements are derivable from structure alone, and
generalizes to N-color splits.

Method, per icon with a duotone variant (lucide-extended):
  - Outline geometry: convert the lucide-static outline SVG, union,
    decompose into surfaces (src/topology.py). Build the ink region I,
    per-surface regions, per-hole interiors, and per-hole strict voids
    (hole interior minus island outer interiors contained in it).
  - Wash geometry: extract the wash elements (fill + opacity < 1)
    from the duotone SVG, convert to a region W. Visible wash
    V = W - I (the part not covered by the line layer).
  - Map V against the outline structure: fraction inside hole
    interiors, inside strict voids, outside all holes (new region).
  - Score computable placement rules (all voids, largest void, voids
    of the largest/most-holed surface, depth-0 voids, largest void
    per surface) by XOR fraction against the actual visible wash.

Output: topology/duotone-mapping.json (per-icon records + summary).
"""
import json
import os
import sys
import xml.etree.ElementTree as ET
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import pathops

from build_font import union_paths
from convert import DRAWABLES, _effective, _root_attrs, convert_svg
from topology import decompose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
DUO_DIR = os.path.join(ROOT, "node_modules", "lucide-extended-static",
                       "icons")
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

XOR_TOL = 0.05          # rule "reproduces" the wash below this XOR frac
COVER_TOL = 0.90        # a hole counts as washed above this coverage


# ---------------------------------------------------------------------------
# pathops helpers
# ---------------------------------------------------------------------------

def parea(p):
    if p is None:
        return 0.0
    try:
        if p.bounds is None:
            return 0.0
    except Exception:
        return 0.0
    return abs(p.area)


def safe_op(a, b, operation):
    """pathops.op that tolerates empty/None inputs."""
    ea = parea(a) == 0.0
    eb = parea(b) == 0.0
    if operation == pathops.PathOp.UNION:
        if ea:
            return b
        if eb:
            return a
    elif operation == pathops.PathOp.DIFFERENCE:
        if ea:
            return None
        if eb:
            return a
    elif operation == pathops.PathOp.INTERSECTION:
        if ea or eb:
            return None
    elif operation == pathops.PathOp.XOR:
        if ea:
            return b
        if eb:
            return a
    try:
        return pathops.op(a, b, operation)
    except Exception:
        return None


def union_many(paths):
    out = None
    for p in paths:
        out = safe_op(out, p, pathops.PathOp.UNION)
    return out


def xor_frac(a, b):
    """XOR area / max area; 0 = identical regions, 1 = disjoint."""
    aa, ab = parea(a), parea(b)
    if aa == 0.0 and ab == 0.0:
        return 0.0
    x = safe_op(a, b, pathops.PathOp.XOR)
    return parea(x) / max(aa, ab)


def iou(a, b):
    inter = parea(safe_op(a, b, pathops.PathOp.INTERSECTION))
    uni = parea(safe_op(a, b, pathops.PathOp.UNION))
    return inter / uni if uni else 0.0


# ---------------------------------------------------------------------------
# SVG splitting
# ---------------------------------------------------------------------------

def _sub_svg(els):
    inner = "".join(ET.tostring(e, encoding="unicode") for e in els)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
            f'viewBox="0 0 24 24" fill="none">{inner}</svg>')


def split_duotone(svg_text):
    """Split a duotone SVG into wash elements and line elements.

    wash = has fill and opacity < 1; line = has stroke (and is not
    wash). Returns (wash_els, line_els, wash_info) where wash_info
    records per-element type, d string, and fill-rule.
    """
    root = ET.fromstring(svg_text)
    root_attrs = _root_attrs(svg_text)
    wash_els, line_els, wash_info = [], [], []
    for el in root.iter():
        t = el.tag.rsplit("}", 1)[-1]
        if t not in DRAWABLES:
            continue
        fill = _effective(el, root_attrs, "fill", "black")
        stroke = _effective(el, root_attrs, "stroke", "none")
        try:
            opacity = float(_effective(el, root_attrs, "opacity", "1"))
        except ValueError:
            opacity = 1.0
        has_fill = fill.strip().lower() != "none"
        has_stroke = stroke.strip().lower() != "none"
        if has_fill and opacity < 1:
            wash_els.append(el)
            wash_info.append({
                "type": t,
                "d": el.get("d") if t == "path" else None,
                "fill_rule": el.get("fill-rule"),
                "opacity": opacity,
            })
        elif has_stroke:
            line_els.append(el)
    return wash_els, line_els, wash_info


def _norm_d(d):
    if d is None:
        return None
    return " ".join(d.split())


def region_from_els(els):
    """Convert a list of SVG elements to one unioned region path."""
    if not els:
        return None
    conv = convert_svg(_sub_svg(els))
    paths = conv["paths"]
    if not paths:
        return None
    union, _ = union_paths(paths)
    return union


# ---------------------------------------------------------------------------
# Per-icon analysis
# ---------------------------------------------------------------------------

def analyze_job(job):
    name, outline_path, duo_path = job
    rec = {"name": name, "ok": False, "failure": None}
    try:
        outline_svg = open(outline_path).read()
        duo_svg = open(duo_path).read()
    except OSError as e:
        rec["failure"] = f"cannot read SVG: {e}"
        return rec
    try:
        # --- Outline geometry. ---
        conv = convert_svg(outline_svg)
        ink, _ = union_paths(conv["paths"])
        if ink is None or parea(ink) == 0:
            rec["failure"] = "outline union empty"
            return rec
        surfaces, problems = decompose(ink)
        if problems:
            rec["failure"] = "decompose: " + "; ".join(problems)
            return rec
        contours = list(ink.contours)
        # Per-surface regions (outer minus holes) and per-hole data.
        surf_regions = []
        hole_data = []  # (parent surface idx, contour path, area)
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
        # Island outer interiors (for strict voids).
        island_outers = [contours[s["outer"]] for s in surfaces
                         if s["depth"] > 0]
        # Per-hole strict void = hole interior minus island outer
        # interiors contained in it; loose void = interior minus ink.
        hole_voids = []  # (parent idx, strict path, loose path, area)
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
        wash_els, line_els, wash_info = split_duotone(duo_svg)
        if not wash_els:
            rec["failure"] = "no wash elements found"
            return rec
        wash = region_from_els(wash_els)
        if wash is None or parea(wash) == 0:
            rec["failure"] = "wash region empty"
            return rec
        line = region_from_els(line_els)
        vis = safe_op(wash, ink, pathops.PathOp.DIFFERENCE)

        # --- Mapping metrics. ---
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
        # Per-hole wash coverage (strict voids).
        hole_cov = []
        for si, strict, _ in hole_voids:
            a = parea(strict)
            c = (parea(safe_op(vis, strict,
                               pathops.PathOp.INTERSECTION)) / a
                 if a else 0.0)
            hole_cov.append({"parent": si, "area": round(a, 3),
                             "coverage": round(c, 4)})
        washed_holes = sum(1 for h in hole_cov if h["coverage"] >= COVER_TOL)
        # Whole-surface match: best IoU of wash vs any surface region,
        # and vs the whole ink.
        best_surface_iou = 0.0
        best_surface = None
        for si, sr in enumerate(surf_regions):
            v = iou(wash, sr)
            if v > best_surface_iou:
                best_surface_iou, best_surface = v, si
        wash_vs_ink_iou = iou(wash, ink)
        # Class.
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
        # d-string matches: is the wash a filled copy of an outline
        # path / a line path?
        outline_ds = set()
        oroot = ET.fromstring(outline_svg)
        for el in oroot.iter():
            if el.tag.rsplit("}", 1)[-1] == "path" and el.get("d"):
                outline_ds.add(_norm_d(el.get("d")))
        line_ds = set(_norm_d(el.get("d")) for el in line_els
                      if el.tag.rsplit("}", 1)[-1] == "path"
                      and el.get("d"))
        wash_ds = [_norm_d(w["d"]) for w in wash_info if w["d"]]
        wash_matches_outline = sum(1 for d in wash_ds if d in outline_ds)
        wash_matches_line = sum(1 for d in wash_ds if d in line_ds)
        # Line layer vs outline geometry.
        line_xor = xor_frac(line, ink) if line is not None else None

        # --- Rule scores (predicted visible wash vs actual V). ---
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
        # R8: voids of holes belonging to island (depth > 0) surfaces.
        isl = union_many([v for si, v, _ in hole_voids
                          if surfaces[si]["depth"] > 0])
        rules["island_voids"] = score(isl)
        # R9: the single smallest strict void.
        if hole_voids:
            smallest_void = min(hole_voids, key=lambda hv: parea(hv[1]))[1]
            rules["smallest_void"] = score(smallest_void)
        else:
            rules["smallest_void"] = None
        # R10/R11: the k largest / k smallest strict voids (k = 2..6).
        # These need k as a per-icon parameter; they test whether the
        # washed set is a size-ordered prefix/suffix with k > 1.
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
            "wash_paths_matching_outline": wash_matches_outline,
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


def summarize(records):
    from collections import Counter
    ok = [r for r in records.values() if r.get("ok")]
    failed = {n: r["failure"] for n, r in records.items()
              if not r.get("ok")}
    sc = Counter(r["surface_count"] for r in ok)
    cls = Counter(r["wash_class"] for r in ok)
    singles = [r for r in ok if r["surface_count"] == 1]
    single_holes = Counter(r["total_holes"] for r in singles)
    regions = Counter(r["regions"] for r in ok)
    rule_names = ["all_strict_voids", "all_loose_voids", "largest_void",
                  "voids_of_largest_surface", "voids_of_most_holed_surface",
                  "depth0_voids", "largest_void_per_surface",
                  "island_voids", "smallest_void"] + [
        f"k{k}_{d}" for k in range(2, 7) for d in ("largest", "smallest")]
    rule_hits = {}
    for rn in rule_names:
        hits = sum(1 for r in ok
                   if r["rule_scores"].get(rn) is not None
                   and r["rule_scores"][rn] < XOR_TOL)
        rule_hits[rn] = hits
    best_any = sum(1 for r in ok
                   if r["best_rule_score"] is not None
                   and r["best_rule_score"] < XOR_TOL)
    best_rule_dist = Counter(r["best_rule"] for r in ok
                             if r["best_rule_score"] is not None
                             and r["best_rule_score"] < XOR_TOL)
    return {
        "total": len(records),
        "ok": len(ok),
        "failed": len(failed),
        "failures": dict(sorted(failed.items())),
        "surface_count_distribution": {str(k): v
                                       for k, v in sorted(sc.items())},
        "single_surface_duotone": len(singles),
        "single_surface_hole_counts": {str(k): v for k, v in sorted(
            single_holes.items())},
        "single_surface_names": sorted(r["name"] for r in singles),
        "regions_distribution": {str(k): v
                                 for k, v in sorted(regions.items())},
        "min_regions": min(regions) if regions else None,
        "wash_class_distribution": dict(cls),
        "rule_hits_xor_lt_0.05": rule_hits,
        "best_rule_reproduces": best_any,
        "best_rule_distribution": dict(best_rule_dist),
        "wash_paths_matching_outline_total": sum(
            r["wash_paths_matching_outline"] for r in ok),
        "wash_paths_total": sum(r["wash_paths"] for r in ok),
        "icons_with_line_xor_gt_0.01": sum(
            1 for r in ok
            if r["line_xor_rel"] is not None and r["line_xor_rel"] > 0.01),
        "icons_with_fill_rule_wash": sum(
            1 for r in ok if r["wash_uses_fill_rule"]),
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", nargs="*", default=None)
    ap.add_argument("--out", default=os.path.join(
        ROOT, "topology", "duotone-mapping.json"))
    args = ap.parse_args()
    topo = json.load(open(os.path.join(ROOT, "dist", "topology.json")))
    outline_records = topo["records"]
    if args.names:
        names = sorted(set(args.names))
    else:
        names = sorted(f[:-12] for f in os.listdir(DUO_DIR)
                       if f.endswith("-duotone.svg"))
    jobs = []
    for n in names:
        op = os.path.join(OUTLINE_DIR, n + ".svg")
        dp = os.path.join(DUO_DIR, n + "-duotone.svg")
        if n not in outline_records:
            print(f"skip {n}: no outline record")
            continue
        jobs.append((n, op, dp))
    print(f"analyzing {len(jobs)} duotone icons "
          f"with {args.workers} workers ...")
    records = {}
    with Pool(args.workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(
                analyze_job, jobs, chunksize=8)):
            records[rec["name"]] = rec
            if (i + 1) % 200 == 0:
                print(f"  {i + 1}/{len(jobs)}")
    summary = summarize(records)
    data = {"summary": summary,
            "records": {n: records[n] for n in sorted(records)}}
    with open(args.out, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {args.out}")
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


if __name__ == "__main__":
    main()
