/* TopoIcon modifiers — generated variants over any icon (GR12).
 *
 * A modifier adds a standard mark to a base icon and cuts a knockout gap
 * around it, so the mark reads as separate from the ink under it:
 *
 *   slash   a stroke-wide bar at 45 deg ("off"), knockout one stroke wide
 *           on each side of the bar
 *   badge   a dot of radius r at the top-right corner, knockout ring one
 *           stroke wide
 *   plus, minus, check, x
 *           an overlay glyph at the bottom-right corner, knockout one
 *           stroke wide around its strokes, grid-fitted at the target size
 *   level   a fill inside the icon's largest hole (inset by one stroke),
 *           clipped by the CSS custom property --icon-level (0..1)
 *
 *   const out = TopoModifiers.render({ renderer: TopoRenderer, icon,
 *     modifier: 'slash', weight: 0, size: 24 });
 *   out.svg     // <svg> string
 *   out.flags   // requests for a human decision (GR12 flags)
 *
 * Knockouts use an SVG <mask>, not a boolean on the outlines. This is
 * exact in rendering, and the base master stays unchanged (the mask
 * wraps it). Stroke = the icon's own stroke: critical.stroke_u when the
 * model has it, else 2u, plus the weight offset the renderer applied.
 *
 * Dependency-free. Browser global TopoModifiers, Node module.exports.
 */
