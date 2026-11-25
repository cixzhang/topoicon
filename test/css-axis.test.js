'use strict';
// Contract tests for topology/css-axis.js (CSS-driven author axis).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const V3 = require(path.join(TOPO, 'v3-decoder.js'));
const CSSAxis = require(path.join(TOPO, 'css-axis.js'));

const bytes = fs.readFileSync(path.join(TOPO, 'model', 'lucide-model-v3.bin'));
const lucide = V3.decodeModel(V3.parse(new Uint8Array(bytes)));
const outline = (name) => lucide.icons[name].variants.outline;
const commands = (d) => d.replace(/[^MLZ]/g, '');

test('every stop has the same command list, so CSS can interpolate d', () => {
  const axis = CSSAxis.axisCSS({ axis: 'state', from: outline('toggle-left'),
    to: outline('toggle-right'), selector: '.t' });
  assert.equal(axis.ds.length, 5);
  for (const d of axis.ds) assert.equal(commands(d), commands(axis.ds[0]));
  assert.notEqual(axis.ds[0], axis.ds[4]);
  assert.equal(axis.property, '--icon-state');
});

test('CSS registers the axis, selects stops, and honours reduced motion', () => {
  const { css } = CSSAxis.axisCSS({ axis: 'state', from: outline('toggle-left'),
    to: outline('toggle-right'), selector: '.t' });
  assert.match(css, /@property --icon-state \{/);
  assert.match(css, /@container style\(--icon-state >= 0\.88\)/);
  assert.match(css, /@container style\(--icon-state: 1\)/);
  assert.match(css, /transition: d /);
  assert.match(css, /prefers-reduced-motion: reduce\) \{\n {2}\.t path \{ transition: none; \}/);
  assert.doesNotMatch(css, /javascript|url\(/i);
});

test('a pair with a different signature is refused (use a discrete swap)', () => {
  assert.throws(() => CSSAxis.axisCSS({ axis: 'state', from: outline('lock'),
    to: outline('lock-open'), selector: '.t' }), /same signature/);
});

test('axis names and stops are validated', () => {
  const base = { from: outline('toggle-left'), to: outline('toggle-right'), selector: '.t' };
  assert.throws(() => CSSAxis.axisCSS({ ...base, axis: 'x;}body{' }), TypeError);
  assert.throws(() => CSSAxis.axisCSS({ ...base, axis: 'state', stops: [0, 0.5] }), TypeError);
  assert.throws(() => CSSAxis.axisCSS({ ...base, axis: 'state', stops: [0, 0.6, 0.4, 1] }), TypeError);
});
