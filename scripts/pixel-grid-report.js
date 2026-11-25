#!/usr/bin/env node
'use strict';
// GR16 report: invariants and cost of the pixel grid at each resolution.
//   node scripts/pixel-grid-report.js [model.bin] > report.json
const fs = require('node:fs');
const path = require('node:path');
const V3 = require('../topology/v3-decoder.js');
const P = require('../topology/pixel.js');
const file = process.argv[2] || path.join(__dirname, '..', 'topology', 'model', 'lucide-model-v3.bin');
const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(file))), {lazy: true});
const GRIDS = [8, 10, 12, 16, 24];

function holeCount(master, grid) {
  const cell = (24 / grid) ** 2;
  let n = 0;
  for (const s of master.surfaces) {
    for (const h of s.holes) {
      let a = 0;
      for (let k = 0; k < h.length; k++) { const p = h[k], q = h[(k + 1) % h.length]; a += p[0] * q[1] - q[0] * p[1]; }
      if (Math.abs(a / 2) >= cell) n++;
    }
  }
  return n;
}

const out = {};
for (const grid of GRIDS) {
  const ms = [];
  let n = 0, partsKept = 0, countersKept = 0, countersTotal = 0, symKept = 0, symTotal = 0, frame = 0;
  for (const name of Object.keys(model.icons)) {
    const master = model.icons[name].variants.outline;
    if (!master || !master.surfaces || !master.surfaces.length) continue;
    const t = process.hrtime.bigint();
    const r = P.pixelate(master, {grid});
    ms.push(Number(process.hrtime.bigint() - t) / 1e6);
    n++;
    // frame: cells only, so the path stays in 0..24
    if (/^[MHVZ0-9. ]*$/.test(r.d)) frame++;
    // parts: every surface covers at least one ink cell
    const ok = master.surfaces.every((s) => {
      const pc = P._coverage([s], grid);
      for (let k = 0; k < pc.length; k++) if (pc[k] > 0 && r.cells[k]) return true;
      return false;
    });
    if (ok) partsKept++;
    // counters: holes of at least one cell stay enclosed
    const want = holeCount(master, grid);
    if (want) { countersTotal++; if (P._cellCounters(r.cells, grid) >= Math.min(want, 1)) countersKept++; }
    if (r.symmetric) {
      symTotal++;
      let same = true;
      for (let rr = 0; rr < grid && same; rr++) for (let c = 0; c < grid; c++) if (r.cells[rr * grid + c] !== r.cells[rr * grid + grid - 1 - c]) { same = false; break; }
      if (same) symKept++;
    }
  }
  ms.sort((a, b) => a - b);
  out[grid] = {icons: n, frame, parts_kept: partsKept, counters_open: `${countersKept}/${countersTotal}`,
    symmetric_kept: `${symKept}/${symTotal}`, ms_p50: +ms[Math.floor(ms.length / 2)].toFixed(2), ms_p95: +ms[Math.floor(ms.length * 0.95)].toFixed(2)};
}
process.stdout.write(JSON.stringify(out, null, 1) + '\n');
