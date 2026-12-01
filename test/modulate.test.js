'use strict';
// GR17 weight modulation, point deltas and variant materialization.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const M = require(path.join(TOPO, 'modulate.js'));
const TV = require(path.join(TOPO, 'variant-build.js'));

const RING = [{ rule: 'nonzero', d: 'M4 4H20V20H4Z M8 8V16H16V8Z' }];
const DISC = [{ rule: 'nonzero', d: 'M12 6a6 6 0 1 1 0 12a6 6 0 1 1 0-12z' }];
const CUBIC_DISC = [{ rule: 'nonzero', d: 'M12 6c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6 2.69-6 6-6z' }];
const EDGE = [{ rule: 'nonzero', d: 'M0 8H10V16H0Z' }];

function nums(d) { return (d.match(/-?\d*\.?\d+/g) || []).map(Number); }
function letters(d) { return d.replace(/[^A-Za-z]/g, ''); }
test('parameters: defaults come from the declaration; unknown names are refused; values are clamped', () => {
  const p = M.resolveParams();
  for (const k of Object.keys(M.PARAMS)) assert.equal(p[k], M.PARAMS[k].default, k);
  assert.throws(() => M.resolveParams({ nope: 1 }), /unknown/);
  assert.equal(M.resolveParams({ miterCap: 99 }).miterCap, M.PARAMS.miterCap.max);
  assert.equal(M.resolveParams({ miterCap: 3 }, { miterCap: 4 }).miterCap, 4, 'later levels win (set < glyph < theme)');
  assert.equal(M.deltaForWeight(700), (700 - 500) / 100 * M.PARAMS.strokePer100.default / 2);
});

test('delta 0 returns the anchor unchanged', () => {
  for (const paths of [RING, DISC, CUBIC_DISC]) {
    const out = M.weight(paths, 0);
    assert.deepEqual(nums(out[0].d), nums(paths[0].d));
    assert.deepEqual(M.parse(out[0].d).map((s) => s.letter), M.parse(paths[0].d).map((s) => s.letter));
  }
});

test('point structure is preserved: same commands and number count at any delta', () => {
  for (const paths of [RING, DISC, CUBIC_DISC]) {
    for (const d of [-0.25, 0.125, 0.5]) {
      const out = M.weight(paths, d);
      assert.deepEqual(M.parse(out[0].d).map((s) => s.letter), M.parse(paths[0].d).map((s) => s.letter));
      assert.equal(nums(out[0].d).length, nums(paths[0].d).length);
    }
  }
});

test('a stroke ring widens by delta on each side (outer grows, hole shrinks)', () => {
  const d = 0.5, out = M.weight(RING, d, M.resolveParams({ frameLock: 0 }))[0].d;
  // outer 16x16 -> 17x17, hole 8x8 -> 7x7
  assert.ok(out.includes('M3.5 3.5'), out);
  assert.ok(out.includes('M8.5 8.5'), out);
});

test('arcs and cubic circles keep their shape: the radius changes by delta', () => {
  const arc = M.weight(DISC, 1)[0].d;
  assert.ok(arc.startsWith('M12 5a7 7'), arc);
  const cub = M.weight(CUBIC_DISC, 1)[0].d;
  const n = nums(cub);
  assert.deepEqual(n.slice(0, 2), [12, 5]);
  // handle of a quarter circle of radius 7: 0.5523 x 7
  assert.ok(Math.abs(n[2] - 0.5517 * 7) < 0.05, cub);   // relative handle of a quarter circle, radius 7
});

test('GR6 frame lock: a point on the frame does not move outward', () => {
  const locked = M.weight(EDGE, 0.5)[0].d, free = M.weight(EDGE, 0.5, M.resolveParams({ frameLock: 0 }))[0].d;
  assert.ok(locked.startsWith('M0 7.5'), locked);
  assert.ok(free.startsWith('M-0.5 7.5'), free);
});

test('prepare once, apply many: same result as weight()', () => {
  const prep = M.prepare(CUBIC_DISC);
  for (const d of [-0.3, 0.2]) assert.deepEqual(M.apply(prep, d), M.weight(CUBIC_DISC, d));
});

test('materialize: drawn path, set-default morph, per-variant morph, and the style anchor chain', () => {
  const icon = { variants: {
    outline: { exact: CUBIC_DISC },
    'outline@300': { exact: RING },
    'outline@700': { morphs: [['weight', { delta: 0.2 }]] },
    filled: { exact: DISC },
  } };
  assert.equal(TV.materialize(icon, { style: 'outline', weight: 300 }).source, 'drawn');
  assert.deepEqual(TV.materialize(icon, { style: 'outline', weight: 400 }).paths, M.weight(CUBIC_DISC, M.deltaForWeight(400)));
  assert.deepEqual(TV.materialize(icon, { style: 'outline', weight: 700 }).paths, M.weight(CUBIC_DISC, 0.2));
  assert.deepEqual(TV.materialize(icon, { style: 'filled', weight: 600 }).paths, M.weight(DISC, M.deltaForWeight(600)));
  assert.equal(TV.materialize(icon, { style: 'filled', weight: 600 }).source, 'generated-default');
});
