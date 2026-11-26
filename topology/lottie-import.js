/* GR11 Lottie import: compile a Lottie animation to native CSS @keyframes.
 *
 *   const out = TopoLottie.compile(json, {name, morph: 'frames' | 'runtime', rest: 0})
 *   out.svg      static SVG markup at the rest frame, with class hooks
 *   out.css      @keyframes + rules (transform, opacity, trim paths as
 *                stroke-dasharray/offset, colour roles as custom properties,
 *                reduced motion holds the rest frame)
 *   out.morphs   path morph tracks: precomputed frames (flipbook in CSS) or
 *                vertex keyframes for the small runtime (TopoLottie.play)
 *   out.report   {supported, unsupported: [{feature, where, handling}], tracks}
 *
 * No animation player: the browser animates the CSS; the Web Animations API
 * gives the imperative controls (TopoLottie.controls). Path morphs never use
 * CSS `d` animation (WebKit does not animate it): Lottie guarantees the same
 * vertex count across a shape's keyframes, so morphs are topology-driven,
 * either precomputed frames swapped by CSS steps or interpolated by the
 * runtime and cached.
 *
 * Supported: shape layers; groups; transforms (anchor, position, scale,
 * rotation, opacity); paths, ellipses, rectangles; fills and strokes; trim
 * paths; layer in/out points; one level of parenting; cubic-bezier and hold
 * keyframes. Rejected or flagged with a handling note: expressions (bake),
 * images, precomps, masks, mattes, time remap, repeaters, merge paths,
 * round corners, skew, 3D layers, text layers.
 *
 * Dependency-free. Browser global TopoLottie, Node module.exports.
 */
