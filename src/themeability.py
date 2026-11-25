#!/usr/bin/env python3
"""Per-icon, per-axis themeability evaluation for icon assets.

General evaluator (not Lucide-specific): given an icon's outline SVG plus
optional filled / duotone counterpart SVGs, it measures how themeable the
icon is along the five axes — weight, radius, fill/outline, duo-tone,
optical size — plus geometric floors (minimum feature size,
collapse/merge behaviour, open vs closed paths).

Each axis gets a verdict per icon — "full" | "partial" | "none" — plus
specific failure reasons. "full" means the axis can vary smoothly (a
variable font axis works); "none" means it cannot (a static font swap
may still work — see `static_swap` on the fill axis). Per Cindy's §9
decision, a glyph simply carries no variation data for axes it has no
masters for, so "none" is a fact about the asset, not a failure.

The optical-size (opsz) axis is the exception to the "full = varies"
reading: it measures DETAIL SURVIVAL at small sizes, not variability.
"full" means the icon renders intact at 16px (nothing to lose);
"partial"/"none" mean it loses minor / meaningful detail. A variable
opsz axis is the compensation for that loss (see generated/build_opsz.py),
not its cause — the axis exists because the detail dies, and its small
master makes the degradation graceful rather than preventing it.

Usage:
  from themeability import evaluate_icon
  report = evaluate_icon("heart", outline_svg, filled_svg, duotone_svg)

  # Full-set driver with multiprocessing (see cmd_themeability in
  # compile.py):
  from themeability import evaluate_set
  reports = evaluate_set(jobs, workers=4)
"""
import math
import os
import sys
import xml.etree.ElementTree as ET
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops
from fontTools.svgLib.path import parse_path

from build_font import (GRID, UPM, contour_bboxes, contour_depths,
                        contour_signed_areas, paths_to_glyph, union_paths)
from convert import convert_svg, classify_shapes, offset_path

DRAWABLES = {"path", "circle", "rect", "line", "polyline", "polygon",
             "ellipse"}
SVG_NS = "http://www.w3.org/2000/svg"


# ---------------------------------------------------------------------------
# Glyph signatures + incompatibility classification
# ---------------------------------------------------------------------------

def glyph_sig(g):
    """(contour count, points per contour, flag tuple, endPts tuple)."""
    ends = list(g.endPtsOfContours)
    counts, start = [], 0
    for end in ends:
        counts.append(end - start + 1)
        start = end + 1
    return (g.numberOfContours, tuple(counts), tuple(g.flags), tuple(ends))


def classify_incompat(sig_default, sig_other):
    """Why two masters of one glyph fail to interpolate.

    compatible: identical structure.
    contour-change: contour count differs (a contour is gained/lost).
    point-change: same contours, different point counts (arc subdivision).
    flag-change: same contours and points, different on/off flags or endPts.
    """
    if sig_other == sig_default:
        return "compatible"
    if sig_other[0] != sig_default[0]:
        return "contour-change"
    if sig_other[1] != sig_default[1]:
        return "point-change"
    return "flag-change"


# ---------------------------------------------------------------------------
# Raw-SVG analysis (open/closed paths, layer structure)
# ---------------------------------------------------------------------------

def _local(tag):
    return tag.rsplit("}", 1)[-1]


class _PointCollector:
    """Pen that records subpaths as point lists (for closedness checks)."""

    def __init__(self):
        self.subpaths = []
        self._cur = None
        self._closed = False

    def moveTo(self, pt):
        self._cur = [pt]
        self._closed = False

    def lineTo(self, pt):
        self._cur.append(pt)

    def curveTo(self, *pts):
        self._cur.append(pts[-1])

    def qCurveTo(self, *pts):
        self._cur.append(pts[-1])

    def closePath(self):
        self._closed = True
        self.subpaths.append((self._cur, True))
        self._cur = None

    def endPath(self):
        if self._cur is not None:
            self.subpaths.append((self._cur, self._closed))
            self._cur = None


def _path_closed(d):
    """True if every subpath of an SVG path string is closed.

    A subpath is closed if it ends with Z, or if its last point coincides
    with its first (Lucide draws several closed shapes, e.g. heart, as
    open paths whose endpoints meet — no Z).
    """
    pen = _PointCollector()
    try:
        parse_path(d, pen)
    except Exception:
        return False
    pen.endPath()
    if not pen.subpaths:
        return False
    for pts, closed in pen.subpaths:
        if closed:
            continue
        if len(pts) < 2:
            return False
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        if math.hypot(x2 - x1, y2 - y1) > 1e-6:
            return False
    return True


def _points_closed(points):
    """True if a polyline's first point coincides with its last.

    The points attribute is "x,y x,y ..." or "x y x y ..." — split on
    both separators, then group into (x, y) pairs.
    """
    nums = [float(v) for v in points.replace(",", " ").split()]
    if len(nums) < 4 or len(nums) % 2:
        return False
    pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums), 2)]
    return math.hypot(pts[0][0] - pts[-1][0],
                      pts[0][1] - pts[-1][1]) < 1e-6


