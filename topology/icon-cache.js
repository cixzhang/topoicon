/* Shared render cache for topoicon (one store for the whole page).
 *
 * A page shows the same few icons many times (a list of 100 rows with
 * the same 3 icons). The cache builds each (glyph, variant, axis values,
 * size, colours) once and shares the result with every instance, so
 * repeat instances cost a Map lookup instead of a render.
 *
 *   var cache = TopoIconCache.shared;          // module-level singleton
 *   cache.render({icon, variant, weight, size, roundness, colors})
 *   cache.setTheme('theme-v2');                // tokens changed: drop all entries
 *   cache.stats()                              // {size, hits, misses, evictions}
 *
 * Bounded: least-recently-used entries are evicted above `max` entries
 * (default 512; one entry is one SVG string, typically 1-3 KB).
 * Keys use the icon object's identity, so two models never collide.
 * Weight, roundness and size are rounded (0.001u, 0.01, 1px) so
 * animation frames between theme values do not flood the cache; pass
 * cache: false for per-frame renders.
 *
 * Dependency-free. Browser global TopoIconCache, Node module.exports.
 */
(function (global) {
  'use strict';

  var nextId = 1;
  var ids = typeof WeakMap === 'function' ? new WeakMap() : null;

  function iconId(icon) {
    if (!ids) return '';
    var id = ids.get(icon);
    if (!id) { id = nextId++; ids.set(icon, id); }
    return id;
  }

  function round(x, step) { return Math.round((x || 0) / step) * step; }

  function keyOf(opts) {
    var c = opts.colors || {};
    return [iconId(opts.icon), opts.variant || 'outline',
            round(opts.weight, 0.001).toFixed(3), Math.round(opts.size || 24),
            opts.roundness === undefined ? '' : round(opts.roundness, 0.01).toFixed(2),
            opts.protectDots === false ? 0 : 1,
            opts.transform ? opts.transform.join(',') : '',
            c.ink || '', c.wash || '', c.washOpacity === undefined ? '' : c.washOpacity,
            c.secondary || '', opts.title || ''].join('|');
  }

  function create(options) {
    var o = options || {};
    var max = o.max || 512;
    var renderer = o.renderer || global.TopoRenderer;
    var map = new Map();
    var theme = null;
    var hits = 0, misses = 0, evictions = 0;

    function render(opts) {
      var r = renderer || global.TopoRenderer;
      if (opts.cache === false) return r.SVGIcon(opts);
      var key = keyOf(opts);
      var found = map.get(key);
      if (found) {
        hits++;
        map.delete(key); map.set(key, found);      // most recently used
        return found;
      }
      misses++;
      var out = r.SVGIcon(opts);
      map.set(key, out);
      if (map.size > max) {
        map.delete(map.keys().next().value);
        evictions++;
      }
      return out;
    }

    return {
      render: render,
      setTheme: function (version) {
        if (version !== theme) { map.clear(); theme = version; }
      },
      clear: function () { map.clear(); },
      stats: function () {
        return { size: map.size, max: max, hits: hits, misses: misses, evictions: evictions };
      },
      _key: keyOf
    };
  }

  var api = { create: create, shared: null };
  if (typeof module !== 'undefined' && module.exports) {
    api.shared = create({ renderer: require('./renderer.js') });
    module.exports = api;
  } else {
    api.shared = create({});
  }
  global.TopoIconCache = api;
})(typeof window !== 'undefined' ? window : globalThis);
