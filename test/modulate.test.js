'use strict';
// GR17 weight modulation, point deltas and variant materialization.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const TOPO = path.join(__dirname, '..', 'topology');
const M = require(path.join(TOPO, 'modulate.js'));
const PD = require(path.join(TOPO, 'point-delta-encode.js'));
const TV = require(path.join(TOPO, 'variant-build.js'));

const RING = [{ rule: 'nonzero', d: 'M4 4H20V20H4Z M8 8V16H16V8Z' }];
const DISC = [{ rule: 'nonzero', d: 'M12 6a6 6 0 1 1 0 12a6 6 0 1 1 0-12z' }];
const CUBIC_DISC = [{ rule: 'nonzero', d: 'M12 6c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6 2.69-6 6-6z' }];
const EDGE = [{ rule: 'nonzero', d: 'M0 8H10V16H0Z' }];

function nums(d) { return (d.match(/-?\d*\.?\d+/g) || []).map(Number); }
function letters(d) { return d.replace(/[^A-Za-z]/g, ''); }
test('parameters: defaults come from the declaration; unknown names are refused; values are clamped', () => {
  const p = M.resolveParams();
  for (const k of Object.keys(M.PARAMS)) assert.equal(p[k], M.PARAMS[k].default, k);
  assert.throws(() => M.resolveParams({ nope: 1 }), /unknown/);
  assert.equal(M.resolveParams({ miterCap: 99 }).miterCap, M.PARAMS.miterCap.max);
  assert.equal(M.resolveParams({ miterCap: 3 }, { miterCap: 4 }).miterCap, 4, 'later levels win (set < glyph < theme)');
  assert.equal(M.deltaForWeight(700), (700 - 500) / 100 * M.PARAMS.strokePer100.default / 2);
});

test('delta 0 returns the anchor unchanged', () => {
  for (const paths of [RING, DISC, CUBIC_DISC]) {
    const out = M.weight(paths, 0);
    assert.deepEqual(nums(out[0].d), nums(paths[0].d));
    assert.deepEqual(M.parse(out[0].d).map((s) => s.letter), M.parse(paths[0].d).map((s) => s.letter));
  }
});

test('point structure is preserved: same commands and number count at any delta', () => {
  for (const paths of [RING, DISC, CUBIC_DISC]) {
    for (const d of [-0.25, 0.125, 0.5]) {
      const out = M.weight(paths, d);
      assert.deepEqual(M.parse(out[0].d).map((s) => s.letter), M.parse(paths[0].d).map((s) => s.letter));
      assert.equal(nums(out[0].d).length, nums(paths[0].d).length);
    }
  }
});

test('a stroke ring widens by delta on each side (outer grows, hole shrinks)', () => {
  const d = 0.5, out = M.weight(RING, d, M.resolveParams({ frameLock: 0 }))[0].d;
  // outer 16x16 -> 17x17, hole 8x8 -> 7x7
  assert.ok(out.includes('M3.5 3.5'), out);
  assert.ok(out.includes('M8.5 8.5'), out);
});

test('arcs and cubic circles keep their shape: the radius changes by delta', () => {
  const arc = M.weight(DISC, 1)[0].d;
  assert.ok(arc.startsWith('M12 5a7 7'), arc);
  const cub = M.weight(CUBIC_DISC, 1)[0].d;
  const n = nums(cub);
  assert.deepEqual(n.slice(0, 2), [12, 5]);
  // handle of a quarter circle of radius 7: 0.5523 x 7
  assert.ok(Math.abs(n[2] - 0.5517 * 7) < 0.05, cub);   // relative handle of a quarter circle, radius 7
});

test('GR6 frame lock: a point on the frame does not move outward', () => {
  const locked = M.weight(EDGE, 0.5)[0].d, free = M.weight(EDGE, 0.5, M.resolveParams({ frameLock: 0 }))[0].d;
  assert.ok(locked.startsWith('M0 7.5'), locked);
  assert.ok(free.startsWith('M-0.5 7.5'), free);
});

test('prepare once, apply many: same result as weight()', () => {
  const prep = M.prepare(CUBIC_DISC);
  for (const d of [-0.3, 0.2]) assert.deepEqual(M.apply(prep, d), M.weight(CUBIC_DISC, d));
});

test('point delta: decodes to the drawn master exactly, and a near master costs little', () => {
  const master = [{ rule: 'nonzero', d: 'M12 4.9c3.4 0 6.1 2.75 6.1 6.1s-2.7 6.15-6.1 6.15S5.9 14.4 5.9 11 8.6 4.9 12 4.9z' }];
  const pred = M.weight(CUBIC_DISC, 0.12);
  const bytes = PD.encode(master, pred, CUBIC_DISC, 0);
  assert.ok(bytes);
  const back = PD.decode(bytes, pred, CUBIC_DISC);
  assert.equal(back[0].rule, 'nonzero');
  assert.deepEqual(PD.exactTokens(back[0].d).tokens, PD.exactTokens(master[0].d).tokens, 'same command tokens and values');
  assert.ok(bytes.length < 0.8 * PD.fullBytes(master), `${bytes.length} vs ${PD.fullBytes(master)}`);
});

