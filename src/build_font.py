#!/usr/bin/env python3
"""pathops outlines -> TTF/WOFF2 icon fonts (fontTools FontBuilder).

Metrics follow Lucide's own font convention: unitsPerEm 1000, ascent 1000,
descent 0, advance width 1000 for every glyph. The 24x24 SVG grid maps to
the full 0..1000 em box (scale 1000/24, y flipped).
"""
import pathops
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

UPM = 1000
GRID = 24
SCALE = UPM / GRID
ADVANCE = UPM
PUA_START = 0xE000


def drop_tiny_contours(path, min_area=0.1):
    """Drop contours smaller than min_area (SVG units^2) — boolean-op slivers.

    Smallest legit Lucide feature is a r=0.5 dot (~0.79 units^2); the
    threshold 0.1 is far below any real feature. Returns (path, dropped_count).
    """
    kept = pathops.Path()
    dropped = 0
    for contour in path.contours:
        if abs(contour.area) >= min_area:
            kept.addPath(contour)
        else:
            dropped += 1
    return kept, dropped


def union_paths(paths):
    """Union a list of pathops paths into one (merges overlaps, e.g. tag dot)."""
    if not paths:
        return None, 0
    result = paths[0]
    for p in paths[1:]:
        result = pathops.op(result, p, pathops.PathOp.UNION)
        if result is None:
            return None, 0
    result = pathops.simplify(result, fix_winding=True)
    result, dropped = drop_tiny_contours(result)
    return result, dropped


def contour_signed_areas(glyph):
    """Signed area per contour of a TTGlyph (font coords, y-up).

    Sign convention is empirical, not assumed: on glyphs produced by
    paths_to_glyph from UNIONED paths (pathops fix_winding + the y-flip
    in paths_to_glyph), outer contours have POSITIVE area and holes
    NEGATIVE — validated against geometric nesting depth on every
    contour of the generated icons (generated/build_proof.py). On
    union=False masters the winding is per-shape (Skia output) and the
    sign carries no outer/hole meaning — do not use it there.
    """
    from fontTools.pens.basePen import BasePen

    coords = glyph.coordinates
    ends = list(glyph.endPtsOfContours)
    areas = []
    start = 0
    for end in ends:
        pts = [coords[i] for i in range(start, end + 1)]
        a = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            a += (x2 - x1) * (y2 + y1)
        areas.append(a / 2.0)
        start = end + 1
    return areas


