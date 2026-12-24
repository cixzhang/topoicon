// node checks/sheet.mjs out.png: one picture of every library in a few settings. Needs Playwright.
import {createRequire} from 'node:module';
import path from 'node:path';
import {here, load} from '../config.mjs';
const {chromium} = createRequire('/')('playwright'), T = load(path.join(here, 'dist/engine.iife.js'));
const P = {lucide: 'mail folder-plus calendar house lock camera search user-plus settings heart eye credit-card', heroicons: 'envelope folder-plus calendar home lock-closed camera magnifying-glass user-plus cog-6-tooth heart eye credit-card', phosphor: 'envelope folder-plus calendar house lock camera magnifying-glass user-plus gear heart eye credit-card'};
const S = {'As drawn': {}, Soft: {sharp: -1}, Sharp: {sharp: 1, ends: 1}, 'Bold sharp': {sharp: 1, ends: 1, weight: 780}, Filled: {style: 'filled'}, Duotone: {style: 'duotone'}, 'Pixel 20': {pixel: true, grid: 20}};
let h = '<body style="margin:0;padding:16px;font:14px sans-serif;background:#fff">';
for (const l in P) {h += `<h3 style="margin:14px 0 4px">${l}</h3>`; for (const k in S) h += `<div style="display:flex;align-items:center;gap:14px;margin:5px 0"><span style="width:80px">${k}</span>${P[l].split(' ').map(n => {const r = T.build(`${l}/${n}`, {...T.drawn, ...S[k]}); return `<svg width="40" height="40" viewBox="0 0 24 24" fill-rule="evenodd"><path d="${r.wash}" fill="#5aa2ff"/><path d="${r.ink}"/><path d="${r.accent}" fill="#5aa2ff"/></svg>`}).join('')}</div>`}
const b = await chromium.launch(), p = await b.newPage({viewport: {width: 780, height: 100}, deviceScaleFactor: 2});
await p.setContent(h); await p.screenshot({path: process.argv[2], fullPage: true}); await b.close();
