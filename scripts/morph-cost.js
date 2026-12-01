#!/usr/bin/env node
'use strict';
// Page cost of the GR17 runtime path in Chrome: stored paths (TopoCore) and
// variants built on demand (TopoVariant: weight modulation, point deltas,
// fill morph), at desktop speed and 4x CPU throttle.
//
//   CHROME=/path/to/chrome node scripts/morph-cost.js --model package/model.bin [--out dist/morph-cost.json]
//
// Pages: 100 instances of 25 glyphs and 300 of 50; instances alternate
// outline and filled, so a page builds 2 x glyphs variants. Built SVGs are
// cached per (glyph, style, weight), like TopoIconCache. Scenarios (median
// of 3 runs, each from freshly parsed bytes and a collected heap):
//   first_default   first paint at the anchor weight (500)
//   first_600       first paint at weight 600
//   switch          weight 400 -> 600: every variant builds once more
//   switch_sliced   the same switch built in 4 ms slices (cache.warm's
//                   budget); max_task_ms is the longest slice
//   repeat          every instance again (all cache hits)
// total_ms is main-thread time for the page; max_task_ms the longest task.
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i >= 0 ? process.argv[i + 1] : d; };
const model = fs.readFileSync(arg('--model')).toString('base64');
const out = arg('--out', path.join(ROOT, 'dist', 'morph-cost.json'));
const js = (f) => fs.readFileSync(path.join(ROOT, 'topology', f), 'utf8');

const page = `<!doctype html><meta charset=utf-8><body>
${['core.js', 'modulate.js', 'point-delta.js', 'fill-morph.js', 'variant-build.js'].map((f) => `<script>${js(f)}</script>`).join('')}<script>
const bytes = Uint8Array.from(atob('${model}'), (c) => c.charCodeAt(0));
const names = Object.keys(TopoCore.parse(bytes).icons);
function fresh() {
  const t0 = performance.now(), p = TopoCore.parse(bytes);
  return {p, parse: performance.now() - t0, cache: new Map(),
          params: p.sources && p.sources.params ? JSON.parse(p.sources.params) : undefined};
}
function build(s, name, style, weight) {
  const v = s.p.icons[name].variants[style];
  if (weight === 500 && v && v.exact && !v.morphs && !v.delta) return TopoCore.svg(v, {size: 24});
  return TopoModulate.toSvg(TopoVariant.materialize(s.p.icons[name], {style, weight, size: 24}, {params: s.params}).paths);
}
function paint(s, inst, weight) {
  let max = 0;
  const t = performance.now();
  inst.forEach((name, i) => {
    const style = i % 2 ? 'filled' : 'outline', key = name + '|' + style + '|' + weight;
    if (s.cache.has(key)) return;
    const g = performance.now();
    s.cache.set(key, build(s, name, style, weight));
    max = Math.max(max, performance.now() - g);
  });
  return {total: performance.now() - t, max};
}
function sliced(s, inst, weight) {
  const todo = [], seen = new Set();
  inst.forEach((name, i) => { const style = i % 2 ? 'filled' : 'outline'; if (!seen.has(name + style)) { seen.add(name + style); todo.push([name, style]); } });
  let max = 0, total = 0, at = 0;
  while (at < todo.length) {
    const t = performance.now();
    while (at < todo.length) {
      const [name, style] = todo[at++];
      s.cache.set(name + '|' + style + '|' + weight, build(s, name, style, weight));
      if (performance.now() - t >= 4) break;
    }
    const d = performance.now() - t; total += d; max = Math.max(max, d);
  }
  const last = paint(s, inst, weight);
  return {total: total + last.total, max: Math.max(max, last.total)};
}
window.__run = () => {
  const res = {};
  for (const [glyphs, n] of [[25, 100], [50, 300]]) {
    const inst = []; for (let i = 0; i < n; i++) inst.push(names[(i % glyphs) % names.length]);
    const sc = {
      first_default: (s) => paint(s, inst, 500),
      first_600: (s) => paint(s, inst, 600),
      switch: (s) => { paint(s, inst, 400); return paint(s, inst, 600); },
      switch_sliced: (s) => { paint(s, inst, 400); return sliced(s, inst, 600); },
      repeat: (s) => { paint(s, inst, 600); return paint(s, inst, 600); },
    };
    const r = {instances: n, glyphs, builds: 2 * glyphs};
    const parse = [];
    for (const [k, f] of Object.entries(sc)) {
      const runs = [];
      for (let i = 0; i < 3; i++) { const s = fresh(); parse.push(s.parse); if (window.gc) window.gc(); runs.push(f(s)); }
      const med = (key) => +runs.map((x) => x[key]).sort((a, b) => a - b)[1].toFixed(2);
      r[k] = {total_ms: med('total'), max_task_ms: med('max')};
    }
    r.parse_ms = +parse.sort((a, b) => a - b)[Math.floor(parse.length / 2)].toFixed(2);
    res[glyphs + 'x' + n] = r;
  }
  return JSON.stringify(res);
};
</script>`;
const tmp = path.join(ROOT, 'dist', 'morph-cost.html');
fs.mkdirSync(path.dirname(tmp), {recursive: true});
fs.writeFileSync(tmp, page);

async function main() {
  const chrome = process.env.CHROME || 'google-chrome';
  const extra = (process.env.CHROME_ARGS || '').split(/\s+/).filter(Boolean);
  const port = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chrome, [...extra, '--headless=new', '--no-sandbox', '--disable-gpu', '--js-flags=--expose-gc',
    `--remote-debugging-port=${port}`, '--user-data-dir=' + path.join(ROOT, 'dist', 'chrome-profile-morph'), 'about:blank'], {stdio: 'ignore'});
  let ws;
  for (let i = 0; i < 150 && !ws; i++) {
    await new Promise((r) => setTimeout(r, 200));
    try { const t = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); const p = t.find((x) => x.type === 'page'); if (p) ws = p.webSocketDebuggerUrl; } catch { /* starting */ }
  }
  if (!ws) { proc.kill(); console.error(`Chrome (${chrome}) did not open a debugging port in 30 s`); process.exit(2); }
  const sock = new WebSocket(ws);
  await new Promise((r) => sock.addEventListener('open', r));
  let id = 0; const pending = {};
  sock.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (pending[m.id]) { pending[m.id](m); delete pending[m.id]; } });
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending[i] = r; sock.send(JSON.stringify({id: i, method, params})); });
  await send('Page.enable');
  await send('Page.navigate', {url: 'file://' + tmp});
  await new Promise((r) => setTimeout(r, 1500));
  const run = async () => {
    const r = await send('Runtime.evaluate', {expression: 'window.__run()', returnByValue: true});
    if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 800));
    return JSON.parse(r.result.result.value);
  };
  const desktop = await run();
  await send('Emulation.setCPUThrottlingRate', {rate: 4});
  const throttled = await run();
  sock.close(); proc.kill();
  const report = {model: path.basename(arg('--model')), desktop, throttled_4x: throttled};
  fs.writeFileSync(out, JSON.stringify(report, null, 1));
  console.log(JSON.stringify(report, null, 1));
}
main();
