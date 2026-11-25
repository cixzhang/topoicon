#!/usr/bin/env node
'use strict';
// Rebuild docs/glossary/*.svg: one picture per structural term, drawn by
// the roles classifier (topology/roles.js) over a Lucide master.
//   node scripts/build-glossary-pictures.js
const fs = require('node:fs');
const path = require('node:path');
const ROOT = path.join(__dirname, '..');
const V3 = require('../topology/v3-decoder.js');
const R = require('../topology/renderer.js');
const RO = require('../topology/roles.js');
const M = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(path.join(ROOT, 'topology/model/lucide-model-v3.bin')))), {lazy: true});
const OUT = path.join(ROOT, 'docs', 'glossary');
fs.mkdirSync(OUT, {recursive: true});
const f = (x) => x.toFixed(2);

function picture(file, name, draw) {
  const m = M.icons[name].variants.outline;
  const c = RO.classify(m, {stroke: 2});
  const base = R.SVGIcon({icon: M.icons[name], variant: 'outline', colors: {ink: '#c7cbd1'}}).svg
    .replace(/<svg[^>]*>/, '').replace('</svg>', '');
  fs.writeFileSync(path.join(OUT, file), '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 26 26" width="156" height="156">'
    + '<rect x="-1" y="-1" width="26" height="26" fill="#fff"/><rect x="0" y="0" width="24" height="24" fill="none" stroke="#e4e6eb" stroke-width=".08"/>'
    + base + draw(c, m) + '</svg>\n');
}

const stems = (c) => c.surfaces.flatMap((s) => s.stems).map((s) => `<line x1="${f(s.from[0])}" y1="${f(s.from[1])}" x2="${f(s.to[0])}" y2="${f(s.to[1])}" stroke="#0064e0" stroke-width=".35" stroke-linecap="round"/>`).join('');
const terminals = (c) => c.surfaces.flatMap((s) => s.terminals).map((t) => `<circle cx="${t.at[0]}" cy="${t.at[1]}" r=".7" fill="${t.cap === 'round' ? '#f02849' : '#7b3fe4'}"/>`).join('');
const corners = (c) => c.surfaces.flatMap((s) => s.corners).map((k) => `<rect x="${f(k.at[0] - 0.4)}" y="${f(k.at[1] - 0.4)}" width=".8" height=".8" fill="${k.kind === 'concave' ? '#31a24c' : '#e8a33d'}"/>`).join('');
const counters = (c, m) => m.surfaces.flatMap((s) => s.holes).map((h) => `<path d="M${h.map((p) => f(p[0]) + ' ' + f(p[1])).join('L')}Z" fill="#31a24c" fill-opacity=".35"/>`).join('');
const apertures = (c) => c.surfaces.flatMap((s) => s.apertures).map((a) => `<line x1="${a.at[0][0]}" y1="${a.at[0][1]}" x2="${a.at[1][0]}" y2="${a.at[1][1]}" stroke="#f02849" stroke-width=".25" stroke-dasharray=".5 .3"/><circle cx="${a.at[0][0]}" cy="${a.at[0][1]}" r="${f(a.width / 2)}" fill="none" stroke="#f02849" stroke-width=".2"/>`).join('');
const dots = (c, m) => c.surfaces.map((s, i) => (s.role === 'dot' ? m.surfaces[i] : null)).filter(Boolean).map((s) => {
  const b = s.outer.reduce((a, p) => [Math.min(a[0], p[0]), Math.min(a[1], p[1]), Math.max(a[2], p[0]), Math.max(a[3], p[1])], [99, 99, -1, -1]);
  return `<circle cx="${(b[0] + b[2]) / 2}" cy="${(b[1] + b[3]) / 2}" r="2.6" fill="none" stroke="#e8a33d" stroke-width=".3"/>`;
}).join('');
const liveArea = (c) => {
  const b = c.liveArea.bounds;
  return `<rect x="${b[0]}" y="${b[1]}" width="${f(b[2] - b[0])}" height="${f(b[3] - b[1])}" fill="none" stroke="#0064e0" stroke-width=".15" stroke-dasharray=".4 .25"/>`;
};
const keyline = (c) => {
  const b = c.liveArea.bounds, w = b[2] - b[0], h = b[3] - b[1];
  return c.keyline === 'circle'
    ? `<circle cx="${(b[0] + b[2]) / 2}" cy="${(b[1] + b[3]) / 2}" r="${Math.max(w, h) / 2}" fill="none" stroke="#7b3fe4" stroke-width=".2"/>`
    : `<rect x="${b[0]}" y="${b[1]}" width="${w}" height="${h}" rx="1" fill="none" stroke="#7b3fe4" stroke-width=".2"/>`;
};

picture('stem.svg', 'house', stems);
picture('terminal.svg', 'link', terminals);
picture('join-corner.svg', 'check', corners);
picture('counter.svg', 'mail', counters);
picture('aperture.svg', 'lock-open', apertures);
picture('dot.svg', 'info', dots);
picture('live-area.svg', 'smartphone', liveArea);
picture('keyline-circle.svg', 'circle-dot', keyline);
picture('keyline-landscape.svg', 'battery', keyline);
console.log('wrote', fs.readdirSync(OUT).filter((n) => n.endsWith('.svg')).length, 'pictures to docs/glossary/');
