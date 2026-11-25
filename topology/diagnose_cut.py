#!/usr/bin/env python3
"""Diagnose the jagged cutout in the fill generator (TOPOLOGY.md §14).

Cindy: "The cut out we're using seems really jagged and not smooth."

Measures the GEOMETRY (not the rasterization):
  1. home's bridge CUT: the cut channel is a union of 12-gon discs
     (r=1u) at raw midline samples. Measure the midline zigzag
     (perpendicular deviation of each sample from its neighbours'
     line), the disc faceting (12-gon sagitta), and the turning
     angles along the channel boundary.
  2. circle-dot's hole cutout: the island->hole boundary in the
     generated form — is it curve-smooth (pathops curves preserved)
     or flattened?

Renders zoomed crops at ~100px/u so the jaggedness (or lack of it)
is visible: topology/renders/cut-diagnosis.png.

Usage: .venv/bin/python topology/diagnose_cut.py
"""
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

import pathops

from fill_generate import (CUT_HALF_WIDTH, cut_channel, disc_path,
                           generate, path_to_svg_d, _subsample,
                           _midline_chain, _extend_to_boundary, op_paths)
from fill_rules import decompose_form, OUTLINE_DIR, EXTENDED_DIR
from topology import flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")


def perp_dev(a, b, c):
    """Perpendicular distance of b from the line through a and c."""
    vx, vy = c[0] - a[0], c[1] - a[1]
    n = math.hypot(vx, vy)
    if n < 1e-9:
        return 0.0
    return abs((b[0] - a[0]) * vy - (b[1] - a[1]) * vx) / n


def turning_angles(poly):
    """Turning angle (degrees) at each vertex of a polyline."""
    out = []
    n = len(poly)
    for i in range(1, n - 1):
        ax, ay = poly[i][0] - poly[i - 1][0], poly[i][1] - poly[i - 1][1]
        bx, by = poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1]
        na, nb = math.hypot(ax, ay), math.hypot(bx, by)
        if na < 1e-9 or nb < 1e-9:
            continue
        cosang = max(-1.0, min(1.0, (ax * bx + ay * by) / (na * nb)))
        out.append(math.degrees(math.acos(cosang)))
    return out


def midline_samples(h1_poly, h2_poly):
    """Replicate cut_channel's sampling to expose the disc centers."""
    a = _subsample(h1_poly)
    b = _subsample(h2_poly)
    pairs = []
    min_d2 = float("inf")
    for p in a:
        best, best_d = None, float("inf")
        for q in b:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = q, d
        pairs.append((p, best, best_d))
        min_d2 = min(min_d2, best_d)
    for q in b:
        best, best_d = None, float("inf")
        for p in a:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = p, d
        pairs.append((q, best, best_d))
        min_d2 = min(min_d2, best_d)
    thresh = (math.sqrt(min_d2) + 1.0) ** 2
    samples = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
               for p, q, d2 in pairs if d2 <= thresh]

    def _dedup(grid):
        seen = set()
        out = []
        for x, y in samples:
            key = (round(x / grid), round(y / grid))
            if key not in seen:
                seen.add(key)
                out.append((x, y))
        return out
    return _dedup(0.4), _dedup(1.0)


def boundary_polys(path, tol=0.05):
    """Flattened boundary polygons of a pathops path."""
    return [flatten_contour(c, tol) for c in path.contours]


