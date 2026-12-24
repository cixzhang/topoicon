// Runs every check for every library, a few processes at a time.
import {execFile} from 'node:child_process';
import os from 'node:os';
import path from 'node:path';
import {MODELS, here} from '../config.mjs';
const jobs = Object.keys(MODELS).flatMap(l => [['concentric.mjs', l], ...['outline', 'filled', 'pixel'].map(s => ['stress.mjs', l, s])]);
const next = async () => {for (let j; (j = jobs.shift());) await new Promise(ok => execFile('node', [path.join(here, 'checks', j[0]), ...j.slice(1)], (e, out, err) => {process.stdout.write(out + err); if (e) process.exitCode = 1; ok()}))};
await Promise.all(Array.from({length: Math.max(1, Math.min(4, os.cpus().length - 1))}, next));
