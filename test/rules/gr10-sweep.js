'use strict';
// GR10 sweep over every shipped Lucide icon: roundness 0 / 0.5 / 1 at
// weight -0.25 / 0 / +0.25. Roundness 0 has no authored anchor in Lucide,
// so it must render as drawn and flag; roundness 1 is generated. Shared by test/rules/gr10-roundness.test.js
// and scripts/roundness-sweep.js.
const H = require('./harness');
const G = require('./geometry');

const WEIGHTS = [-0.25, 0, 0.25];
const ROUNDNESS = [0, 0.5, 1];

function run() {
  const model = H.lucideModel();
  const names = Object.keys(model.icons);
  const res = {icons: names.length, renders: 0, structure: [], overflow: [], crossings: [],
               pinchCrossings: [], clearance: [], noop: [], changed: {0: 0, 1: 0}, held: {0: 0, 1: 0},
               iconsChanged: {0: 0, 1: 0}, sharpChanged: [], flagged: 0,
               needSharpMaster: names.filter(n => H.R.sharpFeatures(model.icons[n].variants.outline) > 0).length};
  const now = () => Number(process.hrtime.bigint()) / 1e6;
  const cost = {base: [], 0: [], 1: []};
  for (const n of names) {
    const icon = model.icons[n];
    for (const w of WEIGHTS) {
      let t = now();
      const base = H.render(icon, {weight: w});
      cost.base.push(now() - t);
      const stroke = 2 + 2 * base.delta;
      const baseOver = H.frameOverflow(base.loops);
      const baseCross = G.crossings(base.loops);
      const baseClear = G.pairClearance(base.loops, stroke);
      for (const r of ROUNDNESS) {
        t = now();
        const out = H.render(icon, {weight: w, roundness: r});
        const ms = now() - t;
        res.renders++;
        const at = `${n} weight ${w} roundness ${r}`;
        if (r === 0.5) { if (out.svg !== base.svg) res.noop.push(at); continue; }
        if (r === 0) {
          // No Lucide glyph has an authored sharp master yet.
          if (out.svg !== base.svg) res.sharpChanged.push(at);
          if (out.roundFlag) res.flagged++;
          cost[0].push(ms);
          continue;
        }
        cost[r].push(ms);
        res.changed[r] += out.roundChanged;
        res.held[r] += out.roundHeld;
        if (out.svg !== base.svg) res.iconsChanged[r]++;
        if (out.surfaces !== base.surfaces || out.holes !== base.holes
            || out.loops.length !== base.loops.length) { res.structure.push(at); continue; }
        if (H.frameOverflow(out.loops) > baseOver + 0.005) res.overflow.push(at);
        if (G.crossings(out.loops) > baseCross) {
          (G.selfTouches(base.loops, 0.02) ? res.pinchCrossings : res.crossings).push(at);
        }
        for (const [k, d] of G.pairClearance(out.loops, stroke)) {
          const before = baseClear.has(k) ? baseClear.get(k) : stroke;
          if (d < Math.min(before, stroke) - 0.02) {
            res.clearance.push(`${at}: loops ${k} ${before.toFixed(2)}u -> ${d.toFixed(2)}u`);
            break;
          }
        }
      }
    }
  }
  const pct = (a, p) => { const s = a.slice().sort((x, y) => x - y); return +s[Math.floor(p * (s.length - 1))].toFixed(3); };
  res.costMs = {};
  for (const k of Object.keys(cost)) res.costMs[k] = {p50: pct(cost[k], 0.5), p95: pct(cost[k], 0.95)};
  return res;
}

let cached = null;
module.exports = {run, once: () => cached || (cached = run()), WEIGHTS, ROUNDNESS};
