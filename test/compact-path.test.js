'use strict';
// The compact path writer must describe exactly the same 0.01u polygon.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));

// Parse "M x y l dx dy dx dy ... z" into absolute integer-hundredth loops.
function parseCompact(d) {
  const loops = [];
  for (const sub of d.split('z').filter(Boolean)) {
    const [mPart, lPart] = sub.slice(1).split('l');
    const nums = (t) => (t.match(/-?(?:\d+\.?\d*|\.\d+)/g) || []).map(v => Math.round(parseFloat(v) * 100));
    const [x0, y0] = nums(mPart);
    const pts = [[x0, y0]];
    const rel = nums(lPart || '');
    for (let k = 0; k < rel.length; k += 2) {
      const p = pts[pts.length - 1];
      pts.push([p[0] + rel[k], p[1] + rel[k + 1]]);
    }
    loops.push(pts);
  }
  return loops;
}

test('compact path data has the same 0.01u points as the master, in order', () => {
  const model = V3.decodeModel(V3.parse(new Uint8Array(
    fs.readFileSync(path.join(TOPO, 'model', 'heroicons-model-v3.bin')))));
  let points = 0;
  for (const icon of Object.values(model.icons)) {
    const master = icon.variants.outline;
    const d = R.SVGIcon({variant: 'outline', icon}).svg.match(/ d="([^"]+)"/)[1];
    const got = parseCompact(d);
    const want = [];
    for (const s of master.surfaces) for (const loop of [s.outer, ...s.holes]) {
      if (R._loopArea(loop) < 1e-6) continue;
      want.push(loop.map(p => [Math.round(p[0] * 100), Math.round(p[1] * 100)]));
    }
    assert.equal(got.length, want.length, 'loop count');
    got.forEach((poly, i) => {
      const dedup = want[i].filter((p, j, arr) => j === 0 || p[0] !== arr[j - 1][0] || p[1] !== arr[j - 1][1]);
      if (dedup.length > 1 && dedup[0].join() === dedup[dedup.length - 1].join()) dedup.pop();
      assert.deepEqual(poly, dedup, 'same 0.01u points in the same order');
      points += poly.length;
    });
  }
  assert.ok(points > 50000, `checked ${points} points`);
});

test('compact numbers round-trip: sign, leading dot and zero cases', () => {
  const icon = {variants: {outline: {critical: null, surfaces: [{
    outer: [[0, 0], [10.5, 0], [21, 0], [20.95, 10], [21, 20.1], [0.5, 20.1]],
    holes: []}]}}};
  const d = R.SVGIcon({variant: 'outline', icon}).svg.match(/ d="([^"]+)"/)[1];
  assert.equal(d, 'M0 0l10.5 0 10.5 0-.05 10 .05 10.1-20.5 0z');
  assert.deepEqual(parseCompact(d), [[[0, 0], [1050, 0], [2100, 0], [2095, 1000], [2100, 2010], [50, 2010]]]);
});

module.exports = {parseCompact};
