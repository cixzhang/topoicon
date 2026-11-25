#!/usr/bin/env python3
"""Demo: drive weight adjustment purely from the topological rules.

For a few icons spanning the cases (hole-bound, gap-bound, dot,
multi-surface), computes delta from STRUCTURE ONLY (src/critical.py
-- no probe oracle), applies the offset, and renders proof that no
extra detail dies: before/after at 16px (8x magnified) and 48px,
with evaluate_opsz detail counts as VERIFICATION only.

Also draws the binding feature on the 48px view: the hole's
incenter + inradius circle (hole-bound), or the gap's closest-point
segment (gap-bound).

Usage:
  .venv/bin/python topology/demo_critical.py [--names a b c]
Outputs (topology/renders/):
  critical-demo.html / critical-demo.png -- contact sheet
  <name>-16-orig.png / <name>-16-comp.png -- 16px, magnified 8x
  <name>-48-orig.png / <name>-48-comp.png -- 48px
  critical-demo.json -- per-icon numbers (delta, binding, probe)
"""
import argparse
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from PIL import Image

from build_font import union_paths
from convert import convert_svg, offset_path, pathops_to_d
from critical import analyze_critical, pair_min_distance, _seg_bboxes
from themeability import evaluate_opsz
from topology import flatten_contour

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")


def screenshot_svg(svg_text, out_path, size):
    """Screenshot one SVG at size x size (grayscale AA)."""
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>html,body{{margin:0;padding:0;background:#fff}}"
            f"svg{{display:block;width:{size}px;height:{size}px}}"
            f"</style></head><body>{svg_text}</body></html>")
    tmp = out_path + ".html"
    with open(tmp, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--disable-lcd-text", "--hide-scrollbars",
         f"--screenshot={out_path}", f"--window-size={size},{size}",
         "file://" + tmp],
        check=True, capture_output=True)
    os.remove(tmp)


def magnify(src, dst, factor):
    Image.open(src).resize(
        (Image.open(src).width * factor, Image.open(src).height * factor),
        Image.NEAREST).save(dst)


def union_svg(union_path, overlay=""):
    d = pathops_to_d(union_path)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{d}" fill="#000" />{overlay}</svg>')


def binding_overlay(name, union_path, crit):
    """Red overlay marking the binding feature (48px view)."""
    binding = crit["delta_max_binding"]
    if binding == "hole" and crit["holes"]:
        h = min(crit["holes"], key=lambda x: x["inradius_u"])
        cx, cy = h["incenter_u"]
        r = h["inradius_u"]
        return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
                f'stroke="#d62728" stroke-width="1.0" />'
                f'<circle cx="{cx}" cy="{cy}" r="0.7" fill="#d62728" />')
    if binding == "gap" and crit["gaps"]:
        g = min(crit["gaps"], key=lambda x: x["width_u"])
        contours = list(union_path.contours)
        polys = [flatten_contour(contours[i], segment_length=0.02)
                 for i in g["loops"]]
        boxes = [_seg_bboxes(p) for p in polys]
        _d, q1, q2 = pair_min_distance(polys[0], polys[1], boxes[0],
                                       boxes[1])
        return (f'<line x1="{q1[0]}" y1="{q1[1]}" x2="{q2[0]}" '
                f'y2="{q2[1]}" stroke="#d62728" stroke-width="1.0" />'
                f'<circle cx="{q1[0]}" cy="{q1[1]}" r="0.7" '
                f'fill="#d62728" /><circle cx="{q2[0]}" cy="{q2[1]}" '
                f'r="0.7" fill="#d62728" />')
    if binding == "notch" and crit["notches"]:
        n = min(crit["notches"], key=lambda x: x["width_u"])
        return ""  # notch location is not stored; skip overlay
    return ""


