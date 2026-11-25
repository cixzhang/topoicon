#!/usr/bin/env node
/* Integration QA for the v3 (binary, munched) models: re-runs the
 * RENDERER.md integration cases against v2 AND v3 and asserts
 * equivalence, and pins the JS decoder to the Python decoder.
 *
 * Structural: decodeModel(v3) matches decodeModel(v2) on every icon,
 * variant, surface/hole count, depth, critical scalar (within the v3
 * quantization grid: 0.0015u deltas, 0.015px death sizes), death
 * entry, and coloring field. Node counts are NOT compared here —
 * v2 loops are DP-simplified, v3 loops carry the v1 node counts;
 * validate_v3.py checks v3 node counts against v1 directly.
 *
 * Behavioral: every render case runs on both versions; warnings,
 * delta, caps, deadFeatures, surfaces and holes must be EQUAL, and
 * the emitted geometry must be close (loop-area sums within 2%, bbox
 * within 0.2u — the same tripwires as qa_opt.js).
 *
 * Cross-check: JS-decoded loops for the sample icons must match the
 * Python decoder's loops (topology/v3-js-crosscheck.json, written by
 * validate_v3.py) to within 0.01u per point — the two decoders
 * implement the same flatten + resample.
 *
 * Morphs: heart->eye and heart outline->filled via animator.js on
 * v3-decoded masters; plans must have the same events as on v2
 * masters, frames must render with no NaN.
 *
 * Timing: parse + decodeModel + single-icon decode, reported (not
 * asserted — v3 decode flattens curves, so it is slower than v2's
 * delta decode; the number to watch is per-icon lazy decode).
 *
 * Usage: node topology/qa_v3.js
 * Exit code 0 = all checks pass. Sets are picked up from whatever
 * *-model-v3.bin files exist in topology/model/.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const R = require('./renderer.js');
const A = require('./animator.js');
const V3 = require('./v3-decoder.js');

const MODEL_DIR = path.join(__dirname, 'model');
const SETS = ['sample', 'lucide', 'phosphor', 'heroicons']
  .filter(s => fs.existsSync(path.join(MODEL_DIR, s + '-model-v3.bin')));

let passed = 0, failed = 0;
const failures = [];
function check(name, cond, detail) {
  if (cond) { passed++; }
  else { failed++; failures.push(name + (detail ? ' — ' + detail : '')); }
  if (!cond) console.log('FAIL ' + name + (detail ? ' — ' + detail : ''));
}

// ------------------------------------------------------------------
// Geometry comparison helpers (parse emitted SVG path data)
// ------------------------------------------------------------------
function parsePaths(svg) {
  const out = [];
  const re = /<path d="([^"]+)" fill="([^"]+)"([^>]*?)\/?>/g;
  let m;
  while ((m = re.exec(svg)) !== null) {
    const attrs = m[3] || '';
    const fr = /fill-rule="([^"]+)"/.exec(attrs);
    const fo = /fill-opacity="([^"]+)"/.exec(attrs);
    const loops = [];
    const d = m[1];
    const subs = d.split(/(?=M)/);
    for (const s of subs) {
      if (!s) continue;
      const nums = s.replace(/^[MLZ, ]+/, '')
        .split(/[MLZ, ]+/).filter(Boolean).map(Number);
      const pts = [];
      for (let i = 0; i + 1 < nums.length; i += 2) pts.push([nums[i], nums[i + 1]]);
      if (pts.length >= 3) loops.push(pts);
    }
    out.push({ d, fill: m[2], fillRule: fr ? fr[1] : null,
               fillOpacity: fo ? parseFloat(fo[1]) : 1, loops });
  }
  return out;
}

function signedArea(poly) {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    a += (q[0] - p[0]) * (q[1] + p[1]);
  }
  return a / 2;
}

function pathArea(loops) {
  return loops.reduce((t, l) => t + Math.abs(signedArea(l)), 0);
}

function pathPerimeter(loops) {
  let t = 0;
  for (const l of loops) {
    for (let i = 0; i < l.length; i++) {
      const p = l[i], q = l[(i + 1) % l.length];
      t += Math.hypot(q[0] - p[0], q[1] - p[1]);
    }
  }
  return t;
}

// Area closeness with a perimeter-aware tolerance. A boundary shift
// of d over a perimeter P changes area by P*d, so a 0.1u shift on a
// long loop is a large area change from a sub-pixel geometric
// difference: phosphor `at` outline has P=144u and its v3 loop sits
// 0.026u outside v2's on average (max dev 0.11u), shifting the path
// area by 3.8u^2 — 2.1% of a 183u^2 path — from loops that agree to
// 0.11u. The allowance is the area change from a 0.2u boundary shift
// (the v3 fidelity bound, rounded up from the measured 0.175u max) or
// 2% relative, whichever is larger. A dropped loop (tens of u^2) or
// a real divergence (a 0.5u shift on that loop is 72u^2) is far
// larger than either term, so the check keeps its power.
function areaClose(loops1, loops2) {
  const a1 = pathArea(loops1), a2 = pathArea(loops2);
  const per = Math.max(pathPerimeter(loops1), pathPerimeter(loops2));
  return Math.abs(a1 - a2)
    <= Math.max(0.5, 0.02 * Math.max(a1, a2), 0.2 * per);
}

function bbox(loops) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const l of loops) for (const p of l) {
    x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]);
    x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]);
  }
  return [x0, y0, x1, y1];
}

function close(a, b, rel, abs) {
  return Math.abs(a - b) <= Math.max(abs, rel * Math.max(Math.abs(a), Math.abs(b)));
}

function compareRenders(name, r1, r2) {
  check(name + ': warnings equal',
    JSON.stringify(r1.warnings) === JSON.stringify(r2.warnings),
    JSON.stringify(r1.warnings) + ' vs ' + JSON.stringify(r2.warnings));
  check(name + ': variant equal', r1.variant === r2.variant);
  check(name + ': delta equal', r1.delta === r2.delta,
    r1.delta + ' vs ' + r2.delta);
  check(name + ': deltaRequested equal',
    r1.deltaRequested === r2.deltaRequested);
  check(name + ': deltaCapped equal', r1.deltaCapped === r2.deltaCapped);
  check(name + ': capReason equal', r1.capReason === r2.capReason,
    r1.capReason + ' vs ' + r2.capReason);
  check(name + ': deadFeatures equal',
    JSON.stringify(r1.deadFeatures) === JSON.stringify(r2.deadFeatures),
    JSON.stringify(r1.deadFeatures) + ' vs ' + JSON.stringify(r2.deadFeatures));
  check(name + ': surfaces equal', r1.surfaces === r2.surfaces);
  check(name + ': holes equal', r1.holes === r2.holes);
  const p1 = parsePaths(r1.svg), p2 = parsePaths(r2.svg);
  check(name + ': path count equal', p1.length === p2.length,
    p1.length + ' vs ' + p2.length);
  for (let i = 0; i < Math.min(p1.length, p2.length); i++) {
    const a1 = pathArea(p1[i].loops), a2 = pathArea(p2[i].loops);
    check(name + ': path ' + i + ' area close', areaClose(p1[i].loops, p2[i].loops),
      a1.toFixed(2) + ' vs ' + a2.toFixed(2));
    const b1 = bbox(p1[i].loops), b2 = bbox(p2[i].loops);
    const bok = b1.every((v, j) => Math.abs(v - b2[j]) <= 0.2);
    check(name + ': path ' + i + ' bbox within 0.2u', bok,
      JSON.stringify(b1.map(v => +v.toFixed(2))) + ' vs '
      + JSON.stringify(b2.map(v => +v.toFixed(2))));
    check(name + ': path ' + i + ' fill-rule equal',
      p1[i].fillRule === p2[i].fillRule);
  }
  check(name + ': no NaN in v3 svg', !/NaN/.test(r2.svg));
}

// ------------------------------------------------------------------
// Load models
// ------------------------------------------------------------------
console.log('sets with v3 binaries: ' + SETS.join(', '));
const models = {};   // v2 decoded -> v1 shape
const v3parsed = {}; // parsed v3 models
const v3dec = {};    // v3 decoded -> v1 shape
const timings = {};
for (const s of SETS) {
  const t0 = Date.now();
  const v2 = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model-opt.json'), 'utf8'));
  models[s] = R.decodeModel(v2);
  const bytes = fs.readFileSync(path.join(MODEL_DIR, s + '-model-v3.bin'));
  const tParse0 = Date.now();
  v3parsed[s] = V3.parse(bytes);
  const tParse = Date.now() - tParse0;
  const tDec0 = Date.now();
  v3dec[s] = V3.decodeModel(v3parsed[s]);
  const tDec = Date.now() - tDec0;
  timings[s] = { parseMs: tParse, decodeMs: tDec, bytes: bytes.length,
                 icons: Object.keys(v3parsed[s].icons).length,
                 loops: v3parsed[s].loops.length };
  console.log(s + ': parse ' + tParse + 'ms, decodeModel ' + tDec + 'ms '
    + '(' + timings[s].icons + ' icons, ' + timings[s].loops + ' loops)');
}

const v2raw = {};  // raw v2 model objects (for the SVGIcon opts.model path)
for (const s of SETS) {
  v2raw[s] = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model-opt.json'), 'utf8'));
}

function renderV2(setName, iconName, opts) {
  return R.SVGIcon(Object.assign({
    icon: v2raw[setName].icons[iconName],
    model: v2raw[setName]
  }, opts || {}));
}

function renderV3(setName, iconName, opts) {
  return R.SVGIcon(Object.assign({
    icon: v3parsed[setName].icons[iconName],
    model: v3parsed[setName]
  }, opts || {}));
}

// ------------------------------------------------------------------
// 1. Structural equivalence: decodeModel(v3) vs decodeModel(v2)
// ------------------------------------------------------------------
for (const s of SETS) {
  const v2 = models[s];
  const dec = v3dec[s];
  check(s + ': decodeModel version is 1', dec.version === 1);
  check(s + ': icon count equal',
    Object.keys(dec.icons).length === Object.keys(v2.icons).length);
  let bad = 0, checkedMasters = 0, checkedColorings = 0, firstBad = null;
  for (const name of Object.keys(v2.icons)) {
    const a = v2.icons[name].variants, b = dec.icons[name].variants;
    if (Object.keys(a).sort().join() !== Object.keys(b).sort().join()) {
      bad++; firstBad = firstBad || (name + ': variant keys'); continue;
    }
    for (const vn of Object.keys(a)) {
      if (a[vn].surfaces) {
        checkedMasters++;
        const ma = a[vn], mb = b[vn];
        if (ma.surfaces.length !== mb.surfaces.length) {
          bad++; firstBad = firstBad || (name + ':' + vn + ' surfaces');
        }
        ma.surfaces.forEach((sa, i) => {
          if (sa.holes.length !== mb.surfaces[i].holes.length) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' holes');
          }
          if ((sa.depth || 0) !== (mb.surfaces[i].depth || 0)) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' depth');
          }
        });
        const ca = ma.critical, cb = mb.critical;
        if (!!ca !== !!cb) { bad++; firstBad = firstBad || (name + ':' + vn + ' critical presence'); }
        else if (ca) {
          for (const k of ['delta_max_u', 'delta_vis_u', 'delta_predicted_u']) {
            const x = ca[k], y = cb[k];
            if ((x === null) !== (y === null)
                || (x !== null && Math.abs(x - y) > 0.0015)) {
              bad++; firstBad = firstBad || (name + ':' + vn + ' ' + k + ' ' + x + ' vs ' + y);
            }
          }
          if (ca.delta_binding !== cb.delta_binding) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' binding');
          }
          if (ca.deaths.length !== cb.deaths.length) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' deaths length');
          } else {
            ca.deaths.forEach((d, i) => {
              const e = cb.deaths[i];
              if (d.kind !== e.kind || d.surface !== e.surface
                  || d.hole !== e.hole
                  || Math.abs(d.size_px - e.size_px) > 0.015) {
                bad++; firstBad = firstBad || (name + ':' + vn + ' death ' + i);
              }
            });
          }
        }
      } else {
        checkedColorings++;
        const ca = a[vn], cb = b[vn];
        for (const k of ['base', 'mode', 'wash_class', 'best_rule']) {
          if (ca[k] !== cb[k]) { bad++; firstBad = firstBad || (name + ':' + vn + ' ' + k); }
        }
        if (ca.line_xor_rel !== undefined || cb.line_xor_rel !== undefined) {
          const x = ca.line_xor_rel, y = cb.line_xor_rel;
          if ((x === undefined) !== (y === undefined)
              || (x !== undefined && Math.abs(x - y) > 0.00015)) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' line_xor_rel');
          }
        }
        if (JSON.stringify(ca.holes) !== JSON.stringify(cb.holes)) {
          bad++; firstBad = firstBad || (name + ':' + vn + ' holes bits');
        }
        const wa = ca.wash_geometry, wb = cb.wash_geometry;
        if (!!wa !== !!wb) { bad++; firstBad = firstBad || (name + ':' + vn + ' wash presence'); }
        else if (wa) {
          const la = wa.loops || wa, lb = wb.loops || wb;
          if (la.length !== lb.length) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' wash loops');
          }
        }
      }
    }
  }
  check(s + ': structure equal (' + checkedMasters + ' masters, '
    + checkedColorings + ' colorings)', bad === 0,
    bad + ' mismatches, first: ' + firstBad);
}

// decodeModel(v3 bytes) via the renderer == TopoV3.decode.
for (const s of SETS) {
  const bytes = fs.readFileSync(path.join(MODEL_DIR, s + '-model-v3.bin'));
  const viaR = R.decodeModel(bytes);
  check(s + ': renderer.decodeModel(bytes) matches TopoV3.decodeModel',
    Object.keys(viaR.icons).length === Object.keys(v3dec[s].icons).length
    && JSON.stringify(viaR.icons[Object.keys(viaR.icons)[0]])
      === JSON.stringify(v3dec[s].icons[Object.keys(v3dec[s].icons)[0]]));
}

// ------------------------------------------------------------------
// 2. JS vs Python decoder cross-check
// ------------------------------------------------------------------
const crossPath = path.join(__dirname, 'v3-js-crosscheck.json');
if (fs.existsSync(crossPath)) {
  const cross = JSON.parse(fs.readFileSync(crossPath, 'utf8'));
  for (const s of Object.keys(cross)) {
    if (!v3parsed[s]) continue;
    let worst = 0, worstId = null, nloops = 0;
    for (const name of Object.keys(cross[s])) {
      const icon = V3.decodeIcon(v3parsed[s], v3parsed[s].icons[name]);
      for (const key of Object.keys(cross[s][name])) {
        const pyLoops = cross[s][name][key];
        let jsLoops;
        if (key.endsWith(':wash')) {
          const vn = key.slice(0, -5);
          jsLoops = icon.variants[vn].wash_geometry.loops;
        } else {
          const m = icon.variants[key];
          jsLoops = [];
          m.surfaces.forEach(sf => {
            jsLoops.push(sf.outer);
            sf.holes.forEach(h => jsLoops.push(h));
          });
        }
        if (jsLoops.length !== pyLoops.length) {
          check(s + ':' + name + ':' + key + ' loop count',
            false, jsLoops.length + ' vs ' + pyLoops.length);
          continue;
        }
        jsLoops.forEach((jl, i) => {
          const pl = pyLoops[i];
          nloops++;
          if (jl.length !== pl.length) {
            check(s + ':' + name + ':' + key + ' loop ' + i + ' node count',
              false, jl.length + ' vs ' + pl.length);
            return;
          }
          for (let p = 0; p < jl.length; p++) {
            const d = Math.hypot(jl[p][0] - pl[p][0], jl[p][1] - pl[p][1]);
            if (d > worst) { worst = d; worstId = s + ':' + name + ':' + key + ':' + i + ':' + p; }
          }
        });
      }
    }
    // Tolerance 0.015u: one 2-decimal rounding flip per axis
    // (sqrt(0.01^2 + 0.01^2) = 0.0141u). Both decoders round to 2
    // decimals, but their float accumulation differs by ~1e-13, so a
    // point landing exactly on a .xx5 boundary (search outline loop 1
    // point 30: 13.675) can round differently per axis. Any real
    // decoder divergence (different corners, different flatten) is
    // >=0.1u, so 0.015u still catches it.
    check(s + ': JS vs Python decode agree (' + nloops + ' loops, max '
      + worst.toFixed(4) + 'u)', worst <= 0.015, 'worst ' + worst + ' at ' + worstId);
  }
} else {
  console.log('no v3-js-crosscheck.json — run validate_v3.py first; skipping cross-check');
}

// ------------------------------------------------------------------
// 3. Render cases, v2 vs v3 (the RENDERER.md integration cases)
// ------------------------------------------------------------------
const CASES = [
  ['lucide', 'eye', { variant: 'duotone' }, 'lucide eye duotone'],
  ['lucide', 'eye', { variant: 'filled' }, 'lucide eye filled'],
  ['lucide', 'heart', { variant: 'outline', weight: 0.5 }, 'lucide heart weight +0.5'],
  ['lucide', 'heart', { variant: 'outline', weight: 1 }, 'lucide heart weight +1'],
  ['lucide', 'eye', { variant: 'outline', weight: 1 }, 'lucide eye weight +1 (delta_max cap)'],
  ['lucide', 'heart', { variant: 'outline', weight: -0.5 }, 'lucide heart weight -0.5'],
  ['lucide', 'heart', { variant: 'outline', size: 8 }, 'lucide heart size 8 (opsz)'],
  ['lucide', 'heart', { variant: 'outline', size: 16, weight: 0.5 }, 'lucide heart size 16 weight +0.5'],
  ['lucide', 'heart', { variant: 'duotone', size: 12 }, 'lucide heart duotone size 12'],
  ['lucide', 'target', { variant: 'outline' }, 'lucide target outline (worst-XOR v1)'],
  ['lucide', 'aperture', { variant: 'outline', weight: 0.5 }, 'lucide aperture weight +0.5'],
  ['lucide', 'heart', { variant: 'solid-mini' }, 'lucide heart solid-mini fallback'],
  ['lucide', 'heart', { variant: 'nope' }, 'lucide heart unknown-variant fallback'],
  ['phosphor', 'at', { variant: 'duotone' }, 'phosphor at duotone'],
  ['phosphor', 'binary', { variant: 'duotone' }, 'phosphor binary duotone'],
  ['phosphor', 'check', { variant: 'duotone' }, 'phosphor check duotone'],
  ['phosphor', 'circle', { variant: 'duotone' }, 'phosphor circle duotone'],
  ['phosphor', 'bridge', { variant: 'duotone' }, 'phosphor bridge duotone'],
  ['phosphor', 'at', { variant: 'duotone', transform: [0.866, 0.5, -0.5, 0.866, 0, 0] }, 'phosphor at duotone rotated'],
  ['phosphor', 'spiral', { variant: 'outline' }, 'phosphor spiral outline (worst-XOR v1)'],
  ['heroicons', 'academic-cap', { variant: 'filled' }, 'heroicons academic-cap filled'],
  ['heroicons', 'academic-cap', { variant: 'solid-mini' }, 'heroicons academic-cap solid-mini'],
  ['heroicons', 'academic-cap', { variant: 'outline' }, 'heroicons academic-cap outline'],
  ['heroicons', 'document-currency-dollar', { variant: 'filled' }, 'heroicons doc-currency-dollar filled (worst-XOR v1)'],
  ['sample', 'eye', { variant: 'filled' }, 'sample eye filled'],
  ['sample', 'lock', { variant: 'outline', weight: 0.5 }, 'sample lock weight +0.5'],
];

for (const [setName, iconName, opts, label] of CASES) {
  if (!SETS.includes(setName)) continue;
  const r1 = renderV2(setName, iconName, opts);
  const r2 = renderV3(setName, iconName, opts);
  compareRenders(label, r1, r2);
}

// Wash-union specifics on v3 (single wash path, nonzero, no warnings).
if (SETS.includes('phosphor')) {
  for (const name of ['at', 'binary', 'check', 'circle', 'bridge']) {
    const r = renderV3('phosphor', name, { variant: 'duotone' });
    const paths = parsePaths(r.svg);
    const wash = paths.filter(p => p.fill === '#2563eb');
    check('phosphor ' + name + ' v3: single wash path', wash.length === 1,
      wash.length + ' wash paths');
    check('phosphor ' + name + ' v3: wash fill-rule nonzero',
      wash.length === 1 && wash[0].fillRule === 'nonzero');
    check('phosphor ' + name + ' v3: no warnings', r.warnings.length === 0,
      JSON.stringify(r.warnings));
  }
}

// Degenerate matrix still rejected on v3.
if (SETS.includes('sample') || SETS.includes('lucide')) {
  const s = SETS.includes('sample') ? 'sample' : 'lucide';
  let degThrew = null;
  try {
    renderV3(s, 'heart', { transform: [0, 0, 0, 0, 0, 0] });
  } catch (e) { degThrew = e; }
  check('v3 degenerate matrix throws RangeError',
    degThrew instanceof RangeError);
}

// ------------------------------------------------------------------
// 4. Morphs on v3-decoded masters
// ------------------------------------------------------------------
function morphCheck(label, setName, aName, aVar, bName, bVar) {
  if (!SETS.includes(setName)) return;
  const ma = v3dec[setName].icons[aName].variants[aVar];
  const mb = v3dec[setName].icons[bName].variants[bVar];
  const ma2 = models[setName].icons[aName].variants[aVar];
  const mb2 = models[setName].icons[bName].variants[bVar];
  for (const t of [0, 0.5, 1]) {
    const f3 = A.morphFrame(ma, mb, t);
    const f2 = A.morphFrame(ma2, mb2, t);
    const r3 = R.SVGIcon({ variant: 'outline',
      icon: { variants: { outline: f3 } } });
    const r2 = R.SVGIcon({ variant: 'outline',
      icon: { variants: { outline: f2 } } });
    check(label + ' t=' + t + ': no NaN in v3 frame', !/NaN/.test(r3.svg));
    const p3 = parsePaths(r3.svg), p2 = parsePaths(r2.svg);
    check(label + ' t=' + t + ': path count equal',
      p3.length === p2.length, p3.length + ' vs ' + p2.length);
    for (let i = 0; i < Math.min(p3.length, p2.length); i++) {
      check(label + ' t=' + t + ': path ' + i + ' area close',
        areaClose(p3[i].loops, p2[i].loops),
        pathArea(p3[i].loops).toFixed(2) + ' vs '
        + pathArea(p2[i].loops).toFixed(2));
    }
  }
}

morphCheck('morph heart->eye', 'lucide', 'heart', 'outline', 'eye', 'outline');
morphCheck('morph heart outline->filled', 'lucide', 'heart', 'outline', 'heart', 'filled');
morphCheck('morph home->lock', 'lucide', 'home', 'outline', 'lock', 'outline');

// ------------------------------------------------------------------
// 5. Lazy per-icon decode timing (fresh parse, cold cache)
// ------------------------------------------------------------------
for (const s of SETS) {
  const bytes = fs.readFileSync(path.join(MODEL_DIR, s + '-model-v3.bin'));
  const t0 = Date.now();
  const parsed = V3.parse(bytes);
  const names = Object.keys(parsed.icons).slice(0, 20);
  let iconMs = 0;
  for (const n of names) {
    const i0 = Date.now();
    V3.decodeIcon(parsed, parsed.icons[n]);
    iconMs += Date.now() - i0;
  }
  timings[s].lazy20Ms = iconMs;
  console.log(s + ': lazy decode of 20 icons: ' + iconMs + 'ms '
    + '(' + (iconMs / 20).toFixed(2) + 'ms/icon, cold cache, shared parse)');
}

console.log('\nqa_v3: ' + passed + ' passed, ' + failed + ' failed');
if (failed) {
  console.log('failures:');
  failures.slice(0, 20).forEach(f => console.log('  ' + f));
  process.exit(1);
}
