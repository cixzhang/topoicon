#!/usr/bin/env node
'use strict';
// Build demo/themeable.template.html into one self-contained page.
//
//   node scripts/build-themeable-demo.js [--model m.bin] [--out dist/themeable-demo.html]
//
// The page is a prototype of a fully themeable icon set: weight follows a
// text font (GR5), roundness (GR10, demo-local stand-in), fill morph,
// duotone roles (GR13), size, and presets that switch the whole set.
const fs = require('node:fs');
const path = require('node:path');
const ROOT = path.join(__dirname, '..');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i >= 0 ? process.argv[i + 1] : d; };
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const js = (p) => read(p).replace(/<\/script/gi, '<\\/script');
const model = arg('--model', 'demo/themeable-model.bin');   // 40 Lucide icons, outline + filled
const out = arg('--out', path.join(ROOT, 'dist', 'themeable-demo.html'));
// Stems of a text font as a fraction of the em, measured with
// scripts/measure_stems.py on Noto Sans VF (weights outside its range clamp).
const STEMS = {300: 0.09, 400: 0.09, 500: 0.108, 600: 0.128, 700: 0.151, 800: 0.151};
const NAMES = ['bell', 'bell-dot', 'calendar', 'calendar-plus', 'camera', 'circle-dot', 'cloud', 'cloud-rain',
  'credit-card', 'eye', 'folder', 'folder-check', 'heart', 'house', 'image', 'lock', 'lock-open', 'lock-keyhole',
  'mail', 'mail-check', 'map-pin', 'message-circle', 'message-circle-plus', 'mic', 'music', 'pencil',
  'phone', 'rectangle-vertical', 'search', 'settings', 'shield-check', 'star', 'trash-2', 'user', 'user-plus',
  'battery-medium', 'wifi', 'zap', 'bookmark', 'clock'];
let score = null;
try { score = JSON.parse(read('dist/scoreboard.json')); } catch { /* optional */ }
const html = read('demo/themeable.template.html')
  .replace('/*DECODER*/', () => js('topology/core.js') + '\n' + js('topology/v3-decoder.js'))
  .replace('/*RENDERER*/', () => js('topology/renderer.js'))
  .replace('/*ANIMATOR*/', () => js('topology/animator.js'))
  .replace('/*ROLES*/', () => js('topology/roles.js'))
  .replace('/*SHARP*/', () => js('topology/sharp-draft.js'))
  .replace('/*COLORROLES*/', () => js('topology/color-roles.js'))
  .replace('/*PIXEL*/', () => js('topology/pixel.js'))
  .replace('__MODEL__', fs.readFileSync(path.join(ROOT, model)).toString('base64'))
  .replace('__STEMS__', JSON.stringify(STEMS))
  .replace('__NAMES__', JSON.stringify(NAMES))
  .replace('__SCORE__', JSON.stringify(score));
fs.mkdirSync(path.dirname(out), {recursive: true});
fs.writeFileSync(out, html);
console.log('wrote', out, html.length, 'bytes');
