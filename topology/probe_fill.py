#!/usr/bin/env python3
"""Probe: render outline vs filled side by side for key icons, plus
their decomposition counts. Informs the fill-rule test definitions
before the full-corpus run.

Usage: .venv/bin/python topology/probe_fill.py
Output: topology/renders/probe-fill.png (+ probe-fill.html)
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from topology import analyze_icon

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NAMES = ["home", "circle-dot", "target", "eye", "film", "aperture",
         "search", "heart", "circle", "settings", "alarm-clock",
         "app-window-mac", "activity", "x", "minus", "check", "plus",
         "arrow-right", "badge-check", "disc-2", "ship-wheel",
         "grid-3x3", "calendar", "clock", "user", "lock", "mail",
         "camera", "music", "star", "sun", "moon"]


def svg_inner(svg_text, size=96):
    """Inner markup of a Lucide SVG, re-wrapped at `size` px."""
    import re
    m = re.search(r"<svg[^>]*>(.*)</svg>\s*$", svg_text, re.DOTALL)
    inner = m.group(1).strip()
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='0 0 24 24' fill='none' "
            f"stroke='black' stroke-width='2' stroke-linecap='round' "
            f"stroke-linejoin='round'>{inner}</svg>")


def main():
    topo = json.load(open(os.path.join(ROOT, "dist", "topology.json")))
    cells = []
    for name in NAMES:
        o_path = os.path.join(OUTLINE_DIR, name + ".svg")
        f_path = os.path.join(EXTENDED_DIR, name + "-filled.svg")
        if not os.path.exists(f_path):
            print(f"{name}: NO FILLED VARIANT")
            continue
        o_svg = open(o_path).read()
        f_svg = open(f_path).read()
        o_rec = topo["records"].get(name, {})
        f_rec = analyze_icon(name, f_svg)
        o_sig = (f"{o_rec.get('surface_count')}s/"
                 f"{o_rec.get('total_holes')}h" if o_rec else "?")
        if f_rec.get("ok"):
            f_sig = (f"{f_rec['surface_count']}s/"
                     f"{f_rec['total_holes']}h")
            f_detail = " ".join(
                f"[{s['holes']}h]" for s in f_rec["surfaces"])
        else:
            f_sig = "FAIL " + str(f_rec.get("failure"))
            f_detail = ""
        o_detail = " ".join(
            f"[{s['holes']}h{'/isl' if s['depth'] > 0 else ''}]"
            for s in o_rec.get("surfaces", []))
        print(f"{name}: outline {o_sig} {o_detail}  ->  "
              f"filled {f_sig} {f_detail}")
        cells.append(
            f"<div class='cell'><div class='name'>{name}</div>"
            f"<div class='row'><div>{svg_inner(o_svg)}"
            f"<div class='lab'>outline {o_sig}<br>{o_detail}</div></div>"
            f"<div>{svg_inner(f_svg)}"
            f"<div class='lab'>filled {f_sig}<br>{f_detail}</div></div>"
            f"</div></div>")
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:sans-serif;background:#fff;margin:8px}"
            ".grid{display:flex;flex-wrap:wrap;gap:12px}"
            ".cell{border:1px solid #ccc;padding:6px;width:230px}"
            ".name{font-weight:bold;font-size:13px;margin-bottom:4px}"
            ".row{display:flex;gap:8px}"
            ".lab{font-size:11px;color:#444;text-align:center}"
            "svg{display:block}</style></head><body><div class='grid'>"
            + "".join(cells) + "</div></body></html>")
    out_html = os.path.join(RENDER_DIR, "probe-fill.html")
    out_png = os.path.join(RENDER_DIR, "probe-fill.png")
    with open(out_html, "w") as f:
        f.write(html)
    n = len(cells)
    cols = 5
    rows = (n + cols - 1) // cols
    w, h = cols * 250, rows * 175
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         f"--window-size={w},{h}", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png} ({w}x{h})")


if __name__ == "__main__":
    main()
