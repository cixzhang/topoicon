#!/usr/bin/env python3
"""Build font proof for the generated icons + the variable FILL experiment.

Builds, in generated/fonts/:
  - GeneratedIcons (static outline font, unioned)
  - GeneratedIconsSharp (static miter/butt font — radius as static fonts)
  - GeneratedIconsVariable (variable wght 300-700)
  - GeneratedIconsFill (variable FILL 0-1 — the shared-masters experiment)

The FILL experiment: for each icon, the fill master is built from the
unioned outline glyph by morphing each hole contour into a knockout
slot that preserves the icon's internal detail as negative space
(see fill_fix.py — the old hole-collapse derivation, which produced
solid silhouettes, is superseded). Interpolating FILL 0->1 morphs
each hole into its slot. Icons with no hole contours get an
identical fill master, so FILL correctly has no effect on them
(per-glyph rule, §9).

Also writes demo HTML pages + Chromium screenshots in
generated/renders/ (run --render to screenshot; needs the Chromium
binary from ~/.cache/ms-playwright).

Usage: .venv/bin/python generated/build_proof.py [--render] [--fill-scale 0.0]
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from build_font import (assign_codepoints, build_font, build_font_from_glyphs,
                        paths_to_glyph, save_woff2, union_paths,
                        contour_signed_areas)
from convert import convert_svg
import variable as varmod
from fontTools.ttLib.tables._g_l_y_f import Glyph

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.join(ROOT, "generated")
ICON_DIR = os.path.join(GEN_DIR, "icons")
FONT_DIR = os.path.join(GEN_DIR, "fonts")
RENDER_DIR = os.path.join(GEN_DIR, "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NAMES = sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))


def load_icons():
    return {n: open(os.path.join(ICON_DIR, n + ".svg")).read() for n in NAMES}


def convert_all(icons, union=True, **params):
    out = {}
    for n, svg in icons.items():
        r = convert_svg(svg, **params)
        if union:
            u, _ = union_paths(r["paths"])
            out[n] = [u] if u is not None else r["paths"]
        else:
            out[n] = r["paths"]
    return out


def contour_depths(glyph):
    """Nesting depth of each contour (0=outer, 1=hole, 2=island, ...).

    Computed GEOMETRICALLY: a contour's depth is the number of other
    contours that fully contain it (all its on-curve points inside).
    Do NOT use winding/area sign here: the union=False masters are not
    winding-normalized, so a solid band's sign depends on its path
    direction, not on whether it is a hole.
    """
    coords = list(glyph.coordinates)
    ends = list(glyph.endPtsOfContours)
    flags = list(glyph.flags)
    contours = []
    start = 0
    for end in ends:
        contours.append([(coords[i], flags[i])
                         for i in range(start, end + 1)])
        start = end + 1

    def point_in_poly(pt, poly):
        # Ray casting, even-odd; a point on the boundary counts as inside.
        x, y = pt
        inside = False
        n = len(poly)
        for i in range(n):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % n]
            if (abs((y2 - y1) * (x - x1) - (x2 - x1) * (y - y1)) < 1e-9
                    and min(x1, x2) - 1e-9 <= x <= max(x1, x2) + 1e-9
                    and min(y1, y2) - 1e-9 <= y <= max(y1, y2) + 1e-9):
                return True
            if (y1 > y) != (y2 > y):
                xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < xin:
                    inside = not inside
        return inside

    oncurve = [[p for p, fl in c if fl == 1] for c in contours]
    depths = []
    for i, ci in enumerate(contours):
        pts = oncurve[i] or [p for p, _ in ci]
        d = 0
        for j, cj in enumerate(contours):
            if i == j:
                continue
            poly = [p for p, _ in cj]
            if all(point_in_poly(p, poly) for p in pts):
                d += 1
        depths.append(d)
    return depths


def collapse_holes(glyph, hole_mask, scale=0.0):
    """Return a copy of a TTGlyph with every hole contour collapsed
    toward its centroid (scale 0 = all points coincident; scale 0.01 =
    1% size, nonzero but invisible).

    SUPERSEDED for the FILL master: collapsing every hole produces
    solid silhouettes and loses all internal detail (see fill_fix.py,
    which morphs holes into knockout slots instead). Kept as a
    utility — fill_fix still uses collapse for selected details
    (islands and sub-threshold holes).

    hole_mask[i] is True iff contour i is a hole (computed by the
    caller on the UNIONED glyph, where nesting is clean — see the FILL
    section in main()). Coordinates are modified in place on a copy,
    so point count, flags and endPts are unchanged: the result is
    point-compatible with the input by construction.
    """
    new_g = Glyph()
    new_coords = glyph.coordinates.copy()
    ends = list(glyph.endPtsOfContours)
    start = 0
    for ci, end in enumerate(ends):
        if hole_mask[ci]:
            pts = [new_coords[i] for i in range(start, end + 1)]
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            for i in range(start, end + 1):
                x, y = new_coords[i]
                new_coords[i] = (int(round(cx + (x - cx) * scale)),
                                 int(round(cy + (y - cy) * scale)))
        start = end + 1
    new_g.coordinates = new_coords
    new_g.endPtsOfContours = ends
    new_g.flags = bytearray(glyph.flags)
    new_g.numberOfContours = glyph.numberOfContours
    new_g.program = glyph.program
    return new_g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--fill-scale", type=float, default=0.0,
                    help="hole-collapse scale for the FILL master "
                         "(0 = coincident points, 0.01 = 1%% size)")
    args = ap.parse_args()

    os.makedirs(FONT_DIR, exist_ok=True)
    os.makedirs(RENDER_DIR, exist_ok=True)
    icons = load_icons()
    codepoints = assign_codepoints(NAMES)
    print(f"icons: {NAMES}")

    # Static outline + sharp fonts.
    glyphs = convert_all(icons, union=True, stroke_width=2,
                         linejoin="round", linecap="round")
    ttf = os.path.join(FONT_DIR, "GeneratedIcons.ttf")
    build_font("GeneratedIcons", glyphs, codepoints, ttf)
    save_woff2(ttf, os.path.join(FONT_DIR, "GeneratedIcons.woff2"))
    print(f"  GeneratedIcons.woff2 "
          f"{os.path.getsize(os.path.join(FONT_DIR, 'GeneratedIcons.woff2'))}B")
    glyphs_sharp = convert_all(icons, union=True, stroke_width=2,
                               linejoin="miter", linecap="butt")
    ttf_s = os.path.join(FONT_DIR, "GeneratedIconsSharp.ttf")
    build_font("GeneratedIconsSharp", glyphs_sharp, codepoints, ttf_s)
    save_woff2(ttf_s, os.path.join(FONT_DIR, "GeneratedIconsSharp.woff2"))
    print(f"  GeneratedIconsSharp.woff2 "
          f"{os.path.getsize(os.path.join(FONT_DIR, 'GeneratedIconsSharp.woff2'))}B")

    # Variable weight font (union=False masters, canonicalized).
    def to_glyphs(gp):
        return {n: paths_to_glyph(ps, canonicalize=True)
                for n, ps in gp.items()}

    m_light = to_glyphs(convert_all(icons, union=False, stroke_width=1.5,
                                    linejoin="round", linecap="round"))
    m_default = to_glyphs(convert_all(icons, union=False, stroke_width=2,
                                      linejoin="round", linecap="round"))
    m_bold = to_glyphs(convert_all(icons, union=False, stroke_width=3,
                                   linejoin="round", linecap="round"))
    comp_l, _ = varmod.compat_report(m_default, m_light)
    comp_b, _ = varmod.compat_report(m_default, m_bold)
    print(f"  wght compat: light {len(comp_l)}/{len(m_default)}, "
          f"bold {len(comp_b)}/{len(m_default)}")
    var_path, stats = varmod.build_variable_font(
        "GeneratedIconsVariable",
        [(300, "Light", m_light), (400, "Regular", m_default),
         (700, "Bold", m_bold)],
        codepoints, FONT_DIR)
    print(f"  variable wght built; frozen: {stats['frozen']}")

    # Variable FILL font: delegated to fill_fix.py (knockout slots).
    # The FILL masters must be unioned: on the union=False masters,
    # overlapping shapes (a spar crossing a ring, a dot inside a dome)
    # make geometric nesting meaningless — a solid band lying inside
    # another shape's outer contour reads as a "hole" (kite's H spar,
    # mushroom's underside line), and a ring's hole can read as depth
    # 2 (windmill hub, blades crossing it). Unioning resolves overlaps
    # into clean outer/hole/island nesting with normalized winding, so
    # positive signed area = hole is reliable there.
    import fill_fix
    if args.fill_scale != 0.0:
        print("  NOTE: --fill-scale is ignored; FILL now uses the "
              "knockout-slot derivation in fill_fix.py")
    _fill_stats, _fill_report = fill_fix.build_fill_font()
    fill_pages = fill_fix.write_pages()

    # CSS + demo pages.
    css = []
    for fam, src, extra in (
            ("GeneratedIcons", "GeneratedIcons.woff2", ""),
            ("GeneratedIconsSharp", "GeneratedIconsSharp.woff2", ""),
            ("GeneratedIconsVariable", "GeneratedIconsVariable-Variable.woff2",
             "  font-weight: 300 700;\n"),
            ("GeneratedIconsFill", "GeneratedIconsFill-Variable.woff2",
             "  font-variation-settings: 'FILL' 0;\n")):
        css.append(f"@font-face {{\n  font-family: '{fam}';\n"
                   f"  src: url('../fonts/{src}') format('woff2');\n"
                   f"  font-display: block;\n{extra}}}")
    css.append("")
    css.append(".gen { font-style: normal; line-height: 1; }")
    for n, c in sorted(codepoints.items()):
        css.append(f".gen-{n}::before {{ content: '\\{c:04x}'; }}")
    css.append("")
    with open(os.path.join(RENDER_DIR, "generated.css"), "w") as f:
        f.write("\n".join(css) + "\n")

    def glyph_span(name, cls, style=""):
        return (f"<span class=\"gen {cls} gen-{name}\" "
                f"style=\"{style}\"></span>")

    def src_svg(name):
        return icons[name].replace('width="24" height="24"', "")

    style = ("body { font-family: system-ui, sans-serif; margin: 32px; "
             "color: #111; } h1 { font-size: 20px; } "
             "h2 { font-size: 16px; margin-top: 36px; } "
             "table { border-collapse: collapse; } "
             "td, th { border: 1px solid #ddd; padding: 8px 14px; "
             "text-align: center; vertical-align: middle; } "
             "td.name { text-align: left; font-family: monospace; "
             "font-size: 13px; } td svg { width: 48px; height: 48px; } "
             ".gen { font-size: 48px; }")

    # Showcase: SVG vs static font vs sharp font.
    rows = []
    for n in NAMES:
        rows.append(
            f"<tr><td class=\"name\">{n}</td><td>{src_svg(n)}</td>"
            f"<td>{glyph_span(n, '', 'font-family:GeneratedIcons')}</td>"
            f"<td>{glyph_span(n, '', 'font-family:GeneratedIconsSharp')}</td>"
            "</tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Generated icons — showcase</title>
<link rel="stylesheet" href="generated.css">
<style>{style}</style></head><body>
<h1>Generated icons — source SVG vs font glyph</h1>
<table><tr><th>icon</th><th>source SVG</th><th>font (round)</th>
<th>font (sharp)</th></tr>{''.join(rows)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "showcase.html"), "w") as f:
        f.write(html)

    # Weight interpolation.
    rows = []
    for n in NAMES:
        cells = "".join(
            f"<td>{glyph_span(n, '', 'font-family:GeneratedIconsVariable;'
                              f'font-weight:{w}')}</td>"
            for w in (300, 400, 550, 700))
        rows.append(f"<tr><td class=\"name\">{n}</td>{cells}</tr>")
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Generated icons — variable weight</title>
<link rel="stylesheet" href="generated.css">
<style>{style}</style></head><body>
<h1>Generated icons — variable weight (wght 300–700)</h1>
<p>550 is interpolated between the 400 and 700 masters.</p>
<table><tr><th>icon</th><th>300</th><th>400</th><th>550</th><th>700</th></tr>
{''.join(rows)}</table>
</body></html>"""
    with open(os.path.join(RENDER_DIR, "weight.html"), "w") as f:
        f.write(html)

    # FILL pages (fill.html, fill-fix-compare.html, fill-detail.html)
    # are written by fill_fix.write_pages() above.
    print(f"wrote {RENDER_DIR}/showcase.html, weight.html, fill.html")

    if args.render:
        for page, out, h in (("showcase.html", "generated-showcase.png", 700),
                             ("weight.html", "generated-weight.png", 700)):
            subprocess.run(
                [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
                 "--hide-scrollbars",
                 f"--screenshot={os.path.join(RENDER_DIR, out)}",
                 "--window-size=900," + str(h),
                 "file://" + os.path.join(RENDER_DIR, page)],
                check=True, capture_output=True)
            print(f"  rendered {out}")
        fill_fix.render_pages(fill_pages)


if __name__ == "__main__":
    main()
