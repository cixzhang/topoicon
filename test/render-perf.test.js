'use strict';
// Render performance changes keep output identical (or document why not).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const R = require('../topology/renderer.js');
const V3 = require('../topology/v3-decoder.js');
const C = require('../topology/icon-cache.js');

const bytes = new Uint8Array(fs.readFileSync(path.join(__dirname, '..', 'topology', 'model', 'lucide-model-v3.bin')));

function cross(a, b, c, d) {
  const o = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  return ((o(a, b, c) > 0) !== (o(a, b, d) > 0)) && ((o(c, d, a) > 0) !== (o(c, d, b) > 0));
}
function brute(l) {
  const n = l.length;
  if (n < 4) return false;
  for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) {
    if (i === 0 && j === n - 1) continue;
    const a = l[i], b = l[(i + 1) % n], c = l[j], d = l[(j + 1) % n];
    // bounding boxes must overlap for a real crossing (excludes collinear float noise)
    if (Math.max(a[0], b[0]) < Math.min(c[0], d[0]) || Math.max(c[0], d[0]) < Math.min(a[0], b[0])) continue;
    if (Math.max(a[1], b[1]) < Math.min(c[1], d[1]) || Math.max(c[1], d[1]) < Math.min(a[1], b[1])) continue;
    if (cross(a, b, c, d)) return true;
  }
  return false;
}

test('the sweep self-intersection test agrees with the all-pairs test', () => {
  let seed = 7;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  for (let t = 0; t < 5000; t++) {
    const n = 4 + Math.floor(rnd() * 14), loop = [];
    for (let i = 0; i < n; i++) loop.push([rnd() * 24, rnd() * 24]);
    assert.equal(R._loopSelfIntersects(loop), brute(loop), JSON.stringify(loop));
  }
});

test('lazy decode lists every icon and decodes one only when read', () => {
  const eager = V3.decodeModel(V3.parse(bytes));
  const lazy = V3.decodeModel(V3.parse(bytes), {lazy: true});
  assert.deepEqual(Object.keys(lazy.icons), Object.keys(eager.icons));
  for (const name of ['bell', 'heart', 'house']) {
    assert.equal(R.SVGIcon({icon: lazy.icons[name], variant: 'outline', weight: 0.25}).svg,
                 R.SVGIcon({icon: eager.icons[name], variant: 'outline', weight: 0.25}).svg);
  }
});

test('the shared cache returns the same result for repeat instances and evicts LRU', () => {
  const m = V3.decodeModel(V3.parse(bytes), {lazy: true});
  const cache = C.create({renderer: R, max: 2});
  const a = cache.render({icon: m.icons.bell, variant: 'outline', weight: 0.25, size: 16});
  const b = cache.render({icon: m.icons.bell, variant: 'outline', weight: 0.2504, size: 16});   // same 0.001u bucket
  assert.equal(a, b);
  assert.equal(a.svg, R.SVGIcon({icon: m.icons.bell, variant: 'outline', weight: 0.25, size: 16}).svg);
  cache.render({icon: m.icons.heart, variant: 'outline'});
  cache.render({icon: m.icons.house, variant: 'outline'});
  assert.deepEqual(cache.stats(), {size: 2, max: 2, hits: 1, misses: 3, evictions: 1});
  cache.setTheme('dark');
  assert.equal(cache.stats().size, 0);
});

test('a module-level singleton is shared by every caller', () => {
  assert.equal(require('../topology/icon-cache.js').shared, C.shared);
});

test('warm builds uncached requests ahead, then renders hit the cache', async () => {
  const m = V3.decodeModel(V3.parse(bytes), {lazy: true});
  const cache = C.create({renderer: R});
  cache.render({icon: m.icons.bell, variant: 'outline', weight: 0.25});
  const reqs = ['bell', 'heart', 'house', 'heart'].map((n) => ({icon: m.icons[n], variant: 'outline', weight: 0.25}));
  const built = await cache.warm(reqs, {schedule: (fn) => fn()}).done;
  assert.equal(built, 2, 'bell was cached and heart repeats');
  const before = cache.stats().hits;
  for (const r of reqs) cache.render(r);
  assert.equal(cache.stats().hits - before, 4);
  assert.equal(cache.render(reqs[1]).svg, R.SVGIcon(reqs[1]).svg);
});

