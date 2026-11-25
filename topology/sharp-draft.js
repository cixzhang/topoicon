/* Draft sharp masters for the roundness axis (GR10 authoring aid).
 *
 *   TopoSharpDraft.draft(master, k = 1) -> master with corner arcs squared
 *
 * GR10 anchors the sharp end on an authored master. This draft is what an
 * authoring tool proposes to the designer: it squares only the arcs the
 * roles classifier calls "corner" (a rounded-rectangle corner, a folder
 * tab) and keeps "intrinsic" arcs (a shackle, a ring, a dial, a bubble
 * tail). Each corner arc is traced from its own end tangents, so a part
 * that joins next to it (a lock's shackle meeting the body) does not
 * block it: the first half of the arc moves onto the incoming tangent,
 * the second half onto the outgoing one, and k = 1 meets them in a
 * square corner. Dots and protected parts never change.
 *
 * Dependency-free; needs TopoRoles. Browser global TopoSharpDraft, Node module.exports.
 */
(function (global) {
  'use strict';
  var Roles = typeof require === 'function' ? require('./roles.js') : global.TopoRoles;

  function project(p, a, d) {             // p onto the line through a with unit direction d
    var t = (p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1];
    return [a[0] + d[0] * t, a[1] + d[1] * t];
  }

  function unit(a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
    return [dx / l, dy / l];
  }

  function squareArc(loop, arc, k) {
    var n = loop.length, idx = [];
    for (var i = arc.from; ; i = (i + 1) % n) { idx.push(i); if (i === arc.to) break; if (idx.length > n) return; }
    if (idx.length < 3) return;
    var a0 = loop[(arc.from - 1 + n) % n], a1 = loop[arc.from];
    var b0 = loop[arc.to], b1 = loop[(arc.to + 1) % n];
    var da = unit(a0, a1), db = unit(b0, b1);
    var den = da[0] * db[1] - da[1] * db[0];
    if (Math.abs(den) < 1e-6) return;
    var t = ((b0[0] - a1[0]) * db[1] - (b0[1] - a1[1]) * db[0]) / den;
    var corner = [a1[0] + da[0] * t, a1[1] + da[1] * t];
    if (t < 0 || Math.hypot(corner[0] - a1[0], corner[1] - a1[1]) > 3 * arc.radius + 1) return;
    var half = idx.length / 2, orig = idx.map(function (j) { return loop[j].slice(); });
    idx.forEach(function (j, m) {
      var target = m < half ? project(orig[m], a1, da) : project(orig[m], b0, db);
      // points beyond the corner along a tangent collapse onto the corner
      var along = m < half ? (target[0] - a1[0]) * da[0] + (target[1] - a1[1]) * da[1] : (b0[0] - target[0]) * db[0] + (b0[1] - target[1]) * db[1];
      if (along > t || along < 0) target = corner;
      if (Math.abs(m - (idx.length - 1) / 2) < 0.6) target = corner;
      loop[j] = [orig[m][0] + (target[0] - orig[m][0]) * k, orig[m][1] + (target[1] - orig[m][1]) * k];
    });
  }

  function draft(master, k) {
    if (k === undefined) k = 1;
    var roles = Roles.classify(master, {stroke: 2});
    var out = {surfaces: master.surfaces.map(function (s, i) {
      var r = roles.surfaces[i];
      var copy = {outer: s.outer.map(function (p) { return p.slice(); }),
                  holes: s.holes.map(function (h) { return h.map(function (p) { return p.slice(); }); })};
      ['depth', 'opacity', 'role', 'round'].forEach(function (key) { if (s[key] !== undefined) copy[key] = s[key]; });
      if (r.role === 'dot' || s.role === 'protected' || s.round === false) return copy;
      var loops = [copy.outer].concat(copy.holes);
      (r.arcs || []).forEach(function (arcs, li) {
        arcs.forEach(function (arc) { if (arc.kind === 'corner') squareArc(loops[li], arc, k); });
      });
      return copy;
    }), critical: master.critical || null};
    out.roles = roles;
    return out;
  }

  var api = {draft: draft};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoSharpDraft = api;
})(typeof window !== 'undefined' ? window : globalThis);
