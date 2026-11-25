#!/usr/bin/env python3
"""Optical-size (opsz) axis prototype for the Lucide font-icon compiler.

Derives a small-size master from the outline glyph by collapsing fine
details toward their centroids — generalizing the FILL hole-collapse
trick (GENERATION.md §5) from "all holes" to "details below the 16px
visibility threshold (1.5u)":

  - small holes (bbox min-dim < 1.5u) collapse toward their centroid:
    a tiny ring becomes a solid dot at small size.
  - small islands (dots, detached details, min-dim < 1.5u) collapse
    toward their centroid: a sub-pixel dot vanishes cleanly instead
    of rendering as a grey smudge.

Both operations modify coordinates in place on a glyph copy, so the
small master is point-compatible with the large master by
construction — a variable `opsz` axis (16 small -> 24 default) needs
no redraw.

Two representations, two fonts:
  - 1-axis opsz font: UNIONED masters. The union is the rendered ink,
    so every detail the probe finds (intra- AND inter-shape holes,
    nested islands) is a contour of the unioned glyph and collapses
    in place. Default = unioned glyph, small = collapsed unioned
    glyph, large (48) = default again (pins deltas to zero above 24;
    without it varLib would extrapolate the collapse past 24).
  - 2-axis opsz x wght font: FLAT (union=False) masters, because the
    boolean union re-topologizes per width (unioned wght masters are
    1/5 point-compatible on the generated icons vs 5/5 union=False).
    Collapse targets are identified on the unioned glyph and mapped
    onto flat contours by centroid containment. Targets with no
    matching flat contour — inter-shape holes, formed by the
    arrangement of several shapes — cannot collapse on flat masters:
    that is the derivation gap, measured and reported on the Lucide
    sample. Gaps (details lost by merging) are not collapsible on
    either representation: they need gap-widening or a redraw.

Guards (per-glyph rule, §9): never collapse the last remaining
contour; never collapse a target holding >25% of the ink (it is the
icon, not a detail); icons with no collapsible details get an
identical small master (opsz has no effect on them — by design).

Builds, in generated/fonts/:
  - GeneratedIconsOpsz-Variable (variable opsz 16-48, default 24,
    unioned masters; the 5 generated icons + the 2 opsz demo icons)
  - GeneratedIconsOpszWght-Variable (2-axis opsz x wght, flat masters)
  - LucideOpszSample-Variable (variable opsz for a Lucide sample)

Renders in generated/renders/ (run --render; needs the Chromium
binary from ~/.cache/ms-playwright). The 16px proof is screenshotted
at device scale factor 1 (true 16px rasterization) and magnified with
PIL nearest-neighbour so the pixels are visible. The comparison is
one font, two settings: the variable font at opsz 24 rendered at
16px (no compensation — the problem) vs opsz 16 rendered at 16px
(the fix).

Usage: .venv/bin/python generated/build_opsz.py [--render]
       [--lucide-limit N] [--collapse-scale 0.0]
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from build_font import (GRID, UPM, assign_codepoints,
                        build_font_from_glyphs, contour_bboxes,
                        contour_depths, contour_signed_areas,
                        paths_to_glyph, save_woff2, union_paths)
from convert import convert_svg
from themeability import evaluate_opsz
import variable as varmod
from fontTools.ttLib.tables._g_l_y_f import Glyph

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_DIR = os.path.join(ROOT, "generated")
ICON_DIR = os.path.join(GEN_DIR, "icons")
OPSZ_ICON_DIR = os.path.join(GEN_DIR, "opsz-icons")
FONT_DIR = os.path.join(GEN_DIR, "fonts")
RENDER_DIR = os.path.join(GEN_DIR, "renders")
LUCIDE_DIR = os.path.join(ROOT, "node_modules/lucide-static/icons")
THEMEABILITY_JSON = os.path.join(ROOT, "dist", "themeability.json")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NAMES = sorted(f[:-4] for f in os.listdir(ICON_DIR) if f.endswith(".svg"))
OPSZ_NAMES = sorted(f[:-4] for f in os.listdir(OPSZ_ICON_DIR)
                    if f.endswith(".svg")) if os.path.isdir(OPSZ_ICON_DIR) \
    else []
ALL_NAMES = sorted(set(NAMES) | set(OPSZ_NAMES))
OPSZ_SMALL = 16
OPSZ_DEFAULT = 24
OPSZ_MAX = 48
# Visibility threshold at 16px: 24/16 = 1.5u renders at 1px.
COLLAPSE_THRESHOLD_U = GRID / OPSZ_SMALL
# Never collapse a target holding more than this share of the ink.
MAX_COLLAPSE_INK_SHARE = 0.25


# ---------------------------------------------------------------------------
# Collapse targets on the unioned outline
# ---------------------------------------------------------------------------

def _pathops_depths(contours):
    """Nesting depth per contour of a unioned pathops path, via
    Path.contains on each contour's first point. Even depth = ink
    (0 outer, 2 island inside a hole); odd = hole."""
    depths = []
    for i, c in enumerate(contours):
        pt = c.points[0]
        depths.append(sum(1 for j, d in enumerate(contours)
                          if j != i and d.contains(pt)))
    return depths


def find_collapse_targets(union_path, threshold_u=COLLAPSE_THRESHOLD_U):
    """Collapse targets on the unioned outline: holes (odd depth) and
    islands (even depth, < 50% of the ink, union has > 1 contour)
    with bbox min-dim < threshold_u. Returns a list of dicts with
    kind, contour index, centroid (SVG units), min_dim_u, area_u2,
    ink_share. The union is the rendered ink, so this is the complete
    set of details that die at the probe size (cf. evaluate_opsz).
    """
    contours = list(union_path.contours)
    n = len(contours)
    depths = _pathops_depths(contours)
    total_ink = abs(union_path.area) or 1.0
    targets = []
    for i, c in enumerate(contours):
        b = c.bounds
        min_dim = min(b[2] - b[0], b[3] - b[1])
        if min_dim >= threshold_u:
            continue
        area = abs(c.area)
        ink_share = area / total_ink
        kind = "hole" if depths[i] % 2 == 1 else "island"
        if kind == "island" and (n <= 1 or ink_share >= 0.5):
            continue
        pts = c.points
        cx = (b[0] + b[2]) / 2.0
        cy = (b[1] + b[3]) / 2.0
        targets.append({"kind": kind, "contour": i,
                        "centroid": (cx, cy),
                        "min_dim_u": round(min_dim, 2),
                        "area_u2": round(area, 2),
                        "ink_share": round(ink_share, 3),
                        "guard_blocked":
                            ink_share > MAX_COLLAPSE_INK_SHARE})
    return targets


# ---------------------------------------------------------------------------
# Per-shape glyph assembly (flat masters share this code path, so their
# contour order/structure match by construction)
# ---------------------------------------------------------------------------

def shape_glyphs(shape_paths, canonicalize=True):
    """One TTGlyph per shape path (union=False, per-shape contours)."""
    return [paths_to_glyph([p], canonicalize=canonicalize)
            for p in shape_paths]


def merge_glyphs(glyphs):
    """Concatenate TTGlyphs into one glyph (all contours, in order)."""
    from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
    from fontTools.ttLib.tables.ttProgram import Program

    merged = Glyph()
    coords = []
    flags = bytearray()
    ends = []
    offset = 0
    for g in glyphs:
        coords.extend(list(g.coordinates))
        flags.extend(g.flags)
        for e in g.endPtsOfContours:
            ends.append(e + offset)
        offset += len(g.coordinates)
    merged.coordinates = GlyphCoordinates(coords)
    merged.flags = flags
    merged.endPtsOfContours = ends
    merged.numberOfContours = len(ends)
    # Bare Glyph() has no program; fontTools needs one at compile time.
    merged.program = Program()
    return merged


def glyph_from_shapes(shape_paths, canonicalize=True):
    """The full glyph, built as merged per-shape glyphs."""
    return merge_glyphs(shape_glyphs(shape_paths, canonicalize))


# ---------------------------------------------------------------------------
# Detail-collapse derivation
# ---------------------------------------------------------------------------

def collapse_contours_toward_centroid(glyph, mask, scale=0.0):
    """Return a copy of a TTGlyph with the masked contours collapsed
    toward their centroids (scale 0 = all points coincident).

    Coordinates are modified in place on a copy — point count, flags
    and endPts are untouched, so the result is point-compatible with
    the input by construction. (Same technique as the FILL build in
    build_proof.py; generalized from holes to any masked contour.)
    The collapse point is the contour's bbox centre, not the mean of
    its points: the mean is biased by off-curve control points (for a
    circle the control points cluster asymmetrically), while the bbox
    centre is exact for symmetric contours.
    """
    new_g = Glyph()
    new_coords = glyph.coordinates.copy()
    ends = list(glyph.endPtsOfContours)
    start = 0
    for ci, end in enumerate(ends):
        if mask[ci]:
            pts = [new_coords[i] for i in range(start, end + 1)]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            cx = (min(xs) + max(xs)) / 2.0
            cy = (min(ys) + max(ys)) / 2.0
            for i in range(start, end + 1):
                x, y = new_coords[i]
                new_coords[i] = (int(round(cx + (x - cx) * scale)),
                                 int(round(cy + (y - cy) * scale)))
        start = end + 1
    new_g.coordinates = new_coords
    new_g.endPtsOfContours = ends
    new_g.flags = bytearray(glyph.flags)
    new_g.numberOfContours = glyph.numberOfContours
    new_g.program = getattr(glyph, "program", None)
    return new_g


def _apply_last_contour_guard(mask, glyph):
    """Never collapse the last remaining contour: if the mask would
    collapse everything, keep the largest contour un-collapsed."""
    n = glyph.numberOfContours
    if sum(mask) >= n and n > 0:
        areas = contour_signed_areas(glyph)
        keep = max(range(n), key=lambda i: abs(areas[i]))
        mask[keep] = False
    return mask


def derive_small_master_union(svg_text, threshold_u=COLLAPSE_THRESHOLD_U,
                              scale=0.0, **params):
    """Derive the small-size master on UNIONED masters (1-axis opsz
    font). Default = unioned glyph; small = same glyph with every
    collapse target (that passes the guards) collapsed in place.
    Every target is a contour of the unioned glyph, so there is no
    derivation gap here — only the ink-share guard can block one.
    Returns (small_glyph, default_glyph, report).
    """
    paths = convert_svg(svg_text, **params)["paths"]
    union_path, _dropped = union_paths(paths)
    default_glyph = paths_to_glyph([union_path], canonicalize=True)
    targets = find_collapse_targets(union_path, threshold_u)
    mask = [False] * default_glyph.numberOfContours
    collapsed = []
    for t in targets:
        if t["guard_blocked"]:
            continue
        mask[t["contour"]] = True
        collapsed.append(t)
    mask = _apply_last_contour_guard(mask, default_glyph)
    collapsed = [t for t in collapsed if mask[t["contour"]]]
    small_glyph = collapse_contours_toward_centroid(
        default_glyph, mask, scale=scale)
    report = {"contours": default_glyph.numberOfContours,
              "targets": len(targets),
              "collapsed": len(collapsed),
              "collapsed_detail": [
                  f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
                  for t in collapsed],
              "holes_collapsed": sum(1 for t in collapsed
                                     if t["kind"] == "hole"),
              "islands_collapsed": sum(1 for t in collapsed
                                       if t["kind"] == "island"),
              "guard_blocked": sum(1 for t in targets
                                   if t["guard_blocked"]),
              "derivation_gap": 0,
              "varies": len(collapsed) > 0}
    return small_glyph, default_glyph, report


def derive_small_master_flat(svg_text, threshold_u=COLLAPSE_THRESHOLD_U,
                             scale=0.0, **params):
    """Derive the small-size master on FLAT (union=False) masters
    (2-axis opsz x wght font). Targets are identified on the unioned
    glyph and mapped onto flat contours by bbox containment: a flat
    contour collapses if its bbox lies inside the target's bbox
    (expanded by 0.1u). Centroid containment does NOT work here —
    concentric contours share a centroid (bullseye's rings would all
    match the centre hole). Targets with no matching flat contour —
    inter-shape holes, formed by the arrangement of several shapes —
    cannot collapse on flat masters: they are the derivation gap.
    Returns (small_glyph, default_glyph, report).
    """
    paths = convert_svg(svg_text, **params)["paths"]
    union_path, _dropped = union_paths(paths)
    default_glyph = glyph_from_shapes(paths, canonicalize=True)
    targets = find_collapse_targets(union_path, threshold_u)
    union_contours = list(union_path.contours)

    # Flat contours in glyph order (paths_to_glyph draws paths in
    # order, contours in order — matches the merged glyph).
    flat_boxes = []  # (x0, y0, x1, y1) in SVG units, one per contour
    for p in paths:
        for c in p.contours:
            flat_boxes.append(c.bounds)
    assert len(flat_boxes) == default_glyph.numberOfContours, \
        "flat contour count mismatch between pathops and glyph"

    def _matches(target_box, flat_box, tol=0.1):
        return (flat_box[0] >= target_box[0] - tol
                and flat_box[1] >= target_box[1] - tol
                and flat_box[2] <= target_box[2] + tol
                and flat_box[3] <= target_box[3] + tol)

    mask = [False] * default_glyph.numberOfContours
    collapsed_targets = []
    gap_targets = []
    for t in targets:
        if t["guard_blocked"]:
            continue
        tbox = union_contours[t["contour"]].bounds
        matched = [i for i, fb in enumerate(flat_boxes)
                   if _matches(tbox, fb)]
        if matched:
            for i in matched:
                mask[i] = True
            collapsed_targets.append(t)
        else:
            gap_targets.append(t)
    mask = _apply_last_contour_guard(mask, default_glyph)
    # Recompute which targets still collapse after the guard.
    pre_guard = collapsed_targets
    collapsed_targets = []
    for t in pre_guard:
        tbox = union_contours[t["contour"]].bounds
        if any(mask[i] for i, fb in enumerate(flat_boxes)
               if _matches(tbox, fb)):
            collapsed_targets.append(t)
        else:
            gap_targets.append(t)
    small_glyph = collapse_contours_toward_centroid(
        default_glyph, mask, scale=scale)
    report = {"contours": default_glyph.numberOfContours,
              "targets": len(targets),
              "collapsed": len(collapsed_targets),
              "collapsed_detail": [
                  f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
                  for t in collapsed_targets],
              "holes_collapsed": sum(1 for t in collapsed_targets
                                     if t["kind"] == "hole"),
              "islands_collapsed": sum(1 for t in collapsed_targets
                                       if t["kind"] == "island"),
              "guard_blocked": sum(1 for t in targets
                                   if t["guard_blocked"]),
              "derivation_gap": len(gap_targets),
              "gap_detail": [
                  f"{t['kind']} {t['min_dim_u']}u ({t['ink_share']:.0%} ink)"
                  for t in gap_targets],
              "flat_contours_collapsed": sum(mask),
              "varies": sum(mask) > 0}
    return small_glyph, default_glyph, report


def convert_shapes(svg_text, **params):
    """Convert one SVG; return the per-shape (union=False) paths."""
    return convert_svg(svg_text, **params)["paths"]


# ---------------------------------------------------------------------------
# 2-axis variable font builder (opsz x wght)
# ---------------------------------------------------------------------------

def build_variable_font_2axis(family_name, masters, codepoints, out_dir,
                              axes, default_location):
    """Build a 2-axis variable TTF from masters.

    masters: list of (location_dict, style_name, {glyph_name: TTGlyph})
    with the default master included. axes: list of dicts with tag,
    name, minimum, maximum, default. Incompatible glyphs are frozen at
    the default master's outline in the non-default masters.

    Returns (varfont_path, stats dict).
    """
    from fontTools.designspaceLib import (AxisDescriptor,
                                          DesignSpaceDocument,
                                          SourceDescriptor)

    default = None
    for loc, _style, glyphs in masters:
        if loc == default_location:
            default = glyphs
            break
    if default is None:
        raise ValueError("masters must include the default location")

    os.makedirs(out_dir, exist_ok=True)
    ds = DesignSpaceDocument()
    for ax in axes:
        axis = AxisDescriptor()
        axis.tag = ax["tag"]
        axis.name = ax["name"]
        axis.minimum = ax["minimum"]
        axis.maximum = ax["maximum"]
        axis.default = ax["default"]
        ds.addAxis(axis)

    frozen = {}
    master_paths = []
    for loc, style, glyphs in masters:
        frozen_here = []
        if loc != default_location:
            frozen_glyphs = {}
            for name, g in glyphs.items():
                if name in default and not varmod.glyphs_compatible(
                        default[name], g):
                    frozen_glyphs[name] = default[name]
                    frozen_here.append(name)
                else:
                    frozen_glyphs[name] = g
            glyphs = frozen_glyphs
            frozen[style] = frozen_here
        path = os.path.join(out_dir, f"{family_name}-{style}.ttf")
        build_font_from_glyphs(family_name, glyphs, codepoints, path, style)
        master_paths.append(path)
        src = SourceDescriptor()
        src.name = style
        src.path = path
        src.familyName = family_name
        src.styleName = style
        src.location = {ax["name"]: loc[ax["name"]] for ax in axes}
        if loc == default_location:
            src.copyFeatures = True
        ds.addSource(src)

    ds_path = os.path.join(out_dir, f"{family_name}.designspace")
    ds.write(ds_path)

    from fontTools import varLib
    var_path = os.path.join(out_dir, f"{family_name}-Variable.ttf")
    varfont = varLib.build(ds)[0]
    varfont.save(var_path)
    save_woff2(var_path,
               os.path.join(out_dir, f"{family_name}-Variable.woff2"))
    stats = {
        "glyphs": len(default),
        "frozen": {k: len(v) for k, v in frozen.items()},
        "frozen_names": frozen,
        "masters": master_paths,
        "designspace": ds_path,
        "var_ttf": var_path,
    }
    return var_path, stats


# ---------------------------------------------------------------------------
# Generated icons: 1-axis opsz (unioned) + 2-axis opsz x wght (flat)
# ---------------------------------------------------------------------------

def _load_icons(names, dirs):
    icons = {}
    for n in names:
        for d in dirs:
            p = os.path.join(d, n + ".svg")
            if os.path.exists(p):
                icons[n] = open(p).read()
                break
    return icons


def build_generated(args):
    icons = _load_icons(ALL_NAMES, [ICON_DIR, OPSZ_ICON_DIR])
    codepoints = assign_codepoints(sorted(icons))
    print(f"generated + opsz demo icons: {sorted(icons)}")

    # 1-axis opsz on UNIONED masters.
    default_glyphs, small_glyphs, reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_small_master_union(
            svg, scale=args.collapse_scale,
            stroke_width=2, linejoin="round", linecap="round")
        default_glyphs[n] = default
        small_glyphs[n] = small
        # Probe (what dies at 16px) vs derivation (what collapses):
        # gaps die but are not collapsible — the note must not claim
        # "no detail dies" for a gap-only icon (bar-stripes).
        paths = convert_svg(svg, stroke_width=2, linejoin="round",
                            linecap="round")["paths"]
        union_path, _dropped = union_paths(paths)
        rep["probe_16"] = evaluate_opsz(union_path)["sizes"]["16"]
        reports[n] = rep
        print(f"  {n}: contours {rep['contours']}, collapsed "
              f"{rep['collapsed']} "
              f"({', '.join(rep['collapsed_detail']) or 'none'}), "
              f"probe lost@16 {rep['probe_16']['details_lost']}")
    comp, incompat = varmod.compat_report(default_glyphs, small_glyphs)
    print(f"  opsz compat (small vs default, unioned): "
          f"{len(comp)}/{len(icons)} (incompatible: {incompat})")

    var_path, stats = varmod.build_variable_font(
        "GeneratedIconsOpsz",
        [(OPSZ_SMALL, "Small", small_glyphs),
         (OPSZ_DEFAULT, "Regular", default_glyphs),
         (OPSZ_MAX, "Large", default_glyphs)],
        codepoints, FONT_DIR, axis_tag="opsz", axis_name="Optical Size",
        axis_min=OPSZ_SMALL, axis_max=OPSZ_MAX, axis_default=OPSZ_DEFAULT)
    print(f"  variable opsz built; frozen: {stats['frozen']}")
    woff2 = os.path.join(FONT_DIR, "GeneratedIconsOpsz-Variable.woff2")
    print(f"  GeneratedIconsOpsz-Variable.woff2 {os.path.getsize(woff2)}B")

    # 2-axis opsz x wght on FLAT masters.
    flat_default, flat_small, flat_reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_small_master_flat(
            svg, scale=args.collapse_scale,
            stroke_width=2, linejoin="round", linecap="round")
        flat_default[n] = default
        flat_small[n] = small
        flat_reports[n] = rep
        print(f"  flat {n}: collapsed {rep['collapsed']}, "
              f"gap {rep['derivation_gap']} "
              f"({', '.join(rep['gap_detail']) or 'none'})")
    bold_glyphs, small_bold_glyphs, bold_reports = {}, {}, {}
    for n, svg in sorted(icons.items()):
        small_bold, bold, rep = derive_small_master_flat(
            svg, scale=args.collapse_scale,
            stroke_width=3, linejoin="round", linecap="round")
        bold_glyphs[n] = bold
        small_bold_glyphs[n] = small_bold
        bold_reports[n] = rep
    comp_b, incompat_b = varmod.compat_report(flat_default, bold_glyphs)
    comp_sb, incompat_sb = varmod.compat_report(flat_default,
                                                small_bold_glyphs)
    comp_fs, incompat_fs = varmod.compat_report(flat_default, flat_small)
    print(f"  wght compat (bold vs default, flat): {len(comp_b)}/{len(icons)} "
          f"(incompatible: {incompat_b})")
    print(f"  small-bold compat: {len(comp_sb)}/{len(icons)} "
          f"(incompatible: {incompat_sb})")
    print(f"  flat small compat: {len(comp_fs)}/{len(icons)} "
          f"(incompatible: {incompat_fs})")
    print(f"  bold collapse: "
          f"{ {n: r['collapsed'] for n, r in bold_reports.items()} }")
    axes = [
        {"tag": "opsz", "name": "Optical Size",
         "minimum": OPSZ_SMALL, "maximum": OPSZ_MAX,
         "default": OPSZ_DEFAULT},
        {"tag": "wght", "name": "Weight",
         "minimum": 300, "maximum": 700, "default": 400},
    ]
    var2_path, stats2 = build_variable_font_2axis(
        "GeneratedIconsOpszWght",
        [({"Optical Size": OPSZ_DEFAULT, "Weight": 400}, "Regular",
          flat_default),
         ({"Optical Size": OPSZ_SMALL, "Weight": 400}, "Small",
          flat_small),
         ({"Optical Size": OPSZ_DEFAULT, "Weight": 700}, "Bold",
          bold_glyphs),
         ({"Optical Size": OPSZ_SMALL, "Weight": 700}, "SmallBold",
          small_bold_glyphs)],
        codepoints, FONT_DIR, axes,
        {"Optical Size": OPSZ_DEFAULT, "Weight": 400})
    print(f"  2-axis opsz+wght built; frozen: {stats2['frozen']}")
    woff2b = os.path.join(FONT_DIR,
                          "GeneratedIconsOpszWght-Variable.woff2")
    print(f"  GeneratedIconsOpszWght-Variable.woff2 "
          f"{os.path.getsize(woff2b)}B")

    with open(os.path.join(GEN_DIR, "opsz-report.json"), "w") as f:
        json.dump({"generated_union": reports, "generated_flat": flat_reports,
                   "bold_flat": bold_reports,
                   "codepoints": {n: hex(c)
                                  for n, c in codepoints.items()},
                   "opsz_compat": comp, "opsz_incompatible": incompat,
                   "wght_compat": comp_b, "wght_incompatible": incompat_b,
                   "small_bold_compat": comp_sb,
                   "small_bold_incompatible": incompat_sb,
                   "flat_small_compat": comp_fs,
                   "flat_small_incompatible": incompat_fs,
                   "collapse_threshold_u": COLLAPSE_THRESHOLD_U},
                  f, indent=1)
    return {"codepoints": codepoints, "reports": reports,
            "icons": icons}


# ---------------------------------------------------------------------------
# Lucide sample: 1-axis opsz (unioned) + derivation-gap measurement
# ---------------------------------------------------------------------------

def select_lucide_sample(limit=24):
    """Pick a Lucide sample from the themeability report: all icons
    with collapsible detail at 16px (the fixable cases — only 7 in
    Lucide), the worst gap-only icons (the limitation), the worst
    12px losers (the boundary — the 16px master doesn't fix 12px),
    and full controls. Backfills so the sample reaches `limit`."""
    with open(THEMEABILITY_JSON) as f:
        data = json.load(f)
    reports = data["reports"]
    collapsible, gap_only, worst12, controls = [], [], [], []
    for name, r in sorted(reports.items()):
        o = r.get("axes", {}).get("opsz")
        if not o:
            continue
        c16 = o.get("collapsible_16", 0) or 0
        g16 = o.get("gaps_16", 0) or 0
        l12 = o.get("details_lost_12", 0) or 0
        if c16 > 0:
            collapsible.append((name, c16, o.get("details_lost_16", 0)))
        elif g16 > 0:
            gap_only.append((name, g16))
        if l12 >= 4:
            worst12.append((name, l12))
        if o["verdict"] == "full" and l12 == 0:
            controls.append(name)
    collapsible.sort(key=lambda t: (-t[1], -t[2], t[0]))
    gap_only.sort(key=lambda t: (-t[1], t[0]))
    worst12.sort(key=lambda t: (-t[1], t[0]))
    sample = [n for n, _c, _l in collapsible]
    for n, _g in gap_only:
        if len(sample) >= limit - 6:
            break
        if n not in sample:
            sample.append(n)
    for n, _l in worst12:
        if len(sample) >= limit - 3:
            break
        if n not in sample:
            sample.append(n)
    for n in ("heart", "qr-code", "mic", "ellipsis", "tag"):
        if len(sample) >= limit:
            break
        if n not in sample and n in controls:
            sample.append(n)
    return sample[:limit]


def build_lucide_sample(args):
    names = select_lucide_sample(args.lucide_limit)
    print(f"Lucide opsz sample ({len(names)}): {names}")
    icons = {}
    for n in names:
        p = os.path.join(LUCIDE_DIR, n + ".svg")
        if os.path.exists(p):
            icons[n] = open(p).read()
    codepoints = assign_codepoints(sorted(icons))
    default_glyphs, small_glyphs, reports = {}, {}, {}
    flat_gap_total = 0
    for n, svg in sorted(icons.items()):
        small, default, rep = derive_small_master_union(
            svg, scale=args.collapse_scale,
            stroke_width=2, linejoin="round", linecap="round")
        default_glyphs[n] = default
        small_glyphs[n] = small
        reports[n] = rep
        # Derivation gap: what the flat (2-axis) derivation cannot do.
        _s, _d, flat_rep = derive_small_master_flat(
            svg, scale=args.collapse_scale,
            stroke_width=2, linejoin="round", linecap="round")
        rep["flat_derivation_gap"] = flat_rep["derivation_gap"]
        rep["flat_gap_detail"] = flat_rep["gap_detail"]
        rep["flat_collapsed"] = flat_rep["collapsed"]
        flat_gap_total += flat_rep["derivation_gap"]
        print(f"  {n}: targets {rep['targets']}, collapsed "
              f"{rep['collapsed']}, flat gap {flat_rep['derivation_gap']} "
              f"({', '.join(flat_rep['gap_detail']) or 'none'})")
    comp, incompat = varmod.compat_report(default_glyphs, small_glyphs)
    print(f"  opsz compat (Lucide sample, unioned): {len(comp)}/{len(icons)} "
          f"(incompatible: {incompat})")
    var_path, stats = varmod.build_variable_font(
        "LucideOpszSample",
        [(OPSZ_SMALL, "Small", small_glyphs),
         (OPSZ_DEFAULT, "Regular", default_glyphs),
         (OPSZ_MAX, "Large", default_glyphs)],
        codepoints, FONT_DIR, axis_tag="opsz", axis_name="Optical Size",
        axis_min=OPSZ_SMALL, axis_max=OPSZ_MAX, axis_default=OPSZ_DEFAULT)
    print(f"  Lucide sample opsz font built; frozen: {stats['frozen']}")
    woff2 = os.path.join(FONT_DIR, "LucideOpszSample-Variable.woff2")
    print(f"  LucideOpszSample-Variable.woff2 {os.path.getsize(woff2)}B")
    print(f"  flat derivation gap total: {flat_gap_total} targets")
    with open(os.path.join(GEN_DIR, "opsz-lucide-report.json"), "w") as f:
        json.dump({"sample": names, "reports": reports,
                   "codepoints": {n: hex(c)
                                  for n, c in codepoints.items()},
                   "opsz_compat": comp, "opsz_incompatible": incompat,
                   "flat_gap_total": flat_gap_total,
                   "collapse_threshold_u": COLLAPSE_THRESHOLD_U},
                  f, indent=1)
    return {"codepoints": codepoints, "reports": reports, "icons": icons}


# ---------------------------------------------------------------------------
# Renders
# ---------------------------------------------------------------------------

def _chrome_screenshot(html_path, png_path, width, height):
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--hide-scrollbars",
         "--no-sandbox", "--force-device-scale-factor=1",
         f"--window-size={width},{height}",
         f"--screenshot={png_path}", f"file://{html_path}"],
        check=True, capture_output=True)
    return png_path


def _magnify(src, dst, factor):
    from PIL import Image
    im = Image.open(src)
    im.resize((im.width * factor, im.height * factor),
              Image.NEAREST).save(dst)


def render_proof(gen, sample):
    """Side-by-side 16px renders (opsz 24 = no compensation vs opsz 16
    = compensated) plus an opsz interpolation strip. Screenshotted at
    device scale factor 1, then magnified with PIL nearest-neighbour.
    """
    os.makedirs(RENDER_DIR, exist_ok=True)
    gen_cps = gen["codepoints"]
    sample_cps = sample["codepoints"] if sample else {}

    def char(cp):
        return f"&#x{cp:04x};"

    # Demo icons first (target, barcode), then the generated five,
    # then the Lucide sample icons that vary.
    demo_order = [n for n in ("bullseye", "bullseye-14", "square-target",
                             "bar-stripes")
                  if n in gen_cps]
    demo_order += [n for n in NAMES if n in gen_cps]
    lucide_varying = [n for n, r in (sample["reports"].items()
                                     if sample else [])
                      if r["varies"]]

    rows = []
    for n in demo_order:
        c = char(gen_cps[n])
        rep = gen["reports"][n]
        probe = rep.get("probe_16", {})
        if rep["varies"]:
            note = ", ".join(rep["collapsed_detail"])
        elif probe.get("details_lost", 0) > 0:
            note = (f"{probe['details_lost']} detail(s) die at 16px "
                    f"({probe['gaps_at_risk']} gaps, "
                    f"{probe['holes_at_risk']} holes, "
                    f"{probe['islands_at_risk']} islands) — "
                    f"not collapsible")
        else:
            note = "no detail dies at 16px — opsz has no effect (by design)"
        rows.append(
            f'<div class="row"><div class="name">{n}<span>{note}</span></div>'
            f'<div class="cell"><span class="ic uncomp">{c}</span>'
            f'<label>opsz 24 @16px</label></div>'
            f'<div class="cell"><span class="ic comp">{c}</span>'
            f'<label>opsz 16 @16px</label></div></div>')
    for n in lucide_varying:
        c = char(sample_cps[n])
        rep = sample["reports"][n]
        rows.append(
            f'<div class="row"><div class="name">{n} (Lucide)<span>'
            f"{', '.join(rep['collapsed_detail'])}</span></div>"
            f'<div class="cell"><span class="ic2 uncomp">{c}</span>'
            f'<label>opsz 24 @16px</label></div>'
            f'<div class="cell"><span class="ic2 comp">{c}</span>'
            f'<label>opsz 16 @16px</label></div></div>')

    # Interpolation strip: target at opsz 16..24, rendered at 24px.
    strip = []
    tc = char(gen_cps["bullseye"]) if "bullseye" in gen_cps else ""
    for opsz in (16, 18, 20, 22, 24):
        strip.append(
            f'<div class="cell"><span class="ic big" '
            f'style="font-variation-settings: \'opsz\' {opsz}">{tc}</span>'
            f'<label>opsz {opsz} @24px</label></div>')

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: "OpszGen";
  src: url("../fonts/GeneratedIconsOpsz-Variable.woff2"); }}
@font-face {{ font-family: "OpszLucide";
  src: url("../fonts/LucideOpszSample-Variable.woff2"); }}
body {{ margin: 0; padding: 24px; font-family: sans-serif; background: #fff;
  color: #111; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
p {{ font-size: 13px; color: #555; margin: 0 0 16px; }}
.row {{ display: flex; align-items: center; gap: 24px;
  border-top: 1px solid #eee; padding: 10px 0; }}
.name {{ width: 220px; font-size: 14px; font-weight: 600; }}
.name span {{ display: block; font-weight: 400; font-size: 11px;
  color: #777; margin-top: 2px; }}
.cell {{ text-align: center; width: 110px; }}
.cell label {{ display: block; font-size: 11px; color: #777;
  margin-top: 6px; }}
.ic, .ic2 {{ font-size: 16px; line-height: 1; }}
.ic {{ font-family: "OpszGen"; }} .ic2 {{ font-family: "OpszLucide"; }}
.uncomp {{ font-variation-settings: "opsz" 24; }}
.comp {{ font-variation-settings: "opsz" 16; }}
.big {{ font-size: 24px; }}
.strip {{ display: flex; gap: 24px; margin-top: 8px; }}
h2 {{ font-size: 16px; margin: 28px 0 4px; }}
</style></head><body>
<h1>Optical size: 16px, with and without compensation</h1>
<p>Left: the variable font at opsz 24 rendered at 16px (no compensation —
the problem). Right: the same font at opsz 16 rendered at 16px (the fix).
Screenshotted at device scale factor 1, magnified 8&times;.</p>
{''.join(rows)}
<h2>Interpolation: bullseye, opsz 16 &rarr; 24 (rendered at 24px)</h2>
<div class="strip">{''.join(strip)}</div>
</body></html>"""
    html_path = os.path.join(RENDER_DIR, "opsz-proof.html")
    with open(html_path, "w") as f:
        f.write(html)
    n_rows = len(rows)
    height = 120 + n_rows * 64 + 160
    png = os.path.join(RENDER_DIR, "opsz-proof-1x.png")
    _chrome_screenshot(html_path, png, 720, height)
    mag = os.path.join(RENDER_DIR, "opsz-proof-8x.png")
    _magnify(png, mag, 8)
    print(f"  render: {mag} ({os.path.getsize(mag)}B)")
    return mag


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--lucide-limit", type=int, default=24)
    ap.add_argument("--collapse-scale", type=float, default=0.0)
    ap.add_argument("--skip-lucide", action="store_true")
    args = ap.parse_args()

    gen = build_generated(args)
    sample = None
    if not args.skip_lucide:
        if os.path.exists(THEMEABILITY_JSON):
            sample = build_lucide_sample(args)
        else:
            print("  skipping Lucide sample: dist/themeability.json missing")
    if args.render:
        render_proof(gen, sample)


if __name__ == "__main__":
    main()
