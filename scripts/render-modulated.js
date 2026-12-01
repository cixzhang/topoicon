#!/usr/bin/env node
'use strict';
// Weight-modulation renders for the packager (GR17).
//   node scripts/render-modulated.js < jobs.json > out.json
// jobs: {params?, jobs: [{key, paths: [{rule, d}], deltas: [number], size?}]}
//   size: scale the paths to size/24 first and modulate inside a size frame (GR9)
// out:  {key: [svg per delta]} ({key: {error}} when a path cannot be read)
const M = require('../topology/modulate.js');

let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const req = JSON.parse(input);
  const mine = {};
  for (const k of Object.keys(req.params || {})) if (M.PARAMS[k]) mine[k] = req.params[k];   // the set table also holds other morphs' names
  req.params = mine;
  const params = M.resolveParams(req.params);
  const out = {};
  for (const job of req.jobs) {
    try {
      const size = job.size || 24;
      const src = size === 24 ? job.paths : M.scalePaths(job.paths, size / 24);
      const prepared = M.prepare(src, size === 24 ? params : M.resolveParams(req.params, { frameMax: size }));
      out[job.key] = job.deltas.map((d) => M.toSvg(M.apply(prepared, d), size));
    } catch (e) {
      out[job.key] = { error: String(e && e.message || e) };
    }
  }
  process.stdout.write(JSON.stringify(out));
});
