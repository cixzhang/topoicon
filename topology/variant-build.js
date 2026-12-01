/* Build a variant from the glyph model (GR17): exact path, or morphs on its
 * source variant, plus an optional point delta.
 *
 *   TopoVariant.materialize(icon, {style, weight, size}, opts) -> {paths, source}
 *
 * icon: a decoded model icon ({variants: {key: {exact?, morphs?, delta?}}}).
 * Source variant: the style's anchor (key = style name); the anchor of a
 * style other than the base style comes from the base style's anchor
 * (opts.baseStyle, default 'outline'). A variant without a record uses the
 * set's default morphs (weight at the declared stroke rate), so a glyph
 * stores only overrides, deltas and rare drawn paths.
 * opts.params: set-level weight-modulation parameters (TopoModulate.PARAMS).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./modulate.js'), require('./point-delta.js'));
  } else root.TopoVariant = factory(root.TopoModulate, root.TopoPointDelta);
}(typeof self !== 'undefined' ? self : this, function (M, PD) {
  'use strict';

  // Morph registry: name -> (paths, params, setParams) -> paths.
  var MORPHS = {
    weight: function (paths, params, setParams) {
      var own = {};
      Object.keys(params).forEach(function (k) { if (k !== 'delta') own[k] = params[k]; });
      return M.weight(paths, params.delta || 0, M.resolveParams(setParams, own));
    },
  };

  function keyOf(style, weight, size, anchorWeight) {
    var k = style;
    if (weight !== anchorWeight) k += '@' + weight;
    if (size && size !== 24) k += '/' + size;
    return k;
  }

  function materialize(icon, request, opts) {
    var o = opts || {}, P = M.resolveParams(o.params);
    var style = request.style || 'outline', weight = request.weight || P.anchorWeight, size = request.size || 24;
    var baseStyle = o.baseStyle || 'outline';
    var variants = icon.variants || icon;
    var key = keyOf(style, weight, size, P.anchorWeight);
    var v = variants[key];
    if (v && v.exact && !v.morphs && !v.delta) return { paths: v.exact, source: 'drawn' };
    var anchorKey = style;
    var sourceKey = key === anchorKey ? (style === baseStyle ? null : baseStyle) : anchorKey;
    if (!sourceKey) throw new Error('the base anchor ' + key + ' has no exact path');
    var src = materialize(icon, { style: sourceKey === baseStyle ? baseStyle : style, weight: P.anchorWeight, size: 24 }, o).paths;
    var morphs = v ? (v.morphs || []) : (key === anchorKey ? [] : [['weight', { delta: M.deltaForWeight(weight, P) }]]);
    var out = src;
    morphs.forEach(function (m) {
      var fn = MORPHS[m[0]];
      if (!fn) throw new Error('unknown morph: ' + m[0]);
      out = fn(out, m[1] || {}, o.params);
    });
    if (v && v.delta) return { paths: PD.decode(v.delta, out, src), source: 'delta' };
    return { paths: out, source: v ? 'generated' : 'generated-default' };
  }

  return { MORPHS: MORPHS, materialize: materialize, keyOf: keyOf };
}));
