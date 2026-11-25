'use strict';
// Contract tests for the shipped JS runtime: decoder, renderer, animator.
// Run with `npm test` (Node 18+, no dependencies).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));
const A = require(path.join(TOPO, 'animator.js'));

function loadV3(set) {
  const bytes = fs.readFileSync(path.join(TOPO, 'model', `${set}-model-v3.bin`));
  return V3.decodeModel(V3.parse(new Uint8Array(bytes)));
}
function loadV2(set) {
  const json = JSON.parse(fs.readFileSync(path.join(TOPO, 'model', `${set}-model-opt.json`), 'utf8'));
  return R.decodeModel(json);
}

const lucide = loadV3('lucide');

test('every shipped v3 model decodes and matches its v2 icon list', () => {
  for (const set of ['lucide', 'phosphor', 'heroicons']) {
    const v3 = set === 'lucide' ? lucide : loadV3(set);
    const v2 = loadV2(set);
    assert.deepEqual(Object.keys(v3.icons).sort(), Object.keys(v2.icons).sort(), set);
  }
});

test('v2 and v3 decode to the same surface and hole structure', () => {
  const v2 = loadV2('lucide');
  for (const name of ['heart', 'home', 'eye', 'settings', 'target', 'film']) {
    for (const variant of Object.keys(v2.icons[name].variants)) {
      const a = v2.icons[name].variants[variant];
      const b = lucide.icons[name].variants[variant];
      if (!a.surfaces) continue;
      assert.equal(b.surfaces.length, a.surfaces.length, `${name}/${variant} surfaces`);
      a.surfaces.forEach((s, i) =>
        assert.equal(b.surfaces[i].holes.length, s.holes.length, `${name}/${variant} holes`));
    }
  }
});

test('SVGIcon emits an svg sized to the request on the 24u grid', () => {
  const r = R.SVGIcon({variant: 'outline', icon: lucide.icons.heart, size: 20});
  assert.match(r.svg, /^<svg[^>]*viewBox="0 0 24 24"/);
  assert.match(r.svg, /width="20"/);
  assert.match(r.svg, /height="20"/);
  assert.deepEqual(r.warnings, []);
});

test('weight is clamped to the topology cap and the cap is reported', () => {
  const icon = lucide.icons.heart;
  const cap = icon.variants.outline.critical.delta_max_u;
  const r = R.SVGIcon({variant: 'outline', icon, weight: cap + 5, size: 24});
  assert.ok(r.delta <= cap, `applied ${r.delta} <= cap ${cap}`);
  assert.ok(r.deltaCapped);
  assert.ok(r.warnings.some(w => /clamped/.test(w)));
});

test('a weight change changes the geometry', () => {
  const icon = lucide.icons.heart;
  const a = R.SVGIcon({variant: 'outline', icon, weight: 0, size: 24});
  const b = R.SVGIcon({variant: 'outline', icon, weight: 0.3, size: 24});
  assert.notEqual(a.svg, b.svg);
  assert.ok(Math.abs(b.delta - 0.3) < 1e-9);
});

test('a master without critical values renders unchanged and warns that weight is inert', () => {
  const icon = lucide.icons.heart;
  assert.equal(icon.variants.filled.critical, null);
  const a = R.SVGIcon({variant: 'filled', icon, weight: 0, size: 24});
  const b = R.SVGIcon({variant: 'filled', icon, weight: 0.5, size: 24});
  assert.equal(a.svg, b.svg);
  assert.ok(b.warnings.length > 0);
});

test('an unshipped variant falls back to outline with a warning', () => {
  const name = Object.keys(lucide.icons).find(n => !lucide.icons[n].variants.filled);
  const r = R.SVGIcon({variant: 'filled', icon: lucide.icons[name], size: 24});
  assert.equal(r.variant, 'outline');
  assert.equal(r.requestedVariant, 'filled');
  assert.ok(r.warnings.some(w => /fell back to outline/.test(w)));
});

test('a degenerate transform matrix is rejected', () => {
  assert.throws(
    () => R.SVGIcon({variant: 'outline', icon: lucide.icons.heart, transform: [1, 0, 2, 0, 0, 0]}),
    RangeError);
});

test('an invertible transform keeps the surface and hole structure', () => {
  const r = R.SVGIcon({variant: 'outline', icon: lucide.icons.home,
                       transform: [0.866, 0.5, -0.5, 0.866, 3.2, -2.8]});
  const plain = R.SVGIcon({variant: 'outline', icon: lucide.icons.home});
  assert.equal(r.surfaces, plain.surfaces);
  assert.equal(r.holes, plain.holes);
});

test('morph endpoints reproduce both masters', () => {
  const a = lucide.icons.heart.variants.outline;
  const b = lucide.icons.heart.variants.filled;
  const plan = A.prepareMorph(a, b);
  // Endpoints are resampled loops, so compare ink area, not point lists.
  const close = (x, y) => Math.abs(x - y) / y < 0.01;
  assert.ok(close(R._inkArea(A.frameAt(plan, 0)), R._inkArea(a)), 'start ink area');
  assert.ok(close(R._inkArea(A.frameAt(plan, 1)), R._inkArea(b)), 'end ink area');
});