def main():
    print("=== 1. home bridge CUT ===")
    o = decompose_form(open(os.path.join(OUTLINE_DIR, "home.svg")).read())
    s = [x for x in o["surfaces"] if x["depth"] == 0
         and len(x["holes"]) == 2][0]
    h1, h2 = s["holes"]
    fine, coarse = midline_samples(h1["poly"], h2["poly"])
    print(f"midline samples: {len(fine)} fine (0.4u grid), "
          f"{len(coarse)} coarse (1.0u grid)")
    chain = _midline_chain(fine) or _midline_chain(coarse)
    print(f"chained midline: {len(chain) if chain else 0} points")
    if chain and len(chain) >= 3:
        devs = [perp_dev(chain[i - 1], chain[i], chain[i + 1])
                for i in range(1, len(chain) - 1)]
        devs.sort()
        print(f"midline zigzag (perp deviation of each sample from "
              f"neighbours' line): median {devs[len(devs)//2]:.3f}u, "
              f"p90 {devs[int(0.9*len(devs))]:.3f}u, "
              f"max {devs[-1]:.3f}u")
        # Spacing along the chain.
        steps = [math.hypot(chain[i+1][0]-chain[i][0],
                            chain[i+1][1]-chain[i][1])
                 for i in range(len(chain)-1)]
        print(f"chain step lengths: min {min(steps):.2f}u, "
              f"median {sorted(steps)[len(steps)//2]:.2f}u, "
              f"max {max(steps):.2f}u")
    # Disc faceting: 12-gon sagitta.
    n = 12
    sagitta = CUT_HALF_WIDTH * (1 - math.cos(math.pi / n))
    chord = 2 * CUT_HALF_WIDTH * math.sin(math.pi / n)
    print(f"disc 12-gon: chord {chord:.3f}u, sagitta {sagitta:.3f}u "
          f"(max deviation from a true circle)")
    chan = cut_channel(h1["poly"], h2["poly"], s["outer_poly"])
    polys = boundary_polys(chan)
    all_ang = []
    all_len = []
    for poly in polys:
        all_ang += turning_angles(poly)
        all_len += [math.hypot(poly[i+1][0]-poly[i][0],
                               poly[i+1][1]-poly[i][1])
                    for i in range(len(poly)-1)]
    all_ang.sort()
    all_len.sort()
    print(f"channel boundary: {len(polys)} contours, "
          f"{sum(len(p) for p in polys)} flattened vertices")
    print(f"boundary turning angles: median "
          f"{all_ang[len(all_ang)//2]:.1f}°, p90 "
          f"{all_ang[int(0.9*len(all_ang))]:.1f}°, max "
          f"{all_ang[-1]:.1f}° (a smooth curve at 0.05u flattening "
          f"is < 5°)")
    print(f"boundary chord lengths: median "
          f"{all_len[len(all_len)//2]:.3f}u, max {all_len[-1]:.3f}u")
    # Same measurement on the MASTER's cut gap for comparison: the
    # gap between the two filled surfaces of the master.
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         "home-filled.svg")).read())
    print(f"master filled surfaces: {len(m['surfaces'])}")
    # The generated union's cut edges: difference between the
    # outer region and the generated region for this surface.
    gen_union, decisions = generate(o)
    print(f"generate decisions: "
          f"{[(d['rule'], d.get('bridge_width')) for d in decisions]}")

    print()
    print("=== 2. circle-dot hole cutout ===")
    o2 = decompose_form(open(os.path.join(OUTLINE_DIR,
                                          "circle-dot.svg")).read())
    gen2, dec2 = generate(o2)
    # The generated hole boundary: flatten the generated union and
    # measure turning angles on the hole contour.
    polys2 = boundary_polys(gen2)
    ang2 = []
    for poly in polys2:
        ang2 += turning_angles(poly)
    ang2.sort()
    print(f"generated union: {len(polys2)} contours, "
          f"turning angles median {ang2[len(ang2)//2]:.1f}°, p90 "
          f"{ang2[int(0.9*len(ang2))]:.1f}°, max {ang2[-1]:.1f}°")
    # Check whether the serialized path keeps curves: count verbs.
    d = path_to_svg_d(gen2)
    import re
    verbs = {v: len(re.findall(rf"(?<![A-Za-z]){v}(?![A-Za-z])", d))
             for v in "MLCQZ"}
    print(f"serialized generated path verbs: {verbs}")
    # Master for comparison.
    m2 = decompose_form(open(os.path.join(EXTENDED_DIR,
                                          "circle-dot-filled.svg")).read())
    polys_m2 = boundary_polys(m2["union"])
    ang_m2 = []
    for poly in polys_m2:
        ang_m2 += turning_angles(poly)
    ang_m2.sort()
    print(f"master union: {len(polys_m2)} contours, "
          f"turning angles median {ang_m2[len(ang_m2)//2]:.1f}°, p90 "
          f"{ang_m2[int(0.9*len(ang_m2))]:.1f}°, max {ang_m2[-1]:.1f}°")

    print()
    print("=== 3. zoomed renders ===")
    render_zoom(o, s, chan, gen_union, m, o2, gen2, m2)


def zoom_panel(inner, viewbox, size):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='{viewbox}'>{inner}</svg>")


