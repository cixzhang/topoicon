#!/usr/bin/env node
'use strict';
// Fill candidates for the packager (GR8 fill morph, per-glyph strategy).
//   node scripts/fill-candidates.js < jobs.json > out.json
// jobs: {params?, maxHoles?, jobs: [{key, paths}]}
// out: {key: {holes, defaultMask, cands: [{mask, svg}]}}: the default rule
// first, then every subset of the first maxHoles holes (bit i of mask = the
// hole with contour id i is filled).
const M = require('../topology/modulate.js');
const F = require('../topology/fill-morph.js');

let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const req = JSON.parse(input), out = {}, lim = req.maxHoles || 6;
  for (const job of req.jobs) {
    try {
      const hs = F.holes(job.paths, req.params), ids = hs.map((h) => h.id).slice(0, lim);
      const toMask = (list) => list.reduce((a, id) => a + 2 ** id, 0);
      const dflt = toMask(F.defaultFill(hs, req.params));
      const masks = [dflt];
      for (let m = 0; m < 2 ** ids.length; m++) {
        const mask = toMask(ids.filter((_, i) => (m >> i) & 1));
        if (masks.indexOf(mask) < 0) masks.push(mask);
      }
      out[job.key] = { holes: hs, defaultMask: dflt,
        cands: masks.map((mask) => ({ mask, svg: M.toSvg(F.fill(job.paths, { mask }, req.params)) })) };
    } catch (e) {
      out[job.key] = { error: String(e && e.message || e) };
    }
  }
  process.stdout.write(JSON.stringify(out));
});
