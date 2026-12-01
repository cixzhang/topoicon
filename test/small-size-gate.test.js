'use strict';
// Small-size topology gate: below 24px the icon keeps the 24px drawing's parts.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const R = require(path.join(TOPO, 'renderer.js'));
const V3 = require(path.join(TOPO, 'v3-decoder.js'));
const lucide = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(TOPO, 'model', 'lucide-model-v3.bin')))));

function parts(svg) { return (svg.match(/M/g) || []).length; }   // one M per contour

test('alert-circle keeps its dot at 12px (it used to drop it)', () => {
  const icon = lucide.icons['alert-circle'];
  const at24 = R.SVGIcon({ icon, size: 24 });
  const at12 = R.SVGIcon({ icon, size: 12 });
  assert.equal(parts(at12.svg), parts(at24.svg), 'same contours as the 24px drawing');
  assert.equal(at12.deadFeatures.length, 0);
  assert.ok(at12.keptParts.length >= 1, 'the kept dot is reported');
  assert.ok(at12.warnings.some((w) => /small-size: kept/.test(w)), 'never silent');
});

test('smallSizeTopology "drop" keeps the old GR9 deletion', () => {
  const icon = lucide.icons['alert-circle'];
  const drop = R.SVGIcon({ icon, size: 12, smallSizeTopology: 'drop' });
  assert.ok(drop.deadFeatures.length >= 1);
  assert.ok(parts(drop.svg) < parts(R.SVGIcon({ icon, size: 24 }).svg));
});

test('minFeaturePx is a parameter: a lower floor keeps nothing to report', () => {
  const icon = lucide.icons['alert-circle'];
  assert.equal(R.SVGIcon({ icon, size: 12, minFeaturePx: 0.5 }).keptParts.length, 0);
  assert.equal(R.SVGIcon({ icon, size: 12, minFeaturePx: 0.5, smallSizeTopology: 'drop' }).deadFeatures.length, 0);
  assert.throws(() => R.SVGIcon({ icon, size: 12, smallSizeTopology: 'maybe' }), /smallSizeTopology/);
});

test('no Lucide icon loses a part at 12, 16 or 20px by default', () => {
  for (const [name, icon] of Object.entries(lucide.icons)) {
    const full = parts(R.SVGIcon({ icon, size: 24 }).svg);
    for (const size of [12, 16, 20]) {
      const r = R.SVGIcon({ icon, size });
      assert.equal(r.deadFeatures.length, 0, `${name} at ${size}px`);
      assert.equal(parts(r.svg), full, `${name} at ${size}px`);
    }
  }
});
