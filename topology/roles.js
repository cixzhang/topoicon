/* Iconographic roles from topology.
 *
 *   TopoRoles.classify(master, {stroke}) -> {keyline, liveArea, surfaces: [...], summary}
 *
 * The topology model knows surfaces, holes and loops. Icon designers talk
 * about stems, terminals, joins, corners, counters, apertures, dots,
 * keyline shapes and the live area. This module names those features on
 * a decoded master so rules can be written in the designer's vocabulary
 * (docs/glossary.md) and a reviewer can see what the model understood.
 *
 * Per surface:
 *   role      'dot' | 'body'
 *   stems     straight stroke runs: {a, b, length, angle, thickness}
 *   terminals stroke ends: {at, cap: 'round' | 'square'}
 *   corners   {at, turn, kind: 'convex' | 'concave'} (concave = a join)
 *   counters  enclosed holes: {area, minWidth}
 *   apertures near-closed openings on the outline: {at, width}
 * Whole glyph:
 *   keyline   'circle' | 'square' | 'portrait' | 'landscape' (ink bounds and fill)
 *   liveArea  ink bounds, and padding to the 24x24 frame per side
 *
 * Heuristics are measured against hand labels (scripts/roles-accuracy.js).
 * Dependency-free. Browser global TopoRoles, Node module.exports.
 */
