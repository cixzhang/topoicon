/* GR5 — font-matched stroke.
 *
 * An icon beside text should look as heavy as the text at every weight and
 * size. The icon stroke (in px) is
 *
 *   strokePx = k × stem(weight) × textPx × f(iconPx)
 *
 * stem(weight) is the reference font's vertical stem width as a fraction of
 * the em (measure it with scripts/measure_stems.py), k is set once per system
 * (default 0.95: icons a little lighter than text), and f is a small size
 * curve that makes small icons relatively heavier (default 1.19 at <= 16px,
 * 1.0 at 22px, 0.875 at >= 30px). weightOffsetU() converts the stroke into
 * the renderer's weight offset from a master drawn with masterStrokeU.
 *
 * Dependency-free. Browser global TopoFontMatch, Node module.exports.
 */
(function (global) {
  'use strict';

  var DEFAULT_K = 0.95;
  var DEFAULT_CURVE = [[16, 1.19], [22, 1.0], [30, 0.875]];

  function curveAt(curve, px) {
    if (px <= curve[0][0]) return curve[0][1];
    for (var i = 1; i < curve.length; i++) {
      if (px <= curve[i][0]) {
        var a = curve[i - 1], b = curve[i];
        return a[1] + (b[1] - a[1]) * (px - a[0]) / (b[0] - a[0]);
      }
    }
    return curve[curve.length - 1][1];
  }

  function stemAt(stems, weight) {
    var ws = Object.keys(stems).map(Number).sort(function (a, b) { return a - b; });
    if (!ws.length) throw new TypeError('stems: give at least one weight');
    if (weight <= ws[0]) return stems[ws[0]];
    if (weight >= ws[ws.length - 1]) return stems[ws[ws.length - 1]];
    for (var i = 1; i < ws.length; i++) {
      if (weight <= ws[i]) {
        var a = ws[i - 1], b = ws[i];
        return stems[a] + (stems[b] - stems[a]) * (weight - a) / (b - a);
      }
    }
    return stems[ws[ws.length - 1]];
  }

  function strokePx(opts) {
    var k = opts.k === undefined ? DEFAULT_K : opts.k;
    var curve = opts.curve || DEFAULT_CURVE;
    var textPx = opts.textPx === undefined ? opts.iconPx / 1.25 : opts.textPx;
    return k * stemAt(opts.stems, opts.weight) * textPx * curveAt(curve, opts.iconPx);
  }

  // Offset (24u grid units, per side) from a master whose stroke is
  // masterStrokeU (default 2u) to the font-matched stroke at iconPx.
  function weightOffsetU(opts) {
    var master = opts.masterStrokeU === undefined ? 2 : opts.masterStrokeU;
    return (strokePx(opts) * 24 / opts.iconPx - master) / 2;
  }

  // How far a drawn master is from the font-matched stroke (reported by
  // GR5, never changed): positive when the master is heavier.
  function masterDeviationU(opts) {
    var matched = strokePx(opts) * 24 / opts.iconPx;
    return opts.masterStrokeU - matched;
  }

  var api = { strokePx: strokePx, weightOffsetU: weightOffsetU,
              masterDeviationU: masterDeviationU, curveAt: curveAt, stemAt: stemAt,
              DEFAULT_K: DEFAULT_K, DEFAULT_CURVE: DEFAULT_CURVE };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoFontMatch = api;
})(typeof window !== 'undefined' ? window : globalThis);
