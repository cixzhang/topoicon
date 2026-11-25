#!/usr/bin/env node
/* Visual QA for the optimized (v2) models: renders v1 vs v2 side by
 * side at 96px for the integration cases + morph frames, plus (when
 * topology/size-opt-validation.json exists) the worst-XOR icons with
 * the ORIGINAL svg beside the v2 rebuild.
 *
 * Usage: node topology/render_opt_qa.js
 * Output: topology/renders/opt-qa.html (screenshot with headless
 * Chromium: see topology/renders/opt-qa.png)
 */
'use strict';

const fs = require('fs');
const path = require('path');
const R = require('./renderer.js');
const A = require('./animator.js');

const ROOT = path.join(__dirname, '..');
const MODEL_DIR = path.join(__dirname, 'model');
const RENDER_DIR = path.join(__dirname, 'renders');

const SETS = ['sample', 'lucide', 'phosphor', 'heroicons'];
const models = {};
for (const s of SETS) {
  models[s] = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model.json'), 'utf8'));
  models[s + '_opt'] = JSON.parse(fs.readFileSync(
    path.join(MODEL_DIR, s + '-model-opt.json'), 'utf8'));
}

function render(model, iconName, opts) {
  return R.SVGIcon(Object.assign({
    icon: model.icons[iconName], size: 96,
    model: model.version === 2 ? model : undefined
  }, opts || {})).svg;
}

function scaleSvg(svg, size) {
  return svg.replace(/width="\d+"/, 'width="' + size + '"')
    .replace(/height="\d+"/, 'height="' + size + '"');
}

const rows = [];
function row(label, cells) { rows.push({ label, cells }); }

const CASES = [
  ['phosphor', 'at', { variant: 'duotone' }, 'phosphor at duotone (wash union)'],
  ['phosphor', 'check', { variant: 'duotone' }, 'phosphor check duotone (plate wash)'],
  ['phosphor', 'binary', { variant: 'duotone' }, 'phosphor binary duotone'],
  ['phosphor', 'circle', { variant: 'duotone' }, 'phosphor circle duotone'],
  ['lucide', 'eye', { variant: 'filled' }, 'lucide eye filled'],
  ['lucide', 'eye', { variant: 'duotone' }, 'lucide eye duotone (pupil only)'],
  ['lucide', 'heart', { variant: 'outline', weight: 0.5 }, 'lucide heart weight +0.5'],
  ['lucide', 'heart', { variant: 'outline', weight: -0.5 }, 'lucide heart weight -0.5'],
  ['lucide', 'aperture', { variant: 'outline', weight: 0.5 }, 'lucide aperture weight +0.5'],
  ['lucide', 'target', { variant: 'outline' }, 'lucide target (v1 worst XOR)'],
  ['phosphor', 'spiral', { variant: 'outline' }, 'phosphor spiral (v1 worst XOR)'],
  ['heroicons', 'academic-cap', { variant: 'solid-mini' }, 'heroicons academic-cap solid-mini'],
  ['heroicons', 'document-currency-dollar', { variant: 'filled' }, 'heroicons doc-currency-dollar filled (v1 worst XOR)'],
  ['lucide', 'heart', { variant: 'outline', size: 16 }, 'lucide heart 16px (opsz)'],
];

for (const [setName, iconName, opts, label] of CASES) {
  const v1 = scaleSvg(render(models[setName], iconName, opts), 96);
  const v2 = scaleSvg(render(models[setName + '_opt'], iconName, opts), 96);
  row(label, [
    { title: 'v1', svg: v1 },
    { title: 'v2 (optimized)', svg: v2 }
  ]);
}

// Morph frames: heart->eye and heart outline->filled at t = 0, 0.5, 1.
function morphRow(label, setName, aName, aVar, bName, bVar) {
  const cells = [];
  for (const [tag, model, a, b] of [
    ['v1', models[setName], models[setName].icons[aName].variants[aVar],
     models[setName].icons[bName].variants[bVar]],
    ['v2', models[setName + '_opt'],
     R.decodeIcon(models[setName + '_opt'].icons[aName],
       models[setName + '_opt'].loops, models[setName + '_opt'].quant).variants[aVar],
     R.decodeIcon(models[setName + '_opt'].icons[bName],
       models[setName + '_opt'].loops, models[setName + '_opt'].quant).variants[bVar]]
  ]) {
    const plan = A.prepareMorph(a, b);
    for (const t of [0, 0.5, 1]) {
      const frame = A.frameAt(plan, t);
      const svg = scaleSvg(R.SVGIcon({
        icon: { variants: { outline: frame } }, size: 96 }).svg, 96);
      cells.push({ title: tag + ' t=' + t, svg });
    }
  }
  row(label, cells);
}
morphRow('morph heart outline -> eye outline', 'lucide', 'heart', 'outline', 'eye', 'outline');
morphRow('morph heart outline -> filled', 'lucide', 'heart', 'outline', 'heart', 'filled');

