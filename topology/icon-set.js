/* Icon sets own the axes (glyph model, "Axes are typed functions").
 *
 *   const set = TopoIconSet.define({name, axes: {weight: {...}, roundness: {...}}});
 *   TopoIconSet.render(set, glyph, {weight: 700, roundness: 0.5, level: 0.6}, {renderer})
 *     -> {svg, plan: [{axis, value, transforms, deltas}], warnings, style}
 *   TopoIconSet.withAxis(set, 'weight', otherWeightAxis)   // a theme swaps behaviour
 *
 * An axis is a typed function: apply(value, glyph, ctx) -> {transforms, deltas}.
 *   transforms  named steps the runner applies: offset {delta, filledRule,
 *               protectDots}, round {roundness}, scale {k}, pixel {grid}
 *   deltas      drawn masters the glyph keeps at given values, by variant key
 *               ("outline@700"); a delta replaces the generated geometry
 * The SET declares each axis (type, values or range, default, function). A
 * glyph stays light (topology + roles) and may add its own axes (battery
 * level, GR15) or its own deltas at given values (glyph.deltas).
 * Unknown props are ignored with a warning (GR15 behaviour).
 *
 * Dependency-free. Browser global TopoIconSet, Node module.exports.
 */
(function (global) {
  'use strict';

  var BASE = { icon: 1, size: 1, variant: 1, title: 1, style: 1, className: 1, colors: 1 };

  function define(spec) {
    if (!spec || typeof spec.name !== 'string') throw new TypeError('an icon set needs a name');
    var axes = {};
    Object.keys(spec.axes || {}).forEach(function (k) {
      var a = spec.axes[k];
      if (typeof a.apply !== 'function') throw new TypeError('axis ' + k + ' needs apply(value, glyph, ctx)');
      axes[k] = a;
    });
    return Object.freeze({ name: spec.name, axes: Object.freeze(axes) });
  }

  function withAxis(set, name, axis, newName) {
    var axes = {};
    Object.keys(set.axes).forEach(function (k) { axes[k] = set.axes[k]; });
    axes[name] = axis;
    return define({ name: newName || set.name + '+' + name, axes: axes });
  }

  // Clamp or snap a value to the axis declaration; returns [value, warning].
  function normalize(name, axis, value) {
    if (value === undefined) return [axis.default, null];
    if (axis.values) {
      if (axis.values.indexOf(value) !== -1) return [value, null];
      var best = axis.values[0];
      axis.values.forEach(function (v) { if (Math.abs(v - value) < Math.abs(best - value)) best = v; });
      return [best, name + ' ' + value + ' is not one of ' + axis.values.join(', ') + '; using ' + best];
    }
    if (typeof axis.min === 'number' && value < axis.min) return [axis.min, name + ' clamped to ' + axis.min];
    if (typeof axis.max === 'number' && value > axis.max) return [axis.max, name + ' clamped to ' + axis.max];
    return [value, null];
  }

  function render(set, glyph, props, options) {
    var R = (options && options.renderer) || global.TopoRenderer;
    var P = (options && options.pixel) || global.TopoPixel;
    props = props || {};
    var warnings = [], plan = [];
    var style = props.variant || 'outline';
    var ctx = { style: style, size: props.size || 24, renderer: R };
    Object.keys(props).forEach(function (k) {
      if (BASE[k] || set.axes[k] || (glyph.axes && glyph.axes[k])) return;
      warnings.push((glyph.name || 'icon') + ': the set "' + set.name + '" has no "' + k + '" axis; ignored');
    });
    // set axes in declaration order, then the glyph's own axes
    var opts = { icon: glyph, variant: style, size: ctx.size, colors: props.colors };
    var delta = 0, pixelGrid = 0, chosen = null, cssVars = {};
    Object.keys(set.axes).forEach(function (name) {
      var axis = set.axes[name];
      var n = normalize(name, axis, props[name]);
      if (n[1]) warnings.push(n[1]);
      var out = axis.apply(n[0], glyph, ctx) || {};
      plan.push({ axis: name, value: n[0], transforms: out.transforms || [], deltas: out.deltas || [] });
      (out.transforms || []).forEach(function (t) {
        if (t.name === 'offset') {
          delta += t.delta;
          if (t.filledRule !== undefined) opts.filledRule = t.filledRule;
          if (t.protectDots !== undefined) opts.protectDots = t.protectDots;
        } else if (t.name === 'round') opts.roundness = t.roundness;
        else if (t.name === 'scale') opts.transform = [t.k, 0, 0, t.k, 12 * (1 - t.k), 12 * (1 - t.k)];
        else if (t.name === 'pixel') pixelGrid = t.grid;
        else if (t.name === 'css') cssVars[t.property] = t.value;
        else warnings.push('unknown transform ' + t.name + ' from axis ' + name);
      });
      (out.deltas || []).forEach(function (d) { chosen = d.variant; });
    });
    // the glyph's own deltas at given values win over generation
    var own = glyph.deltas || {};
    Object.keys(own).forEach(function (key) {
      var parts = key.split('=');
      if (parts.length === 2 && String(plan.filter(function (p) { return p.axis === parts[0]; }).map(function (p) { return p.value; })[0]) === parts[1]) {
        chosen = own[key];
      }
    });
    if (chosen && glyph.variants[chosen]) {
      opts.variant = chosen;
      delta = 0;
    } else {
      opts.variant = glyph.variants[style] ? style : 'outline';
    }
    opts.weight = delta;
    // glyph axes (GR15): CSS custom properties, values reach aria via the label
    if (glyph.axes && global.TopoAxes) {
      var res = global.TopoAxes.resolve(glyph, props, { dev: true });
      Object.keys(res.style || {}).forEach(function (k) { cssVars[k] = res.style[k]; });
    }
    var svg;
    if (pixelGrid && P) {
      var m = glyph.variants[opts.variant];
      var px = P.pixelate(m, { grid: pixelGrid, stroke: 2 + 2 * delta });
      svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="' + ctx.size + '" height="' + ctx.size
        + '" shape-rendering="crispEdges" aria-hidden="true"><path d="' + px.d + '"/></svg>';
    } else {
      var r = R.SVGIcon(opts);
      svg = r.svg;
      r.warnings.forEach(function (w) { warnings.push(w); });
    }
    return { svg: svg, plan: plan, warnings: warnings, style: cssVars, variant: opts.variant };
  }

  // ------------------------------------------------------------------
  // Two sets that share the same glyphs and differ only in their axes.
  // ------------------------------------------------------------------

  var WEIGHTS = [300, 400, 500, 600, 700];

  // The default set: weight follows the font-matched stroke and uses the
  // glyph's drawn masters where they exist (GR1, GR5); filled glyphs use
  // the filled rule; roundness is GR10; pixel grid is GR16.
  var standard = define({
    name: 'standard',
    axes: {
      weight: {
        type: 'enum', values: WEIGHTS, default: 500,
        apply: function (w, glyph, ctx) {
          var pick = ctx.renderer.resolveMaster(glyph, { style: ctx.style, weight: w, size: 24 });
          if (pick.weight === 0 && pick.variant !== ctx.style) return { deltas: [{ variant: pick.variant }] };
          return { transforms: [{ name: 'offset', delta: pick.weight }] };
        }
      },
      roundness: {
        type: 'number', min: 0, max: 1, default: 0.5,
        apply: function (r) { return r === 0.5 ? {} : { transforms: [{ name: 'round', roundness: r }] }; }
      },
      pixelGrid: {
        type: 'enum', values: [0, 8, 10, 12, 16, 24], default: 0,
        apply: function (g) { return g ? { transforms: [{ name: 'pixel', grid: g }] } : {}; }
      }
    }
  });

  // A "mono" set: the stroke is proportional to the weight (2u at 500), as
  // one uniform offset on every loop (dots and knockouts included); any
  // value from 100 to 900; no drawn masters.
  var monoWeight = {
    type: 'number', min: 100, max: 900, default: 500,
    apply: function (w) {
      return { transforms: [{ name: 'offset', delta: (w / 500 - 1), filledRule: null, protectDots: false }] };
    }
  };
  var mono = withAxis(standard, 'weight', monoWeight, 'mono');

  var api = { define: define, withAxis: withAxis, render: render, standard: standard, mono: mono, monoWeight: monoWeight };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoIconSet = api;
})(typeof window !== 'undefined' ? window : globalThis);
