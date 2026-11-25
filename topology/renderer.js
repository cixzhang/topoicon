/* TopoIcon renderer — the single rendering path for the topological icon
 * format (TOPOLOGY.md, EXPECTATIONS.md #17).
 *
 *   SVGIcon({variant, icon, weight, size, transform, colors}) -> result
 *
 * The pipeline treats weight/size as DATA TRANSFORMS, in this order:
 *   (a) select master (outline/filled geometry) or coloring (duotone =
 *       base master + region coloring)
 *   (b) weight: polygon offset by total delta = weight prop +
 *       size-compensation delta (critical.delta_predicted_u when size < 24),
 *       clamped by the critical caps (delta_max_u hard, delta_vis_u at
 *       small sizes). Miter-join offsetter, no boolean cleanup — see
 *       LIMITATIONS below.
 *   (c) size (opsz): omit features whose critical.deaths entry has
 *       size_px > requested size (dead holes omitted; dead island surfaces
 *       omitted). Gap/notch deaths are NOT applied — merging/closing needs
 *       a boolean engine; they are reported in warnings.
 *   (d) matrix: optional affine transform [a,b,c,d,e,f] (SVG convention)
 *       applied to all points after weight/size. Any invertible affine
 *       matrix is topology-preserving. Degenerate matrices (|det| < 1e-6)
 *       are REJECTED with a RangeError.
 *   (e) emit SVG: one <path> per color layer, fill-rule="evenodd".
 *       Duotone wash paths drawn UNDER the ink paths.
 *
 * Missing critical (null) means NO weight/size transforms: the full master
 * is rendered (matrix still applies). This is the state of filled masters
 * in the sample model.
 *
 * Missing variant: a requested outline/filled/duotone variant the icon
 * does not ship falls back to outline, and the fallback is reported in
 * the returned `warnings` array (no throw). An unknown variant NAME
 * (not one of the three) throws. An icon with no usable master at all
 * throws.
 *
 * LIMITATIONS (stated honestly):
 * - The offsetter is a miter-join polygon offsetter with spur-removal
 *   cleanup, NOT a full boolean engine. At concave notches narrower
 *   than 2*delta the raw miter offset self-intersects; the cleanup
 *   drops the folded spur so the boundary cuts across the notch mouth
 *   the way a true offset does (validated against pathops below).
 *   Genuine topology changes under offset (a hole dying, two surfaces
 *   merging, a notch enclosing a new hole) cannot be represented by
 *   offsetting loops in place — they are guarded by the critical caps
 *   (delta_max_u), and the renderer falls back toward delta 0 (halving,
 *   up to 6 tries) rather than emitting broken geometry; the applied
 *   delta is always reported.
 * - Round joins are NOT reproduced: the Python reference
 *   (src/convert.py offset_path) uses ROUND_JOIN; this offsetter uses
 *   miter joins with a miter limit of 4. On Lucide-style round-join
 *   outlines the difference is small (convex corners gain a point
 *   instead of an arc); see the validation note in the handoff.
 * - Gap/notch opsz deaths are reported, not applied (no boolean engine).
 *
 * Dependency-free: no imports. Works in a browser (global SVGIcon) and
 * in Node (module.exports). Coordinate space: SVG units on the 24u grid,
 * y-down, as stored in the model.
 *
 * FORMAT VERSIONS: v1 models store loops inline as [[x, y], ...] point
 * arrays. v2 models (topology/optimize_model.py) store loops once in a
 * global `loops` table — Douglas-Peucker simplified at 0.05u, quantized
 * to the model's `quant` grid (10 = 0.1u), delta-encoded as integer
 * sequences — and surfaces reference them by index; `critical.deaths`
 * entries are compact arrays [kind, surface, hole, size_px]. v3 models
 * (topology/encode_v3.py) are BINARY (magic "TPO3"): the same loop
 * table idea, but loops are stored as Bezier segments (line/quad/cubic
 * + control points) with varint deltas, and the decoder
 * (topology/v3-decoder.js, TopoV3) flattens + resamples them back to
 * v1-shaped loops. The decoder below (decodeModel / decodeIcon /
 * decodeMaster) restores the v1 shape, so the whole pipeline below runs
 * on v1-shaped masters regardless of the input version. SVGIcon accepts
 * the v2 loop table directly via opts.model (the v2 model object) or
 * opts.loops + opts.quant, and decodes the selected master on the fly;
 * v3 models (bytes or a TopoV3.parse result) are decoded the same way
 * via TopoV3.decodeIcon; v1 icons render exactly as before with no
 * extra options.
 */
