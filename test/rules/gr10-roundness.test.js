'use strict';
// GR10 (roundness): the sharp side comes from authored anchors, the round
// side is generated. Fixture behavior, and invariants over every shipped
// Lucide icon at roundness 0 / 0.5 / 1 and weight -0.25 / 0 / +0.25.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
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

// Hand-made rounded-square ring and its square-corner sharp master
// (test/fixtures/gr10). Both have 9 points per corner.
function svgMaster(file) {
  const d = fs.readFileSync(path.join(__dirname, '..', 'fixtures', 'gr10', file), 'utf8')
    .match(/ d="([^"]+)"/)[1];
  const [outer, hole] = H.loopsOfD(d);
  return {critical: null, surfaces: [{outer, holes: [hole]}]};
}
function anchored(withSharp = true) {
  const drawn = svgMaster('rounded-square.svg');
  if (withSharp) drawn.anchors = [Object.assign(svgMaster('rounded-square-sharp.svg'), {axes: {roundness: 0}})];
  return icon(drawn);
}
const fixed = (loops) => loops.map(l => l.map(([x, y]) => [Math.round(x * 100) / 100, Math.round(y * 100) / 100]));

test('GR10: the authored sharp master renders exactly at roundness 0 (GR1)', () => {
  const out = H.render(anchored(), {roundness: 0});
  const sharp = svgMaster('rounded-square-sharp.svg');
  assert.equal(out.roundMode, 'anchor');
  assert.equal(out.roundFlag, null);
  assert.equal(out.svg, R.SVGIcon({icon: icon(sharp)}).svg);
  assert.deepEqual(out.loops, fixed([sharp.surfaces[0].outer, sharp.surfaces[0].holes[0]]));
});

test('GR10: values between the anchors blend the two masters', () => {
  const ink = (r) => {
    const loops = H.render(anchored(), {roundness: r}).loops;
    return R._loopArea(loops[0]) - R._loopArea(loops[1]);
  };
  const sharp = ink(0), drawn = ink(0.5);
  let last = sharp;
  for (const r of [0.125, 0.25, 0.375]) {
    const out = H.render(anchored(), {roundness: r});
    assert.equal(out.roundMode, 'blend', `roundness ${r}`);
    assert.equal(out.surfaces, 1); assert.equal(out.holes, 1);
    const a = ink(r);
    assert.ok(a < last && a > drawn, `roundness ${r}: ink ${a} between ${drawn} and ${last}`);
    last = a;
  }
  // The blend at the midpoint sits halfway between the anchors' ink.
  assert.ok(Math.abs(ink(0.25) - (sharp + drawn) / 2) < 0.15 * (sharp - drawn));
});

test('GR10: with no sharp master the sharp side changes nothing and flags it', () => {
  const plain = R.SVGIcon({icon: anchored(false)});
  for (const r of [0, 0.25]) {
    const out = R.SVGIcon({icon: anchored(false), roundness: r});
    assert.equal(out.svg, plain.svg);
    assert.equal(out.roundMode, 'none');
    assert.equal(out.roundFlag, 'needs an authored sharp master');
  }
  assert.ok(R.sharpFeatures(svgMaster('rounded-square.svg')) > 0, 'rounded corners need a sharp master');
  assert.equal(R.sharpFeatures(svgMaster('rounded-square-sharp.svg')), 0, 'square corners do not');
});

test('GR10: same structure with different points blends through the animator pairing', () => {
  const drawn = svgMaster('rounded-square.svg');
  const sharp = Object.assign(svgMaster('rounded-square-sharp.svg'), {axes: {roundness: 0}});
  const o = sharp.surfaces[0].outer;
  o.splice(5, 0, [(o[4][0] + o[5][0]) / 2, (o[4][1] + o[5][1]) / 2]); // one extra point
  drawn.anchors = [sharp];
  const out = H.render(icon(drawn), {roundness: 0.25});
  assert.equal(out.roundMode, 'blend');
  assert.equal(out.surfaces, 1); assert.equal(out.holes, 1);
  assert.equal(out.roundFlag, null);
});

test('GR10: masters of different structure snap to the nearer anchor', () => {
  const drawn = svgMaster('rounded-square.svg');
  const solid = {critical: null, axes: {roundness: 0}, surfaces: [{outer: svgMaster('rounded-square-sharp.svg').surfaces[0].outer, holes: []}]};
  drawn.anchors = [solid];
  const near0 = R.SVGIcon({icon: icon(drawn), roundness: 0.2});
  assert.equal(near0.roundMode, 'snap');
  assert.equal(near0.holes, 0);
  assert.equal(R.SVGIcon({icon: icon(drawn), roundness: 0.3}).svg, R.SVGIcon({icon: icon(drawn)}).svg);
});

test('GR10: rounder fillets hard corners', () => {
  const m = fixture();
  const drawn = R.SVGIcon({icon: icon(m)});
  const round = R.SVGIcon({icon: icon(m), roundness: 1});
  assert.equal(round.roundMode, 'generated');
  assert.ok(round.roundChanged >= 8, `round changed ${round.roundChanged}`);
  assert.notEqual(round.svg, drawn.svg);
});

test('GR10: dots, round: false and role protected parts keep their loops', () => {
  const base = H.render(icon(fixture()), {});
  for (const [extra, label] of [[{frame: {round: false}, ring: {round: false}}, 'round: false'],
                                [{frame: {role: 'protected'}, ring: {role: 'protected'}}, 'role protected']]) {
    const out = H.render(icon(fixture(extra)), {roundness: 1});
    assert.equal(out.roundChanged, 0, label);
    assert.deepEqual(out.loops, base.loops, label);
  }
  // The dot (last loop) never changes, while the frame does.
  const out = H.render(icon(fixture()), {roundness: 1});
  assert.notDeepEqual(out.loops[0], base.loops[0]);
  assert.deepEqual(out.loops[out.loops.length - 1], base.loops[base.loops.length - 1]);
  // A whole master tagged round: false is a logo: nothing changes.
  const logo = Object.assign(fixture(), {round: false});
  assert.equal(R.SVGIcon({icon: icon(logo), roundness: 0}).svg, R.SVGIcon({icon: icon(logo)}).svg);
});

test('GR10: a master at its authored roundness renders unchanged', () => {
  const squared = Object.assign(fixture(), {axes: {roundness: 0}});
  const plain = R.SVGIcon({icon: icon(squared)}).svg;
  assert.equal(R.SVGIcon({icon: icon(squared), roundness: 0}).svg, plain);
  assert.notEqual(R.SVGIcon({icon: icon(squared), roundness: 1}).svg, plain);
  const res = S.once();
  assert.deepEqual(res.noop, [], 'Lucide at roundness 0.5 (unmarked masters are 0.5)');
  assert.deepEqual(res.sharpChanged, [], 'Lucide has no sharp masters: roundness 0 renders as drawn');
});

test('GR10: rounding keeps every surface and hole of every Lucide icon', () => {
  const res = S.once();
  assert.ok(res.renders === res.icons * 9 && res.icons > 2000, `renders ${res.renders}`);
  assert.deepEqual(res.structure, []);
  assert.deepEqual(res.crossings, [], 'new crossings outside pre-existing pinch points');
});

test('GR10: rounding keeps every Lucide icon inside the 24x24 frame', () => {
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
