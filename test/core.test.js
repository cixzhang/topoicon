'use strict';
// TopoCore (first-load runtime): the container parser v3-decoder builds on,
// and stored-path emission identical to the renderer's for exact masters.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const C = require('../topology/core.js');
const V3 = require('../topology/v3-decoder.js');
const R = require('../topology/renderer.js');

const FIX = path.join(__dirname, 'fixtures', 'exact');
const models = ['exact-v4.bin', 'axes-v4.bin'].map((f) => new Uint8Array(fs.readFileSync(path.join(FIX, f))));

test('v3-decoder parses with the core parser', () => {
  assert.equal(V3.parse, C.parse);
  for (const b of models) assert.deepEqual(V3.parse(b), C.parse(b));
});

test('core svg() is the renderer output for every exact master at its own coordinate', () => {
  let n = 0;
  for (const b of models) {
    const parsed = C.parse(b), decoded = V3.decodeModel(V3.parse(b));
    for (const [name, icon] of Object.entries(decoded.icons)) {
      for (const [key, v] of Object.entries(icon.variants)) {
        if (!v.exact || !v.exact.length) continue;
        const size = (v.axes && v.axes.size) || 24;
        for (const opts of [{}, {colors: {ink: '#123', secondary: 'red'}}, {title: 'A & <b>'}]) {
          const want = R.SVGIcon(Object.assign({icon, variant: key, size}, opts)).svg;
          assert.equal(C.svg(parsed.icons[name].variants[key], Object.assign({size}, opts)), want, `${name}/${key}`);
          n++;
        }
      }
    }
  }
  assert.ok(n >= 6, String(n));
});

test('a small exact master keeps its own grid; a variant without stored paths returns null', () => {
  const v = {exact: [{rule: 'nonzero', d: 'M2 2h16v16H2z'}], axes: {weight: 500, size: 20}};
  assert.match(C.svg(v), /viewBox="0 0 20 20" width="20" height="20"/);
  assert.equal(C.svg(v, {size: 20}), R.SVGIcon({icon: {variants: {'filled/20': Object.assign({surfaces: []}, v)}}, variant: 'filled/20', size: 20}).svg);
  assert.equal(C.svg({surfaces: [], morphs: [['weight', {delta: 0.25}]]}), null);
});
