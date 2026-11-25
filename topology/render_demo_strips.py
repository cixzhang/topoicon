#!/usr/bin/env python3
"""Render frame-strip PNGs for the topology demo (Phase 2).

Builds strip HTML files from topology/demo_data.json (morph frames
interpolated in Python with the same math as the demo page) and
screenshots them with headless Chromium.

Usage:
  .venv/bin/python topology/render_demo_strips.py
Outputs (topology/renders/):
  demo-morph-<a>-<b>.png — t=0, .25, .5, .75, 1
  demo-morph-circle-square-naive.png — unaligned control
  demo-hole-collapse.png, demo-dot-scale-in.png,
  demo-tear-oc.png, demo-tear-split.png, demo-dots-merge.png
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(ROOT, "topology")
RENDER_DIR = os.path.join(TOPO_DIR, "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

INK = "#111111"


def loops_to_d(loops):
    """SVG path d for a list of point loops (nonzero winding)."""
    parts = []
    for pts in loops:
        if not pts:
            continue
        d = [f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"]
        d += [f"L{x:.2f},{y:.2f}" for x, y in pts[1:]]
        d.append("Z")
        parts.append("".join(d))
    return " ".join(parts)


def lerp_loop(a, b, t):
    return [[x + (u - x) * t, y + (v - y) * t]
            for (x, y), (u, v) in zip(a, b)]


def morph_frame(pair, t):
    loops = []
    for s in pair["surfaces"]:
        loops.append(lerp_loop(s["outer"]["a"], s["outer"]["b"], t))
        for h in s["holes"]:
            loops.append(lerp_loop(h["a"], h["b"], t))
    return loops


def scale_loop(pts, center, s):
    cx, cy = center
    return [[cx + (x - cx) * s, cy + (y - cy) * s] for x, y in pts]


def svg_frame(loops, size, fill=INK):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'width="{size}" height="{size}">'
            f'<path d="{loops_to_d(loops)}" fill="{fill}" '
            f'fill-rule="nonzero"/></svg>')


def screenshot(html, out_path, width, height):
    tmp = out_path + ".html"
    with open(tmp, "w") as f:
        f.write(html)
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_path}",
         f"--window-size={width},{height}", "file://" + tmp],
        check=True, capture_output=True)
    os.remove(tmp)


def strip_page(title, subtitle, frames, frame_size, cell_w=None, pad=110):
    """frames: list of (svg_html, caption_html, is_threshold)."""
    cell_w = cell_w or frame_size + 16
    cells = []
    for svg, cap, thr in frames:
        cls = "cell threshold" if thr else "cell"
        cells.append(f'<div class="{cls}">{svg}<div class="cap">{cap}'
                     f'</div></div>')
    width = cell_w * len(frames) + 32
    height = frame_size + pad
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<style>body {{ margin: 0; padding: 16px; background: #fff;
font-family: system-ui, sans-serif; color: #111; }}
h1 {{ font-size: 16px; margin: 0 0 2px; }}
p.sub {{ font-size: 12px; color: #555; margin: 0 0 12px; }}
.row {{ display: flex; gap: 0; }}
.cell {{ width: {cell_w}px; text-align: center; padding: 6px 0 2px;
border: 2px solid transparent; border-radius: 6px; box-sizing: border-box; }}
.cell.threshold {{ border-color: #c00; background: #fff5f5; }}
.cap {{ font-size: 11px; line-height: 1.35; margin-top: 4px;
font-family: ui-monospace, monospace; }}
.thr-label {{ color: #c00; font-weight: 700; }}
svg {{ display: block; margin: 0 auto; }}
</style></head><body><h1>{title}</h1><p class="sub">{subtitle}</p>
<div class="row">{''.join(cells)}</div></body></html>"""
    return html, width, height


def render_morph_strips(data):
    for g in data["morph_groups"]:
        for pair in g["pairs"]:
            a, b = pair["a"], pair["b"]
            nodes = []
            for s in pair["surfaces"]:
                nodes.append(str(s["outer"]["nodes"]))
                nodes += [str(h["nodes"]) for h in s["holes"]]
            frames = []
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                loops = morph_frame(pair, t)
                name = a if t == 0 else (b if t == 1 else "&nbsp;")
                frames.append((svg_frame(loops, 150),
                               f"t={t}<br>{name}", False))
            html, w, h = strip_page(
                f"Morph: {a} &rarr; {b}",
                f"signature {g['signature']} &middot; nodes per loop: "
                f"{'+'.join(nodes)} &middot; mean node travel "
                f"{pair['mean_travel']}u",
                frames, 150)
            out = os.path.join(RENDER_DIR, f"demo-morph-{a}-{b}.png")
            screenshot(html, out, w, h)
            print(f"  {out} ({w}x{h})")


def render_naive_strip(data):
    pair = data["naive_control"]
    frames = []
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        loops = morph_frame(pair, t)
        frames.append((svg_frame(loops, 150), f"t={t}", False))
    html, w, h = strip_page(
        "Control: circle &rarr; square WITHOUT start-point alignment",
        "raw contour starts, no shift search &middot; mean node travel "
        f"{pair['mean_travel']}u vs 1.003u aligned &mdash; the morph "
        "spins instead of reshaping",
        frames, 150)
    out = os.path.join(RENDER_DIR, "demo-morph-circle-square-naive.png")
    screenshot(html, out, w, h)
    print(f"  {out} ({w}x{h})")


