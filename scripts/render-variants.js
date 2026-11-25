#!/usr/bin/env node
'use strict';
// Render variants the runtime would generate, for the packager's scoring.
//   node scripts/render-variants.js model.bin requests.json > out.json
// requests: [{icon, style, weight, size}] -> {"icon|style|weight|size": svg,
//   _flags: {"icon|style|weight|size": [containment flags]}}
const fs = require('node:fs');
const R = require('../topology/renderer.js');
const V3 = require('../topology/v3-decoder.js');
const [modelPath, reqPath] = process.argv.slice(2);
const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(modelPath))), {lazy: true});
const out = {_flags: {}};
for (const q of JSON.parse(fs.readFileSync(reqPath, 'utf8'))) {
  const icon = model.icons[q.icon];
  if (!icon) continue;
  const pick = R.resolveMaster(icon, {style: q.style, weight: q.weight, size: q.size});
  const r = R.SVGIcon({icon, variant: pick.variant, weight: pick.weight, size: 24, colors: {ink: '#000'}});
  const key = [q.icon, q.style, q.weight, q.size].join('|');
  out[key] = r.svg;
  const flags = r.warnings.filter((w) => /^containment:/.test(w));
  if (flags.length) out._flags[key] = flags;
}
process.stdout.write(JSON.stringify(out));
