/* Fill morph (GR8, per-glyph strategy): build a filled variant from the
 * outline drawing by filling chosen holes.
 *
 *   TopoFill.holes(paths, params) -> [{id, path, contour, area, width, inner}]
 *     every hole contour (ink on its outer side), with a stable id (the
 *     contour's index over all paths in paint order), its area, its average
 *     width (2 x area / perimeter) and the ids of contours inside it.
 *   TopoFill.fill(paths, strategy, params) -> [{rule, d}]
 *     strategy {mask}: bit i set = the hole with contour id i is filled (its
 *     contour is removed; only its move stays, so relative moves after it
 *     still hold). A number, so it fits the format's morph parameters. A part inside a filled hole becomes a knockout cut out of the
 *     new solid (the path is written with the even-odd rule). Without
 *     strategy.mask, the set's default rule decides (defaultFill).
 *   TopoFill.defaultFill(holes, params) -> [ids]
 *
 * Point structure: the kept contours keep their commands and numbers, so a
 * drawn filled master can be coded as a point delta against the result.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./modulate.js'));
  else root.TopoFill = factory(root.TopoModulate);
}(typeof self !== 'undefined' ? self : this, function (M) {
  'use strict';

  var PARAMS = {
    fillMinWidth: { type: 'number', default: 1.6, min: 0, max: 24,
      doc: 'Default rule: a hole whose average width (2 x area / perimeter) is below this is a knockout (a cut line) and stays open; wider holes are filled.' },
    fillMinArea: { type: 'number', default: 0, min: 0, max: 576,
      doc: 'Default rule: holes smaller than this area (u2) stay open.' },
  };

  function resolve(params) {
    var out = {};
    Object.keys(PARAMS).forEach(function (k) { out[k] = PARAMS[k].default; });
    Object.keys(params || {}).forEach(function (k) { if (PARAMS[k]) out[k] = params[k]; });
    return out;
  }

  function contoursOf(d) {
    var out = [], cur = null;
    (d.match(/[Mm][^Mm]*/g) || []).forEach(function (chunk) { out.push(chunk); });
    return out;
  }

  function holes(paths, params) {
    var prep = M.prepare(paths, M.resolveParams(params && params.modulate));
    var list = [], id = 0, all = [];
    prep.paths.forEach(function (p, pi) {
      p.contours.forEach(function (c, ci) {
        var pts = [];
        c.segs.forEach(function (s) {
          if (s.kind === 'M') { pts.push(s.end); return; }
          var n = s.kind === 'L' || s.kind === 'Z' ? 1 : 12;
          for (var i = 1; i <= n; i++) pts.push(M.pointAt(s, i / n));
        });
        var a = 0, per = 0;
        for (var i = 0; i < pts.length; i++) {
          var q = pts[i], r = pts[(i + 1) % pts.length];
          a += q[0] * r[1] - r[0] * q[1]; per += Math.hypot(r[0] - q[0], r[1] - q[1]);
        }
        all.push({ id: id++, path: pi, contour: ci, hole: c.hole, area: Math.abs(a / 2), width: per ? Math.abs(a) / per : 0, pts: pts });
      });
    });
    function inside(pt, poly) {
      var c = false;
      for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        var a = poly[i], b = poly[j];
        if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1] + 1e-12) + a[0]) c = !c;
      }
      return c;
    }
    all.forEach(function (h) {
      if (!h.hole) return;
      h.inner = all.filter(function (o) { return o !== h && o.area < h.area && inside(o.pts[0], h.pts); }).map(function (o) { return o.id; });
      list.push({ id: h.id, path: h.path, contour: h.contour, area: Math.round(h.area * 100) / 100,
                  width: Math.round(h.width * 1000) / 1000, inner: h.inner });
    });
    return list;
  }

  function defaultFill(hs, params) {
    var P = resolve(params);
    return hs.filter(function (h) { return h.width >= P.fillMinWidth && h.area >= P.fillMinArea; }).map(function (h) { return h.id; });
  }

  function fill(paths, strategy, params) {
    var hs = holes(paths, params);
    var mask = strategy && strategy.mask !== undefined && strategy.mask !== null ? strategy.mask : null;
    var ids = mask === null ? defaultFill(hs, params) : hs.filter(function (h) { return Math.floor(mask / Math.pow(2, h.id)) % 2 === 1; }).map(function (h) { return h.id; });
    var drop = {};
    hs.forEach(function (h) { if (ids.indexOf(h.id) >= 0) drop[h.path + ':' + h.contour] = true; });
    var touched = {};
    Object.keys(drop).forEach(function (k) { touched[k.split(':')[0]] = true; });
    return paths.map(function (p, pi) {
      if (!touched[pi]) return p;
      // a filled hole keeps only its move: the next relative move ('m')
      // still starts from the same point, and every other number is untouched
      var out = '';
      contoursOf(p.d).forEach(function (chunk, ci) {
        if (!drop[pi + ':' + ci]) { out += chunk; return; }
        var m = /^([Mm])[\s,]*([+-]?(?:\d+\.?\d*|\.\d+))[\s,]*([+-]?(?:\d+\.?\d*|\.\d+))/.exec(chunk);
        out += m[1] + m[2] + ' ' + m[3];
      });
      var r = { rule: 'evenodd', d: out };
      if (p.role) r.role = p.role;
      return r;
    });
  }

  return { PARAMS: PARAMS, holes: holes, fill: fill, defaultFill: defaultFill };
}));
