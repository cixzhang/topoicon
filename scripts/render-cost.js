#!/usr/bin/env node
'use strict';
// Per-transform render cost in real Chrome, with and without CPU throttling.
//
//   CHROME=/path/to/chrome node scripts/render-cost.js [--model m.bin] [--throttle 4] [--out dist/render-cost.json]
//
// It also measures on-demand pages (report.page.*.on_demand): a typical
// page (100 icon instances, 25 distinct glyphs) and a heavy one (300, 60),
// built lazily through the shared cache at first render, on a weight or
// size switch, and on a theme switch. See onDemandPage below.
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
const page = `<!doctype html><meta charset=utf-8><body><script>${read('topology/core.js')}</script><script>${read('topology/v3-decoder.js')}</script>
<script>${read(rendererPath)}</script><script>${read('topology/animator.js')}</script>
<script>${fs.existsSync(path.join(ROOT, 'topology/icon-cache.js')) ? read('topology/icon-cache.js') : ''}</script>
<script>${read('topology/modifier-raster.js')}</script><script>${read('topology/modifiers.js')}</script><script>${read('topology/pixel.js')}</script><script>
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
// Every other morph, measured the same way (one whole render per sample).
// A modifier render includes the base icon render (compare with plain).
Object.assign(CASES, {
  roundness: (ic) => R.SVGIcon({icon: ic, variant: 'outline', roundness: 1}),
  filled_weight: (ic) => R.SVGIcon({icon: ic, variant: ic.variants.filled ? 'filled' : 'outline', weight: 0.25}),
  slash: (ic) => TopoModifiers.render({renderer: R, icon: ic, modifier: 'slash'}),
  badge: (ic) => TopoModifiers.render({renderer: R, icon: ic, modifier: 'badge'}),
  plus_disc: (ic) => TopoModifiers.render({renderer: R, icon: ic, modifier: 'plus', overlayStyle: 'disc'}),
  pixel_grid: (ic) => TopoPixel.pixelate(ic.variants.outline, {grid: 12}),
});
// Reference floor for a morph that is per-point arithmetic on build-time
// data (the weight-as-modulation design: p' = p + n * miter * d with the
// vertex normal n and miter factor precomputed). Not a shipped transform:
// the precompute runs once per icon outside the timing; a sample is the
// apply step plus emit.
const pointData = new Map();
function precomputeNormals(ic) {
  const loops = [];
  for (const s of ic.variants.outline.surfaces) { loops.push([s.outer, 1]); for (const h of s.holes) loops.push([h, -1]); }
  return loops.map(([pts, sign]) => {
    const n = pts.length, xy = new Float64Array(2 * n), nm = new Float64Array(2 * n);
    let area = 0; for (let i = 0; i < n; i++) { const a = pts[i], b = pts[(i + 1) % n]; area += a[0] * b[1] - b[0] * a[1]; }
    const sg = (area < 0 ? 1 : -1) * sign;
    for (let i = 0; i < n; i++) {
      const p = pts[i], a = pts[(i - 1 + n) % n], b = pts[(i + 1) % n];
      let ax = p[0] - a[0], ay = p[1] - a[1], bx = b[0] - p[0], by = b[1] - p[1];
      const la = Math.hypot(ax, ay) || 1, lb = Math.hypot(bx, by) || 1;
      const n1x = ay / la, n1y = -ax / la, n2x = by / lb, n2y = -bx / lb;
      let mx = n1x + n2x, my = n1y + n2y; const ml = Math.hypot(mx, my) || 1; mx /= ml; my /= ml;
      const miter = Math.min(4, 1 / Math.max(0.25, mx * n1x + my * n1y));
      xy[2 * i] = p[0]; xy[2 * i + 1] = p[1]; nm[2 * i] = sg * mx * miter; nm[2 * i + 1] = sg * my * miter;
    }
    return {xy, nm, n};
  });
}
CASES.point_apply = (ic) => {
  let data = pointData.get(ic); if (!data) { data = precomputeNormals(ic); pointData.set(ic, data); }
  const d = 0.25 / 2, loops = [];
  for (const {xy, nm, n} of data) { const pts = new Array(n); for (let i = 0; i < n; i++) pts[i] = [xy[2 * i] + nm[2 * i] * d, xy[2 * i + 1] + nm[2 * i + 1] * d]; loops.push(pts); }
  return R._loopsToD ? R._loopsToD(loops) : loops.length;
};
// Slow cases sample fewer icons (n in the report) so the run stays short.
for (const k of ['slash', 'badge', 'plus_disc']) CASES[k].limit = 40;
CASES.pixel_grid.limit = 20;
// Emit alone: decoded loops to path data (the floor under every render).
if (R._loopsToD) CASES.emit = (ic) => { const loops = []; for (const s of ic.variants.outline.surfaces) { loops.push(s.outer); for (const h of s.holes) loops.push(h); } return R._loopsToD(loops); };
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
// On-demand pages: every icon is built from topology the first time the
// page renders it, through one shared cache (TopoIconCache), and the model
// is decoded lazily, so a page pays decode + build only for the glyphs it
// shows. A theme sets one weight and one size for every icon on the page.
// Each scenario starts from freshly parsed bytes (the decoder caches
// loops on the parsed model) and reports the median of 3 runs:
//   first_*      first render of the page at that theme (decode + build;
//                decode_ms is the lazy decode of the distinct glyphs)
//   switch_*     the theme changes one axis; the cache still holds the old
//                entries, so every distinct glyph builds once more
//   theme_switch setTheme() drops the cache and both axes change
//   repeat       every instance again (all cache hits)
//   theme_switch_sliced  the same switch built ahead with cache.warm in
//                idle slices; max_glyph_ms is the longest slice
// total_ms is main-thread time for the whole page; max_glyph_ms is the
// slowest single build (the longest task if builds are split across
// frames); per_distinct_ms = total_ms / distinct. total_ms and
// max_glyph_ms are each the median over the 3 runs.
const PAGES = [{instances: 100, distinct: 25}, {instances: 300, distinct: 60}];
const THEMES = {base: {weight: 0, size: 24}, weight: {weight: 0.25, size: 24}, size: {weight: 0, size: 16},
                theme2: {weight: 0.5, size: 20}};
function onDemandPage(spec) {
  const glyphs = [];
  for (let i = 0; i < spec.distinct; i++) glyphs.push(pageNames[(i * 3) % pageNames.length]);
  const instances = []; for (let i = 0; i < spec.instances; i++) instances.push(glyphs[i % spec.distinct]);
  function fresh() {
    const t0 = performance.now();
    const parsed = TopoV3.parse(bytes);
    const parseMs = performance.now() - t0;
    return {parseMs, model: TopoV3.decodeModel(parsed, {lazy: true}), cache: TopoIconCache.create({renderer: R})};
  }
  function paint(page, theme) {
    let max = 0;
    const s = performance.now();
    for (const name of instances) {
      const g = performance.now();
      page.cache.render({icon: page.model.icons[name], variant: 'outline', weight: theme.weight, size: theme.size});
      const d = performance.now() - g; if (d > max) max = d;
    }
    return {total_ms: performance.now() - s, max_glyph_ms: max};
  }
  // First render: decode the distinct glyphs (lazy), then build them.
  function first(p, theme) {
    const s = performance.now();
    for (const name of glyphs) p.model.icons[name];
    const decode = performance.now() - s;
    const r = paint(p, theme);
    return {total_ms: decode + r.total_ms, max_glyph_ms: r.max_glyph_ms, decode_ms: decode};
  }
  const scenarios = {
    first_base: (p) => first(p, THEMES.base),
    first_weight: (p) => first(p, THEMES.weight),
    first_size16: (p) => first(p, THEMES.size),
    switch_weight: (p) => { paint(p, THEMES.base); return paint(p, THEMES.weight); },
    switch_size16: (p) => { paint(p, THEMES.base); return paint(p, THEMES.size); },
    theme_switch: (p) => { paint(p, THEMES.weight); p.cache.setTheme('theme-2'); return paint(p, THEMES.theme2); },
    repeat: (p) => { paint(p, THEMES.weight); return paint(p, THEMES.weight); },
  };
  // Theme switch built ahead in idle slices (cache.warm, default budget):
  // max_glyph_ms here is the longest slice, the main-thread task a user
  // could feel; total_ms adds the final all-hits paint.
  if (TopoIconCache.create({renderer: R}).warm) scenarios.theme_switch_sliced = (p) => {
    paint(p, THEMES.weight); p.cache.setTheme('theme-2');
    const queue = [], reqs = instances.map((name) => ({icon: p.model.icons[name], variant: 'outline', weight: THEMES.theme2.weight, size: THEMES.theme2.size}));
    p.cache.warm(reqs, {schedule: (fn) => queue.push(fn)});
    let total = 0, max = 0;
    while (queue.length) { const s = performance.now(); queue.shift()(); const d = performance.now() - s; total += d; if (d > max) max = d; }
    const last = paint(p, THEMES.theme2);
    return {total_ms: total + last.total_ms, max_glyph_ms: Math.max(max, last.total_ms)};
  };
  const out = {instances: spec.instances, distinct: spec.distinct};
  const parse = [];
  for (const [k, run] of Object.entries(scenarios)) {
    const runs = [];
    // Each run starts from a collected heap, so garbage left by earlier
    // runs (every run re-parses the whole model) is not billed to this one.
    for (let r = 0; r < 3; r++) { const p = fresh(); parse.push(p.parseMs); if (window.gc) window.gc(); runs.push(run(p)); }
    // Medians of the 3 runs, each on its own: one garbage-collection pause
    // in one run moves neither the total nor the longest task.
    const maxGlyph = runs.map((r) => r.max_glyph_ms).sort((a, b) => a - b)[1];
    runs.sort((a, b) => a.total_ms - b.total_ms);
    const m = runs[1];
    out[k] = {total_ms: +m.total_ms.toFixed(2), max_glyph_ms: +maxGlyph.toFixed(2),
              per_distinct_ms: +(m.total_ms / spec.distinct).toFixed(3)};
    if (m.decode_ms !== undefined) out[k].decode_ms = +m.decode_ms.toFixed(2);
  }
  parse.sort((a, b) => a - b);
  out.parse_ms = +parse[Math.floor(parse.length / 2)].toFixed(2);
  return out;
}
const pageNames = Object.keys(M.icons).filter(n => { const o = M.icons[n].variants.outline; return o && o.surfaces.length && o.critical; });
window.__page = () => {
  const out = pageRun();
  if (window.TopoIconCache) out.on_demand = PAGES.map(onDemandPage);
  return out;
};
function run() {
  const res = {}, allNames = names;
  for (const [k, fn] of Object.entries(CASES)) {
    const names = fn.limit ? allNames.slice(0, fn.limit) : allNames;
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
  // CHROME_ARGS: extra flags, e.g. '--single-process --no-zygote' where the
  // browser cannot start its helper processes (a sandboxed agent shell).
  const extra = (process.env.CHROME_ARGS || '').split(/\s+/).filter(Boolean);
  const proc = spawn(chrome, [...extra, '--headless=new', '--no-sandbox', '--disable-gpu', '--js-flags=--expose-gc', `--remote-debugging-port=${port}`,
    '--user-data-dir=' + path.join(ROOT, 'dist', 'chrome-profile'), 'about:blank'], {stdio: 'ignore'});
  let ws;
  for (let i = 0; i < 150 && !ws; i++) {                  // up to 30 s: CI runners start Chrome slowly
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
  // On-demand page: a theme switch built ahead with cache.warm() must never
  // block for more than one frame, and must finish within its total.
  const od = budget.page_on_demand_throttled;
  const odPage = od && (pageSlow.on_demand || []).find((p) => p.instances === od.instances && p.distinct === od.distinct);
  if (od && odPage) {
    const sw = odPage.theme_switch_sliced;
    if (!sw) broken.push('page: theme switch cannot be built ahead (TopoIconCache has no warm())');
    else {
      if (sw.max_glyph_ms > od.theme_switch_longest_task_ms) {
        broken.push(`page: theme switch longest task ${sw.max_glyph_ms.toFixed(1)} ms at ${throttle}x > ${od.theme_switch_longest_task_ms} ms`);
      }
      if (sw.total_ms > od.theme_switch_total_ms) {
        broken.push(`page: theme switch total ${sw.total_ms.toFixed(1)} ms at ${throttle}x > ${od.theme_switch_total_ms} ms`);
      }
    }
  }
  report.broken = broken;
  fs.writeFileSync(out, JSON.stringify(report, null, 1));
  console.log(JSON.stringify(report, null, 1));
  if (broken.length) { console.error('RENDER BUDGET BROKEN: ' + broken.join('; ')); process.exit(1); }
}
main();
