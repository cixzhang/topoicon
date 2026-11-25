'use strict';
// GR10 sharp draft: square only the arcs the roles call corners.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../../topology/v3-decoder.js');
const RO = require('../../topology/roles.js');
const SD = require('../../topology/sharp-draft.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const outline = (n) => M.icons[n].variants.outline;
const moved = (a, b) => a.surfaces.reduce((m, s, i) => Math.max(m, ...s.outer.map((p, j) => Math.hypot(p[0] - b.surfaces[i].outer[j][0], p[1] - b.surfaces[i].outer[j][1]))), 0);

test('GR10: a rounded square gets square corners', () => {
  const kinds = RO.classify(outline('square'), {stroke: 2}).surfaces[0].arcs[0].map((a) => a.kind);
  assert.deepEqual(kinds, ['corner', 'corner', 'corner', 'corner']);
  assert.ok(moved(SD.draft(outline('square')), outline('square')) > 0.3);
});

test('GR10: intrinsic arcs keep their curvature (a circle, a shackle)', () => {
  assert.equal(moved(SD.draft(outline('circle')), outline('circle')), 0);
  // the shackle (everything above the body) does not move when the body squares
  const m = outline('lock-open'), d = SD.draft(m, 1);
  const top = m.surfaces[0].outer.map((p, j) => [p, d.surfaces[0].outer[j]]).filter(([p]) => p[1] < 9);
  assert.ok(top.length > 10);
  assert.equal(Math.max(...top.map(([p, q]) => Math.hypot(p[0] - q[0], p[1] - q[1]))), 0);
});

test('GR10: the draft keeps structure and the frame, and k = 0 changes nothing', () => {
  for (const n of ['square', 'lock', 'lock-open', 'folder', 'calendar', 'clock', 'message-circle', 'credit-card']) {
    const m = outline(n), d = SD.draft(m, 1);
    assert.equal(d.surfaces.length, m.surfaces.length, n);
    d.surfaces.forEach((s, i) => assert.equal(s.holes.length, m.surfaces[i].holes.length, n));
    for (const s of d.surfaces) for (const p of s.outer) assert.ok(p[0] >= -1e-6 && p[0] <= 24 && p[1] >= -1e-6 && p[1] <= 24, n);
    assert.equal(moved(SD.draft(m, 0), m), 0, n);
  }
});
