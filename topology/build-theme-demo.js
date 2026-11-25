#!/usr/bin/env node
'use strict';
/**
 * Build topology/theme-container-demo.html.
 *
 * Panel 1's variant layers are pre-rendered with the real renderer
 * (topology/renderer.js) at build time — not hand-drawn — from the
 * 62-icon Lucide subset (model/lucide-subset.json), so the page works
 * from file://. Panel 2's weight layers (deltas 0/+1/+2 per icon) are
 * pre-rendered the same way; the browser loads no model and does no
 * rendering at all — the weight switch is pure CSS on --ticon-weight.
 *
 * Usage: node topology/build-theme-demo.js
 * (run from ~/workspace/lucide-font-compiler)
 */
var fs = require('fs');
var path = require('path');

var ROOT = path.join(__dirname, '..');
var TOPOLOGY = path.join(ROOT, 'topology');
var renderer = require(path.join(TOPOLOGY, 'renderer.js'));
var model = require(path.join(TOPOLOGY, 'model', 'lucide-subset.json'));

var ICONS = ['heart', 'home', 'star', 'bell', 'search', 'settings'];

function inner(svg) {
  return svg.replace(/^<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '');
}

function layer(name, variant) {
  var r = renderer.SVGIcon({
    variant: variant,
    icon: model.icons[name],
    model: model,
    size: 24,
    weight: 0,
    colors: { ink: 'currentColor' }
  });
  if (r.warnings.length) {
    console.warn(name, variant, 'warnings:', r.warnings.join('; '));
  }
  return inner(r.svg);
}

function ticon(name) {
  return '<span class="ticon" role="img" aria-label="' + name + '">'
    + '<svg viewBox="0 0 24 24" width="48" height="48" aria-hidden="true">'
    + '<g class="ticon-layer ticon-outline">' + layer(name, 'outline') + '</g>'
    + '<g class="ticon-layer ticon-filled">' + layer(name, 'filled') + '</g>'
    + '</svg><span class="cap">' + name + '</span></span>';
}

function ticonSmall(name) {
  return '<span class="ticon" role="img" aria-label="' + name + '">'
    + '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">'
    + '<g class="ticon-layer ticon-outline">' + layer(name, 'outline') + '</g>'
    + '<g class="ticon-layer ticon-filled">' + layer(name, 'filled') + '</g>'
    + '</svg></span>';
}

var iconRow = ICONS.map(ticon).join('\n      ');

// --- Panel 2: precomputed discrete weight layers --------------------
// The theme declares the mapping once (font-weight -> --ticon-weight);
// each icon carries three layers rendered at build time (deltas 0/+1/+2)
// and CSS shows the one matching --ticon-weight. No computed-style
// read, no re-render, no extra pass. The clamp is baked into the layer:
// bell's +1 and +2 layers are both the capped 0.98u render.
var FW_STEPS = [400, 600, 700]; // font-weight -> --ticon-weight 0/1/2
function fmtDelta(v) { return (v >= 0 ? '+' : '') + v.toFixed(2) + 'u'; }
function weightRender(name, step) {
  var r = renderer.SVGIcon({
    variant: 'outline', icon: model.icons[name], model: model,
    size: 24, weight: step, colors: { ink: 'currentColor' }
  });
  if (r.warnings.length) {
    console.warn(name, 'weight +' + step, 'warnings:', r.warnings.join('; '));
  }
  return r;
}
function weightCaption(fw, step, r) {
  var s = 'fw&nbsp;' + fw + ' · --ticon-weight:&nbsp;' + step
    + ' · requested&nbsp;' + fmtDelta(r.deltaRequested)
    + ', applied&nbsp;' + fmtDelta(r.delta);
  if (r.deltaCapped) s += ' — capped:&nbsp;' + r.capReason;
  return s;
}
function weightLine(name, cls, label, idAttr) {
  var layers = '';
  var caps = '';
  for (var step = 0; step <= 2; step++) {
    var r = weightRender(name, step);
    layers += '<g class="w-' + step + '">' + inner(r.svg) + '</g>';
    caps += '<span class="wcap wcap-' + step + '">'
      + weightCaption(FW_STEPS[step], step, r) + '</span>';
  }
  var id = idAttr ? ' id="' + idAttr + '"' : '';
  return '<div class="wline ' + cls + '"' + id + ' data-icon="' + name + '">'
    + '<span class="wicon"><svg viewBox="0 0 24 24" width="24" height="24"'
    + ' aria-hidden="true">' + layers + '</svg></span>'
    + '<span>' + label + '</span>' + caps + '</div>';
}
var weightLines = [
  weightLine('heart', 'text-regular', 'Regular — the quick brown fox'),
  weightLine('heart', 'text-semibold', 'Semibold — the quick brown fox'),
  weightLine('heart', 'text-bold', 'Bold — the quick brown fox'),
  weightLine('bell', 'text-bold', 'Bold bell — capped at build time'),
  weightLine('heart', 'text-regular', 'Try it — the quick brown fox', 'wInteractive')
].join('\n  ');

