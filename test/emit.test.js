'use strict';
// The path emitter's output is byte-identical to the reference emitter it
// replaced (string building per number, regex trim), on random loops and on
// real icons at several weights and sizes.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const R = require('../topology/renderer.js');
const V3 = require('../topology/v3-decoder.js');

// Reference: the emitter before the speedup, unchanged.
function hundredths(n) { const r = Math.round(n * 100); return r === 0 ? 0 : r; }
function num(h, prev) {
  const neg = h < 0, a = Math.abs(h), whole = Math.floor(a / 100), frac = a % 100;
  let t = whole ? String(whole) : '';
  if (frac) t += '.' + (frac < 10 ? '0' + frac : String(frac)).replace(/0$/, '');
  if (!t) t = '0';
  if (neg) return '-' + t;
  if (prev === null) return t;
  if (t.charAt(0) === '.' && prev.indexOf('.') >= 0) return t;
  return ' ' + t;
}
function pair(x, y, state) { const sx = num(x, state.last); const sy = num(y, sx); state.last = sy; return sx + sy; }
function referenceD(loops) {
  const parts = [];
  for (const pts of loops) {
    if (!pts || pts.length < 3) continue;
    if (R._loopArea(pts) < 1e-6) continue;
    const q = [];
    for (const pt of pts) {
      const p = [hundredths(pt[0]), hundredths(pt[1])], prev = q[q.length - 1];
      if (prev && prev[0] === p[0] && prev[1] === p[1]) continue;
      q.push(p);
    }
    if (q.length > 1 && q[0][0] === q[q.length - 1][0] && q[0][1] === q[q.length - 1][1]) q.pop();
    if (q.length < 3) continue;
    const state = {last: null};
    let d = 'M' + pair(q[0][0], q[0][1], state);
    state.last = null; d += 'l';
    for (let m = 1; m < q.length; m++) d += pair(q[m][0] - q[m - 1][0], q[m][1] - q[m - 1][1], state);
    parts.push(d + 'z');
  }
  return parts.join('');
}

test('the emitter matches the reference on random loops', () => {
  let seed = 3;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  for (let t = 0; t < 3000; t++) {
    const loops = [];
    for (let l = 0; l < 1 + Math.floor(rnd() * 3); l++) {
      const n = 1 + Math.floor(rnd() * 40), loop = [];
      // coarse grids make repeats, closing duplicates and zero runs likely
      const step = [1, 0.5, 0.01, 0.003, 0.25][t % 5];
      for (let i = 0; i < n; i++) loop.push([Math.round((rnd() * 30 - 3) / step) * step, Math.round((rnd() * 30 - 3) / step) * step]);
      if (rnd() < 0.3) loop.push(loop[0].slice());
      loops.push(loop);
    }
    assert.equal(R._loopsToD(loops), referenceD(loops), JSON.stringify(loops));
  }
});

test('the emitter matches the reference on Lucide loops, as drawn and offset', () => {
  const bytes = new Uint8Array(fs.readFileSync(path.join(__dirname, '..', 'topology', 'model', 'lucide-model-v3.bin')));
  const m = V3.decodeModel(V3.parse(bytes), {lazy: true});
  let checked = 0;
  for (const n of Object.keys(m.icons).filter((_, i) => i % 9 === 0)) {
    for (const v of Object.values(m.icons[n].variants)) {
      if (!v || !Array.isArray(v.surfaces) || !v.surfaces.length) continue;
      for (const delta of [0, 0.25, -0.3]) {
        const master = delta ? R._offsetMaster(v, delta).master : v;
        if (!master) continue;
        const loops = [];
        for (const s of master.surfaces) { loops.push(s.outer); for (const h of s.holes) loops.push(h); }
        assert.equal(R._loopsToD(loops), referenceD(loops), n);
        checked++;
      }
    }
  }
  assert.ok(checked > 500, String(checked));
});
