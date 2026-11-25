'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../topology/v3-decoder.js');
const {exportFamily, fileName} = require('../scripts/export-svg-family.js');

const FIX = path.join(__dirname, 'fixtures', 'exact');
const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(FIX, 'exact-v4.bin')))));
const nums = (d) => (d.match(/[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)/g) || []).map(t => (/[A-Za-z]/.test(t) ? t : Number(t)));

test('file names follow the pattern, with {Style} capitalised', () => {
  assert.equal(fileName('{name}_{Style}_{size}_WGHT{weight}.svg', {name: 'bell', style: 'filled', size: 24, weight: 700}),
    'bell_Filled_24_WGHT700.svg');
  assert.throws(() => fileName('{nope}.svg', {name: 'x'}), /unknown pattern field/);
});

test('exact masters are written unchanged; other weights are generated', () => {
  const files = exportFamily(model, {styles: 'filled', weights: '500,600,700', names: 'house'});
  const by = Object.fromEntries(files.map(f => [f.weight, f]));
  assert.equal(by[500].source, 'exact');
  assert.equal(by[700].source, 'exact');                  // house has a 700 master
  assert.equal(by[600].source, 'generated');
  const src = [...fs.readFileSync(path.join(FIX, 'house-filled.svg'), 'utf8').matchAll(/ d="([^"]+)"/g)].map(m => nums(m[1]));
  const out = [...by[500].svg.matchAll(/ d="([^"]+)"/g)].map(m => nums(m[1]));
  assert.deepEqual(out, src);
});

test('a style the icon does not have is skipped, not faked', () => {
  const files = exportFamily(model, {styles: 'outline,filled', weights: '500', names: 'heart'});
  assert.deepEqual(files.map(f => f.style), ['filled']);
});