var template = '<!DOCTYPE html>\n'
+ '<html><head><meta charset="utf-8">\n'
+ '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
+ '<title>Ticon theme-container demo — container queries + font-weight</title>\n'
+ '<style>\n'
+ '  * { box-sizing: border-box; }\n'
+ '  body { margin: 0 auto; padding: 20px 24px 40px; max-width: 880px;\n'
+ '         background: #fff; color: #111;\n'
+ '         font-family: -apple-system, Helvetica, Arial, sans-serif; }\n'
+ '  h1 { font-size: 20px; margin: 0 0 4px; }\n'
+ '  .sub { color: #555; font-size: 13px; line-height: 1.55; margin: 0 0 20px; }\n'
+ '  .sub code, .how code, .wcap code { font-family: ui-monospace, monospace;\n'
+ '    font-size: 12px; background: #f4f4f4; padding: 1px 4px; border-radius: 3px; }\n'
+ '  section.panel { border: 1px solid #ddd; border-radius: 12px;\n'
+ '    padding: 16px 18px 18px; margin-bottom: 20px; }\n'
+ '  section.panel h2 { font-size: 15px; margin: 0 0 4px; }\n'
+ '  section.panel > p { font-size: 13px; color: #444; line-height: 1.55;\n'
+ '    margin: 0 0 12px; }\n'
+ '  .tag { display: inline-block; font-size: 11px; font-weight: 700;\n'
+ '    letter-spacing: .05em; text-transform: uppercase; border-radius: 4px;\n'
+ '    padding: 2px 6px; margin-left: 6px; vertical-align: 1px; }\n'
+ '  .tag.css { background: #dcfce7; color: #166534; }\n'
+ '  .tag.js { background: #dbeafe; color: #1e40af; }\n'
+ '  .how { font-size: 12px; color: #555; line-height: 1.6; margin: 14px 0 0;\n'
+ '    border-top: 1px solid #eee; padding-top: 10px; }\n'
+ '  .how b { color: #111; }\n'
+ '  .how pre { font-family: ui-monospace, monospace; font-size: 11.5px;\n'
+ '    background: #fafafa; border: 1px solid #eee; border-radius: 6px;\n'
+ '    padding: 8px 10px; overflow-x: auto; margin: 6px 0 0; }\n'
+ '\n'
+ '  /* --- Panel 1: the theme container ------------------------------- */\n'
+ '  .theme-box {\n'
+ '    container-name: theme;\n'
+ '    container-type: style;\n'
+ '    --ticon-variant: outline;\n'
+ '    border: 1px solid #e5e5e5; border-radius: 10px; padding: 14px;\n'
+ '    background: #fafafa;\n'
+ '  }\n'
+ '  .seg { display: inline-flex; border: 1px solid #ccc; border-radius: 8px;\n'
+ '    overflow: hidden; margin-bottom: 14px; }\n'
+ '  .seg button { border: 0; background: #fff; font: inherit; font-size: 14px;\n'
+ '    padding: 10px 16px; min-height: 44px; cursor: pointer; }\n'
+ '  .seg button.on { background: #111; color: #fff; }\n'
+ '  .icon-row { display: flex; gap: 18px; flex-wrap: wrap; align-items: flex-start; }\n'
+ '  .ticon { display: inline-flex; flex-direction: column; align-items: center;\n'
+ '    gap: 4px; color: #111; }\n'
+ '  .ticon svg { display: block; }\n'
+ '  .ticon .cap { font-size: 11px; color: #666; font-family: ui-monospace, monospace; }\n'
+ '\n'
+ '  /* THE SWITCH: whichever style container is nearest decides.\n'
+ '     Row icons answer to the theme container; button icons answer to\n'
+ '     their own button (each button is a style container too). */\n'
+ '  .ticon .ticon-filled { display: none; }\n'
+ '  @container style(--ticon-variant: filled) {\n'
+ '    .ticon .ticon-outline { display: none; }\n'
+ '    .ticon .ticon-filled { display: block; }\n'
+ '  }\n'
+ '\n'
+ '  .tbtns { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 16px; }\n'
+ '  .tbtn {\n'
+ '    container-type: style;\n'
+ '    display: inline-flex; align-items: center; gap: 8px;\n'
+ '    font: inherit; font-size: 15px; padding: 10px 16px; min-height: 44px;\n'
+ '    border: 1px solid #ccc; border-radius: 999px; background: #fff;\n'
+ '    cursor: pointer; color: #111;\n'
+ '  }\n'
+ '  .tbtn[aria-selected="true"] {\n'
+ '    --ticon-variant: filled;\n'
+ '    background: #111; color: #fff; border-color: #111;\n'
+ '  }\n'
+ '\n'
+ '  /* --- Panel 2: weight follows font-weight, by convention -------- */\n'
+ '  /* The theme declares the mapping once: wherever it sets a\n'
+ '     font-weight it also sets --ticon-weight. Each line is its own\n'
+ '     style container, so the query below reads the line\'s value. */\n'
+ '  .wline { container-name: wline; container-type: style;\n'
+ '    display: flex; align-items: center;\n'
+ '    gap: 10px; font-size: 20px; padding: 9px 0;\n'
+ '    border-bottom: 1px solid #f0f0f0; }\n'
+ '  .wline .wicon { display: inline-flex; width: 24px; height: 24px; flex: none; }\n'
+ '  .wline .wicon svg { width: 24px; height: 24px; }\n'
+ '  .wline .wcap { margin-left: auto; font-family: ui-monospace, monospace;\n'
+ '    font-size: 12px; color: #555; text-align: right; line-height: 1.5; }\n'
+ '  .text-regular { font-weight: 400; --ticon-weight: 0; }\n'
+ '  .text-semibold { font-weight: 600; --ticon-weight: 1; }\n'
+ '  .text-bold { font-weight: 700; --ticon-weight: 2; }\n'
+ '  /* Weight layers + captions: only the step matching --ticon-weight shows. */\n'
+ '  .wline .w-1, .wline .w-2, .wline .wcap-1, .wline .wcap-2 { display: none; }\n'
+ '  @container wline style(--ticon-weight: 1) {\n'
+ '    .wline .w-0, .wline .wcap-0 { display: none; }\n'
+ '    .wline .w-1, .wline .wcap-1 { display: block; }\n'
+ '  }\n'
+ '  @container wline style(--ticon-weight: 2) {\n'
+ '    .wline .w-0, .wline .wcap-0 { display: none; }\n'
+ '    .wline .w-2, .wline .wcap-2 { display: block; }\n'
+ '  }\n'
+ '  .wctrl { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }\n'
+ '  .wctrl button { font: inherit; font-size: 14px; padding: 10px 14px;\n'
+ '    min-height: 44px; border: 1px solid #ccc; border-radius: 8px;\n'
+ '    background: #fff; cursor: pointer; }\n'
+ '  .wctrl button.on { background: #111; color: #fff; border-color: #111; }\n'
+ '  .note { font-size: 12px; color: #555; line-height: 1.55; margin-top: 18px;\n'
+ '    border-top: 1px solid #ddd; padding-top: 12px; }\n'
+ '  .note b { color: #111; }\n'
+ '\n'
+ '  @media (max-width: 720px) {\n'
+ '    body { padding: 16px 16px 28px; }\n'
+ '    h1 { font-size: 18px; }\n'
+ '    section.panel { padding: 14px 14px 16px; }\n'
+ '    .seg button, .tbtn, .wctrl button { font-size: 15px; }\n'
+ '    .wline { font-size: 18px; }\n'
+ '    .wline .wcap { font-size: 11px; }\n'
+ '  }\n'
+ '</style></head><body>\n'
+ '<h1>Ticon theme-container demo</h1>\n'
+ '<div class="sub">Two theming proofs for the topological icon format.\n'
+ 'Panel 1: a <b>theme container</b> carries decisions as custom properties and\n'
+ 'container style queries flip the icon variant in <b>pure CSS</b> — no variant\n'
+ 'prop, no per-component JS. Panel 2: icon <b>weight follows\n'
+ '<code>font-weight</code> by a declared convention</b>, also consumed purely\n'
+ 'in CSS. Both panels render real Lucide masters from the 62-icon subset, so\n'
+ 'this page works from <code>file://</code> (the full 2,410-icon set loads the\n'
+ 'same way over HTTP).</div>\n'
+ '\n'
+ '<section class="panel">\n'
+ '  <h2>1 · Variant follows the theme container<span class="tag css">pure CSS</span></h2>\n'
+ '  <p>The theme container is a named style container\n'
+ '  (<code>container-name: theme; container-type: style</code>) holding\n'
+ '  <code>--ticon-variant</code>. Flip the segmented control and every icon in\n'
+ '  the row switches outline ↔ filled — the switch is a container style query,\n'
+ '  not a re-render. The pill buttons prove the per-component half: clicking one\n'
+ '  flips only its <code>aria-selected</code>; a CSS rule turns that state into\n'
+ '  <code>--ticon-variant: filled</code> on the button itself, so a selected\n'
+ '  button shows filled even while the theme says outline.</p>\n'
+ '  <div class="theme-box" id="themeBox">\n'
+ '    <div class="seg" id="variantSeg" role="group" aria-label="Theme variant">\n'
+ '      <button data-variant="outline" class="on">Outline</button>\n'
+ '      <button data-variant="filled">Filled</button>\n'
+ '    </div>\n'
+ '    <div class="icon-row">\n'
+ '      %%ICON_ROW%%\n'
+ '    </div>\n'
+ '    <div class="tbtns">\n'
+ '      <button class="tbtn" data-icon="bell" aria-selected="false">%%TICON_BELL%%Alerts</button>\n'
+ '      <button class="tbtn" data-icon="home" aria-selected="false">%%TICON_HOME%%Home</button>\n'
+ '      <button class="tbtn" data-icon="star" aria-selected="false">%%TICON_STAR%%Saved</button>\n'
+ '    </div>\n'
+ '  </div>\n'
+ '  <div class="how"><b>What is CSS vs JS here.</b> JS only flips state: the\n'
+ '  segmented control sets <code>--ticon-variant</code> on the container, and a\n'
+ '  pill click flips its <code>aria-selected</code>. Everything after that —\n'
+ '  which layer shows — is CSS. The geometry is pre-rendered from the model at\n'
+ '  build time (this file was generated by\n'
+ '  <code>topology/build-theme-demo.js</code> with the real renderer); the\n'
+ '  <i>decision</i> lives in CSS.\n'
+ '<pre>.theme-box { container-name: theme; container-type: style;\n'
+ '  --ticon-variant: outline; }\n'
+ '.tbtn { container-type: style; }\n'
+ '.tbtn[aria-selected="true"] { --ticon-variant: filled; }\n'
+ '@container style(--ticon-variant: filled) {\n'
+ '  .ticon .ticon-outline { display: none; }\n'
+ '  .ticon .ticon-filled { display: block; }\n'
+ '}</pre></div>\n'
+ '</section>\n'
+ '\n'
+ '<section class="panel">\n'
+ '  <h2>2 · Weight follows font-weight — by convention<span class="tag css">explicit convention · pure CSS</span></h2>\n'
+ '  <p>No style read, no re-render. The theme declares the mapping once:\n'
+ '  wherever it sets a <code>font-weight</code> it also sets\n'
+ '  <code>--ticon-weight</code> (<code>400 → 0</code>, <code>600 → 1</code>,\n'
+ '  <code>700 → 2</code>). Each icon carries three precomputed weight layers\n'
+ '  (deltas <code>0 / +1 / +2</code>, rendered at build time) and a container\n'
+ '  style query shows the layer matching <code>--ticon-weight</code>. The\n'
+ '  heart takes the full range; the bold bell is capped — its caption shows\n'
+ '  the clamp baked into the layer at build time.</p>\n'
+ '  %%WEIGHT_LINES%%\n'
+ '  <div class="wctrl" id="weightCtrl">\n'
+ '    <button data-fw="400" class="on">400 · Regular</button>\n'
+ '    <button data-fw="600">600 · Semibold</button>\n'
+ '    <button data-fw="700">700 · Bold</button>\n'
+ '  </div>\n'
+ '  <div class="how"><b>What is CSS vs JS here.</b> All of it is CSS after the\n'
+ '  state flip: the control buttons only swap the line\'s class\n'
+ '  (<code>text-regular / text-semibold / text-bold</code>), which sets\n'
+ '  <code>font-weight</code> and <code>--ticon-weight</code> together — the\n'
+ '  layer switch and the caption switch are both container style queries.\n'
+ '  <b>Tradeoff, stated plainly:</b> the steps are discrete\n'
+ '  (<code>400 / 600 / 700 → 0 / +1 / +2</code>) and every icon ships three\n'
+ '  layers instead of one. The automatic route — read the computed\n'
+ '  <code>font-weight</code> in JS and re-render continuously — is smoother\n'
+ '  but costs an extra render pass; this demo deliberately does not use it.\n'
+ '  A variable font gets the implicit coupling natively, with zero JS: that\n'
+ '  is still the font\'s edge.\n'
+ '<pre>.text-regular { font-weight: 400; --ticon-weight: 0; }\n'
+ '.text-semibold { font-weight: 600; --ticon-weight: 1; }\n'
+ '.text-bold { font-weight: 700; --ticon-weight: 2; }\n'
+ '.wline { container-name: wline; container-type: style; }\n'
+ '@container wline style(--ticon-weight: 2) {\n'
+ '  .wline .w-0 { display: none; }\n'
+ '  .wline .w-2 { display: block; }\n'
+ '}</pre></div>\n'
+ '</section>\n'
+ '\n'
+ '<div class="note"><b>Honesty notes.</b> Every layer on this page was rendered\n'
+ 'at build time with the real renderer from the 62-icon Lucide subset\n'
+ '(<code>model/lucide-subset.js</code>); the page loads no model and no\n'
+ 'renderer in the browser — the only script flips state (segmented control,\n'
+ 'pill toggles, weight class), and every switch after that is CSS. Share a\n'
+ 'state with a hash: <code>#variant=filled</code>,\n'
+ '<code>#selected=bell</code>, <code>#weight=700</code>. Source:\n'
+ '<code>topology/build-theme-demo.js</code>; lives in\n'
+ '<code>cixzhang/topoicon</code>.</div>\n'
+ '\n'
+ '<script>\n'
+ '(function () {\n'
+ '  \'use strict\';\n'
+ '  function $(id) { return document.getElementById(id); }\n'
+ '  function $all(sel, root) { return (root || document).querySelectorAll(sel); }\n'
+ '\n'
+ '  // --- Panel 1: state flips only; the variant switch is CSS. ---\n'
+ '  var themeBox = $(\'themeBox\');\n'
+ '  var segBtns = $all(\'#variantSeg button\');\n'
+ '  function setVariant(v) {\n'
+ '    themeBox.style.setProperty(\'--ticon-variant\', v);\n'
+ '    for (var i = 0; i < segBtns.length; i++) {\n'
+ '      segBtns[i].classList.toggle(\'on\', segBtns[i].getAttribute(\'data-variant\') === v);\n'
+ '    }\n'
+ '  }\n'
+ '  for (var i = 0; i < segBtns.length; i++) {\n'
+ '    segBtns[i].addEventListener(\'click\', function () {\n'
+ '      setVariant(this.getAttribute(\'data-variant\'));\n'
+ '    });\n'
+ '  }\n'
+ '  var tbtns = $all(\'.tbtn\');\n'
+ '  for (var j = 0; j < tbtns.length; j++) {\n'
+ '    tbtns[j].addEventListener(\'click\', function () {\n'
+ '      var cur = this.getAttribute(\'aria-selected\') === \'true\';\n'
+ '      this.setAttribute(\'aria-selected\', cur ? \'false\' : \'true\');\n'
+ '    });\n'
+ '  }\n'
+ '\n'
+ '  // --- Panel 2: weight follows the convention class. ---\n'
+ '  // The button only swaps the line\'s class, which sets font-weight\n'
+ '  // AND --ticon-weight together. The layer + caption switch is CSS;\n'
+ '  // there is no style read and no re-render anywhere on this page.\n'
+ '  var interactive = $(\'wInteractive\');\n'
+ '  var wBtns = $all(\'#weightCtrl button\');\n'
+ '  function setInteractiveWeight(fw) {\n'
+ '    var cls = (fw >= 700) ? \'text-bold\'\n'
+ '      : (fw >= 600) ? \'text-semibold\' : \'text-regular\';\n'
+ '    interactive.classList.remove(\'text-regular\', \'text-semibold\', \'text-bold\');\n'
+ '    interactive.classList.add(cls);\n'
+ '    for (var i = 0; i < wBtns.length; i++) {\n'
+ '      wBtns[i].classList.toggle(\'on\',\n'
+ '        parseInt(wBtns[i].getAttribute(\'data-fw\'), 10) === fw);\n'
+ '    }\n'
+ '  }\n'
+ '  for (var m = 0; m < wBtns.length; m++) {\n'
+ '    wBtns[m].addEventListener(\'click\', function () {\n'
+ '      setInteractiveWeight(parseInt(this.getAttribute(\'data-fw\'), 10));\n'
+ '    });\n'
+ '  }\n'
+ '\n'
+ '  // --- Hash state (shareable + QA): #variant=filled&selected=bell&weight=700 ---\n'
+ '  var hash = window.location.hash.replace(/^#/, \'\');\n'
+ '  if (hash) {\n'
+ '    var params = {};\n'
+ '    hash.split(\'&\').forEach(function (kv) {\n'
+ '      var eq = kv.indexOf(\'=\');\n'
+ '      if (eq !== -1) params[decodeURIComponent(kv.slice(0, eq))] = decodeURIComponent(kv.slice(eq + 1));\n'
+ '    });\n'
+ '    if (params.variant === \'filled\' || params.variant === \'outline\') setVariant(params.variant);\n'
+ '    if (params.selected) {\n'
+ '      var btn = document.querySelector(\'.tbtn[data-icon="\' + params.selected + \'"]\');\n'
+ '      if (btn) btn.setAttribute(\'aria-selected\', \'true\');\n'
+ '    }\n'
+ '    if (params.weight) {\n'
+ '      var fw = parseInt(params.weight, 10);\n'
+ '      if (isFinite(fw)) setInteractiveWeight(fw);\n'
+ '    }\n'
+ '  }\n'
+ '})();\n'
+ '</script>\n'
+ '</body></html>\n';

var html = template
  .split('%%ICON_ROW%%').join(iconRow)
  .split('%%WEIGHT_LINES%%').join(weightLines)
  .split('%%TICON_BELL%%').join(ticonSmall('bell'))
  .split('%%TICON_HOME%%').join(ticonSmall('home'))
  .split('%%TICON_STAR%%').join(ticonSmall('star'));

var outPath = path.join(TOPOLOGY, 'theme-container-demo.html');
fs.writeFileSync(outPath, html);
console.log('wrote', outPath, html.length, 'bytes');
console.log('icons:', ICONS.join(', '));
