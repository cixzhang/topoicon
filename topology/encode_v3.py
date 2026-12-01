#!/usr/bin/env python3
"""v3 "munched" binary encoding for the topological icon format.

EXPECTATIONS.md #22: the format is machine-generated and
machine-consumed, so the stored form can be compressed far more
aggressively than the readable v2 JSON. This module re-encodes icon
sets from the SVG sources into a binary format and measures it
against WOFF2 (see topology/SIZE.md, "Part 3 — the munched format
(v3)").

Two ideas, both new vs v2:
  1. True control-point storage. v1/v2 store RESAMPLED polygons
     (fixed node counts, 16-256 points per loop). v3 stores the
     union contours as Bezier segments (line/quad/cubic + control
     points) — the same curves pathops produced, quantized to the
     0.1u grid. The decoder flattens them (0.05u, the encoder's
     tolerance) and re-runs the corner-preserving resample to the
     stored node count n, reproducing the v1 loop geometry. Corners
     are the union of segment-join corners (analytic tangents) and
     wide-stencil flatten corners (sustained turns over +/- 3 grid
     steps): the flatten's ~0.1u edges turn quantization noise into
     false corners that starve the resample, while joins alone miss
     sharp bends inside a segment. Control points run ~0.25x the
     resampled node count on the probe icons (heart 48 vs 224, home
     42 vs 304).
  2. Binary packing. Varint deltas, 2-bit packed segment verbs,
     bit-packed wash bits, enum bytes for the small vocabularies,
     no field names, no separators, no JSON. The global loop-dedup
     table survives (loops stored once, surfaces reference indices).

The format is versioned (magic "TPO3", version 3) and fully
specified below; the JS decoder (topology/v3-decoder.js) implements
the same spec, and topology/validate_v3.py checks the Python and JS
decoders agree.

v3 BINARY FORMAT SPEC
---------------------
All integers are unsigned LEB128 varints unless noted; signed values
use zigzag encoding (0 -> 0, -1 -> 1, 1 -> 2, -2 -> 3, ...).
Coordinates are integers on the `quant` grid (quant=10 -> 0.1u).
Strings are length-prefixed UTF-8 (uvarint length + bytes).

  Header:
    magic            4 bytes "TPO3"
    version          uvarint (3)
    grid             uvarint (24)
    quant            uvarint (10 = 0.1u)
    flags            uvarint, bit 0 = has subset provenance
    string table     uvarint count, then that many strings.
                     Holds the shared vocabulary: sources values,
                     variant names, best_rule values. Icon names are
                     stored inline per icon (they are unique).
    sources          uvarint count, then per entry: key string-table
                     index (uvarint), value string-table index.
    [subset provenance, iff flags & 1]
                     source string-table index (uvarint),
                     full_icons, icons_requested, icons_included,
                     loops_included, loops_full (uvarints),
                     missing count (uvarint) + inline strings.
    loop table       uvarint count, then per loop:
                       n            uvarint (resample node count)
                       segcount     uvarint
                       verbs        ceil(segcount/4) bytes, 2 bits
                         per segment, low bits first
                         (0 = line, 1 = quad, 2 = cubic)
                       coords       zigzag varints: the start point
                         absolute (x, y), then every subsequent point
                         as a delta from the previous point. Points
                         per segment: line 1 (end), quad 2 (ctrl,
                         end), cubic 3 (c1, c2, end). The loop is
                         closed: the last segment ends at the start
                         point (stored as a delta like any other
                         point); the decoder drops the duplicated
                         closing point after flattening.
    icons            uvarint count, then per icon:
                       name         length-prefixed string
                       variant count uvarint
                       per variant:
                         name       string-table index (uvarint)
                         kind       1 byte (0 = master, 1 = coloring)
                         master:
                           surface count uvarint
                           per surface:
                             outer loop index (uvarint)
                             hole count (uvarint)
                             hole loop indices (uvarints)
                             depth (uvarint)
                           critical: 1 byte present flag (0/1); if 1:
                             flags 1 byte: bit0 has delta_max_u,
                               bit1 has delta_vis_u, bit2 has
                               delta_predicted_u
                             delta_max_u (zigzag varint x1000) if bit0
                             delta_vis_u (zigzag varint x1000) if bit1
                             delta_predicted_u (zigzag varint x1000)
                               if bit2
                             binding: 1 byte enum (BINDING table,
                               0xFF = escape + string-table index)
                             deaths: uvarint count, per death:
                               1 byte: low 3 bits kind (DEATH_KIND
                                 table, 7 = escape), bit3 has_surface,
                                 bit4 has_hole
                               [escape: string-table index uvarint]
                               surface uvarint if has_surface
                               hole uvarint if has_hole
                               size_px uvarint (x100)
                         coloring:
                           base variant name: string-table index
                           mode: 1 byte enum (MODE table, 0xFF escape)
                           wash_class: 1 byte enum (WASH_CLASS table,
                             0xFF escape)
                           best_rule: string-table index + 1 (0 = null)
                           holes: bitfield, ceil(h/8) bytes where h is
                             the base master's hole count (masters are
                             decoded before colorings, so h is known)
                           wash_geometry: 1 byte present flag; if 1:
                             loop count uvarint + loop indices
                           line_xor_rel: 1 byte present flag; if 1:
                             uvarint (x10000)

Enum tables (encoder and decoder share these; 0xFF/7 + a string-table
index escapes any value not in the table):
  BINDING    = ["gap", "hole", "none", "notch"]
  DEATH_KIND = ["merge", "hole", "island", "notch", "gap"]
  MODE       = ["hole-wash", "implied-closure", "plate", "mixed",
                "new-region"]
  WASH_CLASS = ["all-voids", "some-voids", "mixed", "new-region"]

Decoding a loop (the contract the JS decoder implements):
  1. Rebuild the segments from verbs + delta-decoded coords.
  2. Flatten each curve at 0.05u by de Casteljau subdivision
     (topology._flatten_quad / _flatten_cubic semantics: subdivide
     until every control point is within tol of its chord).
  3. Drop a duplicated closing point.
  4. Resample to n points with the corner-preserving resample
     (topology.resample_closed_corners, 30-degree corners,
     top-center start) — the same resample the v1 encoder ran, but
     with corners from the union of segment-join corners (analytic
     tangents) and wide-stencil flatten corners (sustained turns
     over +/- 3 grid steps), not adjacent-edge angles on the
     flatten.

Fidelity budget vs the original curves: quantization <=0.071u
(half a 0.1u grid diagonal) + flatten 0.05u + resample 0.05u, so
max deviation vs v2 renders is expected in the same 0.13-0.17u band
as v2's own 0.13-0.15u (measured in topology/validate_v3.py).

Re-encoding from SVG sources (not from the v1 models): the control
points are not recoverable from resampled polygons, so the encoder
re-runs convert -> union -> decompose and extracts the segments from
the union contours (contour_segments, mirroring
src/topology.flatten_contour's point-pen walk, including the
closing-segment type rule and the implied closing line). Critical
values and duotone mappings are merged from the same records as
encode_model.py, and the per-set inventories are reused verbatim.

Usage:
  .venv/bin/python topology/encode_v3.py [--sets lucide]
      [--quant 10] [--limit N] [--workers N]
Output: topology/model/<set>-model-v3.bin (+ size-v3-encode.json stats)
"""
import argparse
import re
import gzip
import json
import math
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pathops  # noqa: E402

from build_font import union_paths  # noqa: E402
from convert import convert_svg  # noqa: E402
from encode_model import (  # noqa: E402
    FLATTEN_U, MINI_SCALE, PHOSPHOR_SCALE,
    _lucide_critical, _read, decompose_with_fallback,
    encode_coloring_lucide, flatten_contour_fixed,
    heroicons_inventory, lucide_inventory, phosphor_inventory,
    phosphor_wash_mode, resample_loop, scale_path)
from optimize_model import compact_critical  # noqa: E402
import exact_path  # noqa: E402
from topology import _flatten_cubic, _flatten_quad  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(ROOT, "topology")
MODEL_DIR = os.path.join(TOPO_DIR, "model")

MAGIC = b"TPO3"
VERSION = 3
VERSION_EXACT = 4   # v3 + per-master exact path data and axes
VERSION_MORPHS = 5  # v4 + per-variant morphs (name + params) and point deltas (GR17)
FLAG_SUBSET = 1

BINDING = ["gap", "hole", "none", "notch"]
DEATH_KIND = ["merge", "hole", "island", "notch", "gap"]
MODE = ["hole-wash", "implied-closure", "plate", "mixed", "new-region"]
WASH_CLASS = ["all-voids", "some-voids", "mixed", "new-region"]
VERB_LINE, VERB_QUAD, VERB_CUBIC = 0, 1, 2
VERB_NAME = {VERB_LINE: "line", VERB_QUAD: "quad", VERB_CUBIC: "cubic"}
ESCAPE = 0xFF
DEATH_ESCAPE = 7

# Death kinds and their surface/hole presence in the shipped data
# (merge/gap: neither; hole: both; island/notch: surface only). The
# binary stores presence bits per death rather than assuming this,
# so a future kind with a different pattern still decodes.


# ---------------------------------------------------------------------------
# Varint codec
# ---------------------------------------------------------------------------

def encode_uvarint(n):
    """Unsigned LEB128."""
    if n < 0:
        raise ValueError(f"uvarint of negative {n}")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode_svarint(n):
    """Zigzag varint: 0 -> 0, -1 -> 1, 1 -> 2, -2 -> 3, ..."""
    return encode_uvarint((n << 1) if n >= 0 else ((-n << 1) - 1))


class Writer:
    """Byte accumulator with varint/string helpers."""

    def __init__(self):
        self.buf = bytearray()

    def raw(self, b):
        self.buf.extend(b)

    def u8(self, n):
        self.buf.append(n & 0xFF)

    def uvarint(self, n):
        self.buf.extend(encode_uvarint(n))

    def svarint(self, n):
        self.buf.extend(encode_svarint(n))

    def string(self, s):
        b = s.encode("utf-8")
        self.uvarint(len(b))
        self.buf.extend(b)

    def bytes(self):
        return bytes(self.buf)


