'use strict';
// GR6 containment + pixel precision: the last geometric stage of every render.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const R = require('../../topology/renderer.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const NAMES = Object.keys(M.icons);
const EPS = 1e-6;

test('GR6: no generated variant leaves the safe area (every Lucide icon, weights and sizes)', () => {
  let n = 0;
  for (const name of NAMES) {
    for (const weight of [-0.5, 0.5]) {
      for (const size of [12, 16, 24]) {
        const r = R.SVGIcon({icon: M.icons[name], variant: 'outline', weight, size});
        if (!r.bounds) continue;
        n++;
        const [x0, y0, x1, y1] = r.bounds;
        assert.ok(x0 >= -EPS && y0 >= -EPS && x1 <= 24 + EPS && y1 <= 24 + EPS, `${name} weight ${weight} at ${size}px: ${r.bounds}`);
      }
    }
  }
  assert.ok(n > 10000);
});

test('GR6: a safe margin is kept when one is asked for', () => {
  for (const name of ['bell', 'calendar', 'house', 'square', 'circle']) {
    const r = R.SVGIcon({icon: M.icons[name], variant: 'outline', weight: 0.5, size: 24, safeMargin: 1.5});
    for (const v of r.bounds) assert.ok(v >= 1.5 - EPS && v <= 22.5 + EPS, `${name}: ${r.bounds}`);
  }
});

test('GR6: below 24px an outer edge on each axis is on the pixel grid', () => {
  for (const name of NAMES.slice(0, 400)) {
    for (const size of [12, 16, 20]) {
      const r = R.SVGIcon({icon: M.icons[name], variant: 'outline', weight: 0.25, size});
      if (!r.bounds) continue;
      const px = 24 / size, [x0, y0, x1, y1] = r.bounds;
      const onGrid = (v) => Math.abs(v / px - Math.round(v / px)) < 1e-4;
      // one outer edge per axis on the grid (the nearer one; with equal margins either)
      assert.ok(onGrid(x0) || onGrid(x1), `${name} at ${size}px: x edges ${x0}, ${x1}`);
      assert.ok(onGrid(y0) || onGrid(y1), `${name} at ${size}px: y edges ${y0}, ${y1}`);
    }
  }
});

test('GR6: at 24px a glyph inside the frame is unchanged; one that overflows is moved or scaled, and a large shrink is flagged', () => {
  const bell = M.icons.bell.variants.outline;
  assert.equal(R._containMaster(bell, 24, 0).matrix, null);
  const big = R._applyMatrix(bell, [1.4, 0, 0, 1.4, -4.8, -4.8]);
  const c = R._containMaster(big, 24, 0);
  assert.ok(c.matrix && c.scale < 1);
  const placed = R._applyMatrix(big, c.matrix), b = R._masterBounds(placed);
  for (const v of b) assert.ok(v >= -EPS && v <= 24 + EPS);
  assert.ok(c.flag && /drawn master/.test(c.flag));
});

test('GR6: containment can be turned off for tooling', () => {
  const r = R.SVGIcon({icon: M.icons.bell, variant: 'outline', weight: 0.25, size: 16, containment: false});
  assert.equal(r.containment, null);
});
