#!/usr/bin/env python3
"""Refinement measurement: open-band filling.

The generator KEEPs 0-hole top-level surfaces as-is, but masters
sometimes fill them (folder-cog: the folder band is open — 0 holes —
yet the master filled its interior, 103 -> 269u^2). Measure:
- How many 0-hole top-level surfaces nearly enclose a void
  (outer-region area >> ink area)?
- Of those, how often did the master fill the void?
- Is there a threshold (void area / ratio) that separates filled
  from kept bands?

Usage: .venv/bin/python topology/measure_bandfill.py
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from fill_rules import (  # noqa: E402
    decompose_form, converted_form, OUTLINE_DIR, EXTENDED_DIR, path_area)
import pathops  # noqa: E402


def main():
    names = sorted(f[:-len("-filled.svg")]
                   for f in os.listdir(EXTENDED_DIR)
                   if f.endswith("-filled.svg"))
    rows = []
    for name in names:
        o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                             name + ".svg")).read())
        m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                             name + "-filled.svg")).read())
        for si, s in enumerate(o["surfaces"]):
            if s["depth"] != 0 or s["holes"]:
                continue
            ink = s["area"]
            outer = path_area(s["outer_path"])
            if ink <= 0:
                continue
            ratio = outer / ink
            void = outer - ink
            # The master's converted form for this surface.
            ci, coverlap = converted_form(s, m)
            if ci is None:
                rows.append((name, si, ink, outer, ratio, void,
                             None, None, None))
                continue
            marea = m["surfaces"][ci]["area"]
            filled_frac = marea / outer if outer > 0 else 0
            rows.append((name, si, ink, outer, ratio, void,
                         ci, marea, filled_frac))
    print(f"0-hole top-level surfaces: {len(rows)}")
    # Direct measure: the master's converted-form area vs the
    # outline ink area. Ratio >= 1.5 means the master filled (or
    # fused) the band's enclosed region.
    conv = [r for r in rows if r[7] is not None]
    for lo, hi in ((0.0, 1.2), (1.2, 1.5), (1.5, 2.0), (2.0, 3.0),
                   (3.0, 100.0)):
        sub = [r for r in conv if lo <= r[7] / max(r[2], 1e-9) < hi]
        print(f"master/outline area [{lo},{hi}): n={len(sub)}")
    big = [r for r in conv if r[7] / max(r[2], 1e-9) >= 1.5]
    print(f"\nmaster filled/fused the band (>=1.5x): {len(big)} "
          f"surfaces in {len(set(r[0] for r in big))} icons "
          f"({len(big)/max(len(conv),1):.1%} of converted 0-hole "
          f"surfaces)")
    # Split band-filling from fusion/absorption: compare the
    # converted form's area to the outline band's convex-hull area.
    # Band filling -> form ~= hull. Fusion -> form >> hull (the
    # form includes other surfaces, e.g. battery-plus's "+" absorbed
    # into the solid battery body).
    def hull_area(pts):
        pts = sorted(set((round(x, 3), round(y, 3)) for x, y in pts))
        if len(pts) < 3:
            return 0.0

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (
                b[0] - o[0])
        lower = []
        for p in pts:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
                lower.pop()
            lower.append(p)
        upper = []
        for p in reversed(pts):
            while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
                upper.pop()
            upper.append(p)
        hull = lower[:-1] + upper[:-1]
        a = 0.0
        for i in range(len(hull)):
            x1, y1 = hull[i]
            x2, y2 = hull[(i + 1) % len(hull)]
            a += x1 * y2 - x2 * y1
        return abs(a) / 2
    # Re-decompose the big cases to get their outer polys.
    bandfill, fused = [], []
    by_name = {}
    for r in big:
        by_name.setdefault(r[0], []).append(r)
    for name, rs in by_name.items():
        o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                             name + ".svg")).read())
        for r in rs:
            s = o["surfaces"][r[1]]
            ha = hull_area(s["outer_poly"])
            if ha <= 0:
                continue
            if r[7] <= 1.3 * ha:
                bandfill.append((r[0], round(r[2], 0), round(r[7], 0),
                                 round(ha, 0)))
            else:
                fused.append((r[0], round(r[2], 0), round(r[7], 0),
                              round(ha, 0)))
    print(f"  band filling (form ~= hull): {len(bandfill)} surfaces")
    print("   ", bandfill[:15])
    print(f"  fusion/absorption (form >> hull): {len(fused)} surfaces")
    print("   ", fused[:15])
    # No converted form: the band vanished / merged.
    nov = [r for r in rows if r[6] is None]
    print(f"\nno converted form: {len(nov)} "
          f"({len(nov)/max(len(rows),1):.1%})")


if __name__ == "__main__":
    main()
