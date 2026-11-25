#!/usr/bin/env python3
"""Build the constraints-visualization data + page (Phase 5).

Inputs (read-only):
  dist/topology.json                Phase 1 surfaces / signatures + the
      Phase 3 critical values merged into each record's "critical"
      key (src/critical.py --merge). The merged keys are from
      the Phase 3 re-run (Nov 24 02:55 UTC): pocket-width notch
      death sizes, margin-convention death counts, 1.46u aliveness
      threshold — they supersede the original critical.json run
      (mouth-width notch deaths, unmargined death counts).
      (dist/critical.json was overwritten mid-task with a 12-icon
      verification sample, but the re-run restored the full
      2,410-record file; the merged keys and the standalone file
      agree on all 2,410 records.)
  generated/opsz-comp-lucide.json  empirical weight-comp v3 (delta_applied)
  node_modules/lucide-static/icons/*.svg          icon markup
  node_modules/lucide-extended-static/icons/      filled / duotone sets

Per icon, this computes the DRAWABLE binding geometry the critical
data does not carry:
  - gap/merge: the closest-point segment between the two loops
    (critical.pair_min_distance, exact segment-segment min on
    0.02u-flattened polygons — same flattening as critical.py)
  - notch: the waist segment (min-distance non-adjacent point pair
    on the notched loop, tied to the recorded width_u)
  - island: the surface-outer-loop centroid (marker position)
Holes need no extra geometry: critical.json carries incenter +
inradius, and the inscribed circle IS the binding shape.

Outputs:
  topology/constraints_data.json   per-icon records + corpus aggregates
  topology/constraints.html        self-contained page (from the template)

Usage: .venv/bin/python topology/build_constraints_data.py
"""
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from convert import convert_svg
from build_font import union_paths
from topology import decompose, flatten_contour
from critical import pair_min_distance, _seg_bboxes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
FLATTEN_U = 0.02


def _r2(v):
    return round(v, 2) if v is not None else None


def _r3(v):
    return round(v, 3) if v is not None else None


def svg_inner_markup(svg_text):
    """Inner elements of a Lucide SVG (strip the outer <svg> wrapper)."""
    m = re.search(r"<svg[^>]*>(.*)</svg>\s*$", svg_text, re.DOTALL)
    if not m:
        raise ValueError("cannot parse SVG wrapper")
    return m.group(1).strip()


def _waist_segment(poly, width_u):
    """Min-distance non-adjacent point pair on one closed polygon.

    The notch waist is where the loop comes within width_u of itself.
    Among pairs with cyclic separation >= 4, pick the one whose
    distance is CLOSEST to the recorded mouth width (the drawn
    segment should represent the mouth, not the narrowest nearby
    constriction); if no pair is within 0.3u of the width, fall
    back to the global min pair. Returns ((x1, y1), (x2, y2), d).
    Pure-Python O(n^2) on the flattened polygon.
    """
    n = len(poly)
    best = (float("inf"), None, None)
    best_near = (float("inf"), None, None)
    for i in range(n):
        xi, yi = poly[i]
        for j in range(i + 4, n):
            # Cyclic separation >= 4 both ways (not the same edge run).
            if n - (j - i) < 4:
                continue
            xj, yj = poly[j]
            d = math.hypot(xi - xj, yi - yj)
            if d < best[0]:
                best = (d, (xi, yi), (xj, yj))
            if abs(d - width_u) < best_near[0]:
                best_near = (abs(d - width_u), (xi, yi), (xj, yj))
    if best_near[1] is not None and best_near[0] <= 0.3:
        p1, p2 = best_near[1], best_near[2]
        return p1, p2, math.hypot(p1[0] - p2[0], p1[1] - p2[1])
    return best[1], best[2], best[0]


def _centroid(poly):
    n = len(poly)
    return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)