test('point delta: different spelling (arc vs cubic) and a re-ordered path still decode exactly', () => {
  const a = [{ rule: 'nonzero', d: 'M2 2H8V8H2Z' }, { rule: 'evenodd', d: 'M12 6c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6 2.69-6 6-6z' }];
  const m = [{ rule: 'evenodd', d: 'M12 5.88a6.12 6.12 0 1 1 0 12.24A6.12 6.12 0 0 1 12 5.88z' }, { rule: 'nonzero', d: 'M2 2h6v6H2z' }];
  const pred = M.weight(a, 0.12);
  const back = PD.decode(PD.encode(m, pred, a, 0), pred, a);
  assert.deepEqual(back.map((p) => p.rule), ['evenodd', 'nonzero']);
  assert.deepEqual(back.map((p) => nums(p.d)), m.map((p) => nums(p.d)));
  assert.deepEqual(back.map((p) => PD.exactTokens(p.d).tokens), m.map((p) => PD.exactTokens(p.d).tokens));
});

test('point delta with a tolerance stays within it', () => {
  const master = [{ rule: 'nonzero', d: 'M12 4.91c3.4 0 6.11 2.75 6.11 6.1s-2.71 6.15-6.11 6.15S5.89 14.4 5.89 11 8.6 4.91 12 4.91z' }];
  const pred = M.weight(CUBIC_DISC, 0.12);
  const exact = PD.encode(master, pred, CUBIC_DISC, 0), lossy = PD.encode(master, pred, CUBIC_DISC, 0.02);
  assert.ok(lossy.length <= exact.length);
  const back = nums(PD.decode(lossy, pred, CUBIC_DISC)[0].d), src = nums(master[0].d);
  assert.equal(back.length, src.length);
  // relative numbers accumulate, so compare absolute endpoints through the exact decoder
  const abs = (d) => PD.segmentsOf(PD.exactTokens(d).tokens).flatMap((s) => s.abs);
  const e = abs(PD.decode(lossy, pred, CUBIC_DISC)[0].d), f = abs(master[0].d);
  e.forEach((v, i) => assert.ok(Math.abs(v - f[i]) <= 20, `${v} vs ${f[i]}`));
});

test('materialize: drawn path, set-default morph, per-variant morph, delta, and the style anchor chain', () => {
  const master600 = [{ rule: 'nonzero', d: 'M12 5.8c3.4 0 6.2 2.8 6.2 6.2s-2.8 6.2-6.2 6.2-6.2-2.8-6.2-6.2 2.8-6.2 6.2-6.2z' }];
  const pred600 = M.weight(CUBIC_DISC, 0.125);
  const icon = { variants: {
    outline: { exact: CUBIC_DISC },
    'outline@300': { exact: RING },
    'outline@700': { morphs: [['weight', { delta: 0.2 }]] },
    'outline@600': { morphs: [['weight', { delta: 0.125 }]], delta: PD.encode(master600, pred600, CUBIC_DISC, 0) },
  } };
  assert.equal(TV.materialize(icon, { style: 'outline', weight: 300 }).source, 'drawn');
  assert.deepEqual(TV.materialize(icon, { style: 'outline', weight: 400 }).paths, M.weight(CUBIC_DISC, M.deltaForWeight(400)));
  assert.deepEqual(TV.materialize(icon, { style: 'outline', weight: 700 }).paths, M.weight(CUBIC_DISC, 0.2));
  const d600 = TV.materialize(icon, { style: 'outline', weight: 600 });
  assert.equal(d600.source, 'delta');
  assert.deepEqual(nums(d600.paths[0].d), nums(master600[0].d));
  // a filled anchor stored as a delta on the base (outline) anchor
  const filled = [{ rule: 'nonzero', d: 'M12 6c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6 2.69-6 6-6zm0 4a2 2 0 1 0 0 4 2 2 0 1 0 0-4z' }];
  assert.equal(PD.encode([{ rule: 'nonzero', d: 'M0 0L1 1L2 0z' }], CUBIC_DISC, []), null, 'a spelling the decoder cannot rebuild ships drawn');
  icon.variants.filled = { delta: PD.encode(filled, CUBIC_DISC, [], 0) };
  const f = TV.materialize(icon, { style: 'filled', weight: 500 });
  assert.deepEqual(nums(f.paths[0].d), nums(filled[0].d));
  const f700 = TV.materialize(icon, { style: 'filled', weight: 700 });
  assert.deepEqual(f700.paths, M.weight(f.paths, M.deltaForWeight(700)));
});

