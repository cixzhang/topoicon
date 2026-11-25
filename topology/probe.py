#!/usr/bin/env python3
"""Quick probe: union + nesting depths on representative icons."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
from convert import convert_svg
from build_font import union_paths
import pathops

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")

NAMES = ["heart", "circle", "minus", "tag", "signal-zero", "wifi-zero",
         "settings", "target", "home", "x", "search", "arrow-right",
         "donut", "loader-circle", "circle-dot", "eye"]


def depths(contours):
    out = []
    for i, c in enumerate(contours):
        pt = c.points[0]
        out.append(sum(1 for j, d in enumerate(contours)
                       if j != i and d.contains(pt)))
    return out


for name in NAMES:
    p = os.path.join(ICON_DIR, name + ".svg")
    if not os.path.exists(p):
        print(f"{name}: NO SUCH ICON")
        continue
    svg = open(p).read()
    try:
        r = convert_svg(svg)
    except Exception as e:
        print(f"{name}: CONVERT FAIL {e}")
        continue
    paths = r["paths"]
    print(f"{name}: shapes={len(paths)} kinds={r['kinds']} "
          f"areas={[round(abs(x.area), 1) if x.bounds else 0 for x in paths]}")
    u, dropped = union_paths(paths)
    if u is None:
        print(f"  UNION FAILED")
        continue
    cs = list(u.contours)
    ds = depths(cs)
    print(f"  union: area={abs(u.area):.1f} contours={len(cs)} "
          f"dropped={dropped} depths={ds} "
          f"areas={[round(abs(c.area), 1) for c in cs]}")