(function (global) {
  'use strict';

  var GRID = 24;

  function area(loop) {
    var a = 0;
    for (var i = 0; i < loop.length; i++) {
      var p = loop[i], q = loop[(i + 1) % loop.length];
      a += p[0] * q[1] - q[0] * p[1];
    }
    return a / 2;
  }

  function bounds(loops) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    loops.forEach(function (l) {
      l.forEach(function (p) {
        if (p[0] < b[0]) b[0] = p[0];
        if (p[1] < b[1]) b[1] = p[1];
        if (p[0] > b[2]) b[2] = p[0];
        if (p[1] > b[3]) b[3] = p[1];
      });
    });
    return b;
  }

  function turnAt(loop, i, ccw) {
    var n = loop.length, a = loop[(i - 1 + n) % n], b = loop[i], c = loop[(i + 1) % n];
    var t1 = Math.atan2(b[1] - a[1], b[0] - a[0]), t2 = Math.atan2(c[1] - b[1], c[0] - b[0]);
    var d = t2 - t1;
    while (d > Math.PI) d -= 2 * Math.PI;
    while (d < -Math.PI) d += 2 * Math.PI;
    return ccw ? d : -d;   // > 0: turning toward the inside of the ink (convex)
  }

  function dist(p, q) { return Math.hypot(p[0] - q[0], p[1] - q[1]); }

  // A dot is small and compact: its area is close to the disc whose
  // diameter is its widest extent (a short diagonal stroke is not a dot).
  function isDot(s, stroke) {
    if (s.holes.length) return false;
    var b = bounds([s.outer]);
    if (Math.max(b[2] - b[0], b[3] - b[1]) > 2.2 * stroke) return false;
    var d = 0, pts = s.outer, pa = pts[0], pb = pts[0];
    for (var i = 0; i < pts.length; i++) for (var j = i + 1; j < pts.length; j++) {
      var dd = dist(pts[i], pts[j]);
      if (dd > d) { d = dd; pa = pts[i]; pb = pts[j]; }
    }
    if (d === 0) return false;
    // width across the widest diameter: a disc or a square keeps >= 0.7 of
    // it, a short stroke (a ray, a dash) does not
    var ux = (pb[0] - pa[0]) / d, uy = (pb[1] - pa[1]) / d, lo = Infinity, hi = -Infinity;
    for (var k = 0; k < pts.length; k++) {
      var t = (pts[k][0] - pa[0]) * -uy + (pts[k][1] - pa[1]) * ux;
      if (t < lo) lo = t;
      if (t > hi) hi = t;
    }
    return (hi - lo) >= 0.7 * d;
  }

  // Straight runs: consecutive points whose direction stays within 6
  // degrees. A run of length >= 2u is a stem side; two parallel sides at
  // about one stroke apart are one stem.
  function straightRuns(loop) {
    var n = loop.length, runs = [], i = 0;
    var dir = function (k) { var a = loop[k % n], b = loop[(k + 1) % n]; return Math.atan2(b[1] - a[1], b[0] - a[0]); };
    var start = 0;
    while (start < n && Math.abs(angleDiff(dir(start), dir(start + n - 1))) < 0.1) start++;
    for (i = 0; i < n;) {
      var k = start + i, d0 = dir(k), len = 0, j = 0;
      while (j < n && Math.abs(angleDiff(dir(k + j), d0)) < 0.1) { len += dist(loop[(k + j) % n], loop[(k + j + 1) % n]); j++; }
      if (j === 0) j = 1;
      if (len >= 2) runs.push({a: loop[k % n], b: loop[(k + j) % n], length: len, angle: d0});
      i += j;
    }
    return runs;
  }

  function angleDiff(a, b) {
    var d = a - b;
    while (d > Math.PI) d -= 2 * Math.PI;
    while (d < -Math.PI) d += 2 * Math.PI;
    return d;
  }

  function stemsOf(loops, stroke) {
    var runs = [];
    loops.forEach(function (l) { runs = runs.concat(straightRuns(l)); });
    var stems = [], used = {};
    for (var i = 0; i < runs.length; i++) {
      if (used[i]) continue;
      for (var j = i + 1; j < runs.length; j++) {
        if (used[j]) continue;
        var r = runs[i], s = runs[j];
        if (Math.abs(Math.abs(angleDiff(r.angle, s.angle)) - Math.PI) > 0.12) continue;   // antiparallel sides
        var nx = -Math.sin(r.angle), ny = Math.cos(r.angle);
        var gap = Math.abs((s.a[0] - r.a[0]) * nx + (s.a[1] - r.a[1]) * ny);
        if (gap < 0.5 * stroke || gap > 1.6 * stroke) continue;
        // overlap along the run direction
        var ux = Math.cos(r.angle), uy = Math.sin(r.angle);
        var r0 = 0, r1 = r.length, s0 = (s.a[0] - r.a[0]) * ux + (s.a[1] - r.a[1]) * uy, s1 = (s.b[0] - r.a[0]) * ux + (s.b[1] - r.a[1]) * uy;
        var lo = Math.max(r0, Math.min(s0, s1)), hi = Math.min(r1, Math.max(s0, s1));
        if (hi - lo < 1.5) continue;
        used[i] = used[j] = true;
        var deg = ((r.angle * 180 / Math.PI) % 180 + 180) % 180;
        var c0 = [r.a[0] + ux * lo, r.a[1] + uy * lo], c1 = [r.a[0] + ux * hi, r.a[1] + uy * hi];
        var off = [nx * gap / 2 * (((s.a[0] - r.a[0]) * nx + (s.a[1] - r.a[1]) * ny) > 0 ? 1 : -1), ny * gap / 2 * (((s.a[0] - r.a[0]) * nx + (s.a[1] - r.a[1]) * ny) > 0 ? 1 : -1)];
        stems.push({from: [c0[0] + off[0], c0[1] + off[1]], to: [c1[0] + off[0], c1[1] + off[1]], length: hi - lo, thickness: gap,
                    orientation: deg < 15 || deg > 165 ? 'horizontal' : (deg > 75 && deg < 105 ? 'vertical' : 'diagonal')});
        break;
      }
    }
    return stems;
  }

  // Terminals: where the outline turns back by about 180 degrees within
  // about two strokes of length. Round caps turn smoothly; square caps
  // turn in two sharp corners.
  function terminalsOf(loop, ccw, stroke) {
    var n = loop.length, turns = [], seg = [];
    for (var i = 0; i < n; i++) { turns.push(turnAt(loop, i, ccw)); seg.push(dist(loop[i], loop[(i + 1) % n])); }
    var out = [], i0 = 0, taken = new Array(n).fill(false);
    for (var s = 0; s < n; s++) {
      if (taken[s] || turns[s] <= 0.05) continue;
      var sum = 0, len = 0, sharp = 0, k = 0;
      while (k < n && len <= 2.2 * stroke) {
        var t = turns[(s + k) % n];
        if (t < -0.05) break;
        sum += t; if (t > 1.2) sharp++;
        if (sum >= Math.PI * 0.85) break;
        len += seg[(s + k) % n]; k++;
      }
      if (sum >= Math.PI * 0.85 && len <= 2.2 * stroke && len >= 0.4 * stroke) {
        for (var m = 0; m <= k; m++) taken[(s + m) % n] = true;
        var mid = loop[(s + (k >> 1)) % n];
        out.push({at: [+mid[0].toFixed(2), +mid[1].toFixed(2)], cap: sharp >= 2 ? 'square' : 'round'});
      }
    }
    return out;
  }


  // Arcs: curved runs of a loop, between corners or straight runs. A
  // "corner" arc joins two straight runs with a turn of about a right
  // angle and a radius small for its part (a rounded rectangle corner, a
  // folder tab): a sharper theme may square it. An "intrinsic" arc is
  // the shape itself (a ring, a shackle, a dial, a bubble tail): it keeps
  // its curvature at every roundness.
  function arcsOf(loop, ccw, partMin) {
    var n = loop.length, out = [];
    if (n < 6) return out;
    var w = [];
    for (var i = 0; i < n; i++) {
      var a = loop[(i - 1 + n) % n], b = loop[i], c = loop[(i + 1) % n];
      var t = Math.abs(turnAt(loop, i, ccw));
      var len = (dist(a, b) + dist(b, c)) / 2;
      w.push(t > 0.6 ? -1 : t / Math.max(len, 1e-3));
    }
    var curved = function (k) { return w[k] > 0.05; };
    var start = 0;
    while (start < n && curved(start)) start++;
    if (start === n) {                       // the whole loop is curved: a ring or a disc
      out.push({kind: 'intrinsic', from: 0, to: n - 1, turn: 2 * Math.PI, radius: partMin / 2, whole: true});
      return out;
    }
    // Collect curved runs; runs split by one or two flat points with the
    // same turning direction are one arc (curvature dips on a long arc).
    var runs = [];
    for (var s = 0; s < n;) {
      var k = (start + s) % n;
      if (!curved(k)) { s++; continue; }
      var run = [];
      while (s < n && curved((start + s) % n)) { run.push((start + s) % n); s++; }
      runs.push({idx: run, s0: s - run.length, s1: s - 1});
    }
    var stats = function (r) {
      var t = 0, l = 0;
      r.idx.forEach(function (j, m) { t += turnAt(loop, j, ccw); if (m) l += dist(loop[r.idx[m - 1]], loop[j]); });
      return {sign: t >= 0 ? 1 : -1, radius: Math.abs(t) > 1e-6 ? l / Math.abs(t) : Infinity};
    };
    for (var q = runs.length - 1; q > 0; q--) {
      var a = runs[q - 1], b = runs[q], sa = stats(a), sb2 = stats(b);
      var similar = Math.abs(sa.radius - sb2.radius) <= 0.35 * Math.max(sa.radius, sb2.radius);
      // the stretch between the runs: a straight edge does not turn; a
      // flattened stretch of the same arc keeps turning the same way
      var gapTurn = 0, gapLen = 0;
      for (var g0 = a.s1 + 1; g0 < b.s0; g0++) {
        var gi = (start + g0) % n;
        gapTurn += turnAt(loop, gi, ccw);
        gapLen += dist(loop[gi], loop[(gi + 1) % n]);
      }
      var continues = gapLen <= 3 && Math.abs(gapTurn) >= 0.08 && (gapTurn >= 0 ? 1 : -1) === sa.sign;
      if (sa.sign === sb2.sign && b.s0 - a.s1 <= 2 && similar) {
        for (var g = a.s1 + 1; g < b.s0; g++) a.idx.push((start + g) % n);
        a.idx = a.idx.concat(b.idx); a.s1 = b.s1; runs.splice(q, 1);
      }
    }
    // The flat length before and after a run (0 when a sharp join is next to it).
    var flatAround = function (from, step) {
      var len = 0, j = from;
      for (var c = 0; c < n; c++) {
        var nx = (j + step + n) % n;
        if (curved(nx) || w[nx] < 0) {
          var nn = (nx + step + n) % n;
          return {len: len, join: w[nx] < 0, curvedNext: curved(nx) && curved(nn)};
        }
        len += dist(loop[j], loop[nx]); j = nx;
      }
      return {len: len, join: false, curvedNext: false};
    };
    runs.forEach(function (rr) {
      var run = rr.idx;
      if (run.length < 3) return;
      var turn = 0, length = 0;
      for (var r = 0; r < run.length; r++) {
        turn += turnAt(loop, run[r], ccw);
        if (r) length += dist(loop[run[r - 1]], loop[run[r]]);
      }
      var abs = Math.abs(turn), radius = abs > 1e-6 ? length / abs : Infinity;
      var before = flatAround(run[0], -1), after = flatAround(run[run.length - 1], 1);
      // a corner sits between straight runs or joins; a short flat that
      // leads straight into more curve means the arc continues (a shackle)
      var side = function (f) { return f.join || f.len >= 1 || (f.len >= 0.4 && !f.curvedNext); };
      var bounded = side(before) && side(after);
      // a right-angle turn between straight runs is a corner; a part that
      // joins next to a corner (a shackle leg on a lock body) can cut its
      // arc short, so next to a join a smaller turn still counts
      var deg = abs * 180 / Math.PI;
      var nextToJoin = before.join || after.join;
      var cornerTurn = (deg >= 75 && deg <= 105) || (nextToJoin && deg >= 55 && deg <= 105);
      var kind = (bounded && cornerTurn && radius <= 0.3 * partMin) ? 'corner' : 'intrinsic';
      out.push({kind: kind, from: run[0], to: run[run.length - 1], turn: turn, radius: radius});
    });
    return out;
  }

  function cornersOf(loop, ccw) {
    var out = [];
    for (var i = 0; i < loop.length; i++) {
      var t = turnAt(loop, i, ccw);
      if (Math.abs(t) > 0.6) out.push({at: loop[i], turn: t, kind: t > 0 ? 'convex' : 'concave'});
    }
    return out;
  }

  // Apertures: two points of the same outline that are far apart along the
  // outline but close in space (an opening that almost closes, like a C).
  function aperturesOf(loop, stroke) {
    var n = loop.length, out = [];
    if (n < 12) return out;
    var cum = [0];
    for (var i = 0; i < n; i++) cum.push(cum[i] + dist(loop[i], loop[(i + 1) % n]));
    var total = cum[n], step = Math.max(1, Math.floor(n / 64)), best = null;
    for (var a = 0; a < n; a += step) {
      for (var b = a + step; b < n; b += step) {
        var along = Math.min(cum[b] - cum[a], total - (cum[b] - cum[a]));
        if (along < 8 * stroke) continue;
        var d = dist(loop[a], loop[b]);
        if (d < 0.4 * stroke || d > 1.75 * stroke || (best && d >= best.width)) continue;
        // the gap must be empty: its midpoint lies outside the outline
        var mid = [(loop[a][0] + loop[b][0]) / 2, (loop[a][1] + loop[b][1]) / 2];
        if (inside(mid, loop)) continue;
        best = {at: [loop[a], loop[b]], width: d};
      }
    }
    if (best) out.push(best);
    return out;
  }

  function inside(pt, poly) {
    var c = false;
    for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      var a = poly[i], b = poly[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }

  function counterWidth(hole) {
    var b = bounds([hole]);
    return Math.min(b[2] - b[0], b[3] - b[1]);
  }

  // Keyline shape of the main body: circle when its outline keeps a
  // nearly constant distance from the centre, else square, portrait or
  // landscape by aspect (the keyline shapes of icon grids).
  function keylineOf(b, loop) {
    var w = b[2] - b[0], h = b[3] - b[1];
    if (w <= 0 || h <= 0) return 'square';
    if (w / h > 1.2) return 'landscape';
    if (h / w > 1.2) return 'portrait';
    var cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2, rs = loop.map(function (p) { return Math.hypot(p[0] - cx, p[1] - cy); });
    rs.sort(function (a, z) { return a - z; });
    var cut = rs.slice(Math.floor(rs.length * 0.1), Math.ceil(rs.length * 0.9));   // arrowheads and tails do not decide
    var mean = cut.reduce(function (s, r) { return s + r; }, 0) / cut.length;
    var sd = Math.sqrt(cut.reduce(function (s, r) { return s + (r - mean) * (r - mean); }, 0) / cut.length);
    return sd / mean < 0.03 ? 'circle' : 'square';
  }

  function classify(master, options) {
    var stroke = (options && options.stroke) || 2;
    var all = [], outerArea = 0;
    var surfaces = master.surfaces.map(function (s) {
      all.push(s.outer);
      var a = area(s.outer), ccw = a > 0;
      outerArea += Math.abs(a);
      if (isDot(s, stroke)) return {role: 'dot', arcs: [], stems: [], terminals: [], corners: [], counters: [], apertures: []};
      var loops = [s.outer].concat(s.holes);
      var sb = bounds([s.outer]), partMin = Math.min(sb[2] - sb[0], sb[3] - sb[1]);
      return {
        role: 'body',
        arcs: loops.map(function (l, li) { return arcsOf(l, li === 0 ? ccw : !ccw, partMin); }),
        stems: stemsOf(loops, stroke),
        terminals: terminalsOf(s.outer, ccw, stroke),
        corners: cornersOf(s.outer, ccw),
        counters: s.holes.map(function (h) { return {area: Math.abs(area(h)), minWidth: counterWidth(h)}; }),
        apertures: aperturesOf(s.outer, stroke)
      };
    });
    var b = bounds(all);
    // the keyline uses the largest body (a badge or a dot does not change it)
    // the keyline uses the bodies together (dots do not change it)
    var bodies = master.surfaces.filter(function (s, i) { return surfaces[i].role === 'body'; });
    var outline = [].concat.apply([], bodies.map(function (s) { return s.outer; }));
    var keyline = keylineOf(bodies.length ? bounds(bodies.map(function (s) { return s.outer; })) : b, outline);
    // a circular main body inside a square live area still reads as a circle
    var main = bodies.reduce(function (best, s) { return !best || Math.abs(area(s.outer)) > Math.abs(area(best.outer)) ? s : best; }, null);
    if (keyline === 'square' && main && keylineOf(bounds([main.outer]), main.outer) === 'circle') {
      var mb = bounds([main.outer]), ub = bounds(bodies.map(function (s) { return s.outer; }));
      if ((mb[2] - mb[0]) >= 0.4 * (ub[2] - ub[0])) keyline = 'circle';
    }
    // apertures between parts: a terminal that nearly touches another part
    surfaces.forEach(function (sa, i) {
      sa.terminals.forEach(function (t) {
        master.surfaces.forEach(function (sb, j) {
          if (j === i || surfaces[j].role !== 'body') return;
          var dmin = Infinity;
          sb.outer.forEach(function (p) { var d = dist(p, t.at); if (d < dmin) dmin = d; });
          if (dmin > 0.2 && dmin < 1.25 * stroke) sa.apertures.push({at: [t.at, t.at], width: dmin, between: [i, j]});
        });
      });
    });
    var count = function (k) { return surfaces.reduce(function (n, s) { return n + s[k].length; }, 0); };
    return {
      keyline: keyline,
      liveArea: {bounds: b, padding: {left: b[0], top: b[1], right: GRID - b[2], bottom: GRID - b[3]}},
      surfaces: surfaces,
      summary: {dots: surfaces.filter(function (s) { return s.role === 'dot'; }).length,
                stems: count('stems'), terminals: count('terminals'), counters: count('counters'),
                apertures: count('apertures'),
                joins: surfaces.reduce(function (n, s) { return n + s.corners.filter(function (c) { return c.kind === 'concave'; }).length; }, 0),
                keyline: keyline}
    };
  }

  var api = {classify: classify, _arcsOf: arcsOf};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoRoles = api;
})(typeof window !== 'undefined' ? window : globalThis);
