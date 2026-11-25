#!/usr/bin/env node
'use strict';
// Export a model as a family of static SVG files, one per style × weight
// × size, for asset libraries that store icons as files.
//
//   node scripts/export-svg-family.js --model m.bin --out dir
//     [--styles outline,filled] [--weights 300,400,500,600,700] [--sizes 24]
//     [--pattern '{name}_{Style}_{size}_WGHT{weight}.svg'] [--names a,b]
//     [--stroke-500 2] [--stroke-per-100 0.25]
//
// A master stored exactly (GR1) is written byte for byte as its source path
// data. Every other file is generated from the nearest anchor master
// (resolveMaster + SVGIcon). manifest.json lists each file with
// "exact" or "generated", so a reviewer sees which files need a look.
const fs = require('node:fs');
const path = require('node:path');
const R = require('../topology/renderer.js');
const V3 = require('../topology/v3-decoder.js');

function args(argv) {
  const o = {};
  for (let i = 2; i < argv.length; i += 2) o[argv[i].replace(/^--/, '')] = argv[i + 1];
  return o;
}

function fileName(pattern, f) {
  return pattern.replace(/\{(\w+)\}/g, (m, k) => {
    if (k === 'Style') return f.style.charAt(0).toUpperCase() + f.style.slice(1);
    if (!(k in f)) throw new Error('unknown pattern field {' + k + '}');
    return String(f[k]);
  });
}

function exportFamily(model, opts) {
  const styles = (opts.styles || 'outline,filled').split(',');
  const weights = (opts.weights || '500').split(',').map(Number);
  const sizes = (opts.sizes || '24').split(',').map(Number);
  const pattern = opts.pattern || '{name}-{style}-{weight}-{size}.svg';
  const s500 = Number(opts['stroke-500'] || 2), per100 = Number(opts['stroke-per-100'] || 0.25);
  const stroke = (w) => s500 + (w - 500) / 100 * per100;
  const names = opts.names ? opts.names.split(',') : Object.keys(model.icons).sort();
  const files = [];
  for (const name of names) {
    const icon = model.icons[name];
    if (!icon) throw new Error('no icon ' + name);
    for (const style of styles) for (const weight of weights) for (const size of sizes) {
      const pick = R.resolveMaster(icon, {style, weight, size}, stroke);
      if (!icon.variants[pick.variant] || (pick.variant.split(/[@/]/)[0] !== style)) continue;  // style missing
      const r = R.SVGIcon({icon, variant: pick.variant, weight: pick.weight, size});
      files.push({file: fileName(pattern, {name, style, weight, size}), name, style, weight, size,
                  source: r.exact ? 'exact' : 'generated', variant: pick.variant,
                  warnings: r.warnings, svg: r.svg});
    }
  }
  return files;
}

function main() {
  const o = args(process.argv);
  if (!o.model || !o.out) {
    console.error('usage: export-svg-family.js --model m.bin --out dir [options]');
    process.exit(2);
  }
  const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(o.model))));
  const files = exportFamily(model, o);
  fs.mkdirSync(o.out, {recursive: true});
  for (const f of files) fs.writeFileSync(path.join(o.out, f.file), f.svg + '\n');
  const manifest = files.map(({svg, ...rest}) => rest);
  fs.writeFileSync(path.join(o.out, 'manifest.json'), JSON.stringify(manifest, null, 1) + '\n');
  const exact = files.filter(f => f.source === 'exact').length;
  console.log(`${files.length} files (${exact} exact, ${files.length - exact} generated) -> ${o.out}`);
}

if (require.main === module) main();
module.exports = {exportFamily, fileName};
