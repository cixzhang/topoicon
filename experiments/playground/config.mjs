// Where the pieces are. ASTRYX is a checkout of meta/astryx, which holds the lab TopoIcon code and the Lucide fixture.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
export const here = path.dirname(fileURLToPath(import.meta.url));
export const lab = path.join(process.env.ASTRYX ?? path.resolve(here, '../../../astryx'), 'packages/lab/src/topoicon');
if (!fs.existsSync(lab)) throw Error(`No lab TopoIcon code at ${lab}. Set ASTRYX to a checkout of meta/astryx.`);
export const MODELS = {
  lucide: path.join(lab, '__fixtures__/lucide-tests.bin'),
  heroicons: path.join(here, 'data/heroicons.bin'),
  phosphor: path.join(here, 'data/phosphor.bin'),
};
export const STROKE = {lucide: 2, heroicons: 1.5, phosphor: 1.5};
export const base64 = lib => fs.readFileSync(MODELS[lib]).toString('base64');
export const options = {bundle: true, target: 'es2022', logLevel: 'warning', alias: {topoicon: lab}};
export const iife = {...options, format: 'iife', globalName: 'Topo'};
export const load = file => new Function(fs.readFileSync(file, 'utf8') + ';return Topo')();
