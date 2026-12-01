'use strict';
// GR8 fill morph with a per-glyph strategy.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const F = require(path.join(__dirname, '..', 'topology', 'fill-morph.js'));
const TV = require(path.join(__dirname, '..', 'topology', 'variant-build.js'));

// a frame with a window, and a small square inside the window
const FRAME = [{ rule: 'nonzero', d: 'M2 2h20v20H2zM6 6v12h12V6zm4 4h4v4h-4z' }];
// a ring with a thin slot (a knockout line) and a wide window
const SLOT = [{ rule: 'nonzero', d: 'M2 2h20v20H2zM6 6v6h12V6zM6 15v1h12v-1z' }];

test('holes are listed with stable ids, area, width and what sits inside them', () => {
  const hs = F.holes(FRAME);
  assert.equal(hs.length, 1);
  assert.deepEqual([hs[0].id, hs[0].area, hs[0].width, hs[0].inner], [1, 144, 6, [2]]);
});

test('filling a hole removes its contour; a part inside it becomes a knockout; numbers stay in place', () => {
  const out = F.fill(FRAME, { mask: 2 });
  assert.equal(out[0].rule, 'evenodd');
  assert.equal(out[0].d, 'M2 2h20v20H2zM6 6m4 4h4v4h-4z');
  assert.deepEqual(F.fill(FRAME, { mask: 0 }), FRAME, 'mask 0 leaves the drawing as it is');
});

test('default rule: wide holes fill, thin slots (knockout lines) stay open; the width is a parameter', () => {
  const hs = F.holes(SLOT);
  const wide = hs.find((h) => h.area > 50).id, thin = hs.find((h) => h.area < 50).id;
  assert.deepEqual(F.defaultFill(hs), [wide]);
  assert.deepEqual(F.defaultFill(hs, { fillMinWidth: 0.1 }).sort(), [wide, thin].sort());
  assert.equal(F.PARAMS.fillMinWidth.default, 1.6);
});

test('materialize builds a filled anchor from the outline anchor with the fill morph', () => {
  const icon = { variants: { outline: { exact: FRAME }, filled: { morphs: [['fill', { mask: 2 }]] }, 'filled@700': undefined } };
  delete icon.variants['filled@700'];
  const f = TV.materialize(icon, { style: 'filled', weight: 500 });
  assert.equal(f.paths[0].d, 'M2 2h20v20H2zM6 6m4 4h4v4h-4z');
  // heavier filled weights start from the filled anchor
  const f7 = TV.materialize(icon, { style: 'filled', weight: 700 });
  assert.equal(f7.source, 'generated-default');
});