class Reader:
    """Cursor over a bytes object with varint/string helpers."""

    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def eof(self):
        return self.pos >= len(self.data)

    def remaining(self):
        return len(self.data) - self.pos

    def raw(self, n):
        b = self.data[self.pos:self.pos + n]
        if len(b) != n:
            raise ValueError("unexpected end of v3 data")
        self.pos += n
        return b

    def u8(self):
        if self.pos >= len(self.data):
            raise ValueError("unexpected end of v3 data")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def uvarint(self):
        shift = 0
        result = 0
        while True:
            b = self.u8()
            result |= (b & 0x7F) << shift
            if not (b & 0x80):
                return result
            shift += 7
            if shift > 63:
                raise ValueError("uvarint too long")

    def svarint(self):
        n = self.uvarint()
        return (n >> 1) if (n & 1) == 0 else -((n >> 1) + 1)

    def string(self):
        n = self.uvarint()
        return self.raw(n).decode("utf-8")


# ---------------------------------------------------------------------------
# Segment extraction (mirrors src/topology.flatten_contour's walk)
# ---------------------------------------------------------------------------

def contour_segments(contour):
    """One pathops contour -> (start, segments).

    Segments are ("line", (end,)) / ("quad", (ctrl, end)) /
    ("cubic", (c1, c2, end)) with float coordinates, in contour
    order. The walk is flatten_contour's point-pen walk (via
    SegmentToPointPen, which resolves pathops' quirks: grouped
    qCurveTo calls, contours starting off-curve, implicit on-curve
    points), but it emits segments instead of flattening them.

    Two closing rules, both matching flatten_contour:
      * If the walk ends in an off-curve run, the closing segment
        ends at the start point with the start point's own
        point-pen type (the 2026-11-24 flatten fix: "curve" when
        the closing segment is cubic, not always "qcurve").
      * If the walk ends on an on-curve point != start, the closing
        segment is an implied LINE back to the start (closePath) —
        flatten_contour's polygon wraps to the start the same way.
        The line is appended explicitly here so the segment list
        is a closed loop on its own.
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
    contour.draw(rpen)
    collect = _CollectPointPen()
    spen = SegmentToPointPen(collect)
    for op, args in rpen.value:
        getattr(spen, op)(*args)
    if not collect.contours or not collect.contours[0]:
        return None, []
    pts = collect.contours[0]
    oncurve = ("move", "line", "curve", "qcurve")
    first_on = next((i for i, (_, t) in enumerate(pts) if t in oncurve),
                    None)
    if first_on is None:
        (x1, y1), _ = pts[-1]
        (x2, y2), _ = pts[0]
        start = ((x1 + x2) / 2, (y1 + y2) / 2)
        rest = pts
    else:
        start = pts[first_on][0]
        rest = pts[first_on + 1:] + pts[:first_on]
    segs = []
    cur = start
    j = 0
    while j < len(rest):
        pt, typ = rest[j]
        if typ == "line":
            segs.append((VERB_LINE, (pt,)))
            cur = pt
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
                end = start
                etyp = (pts[first_on][1] if first_on is not None
                        else "qcurve")
            if etyp == "curve" and len(offs) == 2:
                segs.append((VERB_CUBIC, (offs[0], offs[1], end)))
            else:
                prev = cur
                for k, o in enumerate(offs):
                    if k < len(offs) - 1:
                        nx, ny = offs[k + 1]
                        mid = ((o[0] + nx) / 2, (o[1] + ny) / 2)
                        segs.append((VERB_QUAD, (o, mid)))
                        prev = mid
                    else:
                        segs.append((VERB_QUAD, (o, end)))
            cur = end
        else:  # on-curve point with no preceding off-curves: degenerate
            segs.append((VERB_LINE, (pt,)))
            cur = pt
            j += 1
    if not segs:
        return start, segs
    # Implied closing line (see docstring).
    if abs(cur[0] - start[0]) > 1e-9 or abs(cur[1] - start[1]) > 1e-9:
        segs.append((VERB_LINE, (start,)))
    return start, segs


def _on_chord(px, py, ax, ay, bx, by):
    """Exact integer test: is P on the chord A-B (collinear + between)?"""
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    if cross != 0:
        return False
    dot = (px - ax) * (bx - ax) + (py - ay) * (by - ay)
    if dot < 0:
        return False
    ln2 = (bx - ax) ** 2 + (by - ay) ** 2
    return dot <= ln2


def quantize_loop(start, segments, quant):
    """Quantize a loop to the grid; drop degenerate segments; downgrade
    exactly-straight curves to lines.

    Returns (start_int, [(verb, ((x, y), ...)), ...]) with integer grid
    coordinates, or (None, None) if the loop collapses below 3 distinct
    points. Downgrading is geometrically exact (controls exactly on the
    chord in integer grid coords), so it changes no rendered point.
    """
    q = quant

    def qi(pt):
        return (int(round(pt[0] * q)), int(round(pt[1] * q)))

    s0 = qi(start)
    out = []
    cur = s0
    for verb, pts in segments:
        qpts = tuple(qi(p) for p in pts)
        end = qpts[-1]
        # Fully degenerate: every point (including the start) coincides.
        if all(p == cur for p in qpts):
            continue
        if verb == VERB_QUAD:
            (cx, cy), (ex, ey) = qpts
            if _on_chord(cx, cy, cur[0], cur[1], ex, ey):
                out.append((VERB_LINE, ((ex, ey),)))
            else:
                out.append((VERB_QUAD, qpts))
        elif verb == VERB_CUBIC:
            (c1x, c1y), (c2x, c2y), (ex, ey) = qpts
            if (_on_chord(c1x, c1y, cur[0], cur[1], ex, ey)
                    and _on_chord(c2x, c2y, cur[0], cur[1], ex, ey)):
                out.append((VERB_LINE, ((ex, ey),)))
            else:
                out.append((VERB_CUBIC, qpts))
        else:
            out.append((VERB_LINE, qpts))
        cur = end
    # A loop needs >= 3 distinct points to enclose area. (The union
    # sliver floor is 0.1u^2, so this should not trigger; counted in
    # stats if it does.)
    distinct = {s0}
    for _v, pts in out:
        distinct.update(pts)
    if len(distinct) < 3 or len(out) < 2:
        return None, None
    return s0, tuple(out)


# ---------------------------------------------------------------------------
# Loop decoding (Python reference — mirrors the JS decoder exactly)
# ---------------------------------------------------------------------------

def flatten_loop_segments_with_ends(start, segments, quant,
                                    tol=FLATTEN_U):
    """Flatten quantized segments to a polygon (float SVG units).

    De Casteljau subdivision via topology._flatten_quad/_flatten_cubic
    (the same helpers the encoder's flatten_contour uses), then drop a
    duplicated closing point. This is what the JS decoder does.

    Returns (poly, end_indices): end_indices[k] is the index into poly
    of segment k's endpoint — the join point between segments k and
    k+1. The closing join (last segment -> first) is the start point,
    index 0.
    """
    q = quant
    s0 = (start[0] / q, start[1] / q)
    out = [s0]
    cur = s0
    ends = []
    for verb, pts in segments:
        fp = [(p[0] / q, p[1] / q) for p in pts]
        if verb == VERB_LINE:
            out.append(fp[0])
            cur = fp[0]
        elif verb == VERB_QUAD:
            _flatten_quad(cur, fp[0], fp[1], tol, out)
            cur = fp[1]
        else:
            _flatten_cubic(cur, fp[0], fp[1], fp[2], tol, out)
            cur = fp[2]
        ends.append(len(out) - 1)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
        ends[-1] = 0
    return out, ends


def flatten_loop_segments(start, segments, quant, tol=FLATTEN_U):
    """Flatten quantized segments to a polygon (float SVG units)."""
    return flatten_loop_segments_with_ends(start, segments, quant,
                                           tol)[0]


def _seg_tangents(verb, start_pt, pts):
    """(start tangent, end tangent) of one segment, in integer grid
    units — angles are scale-invariant, so no need to divide by quant.
    A zero-length tangent falls back to the chord direction; a fully
    degenerate segment returns (None, None)."""
    if verb == VERB_LINE:
        (ex, ey), = pts
        t = (ex - start_pt[0], ey - start_pt[1])
        return (t, t) if t != (0, 0) else (None, None)
    if verb == VERB_QUAD:
        (cx, cy), (ex, ey) = pts
        chord = (ex - start_pt[0], ey - start_pt[1])
        st = (cx - start_pt[0], cy - start_pt[1])
        if st == (0, 0):
            st = chord
        et = (ex - cx, ey - cy)
        if et == (0, 0):
            et = chord
        if st == (0, 0) or et == (0, 0):
            return (None, None)
        return st, et
    (c1x, c1y), (c2x, c2y), (ex, ey) = pts
    chord = (ex - start_pt[0], ey - start_pt[1])
    st = (c1x - start_pt[0], c1y - start_pt[1])
    if st == (0, 0):
        st = (c2x - start_pt[0], c2y - start_pt[1])
    if st == (0, 0):
        st = chord
    et = (ex - c2x, ey - c2y)
    if et == (0, 0):
        et = (ex - c1x, ey - c1y)
    if et == (0, 0):
        et = chord
    if st == (0, 0) or et == (0, 0):
        return (None, None)
    return st, et


def segment_join_corners(start, segments, end_indices,
                         threshold_deg=30.0):
    """Flatten indices of the loop's sharp corners, detected at segment
    joins from the segments' analytic tangents — NOT from the flattened
    polygon.

    Why: the v1 corner detector runs on the flatten, where adjacent
    edges are ~0.1u long; 0.1u quantization noise then reads as
    >30-degree kinks at smooth curve joins (the virus outline hole: 32
    false corners on a circle, exactly n, so the resample pinned all of
    them and starved the even distribution — 0.70u deviation). Segment
    tangents are computed from control points ~1u apart, so the same
    noise is a few degrees and smooth joins stay smooth, while true
    corners (line joins, kinked curve joins) still exceed the 30-degree
    threshold. The JS decoder mirrors this exactly.

    Joins are only half the corner set: a sharp bend can sit INSIDE a
    segment (the pen-tool nib hole: each corner is the apex of a small
    rounding quad). Those come from stencil_corners; the decoder uses
    the union of the two.
    """
    m = len(segments)
    if m < 2:
        return []
    ends = [s[1][-1] for s in segments]
    starts = [start] + ends[:-1]
    tang = [_seg_tangents(verb, sp, pts)
            for (verb, pts), sp in zip(segments, starts)]
    out = []
    for j in range(m):
        nxt = (j + 1) % m
        t_end = tang[j][1] if tang[j] else None
        t_start = tang[nxt][0] if tang[nxt] else None
        if t_end is None or t_start is None:
            continue
        l1 = math.hypot(*t_end)
        l2 = math.hypot(*t_start)
        if l1 == 0 or l2 == 0:
            continue
        cos = max(-1.0, min(1.0, (t_end[0] * t_start[0]
                                  + t_end[1] * t_start[1]) / (l1 * l2)))
        if math.degrees(math.acos(cos)) > threshold_deg:
            out.append(end_indices[j])
    return sorted(set(out))


def stencil_corners(poly, cache, d, threshold_deg=30.0):
    """Flatten indices where the polygon turns sharply, measured over
    a fixed arc-length stencil (+/- d) instead of adjacent edges.

    The v1 corner detector measures the angle between ADJACENT flatten
    edges (~0.05-0.2u long); on the decoded (quantized) flatten that
    reads quantization wiggles as corners. The stencil measures the
    SUSTAINED turn: the angle between the chord from d behind the
    vertex and the chord to d ahead. A true corner (a quad apex, a
    kinked join) still turns >30 degrees over the stencil; a
    quantization wiggle (amplitude <=0.071u, reversing within ~0.2u)
    contributes only ~0.071/d radians (~14 degrees at d=0.3u) and a
    smooth curve contributes its curvature d/r — both below threshold
    for r >= ~1.5u. Very tight smooth curves (r < ~1u) can still trip
    it, but then either the false corners are few (pinning a few nodes
    on a tiny feature costs ~0.05u) or they exceed n and the resample
    falls back to even distribution, which is correct for a smooth
    curve. d is 3 grid steps (0.3u at quant=10), passed by the caller.
    """
    import bisect
    _lens, acc, total = cache
    m = len(poly)
    if m < 3 or total <= 0:
        return []
    d = min(d, total / 4.0)
    if d <= 0:
        return []

    def point_at(s):
        s %= total
        j = bisect.bisect_right(acc, s) - 1
        if j >= m:
            j = m - 1
        seg_len = acc[j + 1] - acc[j]
        t = 0.0 if seg_len == 0 else (s - acc[j]) / seg_len
        (x1, y1) = poly[j]
        (x2, y2) = poly[(j + 1) % m]
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    out = []
    for i, (x, y) in enumerate(poly):
        s = acc[i]
        bx, by = point_at(s - d)
        ax, ay = point_at(s + d)
        v1 = (x - bx, y - by)
        v2 = (ax - x, ay - y)
        l1 = math.hypot(*v1)
        l2 = math.hypot(*v2)
        if l1 == 0 or l2 == 0:
            continue
        cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1])
                            / (l1 * l2)))
        if math.degrees(math.acos(cos)) > threshold_deg:
            out.append(i)
    return out


def decode_loop_points(loop, quant):
    """(n, segments) loop record -> resampled point list (v1 shape).

    Flatten at 0.05u, then the corner-preserving resample to n with
    the top-center start — the v1 encoder's resample_loop, run on the
    decoded curves. Corners are the union of segment-join corners
    (analytic tangents — robust to quantization noise, which reads as
    false corners on the flatten's short edges) and wide-stencil
    flatten corners (sustained turns over +/- 3 grid steps — catches
    sharp bends inside a segment, like the pen-tool nib hole's quad
    apexes, which joins alone miss). Degenerate polygons (zero
    arclength, from a loop that quantized to a single point) return n
    copies of the point.
    """
    from encode_model import (_poly_cache,
                              _resample_closed_corners_fast,
                              top_center_start)
    n, (start, segments) = loop
    poly, ends = flatten_loop_segments_with_ends(start, segments, quant)
    if len(poly) < 3:
        return [[round(p[0], 2), round(p[1], 2)] for p in poly]
    cache = _poly_cache(poly)
    if cache[2] <= 0:
        return [[round(poly[0][0], 2), round(poly[0][1], 2)]] * n
    corners = sorted(set(segment_join_corners(start, segments, ends))
                     | set(stencil_corners(poly, cache, 3.0 / quant)))
    start_pt = top_center_start(poly)
    rs = _resample_closed_corners_fast(poly, n, start_pt, cache, corners)
    return [[round(x, 2), round(y, 2)] for x, y in rs]


# ---------------------------------------------------------------------------
# Master encoding (re-encode from the union, like encode_model.py)
# ---------------------------------------------------------------------------

class LocalLoops:
    """Per-icon loop list (worker-local). The assembler interns these
    into the global table and remaps the indices."""

    def __init__(self):
        self.loops = []  # (n, (start, segments)) with integer coords

    def add(self, n, start, segments):
        self.loops.append((n, (start, segments)))
        return len(self.loops) - 1


def encode_loop_from_contour(contour, quant, local, stats):
    """One union contour -> local loop-table index.

    n comes from the v1 encoder's resample_loop on the ORIGINAL
    (unquantized) flatten — the same n the v1 model stores — so the
    decoder's resample reproduces the v1 node count. Segments come
    from contour_segments, quantized + cleaned.
    """
    poly = flatten_contour_fixed(contour, FLATTEN_U)
    if len(poly) < 3:
        return None, "degenerate contour (flatten < 3 points)"
    _pts, n, err = resample_loop(poly)
    stats["max_resample_err"] = max(stats["max_resample_err"], err)
    start, segments = contour_segments(contour)
    if start is None or not segments:
        return None, "contour produced no segments"
    qstart, qsegs = quantize_loop(start, segments, quant)
    if qstart is None:
        stats["collapsed_loops"] = stats.get("collapsed_loops", 0) + 1
        return None, "loop collapsed below 3 points on quantization"
    stats["segments"] = stats.get("segments", 0) + len(qsegs)
    stats["ctrl_points"] = stats.get("ctrl_points", 0) + 1 + sum(
        len(s[1]) for s in qsegs)
    stats["resampled_nodes"] = stats.get("resampled_nodes", 0) + n
    return local.add(n, qstart, qsegs), None


def encode_master_from_union_v3(union, quant, local):
    """Encode one unioned pathops path as a v3 master (local refs).

    Returns (master, stats, error). master["critical"] is None here;
    callers merge critical values in. Mirrors
    encode_model.encode_master_from_union, with segments instead of
    resampled points.
    """
    stats = {"max_resample_err": 0.0, "nodes": [],
             "used_fallback": False, "fallback_kind": None,
             "segments": 0, "ctrl_points": 0, "resampled_nodes": 0}
    surfaces, problems, fallback_kind = decompose_with_fallback(union)
    if problems:
        return None, stats, "decomposition failed: " + "; ".join(problems)
    stats["used_fallback"] = fallback_kind is not None
    stats["fallback_kind"] = fallback_kind
    try:
        from topology import surfaces_to_path
        rebuilt = surfaces_to_path(union, surfaces)
        xor = pathops.op(union, rebuilt, pathops.PathOp.XOR)
        xor_area = abs(xor.area) if xor is not None and xor.bounds else 0.0
        xor_rel = xor_area / abs(union.area)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, stats, f"reconstruction check failed: {e}"
    if xor_rel > 0.001:
        return None, stats, (
            f"decomposition mismatch: rebuilt surfaces differ from the "
            f"union by {xor_rel:.4f} relative area")
    contours = list(union.contours)
    out_surfaces = []
    for s in surfaces:
        idx, err = encode_loop_from_contour(contours[s["outer"]], quant,
                                            local, stats)
        if err:
            return None, stats, f"outer loop: {err}"
        stats["nodes"].append(local.loops[idx][0])
        holes = []
        for h in s["holes"]:
            hidx, err = encode_loop_from_contour(contours[h], quant,
                                                 local, stats)
            if err:
                return None, stats, f"hole loop: {err}"
            stats["nodes"].append(local.loops[hidx][0])
            holes.append(hidx)
        out_surfaces.append({"outer": idx, "holes": holes,
                             "depth": s["depth"]})
    stats["area_union"] = round(abs(union.area), 3)
    stats["surface_count"] = len(out_surfaces)
    stats["total_holes"] = sum(len(s["holes"]) for s in out_surfaces)
    return {"surfaces": out_surfaces, "critical": None}, stats, None


def encode_master_from_svg_v3(svg_text, quant, local, scale=1.0):
    """convert -> scale -> union -> encode. Returns (master, stats, err)."""
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, {}, f"conversion failed: {e}"
    paths = [scale_path(p, scale) for p in conv["paths"]]
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        return None, {}, "conversion produced empty outlines"
    try:
        union, _dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        return None, {}, f"union failed: {e}"
    if union is None or union.bounds is None or union.area == 0:
        return None, {}, "union produced empty outlines"
    return encode_master_from_union_v3(union, quant, local)


def encode_wash_geometry_v3(wash_union, quant, local):
    """Decompose a wash union into v3 loops (local refs).

    Returns (wash_geometry, fill_ratio, max_err, error). Mirrors
    encode_model.encode_wash_geometry, with segments instead of
    resampled points.
    """
    from analyze_duotone import parea
    b = wash_union.bounds
    bbox_area = (b[2] - b[0]) * (b[3] - b[1])
    fill_ratio = parea(wash_union) / bbox_area if bbox_area else 0.0
    master, stats, err = encode_master_from_union_v3(wash_union, quant,
                                                      local)
    if err:
        return None, fill_ratio, 0.0, f"wash geometry: {err}"
    loops = []
    for s in master["surfaces"]:
        loops.append(s["outer"])
        loops.extend(s["holes"])
    return {"loops": loops}, fill_ratio, stats["max_resample_err"], None


def encode_coloring_phosphor_v3(name, rec, duo_svg_text, outline_master,
                                quant, local):
    """Phosphor duotone coloring with v3 wash geometry.

    Mirrors encode_model.encode_coloring_phosphor; only the wash
    geometry extraction differs (curve loops, local refs).
    """
    from analyze_phosphor import (region_from_els_scaled,
                                  split_duotone_phosphor)
    from encode_model import hole_bits_and_verify
    bits, err = hole_bits_and_verify(name, rec, outline_master)
    if err:
        return None, {}, err
    wc = rec["wash_class"]
    info = {"wash_geometry_loops": 0, "wash_fill_ratio": None,
            "wash_extraction_failed": False}
    coloring = {
        "base": "outline",
        "mode": None,
        "wash_class": wc,
        "best_rule": rec.get("best_rule"),
        "holes": bits,
        "wash_geometry": None,
        "line_xor_rel": rec.get("line_xor_rel"),
    }
    if wc in ("all-voids", "some-voids"):
        coloring["mode"] = "hole-wash"
        return coloring, info, None
    try:
        wash_els, _line_els, _info, root_attrs = \
            split_duotone_phosphor(duo_svg_text)
        wash = region_from_els_scaled(wash_els, root_attrs) \
            if wash_els else None
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        wash = None
        wash_err = f"wash split/convert failed: {e}"
    else:
        wash_err = None
        if wash is None or wash.bounds is None or wash.area == 0:
            wash_err = "wash region empty"
    if wash_err:
        coloring["mode"] = phosphor_wash_mode(wc, 0.0) \
            if wc == "mixed" else wc
        info["wash_extraction_failed"] = True
        info["wash_error"] = wash_err
        return coloring, info, None
    geometry, fill_ratio, max_err, geo_err = encode_wash_geometry_v3(
        wash, quant, local)
    info["wash_fill_ratio"] = round(fill_ratio, 3)
    if geo_err:
        coloring["mode"] = wc
        info["wash_extraction_failed"] = True
        info["wash_error"] = geo_err
        return coloring, info, None
    coloring["mode"] = phosphor_wash_mode(wc, fill_ratio)
    coloring["wash_geometry"] = geometry
    info["wash_geometry_loops"] = len(geometry["loops"])
    info["wash_max_resample_err"] = round(max_err, 4)
    return coloring, info, None


# ---------------------------------------------------------------------------
# Per-set jobs (mirror encode_model.py's jobs; local loop refs)
# ---------------------------------------------------------------------------

def _lucide_job(job):
    name, filled_names, duo_rec, topo_rec, quant = job
    local = LocalLoops()
    out = {"name": name, "icon": None, "loops": None, "failures": [],
           "stats": {}, "duotone": None}
    try:
        svg = _read(os.path.join(
            ROOT, "node_modules", "lucide-static", "icons", name + ".svg"))
    except OSError as e:
        out["failures"].append(f"outline: cannot read SVG: {e}")
        return out
    master, stats, err = encode_master_from_svg_v3(svg, quant, local)
    if err:
        out["failures"].append(f"outline: {err}")
        return out
    crit = _lucide_critical(topo_rec) if topo_rec else None
    master["critical"] = compact_critical(crit) if crit else None
    out["stats"]["outline"] = stats
    variants = {"outline": master}
    if name in filled_names:
        try:
            fsvg = _read(os.path.join(
                ROOT, "node_modules", "lucide-extended-static", "icons",
                name + "-filled.svg"))
        except OSError as e:
            out["failures"].append(f"filled: cannot read SVG: {e}")
        else:
            fmaster, fstats, ferr = encode_master_from_svg_v3(
                fsvg, quant, local)
            if ferr:
                out["failures"].append(f"filled: {ferr}")
            else:
                variants["filled"] = fmaster
                out["stats"]["filled"] = fstats
    if duo_rec is not None and duo_rec.get("ok"):
        coloring, cerr = encode_coloring_lucide(name, duo_rec, master)
        if cerr:
            out["failures"].append(f"duotone: {cerr}")
        else:
            variants["duotone"] = coloring
            out["duotone"] = {"mode": coloring["mode"],
                              "wash_class": coloring["wash_class"]}
    out["icon"] = {"variants": variants}
    out["loops"] = local.loops
    return out


def _phosphor_job(job):
    name, duo_rec, quant = job
    local = LocalLoops()
    out = {"name": name, "icon": None, "loops": None, "failures": [],
           "stats": {}, "duotone": None}
    reg_dir = os.path.join(ROOT, "node_modules", "@phosphor-icons",
                           "core", "assets", "regular")
    fil_dir = os.path.join(ROOT, "node_modules", "@phosphor-icons",
                           "core", "assets", "fill")
    duo_dir = os.path.join(ROOT, "node_modules", "@phosphor-icons",
                           "core", "assets", "duotone")
    try:
        svg = _read(os.path.join(reg_dir, name + ".svg"))
    except OSError as e:
        out["failures"].append(f"outline: cannot read SVG: {e}")
        return out
    master, stats, err = encode_master_from_svg_v3(svg, quant, local,
                                                   PHOSPHOR_SCALE)
    if err:
        out["failures"].append(f"outline: {err}")
        return out
    out["stats"]["outline"] = stats
    variants = {"outline": master}
    try:
        fsvg = _read(os.path.join(fil_dir, name + "-fill.svg"))
    except OSError as e:
        out["failures"].append(f"filled: cannot read SVG: {e}")
    else:
        fmaster, fstats, ferr = encode_master_from_svg_v3(
            fsvg, quant, local, PHOSPHOR_SCALE)
        if ferr:
            out["failures"].append(f"filled: {ferr}")
        else:
            variants["filled"] = fmaster
            out["stats"]["filled"] = fstats
    if duo_rec is not None and duo_rec.get("ok"):
        try:
            dsvg = _read(os.path.join(duo_dir, name + "-duotone.svg"))
        except OSError as e:
            out["failures"].append(f"duotone: cannot read SVG: {e}")
        else:
            coloring, info, cerr = encode_coloring_phosphor_v3(
                name, duo_rec, dsvg, master, quant, local)
            if cerr:
                out["failures"].append(f"duotone: {cerr}")
            else:
                variants["duotone"] = coloring
                out["duotone"] = {
                    "mode": coloring["mode"],
                    "wash_class": coloring["wash_class"],
                    "line_xor_rel": coloring["line_xor_rel"],
                    "wash_geometry_loops": info.get("wash_geometry_loops"),
                    "wash_extraction_failed": info.get(
                        "wash_extraction_failed", False),
                    "wash_error": info.get("wash_error"),
                }
    out["icon"] = {"variants": variants}
    out["loops"] = local.loops
    return out


def _heroicons_job(job):
    name, quant = job
    local = LocalLoops()
    out = {"name": name, "icon": None, "loops": None, "failures": [],
           "stats": {}}
    specs = [
        ("outline", os.path.join(ROOT, "node_modules", "heroicons",
                                 "24", "outline", name + ".svg"), 1.0),
        ("filled", os.path.join(ROOT, "node_modules", "heroicons",
                                "24", "solid", name + ".svg"), 1.0),
        ("solid-mini", os.path.join(ROOT, "node_modules", "heroicons",
                                    "20", "solid", name + ".svg"),
         MINI_SCALE),
    ]
    variants = {}
    for key, path, scale in specs:
        try:
            svg = _read(path)
        except OSError as e:
            out["failures"].append(f"{key}: cannot read SVG: {e}")
            continue
        master, stats, err = encode_master_from_svg_v3(svg, quant, local,
                                                       scale)
        if err:
            out["failures"].append(f"{key}: {err}")
            continue
        variants[key] = master
        out["stats"][key] = stats
    if "outline" not in variants:
        return out
    out["icon"] = {"variants": variants}
    out["loops"] = local.loops
    return out


def _structural_critical(svg_text, scale=1.0):
    """Critical values computed from the master's own structure.

    Same mapping author.py stores (src/critical.py critical_values +
    delta_predicted_u), so weight and optical size work for any set,
    not only for masters with a Lucide topology.json record.
    """
    from author import model_critical  # lazy: author imports this module's deps
    conv = convert_svg(svg_text)
    paths = [scale_path(p, scale) for p in conv["paths"]]
    union, _dropped = union_paths(paths)
    model, _raw, err = model_critical(union)
    return (compact_critical(model) if model else None), err


def _dir_job(job):
    """One icon from SVG directories: outline (+ filled) masters."""
    name, outline_dir, filled_dir, filled_suffix, quant = job
    local = LocalLoops()
    out = {"name": name, "icon": None, "loops": None, "failures": [],
           "stats": {}}
    specs = [("outline", os.path.join(outline_dir, name + ".svg"))]
    if filled_dir:
        specs.append(("filled", os.path.join(
            filled_dir, name + filled_suffix + ".svg")))
    variants = {}
    for key, path in specs:
        if key != "outline" and not os.path.exists(path):
            continue
        try:
            svg = _read(path)
        except OSError as e:
            out["failures"].append(f"{key}: cannot read SVG: {e}")
            continue
        master, stats, err = encode_master_from_svg_v3(svg, quant, local)
        if err:
            out["failures"].append(f"{key}: {err}")
            continue
        try:
            crit, cerr = _structural_critical(svg)
        except Exception as e:  # noqa: BLE001 - critical is optional
            crit, cerr = None, str(e)
        if cerr:
            out["failures"].append(f"{key}: critical values: {cerr}")
        master["critical"] = crit
        variants[key] = master
        out["stats"][key] = stats
    if "outline" not in variants:
        return out
    out["icon"] = {"variants": variants}
    out["loops"] = local.loops
    return out


def _remap_icon_loops(icon, remap):
    """Rewrite local loop indices in one icon to global indices."""
    for variant in icon.get("variants", {}).values():
        if not isinstance(variant, dict):
            continue
        for surface in variant.get("surfaces", []):
            surface["outer"] = remap[surface["outer"]]
            surface["holes"] = [remap[h] for h in surface["holes"]]
        wg = variant.get("wash_geometry")
        if isinstance(wg, dict) and isinstance(wg.get("loops"), list):
            wg["loops"] = [remap[r] for r in wg["loops"]]


def build_set_v3(set_name, quant, workers, names=None, dirs=None):
    """Encode one set into the v3 in-memory model.

    Returns (model, report) where model is a v2-shaped dict with
    version 3 and loops = [(n, (start, segments)), ...] (integer grid
    coords). Deterministic: icons assembled in sorted order, loops
    interned in encounter order.
    """
    report = {"failures": {}, "modes": {}, "wash_classes": {},
              "wash_extraction_failures": [], "max_resample_err": 0.0,
              "max_resample_err_icon": None, "variant_counts": {},
              "fallback_icons": [], "line_xor_gt_001": 0,
              "loops_total": 0, "loops_unique": 0,
              "segments_total": 0, "ctrl_points_total": 0,
              "resampled_nodes_total": 0, "collapsed_loops": 0}
    if set_name == "lucide":
        outline, filled, duo, topo = lucide_inventory()
        use = sorted(set(names)) if names else outline
        jobs = [(n, filled, duo.get(n), topo.get(n), quant) for n in use]
        fn = _lucide_job
        sources = {"outline": "lucide-static 1.77.0",
                   "filled": "lucide-extended (Lucide 1.73.0)",
                   "duotone": "lucide-extended (Lucide 1.73.0)"}
    elif set_name == "phosphor":
        names_all, _duo, _fil, duo = phosphor_inventory()
        use = sorted(set(names)) if names else names_all
        jobs = [(n, duo.get(n), quant) for n in use]
        fn = _phosphor_job
        from encode_model import _pkg_version
        ver = _pkg_version(os.path.join(ROOT, "node_modules",
                                        "@phosphor-icons", "core"))
        sources = {"outline": f"@phosphor-icons/core {ver} (regular)",
                   "filled": f"@phosphor-icons/core {ver} (fill)",
                   "duotone": f"@phosphor-icons/core {ver} (duotone)"}
    elif set_name == "heroicons":
        names_all, _s, _m = heroicons_inventory()
        use = sorted(set(names)) if names else names_all
        jobs = [(n, quant) for n in use]
        fn = _heroicons_job
        from encode_model import _pkg_version
        ver = _pkg_version(os.path.join(ROOT, "node_modules", "heroicons"))
        sources = {"outline": f"heroicons {ver} (24/outline)",
                   "filled": f"heroicons {ver} (24/solid)",
                   "solid-mini": f"heroicons {ver} (20/solid)"}
    elif set_name == "dir":
        outline_dir, filled_dir, filled_suffix = dirs
        names_all = sorted(f[:-4] for f in os.listdir(outline_dir)
                           if f.endswith(".svg"))
        use = sorted(set(names)) if names else names_all
        jobs = [(n, outline_dir, filled_dir, filled_suffix, quant)
                for n in use]
        fn = _dir_job
        sources = {"outline": os.path.basename(os.path.normpath(outline_dir))}
        if filled_dir:
            sources["filled"] = os.path.basename(os.path.normpath(filled_dir))
    else:
        raise ValueError(f"unknown set {set_name}")
    print(f"[{set_name}] encoding {len(jobs)} icons (v3) "
          f"with {workers} workers ...", flush=True)
    results = []
    with Pool(workers) as pool:
        for i, res in enumerate(pool.imap_unordered(fn, jobs, chunksize=8)):
            results.append(res)
            if (i + 1) % 500 == 0:
                print(f"  ... {i + 1}/{len(jobs)}", flush=True)
    results.sort(key=lambda r: r["name"])
    # Assemble in sorted order: intern loops deterministically.
    table = []
    index = {}
    icons = {}
    for res in results:
        name = res["name"]
        if res["failures"]:
            report["failures"][name] = res["failures"]
        if res["icon"] is None:
            continue
        remap = {}
        for li, loop in enumerate(res["loops"]):
            key = loop
            gi = index.get(key)
            if gi is None:
                gi = len(table)
                index[key] = gi
                table.append(loop)
            remap[li] = gi
        report["loops_total"] += len(res["loops"])
        _remap_icon_loops(res["icon"], remap)
        icons[name] = res["icon"]
        for vkey, st in res["stats"].items():
            report["variant_counts"][vkey] = \
                report["variant_counts"].get(vkey, 0) + 1
            if st.get("max_resample_err", 0) > report["max_resample_err"]:
                report["max_resample_err"] = st["max_resample_err"]
                report["max_resample_err_icon"] = f"{name}:{vkey}"
            if st.get("used_fallback"):
                report["fallback_icons"].append(
                    f"{name}:{vkey}({st.get('fallback_kind')})")
            report["segments_total"] += st.get("segments", 0)
            report["ctrl_points_total"] += st.get("ctrl_points", 0)
            report["resampled_nodes_total"] += st.get("resampled_nodes", 0)
            report["collapsed_loops"] += st.get("collapsed_loops", 0)
        if res.get("duotone"):
            d = res["duotone"]
            report["modes"][d["mode"]] = report["modes"].get(d["mode"], 0) + 1
            wc = d["wash_class"]
            report["wash_classes"][wc] = \
                report["wash_classes"].get(wc, 0) + 1
            report["variant_counts"]["duotone"] = \
                report["variant_counts"].get("duotone", 0) + 1
            if d.get("line_xor_rel") is not None \
                    and d["line_xor_rel"] > 0.01:
                report["line_xor_gt_001"] += 1
            if d.get("wash_extraction_failed"):
                report["wash_extraction_failures"].append(
                    (name, d.get("wash_error")))
    report["loops_unique"] = len(table)
    report["icons"] = len(icons)
    report["jobs"] = len(jobs)
    model = {"format": "topo-icon-model", "version": 3, "grid": 24,
             "quant": quant, "sources": sources,
             "loops": table, "icons": icons}
    return model, report


# ---------------------------------------------------------------------------
# Binary serialization
# ---------------------------------------------------------------------------

def _collect_strings(model, subset=None):
    """The shared string table: sources keys/values, variant names,
    best_rule values, and the subset source label. Sorted (deterministic).
    Icon names stay inline per icon record."""
    strings = {""}
    for k, v in (model.get("sources") or {}).items():
        strings.add(k)
        strings.add(v)
    for icon in model["icons"].values():
        for vname, v in icon["variants"].items():
            strings.add(vname)
            for name, params in (v.get("morphs") or []):
                strings.add(name)
                strings.update(params)
            if "surfaces" not in v:
                strings.add(v.get("base", "outline"))
                if v.get("best_rule") is not None:
                    strings.add(v["best_rule"])
                # Enum values not in the fixed tables go through the
                # escape hatch, so they must be in the table too.
                for val, table in ((v.get("mode"), MODE),
                                   (v.get("wash_class"), WASH_CLASS)):
                    if val is not None and val not in table:
                        strings.add(val)
            crit = v.get("critical") if "surfaces" in v else None
            if crit:
                b = crit.get("delta_binding")
                if b is not None and b not in BINDING:
                    strings.add(b)
                for d in crit.get("deaths") or []:
                    kind = d[0] if isinstance(d, list) else d.get("kind")
                    if kind not in DEATH_KIND:
                        strings.add(kind)
    if subset and subset.get("source"):
        strings.add(subset["source"])
    table = sorted(strings)
    return table, {s: i for i, s in enumerate(table)}


def _write_enum(w, value, table, str_index):
    if value is None:
        w.u8(ESCAPE)
        w.uvarint(str_index[""])
    elif value in table:
        w.u8(table.index(value))
    else:
        w.u8(ESCAPE)
        w.uvarint(str_index[value])


def _write_loop(w, loop):
    n, (start, segments) = loop
    w.uvarint(n)
    w.uvarint(len(segments))
    for i in range(0, len(segments), 4):
        b = 0
        for k, (verb, _pts) in enumerate(segments[i:i + 4]):
            b |= verb << (2 * k)
        w.u8(b)
    px, py = start
    w.svarint(px)
    w.svarint(py)
    for _verb, pts in segments:
        for (x, y) in pts:
            w.svarint(x - px)
            w.svarint(y - py)
            px, py = x, y


def _write_master(w, master, str_index, version=VERSION):
    surfaces = master["surfaces"]
    w.uvarint(len(surfaces))
    for s in surfaces:
        w.uvarint(s["outer"])
        w.uvarint(len(s["holes"]))
        for h in s["holes"]:
            w.uvarint(h)
        w.uvarint(s.get("depth", 0))
    _write_critical(w, master.get("critical"), str_index)
    if version >= VERSION_EXACT:
        _write_master_ext(w, master, str_index)


def _write_master_ext(w, master, str_index=None):
    """v4: exact source path data (GR1) and the master's axes; v5: the
    variant's morph list and point delta (GR17)."""
    exact = master.get("exact")
    axes = master.get("axes")
    roles = master.get("roles")
    morphs = master.get("morphs")
    delta = master.get("delta")
    w.u8((1 if exact else 0) | (2 if axes else 0) | (4 if roles else 0)
         | (8 if morphs else 0) | (16 if delta else 0))
    if exact:
        w.uvarint(len(exact))
        for p in exact:
            w.u8((1 if p.get("rule") == "evenodd" else 0)
                 | (2 if p.get("role") == "secondary" else 0))
            exact_path.encode_path(w, p["d"])
    if axes:
        w.uvarint(axes.get("weight") or 0)
        w.uvarint(axes.get("size") or 0)
    if roles:
        w.uvarint(len(roles))
        for role in roles:
            w.u8(1 if role == "secondary" else 0)
    if morphs:
        _write_morphs(w, morphs, str_index)
    if delta:
        w.uvarint(len(delta))
        w.raw(bytes(delta))


# v5 morph list: [[name, {param: value}], ...]. Names and parameter names
# are string-table indices; values are signed varints of value x 1000.


def _write_morphs(w, morphs, str_index):
    w.uvarint(len(morphs))
    for name, params in morphs:
        w.uvarint(str_index[name])
        w.uvarint(len(params))
        for k in sorted(params):
            w.uvarint(str_index[k])
            w.svarint(int(round(params[k] * 1000)))


def _read_morphs(r, strings):
    out = []
    for _ in range(r.uvarint()):
        name = strings[r.uvarint()]
        params = {}
        for _ in range(r.uvarint()):
            k = strings[r.uvarint()]
            params[k] = r.svarint() / 1000.0
        out.append([name, params])
    return out


def _write_critical(w, crit, str_index):
    if crit is None:
        w.u8(0)
        return
    w.u8(1)
    flags = 0
    if crit.get("delta_max_u") is not None:
        flags |= 1
    if crit.get("delta_vis_u") is not None:
        flags |= 2
    if crit.get("delta_predicted_u") is not None:
        flags |= 4
    w.u8(flags)
    if flags & 1:
        w.svarint(int(round(crit["delta_max_u"] * 1000)))
    if flags & 2:
        w.svarint(int(round(crit["delta_vis_u"] * 1000)))
    if flags & 4:
        w.svarint(int(round(crit["delta_predicted_u"] * 1000)))
    _write_enum(w, crit.get("delta_binding"), BINDING, str_index)
    deaths = crit.get("deaths") or []
    w.uvarint(len(deaths))
    for d in deaths:
        if isinstance(d, dict):
            kind, surface, hole = d.get("kind"), d.get("surface"), \
                d.get("hole")
            size_px = d.get("size_px")
        else:
            kind, surface, hole, size_px = d[0], d[1], d[2], d[3]
        b = 0
        if kind in DEATH_KIND:
            b |= DEATH_KIND.index(kind)
        else:
            b |= DEATH_ESCAPE
        if surface is not None:
            b |= 8
        if hole is not None:
            b |= 16
        w.u8(b)
        if kind not in DEATH_KIND:
            w.uvarint(str_index[kind])
        if surface is not None:
            w.uvarint(surface)
        if hole is not None:
            w.uvarint(hole)
        w.uvarint(int(round(size_px * 100)))


def _write_coloring(w, coloring, icon, str_index):
    base = coloring.get("base", "outline")
    w.uvarint(str_index[base])
    _write_enum(w, coloring.get("mode"), MODE, str_index)
    _write_enum(w, coloring.get("wash_class"), WASH_CLASS, str_index)
    rule = coloring.get("best_rule")
    w.uvarint(str_index[rule] + 1 if rule is not None else 0)
    bits = coloring.get("holes") or []
    base_master = icon["variants"].get(base)
    if base_master is not None and "surfaces" in base_master:
        h = sum(len(s["holes"]) for s in base_master["surfaces"])
    else:
        h = len(bits)
    for i in range((h + 7) // 8):
        b = 0
        for k in range(8):
            j = i * 8 + k
            if j < len(bits) and bits[j]:
                b |= 1 << k
        w.u8(b)
    wg = coloring.get("wash_geometry")
    loops = wg.get("loops") if isinstance(wg, dict) else None
    if loops:
        w.u8(1)
        w.uvarint(len(loops))
        for r in loops:
            w.uvarint(r)
    else:
        w.u8(0)
    lxr = coloring.get("line_xor_rel")
    if lxr is None:
        w.u8(0)
    else:
        w.u8(1)
        w.uvarint(int(round(lxr * 10000)))


def model_version(model):
    """5 when any master carries morphs or a point delta, 4 when any
    carries exact path data or axes, else 3."""
    for icon in model["icons"].values():
        for v in icon["variants"].values():
            if isinstance(v, dict) and (v.get("morphs") or v.get("delta")):
                return VERSION_MORPHS
    for icon in model["icons"].values():
        for v in icon["variants"].values():
            if isinstance(v, dict) and (v.get("exact") or v.get("axes") or v.get("roles")):
                return VERSION_EXACT
    return VERSION


def serialize_model(model, subset=None):
    """A v3 in-memory model (build_set_v3 / parse_model shape) -> bytes.

    subset: provenance dict (source, full_icons, icons_requested,
    icons_included, missing, loops_included, loops_full) or None.
    Masters are written before colorings within each icon — the
    decoder needs the base master's hole count to read a coloring's
    wash bitfield.
    """
    table, str_index = _collect_strings(model, subset)
    w = Writer()
    version = model_version(model)
    w.raw(MAGIC)
    w.uvarint(version)
    w.uvarint(model.get("grid", 24))
    w.uvarint(model.get("quant", 10))
    w.uvarint(FLAG_SUBSET if subset else 0)
    w.uvarint(len(table))
    for s in table:
        w.string(s)
    sources = model.get("sources") or {}
    w.uvarint(len(sources))
    for k in sorted(sources):
        w.uvarint(str_index[k])
        w.uvarint(str_index[sources[k]])
    if subset:
        w.uvarint(str_index[subset.get("source", "")])
        w.uvarint(subset.get("full_icons", 0))
        w.uvarint(subset.get("icons_requested", 0))
        w.uvarint(subset.get("icons_included", 0))
        w.uvarint(subset.get("loops_included", 0))
        w.uvarint(subset.get("loops_full", 0))
        missing = subset.get("missing", [])
        w.uvarint(len(missing))
        for name in missing:
            w.string(name)
    loops = model["loops"]
    w.uvarint(len(loops))
    for loop in loops:
        _write_loop(w, loop)
    icons = model["icons"]
    w.uvarint(len(icons))
    for name in sorted(icons):
        icon = icons[name]
        w.string(name)
        variants = icon["variants"]
        w.uvarint(len(variants))
        ordered = sorted(variants.items(),
                         key=lambda kv: 0 if "surfaces" in kv[1] else 1)
        for vname, v in ordered:
            w.uvarint(str_index[vname])
            if "surfaces" in v:
                w.u8(0)
                _write_master(w, v, str_index, version)
            else:
                w.u8(1)
                _write_coloring(w, v, icon, str_index)
    return w.bytes()


# ---------------------------------------------------------------------------
# Binary parsing (inverse of serialize_model)
# ---------------------------------------------------------------------------

def _read_enum(r, table, strings):
    b = r.u8()
    if b == ESCAPE:
        s = strings[r.uvarint()]
        return None if s == "" else s
    if b >= len(table):
        raise ValueError(f"enum byte {b} out of range for {table}")
    return table[b]


def _read_loop(r):
    n = r.uvarint()
    segcount = r.uvarint()
    verbs = []
    for _ in range((segcount + 3) // 4):
        b = r.u8()
        for k in range(4):
            if len(verbs) < segcount:
                verbs.append((b >> (2 * k)) & 3)
    x = r.svarint()
    y = r.svarint()
    start = (x, y)
    segments = []
    for verb in verbs:
        npts = {VERB_LINE: 1, VERB_QUAD: 2, VERB_CUBIC: 3}.get(verb)
        if npts is None:
            raise ValueError(f"unknown verb {verb} in v3 loop")
        pts = []
        for _ in range(npts):
            x += r.svarint()
            y += r.svarint()
            pts.append((x, y))
        segments.append((verb, tuple(pts)))
    return (n, (start, segments))


def _read_master(r, strings, version=VERSION):
    surfaces = []
    for _ in range(r.uvarint()):
        outer = r.uvarint()
        holes = [r.uvarint() for _ in range(r.uvarint())]
        depth = r.uvarint()
        surfaces.append({"outer": outer, "holes": holes, "depth": depth})
    critical = None
    if r.u8():
        flags = r.u8()
        crit = {}
        crit["delta_max_u"] = (r.svarint() / 1000.0 if flags & 1 else None)
        crit["delta_vis_u"] = (r.svarint() / 1000.0 if flags & 2 else None)
        crit["delta_predicted_u"] = (r.svarint() / 1000.0
                                     if flags & 4 else None)
        crit["delta_binding"] = _read_enum(r, BINDING, strings)
        deaths = []
        for _ in range(r.uvarint()):
            b = r.u8()
            kind_idx = b & 7
            if kind_idx == DEATH_ESCAPE:
                kind = strings[r.uvarint()]
            else:
                kind = DEATH_KIND[kind_idx]
            surface = r.uvarint() if (b & 8) else None
            hole = r.uvarint() if (b & 16) else None
            size_px = r.uvarint() / 100.0
            deaths.append([kind, surface, hole, size_px])
        crit["deaths"] = deaths
        critical = crit
    master = {"surfaces": surfaces, "critical": critical}
    if version >= VERSION_EXACT:
        ext = r.u8()
        if ext & 1:
            master["exact"] = []
            for _ in range(r.uvarint()):
                flags = r.u8()
                p = {"rule": "evenodd" if flags & 1 else "nonzero",
                     "d": exact_path.decode_path(r)}
                if flags & 2:
                    p["role"] = "secondary"
                master["exact"].append(p)
        if ext & 2:
            weight, size = r.uvarint(), r.uvarint()
            master["axes"] = {"weight": weight or None, "size": size or None}
        if ext & 4:
            master["roles"] = ["secondary" if r.u8() else "primary"
                               for _ in range(r.uvarint())]
        if ext & 8:
            master["morphs"] = _read_morphs(r, strings)
        if ext & 16:
            master["delta"] = list(r.raw(r.uvarint()))
    return master


def _read_coloring(r, strings, icon_variants):
    base = strings[r.uvarint()]
    mode = _read_enum(r, MODE, strings)
    wash_class = _read_enum(r, WASH_CLASS, strings)
    rule_idx = r.uvarint()
    best_rule = strings[rule_idx - 1] if rule_idx else None
    base_master = icon_variants.get(base)
    if base_master is None or "surfaces" not in base_master:
        raise ValueError(
            f"duotone base '{base}' not decoded before its coloring "
            "(v3 requires masters before colorings within an icon)")
    h = sum(len(s["holes"]) for s in base_master["surfaces"])
    bits = []
    for _ in range((h + 7) // 8):
        b = r.u8()
        for k in range(8):
            if len(bits) < h:
                bits.append(bool(b & (1 << k)))
    wash_geometry = None
    if r.u8():
        loops = [r.uvarint() for _ in range(r.uvarint())]
        wash_geometry = {"loops": loops}
    coloring = {"base": base, "mode": mode, "wash_class": wash_class,
                "best_rule": best_rule, "holes": bits,
                "wash_geometry": wash_geometry}
    if r.u8():
        coloring["line_xor_rel"] = r.uvarint() / 10000.0
    return coloring


def parse_model(data):
    """Parse v3 bytes -> the in-memory model shape (version 3, loops as
    (n, (start, segments)) tuples, critical deaths in compact array
    form like v2). Raises ValueError on malformed input."""
    r = Reader(data)
    if r.raw(4) != MAGIC:
        raise ValueError("not a v3 model (bad magic)")
    version = r.uvarint()
    if version not in (VERSION, VERSION_EXACT, VERSION_MORPHS):
        raise ValueError(f"unsupported v3 version {version}")
    grid = r.uvarint()
    quant = r.uvarint()
    flags = r.uvarint()
    strings = [r.string() for _ in range(r.uvarint())]
    sources = {}
    for _ in range(r.uvarint()):
        sources[strings[r.uvarint()]] = strings[r.uvarint()]
    subset = None
    if flags & FLAG_SUBSET:
        subset = {
            "source": strings[r.uvarint()],
            "full_icons": r.uvarint(),
            "icons_requested": r.uvarint(),
            "icons_included": r.uvarint(),
            "loops_included": r.uvarint(),
            "loops_full": r.uvarint(),
            "missing": [r.string() for _ in range(r.uvarint())],
        }
    loops = [_read_loop(r) for _ in range(r.uvarint())]
    icons = {}
    for _ in range(r.uvarint()):
        name = r.string()
        variants = {}
        for _ in range(r.uvarint()):
            vname = strings[r.uvarint()]
            kind = r.u8()
            if kind == 0:
                variants[vname] = _read_master(r, strings, version)
            elif kind == 1:
                variants[vname] = _read_coloring(r, strings, variants)
            else:
                raise ValueError(f"unknown variant kind {kind}")
        icons[name] = {"variants": variants}
    if not r.eof():
        raise ValueError(f"trailing {r.remaining()} bytes after v3 model")
    model = {"format": "topo-icon-model", "version": 3, "file_version": version, "grid": grid,
             "quant": quant, "sources": sources, "loops": loops,
             "icons": icons}
    if subset is not None:
        model["subset"] = subset
    return model


def decode_model_points(model):
    """A parsed v3 model -> v1-shape model (loops as resampled point
    lists). The Python mirror of the JS decoder's decodeModel."""
    quant = model.get("quant", 10)
    decoded = {}
    for idx, loop in enumerate(model["loops"]):
        decoded[idx] = decode_loop_points(loop, quant)

    def dec_master(master):
        return {
            "surfaces": [{
                "outer": decoded[s["outer"]],
                "holes": [decoded[h] for h in s["holes"]],
                "depth": s["depth"],
            } for s in master["surfaces"]],
            "critical": _expand_critical(master.get("critical")),
        }

    def dec_coloring(coloring):
        out = dict(coloring)
        wg = coloring.get("wash_geometry")
        if wg and wg.get("loops"):
            out["wash_geometry"] = {
                "loops": [decoded[i] for i in wg["loops"]]}
        return out

    icons = {}
    for name, icon in model["icons"].items():
        variants = {}
        for vname, v in icon["variants"].items():
            variants[vname] = dec_master(v) if "surfaces" in v \
                else dec_coloring(v)
        icons[name] = {"variants": variants}
    out = {"format": "topo-icon-model", "version": 1,
           "grid": model.get("grid", 24), "icons": icons}
    if model.get("sources"):
        out["sources"] = model["sources"]
    return out


def _expand_critical(critical):
    """Compact deaths [kind, surface, hole, size_px] -> v1 dict form."""
    if not critical:
        return None
    deaths = critical.get("deaths") or []
    out = {k: v for k, v in critical.items() if k != "deaths"}
    out["deaths"] = []
    for d in deaths:
        if isinstance(d, dict):
            out["deaths"].append(d)
            continue
        e = {"kind": d[0], "size_px": d[3]}
        if d[1] is not None:
            e["surface"] = d[1]
        if d[2] is not None:
            e["hole"] = d[2]
        out["deaths"].append(e)
    return out


# ---------------------------------------------------------------------------
# Subsetting (mirrors treeshake.build_subset, for v3 models)
# ---------------------------------------------------------------------------

def _collect_loop_refs_v3(subset_icons):
    for icon in subset_icons.values():
        for variant in icon.get("variants", {}).values():
            if not isinstance(variant, dict):
                continue
            for surface in variant.get("surfaces", []):
                if isinstance(surface.get("outer"), int):
                    yield surface["outer"]
                for hole in surface.get("holes", []):
                    if isinstance(hole, int):
                        yield hole
            wg = variant.get("wash_geometry")
            if isinstance(wg, dict):
                for ref in wg.get("loops", []):
                    if isinstance(ref, int):
                        yield ref


def build_subset_v3(model, wanted, source_label):
    """wanted: {icon name: None (all variants) | set(variants)}.
    Returns (subset_model, missing_names, notes) — the subset model
    is a v3 in-memory model ready for serialize_model with its
    provenance dict (returned as subset_model['subset'])."""
    import copy
    icons = model.get("icons", {})
    subset_icons = {}
    missing = []
    notes = []
    for name, variants in sorted(wanted.items()):
        icon = icons.get(name)
        if icon is None:
            missing.append(name)
            continue
        entry = copy.deepcopy(icon)
        if variants is not None:
            keep = set(variants)
            have = set(entry.get("variants", {}).keys())
            if "duotone" in keep and "duotone" in have:
                base = entry["variants"]["duotone"].get("base", "outline")
                if base in have:
                    keep.add(base)
            entry["variants"] = {
                v: entry["variants"][v]
                for v in sorted(keep)
                if v in entry["variants"]
            }
            if not entry["variants"] and have:
                entry["variants"] = copy.deepcopy(icon["variants"])
                notes.append(
                    f"{name}: none of the requested variants "
                    f"{sorted(keep)} are shipped; kept all "
                    f"{sorted(have)}")
            dropped = have - set(entry["variants"].keys())
            if dropped:
                notes.append(f"{name}: dropped variants {sorted(dropped)}")
        subset_icons[name] = entry
    table = model["loops"]
    used = sorted(set(_collect_loop_refs_v3(subset_icons)))
    remap = {old: new for new, old in enumerate(used)}
    for icon in subset_icons.values():
        _remap_icon_loops(icon, remap)
    notes.append(f"loops: kept {len(used)} of {len(table)} table entries")
    subset = {
        "format": model.get("format", "topo-icon-model"),
        "version": 3,
        "grid": model.get("grid", 24),
        "quant": model.get("quant", 10),
        "sources": model.get("sources", {}),
        "loops": [table[i] for i in used],
        "icons": subset_icons,
        "subset": {
            "source": source_label,
            "full_icons": len(icons),
            "icons_requested": len(wanted),
            "icons_included": len(subset_icons),
            "missing": missing,
            "loops_included": len(used),
            "loops_full": len(table),
        },
    }
    return subset, missing, notes


def serialize_subset_v3(subset_model):
    """Serialize a build_subset_v3 result (provenance included)."""
    subset = subset_model.get("subset")
    model = {k: v for k, v in subset_model.items() if k != "subset"}
    return serialize_model(model, subset=subset)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _gz(data):
    return len(gzip.compress(data, compresslevel=9))


def source_paths(path):
    """Exact path data of one source file: [{rule, d}] in paint order.

    Reads an SVG file (<path d fill-rule>) or a generated icon module
    (.js, JSX attributes d / fillRule). Geometry inside defs, clipPath or
    mask is skipped (GR2). Shapes other than <path> are not exact-stored:
    a file with them raises, so it is converted instead of copied.
    """
    text = open(path).read()
    text = re.sub(r"<(defs|clipPath|mask)\b.*?</\1>", "", text, flags=re.S)
    if path.endswith(".js"):
        body = text[text.index("<svg"):text.index("</svg>")]
    else:
        body = text
    if re.search(r"<(circle|rect|ellipse|line|polyline|polygon|use)\b", body):
        raise ValueError(f"{path}: non-path shapes; exact storage needs <path> only")
    out = []
    for m in re.finditer(r"<path\b(.*?)/?>", body, re.S):
        attrs = m.group(1)
        d = re.search(r"\bd=\"([^\"]+)\"", attrs)
        if not d:
            continue
        evenodd = re.search(r"(fill-rule|fillRule)=\"evenodd\"", attrs)
        out.append({"rule": "evenodd" if evenodd else "nonzero", "d": d.group(1)})
    if not out:
        raise ValueError(f"{path}: no path data")
    return out


def master_key(style, weight, size, anchor_weight, base_size=24):
    """Variant key for a master: the anchor is the bare style name."""
    key = style
    if weight != anchor_weight:
        key += f"@{weight}"
    if size != base_size:
        key += f"/{size}"
    return key


def encode_masters(args):
    """--masters mode: every authored master stored exactly (GR1).

    Manifest: {"anchor_weight": 500, "topology": "anchors" | "all" | "none",
               "icons": {name: [{"style", "weight", "size", "file"}, ...]}}
    Every master keeps its source path data. Topology (for generation and
    morphing) is stored for the anchor masters, for all masters, or for
    none ("none": GR17 morphs run on the exact paths). An entry may instead
    carry "morphs" ([[name, {param: value}]]) and a "delta" (hex bytes,
    topology/point-delta.js); then it ships no path (format v5).
    """
    import re as _re  # noqa: F401  (source_paths uses the module re)
    man = json.load(open(args.masters))
    anchor_weight = man.get("anchor_weight", 500)
    topo_all = man.get("topology", "anchors") == "all"
    topo_none = man.get("topology") == "none"   # GR17: morphs run on exact paths
    table, index, icons, failures = [], {}, {}, {}
    for name in sorted(man["icons"]):
        local = LocalLoops()
        variants = {}
        for m in man["icons"][name]:
            key = master_key(m["style"], m["weight"], m["size"], anchor_weight)
            master = {"surfaces": [], "critical": None}
            if not topo_none and (topo_all or (m["weight"] == anchor_weight and m["size"] == 24)):
                svg = m.get("svg") or m["file"]
                text = open(svg).read()
                enc, _stats, err = encode_master_from_svg_v3(text, args.quant, local, 24.0 / m["size"])
                if err:
                    failures.setdefault(name, []).append(f"{key}: {err}")
                else:
                    master = enc
                    try:
                        master["critical"], _ = _structural_critical(text, 24.0 / m["size"])
                    except Exception as e:  # noqa: BLE001
                        failures.setdefault(name, []).append(f"{key}: critical: {e}")
            if m.get("file") and not m.get("delta"):
                master["exact"] = source_paths(m["file"])
                for i in m.get("secondary_paths", []):
                    master["exact"][i]["role"] = "secondary"
            # GR17: a variant built from morphs (and a point delta) ships no path
            if m.get("morphs"):
                master["morphs"] = m["morphs"]
            if m.get("delta"):
                master["delta"] = list(bytes.fromhex(m["delta"]))
            master["axes"] = {"weight": m["weight"], "size": m["size"]}
            if m.get("secondary") and master["surfaces"]:
                # Duotone roles: surfaces (in decompose order) painted with
                # the secondary colour.
                sec = set(m["secondary"])
                master["roles"] = ["secondary" if i in sec else "primary"
                                   for i in range(len(master["surfaces"]))]
            variants[key] = master
        remap = {}
        for li, loop in enumerate(local.loops):
            gi = index.get(loop)
            if gi is None:
                gi = len(table)
                index[loop] = gi
                table.append(loop)
            remap[li] = gi
        icon = {"variants": variants}
        _remap_icon_loops(icon, remap)
        icons[name] = icon
    sources = {"masters": os.path.basename(args.masters)}
    # GR15: value axes are glyph metadata ({axis: {min, max, default,
    # anchors?, snap?, label?}}), kept in the model's key-value table as
    # "axes:<icon>" so docs, design tools and the runtime can list them.
    # GR17: set-level morph parameters (topology/modulate.js PARAMS overrides).
    if man.get("params"):
        sources["params"] = json.dumps(man["params"], sort_keys=True, separators=(",", ":"))
    for name, axes in (man.get("axes") or {}).items():
        sources["axes:" + name] = json.dumps(axes, sort_keys=True, separators=(",", ":"))
    model = {"format": "topo-icon-model", "version": 3, "grid": 24,
             "quant": args.quant, "sources": sources,
             "loops": table, "icons": icons}
    data = serialize_model(model)
    back = parse_model(data)
    for name, icon in icons.items():
        for key, v in icon["variants"].items():
            if not v.get("exact"):
                continue
            assert back["icons"][name]["variants"][key]["exact"] == [
                dict({"rule": p["rule"], "d": exact_path.detokenize(exact_path.tokenize(p["d"]))},
                     **({"role": p["role"]} if p.get("role") else {}))
                for p in v["exact"]], f"{name}/{key} exact round trip"
    out_path = args.out or os.path.join(MODEL_DIR, "masters-model-v4.bin")
    with open(out_path, "wb") as f:
        f.write(data)
    n = sum(len(ic["variants"]) for ic in icons.values())
    print(f"  {len(icons)} icons, {n} exact masters, raw {len(data):,} B, "
          f"gz {_gz(data):,} B -> {out_path}; failures: {len(failures)}", flush=True)
    return model


def encode_dir(args):
    """--svg-dir mode: one model from SVG directories; stats beside it."""
    names = args.names.split(",") if args.names else None
    model, report = build_set_v3(
        "dir", args.quant, args.workers, names,
        dirs=(args.svg_dir, args.filled_dir, args.filled_suffix))
    data = serialize_model(model)
    reparsed = parse_model(data)
    assert set(reparsed["icons"]) == set(model["icons"])
    out_path = args.out or os.path.join(MODEL_DIR, "custom-model-v3.bin")
    with open(out_path, "wb") as f:
        f.write(data)
    masters = [v for ic in model["icons"].values()
               for v in ic["variants"].values() if "surfaces" in v]
    with_crit = sum(1 for v in masters if v.get("critical"))
    stats = {"icons": len(model["icons"]), "masters": len(masters),
             "masters_with_critical": with_crit, "v3_raw": len(data),
             "v3_gz": _gz(data), "failures": report["failures"]}
    with open(os.path.splitext(out_path)[0] + "-stats.json", "w") as f:
        json.dump(stats, f, indent=1, sort_keys=True)
    print(f"  {len(model['icons'])} icons, {len(masters)} masters "
          f"({with_crit} with critical values), raw {len(data):,} B, "
          f"gz {_gz(data):,} B -> {out_path}", flush=True)
    return model, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="lucide",
                    help="comma-separated sets (default: lucide)")
    ap.add_argument("--quant", type=int, default=10,
                    help="coordinate grid: 10 = 0.1u (default), 100 = 0.01u")
    ap.add_argument("--limit", type=int, default=None,
                    help="only the first N icons (alphabetical) per set")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--names", default=None,
                    help="comma-separated icon names (overrides --limit)")
    ap.add_argument("--svg-dir", default=None,
                    help="encode every <name>.svg in this directory as an "
                         "outline master (any icon set), with critical "
                         "values computed from structure")
    ap.add_argument("--filled-dir", default=None,
                    help="with --svg-dir: filled masters, matched by name")
    ap.add_argument("--filled-suffix", default="",
                    help="with --filled-dir: file-name suffix before .svg")
    ap.add_argument("--out", default=None,
                    help="with --svg-dir: output .bin (default "
                         "topology/model/custom-model-v3.bin)")
    ap.add_argument("--masters", default=None,
                    help="manifest JSON of authored masters, stored exactly (GR1)")
    args = ap.parse_args()

    if args.masters:
        encode_masters(args)
        return
    if args.svg_dir:
        encode_dir(args)
        return

    all_stats = {"quant": args.quant, "sets": {}}
    for set_name in args.sets.split(","):
        set_name = set_name.strip()
        names = args.names.split(",") if args.names else None
        if names is None and args.limit:
            # Resolve the first N alphabetical names from the inventory.
            if set_name == "lucide":
                names = lucide_inventory()[0][:args.limit]
            elif set_name == "phosphor":
                names = phosphor_inventory()[0][:args.limit]
            else:
                names = heroicons_inventory()[0][:args.limit]
        model, report = build_set_v3(set_name, args.quant, args.workers,
                                     names)
        data = serialize_model(model)
        # Round-trip check: parse must reproduce the model exactly
        # (loop table + icon structure; critical floats within the
        # quantization grid).
        reparsed = parse_model(data)
        assert len(reparsed["loops"]) == len(model["loops"])
        assert set(reparsed["icons"]) == set(model["icons"])
        out_path = os.path.join(MODEL_DIR, f"{set_name}-model-v3.bin")
        with open(out_path, "wb") as f:
            f.write(data)
        v2_path = os.path.join(MODEL_DIR, f"{set_name}-model-opt.json")
        v2_raw = v2_gz = None
        full_run = names is None
        if full_run and os.path.exists(v2_path):
            with open(v2_path, "rb") as f:
                v2_data = f.read()
            v2_raw, v2_gz = len(v2_data), _gz(v2_data)
        st = dict(report)
        st.update({
            "icons": len(model["icons"]),
            "v3_raw": len(data),
            "v3_gz": _gz(data),
            "v2_raw": v2_raw,
            "v2_gz": v2_gz,
            "v3_gz_per_icon": round(_gz(data) / max(1, len(model["icons"])), 1),
            "ctrl_points_per_loop": round(
                report["ctrl_points_total"] / max(1, report["loops_total"]), 2),
            "resampled_nodes_per_loop": round(
                report["resampled_nodes_total"]
                / max(1, report["loops_total"]), 2),
        })
        all_stats["sets"][set_name] = st
        print(f"  {set_name}: {len(model['icons'])} icons, "
              f"{report['loops_total']} loops -> {len(model['loops'])} unique, "
              f"raw {len(data):,} B, gz {_gz(data):,} B "
              f"({_gz(data) / v2_gz:.2f}x v2 gz)" if v2_gz else
              f"  {set_name}: {len(model['icons'])} icons, raw {len(data):,} B, "
              f"gz {_gz(data):,} B", flush=True)
        print(f"    ctrl pts/loop {st['ctrl_points_per_loop']} vs "
              f"resampled nodes/loop {st['resampled_nodes_per_loop']}; "
              f"failures: {len(report['failures'])}", flush=True)

    out_path = os.path.join(TOPO_DIR, "size-v3-encode.json")
    with open(out_path, "w") as f:
        json.dump(all_stats, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
