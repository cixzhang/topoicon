#!/usr/bin/env node
'use strict';
// Weight-modulation renders for the packager (GR17).
//   node scripts/render-modulated.js < jobs.json > out.json
// jobs: {params?, jobs: [{key, paths: [{rule, d}], deltas: [number]}]}
// out:  {key: [svg per delta]} ({key: {error}} when a path cannot be read)
const M = require('../topology/modulate.js');

let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const req = JSON.parse(input);
  const params = M.resolveParams(req.params);
  const out = {};
  for (const job of req.jobs) {
    try {
      const prepared = M.prepare(job.paths, params);
      out[job.key] = job.deltas.map((d) => M.toSvg(M.apply(prepared, d)));
    } catch (e) {
      out[job.key] = { error: String(e && e.message || e) };
    }
  }
  process.stdout.write(JSON.stringify(out));
});
