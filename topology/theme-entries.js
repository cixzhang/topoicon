/* TopoIcon theme entries — a theme-owned mapping from a semantic request
 * ({size, variant}) to rendered artwork, for design systems whose icon
 * API is "one variant name + one size name" (Astryx Icon is one).
 *
 * PROPOSAL (see topology/THEMING.md): the callsite asks for a variant
 * name and a size name; the THEME owns the continuous axes (weight,
 * optical size, ink) behind those names. No weight prop reaches the
 * callsite.
 *
 *   var theme = TopoThemeEntries.createIconEntries({
 *     model: decodedModel,                    // TopoRenderer.decodeModel(...)
 *     sizes: {xsm: {px: 12, weight: 0.15}, sm: {px: 16, weight: 0.1},
 *             md: {px: 20}, lg: {px: 24}},
 *     variants: {
 *       outline: {master: 'outline'},
 *       filled: {master: 'filled'},
 *       emphasis: {master: 'outline', weight: 0.25},
 *     },
 *     defaultVariant: 'outline',
 *     render: function (svg) { return svg; }  // e.g. wrap in a React node
 *   });
 *   theme.iconVariants   // ['outline', 'filled', 'emphasis']
 *   theme.icons.heart({size: 'sm', variant: 'emphasis'})  // -> artwork
 *
 * Entries are pure and synchronous: the same request always returns the
 * same artwork, so build tooling can enumerate every request
 * (enumerateRequests) and pre-render it (prerender) with no runtime.
 *
 * Dependency-free. Browser global TopoThemeEntries, Node module.exports.
 */
(function (global) {
  'use strict';

  var SIZE_NAMES = ['xsm', 'sm', 'md', 'lg'];

  function resolveRenderer(opts) {
    if (opts.renderer) return opts.renderer;
    if (typeof require === 'function') {
      try { return require('./renderer.js'); } catch (e) { /* browser */ }
    }
    if (global.TopoRenderer) return global.TopoRenderer;
    throw new Error('createIconEntries: pass opts.renderer (TopoRenderer)');
  }

  function check(cond, msg) {
    if (!cond) throw new TypeError('createIconEntries: ' + msg);
  }

  function createIconEntries(opts) {
    opts = opts || {};
    check(opts.model && opts.model.icons, 'opts.model must be a decoded model');
    var renderer = resolveRenderer(opts);
    var sizes = opts.sizes || {xsm: {px: 12}, sm: {px: 16}, md: {px: 20},
                               lg: {px: 24}};
    SIZE_NAMES.forEach(function (s) {
      check(sizes[s] && sizes[s].px > 0, 'sizes.' + s + '.px is required');
    });
    var variants = opts.variants || {outline: {master: 'outline'}};
    var variantNames = Object.keys(variants);
    var defaultVariant = opts.defaultVariant || variantNames[0];
    check(variants[defaultVariant], 'defaultVariant must be a listed variant');
    var render = opts.render || function (svg) { return svg; };
    var names = opts.names || Object.keys(opts.model.icons);

    function entryFor(name) {
      var icon = opts.model.icons[name];
      check(icon, 'unknown icon ' + name);
      return function (request) {
        request = request || {};
        var sizeName = SIZE_NAMES.indexOf(request.size) >= 0
          ? request.size : 'md';
        // An unlisted variant renders the default artwork (Astryx FR4).
        var vName = variants[request.variant] ? request.variant : defaultVariant;
        var v = variants[vName];
        var s = sizes[sizeName];
        var master = icon.variants[v.master] ? v.master : 'outline';
        var result = renderer.SVGIcon({
          icon: icon,
          variant: master,
          size: s.px,
          weight: (v.weight || 0) + (s.weight || 0),
          colors: v.colors || s.colors || opts.colors
        });
        return render(result.svg, {name: name, size: sizeName,
                                   variant: vName, result: result});
      };
    }

    var icons = {};
    names.forEach(function (n) { icons[n] = entryFor(n); });
    return {iconVariants: variantNames, icons: icons};
  }

  // Every request an entry can receive: each size with no variant and
  // with each listed variant (Astryx FR8).
  function enumerateRequests(theme) {
    var out = [];
    Object.keys(theme.icons).forEach(function (name) {
      SIZE_NAMES.forEach(function (size) {
        out.push({name: name, size: size});
        theme.iconVariants.forEach(function (variant) {
          out.push({name: name, size: size, variant: variant});
        });
      });
    });
    return out;
  }

  // Build-time pre-render: request key -> artwork. Apps that never morph
  // can ship these static results and no renderer.
  function prerender(theme) {
    var out = {};
    enumerateRequests(theme).forEach(function (r) {
      out[r.name + ':' + r.size + ':' + (r.variant || '')] =
        theme.icons[r.name]({size: r.size, variant: r.variant});
    });
    return out;
  }

  var api = {createIconEntries: createIconEntries,
             enumerateRequests: enumerateRequests, prerender: prerender,
             SIZE_NAMES: SIZE_NAMES.slice()};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.TopoThemeEntries = api;
})(typeof window !== 'undefined' ? window : globalThis);