test('warm yields after each slice of at most budgetMs', async () => {
  const fake = {render: () => ({svg: ''}), SVGIcon: () => ({svg: ''})};
  const cache = C.create({renderer: fake});
  let clock = 0;
  const slices = [];
  let current = 0;
  const reqs = []; for (let i = 0; i < 10; i++) reqs.push({icon: {}, weight: i});
  fake.SVGIcon = () => { clock += 1; current++; return {svg: ''}; };
  const built = await cache.warm(reqs, {budgetMs: 3, now: () => clock,
    schedule: (fn) => { if (current) slices.push(current); current = 0; fn(); }}).done;
  slices.push(current);
  assert.equal(built, 10);
  assert.deepEqual(slices, [3, 3, 3, 1]);
});

test('a cancelled warm builds nothing more', async () => {
  const cache = C.create({renderer: {SVGIcon: () => ({svg: ''})}});
  const reqs = []; for (let i = 0; i < 5; i++) reqs.push({icon: {}, weight: i});
  let next = null;
  const w = cache.warm(reqs, {budgetMs: 0, schedule: (fn) => { next = fn; }});
  next(); w.cancel(); next();
  assert.equal(await w.done, 1);
  assert.equal(cache.stats().size, 1);
});

test('resampling with a precomputed length table gives bit-identical points', () => {
  let seed = 11;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  for (let t = 0; t < 500; t++) {
    const poly = []; const n = 3 + Math.floor(rnd() * 60);
    for (let i = 0; i < n; i++) poly.push([rnd() * 24, rnd() * 24]);
    const lens = poly.map((a, i) => { const b = poly[(i + 1) % n]; return Math.hypot(b[0] - a[0], b[1] - a[1]); });
    const total = lens.reduce((a, b) => a + b, 0);
    for (let k = 0; k < 20; k++) {
      const s = (rnd() * 3 - 1) * total;
      const a = V3._pointOnPoly(poly, s), b = V3._pointOnPoly(poly, s, lens, total);
      assert.ok(Object.is(a[0], b[0]) && Object.is(a[1], b[1]), JSON.stringify({poly, s}));
    }
  }
});

test('decoded loops are unchanged by decoder speedups (every 5th Lucide icon)', () => {
  // Golden hash of the decoder output for the shipped Lucide model. A
  // decoder speedup must keep it; a model rebuild or a deliberate change to
  // decoded geometry updates it (last: Lucide rebuilt with round circles).
  const crypto = require('node:crypto');
  const m = V3.decodeModel(V3.parse(bytes), {lazy: true});
  const names = Object.keys(m.icons).filter((_, i) => i % 5 === 0);
  const h = crypto.createHash('sha256');
  for (const n of names) h.update(n + JSON.stringify(m.icons[n]));
  assert.equal(h.digest('hex'), '36fd0bf53feb8127c7af0d5ce56e3e086613bcdc2a7d9f79cb9afaeb3c338d03');
});

test('the first-crossing sweep finds the same pair as scanning every pair in order', () => {
  let seed = 5;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const first = (l) => {
    const n = l.length;
    for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue;
      const a = l[i], b = l[(i + 1) % n], c = l[j], d = l[(j + 1) % n];
      if (Math.max(a[0], b[0]) < Math.min(c[0], d[0]) || Math.max(c[0], d[0]) < Math.min(a[0], b[0])) continue;
      if (Math.max(a[1], b[1]) < Math.min(c[1], d[1]) || Math.max(c[1], d[1]) < Math.min(a[1], b[1])) continue;
      if (cross(a, b, c, d)) return {i, j};
    }
    return null;
  };
  for (let t = 0; t < 5000; t++) {
    const n = 4 + Math.floor(rnd() * 20), loop = [];
    for (let i = 0; i < n; i++) loop.push([rnd() * 24, rnd() * 24]);
    assert.deepEqual(R._firstCrossing(loop), first(loop), JSON.stringify(loop));
  }
});

test('collinear segments with separate extents are not a crossing (the weight is applied in full)', () => {
  // Two pieces of one straight edge, apart: float noise in the orientation
  // test used to report a crossing here, so the offset "collapsed" and the
  // renderer halved the weight.
  const a = [8.969922147710342, 6.792932214707883], b = [9.239922147710343, 7.072932214707885];
  const c = [9.509922147710343, 7.352932214707885], d = [9.779922147710343, 7.6329322147078855];
  assert.equal(R._firstCrossing([a, b, [9, 12], c, d, [12, 2]]), null);
  const m = V3.decodeModel(V3.parse(bytes), {lazy: true});
  const out = R.SVGIcon({icon: m.icons['bow-arrow'], variant: 'outline', weight: 0.5});
  assert.equal(out.delta, 0.5);
  assert.ok(!out.warnings.some((w) => /fell back/.test(w)), out.warnings.join('; '));
});
