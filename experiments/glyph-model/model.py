"""Glyph model experiment: base topology -> composable transforms -> deltas.

Compares the model (one base master per glyph, every variant derived by a
chain of transforms, a delta only where the chain misses) with the current
pipeline (every shipped variant stored as an exact master; modifiers on
the rendered SVG). Geometry uses skia-pathops booleans, so every transform
is a pure function Path -> Path and transforms compose in any order.

  python3 experiments/glyph-model/model.py --assets <dir> --names a,b --slash x,y --badge p,q --out report.json

Assets are SVGs named <name>_<Outline|Filled>_24_WGHT<w>_light.svg.
"""
import argparse, gzip, json, math, os, random, sys, time
import pathops
from fontTools.svgLib.path import parse_path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "topology"))
import exact_path  # noqa: E402

STROKE = {300: 1.5, 400: 1.75, 500: 2.0, 600: 2.25, 700: 2.5}


# ---------------------------------------------------------------- geometry
def from_svg(file):
    import re
    text = open(file).read()
    p = pathops.Path()
    pen = p.getPen()
    for m in re.finditer(r'<path[^>]*\sd="([^"]+)"', text):
        parse_path(m.group(1), pen)
    p.fillType = pathops.FillType.EVEN_ODD if 'evenodd' in text else pathops.FillType.WINDING
    return simplify(p)


def simplify(p):
    q = pathops.Path()
    q.addPath(p)
    q.convertConicsToQuads()
    q.fillType = p.fillType
    try:
        return pathops.simplify(q, fix_winding=True)
    except pathops.PathOpsError:
        try:
            return pathops.simplify(flatten(q), fix_winding=True)
        except pathops.PathOpsError:
            return q


_raw_op = pathops.op


def _jitter(p, e):
    return p.transform(1, 0, 0, 1, e, e * 0.7)


def safe_op(a, b, kind, *args, **kw):
    """pathops.op, retried with a sub-pixel nudge of b when Skia gives up."""
    for e in (0.0, 1e-4, -2e-4, 5e-4):
        try:
            return _raw_op(a, _jitter(b, e) if e else b, kind)
        except pathops.PathOpsError:
            continue
    try:
        return _raw_op(flatten(a), flatten(b), kind)
    except pathops.PathOpsError:
        raise pathops.PathOpsError("operation did not succeed after retries")


def flatten(p, n=8):
    """Curves to short lines: Skia's boolean ops succeed on line-only paths."""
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
                q.lineTo(u**3 * cur[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t**3 * c[0],
                         u**3 * cur[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t**3 * c[1])
            cur = c
        elif verb == "qCurveTo":
            pts = list(pts)
            for k in range(len(pts) - 1):
                a = pts[k]; c = pts[k + 1] if k == len(pts) - 2 else ((pts[k][0] + pts[k + 1][0]) / 2, (pts[k][1] + pts[k + 1][1]) / 2)
                for i in range(1, n + 1):
                    t = i / n; u = 1 - t
                    q.lineTo(u * u * cur[0] + 2 * u * t * a[0] + t * t * c[0], u * u * cur[1] + 2 * u * t * a[1] + t * t * c[1])
                cur = c
        elif verb == "closePath":
            q.close()
    q.fillType = p.fillType
    return q


pathops.op = safe_op


def area(p):
    return abs(p.area) if p.verbs else 0.0


def iou(a, b):
    i = area(pathops.op(a, b, pathops.PathOp.INTERSECTION))
    u = area(pathops.op(a, b, pathops.PathOp.UNION))
    return i / u if u > 0 else 1.0


def stroked(p, width, join=pathops.LineJoin.MITER_JOIN, cap=pathops.LineCap.BUTT_CAP):
    q = pathops.Path()
    q.addPath(p)
    q.stroke(width, cap, join, 4)
    return simplify(q)


def offset(p, d):
    """Grow (d > 0) or shrink (d < 0) the ink by |d| u: a true offset."""
    if abs(d) < 1e-6:
        return p
    band = stroked(p, 2 * abs(d))
    return pathops.op(p, band, pathops.PathOp.UNION if d > 0 else pathops.PathOp.DIFFERENCE)


def contours(p):
    out = []
    for c in simplify(p).contours:
        pts = []
        for verb, seg in c.segments:
            pts.extend(q for q in seg if q is not None)
        out.append((c, pts))
    return out


def inside(pt, poly):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        a, b = poly[i], poly[j]
        if (a[1] > pt[1]) != (b[1] > pt[1]) and pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1] + 1e-12) + a[0]:
            c = not c
        j = i
    return c


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def components(p):
    """(bodies, holes) of the ink: contours by nesting depth parity."""
    cs = contours(p)
    depth = []
    for i, (c, pts) in enumerate(cs):
        d = sum(1 for j, (c2, p2) in enumerate(cs) if j != i and pts and len(p2) > 2 and inside(pts[0], p2))
        depth.append(d)
    return sum(1 for d in depth if d % 2 == 0), sum(1 for d in depth if d % 2 == 1)


