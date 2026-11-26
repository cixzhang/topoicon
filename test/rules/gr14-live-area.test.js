'use strict';
// GR14 small-size live area: below 24px the drawing grows uniformly, as the drawn small masters do.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const R = require('../../topology/renderer.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const box = (r) => { const [x0, y0, x1, y1] = r.bounds; return {w: x1 - x0, h: y1 - y0}; };
const render = (name, size, liveArea) => R.SVGIcon({icon: M.icons[name], variant: 'outline', size, liveArea});

test('GR14: the growth factor follows the measured sizes', () => {
  assert.equal(R._liveAreaFactor(12), 1.2);
  assert.equal(R._liveAreaFactor(16), 1.143);
  assert.equal(R._liveAreaFactor(20), 1.111);
  assert.equal(R._liveAreaFactor(24), 1);
  assert.equal(R._liveAreaFactor(32), 1);
  assert.ok(R._liveAreaFactor(14) < 1.2 && R._liveAreaFactor(14) > 1.143);
});

test('GR14: at 12px a small glyph grows by 1.2 with its aspect kept; 24px is unchanged', () => {
  const small = Object.keys(M.icons).find((n) => { const r = render(n, 24, false); if (!r.bounds) return false; const b = box(r); return b.w < 15 && b.h < 15 && b.w > 8 && b.h > 8; });
  assert.ok(small, 'a small Lucide glyph');
  const off = box(render(small, 12, false)), on = box(render(small, 12));
  // within the half-pixel snap and quarter-pixel edge trim of GR6 (2u per px at 12px)
  assert.ok(Math.abs(on.w - off.w * 1.2) <= 1.0 && Math.abs(on.h - off.h * 1.2) <= 1.0, `${small}: ${off.w}x${off.h} -> ${on.w}x${on.h}`);
  assert.equal(render('bell', 24).svg, render('bell', 24, false).svg);
});

test('GR14: a wide glyph stops growing at the frame; the short axis keeps growing only with short-axis', () => {
  const wide = Object.keys(M.icons).find((n) => {
    const r = render(n, 24, false); if (!r.bounds) return false;
    const b = box(r); return b.w > 21 && b.h < 14;
  });
  assert.ok(wide, 'a wide Lucide glyph');
  const uni = box(render(wide, 12)), axis = box(render(wide, 12, 'short-axis')), off = box(render(wide, 12, false));
  assert.ok(uni.w <= 24 + 1e-6 && axis.w <= 24 + 1e-6, 'inside the frame');
  assert.ok(Math.abs(uni.h / uni.w - off.h / off.w) < 0.02, 'uniform keeps the aspect');
  assert.ok(axis.h > uni.h, 'short-axis grows the short axis further');
});

test('GR14: every Lucide glyph stays inside the frame at 12 and 16px', () => {
  for (const n of Object.keys(M.icons)) {
    for (const size of [12, 16]) {
      const r = render(n, size);
      if (!r.bounds) continue;
      for (const v of r.bounds) assert.ok(v >= -1e-6 && v <= 24 + 1e-6, `${n} at ${size}px`);
    }
  }
});