def analyze_raw_svg(svg_text):
    """Shape-level facts about one SVG: kinds, open/closed, layers.

    Returns dict with:
      kinds: {"stroke": n, "fill": n, "both": n, "none": n}
      open_paths / closed_paths: counts over drawable shapes
      layers: {"wash": n, "line": n, "solid_fill": n, "other": n}
        wash = fill shape with opacity < 1; line = stroke shape;
        solid_fill = fill shape with opacity == 1.
      path_data: list of raw `d` strings (for wash/line comparison)
    """
    root = ET.fromstring(svg_text)
    root_attrs = dict(root.attrib)
    kinds = {"stroke": 0, "fill": 0, "both": 0, "none": 0}
    open_paths = 0
    closed_paths = 0
    layers = {"wash": 0, "line": 0, "solid_fill": 0, "other": 0}
    path_data = []
    for el in root.iter():
        t = _local(el.tag)
        if t not in DRAWABLES:
            continue
        fill = el.get("fill", root_attrs.get("fill", "black"))
        stroke = el.get("stroke", root_attrs.get("stroke", "none"))
        opacity = float(el.get("opacity", root_attrs.get("opacity", "1")))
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
        kinds[kind] += 1
        if has_fill and opacity < 1:
            layers["wash"] += 1
        elif has_stroke:
            layers["line"] += 1
        elif has_fill:
            layers["solid_fill"] += 1
        else:
            layers["other"] += 1
        # Closedness.
        if t in ("circle", "ellipse", "rect", "polygon"):
            closed_paths += 1
        elif t == "line":
            open_paths += 1
        elif t == "polyline":
            if _points_closed(el.get("points", "")):
                closed_paths += 1
            else:
                open_paths += 1
        elif t == "path":
            d = el.get("d", "")
            path_data.append(d)
            if _path_closed(d):
                closed_paths += 1
            else:
                open_paths += 1
    return {"kinds": kinds, "open_paths": open_paths,
            "closed_paths": closed_paths, "layers": layers,
            "path_data": path_data}


def classification_of(kinds):
    total = sum(kinds.values())
    if total == 0:
        return "empty"
    if kinds["stroke"] == total:
        return "all-stroke"
    if kinds["fill"] == total:
        return "all-fill"
    return "mixed"


# ---------------------------------------------------------------------------
# Conversion helpers (single-process; the CLI parallelizes over icons)
# ---------------------------------------------------------------------------

def _convert(svg_text, **params):
    """Convert one SVG; returns (paths, warnings) or (None, [error])."""
    try:
        r = convert_svg(svg_text, **params)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, [f"conversion failed: {e}"]
    if not r["paths"] or all(p.bounds is None or p.area == 0
                             for p in r["paths"]):
        return None, ["conversion produced empty outlines"]
    return r["paths"], r["warnings"]


def _to_glyph(paths):
    return paths_to_glyph(paths, canonicalize=True)


def _union(paths):
    u, _dropped = union_paths(paths)
    return u if u is not None else paths[0]


def _contour_stats(path):
    """(contour count, min contour area, min contour bbox min-dim, bounds)."""
    contours = list(path.contours)  # .contours is a generator in pathops
    areas = []
    min_dim = None
    for c in contours:
        areas.append(abs(c.area))
        b = c.bounds
        if b is not None:
            d = min(b[2] - b[0], b[3] - b[1])
            min_dim = d if min_dim is None else min(min_dim, d)
    b = path.bounds
    bounds = [round(v, 3) for v in b] if b is not None else None
    return {"contours": len(contours),
            "min_contour_area": round(min(areas), 3) if areas else None,
            "min_contour_min_dim": (round(min_dim, 3)
                                    if min_dim is not None else None),
            "bounds": bounds}


# ---------------------------------------------------------------------------
# Optical size: detail survival at small sizes
# ---------------------------------------------------------------------------

# At render size S px on the 24u grid, 1u = S/24 px. A feature renders
# below ~1px (sub-pixel: invisible, or merged with its neighbour) when
# its size in units is below 24/S. At 16px the threshold is 1.5u, at
# 12px 2u, at 24px 1u.
OPSZ_PROBE_SIZES = (16, 12)


# Sliver area (u^2): a grown-probe contour below this is a numerical
# degenerate (area essentially zero), not surviving detail. Kept tiny
# on purpose: the grow-epsilon leaves real 0.04u remnants for
# exactly-at-threshold features, and those must count as surviving.
# Note the grow probe CANNOT count circular holes smaller than 2d by
# contour counting — pathops offsets them past zero into a reversed
# loop (a 1.0u hole grown by 0.73u leaves a 0.46u, 0.18u^2 remnant
# with the same winding as a real hole). The hole count therefore
# comes from the inventory (bbox-based, artifact-free), and the probe
# contributes only the gap residual — see lost below.
OPSZ_SLIVER_AREA = 1e-6
# Grow-epsilon (u): the merge probe grows by t/2 - EPS so a gap of
# exactly t (exactly 1px at the probe size) survives — a 1px gap is
# still a gap when rendered. Gaps within 2*EPS below t are
# misclassified as surviving; Lucide coordinates are mostly
# integer/half, so near-threshold gaps are rare.
OPSZ_GROW_EPS = 0.02