(function (global) {
  'use strict';

  var GRID = 24;
  var DEFAULT_INK = 'currentColor';  // follows text color and forced colors
  var DEFAULT_WASH = '#2563eb';
  var DEFAULT_WASH_OPACITY = 0.45;
  var DET_EPS = 1e-6;        // |det| below this: degenerate matrix, rejected
  var MITER_LIMIT = 4;       // max miter length, in units of |delta|
  var CAP_MARGIN = 0.98;     // stay 2% inside the topology cap
  var DEG_AREA = 1e-6;       // loops smaller than this are dropped on emit
  // NOTE: there is deliberately no variant whitelist. The variant
  // vocabulary is per-set: 'outline' | 'filled' | 'duotone' are the
  // known ones (duotone takes the coloring path), but any other variant
  // the icon ships — e.g. Heroicons' 'solid-mini' — renders as a plain
  // master, exactly like 'filled'. A variant the icon does not ship
  // falls back to outline with a warning (see (a) in SVGIcon).

  // ------------------------------------------------------------------
  // Small geometry helpers (loops are [[x, y], ...], closed, no
  // duplicated closing point — a duplicated closing point is tolerated).
  // ------------------------------------------------------------------

  function signedArea(poly) {
    // Surveyor form, as in build_demo_data.py: negative = clockwise on
    // screen (y-down), which is the winding of outer loops in the model.
    var a = 0;
    for (var i = 0; i < poly.length; i++) {
      var p = poly[i], q = poly[(i + 1) % poly.length];
      a += (q[0] - p[0]) * (q[1] + p[1]);
    }
    return a / 2;
  }

  function loopArea(poly) { return Math.abs(signedArea(poly)); }

  function inkArea(master) {
    // Total ink area: sum over surfaces of |outer| - sum |holes|.
    var total = 0;
    master.surfaces.forEach(function (s) {
      total += loopArea(s.outer);
      s.holes.forEach(function (h) { total -= loopArea(h); });
    });
    return total;
  }

  function centroid(poly) {
    var x = 0, y = 0;
    for (var i = 0; i < poly.length; i++) { x += poly[i][0]; y += poly[i][1]; }
    return [x / poly.length, y / poly.length];
  }

  function cleanLoop(loop) {
    // Drop consecutive duplicates and a duplicated closing point.
    var out = [];
    for (var i = 0; i < loop.length; i++) {
      var p = loop[i];
      var q = out[out.length - 1];
      if (!q || Math.abs(p[0] - q[0]) > 1e-9 || Math.abs(p[1] - q[1]) > 1e-9) {
        out.push([p[0], p[1]]);
      }
    }
    if (out.length > 1) {
      var f = out[0], l = out[out.length - 1];
      if (Math.abs(f[0] - l[0]) <= 1e-9 && Math.abs(f[1] - l[1]) <= 1e-9) {
        out.pop();
      }
    }
    return out;
  }

  function cloneLoop(loop) {
    return loop.map(function (p) { return [p[0], p[1]]; });
  }

  function cloneMaster(master) {
    return {
      surfaces: master.surfaces.map(function (s) {
        var c = { outer: cloneLoop(s.outer),
                  holes: s.holes.map(cloneLoop) };
        if (s.depth !== undefined) c.depth = s.depth;
        if (s.opacity !== undefined) c.opacity = s.opacity;
        return c;
      }),
      critical: master.critical || null
    };
  }

  // ------------------------------------------------------------------
  // Format v2 decoding (topology/optimize_model.py).
  //
  // v2 stores loops once in a model-level `loops` table: each entry is
  // a flat delta-encoded integer array [x0, y0, dx1, dy1, ...] on the
  // model's `quant` grid (10 = 0.1u), and surfaces reference entries
  // by index (outer: <int>, holes: [<int>, ...]). `critical.deaths`
  // entries are compact arrays [kind, surface, hole, size_px] (surface
  // / hole null when absent); `depth` is omitted when 0. Duotone
  // `wash_geometry.loops` holds table indices the same way.
  //
  // The decoders below restore the v1 shape, so the pipeline runs on
  // v1-shaped masters regardless of input version. v1 input passes
  // through unchanged (loops are arrays of points, deaths are objects,
  // so detection is by shape, not by a version flag on the icon).
  // A v2 icon decoded without its loop table throws a clear TypeError.
  // ------------------------------------------------------------------

  function decodeLoop(delta, quant) {
    // Flat delta ints -> [[x, y], ...] in SVG units.
    var q = quant || 10;
    var pts = [[delta[0] / q, delta[1] / q]];
    var x = delta[0], y = delta[1];
    for (var i = 2; i + 1 < delta.length; i += 2) {
      x += delta[i];
      y += delta[i + 1];
      pts.push([x / q, y / q]);
    }
    return pts;
  }

  function resolveLoop(loopOrRef, loops, quant) {
    if (typeof loopOrRef === 'number') {
      if (!loops) {
        throw new TypeError(
          'optimized (v2) icon data references loop table entry '
          + loopOrRef + ' but no loop table was given: pass opts.model '
          + '(the v2 model) or opts.loops to SVGIcon, or decode the icon '
          + 'first with TopoRenderer.decodeIcon');
      }
      var entry = loops[loopOrRef];
      if (!entry) {
        throw new RangeError(
          'loop table entry ' + loopOrRef + ' does not exist (table has '
          + loops.length + ' entries)');
      }
      return decodeLoop(entry, quant);
    }
    return cloneLoop(loopOrRef);
  }

  function decodeCritical(critical) {
    if (!critical) return null;
    var deaths = critical.deaths;
    if (!Array.isArray(deaths) || !deaths.length
        || !Array.isArray(deaths[0])) {
      return critical; // v1 shape already (or no deaths): pass through
    }
    // Compact form: [kind, surface, hole, size_px] per death.
    // (width_u and the merge-death `surfaces` list are not stored in
    // v2 — the renderer never reads them.)
    var out = {};
    Object.keys(critical).forEach(function (k) {
      if (k !== 'deaths') out[k] = critical[k];
    });
    out.deaths = deaths.map(function (d) {
      var e = { kind: d[0], size_px: d[3] };
      if (typeof d[1] === 'number') e.surface = d[1];
      if (typeof d[2] === 'number') e.hole = d[2];
      return e;
    });
    return out;
  }

  function decodeMaster(master, loops, quant) {
    // v1-shaped master out, for a v1 or v2 master in. Always returns a
    // fresh object (safe to mutate); v1 input is cloned, not aliased.
    return {
      surfaces: master.surfaces.map(function (s) {
        var c = { outer: resolveLoop(s.outer, loops, quant),
                  holes: s.holes.map(function (h) {
                    return resolveLoop(h, loops, quant);
                  }) };
        if (s.depth !== undefined) c.depth = s.depth;
        if (s.opacity !== undefined) c.opacity = s.opacity;
        return c;
      }),
      critical: decodeCritical(master.critical || null)
    };
  }

  function decodeColoring(coloring, loops, quant) {
    if (!coloring) return coloring;
    var wg = coloring.wash_geometry;
    if (!wg) return coloring;
    var raw = (wg && !Array.isArray(wg) && Array.isArray(wg.loops))
      ? wg.loops : wg;
    if (!Array.isArray(raw) || !raw.length
        || typeof raw[0] !== 'number') {
      return coloring; // v1 shape already: loops are point arrays
    }
    var out = {};
    Object.keys(coloring).forEach(function (k) { out[k] = coloring[k]; });
    out.wash_geometry = {
      loops: raw.map(function (ref) {
        return resolveLoop(ref, loops, quant);
      })
    };
    return out;
  }

  function decodeIcon(icon, loops, quant) {
    // One icon's data ({variants} or a bare variants map) -> v1 shape.
    // `loops`/`quant` are the v2 model's table/grid; v1 icons ignore
    // them. Returns a fresh object.
    var variants = icon.variants || icon;
    var out = {};
    Object.keys(variants).forEach(function (name) {
      var v = variants[name];
      out[name] = (v && Array.isArray(v.surfaces))
        ? decodeMaster(v, loops, quant)
        : decodeColoring(v, loops, quant);
    });
    return icon.variants ? { variants: out } : out;
  }

  function decodeModel(model) {
    // Whole-model decode: v3 bytes / v3 object / v2 -> v1 shape
    // (fresh object, version 1, no loop table). v1 input (or anything
    // without version 2/3) is returned unchanged.
    if (!model) return model;
    if (isV3Bytes(model)) return resolveV3().decode(model);
    if (model.version === 3) return resolveV3().decodeModel(model);
    if (model.version !== 2) return model;
    var loops = model.loops || [];
    var quant = model.quant || 10;
    var icons = {};
    Object.keys(model.icons || {}).forEach(function (name) {
      icons[name] = decodeIcon(model.icons[name], loops, quant);
    });
    var out = { format: model.format || 'topo-icon-model', version: 1,
                grid: model.grid || GRID, icons: icons };
    if (model.sources) out.sources = model.sources;
    return out;
  }

  // ------------------------------------------------------------------
  // Format v3 decoding (topology/encode_v3.py + v3-decoder.js).
  //
  // v3 models are binary (magic "TPO3"): loops are Bezier segments in
  // a global table, and the decoder (TopoV3) flattens + resamples them
  // to v1-shaped loops. This module stays dependency-free: the v3
  // decoder is resolved lazily — require('./v3-decoder') in Node, or
  // the global TopoV3 in the browser (load v3-decoder.js before
  // renderer.js). A v3 input without the decoder throws a clear error
  // naming the fix; v1/v2 inputs never touch this path.
  // ------------------------------------------------------------------

  var V3_MAGIC = [0x54, 0x50, 0x4F, 0x33]; // "TPO3"
  var _v3 = null;

  function isV3Bytes(input) {
    var bytes = null;
    if (typeof Uint8Array !== 'undefined'
        && input instanceof Uint8Array) {
      bytes = input;
    } else if (typeof ArrayBuffer !== 'undefined'
               && input instanceof ArrayBuffer) {
      bytes = new Uint8Array(input);
    }
    if (!bytes || bytes.length < 4) return false;
    for (var i = 0; i < 4; i++) {
      if (bytes[i] !== V3_MAGIC[i]) return false;
    }
    return true;
  }

  function resolveV3() {
    if (_v3) return _v3;
    if (typeof require === 'function') {
      try { _v3 = require('./v3-decoder'); } catch (e) { /* fall through */ }
    }
    if (!_v3 && global.TopoV3) _v3 = global.TopoV3;
    if (!_v3) {
      throw new Error('v3 model needs topology/v3-decoder.js: load it '
        + 'before renderer.js in the browser, or require it in Node');
    }
    return _v3;
  }

  // ------------------------------------------------------------------
  // Miter-join polygon offsetter.
  //
  // offsetLoop(loop, delta): offset a closed loop by delta along its own
  // outward normal (outward = away from the loop's interior, derived from
  // the loop's winding, so the caller need not know the winding).
  // Returns the offset loop, or null if it collapses (< 3 points or
  // ~zero area). delta = 0 returns a clean copy, untouched.
  //
  // Callers pass +delta for outer loops and -delta for hole loops: a
  // hole loop's outward normal points into the ink, so -delta moves the
  // boundary toward the void centre and the hole shrinks as weight grows.
  //
  // Large deltas are applied in steps of at most OFFSET_STEP (0.25u):
  // a single big miter offset folds badly at concave features and
  // converges poorly near collapse (a hole eroded to within 2% of its
  // inradius kept a 5.3u^2 remnant where pathops leaves 0.08u^2).
  // Stepping erodes progressively, the way a level set would, and the
  // cleanup trims each small step correctly. For convex corners and
  // smooth curves the stepped result equals the single-step result
  // (the miter construction is linear along a fixed bisector).
  var OFFSET_STEP = 0.25;

  function offsetLoop(loop, delta) {
    if (delta === 0) return cleanLoop(loop);
    var steps = Math.max(1, Math.ceil(Math.abs(delta) / OFFSET_STEP));
    var step = delta / steps;
    var cur = loop;
    for (var i = 0; i < steps; i++) {
      cur = offsetLoopSingle(cur, step);
      if (!cur) return null;
    }
    return cur;
  }

  function offsetLoopSingle(loop, delta) {
    var pts = cleanLoop(loop);
    if (pts.length < 3) return null;
    if (delta === 0) return pts;
    var n = pts.length;
    var area = signedArea(pts);
    if (Math.abs(area) < 1e-12) return null;
    // Outward normal per edge. Surveyor area < 0 means clockwise on
    // screen, interior on the right of each directed edge, so outward is
    // the left normal (dy, -dx) in y-down coords; area > 0 is the reverse.
    var sgn = area < 0 ? 1 : -1;
    var normals = [];
    for (var i = 0; i < n; i++) {
      var a = pts[i], b = pts[(i + 1) % n];
      var dx = b[0] - a[0], dy = b[1] - a[1];
      var len = Math.hypot(dx, dy);
      if (len < 1e-12) { normals.push(null); continue; }
      // Left normal (dy, -dx) / len, times sgn.
      normals.push([sgn * dy / len, -sgn * dx / len]);
    }
    var out = [];
    var maxMiter = MITER_LIMIT * Math.abs(delta);
    for (var j = 0; j < n; j++) {
      var p = pts[j];
      var nPrev = normals[(j - 1 + n) % n];
      var nNext = normals[j];
      if (!nPrev || !nNext) { out.push([p[0], p[1]]); continue; }
      // Offset lines: L1 through pts[j-1] + delta*nPrev, direction
      // ePrev; L2 through p + delta*nNext, direction eNext. Intersect.
      var pPrev = pts[(j - 1 + n) % n];
      var e1x = p[0] - pPrev[0], e1y = p[1] - pPrev[1];
      var e2x = pts[(j + 1) % n][0] - p[0], e2y = pts[(j + 1) % n][1] - p[1];
      var q1x = pPrev[0] + delta * nPrev[0], q1y = pPrev[1] + delta * nPrev[1];
      var q2x = p[0] + delta * nNext[0], q2y = p[1] + delta * nNext[1];
      var det = e1x * e2y - e1y * e2x;
      var ix, iy;
      if (Math.abs(det) < 1e-12) {
        // Near-parallel edges: average the two offset points (bevel).
        ix = (q1x + e1x + q2x) / 2;
        iy = (q1y + e1y + q2y) / 2;
      } else {
        var rx = q2x - q1x, ry = q2y - q1y;
        var t = (rx * e2y - ry * e2x) / det;
        ix = q1x + t * e1x;
        iy = q1y + t * e1y;
      }
      if (!isFinite(ix) || !isFinite(iy)) return null;
      // Miter limit: clamp a runaway intersection back toward the vertex.
      var mx = ix - p[0], my = iy - p[1];
      var mLen = Math.hypot(mx, my);
      if (mLen > maxMiter && mLen > 0) {
        ix = p[0] + mx / mLen * maxMiter;
        iy = p[1] + my / mLen * maxMiter;
      }
      out.push([ix, iy]);
    }
    out = cleanLoop(out);
    if (out.length < 3) return null;
    if (loopArea(out) < 1e-9) return null;
    // A raw miter offset self-intersects at concave notches narrower
    // than 2*delta (the heart's top cleft folds at delta >= ~1u): the
    // two sides' offset edges cross, where the true offset cuts across
    // the notch mouth. Remove the folded spurs — this is the one piece
    // of boolean-like cleanup the offsetter does (see below).
    out = cleanupOffsetLoop(out);
    if (!out || out.length < 3) return null;
    if (loopArea(out) < 1e-9) return null;
    return out;
  }

  function segIntersection(a, b, c, d) {
    // Intersection point of the LINES ab and cd, or null if parallel.
    var rx = b[0] - a[0], ry = b[1] - a[1];
    var sx = d[0] - c[0], sy = d[1] - c[1];
    var denom = rx * sy - ry * sx;
    if (Math.abs(denom) < 1e-12) return null;
    var t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / denom;
    return [a[0] + t * rx, a[1] + t * ry];
  }

  function chainArea(pts, from, to, x) {
    // |Signed area| of the chain pts[from..to] closed through point x.
    var chain = [x];
    for (var i = from; i <= to; i++) chain.push(pts[i]);
    return Math.abs(signedArea(chain));
  }

  function cleanupOffsetLoop(loop) {
    // Remove folded spurs from a raw miter offset. While a proper
    // crossing exists between non-adjacent segments, the polygon
    // between the crossing segments forms a spur loop that folds back
    // inside the offset region: drop the smaller-area chain and insert
    // the crossing point, so the boundary cuts across the notch mouth
    // the way a true (boolean) offset does. Returns the cleaned loop,
    // or null if it degenerates or fails to converge.
    var pts = loop.slice();
    for (var iter = 0; iter < 200; iter++) {
      var n = pts.length;
      if (n < 3) return null;
      var found = null;
      outer:
      for (var i = 0; i < n; i++) {
        for (var j = i + 2; j < n; j++) {
          if (i === 0 && j === n - 1) continue; // adjacent across the seam
          if (segmentsCross(pts[i], pts[(i + 1) % n],
                            pts[j], pts[(j + 1) % n])) {
            found = { i: i, j: j };
            break outer;
          }
        }
      }
      if (!found) return pts;
      var a = found.i, b = found.j;
      var x = segIntersection(pts[a], pts[(a + 1) % n],
                              pts[b], pts[(b + 1) % n]);
      if (!x || !isFinite(x[0]) || !isFinite(x[1])) return null;
      // Two chains between the crossing segments: forward a+1..b, and
      // the wrap b+1..a. Drop the smaller-area one (the spur).
      var areaFwd = chainArea(pts, a + 1, b, x);
      var wrapPts = [];
      for (var w = b + 1; w < n; w++) wrapPts.push(pts[w]);
      for (var w2 = 0; w2 <= a; w2++) wrapPts.push(pts[w2]);
      var areaWrap = Math.abs(signedArea([x].concat(wrapPts)));
      var next = [];
      if (areaFwd <= areaWrap) {
        for (var k = 0; k <= a; k++) next.push(pts[k]);
        next.push(x);
        for (var l = b + 1; l < n; l++) next.push(pts[l]);
      } else {
        next.push(x);
        for (var m = a + 1; m <= b; m++) next.push(pts[m]);
      }
      pts = cleanLoop(next);
    }
    return null; // did not converge
  }

  function segmentsCross(a, b, c, d) {
    // Proper crossing of segments ab and cd (shared endpoints excluded
    // by the caller, which only tests non-adjacent pairs).
    function orient(p, q, r) {
      return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
    }
    var o1 = orient(a, b, c), o2 = orient(a, b, d);
    var o3 = orient(c, d, a), o4 = orient(c, d, b);
    return ((o1 > 0) !== (o2 > 0)) && ((o3 > 0) !== (o4 > 0));
  }

  function loopSelfIntersects(loop) {
    var n = loop.length;
    if (n < 4) return false;
    for (var i = 0; i < n; i++) {
      var a = loop[i], b = loop[(i + 1) % n];
      for (var j = i + 2; j < n; j++) {
        if (i === 0 && j === n - 1) continue; // adjacent across the seam
        if (segmentsCross(a, b, loop[j], loop[(j + 1) % n])) return true;
      }
    }
    return false;
  }

  // A dot is a small, compact, hole-free surface (a period, a status
  // dot, a calendar day). Designers keep detail dots the same size at
  // every weight (XMDS marks them "protected" in its weight generator),
  // so a weight change leaves them unchanged. In an icon made only of
  // dots (an ellipsis, a grip) the dots are the body, so they offset.
  var DOT_MAX_U = 3.2;
  var DOT_MIN_FILL = 0.6;   // ink area / inscribed-ellipse area

  function isDot(surface) {
    if (surface.holes.length) return false;
    var pts = surface.outer;
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (var i = 0; i < pts.length; i++) {
      if (pts[i][0] < x0) x0 = pts[i][0];
      if (pts[i][0] > x1) x1 = pts[i][0];
      if (pts[i][1] < y0) y0 = pts[i][1];
      if (pts[i][1] > y1) y1 = pts[i][1];
    }
    var w = x1 - x0, h = y1 - y0;
    if (Math.max(w, h) > DOT_MAX_U) return false;
    return loopArea(pts) >= DOT_MIN_FILL * (Math.PI / 4) * w * h;
  }

  function offsetMaster(master, delta, protectDots) {
    // Offset every loop; outer loops +delta, hole loops -delta. Dots
    // keep their size unless protectDots is false.
    // Returns {master} or {master: null, reason}.
    var out = { surfaces: [], critical: master.critical || null };
    var dots = master.surfaces.map(isDot);
    var hasBody = dots.indexOf(false) >= 0;
    for (var si = 0; si < master.surfaces.length; si++) {
      var s = master.surfaces[si];
      if (protectDots !== false && hasBody && dots[si]) {
        var kept = { outer: s.outer.slice(), holes: [] };
        if (s.depth !== undefined) kept.depth = s.depth;
        if (s.opacity !== undefined) kept.opacity = s.opacity;
        out.surfaces.push(kept);
        continue;
      }
      var outer = offsetLoop(s.outer, delta);
      if (!outer) {
        return { master: null,
                 reason: 'surface ' + si + ' collapsed at delta ' + delta };
      }
      if (loopSelfIntersects(outer)) {
        return { master: null,
                 reason: 'surface ' + si + ' outer loop self-intersects at '
                   + 'delta ' + delta };
      }
      var holes = [];
      for (var hi = 0; hi < s.holes.length; hi++) {
        var hole = offsetLoop(s.holes[hi], -delta);
        if (!hole) {
          // A hole collapsing under offset is a hole death, not a
          // failure — but only if the delta is inside the topology cap,
          // where it cannot happen. Treat as failure so the caller can
          // back the delta off; the opsz stage owns real hole deaths.
          return { master: null,
                   reason: 'surface ' + si + ' hole ' + hi
                     + ' collapsed at delta ' + delta };
        }
        if (loopSelfIntersects(hole)) {
          return { master: null,
                   reason: 'surface ' + si + ' hole ' + hi
                     + ' self-intersects at delta ' + delta };
        }
        holes.push(hole);
      }
      var c = { outer: outer, holes: holes };
      if (s.depth !== undefined) c.depth = s.depth;
      if (s.opacity !== undefined) c.opacity = s.opacity;
      out.surfaces.push(c);
    }
    return { master: out };
  }

  // ------------------------------------------------------------------
  // Size (opsz): apply the death schedule from critical.deaths.
  // A feature is dead when its death size_px exceeds the requested size.
  // ------------------------------------------------------------------

  function applyOpsz(master, size, warnings) {
    var critical = master.critical;
    if (!critical || !critical.deaths || !critical.deaths.length) {
      return { master: master, dead: [] };
    }
    var deadHoles = {};   // surface index -> Set of hole indices
    var deadSurfaces = {}; // surface index -> true
    var dead = [];
    var skipped = [];
    critical.deaths.forEach(function (d) {
      if (!(d.size_px > size)) return;
      if (d.kind === 'hole' && typeof d.surface === 'number'
          && typeof d.hole === 'number') {
        (deadHoles[d.surface] = deadHoles[d.surface] || {})[d.hole] = true;
        dead.push(d);
      } else if (d.kind === 'island' && typeof d.surface === 'number') {
        deadSurfaces[d.surface] = true;
        dead.push(d);
      } else {
        // gap / notch deaths need a boolean merge or a pocket closure;
        // this dependency-free renderer cannot apply them.
        skipped.push(d);
      }
    });
    skipped.forEach(function (d) {
      warnings.push('opsz: ' + d.kind + ' death at ' + d.size_px
        + 'px not applied (needs a boolean merge/closure)');
    });
    if (!dead.length) {
      var allHoles = [];
      master.surfaces.forEach(function (s) {
        s.holes.forEach(function (h) { allHoles.push(h); });
      });
      return { master: master, dead: [], survivingHoles: allHoles };
    }
    var surfaces = [];
    var survivingHoles = []; // references to hole loops that survive
    master.surfaces.forEach(function (s, si) {
      if (deadSurfaces[si]) return;
      var holes = s.holes;
      if (deadHoles[si]) {
        holes = s.holes.filter(function (_h, hi) { return !deadHoles[si][hi]; });
      }
      holes.forEach(function (h) { survivingHoles.push(h); });
      var c = { outer: s.outer, holes: holes };
      if (s.depth !== undefined) c.depth = s.depth;
      if (s.opacity !== undefined) c.opacity = s.opacity;
      surfaces.push(c);
    });
    return { master: { surfaces: surfaces, critical: critical }, dead: dead,
             survivingHoles: survivingHoles };
  }

  // ------------------------------------------------------------------
  // Matrix transform: [a, b, c, d, e, f], SVG convention:
  //   x' = a*x + c*y + e,  y' = b*x + d*y + f
  // ------------------------------------------------------------------

  function applyMatrixToLoop(loop, m) {
    return loop.map(function (p) {
      return [m[0] * p[0] + m[2] * p[1] + m[4],
              m[1] * p[0] + m[3] * p[1] + m[5]];
    });
  }

  function applyMatrix(master, m) {
    return {
      surfaces: master.surfaces.map(function (s) {
        var c = { outer: applyMatrixToLoop(s.outer, m),
                  holes: s.holes.map(function (h) {
                    return applyMatrixToLoop(h, m);
                  }) };
        if (s.depth !== undefined) c.depth = s.depth;
        if (s.opacity !== undefined) c.opacity = s.opacity;
        return c;
      }),
      critical: master.critical || null
    };
  }

  function checkMatrix(m) {
    if (!Array.isArray(m) || m.length !== 6
        || m.some(function (v) { return typeof v !== 'number' || !isFinite(v); })) {
      throw new TypeError(
        'transform must be an affine matrix [a, b, c, d, e, f] of finite numbers');
    }
    var det = m[0] * m[3] - m[1] * m[2];
    if (Math.abs(det) < DET_EPS) {
      throw new RangeError(
        'degenerate transform matrix (|det| = ' + Math.abs(det)
        + ' < ' + DET_EPS + '): a zero scale collapses topology, so '
        + 'degenerate matrices are rejected, not clamped');
    }
    return det;
  }

  // ------------------------------------------------------------------
  // Emission: loops -> SVG path data. Ink uses one <path> per opacity
  // group with fill-rule="evenodd" (robust regardless of loop winding:
  // nested surfaces/holes alternate correctly). The WASH layer is
  // different: it is a UNION of regions (washed hole voids + plate /
  // closure wash geometry), and those regions can overlap or nest
  // (76 Phosphor icons carry both washed-hole bits and wash_geometry).
  // Under evenodd, an overlap would punch a gap in the wash — so the
  // wash path uses fill-rule="nonzero" with all loops normalized to
  // the same winding (positive signed area). Any region covered by at
  // least one wash loop is then filled exactly once.
  // Surfaces carrying opacity != 1 (animator frames) get their own path
  // with fill-opacity; everything else shares the layer path.
  // ------------------------------------------------------------------

  function sameWinding(loops) {
    // Copies of the loops, all wound to positive signed area. Copies:
    // reversing in place would mutate the model data / transformed
    // master the loops were taken from.
    return loops.map(function (pts) {
      if (!pts || pts.length < 3) return pts;
      return (signedArea(pts) < 0) ? pts.slice().reverse() : pts;
    });
  }

  // Path data is written in hundredths of a unit, the same 0.01u grid as
  // before, but as relative moves with implicit command repetition and
  // without redundant separators. The browser reconstructs the same
  // 0.01u points; its float accumulation along a loop can move an
  // anti-aliased edge pixel by a few levels, never the geometry.
  function hundredths(n) {
    var r = Math.round(n * 100);
    return r === 0 ? 0 : r;
  }

  function num(h, prev) {
    // h: integer hundredths. Returns the shortest decimal text and
    // whether it needs a separator after prev (a sign or a leading
    // dot after a fraction acts as one).
    var neg = h < 0;
    var a = Math.abs(h);
    var whole = Math.floor(a / 100);
    var frac = a % 100;
    var t = whole ? String(whole) : '';
    if (frac) t += '.' + (frac < 10 ? '0' + frac : String(frac)).replace(/0$/, '');
    if (!t) t = '0';
    if (neg) return '-' + t;
    if (prev === null) return t;
    var startsDot = t.charAt(0) === '.';
    if (startsDot && prev.indexOf('.') >= 0) return t;
    return ' ' + t;
  }

  function pair(x, y, state) {
    var sx = num(x, state.last);
    var sy = num(y, sx);
    state.last = sy;
    return sx + sy;
  }

  function loopsToD(loops) {
    var parts = [];
    for (var i = 0; i < loops.length; i++) {
      var pts = loops[i];
      if (!pts || pts.length < 3) continue;
      if (loopArea(pts) < DEG_AREA) continue; // degenerate: skip silently
      var q = [];
      for (var j = 0; j < pts.length; j++) {
        var p = [hundredths(pts[j][0]), hundredths(pts[j][1])];
        var prev = q[q.length - 1];
        if (prev && prev[0] === p[0] && prev[1] === p[1]) continue;
        q.push(p);
      }
      if (q.length > 1 && q[0][0] === q[q.length - 1][0]
          && q[0][1] === q[q.length - 1][1]) q.pop();
      var kept = q;
      if (kept.length < 3) continue;
      var state = {last: null};
      var d = 'M' + pair(kept[0][0], kept[0][1], state);
      state.last = null;
      d += 'l';
      for (var m = 1; m < kept.length; m++) {
        d += pair(kept[m][0] - kept[m - 1][0], kept[m][1] - kept[m - 1][1], state);
      }
      parts.push(d + 'z');
    }
    return parts.join('');
  }

  function escAttr(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;');
  }

  function emitPaths(master, ink, wash, washOpacity, washLoops) {
    // Returns the inner <path> elements: wash under, ink over.
    var paths = [];
    if (washLoops && washLoops.length) {
      var wd = loopsToD(sameWinding(washLoops));
      if (wd) {
        paths.push('<path d="' + wd + '" fill="' + escAttr(wash)
          + '" fill-opacity="' + washOpacity + '" fill-rule="nonzero"/>');
      }
    }
    // Group ink surfaces by opacity (animator frames only; normal
    // masters have no opacity field, so everything lands in one path).
    var groups = {}; // opacity string -> loops
    var order = [];
    master.surfaces.forEach(function (s) {
      var op = (s.opacity === undefined) ? 1 : s.opacity;
      var key = String(op);
      if (!groups[key]) { groups[key] = []; order.push(key); }
      groups[key].push(s.outer);
      s.holes.forEach(function (h) { groups[key].push(h); });
    });
    order.forEach(function (key) {
      var d = loopsToD(groups[key]);
      if (!d) return;
      var op = parseFloat(key);
      var extra = (op === 1) ? '' : ' fill-opacity="' + op + '"';
      paths.push('<path d="' + d + '" fill="' + escAttr(ink) + '"'
        + extra + ' fill-rule="evenodd"/>');
    });
    return paths.join('');
  }

  // ------------------------------------------------------------------
  // Duotone wash geometry: the encoder stores plate/closure wash loops
  // in wash_geometry. Accepted shapes (defensive — the full models are
  // being encoded in parallel):
  //   null                     -> no extra wash geometry
  //   [[[x,y],...], ...]       -> list of loops
  //   [[x,y],...]              -> a single loop
  //   {loops: [...]}           -> object wrapper
  // ------------------------------------------------------------------

  function normalizeWashGeometry(wg) {
    if (!wg) return [];
    var loops = wg;
    if (!Array.isArray(wg) && Array.isArray(wg.loops)) loops = wg.loops;
    if (!Array.isArray(loops) || !loops.length) return [];
    // Single loop: first element is a point [number, number].
    if (typeof loops[0][0] === 'number') return [loops];
    return loops.filter(function (l) { return Array.isArray(l) && l.length >= 3; });
  }

  // ------------------------------------------------------------------
  // Public API
  // ------------------------------------------------------------------

  /**
   * Render one icon to an SVG string.
   *
   * @param {Object} opts
   * @param {string} [opts.variant='outline'] - 'outline' | 'filled' |
   *   'duotone', or any other variant the icon ships (e.g. Heroicons
   *   'solid-mini'); set-specific variants render as plain masters.
   *   A variant the icon does not ship falls back to outline (reported
   *   in warnings).
   * @param {Object} opts.icon - one icon's data from the model: the
   *   {variants} object (model.icons[name]). A bare variants map is
   *   also accepted.
   * @param {number} [opts.weight=0] - weight adjustment in SVG units
   *   (offset delta; positive = bolder). Clamped by the critical caps.
   *   Ignored when the master has critical: null.
   * @param {number} [opts.size=24] - render size in px. Drives the opsz
   *   death schedule and the size-compensation delta (added when
   *   size < 24); also the SVG width/height attributes.
   * @param {number[]} [opts.transform] - affine matrix [a,b,c,d,e,f]
   *   (SVG convention), applied after weight/size. Degenerate matrices
   *   (|det| < 1e-6) throw RangeError.
   * @param {boolean} [opts.protectDots=true] - keep dots (small,
   *   compact, hole-free surfaces) the same size when weight changes.
   * @param {Object} [opts.colors] - {ink, wash, washOpacity}.
   *   Defaults: ink 'currentColor', wash '#2563eb', washOpacity 0.45.
   * @param {string} [opts.title] - accessible name. With a title the
   *   svg gets role="img" and a <title>; without one it is decorative
   *   and gets aria-hidden="true" focusable="false".
   * @param {Object} [opts.model] - the v2 (optimized) model object the
   *   icon came from, when rendering v2 icons: supplies the loop table
   *   and `quant` grid. Alternatively pass opts.loops (the table) and
   *   opts.quant (default 10) directly. v1 icons need neither; a v2
   *   icon rendered without a loop table throws a TypeError naming
   *   the fix. Whole-model decoding is also available as
   *   TopoRenderer.decodeModel(model). For v3 (binary) icons, pass the
   *   v3 bytes or a TopoV3.parse result as opts.model; the icon is
   *   decoded to v1 shape first (pass a parsed model, not bytes, for
   *   repeated renders).
   *
   * @returns {Object} {svg, warnings, variant, requestedVariant, size,
   *   weight, delta, deltaRequested, deltaCapped, capReason,
   *   deadFeatures, surfaces, holes}
   *   svg is the full <svg> string (viewBox 0 0 24 24, width/height =
   *   size). warnings lists every fallback, clamp and unapplied death.
   */
  function escapeText(text) {
    return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function svgOpen(size, opts) {
    var a11y = (typeof opts.title === 'string' && opts.title)
      ? ' role="img">' + '<title>' + escapeText(opts.title) + '</title>'
      : ' aria-hidden="true" focusable="false">';
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"'
      + ' width="' + size + '" height="' + size + '"' + a11y;
  }

  function exactResult(master, size, opts, warnings, variant,
                       requestedVariant, weight) {
    var colors = opts.colors || {};
    var ink = colors.ink || DEFAULT_INK;
    var paths = master.exact.map(function (p) {
      return '<path d="' + escAttr(p.d) + '" fill="' + escAttr(ink) + '"'
        + (p.rule === 'evenodd' ? ' fill-rule="evenodd"' : '') + '/>';
    }).join('');
    var m = opts.transform;
    if (m) {
      if (Math.abs(m[0] * m[3] - m[1] * m[2]) < DET_EPS) {
        throw new RangeError('degenerate transform matrix (|det| < 1e-6)');
      }
      paths = '<g transform="matrix(' + m.join(' ') + ')">' + paths + '</g>';
    }
    return {
      svg: svgOpen(size, opts) + paths + '</svg>',
      exact: true, warnings: warnings, variant: variant,
      requestedVariant: requestedVariant, size: size, weight: weight,
      delta: 0, deltaRequested: 0, deltaCapped: false, capReason: null,
      deadFeatures: [], surfaces: master.surfaces.length,
      holes: master.surfaces.reduce(function (n, s) { return n + s.holes.length; }, 0)
    };
  }

  // Pick the variant for a request (GR1, GR4): the exact master at that
  // coordinate when one exists, else the nearest master in weight of the
  // same style that has topology, with the weight offset (in u) that
  // reaches the requested weight. strokeForWeight(w) gives the stroke in
  // 24u units (default: 2.0u at 500, 0.25u per 100).
  function resolveMaster(icon, request, strokeForWeight) {
    var style = request.style || 'outline';
    var weight = request.weight || 500;
    var size = request.size || GRID;
    var stroke = strokeForWeight || function (w) { return 2 + (w - 500) * 0.0025; };
    var variants = icon.variants || icon;
    var best = null;
    Object.keys(variants).forEach(function (key) {
      var v = variants[key];
      if (!v || !Array.isArray(v.surfaces)) return;
      if (key !== style && key.split(/[@/]/)[0] !== style) return;
      var ax = v.axes || {};
      var w = ax.weight || 500, s = ax.size || GRID;
      if (w === weight && s === size) {
        best = { variant: key, weight: 0, exact: !!v.exact, d: -1 };
        return;
      }
      if (!v.surfaces.length) return;              // exact-only: cannot generate
      var dist = Math.abs(w - weight) + Math.abs(s - size) * 10;
      if (!best || (best.d >= 0 && dist < best.d)) {
        best = { variant: key, weight: (stroke(weight) - stroke(w)) / 2,
                 exact: false, d: dist };
      }
    });
    if (!best) return { variant: 'outline', weight: 0, exact: false };
    delete best.d;
    return best;
  }

  function SVGIcon(opts) {
    opts = opts || {};
    var warnings = [];
    var variant = opts.variant || 'outline';
    var size = (opts.size === undefined) ? GRID : opts.size;
    var weight = (opts.weight === undefined) ? 0 : opts.weight;
    // No variant whitelist: the vocabulary is per-set (see the note at
    // the top of the module). Unknown-to-this-icon variants fall back
    // to outline with a warning at step (a) below.
    if (typeof size !== 'number' || !isFinite(size) || size <= 0) {
      throw new TypeError('size must be a positive finite number of px');
    }
    if (typeof weight !== 'number' || !isFinite(weight)) {
      throw new TypeError('weight must be a finite number (SVG units)');
    }
    var colors = opts.colors || {};
    var ink = colors.ink || DEFAULT_INK;
    var wash = colors.wash || DEFAULT_WASH;
    var washOpacity = (colors.washOpacity === undefined)
      ? DEFAULT_WASH_OPACITY : colors.washOpacity;

    var icon = opts.icon;
    if (!icon || typeof icon !== 'object') {
      throw new TypeError('icon is required: one icon\'s data from the model');
    }
    var variants = icon.variants || icon;
    if (!variants || typeof variants !== 'object') {
      throw new TypeError('icon has no variants map');
    }
    // v3 (binary) icons: decode the icon to v1 shape first via
    // TopoV3 (topology/v3-decoder.js). opts.model may be v3 bytes
    // (Uint8Array/ArrayBuffer) or a parsed v3 model object; pass a
    // parsed model for repeated renders (bytes are re-parsed per call).
    // After this, master/coloring are v1-shaped and the v2 loop-table
    // path below is skipped (loops stays null).
    if (opts.model && (isV3Bytes(opts.model)
                       || opts.model.version === 3)) {
      var v3 = resolveV3();
      var parsed = isV3Bytes(opts.model)
        ? v3.parse(opts.model) : opts.model;
      icon = v3.decodeIcon(parsed, icon);
      variants = icon.variants || icon;
    }

    // (a) Select master / coloring.
    var requestedVariant = variant;
    var coloring = null;
    var master = variants[variant];
    if (variant === 'duotone') {
      coloring = variants.duotone;
      if (!coloring) {
        warnings.push('icon has no duotone variant; fell back to outline');
        variant = 'outline';
        master = variants.outline;
      } else {
        master = variants[coloring.base || 'outline'] || variants.outline;
        if (!master) {
          throw new Error('duotone base "' + (coloring.base || 'outline')
            + '" not found and no outline master to fall back to');
        }
        if (!variants[coloring.base || 'outline']) {
          warnings.push('duotone base "' + (coloring.base || 'outline')
            + '" missing; fell back to outline master');
        }
      }
    } else if (!master) {
      warnings.push('icon has no ' + variant + ' variant; fell back to outline');
      variant = 'outline';
      master = variants.outline;
    }
    if (!master || !Array.isArray(master.surfaces)) {
      throw new Error('icon has no usable outline master to render');
    }
    // (a') GR1: a master stored exactly renders its source path data
    // unchanged at its own coordinate (no weight change, its own size).
    if (!coloring && master.exact && master.exact.length) {
      var ownSize = !master.axes || !master.axes.size || master.axes.size === size;
      var canGenerate = master.surfaces.length > 0;
      if ((weight === 0 && ownSize) || !canGenerate) {
        if (!canGenerate && (weight !== 0 || !ownSize)) {
          warnings.push('master has exact data but no topology; rendered '
            + 'unchanged (resolve the request to an anchor master to generate)');
        }
        return exactResult(master, size, opts, warnings, variant,
                           requestedVariant, weight);
      }
    }
    // Loop table for v2 (optimized) icons: opts.model wins, else
    // opts.loops + opts.quant. v1 icons ignore all three. decodeMaster
    // also clones, so the model data is never mutated.
    var loops = null;
    var quant = 10;
    if (opts.model && opts.model.version === 2) {
      loops = opts.model.loops || null;
      quant = opts.model.quant || 10;
    } else if (opts.loops) {
      loops = opts.loops;
      quant = opts.quant || 10;
    }
    master = decodeMaster(master, loops, quant);
    if (coloring) coloring = decodeColoring(coloring, loops, quant);
    var critical = master.critical || null;

    // (b) Weight transform: total delta = weight + size compensation,
    // clamped by the critical caps. No critical data -> no weight/size
    // transforms at all (render the full master).
    var deltaRequested = 0;
    var delta = 0;
    var deltaCapped = false;
    var capReason = null;
    if (critical) {
      var comp = 0;
      if (size < GRID && typeof critical.delta_predicted_u === 'number') {
        comp = critical.delta_predicted_u;
      }
      deltaRequested = weight + comp;
      delta = deltaRequested;
      // Hard cap: topology (delta_max_u), with a 2% safety margin.
      if (typeof critical.delta_max_u === 'number' && delta > 0) {
        var hard = critical.delta_max_u * CAP_MARGIN;
        if (delta > hard) {
          delta = hard;
          deltaCapped = true;
          capReason = 'delta_max_u (' + critical.delta_max_u + 'u, '
            + (critical.delta_binding || 'topology') + '-bound)';
        }
      }
      // Soft cap: visibility at small sizes (delta_vis_u is the 16px
      // value; apply it at size <= 16).
      if (typeof critical.delta_vis_u === 'number' && delta > 0 && size <= 16) {
        if (delta > critical.delta_vis_u) {
          delta = critical.delta_vis_u;
          deltaCapped = true;
          capReason = 'delta_vis_u (' + critical.delta_vis_u
            + 'u, 16px visibility)';
        }
      }
      // Negative delta (lighter): no stored erosion bound. Clamp to
      // -1u — beyond that, thin bands vanish and the offsetter's
      // collapse fallback takes over anyway.
      if (delta < -1) {
        delta = -1;
        deltaCapped = true;
        capReason = 'negative-weight floor (-1u; no stored erosion bound)';
      }
      if (delta !== 0) {
        var attempt = delta;
        var applied = null;
        var lastReason = null;
        var baseArea = inkArea(master);
        for (var tries = 0; tries < 7 && applied === null; tries++) {
          var res = offsetMaster(master, attempt, opts.protectDots);
          if (res.master) {
            // Erosion guard: a negative delta that annihilates most of
            // the ink (a 2u Lucide band erodes to nothing at -1u) is a
            // collapse, not a lighter weight — back off instead.
            if (attempt < 0 && baseArea > 0
                && inkArea(res.master) < 0.2 * baseArea) {
              lastReason = 'erosion to delta ' + attempt
                + ' would remove >80% of the ink';
              attempt /= 2;
              continue;
            }
            applied = res.master;
          } else {
            lastReason = res.reason;
            attempt /= 2;
          }
        }
        if (applied) {
          if (attempt !== delta) {
            warnings.push('weight offset fell back from ' + delta.toFixed(3)
              + 'u to ' + attempt.toFixed(3) + 'u (' + lastReason + ')');
            delta = attempt;
            deltaCapped = true;
            capReason = capReason || 'offset validity (' + lastReason + ')';
          }
          master = applied;
        } else {
          warnings.push('weight offset failed even at small delta ('
            + lastReason + '); rendered unweighted');
          delta = 0;
          deltaCapped = true;
          capReason = 'offset failed; rendered unweighted';
        }
      }
      if (deltaCapped && delta !== deltaRequested) {
        warnings.push('weight delta clamped: requested '
          + deltaRequested.toFixed(3) + 'u, applied ' + delta.toFixed(3)
          + 'u (' + capReason + ')');
      }
    } else if (weight !== 0 || size < GRID) {
      warnings.push('no critical data for this variant: weight/size '
        + 'transforms skipped, full master rendered');
    }

    // Duotone wash selection happens HERE — after weight, before opsz —
    // because the wash bits index the master's ORIGINAL holes. A hole
    // that later dies via opsz is dropped from the wash (its loop
    // reference won't be in the surviving set). The selected loops are
    // the transformed (offset) loops themselves, so the wash tracks the
    // weight-adjusted voids.
    var washLoops = [];
    var washSurvivors = null;
    if (variant === 'duotone' && coloring) {
      var washBits = Array.isArray(coloring.holes) ? coloring.holes : [];
      var holeCount = 0;
      master.surfaces.forEach(function (s) { holeCount += s.holes.length; });
      if (washBits.length && washBits.length !== holeCount) {
        warnings.push('duotone wash bits (' + washBits.length
          + ') do not match hole count (' + holeCount
          + '); extra bits ignored, missing bits treated as unwashed');
      }
      var flatIndex = 0;
      master.surfaces.forEach(function (s) {
        s.holes.forEach(function (h) {
          if (washBits[flatIndex]) washLoops.push(h);
          flatIndex++;
        });
      });
    }

    // (c) Size transform (opsz): omit dead holes / island surfaces.
    // Gap and notch deaths are reported, not applied (see applyOpsz).
    var deadFeatures = [];
    if (critical) {
      var opsz = applyOpsz(master, size, warnings);
      master = opsz.master;
      deadFeatures = opsz.dead;
      washSurvivors = opsz.survivingHoles;
    }
    if (washLoops.length && washSurvivors) {
      washLoops = washLoops.filter(function (h) {
        return washSurvivors.indexOf(h) !== -1;
      });
    }

    // (d) Matrix transform (after weight/size).
    if (opts.transform !== undefined && opts.transform !== null) {
      checkMatrix(opts.transform);
      master = applyMatrix(master, opts.transform);
      washLoops = washLoops.map(function (l) {
        return applyMatrixToLoop(l, opts.transform);
      });
    }

    // Extra wash geometry (plate/closure modes) gets the matrix only —
    // it is designer-drawn wash, not ink, so weight offset does not
    // apply. It is NOT subject to opsz deaths either (a plate is not a
    // hole); it is drawn under the ink regardless of size.
    if (variant === 'duotone' && coloring) {
      var extra = normalizeWashGeometry(coloring.wash_geometry);
      if (extra.length) {
        if (opts.transform !== undefined && opts.transform !== null) {
          extra = extra.map(function (l) {
            return applyMatrixToLoop(l, opts.transform);
          });
        }
        extra.forEach(function (l) { washLoops.push(l); });
      }
    }

    // (e) Emit.
    if (!master.surfaces.length) {
      warnings.push('no surfaces left after opsz at size ' + size
        + 'px; emitting an empty icon');
    }
    var inner = emitPaths(master, ink, wash, washOpacity,
      variant === 'duotone' ? washLoops : []);
    var svg = svgOpen(size, opts) + inner + '</svg>';

    var holes = 0;
    master.surfaces.forEach(function (s) { holes += s.holes.length; });
    return {
      svg: svg,
      warnings: warnings,
      variant: variant,
      requestedVariant: requestedVariant,
      size: size,
      weight: weight,
      delta: delta,
      deltaRequested: deltaRequested,
      deltaCapped: deltaCapped,
      capReason: capReason,
      deadFeatures: deadFeatures,
      surfaces: master.surfaces.length,
      holes: holes
    };
  }

  // ------------------------------------------------------------------
  // Exports
  // ------------------------------------------------------------------

  var api = {
    SVGIcon: SVGIcon,
    resolveMaster: resolveMaster,
    // Format v2 decoding (v1 input passes through unchanged):
    decodeModel: decodeModel,
    decodeIcon: decodeIcon,
    decodeMaster: decodeMaster,
    decodeColoring: decodeColoring,
    decodeLoop: decodeLoop,
    decodeCritical: decodeCritical,
    // Internals exposed for QA / validation (not part of the public API):
    _offsetLoop: offsetLoop,
    _offsetMaster: offsetMaster,
    _isDot: isDot,
    _loopSelfIntersects: loopSelfIntersects,
    _signedArea: signedArea,
    _loopArea: loopArea,
    _inkArea: inkArea,
    _centroid: centroid,
    _cleanLoop: cleanLoop,
    _cloneMaster: cloneMaster,
    _applyOpsz: applyOpsz,
    _applyMatrix: applyMatrix,
    _normalizeWashGeometry: normalizeWashGeometry,
    _defaults: { ink: DEFAULT_INK, wash: DEFAULT_WASH,
                 washOpacity: DEFAULT_WASH_OPACITY }
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.SVGIcon = SVGIcon;
  global.TopoRenderer = api;

})(typeof window !== 'undefined' ? window : globalThis);
