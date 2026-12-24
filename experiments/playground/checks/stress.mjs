// node checks/stress.mjs <library> <style>: no build may fail, and settings should not change the number of parts or holes.
import {createRequire} from 'node:module';
import path from 'node:path';
import {here, load} from '../config.mjs';
const R = createRequire(import.meta.url)('./raster.cjs'), T = load(path.join(here, 'dist/engine.iife.js'));
const [lib, style] = process.argv.slice(2), names = T.names(lib), errors = [], changed = {};
let runs = 0;
if (style === 'pixel') {
  for (const st of ['outline', 'filled', 'duotone']) for (const n of names) for (const grid of [12, 16, 20, 24]) for (const o of [{}, {sharp: 1, ends: 1}, {size: 16, optical: true}]) {
    runs++; try {if (!T.build(n, {...T.drawn, style: st, pixel: true, grid, ...o}).ink) throw Error('empty')} catch (e) {errors.push([n, st, grid, e.message])}
  }
} else for (const n of names) {
  const ref = R.topo(R.raster(T.build(n, {...T.drawn, style}).ink));
  for (const sharp of [-1, -0.5, 0, 0.5, 1]) for (const weight of [100, 300, 500, 700, 900]) {
    runs++;
    try {
      const {ink} = T.build(n, {...T.drawn, style, sharp, ends: Math.max(0, sharp), weight});
      if (!ink || /NaN|undefined|Inf/.test(ink)) throw Error('bad path');
      if (R.topo(R.raster(ink)) !== ref) (changed[`corners ${sharp} weight ${weight}`] ??= []).push(n.split('/')[1]);
    } catch (e) {errors.push([n, sharp, weight, e.message])}
  }
}
console.log(`${lib} ${style}: ${runs} builds, ${errors.length} errors, ${Object.values(changed).flat().length} changed parts or holes`);
if (errors.length) console.log('  ', JSON.stringify(errors.slice(0, 5)));
for (const k in changed) if (!/weight (100|900)/.test(k)) console.log('  ', k + ':', changed[k].join(' '));
process.exitCode = errors.length ? 1 : 0;
