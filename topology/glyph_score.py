"""Score a generated variant against its drawn master (GR1 generate-or-draw).

  iou(svg_text_a, svg_text_b) -> overlap of the filled outlines (intersection over union)

The overlap is measured by scanlines: every row (ROW_U apart) is cut by the
flattened outlines of both drawings, each <path> is filled with its own
fill rule, the paths are united, and the overlap is the total length of
the rows' intersection over the total length of their union. Within a row
the lengths are exact, so the only error is the row sampling (well under
0.001 at ROW_U = 0.02u on the 24u grid).

Boolean path operations (skia-pathops) are not used for the score: on two
nearly identical outlines with coincident edges they can return an
intersection larger than the union without raising, which scored a 0.77
variant as 1.0 and a 1.0 variant as 0.77.
"""
import math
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


ROW_U = 0.02          # scanline spacing in SVG units
CURVE_STEPS = 16      # line pieces per curve when flattening for the score


def _polygons(d):
    """Path data -> closed polygons (flattened)."""
    p = pathops.Path()
    parse_path(d, p.getPen())
    polys, cur, pts = [], (0.0, 0.0), []
    for verb, seg in p.segments:
        if verb == "moveTo":
            if len(pts) >= 3:
                polys.append(pts)
            pts = [seg[0]]; cur = seg[0]
        elif verb == "lineTo":
            pts.append(seg[0]); cur = seg[0]
        elif verb == "curveTo":
            a, b, c = seg
            for i in range(1, CURVE_STEPS + 1):
                t = i / CURVE_STEPS; u = 1 - t
                pts.append((u ** 3 * cur[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t ** 3 * c[0],
                            u ** 3 * cur[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t ** 3 * c[1]))
            cur = c
        elif verb == "qCurveTo":
            qs = [x for x in seg if x is not None]
            for k in range(len(qs) - 1):
                a = qs[k]
                c = qs[k + 1] if k == len(qs) - 2 else ((qs[k][0] + qs[k + 1][0]) / 2, (qs[k][1] + qs[k + 1][1]) / 2)
                for i in range(1, CURVE_STEPS + 1):
                    t = i / CURVE_STEPS; u = 1 - t
                    pts.append((u * u * cur[0] + 2 * u * t * a[0] + t * t * c[0], u * u * cur[1] + 2 * u * t * a[1] + t * t * c[1]))
                cur = c
        elif verb in ("closePath", "endPath"):
            if len(pts) >= 3:
                polys.append(pts)
            pts = []
    if len(pts) >= 3:
        polys.append(pts)
    return polys


def _shape(svg_text):
    """SVG text -> [(evenodd, polygons)] per <path>, in paint order."""
    out = []
    for m in re.finditer(r"<path\b([^>]*)>", svg_text):
        attrs = m.group(1)
        d = re.search(r'\sd="([^"]+)"', attrs)
        if d:
            out.append((bool(re.search(r'fill-rule="evenodd"|fillRule="evenodd"', attrs)), _polygons(d.group(1))))
    return out


def _row_spans(shape, y):
    """Filled x-intervals of a shape on the row at height y (union of its paths)."""
    spans = []
    for evenodd, polys in shape:
        xs = []
        for poly in polys:
            n = len(poly)
            for i in range(n):
                x0, y0 = poly[i]; x1, y1 = poly[(i + 1) % n]
                if (y0 <= y) != (y1 <= y):
                    xs.append((x0 + (y - y0) * (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1))
        xs.sort()
        w = 0
        for i, (x, dirn) in enumerate(xs):
            was = (w % 2 != 0) if evenodd else (w != 0)
            w += dirn
            now = (w % 2 != 0) if evenodd else (w != 0)
            if not was and now:
                start = x
            elif was and not now:
                spans.append((start, x))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _overlap(a, b):
    i = j = 0
    inter = 0.0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if hi > lo:
            inter += hi - lo
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return inter


def iou(a_svg, b_svg):
    A, B = _shape(a_svg), _shape(b_svg)
    ys = [y for poly_set in (A, B) for _r, polys in poly_set for poly in polys for _x, y in poly]
    if not ys:
        return 1.0
    y0, y1 = min(ys), max(ys)
    inter = union = 0.0
    y = y0 + ROW_U / 2
    while y < y1:
        sa, sb = _row_spans(A, y), _row_spans(B, y)
        i = _overlap(sa, sb)
        inter += i
        union += sum(s[1] - s[0] for s in sa) + sum(s[1] - s[0] for s in sb) - i
        y += ROW_U
    if union <= 0:
        return 1.0
    return min(1.0, inter / union)


# ------------------------------------------------------------ feature structure
def features(svg_text, stroke=2.0):
    """Features by containment: bodies (even depth), holes (odd depth) and dots
    (small compact bodies without holes). Each: kind, depth, area, centroid, bbox."""
    p = path_of(svg_text)
    polys = []
    for c in _flatten(p).contours:
        pts = [q for verb, seg in c.segments for q in seg if q is not None]
        if len(pts) >= 3:
            polys.append(pts)
    out = []
    for i, poly in enumerate(polys):
        depth = sum(1 for j, other in enumerate(polys) if j != i and _inside(poly[0], other))
        a = cx = cy = 0.0
        for k in range(len(poly)):
            x0, y0 = poly[k]; x1, y1 = poly[(k + 1) % len(poly)]
            cr = x0 * y1 - x1 * y0
            a += cr; cx += (x0 + x1) * cr; cy += (y0 + y1) * cr
        if abs(a) < 1e-9:
            continue
        cx /= 3 * a; cy /= 3 * a
        xs = [q[0] for q in poly]; ys = [q[1] for q in poly]
        bb = (min(xs), min(ys), max(xs), max(ys))
        kind = "hole" if depth % 2 else "body"
        has_inner = any(j != i and _inside(polys[j][0], poly) for j in range(len(polys)))
        ext = max(bb[2] - bb[0], bb[3] - bb[1]); wid = min(bb[2] - bb[0], bb[3] - bb[1])
        if kind == "body" and not has_inner and ext <= 2.2 * stroke and wid >= 0.7 * ext:
            kind = "dot"
        out.append({"kind": kind, "depth": depth, "area": abs(a) / 2, "c": (cx, cy), "bb": bb})
    return out


def _contains(bb, pt, pad=0.25):
    return bb[0] - pad <= pt[0] <= bb[2] + pad and bb[1] - pad <= pt[1] <= bb[3] + pad


def compare_features(master_svg, generated_svg, stroke=2.0, min_area=0.3):
    """Match the feature structure of a generated variant against its drawn
    master, among features of the same kind and nesting depth. Returns {"missing", "extra", "merged", "split"}: lists of
    (kind, centroid) — a hole that closes is "missing", two holes that join are
    "merged". Features smaller than `min_area` u² are ignored."""
    fm = [f for f in features(master_svg, stroke) if f["area"] >= min_area]
    fg = [f for f in features(generated_svg, stroke) if f["area"] >= min_area]
    res = {"missing": [], "extra": [], "merged": [], "split": []}
    groups = sorted({(f["kind"], f["depth"]) for f in fm + fg})
    pt = lambda f: [round(f["c"][0], 2), round(f["c"][1], 2)]
    for kind, depth in groups:
        m = [f for f in fm if f["kind"] == kind and f["depth"] == depth]
        g = [f for f in fg if f["kind"] == kind and f["depth"] == depth]
        # one-to-one by nearest centroid first
        pairs = sorted(((math.dist(a["c"], b["c"]), i, j) for i, a in enumerate(m) for j, b in enumerate(g)))
        mi, gj = set(), set()
        for dist, i, j in pairs:
            if dist <= 2.5 and i not in mi and j not in gj:
                mi.add(i); gj.add(j)
        # leftovers: inside a matched partner -> merged / split, else missing / extra
        for i, a in enumerate(m):
            if i in mi:
                continue
            res["merged" if any(_contains(g[j]["bb"], a["c"], 0.0) for j in gj) else "missing"].append((kind, pt(a)))
        for j, b in enumerate(g):
            if j in gj:
                continue
            res["split" if any(_contains(m[i]["bb"], b["c"], 0.0) for i in mi) else "extra"].append((kind, pt(b)))
    return res


def structure_matches(cmp):
    return not any(cmp[k] for k in ("missing", "extra", "merged", "split"))
