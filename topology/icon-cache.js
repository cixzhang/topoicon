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
 *   cache.warm(requests, {budgetMs: 4})        // build ahead, in idle slices
 *     -> {done: Promise<number built>, cancel()}
 *
 * warm() is for a theme switch: build every request the page will show
 * at the new theme in slices of at most budgetMs each (one build is never
 * split, so a slice can run over by one build), yielding to the browser
 * between slices (requestIdleCallback, else setTimeout). The page keeps
 * the old icons until done resolves, then renders from the cache in one
 * cheap pass. Requests already cached are skipped.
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

  // Main-thread time warm() spends before it yields (ms). A slice also
  // finishes the build it started, and one build can take ~10 ms on a slow
  // phone, so 4 ms keeps every slice inside one 60 fps frame (16.7 ms).
  var WARM_BUDGET_MS = 4;

  function defaultSchedule(fn) {
    if (typeof requestIdleCallback === 'function') requestIdleCallback(function () { fn(); }, { timeout: 100 });
    else setTimeout(fn, 0);
  }

  function defaultNow() {
    return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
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

    function warm(requests, warmOptions) {
      var wo = warmOptions || {};
      var budgetMs = wo.budgetMs === undefined ? WARM_BUDGET_MS : wo.budgetMs;
      var schedule = wo.schedule || defaultSchedule;
      var now = wo.now || defaultNow;
      var queue = [], seen = {};
      for (var i = 0; i < requests.length; i++) {
        var key = keyOf(requests[i]);
        if (map.has(key) || seen[key]) continue;
        seen[key] = true;
        queue.push(requests[i]);
      }
      var cancelled = false, built = 0, at = 0;
      var done = new Promise(function (resolve) {
        function slice() {
          if (cancelled) { resolve(built); return; }
          var start = now();
          while (at < queue.length) {
            render(queue[at++]);
            built++;
            if (now() - start >= budgetMs) break;
          }
          if (at < queue.length) schedule(slice); else resolve(built);
        }
        if (queue.length) schedule(slice); else resolve(0);
      });
      return { done: done, cancel: function () { cancelled = true; } };
    }

    return {
      render: render,
      warm: warm,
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
