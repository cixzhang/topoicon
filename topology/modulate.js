/* Weight as a topology modulation (GR17).
 *
 * A heavier or lighter weight moves every boundary point of the anchor
 * master's own path along its normal. Ink grows on one side of each edge:
 * the edge moves away from the ink by delta x factor (factor 1 for strokes
 * and silhouettes; a knockout contour of a filled glyph can use its own
 * factor). The output keeps the anchor's commands, letters and point
 * count, so a drawn master can be stored as a small delta against it
 * (GR1 tier 2).
 *
 *   TopoModulate.weight(paths, delta, params) -> [{rule, d}]
 *     paths   the anchor variant's exact paths ([{rule, d}], paint order)
 *     delta   offset per side in SVG units (+ heavier, - lighter)
 *     params  resolved parameters (see PARAMS; resolveParams merges levels)
 *
 *   TopoModulate.prepare(paths, params) -> prepared (cache it per glyph)
 *   TopoModulate.apply(prepared, delta) -> [{rule, d}]
 *
 * prepare() does the per-vertex work once: the unit normals, the miter
 * factor (1 / cos of half the corner turn, capped) and the handle-length
 * rate of each curve. apply() is one multiply-add per number.
 *
 * Point rule, for each on-curve point p with incoming normal a and
 * outgoing normal b (both pointing away from the ink):
 *   p' = p + delta x factor x (a + b) / (1 + a.b), length capped at
 *        miterCap x |delta x factor|
 * A cubic handle keeps its direction; its length changes as the curve's
 * radius changes (h' = h + dr x 4/3 tan(turn / 4)). A quadratic control
 * point moves like a corner. An arc keeps its flags; its radii change by dr.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.TopoModulate = factory();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // Every tuning number of this transform is a named parameter. Sets,
  // glyphs and themes override them (resolveParams); no other constants.
  var PARAMS = {
    strokePer100: { type: 'number', default: 0.25, min: 0, max: 2,
      doc: 'Stroke change in SVG units per 100 weight units; delta per side is half of it.' },
    anchorWeight: { type: 'number', default: 500, min: 100, max: 900,
      doc: 'Weight of the anchor master that the modulation starts from.' },
    miterCap: { type: 'number', default: 2, min: 1, max: 16,
      doc: 'Longest corner displacement, as a multiple of the per-side delta.' },
    outerFactor: { type: 'number', default: 1, min: -2, max: 2,
      doc: 'Factor for outer contours (silhouettes). With holeFactor it says where a closed stroke grows: 1 and 1 = centred; 0 and 2 = inward only (the silhouette stays); 2 and 0 = outward only.' },
    holeFactor: { type: 'number', default: 1, min: -2, max: 2,
      doc: 'Factor for hole contours (counters, knockouts). 1 = a hole shrinks as much as an outer edge grows; below 1 keeps counters more open; negative widens the hole like a stroke.' },
    weightScale: { type: 'number', default: 1, min: 0, max: 4,
      doc: 'Per-glyph or per-variant multiplier on the per-side delta (a fitted override).' },
    frameLock: { type: 'number', default: 1, min: 0, max: 1,
      doc: 'GR6: 1 = the ink never crosses the frame. For a heavier weight a point on the frame does not move outward (lighter weights move it inward, as the drawings do), every moved point (control points too) stays inside the frame less frameInset, and an arc that would bulge out keeps a smaller radius. 0 = off.' },
    roundTolerance: { type: 'number', default: 0.02, min: 0, max: 0.2,
      doc: 'A contour is a round part when its radius varies by at most this share (a disc, a ring, a badge). A round part that would cross the frame moves inward as a whole, with the parts inside it, instead of being flattened at the frame.' },
    frameInset: { type: 'number', default: 0, min: 0, max: 4,
      doc: 'Margin inside the frame that moved points may not cross, SVG units (the live area edge).' },
    frameMin: { type: 'number', default: 0, min: -24, max: 24, doc: 'Frame edge (left and top), SVG units.' },
    frameMax: { type: 'number', default: 24, min: 0, max: 48, doc: 'Frame edge (right and bottom), SVG units.' },
    sliverMaxArea: { type: 'number', default: 0.1, min: 0, max: 2,
      doc: 'A loop that returns to its start point (a run of segments inside a contour, or a whole contour) and encloses at most this much area, in square SVG units, is a sliver: a drawing artefact, not a feature. It moves rigidly with the point it hangs on, so a weight change cannot open it into a spike.' },
    sliverMaxExtent: { type: 'number', default: 1.5, min: 0, max: 6,
      doc: 'Largest width or height of a sliver, SVG units.' },
    sizeBoostPer8px: { type: 'number', default: 0.25, min: -2, max: 2,
      doc: 'GR9: extra weight per side, in px at the target size, for each 8px below 24 (small icons are drawn heavier). Fitted on the drawn Heroicons 20/16 masters: median +0.15px at 20, +0.25px at 16.' },
    precision: { type: 'number', default: 3, min: 0, max: 6,
      doc: 'Decimals in the output path data.' },
  };

  function resolveParams() {
    var out = {};
    Object.keys(PARAMS).forEach(function (k) { out[k] = PARAMS[k].default; });
    for (var i = 0; i < arguments.length; i++) {
      var level = arguments[i];
      if (!level) continue;
      Object.keys(level).forEach(function (k) {
        var spec = PARAMS[k];
        if (!spec) throw new Error('unknown weight-modulation parameter: ' + k);
        var v = level[k];
        if (typeof v !== 'number' || !isFinite(v)) throw new TypeError(k + ' must be a finite number');
        out[k] = Math.min(spec.max, Math.max(spec.min, v));
      });
    }
    return out;
  }

  // Delta per side for a weight, from the declared stroke rate.
  function deltaForWeight(weight, params) {
    var p = params || resolveParams();
    return (weight - p.anchorWeight) / 100 * p.strokePer100 / 2 * p.weightScale;
  }

  // ---------------------------------------------------------------- parse
  var CMD = /[MmLlHhVvCcSsQqTtAaZz]/;
  var ARITY = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 };

  function tokenize(d) {
    var out = [], i = 0, n = d.length, cmd = null;
    var num = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/;
    while (i < n) {
      var ch = d[i];
      if (ch === ' ' || ch === ',' || ch === '\n' || ch === '\t' || ch === '\r') { i++; continue; }
      if (CMD.test(ch)) { cmd = ch; out.push([ch, []]); i++; continue; }
      if (cmd === null) throw new Error('number before the first command');
      var nums = out[out.length - 1][1];
      if ((cmd === 'A' || cmd === 'a') && (nums.length % 7 === 3 || nums.length % 7 === 4) && (ch === '0' || ch === '1')) {
        nums.push(+ch); i++; continue;
      }
      var m = num.exec(d.slice(i));
      if (!m) throw new Error('unexpected character ' + ch + ' at ' + i);
      nums.push(parseFloat(m[0])); i += m[0].length;
    }
    return out;
  }

  // Segments in absolute coordinates with full control points.
  // seg: {letter, kind: M|L|C|Q|A|Z, p0, c1?, c2?, end, arc?}
  function parse(d) {
    var segs = [], cx = 0, cy = 0, sx = 0, sy = 0, prev = null;
    tokenize(d).forEach(function (tok) {
      var cmd = tok[0], nums = tok[1], up = cmd.toUpperCase(), rel = cmd !== up;
      if (up === 'Z') {
        segs.push({ letter: cmd, kind: 'Z', p0: [cx, cy], end: [sx, sy] });
        cx = sx; cy = sy; prev = null; return;
      }
      var a = ARITY[up];
      for (var j = 0; j < nums.length; j += a) {
        var v = nums.slice(j, j + a), letter = cmd;
        if (up === 'M' && j > 0) letter = rel ? 'l' : 'L';
        var U = letter.toUpperCase(), ox = rel ? cx : 0, oy = rel ? cy : 0;
        var s = { letter: letter, p0: [cx, cy] };
        if (U === 'M') { s.kind = 'M'; s.end = [v[0] + ox, v[1] + oy]; sx = s.end[0]; sy = s.end[1]; }
        else if (U === 'L') { s.kind = 'L'; s.end = [v[0] + ox, v[1] + oy]; }
        else if (U === 'H') { s.kind = 'L'; s.end = [v[0] + ox, cy]; }
        else if (U === 'V') { s.kind = 'L'; s.end = [cx, v[0] + oy]; }
        else if (U === 'C') { s.kind = 'C'; s.c1 = [v[0] + ox, v[1] + oy]; s.c2 = [v[2] + ox, v[3] + oy]; s.end = [v[4] + ox, v[5] + oy]; }
        else if (U === 'S') {
          s.kind = 'C';
          s.c1 = prev && prev.kind === 'C' ? [2 * cx - prev.c2[0], 2 * cy - prev.c2[1]] : [cx, cy];
          s.c2 = [v[0] + ox, v[1] + oy]; s.end = [v[2] + ox, v[3] + oy];
        } else if (U === 'Q') { s.kind = 'Q'; s.c1 = [v[0] + ox, v[1] + oy]; s.end = [v[2] + ox, v[3] + oy]; }
        else if (U === 'T') {
          s.kind = 'Q';
          s.c1 = prev && prev.kind === 'Q' ? [2 * cx - prev.c1[0], 2 * cy - prev.c1[1]] : [cx, cy];
          s.end = [v[0] + ox, v[1] + oy];
        } else if (U === 'A') {
          s.kind = 'A'; s.arc = { rx: Math.abs(v[0]), ry: Math.abs(v[1]), rot: v[2], large: v[3] ? 1 : 0, sweep: v[4] ? 1 : 0 };
          s.end = [v[5] + ox, v[6] + oy];
        }
        segs.push(s); cx = s.end[0]; cy = s.end[1]; prev = s;
      }
    });
    return segs;
  }

  // ------------------------------------------------------------ geometry
  function sub(a, b) { return [a[0] - b[0], a[1] - b[1]]; }
  function len(v) { return Math.hypot(v[0], v[1]); }
  function unit(v) { var l = len(v); return l > 1e-9 ? [v[0] / l, v[1] / l] : null; }
  function same(a, b) { return Math.abs(a[0] - b[0]) < 1e-6 && Math.abs(a[1] - b[1]) < 1e-6; }

  // SVG arc endpoint -> centre parameterisation (SVG 1.1 F.6.5).
  function arcCenter(p0, s) {
    var a = s.arc, phi = a.rot * Math.PI / 180, cos = Math.cos(phi), sin = Math.sin(phi);
    var dx = (p0[0] - s.end[0]) / 2, dy = (p0[1] - s.end[1]) / 2;
    var x1 = cos * dx + sin * dy, y1 = -sin * dx + cos * dy;
    var rx = a.rx, ry = a.ry;
    if (rx < 1e-9 || ry < 1e-9) return null;
    var lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry);
    if (lam > 1) { var k = Math.sqrt(lam); rx *= k; ry *= k; }
    var num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1;
    var den = rx * rx * y1 * y1 + ry * ry * x1 * x1;
    var co = Math.sqrt(Math.max(0, num / den)) * (a.large === a.sweep ? -1 : 1);
    var cxp = co * rx * y1 / ry, cyp = -co * ry * x1 / rx;
    var c = [cos * cxp - sin * cyp + (p0[0] + s.end[0]) / 2, sin * cxp + cos * cyp + (p0[1] + s.end[1]) / 2];
    return c;
  }

  function startTangent(s) {
    if (s.kind === 'L' || s.kind === 'Z') return unit(sub(s.end, s.p0));
    if (s.kind === 'C') return unit(sub(s.c1, s.p0)) || unit(sub(s.c2, s.p0)) || unit(sub(s.end, s.p0));
    if (s.kind === 'Q') return unit(sub(s.c1, s.p0)) || unit(sub(s.end, s.p0));
    if (s.kind === 'A') {
      var c = arcCenter(s.p0, s);
      if (!c) return unit(sub(s.end, s.p0));
      var r = sub(s.p0, c);   // tangent is the radius rotated by the sweep direction
      return unit(s.arc.sweep ? [-r[1], r[0]] : [r[1], -r[0]]);
    }
    return null;
  }

  function endTangent(s) {
    if (s.kind === 'L' || s.kind === 'Z') return unit(sub(s.end, s.p0));
    if (s.kind === 'C') return unit(sub(s.end, s.c2)) || unit(sub(s.end, s.c1)) || unit(sub(s.end, s.p0));
    if (s.kind === 'Q') return unit(sub(s.end, s.c1)) || unit(sub(s.end, s.p0));
    if (s.kind === 'A') {
      var c = arcCenter(s.p0, s);
      if (!c) return unit(sub(s.end, s.p0));
      var r = sub(s.end, c);
      return unit(s.arc.sweep ? [-r[1], r[0]] : [r[1], -r[0]]);
    }
    return null;
  }

  // Flattened polygon of a contour, for the ink-side test.
  function flattenContour(segs) {
    var pts = [];
    segs.forEach(function (s) {
      if (s.kind === 'M') { pts.push(s.end); return; }
      var n = s.kind === 'L' || s.kind === 'Z' ? 1 : 12;
      for (var i = 1; i <= n; i++) pts.push(pointAt(s, i / n));
    });
    return pts;
  }

  function pointAt(s, t) {
    var u = 1 - t;
    if (s.kind === 'C') {
      return [u * u * u * s.p0[0] + 3 * u * u * t * s.c1[0] + 3 * u * t * t * s.c2[0] + t * t * t * s.end[0],
              u * u * u * s.p0[1] + 3 * u * u * t * s.c1[1] + 3 * u * t * t * s.c2[1] + t * t * t * s.end[1]];
    }
    if (s.kind === 'Q') {
      return [u * u * s.p0[0] + 2 * u * t * s.c1[0] + t * t * s.end[0], u * u * s.p0[1] + 2 * u * t * s.c1[1] + t * t * s.end[1]];
    }
    if (s.kind === 'A') {
      var c = arcCenter(s.p0, s);
      if (c) {
        var a0 = Math.atan2(s.p0[1] - c[1], s.p0[0] - c[0]), a1 = Math.atan2(s.end[1] - c[1], s.end[0] - c[0]);
        var da = a1 - a0;
        if (s.arc.sweep && da < 0) da += 2 * Math.PI;
        if (!s.arc.sweep && da > 0) da -= 2 * Math.PI;
        var r0 = len(sub(s.p0, c)), r1 = len(sub(s.end, c)), r = r0 + (r1 - r0) * t, a = a0 + da * t;
        return [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)];
      }
    }
    return [s.p0[0] + (s.end[0] - s.p0[0]) * t, s.p0[1] + (s.end[1] - s.p0[1]) * t];
  }

  function winding(pt, poly) {
    var w = 0;
    for (var i = 0, n = poly.length; i < n; i++) {
      var a = poly[i], b = poly[(i + 1) % n];
      if (a[1] <= pt[1]) {
        if (b[1] > pt[1] && (b[0] - a[0]) * (pt[1] - a[1]) - (pt[0] - a[0]) * (b[1] - a[1]) > 0) w++;
      } else if (b[1] <= pt[1] && (b[0] - a[0]) * (pt[1] - a[1]) - (pt[0] - a[0]) * (b[1] - a[1]) < 0) w--;
    }
    return w;
  }

  function polyArea(poly) {
    var a = 0;
    for (var i = 0, n = poly.length; i < n; i++) {
      var p = poly[i], q = poly[(i + 1) % n];
      a += p[0] * q[1] - q[0] * p[1];
    }
    return a / 2;
  }

  function polyPerimeter(poly) {
    var l = 0;
    for (var i = 0, n = poly.length; i < n; i++) l += len(sub(poly[(i + 1) % n], poly[i]));
    return l;
  }

  // ---------------------------------------------------------------- prepare
  function splitContours(segs) {
    var out = [], cur = null;
    segs.forEach(function (s) {
      if (s.kind === 'M') { cur = [s]; out.push(cur); return; }
      if (!cur) { cur = [{ letter: 'M', kind: 'M', p0: [0, 0], end: s.p0 }]; out.push(cur); }
      cur.push(s);
    });
    return out;
  }

  function prepare(paths, params) {
    var P = params || resolveParams();
    var parsed = paths.map(function (p) { return { rule: p.rule, role: p.role, segs: parse(p.d) }; });
    // ink test over every path (paint order union), with each path's rule
    var shapes = parsed.map(function (p) {
      return { rule: p.rule, polys: splitContours(p.segs).map(flattenContour) };
    });
    function inked(pt) {
      return shapes.some(function (sh) {
        var w = 0;
        sh.polys.forEach(function (poly) { w += winding(pt, poly); });
        return sh.rule === 'evenodd' ? (w % 2 !== 0) : w !== 0;
      });
    }
    parsed.forEach(function (p) {
      p.contours = splitContours(p.segs).map(function (segs) {
        var poly = flattenContour(segs);
        var area = polyArea(poly), perim = polyPerimeter(poly);
        // ink side: probe both sides of the longest edges
        var votes = 0;
        for (var i = 0; i < segs.length && Math.abs(votes) < 3; i++) {
          var s = segs[i];
          if (s.kind === 'M') continue;
          var m = pointAt(s, 0.5), t = unit(sub(pointAt(s, 0.55), pointAt(s, 0.45)));
          if (!t) continue;
          var nl = [-t[1], t[0]], e = 0.02;
          var left = inked([m[0] + nl[0] * e, m[1] + nl[1] * e]);
          var right = inked([m[0] - nl[0] * e, m[1] - nl[1] * e]);
          if (left && !right) votes++;
          else if (right && !left) votes--;
        }
        var sgn = votes > 0 ? -1 : votes < 0 ? 1 : (area > 0 ? -1 : 1);   // move away from ink
        // a hole is a contour whose outside is ink; a thin hole is a knockout
        var hole = (sgn < 0) === (area < 0);
        var avgWidth = perim > 0 ? 2 * Math.abs(area) / perim : 0;
        var factor = hole ? P.holeFactor : P.outerFactor;
        return { segs: segs, sgn: sgn, hole: hole, avgWidth: avgWidth, factor: factor };
      });
    });
    var prepared = { params: P, paths: parsed };
    plan(prepared);
    markSlivers(prepared);
    findRoundParts(prepared);
    return prepared;
  }

  function normal(t, sgn) { return [-t[1] * sgn, t[0] * sgn]; }

  // Per-vertex and per-handle coefficients. Every moved number is
  // base + delta x coefficient, so apply() is one multiply-add each.
  function plan(prepared) {
    var P = prepared.params;
    prepared.paths.forEach(function (p) {
      p.contours.forEach(function (c) {
        var segs = c.segs, n = segs.length;
        // drawable segments (the M carries the start point)
        var draw = [];
        for (var i = 1; i < n; i++) if (segs[i].kind !== 'Z' || !same(segs[i].p0, segs[i].end)) draw.push(i);
        var closed = segs[n - 1].kind === 'Z' || same(segs[n - 1].end, segs[0].end);
        function tin(k) {   // incoming tangent at the start of drawable k
          var j = k - 1;
          if (j < 0) { if (!closed || !draw.length) return null; j = draw.length - 1; }
          return endTangent(segs[draw[j]]);
        }
        function tout(k) { return k < draw.length ? startTangent(segs[draw[k]]) : null; }
        function vertexMove(a, b) {
          var na = a ? normal(a, c.sgn) : null, nb = b ? normal(b, c.sgn) : null;
          if (!na && !nb) return [0, 0];
          if (!na) return nb;
          if (!nb) return na;
          var dot = na[0] * nb[0] + na[1] * nb[1];
          if (dot < -0.999) return nb;
          var v = [(na[0] + nb[0]) / (1 + dot), (na[1] + nb[1]) / (1 + dot)];
          var l = len(v);
          if (l > P.miterCap) { v = [v[0] / l * P.miterCap, v[1] / l * P.miterCap]; }
          return v;
        }
        // vertex k = start of drawable k; vertex draw.length = end of the last
        var moves = [];
        for (var k = 0; k <= draw.length; k++) {
          if (k === draw.length) moves.push(closed && moves.length ? moves[0] : vertexMove(tin(k), null));   // a lone move draws nothing
          else moves.push(vertexMove(tin(k), tout(k)));
        }
        c.startMove = moves[0];
        segs[0].mv = { end: scale(moves[0], c.factor) };
        draw.forEach(function (si, k) {
          var s = segs[si], m0 = scale(moves[k], c.factor), m1 = scale(moves[k + 1], c.factor);
          s.mv = { end: m1 };
          if (s.kind === 'C') {
            var t0 = startTangent(s), t3 = endTangent(s);
            var turn = t0 && t3 ? Math.atan2(t0[0] * t3[1] - t0[1] * t3[0], t0[0] * t3[0] + t0[1] * t3[1]) : 0;
            var rate = 4 / 3 * Math.tan(Math.abs(turn) / 4);
            // the curve's centre is on the turning side: moving toward it shrinks the radius
            var dr = -c.factor * (turn === 0 ? 0 : (turn > 0 ? 1 : -1) * c.sgn);
            var u1 = unit(sub(s.c1, s.p0)), u2 = unit(sub(s.c2, s.end));
            s.mv.c1 = u1 ? [m0[0] + u1[0] * dr * rate, m0[1] + u1[1] * dr * rate] : m0;
            s.mv.c2 = u2 ? [m1[0] + u2[0] * dr * rate, m1[1] + u2[1] * dr * rate] : m1;
          } else if (s.kind === 'Q') {
            s.mv.c1 = scale(vertexMove(startTangent(s), endTangent(s)), c.factor);
          } else if (s.kind === 'A') {
            var ctr = arcCenter(s.p0, s), t = startTangent(s);
            var out = 0;
            if (ctr && t) {
              var nrm = normal(t, c.sgn), r = sub(s.p0, ctr);
              out = (nrm[0] * r[0] + nrm[1] * r[1]) > 0 ? 1 : -1;
            }
            s.mv.r = out * c.factor;
          }
        });
        segs.forEach(function (s) {
          if (s.kind === 'Z') s.mv = { end: c.startMove ? scale(c.startMove, c.factor) : [0, 0] };
        });
        if (P.frameLock) {
          segs.forEach(function (s) {
            if (!s.mv) return;
            s.mvFree = { end: s.mv.end, c1: s.mv.c1, c2: s.mv.c2, r: s.mv.r };   // for round parts that move as a whole
            ['end', 'c1', 'c2'].forEach(function (k) {
              if (s.mv[k] && s[k]) s.mv[k] = lockToFrame(s[k], s.mv[k], P);
            });
          });
        }
      });
    });
  }

  function scale(v, k) { return [v[0] * k, v[1] * k]; }

  // Slivers: tiny loops that return to their start point. Moving their
  // points along their own normals opens them into spikes (wristband's
  // drawn 300/400/500 masters carry one at 16.5,4). A sliver moves rigidly
  // with the point it hangs on; the neighbouring segments move as if the
  // sliver were not there.
  var SLIVER_EPS = 0.01;
  function runPoints(segs) {
    var pts = [segs[0].p0];
    segs.forEach(function (s) { var n = s.kind === 'L' || s.kind === 'Z' ? 1 : 12; for (var i = 1; i <= n; i++) pts.push(pointAt(s, i / n)); });
    return pts;
  }
  function extentOf(pts) {
    var xs = pts.map(function (q) { return q[0]; }), ys = pts.map(function (q) { return q[1]; });
    return Math.max(Math.max.apply(null, xs) - Math.min.apply(null, xs), Math.max.apply(null, ys) - Math.min.apply(null, ys));
  }
  function near(a, b) { return Math.abs(a[0] - b[0]) <= SLIVER_EPS && Math.abs(a[1] - b[1]) <= SLIVER_EPS; }
  function rigidMove(s, m, P) {
    var lock = function (pt, v) { return P.frameLock && pt ? lockToFrame(pt, v, P) : v; };
    s.mv = { end: lock(s.end, m), r: 0 };
    if (s.c1) s.mv.c1 = lock(s.c1, m);
    if (s.c2) s.mv.c2 = lock(s.c2, m);
    s.mvFree = { end: m, c1: s.c1 ? m : undefined, c2: s.c2 ? m : undefined, r: 0 };
    s.sliver = true;
  }
  function moveVertex(sPrev, sNext, m, P) {
    // the vertex between sPrev (its end) and sNext (its start) moves by m; handles keep their own offset
    var lock = function (pt, v) { return P.frameLock && pt ? lockToFrame(pt, v, P) : v; };
    [['mv', true], ['mvFree', false]].forEach(function (kk) {
      var k = kk[0], locked = kk[1];
      if (sPrev && sPrev[k]) {
        var old = sPrev[k].end;
        if (sPrev[k].c2 && old) sPrev[k].c2 = [sPrev[k].c2[0] - old[0] + m[0], sPrev[k].c2[1] - old[1] + m[1]];
        sPrev[k].end = locked ? lock(sPrev.end, m) : m;
      }
      if (sNext && sNext[k] && sNext[k].c1 && sPrev && sPrev[k]) {
        var o = sNext.__m0 || m;
        sNext[k].c1 = [sNext[k].c1[0] - o[0] + m[0], sNext[k].c1[1] - o[1] + m[1]];
      }
    });
  }
  function markSlivers(prepared) {
    var P = prepared.params, contours = [];
    prepared.paths.forEach(function (p) { p.contours.forEach(function (c) { contours.push(c); }); });
    var tiny = function (segs) { var pts = runPoints(segs); return extentOf(pts) <= P.sliverMaxExtent && Math.abs(polyArea(pts)) <= P.sliverMaxArea; };
    contours.forEach(function (c) {
      var segs = c.segs, n = segs.length, drawn = segs.filter(function (s) { return s.kind !== 'M' && !(s.kind === 'Z' && same(s.p0, s.end)); }).length;
      for (var i = 1; i < n; i++) {
        for (var j = i; j < n && j < i + 6; j++) {
          if (segs[j].kind === 'Z' || segs[j].kind === 'M') break;
          var run = segs.slice(i, j + 1);
          if (extentOf(runPoints(run)) > P.sliverMaxExtent) break;
          if (run.length >= drawn - 1 || !near(segs[j].end, segs[i].p0) || !tiny(run)) continue;
          // the vertex as if the run were absent: incoming tangent of the segment before, outgoing of the one after
          var before = segs[i - 1], after = segs[j + 1];
          var a = before && before.kind !== 'M' ? endTangent(before) : null, b = after && after.kind !== 'Z' ? startTangent(after) : null;
          var na = a ? normal(a, c.sgn) : null, nb = b ? normal(b, c.sgn) : null, m;
          if (!na && !nb) m = [0, 0];
          else if (!na) m = nb; else if (!nb) m = na;
          else {
            var dot = na[0] * nb[0] + na[1] * nb[1];
            m = dot < -0.999 ? nb : [(na[0] + nb[0]) / (1 + dot), (na[1] + nb[1]) / (1 + dot)];
            var l = len(m); if (l > P.miterCap) m = [m[0] / l * P.miterCap, m[1] / l * P.miterCap];
          }
          m = scale(m, c.factor);
          if (after) after.__m0 = (segs[j].mvFree || segs[j].mv).end;
          moveVertex(before, after, m, P);
          if (after) delete after.__m0;
          if (i === 1) {
            // the run starts the contour: the closing segment ends on the same vertex
            c.startMove = m;
            var last = null;
            for (var q = n - 1; q > j; q--) if (segs[q].kind !== 'Z') { last = segs[q]; break; }
            if (last && near(last.end, segs[i].p0)) moveVertex(last, null, m, P);
            segs.forEach(function (z) { if (z.kind === 'Z') { z.mv = { end: m }; z.mvFree = { end: m }; } });
          }
          run.forEach(function (s) { rigidMove(s, m, P); });
          i = j;
          break;
        }
      }
    });
    // a whole contour that is a sliver hangs on the nearest vertex of another contour (or stays)
    contours.forEach(function (c) {
      if (c.segs.length < 2 || !tiny(c.segs.slice(1))) return;
      var at = c.segs[0].end, m = [0, 0];
      contours.forEach(function (o) {
        if (o === c) return;
        o.segs.forEach(function (s) { if (!s.sliver && s.mv && near(s.end, at)) m = (s.mvFree || s.mv).end; });
      });
      c.segs.forEach(function (s) { rigidMove(s, m, P); });
      c.startMove = m;
    });
  }


  // GR6: a point on the frame keeps its outward coordinate for a heavier
  // weight (delta > 0). The move vector is per unit delta, so the outward
  // component is dropped only on the side that grows out.
  var FRAME_EPS = 1e-3;
  function lockToFrame(pt, mv, P) {
    var out = mv.slice();
    for (var a = 0; a < 2; a++) {
      if (Math.abs(pt[a] - P.frameMin) < FRAME_EPS && out[a] < 0) out[a] = 0;
      if (Math.abs(pt[a] - P.frameMax) < FRAME_EPS && out[a] > 0) out[a] = 0;
    }
    return out;
  }

  // Round parts (discs, rings, badges): centre and radius of each round
  // contour, and the contours inside it, which move with it.
  function findRoundParts(prepared) {
    var tol = prepared.params.roundTolerance, all = [];
    prepared.paths.forEach(function (p) { p.contours.forEach(function (c) { all.push(c); }); });
    all.forEach(function (c) {
      var pts = flattenContour(c.segs);
      if (pts.length < 8) return;
      var xs = pts.map(function (q) { return q[0]; }), ys = pts.map(function (q) { return q[1]; });
      var cx = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2, cy = (Math.min.apply(null, ys) + Math.max.apply(null, ys)) / 2;
      var rs = pts.map(function (q) { return Math.hypot(q[0] - cx, q[1] - cy); });
      var r = rs.reduce(function (a, b) { return a + b; }, 0) / rs.length;
      if (r < 0.5 || rs.some(function (x) { return Math.abs(x - r) > tol * r; })) return;
      // does it grow (its points move away from the centre) for a heavier weight?
      var s0 = c.segs[0], m0 = s0.mv && s0.mv.end;
      var grow = m0 ? ((s0.end[0] - cx) * m0[0] + (s0.end[1] - cy) * m0[1] > 0 ? 1 : -1) : 0;
      c.round = { cx: cx, cy: cy, r: r, rate: grow * Math.hypot(m0 ? m0[0] : 0, m0 ? m0[1] : 0) };
    });
    all.forEach(function (c) {
      if (!c.round) return;
      c.round.members = all.filter(function (o) {
        if (o === c || (o.round && o.round.r >= c.round.r)) return false;
        return flattenContour(o.segs).every(function (q) { return Math.hypot(q[0] - c.round.cx, q[1] - c.round.cy) < c.round.r; });
      });
    });
    // a contour inside several round parts follows the largest one
    all.forEach(function (c) {
      if (c.round && !all.some(function (o) { return o !== c && o.round && o.round.members.indexOf(c) >= 0; })) {
        c.round.leader = true;
        c.round.members.forEach(function (o) { o.follows = c; });
      }
    });
  }

  // The shift that keeps a round part (radius r + rate x delta) inside the frame.
  function roundShift(c, delta, lo, hi) {
    var R = c.round, r = R.r + R.rate * delta, out = [0, 0];
    [R.cx, R.cy].forEach(function (ctr, a) {
      var over = Math.max(0, ctr + r - hi), under = Math.max(0, lo - (ctr - r));
      if (over && !under) out[a] = -over;
      else if (under && !over) out[a] = under;
    });
    return out;
  }

  // ------------------------------------------------------------------ apply
  function fmt(x, dec) {
    var s = x.toFixed(dec);
    if (s.indexOf('.') >= 0) s = s.replace(/0+$/, '').replace(/\.$/, '');
    if (s === '-0') s = '0';
    return s;
  }

  function apply(prepared, delta) {
    var P = prepared.params, dec = P.precision;
    var lo = P.frameMin + P.frameInset, hi = P.frameMax - P.frameInset;
    // GR6 by construction: a moved point stays inside [lo, hi] (or where it
    // was, if the drawing itself is outside). Lines and Bezier curves lie
    // inside the hull of their points, so the ink stays inside the frame.
    // A control point of a segment whose endpoints are inside is held
    // inside strictly (a drawn control point may sit just outside while its
    // curve stays inside; moving the ends would push that curve out).
    var inside = function (q) { return q[0] >= lo && q[0] <= hi && q[1] >= lo && q[1] <= hi; };
    var mv = function (pt, m, strict) {
      if (!m) return pt;
      var x = pt[0] + m[0] * delta, y = pt[1] + m[1] * delta;
      if (P.frameLock) {
        var a = strict ? lo : Math.min(pt[0], lo), b = strict ? hi : Math.max(pt[0], hi);
        var c = strict ? lo : Math.min(pt[1], lo), d = strict ? hi : Math.max(pt[1], hi);
        x = Math.min(Math.max(x, a), b);
        y = Math.min(Math.max(y, c), d);
      }
      return [x, y];
    };
    return prepared.paths.map(function (p) {
      var out = [], cx = 0, cy = 0, sx = 0, sy = 0;
      var put = function (letter, nums) {
        out.push(letter + nums.map(function (v) { return fmt(v, dec); }).join(' '));
      };
      // the next segment's implied control point is the reflection of this
      // one's last control point about the shared end: keep it inside too
      var reflectInside = function (c2, e, next) {
        if (!P.frameLock || !next || (next.letter.toUpperCase() !== 'S' && next.letter.toUpperCase() !== 'T') || !inside(e)) return c2;   // (shifted round parts: the shift keeps them inside)
        return [Math.min(Math.max(c2[0], 2 * e[0] - hi), 2 * e[0] - lo), Math.min(Math.max(c2[1], 2 * e[1] - hi), 2 * e[1] - lo)];
      };
      p.contours.forEach(function (c) {
        // a round part (and what sits inside it) moves inward as a whole
        var lead = c.round && c.round.leader ? c : c.follows;
        var shift = P.frameLock && lead && delta > 0 ? roundShift(lead, delta, lo, hi) : null;
        if (shift && !shift[0] && !shift[1]) shift = null;
        var mvc = shift ? function (pt, m) { return m ? [pt[0] + m[0] * delta + shift[0], pt[1] + m[1] * delta + shift[1]] : [pt[0] + shift[0], pt[1] + shift[1]]; } : mv;
        c.segs.forEach(function (s0, si) {
          // the frame lock holds frame points for heavier weights only: lighter drawings pull away from the frame
          var s = (shift || delta < 0) && s0.mvFree ? Object.assign({}, s0, { mv: s0.mvFree }) : s0;
          var next = c.segs[si + 1], mv = mvc, frameLockHere = P.frameLock && !shift;
          var U = s.letter.toUpperCase(), rel = s.letter !== U, ox = rel ? cx : 0, oy = rel ? cy : 0;
          var e = mv(s.end, s.mv && s.mv.end);
          if (U === 'Z') { out.push(s.letter); cx = sx; cy = sy; return; }
          if (U === 'M') { put(s.letter, [e[0] - ox, e[1] - oy]); sx = e[0]; sy = e[1]; }
          else if (U === 'L') put(s.letter, [e[0] - ox, e[1] - oy]);
          else if (U === 'H') { put(s.letter, [e[0] - ox]); e = [e[0], cy]; }
          else if (U === 'V') { put(s.letter, [e[1] - oy]); e = [cx, e[1]]; }
          else if (U === 'C') {
            var ends = inside(s.p0) && inside(s.end);
            var c1 = mv(s.c1, s.mv.c1, ends), c2 = reflectInside(mv(s.c2, s.mv.c2, ends), e, shift ? null : next);
            put(s.letter, [c1[0] - ox, c1[1] - oy, c2[0] - ox, c2[1] - oy, e[0] - ox, e[1] - oy]);
          } else if (U === 'S') {
            var d2 = reflectInside(mv(s.c2, s.mv.c2, inside(s.p0) && inside(s.end)), e, shift ? null : next);
            put(s.letter, [d2[0] - ox, d2[1] - oy, e[0] - ox, e[1] - oy]);
          } else if (U === 'Q') {
            var q = reflectInside(mv(s.c1, s.mv.c1, inside(s.p0) && inside(s.end)), e, shift ? null : next);
            put(s.letter, [q[0] - ox, q[1] - oy, e[0] - ox, e[1] - oy]);
          } else if (U === 'T') put(s.letter, [e[0] - ox, e[1] - oy]);
          else if (U === 'A') {
            var dr = (s.mv.r || 0) * delta, start = [cx, cy];
            // an arc can bulge past its endpoints: shrink the radius change until it stays inside
            for (var k = 0; frameLockHere && dr > 0 && k < 8 && !arcInside(start, s.arc, dr, e, lo, hi); k++) dr /= 2;
            if (frameLockHere && !arcInside(start, s.arc, dr, e, lo, hi)) {
              // still out with the drawn radius: flatten the arc (a larger radius bulges less)
              dr = 0;
              for (var j = 1; !s.arc.large && j <= 6 && !arcInside(start, s.arc, dr, e, lo, hi); j++) dr = Math.max(s.arc.rx, s.arc.ry) * (Math.pow(2, j) - 1);
              // a large arc whose ends moved apart grows with its chord: move its end back toward the drawing
              for (var t = 0.5, e0 = e; !arcInside(start, s.arc, dr, e, lo, hi) && t >= 0; t -= 0.125) {
                dr = 0;
                e = [s.end[0] + (e0[0] - s.end[0]) * t, s.end[1] + (e0[1] - s.end[1]) * t];
              }
            }
            put(s.letter, [Math.max(0.01, s.arc.rx + dr), Math.max(0.01, s.arc.ry + dr), s.arc.rot,
                           s.arc.large, s.arc.sweep, e[0] - ox, e[1] - oy]);
          }
          cx = e[0]; cy = e[1];
        });
      });
      var r = { rule: p.rule, d: out.join('') };
      if (p.role) r.role = p.role;
      return r;
    });
  }

  function arcInside(p0, arc, dr, end, lo, hi) {
    var seg = { kind: 'A', p0: p0, end: end, arc: { rx: Math.max(0.01, arc.rx + dr), ry: Math.max(0.01, arc.ry + dr),
                rot: arc.rot, large: arc.large, sweep: arc.sweep } };
    for (var i = 0; i <= 16; i++) {
      var q = pointAt(seg, i / 16);
      if ((q[0] < lo && q[0] < Math.min(p0[0], end[0])) || (q[0] > hi && q[0] > Math.max(p0[0], end[0])) ||
          (q[1] < lo && q[1] < Math.min(p0[1], end[1])) || (q[1] > hi && q[1] > Math.max(p0[1], end[1]))) return false;
    }
    return true;
  }

  function weight(paths, delta, params) {
    return apply(prepare(paths, params), delta);
  }

  // Scale path data by k, keeping every command letter and number in place
  // (arc rotation and flags do not scale), so the point structure is kept.
  function scalePaths(paths, k, dec) {
    var digits = dec === undefined ? 3 : dec;
    return paths.map(function (p) {
      var out = '', cmd = '', idx = 0;
      tokenize(p.d).forEach(function (tok) {
        cmd = tok[0];
        out += cmd + tok[1].map(function (v, j) {
          var arc = (cmd === 'A' || cmd === 'a') && (j % 7 === 2 || j % 7 === 3 || j % 7 === 4);
          return arc ? String(v) : fmt(v * k, digits);
        }).join(' ');
      });
      var r = { rule: p.rule, d: out };
      if (p.role) r.role = p.role;
      return r;
    });
  }

  // GR9 size boost: extra weight per side (px at the target size).
  function sizeBoost(px, params) {
    var p = params || resolveParams();
    return (24 - px) / 8 * p.sizeBoostPer8px;
  }

  function toSvg(paths, size) {
    var s = size || 24;
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + s + ' ' + s + '">' + paths.map(function (p) {
      return '<path d="' + p.d + '"' + (p.rule === 'evenodd' ? ' fill-rule="evenodd"' : '') + '/>';
    }).join('') + '</svg>';
  }

  return { PARAMS: PARAMS, resolveParams: resolveParams, deltaForWeight: deltaForWeight, scalePaths: scalePaths, sizeBoost: sizeBoost,
           parse: parse, prepare: prepare, apply: apply, weight: weight, toSvg: toSvg,
           startTangent: startTangent, endTangent: endTangent, pointAt: pointAt };
}));
