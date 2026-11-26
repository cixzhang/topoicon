'use strict';
// GR13 colour roles chosen from the iconographic roles (topology/color-roles.js).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const C = require('../../topology/color-roles.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const roles = (n) => C.assign(M.icons[n].variants.outline, {stroke: 2});

// The demo's former hand tags (surface indexes that are secondary).
const HAND = {'circle-dot': [1], 'bell-dot': [1], 'user-plus': [2], 'cloud-rain': [1, 2, 3], 'battery-medium': [1, 2], 'map-pin': [1],
  'message-circle-plus': [1], 'calendar-plus': [1], 'folder-check': [1], 'mail-check': [1], 'shield-check': [1], 'lock-keyhole': [1]};

test('GR13: the classifier reproduces the 12 hand-tagged glyphs', () => {
  for (const [n, idx] of Object.entries(HAND)) {
    const want = M.icons[n].variants.outline.surfaces.map((s, i) => (idx.includes(i) ? 'secondary' : 'primary'));
    assert.deepEqual(roles(n).roles, want, n);
  }
});

test('GR13: modifiers and interior marks are secondary on glyphs it was not tuned on', () => {
  for (const n of ['bell-plus', 'user-check', 'folder-plus', 'calendar-check', 'mail-plus', 'circle-check', 'file-check', 'heart-plus', 'house-plus', 'shield-alert', 'badge-check', 'message-square-plus']) {
    const r = roles(n);
    assert.equal(r.roles[0] === 'primary' || r.roles.indexOf('primary') >= 0, true, n);
    assert.ok(r.roles.includes('secondary'), `${n}: has a secondary part`);
    assert.ok(!r.ambiguous, n);
  }
});

const sq = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];

test('GR13: two parts of comparable mass stay one colour and are flagged', () => {
  const r = C.assign({surfaces: [{outer: sq(2, 2, 11, 22), holes: []}, {outer: sq(13, 2, 22, 22), holes: []}]}, {stroke: 2});
  assert.deepEqual(r.roles, ['primary', 'primary']);
  assert.ok(r.ambiguous);
});

test('GR13: an authored role always wins', () => {
  const r = C.assign(M.icons['circle-dot'].variants.outline, {stroke: 2, authored: ['secondary', 'primary']});
  assert.deepEqual(r.roles, ['secondary', 'primary']);
});

test('GR13: a filled glyph whose mark is a knockout paints the knockout', () => {
  const check = [[7, 12], [10, 15], [17, 8], [18, 9], [10, 17], [6, 13]];
  const disc = {surfaces: [{outer: sq(2, 2, 22, 22), holes: [check]}]};
  const r = C.assign(disc, {stroke: 2, filled: true});
  assert.deepEqual(r.knockouts, [{surface: 0, hole: 0}]);
  assert.deepEqual(C.assign(disc, {stroke: 2}).knockouts, [], 'outline glyphs have no knockout marks');
});
