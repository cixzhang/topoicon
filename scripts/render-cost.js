#!/usr/bin/env node
'use strict';
// Per-transform render cost in real Chrome, with and without CPU throttling.
//
//   CHROME=/path/to/chrome node scripts/render-cost.js [--model m.bin] [--throttle 4] [--out dist/render-cost.json]
//
// Each case renders every icon in the model once per round (5 rounds after
// a warm-up) and records ms per icon. The budget file (render-cost.budget.json)
// says which transforms run at runtime; a runtime transform whose p95 under
// throttling is above its budget fails the run.
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i >= 0 ? process.argv[i + 1] : d; };
const modelPath = arg('--model', path.join(ROOT, 'topology', 'model', 'lucide-model-v3.bin'));
const limit = Number(arg('--limit', '150'));
const throttle = Number(arg('--throttle', '4'));
const out = arg('--out', path.join(ROOT, 'dist', 'render-cost.json'));
const budget = JSON.parse(fs.readFileSync(path.join(ROOT, 'render-cost.budget.json'), 'utf8'));
const chrome = process.env.CHROME || 'google-chrome';
const rendererPath = arg('--renderer', 'topology/renderer.js');   // compare another renderer build

const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const page = `<!doctype html><meta charset=utf-8><body><script>${read('topology/v3-decoder.js')}</script>
<script>${read(rendererPath)}</script><script>${read('topology/animator.js')}</script>
<script>${fs.existsSync(path.join(ROOT, 'topology/icon-cache.js')) ? read('topology/icon-cache.js') : ''}</script><script>
const bytes = Uint8Array.from(atob('${fs.readFileSync(modelPath).toString('base64')}'), c => c.charCodeAt(0));
let t0 = performance.now();
const M = TopoV3.decodeModel(TopoV3.parse(bytes)), R = TopoRenderer, A = TopoAnimator;
const decodeEagerMs = performance.now() - t0;
const names = Object.keys(M.icons).filter(n => { const o = M.icons[n].variants.outline; return o && o.surfaces.length && o.critical; }).filter((_, i) => i % 7 === 0).slice(0, ${limit});
const plans = {};
const CASES = {
  plain: (ic) => R.SVGIcon({icon: ic, variant: 'outline'}),
  color: (ic) => R.SVGIcon({icon: ic, variant: 'outline', colors: {ink: 'currentColor'}}),
  weight: (ic) => R.SVGIcon({icon: ic, variant: 'outline', weight: 0.25}),
  size16: (ic) => R.SVGIcon({icon: ic, variant: 'outline', size: 16}),
  morph_frame: (ic, n) => { if (!ic.variants.filled) return R.SVGIcon({icon: ic, variant: 'outline'});
    plans[n] = plans[n] || A.prepareMorph(ic.variants.outline, ic.variants.filled);
    return R.SVGIcon({icon: {variants: {outline: A.frameAt(plans[n], 0.5)}}, variant: 'outline'}); },
  morph_prepare: (ic) => ic.variants.filled ? A.prepareMorph(ic.variants.outline, ic.variants.filled) : null,
  exact: (ic) => R.SVGIcon({icon: {variants: {outline: Object.assign({}, ic.variants.outline,
    {exact: [{rule: 'nonzero', d: 'M4 4h16v16H4z'}]})}}, variant: 'outline'}),
};
const cache = window.TopoIconCache ? TopoIconCache.create({renderer: R}) : null;
if (cache) CASES.cache_hit = (ic) => cache.render({icon: ic, variant: 'outline', weight: 0.25});
// A page: 100 icon instances drawn from 25 distinct (glyph, axis values)
// combinations, as a list or table repeats the same few icons.
function pageRun() {
  const combos = [];
  for (let i = 0; i < 25; i++) combos.push({icon: M.icons[names[i % names.length]], variant: 'outline', weight: [0, 0.25][i % 2], size: [16, 20, 24][i % 3]});
  const instances = []; for (let i = 0; i < 100; i++) instances.push(combos[i % 25]);
  const time = (fn) => { const s = performance.now(); for (const o of instances) fn(o); return performance.now() - s; };
  const out = {instances: 100, distinct: 25, no_cache_ms: time((o) => R.SVGIcon(o))};
  // The recommended split: shipped states are pre-built paths (exact
  // masters or generated at build time), so a page only selects them.
  const prebuilt = combos.map((o) => Object.assign({}, o, {weight: 0, size: 24, icon: {variants: {outline: Object.assign({}, o.icon.variants.outline,
    {exact: [{rule: 'nonzero', d: R.SVGIcon(o).svg.match(/ d="([^"]+)"/)[1]}]})}}}));
  const pInstances = []; for (let i = 0; i < 100; i++) pInstances.push(prebuilt[i % 25]);
  let s0 = performance.now(); for (const o of pInstances) R.SVGIcon(o); out.prebuilt_first_render_ms = performance.now() - s0;
  if (cache) {
    const fresh = TopoIconCache.create({renderer: R});
    out.cache_first_render_ms = time((o) => fresh.render(o));
    out.cache_repeat_render_ms = time((o) => fresh.render(o));
  }
  // decode: eager (every icon) vs lazy (only the 25 glyphs used here)
  let s = performance.now(); TopoV3.decodeModel(TopoV3.parse(bytes)); out.decode_eager_ms = performance.now() - s;
  s = performance.now();
  const lazy = TopoV3.decodeModel(TopoV3.parse(bytes), {lazy: true});
  for (let i = 0; i < 25; i++) lazy.icons[names[i % names.length]];
  out.decode_lazy_used_ms = performance.now() - s;
  return out;
}
window.__page = pageRun;
function run() {
  const res = {};
  for (const [k, fn] of Object.entries(CASES)) {
    for (const n of names) fn(M.icons[n], n);                  // warm-up
    const t = [];
    // timer resolution is coarse (0.1 ms when not cross-origin isolated), so one
    // sample is 10 renders of the same icon
    for (let r = 0; r < 3; r++) for (const n of names) { const s = performance.now(); for (let j = 0; j < 10; j++) fn(M.icons[n], n); t.push((performance.now() - s) / 10); }
    t.sort((a, b) => a - b);
    res[k] = {p50: t[Math.floor(t.length * 0.5)], p95: t[Math.floor(t.length * 0.95)], n: t.length};
  }
  return res;
}
window.__run = run;
</script>`;
const tmp = path.join(ROOT, 'dist', 'render-cost-page.html');
fs.mkdirSync(path.dirname(tmp), {recursive: true});
fs.writeFileSync(tmp, page);

