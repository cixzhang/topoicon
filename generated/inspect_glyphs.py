#!/usr/bin/env python3
"""Inspect the unioned glyphs: dump contour coords (SVG units), areas,
depths, flags; render an SVG map with contours colored by depth and
point indices labeled."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_font import (paths_to_glyph, union_paths, contour_signed_areas,
                        contour_depths, SCALE, UPM)
from convert import convert_svg
import build_proof as bp

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "fill-fix-inspect")
os.makedirs(OUT, exist_ok=True)

icons = bp.load_icons()
glyphs = {}
for n, svg in icons.items():
    r = convert_svg(svg, stroke_width=2, linejoin="round", linecap="round")
    u, _ = union_paths(r["paths"])
    glyphs[n] = paths_to_glyph([u] if u is not None else r["paths"],
                               canonicalize=True)


def to_svg(pt):
    x, y = pt
    return (x / SCALE, (UPM - y) / SCALE)


for n, g in glyphs.items():
    areas = contour_signed_areas(g)
    depths = contour_depths(g)
    ends = list(g.endPtsOfContours)
    coords = list(g.coordinates)
    flags = list(g.flags)
    print(f"=== {n}: {g.numberOfContours} contours, "
          f"{len(coords)} pts ===")
    start = 0
    svg_parts = []
    colors = {0: "#2563eb", 1: "#dc2626", 2: "#16a34a", 3: "#9333ea"}
    for ci, end in enumerate(ends):
        pts = [to_svg(coords[i]) for i in range(start, end + 1)]
        fl = [flags[i] for i in range(start, end + 1)]
        print(f"  c{ci}: depth={depths[ci]} area={areas[ci]:.0f} "
              f"({areas[ci] / SCALE**2:.1f}u^2) pts={len(pts)} "
              f"flags={''.join(str(f) for f in fl)}")
        for i, (p, f) in enumerate(zip(pts, fl)):
            print(f"      {i:2d} ({p[0]:6.2f},{p[1]:6.2f}) f={f}")
        # SVG path (straight segments between on-curve pts; off-curve
        # shown as small squares)
        d = "M" + " L".join(f"{p[0]:.2f},{p[1]:.2f}" for p in pts) + " Z"
        c = colors.get(depths[ci], "#000")
        svg_parts.append(
            f'<path d="{d}" fill="none" stroke="{c}" stroke-width="0.15"/>')
        for i, (p, f) in enumerate(zip(pts, fl)):
            r = 0.28 if f == 1 else 0.18
            fill = c if f == 1 else "#fff"
            svg_parts.append(
                f'<circle cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="{r}" '
                f'fill="{fill}" stroke="{c}" stroke-width="0.08"/>')
            svg_parts.append(
                f'<text x="{p[0] + 0.35:.2f}" y="{p[1] - 0.35:.2f}" '
                f'font-size="1.1" fill="{c}">{i}</text>')
        start = end + 1
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="480" '
           'height="480" viewBox="0 0 24 24">'
           '<rect width="24" height="24" fill="#fafafa"/>'
           + "".join(svg_parts) + "</svg>")
    with open(os.path.join(OUT, f"{n}-contours.svg"), "w") as f:
        f.write(svg)
print(f"\nwrote {OUT}/*-contours.svg")
