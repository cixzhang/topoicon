'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));
const T = require(path.join(TOPO, 'theme-entries.js'));
const model = V3.decodeModel(V3.parse(new Uint8Array(
  fs.readFileSync(path.join(TOPO, 'model', 'lucide-model-v3.bin')))));

const theme = T.createIconEntries({
  model, names: ['heart', 'bell', 'search'],
  sizes: {xsm: {px: 12, weight: 0.15}, sm: {px: 16, weight: 0.1}, md: {px: 20}, lg: {px: 24}},
  variants: {outline: {master: 'outline'}, filled: {master: 'filled'},
             emphasis: {master: 'outline', weight: 0.25}},
});

test('the theme lists its variant names once', () => {
  assert.deepEqual(theme.iconVariants, ['outline', 'filled', 'emphasis']);
});

test('a size name renders at the theme pixel size with the theme size weight', () => {
  const svg = theme.icons.heart({size: 'sm'});
  assert.match(svg, /width="16"/);
  const direct = R.SVGIcon({icon: model.icons.heart, variant: 'outline', size: 16, weight: 0.1}).svg;
  assert.equal(svg, direct);
});

test('a listed variant adds its weight to the size weight', () => {
  const svg = theme.icons.heart({size: 'lg', variant: 'emphasis'});
  const direct = R.SVGIcon({icon: model.icons.heart, variant: 'outline', size: 24, weight: 0.25}).svg;
  assert.equal(svg, direct);
});

test('an unlisted variant renders the default artwork', () => {
  assert.equal(theme.icons.heart({size: 'md', variant: 'sparkly'}),
               theme.icons.heart({size: 'md'}));
});

test('entries are pure: the same request returns the same artwork', () => {
  assert.equal(theme.icons.bell({size: 'xsm', variant: 'filled'}),
               theme.icons.bell({size: 'xsm', variant: 'filled'}));
});

test('build tooling can enumerate and pre-render every request', () => {
  const reqs = T.enumerateRequests(theme);
  assert.equal(reqs.length, 3 * 4 * (1 + 3));
  const out = T.prerender(theme);
  assert.equal(Object.keys(out).length, reqs.length);
  assert.equal(out['search:sm:emphasis'], theme.icons.search({size: 'sm', variant: 'emphasis'}));
});

test('a missing size definition is rejected', () => {
  assert.throws(() => T.createIconEntries({model, sizes: {md: {px: 20}}}), TypeError);
});
