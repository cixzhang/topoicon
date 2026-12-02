#!/usr/bin/env node
'use strict';
// Master lint report (build time, report only: it never changes a master).
//   node scripts/lint-masters.js --name <set> --out page.html [--json findings.json] [--max-cards N] DIR[:cell] ...
// Each DIR holds one cell of the set (for example heroicons/24/solid); the
// optional :cell names it on the page. Files named <glyph>_<style>_<weight>.svg
// (the XMDS export) take their cell from the name instead.
const fs = require('fs');
const path = require('path');
const L = require('../topology/master-lint.js');

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf('--' + k); if (i < 0) return d; const v = args[i + 1]; args.splice(i, 2); return v; };
const NAME = opt('name', 'set'), OUT = opt('out', 'lint.html'), JSON_OUT = opt('json', null), MAX = +opt('max-cards', 400);
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const masters = [];
for (const spec of args) {
  const [dir, cell] = spec.split(':');
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.svg')).sort()) {
    const stem = f.replace(/\.svg$/, ''), m = /^(.+)_(outline|filled)_(\d+)$/.exec(stem);
    masters.push({ glyph: m ? m[1] : stem, cell: m ? m[2] + ' ' + m[3] : (cell || path.basename(dir)), svg: fs.readFileSync(path.join(dir, f), 'utf8') });
  }
}
// one grid per set (only when the set uses one)
const pts = [];
masters.forEach((m) => { m.parsed = L.elementsOf(m.svg); const ds = m.parsed.kind === 'filled' ? m.parsed.paths.map((p) => p.d) : m.parsed.elements.map((e) => e.d); m.points = L.onCurvePoints(ds); pts.push(...m.points); });
const grid = L.detectGrid(pts);
const findings = [];
masters.forEach((m) => {
  let fsd = [];
  try {
    fsd = m.parsed.kind === 'filled' ? L.lintFilled(m.parsed.paths) : L.lintStroked(m.parsed.elements, {}, m.parsed.strokeWidth);
  } catch (e) { fsd = []; }
  const off = L.offGrid(m.points, grid);
  if (off.length) {   // one finding per master: the worst point, with the count
    const w = off.reduce((a, b) => (a.size > b.size ? a : b));
    fsd.push(Object.assign({}, w, { note: off.length + ' point(s) off the ' + grid + 'u grid; worst ' + w.size.toFixed(3) + 'u' }));
  }
  // one card per master and rule: the worst place, with the count of places
  const groups = {};
  fsd.forEach((f) => { (groups[f.rule] = groups[f.rule] || []).push(f); });
  Object.values(groups).forEach((g) => {
    const w = g.reduce((a, b) => (a.impact >= b.impact ? a : b));
    findings.push(Object.assign({ glyph: m.glyph, cell: m.cell, master: m, places: g.length }, w,
      { note: (g.length > 1 ? g.length + ' places; worst: ' : '') + w.note }));
  });
});
findings.sort((a, b) => b.impact - a.impact || a.glyph.localeCompare(b.glyph));

const byRule = {};
findings.forEach((f) => { const r = byRule[f.rule] || (byRule[f.rule] = { n: 0, masters: new Set() }); r.n += f.places; r.masters.add(f.glyph + '|' + f.cell); });
function inner(svg) { return svg.replace(/^[\s\S]*?<svg\b[^>]*>/, '').replace(/<\/svg>\s*$/, ''); }
function rootAttrs(svg) {
  const root = /<svg\b([^>]*)>/.exec(svg)[1];
  return root.replace(/\s(width|height|class|xmlns|viewBox|aria-hidden|data-slot)="[^"]*"/g, '');
}
function vb(svg) { const m = /viewBox="([^"]+)"/.exec(svg); return m ? m[1] : '0 0 24 24'; }
function card(f) {
  const s = f.master.svg, Z = Math.min(3, Math.max(0.6, f.size * 6)), x = f.at[0] - Z / 2, y = f.at[1] - Z / 2;
  const stroked = f.master.parsed.kind === 'stroked';
  // stroked sets: the real stroke, faded, with its centreline as a hairline
  const centre = stroked ? `<g class="cl">${f.master.parsed.elements.map((e) => `<path d="${esc(e.d)}"/>`).join('')}</g>` : '';
  return `<figure class="f"><div class="pics">
<svg viewBox="${vb(s)}" ${rootAttrs(s)} class="full">${inner(s)}<circle cx="${f.at[0]}" cy="${f.at[1]}" r="1.2" class="mk"/></svg>
<svg viewBox="${x} ${y} ${Z} ${Z}" ${rootAttrs(s)} class="zoom${stroked ? ' st' : ''}"><g class="body">${inner(s)}</g>${centre}<circle cx="${f.at[0]}" cy="${f.at[1]}" r="${(Z / 12).toFixed(3)}" class="mk"/></svg></div>
<figcaption><span class="zl">right: ${Math.round(24 / Z)}× zoom</span><br><b>${esc(f.glyph)}</b> · ${esc(f.cell)} · <span class="rule">${esc(f.rule)}</span> · impact ${f.impact}<br>${esc(f.note)} at (${f.at.join(', ')})<br><i>Suggested clean-up:</i> ${esc(f.cleanup)}</figcaption></figure>`;
}
const RULE_DOC = {
  sliver: 'a tiny loop that leaves a point and comes back', spike: 'an edge that doubles back on itself', zeroLength: 'a segment of almost no length',
  coincident: 'the outline passes through the same point twice', selfIntersection: 'the outline crosses itself', tinyContour: 'a hole or island too small to see at 24 px',
  nearTouch: 'two parts almost touching', openPath: 'a contour that does not close', wrongWinding: 'a hole that the nonzero rule fills in',
  arcRadius: 'an arc radius the renderer has to scale up', offGrid: 'points off the grid the set uses', strokeGap: 'too little white space between two strokes',
  duplicate: 'the same element drawn twice',
};
const rows = Object.entries(byRule).sort((a, b) => b[1].n - a[1].n)
  .map(([r, v]) => `<tr><td>${esc(r)}</td><td>${esc(RULE_DOC[r] || '')}</td><td>${v.n}</td><td>${v.masters.size}</td></tr>`).join('');
