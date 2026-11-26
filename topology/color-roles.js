/* GR13 colour roles chosen from the iconographic roles (duotone).
 *
 *   TopoColorRoles.assign(master, {stroke, authored}) ->
 *     {roles: ['primary' | 'secondary', ...] per surface,
 *      knockouts: [{surface, hole}] secondary knockouts of a filled glyph,
 *      ambiguous: bool, reasons: [...]}
 *
 * The reference is SF Symbols' hierarchical and palette layering: the main
 * body carries the primary colour; what modifies or sits on it carries the
 * secondary colour.
 *   primary    the main body: the surface with the most ink, plus every
 *              surface of comparable mass (>= MASS_RATIO of it) outside it
 *   secondary  - interior detail: a surface inside a hole of the main body
 *                (a check in a circle, text lines in a bubble)
 *              - modifiers: a surface in the GR12 modifier zone (the right
 *                side of the frame) while the main body is not (a plus
 *                beside a user, a badge)
 *              - small marks: a surface with less than MASS_RATIO of the
 *                main body's ink (a dot, rain under a cloud); a single
 *                small part within 1.25 strokes of the body and on its
 *                centre line is part of it (a clapper, a battery terminal)
 *              - in a filled glyph, a knockout whose shape is the mark
 *                (a check cut into a disc): reported in `knockouts`, so the
 *                emitter can paint the hole in the secondary colour
 * Ambiguous: two or more surfaces of comparable mass and no smaller part:
 * everything stays primary and `ambiguous` is set (an authored role wins).
 * Authored roles (`authored[i]`) always override.
 *
 * Dependency-free. Browser global TopoColorRoles, Node module.exports.
 */
(function (global) {
  'use strict';

  var MASS_RATIO = 0.5;

  function area(l) {
    var a = 0;
    for (var i = 0; i < l.length; i++) {
      var p = l[i], q = l[(i + 1) % l.length];
      a += p[0] * q[1] - q[0] * p[1];
    }
    return Math.abs(a / 2);
  }

  function inside(pt, poly) {
    var c = false;
    for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      var a = poly[i], b = poly[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1]) && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }

  function centroid(l) {
    var x = 0, y = 0;
    l.forEach(function (p) { x += p[0]; y += p[1]; });
    return [x / l.length, y / l.length];
  }

  function ink(s) {
    var a = area(s.outer);
    s.holes.forEach(function (h) { a -= area(h); });
    return a;
  }

  function width(h) {
    var per = 0;
    for (var i = 0; i < h.length; i++) {
      var p = h[i], q = h[(i + 1) % h.length];
      per += Math.hypot(q[0] - p[0], q[1] - p[1]);
    }
    return 2 * area(h) / Math.max(per, 1e-9);
  }

  function gap(a, b) {
    var best = Infinity;
    for (var i = 0; i < a.length; i++) for (var j = 0; j < b.length; j++) {
      var d = Math.hypot(a[i][0] - b[j][0], a[i][1] - b[j][1]);
      if (d < best) best = d;
    }
    return best;
  }

  function bbox(l) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    l.forEach(function (p) { b[0] = Math.min(b[0], p[0]); b[1] = Math.min(b[1], p[1]); b[2] = Math.max(b[2], p[0]); b[3] = Math.max(b[3], p[1]); });
    return b;
  }

  // GR12 modifier zone: the right side of the frame, where badges, plus,
  // check and x overlays sit.
  function inModifierZone(l) { return bbox(l)[0] >= 13; }

  function assign(master, options) {
    var o = options || {}, stroke = o.stroke || 2;
    var surfaces = master.surfaces || [];
    var n = surfaces.length;
    var roles = new Array(n).fill('primary'), reasons = [], knockouts = [];
    if (!n) return {roles: roles, knockouts: knockouts, ambiguous: false, reasons: reasons};
    var masses = surfaces.map(ink);
    var main = 0;
    masses.forEach(function (m, i) { if (m > masses[main]) main = i; });
    var big = masses[main];
    var mainBody = surfaces[main];
    var inHoleOfMain = function (s) {
      var c = centroid(s.outer);
      return mainBody.holes.some(function (h) { return inside(c, h); });
    };
    // A single small part next to the body and on its centre line is part
    // of the body (a bell's clapper, a battery's terminal). Repeated similar
    // marks (rain drops, level bars) are not.
    var mb = bbox(mainBody.outer), mcx = (mb[0] + mb[2]) / 2, mcy = (mb[1] + mb[3]) / 2;
    var attached = function (i) {
      var s = surfaces[i], c = centroid(s.outer);
      if (gap(s.outer, mainBody.outer) > 1.25 * stroke) return false;
      if (Math.abs(c[0] - mcx) > 1.2 && Math.abs(c[1] - mcy) > 1.2) return false;
      var similar = masses.filter(function (m, j) {
        return j !== i && j !== main && !inHoleOfMain(surfaces[j]) && Math.abs(m - masses[i]) <= 0.3 * masses[i];
      });
      return similar.length === 0;
    };
    var smaller = 0, comparable = 0;
    surfaces.forEach(function (s, i) {
      if (i === main) return;
      if (inHoleOfMain(s)) { roles[i] = 'secondary'; reasons.push(i + ': interior detail inside the main body'); return; }
      if (masses[i] < MASS_RATIO * big && attached(i)) { reasons.push(i + ': attached part of the main body'); return; }
      var modifier = inModifierZone(s.outer) && !inModifierZone(mainBody.outer) && masses[i] < 0.8 * big;
      if (modifier) { roles[i] = 'secondary'; smaller++; reasons.push(i + ': modifier in the GR12 zone'); return; }
      if (masses[i] < MASS_RATIO * big) { roles[i] = 'secondary'; smaller++; reasons.push(i + ': small mark'); return; }
      comparable++;
    });
    var ambiguous = false;
    if (comparable && !smaller && roles.every(function (r) { return r === 'primary'; })) {
      ambiguous = true;
      reasons.push('two or more parts of comparable mass: one colour; author a role');
    }
    // a filled glyph whose only marks are knockouts: a knockout that is a mark
    // (thin, not the glyph's outline counter) paints in the secondary colour
    if (o.filled && n === 1) {
      mainBody.holes.forEach(function (h, hi) {
        if (width(h) <= 1.6 * stroke && area(h) < 0.4 * area(mainBody.outer)) knockouts.push({surface: main, hole: hi});
      });
      if (knockouts.length) reasons.push('filled: ' + knockouts.length + ' knockout mark(s) paint secondary');
    }
    (o.authored || []).forEach(function (r, i) { if (r === 'primary' || r === 'secondary') roles[i] = r; });
    return {roles: roles, knockouts: knockouts, ambiguous: ambiguous, reasons: reasons};
  }

  var api = {assign: assign, MASS_RATIO: MASS_RATIO};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoColorRoles = api;
})(typeof window !== 'undefined' ? window : globalThis);
