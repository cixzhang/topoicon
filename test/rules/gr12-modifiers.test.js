'use strict';
// GR12 — Generated modifiers (docs/specs/generation-rules.md).
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { lucideModel } = require('./harness.js');

const TOPO = path.join(__dirname, '..', '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const M = require(path.join(TOPO, 'modifiers.js'));
const model = lucideModel();

const CASES = [['bell', 'slash'], ['box', 'slash'], ['message-circle', 'badge'],
  ['calendar', 'plus'], ['calendar', 'check'], ['calendar', 'minus'], ['calendar', 'x']];
const run = (name, modifier, opts) =>
  M.render(Object.assign({ renderer: R, icon: model.icons[name], modifier }, opts));

test('GR12: the knockout is at least one stroke wide on every side of the mark', () => {
  for (const weight of [0, 0.5]) {
    for (const [name, mod] of CASES) {
      const out = run(name, mod, { weight });
      const g = out.geometry;
      if (g.kind === 'dot') assert.ok(g.knockoutR - g.r >= out.baseStroke - 1e-9, name);
      else assert.ok((g.knockoutWidth - g.width) / 2 >= out.baseStroke - 1e-9, name);
      assert.match(out.svg, /<mask id="[^"]+"/);
    }
  }
});

test('GR12: the visible mark keeps a 1u margin inside the 24x24 frame', () => {
  for (const size of [16, 20, 24]) {
    for (const weight of [0, 1]) {
      for (const [name, mod] of CASES) {
        const b = run(name, mod, { size, weight }).bounds;
        assert.ok(b[0] >= 1 - 1e-9 && b[1] >= 1 - 1e-9 && b[2] <= 23 + 1e-9 && b[3] <= 23 + 1e-9,
          `${name}/${mod} at ${size}px w${weight}: ${b}`);
      }
    }
  }
});

test('GR12: the base master and its path data are unchanged under the modifier', () => {
  for (const [name, mod] of CASES.concat([['battery', 'level']])) {
    const icon = model.icons[name];
    const before = JSON.stringify(icon);
    const plain = R.SVGIcon({ variant: 'outline', icon, size: 20 }).svg;
    const out = run(name, mod, { size: 20, level: 0.5 });
    assert.equal(JSON.stringify(icon), before, `${name} master mutated`);
    for (const d of plain.match(/ d="[^"]+"/g)) assert.ok(out.svg.includes(d), `${name} path changed`);
  }
});

test('GR12: overlay stroke edges land on whole pixels at 16, 20 and 24 px', () => {
  for (const size of [16, 20, 24]) {
    for (const mod of ['plus', 'minus']) {
      const g = run('calendar', mod, { size }).geometry;
      const px = size / 24;
      const wpx = g.width * px;
      assert.ok(Math.abs(wpx - Math.round(wpx)) < 1e-9, `width ${wpx}px`);
      for (const c of g.centre) {
        const edge = c * px - wpx / 2;
        assert.ok(Math.abs(edge - Math.round(edge)) < 1e-9, `${mod} ${size}px edge ${edge}`);
      }
    }
  }
});

test('GR12: a slash crossing small detail is flagged', () => {
  assert.ok(run('circle-dot', 'slash').flags.some((f) => f.code === 'slash-crosses-small-detail'));
  assert.deepEqual(run('bell', 'slash').flags, []);
});

test('GR12: a badge covering a feature is flagged', () => {
  assert.ok(run('bell-dot', 'badge').flags.some((f) => f.code === 'badge-covers-feature'));
  assert.deepEqual(run('message-circle', 'badge').flags, []);
});

test('GR12: level is a CSS clip driven by --icon-level', () => {
  const out = run('battery', 'level', { level: 0.4 });
  assert.match(out.svg, /style="--icon-level: 0\.4"/);
  assert.match(out.svg, /clip-path: inset\(0 calc\(\(1 - clamp\(0, var\(--icon-level\), 1\)\) \* 100%\) 0 0\)/);
  assert.throws(() => run('minus', 'level'), /hole/);
});

test('GR12: the level fill is at least one stroke thick; its gap is the base stroke unless clamped and flagged', () => {
  assert.deepEqual(run('battery', 'level', { weight: 0 }).flags, []);
  for (const size of [16, 20, 24]) {
    for (const weight of [0, 0.5, 1, 1.5]) {
      const out = run('battery', 'level', { weight, size });
      const r = out.geometry.rect;
      const clamped = out.flags.some((f) => f.code === 'level-gap-clamped');
      assert.ok(Math.min(r[2] - r[0], r[3] - r[1]) >= M._fitStrokeWidth(out.stroke, size) - 1e-9, `${size}px w${weight}`);
      assert.ok(clamped || out.geometry.gap >= out.baseStroke - 1e-9, `${size}px w${weight}`);
    }
  }
});

test('GR12: every modifier x Lucide icon x 16/20/24 px x weight -0.25/0/+0.25 keeps the frame margin, a pixel-snapped gap >= the base stroke, and no slivers', { timeout: 900000 }, async () => {
  const S = require(path.join(TOPO, 'gr12_sweep.js'));
  const full = process.env.GR12_FULL_SWEEP === '1';
  const names = Object.keys(model.icons).filter((_, i) => full || i % 20 === 0);
  const r = full ? await S.sweepParallel(path.join(TOPO, 'modifiers.js'))
    : S.sweep(path.join(TOPO, 'modifiers.js'), { names });
  assert.ok(r.counts.cases > (full ? 100000 : 5000), `cases ${r.counts.cases}`);
  assert.equal(r.counts.violations, 0, JSON.stringify(r.examples.slice(0, 5)));
});

test('GR12: the gap follows the base stroke, not the weighted stroke', () => {
  for (const size of [16, 20, 24]) {
    const thin = run('bell', 'slash', { size, weight: -0.25 }).geometry;
    const heavy = run('bell', 'slash', { size, weight: 1 }).geometry;
    assert.equal(heavy.gap, thin.gap, `${size}px`);
    assert.ok(heavy.width > thin.width, 'the mark itself follows the weight');
  }
});

test('GR12: slivers left by a knockout are removed', () => {
  const out = run('calendar', 'plus', { size: 24, weight: 0.25 });
  assert.ok(out.flags.some((f) => f.code === 'slivers-removed'));
  assert.match(out.svg, /<mask [^>]*>.*<rect x="[^"]+" y="[^"]+" width="[^"]+" height="[^"]+" fill="black"\/>/);
});

// A capsule along the top-left to bottom-right diagonal (a glyph whose main
// feature runs along the default slash).
function capsuleLoop(a, b, r) {
  const ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const pts = [];
  for (let i = 0; i <= 16; i++) { const t = ang + Math.PI / 2 + Math.PI * i / 16; pts.push([b[0] + r * Math.cos(t) * -1, b[1] + r * Math.sin(t) * -1]); }
  for (let i = 0; i <= 16; i++) { const t = ang - Math.PI / 2 + Math.PI * i / 16; pts.push([a[0] + r * Math.cos(t) * -1, a[1] + r * Math.sin(t) * -1]); }
  return pts;
}

test('GR12: a slash flips to top-right/bottom-left when the default cut runs along the glyph', () => {
  const along = M.composeOnSVG({ modifier: 'slash', inner: '', size: 24,
    loops: [capsuleLoop([5, 5], [19, 19], 2.5)] });
  assert.equal(along.geometry.direction, 'tr-bl');
  assert.ok(along.flags.some((f) => f.code === 'slash-flipped'));
  const across = M.composeOnSVG({ modifier: 'slash', inner: '', size: 24,
    loops: [capsuleLoop([19, 5], [5, 19], 2.5)] });
  assert.equal(across.geometry.direction, 'tl-br');
  assert.equal(run('bell', 'slash').geometry.direction, 'tl-br');
});

test('GR12: the outline decides the slash direction for every style', () => {
  const names = Object.keys(model.icons).filter((n, i) => i % 25 === 0 && model.icons[n].variants.filled);
  for (const name of names) {
    assert.equal(run(name, 'slash', { variant: 'filled' }).geometry.direction,
      run(name, 'slash').geometry.direction, name);
  }
});

test('GR12: slash ends follow the library inset (Lucide 2u; production 1.5u with a 0.5u margin)', () => {
  assert.deepEqual(run('bell', 'slash').geometry.strokes[0], [[2, 2], [22, 22]]);
  const prod = run('bell', 'slash', { slashInset: 1.5, margin: 0.5 });
  assert.deepEqual(prod.geometry.strokes[0], [[1.5, 1.5], [22.5, 22.5]]);
  assert.equal(prod.geometry.width, 2);
  assert.equal(prod.geometry.gap, 2);
  assert.equal(prod.geometry.cap, 'round');
});

test('GR12: a fragment the cut leaves is kept; a sliver is removed', () => {
  const sq = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
  // minus at 24px: bar y = 18 from x 15 to 21, knockout reaches y = 21.
  const keep = M.composeOnSVG({ modifier: 'minus', inner: '', size: 24, loops: [sq(15, 20, 17, 22)] });
  assert.deepEqual(keep.geometry.extra, []);
  const drop = M.composeOnSVG({ modifier: 'minus', inner: '', size: 24, loops: [sq(18, 20, 20, 21.3)] });
  assert.ok(drop.geometry.extra.length > 0);
  assert.ok(drop.flags.some((f) => f.code === 'slivers-removed'));
});

test('GR12: an unknown modifier is refused', () => {
  assert.throws(() => run('bell', 'sparkle'), TypeError);
});
