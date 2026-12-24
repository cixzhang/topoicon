import {build} from 'esbuild';import fs from 'fs';const T='/home/user/astryx/packages/lab/src/topoicon/__fixtures__/';
await build({entryPoints:['src/conc.ts'],bundle:true,format:'iife',globalName:'Topo',outfile:'tmp-conc.js',define:{MODEL:JSON.stringify(fs.readFileSync(T+'lucide-tests.bin').toString('base64')),GRAPH:fs.readFileSync('graph.json','utf8')},target:'es2022'});
console.table(new Function(fs.readFileSync('tmp-conc.js','utf8')+';return Topo')().run());
