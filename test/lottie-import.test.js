'use strict';
// GR11 Lottie import: compile to native CSS @keyframes, no player.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const L = require('../topology/lottie-import.js');

const FIX = path.join(__dirname, 'fixtures', 'lottie');
const load = (n) => JSON.parse(fs.readFileSync(path.join(FIX, n + '.json'), 'utf8'));
const NAMES = ['checkCircle', 'heart', 'loading', 'menu', 'playPause'];

test('GR11 import: every fixture compiles with nothing unsupported', () => {
  for (const n of NAMES) {
    const o = L.compile(load(n), {name: n});
    assert.deepEqual(o.report.unsupported, [], n);
    assert.ok(o.report.tracks > 0, `${n}: has animation tracks`);
    assert.match(o.css, /@keyframes/);
    assert.doesNotMatch(o.css, /(^|[;{])\s*d\s*:/, `${n}: never animates the d property`);
  }
});

test('GR11 import: trim paths become stroke-dasharray/offset on pathLength 100', () => {
  const o = L.compile(load('checkCircle'), {name: 'cc'});
  assert.match(o.svg, /pathLength="100"/);
  assert.match(o.css, /stroke-dasharray:/);
  assert.match(o.css, /stroke-dashoffset:/);
});

test('GR11 import: path morphs are topology frames or runtime keys, never CSS d', () => {
  const frames = L.compile(load('menu'), {name: 'm', morph: 'frames'});
  assert.equal(frames.report.morphTracks, 2);
  assert.ok(frames.morphs.every((m) => m.frames.length >= 2));
  assert.match(frames.css, /@property --f/);
  const runtime = L.compile(load('menu'), {name: 'm', morph: 'runtime'});
  assert.ok(runtime.morphs.every((m) => m.keys.length >= 2));
  const cache = {};
  const d1 = L._morphPathAt(runtime.morphs[0], 5, cache);
  assert.equal(L._morphPathAt(runtime.morphs[0], 5, cache), d1, 'cached');
  assert.equal(d1, frames.morphs[0].frames[5], 'both modes produce the same path');
});

test('GR11 import: reduced motion holds the rest frame; loop and duration are tokens', () => {
  const o = L.compile(load('heart'), {name: 'h'});
  assert.match(o.css, /prefers-reduced-motion: reduce\)\{\.tl-h \*\{animation:none!important\}/);
  assert.match(o.css, /var\(--icon-anim-iterations,1\)/, 'one iteration unless asked (Lottie defaults to no loop)');
  assert.match(o.css, /var\(--icon-anim-duration,0\.333s\)/);
});

test('GR11 import: colours are theme roles and stroke widths follow the weight scale', () => {
  const o = L.compile(load('heart'), {name: 'h'});
  assert.match(o.svg, /var\(--icon-ink, currentColor\)/);
  assert.match(o.svg, /var\(--icon-stroke-scale, 1\)/);
  assert.doesNotMatch(o.svg, /(fill|stroke)="var\(/, 'var() never in a presentation attribute');
});

test('GR11 import: accessibility is one labelled element, or hidden when decorative', () => {
  assert.match(L.compile(load('heart'), {name: 'h', title: 'Like'}).svg, /role="img" aria-label="Like"><title>Like<\/title>/);
  assert.match(L.compile(load('heart'), {name: 'h'}).svg, /aria-hidden="true"/);
});

test('GR11 import: a hold key and keys past the out point are sampled exactly', () => {
  const tm = load('checkCircle').layers[1].shapes[0].it.find((x) => x.ty === 'tm');
  assert.deepEqual(L._sample(tm.s, 8), [100]);
  assert.deepEqual(L._sample(tm.s, 9), [0], 'the value after a hold is the key\'s own');
  const menu = L.compile(load('menu'), {name: 'm'});
  const stops = [...menu.css.matchAll(/([\d.]+)%\{/g)].map((m) => +m[1]);
  assert.ok(stops.length && stops.every((v) => v >= 0 && v <= 100), 'no keyframe outside 0-100%');
});

test('GR11 import: unsupported features are reported with their handling', () => {
  const json = {fr: 30, ip: 0, op: 10, w: 24, h: 24, assets: [{id: 'i', p: 'data:image/png;base64,AA'}], layers: [
    {ty: 2, nm: 'img'}, {ty: 0, nm: 'pre', refId: 'x'}, {ty: 5, nm: 'text'},
    {ty: 4, nm: 'masked', hasMask: true, masksProperties: [{}], ks: {}, shapes: []},
    {ty: 4, nm: 'matte', tt: 1, ks: {}, shapes: []},
    {ty: 4, nm: 'remap', tm: {a: 0, k: 0}, ks: {}, shapes: []},
    {ty: 4, nm: 'expr', ks: {p: {a: 0, k: [0, 0], x: 'wiggle(1,2)'}}, shapes: [{ty: 'gr', it: [{ty: 'mm'}, {ty: 'rp'}, {ty: 'tr'}]}]}]};
  const features = L.compile(json, {name: 'x'}).report.unsupported.map((u) => u.feature);
  for (const f of ['image assets', 'image layer', 'precomp', 'text layer', 'mask', 'track matte', 'time remap', 'expression', 'merge paths', 'repeater']) {
    assert.ok(features.includes(f), f);
  }
});
