#!/usr/bin/env python3
"""SVG -> filled-outline conversion for the Lucide font compiler.

Routes each shape by classification:
  - stroke shapes: picosvg expands the stroke to a filled outline.
    weight = stroke width, radius = join/cap style (params at expansion time).
  - fill shapes: picosvg normalizes (shapes->paths, evenodd->nonzero winding).
    weight = contour offset via pathops (stroke+union / stroke+difference).
    radius on paths is partial: outward offset rounds convex corners only.

Internal representation: pathops.Path (filled outlines, SVG 24x24 coords,
y-down). Callers convert to font outlines from there.
"""
import contextlib
import re
import xml.etree.ElementTree as ET

import pathops
from fontTools.svgLib.path import parse_path
from picosvg.svg import SVG

DRAWABLES = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}
SVG_NS = "http://www.w3.org/2000/svg"


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _parse_style(style):
    out = {}
    if not style:
        return out
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _effective(el, root_attrs, prop, default):
    if el.get(prop) is not None:
        return el.get(prop)
    s = _parse_style(el.get("style"))
    if prop in s:
        return s[prop]
    if root_attrs.get(prop) is not None:
        return root_attrs[prop]
    rs = _parse_style(root_attrs.get("style"))
    if prop in rs:
        return rs[prop]
    return default


# Containers whose children are never painted where they appear. A Figma
# export wraps the icon in <g clip-path> and puts a full-viewBox <rect> in
# <defs><clipPath>; that rect is a clip region, not ink.
NON_RENDERED = {"defs", "clipPath", "mask", "symbol", "pattern", "marker"}


def rendered_elements(root):
    """Yield root and its descendants, skipping non-rendered containers."""
    stack = [root]
    while stack:
        el = stack.pop()
        if _local(el.tag) in NON_RENDERED:
            continue
        yield el
        stack.extend(reversed(list(el)))


def clip_references(svg_text):
    """Count elements that reference a clip-path or mask (ignored on convert)."""
    root = ET.fromstring(svg_text)
    return sum(1 for el in root.iter()
               if el.get("clip-path") or el.get("mask"))


def classify_shapes(svg_text):
    """Return list of (element_xml, kind) in document order.

    kind: 'stroke' | 'fill' | 'both' | 'none'. 'both' = filled shape that
    also has a stroke (e.g. Lucide's filled dots): the stroke expands and
    unions with the fill.
    """
    root = ET.fromstring(svg_text)
    root_attrs = dict(root.attrib)
    out = []
    for el in rendered_elements(root):
        if _local(el.tag) not in DRAWABLES:
            continue
        fill = _effective(el, root_attrs, "fill", "black")
        stroke = _effective(el, root_attrs, "stroke", "none")
        has_fill = fill.strip().lower() != "none"
        has_stroke = stroke.strip().lower() != "none"
        if has_fill and has_stroke:
            kind = "both"
        elif has_fill:
            kind = "fill"
        elif has_stroke:
            kind = "stroke"
        else:
            kind = "none"
        out.append((ET.tostring(el, encoding="unicode"), kind))
    return out


def _wrap_svg(root_attrs, elements_xml):
    attrs = " ".join(
        f'{k}="{v}"' for k, v in root_attrs.items() if k not in ("class",)
    )
    inner = "\n".join(elements_xml)
    return f'<svg xmlns="{SVG_NS}" {attrs}>\n{inner}\n</svg>'


def _root_attrs(svg_text):
    root = ET.fromstring(svg_text)
    return dict(root.attrib)


# skia's stroker emits quadratic pieces at a fixed precision in user units,
# so a small stroked circle (r 2-4u on the 24u grid) came out as 4 quads,
# 3.1% out of round (0.13u at r 4: the Lucide camera lens). Stroking at
# STROKE_PRECISION_SCALE times the size and scaling the result back keeps
# it within 0.2%. Measured on Lucide's 711 circles: 529 more than 1% out of
# round at 1x, 194 at 4x, 19 at 8x, 11 at 16x; segments +16% at 8x, +21%
# at 16x. 1 = skia's own precision.
STROKE_PRECISION_SCALE = 8


@contextlib.contextmanager
def _precise_strokes(scale=STROKE_PRECISION_SCALE):
    """picosvg strokes through svg_pathops.stroke; run it at `scale` x size."""
    import picosvg.svg_pathops as SP
    original = SP.stroke
    if scale == 1:
        yield
        return

    def stroke(svg_cmds, svg_linecap, svg_linejoin, stroke_width, stroke_miterlimit, tolerance,
               dash_array=(), dash_offset=0.0):
        up = SP.skia_path(svg_cmds, fill_rule="nonzero").transform(scale, 0, 0, scale, 0, 0)
        big = original(SP.svg_commands(up), svg_linecap, svg_linejoin, stroke_width * scale, stroke_miterlimit,
                       tolerance * scale, [d * scale for d in dash_array], dash_offset * scale)
        down = SP.skia_path(list(big), fill_rule="nonzero").transform(1 / scale, 0, 0, 1 / scale, 0, 0)
        return SP.svg_commands(down)
    SP.stroke = stroke
    try:
        yield
    finally:
        SP.stroke = original


