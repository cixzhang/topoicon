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
  var DEFAULT_MARGIN = 1;      // u; marks keep the base icon's own padding
  var FLIP_RATIO = 1.5;        // slash flips when its cut removes 1.5x more ink
  var MIN_FRAGMENT_PX2 = 0.25; // leftover pieces under 0.25 px² are specks
  var MAX_SLIVER_RECTS = 256;  // perf cap for sliver removal
  var idCounter = 0;

  function resolveRaster() {
    if (global.TopoModifierRaster) return global.TopoModifierRaster;
    if (typeof require === 'function') return require('./modifier-raster.js');
    throw new Error('TopoModifierRaster (topology/modifier-raster.js) is required');
  }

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

  // The base stroke (unweighted) sets the knockout gap; the mark stroke
  // (weighted) matches the icon's visible weight.
  function baseStrokeOf(critical) {
    return (critical && typeof critical.stroke_u === 'number')
      ? critical.stroke_u : DEFAULT_STROKE;
  }
  function markStrokeOf(base, critical) {
    var delta = (typeof base.delta === 'number') ? base.delta : 0;
    return baseStrokeOf(critical) + 2 * delta;
  }

  // Pixel clamp: a gap is at least `g` and a whole number of pixels.
  function fitGap(g, size) {
    var px = size / GRID;
    return Math.max(1, Math.ceil(g * px - 1e-9)) / px;
  }
  function snapUp(v, size) { var px = size / GRID; return Math.ceil(v * px - 1e-9) / px; }
  function snapDown(v, size) { var px = size / GRID; return Math.floor(v * px + 1e-9) / px; }

  function lineSVG(strokes, width, attrs) {
    return strokes.map(function (line) {
      var d = line.map(function (p, i) {
        return (i ? 'L' : 'M') + round2(p[0]) + ' ' + round2(p[1]);
      }).join('');
      return '<path d="' + d + '" fill="none" stroke-width="' + round2(width)
        + '" ' + attrs + '/>';
    }).join('');
  }

  // Geometry of one modifier, in 24u coordinates, pixel-clamped at `size`
  // and edge-guarded: the visible mark stays inside [MARGIN, 24 - MARGIN].
  function geometry(modifier, markStroke, baseStroke, size, opts) {
    var cap = (opts.roundness === undefined || opts.roundness >= 0.5)
      ? 'round' : 'square';
    var px = size / GRID;
    var MARGIN = (typeof opts.margin === 'number') ? opts.margin : DEFAULT_MARGIN;
    var w = fitStrokeWidth(markStroke, size);
    var gap = fitGap(baseStroke, size);
    var flags = [];
    var g;
    if (modifier === 'slash') {
      // The bar runs corner to corner on the 45 deg diagonal. slashInset is
      // the cap centre's inset from the frame (Lucide 2u; a production
      // library uses 1.5u). A heavy stroke moves the ends inward so the cap
      // keeps the margin. Ends are on half pixels.
      var capReach = (cap === 'round') ? w / 2 : w * Math.SQRT2 / 2;
      var inset = (typeof opts.slashInset === 'number') ? opts.slashInset : 2;
      var e = Math.ceil(Math.max(inset, MARGIN + capReach) * px * 2 - 1e-9) / (px * 2);
      var tlbr = [[[e, e], [GRID - e, GRID - e]]];
      var trbl = [[[GRID - e, e], [e, GRID - e]]];
      g = { kind: 'strokes', strokes: opts._slashDir === 'tr-bl' ? trbl : tlbr,
            alt: opts._slashDir === 'tr-bl' ? tlbr : trbl,
            direction: opts._slashDir === 'tr-bl' ? 'tr-bl' : 'tl-br',
            width: w, gap: gap, knockoutWidth: w + 2 * gap, cap: cap };
    } else if (modifier === 'badge') {
      var rpx = Math.max(1, Math.round((opts.badgeRadius || 3) * px));
      var r = rpx / px;
      // Top-right corner, two units in from the frame, on whole pixels.
      var cx = (GRID - 2) - r, cy = 2 + r;
      g = { kind: 'dot', cx: cx, cy: cy, r: r, gap: gap, knockoutR: r + gap };
    } else if (GLYPHS[modifier]) {
      var armFit = Math.max(1, Math.round((opts.overlayArm || 3) * px)) / px;
      var make = function (arm) {
        var centre = GRID - 2 - w / 2 - arm;
        var c = fitCentre(centre, w, size);
        return { kind: 'strokes', width: w, gap: gap,
          knockoutWidth: w + 2 * gap, cap: cap, centre: [c, c], arm: arm,
          strokes: GLYPHS[modifier].map(function (line) {
            return line.map(function (p) { return [c + p[0] * arm, c + p[1] * arm]; });
          }) };
      };
      g = make(armFit);
      // Edge guard: shift inward by whole pixels, then shrink the arm.
      var over = markBounds(g)[2] - (GRID - MARGIN);
      if (over > 1e-9) {
        var shift = snapUp(over, size);
        g.centre = [g.centre[0] - shift, g.centre[1] - shift];
        g.strokes = g.strokes.map(function (l) {
          return l.map(function (p) { return [p[0] - shift, p[1] - shift]; });
        });
        flags.push({ code: 'mark-moved-inward', by: round2(shift) });
      }
      while (markBounds(g)[0] < MARGIN - 1e-9 && g.arm - 1 / px >= 1 / px) {
        g = make(g.arm - 1 / px);
        flags.push({ code: 'mark-shrunk', arm: round2(g.arm) });
      }
    } else {
      return null;
    }
    var b = markBounds(g);
    g.margin = MARGIN;
    if (b[0] < MARGIN - 1e-9 || b[1] < MARGIN - 1e-9
        || b[2] > GRID - MARGIN + 1e-9 || b[3] > GRID - MARGIN + 1e-9) {
      flags.push({ code: 'mark-does-not-fit' });
    }
    g.flags = flags;
    return g;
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

  function rectsSVG(rects) {
    return rects.map(function (r) {
      return '<rect x="' + round2(r[0]) + '" y="' + round2(r[1])
        + '" width="' + round2(r[2] - r[0]) + '" height="'
        + round2(r[3] - r[1]) + '" fill="black"/>';
    }).join('');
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
    var critical = master && master.critical;
    var baseStroke = baseStrokeOf(critical);
    var stroke = markStrokeOf(base, critical);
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
    if (modifier === 'slash' && base.variant !== 'outline' && !opts.directionLoops
        && variants.outline) {
      var ob = renderer.SVGIcon({ variant: 'outline', icon: opts.icon,
        weight: opts.weight || 0, size: size });
      opts = Object.assign({}, opts, { directionLoops: loopsOfD(
        (ob.svg.match(/ d="([^"]+)"/g) || []).map(function (q) {
          return q.slice(4, -1);
        }).join('')) });
    }
    var out = { modifier: modifier, stroke: stroke, baseStroke: baseStroke,
                size: size, flags: [], base: base, geometry: null,
                loops: loops, margin: opts.margin === undefined ? DEFAULT_MARGIN : opts.margin };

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
      // The weighted cavity is the master's hole moved inward by the
      // weight offset. The gap to the ink is the base stroke on whole
      // pixels; it shrinks by whole pixels (flagged) only when the fill
      // would be thinner than one mark stroke. Fill edges are on pixels.
      var delta = (typeof base.delta === 'number') ? base.delta : 0;
      var pxl = size / GRID;
      var wc = [cb[0] + delta, cb[1] + delta, cb[2] - delta, cb[3] - delta];
      var gap = fitGap(baseStroke, size);
      var minFill = fitStrokeWidth(stroke, size);
      var fill;
      for (;;) {
        fill = [snapUp(wc[0] + gap, size), snapUp(wc[1] + gap, size),
                snapDown(wc[2] - gap, size), snapDown(wc[3] - gap, size)];
        if (Math.min(fill[2] - fill[0], fill[3] - fill[1]) >= minFill - 1e-9
            || gap <= 1 / pxl + 1e-9) break;
        gap -= 1 / pxl;
      }
      if (gap < baseStroke - 1e-9) {
        out.flags.push({ code: 'level-gap-clamped', gap: round2(gap) });
      }
      if (fill[2] - fill[0] <= 0 || fill[3] - fill[1] <= 0) {
        throw new Error('level cavity has no room for a fill at this weight');
      }
      if (area(cavity) / ((cb[2] - cb[0]) * (cb[3] - cb[1])) < 0.8) {
        out.flags.push({ code: 'level-cavity-not-rectangular' });
      }
      var lv = (typeof opts.level === 'number') ? opts.level : 1;
      lv = Math.max(0, Math.min(1, lv));
      var rx = Math.min(stroke / 2, (fill[3] - fill[1]) / 2);
      out.geometry = { kind: 'level', rect: fill, rx: rx, gap: gap };
      out.bounds = fill.slice();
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

    return composeMark(modifier, opts, loops, stroke, baseStroke, size,
      parts.open, title, baseInner, colors, ink, id, out);
  }

  // Mark + knockout over base ink (any source: a topoicon render or a
  // drawn SVG with its loops).
  function composeMark(modifier, opts, loops, stroke, baseStroke, size,
      open, title, baseInner, colors, ink, id, out) {
    var raster = resolveRaster();
    var g = geometry(modifier, stroke, baseStroke, size, opts);
    // Direction: top-left to bottom-right, unless that cut removes
    // FLIP_RATIO times more ink than the other diagonal (the slash then
    // runs across the glyph's main diagonal feature, not along it). The
    // outline decides for every style, so outline and filled agree.
    if (modifier === 'slash' && (opts.slashDirection || 'auto') !== 'tl-br') {
      var other = Object.assign({}, g, { strokes: g.alt });
      var dl = opts.directionLoops || loops;
      var flip = opts.slashDirection === 'tr-bl'
        || raster.knockedInk(dl, g, size) > FLIP_RATIO * raster.knockedInk(dl, other, size);
      if (flip) {
        g = geometry(modifier, stroke, baseStroke, size,
          Object.assign({}, opts, { _slashDir: 'tr-bl' }));
        g.flags.push({ code: 'slash-flipped' });
      }
    }
    out.geometry = g;
    out.bounds = markBounds(g);
    out.flags = g.flags.concat(flagsFor(modifier, g, loops, stroke));
    // No slivers or specks: ink the knockout leaves that is thinner than
    // 0.5 px, or smaller than 0.25 px², is knocked out too (whole sample
    // cells, so the cut is exact at this size). Larger fragments stay: a
    // production library keeps them.
    var extra = [];
    var removed = 0;
    var px2 = (GRID / size) * (GRID / size);
    var minFragment = ((typeof opts.minFragmentPx2 === 'number')
      ? opts.minFragmentPx2 : MIN_FRAGMENT_PX2) * px2;
    // Cut-end treatment: cutRadius (u) rounds the convex corners the cut
    // leaves (0 = straight cut, the default).
    if (opts.cutRadius > 0) {
      var rc = raster.roundCutCells(loops, g, size, opts.cutRadius);
      extra = extra.concat(raster.cellsToRects(rc.cells, rc.pitch));
    }
    // Each cell grows by one sample on every side, so the partly covered
    // pixels at the piece's edge go too (no anti-aliased residue). A removal
    // can leave a new small piece, so repeat (at most 4 passes).
    for (var pass = 0; pass < 4; pass++) {
      g.extra = extra;
      var found = raster.slivers(loops, g, size, minFragment);
      if (!found.slivers.length) break;
      var grow = found.pitch;
      found.slivers.forEach(function (sl) {
        raster.cellsToRects(sl.cells, found.pitch).forEach(function (r) {
          extra.push([r[0] - grow, r[1] - grow, r[2] + grow, r[3] + grow]);
        });
      });
      removed += found.slivers.length;
    }
    if (extra.length > MAX_SLIVER_RECTS) {
      out.flags.push({ code: 'slivers-not-removed', rects: extra.length });
      extra = [];
    } else if (removed) {
      out.flags.push({ code: 'slivers-removed', count: removed });
    }
    g.extra = extra;
    var knock, mark;
    if (g.kind === 'dot') {
      knock = '<circle cx="' + round2(g.cx) + '" cy="' + round2(g.cy)
        + '" r="' + round2(g.knockoutR) + '" fill="black"/>' + rectsSVG(extra);
      mark = '<circle cx="' + round2(g.cx) + '" cy="' + round2(g.cy)
        + '" r="' + round2(g.r) + '" fill="' + escAttr(colors.badge || ink)
        + '"/>';
    } else {
      var lineAttrs = 'stroke-linecap="' + g.cap + '" stroke-linejoin="round"';
      knock = lineSVG(g.strokes, g.knockoutWidth, 'stroke="black" ' + lineAttrs)
        + rectsSVG(extra);
      mark = lineSVG(g.strokes, g.width, 'stroke="' + escAttr(ink) + '" '
        + lineAttrs);
    }
    out.svg = open + title + '<defs><mask id="' + id
      + '" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">'
      + '<rect width="24" height="24" fill="white"/>' + knock + '</mask></defs>'
      + '<g mask="url(#' + id + ')">' + baseInner + '</g>' + mark + '</svg>';
    return out;
  }

  // Apply a stroke modifier to a drawn SVG: `inner` is its ink markup,
  // `loops` its outlines as point loops (for flags and slivers).
  function composeOnSVG(o) {
    var size = o.size || GRID;
    var out = { modifier: o.modifier, stroke: o.markStroke || DEFAULT_STROKE,
      baseStroke: o.baseStroke || DEFAULT_STROKE, size: size, flags: [],
      geometry: null, loops: o.loops,
      margin: o.margin === undefined ? DEFAULT_MARGIN : o.margin };
    var colors = o.colors || {};
    var open = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="'
      + size + '" height="' + size + '" aria-hidden="true" focusable="false">';
    return composeMark(o.modifier, o, o.loops, out.stroke, out.baseStroke, size,
      open, '', o.inner, colors, colors.ink || 'currentColor',
      (o.idPrefix || 'topo-mod') + '-' + (++idCounter), out);
  }

  var api = {
    render: render,
    composeOnSVG: composeOnSVG,
    MODIFIERS: MODIFIERS,
    MARGIN: DEFAULT_MARGIN,
    // Internals exposed for tests (not part of the public API):
    _loopsOfD: loopsOfD,
    _geometry: geometry,
    _markBounds: markBounds,
    _fitStrokeWidth: fitStrokeWidth,
    _fitCentre: fitCentre,
    _fitGap: fitGap
  };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoModifiers = api;

})(typeof window !== 'undefined' ? window : globalThis);
