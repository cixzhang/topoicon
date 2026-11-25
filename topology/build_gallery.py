#!/usr/bin/env python3
"""Build the Lucide x Topology gallery (topology/gallery.html).

For every Lucide outline icon, reuses the Phase 1 pipeline
(convert -> union -> decompose) to get per-surface loop geometry,
and pairs it with the original SVG markup. Output is a single
self-contained HTML file (data inlined as JSON) that works from
file:// — no fetch, no external resources.

Per-icon gallery record:
  n: name
  o: original SVG inner markup (wrapper stripped; the page re-wraps
     it with the standard Lucide attributes)
  s: surfaces, each [outer_d, [hole_d, ...]] with coordinates
     rounded to 2 decimals (<=0.005u error, invisible at 96px)
  h: holes per surface, sorted desc (the signature)
  nd: total control-point nodes (outer + hole loops)
  d: max nesting depth
  dot: number of dot-like surfaces
  isl: number of island surfaces (depth >= 2)

The surface counts and hole signatures are verified against
dist/topology.json; any mismatch is printed (same pipeline, so
there should be none).

Usage:
  .venv/bin/python topology/build_gallery.py [--workers N]
Outputs:
  topology/gallery-data.json (compact; kept for reuse/debugging)
  topology/gallery.html (self-contained gallery)
"""
import argparse
import json
import os
import re
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from build_font import union_paths
from convert import convert_svg, pathops_to_d
from topology import decompose, _is_dot_like

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
TOPO_JSON = os.path.join(ROOT, "dist", "topology.json")
OUT_JSON = os.path.join(ROOT, "topology", "gallery-data.json")
TEMPLATE = os.path.join(ROOT, "topology", "gallery_template.html")
OUT_HTML = os.path.join(ROOT, "topology", "gallery.html")

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def round_d(d, places=2):
    """Round every number in an SVG path string to `places` decimals."""
    def _fmt(m):
        v = round(float(m.group(0)), places)
        if v == 0:
            v = 0.0  # avoid "-0"
        s = f"{v:.{places}f}".rstrip("0").rstrip(".")
        return s if s not in ("", "-") else "0"
    return _NUM.sub(_fmt, d)


def inner_markup(svg_text):
    """Strip the <svg> wrapper (and license comment), keep inner markup."""
    text = re.sub(r"<!--.*?-->", "", svg_text, flags=re.S)
    m = re.search(r"<svg\b[^>]*>", text)
    if not m:
        raise ValueError("no <svg> wrapper found")
    inner = text[m.end():]
    inner = re.sub(r"</svg>\s*$", "", inner)
    inner = re.sub(r">\s+<", "><", inner).strip()
    return inner


def _job(job):
    name, path, expected = job
    try:
        svg_text = open(path).read()
        orig = inner_markup(svg_text)
        conv = convert_svg(svg_text)
        union, _dropped = union_paths(conv["paths"])
        surfaces, problems = decompose(union)
        if problems:
            return {"name": name, "error": "; ".join(problems)}
        contours = list(union.contours)
        surf_data = []
        for s in surfaces:
            outer_d = round_d(pathops_to_d(contours[s["outer"]]))
            hole_ds = [round_d(pathops_to_d(contours[h]))
                       for h in s["holes"]]
            surf_data.append([outer_d, hole_ds])
        holes = sorted((len(s["holes"]) for s in surfaces), reverse=True)
        nodes = sum(s["nodes"] + sum(s["hole_nodes"]) for s in surfaces)
        dots = sum(1 for s in surfaces if _is_dot_like(s))
        islands = sum(1 for s in surfaces if s["depth"] >= 2)
        rec = {"n": name, "o": orig, "s": surf_data, "h": holes,
               "nd": nodes, "d": max(s["depth"] for s in surfaces),
               "dot": dots, "isl": islands}
        # Verify against the recorded Phase 1 decomposition.
        exp_holes = sorted((s["holes"] for s in expected["surfaces"]),
                           reverse=True)
        if len(surf_data) != expected["surface_count"] or holes != exp_holes:
            rec["mismatch"] = (
                f"gallery {len(surf_data)} surfaces {holes} vs recorded "
                f"{expected['surface_count']} {exp_holes}")
        return {"name": name, "rec": rec}
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "error": f"{type(e).__name__}: {e}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    data = json.load(open(TOPO_JSON))
    records = data["records"]
    names = sorted(n for n, r in records.items() if r.get("ok"))
    jobs = [(n, os.path.join(ICON_DIR, n + ".svg"), records[n])
            for n in names]
    print(f"building gallery data for {len(jobs)} icons ...")
    gallery = {}
    errors = {}
    mismatches = {}
    with Pool(args.workers) as pool:
        for i, res in enumerate(pool.imap_unordered(_job, jobs,
                                                    chunksize=8)):
            if "error" in res:
                errors[res["name"]] = res["error"]
            else:
                gallery[res["name"]] = res["rec"]
                if "mismatch" in res["rec"]:
                    mismatches[res["name"]] = res["rec"].pop("mismatch")
            if (i + 1) % 500 == 0:
                print(f"  {i + 1}/{len(jobs)}")
    print(f"built {len(gallery)} records, {len(errors)} errors, "
          f"{len(mismatches)} mismatches")
    for n, e in sorted(errors.items()):
        print(f"  ERROR {n}: {e}")
    for n, m in sorted(mismatches.items()):
        print(f"  MISMATCH {n}: {m}")
    ordered = [gallery[n] for n in sorted(gallery)]
    payload = json.dumps(ordered, separators=(",", ":"), sort_keys=True)
    with open(OUT_JSON, "w") as f:
        f.write(payload)
    template = open(TEMPLATE).read()
    assert "__GALLERY_DATA__" in template
    html = template.replace("__GALLERY_DATA__", payload, 1)
    with open(OUT_HTML, "w") as f:
        f.write(html)
    print(f"wrote {OUT_JSON} ({os.path.getsize(OUT_JSON):,} B)")
    print(f"wrote {OUT_HTML} ({os.path.getsize(OUT_HTML):,} B)")
    # Sanity: filter counts vs TOPOLOGY.md summary.
    donut = sum(1 for r in ordered
                if len(r["s"]) == 1 and sum(r["h"]) == 1)
    single = sum(1 for r in ordered if len(r["s"]) == 1)
    multi = sum(1 for r in ordered if len(r["s"]) >= 2)
    holed = sum(1 for r in ordered if sum(r["h"]) >= 1)
    island = sum(1 for r in ordered if r["isl"] >= 1)
    dotonly = sum(1 for r in ordered if r["dot"] == len(r["s"]))
    print(f"filters: single={single} (expect 633) donut={donut} "
          f"(expect 167) multi={multi} (expect 1777) holed={holed} "
          f"(expect 1849) island={island} (expect 682) "
          f"dot-only={dotonly}")


if __name__ == "__main__":
    main()
