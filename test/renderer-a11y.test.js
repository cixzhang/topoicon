'use strict';
// Accessibility and color defaults of the emitted <svg>.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));
const model = V3.decodeModel(V3.parse(new Uint8Array(
  fs.readFileSync(path.join(TOPO, 'model', 'heroicons-model-v3.bin')))));
const icon = model.icons['academic-cap'];

test('ink defaults to currentColor', () => {
  const r = R.SVGIcon({variant: 'outline', icon});
  assert.match(r.svg, /<path[^>]*fill="currentColor"/);
  assert.doesNotMatch(r.svg, /#111111/);
});

test('an explicit ink still wins', () => {
  const r = R.SVGIcon({variant: 'outline', icon, colors: {ink: '#ff0000'}});
  assert.match(r.svg, /fill="#ff0000"/);
});

test('an icon without a title is decorative', () => {
  const r = R.SVGIcon({variant: 'outline', icon});
  assert.match(r.svg, /^<svg[^>]*aria-hidden="true"[^>]*focusable="false"/);
  assert.doesNotMatch(r.svg, /role="img"/);
});

test('a title names the icon and is escaped', () => {
  const r = R.SVGIcon({variant: 'outline', icon, title: 'Grad <cap> & gown'});
  assert.match(r.svg, /^<svg[^>]*role="img"><title>Grad &lt;cap&gt; &amp; gown<\/title>/);
  assert.doesNotMatch(r.svg, /aria-hidden/);
});
