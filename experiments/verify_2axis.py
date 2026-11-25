#!/usr/bin/env python3
"""Verify the 2-axis opsz x wght font: instantiate at the four corners
and measure bullseye-14's inner hole + mushroom's outline, confirming
each axis moves independently and frozen glyphs stay at default."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from build_font import contour_bboxes, contour_signed_areas

FONT = (Path(__file__).resolve().parent.parent / "generated" / "fonts"
        / "GeneratedIconsOpszWght-Variable.ttf")


def measure(font_path, location, names):
    font = TTFont(font_path)
    instantiateVariableFont(font, location, inplace=True)
    glyf = font["glyf"]
    cmap = font.getBestCmap()
    out = {}
    for name in names:
        # Glyph names are the icon names (build_font_from_glyphs uses
        # them as glyph names).
        g = glyf[name]
        areas = contour_signed_areas(g)
        boxes = contour_bboxes(g)
        out[name] = {
            "contours": g.numberOfContours,
            "areas": [round(a) for a in areas],
            "min_dim_u": [round(min(b[2] - b[0], b[3] - b[1]) * 24 / 1000, 2)
                          for b in boxes],
        }
    return out


NAMES = ["bullseye-14", "bullseye", "mushroom", "kite"]
for loc in ({"opsz": 24, "wght": 400}, {"opsz": 16, "wght": 400},
            {"opsz": 24, "wght": 700}, {"opsz": 16, "wght": 700},
            {"opsz": 20, "wght": 550}):
    print(f"--- opsz={loc['opsz']} wght={loc['wght']} ---")
    for name, m in measure(FONT, loc, NAMES).items():
        print(f"  {name}: contours={m['contours']} "
              f"min_dims={m['min_dim_u']} areas={m['areas']}")
