#!/usr/bin/env python3
"""Squareness measurement: generated filled vs outline vs master.

Cindy, looking at fill-compare.html: "Seems like some generated
folks got more square compared to their outlines."

Measure, per icon and per form (generated / outline-union /
authored filled master), the corner turning-angle distribution of
the OUTER boundary only: flatten each outer contour at 0.02u and
count vertices whose turning angle exceeds 40 deg (a smooth curve
flattened at 0.02u turns at most ~23 deg per vertex even at r=1u,
so >40 deg is a genuine corner, not a facet).

Divergence gen-vs-outline isolates what the generate path
introduced (the outline-union outer boundary IS the input the
generator starts from); gen-vs-master answers whether the master
is square too (redraw) or only the generated form is.

Output: topology/squareness.json — per-icon metrics + ranked lists.
Usage: .venv/bin/python topology/measure_squareness.py [--workers N]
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
from fill_rules import OUTLINE_DIR
from topology import decompose, flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_PATH = os.path.join(ROOT, "topology", "fill-generated.json")
OUT_PATH = os.path.join(ROOT, "topology", "squareness.json")
FLAT = 0.02
SHARP = 40.0  # degrees; above any smooth-curve facet at 0.02u


def turning_angles(poly):
    """Exterior turning angle (deg) at each vertex of a closed poly.

    Consecutive duplicate points (zero-length edges — Skia emits
    them at T-junctions where strokes merge into a body, e.g.
    ruler's tick junctions: lineTo to the same point 3x) are
    dropped first: atan2 of a zero-length edge is garbage and
    manufactures phantom ~45 deg "corners" (ruler measured 8 sharp
    corners, all phantoms, before this dedup). The threshold is
    0.015u, not 1e-9: the stored gen paths are serialized at 2
    decimals, so a contour's start/end points can straddle a
    rounding boundary and land 0.01u apart (pyramid: M2.00,17.74
    vs L2.00,17.75), manufacturing a 0.01u closing edge and two
    phantom ~60 deg corners. Genuine flattened edges at 0.02u
    tolerance are >= ~0.05u, so 0.015u only eats artifacts.
    """
    clean = []
    for p in poly:
        if not clean or (abs(p[0] - clean[-1][0]) > 0.015
                         or abs(p[1] - clean[-1][1]) > 0.015):
            clean.append(p)
    if len(clean) > 1 and (abs(clean[0][0] - clean[-1][0]) <= 0.015
                           and abs(clean[0][1] - clean[-1][1]) <= 0.015):
        clean.pop()
    poly = clean
    n = len(poly)
    out = []
    for i in range(n):
        x0, y0 = poly[i - 1]
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        a1 = math.atan2(y1 - y0, x1 - x0)
        a2 = math.atan2(y2 - y1, x2 - x1)
        d = math.degrees(a2 - a1)
        while d > 180:
            d -= 360
        while d < -180:
            d += 360
        out.append(abs(d))
    return out, poly


def outer_metrics(path):
    """Squareness metrics over the outer contours of a unioned path.

    Returns dict with n_sharp, max_angle, corner_mass (sum of
    angles > SHARP), p95, n_vertices, and sharp_locs (list of
    (x, y, angle) for the sharp corners). Split into silhouette
    (depth-0 outer contours — the icon's visible outline) and
    interior (depth >= 2 outer contours — dots/islands inside holes).
    """
    surfaces, _problems = decompose(path)
    contours = list(path.contours)
    sharp_locs = []
    sil_locs = []
    int_locs = []
    all_angles = []
    for s in surfaces:
        poly = flatten_contour(contours[s["outer"]], FLAT)
        if len(poly) < 3:
            continue
        angs, poly = turning_angles(poly)
        all_angles.extend(angs)
        for (x, y), a in zip(poly, angs):
            if a > SHARP:
                loc = (round(x, 2), round(y, 2), round(a, 1))
                sharp_locs.append(loc)
                if s["depth"] == 0:
                    sil_locs.append(loc)
                else:
                    int_locs.append(loc)
    if not all_angles:
        return {"n_sharp": 0, "max_angle": 0.0, "corner_mass": 0.0,
                "p95": 0.0, "n_vertices": 0, "sharp_locs": [],
                "n_silhouette": 0, "n_interior": 0,
                "silhouette_locs": [], "interior_locs": []}
    srt = sorted(all_angles)
    p95 = srt[int(0.95 * (len(srt) - 1))]
    return {
        "n_sharp": len(sharp_locs),
        "max_angle": round(max(all_angles), 1),
        "corner_mass": round(sum(a for a in all_angles
                                 if a > SHARP), 1),
        "p95": round(p95, 1),
        "n_vertices": len(all_angles),
        "sharp_locs": sharp_locs,
        "n_silhouette": len(sil_locs),
        "n_interior": len(int_locs),
        "silhouette_locs": sil_locs,
        "interior_locs": int_locs,
    }


def analyze_one(args):
    name, gen_d, master_d = args
    rec = {"name": name, "ok": False}
    try:
        gen_path = d_to_pathops(gen_d)
        master_path = d_to_pathops(master_d)
        o_svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
        conv = convert_svg(o_svg)
        outline_union, _ = union_paths(conv["paths"])
    except Exception as e:
        rec["failure"] = str(e)
        return rec
    try:
        rec["gen"] = outer_metrics(gen_path)
        rec["master"] = outer_metrics(master_path)
        rec["outline"] = outer_metrics(outline_union)
    except Exception as e:
        rec["failure"] = f"metrics failed: {e}"
        return rec
    g, o, m = rec["gen"], rec["outline"], rec["master"]
    rec["div_gen_outline_sharp"] = g["n_sharp"] - o["n_sharp"]
    rec["div_gen_outline_mass"] = round(g["corner_mass"]
                                        - o["corner_mass"], 1)
    rec["div_gen_outline_max"] = round(g["max_angle"]
                                       - o["max_angle"], 1)
    rec["div_gen_master_sharp"] = g["n_sharp"] - m["n_sharp"]
    rec["div_gen_master_mass"] = round(g["corner_mass"]
                                       - m["corner_mass"], 1)
    rec["div_gen_outline_sil"] = (g["n_silhouette"]
                                  - o["n_silhouette"])
    rec["div_gen_master_sil"] = (g["n_silhouette"]
                                 - m["n_silhouette"])
    rec["div_gen_outline_int"] = (g["n_interior"]
                                  - o["n_interior"])
    rec["ok"] = True
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    data = json.load(open(GEN_PATH))
    jobs = [(n, r["gen_path"], r["master_path"])
            for n, r in sorted(data["records"].items())]
    print(f"measuring {len(jobs)} icons ...", file=sys.stderr)
    with Pool(args.workers) as pool:
        records = pool.map(analyze_one, jobs, chunksize=8)
    ok = [r for r in records if r.get("ok")]
    failed = {r["name"]: r.get("failure") for r in records
              if not r.get("ok")}
    by_sharp = sorted(ok, key=lambda r: (
        -r["div_gen_outline_sharp"], -r["div_gen_outline_mass"]))
    by_mass = sorted(ok, key=lambda r: -r["div_gen_outline_mass"])
    by_max = sorted(ok, key=lambda r: -r["div_gen_outline_max"])
    by_sil = sorted(ok, key=lambda r: (
        -r["div_gen_outline_sil"], -r["div_gen_outline_mass"]))
    agg = {
        "icons": len(records),
        "ok": len(ok),
        "failed": failed,
        "gen_squarer_than_outline": sum(
            1 for r in ok if r["div_gen_outline_sharp"] > 0),
        "gen_squarer_than_master": sum(
            1 for r in ok if r["div_gen_master_sharp"] > 0),
        "gen_squarer_than_both": sum(
            1 for r in ok if r["div_gen_outline_sharp"] > 0
            and r["div_gen_master_sharp"] > 0),
        "master_squarer_than_outline": sum(
            1 for r in ok
            if r["master"]["n_sharp"] > r["outline"]["n_sharp"]),
        "gen_sil_squarer_than_outline": sum(
            1 for r in ok if r["div_gen_outline_sil"] > 0),
        "gen_sil_squarer_than_both": sum(
            1 for r in ok if r["div_gen_outline_sil"] > 0
            and r["div_gen_master_sil"] > 0),
        "gen_int_squarer_than_outline": sum(
            1 for r in ok if r["div_gen_outline_int"] > 0),
        "median_gen_sharp": sorted(r["gen"]["n_sharp"]
                                   for r in ok)[len(ok) // 2],
        "median_outline_sharp": sorted(r["outline"]["n_sharp"]
                                       for r in ok)[len(ok) // 2],
        "median_master_sharp": sorted(r["master"]["n_sharp"]
                                      for r in ok)[len(ok) // 2],
    }
    out = {"aggregate": agg,
           "by_sharp_divergence": [
               {"name": r["name"],
                "div_sharp": r["div_gen_outline_sharp"],
                "div_mass": r["div_gen_outline_mass"],
                "gen_sharp": r["gen"]["n_sharp"],
                "outline_sharp": r["outline"]["n_sharp"],
                "master_sharp": r["master"]["n_sharp"],
                "gen_max": r["gen"]["max_angle"],
                "outline_max": r["outline"]["max_angle"],
                "master_max": r["master"]["max_angle"]}
               for r in by_sharp[:40]],
           "by_silhouette_divergence": [
               {"name": r["name"],
                "div_sil": r["div_gen_outline_sil"],
                "div_mass": r["div_gen_outline_mass"],
                "gen_sil": r["gen"]["n_silhouette"],
                "outline_sil": r["outline"]["n_silhouette"],
                "master_sil": r["master"]["n_silhouette"],
                "gen_int": r["gen"]["n_interior"],
                "outline_int": r["outline"]["n_interior"],
                "master_int": r["master"]["n_interior"]}
               for r in by_sil[:40]],
           "by_mass_divergence": [
               {"name": r["name"],
                "div_mass": r["div_gen_outline_mass"],
                "div_sharp": r["div_gen_outline_sharp"],
                "gen_sharp": r["gen"]["n_sharp"],
                "outline_sharp": r["outline"]["n_sharp"],
                "master_sharp": r["master"]["n_sharp"]}
               for r in by_mass[:40]],
           "records": {r["name"]: r for r in records if r.get("ok")},
           }
    with open(OUT_PATH, "w") as f:
        json.dump(out, f)
    print(json.dumps(agg, indent=1))
    print("top 15 by new SILHOUETTE sharp corners (gen - outline):")
    for r in by_sil[:15]:
        print(f"  {r['name']:28s} +{r['div_gen_outline_sil']} sil "
              f"(gen {r['gen']['n_silhouette']} / out "
              f"{r['outline']['n_silhouette']} / mst "
              f"{r['master']['n_silhouette']}) int "
              f"(gen {r['gen']['n_interior']} / out "
              f"{r['outline']['n_interior']} / mst "
              f"{r['master']['n_interior']}) mass "
              f"+{r['div_gen_outline_mass']}")
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
