'use strict';
// Weight changes keep detail dots (small, compact, hole-free surfaces) the same size.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const R = require(path.join(__dirname, '..', 'topology', 'renderer.js'));

function circle(cx, cy, r, n = 32) {
  const pts = [];
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI;
    pts.push([cx + r * Math.cos(a), cy - r * Math.sin(a)]);
  }
  return pts;
}
function rect(x0, y0, x1, y1) { return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]; }
// A frame (ring) with three day dots inside, like a calendar.
const master = {
  critical: {delta_max_u: 0.9, delta_vis_u: 0.5, delta_predicted_u: 0, deaths: []},
  surfaces: [
    {outer: rect(2, 2, 22, 22), holes: [rect(4, 4, 20, 20).reverse()]},
    {outer: circle(8, 12, 0.9), holes: []},
    {outer: circle(12, 12, 0.9), holes: []},
    {outer: circle(16, 12, 0.9), holes: []},
  ],
};
const icon = {variants: {outline: master}};
const area = (m, i) => R._loopArea(m.surfaces[i].outer);

test('a small compact hole-free surface is a dot; the frame is not', () => {
  assert.equal(R._isDot(master.surfaces[1]), true);
  assert.equal(R._isDot(master.surfaces[0]), false);
  assert.equal(R._isDot({outer: rect(0, 0, 6, 1), holes: []}), false, 'a long bar is a stroke, not a dot');
});

test('weight grows the frame but keeps dots the same size', () => {
  const res = R._offsetMaster(master, 0.25);
  assert.ok(R._loopArea(res.master.surfaces[0].outer) > R._loopArea(master.surfaces[0].outer));
  for (const i of [1, 2, 3]) assert.equal(area(res.master, i), area(master, i));
});

test('protectDots: false offsets dots too', () => {
  const res = R._offsetMaster(master, -0.25, false);
  assert.ok(area(res.master, 1) < area(master, 1));
});

test('an icon made only of dots still changes weight', () => {
  const ellipsis = {critical: master.critical, surfaces: master.surfaces.slice(1)};
  const res = R._offsetMaster(ellipsis, 0.25);
  assert.ok(area(res.master, 0) > area(ellipsis, 0));
});

test('SVGIcon applies the rule by default and honours protectDots: false', () => {
  const a = R.SVGIcon({variant: 'outline', icon, weight: -0.25});
  const b = R.SVGIcon({variant: 'outline', icon, weight: -0.25, protectDots: false});
  assert.notEqual(a.svg, b.svg);
  assert.equal(a.delta, -0.25);
});
