'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const A = require(path.join(__dirname, '..', '..', 'topology', 'axes.js'));

const battery = {name: 'battery', axes: {level: {min: 0, max: 1, default: 1, anchors: [0, 0.1, 0.25, 0.5, 0.75, 1], label: 'Battery {percent}'}}};
const stepped = {name: 'battery', axes: {level: Object.assign({}, battery.axes.level, {snap: 'anchors'})}};
const bell = {name: 'bell', axes: {}};

test('GR15: a declared axis becomes a CSS custom property and an accessible label', () => {
  const r = A.resolve(battery, {icon: battery, level: 0.6}, {dev: false});
  assert.deepEqual(r.style, {'--icon-level': '0.6'});
  assert.equal(r.label, 'Battery 60%');
});

test('GR15: values clamp to the axis range; the default applies when unset', () => {
  assert.equal(A.resolve(battery, {level: 3}, {dev: false}).values.level, 1);
  assert.equal(A.resolve(battery, {}, {dev: false}).values.level, 1);
});

test('GR15: snap "anchors" rounds to the nearest shipped step', () => {
  assert.equal(A.resolve(stepped, {level: 0.6}, {dev: false}).values.level, 0.5);
});

test('GR15: an undeclared axis is ignored with a warning (untyped JS)', () => {
  const r = A.resolve(bell, {icon: bell, level: 0.6}, {dev: false});
  assert.deepEqual(r.style, {});
  assert.deepEqual(r.warnings, ['bell has no "level" axis; ignored']);
});

const fs = require('node:fs');
const V3 = require(path.join(__dirname, '..', '..', 'topology', 'v3-decoder.js'));
const FIXTURE = path.join(__dirname, '..', 'fixtures', 'exact', 'axes-v4.bin');

test('GR15: axis metadata travels in the glyph file (eager and lazy decode)', () => {
  const bytes = new Uint8Array(fs.readFileSync(FIXTURE));
  for (const lazy of [false, true]) {
    const m = V3.decodeModel(V3.parse(bytes), {lazy});
    assert.deepEqual(m.icons.house.axes, {level: {min: 0, max: 1, default: 1, anchors: [0, 0.5, 1], label: 'House {percent}'}});
    assert.equal(m.icons.heart.axes, undefined);
  }
});
