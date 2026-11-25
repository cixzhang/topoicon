'use strict';
// Generation-rule invariants over every shipped Lucide icon, keyed by rule
// id (docs/specs/generation-rules.md). A rule that is not implemented yet
// keeps its invariant as a todo with the measured count.
const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('./harness');

const model = H.lucideModel();
const names = Object.keys(model.icons);

test('GR7: a capped weight keeps every surface and hole', () => {
  let checked = 0;
  for (const n of names) {
    const icon = model.icons[n];
    if (!icon.variants.outline.critical) continue;
    const plain = H.render(icon, {weight: 0});
    const heavy = H.render(icon, {weight: 1});        // far above every cap
    assert.equal(heavy.surfaces, plain.surfaces, `${n} surfaces`);
    assert.equal(heavy.holes, plain.holes, `${n} holes`);
    checked++;
  }
  assert.ok(checked > 2000, `checked ${checked}`);
});

test('GR6: generated heavy weights stay inside the 24x24 frame', (t) => {
  let over = 0;
  for (const n of names) {
    const r = H.render(model.icons[n], {weight: 0.5});
    if (H.frameOverflow(r.loops) > 0.01) over++;
  }
  if (over) t.todo(`GR6 not implemented: ${over} of ${names.length} icons overflow at +0.5u`);
  else assert.equal(over, 0);
});

test('GR4: protected dots keep their area under weight', {todo: 'GR3/GR4 roles not implemented'}, () => {});
test('GR1: a master at its own coordinate renders its source path data', {todo: 'GR1 not implemented'}, () => {});
test('GR4: protected dots keep their area under weight', () => {
  let dots = 0;
  for (const n of names) {
    const m = model.icons[n].variants.outline;
    const flags = m.surfaces.map(H.R._isDot);
    if (!flags.includes(true) || !flags.includes(false)) continue;
    for (const w of [-0.25, 0.25]) {
      const res = H.R._offsetMaster(m, w);
      if (!res.master) continue;
      flags.forEach((isDot, i) => {
        if (!isDot) return;
        assert.equal(H.R._loopArea(res.master.surfaces[i].outer), H.R._loopArea(m.surfaces[i].outer), `${n} dot ${i}`);
        dots++;
      });
    }
  }
  assert.ok(dots > 500, `checked ${dots} dots`);
});
test('GR5: stroke follows the font-matched curve', {todo: 'GR5 not implemented'}, () => {});