(function (global) {
  'use strict';

  // ------------------------------------------------------------ helpers
  function r3(v) { return Math.round(v * 1000) / 1000; }
  function isAnim(p) { return p && p.a === 1 && Array.isArray(p.k); }
  function first(v) { return Array.isArray(v) ? v[0] : v; }
  function valueAt0(p, dflt) {
    if (!p) return dflt;
    if (isAnim(p)) return p.k[0].s;
    return p.k === undefined ? dflt : p.k;
  }
  function arr(v) { return Array.isArray(v) ? v : [v]; }

  // cubic-bezier(x1, y1, x2, y2) at time x (Newton + bisection)
  function bezierY(x1, y1, x2, y2, x) {
    var cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    var cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    var t = x;
    for (var i = 0; i < 8; i++) {
      var xt = ((ax * t + bx) * t + cx) * t - x;
      var d = (3 * ax * t + 2 * bx) * t + cx;
      if (Math.abs(xt) < 1e-6) break;
      if (Math.abs(d) < 1e-6) break;
      t -= xt / d;
    }
    t = Math.max(0, Math.min(1, t));
    return ((ay * t + by) * t + cy) * t;
  }

  function easing(kf) {
    if (kf.h === 1) return 'step-end';
    var o = kf.o || { x: 0, y: 0 }, i = kf.i || { x: 1, y: 1 };
    return 'cubic-bezier(' + r3(first(o.x)) + ',' + r3(first(o.y)) + ',' + r3(first(i.x)) + ',' + r3(first(i.y)) + ')';
  }

  // Value of an animated property at frame t (numbers or arrays).
  function sample(p, t) {
    if (!isAnim(p)) return p.k;
    var k = p.k;
    if (t <= k[0].t) return k[0].s;
    for (var n = 0; n < k.length - 1; n++) {
      var a = k[n], b = k[n + 1];
      if (t === b.t && b.s !== undefined) return b.s;     // on a key: its own value (after a hold)
      if (t < b.t) {
        var end = a.e !== undefined ? a.e : b.s;
        if (a.h === 1 || end === undefined) return a.s;
        var x = (t - a.t) / Math.max(b.t - a.t, 1e-9);
        var o = a.o || { x: 0, y: 0 }, i = a.i || { x: 1, y: 1 };
        var y = bezierY(first(o.x), first(o.y), first(i.x), first(i.y), x);
        return lerp(a.s, end, y);
      }
    }
    var last = k[k.length - 1];
    return last.s !== undefined ? last.s : (k[k.length - 2].e || k[k.length - 2].s);
  }

  function lerp(a, b, y) {
    if (typeof a === 'number') return a + (b - a) * y;
    if (Array.isArray(a)) return a.map(function (v, i) { return lerp(v, b[i], y); });
    if (a && a.v) {     // a path {i, o, v, c}
      return { c: a.c, v: lerp(a.v, b.v, y), i: lerp(a.i, b.i, y), o: lerp(a.o, b.o, y) };
    }
    return a;
  }

  // ------------------------------------------------------------ geometry
  function pathD(sh) {
    var v = sh.v, i = sh.i, o = sh.o, n = v.length;
    if (!n) return '';
    var d = 'M' + r3(v[0][0]) + ' ' + r3(v[0][1]);
    var seg = function (a, b) {
      var c1 = [v[a][0] + o[a][0], v[a][1] + o[a][1]], c2 = [v[b][0] + i[b][0], v[b][1] + i[b][1]];
      if (!o[a][0] && !o[a][1] && !i[b][0] && !i[b][1]) return 'L' + r3(v[b][0]) + ' ' + r3(v[b][1]);
      return 'C' + r3(c1[0]) + ' ' + r3(c1[1]) + ' ' + r3(c2[0]) + ' ' + r3(c2[1]) + ' ' + r3(v[b][0]) + ' ' + r3(v[b][1]);
    };
    for (var k = 1; k < n; k++) d += seg(k - 1, k);
    if (sh.c) d += seg(n - 1, 0) + 'Z';
    return d;
  }

  function ellipseD(p, s) {
    var cx = p[0], cy = p[1], rx = s[0] / 2, ry = s[1] / 2;
    return 'M' + r3(cx - rx) + ' ' + r3(cy) + 'A' + r3(rx) + ' ' + r3(ry) + ' 0 1 0 ' + r3(cx + rx) + ' ' + r3(cy)
      + 'A' + r3(rx) + ' ' + r3(ry) + ' 0 1 0 ' + r3(cx - rx) + ' ' + r3(cy) + 'Z';
  }

  function rectD(p, s, rr) {
    var x = p[0] - s[0] / 2, y = p[1] - s[1] / 2, w = s[0], h = s[1], r = Math.min(rr || 0, w / 2, h / 2);
    if (!r) return 'M' + r3(x) + ' ' + r3(y) + 'H' + r3(x + w) + 'V' + r3(y + h) + 'H' + r3(x) + 'Z';
    return 'M' + r3(x + r) + ' ' + r3(y) + 'H' + r3(x + w - r) + 'A' + r3(r) + ' ' + r3(r) + ' 0 0 1 ' + r3(x + w) + ' ' + r3(y + r)
      + 'V' + r3(y + h - r) + 'A' + r3(r) + ' ' + r3(r) + ' 0 0 1 ' + r3(x + w - r) + ' ' + r3(y + h)
      + 'H' + r3(x + r) + 'A' + r3(r) + ' ' + r3(r) + ' 0 0 1 ' + r3(x) + ' ' + r3(y + h - r)
      + 'V' + r3(y + r) + 'A' + r3(r) + ' ' + r3(r) + ' 0 0 1 ' + r3(x + r) + ' ' + r3(y) + 'Z';
  }

  function transformCSS(tr, t) {
    var a = tr.a ? sample(tr.a, t) : [0, 0], p = tr.p ? sample(tr.p, t) : [0, 0];
    var s = tr.s ? sample(tr.s, t) : [100, 100], r = tr.r ? sample(tr.r, t) : 0;
    s = arr(s); a = arr(a); p = arr(p);
    // always the same function list, so keyframes interpolate each number
    // (a missing rotate() would make the browser interpolate matrices)
    return 'translate(' + r3(p[0]) + 'px,' + r3(p[1] || 0) + 'px) rotate(' + r3(first(r)) + 'deg) scale('
      + r3(s[0] / 100) + ',' + r3((s[1] === undefined ? s[0] : s[1]) / 100) + ') translate(' + r3(-a[0]) + 'px,' + r3(-(a[1] || 0)) + 'px)';
  }

  // ------------------------------------------------------------ compiler
  function compile(json, options) {
    var o = options || {};
    var name = (o.name || json.nm || 'anim').replace(/[^A-Za-z0-9_-]/g, '');
    var cls = 'tl-' + name;
    var fr = json.fr || 30, ip = json.ip || 0, op = json.op || ip + 1;
    var dur = (op - ip) / fr;
    var rest = o.rest === undefined ? ip : o.rest;
    var morphMode = o.morph || 'frames';
    var report = { name: name, frames: op - ip, fps: fr, duration_s: r3(dur), supported: [], unsupported: [], tracks: 0, morphTracks: 0 };
    var css = [], keyframes = [], morphs = [], colors = [], uid = 0;
    var flag = function (feature, where, handling) { report.unsupported.push({ feature: feature, where: where, handling: handling }); };
    var pct = function (t) { return r3(Math.max(0, Math.min(100, (t - ip) / (op - ip) * 100))) + '%'; };

    function hasExpr(obj) {
      if (!obj || typeof obj !== 'object') return false;
      if (typeof obj.x === 'string') return true;
      for (var k in obj) if (obj[k] && typeof obj[k] === 'object' && hasExpr(obj[k])) return true;
      return false;
    }

    function colorRole(c) {
      var key = c.slice(0, 3).map(function (v) { return Math.round(v * 255); }).join(',');
      var idx = colors.indexOf(key);
      if (idx < 0) { colors.push(key); idx = colors.length - 1; }
      return idx === 0 ? 'var(--icon-ink, currentColor)' : 'var(--icon-secondary, var(--icon-ink, currentColor))';
    }

    // keyframes for one CSS property from one or more Lottie properties
    function animate(id, props, valueAt, where) {
      var times = {};
      props.forEach(function (p) { if (isAnim(p)) p.k.forEach(function (kf) { times[kf.t] = kf; }); });
      var ts = Object.keys(times).map(Number).sort(function (a, b) { return a - b; });
      if (!ts.length) return null;
      // keys outside the composition's in/out range: clip to the range, with
      // the exact value at the boundary (the eased curve is kept inside)
      if (ts[ts.length - 1] > op) { ts = ts.filter(function (t) { return t < op; }).concat([op]); times[op] = times[op] || {}; }
      if (ts[0] < ip) { ts = [ip].concat(ts.filter(function (t) { return t > ip; })); times[ip] = times[ip] || {}; }
      report.tracks++;
      var kname = cls + '-' + (uid++);
      var body = ts.map(function (t) {
        var kf = times[t];
        return pct(t) + '{' + valueAt(t) + (kf.o || kf.h ? ';animation-timing-function:' + easing(kf) : '') + '}';
      });
      // hold the first and last values: without explicit 0% and 100% the
      // browser would interpolate toward the element's own (rest) value
      if (ts[0] > ip) body.unshift('0%{' + valueAt(ts[0]) + '}');
      if (ts[ts.length - 1] < op) body.push('100%{' + valueAt(ts[ts.length - 1]) + '}');
      if (props.filter(isAnim).length > 1) report.supported.push('merged ' + props.filter(isAnim).length + ' tracks at ' + where + ' (shared keyframe times; easing of the track that owns each key)');
      keyframes.push('@keyframes ' + kname + '{' + body.join('') + '}');
      return kname;
    }

    function animationRule(names) {
      var list = names.filter(Boolean);
      if (!list.length) return '';
      return 'animation:' + list.map(function (n) {
        return n + ' var(--icon-anim-duration,' + r3(dur) + 's) linear var(--icon-anim-iterations,1) both';
      }).join(',') + ';';
    }

    function shapeGroup(items, where, depth) {
      // a group: collect geometry, then paint with the group's fill/stroke
      var geo = [], paints = [], trim = null, tr = null, out = '';
      items.forEach(function (it, n) {
        var w = where + '/' + (it.nm || it.ty + n);
        if (hasExpr(it)) flag('expression', w, 'bake the expression to keyframes in After Effects (Bodymovin: "Convert expressions to keyframes")');
        switch (it.ty) {
          case 'sh': geo.push({ kind: 'sh', it: it, where: w }); break;
          case 'el': geo.push({ kind: 'el', it: it, where: w }); break;
          case 'rc': geo.push({ kind: 'rc', it: it, where: w }); break;
          case 'fl': case 'st': paints.push(it); break;
          case 'tm': trim = it; break;
          case 'tr': tr = it; break;
          case 'gr': geo.push({ kind: 'gr', it: it, where: w }); break;
          case 'mm': flag('merge paths', w, 'flatten in the source (merge paths have no CSS equivalent)'); break;
          case 'rp': flag('repeater', w, 'expand the copies in the source'); break;
          case 'rd': flag('round corners', w, 'bake the rounded path in the source'); break;
          case 'gf': case 'gs': flag('gradient', w, 'flattened to its first stop colour'); paints.push(it); break;
          default: flag('shape ' + it.ty, w, 'skipped');
        }
      });
      var gId = 'g' + (uid++);
      var gAnim = [];
      if (tr) {
        if (tr.sk && valueAt0(tr.sk, 0)) flag('skew', where, 'not compiled (CSS skew differs from After Effects skew axis)');
        var trProps = [tr.a, tr.p, tr.s, tr.r].filter(Boolean);
        var kn = animate(gId, trProps, function (t) { return 'transform:' + transformCSS(tr, t); }, where);
        gAnim.push(kn);
        if (tr.o) gAnim.push(animate(gId, [tr.o], function (t) { return 'opacity:' + r3(first(sample(tr.o, t)) / 100); }, where));
        css.push('.' + cls + ' .' + gId + '{transform-box:view-box;transform-origin:0 0;transform:' + transformCSS(tr, rest)
          + (tr.o ? ';opacity:' + r3(first(sample(tr.o, rest)) / 100) : '') + ';' + animationRule(gAnim) + '}');
      }
      out += '<g class="' + gId + '">';
      geo.forEach(function (gi) {
        if (gi.kind === 'gr') { out += shapeGroup(gi.it.it || [], gi.where, depth + 1); return; }
        var it = gi.it, d, pid = 'p' + (uid++), pAnim = [], attrs = '', styles = [];
        if (gi.kind === 'sh') {
          if (isAnim(it.ks)) {
            report.morphTracks++;
            d = pathD(arr(sample(it.ks, rest))[0]);
            morphs.push(morphTrack(it.ks, pid));
          } else d = pathD(arr(it.ks.k)[0] || it.ks.k);
        } else if (gi.kind === 'el') {
          if (isAnim(it.p) || isAnim(it.s)) flag('animated ellipse size', gi.where, 'compiled as its rest frame');
          d = ellipseD(valueAt0(it.p, [0, 0]), valueAt0(it.s, [0, 0]));
        } else {
          if (isAnim(it.p) || isAnim(it.s) || isAnim(it.r)) flag('animated rectangle', gi.where, 'compiled as its rest frame');
          d = rectD(valueAt0(it.p, [0, 0]), valueAt0(it.s, [0, 0]), valueAt0(it.r, 0));
        }
        paints.forEach(function (pt) {
          var c = valueAt0(pt.c, [0, 0, 0, 1]);
          if (pt.ty === 'gf' || pt.ty === 'gs') c = [0, 0, 0, 1];
          var role = colorRole(c);
          var op0 = valueAt0(pt.o, 100) / 100;
          // colours are CSS properties (presentation attributes cannot hold var())
          if (pt.ty === 'fl' || pt.ty === 'gf') styles = styles.filter(function (x) { return x !== 'fill:none'; }), styles.push('fill:' + role + (op0 !== 1 ? ';fill-opacity:' + r3(op0) : ''));
          else {
            var w0 = valueAt0(pt.w, 1);
            if (!styles.some(function (x) { return /^fill:/.test(x); })) styles.push('fill:none');
            styles.push('stroke:' + role + ';stroke-width:calc(' + r3(w0) + 'px * var(--icon-stroke-scale, 1))'
              + ';stroke-linecap:' + (['butt', 'butt', 'round', 'square'][pt.lc || 2]) + ';stroke-linejoin:' + (['miter', 'miter', 'round', 'bevel'][pt.lj || 2]));
            if (isAnim(pt.w)) flag('animated stroke width', gi.where, 'compiled as its rest width (weight follows the theme instead)');
          }
          if (isAnim(pt.c)) flag('animated colour', gi.where, 'colour roles are theme tokens; the rest colour role is used');
          if (isAnim(pt.o)) {
            var prop = pt.ty === 'fl' ? 'fill-opacity' : 'stroke-opacity';
            pAnim.push(animate(pid, [pt.o], function (t) { return prop + ':' + r3(first(sample(pt.o, t)) / 100); }, gi.where));
          }
        });
        if (!paints.length) styles.push('fill:var(--icon-ink, currentColor)');
        if (styles.length) attrs += ' style="' + styles.join(';') + '"';
        if (trim) {
          var trimCap = paints.filter(function (pt) { return pt.ty === 'st'; }).map(function (pt) { return ['butt', 'butt', 'round', 'square'][pt.lc || 2]; })[0] || 'round';
          // trim paths: pathLength 100, dash = visible part, offset = start
          attrs += ' pathLength="100"';
          var vis = function (t) {
            var s = first(sample(trim.s, t)), e = first(sample(trim.e, t)), off = trim.o ? first(sample(trim.o, t)) / 360 * 100 : 0;
            var a0 = Math.min(s, e), len = Math.abs(e - s);
            // a zero-length dash would still draw its round caps as a dot:
            // butt caps at such a key (stroke-linecap switches discretely)
            return 'stroke-dasharray:' + r3(len) + ' ' + r3(100.01 - len) + ';stroke-dashoffset:' + r3(-(a0 + off))
              + (len < 0.05 ? ';stroke-linecap:butt' : ';stroke-linecap:' + trimCap);
          };
          pAnim.push(animate(pid, [trim.s, trim.e, trim.o].filter(Boolean), vis, gi.where));
          css.push('.' + cls + ' .' + pid + '{' + vis(rest) + '}');
          report.supported.push('trim paths at ' + gi.where);
        }
        if (pAnim.filter(Boolean).length) css.push('.' + cls + ' .' + pid + '{' + animationRule(pAnim) + '}');
        out += '<path class="' + pid + '" d="' + d + '"' + attrs + '/>';
      });
      return out + '</g>';
    }

    // Path morph: precomputed frames (CSS flipbook) or runtime vertex keys.
    function morphTrack(ks, pid) {
      var t0 = ks.k[0].t, t1 = ks.k[ks.k.length - 1].t;
      var track = { pid: pid, mode: morphMode, t0: t0, t1: t1 };
      if (morphMode === 'runtime') {
        track.keys = ks.k.map(function (kf) { return { t: kf.t, s: kf.s ? arr(kf.s)[0] : null, o: kf.o, i: kf.i, h: kf.h }; });
      } else {
        track.frames = [];
        for (var t = t0; t <= t1 + 1e-9; t += 1) track.frames.push(pathD(arr(sample(ks, t))[0]));
      }
      return track;
    }

    var layers = (json.layers || []).slice().reverse();     // Lottie lists the top layer first
    var byInd = {};
    (json.layers || []).forEach(function (L) { if (L.ind !== undefined) byInd[L.ind] = L; });
    if ((json.assets || []).some(function (a) { return a.p && /^data:image|\.png|\.jpg/.test(a.p); })) flag('image assets', 'assets', 'rejected: an icon animation must be vector');
    var body = '';
    layers.forEach(function (L, n) {
      var where = 'layer ' + (L.nm || L.ind || n);
      if (L.ty === 2) { flag('image layer', where, 'rejected'); return; }
      if (L.ty === 0) { flag('precomp', where, 'rejected beyond depth 0: flatten the precomp in the source'); return; }
      if (L.ty === 5) { flag('text layer', where, 'rejected: convert text to shapes'); return; }
      if (L.ty === 3) return;                                      // null: used through parenting
      if (L.ddd) flag('3D layer', where, 'flattened to 2D');
      if (L.hasMask || (L.masksProperties || []).length) flag('mask', where, 'rejected: bake the mask into the shapes');
      if (L.tt) flag('track matte', where, 'rejected: bake the matte into the shapes');
      if (L.tm) flag('time remap', where, 'rejected: bake the remap into keyframes');
      if (hasExpr(L.ks)) flag('expression', where, 'bake the expression to keyframes in After Effects');
      var lid = 'l' + (uid++), lAnim = [];
      var ks = L.ks || {};
      lAnim.push(animate(lid, [ks.a, ks.p, ks.s, ks.r].filter(Boolean), function (t) { return 'transform:' + transformCSS(ks, t); }, where));
      if (ks.o) lAnim.push(animate(lid, [ks.o], function (t) { return 'opacity:' + r3(first(sample(ks.o, t)) / 100); }, where));
      // in/out points: visible only between ip and op
      if ((L.ip || 0) > ip || (L.op || op) < op) {
        report.tracks++;
        var vn = cls + '-' + (uid++);
        keyframes.push('@keyframes ' + vn + '{0%{visibility:hidden}' + pct(L.ip || 0) + '{visibility:visible}' + pct(L.op || op) + '{visibility:hidden}}');
        lAnim.push(vn);
      }
      css.push('.' + cls + ' .' + lid + '{transform-box:view-box;transform-origin:0 0;transform:' + transformCSS(ks, rest)
        + (ks.o ? ';opacity:' + r3(first(sample(ks.o, rest)) / 100) : '') + ';' + animationRule(lAnim) + '}');
      var inner = '<g class="' + lid + '">' + shapeGroup(L.shapes || [], where, 0) + '</g>';
      if (L.parent !== undefined && byInd[L.parent]) {
        var P = byInd[L.parent], pidL = 'l' + (uid++), pks = P.ks || {};
        if (P.parent !== undefined) flag('nested parenting', where, 'only one parent level is compiled');
        var pAn = animate(pidL, [pks.a, pks.p, pks.s, pks.r].filter(Boolean), function (t) { return 'transform:' + transformCSS(pks, t); }, where + ' parent');
        css.push('.' + cls + ' .' + pidL + '{transform-box:view-box;transform-origin:0 0;transform:' + transformCSS(pks, rest) + ';' + animationRule([pAn]) + '}');
        inner = '<g class="' + pidL + '">' + inner + '</g>';
      }
      body += inner;
    });

    // Morph flipbooks: every precomputed frame is a path; CSS shows one at a time.
    morphs.forEach(function (m) {
      if (m.mode !== 'frames') return;
      var n = m.frames.length;
      var fb = m.pid + 'f';
      var kname = cls + '-' + (uid++);
      // one keyframes rule steps a CSS custom property through the frame index
      keyframes.push('@keyframes ' + kname + '{0%{--f:0}' + pct(m.t0) + '{--f:0}' + pct(m.t1) + '{--f:' + (n - 1) + '}100%{--f:' + (n - 1) + '}}');
      css.push('@property --f{syntax:"<integer>";inherits:true;initial-value:0}');
      css.push('.' + cls + ' .' + fb + '{' + animationRule([kname]) + '}');
      var frames = m.frames.map(function (d, k) {
        return '<path d="' + d + '" style="opacity:clamp(0, 1 - max(var(--f) - ' + k + ', ' + k + ' - var(--f)), 1)"/>';
      }).join('');
      // the original path stays for reduced motion and as the rest frame
      body = body.replace(new RegExp('(<path class="' + m.pid + '"[^>]*?)(/>)'), function (all, head) {
        var paint = head.replace(/^<path class="[^"]*" d="[^"]*"/, '');
        return '<g class="' + fb + ' tl-morph"' + paint.replace(/ pathLength="100"/, '') + '>' + frames + '</g>'
          + '<g style="display:var(--tl-rest, none)">' + head + '/></g>';
      });
    });

    css.push('@media (prefers-reduced-motion: reduce){.' + cls + ' *{animation:none!important}.' + cls + '{--tl-rest:inline}.' + cls + ' .tl-morph{display:none}}');
    var W = json.w || 24, H = json.h || 24;
    // a11y: one labelled element (role img + title), or decorative (hidden)
    var size = o.size || 24;
    var a11y = o.title ? ' role="img" aria-label="' + String(o.title).replace(/"/g, '&quot;') + '"><title>' + String(o.title).replace(/</g, '&lt;') + '</title'
      : ' aria-hidden="true" focusable="false"';
    var svg = '<svg xmlns="http://www.w3.org/2000/svg" class="' + cls + '" viewBox="0 0 ' + W + ' ' + H + '" width="' + size + '" height="' + size + '"' + a11y + '>' + body + '</svg>';
    var style = keyframes.concat(css.filter(function (x, i, a) { return a.indexOf(x) === i; })).join('\n');
    if (morphs.some(function (m) { return m.mode === 'runtime'; })) report.supported.push('runtime morph tracks: call TopoLottie.play(svg, out.morphs)');
    return { svg: svg, css: style, morphs: morphs, report: report, duration: dur };
  }

  // ------------------------------------------------------------ runtime
  // Imperative controls through the Web Animations API (no player).
  function controls(el) {
    var anims = function () { return el.getAnimations ? el.getAnimations({ subtree: true }) : []; };
    return {
      play: function () { anims().forEach(function (a) { a.play(); }); },
      pause: function () { anims().forEach(function (a) { a.pause(); }); },
      seek: function (ms) { anims().forEach(function (a) { a.currentTime = ms; }); },
      speed: function (r) { anims().forEach(function (a) { a.playbackRate = r; }); },
      // interruptible: reverse from wherever it is now (a toggle pressed mid-animation)
      reverse: function () { anims().forEach(function (a) { a.reverse(); }); },
      // a segment: play from one frame to another (ms)
      segment: function (fromMs, toMs) {
        anims().forEach(function (a) {
          a.currentTime = fromMs;
          a.playbackRate = toMs >= fromMs ? Math.abs(a.playbackRate || 1) : -Math.abs(a.playbackRate || 1);
          a.play();
        });
        var stop = function () { anims().forEach(function (a) { a.pause(); a.currentTime = toMs; }); };
        setTimeout(stop, Math.abs(toMs - fromMs));
      },
      finished: function () { return Promise.all(anims().map(function (a) { return a.finished; })); }
    };
  }

  // Viewport pause: CSS animations of off-screen icons are paused, so a long
  // feed of animated icons does not keep the main thread or compositor busy.
  function pauseOffscreen(el) {
    if (typeof IntersectionObserver !== 'function') return { disconnect: function () {} };
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        var state = e.isIntersecting ? '' : 'paused';
        Array.prototype.forEach.call(e.target.querySelectorAll('*'), function (n) { n.style.animationPlayState = state; });
      });
    });
    io.observe(el);
    return io;
  }

  // Small runtime for morph tracks compiled with morph: 'runtime'. The path
  // for each frame is computed once and cached.
  function morphPathAt(track, t, cache) {
    var f = Math.round(t);
    if (cache && cache[f]) return cache[f];
    var ks = { a: 1, k: track.keys };
    var d = pathD(arr(sample(ks, Math.max(track.t0, Math.min(track.t1, f))))[0]);
    if (cache) cache[f] = d;
    return d;
  }

  function play(svgEl, morphs, fps, durationS) {
    var caches = morphs.map(function () { return {}; });
    var start = null, stopped = false;
    var reduce = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) return { stop: function () {} };
    function tick(now) {
      if (stopped) return;
      if (start === null) start = now;
      var t = ((now - start) / 1000) % durationS * fps;
      morphs.forEach(function (m, i) {
        if (m.mode !== 'runtime') return;
        var p = svgEl.querySelector('.' + m.pid);
        if (p) p.setAttribute('d', morphPathAt(m, t, caches[i]));
      });
      requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
    return { stop: function () { stopped = true; } };
  }

  var api = { compile: compile, controls: controls, play: play, pauseOffscreen: pauseOffscreen, _sample: sample, _pathD: pathD, _morphPathAt: morphPathAt };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoLottie = api;
})(typeof window !== 'undefined' ? window : globalThis);