def contour_depths(glyph):
    """Nesting depth of each contour of a TTGlyph (0=outer, 1=hole, 2=island, ...).

    Computed GEOMETRICALLY: a contour's depth is the number of other
    contours that fully contain it (all its on-curve points inside).
    Use this instead of winding/area sign wherever the glyph's winding
    is not normalized — on union=False masters the sign carries no
    outer/hole meaning. On unioned glyphs the two methods agree
    (validated on the generated icons); the depth cross-check in the
    FILL build guards against sign errors.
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


def contour_bboxes(glyph):
    """(min_x, min_y, max_x, max_y) per contour of a TTGlyph (font coords)."""
    coords = list(glyph.coordinates)
    ends = list(glyph.endPtsOfContours)
    boxes = []
    start = 0
    for end in ends:
        xs = [coords[i][0] for i in range(start, end + 1)]
        ys = [coords[i][1] for i in range(start, end + 1)]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
        start = end + 1
    return boxes


def materialize_implied_oncurves(glyph):
    """Return a new TTGlyph with all implied on-curve points explicit.

    In TTF, two consecutive off-curve points imply an on-curve point at
    their midpoint. Skia's union/simplify emits the shared point of two
    quads sometimes explicitly and sometimes implicitly, depending on
    tiny geometric differences — so masters built at different stroke
    widths get different on/off-curve flag patterns for the same geometry
    and fail varLib's point-compatibility check. Materializing every
    implied midpoint makes the representation canonical: identical
    geometry gets identical flags. Rendering is unchanged (the implied
    point IS the midpoint by definition).
    """
    pen = TTGlyphPen(None)
    coords = glyph.coordinates
    ends = list(glyph.endPtsOfContours)
    flags = list(glyph.flags)
    start = 0
    for end in ends:
        pts = [(coords[i], flags[i]) for i in range(start, end + 1)]
        # Insert a midpoint after each off-curve point whose successor
        # (wrapping around) is also off-curve.
        mat = []
        n = len(pts)
        for i, (pt, fl) in enumerate(pts):
            mat.append((pt, fl))
            if fl == 0 and pts[(i + 1) % n][1] == 0:
                nx, ny = pts[(i + 1) % n][0]
                mat.append((((pt[0] + nx) / 2, (pt[1] + ny) / 2), 1))
        # Rotate to start at an on-curve point.
        first_on = next((i for i, (_, fl) in enumerate(mat) if fl == 1), None)
        if first_on is None:
            (x1, y1), _ = mat[-1]
            (x2, y2), _ = mat[0]
            start_pt = ((x1 + x2) / 2, (y1 + y2) / 2)
            ordered = mat
            pen.moveTo(start_pt)
        else:
            ordered = mat[first_on:] + mat[:first_on]
            pen.moveTo(ordered[0][0])
        i = 1
        while i < len(ordered):
            pt, fl = ordered[i]
            if fl == 1:
                pen.lineTo(pt)
                i += 1
            else:
                # After materialization off-curves are isolated; the next
                # point (or the start point, wrapping) is the quad's end.
                if i + 1 < len(ordered):
                    end_pt = ordered[i + 1][0]
                    i += 2
                else:
                    end_pt = ordered[0][0]
                    i += 1
                pen.qCurveTo(pt, end_pt)
        pen.closePath()
        start = end + 1
    return pen.glyph()


def paths_to_glyph(paths, glyph_set=None, canonicalize=False):
    """Draw pathops outlines (SVG 24x24, y-down) into a TTGlyphPen glyph.

    canonicalize: materialize implied on-curve points (see above) so
    masters built at different parameters get identical flag patterns.
    Required for variable-font masters; harmless for static fonts.
    """
    pen = TTGlyphPen(glyph_set)
    cu2qu = Cu2QuPen(pen, max_err=1.0)
    transform = TransformPen(cu2qu, (SCALE, 0, 0, -SCALE, 0, UPM))
    for p in paths:
        p.draw(transform)
    glyph = pen.glyph()
    if canonicalize:
        glyph = materialize_implied_oncurves(glyph)
    return glyph


def build_font_from_glyphs(family_name, glyphs_in, codepoints, out_path,
                           style_name="Regular"):
    """Build a TTF from {glyph_name: TTGlyph} + {glyph_name: codepoint}.

    Returns (font, report) where report has per-glyph contour counts and
    winding info. Used directly by the variable-font builder (which needs
    to substitute default-master glyphs for incompatible ones).
    """
    names = sorted(glyphs_in.keys())
    glyph_order = [".notdef"] + names
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({codepoints[n]: n for n in names})
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    report = {}
    for n in names:
        g = glyphs_in[n]
        glyphs[n] = g
        areas = contour_signed_areas(g)
        report[n] = {
            "contours": g.numberOfContours,
            "points": len(g.coordinates),
            "areas": [round(a, 1) for a in areas],
        }
    fb.setupGlyf(glyphs)
    metrics = {".notdef": (ADVANCE, 0)}
    for n in names:
        metrics[n] = (ADVANCE, 0)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=UPM, descent=0)
    fb.setupNameTable({
        "familyName": family_name,
        "styleName": style_name,
        "uniqueFontIdentifier": f"{family_name}-{style_name}",
        "fullName": f"{family_name} {style_name}",
        "psName": f"{family_name.replace(' ', '')}-{style_name}",
        "version": "Version 1.000",
    })
    fb.setupOS2(sTypoAscender=UPM, sTypoDescender=0, usWinAscent=UPM,
                usWinDescent=0, sxHeight=500, sCapHeight=700)
    fb.setupPost()
    fb.setupMaxp()
    font = fb.font
    font.save(out_path)
    return font, report


def build_font(family_name, glyph_paths, codepoints, out_path,
               style_name="Regular"):
    """Build a TTF from {glyph_name: [pathops paths]} + {glyph_name: codepoint}.

    glyph_paths values are lists of pathops.Path (already unioned per glyph
    by the caller if desired). Returns (font, report).
    """
    glyphs = {n: paths_to_glyph(paths) for n, paths in glyph_paths.items()}
    return build_font_from_glyphs(family_name, glyphs, codepoints, out_path,
                                  style_name)


def assign_codepoints(names):
    """Stable PUA codepoints in sorted-name order."""
    return {n: PUA_START + i for i, n in enumerate(sorted(names))}


def save_woff2(ttf_path, woff2_path):
    from fontTools.ttLib import TTFont
    font = TTFont(ttf_path)
    font.flavor = "woff2"
    font.save(woff2_path)