const flagged = new Set(findings.map((f) => f.glyph + '|' + f.cell)).size;
const shown = findings.slice(0, MAX), rest = findings.slice(MAX);
const P = L.PARAMS;
const page = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(NAME)}: master lint</title><style>
body{margin:0;font:15px/1.45 system-ui,-apple-system,sans-serif;color:#1c1e21} main{max-width:1100px;margin:0 auto;padding:24px 16px 60px}
h1{font-size:22px;margin:0 0 6px} h2{font-size:18px;margin:22px 0 6px} .lead{color:#65676b;margin:0 0 12px}
table{border-collapse:collapse;margin:8px 0 16px;max-width:100%} td,th{border:1px solid #dadde1;padding:5px 9px;text-align:left;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px} .f{margin:0;border:1px solid #dadde1;border-radius:10px;padding:10px}
.pics{display:grid;grid-template-columns:1fr 1fr;gap:8px} .pics svg{width:100%;aspect-ratio:1;background:#f7f8fa;border-radius:6px;color:#1c1e21}
.mk{fill:none;stroke:#e0245e;stroke-width:2px;vector-effect:non-scaling-stroke;stroke-dasharray:4 3} .zoom.st .body{opacity:.35} .cl path{fill:none;stroke:#1877f2;stroke-width:1px;vector-effect:non-scaling-stroke} .zl{color:#65676b;font-size:11px}
figcaption{font-size:13px;margin-top:6px} .rule{color:#e0245e;font-weight:600} .small td{font-size:12px;padding:3px 6px}
@media(max-width:560px){td,th{padding:4px 6px;font-size:13px}}
</style></head><body><main>
<h1>${esc(NAME)}: drawing defects in the source masters</h1>
<p class="lead">This report only highlights; nothing here changes a master. Cleaning the masters is a later decision. ${masters.length} masters checked, ${flagged} flagged. Each card is one master and one rule, at its worst place. Sorted by visual impact (how much the defect can show at 24 px × its size). ${grid ? 'This set uses a ' + grid + 'u grid (≥ ' + P.gridShare.default * 100 + '% of its points sit on it).' : 'This set uses no common grid, so no off-grid check.'}</p>
<table><tr><th>rule</th><th>what it means</th><th>places</th><th>masters</th></tr>${rows}</table>
<p class="lead">Thresholds (declared parameters in topology/master-lint.js): sliver ≤ ${P.sliverMaxArea.default} square units within ${P.sliverMaxExtent.default}u; spike turn &gt; ${P.spikeTurnDeg.default}° over ≤ ${P.spikeMaxLength.default}u; segment &lt; ${P.minSegmentLength.default}u; same point within ${P.coincidentEps.default}u; hole or island &lt; ${P.minContourArea.default} square units; contours closer than ${P.minGap.default}u; white space between strokes &lt; ${P.minStrokeGap.default}u. Left picture: the whole master with the spot circled. Right picture: a zoom on the spot (8× to 40×, by the defect's size); for stroked sets the real stroke is faded and its centreline drawn in blue.</p>
<h2>${shown.length === findings.length ? 'All findings' : 'Top ' + shown.length + ' findings'}</h2>
<div class="grid">${shown.map(card).join('')}</div>
${rest.length ? `<h2>The other ${rest.length} findings</h2><table class="small"><tr><th>glyph</th><th>cell</th><th>rule</th><th>impact</th><th>where</th><th>note</th></tr>${rest.map((f) => `<tr><td>${esc(f.glyph)}</td><td>${esc(f.cell)}</td><td>${esc(f.rule)}</td><td>${f.impact}</td><td>${f.at.join(', ')}</td><td>${esc(f.note)}</td></tr>`).join('')}</table>` : ''}
</main></body></html>`;
fs.writeFileSync(OUT, page);
if (JSON_OUT) fs.writeFileSync(JSON_OUT, JSON.stringify({ set: NAME, masters: masters.length, flagged, grid, counts: Object.fromEntries(Object.entries(byRule).map(([r, v]) => [r, { findings: v.n, masters: v.masters.size }])),
  findings: findings.map(({ master, ...f }) => f) }, null, 1));
console.log(JSON.stringify({ set: NAME, masters: masters.length, flagged, findings: findings.length, grid, counts: Object.fromEntries(Object.entries(byRule).map(([r, v]) => [r, v.n])) }));