def geometry_job(job):
    """Per-icon drawable geometry. Returns the icon's viz record
    (geometry + markup); summaries are joined in the main process."""
    name, crit = job
    try:
        svg_text = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
        markup = svg_inner_markup(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a data point
        return {"n": name, "error": f"svg: {e}"}
    try:
        conv = convert_svg(svg_text)
        union, _ = union_paths(conv["paths"])
        surfaces, problems = decompose(union)
    except Exception as e:  # noqa: BLE001
        return {"n": name, "error": f"decompose: {e}"}
    if problems:
        return {"n": name, "error": "; ".join(problems)}
    contours = list(union.contours)
    polys = [flatten_contour(c, segment_length=FLATTEN_U)
             for c in contours]
    boxes = [_seg_bboxes(p) for p in polys]

    out = {"n": name, "svg": markup}
    # Gaps: closest segment between the two loops.
    gaps = []
    for g in crit.get("gaps", []):
        li, lj = g["loops"]
        if li >= len(polys) or lj >= len(polys):
            gaps.append(None)
            continue
        d, q1, q2 = pair_min_distance(polys[li], polys[lj],
                                      boxes[li], boxes[lj])
        gaps.append({"seg": [[_r2(q1[0]), _r2(q1[1])],
                             [_r2(q2[0]), _r2(q2[1])]],
                     "d": _r3(d)})
    out["gap_segs"] = gaps
    # Notches: waist segment on the notched loop.
    notches = []
    for nt in crit.get("notches", []):
        li = nt["loop"]
        if li >= len(polys):
            notches.append(None)
            continue
        p1, p2, d = _waist_segment(polys[li], nt["width_u"])
        notches.append({"seg": [[_r2(p1[0]), _r2(p1[1])],
                                [_r2(p2[0]), _r2(p2[1])]],
                        "d": _r3(d)})
    out["notch_segs"] = notches
    # Islands: centroid of the surface's outer loop.
    islands = []
    for isl in crit.get("islands", []):
        si = isl["surface"]
        if si >= len(surfaces):
            islands.append(None)
            continue
        cx, cy = _centroid(polys[surfaces[si]["outer"]])
        islands.append({"c": [_r2(cx), _r2(cy)]})
    out["island_centers"] = islands
    return out


def signature_group_sizes(topo_records):
    groups = Counter()
    for r in topo_records.values():
        sig = (r["surface_count"],
               tuple(sorted(s["holes"] for s in r["surfaces"])))
        groups[sig] += 1
    sizes = {}
    for name, r in topo_records.items():
        sig = (r["surface_count"],
               tuple(sorted(s["holes"] for s in r["surfaces"])))
        sizes[name] = groups[sig]
    return sizes


def build_icon_record(name, crit_rec, topo_rec, emp_rec, geom,
                      filled, duotone, morph_group):
    crit = crit_rec["critical"]
    sched = crit.get("opsz_schedule", [])
    # Feature lists with geometry attached (holes carry their own).
    holes = [{"c": [_r2(h["incenter_u"][0]), _r2(h["incenter_u"][1])],
              "r": _r3(h["inradius_u"]),
              "w": _r3(h["width_u"]),
              "death": _r3(h["death_size_px"]),
              "s": h["surface"], "h": h["hole"]}
             for h in crit.get("holes", [])]
    gaps = []
    for g, gs in zip(crit.get("gaps", []), geom.get("gap_segs", [])):
        gaps.append({"seg": gs["seg"] if gs else None,
                     "w": _r3(g["width_u"]),
                     "dm": _r3(g["delta_merge_u"]),
                     "death": _r3(g["death_size_px"]),
                     "kind": g["kind"],
                     "surfaces": g["surfaces"]})
    islands = []
    for isl, ic in zip(crit.get("islands", []),
                       geom.get("island_centers", [])):
        islands.append({"c": ic["c"] if ic else None,
                        "w": _r3(isl["width_u"]),
                        "death": _r3(isl["death_size_px"]),
                        "s": isl["surface"]})
    notches = []
    for nt, ns in zip(crit.get("notches", []), geom.get("notch_segs", [])):
        notches.append({"seg": ns["seg"] if ns else None,
                        "w": _r3(nt["width_u"]),
                        "ds": _r3(nt["delta_split_u"]),
                        "death": _r3(nt["death_size_px"]),
                        "waist": nt["is_hole_waist"],
                        "s": nt["surface"]})
    # Schedule entries mapped to feature indices for highlighting.
    sched_mapped = []
    used_notch = Counter()
    for ev in sched:
        kind = ev["kind"]
        ref = None
        if kind == "hole":
            for i, h in enumerate(holes):
                if h["s"] == ev["surface"] and h["h"] == ev["hole"]:
                    ref = i
                    break
        elif kind in ("gap", "merge"):
            want = sorted(ev["surfaces"])
            for i, g in enumerate(gaps):
                if sorted(g["surfaces"]) == want:
                    ref = i
                    break
        elif kind == "island":
            for i, isl in enumerate(islands):
                if isl["s"] == ev["surface"]:
                    ref = i
                    break
        elif kind == "notch":
            cands = [i for i, nt in enumerate(notches)
                     if nt["s"] == ev["surface"]
                     and abs(nt["w"] - ev["width_u"]) < 0.05]
            # Greedy in order: identical notches are interchangeable.
            for i in cands:
                if used_notch[i] == 0:
                    ref = i
                    used_notch[i] += 1
                    break
            if ref is None and cands:
                ref = cands[0]
        sched_mapped.append({"size": _r3(ev["size_px"]),
                             "kind": kind, "w": _r3(ev["width_u"]),
                             "ref": ref})
    d16 = crit.get("deaths_at_16px", {})
    d12 = crit.get("deaths_at_12px", {})
    return {
        "n": name,
        "svg": geom["svg"],
        "sig": [topo_rec["surface_count"],
                sorted(s["holes"] for s in topo_rec["surfaces"])],
        "bind": crit["delta_max_binding"],
        "dmax": _r3(crit["delta_max_topo_u"]),
        "dvis": _r3(crit["delta_vis_topo_u"]),
        "dfuse": _r3(crit["delta_fuse_topo_u"]),
        "dsurv": _r3(crit["delta_max_topo_surviving_u"]),
        "dpred": _r3(crit["delta_predicted_u"]),
        "demp": emp_rec["delta_applied"] if emp_rec else None,
        "ebinder": emp_rec["binder"] if emp_rec else None,
        "death1": _r3(max((e["size_px"] for e in sched), default=None)),
        "d16": sum(d16.values()),
        "d12": sum(d12.values()),
        "filled": filled,
        "duotone": duotone,
        "morph": morph_group,
        "holes": holes,
        "gaps": gaps,
        "islands": islands,
        "notches": notches,
        "sched": sched_mapped,
    }


def histogram(values, edges):
    """values: list of floats (None excluded). edges: bin edges.
    Returns [counts] with an overflow bin appended."""
    counts = [0] * (len(edges) + 1)
    for v in values:
        placed = False
        for i in range(len(edges) - 1):
            if edges[i] <= v < edges[i + 1]:
                counts[i] += 1
                placed = True
                break
        if not placed:
            counts[-1 if v >= edges[-1] else 0] += 1
    return counts


def corpus_aggregates(records):
    dmax = [r["dmax"] for r in records if r["dmax"] is not None]
    dvis = [r["dvis"] for r in records if r["dvis"] is not None]
    edges = [round(0.1 * i, 1) for i in range(0, 61)]  # 0..6.0
    agg = {
        "n": len(records),
        "binding": dict(Counter(r["bind"] for r in records)),
        "dmax_hist": {"edges": edges, "counts": histogram(dmax, edges),
                      "null": sum(1 for r in records
                                  if r["dmax"] is None)},
        "dvis_hist": {"edges": edges, "counts": histogram(dvis, edges),
                      "null": sum(1 for r in records
                                  if r["dvis"] is None)},
        "dmax_stats": {
            "min": min(dmax), "max": max(dmax),
            "median": sorted(dmax)[len(dmax) // 2],
        },
        "dvis_cluster_025": sum(1 for v in dvis
                                if abs(v - 0.25) < 0.005),
        "dmax_cluster_100": sum(1 for v in dmax
                                if abs(v - 1.0) < 0.005),
        "variants": {
            "filled": sum(1 for r in records if r["filled"]),
            "duotone": sum(1 for r in records if r["duotone"]),
            "fill_participates": sum(
                1 for r in records if sum(r["sig"][1]) > 0),
            "weight_full_pred": sum(
                1 for r in records
                if r["dpred"] is not None and r["dpred"] >= 0.5),
            "weight_meaningful_pred": sum(
                1 for r in records
                if r["dpred"] is not None and r["dpred"] >= 0.25),
            "morphable": sum(1 for r in records if r["morph"] > 1),
            "unconstrained": sum(
                1 for r in records if r["bind"] == "none"),
            "has_schedule": sum(
                1 for r in records if r["sched"]),
        },
        "deaths": {
            "at_16": sum(r["d16"] for r in records),
            "at_12": sum(r["d12"] for r in records),
        },
    }
    # Predicted vs empirical agreement (own computation, labeled as such).
    pairs = [(r["dpred"], r["demp"]) for r in records
             if r["dpred"] is not None and r["demp"] is not None]
    diffs = [abs(a - b) for a, b in pairs]
    agg["pred_vs_emp"] = {
        "n": len(pairs),
        "exact": sum(1 for d in diffs if d == 0),
        "within_002": sum(1 for d in diffs if d <= 0.02),
        "within_005": sum(1 for d in diffs if d <= 0.05),
        "mean_abs_diff": round(sum(diffs) / len(diffs), 4),
        "pred_gt_emp": sum(1 for a, b in pairs if a > b),
        "pred_lt_emp": sum(1 for a, b in pairs if a < b),
    }
    # Icons x axes heatmap: icons sorted by dmax (nulls last), binned
    # into 48 columns; rows = axes; cell = participation fraction.
    order = sorted(records,
                   key=lambda r: (r["dmax"] is None,
                                  r["dmax"] if r["dmax"] is not None
                                  else 0))
    ncols = 48
    per = math.ceil(len(order) / ncols)
    cols = [order[i * per:(i + 1) * per] for i in range(ncols)]
    axes = [
        ("weight_full", lambda r: r["dpred"] is not None
         and r["dpred"] >= 0.5),
        ("weight_any", lambda r: r["dpred"] is not None
         and r["dpred"] > 0),
        ("fill", lambda r: sum(r["sig"][1]) > 0),
        ("opsz", lambda r: bool(r["sched"])),
        ("duotone", lambda r: r["duotone"]),
        ("morph", lambda r: r["morph"] > 1),
    ]
    heat = []
    for name, fn in axes:
        heat.append({"axis": name,
                     "cells": [round(sum(1 for r in col if fn(r))
                                     / len(col), 3) if col else 0
                               for col in cols]})
    agg["heatmap"] = {
        "cols": [{"dmax_lo": _r3(min((r["dmax"] for r in col
                                      if r["dmax"] is not None),
                                     default=None)),
                  "dmax_hi": _r3(max((r["dmax"] for r in col
                                      if r["dmax"] is not None),
                                     default=None)),
                  "n": len(col)} for col in cols],
        "rows": heat,
    }
    # Scatter: (dmax, first death size, binding) — nulls excluded.
    agg["scatter"] = [[r["dmax"], r["death1"], r["bind"]]
                      for r in records
                      if r["dmax"] is not None
                      and r["death1"] is not None]
    return agg


def main():
    t0 = time.perf_counter()
    topo = json.load(open(os.path.join(ROOT, "dist", "topology.json")))
    topo_recs = topo["records"]
    # Critical values come from the merged "critical" keys in
    # dist/topology.json (see module docstring for why, not
    # dist/critical.json). Shape-match the old critical.json records.
    crit_recs = {n: {"name": n, "ok": r.get("ok", True),
                     "critical": r["critical"]}
                 for n, r in topo_recs.items() if "critical" in r}
    emp = json.load(open(os.path.join(
        ROOT, "generated", "opsz-comp-lucide.json")))["reports"]
    filled_names = set(f[:-11] for f in os.listdir(EXTENDED_DIR)
                       if f.endswith("-filled.svg"))
    duotone_names = set(f[:-12] for f in os.listdir(EXTENDED_DIR)
                        if f.endswith("-duotone.svg"))
    morph_sizes = signature_group_sizes(topo_recs)
    names = sorted(crit_recs)
    jobs = [(n, crit_recs[n]["critical"]) for n in names]
    with Pool(4) as pool:
        geoms = {g["n"]: g for g in pool.imap_unordered(
            geometry_job, jobs, chunksize=8)}
    errors = {n: g["error"] for n, g in geoms.items() if "error" in g}
    records = []
    for n in names:
        if n in errors:
            continue
        records.append(build_icon_record(
            n, crit_recs[n], topo_recs[n], emp.get(n), geoms[n],
            n in filled_names, n in duotone_names, morph_sizes[n]))
    agg = corpus_aggregates(records)
    crit_subset = json.dumps(
        {n: crit_recs[n]["critical"] for n in sorted(crit_recs)},
        sort_keys=True).encode()
    out = {
        "meta": {
            "built_from": "dist/topology.json (merged 'critical' keys "
                          "from the flatten-fix re-run, Nov 24 2026 — "
                          "pocket-width notch deaths, margin death "
                          "counts; the standalone dist/critical.json "
                          "holds the same full 2,410-record data) "
                          "+ generated/opsz-comp-lucide.json",
            "critical_merged_sha256": hashlib.sha256(
                crit_subset).hexdigest(),
            "critical_records": len(crit_recs),
            "icons": len(records),
            "geometry_errors": errors,
            "build_seconds": round(time.perf_counter() - t0, 1),
            "precision": "critical values +/-0.03u (grid 0.01 + "
                         "flattening 0.02); gap segments exact "
                         "segment-segment min on 0.02u-flattened "
                         "polygons; notch waists are drawing aids "
                         "tied to the recorded width_u",
        },
        "agg": agg,
        "records": records,
    }
    data_path = os.path.join(ROOT, "topology", "constraints_data.json")
    with open(data_path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    # Inject into the template.
    template = open(os.path.join(ROOT, "topology",
                                 "constraints_template.html")).read()
    data_json = json.dumps(out, separators=(",", ":"))
    html = template.replace("__CONSTRAINTS_DATA__", data_json)
    html_path = os.path.join(ROOT, "topology", "constraints.html")
    with open(html_path, "w") as f:
        f.write(html)
    print(f"icons: {len(records)}  errors: {len(errors)}")
    print(f"data: {data_path} ({os.path.getsize(data_path)} bytes)")
    print(f"page: {html_path} ({os.path.getsize(html_path)} bytes)")
    print(f"build: {time.perf_counter() - t0:.1f}s")
    if errors:
        print("errors:", list(errors.items())[:5])
    print("binding:", agg["binding"])
    print("pred_vs_emp:", agg["pred_vs_emp"])


if __name__ == "__main__":
    main()
