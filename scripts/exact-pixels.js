#!/usr/bin/env node
'use strict';
// GR1 pixel gate for path coding: every master stored exactly must render
// pixel-identical to its source SVG, in Chrome, at 1x and 2x.
//
//   CHROME=/path/to/chrome node scripts/exact-pixels.js --masters manifest.json --model model.bin [--scales 1,2]
//
// For each master in the manifest that the model stores exactly, the source
// SVG (fill set to black) and the renderer's own output for that master
// (TopoRenderer.SVGIcon at its own coordinate, ink black) are rasterized by
// Chrome's SVG renderer at size x scale px and compared byte for byte.
// Exits 1 when any pixel differs. Use it to check a change to how path data
// is stored or emitted; any re-spelling of path data can move pixels (an
// absolute re-spelling of the same geometry moves pixels in 40% of one
// production set), so only a change that passes this gate keeps GR1.
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i >= 0 ? process.argv[i + 1] : d; };
const R = require(path.join(ROOT, 'topology', 'renderer.js'));
const V3 = require(path.join(ROOT, 'topology', 'v3-decoder.js'));
const masters = JSON.parse(fs.readFileSync(arg('--masters'), 'utf8'));
const model = V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(arg('--model')))), {lazy: true});
const scales = arg('--scales', '1,2').split(',').map(Number);
const base = path.dirname(path.resolve(arg('--masters')));
const anchorWeight = masters.anchor_weight || 500;

function key(m) {
  let k = m.style;
  if (m.weight !== anchorWeight) k += '@' + m.weight;
  if (m.size !== 24) k += '/' + m.size;
  return k;
}
function black(svg) {
  return svg.replace(/currentColor/g, '#000');
}

const pairs = [];
for (const [name, entries] of Object.entries(masters.icons)) {
  const icon = model.icons[name];
  if (!icon) continue;
  for (const m of entries) {
    const v = icon.variants[key(m)];
    if (!v || !v.exact || !v.exact.length) continue;
    const file = path.isAbsolute(m.file) || fs.existsSync(m.file) ? m.file : path.join(base, m.file);
    const out = R.SVGIcon({icon, variant: key(m), size: m.size, colors: {ink: '#000', secondary: '#000'}});
    pairs.push({id: `${name}/${key(m)}`, size: m.size, source: black(fs.readFileSync(file, 'utf8')), stored: out.svg});
  }
}

const page = `<!doctype html><meta charset=utf-8><body><script>
const pairs = ${JSON.stringify(pairs)}, scales = ${JSON.stringify(scales)};
function sized(svg, px) {
  return svg.replace(/<svg([^>]*)>/, (m, a) => '<svg' + a.replace(/\\s(width|height)="[^"]*"/g, '') + ' width="' + px + '" height="' + px + '">');
}
function raster(svg, px) {
  return new Promise((res, rej) => {
    const im = new Image();
    im.onload = () => { const c = document.createElement('canvas'); c.width = c.height = px;
      const x = c.getContext('2d'); x.drawImage(im, 0, 0); res(x.getImageData(0, 0, px, px).data); };
    im.onerror = () => rej(new Error('cannot rasterize'));
    im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(sized(svg, px));
  });
}
window.__run = async () => {
  const changed = [];
  for (const p of pairs) for (const s of scales) {
    const px = p.size * s;
    const a = await raster(p.source, px), b = await raster(p.stored, px);
    let n = 0, max = 0;
    for (let i = 0; i < a.length; i++) { const d = Math.abs(a[i] - b[i]); if (d) { n++; if (d > max) max = d; } }
    if (n) changed.push({id: p.id, scale: s, values: n, max});
  }
  return JSON.stringify({masters: pairs.length, scales, changed});
};
</script>`;
const tmp = path.join(ROOT, 'dist', 'exact-pixels.html');
fs.mkdirSync(path.dirname(tmp), {recursive: true});
fs.writeFileSync(tmp, page);

async function main() {
  const chrome = process.env.CHROME || 'google-chrome';
  const extra = (process.env.CHROME_ARGS || '').split(/\s+/).filter(Boolean);
  const port = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chrome, [...extra, '--headless=new', '--no-sandbox', '--disable-gpu', `--remote-debugging-port=${port}`,
    '--user-data-dir=' + path.join(ROOT, 'dist', 'chrome-profile-pixels'), 'about:blank'], {stdio: 'ignore'});
  let ws;
  for (let i = 0; i < 150 && !ws; i++) {
    await new Promise(r => setTimeout(r, 200));
    try { const t = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); const p = t.find(x => x.type === 'page'); if (p) ws = p.webSocketDebuggerUrl; } catch { /* starting */ }
  }
  if (!ws) { proc.kill(); console.error(`Chrome (${chrome}) did not open a debugging port in 30 s`); process.exit(2); }
  const sock = new WebSocket(ws);
  await new Promise(r => sock.addEventListener('open', r));
  let id = 0; const pending = {};
  sock.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (pending[m.id]) { pending[m.id](m); delete pending[m.id]; } });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pending[i] = r; sock.send(JSON.stringify({id: i, method, params})); });
  await send('Page.enable');
  await send('Page.navigate', {url: 'file://' + tmp});
  await new Promise(r => setTimeout(r, 1500));
  const res = await send('Runtime.evaluate', {expression: 'window.__run()', awaitPromise: true, returnByValue: true});
  sock.close(); proc.kill();
  const report = JSON.parse(res.result.result.value);
  console.log(JSON.stringify({masters: report.masters, scales: report.scales, changed: report.changed.length,
                              examples: report.changed.slice(0, 20)}, null, 1));
  if (report.changed.length) { console.error(`GR1 BROKEN: ${report.changed.length} master renders differ from their source`); process.exit(1); }
}
main();