// Worst-XOR rows (v2 validation): original SVG vs v2 rebuild.
const valPath = path.join(__dirname, 'size-opt-validation.json');
if (fs.existsSync(valPath)) {
  const val = JSON.parse(fs.readFileSync(valPath, 'utf8'));
  const svgPaths = {
    lucide: { outline: ['node_modules/lucide-static/icons', '.svg', 1],
              filled: ['node_modules/lucide-extended-static/icons', '-filled.svg', 1] },
    phosphor: { outline: ['node_modules/@phosphor-icons/core/assets/regular', '.svg', 1],
                filled: ['node_modules/@phosphor-icons/core/assets/fill', '-fill.svg', 1] },
    heroicons: { outline: ['node_modules/heroicons/24/outline', '.svg', 1],
                 filled: ['node_modules/heroicons/24/solid', '.svg', 1],
                 'solid-mini': ['node_modules/heroicons/20/solid', '.svg', 1] }
  };
  for (const setName of ['lucide', 'phosphor', 'heroicons']) {
    if (!val.sets[setName]) continue; // validation run not finished yet
    const worst = (val.sets[setName].masters.worst || []).slice(0, 3);
    for (const [name, variant, xor, rel] of worst) {
      const spec = svgPaths[setName][variant];
      if (!spec) continue;
      const origPath = path.join(ROOT, spec[0], name + spec[1]);
      if (!fs.existsSync(origPath)) continue;
      let orig = fs.readFileSync(origPath, 'utf8');
      // Normalize the original to 96px for display. Only touch the
      // opening <svg> tag's own width/height attributes — a bare
      // /width="..."/ regex would also match stroke-width="1.5"
      // (heroicons outline files have no width/height attrs).
      orig = orig.replace(/^<svg[^>]*>/, tag => {
        if (/\swidth="/.test(tag)) {
          return tag.replace(/\swidth="[^"]*"/, ' width="96"')
            .replace(/\sheight="[^"]*"/, ' height="96"');
        }
        return tag.replace('<svg', '<svg width="96" height="96"');
      });
      const v2 = scaleSvg(render(models[setName + '_opt'], name, { variant }), 96);
      row(setName + ' ' + name + ':' + variant + ' — v2 worst XOR '
        + xor.toFixed(2) + 'u² (rel ' + rel.toFixed(4) + ')',
        [{ title: 'original SVG', svg: orig },
         { title: 'v2 rebuild', svg: v2 }]);
    }
  }
}

const css = `
body { font-family: -apple-system, system-ui, sans-serif; margin: 24px;
  background: #fff; color: #111; }
h1 { font-size: 20px; margin: 0 0 4px; }
p.sub { color: #555; margin: 0 0 20px; font-size: 13px; }
table { border-collapse: collapse; }
td, th { border: 1px solid #ddd; padding: 8px; vertical-align: top;
  text-align: center; }
th { background: #f5f5f5; font-size: 12px; }
td.label { text-align: left; font-size: 13px; max-width: 240px; }
.cell-title { font-size: 11px; color: #555; margin-bottom: 4px; }
svg { display: block; margin: 0 auto; background:
  repeating-conic-gradient(#f0f0f0 0% 25%, #fff 0% 50%) 0 0 / 16px 16px; }
`;
let html = '<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
  + css + '</style></head><body>'
  + '<h1>Optimized (v2) model — visual QA: v1 vs v2 at 96px</h1>'
  + '<p class="sub">Each row: the same render from the v1 model and the '
  + 'v2 (DP 0.05u + 0.1u quantization + delta + loop dedup) model. '
  + 'Morph rows show t = 0 / 0.5 / 1. Worst-XOR rows compare the original '
  + 'upstream SVG with the v2 rebuild.</p><table>';
for (const r of rows) {
  html += '<tr><td class="label">' + r.label + '</td>';
  for (const c of r.cells) {
    html += '<td><div class="cell-title">' + c.title + '</div>' + c.svg + '</td>';
  }
  html += '</tr>';
}
html += '</table></body></html>';

const outPath = path.join(RENDER_DIR, 'opt-qa.html');
fs.writeFileSync(outPath, html);
console.log('wrote ' + outPath + ' (' + rows.length + ' rows)');
