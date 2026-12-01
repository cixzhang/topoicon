'use strict';
// GR1: a master stored exactly renders its source path data unchanged.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const H = require('./harness');

const FIX = path.join(__dirname, '..', 'fixtures', 'exact');
const model = H.V3.decodeModel(H.V3.parse(new Uint8Array(fs.readFileSync(path.join(FIX, 'exact-v4.bin')))));
const numbers = (d) => (d.match(/[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)/g) || []).map(t => (/[A-Za-z]/.test(t) ? t : Number(t)));
const sourceD = (name) => [...fs.readFileSync(path.join(FIX, `${name}-filled.svg`), 'utf8').matchAll(/ d="([^"]+)"/g)].map(m => m[1]);
const emittedD = (svg) => [...svg.matchAll(/ d="([^"]+)"/g)].map(m => m[1]);

test('GR1: a master at its own coordinate renders its source path data', () => {
  for (const name of ['heart', 'bell', 'house']) {
    const r = H.R.SVGIcon({icon: model.icons[name], variant: 'filled'});
    assert.equal(r.exact, true, name);
    assert.deepEqual(emittedD(r.svg).map(numbers), sourceD(name).map(numbers), name);
  }
});

test('GR1: a weight change on the anchor generates from its topology', () => {
  const r = H.R.SVGIcon({icon: model.icons.heart, variant: 'filled', weight: 0.25});
  assert.notEqual(r.exact, true);
  assert.ok(Math.abs(r.delta - 0.25) < 1e-9);
});

test('GR1: another size generates (no size master); its own size stays exact', () => {
  assert.notEqual(H.R.SVGIcon({icon: model.icons.bell, variant: 'filled', size: 16}).exact, true);
  assert.equal(H.R.SVGIcon({icon: model.icons.bell, variant: 'filled', size: 24}).exact, true);
});

test('GR1: an exact-only master renders unchanged and warns when asked to change', () => {
  const r = H.R.SVGIcon({icon: model.icons.house, variant: 'filled@700', weight: 0.2});
  assert.equal(r.exact, true);
  assert.ok(r.warnings.some(w => /no topology/.test(w)));
});

test('GR1: a transform wraps the exact master without editing it', () => {
  const r = H.R.SVGIcon({icon: model.icons.heart, variant: 'filled', transform: [-1, 0, 0, 1, 24, 0]});
  assert.match(r.svg, /<g transform="matrix\(-1 0 0 1 24 0\)">/);
  assert.deepEqual(emittedD(r.svg).map(numbers), sourceD('heart').map(numbers));
});

test('GR1/GR4: resolveMaster picks the exact master, else the nearest anchor with an offset', () => {
  const house = model.icons.house;
  assert.deepEqual(H.R.resolveMaster(house, {style: 'filled', weight: 700, size: 24}), {variant: 'filled@700', weight: 0, exact: true});
  assert.deepEqual(H.R.resolveMaster(house, {style: 'filled', weight: 500, size: 24}), {variant: 'filled', weight: 0, exact: true});
  const mid = H.R.resolveMaster(house, {style: 'filled', weight: 600, size: 24});
  assert.equal(mid.variant, 'filled');                    // 700 is exact-only, so the anchor generates
  assert.ok(Math.abs(mid.weight - 0.125) < 1e-9);
});

test('GR1: shipped v3 models decode unchanged (no exact data)', () => {
  const lucide = H.lucideModel();
  assert.equal(lucide.icons.heart.variants.outline.exact, undefined);
  assert.equal(H.R.SVGIcon({icon: lucide.icons.heart, variant: 'outline'}).exact, undefined);
});

test('GR1: a small exact master keeps its own grid (a 20 px master drawn on 20 units)', () => {
  const R = require('../../topology/renderer.js');
  const icon = {variants: {'filled/20': {surfaces: [], exact: [{rule: 'evenodd', d: 'M2 2h16v16H2z'}], axes: {weight: 500, size: 20}}}};
  const out = R.SVGIcon({icon, variant: 'filled/20', size: 20});
  assert.match(out.svg, /viewBox="0 0 20 20" width="20" height="20"/);
  const big = R.SVGIcon({icon, variant: 'filled/20', size: 40});   // no topology: scaled, same grid
  assert.match(big.svg, /viewBox="0 0 20 20" width="40" height="40"/);
});
