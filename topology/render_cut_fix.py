#!/usr/bin/env python3
"""Before/after render for the jagged-cutout fix (TOPOLOGY.md §14).

Compares the OLD cut channel (union of 12-gon discs along raw
midline samples) with the NEW one (smoothed midline stroked to a
2u capsule, round caps/joins), zoomed on home's bridge cut, plus
bacon full-icon (the chaining fix: the old channel never severed
it, the new one does).

Needs topology/fill_generate_before.py (the reconstructed old
generator) alongside fill_generate.py.

Usage: .venv/bin/python topology/render_cut_fix.py
Output: topology/renders/cut-fix.png (+ cut-fix.html)
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

import fill_generate as new_gen
import fill_generate_before as old_gen
from fill_rules import decompose_form, OUTLINE_DIR
from topology import flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")


def vertex_dots(path, r=0.06, fill="#d00"):
    """Red dots at the flattened boundary vertices of a path."""
    out = []
    for c in path.contours:
        for x, y in flatten_contour(c, 0.05):
            out.append(f"<circle cx='{x:.2f}' cy='{y:.2f}' r='{r}' "
                       f"fill='{fill}'/>")
    return "".join(out)


def zoom_panel(inner, viewbox, size):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='{viewbox}'>{inner}</svg>")


def grid_lines(cx, cy, half, step=1.0):
    out = ""
    n = int(half / step)
    for i in range(-n, n + 1):
        x, y = cx + i * step, cy + i * step
        out += (f"<line x1='{x:.2f}' y1='{cy-half:.2f}' x2='{x:.2f}' "
                f"y2='{cy+half:.2f}' stroke='#eee' stroke-width='0.02'/>")
        out += (f"<line x1='{cx-half:.2f}' y1='{y:.2f}' "
                f"x2='{cx+half:.2f}' y2='{y:.2f}' stroke='#eee' "
                f"stroke-width='0.02'/>")
    return out


def cut_parts(name):
    """(old channel, new channel, old generated, new generated)."""
    o = decompose_form(open(os.path.join(OUTLINE_DIR, name + ".svg")).read())
    s2 = [x for x in o["surfaces"] if x["depth"] == 0
          and len(x["holes"]) == 2][0]
    h1, h2 = s2["holes"]
    ch_old = old_gen.cut_channel(h1["poly"], h2["poly"],
                                 s2["outer_poly"])
    ch_new = new_gen.cut_channel(h1["poly"], h2["poly"],
                                 s2["outer_poly"])
    gen_old, _ = old_gen.generate(o)
    gen_new, _ = new_gen.generate(o)
    return ch_old, ch_new, gen_old, gen_new


def main():
    ch_old, ch_new, gen_old, gen_new = cut_parts("home")
    cb = ch_new.bounds
    cx, cy = (cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2
    half = 4.0
    vb = f"{cx-half:.2f} {cy-half:.2f} {2*half:.2f} {2*half:.2f}"
    size = 560
    grid = grid_lines(cx, cy, half)
    d = new_gen.path_to_svg_d
    row1 = [
        ("BEFORE — generated (12-gon disc channel)",
         grid + f"<path d='{d(gen_old)}' fill='#111' "
         f"fill-rule='nonzero'/>"),
        ("AFTER — generated (stroked capsule channel)",
         grid + f"<path d='{d(gen_new)}' fill='#111' "
         f"fill-rule='nonzero'/>"),
        ("BEFORE — channel alone (red = vertices)",
         grid + f"<path d='{d(ch_old)}' fill='#f88' "
         f"fill-rule='nonzero'/>" + vertex_dots(ch_old)),
        ("AFTER — channel alone (red = vertices)",
         grid + f"<path d='{d(ch_new)}' fill='#f88' "
         f"fill-rule='nonzero'/>" + vertex_dots(ch_new)),
    ]
    _, _, b_old, b_new = cut_parts("bacon")
    row2 = [
        ("BEFORE — bacon generated (1 surface, cut never severed)",
         f"<path d='{d(b_old)}' fill='#111' fill-rule='nonzero'/>"),
        ("AFTER — bacon generated (2 surfaces, severs like the master)",
         f"<path d='{d(b_new)}' fill='#111' fill-rule='nonzero'/>"),
    ]
    css = ("body{font-family:system-ui,sans-serif;margin:0;padding:20px;"
           "background:#fff;color:#111}h1{font-size:19px}h2{font-size:15px;"
           "margin:22px 0 6px}.row{display:flex;gap:16px;flex-wrap:wrap}"
           ".cell{text-align:center;font-size:12px;color:#555}"
           ".cell svg{border:1px solid #ddd}")
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>{css}</style></head><body>"
            f"<h1>Cutout fix — before / after</h1>"
            f"<h2>home — bridge cut, zoomed (~70px per unit, 1u grid)</h2>"
            f"<div class='row'>" +
            "".join(f"<div class='cell'>{zoom_panel(inner, vb, size)}"
                    f"<div>{label}</div></div>"
                    for label, inner in row1) +
            f"</div><h2>bacon — the chaining fix (full icon)</h2>"
            f"<div class='row'>" +
            "".join(f"<div class='cell'>{zoom_panel(inner, '0 0 24 24', 300)}"
                    f"<div>{label}</div></div>"
                    for label, inner in row2) +
            f"</div></body></html>")
    out_html = os.path.join(RENDER_DIR, "cut-fix.html")
    out_png = os.path.join(RENDER_DIR, "cut-fix.png")
    with open(out_html, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=2400,1600", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
