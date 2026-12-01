/* Master lint: drawing defects in source masters (build time, report only).
 *
 *   TopoMasterLint.lintFilled(paths, params) -> [finding]
 *     paths  [{rule, d}] of a filled master (paint order)
 *   TopoMasterLint.lintStroked(elements, params) -> [finding]
 *     elements  [{d, closed}] centrelines of a stroked master (see elementsOf)
 *   TopoMasterLint.offGrid(points, grid, params) -> [finding]
 *   TopoMasterLint.detectGrid(points, params) -> grid step | null
 *   TopoMasterLint.elementsOf(svgText) -> {kind: 'filled'|'stroked', paths|elements, strokeWidth}
 *
 * finding: {rule, at: [x, y], size (SVG units: how big the defect is), impact, note}
 * Nothing here changes a master: the lint only reports, and a person
 * decides the clean-up. Every threshold is a declared parameter.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./modulate.js'));
  else root.TopoMasterLint = factory(root.TopoModulate);
}(typeof self !== 'undefined' ? self : this, function (M) {
  'use strict';

  var PARAMS = {
    coincidentEps: { type: 'number', default: 0.01, min: 0, max: 0.2,
      doc: 'Two points closer than this (SVG units) are the same point.' },
    minSegmentLength: { type: 'number', default: 0.01, min: 0, max: 0.5,
      doc: 'A drawn segment shorter than this (chord and handles) is a near-zero-length segment.' },
    sliverMaxArea: { type: 'number', default: 0.1, min: 0, max: 2,
      doc: 'A loop back to its start point enclosing at most this area (square units) is a sliver.' },
    sliverMaxExtent: { type: 'number', default: 1.5, min: 0, max: 6,
      doc: 'Largest width or height of a sliver, SVG units.' },
    spikeTurnDeg: { type: 'number', default: 170, min: 90, max: 180,
      doc: 'A corner that turns back by more than this many degrees is an out-and-back spike...' },
    spikeMaxLength: { type: 'number', default: 1, min: 0, max: 6,
      doc: '...when the shorter of its two segments is at most this long (SVG units).' },
    minContourArea: { type: 'number', default: 0.25, min: 0, max: 4,
      doc: 'A hole or island (whole contour) smaller than this area (square units) is too small to see at 24 px.' },
    minGap: { type: 'number', default: 0.1, min: 0, max: 2,
      doc: 'Filled masters: two separate contours closer than this (SVG units) nearly touch.' },
    minStrokeGap: { type: 'number', default: 0.5, min: 0, max: 4,
      doc: 'Stroked masters: white space narrower than this (SVG units) between two separate strokes.' },
    arcRadiusSlack: { type: 'number', default: 0.01, min: 0, max: 0.5,
      doc: 'An arc whose radius is below half its chord by more than this share relies on the renderer scaling it up.' },
    gridShare: { type: 'number', default: 0.8, min: 0.5, max: 1,
      doc: 'A set uses a grid step when at least this share of its on-curve coordinates sit on it.' },
    gridEps: { type: 'number', default: 0.005, min: 0, max: 0.1,
      doc: 'A coordinate within this distance of the grid is on it.' },
    dotMaxExtent: { type: 'number', default: 0.1, min: 0, max: 1,
      doc: 'Stroked masters: a stroke shorter than this is a dot drawn by its round cap, not a zero-length defect.' },
    flattenSteps: { type: 'number', default: 16, min: 4, max: 64,
      doc: 'Points per curve when testing intersections and gaps.' },
  };
  var GRID_STEPS = [1, 0.5, 0.25];

  // Visual weight per rule (how much the defect can show at 24 px); impact = weight x size.
  var WEIGHT = { selfIntersection: 4, wrongWinding: 4, spike: 3, sliver: 3, nearTouch: 2, strokeGap: 2, tinyContour: 2,
                 openPath: 1.5, arcRadius: 1, coincident: 1, zeroLength: 0.5, offGrid: 0.5, duplicate: 1 };
  var CLEANUP = {
    sliver: 'Delete the loop: join the segment before it straight to the segment after it.',
    spike: 'Remove the out-and-back point (or merge the two segments) so the edge does not double back.',
    zeroLength: 'Delete the zero-length segment (or merge its two end points).',
    coincident: 'The outline passes through the same point twice: split the contour there or move one point apart.',
    selfIntersection: 'The contour crosses itself: redraw the crossing so the outline does not cross.',
    tinyContour: 'Remove the tiny hole or island, or enlarge it to a visible size.',
    nearTouch: 'Open the gap to at least the minimum, or join the two parts on purpose.',
    openPath: 'Close the contour with Z (fills close it implicitly, strokes do not).',
    wrongWinding: 'Reverse the hole\'s direction: with the nonzero rule a hole wound like its outer edge is filled in.',
    arcRadius: 'Set the arc radius to at least half its chord (renderers scale it up silently).',
    offGrid: 'Snap the point to the set\'s grid.',
    strokeGap: 'Widen the white space between the two strokes, or let them meet on purpose.',
    duplicate: 'Delete the duplicated element.',
  };

  function resolveParams(over) {
    var out = {};
    Object.keys(PARAMS).forEach(function (k) { out[k] = PARAMS[k].default; });
    Object.keys(over || {}).forEach(function (k) {
      if (!PARAMS[k]) throw new Error('unknown lint parameter: ' + k);
      var v = over[k];
      if (typeof v !== 'number' || !isFinite(v)) throw new TypeError(k + ' must be a finite number');
      out[k] = Math.min(PARAMS[k].max, Math.max(PARAMS[k].min, v));
    });
    return out;
  }

  // ------------------------------------------------------------ geometry
  function sub(a, b) { return [a[0] - b[0], a[1] - b[1]]; }
  function dist(a, b) { return Math.hypot(a[0] - b[0], a[1] - b[1]); }
  function contours(d) {
    var out = [], cur = null;
    M.parse(d).forEach(function (s) {
      if (s.kind === 'M') { cur = { segs: [s] }; out.push(cur); return; }
      if (!cur) { cur = { segs: [{ kind: 'M', p0: [0, 0], end: s.p0 }] }; out.push(cur); }
      cur.segs.push(s);
    });
    return out;
  }
  function drawn(c) { return c.segs.filter(function (s) { return s.kind !== 'M'; }); }
  function flatten(segs, n) {
    var pts = [], owner = [];
    segs.forEach(function (s, i) {
      if (s.kind === 'M') { pts.push(s.end); owner.push(i); return; }
      var k = s.kind === 'L' || s.kind === 'Z' ? 1 : n;
      for (var j = 1; j <= k; j++) { pts.push(M.pointAt(s, j / k)); owner.push(i); }
    });
    return { pts: pts, owner: owner };
  }
  function area(pts) {
    var a = 0;
    for (var i = 0, n = pts.length; i < n; i++) { var p = pts[i], q = pts[(i + 1) % n]; a += p[0] * q[1] - q[0] * p[1]; }
    return a / 2;
  }
  function extent(pts) {
    var x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    pts.forEach(function (p) { x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]); y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); });
    return Math.max(x1 - x0, y1 - y0);
  }
  function segLength(s) {
    var l = dist(s.p0, s.end);
    if (s.c1) l = Math.max(l, dist(s.p0, s.c1));
    if (s.c2) l = Math.max(l, dist(s.c2, s.end));
    return l;
  }
  function inside(pt, poly) {
    var w = false;
    for (var i = 0, n = poly.length, j = n - 1; i < n; j = i++) {
      var a = poly[i], b = poly[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) w = !w;
    }
    return w;
  }
  function cross(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }
  function properCross(p1, p2, p3, p4) {
    var d1 = cross(p3, p4, p1), d2 = cross(p3, p4, p2), d3 = cross(p1, p2, p3), d4 = cross(p1, p2, p4);
    var e = 1e-9;
    if (((d1 > e && d2 < -e) || (d1 < -e && d2 > e)) && ((d3 > e && d4 < -e) || (d3 < -e && d4 > e))) {
      var t = d1 / (d1 - d2);
      return [p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t];
    }
    return null;
  }
  function pointSegDist(p, a, b) {
    var ab = sub(b, a), l2 = ab[0] * ab[0] + ab[1] * ab[1];
    var t = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * ab[0] + (p[1] - a[1]) * ab[1]) / l2)) : 0;
    return dist(p, [a[0] + ab[0] * t, a[1] + ab[1] * t]);
  }
  // smallest distance between two polylines (closed when the flag says so) and where
  function polyGap(A, B, closedA, closedB) {
    var best = { d: Infinity, at: null };
    function edges(P, closed) { var e = []; for (var i = 0; i + 1 < P.length; i++) e.push([P[i], P[i + 1]]); if (closed && P.length > 2) e.push([P[P.length - 1], P[0]]); return e; }
    var eA = edges(A, closedA), eB = edges(B, closedB);
    for (var i = 0; i < eA.length; i++) for (var j = 0; j < eB.length; j++) if (properCross(eA[i][0], eA[i][1], eB[j][0], eB[j][1])) return { d: 0, at: eA[i][0] };
    A.forEach(function (p) { eB.forEach(function (e) { var d = pointSegDist(p, e[0], e[1]); if (d < best.d) best = { d: d, at: p }; }); });
    B.forEach(function (p) { eA.forEach(function (e) { var d = pointSegDist(p, e[0], e[1]); if (d < best.d) best = { d: d, at: p }; }); });
    return best;
  }
  function finding(rule, at, size, note) {
    return { rule: rule, at: [Math.round(at[0] * 1000) / 1000, Math.round(at[1] * 1000) / 1000], size: Math.round(size * 1000) / 1000,
             impact: Math.round(WEIGHT[rule] * Math.max(size, 0.01) * 1000) / 1000, note: note, cleanup: CLEANUP[rule] };
  }
  function turnDeg(a, b) {
    var ta = M.endTangent(a), tb = M.startTangent(b);
    if (!ta || !tb) return 0;
    return Math.abs(Math.atan2(ta[0] * tb[1] - ta[1] * tb[0], ta[0] * tb[0] + ta[1] * tb[1])) * 180 / Math.PI;
  }

  // Rules shared by filled contours and stroke centrelines.
  function lintRun(c, P, closed, out) {
    var segs = c.segs, D = drawn(c), n = segs.length;
    // near-zero-length segments (a closing Z on its start point is not one)
    D.forEach(function (s) {
      if (s.kind === 'Z') return;
      var l = segLength(s);
      if (l < P.minSegmentLength) out.push(finding('zeroLength', s.p0, P.minSegmentLength - l, 'segment ' + l.toFixed(4) + 'u long'));
    });
    // out-and-back spikes
    for (var i = 1; i < n; i++) {
      var a = segs[i], b = segs[i + 1];
      if (!b && closed) b = segs[1];
      if (!b || a.kind === 'M' || b.kind === 'M' || (a.kind === 'Z' && b === segs[1] && false)) continue;
      if (segLength(a) < P.minSegmentLength || segLength(b) < P.minSegmentLength) continue;
      var t = turnDeg(a, b), short = Math.min(dist(a.p0, a.end), dist(b.p0, b.end));
      if (t > P.spikeTurnDeg && short <= P.spikeMaxLength) out.push(finding('spike', a.end, short, 'turns back ' + t.toFixed(0) + '° over ' + short.toFixed(2) + 'u'));
    }
    // the same point twice (not neighbours, not the closing point)
    var V = D.filter(function (s) { return s.kind !== 'Z'; }).map(function (s) { return s.end; });
    V.unshift(segs[0].end);
    for (var p = 0; p < V.length; p++) for (var q = p + 2; q < V.length; q++) {
      if (p === 0 && q === V.length - 1) continue;
      if (dist(V[p], V[q]) < P.coincidentEps) { out.push(finding('coincident', V[p], P.coincidentEps, 'points ' + p + ' and ' + q + ' coincide')); }
    }
  }

  function slivers(c, P, out) {
    var segs = c.segs, n = segs.length, D = drawn(c);
    for (var i = 1; i < n; i++) {
      for (var j = i; j < n && j < i + 6; j++) {
        if (segs[j].kind === 'Z') break;
        var run = segs.slice(i, j + 1), f = flatten(run, P.flattenSteps), pts = [run[0].p0].concat(f.pts);
        if (extent(pts) > P.sliverMaxExtent) break;
        if (run.length >= D.length - 1 || dist(segs[j].end, segs[i].p0) > P.coincidentEps) continue;
        if (Math.abs(area(pts)) > P.sliverMaxArea) continue;
        if (segLength(run[0]) < P.minSegmentLength && run.length === 1) continue;   // a zero-length segment, reported as such
        out.push(finding('sliver', segs[i].p0, extent(pts), 'loop of ' + run.length + ' segment(s), ' + extent(pts).toFixed(2) + 'u, area ' + Math.abs(area(pts)).toFixed(3)));
        i = j; break;
      }
    }
  }

  function lintFilled(paths, params) {
    var P = resolveParams(params), out = [], all = [];
    paths.forEach(function (path, pi) {
      contours(path.d).forEach(function (c) {
        var segs = c.segs, last = segs[segs.length - 1];
        var closed = last.kind === 'Z' || dist(last.end, segs[0].end) < P.coincidentEps;
        var f = flatten(segs, P.flattenSteps);
        var a = area(f.pts), ex = extent(f.pts);
        all.push({ path: pi, rule: path.rule, pts: f.pts, area: a, c: c });
        if (!closed && drawn(c).length) out.push(finding('openPath', last.end, dist(last.end, segs[0].end), 'contour ends ' + dist(last.end, segs[0].end).toFixed(2) + 'u from its start'));
        if (drawn(c).length && Math.abs(a) <= P.sliverMaxArea && ex <= P.sliverMaxExtent) out.push(finding('sliver', segs[0].end, ex, 'whole contour: ' + ex.toFixed(2) + 'u, area ' + Math.abs(a).toFixed(3)));
        else if (drawn(c).length && Math.abs(a) < P.minContourArea) out.push(finding('tinyContour', segs[0].end, P.minContourArea - Math.abs(a), 'area ' + Math.abs(a).toFixed(3) + ' square units'));
        lintRun(c, P, closed, out);
        slivers(c, P, out);
        // self-intersection of the flattened contour (non-adjacent edges)
        // size = extent of the smaller loop the crossing cuts off (how big the twist is)
        var E = f.pts, m = E.length, hit = null, loop = 0;
        for (var i = 0; i < m && !hit; i++) for (var j = i + 2; j < m && !hit; j++) {
          if (i === 0 && j === m - 1) continue;
          var x = properCross(E[i], E[(i + 1) % m], E[j], E[(j + 1) % m]);
          if (x) {
            hit = x;
            var inner = [x].concat(E.slice(i + 1, j + 1)), outer = [x].concat(E.slice(j + 1), E.slice(0, i + 1));
            loop = Math.min(extent(inner), extent(outer));
          }
        }
        if (hit) {
          var fi = finding('selfIntersection', hit, loop, 'the outline crosses itself; the twisted loop is ' + loop.toFixed(3) + 'u');
          // under nonzero a crossing fills the same either way: it shows less (it still trips path tools)
          if (path.rule !== 'evenodd') { fi.impact = Math.round(fi.impact / 4 * 1000) / 1000; fi.note += ' (nonzero: renders filled, so it shows little)'; }
          out.push(fi);
        }
        segs.forEach(function (s) {
          if (s.kind !== 'A') return;
          var half = dist(s.p0, s.end) / 2, r = Math.max(s.arc.rx, s.arc.ry);
          if (r > 0 && r < half * (1 - P.arcRadiusSlack)) out.push(finding('arcRadius', s.end, half - r, 'radius ' + r.toFixed(3) + ' < half chord ' + half.toFixed(3)));
        });
      });
    });
    // nesting: wrong winding under nonzero, and gaps between separate contours
    all.forEach(function (c, i) {
      var probe = c.pts[0], parents = all.filter(function (o, j) { return j !== i && o.path === c.path && Math.abs(o.area) > Math.abs(c.area) && inside(probe, o.pts); });
      if (c.rule !== 'evenodd' && parents.length) {
        var parent = parents.reduce(function (a, b) { return Math.abs(a.area) < Math.abs(b.area) ? a : b; });
        var depthParent = all.filter(function (o, j) { return o !== parent && o.path === c.path && Math.abs(o.area) > Math.abs(parent.area) && inside(parent.pts[0], o.pts); }).length;
        // a hole (odd depth) must wind against its parent to stay open under nonzero
        if (depthParent % 2 === 0 && Math.sign(c.area) === Math.sign(parent.area) && Math.abs(c.area) > P.sliverMaxArea)
          out.push(finding('wrongWinding', probe, Math.sqrt(Math.abs(c.area)), 'hole wound like its outer edge'));
      }
    });
    for (var i = 0; i < all.length; i++) for (var j = i + 1; j < all.length; j++) {
      var g = polyGap(all[i].pts, all[j].pts, true, true);
      if (g.d > 0 && g.d < P.minGap) out.push(finding('nearTouch', g.at, P.minGap - g.d, 'contours ' + g.d.toFixed(3) + 'u apart'));
    }
    return out;
  }

  function lintStroked(elements, params, strokeWidth) {
    var P = resolveParams(params), out = [], lines = [];
    var seen = {};
    elements.forEach(function (el) {
      if (seen[el.d]) out.push(finding('duplicate', contours(el.d)[0].segs[0].end, 1, 'the same element twice'));
      seen[el.d] = true;
      contours(el.d).forEach(function (c) {
        var last = c.segs[c.segs.length - 1], closed = last.kind === 'Z' || el.closed;
        var f = flatten(c.segs, P.flattenSteps);
        // a stroke this short is a dot drawn by the round cap (Heroicons draw dots as h.008v.008): not a defect
        if (extent(f.pts) < P.dotMaxExtent) { lines.push({ el: el, pts: f.pts, closed: closed }); return; }
        lintRun(c, P, closed, out);
        lines.push({ el: el, pts: f.pts, closed: closed });
      });
    });
    // white space between separate strokes: centreline distance minus one stroke width
    var w = strokeWidth || 2;
    for (var i = 0; i < lines.length; i++) for (var j = i + 1; j < lines.length; j++) {
      if (lines[i].el === lines[j].el) continue;
      var g = polyGap(lines[i].pts, lines[j].pts, lines[i].closed, lines[j].closed), gap = g.d - w;
      if (g.d > 0 && gap > 0 && gap < P.minStrokeGap) out.push(finding('strokeGap', g.at, P.minStrokeGap - gap, 'white space ' + gap.toFixed(2) + 'u between strokes'));
    }
    return out;
  }

  function onCurvePoints(ds) {
    var pts = [];
    ds.forEach(function (d) { M.parse(d).forEach(function (s) { if (s.kind !== 'Z') pts.push(s.end); }); });
    return pts;
  }
  function onGrid(v, g, eps) { var r = v / g - Math.round(v / g); return Math.abs(r * g) <= eps; }
  function detectGrid(points, params) {
    var P = resolveParams(params);
    for (var k = 0; k < GRID_STEPS.length; k++) {
      var g = GRID_STEPS[k], on = 0;
      points.forEach(function (p) { if (onGrid(p[0], g, P.gridEps) && onGrid(p[1], g, P.gridEps)) on++; });
      if (points.length && on / points.length >= P.gridShare) return g;
    }
    return null;
  }
  function offGrid(points, grid, params) {
    var P = resolveParams(params), out = [];
    if (!grid) return out;
    points.forEach(function (p) {
      var dx = Math.abs(p[0] - Math.round(p[0] / grid) * grid), dy = Math.abs(p[1] - Math.round(p[1] / grid) * grid);
      var d = Math.max(dx, dy);
      if (d > P.gridEps) out.push(finding('offGrid', p, d, d.toFixed(3) + 'u off the ' + grid + 'u grid'));
    });
    return out;
  }

  // ------------------------------------------------------------ SVG input
  function attr(tag, name) { var m = new RegExp('\\s' + name + '="([^"]*)"').exec(tag); return m ? m[1] : null; }
  function num(tag, name) { var v = attr(tag, name); return v === null ? 0 : parseFloat(v); }
  function elementsOf(svg) {
    var root = /<svg\b[^>]*>/.exec(svg)[0];
    var stroked = /stroke="(?!none)[^"]+"/.test(root) && /fill="none"/.test(root);
    var sw = parseFloat(attr(root, 'stroke-width') || '1');
    var els = [], paths = [];
    var re = /<(path|circle|ellipse|line|polyline|polygon|rect)\b[^>]*?\/?>/g, m;
    while ((m = re.exec(svg))) {
      var tag = m[0], kind = m[1], d = null, closed = false;
      if (kind === 'path') d = attr(tag, 'd');
      else if (kind === 'circle' || kind === 'ellipse') {
        var cx = num(tag, 'cx'), cy = num(tag, 'cy'), rx = kind === 'circle' ? num(tag, 'r') : num(tag, 'rx'), ry = kind === 'circle' ? rx : num(tag, 'ry');
        d = 'M' + (cx - rx) + ' ' + cy + 'A' + rx + ' ' + ry + ' 0 1 0 ' + (cx + rx) + ' ' + cy + 'A' + rx + ' ' + ry + ' 0 1 0 ' + (cx - rx) + ' ' + cy + 'Z'; closed = true;
      } else if (kind === 'line') d = 'M' + num(tag, 'x1') + ' ' + num(tag, 'y1') + 'L' + num(tag, 'x2') + ' ' + num(tag, 'y2');
      else if (kind === 'polyline' || kind === 'polygon') {
        var p = (attr(tag, 'points') || '').trim().split(/[\s,]+/).map(Number);
        d = 'M' + p[0] + ' ' + p[1] + p.slice(2).reduce(function (s, v, i) { return s + (i % 2 ? ' ' : 'L') + v; }, '') + (kind === 'polygon' ? 'Z' : '');
        closed = kind === 'polygon';
      } else if (kind === 'rect') {
        var x = num(tag, 'x'), y = num(tag, 'y'), w = num(tag, 'width'), h = num(tag, 'height'), r = num(tag, 'rx') || num(tag, 'ry');
        d = r ? 'M' + (x + r) + ' ' + y + 'H' + (x + w - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w) + ' ' + (y + r) + 'V' + (y + h - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + w - r) + ' ' + (y + h) +
            'H' + (x + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + x + ' ' + (y + h - r) + 'V' + (y + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (x + r) + ' ' + y + 'Z'
          : 'M' + x + ' ' + y + 'H' + (x + w) + 'V' + (y + h) + 'H' + x + 'Z';
        closed = true;
      }
      if (!d) continue;
      if (stroked) els.push({ d: d, closed: closed });
      else paths.push({ rule: /evenodd/.test(tag) ? 'evenodd' : 'nonzero', d: d });
    }
    return stroked ? { kind: 'stroked', elements: els, strokeWidth: sw } : { kind: 'filled', paths: paths };
  }

  return { PARAMS: PARAMS, CLEANUP: CLEANUP, resolveParams: resolveParams, lintFilled: lintFilled, lintStroked: lintStroked,
           detectGrid: detectGrid, offGrid: offGrid, onCurvePoints: onCurvePoints, elementsOf: elementsOf };
}));
