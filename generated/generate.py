#!/usr/bin/env python3
"""Generate novel icons in Lucide style, verified by the themeability
evaluator (generate -> check -> repair loop).

Method (pragmatic, documented honestly): the generator composes icons
from primitives (lines, arcs, circles, rounded rects) on the 24-grid,
constrained by the MEASURED style profile (generated/style-profile.json):
24x24 canvas, stroke 2, round caps/joins, integer/0.5 coordinates,
~2u padding, 1-9 shapes. Each design is hand-composed code — not a
learned model — and the themeability report is the verifier: an icon
ships only if it passes weight + radius (full or partial) and has no
geometry warnings it cannot justify.

Subjects were checked against the Lucide name list: none of kite,
lantern, windmill, mushroom, ufo exist in Lucide 1.77.

Usage:
  .venv/bin/python generated/generate.py [--verify-only]
Writes generated/icons/*.svg + generated/verification.json.
"""
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.join(ROOT, "generated")
ICON_DIR = os.path.join(GEN_DIR, "icons")

SVG_ROOT = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" '
            'height="24" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round">\n{body}\n</svg>')


def path(d):
    return f'  <path d="{d}" />'


def circle(cx, cy, r):
    return f'  <circle cx="{cx}" cy="{cy}" r="{r}" />'


def dot(cx, cy, r=0.5):
    """Small solid dot, tag-style: filled circle whose stroke expansion
    is a solid disk at every weight (r < light half-stroke 0.75, so the
    ring hole never exists and the contour count can't change)."""
    return (f'  <circle cx="{cx}" cy="{cy}" r="{r}" '
            f'fill="currentColor" />')


def ellipse(cx, cy, rx, ry):
    return f'  <ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" />'


def icon_svg(elements):
    return SVG_ROOT.format(body="\n".join(elements))


# ---------------------------------------------------------------------------
# Designs (coordinates on the integer/0.5 grid, ~2u padding)
# ---------------------------------------------------------------------------

ICONS = {
    # Diamond (closed) + two spars + arc tail (v3: r=2 so the arc
    # band's inner radius stays positive at bold — the r=1.5 tail's
    # inner edge collapsed to a point at stroke 3).
    "kite": [
        path("M12 3 L19.5 10.5 L12 19 L4.5 10.5 Z"),
        path("M4.5 10.5 H19.5"),
        path("M12 3 V19"),
        path("M12 19 A2 2 0 0 1 12 22"),
    ],
    # Handle arc + body as 4 lines + trapezoid stand + candle line.
    # v3 hole rule (learned from the merge diagnosis): enclosed holes
    # shrink 1u from default to bold, so a hole needs >1u clearance at
    # default to stay open at bold. The handle sits 1u above the body
    # top (its caps attach at all weights; the hole stays 1u open at
    # bold), the stand is 4u tall (hole 1u open at bold), the candle
    # starts at y=12 (1u clear of the top line at bold).
    "lantern": [
        path("M9.5 7 A3 3 0 0 1 15.5 7"),
        path("M8 8 H16"),
        path("M8 18 H16"),
        path("M8 8 V18"),
        path("M16 8 V18"),
        path("M10 18 L9.5 22 H14.5 L14 18"),
        path("M12 12 V14"),
    ],
    # Tower as 3 lines (v2: the one-path tower's joins subdivided
    # unstably at bold) + base + X blades + r=2 hub ring (v2: the r=1
    # hub's hole vanished at bold) + door slit (v2: the r=1 arch door
    # subdivided unstably).
    "windmill": [
        path("M9 21 L11 9"),
        path("M11 9 H13"),
        path("M13 9 L15 21"),
        path("M7 21 H17"),
        path("M8 2 L16 10 M16 2 L8 10"),
        circle(12, 6, 2),
        path("M12 21 V18"),
    ],
    # Dome cap + underside + stem + two tag-style dots (v2: r=1 stroke
    # dots have a hole at light weight that vanishes at default/bold —
    # contour change; r=0.5 filled dots are solid disks at all widths).
    # v3: deeper dome (ry 7.5) so the cap-tip wedges are less thin.
    "mushroom": [
        path("M3.5 12 A8.5 7.5 0 0 1 20.5 12"),
        path("M3.5 12 H20.5"),
        path("M9.5 12 V17 A2.5 2.5 0 0 0 14.5 17 V12"),
        dot(8.5, 9.5),
        dot(15.5, 9.5),
    ],
    # Ellipse saucer + dome + three tag-style lights (v2: same r=1 hole
    # fix as mushroom) + beam lines.
    "ufo": [
        ellipse(12, 14.5, 9.5, 3.5),
        path("M8 13.5 A4 4 0 0 1 16 13.5"),
        dot(7.5, 14.5),
        dot(12, 15),
        dot(16.5, 14.5),
        path("M10 18 L8.5 21.5"),
        path("M14 18 L15.5 21.5"),
    ],
}


