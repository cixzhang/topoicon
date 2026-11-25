#!/usr/bin/env node
/* Builds topology/css-axis-demo.html: one icon (Lucide toggle), one
 * author-defined axis (--icon-state, 0 = off, 1 = on), pure CSS.
 *
 *   node topology/build_css_axis_demo.js
 *
 * Keyframe 0 is the Lucide `toggle-left` master and keyframe 1 is the
 * Lucide `toggle-right` master. The page has no <script>: CSS picks the
 * stop from --icon-state with @container style() and transitions `d`.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const V3 = require('./v3-decoder.js');
const CSSAxis = require('./css-axis.js');

const HERE = __dirname;
const bytes = fs.readFileSync(path.join(HERE, 'model', 'lucide-model-v3.bin'));
const model = V3.decodeModel(V3.parse(new Uint8Array(bytes)));

const axis = CSSAxis.axisCSS({
  axis: 'state',
  from: model.icons['toggle-left'].variants.outline,
  to: model.icons['toggle-right'].variants.outline,
  selector: '.topo-toggle'
});

function icon(extraClass, style, label) {
  const st = style ? ` style="${style}"` : '';
  const a11y = label
    ? `role="img" aria-label="${label}"`
    : 'aria-hidden="true" focusable="false"';
  return `<svg class="topo-toggle ${extraClass}"${st} viewBox="0 0 24 24" ${a11y}>`
    // The d attribute (stop 0) is the fallback where CSS `d` is not applied.
    + `<path d="${axis.ds[0]}" fill="currentColor" fill-rule="evenodd"/></svg>`;
}

const steps = [0, 0.25, 0.5, 0.75, 1];
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>TopoIcon CSS axis demo: --icon-state</title>
<style>
${axis.css}

body { font: 14px/1.4 system-ui, sans-serif; margin: 24px; color: #1c1c1e; background: #fff; }
h1 { font-size: 18px; margin: 0 0 4px; }
p { margin: 0 0 16px; max-width: 640px; }
.row { display: flex; gap: 24px; align-items: end; margin-bottom: 24px; }
.cell { display: flex; flex-direction: column; align-items: center; gap: 6px; }
.cell code { font-size: 12px; color: #555; white-space: nowrap; }
.topo-toggle { width: 96px; height: 96px; }
.live { display: flex; gap: 16px; align-items: center; }
.live label { display: flex; gap: 12px; align-items: center; cursor: pointer; }
/* Interaction with no JS: the checkbox sets the axis on its label. */
.live label:has(input:checked) { --icon-state: 1; }
@media (forced-colors: active) { .topo-toggle path { fill: CanvasText; } }
</style>
</head>
<body>
<h1>One icon, one author-defined axis: <code>--icon-state</code></h1>
<p>Keyframe 0 is Lucide <code>toggle-left</code>, keyframe 1 is Lucide <code>toggle-right</code>.
The build step aligned their points (${axis.points} points) and wrote one path per stop; CSS picks the stop with <code>@container style()</code> and transitions <code>d</code>. This page has no JavaScript.</p>
<div class="row" id="static">
${steps.map((s) => `  <div class="cell">${icon('', `--icon-state: ${s}`)}<code>--icon-state: ${s}</code></div>`).join('\n')}
</div>
<div class="live" id="live">
  <label>${icon('', '')}<input type="checkbox"> Toggle (sets --icon-state: 1; CSS transitions the path)</label>
</div>
</body>
</html>
`;
fs.writeFileSync(path.join(HERE, 'css-axis-demo.html'), html);
console.log('wrote topology/css-axis-demo.html', axis.points, 'points,',
  html.length, 'bytes');
