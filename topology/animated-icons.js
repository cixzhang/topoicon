/* TopoIcon animated icons — single-icon frame animations (spec GR11).
 *
 *   mountAnimatedPanel(el, {renderer, animator, model, getTheme, names,
 *                           centerlines, autoplay})  -> {update, destroy}
 *   buildAnimations(opts) -> geometry + CSS for each tile (pure; tested)
 *
 * Every animation is CSS-driven. JavaScript runs once per theme change to
 * build path data from the renderer's output, and never per frame:
 * - bell ring: CSS rotate on the bell, plus a lagging clapper (a real
 *   rotation, not a morph);
 * - check draw-on: the rendered check, revealed by a round-capped
 *   stroke-dashoffset mask along its centerline, short arm first. The
 *   centerline is derived from the outline (raster skeleton, longest
 *   path, simplified) unless the caller passes one; a glyph that is not
 *   one open stroke falls back to a left-to-right wipe;
 * - play <-> pause: CSS `d` keyframes between point-compatible paths.
 *   Play is cut into two halves at the gap between the pause bars, and
 *   each half is paired with one bar, so no part fuses or splits;
 * - menu <-> close: the three menu bars move rigidly with CSS transforms
 *   (outer bars rotate into the X, middle bar fades). The X is built from
 *   the menu's own bars, so it inherits weight and roundness;
 * - heart fill pop: CSS `d` keyframes where each hole shrinks about its
 *   centroid with scale sqrt(1 - t), so the filled area grows linearly
 *   over the whole tween (no early pop), then a small scale pop;
 * - progress: a CSS @property number drives a conic mask on the ring.
 *
 * Theme axes: weight (renderer `weight`, in u), ink and wash colours
 * (wash fills the holes under the ink, as in duotone), and roundness,
 * which is passed to the renderer as `roundness` when the theme sets it
 * (hook for GR10; renderers without the axis ignore it).
 * prefers-reduced-motion: every tile swaps to a cross-fade between its
 * two static states, or to a static state (bell, progress).
 *
 * Dependency-free: browser global (mountAnimatedPanel, TopoAnimatedIcons)
 * and Node module.exports.
 */
