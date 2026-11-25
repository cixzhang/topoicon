#!/usr/bin/env python3
"""Derivations between topological structures.

The outline form of an icon is a DERIVATION from its filled form, not
a transformation (TOPOLOGY.md §7): outlining turns each boundary loop
of a filled shape into a donut (a ring), so a filled shape with n
boundary loops (1 outer + holes) outlines to n donuts; the union then
fuses touching donuts. The format stores one canonical structure
(the filled form) and derives the other.

outline_from_filled() implements the derivation: stroke every contour
(outer + holes) of the filled union with the icon stroke width, then
union the rings. Filled -> outline is exact; outline -> filled is
lossy (recovering a loop's centerline from its ring needs the stroke
width and is approximate at joins), which is why the filled form is
the canonical stored structure.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops

from build_font import union_paths


def outline_from_filled(filled_union, stroke_width=2.0):
    """Derive the outline form of a filled unioned path.

    Strokes every contour (outer loops and hole loops) with
    stroke_width (round joins/caps, Lucide defaults) and unions the
    resulting rings. Returns (outline_union, ring_count) where
    ring_count is the number of rings before union fusion (=
    the filled form's boundary-loop count).

    NOTE: this is the naive derivation — it is exact only for
    RING-type surfaces (filled regions whose outline counterpart is
    a closed loop). Most filled regions are BAND-type (solid blobs
    that ARE the outline stroke's ink — bars, dashes, dots), and
    stroking their boundaries produces rings instead of bands.
    See outline_from_filled_typed() for the refined derivation.
    Measured (100-icon sample, TOPOLOGY.md §7): the naive
    derivation reproduces the real outline structure in 20/100
    cases; the typed derivation in 26/100. Both numbers mostly
    measure redraw agreement (the filled variants are independent
    redraws, not derivations), not derivation validity — see §7.
    """
    rings = []
    for contour in filled_union.contours:
        ring = pathops.Path()
        ring.addPath(contour)
        ring.stroke(stroke_width, pathops.LineCap.ROUND_CAP,
                    pathops.LineJoin.ROUND_JOIN, 4.0)
        # Stroke generates CONIC verbs for round joins/caps; ops need QUAD.
        ring.convertConicsToQuads()
        rings.append(ring)
    union, _dropped = union_paths(rings)
    return union, len(rings)


def outline_from_filled_typed(filled_union, stroke_width=2.0,
                              band_threshold=3.0):
    """Derive the outline form with per-surface typing.

    Each filled surface is classified by its bbox min-dimension:
      - BAND-type (min-dim < band_threshold, ~the stroke width):
        the filled region IS the outline stroke's ink (a bar, dash,
        or dot) — kept as-is (identity).
      - RING-type (min-dim >= band_threshold): the filled region
        corresponds to a closed outline loop — each boundary loop
        (outer + holes) is stroked into a ring (1 -> n).
    The rings and kept surfaces are unioned. Returns
    (outline_union, {"rings": n, "kept": m, "band_surfaces": [...],
    "ring_surfaces": [...]}).

    The threshold sits in a natural dip of the filled corpus's
    min-dim histogram ([2,3): 486 surfaces, [3,4): 97, [4,5): 215);
    surfaces in the ambiguous 2.5-4u zone can be misclassified —
    the type is properly a per-surface ATTRIBUTE of the format, and
    this geometric heuristic is only a classifier for legacy
    (attribute-less) sources.
    """
    from topology import decompose

    surfaces, problems = decompose(filled_union)
    if problems:
        raise ValueError(f"cannot decompose filled union: {problems}")
    contours = list(filled_union.contours)
    parts = []
    info = {"rings": 0, "kept": 0, "band_surfaces": [],
            "ring_surfaces": []}
    for si, s in enumerate(surfaces):
        b = s["bbox"]
        min_dim = min(b[2] - b[0], b[3] - b[1])
        if min_dim < band_threshold:
            # Band-type: keep the surface (outer + holes) as-is.
            kept = pathops.Path()
            kept.addPath(contours[s["outer"]])
            for h in s["holes"]:
                kept.addPath(contours[h])
            parts.append(kept)
            info["kept"] += 1
            info["band_surfaces"].append(si)
        else:
            # Ring-type: stroke every boundary loop into a ring.
            for i in [s["outer"]] + s["holes"]:
                ring = pathops.Path()
                ring.addPath(contours[i])
                ring.stroke(stroke_width, pathops.LineCap.ROUND_CAP,
                            pathops.LineJoin.ROUND_JOIN, 4.0)
                ring.convertConicsToQuads()
                parts.append(ring)
                info["rings"] += 1
            info["ring_surfaces"].append(si)
    union, _dropped = union_paths(parts)
    return union, info


def outline_from_surfaces(surfaces, contours, stroke_width=2.0):
    """Derive the outline form from a decomposition (TOPOLOGY.md §7).

    surfaces: the list from topology.decompose(); contours: the
    unioned path's contours in the same order. Equivalent to
    outline_from_filled on the union, but makes the per-surface
    1 -> (holes + 1) mapping explicit: each surface contributes one
    ring per boundary loop.
    """
    rings = []
    per_surface = []
    for s in surfaces:
        loops = [s["outer"]] + s["holes"]
        per_surface.append(len(loops))
        for i in loops:
            ring = pathops.Path()
            ring.addPath(contours[i])
            ring.stroke(stroke_width, pathops.LineCap.ROUND_CAP,
                        pathops.LineJoin.ROUND_JOIN, 4.0)
            ring.convertConicsToQuads()
            rings.append(ring)
    union, _dropped = union_paths(rings)
    return union, per_surface
