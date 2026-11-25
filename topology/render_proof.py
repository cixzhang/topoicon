#!/usr/bin/env python3
"""Render proof for the topological surface decomposition.

For a sample of icons spanning 0-hole, 1-hole, multi-surface, dot and
failure-adjacent cases, renders three views side by side:

  1. the original Lucide SVG (strokes as drawn);
  2. the reconstruction from the surface decomposition (each surface
     as one filled path: outer loop + hole loops, nonzero winding);
  3. a color-coded surface map (one fill color per surface).

Each view is screenshotted individually with headless Chromium and
the original vs reconstruction are pixel-diffed with PIL — a match
means the decomposition is a faithful regrouping of the same ink.

Also runs the node-count normalization test: every surface loop is
flattened and resampled to a fixed node count (plain arclength vs
corner-preserving), and the geometric error is measured in SVG units.

Usage:
  .venv/bin/python topology/render_proof.py [--topology dist/topology.json]
Outputs (topology/renders/):
  proof.html / proof.png — contact sheet for visual QA
  diff.json — per-icon pixel-diff numbers + resample measurements
  <name>-orig.png / <name>-recon.png / <name>-map.png — per-icon views
"""
import argparse
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pathops
from PIL import Image, ImageChops

from build_font import union_paths
from convert import convert_svg, pathops_to_d
from topology import (analyze_icon, decompose, flatten_contour,
                      resample_closed, resample_closed_corners,
                      resample_error, _corner_indices)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")
SIZE = 96  # render size in px (24u grid -> 96px, 4x)
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e",
           "#17becf", "#8c564b", "#e377c2"]


def screenshot_svg(svg_text, out_path, size=SIZE):
    """Screenshot one SVG at size x size on a white background."""
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>html,body{{margin:0;padding:0;background:#fff}}"
            f"svg{{display:block;width:{size}px;height:{size}px}}"
            f"</style></head><body>{svg_text}</body></html>")
    tmp = out_path + ".html"
    with open(tmp, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_path}",
         f"--window-size={size},{size}", "file://" + tmp],
        check=True, capture_output=True)
    os.remove(tmp)


def surface_svgs(name, svg_text):
    """Return (reconstruction_svg, colormap_svg, surfaces, union).

    Reconstruction: one <path> per surface (outer + hole loops in a
    single path, nonzero winding — the unioned contours carry
    normalized winding from simplify(fix_winding=True)).
    Colormap: same, one fill color per surface.
    """
    conv = convert_svg(svg_text)
    union, _dropped = union_paths(conv["paths"])
    surfaces, problems = decompose(union)
    assert not problems, f"{name}: {problems}"
    contours = list(union.contours)
    recon_els, map_els = [], []
    for k, s in enumerate(surfaces):
        d = " ".join(pathops_to_d(contours[i])
                     for i in [s["outer"]] + s["holes"])
        recon_els.append(f'<path d="{d}" fill="#000" />')
        color = PALETTE[k % len(PALETTE)]
        map_els.append(f'<path d="{d}" fill="{color}" />')
    head = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">')
    recon = head + "".join(recon_els) + "</svg>"
    cmap = head + "".join(map_els) + "</svg>"
    return recon, cmap, surfaces, union


