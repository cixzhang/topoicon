'use strict';
// GR10 (roundness): fixture behavior and invariants over every shipped
// Lucide icon at roundness 0 / 0.5 / 1 and weight -0.25 / 0 / +0.25.
const test = require('node:test');
const assert = require('node:assert/strict');
const H = require('./harness');
const S = require('./gr10-sweep');
const R = H.R;

function rect(x0, y0, x1, y1) { return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]; }
function circle(cx, cy, r, n = 48) {
  const pts = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI;
    pts.push([cx + r * Math.cos(a), cy - r * Math.sin(a)]);
  }
  return pts;
}
// A square frame with sharp corners, a ring, and a dot.
function fixture(extra = {}) {
  return {
    critical: null,
    surfaces: [
      Object.assign({outer: rect(2, 2, 10, 10), holes: [rect(4, 4, 8, 8).reverse()]}, extra.frame || {}),
      Object.assign({outer: circle(17, 17, 5), holes: [circle(17, 17, 3).reverse()]}, extra.ring || {}),
      {outer: circle(17, 6, 1), holes: []},
    ],
  };
}
const icon = (m) => ({variants: {outline: m}});
const paths = (svg) => [...svg.matchAll(/ d="([^"]+)"/g)].map(m => m[1]).join('');

test('GR10: rounder fillets sharp corners; sharper squares off arcs', () => {
  const m = fixture();
  const drawn = R.SVGIcon({icon: icon(m)});
  const round = R.SVGIcon({icon: icon(m), roundness: 1});
  const sharp = R.SVGIcon({icon: icon(m), roundness: 0});
  assert.ok(round.roundChanged >= 8, `round changed ${round.roundChanged}`);
  // The ring's outer arcs square off; its counter keeps the one-stroke
  // wall where the guard holds it.
  assert.ok(sharp.roundChanged >= 4, `sharp changed ${sharp.roundChanged}`);
  assert.notEqual(round.svg, drawn.svg);
  assert.notEqual(sharp.svg, drawn.svg);
  // Sharper moves the ring toward its bounding square: more ink.
  const area = (r) => R._inkArea({surfaces: [{outer: H.loopsOfD(paths(r.svg))[2], holes: []}]});
  assert.ok(area(sharp) > area(drawn));
});

test('GR10: dots, round: false and role protected parts keep their loops', () => {
  const base = H.render(icon(fixture()), {});
  for (const [extra, label] of [[{frame: {round: false}, ring: {round: false}}, 'round: false'],
                                [{frame: {role: 'protected'}, ring: {role: 'protected'}}, 'role protected']]) {
    for (const r of [0, 1]) {
      const out = H.render(icon(fixture(extra)), {roundness: r});
      assert.equal(out.roundChanged, 0, `${label} roundness ${r}`);
      assert.deepEqual(out.loops, base.loops, `${label} roundness ${r}`);
    }
  }
  // The dot (last loop) never changes, while the other parts do.
  for (const r of [0, 1]) {
    const out = H.render(icon(fixture()), {roundness: r});
    assert.deepEqual(out.loops[out.loops.length - 1], base.loops[base.loops.length - 1]);
  }
  // A whole master tagged round: false is a logo: nothing changes.
  const logo = Object.assign(fixture(), {round: false});
  assert.equal(R.SVGIcon({icon: icon(logo), roundness: 0}).svg, R.SVGIcon({icon: icon(logo)}).svg);
});

test('GR10: a master at its authored roundness renders unchanged', () => {
  const squared = Object.assign(fixture(), {roundness: 0});
  const plain = R.SVGIcon({icon: icon(squared)}).svg;
  assert.equal(R.SVGIcon({icon: icon(squared), roundness: 0}).svg, plain);
  assert.notEqual(R.SVGIcon({icon: icon(squared), roundness: 1}).svg, plain);
  const res = S.once();
  assert.deepEqual(res.noop, [], 'Lucide at roundness 0.5 (unmarked masters are 0.5)');
});

test('GR10: roundness keeps every surface and hole of every Lucide icon', () => {
  const res = S.once();
  assert.ok(res.renders === res.icons * 9 && res.icons > 2000, `renders ${res.renders}`);
  assert.deepEqual(res.structure, []);
  assert.deepEqual(res.crossings, [], 'new crossings outside pre-existing pinch points');
});

test('GR10: roundness keeps every Lucide icon inside the 24x24 frame', () => {
  assert.deepEqual(S.once().overflow, []);
});

test('GR10: gaps and counters stay at least one stroke wide, or as wide as drawn', () => {
  assert.deepEqual(S.once().clearance, []);
});

test('GR10: --icon-roundness values parse to 0..1', () => {
  assert.equal(R.roundnessFromCSS(' 0.25 '), 0.25);
  assert.equal(R.roundnessFromCSS('2'), 1);
  assert.equal(R.roundnessFromCSS(-1), 0);
  assert.equal(R.roundnessFromCSS(''), undefined);
  assert.throws(() => R.SVGIcon({icon: icon(fixture()), roundness: NaN}), TypeError);
});
