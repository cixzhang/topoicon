'use strict';
// GR11 — Frame animation. Fixture tests for topology/animated-icons.js.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { lucideModel } = require('./harness.js');

const TOPO = path.join(__dirname, '..', '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const A = require(path.join(TOPO, 'animator.js'));
const T = require(path.join(TOPO, 'animated-icons.js'));

const WEIGHTS = [-0.3, 0, 0.4];
const build = (theme, extra) => T.buildAnimations(Object.assign(
  { renderer: R, animator: A, model: lucideModel(), theme }, extra || {}));

function segX(p1, p2, p3, p4) {
  const o = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const d1 = o(p3, p4, p1), d2 = o(p3, p4, p2), d3 = o(p1, p2, p3), d4 = o(p1, p2, p4);
  return d1 * d2 < -1e-12 && d3 * d4 < -1e-12;
}
function selfCrosses(l) {
  const n = l.length;
  for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) {
    if (i === 0 && j === n - 1) continue;
    if (segX(l[i], l[(i + 1) % n], l[j], l[(j + 1) % n])) return true;
  }
  return false;
}
function crosses(a, b) {
  for (let i = 0; i < a.length; i++) for (let j = 0; j < b.length; j++)
    if (segX(a[i], a[(i + 1) % a.length], b[j], b[(j + 1) % b.length])) return true;
  return false;
}
const lerp = (A0, B0, t) => A0.map((l, i) => l.map((p, k) => [p[0] + (B0[i][k][0] - p[0]) * t, p[1] + (B0[i][k][1] - p[1]) * t]));
const commands = (d) => d.replace(/-?[\d.]+/g, '#');

test('GR11: every panel animation builds at every weight', () => {
  for (const weight of WEIGHTS) {
    const g = build({ weight });
    assert.deepEqual(g.missing, [], `weight ${weight}`);
    for (const k of ['bell', 'check', 'playPause', 'menu', 'heart', 'progress']) assert.ok(g[k], `${k} @ ${weight}`);
    assert.equal(g.playPause.fallback, undefined, `play/pause pairs @ ${weight}`);
  }
});

test('GR11: play and pause are point-compatible (CSS can interpolate d)', () => {
  for (const weight of WEIGHTS) {
    const pp = build({ weight }).playPause;
    assert.equal(commands(pp.a), commands(pp.b), `ink @ ${weight}`);
    assert.equal(commands(pp.aWash), commands(pp.bWash), `wash @ ${weight}`);
  }
});

test('GR11: play <-> pause has no self-crossing frame and no part fuses or splits', () => {
  for (const weight of WEIGHTS) {
    const pp = build({ weight }).playPause;
    // Loops 0..(k-1) belong to the left part, the rest to the right part.
    const half = pp.aLoops.length / 2;
    for (let i = 1; i < 20; i++) {
      const f = lerp(pp.aLoops, pp.bLoops, i / 20);
      f.forEach((l, j) => assert.ok(!selfCrosses(l), `loop ${j} self-crosses @ t=${i / 20}, weight ${weight}`));
      for (let a = 0; a < f.length; a++) for (let b = a + 1; b < f.length; b++) {
        assert.ok(!crosses(f[a], f[b]), `loops ${a}/${b} cross @ t=${i / 20}, weight ${weight}${(a < half) !== (b < half) ? ' (parts fuse)' : ''}`);
      }
    }
  }
});