def render_hole_collapse(data):
    hc = data["transitions"]["hole_collapse"]
    frames = []
    for s in (1.0, 0.75, 0.5, 0.25, 0.1, 0.0):
        hole = scale_loop(hc["hole"], hc["hole_centroid"], s)
        loops = [hc["outer"], hole]
        r = hc["hole_radius"] * s
        area = hc["hole_area"] * s * s
        thr = (s == 0.0)
        cap = (f"scale {s}<br>hole r={r:.2f}u area={area:.1f}u&sup2;"
               + ("<br><span class='thr-label'>THRESHOLD: hole gone"
                  "</span>" if thr else "<br>1 surface, 1 hole"))
        frames.append((svg_frame(loops, 130), cap, thr))
    html, w, h = strip_page(
        "Hole collapse: donut &rarr; disc (hole radius &rarr; 0)",
        "hole loop scaled toward its centroid; at scale 0 the hole's "
        "64 nodes sit on the centroid (degenerate loop, dead weight)",
        frames, 130, pad=150)
    out = os.path.join(RENDER_DIR, "demo-hole-collapse.png")
    screenshot(html, out, w, h)
    print(f"  {out} ({w}x{h})")


def render_dot_scale_in(data):
    ds = data["transitions"]["dot_scale_in"]
    frames = []
    for s in (0.0, 0.25, 0.5, 0.75, 1.0):
        dot = scale_loop(ds["dot"], ds["dot_centroid"], s)
        loops = [ds["ring_outer"], ds["ring_hole"], dot]
        cap = f"scale {s}<br>dot r={ds['dot_radius'] * s:.2f}u"
        if s == 0.0:
            cap += "<br>surface present, zero size"
        frames.append((svg_frame(loops, 130), cap, False))
    html, w, h = strip_page(
        "Surface appearing: dot scales in from zero (circle-dot)",
        "a surface entering the set is a scale keyframe on its own "
        "nodes; at scale 0 it is invisible but still in the structure",
        frames, 130, pad=150)
    out = os.path.join(RENDER_DIR, "demo-dot-scale-in.png")
    screenshot(html, out, w, h)
    print(f"  {out} ({w}x{h})")


def render_frame_transition(data, key, title, subtitle, size=120,
                            param_fmt=None):
    tr = data["transitions"][key]
    # Threshold frame = first frame whose (surfaces, holes) differs
    # from the first frame's.
    first = (tr["frames"][0]["surfaces"], tr["frames"][0]["holes"])
    thr_idx = next((i for i, f in enumerate(tr["frames"])
                    if (f["surfaces"], f["holes"]) != first), None)
    frames = []
    for i, f in enumerate(tr["frames"]):
        loops = [lp["pts"] for lp in f["loops"]]
        param = param_fmt(f["param"]) if param_fmt else str(f["param"])
        cap = (f"{param}<br>"
               f"{f['surfaces']} surf, {f['holes']} hole"
               f"{'s' if f['holes'] != 1 else ''}")
        if i == thr_idx:
            cap += "<br><span class='thr-label'>THRESHOLD</span>"
        frames.append((svg_frame(loops, size), cap, i == thr_idx))
    html, w, h = strip_page(title, subtitle, frames, size, pad=150)
    out = os.path.join(RENDER_DIR, f"demo-{key.replace('_', '-')}.png")
    screenshot(html, out, w, h)
    print(f"  {out} ({w}x{h})  threshold frame index: {thr_idx}")


def main():
    data = json.load(open(os.path.join(TOPO_DIR, "demo_data.json")))
    os.makedirs(RENDER_DIR, exist_ok=True)
    print("morph strips:")
    render_morph_strips(data)
    render_naive_strip(data)
    print("transition strips:")
    render_hole_collapse(data)
    render_dot_scale_in(data)
    render_frame_transition(
        data, "tear_oc",
        "Tear birth: O &rarr; C (slit from outer boundary to the hole)",
        "dagger tear (1.5u wide) grows down from y=-1; measured jump "
        "between tip y=3.0 (still 1 hole, tangent contact) and y=3.5 "
        "(0 holes)",
        param_fmt=lambda v: f"tear tip y={v}")
    render_frame_transition(
        data, "tear_split",
        "Tear birth: one disc splits into two",
        "dagger tear (1.5u wide) grows top to bottom; measured jump "
        "between tip y=23.0 (still 1 surface, tangent contact) and "
        "y=23.5 (2)",
        param_fmt=lambda v: f"tear tip y={v}")
    render_frame_transition(
        data, "dots_merge",
        "Surfaces merging: two dots become one",
        "center distance d shrinks; measured jump between d=4.2 "
        "(2 surfaces) and d=4.0 (1 surface, tangent contact unions)",
        size=130, param_fmt=lambda v: f"d={v}")


if __name__ == "__main__":
    main()
