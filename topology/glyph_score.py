"""Score a generated variant against its drawn master (GR1 generate-or-draw).

  iou(svg_text_a, svg_text_b) -> overlap of the filled outlines (intersection over union)

Uses skia-pathops booleans on the SVG path data; areas use even-odd nesting
so contour direction and unsimplifiable input do not distort the score.
"""
import re

import pathops
from fontTools.svgLib.path import parse_path

GENERATE_THRESHOLD = 0.97


def path_of(svg_text):
    p = pathops.Path()
    pen = p.getPen()
    for m in re.finditer(r'<path[^>]*\sd="([^"]+)"', svg_text):
        parse_path(m.group(1), pen)
    if not p.verbs:
        for m in re.finditer(r'\sd="([^"]+)"', svg_text):
            parse_path(m.group(1), pen)
    p.fillType = pathops.FillType.EVEN_ODD if "evenodd" in svg_text else pathops.FillType.WINDING
    return _simplify(p)


def _simplify(p):
    q = pathops.Path()
    q.addPath(p)
    q.convertConicsToQuads()
    q.fillType = p.fillType
    for cand in (q, _flatten(q)):
        try:
            return pathops.simplify(cand, fix_winding=True)
        except pathops.PathOpsError:
            continue
    return q


def _flatten(p, n=8):
    q = pathops.Path()
    cur = (0, 0)
    for verb, pts in p.segments:
        if verb == "moveTo":
            q.moveTo(*pts[0]); cur = pts[0]
        elif verb == "lineTo":
            q.lineTo(*pts[0]); cur = pts[0]
        elif verb == "curveTo":
            a, b, c = pts
            for i in range(1, n + 1):
                t = i / n; u = 1 - t
                q.lineTo(u ** 3 * cur[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t ** 3 * c[0],
                         u ** 3 * cur[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t ** 3 * c[1])
            cur = c
        elif verb == "qCurveTo":
            pts = [x for x in pts if x is not None]
            for k in range(len(pts) - 1):
                a = pts[k]
                c = pts[k + 1] if k == len(pts) - 2 else ((pts[k][0] + pts[k + 1][0]) / 2, (pts[k][1] + pts[k + 1][1]) / 2)
                for i in range(1, n + 1):
                    t = i / n; u = 1 - t
                    q.lineTo(u * u * cur[0] + 2 * u * t * a[0] + t * t * c[0], u * u * cur[1] + 2 * u * t * a[1] + t * t * c[1])
                cur = c
        elif verb == "closePath":
            q.close()
    q.fillType = p.fillType
    return q


def _inside(pt, poly):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        a, b = poly[i], poly[j]
        if (a[1] > pt[1]) != (b[1] > pt[1]) and pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1] + 1e-12) + a[0]:
            c = not c
        j = i
    return c


def area(p):
    if not p.verbs:
        return 0.0
    polys = []
    for c in _flatten(p).contours:
        pts = [q for verb, seg in c.segments for q in seg if q is not None]
        if len(pts) >= 3:
            polys.append(pts)
    total = 0.0
    for i, poly in enumerate(polys):
        a = 0.0
        for k in range(len(poly)):
            x0, y0 = poly[k]; x1, y1 = poly[(k + 1) % len(poly)]
            a += x0 * y1 - x1 * y0
        depth = sum(1 for j, other in enumerate(polys) if j != i and _inside(poly[0], other))
        total += abs(a / 2) * (1 if depth % 2 == 0 else -1)
    return max(total, 0.0)


def _op(a, b, kind):
    for x, y in ((a, b), (_flatten(a), _flatten(b))):
        try:
            return pathops.op(x, y, kind)
        except pathops.PathOpsError:
            continue
    raise pathops.PathOpsError("boolean operation failed")


def iou(a_svg, b_svg):
    a, b = path_of(a_svg), path_of(b_svg)
    u = area(_op(a, b, pathops.PathOp.UNION))
    if u <= 0:
        return 1.0
    return min(1.0, area(_op(a, b, pathops.PathOp.INTERSECTION)) / u)
