#!/usr/bin/env python3
"""Per-shape weight-compat diagnosis for generated icons.

Converts each shape of an icon separately at stroke widths 1.5/2/3 and
reports which shape breaks point-compatibility (and how). Used by the
generate -> check -> repair loop to pinpoint repair targets.

Usage: .venv/bin/python generated/diagnose_shapes.py [icon ...]
"""
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from build_font import paths_to_glyph
from convert import convert_svg
from themeability import glyph_sig, classify_incompat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "generated", "icons")


def shape_svgs(svg_text):
    """Split one icon SVG into per-shape SVGs (root attrs preserved)."""
    root = ET.fromstring(svg_text)
    attrs = " ".join(f'{k}="{v}"' for k, v in root.attrib.items())
    out = []
    for el in root:
        xml = ET.tostring(el, encoding="unicode")
        out.append(f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>\n'
                   f"{xml}\n</svg>")
    return out


def main():
    names = sys.argv[1:] or sorted(f[:-4] for f in os.listdir(ICON_DIR)
                                   if f.endswith(".svg"))
    for name in names:
        svg = open(os.path.join(ICON_DIR, name + ".svg")).read()
        print(f"=== {name} ===")
        for i, sub in enumerate(shape_svgs(svg)):
            sigs = {}
            for label, w in (("light", 1.5), ("default", 2), ("bold", 3)):
                r = convert_svg(sub, stroke_width=w, linejoin="round",
                                linecap="round")
                g = paths_to_glyph(r["paths"], canonicalize=True)
                sigs[label] = glyph_sig(g)
            lm = classify_incompat(sigs["default"], sigs["light"])
            bm = classify_incompat(sigs["default"], sigs["bold"])
            el = ET.fromstring(sub).find(
                "{http://www.w3.org/2000/svg}*")
            desc = (el.get("d", "")[:44] if el is not None
                    else "?") if el is not None and el.get("d") else (
                f"{el.tag.rsplit('}', 1)[-1]} "
                f"{' '.join(f'{k}={v}' for k, v in list(el.attrib.items())[:3])}"
                if el is not None else "?")
            print(f"  shape {i}: light={lm} bold={bm} "
                  f"contours={sigs['default'][0]} "
                  f"pts={sum(sigs['default'][1])} :: {desc}")
        print()


if __name__ == "__main__":
    main()
