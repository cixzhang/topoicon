// node checks/concentric.mjs <library>: softened corners that share a centre must keep sharing it.
import fs from 'node:fs';
import path from 'node:path';
import {build} from 'esbuild';
import {STROKE, base64, here, iife, load} from '../config.mjs';
const lib = process.argv[2], out = path.join(here, `dist/concentric-${lib}.js`);
await build({...iife, entryPoints: [path.join(here, 'checks/concentric.ts')], outfile: out, define: {MODEL: JSON.stringify(base64(lib)), LIB: JSON.stringify(lib), SW: String(STROKE[lib]), GRAPH: fs.readFileSync(path.join(here, `dist/graph-${lib}.json`), 'utf8')}});
const r = load(out).run();
for (const k in r) console.log(`${lib} corners ${k}: ${r[k].bad} of ${r[k].groups} groups off centre, worst ${r[k].worst}; icons with uneven corners: ${r[k].uw || 'none'}`);
process.exitCode = Object.values(r).some(x => x.bad) ? 1 : 0;
