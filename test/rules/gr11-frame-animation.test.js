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
  assert.ok(g.check.centerline, 'a renamed check still gets a derived centerline');
  assert.deepEqual(g.missing, ['pause (pause)', 'menu (menu)', 'heart (heart)', 'progress (circle)']);
  const wiped = build({ weight: 0 }, { model, names: { bell: 'notification', check: 'tick' }, centerlines: { tick: false } });
  assert.match(T.buildPanelMarkup(wiped, {}, 'x', true).css, /scaleX\(0\)/, 'centerline false forces the wipe');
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
  assert.doesNotMatch(mk.css, /\.tai-check \.tai-rm-b/, 'reduced motion: the check is static');
  assert.match(mk.html, /tai-check[^]*?tai-rm-a"><svg class="" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path/);
  for (const key of ['playpause', 'menu', 'heart']) {
    assert.match(mk.css, new RegExp(`\\.tai-${key} \\.tai-rm-b\\{animation:p-rmB`), key);
  }
  assert.match(mk.html, /fill="#123456"/, 'ink colour');
  assert.match(mk.html, /fill="#abcdef" fill-opacity="0.3"/, 'wash colour');
});

// ---- check draw-on: derived centerline ----
const fs = require('node:fs');
const FIXTURE = path.join(__dirname, '..', 'fixtures', 'check-filled-outline.svg');
function checkCases() {
  const cases = WEIGHTS.map((weight) => {
    const loops = T._parseD(R.SVGIcon({ variant: 'outline', icon: lucideModel().icons.check, size: 24, weight }).svg.match(/ d="([^"]+)"/)[1]);
    return { name: `lucide check @ ${weight}`, loops };
  });
  cases.push({ name: 'filled-outline check fixture', loops: T._parseD(fs.readFileSync(FIXTURE, 'utf8').match(/ d="([^"]+)"/)[1]) });
  return cases;
}

test('GR11: the derived check centerline lies inside the ink and draws short arm first', () => {
  for (const { name, loops } of checkCases()) {
    const c = T._deriveCenterline(loops);
    assert.ok(c && c.points.length >= 3, `${name}: a two-arm centerline`);
    for (let i = 0; i + 1 < c.points.length; i++) {
      const [a, b] = [c.points[i], c.points[i + 1]];
      for (let k = 0; k <= 20; k++) {
        const p = [a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20];
        assert.ok(T._inInk(p, loops), `${name}: centerline point ${p} outside the ink`);
      }
    }
    assert.ok(c.legs[0] < c.legs[c.legs.length - 1], `${name}: short arm first`);
    assert.ok(c.legs[0] > 0.2 && c.legs[0] < 0.45, `${name}: short arm share ${c.legs[0]}`);
    assert.ok(c.width >= c.stroke + 1 - 1e-9, `${name}: mask at least stroke + 1u`);
  }
});

test('GR11: the reveal mask covers every ink point at t = 1', () => {
  for (const { name, loops } of checkCases()) {
    const c = T._deriveCenterline(loops);
    let worst = 0;
    // Ink samples on a 0.05u grid plus every outline vertex (miter tips).
    const pts = [].concat(...loops);
    for (let y = 0; y <= 24; y += 0.05) for (let x = 0; x <= 24; x += 0.05) if (T._inInk([x, y], loops)) pts.push([x, y]);
    for (const p of pts) worst = Math.max(worst, T._distToPolyline(p, c.points));
    assert.ok(worst <= c.width / 2, `${name}: ink ${worst.toFixed(3)}u from the line, mask half-width ${(c.width / 2).toFixed(3)}u`);
  }
});

test('GR11: the derived Lucide centerline matches the Lucide source stroke', () => {
  const src = [[4, 12], [9, 17], [20, 6]];
  const c = T._deriveCenterline(checkCases()[1].loops);
  for (const p of c.points) assert.ok(T._distToPolyline(p, src) < 0.5, `point ${p} off the source stroke`);
  for (const q of src) assert.ok(T._distToPolyline(q, c.points) < 0.6, `source vertex ${q} not on the derived line`);
});

test('GR11: check timing gives each arm its share of the time; branched glyphs wipe', () => {
  const g = build({ weight: 0 });
  const css = T.buildPanelMarkup(g, {}, 'k', true).css;
  const split = +(40 * g.check.firstLeg).toFixed(2);
  assert.match(css, new RegExp(`${split}%\\{stroke-dashoffset:[0-9.]+;animation-timing-function:cubic-bezier\\(\\.15,\\.55,\\.3,1\\)`), 'ease-out on the long arm');
  assert.match(css, /40%\{stroke-dashoffset:0\}/);
  assert.match(T.buildPanelMarkup(g, {}, 'k', true).html, /stroke-linecap="round"/);
  const x = T._parseD(R.SVGIcon({ variant: 'outline', icon: lucideModel().icons.x, size: 24 }).svg.match(/ d="([^"]+)"/)[1]);
  assert.equal(T._deriveCenterline(x), null);
});
