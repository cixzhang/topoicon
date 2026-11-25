#!/usr/bin/env python3
"""Build topology/fill-compare.html: the generated-vs-master viewer.

Reads topology/fill-generated.json, slims each record to the fields
the viewer needs (rounding path coordinates to 1 decimal — sub-pixel
at the 96px render size), and embeds the data into
topology/fill_compare_template.html.

Usage: .venv/bin/python topology/build_fill_compare.py
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
NUM = re.compile(r"-?\d+\.\d+")


def slim_path(d):
    """Round all coordinates in an SVG path string to 1 decimal."""
    def fmt(m):
        v = round(float(m.group(0)), 1)
        return str(int(v)) if v == int(v) else f"{v:.1f}"
    return NUM.sub(fmt, d or "")


def outline_inner(name):
    """The inner markup of the original outline SVG (the stroke
    elements, without the <svg> wrapper). The template re-wraps it
    with the original presentation attributes (fill none, stroke
    #111, width 2, round caps/joins)."""
    path = os.path.join(OUTLINE_DIR, name + ".svg")
    try:
        svg = open(path).read()
    except OSError:
        return ""
    m = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)
    return slim_path(m.group(1).strip()) if m else ""


def main():
    data = json.load(open(os.path.join(ROOT, "topology",
                                       "fill-generated.json")))
    recs = []
    for name, r in sorted(data["records"].items()):
        if not r.get("ok"):
            continue
        recs.append({
            "n": name,
            "c": r["category"],
            "d": r["category_detail"] or "",
            "x": r["xor_area"],
            "sm": 1 if r["struct_match"] else 0,
            "gs": r["gen_surfaces"],
            "gh": r["gen_holes"],
            "ms": r["master_surfaces"],
            "mh": r["master_holes"],
            "g": slim_path(r["gen_path"]),
            "m": slim_path(r["master_path"]),
            "xp": slim_path(r["xor_path"]),
            "o": outline_inner(name),
        })
    blob = json.dumps(recs, separators=(",", ":"))
    tpl = open(os.path.join(ROOT, "topology",
                            "fill_compare_template.html")).read()
    out = tpl.replace("__DATA__", blob)
    out_path = os.path.join(ROOT, "topology", "fill-compare.html")
    with open(out_path, "w") as f:
        f.write(out)
    print(f"wrote {out_path} ({os.path.getsize(out_path)/1e6:.1f} MB, "
          f"{len(recs)} icons)")


if __name__ == "__main__":
    main()
