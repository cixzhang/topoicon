#!/usr/bin/env node
/* Integration QA for the optimized (v2) models: re-runs the RENDERER.md
 * integration cases against v1 AND v2 and asserts equivalence.
 *
 * Structural: decodeModel(v2) matches v1 icon/variant/surface/hole
 * counts, critical scalars + deaths, and coloring fields.
 *
 * Behavioral: every render case runs on both versions; warnings,
 * delta, caps, deadFeatures, surfaces and holes must be EQUAL, and
 * the emitted geometry must be close (loop-area sums within 2%, bbox
 * within 0.2u — DP chord shrinkage moves areas ~1%, so 2% is the
 * tripwire that still catches dropped loops or winding flips).
 *
 * Morphs: heart->eye and heart outline->filled via animator.js on
 * decoded masters; plans must have the same events, frames must
 * render with no NaN.
 *
 * Usage: node topology/qa_opt.js
 * Exit code 0 = all checks pass.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const R = require('./renderer.js');
const A = require('./animator.js');

const MODEL_DIR = path.join(__dirname, 'model');
const SETS = ['sample', 'lucide', 'phosphor', 'heroicons'];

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
  // -> [{d, fillRule, fillOpacity, loops: [[[x,y],...]]}]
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
  // evenodd ink area: |outer| - |holes| is not recoverable from the
  // flat loop list without nesting, so use the sum of |areas| as a
  // shape fingerprint instead (identical loop sets -> identical sums;
  // DP shifts move it slightly). Compare relatively.
  return loops.reduce((t, l) => t + Math.abs(signedArea(l)), 0);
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

// Compare two SVGIcon results: behavior equal, geometry close.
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
    check(name + ': path ' + i + ' area close (2%)', close(a1, a2, 0.02, 0.5),
      a1.toFixed(2) + ' vs ' + a2.toFixed(2));
    const b1 = bbox(p1[i].loops), b2 = bbox(p2[i].loops);
    const bok = b1.every((v, j) => Math.abs(v - b2[j]) <= 0.2);
    check(name + ': path ' + i + ' bbox within 0.2u', bok,
      JSON.stringify(b1.map(v => +v.toFixed(2))) + ' vs '
      + JSON.stringify(b2.map(v => +v.toFixed(2))));
    check(name + ': path ' + i + ' fill-rule equal',
      p1[i].fillRule === p2[i].fillRule);
  }
  check(name + ': no NaN in v2 svg', !/NaN/.test(r2.svg));
}

// ------------------------------------------------------------------
// Load models
// ------------------------------------------------------------------
const models = {};
for (const s of SETS) {
  models[s] = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model.json'), 'utf8'));
  models[s + '_opt'] = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model-opt.json'), 'utf8'));
}

function render(model, setName, iconName, opts) {
  return R.SVGIcon(Object.assign({
    icon: model.icons[iconName],
    model: model.version === 2 ? model : undefined
  }, opts || {}));
}

// ------------------------------------------------------------------
// 1. Structural equivalence: decodeModel(v2) vs v1
// ------------------------------------------------------------------
for (const s of SETS) {
  const v1 = models[s];
  const dec = R.decodeModel(models[s + '_opt']);
  check(s + ': decodeModel version is 1', dec.version === 1);
  check(s + ': icon count equal',
    Object.keys(dec.icons).length === Object.keys(v1.icons).length);
  let bad = 0, checkedMasters = 0, checkedColorings = 0, firstBad = null;
  for (const name of Object.keys(v1.icons)) {
    const a = v1.icons[name].variants, b = dec.icons[name].variants;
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
          for (const k of ['delta_max_u', 'delta_binding', 'delta_vis_u', 'delta_predicted_u']) {
            if (ca[k] !== cb[k]) { bad++; firstBad = firstBad || (name + ':' + vn + ' ' + k); }
          }
          if (ca.deaths.length !== cb.deaths.length) {
            bad++; firstBad = firstBad || (name + ':' + vn + ' deaths length');
          } else {
            ca.deaths.forEach((d, i) => {
              const e = cb.deaths[i];
              if (d.kind !== e.kind || d.size_px !== e.size_px
                  || d.surface !== e.surface || d.hole !== e.hole) {
                bad++; firstBad = firstBad || (name + ':' + vn + ' death ' + i);
              }
            });
          }
        }
      } else {
        checkedColorings++;
        const ca = a[vn], cb = b[vn];
        for (const k of ['base', 'mode', 'wash_class', 'best_rule', 'line_xor_rel']) {
          if (ca[k] !== cb[k]) { bad++; firstBad = firstBad || (name + ':' + vn + ' ' + k); }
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

// decodeModel(v1) passes through unchanged.
check('decodeModel(v1) returns the same object',
  R.decodeModel(models.sample) === models.sample);

// v2 icon without a loop table throws a clear TypeError.
let threw = null;
try {
  R.SVGIcon({ icon: models.sample_opt.icons.heart });
} catch (e) { threw = e; }
check('v2 render without loop table throws TypeError',
  threw instanceof TypeError && /loop table/.test(threw.message),
  threw && threw.message);

// ------------------------------------------------------------------
// 2. Render cases, v1 vs v2 (the RENDERER.md integration cases)
// ------------------------------------------------------------------
const CASES = [
  // [set, icon, opts, label]
  ['phosphor', 'at', { variant: 'duotone' }, 'phosphor at duotone'],
  ['phosphor', 'binary', { variant: 'duotone' }, 'phosphor binary duotone'],
  ['phosphor', 'check', { variant: 'duotone' }, 'phosphor check duotone'],
  ['phosphor', 'circle', { variant: 'duotone' }, 'phosphor circle duotone'],
  ['phosphor', 'bridge', { variant: 'duotone' }, 'phosphor bridge duotone'],
  ['phosphor', 'at', { variant: 'duotone', transform: [0.866, 0.5, -0.5, 0.866, 0, 0] }, 'phosphor at duotone rotated'],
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
  ['sample', 'eye', { variant: 'filled' }, 'sample eye filled'],
  ['sample', 'lock', { variant: 'outline', weight: 0.5 }, 'sample lock weight +0.5'],
  ['heroicons', 'academic-cap', { variant: 'filled' }, 'heroicons academic-cap filled'],
  ['heroicons', 'academic-cap', { variant: 'solid-mini' }, 'heroicons academic-cap solid-mini'],
  ['heroicons', 'academic-cap', { variant: 'outline' }, 'heroicons academic-cap outline'],
  ['heroicons', 'document-currency-dollar', { variant: 'filled' }, 'heroicons doc-currency-dollar filled (worst-XOR v1)'],
  ['lucide', 'heart', { variant: 'solid-mini' }, 'lucide heart solid-mini fallback'],
  ['lucide', 'heart', { variant: 'nope' }, 'lucide heart unknown-variant fallback'],
  ['phosphor', 'spiral', { variant: 'outline' }, 'phosphor spiral outline (worst-XOR v1)'],
];

for (const [setName, iconName, opts, label] of CASES) {
  const r1 = render(models[setName], setName, iconName, opts);
  const r2 = render(models[setName + '_opt'], setName, iconName, opts);
  compareRenders(label, r1, r2);
}

// Wash-union specifics on v2 (single wash path, nonzero, no warnings).
for (const name of ['at', 'binary', 'check', 'circle', 'bridge']) {
  const r = render(models.phosphor_opt, 'phosphor', name, { variant: 'duotone' });
  const paths = parsePaths(r.svg);
  const wash = paths.filter(p => p.fill === '#2563eb');
  check('phosphor ' + name + ' v2: single wash path', wash.length === 1,
    wash.length + ' wash paths');
  check('phosphor ' + name + ' v2: wash fill-rule nonzero',
    wash.length === 1 && wash[0].fillRule === 'nonzero');
  check('phosphor ' + name + ' v2: no warnings', r.warnings.length === 0,
    JSON.stringify(r.warnings));
}

// Degenerate matrix still rejected on v2.
let degThrew = null;
try {
  render(models.sample_opt, 'sample', 'heart', { transform: [0, 0, 0, 0, 0, 0] });
} catch (e) { degThrew = e; }
check('v2 degenerate matrix throws RangeError',
  degThrew instanceof RangeError);

// Heart weight +0.5: delta applied, not capped (both versions).
for (const s of ['lucide', 'lucide_opt']) {
  const r = render(models[s], 'lucide', 'heart', { variant: 'outline', weight: 0.5 });
  check(s + ' heart +0.5: delta applied not capped',
    r.delta === 0.5 && !r.deltaCapped, 'delta=' + r.delta);
}

// ------------------------------------------------------------------
// 3. Morphs on decoded masters (animator.js)
// ------------------------------------------------------------------
function morphCheck(label, setName, aName, aVar, bName, bVar) {
  const m1a = models[setName].icons[aName].variants[aVar];
  const m1b = models[setName].icons[bName].variants[bVar];
  const m2a = R.decodeIcon(models[setName + '_opt'].icons[aName],
    models[setName + '_opt'].loops, models[setName + '_opt'].quant)
    .variants[aVar];
  const m2b = R.decodeIcon(models[setName + '_opt'].icons[bName],
    models[setName + '_opt'].loops, models[setName + '_opt'].quant)
    .variants[bVar];
  const plan1 = A.prepareMorph(m1a, m1b);
  const plan2 = A.prepareMorph(m2a, m2b);
  check(label + ': same signature', A.sameSignature(m1a, m1b) === A.sameSignature(m2a, m2b));
  const ev1 = JSON.stringify((plan1.events || []).map(e => e.kind || e.type));
  const ev2 = JSON.stringify((plan2.events || []).map(e => e.kind || e.type));
  check(label + ': same morph events', ev1 === ev2, ev1 + ' vs ' + ev2);
  for (const t of [0, 0.5, 1]) {
    const f1 = A.frameAt(plan1, t), f2 = A.frameAt(plan2, t);
    const r1 = R.SVGIcon({ icon: { variants: { outline: f1 } } });
    const r2 = R.SVGIcon({ icon: { variants: { outline: f2 } } });
    check(label + ' t=' + t + ': renders, no NaN',
      !/NaN/.test(r1.svg) && !/NaN/.test(r2.svg));
    const a1 = pathArea(parsePaths(r1.svg).flatMap(p => p.loops));
    const a2 = pathArea(parsePaths(r2.svg).flatMap(p => p.loops));
    check(label + ' t=' + t + ': frame area close (2%)', close(a1, a2, 0.02, 1),
      a1.toFixed(2) + ' vs ' + a2.toFixed(2));
  }
}
morphCheck('morph heart->eye', 'lucide', 'heart', 'outline', 'eye', 'outline');
morphCheck('morph heart outline->filled', 'lucide', 'heart', 'outline', 'heart', 'filled');
morphCheck('morph home->lock', 'sample', 'home', 'outline', 'lock', 'outline');

// ------------------------------------------------------------------
// Summary
// ------------------------------------------------------------------
console.log('\n' + passed + ' passed, ' + failed + ' failed');
if (failures.length) {
  console.log('failures:');
  failures.forEach(f => console.log('  - ' + f));
}
process.exit(failed ? 1 : 0);