(function (global) {
  'use strict';

  var GRID = 24;
  var DEFAULT_STROKE = 2;
  var MODIFIERS = ['slash', 'badge', 'plus', 'minus', 'check', 'x', 'level'];
  var SMALL_DETAIL_STROKES = 2; // a loop narrower than 2 strokes is detail
  var COVER_FRACTION = 0.5;     // a loop half inside a knockout is covered
  var idCounter = 0;

  function round2(v) {
    var r = Math.round(v * 100) / 100;
    return Object.is(r, -0) ? 0 : r;
  }

  function escAttr(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;')
      .replace(/</g, '&lt;');
  }

  // Parse the renderer's path data (compact relative or absolute) to loops.
  function loopsOfD(d) {
    var out = [];
    d.split(/[Zz]/).forEach(function (sub) {
      var s = sub.trim();
      if (!s) return;
      var num = function (t) {
        return (t.match(/-?(?:\d+\.?\d*|\.\d+)/g) || []).map(Number);
      };
      var pts = [];
      if (s.indexOf('l') >= 0) {
        var parts = s.slice(1).split('l');
        var m = num(parts[0]);
        pts.push([m[0], m[1]]);
        var r = num(parts[1]);
        for (var i = 0; i + 1 < r.length; i += 2) {
          var p = pts[pts.length - 1];
          pts.push([p[0] + r[i], p[1] + r[i + 1]]);
        }
      } else {
        var v = num(s);
        for (var j = 0; j + 1 < v.length; j += 2) pts.push([v[j], v[j + 1]]);
      }
      if (pts.length >= 3) out.push(pts);
    });
    return out;
  }

  function bbox(pts) {
    var b = [Infinity, Infinity, -Infinity, -Infinity];
    pts.forEach(function (p) {
      if (p[0] < b[0]) b[0] = p[0];
      if (p[1] < b[1]) b[1] = p[1];
      if (p[0] > b[2]) b[2] = p[0];
      if (p[1] > b[3]) b[3] = p[1];
    });
    return b;
  }

  function area(pts) {
    var a = 0;
    for (var i = 0; i < pts.length; i++) {
      var p = pts[i], q = pts[(i + 1) % pts.length];
      a += p[0] * q[1] - q[0] * p[1];
    }
    return Math.abs(a) / 2;
  }

  function distToSegment(p, a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1];
    var len2 = dx * dx + dy * dy;
    var t = len2 ? ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2 : 0;
    t = Math.max(0, Math.min(1, t));
    var x = a[0] + t * dx - p[0], y = a[1] + t * dy - p[1];
    return Math.sqrt(x * x + y * y);
  }

  // Distance from p to a polyline (list of segments).
  function distToStrokes(p, strokes) {
    var best = Infinity;
    strokes.forEach(function (line) {
      for (var i = 0; i + 1 < line.length; i++) {
        best = Math.min(best, distToSegment(p, line[i], line[i + 1]));
      }
    });
    return best;
  }

  // Grid fit (GR9 style) for a stroke centred on coordinate c (u): the
  // stroke edges land on whole device pixels at `size` px.
  function fitStrokeWidth(w, size) {
    var px = size / GRID;
    return Math.max(1, Math.round(w * px)) / px;
  }
  function fitCentre(c, wFit, size) {
    var px = size / GRID;
    var wpx = Math.round(wFit * px);
    var cpx = c * px;
    var snapped = (wpx % 2 === 1) ? Math.floor(cpx) + 0.5 : Math.round(cpx);
    return snapped / px;
  }

  // Overlay glyphs as polylines in a unit box centred on (0, 0), arm 1.
  var GLYPHS = {
    plus: [[[-1, 0], [1, 0]], [[0, -1], [0, 1]]],
    minus: [[[-1, 0], [1, 0]]],
    x: [[[-0.8, -0.8], [0.8, 0.8]], [[0.8, -0.8], [-0.8, 0.8]]],
    check: [[[-1, 0.05], [-0.3, 0.75], [1, -0.6]]]
  };

  function strokeOf(base, critical) {
    var s = (critical && typeof critical.stroke_u === 'number')
      ? critical.stroke_u : DEFAULT_STROKE;
    var delta = (typeof base.delta === 'number') ? base.delta : 0;
    return s + 2 * delta;
  }

  function lineSVG(strokes, width, attrs) {
    return strokes.map(function (line) {
      var d = line.map(function (p, i) {
        return (i ? 'L' : 'M') + round2(p[0]) + ' ' + round2(p[1]);
      }).join('');
      return '<path d="' + d + '" fill="none" stroke-width="' + round2(width)
        + '" ' + attrs + '/>';
    }).join('');
  }

  // Geometry of one modifier, in 24u coordinates.
  function geometry(modifier, stroke, size, opts) {
    var cap = (opts.roundness === undefined || opts.roundness >= 0.5)
      ? 'round' : 'square';
    if (modifier === 'slash') {
      // Lucide's "off" bar runs (2, 2) to (22, 22). A heavy stroke moves
      // the ends inward so the cap stays inside the frame (GR6).
      var capReach = (cap === 'round') ? stroke / 2 : stroke * Math.SQRT2 / 2;
      var e = Math.max(2, capReach);
      var a = [e, e], b = [GRID - e, GRID - e];
      return { kind: 'strokes', strokes: [[a, b]], width: stroke,
               knockoutWidth: stroke * 3, cap: cap };
    }
    if (modifier === 'badge') {
      var r = opts.badgeRadius || 3;
      var cx = GRID - 2 - r, cy = 2 + r;
      return { kind: 'dot', cx: cx, cy: cy, r: r, knockoutR: r + stroke };
    }
    if (GLYPHS[modifier]) {
      var w = fitStrokeWidth(stroke, size);
      var arm = opts.overlayArm || 3;
      var centre = GRID - 2 - w / 2 - arm;
      var gx = fitCentre(centre, w, size), gy = fitCentre(centre, w, size);
      var px = size / GRID;
      var armFit = Math.max(1, Math.round(arm * px)) / px;
      var strokes = GLYPHS[modifier].map(function (line) {
        return line.map(function (p) {
          return [gx + p[0] * armFit, gy + p[1] * armFit];
        });
      });
      return { kind: 'strokes', strokes: strokes, width: w,
               knockoutWidth: w * 3, cap: cap, centre: [gx, gy],
               arm: armFit };
    }
    return null;
  }

  // Visible bounds of a modifier mark (caps and dot included).
  function markBounds(g) {
    if (g.kind === 'dot') {
      return [g.cx - g.r, g.cy - g.r, g.cx + g.r, g.cy + g.r];
    }
    var all = [];
    g.strokes.forEach(function (l) { all = all.concat(l); });
    var b = bbox(all), h = g.width / 2;
    if (g.cap === 'square') h = h * Math.SQRT2;
    return [b[0] - h, b[1] - h, b[2] + h, b[3] + h];
  }

  function flagsFor(modifier, g, loops, stroke) {
    var flags = [];
    loops.forEach(function (loop, i) {
      var inside;
      if (g.kind === 'dot') {
        inside = function (p) {
          return Math.hypot(p[0] - g.cx, p[1] - g.cy) <= g.knockoutR;
        };
      } else {
        inside = function (p) {
          return distToStrokes(p, g.strokes) <= g.knockoutWidth / 2;
        };
      }
      var hits = loop.filter(inside).length;
      if (!hits) return;
      var b = bbox(loop);
      var small = Math.min(b[2] - b[0], b[3] - b[1])
        < SMALL_DETAIL_STROKES * stroke;
      if (modifier === 'slash' && small) {
        flags.push({ code: 'slash-crosses-small-detail', loop: i });
      } else if (g.kind !== 'strokes' || modifier !== 'slash') {
        if (hits / loop.length >= COVER_FRACTION) {
          flags.push({ code: modifier === 'badge' ? 'badge-covers-feature'
            : 'overlay-covers-feature', loop: i });
        }
      }
    });
    return flags;
  }

  function splitSVG(svg) {
    var open = svg.match(/^<svg[^>]*>/)[0];
    var inner = svg.slice(open.length, svg.lastIndexOf('</svg>'));
    return { open: open, inner: inner };
  }

  function render(opts) {
    var renderer = opts.renderer;
    var modifier = opts.modifier;
    if (MODIFIERS.indexOf(modifier) < 0) {
      throw new TypeError('unknown modifier "' + modifier + '"; one of '
        + MODIFIERS.join(', '));
    }
    var size = opts.size || GRID;
    var colors = opts.colors || {};
    var ink = colors.ink || 'currentColor';
    var base = renderer.SVGIcon({ variant: opts.variant || 'outline',
      icon: opts.icon, weight: opts.weight || 0, size: size,
      colors: colors, title: opts.title });
    var variants = opts.icon.variants || opts.icon;
    var master = variants[base.variant] || variants.outline;
    var stroke = strokeOf(base, master && master.critical);
    var parts = splitSVG(base.svg);
    var baseInner = parts.inner;
    var title = '';
    var tm = baseInner.match(/^<title>[\s\S]*?<\/title>/);
    if (tm) { title = tm[0]; baseInner = baseInner.slice(title.length); }
    var dAll = (baseInner.match(/ d="([^"]+)"/g) || []).map(function (s) {
      return s.slice(4, -1);
    }).join('');
    var loops = loopsOfD(dAll);
    var id = (opts.idPrefix || 'topo-mod') + '-' + (++idCounter);
    var out = { modifier: modifier, stroke: stroke, size: size, flags: [],
                base: base, geometry: null };

    if (modifier === 'level') {
      // The cavity is the master's largest hole (exact structure, before
      // the weight offset). The fill keeps a one-stroke gap to the ink.
      var cavity = null;
      (master.surfaces || []).forEach(function (sf) {
        (sf.holes || []).forEach(function (h) {
          if (!cavity || area(h) > area(cavity)) cavity = h;
        });
      });
      if (!cavity) {
        throw new Error('level needs an icon with a hole (a cavity to fill)');
      }
      var cb = bbox(cavity);
      // The weighted cavity is the master's hole moved inward by the
      // weight offset. The gap to the ink is one stroke, clamped (and
      // flagged) when the fill would be thinner than one stroke.
      var delta = (typeof base.delta === 'number') ? base.delta : 0;
      var room = Math.min(cb[2] - cb[0], cb[3] - cb[1]) - 2 * delta;
      var gap = Math.min(stroke, Math.max(0, (room - stroke) / 2));
      if (gap < stroke) out.flags.push({ code: 'level-gap-clamped', gap: round2(gap) });
      var inset = delta + gap;
      var fill = [cb[0] + inset, cb[1] + inset, cb[2] - inset, cb[3] - inset];
      if (fill[2] - fill[0] <= 0 || fill[3] - fill[1] <= 0) {
        throw new Error('level cavity has no room for a fill at this weight');
      }
      if (area(cavity) / ((cb[2] - cb[0]) * (cb[3] - cb[1])) < 0.8) {
        out.flags.push({ code: 'level-cavity-not-rectangular' });
      }
      var lv = (typeof opts.level === 'number') ? opts.level : 1;
      lv = Math.max(0, Math.min(1, lv));
      var rx = Math.min(stroke / 2, (fill[3] - fill[1]) / 2);
      out.geometry = { kind: 'level', rect: fill, rx: rx };
      // The clip reads --icon-level; the style attribute sets a default.
      var levelRect = '<rect x="' + round2(fill[0]) + '" y="' + round2(fill[1])
        + '" width="' + round2(fill[2] - fill[0]) + '" height="'
        + round2(fill[3] - fill[1]) + '" rx="' + round2(rx) + '" fill="'
        + escAttr(ink) + '" class="topo-level" style="clip-path: inset(0 '
        + 'calc((1 - clamp(0, var(--icon-level), 1)) * 100%) 0 0)"/>';
      // Optional track: the empty part of the level, unclipped.
      var track = colors.levelTrack ? '<rect x="' + round2(fill[0]) + '" y="'
        + round2(fill[1]) + '" width="' + round2(fill[2] - fill[0])
        + '" height="' + round2(fill[3] - fill[1]) + '" rx="' + round2(rx)
        + '" fill="' + escAttr(colors.levelTrack) + '"/>' : '';
      out.svg = parts.open.replace(/^<svg/, '<svg style="--icon-level: '
        + lv + '"') + title + baseInner + track + levelRect + '</svg>';
      return out;
    }

    var g = geometry(modifier, stroke, size, opts);
    out.geometry = g;
    out.bounds = markBounds(g);
    out.flags = flagsFor(modifier, g, loops, stroke);
    var knock, mark;
    if (g.kind === 'dot') {
      knock = '<circle cx="' + round2(g.cx) + '" cy="' + round2(g.cy)
        + '" r="' + round2(g.knockoutR) + '" fill="black"/>';
      mark = '<circle cx="' + round2(g.cx) + '" cy="' + round2(g.cy)
        + '" r="' + round2(g.r) + '" fill="' + escAttr(colors.badge || ink)
        + '"/>';
    } else {
      var lineAttrs = 'stroke-linecap="' + g.cap + '" stroke-linejoin="round"';
      knock = lineSVG(g.strokes, g.knockoutWidth, 'stroke="black" ' + lineAttrs);
      mark = lineSVG(g.strokes, g.width, 'stroke="' + escAttr(ink) + '" '
        + lineAttrs);
    }
    out.svg = parts.open + title + '<defs><mask id="' + id
      + '" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">'
      + '<rect width="24" height="24" fill="white"/>' + knock + '</mask></defs>'
      + '<g mask="url(#' + id + ')">' + baseInner + '</g>' + mark + '</svg>';
    return out;
  }

  var api = {
    render: render,
    MODIFIERS: MODIFIERS,
    // Internals exposed for tests (not part of the public API):
    _loopsOfD: loopsOfD,
    _geometry: geometry,
    _markBounds: markBounds,
    _fitStrokeWidth: fitStrokeWidth,
    _fitCentre: fitCentre
  };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoModifiers = api;

})(typeof window !== 'undefined' ? window : globalThis);
