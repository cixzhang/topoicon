'use strict';
// Master lint (build time, report only): one red-first case per rule, and a clean master that raises nothing.
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const L = require(path.join(__dirname, '..', 'topology', 'master-lint.js'));

const rules = (fs) => fs.map((f) => f.rule).sort();
const has = (fs, rule) => fs.some((f) => f.rule === rule);
const RING = { rule: 'evenodd', d: 'M4 4h16v16H4zM8 8v8h8V8z' };

test('every threshold is a declared, typed parameter', () => {
  for (const [k, spec] of Object.entries(L.PARAMS)) {
    assert.equal(spec.type, 'number', k);
    assert.ok(spec.min <= spec.default && spec.default <= spec.max, k);
    assert.ok(spec.doc, k);
  }
  assert.throws(() => L.resolveParams({ nope: 1 }), /unknown lint parameter/);
});

test('a clean master raises nothing', () => {
  assert.deepEqual(rules(L.lintFilled([RING])), []);
  assert.deepEqual(rules(L.lintStroked([{ d: 'M4 12h16' }, { d: 'M12 4v4' }], {}, 2)), []);
});

test('sliver: a tiny loop back to its start point (wristband\'s drawn masters)', () => {
  const fs = L.lintFilled([{ rule: 'evenodd', d: 'M6 4s.42.43.44 1c.01-.31-.09-.65-.44-1H18v16H6z' }]);
  assert.ok(has(fs, 'sliver'), JSON.stringify(fs));
  const whole = L.lintFilled([RING, { rule: 'nonzero', d: 'M12 2.5c.1.2.2.5.25.8-.05-.3-.15-.6-.25-.8z' }]);
  assert.ok(has(whole, 'sliver'), 'a whole contour that is a sliver');
});

test('spike: an out-and-back corner', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h8l.5 0-.5 0h8v16H4z' }]), 'spike'));
});

test('zeroLength: a segment of almost no length', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h16l.002 0v16H4z' }]), 'zeroLength'));
});

test('coincident: the outline passes through the same point twice', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4H12V12H4V20H12V12H20V4z' }]), 'coincident'));
});

test('selfIntersection: the contour crosses itself', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4L20 20H4L20 4z' }]), 'selfIntersection'));
});

test('tinyContour: a hole or island too small to see', () => {
  assert.ok(has(L.lintFilled([RING, { rule: 'nonzero', d: 'M2 2h.4v.4H2z' }]), 'tinyContour'));
});

test('nearTouch: two separate contours almost touching', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h7.97v16H4zM12 4h8v16h-8z' }]), 'nearTouch'));
});

test('openPath: a contour that does not close', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h16v16H5' }]), 'openPath'));
});

test('wrongWinding: under nonzero, a hole wound like its outer edge is filled in', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h16v16H4zM8 8h8v8H8z' }]), 'wrongWinding'));
  assert.ok(!has(L.lintFilled([{ rule: 'nonzero', d: 'M4 4h16v16H4zM8 8v8h8V8z' }]), 'wrongWinding'), 'a hole wound the other way is fine');
});

test('arcRadius: an arc radius below half its chord', () => {
  assert.ok(has(L.lintFilled([{ rule: 'nonzero', d: 'M4 12a3 3 0 0 1 16 0z' }]), 'arcRadius'));
});

test('offGrid: a point off the grid the set uses', () => {
  const pts = [[1, 1], [2, 3], [4, 5], [6, 7], [8, 9], [10, 11], [12, 13], [14, 15], [16, 17], [18.13, 19]];
  assert.equal(L.detectGrid(pts), 1);
  const fs = L.offGrid(pts, 1);
  assert.equal(fs.length, 1);
  assert.equal(fs[0].rule, 'offGrid');
  assert.equal(L.detectGrid([[0.13, 0.27], [1.41, 2.93], [3.3, 4.7]]), null, 'no grid: nothing to flag');
});

test('strokeGap and duplicate: stroked masters', () => {
  // centrelines 2.3u apart with a 2u stroke: 0.3u of white space
  assert.ok(has(L.lintStroked([{ d: 'M4 10h16' }, { d: 'M4 12.3h16' }], {}, 2), 'strokeGap'));
  assert.ok(has(L.lintStroked([{ d: 'M4 10h16' }, { d: 'M4 10h16' }], {}, 2), 'duplicate'));
  // a dot drawn by a round cap (Heroicons: h.008v.008) is not a zero-length defect
  assert.deepEqual(rules(L.lintStroked([{ d: 'M4 10h16' }, { d: 'M12 4h.008v.008H12V4Z' }], {}, 1.5)), []);
  assert.ok(has(L.lintStroked([{ d: 'M4 10h8l.004 0h8' }], {}, 2), 'zeroLength'), 'a tiny segment inside a real stroke still is');
});

test('elementsOf reads stroked and filled SVGs', () => {
  const s = L.elementsOf('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><line x1="1" y1="2" x2="3" y2="4"/></svg>');
  assert.equal(s.kind, 'stroked');
  assert.equal(s.elements.length, 2);
  assert.equal(s.strokeWidth, 2);
  const f = L.elementsOf('<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M4 4h16v16H4z"/></svg>');
  assert.equal(f.kind, 'filled');
  assert.equal(f.paths[0].rule, 'evenodd');
});