def demo_icon(name, why):
    svg_text = open(os.path.join(ICON_DIR, name + ".svg")).read()
    rec = analyze_critical(name, svg_text)
    assert rec["ok"], f"{name}: {rec['failure']}"
    crit = rec["critical"]
    delta = crit["delta_predicted_u"]
    union, _ = union_paths(convert_svg(svg_text)["paths"])
    probe_before = evaluate_opsz(union)
    if delta > 0:
        comp = offset_path(union, delta)
    else:
        comp = union
    probe_after = evaluate_opsz(comp)
    base = os.path.join(RENDER_DIR, name)
    overlay = binding_overlay(name, union, crit)
    screenshot_svg(union_svg(union), base + "-16-orig.png", 16)
    screenshot_svg(union_svg(comp), base + "-16-comp.png", 16)
    screenshot_svg(union_svg(union, overlay), base + "-48-orig.png", 48)
    screenshot_svg(union_svg(comp), base + "-48-comp.png", 48)
    magnify(base + "-16-orig.png", base + "-16-orig-8x.png", 8)
    magnify(base + "-16-comp.png", base + "-16-comp-8x.png", 8)
    row = {
        "name": name, "why": why,
        "delta_predicted_u": delta,
        "delta_max_topo_u": crit["delta_max_topo_u"],
        "delta_max_binding": crit["delta_max_binding"],
        "delta_vis_topo_u": crit["delta_vis_topo_u"],
        "delta_fuse_topo_u": crit["delta_fuse_topo_u"],
        "min_hole_inradius_u": crit["min_hole_inradius_u"],
        "min_gap_u": crit["min_gap_u"],
        "min_notch_u": crit["min_notch_u"],
        "lost16_before": probe_before.get("details_lost_16"),
        "lost16_after": probe_after.get("details_lost_16"),
        "gaps16_before": probe_before.get("gaps_16"),
        "gaps16_after": probe_after.get("gaps_16"),
    }
    print(f"  {name}: delta={delta} ({crit['delta_max_binding']}) "
          f"lost16 {row['lost16_before']} -> {row['lost16_after']}")
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", nargs="*", default=None,
                    help="icon names (default: the curated demo set)")
    args = ap.parse_args()
    # Curated set: (name, why). Chosen from the computed critical
    # values to span hole-bound, gap-bound, dot, multi-surface.
    default = [
        ("ship-wheel", "hole-bound: 8 wedge holes, inradius 1.219u "
         "(bbox reads 3.2u) -- the probe-oracle case, reproduced "
         "from structure alone"),
        ("film", "gap/hole-bound: 2u square holes, delta 0.25u -- "
         "the 2u-cluster rule"),
        ("circle-dot", "dot island: ring + dot, full compensation"),
        ("palmtree", "notch-bound: frond notch 0.706u splits at "
         "delta 0.35u"),
    ]
    names = args.names or [n for n, _w in default]
    why_map = dict(default)
    os.makedirs(RENDER_DIR, exist_ok=True)
    rows, html_rows = [], []
    for name in names:
        row = demo_icon(name, why_map.get(name, ""))
        rows.append(row)
        verdict = ("OK -- no extra deaths" if
                   row["lost16_after"] <= row["lost16_before"]
                   else "EXTRA DEATHS -- rule failed")
        html_rows.append(
            f"<tr><td class='name'>{name}<br><span class='why'>"
            f"{row['why']}</span><br><span class='why'>"
            f"delta = {row['delta_predicted_u']}u "
            f"({row['delta_max_binding']}-bound; "
            f"topo {row['delta_max_topo_u']}, "
            f"vis {row['delta_vis_topo_u']}, "
            f"fuse {row['delta_fuse_topo_u']})</span><br>"
            f"<span class='why'>lost16: {row['lost16_before']} -&gt; "
            f"{row['lost16_after']} ({verdict})</span></td>"
            f"<td><img class='mag' src='{name}-16-orig-8x.png'></td>"
            f"<td><img class='mag' src='{name}-16-comp-8x.png'></td>"
            f"<td><img class='p48' src='{name}-48-orig.png'></td>"
            f"<td><img class='p48' src='{name}-48-comp.png'></td></tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Critical-values demo — weight from topological rules alone</title>
<style>body {{ font-family: system-ui, sans-serif; margin: 24px;
color: #111; }} h1 {{ font-size: 18px; }}
table {{ border-collapse: collapse; }}
td, th {{ border: 1px solid #ddd; padding: 6px 10px;
text-align: center; vertical-align: middle; }}
td.name {{ text-align: left; font-family: monospace; font-size: 13px;
max-width: 260px; }}
.why {{ color: #666; font-size: 11px; font-family: system-ui; }}
img {{ image-rendering: pixelated; }}
img.mag {{ width: 128px; height: 128px; }}
img.p48 {{ width: 96px; height: 96px; }}
</style></head><body>
<h1>Weight compensation from topological rules alone (no probe oracle)</h1>
<p>Each icon's delta is computed purely from structure (inradii, gap
half-widths, notch splits, visibility). The 16px columns are
screenshots at 16px magnified 8&times;; the 48px columns show the
masters at 2&times;, with the binding feature marked in red on the
original (hole incenter + inradius circle, or gap segment).
Palmtree's notch has no mark &mdash; the notch location isn't
stored. The probe counts are verification only.</p>
<table><tr><th>icon</th><th>16px original</th><th>16px compensated</th>
<th>48px original</th><th>48px compensated</th></tr>
{''.join(html_rows)}</table>
</body></html>"""
    # Tag the img classes by column: 16px shots are 128px files, 48px
    # are 48px files; size via CSS classes instead.
    html = html.replace("-16-orig-8x.png\">", "-16-orig-8x.png\" class='mag'>")
    html = html.replace("-16-comp-8x.png\">", "-16-comp-8x.png\" class='mag'>")
    html = html.replace("-48-orig.png\">", "-48-orig.png\" class='p48'>")
    html = html.replace("-48-comp.png\">", "-48-comp.png\" class='p48'>")
    with open(os.path.join(RENDER_DIR, "critical-demo.html"), "w") as f:
        f.write(html)
    height = 220 + 150 * len(names)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--disable-lcd-text", "--hide-scrollbars",
         f"--screenshot={os.path.join(RENDER_DIR, 'critical-demo.png')}",
         f"--window-size=980,{height}",
         "file://" + os.path.join(RENDER_DIR, "critical-demo.html")],
        check=True, capture_output=True)
    with open(os.path.join(RENDER_DIR, "critical-demo.json"), "w") as f:
        json.dump(rows, f, indent=1)
    print(f"wrote {RENDER_DIR}/critical-demo.png + critical-demo.json")


if __name__ == "__main__":
    main()
