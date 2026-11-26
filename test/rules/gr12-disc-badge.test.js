'use strict';
// GR12 production-library badge convention: a disc in a corner with the mark knocked out.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const R = require('../../topology/renderer.js');
const MOD = require('../../topology/modifiers.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const sq = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
const ring = (x0, y0, x1, y1) => ({outer: sq(x0, y0, x1, y1), holes: [[[x0 + 2, y0 + 2], [x0 + 2, y1 - 2], [x1 - 2, y1 - 2], [x1 - 2, y0 + 2]]]});

test('GR12 disc: a 6u disc touching the bottom-right corner, knockout one base stroke around it', () => {
  const o = MOD.render({renderer: R, icon: M.icons.calendar, modifier: 'plus', overlayStyle: 'disc', size: 24});
  const g = o.geometry;
  assert.equal(g.kind, 'disc');
  assert.deepEqual([g.cx, g.cy, g.r], [18, 18, 6]);
  assert.equal(g.knockoutR, 6 + g.gap);
  assert.ok(g.arm > 3.5 && g.arm < 4.2, 'mark arm about 0.65 R');
  assert.deepEqual(o.bounds, [12, 12, 24, 24]);
  assert.match(o.svg, /<circle[^>]*r="6"[^>]*mask=/);
});

test('GR12 disc: the badge moves to the emptiest corner only when the bottom-right is full of ink', () => {
  // ink only in the bottom-right quadrant
  const heavy = {variants: {outline: {surfaces: [ring(11, 11, 23, 23)], critical: null}}};
  const moved = MOD.render({renderer: R, icon: heavy, modifier: 'plus', overlayStyle: 'disc', size: 24});
  assert.ok(moved.flags.some((f) => f.code === 'badge-moved'), 'moved away from the ink');
  assert.ok(!(moved.geometry.cx === 18 && moved.geometry.cy === 18));
  // a glyph that only touches the corner keeps the badge there
  const light = MOD.render({renderer: R, icon: M.icons.calendar, modifier: 'check', overlayStyle: 'disc', size: 24});
  assert.ok(!light.flags.some((f) => f.code === 'badge-moved'));
  const pinned = MOD.render({renderer: R, icon: heavy, modifier: 'plus', overlayStyle: 'disc', discCorner: 'br', size: 24});
  assert.equal(pinned.geometry.cx, 18);
});

test('GR12 slash: runs top-left to bottom-right unless that cut removes 2.4x the ink of the other', () => {
  let flipped = 0, n = 0;
  for (const name of ['bell', 'camera', 'eye', 'mic', 'wifi', 'video', 'cloud', 'bluetooth', 'map-pin', 'volume-2']) {
    if (!M.icons[name]) continue;
    n++;
    const o = MOD.render({renderer: R, icon: M.icons[name], modifier: 'slash', size: 24});
    if (o.flags.some((f) => f.code === 'slash-flipped')) flipped++;
  }
  assert.ok(n >= 8);
  assert.ok(flipped <= 1, `most slashes run top-left to bottom-right (${flipped} of ${n} flipped)`);
});
