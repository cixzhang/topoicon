#!/usr/bin/env node
'use strict';
// GR6 real-browser scan: a self-running page that renders every generated
// variant at 1x and 2x and finds clipping (ink outside the frame, measured as
// the ink difference against a view four whole pixels larger) and edge
// slivers (an outermost ink row or column under 25% coverage, below 24px).
//   node scripts/containment-scan-page.js topology/renderer.js model.bin out.html
//   chrome --headless=new --virtual-time-budget=900000 --dump-dom out.html
// The result JSON is in <pre id="out">. Differences under 1 px of ink are
// rasterizer noise (strokes) and are not counted.
const fs = require('node:fs');
const [rendererPath, modelPath, out] = process.argv.slice(2);
const T = require('node:path').join(__dirname, '..', 'topology') + '/';
const js = (p) => fs.readFileSync(p, 'utf8').replace(/<\/script/g, '<\\/script');
const html = `<!doctype html><meta charset="utf-8"><pre id="out">running</pre>
<script>${js(T + 'core.js')}</script><script>${js(T + 'v3-decoder.js')}</script><script>${js(rendererPath)}</script><script>${js(T + 'modifier-raster.js')}</script><script>${js(T + 'modifiers.js')}</script>
<script>
const R = window.TopoRenderer, MOD = window.TopoModifiers;
const bytes = Uint8Array.from(atob('${fs.readFileSync(modelPath).toString('base64')}'), c => c.charCodeAt(0));
const MODEL = TopoV3.decodeModel(TopoV3.parse(bytes), {lazy: true});
const WEIGHTS = [300, 700], SIZES = [12, 16, 24], DPRS = [1, 2], MODS = [null, 'slash', 'badge', 'plus'];
function load(svg) { return new Promise(res => { const img = new Image(); img.onload = () => res(img); img.onerror = () => res(null); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); }); }
async function ink(svg, px, expand) {
  // expanded view: 4 whole pixels of margin, so the frame keeps the same pixel phase
  const padU = 4 * 24 / px, n = expand ? px + 8 : px;
  const s = expand ? svg.replace('viewBox="0 0 24 24"', 'viewBox="' + (-padU) + ' ' + (-padU) + ' ' + (24 + 2 * padU) + ' ' + (24 + 2 * padU) + '"').replace(/width="[^"]*" height="[^"]*"/, 'width="' + n + '" height="' + n + '"')
                   : svg.replace(/width="[^"]*" height="[^"]*"/, 'width="' + px + '" height="' + px + '"');
  const img = await load(s); if (!img) return null;
  const c = document.createElement('canvas'); c.width = c.height = n;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0, n, n);
  const d = g.getImageData(0, 0, n, n).data; let sum = 0;
  const col = new Float32Array(n), row = new Float32Array(n);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) { const a = d[(y * n + x) * 4 + 3] / 255; sum += a; if (a > col[x]) col[x] = a; if (a > row[y]) row[y] = a; }
  let sliver = false;
  for (const arr of [col, row]) {
    const first = arr.findIndex(v => v > 0.02), last = n - 1 - [...arr].reverse().findIndex(v => v > 0.02);
    if (first >= 0 && (arr[first] < 0.25 || arr[last] < 0.25)) sliver = true;
  }
  return {sum, sliver};
}
(async () => {
  const off = {clip: [], sliver: []}; let n = 0;
  for (const name of Object.keys(MODEL.icons)) {
    const icon = MODEL.icons[name];
    for (const style of ['outline', 'filled']) {
      if (!icon.variants[style]) continue;
      for (const w of WEIGHTS) for (const size of SIZES) for (const mod of MODS) {
        const pick = R.resolveMaster(icon, {style, weight: w, size});
        let svg;
        try {
          svg = mod ? MOD.render({renderer: R, icon, variant: pick.variant, modifier: mod, weight: pick.weight, size}).svg
                    : R.SVGIcon({icon, variant: pick.variant, weight: pick.weight, size}).svg;
        } catch (e) { continue; }
        for (const dpr of DPRS) {
          const px = size * dpr, a = await ink(svg, px, false), b = await ink(svg, px, true);
          if (!a || !b) continue;
          n++;
          const key = [name, style, w, size + 'px', mod || 'plain', dpr + 'x'].join(' ');
          const lost = b.sum - a.sum;
          if (lost > 1.0) off.clip.push([key, +lost.toFixed(2)]);
          if (a.sliver && size < 24) off.sliver.push(key);
        }
      }
    }
  }
  document.getElementById('out').textContent = JSON.stringify({renders: n, clip: off.clip.length, sliver: off.sliver.length, clipList: off.clip, sliverList: off.sliver.slice(0, 400)});
  document.title = 'done';
})();
</script>`;
fs.writeFileSync(out, html);