def _picosvg_paths(svg_text):
    """Run picosvg normalization; return list of (d, fill, opacity)."""
    with _precise_strokes():
        pico = SVG.fromstring(svg_text).topicosvg()
    out = []
    for shape in pico.shapes():
        out.append((shape.d, str(shape.fill), float(shape.opacity)))
    return out


def d_to_pathops(d):
    """Parse an SVG path string into a pathops.Path (quads, no conics)."""
    path = pathops.Path()
    pen = pathops.PathPen(path)
    parse_path(d, pen)
    # PathPen stores quadratics as CONIC verbs; pathops boolean ops need QUAD.
    path.convertConicsToQuads()
    return path


def _d_to_pathops(d):
    return d_to_pathops(d)


def path_to_pen_ops(path):
    """Serialize a pathops.Path to a picklable list of pen ops.

    Exact round-trip (unlike SVG d, which loses float precision and must
    re-expand implicit on-curve points). Used for the multiprocessing
    boundary in compile.py.
    """
    from fontTools.pens.recordingPen import RecordingPen

    pen = RecordingPen()
    path.draw(pen)
    return [(op, args) for op, args in pen.value]


def pen_ops_to_path(ops):
    """Rebuild a pathops.Path from pen ops (see path_to_pen_ops)."""
    path = pathops.Path()
    pen = pathops.PathPen(path)
    for op, args in ops:
        getattr(pen, op)(*args)
    # PathPen stores quadratics as CONIC verbs; boolean ops need QUAD.
    path.convertConicsToQuads()
    return path


def _contour_points_to_d(pts):
    """Expand one point-pen contour [(pt, type), ...] to an SVG d fragment.

    Handles contours that start with off-curve points (no moveTo — the
    start is the implied on-curve point) and inserts implied on-curve
    midpoints between consecutive off-curve points.
    """
    if not pts:
        return ""
    oncurve = ("move", "line", "curve", "qcurve")
    first_on = next((i for i, (_, t) in enumerate(pts) if t in oncurve), None)
    if first_on is None:
        # All off-curve: implied start is the midpoint of last/first.
        (x1, y1), _ = pts[-1]
        (x2, y2), _ = pts[0]
        start = ((x1 + x2) / 2, (y1 + y2) / 2)
        rest = pts
    else:
        start = pts[first_on][0]
        rest = pts[first_on + 1:] + pts[:first_on]
    parts = [f"M{start[0]:g},{start[1]:g}"]
    j = 0
    while j < len(rest):
        pt, typ = rest[j]
        if typ == "line":
            parts.append(f"L{pt[0]:g},{pt[1]:g}")
            j += 1
        elif typ is None:
            offs = []
            while j < len(rest) and rest[j][1] is None:
                offs.append(rest[j][0])
                j += 1
            if j < len(rest):
                end, etyp = rest[j]
                j += 1
            else:
                end, etyp = start, "qcurve"
            if etyp == "curve" and len(offs) == 2:
                (c1x, c1y), (c2x, c2y) = offs
                parts.append(
                    f"C{c1x:g},{c1y:g} {c2x:g},{c2y:g} "
                    f"{end[0]:g},{end[1]:g}")
            else:
                for k, (ox, oy) in enumerate(offs):
                    if k < len(offs) - 1:
                        nx, ny = offs[k + 1]
                        parts.append(
                            f"Q{ox:g},{oy:g} "
                            f"{(ox + nx) / 2:g},{(oy + ny) / 2:g}")
                    else:
                        parts.append(f"Q{ox:g},{oy:g} {end[0]:g},{end[1]:g}")
        else:  # on-curve point with no preceding off-curves: degenerate
            parts.append(f"L{pt[0]:g},{pt[1]:g}")
            j += 1
    parts.append("Z")
    return " ".join(parts)


def pathops_to_d(path):
    """Serialize a pathops.Path back to an SVG path string.

    Route: Path.draw -> RecordingPen -> SegmentToPointPen -> point lists
    -> expand (inserting implied on-curve midpoints between consecutive
    off-curve points) -> SVG d. This handles pathops' quirks: grouped
    qCurveTo calls with a trailing None sentinel, contours that start
    with off-curve points and no moveTo, and implicit on-curve points.
    Float precision is ~6 significant digits — fine for inspection SVGs;
    the exact pipeline round-trip uses path_to_pen_ops instead.
    """
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.pointPen import SegmentToPointPen

    class _CollectPointPen:
        def __init__(self):
            self.contours = []
            self._cur = None

        def beginPath(self, identifier=None, **kwargs):
            self._cur = []

        def endPath(self):
            self.contours.append(self._cur)
            self._cur = None

        def addPoint(self, pt, segmentType=None, smooth=False, name=None,
                     **kwargs):
            self._cur.append((pt, segmentType))

        def addComponent(self, glyphName, transformation, identifier=None,
                         **kwargs):
            raise ValueError("components not expected in icon outlines")

    rpen = RecordingPen()
    path.draw(rpen)
    collect = _CollectPointPen()
    spen = SegmentToPointPen(collect)
    for op, args in rpen.value:
        getattr(spen, op)(*args)
    return " ".join(_contour_points_to_d(c) for c in collect.contours)


