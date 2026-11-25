/* TopoIcon modifier panel — "variants the library doesn't ship".
 *
 *   const panel = mountModifierPanel(el, {
 *     renderer: TopoRenderer,          // topology/renderer.js API
 *     modifiers: TopoModifiers,        // topology/modifiers.js (or global)
 *     model,                           // decoded model: { icons: {...} }
 *     getTheme: () => ({ weight: 0, ink: 'currentColor', wash: '#7aa7ff',
 *                        roundness: 1 }),
 *     icons: [{ name: 'bell', modifier: 'slash', compare: 'bell-off',
 *               replaces: 'text', slashInset?, margin? }, ...]
 *   });
 *   panel.update();   // re-read getTheme() and re-render
 *   panel.destroy();
 *
 * Theme: weight is the renderer's weight offset in u; ink colours the
 * icon and the marks; wash colours the empty level track; roundness >= 0.5
 * gives round caps on generated marks, below 0.5 square caps (the base
 * icon has no rounding axis yet). Level cards have a slider that sets
 * --icon-level; the level itself is pure CSS (a clip-path on the fill).
 * Styles: modifier-panel.css (class prefix "tmp-").
 */
(function (global) {
  'use strict';

  var SIZES = [16, 20, 24];

  function h(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function mountModifierPanel(el, opts) {
    var renderer = opts.renderer;
    var mods = opts.modifiers || global.TopoModifiers;
    var model = opts.model;
    var getTheme = opts.getTheme || function () { return {}; };
    var icons = opts.icons || [];
    var root = h('section', 'tmp-panel');
    root.setAttribute('aria-label', opts.title || 'Variants the library doesn\'t ship');
    el.appendChild(root);

    function render() {
      var theme = getTheme() || {};
      var colors = { ink: theme.ink || 'currentColor' };
      var levelColors = { ink: colors.ink, levelTrack: theme.wash || null };
      root.textContent = '';
      root.appendChild(h('h2', 'tmp-title', opts.title || 'Variants the library doesn\'t ship'));
      if (opts.subtitle) root.appendChild(h('p', 'tmp-sub', opts.subtitle));
      var grid = h('div', 'tmp-grid');
      root.appendChild(grid);
      icons.forEach(function (item) {
        var card = h('figure', 'tmp-card');
        grid.appendChild(card);
        var icon = model.icons[item.name];
        var cap = h('figcaption', 'tmp-cap');
        cap.appendChild(h('strong', '', item.name + ' + ' + item.modifier));
        if (!icon) {
          card.appendChild(cap);
          card.appendChild(h('p', 'tmp-miss', 'Not in this model.'));
          return;
        }
        var common = { renderer: renderer, icon: icon, modifier: item.modifier,
          weight: theme.weight || 0, roundness: theme.roundness,
          colors: item.modifier === 'level' ? levelColors : colors,
          level: item.level === undefined ? 0.6 : item.level,
          slashInset: item.slashInset, margin: item.margin };
        var hero, out;
        try {
          out = mods.render(Object.assign({ size: 24 }, common));
        } catch (err) {
          card.appendChild(cap);
          card.appendChild(h('p', 'tmp-miss', String(err.message)));
          return;
        }
        var row = h('div', 'tmp-row');
        var baseBox = h('div', 'tmp-cell');
        baseBox.innerHTML = renderer.SVGIcon({ variant: 'outline', icon: icon,
          weight: theme.weight || 0, size: 24, colors: colors }).svg;
        baseBox.appendChild(h('span', 'tmp-label', 'base'));
        row.appendChild(baseBox);
        hero = h('div', 'tmp-cell tmp-hero');
        hero.innerHTML = out.svg;
        hero.appendChild(h('span', 'tmp-label', 'generated'));
        row.appendChild(hero);
        if (item.compare && model.icons[item.compare]) {
          var cmp = h('div', 'tmp-cell');
          cmp.innerHTML = renderer.SVGIcon({ variant: 'outline',
            icon: model.icons[item.compare], weight: theme.weight || 0,
            size: 24, colors: colors }).svg;
          cmp.appendChild(h('span', 'tmp-label', 'shipped ' + item.compare));
          row.appendChild(cmp);
        }
        card.appendChild(row);
        var sizes = h('div', 'tmp-sizes');
        SIZES.forEach(function (size) {
          var c = h('div', 'tmp-size');
          c.innerHTML = mods.render(Object.assign({}, common, { size: size })).svg;
          c.appendChild(h('span', 'tmp-label', size + 'px'));
          sizes.appendChild(c);
        });
        card.appendChild(sizes);
        if (item.modifier === 'level') {
          var slider = h('input', 'tmp-slider');
          slider.type = 'range'; slider.min = '0'; slider.max = '1';
          slider.step = '0.01'; slider.value = String(common.level);
          slider.setAttribute('aria-label', item.name + ' level');
          slider.addEventListener('input', function () {
            card.querySelectorAll('svg').forEach(function (svg) {
              if (svg.querySelector('.topo-level')) {
                svg.style.setProperty('--icon-level', slider.value);
              }
            });
          });
          card.appendChild(slider);
        }
        if (item.replaces) cap.appendChild(h('span', 'tmp-replaces', item.replaces));
        var seen = {};
        out.flags.forEach(function (f) {
          if (seen[f.code]) return;
          seen[f.code] = true;
          cap.appendChild(h('span', 'tmp-flag', 'flag: ' + f.code));
        });
        card.appendChild(cap);
      });
    }

    render();
    return {
      update: render,
      destroy: function () { root.remove(); }
    };
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { mountModifierPanel: mountModifierPanel };
  }
  global.mountModifierPanel = mountModifierPanel;

})(typeof window !== 'undefined' ? window : globalThis);