def pixel_diff(a_path, b_path, diff_out=None):
    """(pixels differing by >32 in any channel, mean abs diff).

    Optionally writes an amplified diff image (differences x4, red
    tint) so the location of the differences can be inspected."""
    a = Image.open(a_path).convert("RGB")
    b = Image.open(b_path).convert("RGB")
    diff = ImageChops.difference(a, b)
    raw = diff.tobytes()
    strong = 0
    total = 0
    npx = len(raw) // 3
    for i in range(0, len(raw), 3):
        m = max(raw[i], raw[i + 1], raw[i + 2])
        total += m
        if m > 32:
            strong += 1
    mean = round(total / npx, 3) if npx else 0.0
    if diff_out is not None:
        # Amplify x4 and tint red for visibility.
        amp = diff.point(lambda v: min(255, v * 4))
        r, g, bl = amp.split()
        red = Image.merge("RGB", (r, g.point(lambda v: v // 4),
                                  bl.point(lambda v: v // 4)))
        red.save(diff_out)
    return strong, mean


def resample_test(name, union, surfaces):
    """Node-count normalization on one icon's loops.

    Each loop (outer + holes) is flattened at 0.05u, then resampled
    to (a) its own control-point count and (b) a fixed 48 nodes,
    plain and corner-preserving. Returns per-loop error measurements
    (max point-to-boundary distance, SVG units).
    """
    contours = list(union.contours)
    out = []
    for s in surfaces:
        for role, idx in ([("outer", s["outer"])]
                          + [("hole", h) for h in s["holes"]]):
            c = contours[idx]
            poly = flatten_contour(c, segment_length=0.05)
            if len(poly) < 3:
                continue
            n_own = len(c.points)
            corners = _corner_indices(poly)
            start = poly[0]
            row = {"surface_depth": s["depth"], "role": role,
                   "control_points": n_own, "flat_points": len(poly),
                   "sharp_corners": len(corners)}
            for target, n in (("own", n_own), ("fixed48", 48)):
                plain = resample_closed(poly, n, start)
                row[f"err_plain_{target}"] = round(
                    resample_error(poly, plain), 4)
                if corners and len(corners) <= n:
                    kept = resample_closed_corners(poly, n, start)
                    row[f"err_corners_{target}"] = round(
                        resample_error(poly, kept), 4)
                else:
                    row[f"err_corners_{target}"] = None
            out.append(row)
    return out


def pick_sample(summary, records):
    """Pick >= 12 icons spanning the representation's cases."""
    ok = {n: r for n, r in records.items() if r.get("ok")}
    sample = []

    def add(name, why):
        if name in ok and name not in [s[0] for s in sample]:
            sample.append((name, why))

    # Canonical cases (verified by name from the probe run).
    add("heart", "1-hole single surface (donut)")
    add("circle", "1-hole single surface (donut)")
    add("minus", "0-hole single surface (capsule)")
    add("x", "0-hole single surface (crossed bands)")
    add("loader-circle", "0-hole single surface (open arc)")
    add("home", "single surface, 2 holes")
    add("settings", "2 surfaces, each 1 hole (ring + island ring)")
    add("target", "3 nested ring surfaces (depth to 5)")
    add("circle-dot", "ring + dot island (depth 2)")
    add("eye", "2 surfaces (eye ring + iris ring)")
    add("signal-zero", "0-hole dot (zero-length round-cap line)")
    add("tag", "failure-adjacent: union dropped 4 slivers")
    # Data-driven additions: deepest nesting, most surfaces, most
    # holes on one surface, a self-intersecting case, a failure.
    deepest = max(ok.values(), key=lambda r: r["max_depth"])
    add(deepest["name"], f"deepest nesting (depth {deepest['max_depth']})")
    most_surf = max(ok.values(), key=lambda r: r["surface_count"])
    add(most_surf["name"],
        f"most surfaces ({most_surf['surface_count']})")
    most_holes = max(
        (r for r in ok.values() if r["surfaces"]),
        key=lambda r: max(s["holes"] for s in r["surfaces"]))
    mh = max(s["holes"] for s in most_holes["surfaces"])
    add(most_holes["name"], f"most holes on one surface ({mh})")
    self_int = [r for r in ok.values()
                if r.get("self_intersecting_shapes")]
    if self_int:
        add(self_int[0]["name"], "self-intersecting source shape")
    failures = summary.get("failures", {})
    for n in sorted(failures):
        # A failed icon has no surfaces to render; record it in the
        # sample list as a failure case (no render).
        sample.append((n, f"FAILURE: {failures[n]}"))
    return sample


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topology", default=os.path.join(ROOT, "dist",
                                                       "topology.json"))
    args = ap.parse_args()
    data = json.load(open(args.topology))
    summary, records = data["summary"], data["records"]
    os.makedirs(RENDER_DIR, exist_ok=True)
    sample = pick_sample(summary, records)
    print(f"sample: {len(sample)} icons")

    diffs = {}
    resample = {}
    rows_html = []
    for name, why in sample:
        rec = records[name]
        if not rec.get("ok"):
            rows_html.append(
                f"<tr><td class='name'>{name}<br><span class='why'>"
                f"{why}</span></td><td colspan='3' class='fail'>"
                f"FAILED — no surfaces to render<br>{rec['failure']}"
                f"</td></tr>")
            diffs[name] = {"failure": rec["failure"]}
            continue
        svg_text = open(os.path.join(ICON_DIR, name + ".svg")).read()
        recon, cmap, surfaces, union = surface_svgs(name, svg_text)
        base = os.path.join(RENDER_DIR, name)
        screenshot_svg(svg_text, base + "-orig.png")
        screenshot_svg(recon, base + "-recon.png")
        screenshot_svg(cmap, base + "-map.png")
        strong, mean = pixel_diff(base + "-orig.png", base + "-recon.png",
                                  base + "-diff.png")
        diffs[name] = {"strong_pixels": strong, "mean_diff": mean,
                       "why": why,
                       "surfaces": [(s["holes"], round(s["area"], 1),
                                     s["depth"]) for s in surfaces]}
        print(f"  {name}: strong-diff pixels={strong} mean={mean} "
              f"surfaces={diffs[name]['surfaces']}")
        resample[name] = resample_test(name, union, surfaces)
        rows_html.append(
            f"<tr><td class='name'>{name}<br><span class='why'>{why}"
            f"</span><br><span class='why'>strong-diff: {strong}px, "
            f"mean {mean}</span></td>"
            f"<td><img src='{name}-orig.png'></td>"
            f"<td><img src='{name}-recon.png'></td>"
            f"<td><img src='{name}-map.png'></td></tr>")

    # Contact sheet for visual QA.
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Topology proof — original vs surface reconstruction</title>
<style>body {{ font-family: system-ui, sans-serif; margin: 24px;
color: #111; }} h1 {{ font-size: 18px; }}
table {{ border-collapse: collapse; }}
td, th {{ border: 1px solid #ddd; padding: 6px 10px;
text-align: center; vertical-align: middle; }}
td.name {{ text-align: left; font-family: monospace; font-size: 13px; }}
.why {{ color: #666; font-size: 11px; font-family: system-ui; }}
td.fail {{ color: #b00; font-size: 13px; text-align: left; }}
img {{ width: 96px; height: 96px; image-rendering: auto; }}
</style></head><body>
<h1>Topology proof — original SVG vs surface reconstruction vs surface map</h1>
<p>Each surface is one filled path (outer loop + hole loops). The map
colors one surface per color. "Strong-diff" counts pixels differing
by &gt;32 in any channel between the original and reconstruction
renders.</p>
<table><tr><th>icon</th><th>original SVG</th>
<th>reconstruction</th><th>surface map</th></tr>
{''.join(rows_html)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "proof.html"), "w") as f:
        f.write(html)
    height = 200 + 118 * len(sample)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars",
         f"--screenshot={os.path.join(RENDER_DIR, 'proof.png')}",
         f"--window-size=760,{height}",
         "file://" + os.path.join(RENDER_DIR, "proof.html")],
        check=True, capture_output=True)
    with open(os.path.join(RENDER_DIR, "diff.json"), "w") as f:
        json.dump({"diffs": diffs, "resample": resample}, f, indent=1)
    print(f"wrote {RENDER_DIR}/proof.png + diff.json")


if __name__ == "__main__":
    main()
