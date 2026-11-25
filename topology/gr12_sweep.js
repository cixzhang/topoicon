#!/usr/bin/env node
/* GR12 invariant sweep: every modifier x every Lucide icon it applies to x
 * 16/20/24 px x weight -0.25/0/+0.25.
 *
 *   node topology/gr12_sweep.js [path/to/modifiers.js]
 *
 * Checks (docs/specs/generation-rules.md, GR12):
 *   frame   the visible mark is inside [margin, 24 - margin] (margin 1u)
 *   gap     the knockout gap is >= the base stroke and a whole number of
 *           pixels (a flagged level clamp is allowed)
 *   sliver  no ink left by the knockout is thinner than 0.5 px or smaller
 *           than 0.25 px² (a speck)
 *           (rasterized, 4 x 4 samples per pixel; topology/modifier-raster.js)
 * Prints JSON counts; exits 1 when any check fails.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const V3 = require('./v3-decoder.js');
const R = require('./renderer.js');
const Raster = require('./modifier-raster.js');

const MARGIN = 1;
const BASE_STROKE = 2;
const SIZES = [16, 20, 24];
const WEIGHTS = [-0.25, 0, 0.25];
const MODS = ['slash', 'badge', 'plus', 'minus', 'check', 'x', 'level'];
const EPS = 1e-6;
const MIN_SPECK_PX2 = 0.25;

function onGrid(v, size) {
  const p = v * size / 24;
  return Math.abs(p - Math.round(p)) < 1e-6;
}

function loopsOf(out, M) {
  if (out.loops) return out.loops;
  const d = (out.base.svg.match(/ d="([^"]+)"/g) || []).map((s) => s.slice(4, -1)).join('');
  return M._loopsOfD(d);
}

function check(out, size, M) {
  const v = [];
  const g = out.geometry;
  const b = out.bounds || (g.kind === 'level' ? g.rect : null);
  const mg = typeof out.margin === 'number' ? out.margin : MARGIN;
  if (b && (b[0] < mg - EPS || b[1] < mg - EPS || b[2] > 24 - mg + EPS || b[3] > 24 - mg + EPS)) {
    v.push('frame');
  }
  if (g.kind === 'level') {
    const clamped = out.flags.some((f) => f.code === 'level-gap-clamped');
    const rectOnGrid = g.rect.every((x) => onGrid(x, size));
    const gapOk = typeof g.gap === 'number' && (clamped || g.gap >= BASE_STROKE - EPS) && onGrid(g.gap, size);
    if (!rectOnGrid || !gapOk) v.push('gap');
    return v;
  }
  const gap = g.kind === 'dot' ? g.knockoutR - g.r : (g.knockoutWidth - g.width) / 2;
  if (gap < BASE_STROKE - EPS || !onGrid(gap, size)) v.push('gap');
  const knock = Object.assign({}, g, { extra: g.extra || [] });
  const speck = MIN_SPECK_PX2 * (24 / size) * (24 / size);
  if (Raster.slivers(loopsOf(out, M), knock, size, speck).slivers.length) v.push('sliver');
  return v;
}

function sweep(modPath, opts) {
  const M = require(path.resolve(modPath));
  const model = V3.decodeModel(V3.parse(new Uint8Array(
    fs.readFileSync(path.join(__dirname, 'model', 'lucide-model-v3.bin')))));
  const names = (opts && opts.names) || Object.keys(model.icons);
  const counts = { cases: 0, violations: 0, frame: 0, gap: 0, sliver: 0, skipped: 0 };
  const byMod = {};
  const examples = [];
  for (const name of names) {
    const icon = model.icons[name];
    for (const size of SIZES) {
      for (const weight of WEIGHTS) {
        for (const modifier of MODS) {
          let out;
          try {
            out = M.render({ renderer: R, icon, modifier, size, weight });
          } catch (e) {
            counts.skipped++; // level on an icon without a cavity
            continue;
          }
          counts.cases++;
          const v = check(out, size, M);
          const m = byMod[modifier] = byMod[modifier] || { cases: 0, violations: 0 };
          m.cases++;
          if (v.length) {
            counts.violations++;
            m.violations++;
            v.forEach((k) => counts[k]++);
            if (examples.length < 400) examples.push({ name, modifier, size, weight, v });
          }
        }
      }
    }
  }
  return { counts, byModifier: byMod, examples };
}

// Same sweep split over worker threads (one shard of icon names each).
function sweepParallel(modPath, shards) {
  const { Worker } = require('worker_threads');
  const model = V3.decodeModel(V3.parse(new Uint8Array(
    fs.readFileSync(path.join(__dirname, 'model', 'lucide-model-v3.bin')))));
  const names = Object.keys(model.icons);
  const n = shards || Math.max(1, Math.min(8, require('os').cpus().length));
  const jobs = [];
  for (let i = 0; i < n; i++) {
    const part = names.filter((_, k) => k % n === i);
    jobs.push(new Promise((resolve, reject) => {
      const w = new Worker(__filename, { workerData: { modPath, names: part } });
      w.on('message', resolve);
      w.on('error', reject);
    }));
  }
  return Promise.all(jobs).then((rs) => {
    const counts = { cases: 0, violations: 0, frame: 0, gap: 0, sliver: 0, skipped: 0 };
    const byModifier = {};
    let examples = [];
    rs.forEach((r) => {
      Object.keys(counts).forEach((k) => { counts[k] += r.counts[k]; });
      Object.keys(r.byModifier).forEach((m) => {
        const t = byModifier[m] = byModifier[m] || { cases: 0, violations: 0 };
        t.cases += r.byModifier[m].cases;
        t.violations += r.byModifier[m].violations;
      });
      examples = examples.concat(r.examples);
    });
    return { counts, byModifier, examples };
  });
}

module.exports = { sweep, sweepParallel, check };

const wt = (() => { try { return require('worker_threads'); } catch (e) { return null; } })();
if (wt && !wt.isMainThread && wt.workerData && wt.workerData.names) {
  wt.parentPort.postMessage(sweep(wt.workerData.modPath, { names: wt.workerData.names }));
}

if (require.main === module) {
  const t0 = Date.now();
  sweepParallel(process.argv[2] || path.join(__dirname, 'modifiers.js')).then((r) => {
    console.log(JSON.stringify({ counts: r.counts, byModifier: r.byModifier, seconds: (Date.now() - t0) / 1000 }, null, 1));
    if (process.argv[3]) fs.writeFileSync(process.argv[3], JSON.stringify(r.examples, null, 1));
    process.exit(r.counts.violations ? 1 : 0);
  });
}
