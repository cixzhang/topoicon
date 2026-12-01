#!/usr/bin/env node
'use strict';
// Build variants from a packaged model the way the runtime does (GR17).
//   node scripts/materialize.js model.bin requests.json > out.json
// requests: [{icon, style, weight, size}] -> {"icon|style|weight|size": {svg, source}}
// Set-level morph parameters come from the model's "params" source entry.
const fs = require('node:fs');
const V3 = require('../topology/v3-decoder.js');
const M = require('../topology/modulate.js');
const TV = require('../topology/variant-build.js');

const [modelPath, reqPath] = process.argv.slice(2);
const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(modelPath))), { lazy: true });
const params = model.sources && model.sources.params ? JSON.parse(model.sources.params) : undefined;
const out = {};
for (const q of JSON.parse(fs.readFileSync(reqPath, 'utf8'))) {
  const icon = model.icons[q.icon];
  if (!icon) continue;
  const key = [q.icon, q.style, q.weight, q.size].join('|');
  try {
    const r = TV.materialize(icon, q, { params });
    out[key] = { svg: M.toSvg(r.paths, r.size), source: r.source };
  } catch (e) {
    out[key] = { error: String(e && e.message || e) };
  }
}
process.stdout.write(JSON.stringify(out));