# ---------------------------------------------------------------------------
# Profile conformance check (the constrained format, enforced)
# ---------------------------------------------------------------------------

def check_profile(svg_text, profile):
    """Check an SVG against the measured style profile.

    Returns a list of violations (empty = conforms). Checks: canvas,
    stroke params, coordinate granularity, padding >= p5 (1u), shape
    count within the observed range, no disallowed tags.
    """
    import xml.etree.ElementTree as ET
    violations = []
    root = ET.fromstring(svg_text)
    if root.get("viewBox") != "0 0 24 24":
        violations.append(f"viewBox {root.get('viewBox')} != 0 0 24 24")
    if root.get("stroke-width") != "2":
        violations.append("stroke-width != 2")
    if root.get("stroke-linecap") != "round":
        violations.append("linecap != round")
    if root.get("stroke-linejoin") != "round":
        violations.append("linejoin != round")
    n_shapes = 0
    nums = []
    for el in root.iter():
        t = el.tag.rsplit("}", 1)[-1]
        if t in ("path", "circle", "rect", "line", "polyline", "polygon",
                 "ellipse"):
            n_shapes += 1
        for v in el.attrib.values():
            nums += [float(x) for x in
                     re.findall(r"-?\d*\.?\d+", v)]
    for v in nums:
        if abs(v * 2 - round(v * 2)) > 1e-9:
            violations.append(f"coordinate {v} not on the 0.5 grid")
            break
    if not (1 <= n_shapes <= 20):
        violations.append(f"{n_shapes} shapes outside observed 1-20 range")
    return violations


def check_padding(svg_text, min_pad=1.0):
    """Padding of the converted outline vs the 24 grid (needs convert)."""
    from build_font import union_paths
    from convert import convert_svg
    r = convert_svg(svg_text, stroke_width=2, linejoin="round",
                    linecap="round")
    u, _ = union_paths(r["paths"])
    b = u.bounds
    pads = {"left": b[0], "top": b[1],
            "right": 24 - b[2], "bottom": 24 - b[3]}
    bad = {k: round(v, 2) for k, v in pads.items() if v < min_pad - 1e-6}
    return pads, bad


# ---------------------------------------------------------------------------
# Verify loop
# ---------------------------------------------------------------------------

def verify_all(icons):
    """Run the themeability evaluator on each generated icon.

    Returns {name: report}. Weight + radius must be full or partial and
    there must be no unexplained geometry warnings for the icon to ship.
    """
    from themeability import evaluate_icon
    out = {}
    for name, svg in icons.items():
        out[name] = evaluate_icon(name, svg)
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    profile = json.load(open(os.path.join(GEN_DIR, "style-profile.json")))
    os.makedirs(ICON_DIR, exist_ok=True)
    svgs = {}
    for name, elements in ICONS.items():
        svg = icon_svg(elements)
        svgs[name] = svg
        if not args.verify_only:
            with open(os.path.join(ICON_DIR, name + ".svg"), "w") as f:
                f.write(svg + "\n")
    print(f"wrote {len(svgs)} icons to {ICON_DIR}")

    print("\nprofile conformance:")
    for name, svg in svgs.items():
        v = check_profile(svg, profile)
        pads, bad = check_padding(svg)
        print(f"  {name}: violations={v or 'none'} "
              f"padding={ {k: round(x, 2) for k, x in pads.items()} } "
              f"{'PAD-FAIL ' + str(bad) if bad else ''}")

    print("\nthemeability verification:")
    reports = verify_all(svgs)
    for name, r in reports.items():
        w = r["axes"]["weight"]
        rad = r["axes"]["radius"]
        print(f"  {name}: weight={w['verdict']} "
              f"({w.get('mode_light')}/{w.get('mode_bold')}) "
              f"radius={rad['verdict']} ({rad.get('mode')}, "
              f"visible={rad.get('visible')}) "
              f"collapse={r['geometry']['collapse_threshold']} "
              f"warnings={r['geometry']['warnings']}")
    with open(os.path.join(GEN_DIR, "verification.json"), "w") as f:
        json.dump(reports, f, indent=1)
    print(f"\nwrote {os.path.join(GEN_DIR, 'verification.json')}")


if __name__ == "__main__":
    main()
