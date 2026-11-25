#!/usr/bin/env python3
"""Measure a style profile from Lucide outline icons (no assumptions).

Reads the icon sources + the themeability report and measures:
  - canvas: viewBox, width/height
  - stroke: stroke-width / linecap / linejoin distributions
  - root fill, per-shape fill usage
  - padding: bounds of the converted outlines (from themeability.json)
  - shapes per icon, element tags used
  - path command usage (M/L/C/Q/A/Z), arc radii, coordinate granularity
  - feature sizes: collapse thresholds (thinnest walls), contour areas

Writes generated/style-profile.json — the generator reads this file.
Usage: .venv/bin/python generated/profile_style.py
"""
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUCIDE_DIR = os.path.join(ROOT, "node_modules/lucide-static/icons")
THEMEABILITY = os.path.join(ROOT, "dist/themeability.json")

NUM = re.compile(r"-?\d*\.?\d+(?:e-?\d+)?")
CMD = re.compile(r"[MLCQAZHVSTmlcqazhvst]")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def main():
    names = sorted(f[:-4] for f in os.listdir(LUCIDE_DIR)
                   if f.endswith(".svg"))
    viewboxes = Counter()
    sizes = Counter()
    stroke_width = Counter()
    linecap = Counter()
    linejoin = Counter()
    root_fill = Counter()
    tags = Counter()
    cmds = Counter()
    arc_radii = []
    fracs = Counter()
    shapes_per_icon = []
    open_counts = []
    for n in names:
        root = ET.parse(os.path.join(LUCIDE_DIR, n + ".svg")).getroot()
        viewboxes[root.get("viewBox")] += 1
        sizes[(root.get("width"), root.get("height"))] += 1
        stroke_width[root.get("stroke-width")] += 1
        linecap[root.get("stroke-linecap")] += 1
        linejoin[root.get("stroke-linejoin")] += 1
        root_fill[root.get("fill")] += 1
        n_shapes = 0
        for el in root.iter():
            t = _local(el.tag)
            if t in ("path", "circle", "rect", "line", "polyline",
                     "polygon", "ellipse"):
                tags[t] += 1
                n_shapes += 1
            if t == "path":
                d = el.get("d", "")
                for c in CMD.findall(d):
                    cmds[c.upper()] += 1
                for num in NUM.findall(d):
                    v = float(num)
                    fracs[round(v - math.floor(v), 3)] += 1
                # Arc radii: A rx ry ... — grab rx/ry pairs after each A/a.
                for m in re.finditer(
                        r"[Aa]\s*(-?\d*\.?\d+)[\s,]+(-?\d*\.?\d+)", d):
                    arc_radii.append((float(m.group(1)),
                                      float(m.group(2))))
        shapes_per_icon.append(n_shapes)

    # Geometry from the themeability report (already measured, no re-run).
    theme = json.load(open(THEMEABILITY))["reports"]
    pads = {"left": [], "top": [], "right": [], "bottom": []}
    areas = []
    collapse = Counter()
    for n, r in theme.items():
        if "error" in r:
            continue
        p = r["geometry"].get("padding")
        if p:
            for k in pads:
                pads[k].append(p[k])
        if r["geometry"].get("area"):
            areas.append(r["geometry"]["area"])
        collapse[str(r["geometry"].get("collapse_threshold"))] += 1

    def stats(xs):
        xs = sorted(xs)
        n = len(xs)
        return {"min": xs[0], "p5": xs[n // 20], "median": xs[n // 2],
                "p95": xs[(19 * n) // 20], "max": xs[-1], "mean":
                round(sum(xs) / n, 2)}

    arc_rx = sorted(r[0] for r in arc_radii)
    profile = {
        "source": "lucide-static (measured, not assumed)",
        "icons": len(names),
        "canvas": {"viewBox": dict(viewboxes), "size": {
            f"{w}x{h}": c for (w, h), c in sizes.items()}},
        "stroke": {"width": dict(stroke_width),
                   "linecap": dict(linecap),
                   "linejoin": dict(linejoin)},
        "root_fill": dict(root_fill),
        "shapes_per_icon": stats(shapes_per_icon),
        "tags": dict(tags),
        "path_commands": dict(cmds),
        "arc_radii_rx": stats(arc_rx) if arc_rx else None,
        "arc_count": len(arc_radii),
        "coordinate_fractional_parts": dict(fracs.most_common(8)),
        "padding_units": {k: stats(v) for k, v in pads.items()},
        "ink_area_units2": stats(areas),
        "collapse_thresholds": dict(collapse),
    }
    out = os.path.join(ROOT, "generated", "style-profile.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(profile, f, indent=1)
    print(f"wrote {out}")
    print(json.dumps(profile, indent=1))


if __name__ == "__main__":
    main()
