/* TopoIcon CSS axis — build-time keyframes for an author-defined axis.
 *
 * Prototype for docs/css-rules-format.md. An axis is two authored masters
 * (keyframe 0 and keyframe 1) of one icon. At build time the animator
 * aligns them (point correspondence per loop), and this module writes the
 * two aligned frames as path data with the SAME command list. CSS can then
 * interpolate `d: path(...)` between them, so the page needs no JS:
 *
 *   const css = axisCSS({ axis: 'state', from: masterA, to: masterB,
 *                         selector: '.toggle' });
 *
 * Output: a CSS string. The custom property --icon-<axis> (a number in
 * [0, 1]) selects the point on the axis. The build step writes one path
 * per stop (default 0, .25, .5, .75, 1); a value between stops snaps to the
 * nearest stop, and a change of value is a CSS transition of `d`.
 *
 * Why stops and not a scrubbed animation: in Chrome 158 a paused
 * animation scrubbed by animation-delay shows static values, but it does
 * not move while --icon-<axis> transitions or animates (it jumps at the
 * end). A transition of `d` between style-query stops moves smoothly.
 *
 * Browser support: `d` as a CSS property works in Chrome and Firefox;
 * Safari does not apply it, so the <path> keeps a `d` attribute (stop 0)
 * as a fallback.
 *
 * Limits: same-signature pairs only (same surfaces and holes). A pair with
 * a different signature (a tear, or a hole that is born or dies) returns
 * an error, because linear point interpolation cannot show it; author a
 * discrete swap for that pair.
 *
 * Dependency-free. Node module.exports, browser global TopoCSSAxis.
 */
(function (global) {
  'use strict';

  var AXIS_NAME = /^[a-z][a-z0-9-]{0,31}$/;
  var MAX_POINTS = 4096; // perf cap per keyframe
  var MAX_STOPS = 9;     // perf cap: CSS size grows with each stop

  function resolveAnimator() {
    if (global.TopoAnimator) return global.TopoAnimator;
    if (typeof require === 'function') return require('./animator.js');
    throw new Error('TopoAnimator (topology/animator.js) is required');
  }

  function num(v) {
    var r = Math.round(v * 100) / 100;
    return (Object.is(r, -0) ? 0 : r).toString();
  }

  // Absolute M/L/Z path data. Every loop with n points gives the same
  // command list ("M" + (n-1) "L" + "Z"), so two aligned frames always
  // interpolate in CSS. The renderer's compact relative form does not
  // give this guarantee (it drops repeated command letters and zero moves).
  function loopsToAbsoluteD(master) {
    var parts = [];
    master.surfaces.forEach(function (s) {
      [s.outer].concat(s.holes || []).forEach(function (loop) {
        loop.forEach(function (p, i) {
          parts.push((i === 0 ? 'M' : 'L') + num(p[0]) + ' ' + num(p[1]));
        });
        parts.push('Z');
      });
    });
    return parts.join('');
  }

  function commandList(d) {
    return d.replace(/[^MLZ]/g, '');
  }

  // Aligned path data for each stop t in `stops` (ascending, in [0, 1]).
  // Every stop has the same command list, so CSS can interpolate between
  // any two of them.
  function alignedStops(from, to, stops) {
    var A = resolveAnimator();
    if (!A.sameSignature(from, to)) {
      throw new Error('axis keyframes must have the same signature '
        + JSON.stringify(A.signature(from)) + ' vs '
        + JSON.stringify(A.signature(to))
        + '; use a discrete swap for this pair');
    }
    var plan = A.prepareMorph(from, to);
    var ds = stops.map(function (t) {
      return loopsToAbsoluteD(A.frameAt(plan, t));
    });
    var list = commandList(ds[0]);
    var points = list.replace(/Z/g, '').length;
    if (points > MAX_POINTS) {
      throw new Error('axis keyframe has ' + points + ' points (cap '
        + MAX_POINTS + ')');
    }
    ds.forEach(function (d) {
      if (commandList(d) !== list) {
        throw new Error('aligned stops have different command lists');
      }
    });
    return { ds: ds, points: points };
  }

  function validStops(stops) {
    if (!Array.isArray(stops) || stops.length < 2 || stops.length > MAX_STOPS
        || stops[0] !== 0 || stops[stops.length - 1] !== 1) {
      return false;
    }
    for (var i = 1; i < stops.length; i++) {
      if (!(stops[i] > stops[i - 1])) return false;
    }
    return true;
  }

  // CSS for one axis. The SVG (or any ancestor) sets --icon-<axis>; each
  // <path> inside `selector` queries it with @container style() and gets
  // the path data of the nearest stop. A change of value starts a CSS
  // transition of `d`, so the shape moves between stops.
  function axisCSS(opts) {
    if (!AXIS_NAME.test(opts.axis || '')) {
      throw new TypeError('axis must match ' + AXIS_NAME);
    }
    var stops = opts.stops || [0, 0.25, 0.5, 0.75, 1];
    if (!validStops(stops)) {
      throw new TypeError('stops must ascend from 0 to 1, at most '
        + MAX_STOPS + ' values');
    }
    var k = alignedStops(opts.from, opts.to, stops);
    var prop = '--icon-' + opts.axis;
    var sel = opts.selector;
    var css = [
      '@property ' + prop + ' {',
      '  syntax: "<number>"; inherits: true; initial-value: 0;',
      '}',
      sel + ' path {',
      '  d: path("' + k.ds[0] + '");',
      '  transition: d var(--icon-duration, 240ms) ease-in-out;',
      '}'
    ];
    // Nearest-stop ranges (later rules win), then exact matches for
    // browsers that support only exact style queries.
    for (var i = 1; i < stops.length; i++) {
      var lower = num((stops[i - 1] + stops[i]) / 2);
      css.push('@container style(' + prop + ' >= ' + lower + ') {',
        '  ' + sel + ' path { d: path("' + k.ds[i] + '"); }', '}');
    }
    for (var j = 1; j < stops.length; j++) {
      css.push('@container style(' + prop + ': ' + num(stops[j]) + ') {',
        '  ' + sel + ' path { d: path("' + k.ds[j] + '"); }', '}');
    }
    css.push('@media (prefers-reduced-motion: reduce) {',
      '  ' + sel + ' path { transition: none; }', '}');
    return { css: css.join('\n'), ds: k.ds, stops: stops,
             points: k.points, property: prop };
  }

  var api = {
    axisCSS: axisCSS,
    alignedStops: alignedStops,
    loopsToAbsoluteD: loopsToAbsoluteD,
    MAX_POINTS: MAX_POINTS,
    MAX_STOPS: MAX_STOPS
  };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.TopoCSSAxis = api;

})(typeof window !== 'undefined' ? window : globalThis);