(function (global) {
  'use strict';

  var DEFAULT_NAMES = {
    bell: 'bell', check: 'check', play: 'play', pause: 'pause',
    menu: 'menu', heart: 'heart', progress: 'circle'
  };
  var HEART_STOPS = 9;     // d keyframes per fill direction
  var PERIOD = { bell: 1800, check: 2600, playPause: 2600, menu: 2600, heart: 2800, progress: 4000 };

  // ------------------------------------------------------------------
  // Path data <-> loops
  // ------------------------------------------------------------------

  // Parses renderer path data (M/m L/l H/h V/v Z/z, compact numbers).
  function parseD(d) {
    var loops = [], cur = null, x = 0, y = 0, sx = 0, sy = 0;
    var re = /([MmLlHhVvZz])|(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)/g;
    var cmd = null, nums = [], m;
    function flush() {
      if (!cmd) return;
      var i = 0, rel = cmd === cmd.toLowerCase(), c = cmd.toUpperCase();
      if (c === 'Z') { if (cur && cur.length > 2) loops.push(cur); cur = null; x = sx; y = sy; return; }
      while (i < nums.length) {
        if (c === 'M' || c === 'L') {
          var nx = nums[i++], ny = nums[i++];
          x = rel ? x + nx : nx; y = rel ? y + ny : ny;
          if (c === 'M' && !cur) { if (cur && cur.length > 2) loops.push(cur); cur = [[x, y]]; sx = x; sy = y; c = 'L'; }
          else cur.push([x, y]);
        } else if (c === 'H') { x = rel ? x + nums[i++] : nums[i++]; cur.push([x, y]); }
        else if (c === 'V') { y = rel ? y + nums[i++] : nums[i++]; cur.push([x, y]); }
      }
    }
    while ((m = re.exec(d))) {
      if (m[1]) { flush(); cmd = m[1]; nums = []; if (cmd === 'Z' || cmd === 'z') { flush(); cmd = null; } }
      else nums.push(parseFloat(m[2]));
    }
    flush();
    if (cur && cur.length > 2) loops.push(cur);
    return loops;
  }

  function fmt(v) { return (Math.round(v * 100) / 100).toString(); }
  // Absolute, point-for-point path data: two loop lists with the same
  // point counts give the same command list, so CSS can interpolate `d`.
  function loopsToD(loops) {
    return loops.map(function (l) {
      return 'M' + l.map(function (p) { return fmt(p[0]) + ' ' + fmt(p[1]); }).join('L') + 'Z';
    }).join('');
  }

  // ------------------------------------------------------------------
  // Geometry helpers
  // ------------------------------------------------------------------

  function signedArea(p) {
    var a = 0;
    for (var i = 0; i < p.length; i++) { var q = p[i], r = p[(i + 1) % p.length]; a += (r[0] - q[0]) * (r[1] + q[1]); }
    return a / 2;
  }
  function area(p) { return Math.abs(signedArea(p)); }
  function centroid(p) {
    var x = 0, y = 0;
    p.forEach(function (q) { x += q[0]; y += q[1]; });
    return [x / p.length, y / p.length];
  }
  function bbox(loops) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    loops.forEach(function (l) { l.forEach(function (p) {
      b[0] = Math.min(b[0], p[0]); b[1] = Math.min(b[1], p[1]);
      b[2] = Math.max(b[2], p[0]); b[3] = Math.max(b[3], p[1]);
    }); });
    return b;
  }
  function inside(pt, poly) {
    var c = false;
    for (var i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      var a = poly[i], b = poly[j];
      if ((a[1] > pt[1]) !== (b[1] > pt[1])
          && pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0]) c = !c;
    }
    return c;
  }
  // Groups even-odd loops into surfaces {outer, holes} by nesting depth.
  function groupSurfaces(loops) {
    var info = loops.map(function (l, i) {
      var parents = [];
      loops.forEach(function (o, j) { if (j !== i && area(o) > area(l) && inside(l[0], o)) parents.push(j); });
      return { i: i, depth: parents.length, parents: parents };
    });
    var surfaces = [], byLoop = {};
    info.forEach(function (n) {
      if (n.depth % 2 === 0) { byLoop[n.i] = surfaces.length; surfaces.push({ outer: loops[n.i], holes: [] }); }
    });
    info.forEach(function (n) {
      if (n.depth % 2 === 1) {
        var best = -1;
        n.parents.forEach(function (j) { if (byLoop[j] !== undefined && (best < 0 || area(loops[j]) < area(loops[best]))) best = j; });
        if (best >= 0) surfaces[byLoop[best]].holes.push(loops[n.i]);
      }
    });
    return surfaces;
  }
  // Sutherland-Hodgman against the vertical line x = cut.
  function clipX(poly, cut, keepLeft) {
    function keep(p) { return keepLeft ? p[0] <= cut : p[0] >= cut; }
    var out = [];
    for (var i = 0; i < poly.length; i++) {
      var a = poly[i], b = poly[(i + 1) % poly.length];
      var ka = keep(a), kb = keep(b);
      if (ka) out.push(a);
      if (ka !== kb) {
        var t = (cut - a[0]) / (b[0] - a[0]);
        out.push([cut, a[1] + t * (b[1] - a[1])]);
      }
    }
    return out;
  }
  function scaleAbout(loop, c, s) {
    return loop.map(function (p) { return [c[0] + (p[0] - c[0]) * s, c[1] + (p[1] - c[1]) * s]; });
  }

  // ------------------------------------------------------------------
  // Theme -> rendered loops
  // ------------------------------------------------------------------

  function renderLoops(renderer, icon, theme) {
    var opts = { variant: 'outline', icon: icon, size: 24, weight: theme.weight || 0 };
    // GR10 hook: roundness reaches the renderer when the theme sets it.
    if (theme.roundness !== undefined && theme.roundness !== null) opts.roundness = theme.roundness;
    var r = renderer.SVGIcon(opts);
    var re = /<path d="([^"]+)"[^>]*fill-rule="evenodd"/g, m, loops = [];
    while ((m = re.exec(r.svg))) loops = loops.concat(parseD(m[1]));
    return loops;
  }

  // ------------------------------------------------------------------
  // Per-animation geometry
  // ------------------------------------------------------------------

  function buildBell(loops) {
    var s = groupSurfaces(loops);
    if (!s.length) return null;
    s.sort(function (a, b) { return area(b.outer) - area(a.outer); });
    var body = s[0], rest = s.slice(1);
    var b = bbox([body.outer]);
    return {
      body: loopsToD([body.outer].concat(body.holes)),
      bodyWash: loopsToD(body.holes),
      clapper: loopsToD([].concat.apply([], rest.map(function (x) { return [x.outer].concat(x.holes); }))),
      pivot: [(b[0] + b[2]) / 2, b[1] + 1]
    };
  }

  // ------------------------------------------------------------------
  // Centerline of a stroke glyph stored as a filled outline (draw-on).
  // ------------------------------------------------------------------

  var SKEL_STEP = 0.1;   // raster step, u
  var SKEL_SIMPLIFY = 0.35;

  function distToSeg(p, a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
    var t = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) : 0;
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }
  function distToPolyline(p, line) {
    var d = Infinity;
    for (var i = 0; i + 1 < line.length; i++) d = Math.min(d, distToSeg(p, line[i], line[i + 1]));
    return d;
  }
  function distToBoundary(p, loops) {
    var d = Infinity;
    loops.forEach(function (l) {
      for (var i = 0; i < l.length; i++) d = Math.min(d, distToSeg(p, l[i], l[(i + 1) % l.length]));
    });
    return d;
  }
  function inInk(p, loops) {
    var c = false;
    loops.forEach(function (l) { if (inside(p, l)) c = !c; });
    return c;
  }
  function simplifyDP(pts, tol) {
    if (pts.length < 3) return pts.slice();
    var a = pts[0], b = pts[pts.length - 1], worst = -1, wi = 0;
    for (var i = 1; i < pts.length - 1; i++) {
      var d = distToSeg(pts[i], a, b);
      if (d > worst) { worst = d; wi = i; }
    }
    if (worst <= tol) return [a, b];
    var l = simplifyDP(pts.slice(0, wi + 1), tol), r = simplifyDP(pts.slice(wi), tol);
    return l.slice(0, -1).concat(r);
  }
  function polylineLength(line) {
    var s = 0;
    for (var i = 0; i + 1 < line.length; i++) s += Math.hypot(line[i + 1][0] - line[i][0], line[i + 1][1] - line[i][1]);
    return s;
  }

  // Raster skeleton (Guo-Hall thinning) of a one-surface, hole-free
  // outline, reduced to its longest path, simplified, and extended along
  // its end directions to just inside the stroke ends. Returns null when
  // the glyph is not a single open stroke (the caller wipes instead).
  function deriveCenterline(loops) {
    var surfaces = groupSurfaces(loops);
    if (surfaces.length !== 1 || surfaces[0].holes.length) return null;
    var b = bbox(loops), st = SKEL_STEP, pad = 2;
    var W = Math.ceil((b[2] - b[0]) / st) + 2 * pad, H = Math.ceil((b[3] - b[1]) / st) + 2 * pad;
    var x0 = b[0] - pad * st, y0 = b[1] - pad * st;
    var g = new Uint8Array(W * H);
    for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) {
      if (inInk([x0 + (x + 0.5) * st, y0 + (y + 0.5) * st], loops)) g[y * W + x] = 1;
    }
    // Guo-Hall thinning (keeps 2-pixel diagonals that Zhang-Suen erodes).
    var changed = true, del = [];
    function nb(i) {
      return [g[i - W], g[i - W + 1], g[i + 1], g[i + W + 1], g[i + W], g[i + W - 1], g[i - 1], g[i - W - 1]];
    }
    while (changed) {
      changed = false;
      for (var pass = 0; pass < 2; pass++) {
        del.length = 0;
        for (var yy = 1; yy < H - 1; yy++) for (var xx = 1; xx < W - 1; xx++) {
          var i = yy * W + xx;
          if (!g[i]) continue;
          var n = nb(i);
          var p2 = n[0], p3 = n[1], p4 = n[2], p5 = n[3], p6 = n[4], p7 = n[5], p8 = n[6], p9 = n[7];
          var C = (!p2 && (p3 || p4)) + (!p4 && (p5 || p6)) + (!p6 && (p7 || p8)) + (!p8 && (p9 || p2));
          var N1 = (p9 || p2) + (p3 || p4) + (p5 || p6) + (p7 || p8);
          var N2 = (p2 || p3) + (p4 || p5) + (p6 || p7) + (p8 || p9);
          var N = Math.min(N1, N2);
          var M = pass === 0 ? ((p6 || p7 || !p9) && p8) : ((p2 || p3 || !p5) && p4);
          if (C !== 1 || N < 2 || N > 3 || M) continue;
          del.push(i);
        }
        if (del.length) { changed = true; del.forEach(function (j) { g[j] = 0; }); }
      }
    }
    // Longest path: two breadth-first sweeps over the 8-connected skeleton.
    var nodes = [];
    for (var j = 0; j < W * H; j++) if (g[j]) nodes.push(j);
    if (nodes.length < 4) return null;
    var OFF = [-W - 1, -W, -W + 1, -1, 1, W - 1, W, W + 1];
    function sweep(from) {
      var dist = new Int32Array(W * H).fill(-1), prev = new Int32Array(W * H).fill(-1), q = [from], far = from;
      dist[from] = 0;
      for (var h = 0; h < q.length; h++) {
        var c = q[h];
        if (dist[c] > dist[far]) far = c;
        for (var o = 0; o < 8; o++) { var d = c + OFF[o]; if (g[d] && dist[d] < 0) { dist[d] = dist[c] + 1; prev[d] = c; q.push(d); } }
      }
      return { far: far, prev: prev };
    }
    var a = sweep(nodes[0]).far, s2 = sweep(a), path = [];
    for (var c2 = s2.far; c2 >= 0; c2 = s2.prev[c2]) path.push([x0 + (c2 % W + 0.5) * st, y0 + (Math.floor(c2 / W) + 0.5) * st]);
    var line = simplifyDP(path, SKEL_SIMPLIFY);
    if (line.length < 2) return null;
    // Stroke width: twice the median inset of the skeleton.
    var insets = path.map(function (p) { return distToBoundary(p, loops); }).sort(function (u, v) { return u - v; });
    var half = insets[insets.length >> 1];
    // Butt or square ends fork the skeleton toward their corners: drop an
    // end leg shorter than the stroke, so the line ends on the arm's axis.
    function legLen(i, j) { return Math.hypot(line[j][0] - line[i][0], line[j][1] - line[i][1]); }
    while (line.length > 2 && legLen(0, 1) < 2 * half) line.shift();
    while (line.length > 2 && legLen(line.length - 2, line.length - 1) < 2 * half) line.pop();
    // Thinning stops short of the stroke ends: extend each end along its
    // direction to the boundary, then pull back inside by half a radius.
    function extend(end, prevPt) {
      var dx = end[0] - prevPt[0], dy = end[1] - prevPt[1], l = Math.hypot(dx, dy) || 1;
      dx /= l; dy /= l;
      var t = 0;
      while (t < 6 && inInk([end[0] + (t + 0.05) * dx, end[1] + (t + 0.05) * dy], loops)) t += 0.05;
      t = Math.max(0, t - half * 0.5);
      return [end[0] + t * dx, end[1] + t * dy];
    }
    line[0] = extend(line[0], line[1]);
    line[line.length - 1] = extend(line[line.length - 1], line[line.length - 2]);
    // Draw from the shorter end leg to the longer one (short arm first).
    var first = Math.hypot(line[1][0] - line[0][0], line[1][1] - line[0][1]);
    var n2 = line.length, last = Math.hypot(line[n2 - 1][0] - line[n2 - 2][0], line[n2 - 1][1] - line[n2 - 2][1]);
    if (first > last) line.reverse();
    // Mask width: at least the stroke + 1u, and wide enough that every ink
    // point is within half a width of the line (miter corners included).
    var cover = 0;
    for (var yy2 = 0; yy2 < H; yy2++) for (var xx2 = 0; xx2 < W; xx2++) {
      var pt = [x0 + (xx2 + 0.5) * st, y0 + (yy2 + 0.5) * st];
      if (inInk(pt, loops)) cover = Math.max(cover, distToPolyline(pt, line));
    }
    loops.forEach(function (l) { l.forEach(function (p) { cover = Math.max(cover, distToPolyline(p, line)); }); });
    // A branched glyph (x, arrow) is not one stroke: its far ink is much
    // further from the line than a stroke's half width. Wipe instead.
    if (2 * cover > 1.6 * 2 * half + 1) return null;
    // Each vertex leg's share of the total length drives the timing.
    var total = polylineLength(line), legs = [];
    for (var m = 0; m + 1 < line.length; m++) legs.push(Math.hypot(line[m + 1][0] - line[m][0], line[m + 1][1] - line[m][1]) / total);
    return { points: line, stroke: 2 * half, width: Math.max(2 * half + 1, 2 * cover + 2 * st), legs: legs };
  }

  function buildCheck(loops, centerline) {
    var info = null, d = null;
    if (centerline === false) info = null;            // explicit wipe
    else if (typeof centerline === 'string') {
      var pts = parseD(centerline.replace(/[Zz]/g, ''))[0] || null;
      d = centerline; info = { points: null, width: null, legs: null, given: true };
      if (pts) {
        info.points = pts;
        var tl = polylineLength(pts);
        info.legs = [Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]) / tl];
      }
    } else info = deriveCenterline(loops);
    if (info && info.points && !d) d = 'M' + info.points.map(function (p) { return fmt(p[0]) + ' ' + fmt(p[1]); }).join('L');
    var stroke = info && info.stroke ? info.stroke : 2;
    return {
      ink: loopsToD(loops),
      wash: loopsToD(groupSurfaces(loops).reduce(function (a, x) { return a.concat(x.holes); }, [])),
      centerline: info ? d : null,
      points: info ? info.points : null,
      // Short arm first; its share of the length is its share of the time.
      firstLeg: info && info.legs ? info.legs[0] : 0.35,
      maskWidth: info && info.width ? info.width : stroke + 1,
      bbox: bbox(loops)
    };
  }

  // Play cut at the gap between the pause bars; each half pairs with one
  // bar (outer with outer, hole with hole) via the animator's alignment,
  // so frames 0 and 1 have identical point counts.
  function buildPlayPause(animator, playLoops, pauseLoops) {
    var play = groupSurfaces(playLoops), pause = groupSurfaces(pauseLoops);
    if (play.length !== 1 || pause.length !== 2) return { fallback: 'structure' };
    pause.sort(function (a, b) { return centroid(a.outer)[0] - centroid(b.outer)[0]; });
    var cut = (bbox([pause[0].outer])[2] + bbox([pause[1].outer])[0]) / 2;
    var halves = [true, false].map(function (left) {
      return { outer: clipX(play[0].outer, cut, left),
               holes: play[0].holes.map(function (h) { return clipX(h, cut, left); })
                 .filter(function (h) { return h.length > 2 && area(h) > 0.01; }) };
    });
    var a = [], b = [], aWash = [], bWash = [];
    for (var i = 0; i < 2; i++) {
      var plan = animator.prepareMorph({ surfaces: [halves[i]] }, { surfaces: [pause[i]] });
      var f0 = animator.frameAt(plan, 0), f1 = animator.frameAt(plan, 1);
      if (!plan.sameSignature || f0.surfaces.length !== 1 || f1.surfaces.length !== 1) return { fallback: 'pairing' };
      var s0 = f0.surfaces[0], s1 = f1.surfaces[0];
      a.push(s0.outer); b.push(s1.outer);
      s0.holes.forEach(function (h) { a.push(h); aWash.push(h); });
      s1.holes.forEach(function (h) { b.push(h); bWash.push(h); });
    }
    return { a: loopsToD(a), b: loopsToD(b), aWash: loopsToD(aWash), bWash: loopsToD(bWash),
             aLoops: a, bLoops: b, cut: cut };
  }

  // Menu bars -> X: outer bars rotate +-45 deg about their own centres and
  // move to the icon centre; the middle bar fades. Rigid, so no bar ever
  // changes shape, fuses or splits.
  function buildMenu(loops) {
    var s = groupSurfaces(loops);
    if (s.length !== 3) return null;
    s.sort(function (a, b) { return centroid(a.outer)[1] - centroid(b.outer)[1]; });
    return s.map(function (x, i) {
      var bb = bbox([x.outer]);
      var c = [(bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2];
      return { d: loopsToD([x.outer].concat(x.holes)), center: c,
               to: i === 1 ? null : { dx: 12 - c[0], dy: 12 - c[1], rot: i === 0 ? 45 : -45 } };
    });
  }

  // Outline -> filled frames: every hole shrinks about its centroid with
  // scale sqrt(1 - u), so the remaining hole area is (1 - u) — the fill
  // grows linearly with time instead of finishing by u = 0.3.
  function fillFrames(loops, stops) {
    var s = groupSurfaces(loops);
    var frames = [];
    for (var k = 0; k < stops; k++) {
      var u = k / (stops - 1), sc = Math.sqrt(1 - u), out = [], holes = [];
      s.forEach(function (x) {
        out.push(x.outer);
        x.holes.forEach(function (h) {
          // At u = 1 the hole keeps its point count but has zero area.
          var hh = scaleAbout(h, centroid(h), Math.max(sc, 0));
          out.push(hh); holes.push(hh);
        });
      });
      frames.push({ u: u, loops: out, holes: holes, d: loopsToD(out), wash: loopsToD(holes) });
    }
    return frames;
  }

  function buildAnimations(opts) {
    var renderer = opts.renderer, animator = opts.animator, model = opts.model;
    var theme = opts.theme || {};
    var names = Object.assign({}, DEFAULT_NAMES, opts.names || {});
    var given = opts.centerlines || {};
    function icon(key) {
      var ic = model.icons[names[key]];
      return ic && ic.variants && ic.variants.outline ? ic : null;
    }
    function L(key) { var ic = icon(key); return ic ? renderLoops(renderer, ic, theme) : null; }
    var out = { missing: [] };
    var bell = L('bell'), check = L('check'), play = L('play'), pause = L('pause'),
        menu = L('menu'), heart = L('heart'), prog = L('progress');
    out.bell = bell && buildBell(bell);
    // Centerline: a caller-given path data string wins; `false` forces the
    // wipe; otherwise it is derived from the rendered outline.
    var line = given[names.check] !== undefined ? given[names.check] : given.check;
    out.check = check && buildCheck(check, line);
    out.playPause = play && pause ? buildPlayPause(animator, play, pause) : null;
    out.menu = menu && buildMenu(menu);
    out.heart = heart && fillFrames(heart, HEART_STOPS);
    out.progress = prog && { d: loopsToD(prog) };
    Object.keys(DEFAULT_NAMES).forEach(function (k) { if (!icon(k)) out.missing.push(k + ' (' + names[k] + ')'); });
    return out;
  }

  // ------------------------------------------------------------------
  // CSS
  // ------------------------------------------------------------------

  var BASE_CSS = [
    '.tai-panel{display:grid;grid-template-columns:repeat(3,minmax(120px,1fr));gap:16px;font:13px/1.3 system-ui,-apple-system,sans-serif}',
    '.tai-tile{all:unset;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;gap:8px;padding:14px 8px 10px;border-radius:14px;background:var(--tai-tile-bg,#f2f2f7);cursor:pointer}',
    '.tai-tile:focus-visible{outline:2px solid var(--tai-focus,#007aff);outline-offset:2px}',
    '.tai-label{color:var(--tai-label,#3a3a3c)}',
    '.tai-stage{position:relative;width:var(--tai-size,96px);height:var(--tai-size,96px)}',
    '.tai-stage svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}',
    '.tai-anim path,.tai-anim g{transform-box:view-box}',
    '.tai-rm{display:none}',
    '.tai-missing{color:#8e8e93}',
    '@property --tai-p{syntax:"<number>";inherits:true;initial-value:0}',
    '.tai-progress svg.tai-anim .tai-fill{-webkit-mask:conic-gradient(#000 calc(var(--tai-p)*1turn),#0000 0);mask:conic-gradient(#000 calc(var(--tai-p)*1turn),#0000 0)}',
    '.tai-progress{--tai-p:var(--tai-value,0);transition:--tai-p .6s cubic-bezier(.4,0,.2,1)}',
    '@media (prefers-reduced-motion: reduce){.tai-anim{display:none}.tai-rm{display:block}.tai-progress{transition:none}}'
  ].join('\n');

  var EASE = 'cubic-bezier(.4,0,.2,1)';

  function kf(name, stops) {
    return '@keyframes ' + name + '{' + stops.map(function (s) {
      return s[0] + '%{' + s[1] + '}';
    }).join('') + '}';
  }
  function dProp(d) { return 'd:path("' + d + '")'; }

  // Builds tiles + per-instance CSS. Returns {html, css}.
  function buildPanelMarkup(geo, theme, id, autoplay) {
    var ink = theme.ink || 'currentColor';
    var wash = theme.wash || null;
    var washOp = theme.washOpacity === undefined ? 0.3 : theme.washOpacity;
    var css = [], tiles = [];
    var A = autoplay ? ' ' + 'infinite' : '';
    function svg(cls, inner) {
      return '<svg class="' + cls + '" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + inner + '</svg>';
    }
    function inkPath(d, extra) { return '<path d="' + d + '" fill="' + ink + '" fill-rule="evenodd"' + (extra || '') + '/>'; }
    function washPath(d, extra) {
      return wash && d ? '<path d="' + d + '" fill="' + wash + '" fill-opacity="' + washOp + '"' + (extra || '') + '/>' : '';
    }
    function tile(key, label, anim, rmA, rmB, rmKind) {
      tiles.push('<button type="button" class="tai-tile tai-' + key + '" data-tai="' + key + '" aria-label="' + label + '">'
        + '<span class="tai-stage">' + anim
        + (rmA ? '<span class="tai-rm tai-rm-a">' + rmA + '</span>' : '')
        + (rmB ? '<span class="tai-rm tai-rm-b">' + rmB + '</span>' : '')
        + '</span><span class="tai-label">' + label + '</span></button>');
      if (rmB) {
        // Reduced motion: cross-fade between the two static states.
        var P = PERIOD[rmKind] || 2600;
        css.push(kf(id + '-rmA', [[0, 'opacity:1'], [10, 'opacity:1'], [18, 'opacity:0'], [60, 'opacity:0'], [68, 'opacity:1'], [100, 'opacity:1']]));
        css.push(kf(id + '-rmB', [[0, 'opacity:0'], [10, 'opacity:0'], [18, 'opacity:1'], [60, 'opacity:1'], [68, 'opacity:0'], [100, 'opacity:0']]));
        css.push('#' + id + ' .tai-' + key + ' .tai-rm-b{position:absolute;inset:0}');
        if (autoplay) {
          css.push('#' + id + ' .tai-' + key + ' .tai-rm-a{animation:' + id + '-rmA ' + P + 'ms linear infinite}');
          css.push('#' + id + ' .tai-' + key + ' .tai-rm-b{animation:' + id + '-rmB ' + P + 'ms linear infinite}');
        } else {
          css.push('#' + id + ' .tai-' + key + ' .tai-rm-a,#' + id + ' .tai-' + key + ' .tai-rm-b{transition:opacity .15s linear}');
          css.push('#' + id + ' .tai-' + key + ' .tai-rm-b{opacity:0}');
          css.push('#' + id + ' .tai-' + key + '.is-b .tai-rm-a{opacity:0}#' + id + ' .tai-' + key + '.is-b .tai-rm-b{opacity:1}');
        }
      }
    }
    var S = '#' + id + ' ';

    if (geo.bell) {
      var g = geo.bell, P = PERIOD.bell, pv = fmt(g.pivot[0]) + 'px ' + fmt(g.pivot[1]) + 'px';
      var ring = [[0, 0], [8, 14], [16, -12], [24, 9], [32, -6], [40, 3], [48, 0], [100, 0]];
      css.push(kf(id + '-ring', ring.map(function (r) { return [r[0], 'transform:rotate(' + r[1] + 'deg);animation-timing-function:' + EASE]; })));
      // Clapper lags the body by one step and swings a little further.
      var lag = [[0, 0], [6, 0], [14, -8], [22, 10], [30, -7], [38, 5], [46, -2], [54, 0], [100, 0]];
      css.push(kf(id + '-clap', lag.map(function (r) { return [r[0], 'transform:rotate(' + r[1] + 'deg);animation-timing-function:' + EASE]; })));
      css.push(S + '.tai-bell .tai-ring,' + S + '.tai-bell .tai-clap{transform-origin:' + pv + '}');
      if (autoplay) {
        css.push(S + '.tai-bell .tai-ring{animation:' + id + '-ring ' + P + 'ms infinite}');
        css.push(S + '.tai-bell .tai-clap{animation:' + id + '-clap ' + P + 'ms infinite}');
      } else {
        css.push(S + '.tai-bell.is-b .tai-ring{animation:' + id + '-ring ' + P + 'ms 1}');
        css.push(S + '.tai-bell.is-b .tai-clap{animation:' + id + '-clap ' + P + 'ms 1}');
      }
      var bellStatic = washPath(g.bodyWash) + inkPath(g.body) + (g.clapper ? inkPath(g.clapper) : '');
      tile('bell', 'Bell ring',
        svg('tai-anim', '<g class="tai-ring">' + washPath(g.bodyWash) + inkPath(g.body)
          + (g.clapper ? '<g class="tai-clap">' + inkPath(g.clapper) + '</g>' : '') + '</g>'),
        svg('', bellStatic), null);
    }

    if (geo.check) {
      var c = geo.check, Pc = PERIOD.check, mid = id + '-cm';
      var mask;
      if (c.centerline) {
        mask = '<mask id="' + mid + '" maskUnits="userSpaceOnUse" x="-2" y="-2" width="28" height="28">'
          + '<path class="tai-draw" d="' + c.centerline + '" fill="none" stroke="#fff" stroke-width="' + c.maskWidth
          + '" stroke-linecap="round" stroke-linejoin="round" pathLength="1" stroke-dasharray="1 2"/></mask>';
        // Draw window 0..40% of the cycle: the short arm gets its share of
        // the length (about a third), the long arm eases out.
        var DRAW = 40, split = +(DRAW * c.firstLeg).toFixed(2);
        css.push(kf(id + '-draw', [[0, 'stroke-dashoffset:1;animation-timing-function:cubic-bezier(.45,0,.75,.6)'],
          [split, 'stroke-dashoffset:' + fmt(1 - c.firstLeg) + ';animation-timing-function:cubic-bezier(.15,.55,.3,1)'],
          [DRAW, 'stroke-dashoffset:0'], [100, 'stroke-dashoffset:0']]));
        css.push(S + '.tai-check .tai-draw{stroke-dashoffset:1}');
      } else {
        // No centerline: a left-to-right wipe.
        mask = '<mask id="' + mid + '" maskUnits="userSpaceOnUse" x="-2" y="-2" width="28" height="28">'
          + '<rect class="tai-draw" x="-2" y="-2" width="28" height="28" fill="#fff"/></mask>';
        css.push(kf(id + '-draw', [[0, 'transform:scaleX(0);animation-timing-function:' + EASE], [40, 'transform:scaleX(1)'], [100, 'transform:scaleX(1)']]));
        css.push(S + '.tai-check .tai-draw{transform-origin:-2px 12px;transform:scaleX(0)}');
      }
      css.push(kf(id + '-chk', [[0, 'opacity:1'], [82, 'opacity:1'], [94, 'opacity:0'], [100, 'opacity:0']]));
      if (autoplay) {
        css.push(S + '.tai-check .tai-draw{animation:' + id + '-draw ' + Pc + 'ms infinite}');
        css.push(S + '.tai-check .tai-inkg{animation:' + id + '-chk ' + Pc + 'ms infinite}');
      } else {
        css.push(S + '.tai-check.is-b .tai-draw{animation:' + id + '-draw ' + Pc + 'ms forwards}');
      }
      tile('check', 'Check draw-on',
        svg('tai-anim', '<defs>' + mask + '</defs><g class="tai-inkg" mask="url(#' + mid + ')">' + washPath(c.wash) + inkPath(c.ink) + '</g>'),
        svg('', washPath(c.wash) + inkPath(c.ink)), null);
    }

    if (geo.playPause && !geo.playPause.fallback) {
      var pp = geo.playPause, Pp = PERIOD.playPause;
      var stopsP = [[0, pp.a], [10, pp.a], [40, pp.b], [60, pp.b], [90, pp.a], [100, pp.a]];
      css.push(kf(id + '-pp', stopsP.map(function (s) { return [s[0], dProp(s[1]) + ';animation-timing-function:' + EASE]; })));
      if (wash) {
        var stopsW = [[0, pp.aWash], [10, pp.aWash], [40, pp.bWash], [60, pp.bWash], [90, pp.aWash], [100, pp.aWash]];
        css.push(kf(id + '-ppw', stopsW.map(function (s) { return [s[0], dProp(s[1]) + ';animation-timing-function:' + EASE]; })));
      }
      if (autoplay) {
        css.push(S + '.tai-playpause .tai-pp{animation:' + id + '-pp ' + Pp + 'ms infinite}');
        css.push(S + '.tai-playpause .tai-ppw{animation:' + id + '-ppw ' + Pp + 'ms infinite}');
      } else {
        css.push(S + '.tai-playpause .tai-pp{' + dProp(pp.a) + ';transition:d .35s ' + EASE + '}');
        css.push(S + '.tai-playpause.is-b .tai-pp{' + dProp(pp.b) + '}');
        css.push(S + '.tai-playpause .tai-ppw{' + dProp(pp.aWash) + ';transition:d .35s ' + EASE + '}');
        css.push(S + '.tai-playpause.is-b .tai-ppw{' + dProp(pp.bWash) + '}');
      }
      tile('playpause', 'Play ↔ pause',
        svg('tai-anim', washPath(pp.aWash, ' class="tai-ppw"') + inkPath(pp.a, ' class="tai-pp"')),
        svg('', washPath(pp.aWash) + inkPath(pp.a)), svg('', washPath(pp.bWash) + inkPath(pp.b)), 'playPause');
    }

    if (geo.menu) {
      var Pm = PERIOD.menu, bars = geo.menu, inner = '';
      bars.forEach(function (bar, i) {
        var cls = 'tai-bar' + i, origin = fmt(bar.center[0]) + 'px ' + fmt(bar.center[1]) + 'px';
        var to = bar.to ? 'transform:translate(' + fmt(bar.to.dx) + 'px,' + fmt(bar.to.dy) + 'px) rotate(' + bar.to.rot + 'deg)'
          : 'transform:scaleX(0);opacity:0';
        var from = bar.to ? 'transform:translate(0,0) rotate(0deg)' : 'transform:scaleX(1);opacity:1';
        css.push(S + '.tai-menu .' + cls + '{transform-origin:' + origin + '}');
        css.push(kf(id + '-' + cls, [[0, from + ';animation-timing-function:' + EASE], [10, from + ';animation-timing-function:' + EASE],
          [40, to + ';animation-timing-function:' + EASE], [60, to + ';animation-timing-function:' + EASE], [90, from], [100, from]]));
        if (autoplay) css.push(S + '.tai-menu .' + cls + '{animation:' + id + '-' + cls + ' ' + Pm + 'ms infinite}');
        else {
          css.push(S + '.tai-menu .' + cls + '{transition:transform .35s ' + EASE + ',opacity .2s linear}');
          css.push(S + '.tai-menu.is-b .' + cls + '{' + to + '}');
        }
        inner += inkPath(bar.d, ' class="' + cls + '"');
      });
      var xStatic = bars.map(function (bar) {
        if (!bar.to) return '';
        return '<g transform="translate(' + fmt(bar.to.dx) + ' ' + fmt(bar.to.dy) + ') rotate(' + bar.to.rot + ' ' + fmt(bar.center[0]) + ' ' + fmt(bar.center[1]) + ')">' + inkPath(bar.d) + '</g>';
      }).join('');
      tile('menu', 'Menu ↔ close', svg('tai-anim', inner),
        svg('', bars.map(function (b) { return inkPath(b.d); }).join('')), svg('', xStatic), 'menu');
    }

    if (geo.heart) {
      var fr = geo.heart, Ph = PERIOD.heart, n = fr.length;
      var stopsH = [[0, fr[0]]];
      for (var k = 0; k < n; k++) stopsH.push([+(10 + 30 * k / (n - 1)).toFixed(2), fr[k]]);
      for (var k2 = 0; k2 < n; k2++) stopsH.push([+(60 + 30 * k2 / (n - 1)).toFixed(2), fr[n - 1 - k2]]);
      stopsH.push([100, fr[0]]);
      css.push(kf(id + '-hf', stopsH.map(function (s) { return [s[0], dProp(s[1].d)]; })));
      if (wash) css.push(kf(id + '-hw', stopsH.map(function (s) { return [s[0], dProp(s[1].wash)]; })));
      css.push(kf(id + '-pop', [[0, 'transform:scale(1)'], [40, 'transform:scale(1);animation-timing-function:ease-out'], [46, 'transform:scale(1.14);animation-timing-function:ease-in-out'], [54, 'transform:scale(1)'], [100, 'transform:scale(1)']]));
      css.push(S + '.tai-heart .tai-pop{transform-origin:12px 12px}');
      // Press: forward fill (10%..54% of the cycle) on, reverse off.
      var fillOnly = [];
      for (var k3 = 0; k3 < n; k3++) fillOnly.push([+(100 * k3 / (n - 1)).toFixed(2), dProp(fr[k3].d)]);
      css.push(kf(id + '-hon', fillOnly));
      if (autoplay) {
        css.push(S + '.tai-heart .tai-hp{animation:' + id + '-hf ' + Ph + 'ms linear infinite}');
        css.push(S + '.tai-heart .tai-hw{animation:' + id + '-hw ' + Ph + 'ms linear infinite}');
        css.push(S + '.tai-heart .tai-pop{animation:' + id + '-pop ' + Ph + 'ms infinite}');
      } else {
        css.push(kf(id + '-pop1', [[0, 'transform:scale(1)'], [70, 'transform:scale(1);animation-timing-function:ease-out'], [84, 'transform:scale(1.14);animation-timing-function:ease-in-out'], [100, 'transform:scale(1)']]));
        css.push(S + '.tai-heart.is-b .tai-hp{animation:' + id + '-hon .5s linear forwards}');
        css.push(S + '.tai-heart.is-b .tai-pop{animation:' + id + '-pop1 .7s}');
        css.push(S + '.tai-heart.was-b:not(.is-b) .tai-hp{animation:' + id + '-hon .5s linear reverse forwards}');
      }
      tile('heart', 'Heart fill pop',
        svg('tai-anim', '<g class="tai-pop">' + washPath(fr[0].wash, ' class="tai-hw"') + inkPath(fr[0].d, ' class="tai-hp"') + '</g>'),
        svg('', washPath(fr[0].wash) + inkPath(fr[0].d)), svg('', inkPath(fr[n - 1].d)), 'heart');
    }

    if (geo.progress) {
      var Pg = PERIOD.progress;
      css.push(kf(id + '-prog', [[0, '--tai-p:0'], [8, '--tai-p:0;animation-timing-function:' + EASE], [22, '--tai-p:.3'], [32, '--tai-p:.3;animation-timing-function:' + EASE],
        [48, '--tai-p:.65'], [58, '--tai-p:.65;animation-timing-function:' + EASE], [78, '--tai-p:1'], [92, '--tai-p:1'], [100, '--tai-p:1']]));
      css.push(kf(id + '-progfade', [[0, 'opacity:1'], [92, 'opacity:1'], [99, 'opacity:0'], [100, 'opacity:0']]));
      if (autoplay) {
        css.push(S + '.tai-progress{animation:' + id + '-prog ' + Pg + 'ms infinite}');
        css.push(S + '.tai-progress .tai-fill{animation:' + id + '-progfade ' + Pg + 'ms infinite}');
      }
      var track = '<path d="' + geo.progress.d + '" fill="' + ink + '" fill-opacity=".18" fill-rule="evenodd"/>';
      tile('progress', 'Progress value',
        svg('tai-anim', track + '<g class="tai-fill">' + inkPath(geo.progress.d) + '</g>'),
        svg('', track + '<g style="-webkit-mask:conic-gradient(#000 calc(.65*1turn),#0000 0);mask:conic-gradient(#000 calc(.65*1turn),#0000 0)">' + inkPath(geo.progress.d) + '</g>'), null);
    }
    return { html: tiles.join(''), css: css.join('\n') };
  }

  // ------------------------------------------------------------------
  // Mount
  // ------------------------------------------------------------------

  var counter = 0;
  function mountAnimatedPanel(el, opts) {
    opts = opts || {};
    var doc = el.ownerDocument;
    if (!doc.getElementById('tai-base-css')) {
      var base = doc.createElement('style'); base.id = 'tai-base-css'; base.textContent = BASE_CSS;
      doc.head.appendChild(base);
    }
    var id = 'tai-' + (++counter) + '-' + Math.random().toString(36).slice(2, 7);
    var root = doc.createElement('div'); root.className = 'tai-panel'; root.id = id;
    var style = doc.createElement('style');
    el.appendChild(style); el.appendChild(root);
    var autoplay = opts.autoplay !== false;
    var geo = null;
    function update() {
      var theme = (opts.getTheme && opts.getTheme()) || {};
      geo = buildAnimations({ renderer: opts.renderer, animator: opts.animator, model: opts.model,
        theme: theme, names: opts.names, centerlines: opts.centerlines });
      var mk = buildPanelMarkup(geo, theme, id, autoplay);
      style.textContent = mk.css;
      root.innerHTML = mk.html + geo.missing.map(function (m) {
        return '<div class="tai-tile tai-missing">' + m + ': not in this model</div>';
      }).join('');
      root.querySelectorAll('.tai-progress').forEach(function (t) { t.style.setProperty('--tai-value', '0'); });
    }
    function onClick(e) {
      var t = e.target.closest && e.target.closest('.tai-tile[data-tai]');
      if (!t || autoplay) return;
      if (t.dataset.tai === 'progress') {
        var v = (parseFloat(t.style.getPropertyValue('--tai-value')) || 0) + 0.25;
        t.style.setProperty('--tai-value', String(v > 1.001 ? 0 : v));
      } else if (t.dataset.tai === 'bell') {
        t.classList.remove('is-b'); void t.offsetWidth; t.classList.add('is-b');
      } else { if (t.classList.contains('is-b')) t.classList.add('was-b'); t.classList.toggle('is-b'); }
    }
    root.addEventListener('click', onClick);
    update();
    return {
      update: update,
      geometry: function () { return geo; },
      destroy: function () { root.removeEventListener('click', onClick); root.remove(); style.remove(); }
    };
  }

  var api = {
    mountAnimatedPanel: mountAnimatedPanel,
    buildAnimations: buildAnimations,
    buildPanelMarkup: buildPanelMarkup,
    BASE_CSS: BASE_CSS,
    PERIOD: PERIOD,
    DEFAULT_NAMES: DEFAULT_NAMES,
    // Internals exposed for tests:
    _parseD: parseD, _groupSurfaces: groupSurfaces, _clipX: clipX,
    _fillFrames: fillFrames, _area: area,
    _deriveCenterline: deriveCenterline, _inInk: inInk, _distToPolyline: distToPolyline
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoAnimatedIcons = api;
  global.mountAnimatedPanel = mountAnimatedPanel;
})(typeof window !== 'undefined' ? window : globalThis);