test('GR11: outline -> filled fills linearly over the whole tween (no early pop)', () => {
  for (const name of ['heart', 'bell']) {
    const loops = T._parseD(R.SVGIcon({ variant: 'outline', icon: lucideModel().icons[name], size: 24 }).svg
      .match(/ d="([^"]+)"/)[1]);
    const frames = T._fillFrames(loops, 9);
    const hole0 = frames[0].holes.reduce((s, h) => s + T._area(h), 0);
    frames.forEach((f) => {
      const hole = f.holes.reduce((s, h) => s + T._area(h), 0);
      assert.ok(Math.abs(hole / hole0 - (1 - f.u)) < 0.01, `${name} hole area at u=${f.u}`);
      f.loops.forEach((l, j) => { if (T._area(l) > 1e-6) assert.ok(!selfCrosses(l), `${name} loop ${j} @ u=${f.u}`); });
      for (let a = 0; a < f.loops.length; a++) for (let b = a + 1; b < f.loops.length; b++)
        assert.ok(!crosses(f.loops[a], f.loops[b]), `${name} loops ${a}/${b} cross @ u=${f.u}`);
    });
    // At u = 0.25 the fill is a quarter done, not finished (the animator's
    // default hole death is complete by u = 0.3).
    assert.ok(Math.abs(frames[2].holes.reduce((s, h) => s + T._area(h), 0) / hole0 - 0.75) < 0.01);
  }
});

test('GR11: menu -> close moves three rigid bars; the X is two bars, not one fused shape', () => {
  for (const weight of WEIGHTS) {
    const bars = build({ weight }).menu;
    assert.equal(bars.length, 3);
    assert.deepEqual(bars.map((b) => b.to && b.to.rot), [45, null, -45]);
    for (const b of [bars[0], bars[2]]) {
      assert.ok(Math.abs(b.center[0] + b.to.dx - 12) < 1e-9 && Math.abs(b.center[1] + b.to.dy - 12) < 1e-9);
    }
  }
});

test('GR11: bell ring is a rotation about the bell top, with the clapper as its own part', () => {
  const g = build({ weight: 0 }).bell;
  assert.ok(g.clapper.length > 0, 'clapper is separate');
  assert.ok(Math.abs(g.pivot[0] - 12) < 0.05 && g.pivot[1] > 1 && g.pivot[1] < 3, `pivot ${g.pivot}`);
});

test('GR11: renamed glyph sets work through the name map and report missing glyphs', () => {
  const m = lucideModel();
  const model = { icons: { notification: m.icons.bell, tick: m.icons.check, play: m.icons.play } };
  const g = build({ weight: 0 }, { model, names: { bell: 'notification', check: 'tick' } });
  assert.ok(g.bell && g.check);
  assert.equal(g.check.centerline, null, 'no Lucide centerline on another glyph: wipe instead');
  assert.deepEqual(g.missing, ['pause (pause)', 'menu (menu)', 'heart (heart)', 'progress (circle)']);
  const css = T.buildPanelMarkup(g, {}, 'x', true).css;
  assert.match(css, /scaleX\(0\)/, 'check falls back to a wipe');
});

test('GR11: roundness reaches the renderer only when the theme sets it (GR10 hook)', () => {
  const seen = [];
  const spy = { SVGIcon: (o) => { seen.push(o.roundness); return R.SVGIcon(o); } };
  T.buildAnimations({ renderer: spy, animator: A, model: lucideModel(), theme: { weight: 0 } });
  T.buildAnimations({ renderer: spy, animator: A, model: lucideModel(), theme: { weight: 0, roundness: 0.5 } });
  assert.ok(seen.slice(0, 7).every((r) => r === undefined));
  assert.ok(seen.slice(7).every((r) => r === 0.5));
});

test('GR11: reduced motion swaps every two-state tile to a cross-fade', () => {
  assert.match(T.BASE_CSS, /prefers-reduced-motion: reduce\)\{\.tai-anim\{display:none\}\.tai-rm\{display:block\}/);
  const g = build({ weight: 0, ink: '#123456', wash: '#abcdef' });
  const mk = T.buildPanelMarkup(g, { ink: '#123456', wash: '#abcdef' }, 'p', true);
  for (const key of ['check', 'playpause', 'menu', 'heart']) {
    assert.match(mk.css, new RegExp(`\\.tai-${key} \\.tai-rm-b\\{animation:p-rmB`), key);
  }
  assert.match(mk.html, /fill="#123456"/, 'ink colour');
  assert.match(mk.html, /fill="#abcdef" fill-opacity="0.3"/, 'wash colour');
});
