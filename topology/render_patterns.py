#!/usr/bin/env python3
"""Pattern before/after renders for TOPOLOGY.md §14.

For each of Cindy's four fill patterns, 2-3 example icons: the
OUTLINE form beside the FILLED form, with the pattern's feature
marked in red on the outline (the island / the bridge / the hole)
and the result marked on the filled form (the hole / the gap / the
filled region). A second color (blue) marks the KEPT hole in
pattern-4 examples.

Usage: .venv/bin/python topology/render_patterns.py
Output: topology/renders/patterns.png (+ patterns.html)
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from fill_rules import (  # noqa: E402
    decompose_form, OUTLINE_DIR, EXTENDED_DIR, path_area)
from fill_generate import path_to_svg_d  # noqa: E402
import pathops  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

SIZE = 120


def poly_d(poly):
    if not poly:
        return ""
    pts = [f"{x:.2f},{y:.2f}" for x, y in poly]
    return "M" + " L".join(pts) + " Z"


def svg_panels(panels):
    """panels: list of (label, inner_svg)."""
    out = []
    for label, inner in panels:
        out.append(
            f"<div><svg xmlns='http://www.w3.org/2000/svg' width='{SIZE}' "
            f"height='{SIZE}' viewBox='0 0 24 24'>{inner}</svg>"
            f"<div class='lab'>{label}</div></div>")
    return "".join(out)


def ink(d, fill="#111"):
    return f"<path d='{d}' fill='{fill}' fill-rule='nonzero'/>"

# ---------------------------------------------------------------- P1
# Islands become holes. Outline: island outer region in red.
# Filled: the island's hole (the void where the island was) in red.

def p1_case(name, island_idx=None):
    o = decompose_form(open(os.path.join(OUTLINE_DIR, name + ".svg")).read())
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         name + "-filled.svg")).read())
    islands = [s for s in o["surfaces"] if s["depth"] >= 2]
    if island_idx is not None:
        islands = [islands[island_idx]]
    o_d = path_to_svg_d(o["union"])
    m_d = path_to_svg_d(m["union"])
    left = ink(o_d)
    right = ink(m_d)
    for isl in islands:
        isl_d = poly_d(isl["outer_poly"])
        left += (f"<path d='{isl_d}' fill='#d00' fill-opacity='0.55'/>")
        # The filled hole corresponding to this island: the filled
        # hole overlapping the island's outer region most.
        best, best_ov = None, 0.0
        for s in m["surfaces"]:
            for h in s["holes"]:
                ov = path_area(pathops.op(h["path"], isl["outer_path"],
                                          pathops.PathOp.INTERSECTION))
                if ov > best_ov:
                    best, best_ov = h, ov
        if best:
            right += (f"<path d='{poly_d(best['poly'])}' fill='#d00' "
                      f"fill-opacity='0.55'/>")
    return svg_panels([("outline — island in red", left),
                       ("filled — island is now a hole", right)])


# ---------------------------------------------------------------- P2
# Bridge cut. Outline: the bridge segment (closest pair between the
# two holes) as a red line. Filled: the same segment (the gap).

def p2_case(name, surf_idx=0):
    o = decompose_form(open(os.path.join(OUTLINE_DIR, name + ".svg")).read())
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         name + "-filled.svg")).read())
    s = [x for x in o["surfaces"] if x["depth"] == 0][surf_idx]
    h0, h1 = s["holes"][0], s["holes"][1]
    # Closest pair of vertices between the two hole polygons.
    best = None
    for a in h0["poly"]:
        for b in h1["poly"]:
            d = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            if best is None or d < best[0]:
                best = (d, a, b)
    _, a, b = best
    line = (f"<line x1='{a[0]:.2f}' y1='{a[1]:.2f}' "
            f"x2='{b[0]:.2f}' y2='{b[1]:.2f}' stroke='#d00' "
            f"stroke-width='0.7' stroke-linecap='round'/>")
    o_d = path_to_svg_d(o["union"])
    m_d = path_to_svg_d(m["union"])
    left = ink(o_d) + line
    right = ink(m_d) + line
    return svg_panels([("outline — ink bridge in red", left),
                       ("filled — bridge is now a gap", right)])


# ---------------------------------------------------------------- P3
# Hole loss. Outline: the hole region in red. Filled: the former
# hole region outlined (dashed red) on the solid disc.

def p3_case(name, surf_idx=0):
    o = decompose_form(open(os.path.join(OUTLINE_DIR, name + ".svg")).read())
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         name + "-filled.svg")).read())
    s = [x for x in o["surfaces"] if x["depth"] == 0][surf_idx]
    hole_d = poly_d(s["holes"][0]["poly"])
    o_d = path_to_svg_d(o["union"])
    m_d = path_to_svg_d(m["union"])
    left = ink(o_d) + (f"<path d='{hole_d}' fill='#d00' "
                       f"fill-opacity='0.55'/>")
    right = (ink(m_d) + f"<path d='{hole_d}' fill='none' "
             f"stroke='#d00' stroke-width='0.4' stroke-dasharray='1 0.7'/>")
    return svg_panels([("outline — hole in red", left),
                       ("filled — hole gone (dashed = was here)", right)])


# ---------------------------------------------------------------- P4
# Fill one hole. Outline: the filled hole in red, the kept hole in
# blue. Filled: the kept hole in blue, the filled hole dashed red.

def p4_case(name, surf_idx=0):
    o = decompose_form(open(os.path.join(OUTLINE_DIR, name + ".svg")).read())
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         name + "-filled.svg")).read())
    s = [x for x in o["surfaces"] if x["depth"] == 0][surf_idx]
    # The kept hole is the one surviving in the filled form; the
    # other one filled. (Determined geometrically, not by index.)
    scored = []
    for h in s["holes"]:
        surv = 0.0
        for ms in m["surfaces"]:
            for mh in ms["holes"]:
                surv += path_area(pathops.op(h["path"], mh["path"],
                                             pathops.PathOp.INTERSECTION))
        scored.append((surv / max(h["area"], 1e-9), h))
    scored.sort(key=lambda t: t[0])
    fh = scored[0][1]  # filled (lowest survival)
    kh = scored[1][1]  # kept (highest survival)
    fh_d = poly_d(fh["poly"])
    kh_d = poly_d(kh["poly"])
    o_d = path_to_svg_d(o["union"])
    m_d = path_to_svg_d(m["union"])
    left = (ink(o_d)
            + f"<path d='{fh_d}' fill='#d00' fill-opacity='0.55'/>"
            + f"<path d='{kh_d}' fill='#2456d6' fill-opacity='0.55'/>")
    right = (ink(m_d)
             + f"<path d='{kh_d}' fill='#2456d6' fill-opacity='0.55'/>"
             + f"<path d='{fh_d}' fill='none' stroke='#d00' "
             f"stroke-width='0.4' stroke-dasharray='1 0.7'/>")
    return svg_panels([("outline — red fills, blue stays", left),
                       ("filled — blue hole kept", right)])


CASES = [
    ("Pattern 1 — islands become holes (99.0% hit)",
     [("circle-dot — the dot island becomes the hole",
       lambda: p1_case("circle-dot", 0)),
      ("target — the rings invert recursively",
       lambda: p1_case("target", 0)),
      ("app-window-mac — three dot islands become three holes",
       lambda: p1_case("app-window-mac"))]),
    ("Pattern 2 — the bridge inverts to a gap (39.4% cut)",
     [("home — the door/attic bridge becomes the gap",
       lambda: p2_case("home")),
      ("mail — the envelope bridge becomes the gap",
       lambda: p2_case("mail")),
      ("calendar — the bridge between the two voids",
       lambda: p2_case("calendar"))]),
    ("Pattern 3 — single-hole surfaces lose the hole (93.0% fill)",
     [("heart — the donut becomes a disc",
       lambda: p3_case("heart")),
      ("circle — the ring becomes a disc",
       lambda: p3_case("circle")),
      ("star — the star ring becomes solid",
       lambda: p3_case("star"))]),
    ("Pattern 4 — two-hole surfaces fill one hole (37.3%)",
     [("lock — the body void fills, the shackle void stays",
       lambda: p4_case("lock")),
      ("book — the big void fills, the spine gap stays",
       lambda: p4_case("book"))]),
]


def main():
    sections = []
    for title, cases in CASES:
        rows = []
        for caption, fn in cases:
            try:
                panels = fn()
            except Exception as e:
                panels = f"<div class='err'>failed: {e}</div>"
            rows.append(f"<div class='case'><div class='cap'>{caption}"
                        f"</div><div class='row'>{panels}</div></div>")
        sections.append(f"<h2>{title}</h2>" + "".join(rows))
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:sans-serif;background:#fff;margin:16px}"
            "h1{font-size:18px}h2{font-size:15px;margin-top:28px;"
            "border-bottom:1px solid #ccc;padding-bottom:4px}"
            ".case{margin:12px 0}.cap{font-size:13px;font-weight:bold;"
            "margin-bottom:4px}.row{display:flex;gap:24px}"
            ".lab{font-size:12px;color:#444;text-align:center}"
            ".err{color:#b00;font-size:12px}</style></head><body>"
            "<h1>Cindy's four fill patterns — before / after</h1>"
            + "".join(sections) + "</body></html>")
    out_html = os.path.join(RENDER_DIR, "patterns.html")
    out_png = os.path.join(RENDER_DIR, "patterns.png")
    with open(out_html, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=640,2130", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
