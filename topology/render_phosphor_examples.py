#!/usr/bin/env python3
"""Render Phosphor example cases: regular beside duotone (wash blue)
beside fill beside a wash-analysis panel (ink gray, washed holes
green, unwashed holes orange, visible wash outside holes blue).

Examples: heart (hole-wash), eye (background wash — the opposite of
Lucide's eye), brain (bridge-cutout fill), arrow-down (new-region
wash on an R=1 icon), check (plate wash + shrunken line), chalkboard
(partial-hole wash — the one non-binary case).

Output: topology/phosphor-examples.html +
topology/renders/phosphor-examples.png (headless Chromium screenshot,
same pattern as render_duotone_examples.py).
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from analyze_duotone import parea, safe_op
from analyze_phosphor import (DUO_DIR, FILL_DIR, REGULAR_DIR,
                              convert_scaled, region_from_els_scaled,
                              split_duotone_phosphor)
from build_font import union_paths
from convert import pathops_to_d
from topology import decompose

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

EXAMPLES = ["heart", "eye", "brain", "arrow-down", "check", "chalkboard"]
TITLES = {
    "heart": "heart — hole-wash (1 surface, 1 hole; wash = the hole)",
    "eye": ("eye — background wash (washes the big eye hole, not the "
            "pupil — the opposite of Lucide's eye)"),
    "brain": ("brain — bridge-cutout fill (hemispheres split at the "
              "bridge; duotone washes both holes)"),
    "arrow-down": ("arrow-down — new-region wash (R=1: the wash closes "
                   "the arrowhead triangle)"),
    "check": ("check — plate wash (rounded-rect plate behind the mark; "
              "line shrunk to sit on it)"),
    "chalkboard": ("chalkboard — partial-hole wash (the one non-binary "
                   "case: 58% of the board hole)"),
}
SIZE = 150


def raw_panel(path):
    return open(path).read()


def duotone_panel(name):
    """Rebuilt duotone SVG: wash in blue, line in black (actual paths;
    Phosphor lines are filled shapes, not strokes)."""
    svg_text = open(os.path.join(DUO_DIR, name + "-duotone.svg")).read()
    wash_els, line_els, _info, _ra = split_duotone_phosphor(svg_text)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" '
             'viewBox="0 0 256 256">']
    for el in wash_els:
        d = el.get("d")
        if d:
            parts.append(f'<path d="{d}" fill="#2563eb" opacity="0.45"/>')
    for el in line_els:
        d = el.get("d")
        if d:
            parts.append(f'<path d="{d}" fill="#111111"/>')
    parts.append("</svg>")
    return "".join(parts)


def analysis_panel(name, mapping):
    """Ink gray, washed voids green, unwashed voids orange, visible
    wash outside holes blue. Geometry in 24-unit space."""
    regular_svg = open(os.path.join(REGULAR_DIR, name + ".svg")).read()
    conv = convert_scaled(regular_svg)
    ink, _ = union_paths(conv["paths"])
    surfaces, _ = decompose(ink)
    contours = list(ink.contours)
    island_outers = [contours[s["outer"]] for s in surfaces
                     if s["depth"] > 0]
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
    # Visible wash outside strict voids (the new-region part).
    duo_svg = open(os.path.join(DUO_DIR, name + "-duotone.svg")).read()
    w_els, l_els, _info, ra = split_duotone_phosphor(duo_svg)
    wash = region_from_els_scaled(w_els, ra)
    line = region_from_els_scaled(l_els, ra)
    vis = safe_op(wash, line, pathops.PathOp.DIFFERENCE) \
        if line is not None else safe_op(
            wash, ink, pathops.PathOp.DIFFERENCE)
    h_strict = None
    for v in voids:
        h_strict = safe_op(h_strict, v, pathops.PathOp.UNION)
    outside = safe_op(vis, h_strict, pathops.PathOp.DIFFERENCE) \
        if h_strict is not None else vis
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">']
    parts.append(f'<path d="{pathops_to_d(ink)}" fill="#d4d4d4"'
                 ' fill-rule="nonzero"/>')
    for v in washed:
        parts.append(f'<path d="{pathops_to_d(v)}" fill="#16a34a"'
                     ' fill-opacity="0.85"/>')
    for v in unwashed:
        parts.append(f'<path d="{pathops_to_d(v)}" fill="#ea580c"'
                     ' fill-opacity="0.85"/>')
    if outside is not None and parea(outside) > 0.01:
        parts.append(f'<path d="{pathops_to_d(outside)}" fill="#2563eb"'
                     ' fill-opacity="0.55"/>')
    parts.append("</svg>")
    return "".join(parts)


def fill_summary(name, fill_data):
    r = fill_data["records"][name]
    if not r.get("ok"):
        return f"fill: {r['failure']}"
    o, f = r["outline"], r["filled"]
    bits = [f"{o['surface_count']}→{f['surface_count']} surf",
            f"{o['total_holes']}→{f['total_holes']} holes"]
    for t in r["two_hole"]:
        bits.append(f"2-hole: {t['outcome']} "
                    f"(bridge {t['bridge_width']}, "
                    f"gap {t['gap_width']})")
    for o1 in r["one_hole"]:
        bits.append(f"1-hole: {o1['verdict']}")
    for i in r["islands"]:
        bits.append(f"island: {i['verdict']}")
    return "fill: " + "; ".join(bits)


def main():
    duo = json.load(open(os.path.join(
        ROOT, "topology", "phosphor-duotone-mapping.json")))
    recs = duo["records"]
    fill_data = json.load(open(os.path.join(
        ROOT, "topology", "phosphor-fill-rules-data.json")))
    css = """
      body { font-family: -apple-system, Helvetica, Arial, sans-serif;
             margin: 0; padding: 24px 28px; color: #111; background: #fff; }
      h1 { font-size: 20px; margin: 0 0 4px; }
      .sub { color: #555; font-size: 13px; margin-bottom: 20px;
             max-width: 1100px; }
      .case { border-top: 1px solid #ddd; padding: 16px 0 20px; }
      .case h2 { font-size: 16px; margin: 0 0 4px; }
      .stats { font-size: 12px; color: #555; margin-bottom: 10px; }
      .row { display: flex; gap: 24px; }
      .panel { text-align: center; color: #111; }
      .panel svg { width: 150px; height: 150px; }
      .cap { font-size: 12px; color: #555; margin-top: 4px; }
      .legend { font-size: 12px; color: #555; margin-top: 14px; }
      .sw { display: inline-block; width: 10px; height: 10px;
            margin: 0 3px -1px 10px; }
    """
    rows = []
    for name in EXAMPLES:
        r = recs[name]
        stats = (f"{r['surface_count']} surface(s) · {r['total_holes']} "
                 f"hole(s) · R={r['regions']} · wash class: "
                 f"{r['wash_class']} · washed {r['washed_holes']}/"
                 f"{r['total_holes']} · best rule: {r['best_rule']} "
                 f"(XOR {r['best_rule_score']})")
        if r["line_xor_rel"] is not None and r["line_xor_rel"] > 0.01:
            stats += f" · line redrawn (XOR {r['line_xor_rel']})"
        stats += "<br>" + fill_summary(name, fill_data)
        rows.append(f"""
      <div class="case"><h2>{TITLES[name]}</h2>
      <div class="stats">{stats}</div>
      <div class="row">
        <div class="panel">{raw_panel(os.path.join(REGULAR_DIR, name + '.svg'))}
          <div class="cap">regular</div></div>
        <div class="panel">{duotone_panel(name)}
          <div class="cap">duotone as designed (wash blue)</div></div>
        <div class="panel">{raw_panel(os.path.join(FILL_DIR, name + '-fill.svg'))}
          <div class="cap">fill as designed</div></div>
        <div class="panel">{analysis_panel(name, r)}
          <div class="cap">wash analysis</div></div>
      </div></div>""")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
      <style>{css}</style></head><body>
      <h1>Phosphor — duotone wash and fill, six cases</h1>
      <div class="sub">Regular beside duotone (wash in blue) beside
      fill beside the wash analysis (ink gray, washed holes green,
      unwashed holes orange, visible wash outside holes blue). The
      wash is a separately drawn layer in Phosphor — never a filled
      copy of an outline path — and on open shapes it closes implied
      regions (arrow-down's triangle) or sits behind the mark as a
      plate (check).</div>
      {''.join(rows)}
      <div class="legend">Wash shown in blue at 0.45 opacity for
      legibility; the real wash is currentColor at 0.2.
      <span class="sw" style="background:#16a34a"></span>washed hole
      <span class="sw" style="background:#ea580c"></span>unwashed hole
      <span class="sw" style="background:#2563eb"></span>wash outside holes
      <span class="sw" style="background:#d4d4d4"></span>ink</div>
      </body></html>"""
    out_html = os.path.join(ROOT, "topology", "phosphor-examples.html")
    with open(out_html, "w") as f:
        f.write(html)
    out_png = os.path.join(ROOT, "topology", "renders",
                           "phosphor-examples.png")
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=1250,1950", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_html}")
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
