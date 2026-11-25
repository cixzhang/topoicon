#!/usr/bin/env python3
"""Static delta renders: generated vs master side by side, with the
XOR diff highlighted in a third panel. Used for adjudication and as
the chat-shareable proof renders.

Usage: .venv/bin/python topology/render_deltas.py [name ...]
       (no names: a curated set across categories)
Output: topology/renders/deltas.png (+ deltas.html)
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

CURATED = [
    # Matches / close (proof the rules work)
    "home", "circle-dot", "target", "clock", "diamond",
    # Ambiguous 2-hole (generated CUT, master FILL_ONE)
    "lock", "book", "award",
    # Ambiguous multi (generated SINGLE, master INVERSION)
    "grid-3x3", "aperture", "table",
    # Rule gap: master kept holes
    "film", "book-key", "folder-cog",
    # Redraw: added content / restructure
    "search", "image", "circle-play",
    # Worst-XOR REDRAW_OTHER (fusion / composition cases)
    "stroke-line-join-miter", "stroke-line-cap-butt", "file-input",
    "folder-output", "file-symlink", "face-slightly-smiling-plus",
    "ship", "ruler",
]


def svg_path(d, size=96, fill="black"):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='0 0 24 24'>"
            f"<path d='{d}' fill='{fill}' fill-rule='nonzero'/></svg>")


def svg_diff(master_d, xor_d, size=96):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='0 0 24 24'>"
            f"<path d='{master_d}' fill='#dddddd' fill-rule='nonzero'/>"
            f"<path d='{xor_d}' fill='#d00' fill-rule='nonzero' "
            f"fill-opacity='0.85'/></svg>")


def main():
    names = sys.argv[1:] or CURATED
    data = json.load(open(os.path.join(ROOT, "topology",
                                       "fill-generated.json")))
    recs = data["records"]
    cells = []
    for name in names:
        r = recs.get(name)
        if not r or not r.get("ok"):
            print(f"{name}: no record")
            continue
        gen_sig = f"{r['gen_surfaces']}s/{r['gen_holes']}h"
        mst_sig = (f"{r['master_surfaces']}s/{r['master_holes']}h")
        cells.append(
            f"<div class='cell'><div class='name'>{name}</div>"
            f"<div class='tag'>{r['category']} &middot; "
            f"XOR {r['xor_area']}u&sup2;</div>"
            f"<div class='row'><div>{svg_path(r['gen_path'])}"
            f"<div class='lab'>generated {gen_sig}</div></div>"
            f"<div>{svg_path(r['master_path'])}"
            f"<div class='lab'>master {mst_sig}</div></div>"
            f"<div>{svg_diff(r['master_path'], r['xor_path'])}"
            f"<div class='lab'>diff (red)</div></div>"
            f"</div>"
            f"<div class='detail'>{r['category_detail'] or ''}</div>"
            f"</div>")
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:sans-serif;background:#fff;margin:8px}"
            ".grid{display:flex;flex-wrap:wrap;gap:12px}"
            ".cell{border:1px solid #ccc;padding:6px;width:330px}"
            ".name{font-weight:bold;font-size:13px}"
            ".tag{font-size:11px;color:#b00;margin-bottom:4px}"
            ".row{display:flex;gap:8px}"
            ".lab{font-size:11px;color:#444;text-align:center}"
            ".detail{font-size:11px;color:#444;margin-top:4px}"
            "svg{display:block}</style></head><body><div class='grid'>"
            + "".join(cells) + "</div></body></html>")
    out_html = os.path.join(RENDER_DIR, "deltas.html")
    out_png = os.path.join(RENDER_DIR, "deltas.png")
    with open(out_html, "w") as f:
        f.write(html)
    n = len(cells)
    cols = 3
    rows = (n + cols - 1) // cols
    # Cells are 330px + 14px chrome; 3 across needs 1072px + margins.
    w, h = 1080, rows * 195 + 15
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         f"--window-size={w},{h}", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png} ({w}x{h}), {n} cases")


if __name__ == "__main__":
    main()
