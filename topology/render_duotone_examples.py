#!/usr/bin/env python3
"""Render duotone example cases: outline beside duotone beside a wash
analysis panel (ink gray, washed holes green, unwashed holes orange).

Examples: eye (multi-surface split, accent wash), heart (hole-wash,
single surface), aperture (single-surface counterexample, 7 holes),
ad (strict-void showcase: wash = largest void with island cutouts).

Output: topology/duotone-examples.html + topology/renders/duotone-examples.png
(screenshot via headless Chromium, same pattern as render_demo_strips.py).
"""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from analyze_duotone import parea, safe_op, split_duotone, union_many
from build_font import union_paths
from convert import convert_svg, pathops_to_d
from topology import decompose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
DUO_DIR = os.path.join(ROOT, "node_modules", "lucide-extended-static",
                       "icons")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

EXAMPLES = ["eye", "heart", "aperture", "ad"]
TITLES = {
    "eye": "eye — multi-surface split (wash picks the pupil)",
    "heart": "heart — hole-wash (single surface, wash = the hole)",
    "aperture": "aperture — single-surface counterexample (7 holes)",
    "ad": "ad — strict void (wash = largest hole minus islands)",
}
SIZE = 170


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def outline_panel(name):
    svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
    # Strip the xml declaration if any; CSS scales the svg element.
    return svg


def duotone_panel(name):
    """Rebuilt duotone SVG: wash in blue, line in black (actual paths)."""
    svg_text = open(os.path.join(DUO_DIR, name + "-duotone.svg")).read()
    wash_els, line_els, wash_info = split_duotone(svg_text)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">']
    for el, info in zip(wash_els, wash_info):
        d = el.get("d")
        if not d:
            continue
        fr = (f' fill-rule="{info["fill_rule"]}"'
              if info["fill_rule"] else "")
        parts.append(f'<path d="{d}" fill="#2563eb" opacity="0.45"{fr}/>')
    for el in line_els:
        d = el.get("d")
        if not d:
            continue
        parts.append(
            f'<path d="{d}" fill="none" stroke="#111111" stroke-width="2"'
            ' stroke-linecap="round" stroke-linejoin="round"/>')
    parts.append("</svg>")
    return "".join(parts)


def analysis_panel(name, mapping):
    """Ink gray, washed voids green, unwashed voids orange."""
    outline_svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
    conv = convert_svg(outline_svg)
    ink, _ = union_paths(conv["paths"])
    surfaces, _ = decompose(ink)
    contours = list(ink.contours)
    island_outers = [contours[s["outer"]] for s in surfaces
                     if s["depth"] > 0]
    # Hole voids in decompose order (same order as mapping hole_coverages).
    voids = []
    for s in surfaces:
        for h in s["holes"]:
            hp = contours[h]
            strict = hp
            for io in island_outers:
                ipts = list(io.contours)[0].points
                if ipts and hp.contains(ipts[0]):
                    strict = safe_op(strict, io,
                                     pathops.PathOp.DIFFERENCE)
            voids.append(strict)
    cov = mapping["hole_coverages"]
    washed = [v for v, c in zip(voids, cov) if c["coverage"] >= 0.9]
    unwashed = [v for v, c in zip(voids, cov) if c["coverage"] < 0.9]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">']
    parts.append(f'<path d="{pathops_to_d(ink)}" fill="#d4d4d4"'
                 ' fill-rule="nonzero"/>')
    for v in washed:
        parts.append(f'<path d="{pathops_to_d(v)}" fill="#16a34a"'
                     ' fill-opacity="0.85"/>')
    for v in unwashed:
        parts.append(f'<path d="{pathops_to_d(v)}" fill="#ea580c"'
                     ' fill-opacity="0.85"/>')
    parts.append("</svg>")
    return "".join(parts)


def main():
    mapping = json.load(open(os.path.join(ROOT, "topology",
                                          "duotone-mapping.json")))
    recs = mapping["records"]
    css = """
      body { font-family: -apple-system, Helvetica, Arial, sans-serif;
             margin: 0; padding: 24px 28px; color: #111; background: #fff; }
      h1 { font-size: 20px; margin: 0 0 4px; }
      .sub { color: #555; font-size: 13px; margin-bottom: 20px; }
      .case { border-top: 1px solid #ddd; padding: 16px 0 20px; }
      .case h2 { font-size: 16px; margin: 0 0 4px; }
      .stats { font-size: 12px; color: #555; margin-bottom: 10px; }
      .row { display: flex; gap: 28px; }
      .panel { text-align: center; }
      .panel svg { width: 170px; height: 170px; }
      .cap { font-size: 12px; color: #555; margin-top: 4px; }
      .legend { font-size: 12px; color: #555; margin-top: 14px; }
      .sw { display: inline-block; width: 10px; height: 10px;
            margin: 0 3px -1px 10px; }
    """
    rows = []
    for name in EXAMPLES:
        r = recs[name]
        stats = (f"{r['surface_count']} surface(s) · {r['total_holes']} "
                 f"hole(s) · washed {r['washed_holes']}/{r['total_holes']} "
                 f"· wash class: {r['wash_class']} · best rule: "
                 f"{r['best_rule']} (XOR {r['best_rule_score']})")
        rows.append(f"""
      <div class="case"><h2>{TITLES[name]}</h2>
      <div class="stats">{stats}</div>
      <div class="row">
        <div class="panel">{outline_panel(name)}
          <div class="cap">outline (lucide-static)</div></div>
        <div class="panel">{duotone_panel(name)}
          <div class="cap">duotone as designed (wash blue)</div></div>
        <div class="panel">{analysis_panel(name, r)}
          <div class="cap">wash analysis</div></div>
      </div></div>""")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
      <style>{css}</style></head><body>
      <h1>Duotone — where the wash comes from</h1>
      <div class="sub">Four representative cases. In the analysis panel:
      ink is gray, washed holes are green, unwashed holes are orange.
      The wash is always a union of whole hole voids — never a partial
      hole, never a whole surface.</div>
      {''.join(rows)}
      <div class="legend">Wash shown in blue at 0.45 opacity for
      legibility; the real wash is currentColor at 0.15.
      <span class="sw" style="background:#16a34a"></span>washed hole
      <span class="sw" style="background:#ea580c"></span>unwashed hole
      <span class="sw" style="background:#d4d4d4"></span>ink</div>
      </body></html>"""
    out_html = os.path.join(ROOT, "topology", "duotone-examples.html")
    with open(out_html, "w") as f:
        f.write(html)
    out_png = os.path.join(ROOT, "topology", "renders",
                           "duotone-examples.png")
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=1200,1250", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_html}")
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
