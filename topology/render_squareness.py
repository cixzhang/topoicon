#!/usr/bin/env python3
"""Render the squareness offenders: outline vs generated vs master.

Each row: the original outline (stroke, as drawn), the generated
filled form (sharp outer-boundary corners marked red), the authored
filled master (same marking). Captions carry the sharp-corner counts
(gen / outline / master) and the mechanism label.

Usage: .venv/bin/python topology/render_squareness.py
Output: topology/renders/squareness.html + squareness.png (via
headless Chromium screenshot).
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")

ICONS = [
    ("test-tubes", "CUT exits: 8 new corners; master filled one hole instead (FILL_ONE) — no gap, no corners"),
    ("tablets", "CUT exits: 8 new corners; master cut too and is exactly as square (8) — faithful"),
    ("pyramid", "CUT exits: 4 new corners (apex + base); master filled, 0 new"),
    ("archive", "CUT exits incl. 174 deg needle spikes where the channel exits at a shallow angle"),
    ("axe", "CUT exits: 5 new corners; master filled one hole (FILL_ONE)"),
    ("playing-cards", "CUT exits (silhouette) + diamond-pip dot (interior); master matches the dot, not the cut"),
    ("book-a", "CUT exits + the letter-A counter as a triangular dot (master has the same dot)"),
    ("card-sim", "No cut: the SIM chip grid inverts to rectangular pads — master is squarer still (12 vs 8)"),
]

CELL = 150
SCALE = CELL / 24.0


def outline_inner(name):
    """Inner SVG elements of the original outline icon."""
    svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
    m = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)
    return m.group(1)


def dots(locs, color="#d33", r=0.45):
    """Red dots at sharp corners — in viewBox (24-unit) coordinates."""
    out = []
    for x, y, a in locs:
        out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" '
                   f'r="{r}" fill="{color}"/>')
    return "".join(out)


def panel_svg(inner, size=CELL):
    return (f'<svg width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
            f"{inner}</svg>")


def main():
    gen = json.load(open(os.path.join(
        ROOT, "topology", "fill-generated.json")))["records"]
    sq = json.load(open(os.path.join(
        ROOT, "topology", "squareness.json")))["records"]
    rows = []
    for name, note in ICONS:
        rec = gen[name]
        s = sq[name]
        g, o, m = s["gen"], s["outline"], s["master"]
        out_svg = panel_svg(
            f'<g fill="none" stroke="#111" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">'
            f"{outline_inner(name)}</g>")
        gen_svg = panel_svg(
            f'<path d="{rec["gen_path"]}" fill="#111"/>' +
            dots(g["sharp_locs"]))
        mst_svg = panel_svg(
            f'<path d="{rec["master_path"]}" fill="#111"/>' +
            dots(m["sharp_locs"]))
        rows.append(f"""
    <div class="row">
      <div class="cell"><div class="name">{name}</div>
        <div class="note">{note}</div>
        <div class="counts">sharp corners — gen <b>{g['n_sharp']}</b>
          (sil {g['n_silhouette']} + int {g['n_interior']}) ·
          outline {o['n_sharp']} · master {m['n_sharp']}</div></div>
      <div class="cell">{out_svg}<div class="cap">outline</div></div>
      <div class="cell">{gen_svg}<div class="cap">generated</div></div>
      <div class="cell">{mst_svg}<div class="cap">master</div></div>
    </div>""")
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
body {{ font-family: system-ui, sans-serif; margin: 24px; color: #111; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
.sub {{ color: #555; font-size: 13px; margin-bottom: 16px; }}
.row {{ display: flex; gap: 16px; align-items: flex-start;
        border-top: 1px solid #ddd; padding: 14px 0; }}
.row .cell:first-child {{ width: 300px; flex: none; }}
.name {{ font-weight: 700; font-size: 15px; }}
.note {{ font-size: 12px; color: #444; margin-top: 4px; line-height: 1.4; }}
.counts {{ font-size: 12px; margin-top: 6px; }}
.cap {{ text-align: center; font-size: 12px; color: #555; margin-top: 2px; }}
svg {{ background: #fafafa; border: 1px solid #eee; }}
</style></head><body>
<h1>Squareness — worst cases (outline vs generated vs master)</h1>
<div class="sub">Red dots mark sharp outer-boundary corners (turning angle
&gt; 40&deg;, flattened at 0.02u). The outline is the original stroke icon;
the generated and master panels are the filled forms.</div>
{''.join(rows)}
</body></html>"""
    html_path = os.path.join(ROOT, "topology", "renders",
                             "squareness.html")
    png_path = os.path.join(ROOT, "topology", "renders",
                            "squareness.png")
    with open(html_path, "w") as f:
        f.write(html)
    chrome = os.path.expanduser(
        "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")
    subprocess.run(
        [chrome, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={png_path}",
         "--window-size=980,1730", f"file://{html_path}"],
        check=True, capture_output=True)
    print(f"wrote {html_path} and {png_path}")


if __name__ == "__main__":
    main()
