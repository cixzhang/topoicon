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
 *   (a2) roundness below the authored value (GR10): select the
 *       authored sharp anchor, or blend two anchors; no anchor renders
 *       the as-drawn master and flags it.
 *   (b2) roundness above the authored value (GR10): fillet hard
 *       corners, per part; protected parts and dots keep their loops.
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
  var DEFAULT_INK = 'currentColor';
  // Secondary colour role (duotone parts): a CSS custom property, so a
  // theme sets it without a render; falls back to the ink colour.
  var DEFAULT_SECONDARY = 'var(--icon-secondary, currentColor)';  // follows text color and forced colors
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
        if (s.role !== undefined) c.role = s.role;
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
    var out = {
      surfaces: master.surfaces.map(function (s) {
        var c = { outer: resolveLoop(s.outer, loops, quant),
                  holes: s.holes.map(function (h) {
                    return resolveLoop(h, loops, quant);
                  }) };
        if (s.depth !== undefined) c.depth = s.depth;
        if (s.opacity !== undefined) c.opacity = s.opacity;
        if (s.role !== undefined) c.role = s.role;
        copyRoundTags(s, c);
        return c;
      }),
      critical: decodeCritical(master.critical || null)
    };
    copyRoundTags(master, out);
    if (Array.isArray(master.anchors)) {
      out.anchors = master.anchors.map(function (a) {
        return decodeMaster(a, loops, quant);
      });
    }
    return out;
  }

  function copyRoundTags(from, to) {
    // GR10 tags: axes ({roundness} of an authored master), round: false
    // (opt out of the axis), role (a GR3 role such as 'protected').
    if (from.axes && typeof from.axes.roundness === 'number') {
      to.axes = { roundness: from.axes.roundness };
    }
    if (from.round === false) to.round = false;
    if (from.role !== undefined) to.role = from.role;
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
      // The first crossing pair in (i, j) order, found with the bounding-box
      // sweep: two segments whose boxes do not overlap cannot cross.
      var found = firstCrossing(pts);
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

  function segmentBoxes(loop) {
    var n = loop.length;
    var x0 = new Float64Array(n), x1 = new Float64Array(n);
    var y0 = new Float64Array(n), y1 = new Float64Array(n);
    var order = new Array(n);
    for (var i = 0; i < n; i++) {
      var a = loop[i], b = loop[(i + 1) % n];
      x0[i] = a[0] < b[0] ? a[0] : b[0]; x1[i] = a[0] < b[0] ? b[0] : a[0];
      y0[i] = a[1] < b[1] ? a[1] : b[1]; y1[i] = a[1] < b[1] ? b[1] : a[1];
      order[i] = i;
    }
    order.sort(function (p, q) { return x0[p] - x0[q]; });
    return { x0: x0, x1: x1, y0: y0, y1: y1, order: order };
  }

  function firstCrossing(loop) {
    // The crossing pair of non-adjacent segments with the smallest i, then
    // the smallest j (i < j): the pair a scan of every pair in order finds
    // first. Only pairs whose bounding boxes overlap are tested.
    var n = loop.length;
    if (n < 4) return null;
    var bx = segmentBoxes(loop);
    var x0 = bx.x0, x1 = bx.x1, y0 = bx.y0, y1 = bx.y1, order = bx.order;
    var bestI = -1, bestJ = -1;
    var active = [];
    for (var k = 0; k < n; k++) {
      var s = order[k];
      var keep = [];
      for (var m = 0; m < active.length; m++) {
        var t = active[m];
        if (x1[t] < x0[s]) continue;
        keep.push(t);
        if (y1[t] < y0[s] || y1[s] < y0[t]) continue;
        var lo = s < t ? s : t, hi = s < t ? t : s;
        if (hi - lo < 2 || (lo === 0 && hi === n - 1)) continue;
        if (bestI >= 0 && (lo > bestI || (lo === bestI && hi > bestJ))) continue;
        if (segmentsCross(loop[lo], loop[(lo + 1) % n], loop[hi], loop[(hi + 1) % n])) {
          bestI = lo; bestJ = hi;
        }
      }
      keep.push(s);
      active = keep;
    }
    return bestI < 0 ? null : { i: bestI, j: bestJ };
  }

  function loopSelfIntersects(loop) {
    // Same answer as testing every non-adjacent segment pair; pairs whose
    // bounding boxes do not overlap are skipped (a sweep over x).
    return firstCrossing(loop) !== null;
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

  // GR5 filled mode: in a filled glyph, knockouts (thin holes such as a
  // calendar's grid, a check cut into a disc, the lines in a bubble) are the
  // strokes. A heavier weight widens them by `knockout` x delta per side,
  // like an outline stroke; the outer silhouette moves by `silhouette` x
  // delta (drawn filled masters grow it fully); dot-like knockouts (eyes)
  // keep their size; other holes (true counters) follow the silhouette.
  // Measured against drawn filled masters at 300-700 (spec, GR5).
  var FILLED_RULE = { silhouette: 1, knockout: 1, knockoutMaxWidth: 3.2 };

  function perimeter(pts) {
    var p = 0;
    for (var i = 0; i < pts.length; i++) {
      var a = pts[i], b = pts[(i + 1) % pts.length];
      p += Math.hypot(b[0] - a[0], b[1] - a[1]);
    }
    return p;
  }

  function pointInLoop(pt, loop) {
    var c = false;
    for (var i = 0, j = loop.length - 1; i < loop.length; j = i++) {
      var a = loop[i], b = loop[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1])
          && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }

  // 'knockout' | 'dot' | 'counter' for one hole of a filled glyph. A hole
  // with another part inside it (a lens ring) is a knockout ring.
  function holeRole(hole, rule, innerPoints) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    hole.forEach(function (p) {
      if (p[0] < b[0]) b[0] = p[0]; if (p[1] < b[1]) b[1] = p[1];
      if (p[0] > b[2]) b[2] = p[0]; if (p[1] > b[3]) b[3] = p[1];
    });
    var ext = Math.max(b[2] - b[0], b[3] - b[1]), wid = Math.min(b[2] - b[0], b[3] - b[1]);
    if (ext <= 4.4 && wid >= 0.7 * ext) return 'dot';
    var width = 2 * Math.abs(signedArea(hole)) / Math.max(perimeter(hole), 1e-9);
    if (width <= rule.knockoutMaxWidth) return 'knockout';
    for (var i = 0; innerPoints && i < innerPoints.length; i++) {
      if (pointInLoop(innerPoints[i], hole)) return 'knockout';
    }
    return 'counter';
  }

  function offsetMaster(master, delta, protectDots, filledRule) {
    // Offset every loop; outer loops +delta, hole loops -delta. Dots
    // keep their size unless protectDots is false. With filledRule (GR5
    // filled mode) the silhouette moves by filledRule.silhouette x delta,
    // knockouts widen by filledRule.knockout x delta, dot knockouts keep
    // their size and counters follow the silhouette.
    // Returns {master} or {master: null, reason}.
    var out = { surfaces: [], critical: master.critical || null };
    var dots = master.surfaces.map(isDot);
    var innerPoints = filledRule ? master.surfaces.map(function (s) { return s.outer[0]; }) : null;
    var hasBody = dots.indexOf(false) >= 0;
    for (var si = 0; si < master.surfaces.length; si++) {
      var s = master.surfaces[si];
      if (protectDots !== false && hasBody && dots[si]) {
        var kept = { outer: s.outer.slice(), holes: [] };
        if (s.depth !== undefined) kept.depth = s.depth;
        if (s.opacity !== undefined) kept.opacity = s.opacity;
        if (s.role !== undefined) kept.role = s.role;
        out.surfaces.push(kept);
        continue;
      }
      var outerDelta = filledRule ? delta * filledRule.silhouette : delta;
      var outer = Math.abs(outerDelta) < 1e-9 ? s.outer.slice() : offsetLoop(s.outer, outerDelta);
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
        var holeDelta = -delta;
        if (filledRule) {
          var role = holeRole(s.holes[hi], filledRule, innerPoints);
          holeDelta = role === 'knockout' ? delta * filledRule.knockout
            : role === 'dot' ? 0 : -delta * filledRule.silhouette;
        }
        var hole = Math.abs(holeDelta) < 1e-9 ? s.holes[hi].slice() : offsetLoop(s.holes[hi], holeDelta);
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
        if (s.role !== undefined) c.role = s.role;
      out.surfaces.push(c);
    }
    return { master: out };
  }

  // ------------------------------------------------------------------
  // Roundness (GR10): a theme axis from sharp (0) to round (1).
  //
  // The as-drawn master is the anchor at its authored roundness
  // (axes.roundness, default 0.5). A request equal to it changes
  // nothing.
  //   - Sharper: authored anchors only. A designer draws a sharp master
  //     (master.anchors[i], axes {roundness: 0}); it renders exactly at
  //     its value. Between two anchors, the renderer blends their loops:
  //     point to point when the masters are point-compatible, else with
  //     the animator's pairing when they have the same structure, else
  //     it snaps to the nearer anchor. Without a sharp
  //     anchor the as-drawn master renders unchanged, with a flag.
  //     Nothing is generated on this side.
  //   - Rounder: generated. A hard corner (an isolated vertex that
  //     turns more than 25 degrees) gets a fillet of radius
  //     r = 1.6u x (amount past the authored value, scaled to 0..1).
  //     The cut-back along each edge is min(r / tan(half interior
  //     angle), 0.45 x the straight run on the shorter side). Outer
  //     loops and holes both change. Protected parts (dots, parts
  //     tagged round: false or role 'protected') keep their loops.
  //
  // Every fillet passes guards, else its corner keeps its points: it
  // stays inside the 24x24 frame, crosses no loop, and its clearance to
  // every other loop (and to the far parts of its own loop) does not
  // fall below min(the clearance before, one stroke). The loop count
  // never changes, so surface and hole counts stay the same.
  // ------------------------------------------------------------------

  var DEG = Math.PI / 180;
  var DEFAULT_AUTHORED_ROUNDNESS = 0.5; // unmarked masters: "as drawn"
  var ROUND_MAX_U = 1.6;          // fillet radius at full rounding
  var CORNER_MIN_TURN = 25 * DEG; // a vertex turning more is a corner
  var CORNER_NEIGHBOR_TURN = 8 * DEG; // ...unless a neighbor also turns
  var ARC_MAX_STEP_U = 1;         // arc samples are closer than this
  var ARC_MIN_TURN = 1.5 * DEG;   // smaller turns are straight
  var ARC_MIN_TOTAL = 15 * DEG;   // smaller total turns are not arcs
  var RUN_MAX_TURN = 10 * DEG;    // a straight run ends past this turn
  var NEEDLE_TURN = 170 * DEG;    // sharper corners are needles
  var EDGE_SHARE = 0.45;          // fillet cut-back cap, share of run
  var MIN_STEP_U = 0.03;          // closer new points are dropped
  var BASE_STROKE_U = 2;          // stroke of the 24u grid at weight 0

  function vertexTurns(pts) {
    var n = pts.length;
    var turns = new Array(n);
    for (var i = 0; i < n; i++) {
      var a = pts[(i - 1 + n) % n], p = pts[i], b = pts[(i + 1) % n];
      var e1x = p[0] - a[0], e1y = p[1] - a[1];
      var e2x = b[0] - p[0], e2y = b[1] - p[1];
      turns[i] = Math.atan2(e1x * e2y - e1y * e2x, e1x * e2x + e1y * e2y);
    }
    return turns;
  }

  function classifyVertices(pts, turns) {
    // 'corner' | 'arc' | null per vertex. A sharp turn next to another
    // turn less than ARC_MAX_STEP_U away is part of a tight arc.
    var n = turns.length;
    function near(a, b) {
      return Math.hypot(pts[a][0] - pts[b][0], pts[a][1] - pts[b][1]) < ARC_MAX_STEP_U;
    }
    var kind = new Array(n);
    for (var i = 0; i < n; i++) {
      var t = turns[i], at = Math.abs(t);
      kind[i] = null;
      if (at < ARC_MIN_TURN) continue;
      if (at >= CORNER_MIN_TURN) {
        var tp = turns[(i - 1 + n) % n], tn = turns[(i + 1) % n];
        var paired = (tp * t > 0 && Math.abs(tp) >= CORNER_NEIGHBOR_TURN
                      && near(i, (i - 1 + n) % n))
          || (tn * t > 0 && Math.abs(tn) >= CORNER_NEIGHBOR_TURN && near(i, (i + 1) % n));
        if (!paired) { kind[i] = 'corner'; continue; }
      }
      kind[i] = 'arc';
    }
    return kind;
  }

  function arcRuns(turns, kind) {
    // Maximal cyclic runs of same-direction arc vertices, as
    // {start, count, total}. A loop that is all arc is one closed run.
    var n = turns.length;
    var runs = [];
    var begin = -1;
    for (var i = 0; i < n; i++) {
      if (kind[i] !== 'arc') { begin = i; break; }
    }
    if (begin < 0) {
      var sum = 0, sameSign = true;
      for (var c = 0; c < n; c++) {
        sum += turns[c];
        if (turns[c] * turns[0] <= 0) sameSign = false;
      }
      if (sameSign) runs.push({ start: 0, count: n, total: sum, closed: true });
      return runs;
    }
    var cur = null;
    for (var k = 1; k <= n; k++) {
      var v = (begin + k) % n;
      var isArc = kind[v] === 'arc' && k < n;
      if (isArc && cur && turns[v] * cur.total > 0) {
        cur.count++; cur.total += turns[v];
        continue;
      }
      if (cur && Math.abs(cur.total) >= ARC_MIN_TOTAL) runs.push(cur);
      cur = isArc ? { start: v, count: 1, total: turns[v], closed: false } : null;
    }
    return runs;
  }

  function walkRun(pts, turns, kind, i, dir) {
    // Walk from vertex i along a straight run; stop at the next
    // feature or once the run has turned RUN_MAX_TURN. Returns the run
    // length and the number of vertices passed.
    var n = pts.length;
    var len = 0, acc = 0, prev = i;
    for (var step = 1; step < n; step++) {
      var j = ((i + dir * step) % n + n) % n;
      len += Math.hypot(pts[j][0] - pts[prev][0], pts[j][1] - pts[prev][1]);
      if (kind[j] !== null) return { len: len, count: step, end: j };
      acc += turns[j];
      if (Math.abs(acc) > RUN_MAX_TURN) return { len: len, count: step, end: j };
      prev = j;
    }
    return { len: len, count: n - 1, end: i };
  }

  function pointAlong(pts, i, dir, d) {
    // The point at path distance d from vertex i, and the vertices
    // closer than d (they are replaced).
    var n = pts.length;
    var passed = [];
    var prev = pts[i], left = d;
    for (var step = 1; step < n; step++) {
      var j = ((i + dir * step) % n + n) % n;
      var q = pts[j];
      var len = Math.hypot(q[0] - prev[0], q[1] - prev[1]);
      if (len >= left) {
        var f = len > 0 ? left / len : 0;
        return { pt: [prev[0] + (q[0] - prev[0]) * f,
                      prev[1] + (q[1] - prev[1]) * f], passed: passed };
      }
      left -= len;
      passed.push(j);
      prev = q;
    }
    return null;
  }

  function cornerCurve(t0, c, t1, exponent, steps) {
    // Superellipse quadrant from t0 to t1 inside the corner c, in the
    // affine frame of the corner's legs. Exponent 2 is an ellipse
    // (a circle for a right corner with equal legs); larger exponents
    // move the curve toward the corner.
    var out = [];
    var u0 = t0[0] - c[0], u1 = t0[1] - c[1];
    var v0 = t1[0] - c[0], v1 = t1[1] - c[1];
    for (var k = 0; k <= steps; k++) {
      var phi = (k / steps) * Math.PI / 2;
      var x = Math.pow(Math.max(0, Math.cos(phi)), 2 / exponent);
      var y = Math.pow(Math.max(0, Math.sin(phi)), 2 / exponent);
      out.push([c[0] + (1 - y) * u0 + (1 - x) * v0,
                c[1] + (1 - y) * u1 + (1 - x) * v1]);
    }
    return out;
  }

  function loopSegments(pts) {
    var segs = [];
    for (var k = 0; k < pts.length; k++) {
      var a = pts[k], b = pts[(k + 1) % pts.length];
      segs.push([a[0], a[1], b[0], b[1],
                 Math.min(a[0], b[0]), Math.min(a[1], b[1]),
                 Math.max(a[0], b[0]), Math.max(a[1], b[1])]);
    }
    return segs;
  }

  function pointSegDist(px, py, s) {
    var dx = s[2] - s[0], dy = s[3] - s[1];
    var l2 = dx * dx + dy * dy;
    var t = l2 > 0 ? ((px - s[0]) * dx + (py - s[1]) * dy) / l2 : 0;
    if (t < 0) t = 0; else if (t > 1) t = 1;
    return Math.hypot(px - s[0] - t * dx, py - s[1] - t * dy);
  }

  function clearance(points, segsByLoop, li, skipFrom, skipCount, cap) {
    // Smallest distance from the polyline points to each loop, capped
    // at cap (one entry per loop).
    // Same-loop segments in the cyclic window [skipFrom, +skipCount)
    // are the feature's own neighborhood and do not count.
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (var i = 0; i < points.length; i++) {
      var p = points[i];
      if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0];
      if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1];
    }
    x0 -= cap; y0 -= cap; x1 += cap; y1 += cap;
    var own = loopSegments(points);
    own.pop(); // points are an open polyline
    var result = [];
    for (var L = 0; L < segsByLoop.length; L++) {
      var best = cap;
      var segs = segsByLoop[L];
      var n = segs.length;
      for (var k = 0; k < n; k++) {
        var s = segs[k];
        if (s[6] < x0 || s[4] > x1 || s[7] < y0 || s[5] > y1) continue;
        if (L === li && ((k - skipFrom) % n + n) % n < skipCount) continue;
        for (var q = 0; q < points.length; q++) {
          var d = pointSegDist(points[q][0], points[q][1], s);
          if (d < best) best = d;
        }
        // Both directions: a sharp vertex of the other loop can come
        // close to a new segment between two new points.
        for (var o = 0; o < own.length; o++) {
          var e = pointSegDist(s[0], s[1], own[o]);
          if (e < best) best = e;
        }
      }
      result.push(best);
    }
    return result;
  }

  function insideFrame(points) {
    for (var i = 0; i < points.length; i++) {
      var p = points[i];
      if (p[0] < 0 || p[1] < 0 || p[0] > GRID || p[1] > GRID) return false;
    }
    return true;
  }

  function guardOk(oldPts, newPts, segs, li, skipFrom, skipCount, stroke) {
    // segs.before: every loop as it entered this step; segs.now: with
    // the loops changed so far, so two changes cannot add up.
    if (!insideFrame(newPts) && insideFrame(oldPts)) return false;
    // Per loop, so a wide gap on one side cannot hide a narrowed gap
    // on the other.
    var before = clearance(oldPts, segs.before, li, skipFrom, skipCount, stroke);
    var after = clearance(newPts, segs.now, li, skipFrom, skipCount, stroke);
    for (var L = 0; L < after.length; L++) {
      if (after[L] < Math.min(before[L], stroke) - 1e-6) return false;
    }
    return true;
  }

  function strictCross(p, q, s) {
    // Proper crossing only: touching at an end point does not count.
    function orient(ax, ay, bx, by, cx, cy) {
      return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    }
    var o1 = orient(p[0], p[1], q[0], q[1], s[0], s[1]);
    var o2 = orient(p[0], p[1], q[0], q[1], s[2], s[3]);
    var o3 = orient(s[0], s[1], s[2], s[3], p[0], p[1]);
    var o4 = orient(s[0], s[1], s[2], s[3], q[0], q[1]);
    return o1 * o2 < -1e-12 && o3 * o4 < -1e-12;
  }

  function sharesVertex(s, p, q) {
    return (s[0] === p[0] && s[1] === p[1]) || (s[2] === p[0] && s[3] === p[1])
      || (s[0] === q[0] && s[1] === q[1]) || (s[2] === q[0] && s[3] === q[1]);
  }

  function crossesAny(poly, segs, li, pts, replaced, accepted) {
    // True when the polyline properly crosses a segment of any loop.
    // Same-loop segments that touch a replaced vertex are skipped: the
    // polyline replaces them.
    var n = pts.length;
    for (var a = 0; a + 1 < poly.length; a++) {
      var p = poly[a], q = poly[a + 1];
      var x0 = Math.min(p[0], q[0]), x1 = Math.max(p[0], q[0]);
      var y0 = Math.min(p[1], q[1]), y1 = Math.max(p[1], q[1]);
      for (var L = 0; L < segs.length; L++) {
        var list = segs[L];
        for (var k = 0; k < list.length; k++) {
          var s = list[k];
          if (s[6] < x0 || s[4] > x1 || s[7] < y0 || s[5] > y1) continue;
          if (L === li && (replaced[k] || replaced[(k + 1) % n])) continue;
          if (strictCross(p, q, s)) return true;
          // A touch rounds into a crossing at 0.01u, so it counts too.
          // The polyline's two end points on each side lie on the kept
          // loop by construction, so only the inner points count.
          if (a > 1 && a < poly.length - 2 && pointSegDist(p[0], p[1], s) < MIN_STEP_U
              && !(L === li && sharesVertex(s, poly[0], poly[poly.length - 1]))) return true;
        }
      }
      // Curves already accepted on this loop: two close corners must
      // not fold over each other.
      for (var e = 0; e < accepted.length; e++) {
        var acc = accepted[e];
        for (var t = 0; t + 1 < acc.length; t++) {
          var u = acc[t], w = acc[t + 1];
          var us = [u[0], u[1], w[0], w[1]];
          if (strictCross(p, q, us)) return true;
          if (a > 1 && a < poly.length - 2 && pointSegDist(p[0], p[1], us) < MIN_STEP_U
              && !sharesVertex(us, poly[0], poly[poly.length - 1])) return true;
        }
      }
    }
    return false;
  }

  function editPolyline(pts, verts, curve) {
    // The replaced vertex set, and the curve joined to the kept
    // vertices on both sides.
    var n = pts.length;
    var replaced = {};
    verts.forEach(function (v) { replaced[v] = true; });
    var before = -1, after = -1;
    verts.forEach(function (v) {
      if (!replaced[(v - 1 + n) % n]) before = (v - 1 + n) % n;
      if (!replaced[(v + 1) % n]) after = (v + 1) % n;
    });
    var poly = curve.slice();
    if (before >= 0) poly.unshift(pts[before]);
    if (after >= 0) poly.push(pts[after]);
    return { replaced: replaced, poly: poly };
  }

  function roundLoop(pts, li, segsByLoop, opts) {
    // Fillets the hard corners of one loop. Returns {loop, changed,
    // held}. opts: {radius, stroke}.
    var n = pts.length;
    var res = { loop: pts, changed: 0, held: 0 };
    if (n < 4) return res;
    var turns = vertexTurns(pts);
    var kind = classifyVertices(pts, turns);
    var edits = []; // {verts: [...], points: [...]}
    var accepted = []; // joined polylines of the accepted edits
    function window(fromV, count) {
      return { from: ((fromV % n) + n) % n, count: Math.min(n, count) };
    }

    if (opts.radius > 0) {
      for (var i = 0; i < n; i++) {
        // A needle (a turn near 180 degrees, left by a miter offset)
        // has no corner to round.
        if (kind[i] !== 'corner' || Math.abs(turns[i]) > NEEDLE_TURN) continue;
        var back = walkRun(pts, turns, kind, i, -1);
        var fwd = walkRun(pts, turns, kind, i, 1);
        // A needle at the end of a run lies on the same line: a fillet
        // next to it leaves a zero-width fold.
        if (Math.abs(turns[back.end]) > NEEDLE_TURN
            || Math.abs(turns[fwd.end]) > NEEDLE_TURN) continue;
        var half = (Math.PI - Math.abs(turns[i])) / 2;
        var cut = Math.min(opts.radius / Math.tan(half),
                           EDGE_SHARE * Math.min(back.len, fwd.len));
        if (!(cut > 1e-3)) continue;
        var a = pointAlong(pts, i, -1, cut), b = pointAlong(pts, i, 1, cut);
        if (!a || !b) continue;
        var curve = cornerCurve(a.pt, pts[i], b.pt, 2, 4);
        var w = window(i - back.count, back.count + fwd.count);
        var old = [a.pt, pts[i], b.pt];
        var fverts = a.passed.concat([i], b.passed);
        var fe = editPolyline(pts, fverts, curve);
        if (!guardOk(old, curve, segsByLoop, li, w.from, w.count, opts.stroke)
            || crossesAny(fe.poly, segsByLoop.now, li, pts, fe.replaced, accepted)) {
          res.held++;
          continue;
        }
        edits.push({ verts: fverts, points: curve });
        accepted.push(fe.poly);
      }
    }
    if (!edits.length) return res;

    var owner = new Array(n);
    edits.forEach(function (e, ei) {
      e.verts.forEach(function (v) { owner[v] = ei; });
    });
    var out = [], emitted = {};
    for (var o = 0; o < n; o++) {
      var ei = owner[o];
      if (ei === undefined) { out.push(pts[o]); continue; }
      if (emitted[ei]) continue;
      emitted[ei] = true;
      // New points closer than MIN_STEP_U to the previous point fold
      // when path data rounds them to 0.01u.
      edits[ei].points.forEach(function (p) {
        var prev = out[out.length - 1];
        if (prev && Math.hypot(p[0] - prev[0], p[1] - prev[1]) < MIN_STEP_U) return;
        out.push(p);
      });
    }
    out = cleanLoop(out);
    if (out.length < 3) return res;
    res.loop = out;
    res.changed = edits.length;
    return res;
  }

  function roundKeepFlags(master, protectDots) {
    // true for each surface whose loops must not change: protected
    // dots (as in offsetMaster), parts tagged round: false, and parts
    // with role 'protected'.
    var dots = master.surfaces.map(isDot);
    var hasBody = dots.indexOf(false) >= 0;
    return master.surfaces.map(function (s, i) {
      return s.round === false || s.role === 'protected'
        || (protectDots !== false && hasBody && dots[i]);
    });
  }

  function roundMaster(master, roundness, authored, keep, delta) {
    // Returns {master, changed, held}. keep: per-surface flags from
    // roundKeepFlags (indices match the surfaces of master).
    var opts = { radius: 0,
                 stroke: Math.max(0.5, BASE_STROKE_U + 2 * (delta || 0)) };
    if (roundness > authored) {
      opts.radius = ROUND_MAX_U * (roundness - authored) / Math.max(1e-9, 1 - authored);
    }
    var loops = [], where = [];
    master.surfaces.forEach(function (s, si) {
      loops.push(s.outer); where.push([si, -1]);
      s.holes.forEach(function (h, hi) { loops.push(h); where.push([si, hi]); });
    });
    var segsBefore = loops.map(loopSegments);
    var segs = { before: segsBefore, now: segsBefore.slice() };
    var out = { surfaces: master.surfaces.map(function (s) {
      var c = { outer: s.outer, holes: s.holes.slice() };
      if (s.depth !== undefined) c.depth = s.depth;
      if (s.opacity !== undefined) c.opacity = s.opacity;
      return c;
    }), critical: master.critical || null };
    var changed = 0, held = 0;
    for (var li = 0; li < loops.length; li++) {
      var si = where[li][0], hi = where[li][1];
      if (keep[si]) continue;
      var r = roundLoop(cleanLoop(loops[li]), li, segs, opts);
      changed += r.changed; held += r.held;
      if (!r.changed) continue;
      segs.now[li] = loopSegments(r.loop);
      if (hi < 0) out.surfaces[si].outer = r.loop;
      else out.surfaces[si].holes[hi] = r.loop;
    }
    return { master: out, changed: changed, held: held };
  }

  function authoredRoundness(master) {
    return (master.axes && typeof master.axes.roundness === 'number')
      ? master.axes.roundness : DEFAULT_AUTHORED_ROUNDNESS;
  }

  var _animator = null;
  function resolveAnimator() {
    // The animator (topology/animator.js) pairs and aligns the loops of
    // two masters. It is resolved lazily, like the v3 decoder.
    if (_animator) return _animator;
    if (typeof require === 'function') {
      try { _animator = require('./animator'); } catch (e) { /* fall through */ }
    }
    if (!_animator && global.TopoAnimator) _animator = global.TopoAnimator;
    return _animator;
  }

  function pointCompatible(a, b) {
    // Same surfaces, holes and point counts, loop for loop: the masters
    // were drawn as a compatible pair (as font masters are), so points
    // blend index to index with no alignment search.
    if (a.surfaces.length !== b.surfaces.length) return false;
    for (var i = 0; i < a.surfaces.length; i++) {
      var sa = a.surfaces[i], sb = b.surfaces[i];
      if (sa.outer.length !== sb.outer.length || sa.holes.length !== sb.holes.length) return false;
      for (var h = 0; h < sa.holes.length; h++) {
        if (sa.holes[h].length !== sb.holes[h].length) return false;
      }
    }
    return true;
  }

  function lerpMaster(a, b, t) {
    function lerp(la, lb) {
      return la.map(function (p, k) {
        return [p[0] + (lb[k][0] - p[0]) * t, p[1] + (lb[k][1] - p[1]) * t];
      });
    }
    return { surfaces: a.surfaces.map(function (sa, i) {
      var sb = b.surfaces[i];
      return { outer: lerp(sa.outer, sb.outer),
               holes: sa.holes.map(function (h, k) { return lerp(h, sb.holes[k]); }) };
    }) };
  }

  function sharpAnchorFor(master, roundness) {
    // The master for a request below the authored roundness.
    // Returns {master, mode, flag}: mode 'anchor' (exact), 'blend',
    // 'snap' or 'none' (no sharp anchor: the as-drawn master).
    var drawn = authoredRoundness(master);
    var below = (master.anchors || []).filter(function (a) {
      return authoredRoundness(a) < drawn;
    }).sort(function (a, b) { return authoredRoundness(a) - authoredRoundness(b); });
    if (!below.length) {
      return { master: master, mode: 'none',
               flag: 'needs an authored sharp master' };
    }
    var lo = null, hi = master;
    for (var i = 0; i < below.length; i++) {
      var r = authoredRoundness(below[i]);
      if (r === roundness) return { master: below[i], mode: 'anchor' };
      if (r < roundness) lo = below[i];
      else { hi = below[i]; break; }
    }
    if (!lo) return { master: below[0], mode: 'snap', flag: 'below the lowest anchor' };
    var rLo = authoredRoundness(lo), rHi = authoredRoundness(hi);
    var t = (roundness - rLo) / (rHi - rLo);
    var anim = resolveAnimator();
    var frame = pointCompatible(lo, hi) ? lerpMaster(lo, hi, t)
      : (anim && anim.sameSignature(lo, hi)) ? anim.morphFrame(lo, hi, t) : null;
    if (frame) {
      // Blend frames keep the caps of the nearer anchor; its death
      // schedule indexes its own loops, so it is left out.
      var near = t < 0.5 ? lo : hi;
      var crit = near.critical || master.critical || null;
      var blended = { surfaces: frame.surfaces, critical: null };
      if (crit) {
        blended.critical = {};
        Object.keys(crit).forEach(function (k) {
          if (k !== 'deaths') blended.critical[k] = crit[k];
        });
      }
      return { master: blended, mode: 'blend' };
    }
    return { master: t < 0.5 ? lo : hi, mode: 'snap',
             flag: anim ? 'anchors differ in structure; snapped to the nearer anchor'
                        : 'animator not loaded; snapped to the nearer anchor' };
  }

  function sharpFeatures(master, protectDots) {
    // Arcs and rounded corners (runs of small same-direction turns) on
    // the parts a sharp theme would change. A glyph with any needs an
    // authored sharp master (GR10 flag).
    var keep = roundKeepFlags(master, protectDots);
    var count = 0;
    master.surfaces.forEach(function (s, si) {
      if (keep[si]) return;
      [s.outer].concat(s.holes).forEach(function (loop) {
        var pts = cleanLoop(loop);
        if (pts.length < 4) return;
        var turns = vertexTurns(pts);
        count += arcRuns(turns, classifyVertices(pts, turns)).length;
      });
    });
    return count;
  }

  function roundnessFromCSS(value) {
    // A --icon-roundness value (string or number) -> 0..1, or
    // undefined when it is empty or not a number.
    var v = typeof value === 'number' ? value : parseFloat(String(value || '').trim());
    if (!isFinite(v)) return undefined;
    return Math.min(1, Math.max(0, v));
  }

  // ------------------------------------------------------------------
  // Size (opsz): apply the death schedule from critical.deaths.
  // A feature is dead when its death size_px exceeds the requested size.
  // ------------------------------------------------------------------

  // GR9 small-size topology gate: smallSizeTopology 'keep' (default) keeps
  // parts under minFeaturePx (px at the target size); 'drop' deletes them.
  function sizeParams(opts) {
    var keep = !opts || opts.smallSizeTopology === undefined || opts.smallSizeTopology === 'keep';
    if (!keep && opts.smallSizeTopology !== 'drop') throw new TypeError('smallSizeTopology must be keep or drop');
    var m = opts && opts.minFeaturePx !== undefined ? opts.minFeaturePx : 1;
    if (typeof m !== 'number' || !isFinite(m)) throw new TypeError('minFeaturePx must be a finite number');
    return { keep: keep, minFeaturePx: Math.max(0, m) };
  }

  function applyOpsz(master, size, warnings, params) {
    var critical = master.critical;
    var P = params || sizeParams();
    if (!critical || !critical.deaths || !critical.deaths.length) {
      return { master: master, dead: [], kept: [] };
    }
    if (P.keep) {
      var kept = critical.deaths.filter(function (d) {
        return size < GRID && d.size_px * P.minFeaturePx > size;
      });
      if (kept.length) warnings.push('small-size: kept ' + kept.length + ' part(s) under ' + P.minFeaturePx + 'px');
      return { master: master, dead: [], kept: kept };
    }
    var deadHoles = {};   // surface index -> Set of hole indices
    var deadSurfaces = {}; // surface index -> true
    var dead = [];
    var skipped = [];
    critical.deaths.forEach(function (d) {
      if (!(d.size_px * P.minFeaturePx > size)) return;
      // Detail preservation: a feature drawn in the 24px master survives at
      // 24px and above, whatever the death estimate says.
      if (size >= GRID) return;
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
        if (s.role !== undefined) c.role = s.role;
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
        if (s.role !== undefined) c.role = s.role;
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
  // Scratch buffers for one loop's points in hundredths (grown on demand).
  var emitX = new Float64Array(512), emitY = new Float64Array(512);
  // What the previous number in the current run was: -1 none (a run
  // starts at M and again at l), 0 a number without '.', 1 one with '.'.
  var lastDot = -1;

  function numText(h) {
    // h: integer hundredths. The shortest decimal text, with a separator
    // before it only when needed: a '-' sign separates, and so does a
    // leading '.' after a number that already has a fraction.
    var neg = h < 0;
    var a = neg ? -h : h;
    var whole = Math.floor(a / 100);
    var frac = a - whole * 100;
    var t = whole ? String(whole) : '';
    if (frac) t += frac < 10 ? '.0' + frac : (frac % 10 ? '.' + frac : '.' + frac / 10);
    else if (!whole) t = '0';
    var prev = lastDot;
    lastDot = frac ? 1 : 0;
    if (neg) return '-' + t;
    if (prev < 0) return t;
    if (prev === 1 && t.charCodeAt(0) === 46) return t;   // 46: '.'
    return ' ' + t;
  }

  function loopsToD(loops) {
    var d = '';
    for (var i = 0; i < loops.length; i++) {
      var pts = loops[i];
      if (!pts || pts.length < 3) continue;
      if (loopArea(pts) < DEG_AREA) continue; // degenerate: skip silently
      if (pts.length > emitX.length) {
        emitX = new Float64Array(pts.length * 2); emitY = new Float64Array(pts.length * 2);
      }
      var k = 0;
      for (var j = 0; j < pts.length; j++) {
        var x = Math.round(pts[j][0] * 100), y = Math.round(pts[j][1] * 100);
        if (k && emitX[k - 1] === x && emitY[k - 1] === y) continue;
        emitX[k] = x; emitY[k] = y; k++;
      }
      if (k > 1 && emitX[0] === emitX[k - 1] && emitY[0] === emitY[k - 1]) k--;
      if (k < 3) continue;
      lastDot = -1;
      d += 'M' + numText(emitX[0]) + numText(emitY[0]) + 'l';
      lastDot = -1;
      for (var m = 1; m < k; m++) {
        d += numText(emitX[m] - emitX[m - 1]) + numText(emitY[m] - emitY[m - 1]);
      }
      d += 'z';
    }
    return d;
  }

  function escAttr(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;');
  }

  function emitPaths(master, ink, wash, washOpacity, washLoops, secondary) {
    // Returns the inner <path> elements: wash under, ink over.
    var paths = [];
    if (washLoops && washLoops.length) {
      var wd = loopsToD(sameWinding(washLoops));
      if (wd) {
        paths.push('<path d="' + wd + '" fill="' + escAttr(wash)
          + '" fill-opacity="' + washOpacity + '" fill-rule="nonzero"/>');
      }
    }
    // Group ink surfaces by colour role and opacity (opacity: animator
    // frames only). Role "secondary" paints with the secondary colour;
    // every other surface paints with ink, so a master without roles
    // emits one path as before.
    var groups = {}; // role|opacity -> loops
    var order = [];
    master.surfaces.forEach(function (s) {
      var op = (s.opacity === undefined) ? 1 : s.opacity;
      var role = s.role === 'secondary' ? 'secondary' : 'primary';
      var key = role + '|' + op;
      if (!groups[key]) { groups[key] = []; order.push(key); }
      groups[key].push(s.outer);
      s.holes.forEach(function (h) { groups[key].push(h); });
    });
    order.sort(function (a, b) { return (a < b) ? -1 : (a > b) ? 1 : 0; });
    order.forEach(function (key) {
      var d = loopsToD(groups[key]);
      if (!d) return;
      var role = key.split('|')[0], op = parseFloat(key.split('|')[1]);
      var extra = (op === 1) ? '' : ' fill-opacity="' + op + '"';
      var fill = role === 'secondary' ? secondary : ink;
      paths.push('<path d="' + d + '" fill="' + escAttr(fill) + '"'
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
   * @param {string} [opts.smallSizeTopology='keep'] - or 'drop' (GR9).
   * @param {number} [opts.minFeaturePx=1] - readable floor, px.
   * @param {number[]} [opts.transform] - affine matrix [a,b,c,d,e,f]
   *   (SVG convention), applied after weight/size. Degenerate matrices
   *   (|det| < 1e-6) throw RangeError.
   * @param {boolean} [opts.protectDots=true] - keep dots (small,
   *   compact, hole-free surfaces) the same size when weight changes.
   * @param {number} [opts.roundness] - GR10 theme axis, 0 (sharp) to 1
   *   (round); the theme token is --icon-roundness (see
   *   roundnessFromCSS). Default: the master's authored roundness
   *   (axes.roundness; 0.5, "as drawn", when the master has none),
   *   which renders the master unchanged. Sharper values select the
   *   designer's sharp anchor (master.anchors, axes {roundness: 0}) or
   *   blend toward it; with no anchor the master renders unchanged and
   *   result.roundFlag says it needs one. Rounder values fillet hard
   *   corners after weight, before size and the matrix. Dots and parts
   *   tagged round: false or role 'protected' never change.
   * @param {Object} [opts.colors] - {ink, wash, washOpacity}.
   *   Defaults: ink 'currentColor', wash '#2563eb', washOpacity 0.45.
   *   colors.secondary paints surfaces whose role is "secondary"
   *   (default: var(--icon-secondary, currentColor)).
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
   *   deadFeatures, keptParts, surfaces, holes, roundness, roundMode,
   *   roundFlag, roundChanged, roundHeld}
   *   svg is the full <svg> string (viewBox 0 0 24 24, width/height =
   *   size). warnings lists every fallback, clamp and unapplied death.
   */
  function escapeText(text) {
    return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  // grid: units of the path data (an exact master's own size, else 24).
  function svgOpen(size, opts, grid) {
    var a11y = (typeof opts.title === 'string' && opts.title)
      ? ' role="img">' + '<title>' + escapeText(opts.title) + '</title>'
      : ' aria-hidden="true" focusable="false">';
    var g = grid || GRID;
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + g + ' ' + g + '"'
      + ' width="' + size + '" height="' + size + '"' + a11y;
  }

  function exactResult(master, size, opts, warnings, variant,
                       requestedVariant, weight) {
    var colors = opts.colors || {};
    var ink = colors.ink || DEFAULT_INK;
    var secondary = colors.secondary || DEFAULT_SECONDARY;
    var paths = master.exact.map(function (p) {
      var fill = p.role === 'secondary' ? secondary : ink;
      return '<path d="' + escAttr(p.d) + '" fill="' + escAttr(fill) + '"'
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
      svg: svgOpen(size, opts, (master.axes && master.axes.size) || GRID) + paths + '</svg>',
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

  // ------------------------------------------------------------------
  // GR6 containment + pixel precision
  // ------------------------------------------------------------------

  var CONTAIN_MIN_SCALE = 0.92;

  function masterBounds(master) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    master.surfaces.forEach(function (s) {
      s.outer.forEach(function (p) {
        if (p[0] < b[0]) b[0] = p[0];
        if (p[1] < b[1]) b[1] = p[1];
        if (p[0] > b[2]) b[2] = p[0];
        if (p[1] > b[3]) b[3] = p[1];
      });
    });
    return b;
  }

  // One axis: where [lo, hi] goes so it stays inside [m, 24 - m]; with snapOn,
  // the edge nearer the frame moves onto the pixel grid (px = 24 / size units,
  // at most half a pixel) and the far edge is trimmed or grown by at most a
  // quarter pixel so it does not end in a faint sliver. Returns the new
  // [lo, hi].
  function containAxis(lo, hi, m, px, snapOn) {
    if (lo < m) { hi += m - lo; lo = m; }
    if (hi > 24 - m) { lo -= hi - (24 - m); hi = 24 - m; }
    if (!snapOn) return [lo, hi];
    var nearLo = lo - m <= 24 - m - hi;
    var edge = nearLo ? lo : hi;
    var snap = Math.round(edge / px) * px - edge;
    if (Math.abs(snap) <= px / 2 + 1e-9 && lo + snap >= m - 1e-9 && hi + snap <= 24 - m + 1e-9) { lo += snap; hi += snap; }
    var far = nearLo ? hi : lo;
    var f = far / px - Math.floor(far / px + 1e-9);
    var trim = 0;
    if (nearLo) { if (f > 1e-6 && f < 0.25) trim = -f * px; else if (f > 0.75 && hi + (1 - f) * px <= 24 - m + 1e-9) trim = (1 - f) * px; hi += trim; }
    else { if (f > 0.75) trim = (1 - f) * px; else if (f > 1e-6 && f < 0.25 && lo - f * px >= m - 1e-9) trim = -f * px; lo += trim; }
    return [lo, hi];
  }

  // Map [a0, a1] onto [b0, b1]: [scale, shift].
  function axisMap(a0, a1, b0, b1) {
    var k = (a1 - a0) > 1e-9 ? (b1 - b0) / (a1 - a0) : 1;
    return [k, b0 - a0 * k];
  }

  // GR14 growth factor of the live area at a size (px), from the drawn
  // small masters; linear between the measured sizes, 1 at 24px and above.
  var LIVE_AREA = [[12, 1.2], [16, 1.143], [20, 1.111], [24, 1]];
  function liveAreaFactor(size) {
    if (size <= LIVE_AREA[0][0]) return LIVE_AREA[0][1];
    for (var i = 1; i < LIVE_AREA.length; i++) {
      var a = LIVE_AREA[i - 1], b = LIVE_AREA[i];
      if (size <= b[0]) return a[1] + (b[1] - a[1]) * (size - a[0]) / (b[0] - a[0]);
    }
    return 1;
  }

  function liveAreaMatrix(master, size, mode, margin) {
    var f = liveAreaFactor(size);
    if (f <= 1) return { matrix: null, factor: 1 };
    var b = masterBounds(master), room = 24 - 2 * margin;
    var w = Math.max(b[2] - b[0], 1e-9), h = Math.max(b[3] - b[1], 1e-9);
    var kx = Math.min(f, room / w), ky = Math.min(f, room / h);
    if (mode !== 'short-axis') kx = ky = Math.min(kx, ky);
    var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
    // grow about the glyph's centre; containment (d2) then moves it inside
    return { matrix: [kx, 0, 0, ky, cx * (1 - kx), cy * (1 - ky)], factor: f, scale: [kx, ky] };
  }

  function containMaster(master, size, margin, pixelSnap) {
    var b = masterBounds(master), px = 24 / size;
    // at 24px the 24u grid is the drawn masters' own grid: snap only when asked
    var snapOn = pixelSnap === undefined ? size < 24 : !!pixelSnap;
    var room = 24 - 2 * margin, w = b[2] - b[0], h = b[3] - b[1];
    var k = Math.min(1, room / Math.max(w, 1e-9), room / Math.max(h, 1e-9));
    var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
    var x = containAxis(cx - w * k / 2, cx + w * k / 2, margin, px, snapOn);
    var y = containAxis(cy - h * k / 2, cy + h * k / 2, margin, px, snapOn);
    var mx = axisMap(b[0], b[2], x[0], x[1]), my = axisMap(b[1], b[3], y[0], y[1]);
    var moved = Math.abs(mx[0] - 1) > 1e-9 || Math.abs(my[0] - 1) > 1e-9 || Math.abs(mx[1]) > 1e-9 || Math.abs(my[1]) > 1e-9;
    return {
      matrix: moved ? [mx[0], 0, 0, my[0], mx[1], my[1]] : null,
      scale: k, axisScale: [mx[0], my[0]], shift: [mx[1], my[1]],
      flag: k < CONTAIN_MIN_SCALE ? 'containment: shrunk to ' + k.toFixed(3) + ' to fit the safe area; ship the drawn master' : null
    };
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
    var drawnRoundness = authoredRoundness(master);
    var roundness = (opts.roundness === undefined || opts.roundness === null)
      ? drawnRoundness : opts.roundness;
    if (typeof roundness !== 'number' || !isFinite(roundness)) {
      throw new TypeError('roundness must be a finite number from 0 (sharp) to 1 (round)');
    }
    if (roundness < 0 || roundness > 1) {
      warnings.push('roundness ' + roundness + ' clamped to 0..1');
      roundness = Math.min(1, Math.max(0, roundness));
    }
    // (a2) Sharper than drawn: an authored anchor, a blend of two, or
    // the as-drawn master with a flag (GR10).
    var roundMode = null, roundFlag = null;
    if (roundness < drawnRoundness && master.round !== false) {
      var pick = sharpAnchorFor(master, roundness);
      master = pick.master;
      roundMode = pick.mode;
      roundFlag = pick.flag || null;
      if (roundFlag) warnings.push('roundness ' + roundness + ': ' + roundFlag);
    }
    var critical = master.critical || null;
    var roundKeep = roundKeepFlags(master, opts.protectDots);
    var roundOptOut = master.round === false;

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
      var filledRule = opts.filledRule !== undefined ? opts.filledRule
        : (/filled/.test(variant) ? FILLED_RULE : null);
      if (delta !== 0) {
        var attempt = delta;
        var applied = null;
        var lastReason = null;
        var baseArea = inkArea(master);
        for (var tries = 0; tries < 7 && applied === null; tries++) {
          var res = offsetMaster(master, attempt, opts.protectDots, filledRule);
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

    // (b2) Roundness (GR10): after weight, so a heavier weight is
    // rounded at its own corners; before the wash selection, so the
    // wash uses the rounded holes.
    var roundChanged = 0, roundHeld = 0;
    if (roundness > drawnRoundness && !roundOptOut) {
      roundMode = 'generated';
      var rr = roundMaster(master, roundness, drawnRoundness, roundKeep, delta);
      master = rr.master;
      roundChanged = rr.changed;
      roundHeld = rr.held;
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
    var deadFeatures = [], keptParts = [];
    if (critical) {
      var opsz = applyOpsz(master, size, warnings, sizeParams(opts));
      master = opsz.master;
      deadFeatures = opsz.dead;
      keptParts = opsz.kept || [];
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

    // (d1) Small-size live area (GR14): below 24px the drawn small masters
    // remove padding and grow the drawing uniformly (12px x1.2, 16px x1.143,
    // 20px x1.111, measured on 2,600+ hand-drawn small masters). The aspect
    // stays; containment (d2) then clamps the long axis at the frame.
    // opts.liveArea: 'uniform' (default), 'short-axis' (the short axis keeps
    // growing when the long one hits the frame; an opt-in per glyph), or false.
    var liveArea = null;
    if (size < GRID && opts.liveArea !== false && master.surfaces.length) {
      liveArea = liveAreaMatrix(master, size, opts.liveArea || 'uniform', opts.safeMargin || 0);
      if (liveArea.matrix) {
        master = applyMatrix(master, liveArea.matrix);
        washLoops = washLoops.map(function (l) { return applyMatrixToLoop(l, liveArea.matrix); });
      }
      if (liveArea.flag) warnings.push(liveArea.flag);
    }

    // (d2) Containment and pixel precision (GR6): always the last geometric
    // stage. Ink must stay inside the safe area (the frame minus
    // opts.safeMargin, default 0, the margin drawn masters use). When it
    // does not: move it inward when it fits, else scale it about its centre.
    // Then, below 24px (or with opts.pixelSnap), move it so the outer edge
    // nearer the frame lands on a whole pixel at the target size (at most half
    // a pixel, never out of the safe area), and trim or grow the far edge by
    // at most a quarter pixel, so no sub-pixel sliver renders at an edge. A shrink below
    // CONTAIN_MIN_SCALE flags the variant for its drawn master.
    var contained = null;
    if (opts.containment !== false && master.surfaces.length) {
      contained = containMaster(master, size, opts.safeMargin || 0, opts.pixelSnap);
      if (contained.matrix) {
        master = applyMatrix(master, contained.matrix);
        washLoops = washLoops.map(function (l) { return applyMatrixToLoop(l, contained.matrix); });
      }
      if (contained.flag) warnings.push(contained.flag);
    }

    // (e) Emit.
    if (!master.surfaces.length) {
      warnings.push('no surfaces left after opsz at size ' + size
        + 'px; emitting an empty icon');
    }
    var secondary = colors.secondary || DEFAULT_SECONDARY;
    var inner = emitPaths(master, ink, wash, washOpacity,
      variant === 'duotone' ? washLoops : [], secondary);
    var svg = svgOpen(size, opts) + inner + '</svg>';

    var holes = 0;
    master.surfaces.forEach(function (s) { holes += s.holes.length; });
    return {
      svg: svg,
      bounds: master.surfaces.length ? masterBounds(master) : null,
      containment: contained,
      liveArea: liveArea,
      warnings: warnings,
      variant: variant,
      requestedVariant: requestedVariant,
      size: size,
      weight: weight,
      delta: delta,
      deltaRequested: deltaRequested,
      deltaCapped: deltaCapped,
      capReason: capReason,
      deadFeatures: deadFeatures, keptParts: keptParts,
      surfaces: master.surfaces.length,
      holes: holes,
      roundness: roundness,
      roundMode: roundMode,
      roundFlag: roundFlag,
      roundChanged: roundChanged,
      roundHeld: roundHeld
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
    roundnessFromCSS: roundnessFromCSS,
    sharpFeatures: sharpFeatures,
    // Internals exposed for QA / validation (not part of the public API):
    _offsetLoop: offsetLoop,
    _loopsToD: loopsToD,
    _offsetMaster: offsetMaster,
    _isDot: isDot,
    _roundMaster: roundMaster,
    _roundKeepFlags: roundKeepFlags,
    _sharpAnchorFor: sharpAnchorFor,
    _cornerCurve: cornerCurve,
    _loopSelfIntersects: loopSelfIntersects,
    _firstCrossing: firstCrossing,
    _signedArea: signedArea,
    _loopArea: loopArea,
    _inkArea: inkArea,
    _centroid: centroid,
    _cleanLoop: cleanLoop,
    _cloneMaster: cloneMaster,
    _applyOpsz: applyOpsz,
    _applyMatrix: applyMatrix,
    _containMaster: containMaster,
    _liveAreaFactor: liveAreaFactor,
    _holeRole: holeRole,
    _FILLED_RULE: FILLED_RULE,
    _masterBounds: masterBounds,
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
