#!/usr/bin/env node
/* Per-render cost of GR12 modifiers in Node: ms per icon, p50 / p95.
 *   node topology/measure_modifiers.js
 * Each sample renders the base icon and the modifier to an SVG string.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const V3 = require('./v3-decoder.js');
const R = require('./renderer.js');
const M = require('./modifiers.js');

const model = V3.decodeModel(V3.parse(new Uint8Array(
  fs.readFileSync(path.join(__dirname, 'model', 'lucide-model-v3.bin')))));
const names = Object.keys(model.icons);
const q = (a, p) => a.slice().sort((x, y) => x - y)[Math.floor(p * (a.length - 1))];
const result = {};
for (const mod of ['none', 'slash', 'badge', 'plus']) {
  const t = [];
  for (let i = 0; i < 1050; i++) {
    const icon = model.icons[names[(i * 7919) % names.length]];
    const t0 = process.hrtime.bigint();
    if (mod === 'none') R.SVGIcon({ variant: 'outline', icon, size: 24 });
    else M.render({ renderer: R, icon, modifier: mod, size: 24 });
    const ms = Number(process.hrtime.bigint() - t0) / 1e6;
    if (i >= 50) t.push(ms);
  }
  result[mod] = { p50: +q(t, 0.5).toFixed(3), p95: +q(t, 0.95).toFixed(3) };
}
console.log(JSON.stringify({ node: process.version, icons: names.length, ms_per_icon: result }, null, 1));