async function main() {
  const port = 9300 + Math.floor(Math.random() * 500);
  const proc = spawn(chrome, ['--headless=new', '--no-sandbox', '--disable-gpu', `--remote-debugging-port=${port}`,
    '--user-data-dir=' + path.join(ROOT, 'dist', 'chrome-profile'), 'about:blank'], {stdio: 'ignore'});
  let ws;
  for (let i = 0; i < 50 && !ws; i++) {
    await new Promise(r => setTimeout(r, 200));
    try { const t = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); const p = t.find(x => x.type === 'page'); if (p) ws = p.webSocketDebuggerUrl; } catch { /* starting */ }
  }
  const sock = new WebSocket(ws);
  await new Promise(r => sock.addEventListener('open', r));
  let id = 0; const pending = {};
  sock.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (pending[m.id]) { pending[m.id](m); delete pending[m.id]; } });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pending[i] = r; sock.send(JSON.stringify({id: i, method, params})); });
  await send('Page.enable');
  await send('Page.navigate', {url: 'file://' + tmp});
  await new Promise(r => setTimeout(r, 1500));
  const evalRun = async () => JSON.parse((await send('Runtime.evaluate', {expression: 'JSON.stringify(window.__run())', returnByValue: true})).result.result.value);
  const evalPage = async () => JSON.parse((await send('Runtime.evaluate', {expression: 'JSON.stringify(window.__page())', returnByValue: true})).result.result.value);
  const fast = await evalRun();
  const pageFast = await evalPage();
  await send('Emulation.setCPUThrottlingRate', {rate: throttle});
  const slow = await evalRun();
  const pageSlow = await evalPage();
  sock.close(); proc.kill();
  const report = {model: path.basename(modelPath), throttle, cases: {}};
  const broken = [];
  for (const k of Object.keys(fast)) {
    const b = budget.transforms[k] || {};
    report.cases[k] = {p50_ms: +fast[k].p50.toFixed(4), p95_ms: +fast[k].p95.toFixed(4),
                       p50_ms_throttled: +slow[k].p50.toFixed(4), p95_ms_throttled: +slow[k].p95.toFixed(4),
                       stage: b.stage || 'unassigned'};
    const limit = budget.budgets_p95_ms_throttled[b.stage];
    if (limit !== undefined && slow[k].p95 > limit) {
      broken.push(`${k} (${b.stage}): p95 ${slow[k].p95.toFixed(3)} ms at ${throttle}x > ${limit} ms`);
    }
  }
  report.page = {desktop: pageFast, throttled: pageSlow};
  const pageBudget = budget.page_first_render_ms_throttled;
  const first = pageSlow.prebuilt_first_render_ms;
  if (pageBudget !== undefined && first > pageBudget) {
    broken.push(`page: first render of ${pageSlow.instances} pre-built icons ${first.toFixed(1)} ms at ${throttle}x > ${pageBudget} ms`);
  }
  report.broken = broken;
  fs.writeFileSync(out, JSON.stringify(report, null, 1));
  console.log(JSON.stringify(report, null, 1));
  if (broken.length) { console.error('RENDER BUDGET BROKEN: ' + broken.join('; ')); process.exit(1); }
}
main();
