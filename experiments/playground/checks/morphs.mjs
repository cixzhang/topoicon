// node checks/morphs.mjs out.png: a picture of every freeform preset, and a check that none fails on any icon.
import {createRequire} from 'node:module';
import path from 'node:path';
import {here, load} from '../config.mjs';
const {chromium} = createRequire('/')('playwright'), T = load(path.join(here, 'dist/engine.iife.js'));
const P = ['lucide/mail', 'lucide/house', 'lucide/link', 'lucide/box', 'lucide/lock', 'lucide/search', 'lucide/user-plus', 'lucide/heart', 'lucide/settings', 'lucide/anchor', 'heroicons/cube', 'heroicons/gift', 'phosphor/book-open', 'phosphor/globe'];
let builds = 0; const errors = [], t = performance.now();
for (const l of T.libraries) for (const n of T.names(l)) for (const k in T.MORPHS) for (const o of [{}, {style: 'filled'}, {style: 'duotone', sharp: 1, ends: 1, weight: 700}]) {builds++; try {const r = T.build(n, {...T.drawn, ...o, free: T.MORPHS[k]}); if (/NaN|Inf|undef/.test(r.ink)) throw Error('bad path')} catch (e) {errors.push([n, k, e.message])}}
console.log(`freeform: ${builds} builds, ${errors.length} errors, ${((performance.now() - t) / builds).toFixed(2)} ms each`, JSON.stringify(errors.slice(0, 4)));
const svg = (n, o) => {const r = T.build(n, {...T.drawn, detail: 0.1, ...o}); return `<svg width="52" height="52" viewBox="0 0 24 24" fill-rule="evenodd" style="overflow:visible"><path d="${r.wash}" fill="#5aa2ff"/><path d="${r.ink}"/><path d="${r.accent}" fill="#5aa2ff"/></svg>`};
const row = (t, list) => `<div style="display:flex;align-items:center;gap:16px;margin:9px 0"><span style="width:90px">${t}</span>${list.join('')}</div>`;
let h = '<body style="margin:0;padding:16px;font:14px sans-serif;background:#fff">';
for (const k in T.MORPHS) h += row(k, P.map(n => svg(n, {free: T.MORPHS[k]})));
const gaps = ['lucide/house-plus', 'lucide/mail-check', 'lucide/calendar-plus', 'lucide/user-plus', 'lucide/bell-dot', 'lucide/cloud-rain', 'lucide/heart-plus', 'heroicons/light-bulb', 'heroicons/archive-box', 'phosphor/user', 'phosphor/target', 'phosphor/check'];
h += row('Fill, before', gaps.map(n => svg(n, {style: 'filled', fillFrom: 'morph', join: null}))) + row('Gap closed', gaps.map(n => svg(n, {style: 'filled', fillFrom: 'morph'}))) + row('Drawn', gaps.map(n => svg(n, {style: 'filled', fillFrom: 'drawn'})));
const b = await chromium.launch(), p = await b.newPage({viewport: {width: 1080, height: 100}, deviceScaleFactor: 1.5}); await p.setContent(h); await p.screenshot({path: process.argv[2], fullPage: true}); await b.close();
process.exitCode = errors.length ? 1 : 0;
