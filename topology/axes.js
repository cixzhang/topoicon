/* GR15 — value axes at runtime.
 *
 *   TopoAxes.resolve(glyph, props, {dev}) -> {style, label, values, warnings}
 *
 * `glyph.axes` comes from the glyph file ({level: {min, max, default,
 * anchors?, snap?, label?}}). For every declared axis the value comes
 * from props (e.g. level: 0.6), clamped to [min, max], snapped to the
 * nearest anchor when snap is "anchors", and written as a CSS custom
 * property (--icon-level). Props that name an axis the glyph does not
 * declare are ignored, with a warning in development, so plain JS that
 * passes level to a bell keeps working. `label` fills the axis label
 * ("Battery {percent}") so the value reaches assistive technology, not
 * only pixels.
 *
 * Dependency-free. Browser global TopoAxes, Node module.exports.
 */
(function (global) {
  'use strict';

  var BASE_PROPS = { icon: 1, size: 1, variant: 1, title: 1, className: 1, style: 1,
                     weight: 1, roundness: 1, colors: 1, transform: 1 };

  function snap(value, anchors) {
    var best = anchors[0];
    for (var i = 1; i < anchors.length; i++) {
      if (Math.abs(anchors[i] - value) < Math.abs(best - value)) best = anchors[i];
    }
    return best;
  }

  function resolve(glyph, props, options) {
    var axes = (glyph && glyph.axes) || {};
    var dev = !options || options.dev !== false;
    var style = {}, values = {}, warnings = [], labels = [];
    Object.keys(props || {}).forEach(function (key) {
      if (BASE_PROPS[key] || axes[key]) return;
      if (typeof props[key] !== 'number') return;
      warnings.push((glyph && glyph.name || 'icon') + ' has no "' + key + '" axis; ignored');
    });
    Object.keys(axes).forEach(function (name) {
      var spec = axes[name];
      var v = props && typeof props[name] === 'number' ? props[name] : spec.default;
      v = Math.min(spec.max, Math.max(spec.min, v));
      if (spec.snap === 'anchors' && spec.anchors && spec.anchors.length) v = snap(v, spec.anchors);
      values[name] = v;
      style['--icon-' + name] = String(v);
      if (spec.label) {
        var pct = Math.round((v - spec.min) / (spec.max - spec.min) * 100);
        labels.push(spec.label.replace('{percent}', pct + '%').replace('{value}', String(v)));
      }
    });
    if (dev && warnings.length && typeof console !== 'undefined') {
      warnings.forEach(function (w) { console.warn('[topoicon] ' + w); });
    }
    return { style: style, values: values, warnings: warnings,
             label: labels.length ? labels.join(', ') : null };
  }

  var api = { resolve: resolve };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoAxes = api;
})(typeof window !== 'undefined' ? window : globalThis);