test('GR6 by construction: heavier weights never push ink past the frame', () => {
  // a disc 0.1u from the right edge and a curve whose drawn control point sits just outside the frame
  const near = [{ rule: 'nonzero', d: 'M18 6.1c3.26 0 5.9 2.64 5.9 5.9s-2.64 5.9-5.9 5.9-5.9-2.64-5.9-5.9 2.64-5.9 5.9-5.9z' }];
  const ctrl = [{ rule: 'nonzero', d: 'M2 4C-.1 8-.1 16 2 20H6V4z' }];
  const arc = [{ rule: 'nonzero', d: 'M12 2a10 10 0 1 1 0 20a10 10 0 1 1 0-20z' }];
  for (const paths of [near, ctrl, arc]) {
    for (const d of [0.125, 0.25, 0.5]) {
      for (const s of M.parse(M.weight(paths, d)[0].d)) {
        if (s.kind === 'M' || s.kind === 'Z') continue;
        for (let i = 0; i <= 32; i++) {
          const q = M.pointAt(s, i / 32);
          assert.ok(q[0] >= -0.11 && q[0] <= 24.0001 && q[1] >= -0.0001 && q[1] <= 24.0001, `${paths[0].d} at ${d}: ${q}`);
        }
      }
    }
  }
  // the inset is a parameter: no point moves past it (a drawn point already beyond it stays put)
  const inset = M.weight(near, 0.5, M.resolveParams({ frameInset: 1 }))[0].d;
  for (const s of M.parse(inset)) if (s.kind !== 'Z' && s.kind !== 'M') for (let i = 0; i <= 32; i++) assert.ok(M.pointAt(s, i / 32)[0] <= 23.9001, inset);
  const wide = M.weight([{ rule: 'nonzero', d: 'M12 6.1c3.26 0 5.9 2.64 5.9 5.9s-2.64 5.9-5.9 5.9-5.9-2.64-5.9-5.9 2.64-5.9 5.9-5.9z' }], 2, M.resolveParams({ frameInset: 4 }))[0].d;
  for (const s of M.parse(wide)) if (s.kind !== 'Z') assert.ok(s.end[0] <= 20.0001 && s.end[0] >= 3.9999, wide);
});

test('a round part touching the frame moves inward as a whole and stays round', () => {
  // corner badge: disc touching x = 24 and y = 24, with a knockout bar inside it
  const badge = [{ rule: 'evenodd', d: 'M18 12c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6 2.69-6 6-6zM17 15h2v4h-2z' }];
  const roundness = (segs) => {
    const pts = []; for (const s of segs) if (s.kind !== 'M' && s.kind !== 'Z') for (let i = 1; i <= 16; i++) pts.push(M.pointAt(s, i / 16));
    const cx = pts.reduce((a, q) => a + q[0], 0) / pts.length, cy = pts.reduce((a, q) => a + q[1], 0) / pts.length;
    const rs = pts.map((q) => Math.hypot(q[0] - cx, q[1] - cy)), r = rs.reduce((a, b) => a + b, 0) / rs.length;
    return { cx, cy, r, dev: Math.max(...rs.map((x) => Math.abs(x - r))) / r, max: Math.max(...pts.map((q) => Math.max(q[0], q[1]))) };
  };
  for (const d of [0.125, 0.25]) {
    const segs = M.parse(M.weight(badge, d)[0].d);
    const disc = segs.slice(0, segs.findIndex((s, i) => i > 0 && s.kind === 'M'));
    const r = roundness(disc);
    assert.ok(r.dev < 0.005, `round within 0.5% at ${d}: ${r.dev}`);
    assert.ok(Math.abs(r.r - (6 + d)) < 0.02, `radius grows by delta: ${r.r}`);
    assert.ok(r.max <= 24.0001, `inside the frame: ${r.max}`);
    // the knockout moved with the disc: same offset from the disc centre as drawn
    const bar = segs.slice(segs.findIndex((s, i) => i > 0 && s.kind === 'M'));
    const barStart = bar[0].end;
    assert.ok(Math.abs((barStart[0] - r.cx) - (17 - 18 + d)) < 0.02, `bar follows the disc (its hole shrinks by delta): ${barStart} vs centre ${r.cx}`);
  }
  // with the old flat clamp (round parts off) the disc gets flattened at the frame
  const flat = M.parse(M.weight(badge, 0.25, M.resolveParams({ roundTolerance: 0 }))[0].d);
  assert.ok(roundness(flat.slice(0, flat.findIndex((s, i) => i > 0 && s.kind === 'M'))).dev > 0.005);
});