def _bbox_gap(bi, bj, nested):
    """Gap between two bboxes (SVG units). nested=True when bi is
    inside bj: the inward gap to bj's boundary (e.g. an island inside
    a hole — the gap to the body's inner edge). Otherwise the outward
    Euclidean bbox distance (an upper bound on the true gap for
    diagonal shapes — see evaluate_opsz)."""
    if nested:
        return min(bi[0] - bj[0], bj[2] - bi[2],
                   bi[1] - bj[1], bj[3] - bi[3])
    dx = max(bj[0] - bi[2], bi[0] - bj[2], 0.0)
    dy = max(bj[1] - bi[3], bi[1] - bj[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _pathops_depths(contours):
    """Nesting depth per contour of a unioned pathops path, via
    Path.contains on each contour's first point. In a unioned path
    contours are nested or disjoint (never tangent), so this is exact.
    Even depth = ink (0 outer, 2 island inside a hole); odd = hole."""
    depths = []
    for i, c in enumerate(contours):
        pt = c.points[0]
        depths.append(sum(1 for j, d in enumerate(contours)
                          if j != i and d.contains(pt)))
    return depths


def evaluate_opsz(default_union):
    """Detail survival at small sizes, measured on the unioned default
    outline (exact pathops geometry — no Cu2Qu shrinkage, which moves
    2u strokes to 1.992u and would false-flag them at 12px).

    Convention: a feature dies when it renders strictly below 1px
    (size < t = 24/S units at size S). A feature at exactly 1px
    survives — it renders as a faint 1px line. The merge probe grows
    the outline by t/2 - OPSZ_GROW_EPS so exact-threshold gaps
    survive; degenerate grown slivers (< OPSZ_SLIVER_AREA) are
    dropped.

    Probes, per size S in OPSZ_PROBE_SIZES (threshold t = 24/S units):
      - holes at risk: hole contours (odd nesting depth) whose bbox
        min-dim < t — they fill in at S px.
      - islands at risk: ink contours (even depth) with min-dim < t
        that hold < 50% of the ink, when the union has > 1 contour —
        detached dots/details. The union is the rendered ink, so
        tangent details (mushroom's dots, ufo's side lights) are
        already merged into the body and are not islands; nested
        islands (ufo's middle light, lantern's candle) read as
        depth 2. Note the stroke floor: stroke-based features are
        >= 2u (the stroke width), so in outline sets islands below
        1.5u are rare — small-size loss there is almost entirely
        holes + gaps (negative space).
      - merged: contours lost under the outward grow — holes filled,
        gaps closed, islands merged into the body. Probe-grounded.
      - islands split: an island with nearest-neighbour gap < t
        merges under growing (already counted in merged); one with
        gap >= t is isolated and vanishes by fading. The gap is a
        bbox approximation (exact for axis-aligned pairs, an upper
        bound for diagonal ones — a diagonal near-miss can be
        double-counted, +/-1 in rare cases).
    Accounting (disjoint): lost = holes + gaps + isolated_islands,
    where gaps = merged - holes - merged_islands (residual — the
    probe's job is only to detect gap closures, which the inventory
    cannot see; its hole-counting errors are absorbed by the
    residual, though a circular-hole artifact can mask a real gap in
    the same icon, undercounting gaps by 1 in rare cases);
    collapsible = holes + all islands. Derivability: holes + islands
    are collapsible by the hole/island collapse derivation (see
    generated/build_opsz.py); gaps are not — they need gap-widening
    or a redraw.

    Verdict: full = nothing dies at 16px; partial = 1-2 minor details
    die; none = 3+ details die, or a critical detail dies (an at-risk
    detail holding >15% of the ink, or a 1-2 contour icon losing a
    detail — the icon changes identity). Thin walls are NOT a verdict
    driver here: the collapse probe counts benign tangent detachments
    as collapses (see mushroom), and a wall fading is not a detail
    dying — the geometry section already reports collapse_threshold.
    """
    out = {"verdict": "none", "reasons": [], "sizes": {}}
    if default_union is None or default_union.bounds is None:
        out["reasons"].append("no default outline to evaluate")
        return out
    contours = list(default_union.contours)
    n = len(contours)
    boxes = [c.bounds for c in contours]
    areas = [abs(c.area) for c in contours]
    depths = _pathops_depths(contours)
    total_ink = abs(default_union.area) or 1.0
    min_dims = [min(b[2] - b[0], b[3] - b[1]) for b in boxes]
    is_hole = [d % 2 == 1 for d in depths]
    hole_min_dim = (round(min(min_dims[i] for i in range(n) if is_hole[i]), 2)
                    if any(is_hole) else None)
    out["holes"] = sum(is_hole)
    out["smallest_hole_min_dim_u"] = hole_min_dim
    out["contours"] = n

    for size in OPSZ_PROBE_SIZES:
        t = GRID / size
        holes = [i for i in range(n)
                 if is_hole[i] and min_dims[i] < t]
        islands = [i for i in range(n)
                   if not is_hole[i] and min_dims[i] < t
                   and areas[i] / total_ink < 0.5 and n > 1]
        # Split islands into merged (gap < t: already in the grow
        # count) and isolated (gap >= t: vanish by fading).
        merged_islands = 0
        isolated_islands = 0
        for i in islands:
            gap = None
            for j in range(n):
                if j == i:
                    continue
                nested = depths[j] < depths[i] and boxes[j][0] <= boxes[i][0] \
                    and boxes[j][1] <= boxes[i][1] \
                    and boxes[j][2] >= boxes[i][2] \
                    and boxes[j][3] >= boxes[i][3]
                g = _bbox_gap(boxes[i], boxes[j], nested)
                gap = g if gap is None else min(gap, g)
            if gap is not None and gap < t:
                merged_islands += 1
            else:
                isolated_islands += 1
        merged = None
        try:
            grown = offset_path(default_union, t / 2 - OPSZ_GROW_EPS)
        except Exception:  # noqa: BLE001 - pathops can fail on degenerate
            grown = None
        if grown is not None and grown.bounds is not None:
            surviving = sum(
                1 for gc in grown.contours
                if abs(gc.area) > OPSZ_SLIVER_AREA)
            merged = max(0, n - surviving)
        gaps = (max(0, merged - len(holes) - merged_islands)
                if merged is not None else None)
        # Inventory-anchored total: holes come from the inventory
        # (the grow probe undercounts circular holes — see
        # OPSZ_SLIVER_AREA), gaps from the probe residual.
        lost = len(holes) + (gaps if gaps is not None else 0) \
            + isolated_islands
        out["sizes"][str(size)] = {
            "threshold_u": round(t, 2),
            "holes_at_risk": len(holes),
            "islands_at_risk": len(islands),
            "islands_merged": merged_islands,
            "islands_isolated": isolated_islands,
            "merged_contours": merged,
            "gaps_at_risk": gaps,
            "details_lost": lost,
            "collapsible": len(holes) + len(islands),
        }
    s16 = out["sizes"]["16"]
    s12 = out["sizes"]["12"]
    out["details_lost_16"] = s16["details_lost"]
    out["details_lost_12"] = s12["details_lost"]
    out["collapsible_16"] = s16["collapsible"]
    out["gaps_16"] = s16["gaps_at_risk"]

    # Critical-loss rules.
    critical = []
    lost = s16["details_lost"]
    if lost >= 3:
        critical.append(f"{lost} details die at 16px")
    # An at-risk detail holding a large share of the ink.
    t16 = GRID / 16
    big_detail = False
    for i in range(n):
        if min_dims[i] >= t16:
            continue
        if is_hole[i] and areas[i] / total_ink > 0.15:
            big_detail = True
            break
        if (not is_hole[i] and areas[i] / total_ink > 0.15
                and areas[i] / total_ink < 0.5 and n > 1):
            big_detail = True
            break
    if big_detail:
        critical.append("an at-risk detail holds >15% of the ink")
    if n <= 2 and lost >= 1:
        critical.append("1-2 contour icon loses a detail — identity changes")
    if lost == 0:
        out["verdict"] = "full"
        out["reasons"].append("no detail dies at 16px")
    elif not critical:
        out["verdict"] = "partial"
        out["reasons"].append(
            f"{lost} minor detail(s) die at 16px "
            f"(holes {s16['holes_at_risk']}, gaps {s16['gaps_at_risk']}, "
            f"islands {s16['islands_at_risk']})")
    else:
        out["reasons"].extend(critical)
        out["reasons"].append(
            f"details lost at 16px: {lost} "
            f"(holes {s16['holes_at_risk']}, gaps {s16['gaps_at_risk']}, "
            f"islands {s16['islands_at_risk']}); at 12px: "
            f"{s12['details_lost']}")
    return out


# ---------------------------------------------------------------------------
# Per-icon evaluation
# ---------------------------------------------------------------------------

WEIGHTS = (1.5, 3.0)      # light / bold stroke widths vs default 2.0
DEFAULT_WEIGHT = 2.0


def evaluate_icon(name, outline_svg, filled_svg=None, duotone_svg=None,
                  weights=WEIGHTS, default_weight=DEFAULT_WEIGHT):
    """Evaluate one icon's themeability. Returns a per-icon report dict."""
    report = {"name": name, "axes": {}, "geometry": {}}
    raw = analyze_raw_svg(outline_svg)
    report["classification"] = classification_of(raw["kinds"])
    report["shapes"] = raw["kinds"]
    report["geometry"]["open_paths"] = raw["open_paths"]
    report["geometry"]["closed_paths"] = raw["closed_paths"]
    n_stroke = raw["kinds"]["stroke"] + raw["kinds"]["both"]
    report["geometry"]["stroke_shapes"] = n_stroke

    # --- Masters: default / light / bold / sharp (union=False, as in the
    # variable build — the boolean union re-topologizes per width). ---
    masters = {}
    for label, params in (
            ("default", {"stroke_width": default_weight,
                         "linejoin": "round", "linecap": "round"}),
            ("light", {"stroke_width": weights[0],
                       "linejoin": "round", "linecap": "round"}),
            ("bold", {"stroke_width": weights[1],
                      "linejoin": "round", "linecap": "round"}),
            ("sharp", {"stroke_width": default_weight,
                       "linejoin": "miter", "linecap": "butt"})):
        paths, warns = _convert(outline_svg, **params)
        masters[label] = (paths, warns)
    glyphs = {k: (_to_glyph(p) if p is not None else None)
              for k, (p, _w) in masters.items()}
    sigs = {k: (glyph_sig(g) if g is not None else None)
            for k, g in glyphs.items()}

    # --- Geometry (from the default master). ---
    geo = report["geometry"]
    default_union = None
    if masters["default"][0] is not None:
        default_union = _union(masters["default"][0])
        stats = _contour_stats(default_union)
        geo.update(stats)
        b = default_union.bounds
        if b is not None:
            geo["padding"] = {"left": round(b[0], 3),
                              "top": round(b[1], 3),
                              "right": round(24 - b[2], 3),
                              "bottom": round(24 - b[3], 3)}
        geo["area"] = round(abs(default_union.area), 1)
    geo["contours_light"] = (len(masters["light"][0])
                             if masters["light"][0] is not None else None)
    geo["contours_bold"] = (len(masters["bold"][0])
                            if masters["bold"][0] is not None else None)
    # Collapse at light weight: a contour present at default is gone at
    # light (per-shape outlines; a lost shape means a feature vanished).
    if masters["default"][0] is not None and masters["light"][0] is not None:
        geo["collapses_at_light"] = (
            len(masters["light"][0]) < len(masters["default"][0]))
    else:
        geo["collapses_at_light"] = None
    # Merge at bold weight: distinct shapes touch/overlap at width 3, so
    # the union has fewer contours than at default.
    if masters["default"][0] is not None and masters["bold"][0] is not None:
        geo["merges_at_bold"] = (
            len(list(_union(masters["bold"][0]).contours))
            < len(list(_union(masters["default"][0]).contours)))
    else:
        geo["merges_at_bold"] = None
    geo["warnings"] = []
    # Collapse threshold: inward-offset the unioned default outline and
    # find the smallest offset that kills it (area < 10% of base, or a
    # contour lost). The thinnest wall is ~2x that offset. Probes at
    # 0.25u (light-weight equivalent) / 0.5 / 0.75 / 1.0.
    geo["collapse_threshold"] = None
    geo["min_feature_thickness"] = None
    if masters["default"][0] is not None:
        base_area = abs(default_union.area)
        base_n = len(list(default_union.contours))
        for delta in (0.25, 0.5, 0.75, 1.0):
            try:
                p = offset_path(default_union, -delta)
            except Exception:  # noqa: BLE001 - pathops can fail on
                # degenerate outlines (e.g. mouse-pointer-click); treat
                # the op failure as the probe's limit, not a crash.
                geo["warnings"].append(
                    f"inward-offset boolean op failed at -{delta}u "
                    "(degenerate outline)")
                geo["collapse_threshold"] = delta
                geo["min_feature_thickness"] = round(2 * delta, 2)
                break
            survives = (p is not None and p.bounds is not None
                        and abs(p.area) >= 0.10 * base_area
                        and len(list(p.contours)) == base_n)
            if not survives:
                geo["collapse_threshold"] = delta
                geo["min_feature_thickness"] = round(2 * delta, 2)
                break
    if (geo["collapse_threshold"] is not None
            and geo["collapse_threshold"] <= 0.5):
        geo["warnings"].append(
            f"thinnest feature ~{geo['min_feature_thickness']}u "
            f"(collapses at -{geo['collapse_threshold']}u offset)")
    if geo.get("collapses_at_light"):
        geo["warnings"].append("a shape vanishes at light weight (1.5)")
    if geo.get("merges_at_bold"):
        geo["warnings"].append("distinct shapes merge at bold weight (3)")
    if raw["open_paths"]:
        geo["warnings"].append(
            f"{raw['open_paths']} open path(s): filling would close them "
            "with straight lines")

    # --- Optical size axis (detail survival at 16px / 12px). ---
    report["axes"]["opsz"] = evaluate_opsz(default_union)

    # --- Weight axis. ---
    w = {"verdict": "none", "reasons": []}
    if report["classification"] == "all-fill":
        # Path-based: weight comes from contour offsetting, which
        # re-topologizes (see FINDINGS.md §3) — test it directly.
        w.update(_fill_weight_check(outline_svg, default_weight))
    else:
        modes = {}
        for side in ("light", "bold"):
            if sigs["default"] is None or sigs[side] is None:
                modes[side] = "missing-master"
            else:
                modes[side] = classify_incompat(sigs["default"], sigs[side])
        w["mode_light"] = modes["light"]
        w["mode_bold"] = modes["bold"]
        compat = [s for s in modes.values() if s == "compatible"]
        if len(compat) == 2:
            w["verdict"] = "full"
        elif len(compat) == 1:
            w["verdict"] = "partial"
            w["reasons"].append(
                "varies on one side only: "
                + ", ".join(f"{s}={modes[s]}" for s in ("light", "bold")))
        else:
            w["reasons"].append(
                "incompatible both sides: "
                + ", ".join(f"{s}={modes[s]}" for s in ("light", "bold")))
    report["axes"]["weight"] = w

    # --- Radius axis. ---
    r = {"verdict": "none", "reasons": []}
    if sigs["default"] is None or sigs["sharp"] is None:
        r["mode"] = "missing-master"
        r["reasons"].append(
            "sharp master missing (icon vanishes under butt caps)" if
            sigs["sharp"] is None else "default master missing")
        r["visible"] = None
    else:
        r["mode"] = classify_incompat(sigs["default"], sigs["sharp"])
        # Does the icon effectively vanish under butt caps? (Zero-length
        # round-cap dots expand to a ~0.02u^2 sliver — 99% area loss.)
        a_round = abs(_union(masters["default"][0]).area)
        a_sharp = abs(_union(masters["sharp"][0]).area)
        if a_sharp < 0.05 * a_round:
            r["mode"] = "vanishes"
            r["visible"] = None
            r["reasons"].append(
                f"icon vanishes under butt caps (sharp area "
                f"{a_sharp:.2f} vs round {a_round:.2f})")
        else:
            # Is there any visible difference at all? Compare the
            # symmetric difference (XOR) of the round/sharp unions —
            # net area alone hides it, since round and miter joins
            # often have equal area. Measured: x 9.0%, search 1.4%
            # (visible); heart 0.0004%, settings 0.003%, circle/tag 0%
            # (not visible — smooth curves have no joins, so join
            # style is a no-op).
            xor = pathops.op(_union(masters["default"][0]),
                             _union(masters["sharp"][0]), pathops.PathOp.XOR)
            xor_rel = (abs(xor.area) / a_round
                       if xor is not None and xor.bounds is not None
                       else 0.0)
            r["xor_relative"] = round(xor_rel, 5)
            r["visible"] = xor_rel > 0.001
            if not r["visible"]:
                r["reasons"].append(
                    "radius has no visible effect (smooth curves: no "
                    "joins or open ends for the join/cap style to "
                    "change)")
            elif r["mode"] == "compatible":
                r["verdict"] = "full"
            else:
                r["reasons"].append(
                    f"round vs sharp masters are {r['mode']} — "
                    "static fonts only")
    report["axes"]["radius"] = r

    # --- Fill / outline axis. ---
    f = {"verdict": "none", "has_variant": filled_svg is not None,
         "static_swap": False, "reasons": []}
    if filled_svg is None:
        f["reasons"].append("no fill variant provided")
    else:
        fpaths, _fw = _convert(filled_svg)
        if fpaths is None or masters["default"][0] is None:
            f["reasons"].append("filled variant failed to convert")
        else:
            f["static_swap"] = True
            g_out = _to_glyph([_union(masters["default"][0])])
            g_fill = _to_glyph([_union(fpaths)])
            s_out, s_fill = glyph_sig(g_out), glyph_sig(g_fill)
            f["outline_contours"] = s_out[0]
            f["filled_contours"] = s_fill[0]
            f["outline_points"] = sum(s_out[1])
            f["filled_points"] = sum(s_fill[1])
            mode = classify_incompat(s_out, s_fill)
            f["mode"] = mode
            if mode == "compatible":
                f["verdict"] = "full"
                f["reasons"].append(
                    "outline and fill masters are point-compatible — "
                    "a variable FILL axis is possible")
            else:
                f["reasons"].append(
                    f"outline is a {s_out[0]}-contour shape, filled is a "
                    f"{s_fill[0]}-contour shape ({mode}) — static swap "
                    "only, no interpolation")
    report["axes"]["fill"] = f

    # --- Duo-tone axis. ---
    d = {"verdict": "none", "has_variant": duotone_svg is not None,
         "reasons": []}
    # Derivability: a wash can be derived from the outline only if every
    # stroke path is closed (filling an open path closes it with a
    # straight line, which changes the shape).
    d["derivable_from_outline"] = (raw["open_paths"] == 0
                                   and raw["closed_paths"] > 0)
    if duotone_svg is None:
        d["reasons"].append("no duotone variant provided")
        if not d["derivable_from_outline"]:
            d["reasons"].append(
                "wash not derivable from outline (open paths present)")
    else:
        draw = analyze_raw_svg(duotone_svg)
        d["layers"] = draw["layers"]
        wash, line = draw["layers"]["wash"], draw["layers"]["line"]
        other = (draw["layers"]["solid_fill"] + draw["layers"]["other"])
        # Do wash and line share path data (the clean 2-layer form)?
        d["wash_line_same_paths"] = (
            len(set(draw["path_data"])) == 1 and len(draw["path_data"]) >= 2)
        if wash >= 1 and line >= 1 and other == 0:
            d["verdict"] = "full"
            d["reasons"].append(
                f"clean two-layer split: {wash} wash + {line} line")
        elif wash >= 1 and line >= 1:
            d["verdict"] = "partial"
            d["reasons"].append(
                f"wash + line present but {other} extra solid/other "
                "shape(s) — more than two layers")
        else:
            d["reasons"].append(
                f"no clean split: wash={wash}, line={line}, "
                f"other={other}")
    report["axes"]["duotone"] = d
    return report


def _fill_weight_check(svg_text, default_weight=2.0):
    """Weight axis for an all-fill (path-based) icon via offsetting.

    Converts the base + offset ±0.5 variants and checks point-compat.
    Offsetting is a boolean op, so it re-topologizes — expect "none".
    Also reports whether offsets collapse any shape (geometric floor).
    """
    out = {}
    base, _ = _convert(svg_text)
    plus, w_plus = _convert(svg_text, fill_offset=0.5)
    minus, w_minus = _convert(svg_text, fill_offset=-0.5)
    out["collapsed_plus"] = any("collapsed" in x for x in (w_plus or []))
    out["collapsed_minus"] = any("collapsed" in x for x in (w_minus or []))
    if base is None or plus is None or minus is None:
        out.update({"verdict": "none", "mode_plus": "missing-master",
                    "mode_minus": "missing-master",
                    "reasons": ["offset variant failed to convert"]})
        return out
    sig_base = glyph_sig(_to_glyph(base))
    mode_plus = classify_incompat(sig_base, glyph_sig(_to_glyph(plus)))
    mode_minus = classify_incompat(sig_base, glyph_sig(_to_glyph(minus)))
    out["mode_plus"] = mode_plus
    out["mode_minus"] = mode_minus
    compat = [m for m in (mode_plus, mode_minus) if m == "compatible"]
    if len(compat) == 2:
        out["verdict"] = "full"
    elif len(compat) == 1:
        out["verdict"] = "partial"
    else:
        out["verdict"] = "none"
        out["reasons"] = [
            "path-based weight via offsetting re-topologizes the outline "
            f"(+0.5={mode_plus}, -0.5={mode_minus}) — static variants only"]
    return out


def evaluate_filled_weight(name, svg_text):
    """Weight-axis report for one all-fill icon (offset ±0.5 compat)."""
    out = {"name": name}
    out.update(_fill_weight_check(svg_text))
    return out


def _filled_weight_job(job):
    name, path = job
    try:
        return evaluate_filled_weight(name, open(path).read())
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "error": f"evaluation failed: {e}"}


def evaluate_filled_weight_set(jobs, workers=4):
    """Evaluate weight-via-offset for a list of (name, filled_svg_path)."""
    reports = {}
    with Pool(workers) as pool:
        for rep in pool.imap_unordered(_filled_weight_job, jobs, chunksize=8):
            reports[rep["name"]] = rep
    return reports


def summarize_filled_weight(reports):
    from collections import Counter
    total = len(reports)
    verdicts = Counter(r.get("verdict", "error") for r in reports.values())
    modes = Counter()
    collapsed = {"plus": 0, "minus": 0}
    for r in reports.values():
        for k in ("mode_plus", "mode_minus"):
            if k in r:
                modes[f"{k}={r[k]}"] += 1
        if r.get("collapsed_plus"):
            collapsed["plus"] += 1
        if r.get("collapsed_minus"):
            collapsed["minus"] += 1
    return {"total": total, "verdicts": dict(verdicts),
            "modes": dict(modes), "collapsed": collapsed}


# ---------------------------------------------------------------------------
# Set-level driver (multiprocessing) + summary
# ---------------------------------------------------------------------------

def _eval_job(job):
    name, outline_path, filled_path, duotone_path = job
    try:
        outline_svg = open(outline_path).read()
    except OSError as e:
        return {"name": name, "error": f"cannot read outline: {e}"}
    filled_svg = None
    if filled_path and os.path.exists(filled_path):
        filled_svg = open(filled_path).read()
    duotone_svg = None
    if duotone_path and os.path.exists(duotone_path):
        duotone_svg = open(duotone_path).read()
    try:
        return evaluate_icon(name, outline_svg, filled_svg, duotone_svg)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return {"name": name, "error": f"evaluation failed: {e}"}


def evaluate_set(jobs, workers=4):
    """Evaluate a list of (name, outline_path, filled_path, duotone_path)."""
    reports = {}
    with Pool(workers) as pool:
        for rep in pool.imap_unordered(_eval_job, jobs, chunksize=8):
            reports[rep["name"]] = rep
    return reports


def summarize(reports):
    """Aggregate a {name: report} mapping into counts + failure modes."""
    from collections import Counter
    total = len(reports)
    errors = sorted(n for n, r in reports.items() if "error" in r)
    axes = {}
    for axis in ("weight", "radius", "fill", "duotone", "opsz"):
        verdicts = Counter()
        modes = Counter()
        reasons = Counter()
        for n, r in reports.items():
            if "error" in r:
                continue
            a = r["axes"][axis]
            verdicts[a["verdict"]] += 1
            for k in ("mode", "mode_light", "mode_bold", "mode_plus",
                      "mode_minus"):
                if k in a:
                    modes[f"{k}={a[k]}"] += 1
            for reason in a.get("reasons", []):
                # Bucket reasons by their first clause for counting.
                reasons[reason.split(" — ")[0].split(":")[0]] += 1
        axes[axis] = {"verdicts": dict(verdicts), "modes": dict(modes),
                      "top_reasons": dict(reasons.most_common(8))}
    # Optical-size detail loss, aggregated across the set: how many
    # details die at 16px / 12px, by kind, and how many are collapsible
    # (holes + islands — the derivation can fix them) vs gaps (needs
    # gap-widening or a redraw).
    opsz_detail = {"at_16": Counter(), "at_12": Counter(),
                   "lost_16_distribution": Counter(),
                   "collapsible_16_total": 0, "gaps_16_total": 0}
    for r in reports.values():
        if "error" in r or "opsz" not in r.get("axes", {}):
            continue
        o = r["axes"]["opsz"]
        for size, key in (("16", "at_16"), ("12", "at_12")):
            s = o.get("sizes", {}).get(size, {})
            for kind in ("holes_at_risk", "islands_at_risk",
                         "gaps_at_risk", "details_lost"):
                opsz_detail[key][kind] += s.get(kind, 0) or 0
        opsz_detail["lost_16_distribution"][
            min(o.get("details_lost_16", 0), 5)] += 1
        opsz_detail["collapsible_16_total"] += o.get("collapsible_16", 0) or 0
        opsz_detail["gaps_16_total"] += o.get("gaps_16", 0) or 0
    opsz_detail["at_16"] = dict(opsz_detail["at_16"])
    opsz_detail["at_12"] = dict(opsz_detail["at_12"])
    opsz_detail["lost_16_distribution"] = {
        (f"{k}" if k < 5 else "5+"): v for k, v in
        sorted(opsz_detail["lost_16_distribution"].items())}
    classes = Counter(r.get("classification", "error")
                      for r in reports.values())
    geo_warnings = Counter()
    for r in reports.values():
        for w in r.get("geometry", {}).get("warnings", []):
            geo_warnings[w.split(":")[0].split(" (")[0]] += 1
    min_dims = [r["geometry"]["min_contour_min_dim"] for r in reports.values()
                if r.get("geometry", {}).get("min_contour_min_dim") is not None]
    min_dims.sort()
    collapse = Counter()
    for r in reports.values():
        ct = r.get("geometry", {}).get("collapse_threshold")
        collapse["survives all probes (>2.0u)" if ct is None
                 else f"collapses at -{ct}u"] += 1
    return {"total": total, "errors": errors, "classes": dict(classes),
            "axes": axes, "opsz_detail": opsz_detail,
            "geometry_warnings": dict(geo_warnings),
            "collapse_thresholds": dict(collapse),
            "min_feature_dim": {
                "min": min_dims[0] if min_dims else None,
                "p5": min_dims[len(min_dims) // 20] if min_dims else None,
                "median": min_dims[len(min_dims) // 2] if min_dims else None,
            }}


def render_summary_markdown(summary, title="Themeability report"):
    """Human-readable summary of a summarize() result."""
    L = [f"# {title}", ""]
    L.append(f"Icons evaluated: **{summary['total']}**"
             + (f" ({len(summary['errors'])} errors)" if summary["errors"]
                else ""))
    L.append("")
    L.append("## Classification")
    L.append("")
    for k, v in sorted(summary["classes"].items()):
        L.append(f"- {k}: {v}")
    L.append("")
    for axis in ("weight", "radius", "fill", "duotone", "opsz"):
        a = summary["axes"][axis]
        L.append(f"## {axis}")
        L.append("")
        tot = sum(a["verdicts"].values())
        for v in ("full", "partial", "none"):
            n = a["verdicts"].get(v, 0)
            pct = 100.0 * n / tot if tot else 0
            L.append(f"- {v}: **{n}** ({pct:.1f}%)")
        L.append("")
        L.append("Failure modes:")
        L.append("")
        for m, n in sorted(a["modes"].items(), key=lambda kv: -kv[1]):
            L.append(f"- {m}: {n}")
        L.append("")
        L.append("Top reasons:")
        L.append("")
        for reason, n in a["top_reasons"].items():
            L.append(f"- {reason}: {n}")
        L.append("")
    od = summary.get("opsz_detail")
    if od:
        L.append("## Optical size — what dies first")
        L.append("")
        L.append("Details lost across the set, by kind and size "
                 "(a detail 'dies' when it renders below ~1px):")
        L.append("")
        for size, key in (("16px", "at_16"), ("12px", "at_12")):
            s = od[key]
            L.append(f"- at {size}: **{s.get('details_lost', 0)}** details "
                     f"lost — holes {s.get('holes_at_risk', 0)}, gaps "
                     f"{s.get('gaps_at_risk', 0)}, islands "
                     f"{s.get('islands_at_risk', 0)}")
        L.append(f"- at 16px, collapsible by the hole/island derivation: "
                 f"{od['collapsible_16_total']}; gaps (need gap-widening "
                 f"or a redraw): {od['gaps_16_total']}")
        L.append("- details lost per icon at 16px: "
                 + ", ".join(f"{k}: {v}" for k, v in
                             sorted(od["lost_16_distribution"].items())))
        L.append("")
    L.append("## Geometry floors")
    L.append("")
    L.append("Collapse threshold (inward offset that kills the outline; "
             "thinnest wall ≈ 2× this):")
    L.append("")
    for k, n in sorted(summary["collapse_thresholds"].items()):
        L.append(f"- {k}: {n}")
    mfd = summary["min_feature_dim"]
    L.append(f"- smallest contour bbox min-dim (info only — misleading "
             f"for rings): min {mfd['min']}u, p5 {mfd['p5']}u, "
             f"median {mfd['median']}u")
    for w, n in sorted(summary["geometry_warnings"].items(),
                       key=lambda kv: -kv[1]):
        L.append(f"- {w}: {n}")
    L.append("")
    return "\n".join(L)
