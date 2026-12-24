// Builds dist/engine.js (ES module, for page.tsx) and dist/engine.iife.js (for the checks).
// The stroke graph takes seconds per library, so it is worked out once and kept in dist/graph-<library>.json. --graph redoes it.
import {fork} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {build} from 'esbuild';
import {MODELS, STROKE, base64, here, iife, load, options} from './config.mjs';
const require = createRequire(import.meta.url), dist = path.join(here, 'dist');
fs.mkdirSync(dist, {recursive: true});
const libs = Object.keys(MODELS), one = process.argv[2] === '--one' ? process.argv[3] : null;
const licence = ['LICENSE-lucide'].map(f => fs.readFileSync(path.join(path.dirname(MODELS.lucide), f), 'utf8')).concat(['heroicons', 'phosphor'].map(l => l + '\n' + fs.readFileSync(path.join(here, 'data/LICENSE-' + l), 'utf8'))).join('\n\n').replaceAll('*/', '');
const engine = (list, graph, out, opts) => build({...opts, banner: {js: '/*!\n' + licence + '\n*/'}, entryPoints: [path.join(here, 'src/engine.ts')], outfile: path.join(dist, out), define: {MODELS: JSON.stringify(Object.fromEntries(list.map(l => [l, base64(l)]))), GRAPH: JSON.stringify(graph)}});

async function precompute(lib) {
  const R = require('./checks/raster.cjs'), rule = require('./src/duo-rule.cjs');
  await build({...iife, entryPoints: [path.join(here, 'src/pre.ts')], outfile: path.join(dist, `pre-${lib}.js`)});
  const g = load(path.join(dist, `pre-${lib}.js`)).pre(lib, new Uint8Array(fs.readFileSync(MODELS[lib])), STROKE[lib]);
  await engine([lib], g, `tmp-${lib}.js`, iife);
  let E = load(path.join(dist, `tmp-${lib}.js`));
  const closed = [];
  // which holes the fill morph closes: the choice nearest the drawn filled icon
  for (const n of E.names(lib)) if (E.has(n, 'filled')) {
    const ref = R.raster(E.build(n, {...E.drawn, style: 'filled', fillFrom: 'drawn'}).ink), count = (E.build(n, E.drawn).ink.match(/M/g) ?? []).length;
    let best = {mask: 0, iou: 0, join: null};
    // a shape cut open by a badge or a door can be closed between two line ends
    for (const join of [null, ...E.loose(n).slice(0, 10)]) for (let mask = 0; mask < Math.min(256, 1 << count); mask++) {
      if (join && mask > 31) break;
      let d; try {d = E.build(n, {...E.drawn, style: 'filled', mask, join}).ink} catch {continue}
      if (!d) continue;
      const iou = R.iou(R.raster(d), ref);
      // a badge also needs clear space around it, which closing cannot give: keep a closed gap only where the result is close
      if (iou > best.iou + 1e-6 && (!join || iou >= 0.9)) best = {mask, iou, join};
    }
    if (best.join) closed.push(n.split('/')[1]);
    g.fill[n] = {mask: best.mask, join: best.join, iou: +best.iou.toFixed(4)};
  }
  g.limit = {};
  for (const n of E.names(lib)) for (const base of ['outline', 'filled']) if (E.has(n, base)) {
    const topo = sharp => R.topo(R.raster(E.build(n, {...E.drawn, style: base, fillFrom: 'drawn', sharp, ends: sharp}).ink)), ref = topo(0);
    let safe = 0; for (const s of [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]) {if (topo(s) !== ref) break; safe = s}
    if (safe < 1) g.limit[n + '/' + base] = safe;
  }
  g.duo = {};
  let same = 0, all = 0;
  for (const n of E.names(lib)) {
    const d = rule(E.faces(n), STROKE[lib]), drawn = E.setBits(n);
    if (d) g.duo[n] = d;
    if (d && drawn?.some(Boolean)) {all++; if (JSON.stringify(drawn) === JSON.stringify(d.body)) same++}
  }
  fs.writeFileSync(path.join(dist, `graph-${lib}.json`), JSON.stringify(g));
  const ok = Object.entries(g.ok).filter(([k]) => k.endsWith('/outline')), fills = Object.values(g.fill).map(x => x.iou);
  console.log(`${lib}: graph clean on ${ok.filter(x => x[1]).length} of ${ok.length} outlines; filled by morph at 0.97 or better on ${fills.filter(x => x >= 0.97).length} of ${fills.length}; duotone body rule equals the drawn choice on ${same} of ${all}`);
  console.log(`  ${lib} sharpness limited:`, Object.entries(g.limit).map(x => x.join(' ').replace(lib + '/', '')).join(', ') || 'none');
  console.log(`  ${lib} gaps closed for the fill (${closed.length}):`, closed.join(' '));
  const bad = ok.filter(x => !x[1]).map(x => x[0].split('/')[1]); if (bad.length) console.log('  graph not clean:', bad.join(' '));
}

if (one) await precompute(one);
else {
  const todo = libs.filter(l => process.argv.includes('--graph') || !fs.existsSync(path.join(dist, `graph-${l}.json`)));
  await Promise.all(todo.map(l => new Promise((ok, no) => fork(new URL(import.meta.url), ['--one', l]).on('exit', c => (c ? no(Error(`${l} failed`)) : ok())))));
  const g = {};
  for (const l of libs) for (const [k, v] of Object.entries(JSON.parse(fs.readFileSync(path.join(dist, `graph-${l}.json`))))) if (k !== 'ok') g[k] = {...g[k], ...v};
  await engine(libs, g, 'engine.iife.js', iife);
  await engine(libs, g, 'engine.js', {...options, format: 'esm'});
  console.log('engine', fs.statSync(path.join(dist, 'engine.js')).size, 'bytes');
}
