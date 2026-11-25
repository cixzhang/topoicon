'use strict';
// Iconographic roles from topology (topology/roles.js), checked on Lucide.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const RO = require('../../topology/roles.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const roles = (name) => RO.classify(M.icons[name].variants.outline, {stroke: 2}).summary;

test('roles: keyline shapes (circle, square, portrait, landscape)', () => {
  assert.equal(roles('circle').keyline, 'circle');
  assert.equal(roles('square').keyline, 'square');
  assert.equal(roles('smartphone').keyline, 'portrait');
  assert.equal(roles('battery').keyline, 'landscape');
});

test('roles: dots are small compact parts; a short stroke is not a dot', () => {
  assert.equal(roles('ellipsis').dots, 3);
  assert.equal(roles('grip-vertical').dots, 6);
  assert.equal(roles('info').dots, 1);
  assert.equal(roles('minus').dots, 0);
});

test('roles: terminals are stroke ends, with their cap style', () => {
  assert.equal(roles('minus').terminals, 2);
  assert.equal(roles('check').terminals, 2);
  assert.equal(roles('link').terminals, 4);
  const caps = RO.classify(M.icons.minus.variants.outline, {stroke: 2}).surfaces[0].terminals.map((t) => t.cap);
  assert.deepEqual(caps, ['round', 'round']);
});

test('roles: counters are enclosed holes; apertures are near-closed openings', () => {
  assert.equal(roles('mail').counters, 2);
  assert.equal(roles('circle').counters, 1);
  assert.equal(roles('link').apertures, 2);
  assert.equal(roles('lock-open').apertures, 1);
  assert.equal(roles('square').apertures, 0);
});

test('roles: the live area is the ink bounds and its padding to the frame', () => {
  const c = RO.classify(M.icons.smartphone.variants.outline, {stroke: 2});
  const p = c.liveArea.padding;
  for (const side of ['left', 'top', 'right', 'bottom']) assert.ok(p[side] >= 0 && p[side] < 12, side);
  assert.ok(p.left > p.top, 'a portrait glyph has more side padding');
});
