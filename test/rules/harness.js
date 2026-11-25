'use strict';
// Shared helpers for generation-rule tests and the rules report.
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.join(__dirname, '..', '..');
const TOPO = path.join(ROOT, 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));

let lucide = null;
function lucideModel() {
  if (!lucide) {
    lucide = V3.decodeModel(V3.parse(new Uint8Array(
      fs.readFileSync(path.join(TOPO, 'model', 'lucide-model-v3.bin')))));
  }
  return lucide;
}

// Fixture glyphs: each exercises at least one rule.
const FIXTURES = ['calendar-days', 'info', 'circle-dot', 'ellipsis', 'grip-vertical',
                  'house', 'eye', 'camera', 'heart', 'bell', 'target', 'square'];

// Parse emitted path data (absolute or compact relative) into loops.
function loopsOfD(d) {
  const out = [];
  for (const sub of d.split(/[Zz]/)) {
    const s = sub.trim();
    if (!s) continue;
    const num = (t) => (t.match(/-?(?:\d+\.?\d*|\.\d+)/g) || []).map(Number);
    let pts;
    if (s.includes('l')) {
      const [m, l] = s.slice(1).split('l');
      const [x0, y0] = num(m);
      pts = [[x0, y0]];
      const r = num(l);
      for (let i = 0; i + 1 < r.length; i += 2) {
        const p = pts[pts.length - 1];
        pts.push([p[0] + r[i], p[1] + r[i + 1]]);
      }
    } else {
      const v = num(s);
      pts = [];
      for (let i = 0; i + 1 < v.length; i += 2) pts.push([v[i], v[i + 1]]);
    }
    if (pts.length >= 3) out.push(pts);
  }
  return out;
}

function render(icon, opts) {
  const r = R.SVGIcon(Object.assign({variant: 'outline', icon}, opts));
  const d = [...r.svg.matchAll(/ d="([^"]+)"/g)].map(m => m[1]).join('');
  return Object.assign(r, {loops: loopsOfD(d)});
}

function bounds(loops) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const l of loops) for (const [x, y] of l) {
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  return {x0, y0, x1, y1};
}

// How far ink goes outside the 24x24 frame, in units (0 when inside).
function frameOverflow(loops) {
  const b = bounds(loops);
  return Math.max(0, -b.x0, -b.y0, b.x1 - 24, b.y1 - 24);
}

module.exports = {R, V3, lucideModel, FIXTURES, loopsOfD, render, bounds, frameOverflow};
