#!/usr/bin/env node
/* validate_subset.js — render-check a treeshaken subset model.
 *
 * Every variant of every icon in the subset is rendered twice:
 *   (a) the decodeModel path (whole subset decoded to v1 shape first),
 *   (b) the direct path (SVGIcon + opts.model on the raw v2 icon).
 * A render fails if it throws, emits no/empty SVG, contains NaN, or
 * falls back to a different variant than requested (a subset that
 * claims a variant must render it). Warnings are counted, not failed:
 * the expected "no critical data" notes on critical: null masters
 * rendered at nonzero weight are reported separately.
 *
 * Usage: node topology/validate_subset.js <subset.json> [...]
 * Exit code 0 = all renders pass.
 */
'use strict';

const fs = require('fs');
const R = require('./renderer.js');

function checkFile(path) {
  const model = JSON.parse(fs.readFileSync(path, 'utf8'));
  const decoded = R.decodeModel(model);
  const icons = Object.keys(model.icons).sort();
  let renders = 0, errors = 0;
  const failures = [];
  const warnings = [];
  let criticalNotes = 0;

  function run(icon, variant, via, opts) {
    renders++;
    let res;
    try {
      res = R.SVGIcon(Object.assign({ icon, variant }, opts));
    } catch (e) {
      errors++;
      failures.push(`${icon} ${variant} (${via}): threw ${e.message}`);
      return;
    }
    if (typeof res.svg !== 'string' || res.svg.length < 20
        || res.svg.indexOf('<svg') !== 0) {
      errors++;
      failures.push(`${icon} ${variant} (${via}): no usable SVG emitted`);
      return;
    }
    if (/NaN/.test(res.svg)) {
      errors++;
      failures.push(`${icon} ${variant} (${via}): SVG contains NaN`);
      return;
    }
    if (res.variant !== variant) {
      errors++;
      failures.push(`${icon} ${variant} (${via}): fell back to `
        + `${res.variant} (${(res.warnings || []).join('; ')})`);
      return;
    }
    for (const w of (res.warnings || [])) {
      if (/no critical data/i.test(w)) criticalNotes++;
      else warnings.push(`${icon} ${variant} (${via}): ${w}`);
    }
  }

  for (const name of icons) {
    const variants = Object.keys(model.icons[name].variants || {}).sort();
    for (const variant of variants) {
      // (a) decodeModel path: decoded icon, no model needed.
      run(decoded.icons[name], variant, 'decodeModel', {});
      // (b) direct path: raw v2 icon + the subset as its model.
      run(model.icons[name], variant, 'direct',
          model.version === 2 ? { model } : {});
    }
  }
  return { path, icons: icons.length, renders, errors, failures,
           warnings, criticalNotes };
}

let totalRenders = 0, totalErrors = 0;
for (const path of process.argv.slice(2)) {
  const r = checkFile(path);
  totalRenders += r.renders;
  totalErrors += r.errors;
  console.log(`${r.path}: ${r.icons} icons, ${r.renders} renders, `
    + `${r.errors} errors, ${r.warnings.length} warnings `
    + `(${r.criticalNotes} expected no-critical-data notes)`);
  for (const f of r.failures) console.log('  FAIL ' + f);
  for (const w of r.warnings.slice(0, 10)) console.log('  warn ' + w);
  if (r.warnings.length > 10) {
    console.log(`  ... and ${r.warnings.length - 10} more warnings`);
  }
}
console.log(`total: ${totalRenders} renders, ${totalErrors} errors`);
process.exit(totalErrors ? 1 : 0);