def render_zoom(o, home_surf, chan, gen_union, master_home,
                o2, gen2, master_cd):
    # home bridge region: the cut runs across the door/attic bridge.
    # Find the channel bbox to center the crop.
    cb = chan.bounds  # (left, top, right, bottom)
    cx, cy = (cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2
    half = 4.0
    vb = f"{cx-half:.2f} {cy-half:.2f} {2*half:.2f} {2*half:.2f}"
    size = 700  # ~87px per unit
    grid = ""
    for i in range(-4, 5):
        x = cx + i
        y = cy + i
        grid += (f"<line x1='{x:.2f}' y1='{cy-half:.2f}' x2='{x:.2f}' "
                 f"y2='{cy+half:.2f}' stroke='#eee' stroke-width='0.02'/>")
        grid += (f"<line x1='{cx-half:.2f}' y1='{y:.2f}' x2='{cx+half:.2f}' "
                 f"y2='{y:.2f}' stroke='#eee' stroke-width='0.02'/>")
    chan_d = path_to_svg_d(chan)
    gen_d = path_to_svg_d(gen_union)
    master_d = path_to_svg_d(master_home["union"])
    # Channel boundary vertices, marked.
    vdots = ""
    for poly in boundary_polys(chan, 0.05):
        for x, y in poly:
            vdots += (f"<circle cx='{x:.2f}' cy='{y:.2f}' r='0.05' "
                      f"fill='#d00'/>")
    panels = [
        ("generated (home, zoomed on the cut)",
         grid + f"<path d='{gen_d}' fill='#111' fill-rule='nonzero'/>"),
        ("master (same crop)",
         grid + f"<path d='{master_d}' fill='#111' "
         f"fill-rule='nonzero'/>"),
        ("cut channel alone (red = boundary vertices)",
         grid + f"<path d='{chan_d}' fill='#f88' fill-rule='nonzero'/>"
         + vdots),
    ]
    # circle-dot hole zoom: center on the island hole.
    cd_island = [x for x in o2["surfaces"] if x["depth"] >= 2][0]
    cc = cd_island["centroid"]
    half2 = 3.0
    vb2 = (f"{cc[0]-half2:.2f} {cc[1]-half2:.2f} {2*half2:.2f} "
           f"{2*half2:.2f}")
    grid2 = ""
    for i in range(-3, 4):
        x, y = cc[0] + i, cc[1] + i
        grid2 += (f"<line x1='{x:.2f}' y1='{cc[1]-half2:.2f}' "
                  f"x2='{x:.2f}' y2='{cc[1]+half2:.2f}' stroke='#eee' "
                  f"stroke-width='0.02'/>")
        grid2 += (f"<line x1='{cc[0]-half2:.2f}' y1='{y:.2f}' "
                  f"x2='{cc[0]+half2:.2f}' y2='{y:.2f}' stroke='#eee' "
                  f"stroke-width='0.02'/>")
    gen2_d = path_to_svg_d(gen2)
    m2_d = path_to_svg_d(master_cd["union"])
    panels += [
        ("generated (circle-dot hole, zoomed)",
         grid2 + f"<path d='{gen2_d}' fill='#111' "
         f"fill-rule='nonzero'/>"),
        ("master (same crop)",
         grid2 + f"<path d='{m2_d}' fill='#111' fill-rule='nonzero'/>"),
    ]
    css = ("body{font-family:system-ui,sans-serif;margin:0;padding:20px;"
           "background:#fff;color:#111}h1{font-size:19px}h2{font-size:15px;"
           "margin:22px 0 6px}.row{display:flex;gap:16px;flex-wrap:wrap}"
           ".cell{text-align:center;font-size:12px;color:#555}"
           ".cell svg{border:1px solid #ddd}")
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>{css}</style></head><body>"
            f"<h1>Cutout diagnosis — zoomed (~87px per unit, 1u grid)</h1>"
            f"<h2>home — bridge cut</h2><div class='row'>" +
            "".join(f"<div class='cell'>{zoom_panel(inner, vb, size)}"
                    f"<div>{label}</div></div>"
                    for label, inner in panels[:3]) +
            f"</div><h2>circle-dot — island&rarr;hole cutout</h2>"
            f"<div class='row'>" +
            "".join(f"<div class='cell'>{zoom_panel(inner, vb2, 600)}"
                    f"<div>{label}</div></div>"
                    for label, inner in panels[3:]) +
            f"</div></body></html>")
    out_html = os.path.join(RENDER_DIR, "cut-diagnosis.html")
    out_png = os.path.join(RENDER_DIR, "cut-diagnosis.png")
    with open(out_html, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=2200,1500", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
