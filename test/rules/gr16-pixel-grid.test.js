'use strict';
// GR16 pixel grid (topology/pixel.js), checked on Lucide.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const P = require('../../topology/pixel.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const master = (n) => M.icons[n].variants.outline;
const GRIDS = [8, 10, 12, 16, 24];
const SAMPLE = ['bell', 'eye', 'star', 'calendar', 'lock-open', 'camera', 'heart', 'circle-dot'];

test('GR16: output is whole cells inside the frame', () => {
  for (const g of GRIDS) {
    const r = P.pixelate(master('bell'), {grid: g});
    const size = 24 / g;
    for (const m of r.d.matchAll(/[MHV]([-\d.]+)(?: ([-\d.]+))?/g)) {
      for (const v of [m[1], m[2]].filter(Boolean).map(Number)) {
        assert.ok(v >= 0 && v <= 24, `inside the frame at grid ${g}`);
        assert.ok(Math.abs(v / size - Math.round(v / size)) < 1e-6, `on the cell grid at grid ${g}`);
      }
    }
  }
});

test('GR16: every part keeps at least one cell, at every resolution', () => {
  for (const name of SAMPLE) {
    for (const g of GRIDS) {
      const m = master(name), r = P.pixelate(m, {grid: g});
      for (const s of m.surfaces) {
        const pc = P._coverage([s], g);
        assert.ok(pc.some((v, k) => v > 0 && r.cells[k]), `${name} at ${g}: a part vanished`);
      }
    }
  }
});

test('GR16: counters stay open from 10 cells up', () => {
  for (const name of ['eye', 'camera', 'circle-dot', 'calendar', 'lock-open']) {
    for (const g of [10, 12, 16, 24]) {
      assert.ok(P._cellCounters(P.pixelate(master(name), {grid: g}).cells, g) >= 1, `${name} at ${g}: counter closed`);
    }
  }
});

test('GR16: a mirror-symmetric glyph stays symmetric', () => {
  for (const name of ['heart', 'bell', 'circle-dot']) {
    for (const g of GRIDS) {
      const r = P.pixelate(master(name), {grid: g});
      assert.ok(r.symmetric, `${name} detected as symmetric`);
      for (let row = 0; row < g; row++) for (let c = 0; c < g; c++) assert.equal(r.cells[row * g + c], r.cells[row * g + g - 1 - c]);
    }
  }
});

test('GR16: the threshold follows the stroke, so a thinner stroke stays visible', () => {
  for (const name of SAMPLE) {
    const a = P.pixelate(master(name), {grid: 12, stroke: 2}), b = P.pixelate(master(name), {grid: 12, stroke: 1.2});
    const count = (r) => r.cells.reduce((x, y) => x + y, 0);
    assert.ok(count(a) <= count(b) + 2, `${name}: a thinner stroke should not be lighter by much`);
  }
});