test('lighter weights move frame points inward (as the drawn 300 masters do); heavier ones hold them', () => {
  const lighter = M.weight(EDGE, -0.25)[0].d, heavier = M.weight(EDGE, 0.25)[0].d;
  assert.ok(lighter.startsWith('M0.25 8.25'), lighter);
  assert.ok(heavier.startsWith('M0 7.75'), heavier);
});

test('near-exact deltas: the tolerance is a declared parameter (0.02u), in SVG units, and the report gives the largest error', () => {
  assert.equal(PD.PARAMS.deltaTolerance.default, 0.02);
  const master = [{ rule: 'nonzero', d: 'M12 4.91c3.4 0 6.11 2.75 6.11 6.1s-2.71 6.15-6.11 6.15S5.89 14.4 5.89 11 8.6 4.91 12 4.91z' }];
  const pred = M.weight(CUBIC_DISC, 0.12);
  const dflt = PD.encodeReport(master, pred, CUBIC_DISC);
  assert.equal(dflt.toleranceU, 0.02);
  assert.ok(dflt.maxErrorU <= 0.02 + 1e-9, String(dflt.maxErrorU));
  const exact = PD.encodeReport(master, pred, CUBIC_DISC, 0);
  assert.equal(exact.maxErrorU, 0);
  assert.ok(dflt.bytes.length <= exact.bytes.length);
  // a 3-decimal drawing gets the same tolerance in its own (finer) steps
  const fine = [{ rule: 'nonzero', d: 'M12 4.913c3.404 0 6.117 2.751 6.117 6.103s-2.713 6.152-6.117 6.152S5.887 14.4 5.887 11 8.6 4.913 12 4.913z' }];
  const r = PD.encodeReport(fine, pred, CUBIC_DISC);
  assert.ok(r.maxErrorU <= 0.02 + 1e-9 && r.maxErrorU > 0.002, String(r.maxErrorU));
});

test('near-exact deltas keep the OUTLINE within the tolerance: an arc near a half circle is coded exactly', () => {
  // radius 8.01 on a 16u chord: rounding the radius to 7.99 (0.02u) would move the arc's centre 0.4u
  const master = [{ rule: 'nonzero', d: 'M4 12a8.01 8.01 0 0 0 16 0z' }];
  const pred = [{ rule: 'nonzero', d: 'M4 12a8.04 8.04 0 0 0 16 0z' }];
  const r = PD.encodeReport(master, pred, [], 0.02);
  assert.ok(r.maxErrorU <= 0.02 + 1e-9, String(r.maxErrorU));
  assert.equal(PD.decode(r.bytes, pred, [])[0].d, 'M4 12a8.01 8.01 0 0 0 16 0z');
});

test('near-exact deltas use the largest step that keeps the outline in tolerance (quarter-circle corners keep a smaller one)', () => {
  // a rounded square: four quarter-circle corners on 2-decimal coordinates
  const master = [{ rule: 'nonzero', d: 'M6.03 3.01h11.96a3.03 3.03 0 0 1 3.01 3.02v11.94a3.03 3.03 0 0 1-3.01 3.02H6.03a3.03 3.03 0 0 1-3.02-3.02V6.03a3.03 3.03 0 0 1 3.02-3.02z' }];
  const pred = [{ rule: 'nonzero', d: 'M6 3h12a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3z' }];
  const near = PD.encodeReport(master, pred, [], 0.02), exact = PD.encodeReport(master, pred, [], 0);
  assert.ok(near.maxErrorU <= 0.02 + 1e-9, String(near.maxErrorU));
  assert.ok(near.bytes.length < exact.bytes.length, `${near.bytes.length} < ${exact.bytes.length}`);
});

test('a sliver (a tiny loop back to its start point) moves rigidly, so a weight change cannot open it into a spike', () => {
  // a box outline whose drawing starts with a 0.44u out-and-back loop at its corner (as in wristband's drawn masters)
  const box = [{ rule: 'evenodd', d: 'M6 4s.42.43.44 1c.01-.31-.09-.65-.44-1H18v16H6zM8 6v12h8V6z' }];
  const prep = M.prepare(box, M.resolveParams());
  const flagged = prep.paths[0].contours[0].segs.filter((s) => s.sliver).length;
  assert.equal(flagged, 2, 'the two loop segments are a sliver');
  const out = M.apply(prep, 0.25)[0].d;
  const nums = (out.match(/^M([-\d.]+)\s*([-\d.]+)s([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)c([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)\s*([-\d.]+)/) || []).slice(3).map(Number);
  // relative numbers of the loop are unchanged: it keeps its drawn shape
  assert.deepEqual(nums, [0.42, 0.43, 0.44, 1, 0.01, -0.31, -0.09, -0.65, -0.44, -1], out);
});