def _pathops_to_d(path):
    return pathops_to_d(path)


def offset_path(path, delta, join=pathops.LineJoin.ROUND_JOIN):
    """Offset a filled pathops outline by delta SVG units.

    Positive delta = outward (bolder): union(fill, stroke(fill, 2*delta)).
    Negative delta = inward (lighter): difference(fill, stroke(fill, 2*|delta|)).
    Returns a new pathops.Path, or None if the result is empty (feature collapsed).
    """
    if delta == 0:
        return path
    # Path.stroke() mutates in place, so stroke a copy to get the band.
    band = pathops.Path()
    band.addPath(path)
    band.stroke(abs(delta) * 2, pathops.LineCap.ROUND_CAP, join, 4.0)
    # Stroke generates CONIC verbs for round joins/caps; ops need QUAD.
    band.convertConicsToQuads()
    if delta > 0:
        result = pathops.op(path, band, pathops.PathOp.UNION)
    else:
        result = pathops.op(path, band, pathops.PathOp.DIFFERENCE)
    if result is None or result.bounds is None:
        return None
    result = pathops.simplify(result, fix_winding=True)
    if result.bounds is None:
        return None
    return result


def convert_svg(svg_text, stroke_width=None, linejoin=None, linecap=None,
                fill_offset=0.0):
    """Convert one icon SVG to a list of filled pathops outlines.

    stroke_width/linejoin/linecap: override stroke params (weight/radius axes)
    for stroke shapes. fill_offset: contour offset in SVG units for fill
    shapes (weight axis for path-based icons).

    Returns dict with:
      paths: list of pathops.Path (all filled outlines, y-down 24x24 coords)
      kinds: list of per-shape kinds in order ('stroke'/'fill'/'both')
      fills: list of (fill, opacity) per path
      warnings: list of strings (e.g. collapsed features)
    """
    warnings = []
    shapes = classify_shapes(svg_text)
    if clip_references(svg_text):
        warnings.append("clip-path/mask references ignored; clip and mask "
                        "geometry is never treated as ink")
    root_attrs = _root_attrs(svg_text)
    # Apply stroke param overrides at the root so inheritance carries them.
    if stroke_width is not None:
        root_attrs["stroke-width"] = str(stroke_width)
    if linejoin is not None:
        root_attrs["stroke-linejoin"] = linejoin
    if linecap is not None:
        root_attrs["stroke-linecap"] = linecap

    paths, kinds, fills = [], [], []
    # Route 1: stroke + both shapes -> stroke expansion via picosvg.
    stroke_els = [xml for xml, k in shapes if k in ("stroke", "both")]
    if stroke_els:
        sub = _wrap_svg(root_attrs, stroke_els)
        for d, fill, opacity in _picosvg_paths(sub):
            paths.append(_d_to_pathops(d))
            kinds.append("stroke")
            fills.append((fill, opacity))
    # Route 2: fill shapes -> normalize, then optional offset.
    fill_els = [xml for xml, k in shapes if k == "fill"]
    if fill_els:
        sub = _wrap_svg(root_attrs, fill_els)
        for d, fill, opacity in _picosvg_paths(sub):
            p = _d_to_pathops(d)
            if fill_offset:
                p2 = offset_path(p, fill_offset)
                if p2 is None:
                    warnings.append(
                        f"fill offset {fill_offset} collapsed a shape; kept original"
                    )
                else:
                    p = p2
            paths.append(p)
            kinds.append("fill")
            fills.append((fill, opacity))
    # 'both' shapes: picosvg expanded the stroke; the fill is the same shape
    # filled. The stroke expansion already covers the filled area (the stroke
    # band is a superset of the fill for these small dots), so no extra union
    # is needed. (Verified visually on tag.svg in the demo.)
    return {"paths": paths, "kinds": kinds, "fills": fills, "warnings": warnings}


def paths_to_svg(paths, fills=None, width=24, height=24):
    """Serialize converted paths back to an SVG (inspection / debugging)."""
    els = []
    for i, p in enumerate(paths):
        fill = "#000"
        if fills and i < len(fills):
            f, _op = fills[i]
            fill = "#000" if f == "currentColor" else f
        els.append(f'<path d="{_pathops_to_d(p)}" fill="{fill}" />')
    inner = "\n".join(els)
    return (
        f'<svg xmlns="{SVG_NS}" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">\n{inner}\n</svg>'
    )
