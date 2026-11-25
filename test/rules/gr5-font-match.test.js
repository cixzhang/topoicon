'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const F = require(path.join(__dirname, '..', '..', 'topology', 'font-match.js'));

// A reference font's stems (fraction of the em), measured with scripts/measure_stems.py.
const STEMS = {300: 0.0815, 400: 0.0955, 500: 0.1125, 600: 0.1221, 700: 0.138};

test('GR5: stroke is monotonic in weight at every size', () => {
  for (const px of [12, 16, 20, 24, 32, 48]) {
    let prev = 0;
    for (let w = 300; w <= 700; w += 25) {
      const s = F.strokePx({weight: w, iconPx: px, stems: STEMS});
      assert.ok(s > prev, `${px}px ${w}`);
      prev = s;
    }
  }
});

test('GR5: small icons are relatively heavier (the size curve)', () => {
  const rel = (px) => F.strokePx({weight: 500, iconPx: px, stems: STEMS}) / px;
  assert.ok(rel(16) > rel(24));
  assert.ok(rel(24) > rel(32));
  assert.equal(F.curveAt(F.DEFAULT_CURVE, 12), 1.19);
  assert.equal(F.curveAt(F.DEFAULT_CURVE, 40), 0.875);
});

test('GR5: a 2u master at 24px next to 19.2px text is within 0.1u of the matched stroke', () => {
  const dev = F.masterDeviationU({weight: 500, iconPx: 24, stems: STEMS, masterStrokeU: 2});
  assert.ok(Math.abs(dev) < 0.1, `deviation ${dev}`);
});

test('GR5: the weight offset reaches the matched stroke from the master', () => {
  const off = F.weightOffsetU({weight: 700, iconPx: 24, stems: STEMS, masterStrokeU: 2});
  const matched = F.strokePx({weight: 700, iconPx: 24, stems: STEMS}) * 24 / 24;
  assert.ok(Math.abs((2 + 2 * off) - matched) < 1e-9);
});
