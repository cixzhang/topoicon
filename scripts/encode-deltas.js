#!/usr/bin/env node
'use strict';
// Point deltas for the packager (GR1 tier 2, GR17).
//   node scripts/encode-deltas.js < jobs.json > out.json
// jobs: {params?, jobs: [{key, master: [{rule,d}], source: [{rule,d}],
//         morphs: [[name, params]], tolerance?}]}
//   tolerance: SVG units (point-delta-encode.js PARAMS.deltaTolerance when absent; 0 = exact)
// Each master is coded against the source after its morphs (and the
// unmodulated source paths as extra candidates), then decoded again with
// the runtime decoder. out: {key: {hex, bytes, fullBytes, svg, maxErrorU, toleranceU} | {error}}
// where svg is the decoded variant (for the gate when maxErrorU > 0).
const M = require('../topology/modulate.js');
const PD = require('../topology/point-delta-encode.js');
const TV = require('../topology/variant-build.js');

let input = '';
process.stdin.on('data', (c) => { input += c; });
process.stdin.on('end', () => {
  const req = JSON.parse(input);
  const out = {};
  for (const job of req.jobs) {
    try {
      let pred = job.source;
      for (const [name, params] of job.morphs || []) pred = TV.MORPHS[name](pred, params || {}, req.params);
      const rep = PD.encodeReport(job.master, pred, job.source, job.tolerance);
      if (!rep) { out[job.key] = { error: 'not exactly codable' }; continue; }
      const bytes = rep.bytes;
      const back = PD.decode(bytes, pred, job.source);
      if (!rep.maxErrorU) {
        const same = back.length === job.master.length && back.every((p, i) =>
          p.rule === job.master[i].rule &&
          JSON.stringify(PD.exactTokens(p.d).tokens) === JSON.stringify(PD.exactTokens(job.master[i].d).tokens));
        if (!same) { out[job.key] = { error: 'round trip mismatch' }; continue; }
      }
      out[job.key] = { hex: Buffer.from(bytes).toString('hex'), bytes: bytes.length,
                       fullBytes: PD.fullBytes(job.master), svg: M.toSvg(back, ((job.morphs || []).find((m) => m[0] === 'size') || [0, {}])[1].px), maxErrorU: rep.maxErrorU, toleranceU: rep.toleranceU };
    } catch (e) {
      out[job.key] = { error: String(e && e.message || e) };
    }
  }
  process.stdout.write(JSON.stringify(out));
});
