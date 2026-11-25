#!/usr/bin/env node
'use strict';
// Rules report: what each generation rule does to each glyph.
//
//   node scripts/rules-report.js [--model <v3 .bin>] [--names a,b,c] [--out dist/rules-report.html]
//
// Default input: the shipped Lucide model and the rule fixtures. Pass a
// model built with `encode_v3.py --svg-dir` to report on a private set.
const fs = require('node:fs');
const path = require('node:path');
const H = require('../test/rules/harness');

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : def;
}
const modelPath = arg('--model', null);
const model = modelPath
  ? H.V3.decodeModel(H.V3.parse(new Uint8Array(fs.readFileSync(modelPath))))
  : H.lucideModel();
const names = (arg('--names', null) || (modelPath ? Object.keys(model.icons).join(',') : H.FIXTURES.join(',')))
  .split(',').filter(n => model.icons[n]);
const out = arg('--out', path.join(__dirname, '..', 'dist', 'rules-report.html'));

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const cell = (svg) => `<td class=ic>${svg}</td>`;

function rowsFor(name) {
  const icon = model.icons[name];
  const rows = [];
  // GR4 / GR7: weight from the master, with clamps flagged.
  const ws = [-0.5, -0.25, 0, 0.25, 0.5];
  const rs = ws.map(w => H.render(icon, {weight: w, size: 48, colors: {ink: '#111'}}));
  const clamps = rs.filter(r => r.deltaCapped).map(r => `${r.deltaRequested}→${r.delta.toFixed(2)}u (${r.capReason})`);
  rows.push({rule: 'GR4 / GR7 weight', stills: rs.map(r => r.svg),
             caps: ws.map(w => `weight ${w}`),
             metrics: `surfaces ${rs[2].surfaces}, holes ${rs[2].holes}; structure kept at every weight: ${rs.every(r => r.surfaces === rs[2].surfaces && r.holes === rs[2].holes)}`,
             flags: clamps});
  // GR3: inferred roles (dots protected) when the renderer exposes them.
  const outline = icon.variants.outline;
  if (H.R._isDot && outline && outline.surfaces) {
    const dots = outline.surfaces.filter(H.R._isDot).length;
    rows.push({rule: 'GR3 roles', stills: [], caps: [],
               metrics: `${dots} dot surface(s) of ${outline.surfaces.length}`, flags: []});
  }
  // GR6: frame overflow at a heavy weight.
  const heavy = H.render(icon, {weight: 0.5});
  const over = H.frameOverflow(heavy.loops);
  rows.push({rule: 'GR6 frame', stills: [], caps: [],
             metrics: `overflow at +0.5u: ${over.toFixed(2)}u`, flags: over > 0.01 ? ['outside the 24x24 frame'] : []});
  // GR10: roundness. Sharp comes from an authored anchor (flagged when
  // missing); round is generated, with held fillets flagged.
  const rr = [0, 0.5, 1].map(r => H.render(icon, {roundness: r, size: 48, colors: {ink: '#111'}}));
  rows.push({rule: 'GR10 roundness', stills: rr.map(r => r.svg), caps: ['roundness 0', 'roundness 0.5', 'roundness 1'],
             metrics: `sharp: ${rr[0].roundMode}; round: ${rr[2].roundChanged} corner(s) filleted; structure kept: ${rr.every(r => r.surfaces === rr[1].surfaces && r.holes === rr[1].holes)}`,
             flags: [].concat(rr[0].roundFlag ? [`roundness 0: ${rr[0].roundFlag}`] : [],
                              rr[2].roundHeld ? [`roundness 1: ${rr[2].roundHeld} corner(s) held by a guard`] : [])});
  // GR9: small sizes, with features that die flagged.
  const sz = [24, 20, 16, 12].map(s => H.render(icon, {size: s, colors: {ink: '#111'}}));
  rows.push({rule: 'GR9 size', stills: sz.map(r => r.svg), caps: ['24px', '20px', '16px', '12px'],
             metrics: `applied size compensation: ${sz.map(r => r.delta.toFixed(2)).join(' / ')}u`,
             flags: sz.flatMap(r => r.warnings.filter(w => /death|opsz/.test(w)).map(w => `${r.size}px: ${w}`))});
  return rows;
}

let body = '';
let flagCount = 0;
for (const name of names) {
  const rows = rowsFor(name);
  body += `<h2>${esc(name)}</h2><table>`;
  for (const r of rows) {
    flagCount += r.flags.length;
    body += `<tr><th>${r.rule}</th><td><table class=st><tr>${r.stills.map(cell).join('')}</tr>`
      + `<tr>${r.caps.map(c => `<td class=cap>${esc(c)}</td>`).join('')}</tr></table>`
      + `<div class=m>${esc(r.metrics)}</div>`
      + (r.flags.length ? `<ul class=f>${r.flags.map(f => `<li>${esc(f)}</li>`).join('')}</ul>` : '')
      + '</td></tr>';
  }
  body += '</table>';
}
// Top-line scoreboard (scripts/scoreboard.py), when it has been run.
let board = '';
const boardPath = path.join(__dirname, '..', 'dist', 'scoreboard.json');
if (fs.existsSync(boardPath)) {
  const b = JSON.parse(fs.readFileSync(boardPath, 'utf8'));
  const row = (k, f) => `<tr><th>${k}</th><td>${f(b.baseline)}</td><td>${f(b.topoicon)}</td></tr>`;
  board = `<h2>Scoreboard (${esc(b.budget_key || 'slice')}: ${b.slice.icons} icons, ${b.slice.coordinates} coordinates)</h2>`
    + '<table><tr><th></th><th>baseline (per-icon modules)</th><th>topoicon</th></tr>'
    + row('bytes, gzip bundle', s => s.bytes_gz_bundle.toLocaleString() + ' B')
    + row('assets', s => s.assets)
    + row('extra main-thread ms', s => s.runtime_ms)
    + row('masters per glyph', s => s.masters_per_glyph)
    + `</table><p>bytes ratio ${b.bytes_ratio}; guardrails broken: ${b.guardrails_broken.length ? esc(b.guardrails_broken.join('; ')) : 'none'}</p>`;
}
const html = `<!doctype html><meta charset=utf-8><title>Generation rules report</title><style>
body{font:14px system-ui,sans-serif;margin:16px;color:#1c1e21} h2{font-size:16px;margin:20px 0 6px}
th{text-align:left;vertical-align:top;padding:6px 10px 6px 0;white-space:nowrap} td{vertical-align:top}
.ic{padding:2px 8px 2px 0} .cap{font-size:11px;color:#606770} .m{font-size:12px;color:#444;margin:4px 0}
.f{color:#b3261e;font-size:12px;margin:2px 0 8px 16px;padding:0}
</style><h1>Generation rules report</h1><p>${names.length} glyphs, ${flagCount} flags. Rules: docs/specs/generation-rules.md.</p>${board}${body}`;
fs.mkdirSync(path.dirname(out), {recursive: true});
fs.writeFileSync(out, html);
console.log(`wrote ${out}: ${names.length} glyphs, ${flagCount} flags`);