def line_band(x0, y0, x1, y1, width, round_cap=True):
    q = pathops.Path()
    q.moveTo(x0, y0)
    q.lineTo(x1, y1)
    q.stroke(width, pathops.LineCap.ROUND_CAP if round_cap else pathops.LineCap.BUTT_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    return simplify(q)


def circle(cx, cy, r):
    q = pathops.Path()
    k = 0.5522847498 * r
    q.moveTo(cx + r, cy)
    q.cubicTo(cx + r, cy + k, cx + k, cy + r, cx, cy + r)
    q.cubicTo(cx - k, cy + r, cx - r, cy + k, cx - r, cy)
    q.cubicTo(cx - r, cy - k, cx - k, cy - r, cx, cy - r)
    q.cubicTo(cx + k, cy - r, cx + r, cy - k, cx + r, cy)
    q.close()
    return q


def union(*ps):
    out = pathops.Path()
    for p in ps:
        out = pathops.op(out, p, pathops.PathOp.UNION)
    return out


def diff(a, b):
    return pathops.op(a, b, pathops.PathOp.DIFFERENCE)


# -------------------------------------------------------------- transforms
# Interface: name -> apply(path, params, ctx) -> path. ctx: {"stroke": u}.
def split_dots(p, stroke):
    """(body, dots): dots are small compact contours without holes (GR4 roles)."""
    cs = contours(p)
    body, dots = pathops.Path(), pathops.Path()
    for i, (c, pts) in enumerate(cs):
        x0, y0, x1, y1 = bbox(pts)
        inner = [j for j, (c2, p2) in enumerate(cs) if j != i and len(p2) > 2 and inside(p2[0], pts)]
        depth = sum(1 for j, (c2, p2) in enumerate(cs) if j != i and len(p2) > 2 and inside(pts[0], p2))
        is_dot = depth % 2 == 0 and not inner and max(x1 - x0, y1 - y0) <= 2.2 * stroke and min(x1 - x0, y1 - y0) >= 0.7 * max(x1 - x0, y1 - y0)
        target = dots if is_dot else body
        target.addPath(c)
    body.fillType = dots.fillType = pathops.FillType.WINDING
    return simplify(body), simplify(dots)


def t_weight(p, params, ctx):
    d = (STROKE[params["weight"]] - ctx["stroke"]) / 2
    body, dots = split_dots(p, ctx["stroke"])
    ctx["stroke"] = STROKE[params["weight"]]
    has_body = bool(body.verbs)
    out = offset(body if has_body else dots, d)
    return union(out, dots) if has_body else out


def t_fill(p, params, ctx):
    """Filled from outline (GR8): fill every hole; parts inside a hole become cut-outs."""
    cs = contours(p)
    out = pathops.Path()
    for i, (c, pts) in enumerate(cs):
        d = sum(1 for j, (c2, p2) in enumerate(cs) if j != i and len(p2) > 2 and inside(pts[0], p2))
        if d % 2:
            continue
        solid = simplify(c)
        out = pathops.op(out, solid, pathops.PathOp.UNION if (d // 2) % 2 == 0 else pathops.PathOp.DIFFERENCE)
    return out


def t_slash(p, params, ctx):
    """GR12 slash: bar one stroke wide on a diagonal, knockout one stroke each side."""
    s, inset = ctx["stroke"], params.get("inset", 1.5)
    gap = params.get("gap", ctx.get("base_stroke", 2.0))
    lines = {False: (inset, inset, 24 - inset, 24 - inset), True: (24 - inset, inset, inset, 24 - inset)}
    kos = {f: line_band(*lines[f], s + 2 * gap, round_cap=False) for f in lines}
    removed = {f: area(pathops.op(p, kos[f], pathops.PathOp.INTERSECTION)) for f in lines}
    flip = removed[False] >= 1.5 * removed[True]          # top-left to bottom-right unless it cuts much more ink
    x0, y0, x1, y1 = lines[flip]
    ko = kos[flip]
    return union(diff(p, ko), line_band(x0, y0, x1, y1, s))


def t_badge(p, params, ctx):
    """GR12 badge with a plus or check: dot at the bottom-right, knockout ring one stroke wide."""
    s = ctx["stroke"]
    r, cx, cy = params.get("r", 5.0), 24 - params.get("r", 5.0), 24 - params.get("r", 5.0)
    out = union(diff(p, circle(cx, cy, r + s)), circle(cx, cy, r))
    mark = params.get("mark", "plus")
    if mark == "plus":
        k = union(line_band(cx - r * 0.5, cy, cx + r * 0.5, cy, s * 0.8), line_band(cx, cy - r * 0.5, cx, cy + r * 0.5, s * 0.8))
    else:
        k = union(line_band(cx - r * 0.5, cy, cx - r * 0.12, cy + r * 0.38, s * 0.8), line_band(cx - r * 0.12, cy + r * 0.38, cx + r * 0.5, cy - r * 0.35, s * 0.8))
    return diff(out, k)


def t_round(p, params, ctx):
    """Roundness by morphology: opening then closing by r rounds convex and concave corners.
    Dots keep their shape (GR4 roles)."""
    r = params.get("r", 0.8)
    body, dots = split_dots(p, ctx["stroke"])
    if not body.verbs:
        return p
    q = offset(offset(body, -r), r)
    return union(offset(offset(q, r), -r), dots)


def t_frame(p, params, ctx):
    """GR6: keep the ink inside the 24x24 frame (scale about the centre when it grows past it)."""
    if not p.verbs:
        return p
    m = params.get("margin", 0.0)
    x0, y0, x1, y1 = p.bounds
    k = min(1.0, (12 - m) / max(12 - x0, x1 - 12, 12 - y0, y1 - 12, 1e-6))
    if k >= 1.0:
        return p
    return p.transform(k, 0, 0, k, 12 * (1 - k), 12 * (1 - k))


def t_scale(p, params, ctx):
    """Size: scale about the centre (optical size refit left to deltas)."""
    k = params.get("k", 1.0)
    return p.transform(k, 0, 0, k, 12 * (1 - k), 12 * (1 - k))


# ---------------------------------------------------------------- plugins
# Each plugin is a pure function on the same interface; nothing in the core changes.
def p_wobble(p, params, ctx):
    rnd = random.Random(params.get("seed", 1))
    amp = params.get("amp", 0.25)
    out = pathops.Path()
    pen = out.getPen()
    for c, pts in contours(p):
        x0, y0, x1, y1 = bbox(pts)
        dot = max(x1 - x0, y1 - y0) <= 2.2 * ctx["stroke"]          # roles: dots keep their shape
        j = lambda pt: pt if (dot or pt is None) else (pt[0] + rnd.uniform(-amp, amp), pt[1] + rnd.uniform(-amp, amp))
        for verb, seg in c.segments:
            if verb == "moveTo": pen.moveTo(j(seg[0]))
            elif verb == "lineTo": pen.lineTo(j(seg[0]))
            elif verb == "qCurveTo": pen.qCurveTo(*[j(s) for s in seg])
            elif verb == "curveTo": pen.curveTo(*[j(s) for s in seg])
            elif verb == "closePath": pen.closePath()
    return simplify(out)


def p_inline(p, params, ctx):
    """Inline stencil: a thin line of paper along the middle of every stroke."""
    w = params.get("w", 0.5)
    core = offset(p, -(ctx["stroke"] - w) / 2)
    return diff(p, core)


def p_pixel(p, params, ctx):
    """8-bit: keep each 1u cell that is at least half ink; small parts keep one cell."""
    cell = params.get("cell", 1.0)
    out = pathops.Path()
    n = int(round(24 / cell))
    for i in range(n):
        for j in range(n):
            sq = pathops.Path()
            sq.moveTo(i * cell, j * cell); sq.lineTo((i + 1) * cell, j * cell)
            sq.lineTo((i + 1) * cell, (j + 1) * cell); sq.lineTo(i * cell, (j + 1) * cell); sq.close()
            if area(pathops.op(p, sq, pathops.PathOp.INTERSECTION)) >= 0.5 * cell * cell:
                out = pathops.op(out, sq, pathops.PathOp.UNION)
    return out


def p_condensed(p, params, ctx):
    """Width axis: scale x about the centre, then restore vertical stems by offset."""
    k = params.get("k", 0.8)
    body, dots = split_dots(p, ctx["stroke"])
    def squeeze(x):
        return simplify(x.transform(k, 0, 0, 1, 12 * (1 - k), 0))
    # dots move with the squeeze but keep their size: scale their centres only
    moved = pathops.Path()
    for c, pts in contours(dots):
        x0, y0, x1, y1 = bbox(pts)
        cx = (x0 + x1) / 2
        moved = union(moved, simplify(c).transform(1, 0, 0, 1, (12 + (cx - 12) * k) - cx, 0))
    out = offset(squeeze(body), ctx["stroke"] * (1 - k) / 2 * 0.9) if body.verbs else pathops.Path()
    return union(out, moved)


TRANSFORMS = {"weight": t_weight, "fill": t_fill, "slash": t_slash, "badge": t_badge,
              "round": t_round, "scale": t_scale, "frame": t_frame,
              "wobble": p_wobble, "inline": p_inline, "pixel": p_pixel, "condensed": p_condensed}


def run(base, chain, stroke=2.0):
    ctx = {"stroke": stroke, "base_stroke": stroke}
    p = base
    for name, params in chain:
        p = TRANSFORMS[name](p, params, ctx)
    return p, ctx


# -------------------------------------------------------------- invariants
def invariants(p, ctx, margin=0.0):
    if not p.verbs:
        return {"frame": False, "gaps": False, "empty": True}
    x0, y0, x1, y1 = p.bounds
    frame = x0 >= margin - 1e-3 and y0 >= margin - 1e-3 and x1 <= 24 - margin + 1e-3 and y1 <= 24 - margin + 1e-3
    # gaps: growing by 0.45 stroke must not merge parts or close holes
    grown = offset(p, 0.45 * ctx["stroke"] * 0.5)
    gaps = components(grown) == components(p)
    return {"frame": frame, "gaps": gaps}


def path_d(p):
    out = []
    start = (0, 0)
    for verb, pts in p.segments:
        f = lambda pt: "%.3f %.3f" % pt
        if verb == "moveTo":
            out.append("M" + f(pts[0])); start = pts[0]
        elif verb == "lineTo": out.append("L" + f(pts[0]))
        elif verb == "curveTo": out.append("C" + " ".join(f(x) for x in pts))
        elif verb == "qCurveTo":
            # TrueType-style runs: an on-curve point is implied between two off-curve points
            pts = list(pts)
            if pts[-1] is None:
                pts[-1] = start
            offs, end = pts[:-1], pts[-1]
            for k, off in enumerate(offs):
                nxt = end if k == len(offs) - 1 else ((off[0] + offs[k + 1][0]) / 2, (off[1] + offs[k + 1][1]) / 2)
                out.append("Q" + f(off) + " " + f(nxt))
        elif verb == "closePath": out.append("Z")
    return "".join(out)
