'use strict';
// GR5 filled mode: knockouts are the strokes of a filled glyph.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const R = require('../../topology/renderer.js');

const rect = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
const holeRect = (x0, y0, x1, y1) => [[x0, y0], [x0, y1], [x1, y1], [x1, y0]];
const loopArea = (l) => Math.abs(R._signedArea(l));
// A filled slab with a thin knockout bar, a dot knockout and a large counter.
const slab = {surfaces: [{outer: rect(2, 2, 22, 22), holes: [holeRect(5, 5, 19, 7), holeRect(5, 10, 7, 12), holeRect(10, 10, 19, 19)]}], critical: null};

test('GR5: hole roles in a filled glyph (knockout bar, dot knockout, counter)', () => {
  const rule = R._FILLED_RULE;
  assert.equal(R._holeRole(slab.surfaces[0].holes[0], rule), 'knockout');
  assert.equal(R._holeRole(slab.surfaces[0].holes[1], rule), 'dot');
  assert.equal(R._holeRole(slab.surfaces[0].holes[2], rule), 'counter');
  // a hole with a part inside it is a knockout ring
  assert.equal(R._holeRole(slab.surfaces[0].holes[2], rule, [[14, 14]]), 'knockout');
});

test('GR5: a heavier filled weight widens knockouts, keeps dot knockouts and grows the silhouette', () => {
  const heavy = R._offsetMaster(slab, 0.25, true, R._FILLED_RULE).master.surfaces[0];
  const base = slab.surfaces[0];
  assert.ok(loopArea(heavy.outer) > loopArea(base.outer), 'silhouette grows');
  assert.ok(loopArea(heavy.holes[0]) > loopArea(base.holes[0]), 'knockout bar widens');
  assert.ok(Math.abs(loopArea(heavy.holes[1]) - loopArea(base.holes[1])) < 1e-9, 'dot knockout keeps its size');
  assert.ok(loopArea(heavy.holes[2]) < loopArea(base.holes[2]), 'counter follows the silhouette');
  const light = R._offsetMaster(slab, -0.25, true, R._FILLED_RULE).master.surfaces[0];
  assert.ok(loopArea(light.holes[0]) < loopArea(base.holes[0]), 'a lighter weight narrows the knockout');
});

test('GR5: outline masters keep the old offset (no filled rule)', () => {
  const plain = R._offsetMaster(slab, 0.25, true).master.surfaces[0];
  assert.ok(loopArea(plain.holes[0]) < loopArea(slab.surfaces[0].holes[0]));
});

test('GR5: no feature disappears across weights at 24px (every Lucide variant)', () => {
  const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
  let n = 0;
  for (const name of Object.keys(M.icons)) {
    for (const v of Object.keys(M.icons[name].variants)) {
      const m = M.icons[name].variants[v];
      if (!m.surfaces) continue;
      const holes = m.surfaces.reduce((a, s) => a + s.holes.length, 0);
      for (const weight of [-0.25, 0.5]) {
        const r = R.SVGIcon({icon: M.icons[name], variant: v, weight, size: 24});
        n++;
        assert.equal(r.surfaces, m.surfaces.length, `${name} ${v} ${weight}: a part vanished`);
        assert.equal(r.holes, holes, `${name} ${v} ${weight}: a hole closed`);
      }
    }
  }
  assert.ok(n > 8000);
});
