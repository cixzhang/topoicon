#!/usr/bin/env python3
"""Trace the CUT curvature defect end-to-end on one icon, and render
zoomed diagnosis views for the worst straight-bridge cases.

The measurement (measure_cut_curve.py) found: on straight bridges
(pair-direction spread <= 20deg) the smoothed midline bows at most
0.44u, but the raw samples bow up to ~2u, and the extension leaves
at up to 28deg to the chord, amplifying the end-tangent error into
~1.3u of visible channel deviation (ev-charger, fuel).

Usage: .venv/bin/python topology/trace_cut_curve.py [name]
  name: icon to trace (default ev-charger)
Output: prints the stage-by-stage trace; writes
  topology/renders/cut-curve.html + cut-curve.png
"""
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

import pathops

from fill_generate_cutfix import (
    cut_channel, generate, path_to_svg_d, ribbon_channel,
    _subsample, _midline_chain, smooth_polyline, _extend_to_boundary,
    _bridge_width, BRIDGE_WIDE)
from fill_rules import (decompose_form, OUTLINE_DIR, EXTENDED_DIR,
                        point_to_poly_distance)
from measure_cut_curve import midline_stages, signed_devs
from topology import flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")


def trace(name):
    o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                         name + ".svg")).read())
    s = [x for x in o["surfaces"] if x["depth"] == 0
         and len(x["holes"]) == 2
         and _bridge_width(x["holes"][0], x["holes"][1]) < BRIDGE_WIDE][0]
    h1, h2 = s["holes"]
    print(f"=== {name} ===")
    print(f"holes: h1 area {h1['area']:.1f}u2 centroid "
          f"({h1['centroid'][0]:.1f},{h1['centroid'][1]:.1f}); "
          f"h2 area {h2['area']:.1f}u2 centroid "
          f"({h2['centroid'][0]:.1f},{h2['centroid'][1]:.1f})")
    print(f"bridge width (min dist): "
          f"{_bridge_width(h1, h2):.2f}u")
    st = midline_stages(h1["poly"], h2["poly"], s["outer_poly"])
    print(f"min pair distance: {st['min_dist']:.2f}u; "
          f"kept pairs: {len(st['kept'])}; "
          f"samples: {len(st['samples'])}; grid: {st['grid']}")
    chain = st["chain"]
    sm = st["smoothed"]
    ext = st["extended"]
    print(f"chain: {len(chain)} pts; smoothed: {len(sm)} pts; "
          f"extended: {len(ext)} pts "
          f"(+{len(st['ext'][0])} start / +{len(st['ext'][1])} end)")
    # Stage-by-stage deviation from the extended chord.
    devs_raw = signed_devs(st["samples"], ext[0], ext[-1])
    devs_chain = signed_devs(chain, ext[0], ext[-1])
    devs_sm = signed_devs(sm, ext[0], ext[-1])
    devs_ext = signed_devs(ext, ext[0], ext[-1])
    print(f"max |dev| from extended chord: raw samples "
          f"{max(abs(d) for d in devs_raw):.3f}u; chained "
          f"{max(abs(d) for d in devs_chain):.3f}u; smoothed "
          f"{max(abs(d) for d in devs_sm):.3f}u; extended "
          f"{max(abs(d) for d in devs_ext):.3f}u")
    # Equidistance error along the smoothed chain.
    print("smoothed chain (x, y, d1-d2):")
    for pt in sm:
        d1 = point_to_poly_distance(pt, h1["poly"])
        d2 = point_to_poly_distance(pt, h2["poly"])
        print(f"  ({pt[0]:6.2f},{pt[1]:6.2f})  d1-d2 {d1-d2:+.3f}  "
              f"(d1 {d1:.2f} d2 {d2:.2f})")
    # End tangents vs chord.
    chord_ang = math.degrees(math.atan2(ext[-1][1] - ext[0][1],
                                        ext[-1][0] - ext[0][0]))
    for label, a, b in (("start", sm[1], sm[0]),
                        ("end", sm[-2], sm[-1])):
        ang = math.degrees(math.atan2(a[1] - b[1], a[0] - b[0]))
        diff = abs((ang - chord_ang + 90) % 180 - 90)
        print(f"{label} end-tangent angle vs chord: {diff:.1f}deg "
              f"(segment {a} -> {b})")
    # Where does the raw-sample bow come from? Print the kept pairs
    # along the bridge: for each, the midpoint and the pair's
    # midpoint offset from the chord, plus which hole each end is on.
    print("kept pairs (midpoint, pair length, offset from chord):")
    for p, q in st["kept"][::max(1, len(st["kept"]) // 12)]:
        m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        off = signed_devs([m], ext[0], ext[-1])[0]
        print(f"  mid ({m[0]:6.2f},{m[1]:6.2f}) len "
              f"{math.hypot(q[0]-p[0], q[1]-p[1]):.2f}u off {off:+.3f}u")
    return o, s, st


def poly_d(poly):
    return ("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in poly) + " Z")


def render(names):
    """One zoomed panel per icon: holes, samples, midline stages,
    channel, chord. Plus a full-icon generated-vs-master pair for
    the first icon."""
    panels = []
    for name in names:
        o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                             name + ".svg")).read())
        s = [x for x in o["surfaces"] if x["depth"] == 0
             and len(x["holes"]) == 2
             and _bridge_width(x["holes"][0],
                               x["holes"][1]) < BRIDGE_WIDE][0]
        h1, h2 = s["holes"]
        st = midline_stages(h1["poly"], h2["poly"], s["outer_poly"])
        chan = cut_channel(h1["poly"], h2["poly"], s["outer_poly"])
        sm, ext = st["smoothed"], st["extended"]
        cb = chan.bounds
        cx, cy = (cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2
        half = max((cb[2] - cb[0]), (cb[3] - cb[1])) / 2 + 1.5
        vb = f"{cx-half:.2f} {cy-half:.2f} {2*half:.2f} {2*half:.2f}"
        size = 560
        grid = ""
        lo = math.floor(cx - half)
        hi = math.ceil(cx + half)
        for i in range(lo, hi + 1):
            grid += (f"<line x1='{i:.2f}' y1='{cy-half:.2f}' "
                     f"x2='{i:.2f}' y2='{cy+half:.2f}' stroke='#eee' "
                     f"stroke-width='0.02'/>")
        lo = math.floor(cy - half)
        hi = math.ceil(cy + half)
        for i in range(lo, hi + 1):
            grid += (f"<line x1='{cx-half:.2f}' y1='{i:.2f}' "
                     f"x2='{cx+half:.2f}' y2='{i:.2f}' stroke='#eee' "
                     f"stroke-width='0.02'/>")
        inner = grid
        # Outer surface ink, light gray; holes white with red edge.
        inner += (f"<path d='{path_to_svg_d(s['outer_path'])}' "
                  f"fill='#e8e8e8' fill-rule='nonzero'/>")
        for h in (h1, h2):
            inner += (f"<path d='{poly_d(h['poly'])}' fill='#fff' "
                      f"stroke='#c00' stroke-width='0.06'/>")
        # Channel, translucent red.
        inner += (f"<path d='{path_to_svg_d(chan)}' fill='#f88' "
                  f"fill-opacity='0.55' fill-rule='nonzero'/>")
        # Raw samples, small gray dots.
        for x, y in st["samples"]:
            inner += (f"<circle cx='{x:.2f}' cy='{y:.2f}' r='0.07' "
                      f"fill='#888'/>")
        # Chord, dashed black.
        inner += (f"<line x1='{ext[0][0]:.2f}' y1='{ext[0][1]:.2f}' "
                  f"x2='{ext[-1][0]:.2f}' y2='{ext[-1][1]:.2f}' "
                  f"stroke='#111' stroke-width='0.06' "
                  f"stroke-dasharray='0.3,0.2'/>")
        # Smoothed midline, blue; extension, green.
        sm_d = ("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in sm))
        inner += (f"<path d='{sm_d}' fill='none' stroke='#06c' "
                  f"stroke-width='0.09'/>")
        ext_d = ("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in ext))
        inner += (f"<path d='{ext_d}' fill='none' stroke='#090' "
                  f"stroke-width='0.05' stroke-dasharray='0.4,0.15'/>")
        # Midline endpoints, blue dots.
        for x, y in (sm[0], sm[-1]):
            inner += (f"<circle cx='{x:.2f}' cy='{y:.2f}' r='0.12' "
                      f"fill='#06c'/>")
        devs = signed_devs(ext, ext[0], ext[-1])
        maxdev = max(abs(d) for d in devs)
        bow = max(abs(d) for d in signed_devs(sm, sm[0], sm[-1]))
        panels.append((name, inner, vb, size, maxdev, bow))
    # Full-icon generated vs master for the first icon.
    name0 = names[0]
    o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                         name0 + ".svg")).read())
    m = decompose_form(open(os.path.join(EXTENDED_DIR,
                                         name0 + "-filled.svg")).read())
    gen_union, _ = generate(o)
    full = [
        ("generated (full icon)",
         f"<path d='{path_to_svg_d(gen_union)}' fill='#111' "
         f"fill-rule='nonzero'/>"),
        ("master (full icon)",
         f"<path d='{path_to_svg_d(m['union'])}' fill='#111' "
         f"fill-rule='nonzero'/>"),
    ]
    css = ("body{font-family:system-ui,sans-serif;margin:0;padding:20px;"
           "background:#fff;color:#111}h1{font-size:19px}h2{font-size:15px;"
           "margin:22px 0 6px}.row{display:flex;gap:16px;flex-wrap:wrap}"
           ".cell{text-align:center;font-size:12px;color:#555}"
           ".cell svg{border:1px solid #ddd}.key{font-size:13px;"
           "margin:8px 0}.key b{color:#111}")
    legend = ("<div class='key'><b>Legend:</b> light gray = surface ink; "
              "white + red edge = the two holes; translucent red = cut "
              "channel; gray dots = raw midline samples; "
              "<span style='color:#06c'>blue = smoothed midline</span>; "
              "<span style='color:#090'>green dashed = extension</span>; "
              "black dashed = straight chord between the channel ends."
              "</div>")
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>{css}</style></head><body>"
            f"<h1>Cut-channel curvature — zoomed diagnosis</h1>"
            f"{legend}<h2>worst straight-bridge cases</h2>"
            f"<div class='row'>")
    for name, inner, vb, size, maxdev, bow in panels:
        html += (f"<div class='cell'><svg "
                 f"xmlns='http://www.w3.org/2000/svg' width='{size}' "
                 f"height='{size}' viewBox='{vb}'>{inner}</svg>"
                 f"<div><b>{name}</b> — channel dev from chord "
                 f"{maxdev:.2f}u; midline bow {bow:.2f}u</div></div>")
    html += ("</div><h2>what it looks like at full size "
             f"({name0})</h2><div class='row'>")
    for label, inner in full:
        html += (f"<div class='cell'><svg "
                 f"xmlns='http://www.w3.org/2000/svg' width='300' "
                 f"height='300' viewBox='0 0 24 24'>{inner}</svg>"
                 f"<div>{label}</div></div>")
    html += "</div></body></html>"
    out_html = os.path.join(RENDER_DIR, "cut-curve.html")
    out_png = os.path.join(RENDER_DIR, "cut-curve.png")
    with open(out_html, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         "--window-size=1800,1500", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "ev-charger"
    trace(name)
    print()
    render(["ev-charger", "refrigerator", "beaker", "home"])
