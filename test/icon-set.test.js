'use strict';
// Icon sets own the axes: an axis is a typed function (value, glyph) -> {transforms, deltas}.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../topology/v3-decoder.js');
const R = require('../topology/renderer.js');
const P = require('../topology/pixel.js');
const S = require('../topology/icon-set.js');

const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(__dirname, '..', 'topology', 'model', 'lucide-model-v3.bin')))), {lazy: true});
const opts = {renderer: R, pixel: P};
const bell = M.icons.bell;
// A glyph with a drawn master at 700: the set's weight axis returns it as a delta.
const drawn = R._offsetMaster(bell.variants.outline, 0.3).master;
const bellWithMaster = {name: 'bell', variants: Object.assign({}, bell.variants, {'outline@700': Object.assign({}, drawn, {axes: {weight: 700}})})};

test('an axis is a function of its value that returns transforms and deltas', () => {
  const r = S.render(S.standard, bell, {weight: 700}, opts);
  const w = r.plan.find((p) => p.axis === 'weight');
  assert.equal(w.value, 700);
  assert.equal(w.transforms[0].name, 'offset');
  assert.ok(w.transforms[0].delta > 0);
});

test('the standard set uses a drawn master at its value as a delta; the mono set generates instead', () => {
  const std = S.render(S.standard, bellWithMaster, {weight: 700}, opts);
  assert.equal(std.variant, 'outline@700');
  assert.deepEqual(std.plan.find((p) => p.axis === 'weight').deltas, [{variant: 'outline@700'}]);
  const mono = S.render(S.mono, bellWithMaster, {weight: 700}, opts);
  assert.equal(mono.variant, 'outline');
  assert.equal(mono.plan.find((p) => p.axis === 'weight').deltas.length, 0);
});

test('swapping the weight axis changes the output, and the base glyph is untouched', () => {
  const before = JSON.stringify(bell.variants.outline.surfaces);
  const a = S.render(S.standard, bell, {weight: 700}, opts).svg;
  const b = S.render(S.mono, bell, {weight: 700}, opts).svg;
  assert.notEqual(a, b);
  assert.equal(JSON.stringify(bell.variants.outline.surfaces), before);
  assert.equal(S.mono.name, 'mono');
});

test('each set declares its value types: standard weight snaps to 300..700, mono takes 100..900', () => {
  const std = S.render(S.standard, bell, {weight: 680}, opts);
  assert.equal(std.plan.find((p) => p.axis === 'weight').value, 700);
  assert.ok(std.warnings.some((w) => /not one of/.test(w)));
  const mono = S.render(S.mono, bell, {weight: 900}, opts);
  assert.equal(mono.plan.find((p) => p.axis === 'weight').value, 900);
  const clamped = S.render(S.mono, bell, {weight: 1200}, opts);
  assert.equal(clamped.plan.find((p) => p.axis === 'weight').value, 900);
});

test('a theme can swap one axis implementation with withAxis', () => {
  const heavyRound = S.withAxis(S.standard, 'roundness', {type: 'number', min: 0, max: 1, default: 1,
    apply: (r) => ({transforms: [{name: 'round', roundness: r}]})}, 'brand');
  const r = S.render(heavyRound, bell, {}, opts);
  assert.equal(r.plan.find((p) => p.axis === 'roundness').value, 1);
  assert.equal(heavyRound.name, 'brand');
  assert.equal(S.standard.axes.roundness.default, 0.5, 'the original set is unchanged');
});

test('pixel grid is an axis too; unknown props are ignored with a warning', () => {
  const r = S.render(S.standard, bell, {pixelGrid: 12, level: 0.5}, opts);
  assert.match(r.svg, /crispEdges/);
  assert.ok(r.warnings.some((w) => /no "level" axis/.test(w)));
});

test('a glyph can add its own deltas at given axis values', () => {
  const g = Object.assign({}, bellWithMaster, {deltas: {'weight=600': 'outline@700'}});
  assert.equal(S.render(S.standard, g, {weight: 600}, opts).variant, 'outline@700');
});
