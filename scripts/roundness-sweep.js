#!/usr/bin/env node
'use strict';
// GR10 sweep: every shipped Lucide icon at roundness 0 / 0.5 / 1 and
// weight -0.25 / 0 / +0.25. Prints structure changes, added frame
// overflow, added crossings, clearance drops, no-op failures and the
// per-render cost.
//
//   node scripts/roundness-sweep.js [--json out.json]
const fs = require('node:fs');
const res = require('../test/rules/gr10-sweep').run();
const summary = Object.fromEntries(Object.entries(res).map(([k, v]) =>
  [k, Array.isArray(v) ? {count: v.length, first: v.slice(0, 5)} : v]));
console.log(JSON.stringify(summary, null, 1));
const j = process.argv.indexOf('--json');
if (j > 0) fs.writeFileSync(process.argv[j + 1], JSON.stringify(summary, null, 1));
