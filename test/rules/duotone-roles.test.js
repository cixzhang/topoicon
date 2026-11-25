'use strict';
// Duotone colour roles: surfaces tagged "secondary" paint with the
// secondary colour, through weight changes and morph frames.
const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('./harness');

const lucide = H.lucideModel();
const fills = (svg) => [...svg.matchAll(/<path [^>]*fill="([^"]+)"/g)].map(m => m[1]);
function tagged(name, secondary) {
  const o = lucide.icons[name].variants.outline;
  return {variants: {outline: Object.assign({}, o, {surfaces: o.surfaces.map((s, i) => Object.assign({}, s, {role: secondary.includes(i) ? 'secondary' : undefined}))})}};
}

test('roles: secondary surfaces paint with the secondary colour', () => {
  const r = H.R.SVGIcon({icon: tagged('circle-dot', [1]), variant: 'outline', colors: {ink: '#111', secondary: '#e41e3f'}});
  assert.deepEqual(fills(r.svg).sort(), ['#111', '#e41e3f']);
});

test('roles: the default secondary colour is a CSS custom property', () => {
  const r = H.R.SVGIcon({icon: tagged('circle-dot', [1]), variant: 'outline'});
  assert.ok(fills(r.svg).includes('var(--icon-secondary, currentColor)'));
});

test('roles: a weight change keeps each surface in its role', () => {
  const r = H.R.SVGIcon({icon: tagged('circle-dot', [1]), variant: 'outline', weight: 0.25, colors: {ink: '#111', secondary: '#e41e3f'}});
  assert.deepEqual(fills(r.svg).sort(), ['#111', '#e41e3f']);
});

test('roles: a master without roles still emits one path', () => {
  const r = H.R.SVGIcon({icon: lucide.icons['circle-dot'], variant: 'outline', colors: {ink: '#111'}});
  assert.deepEqual(fills(r.svg), ['#111']);
});
