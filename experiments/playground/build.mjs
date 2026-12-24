import {build} from 'esbuild';import fs from 'fs';import {createRequire} from 'module';const R=createRequire(import.meta.url)('./raster.cjs');
const T='/home/user/astryx/packages/lab/src/topoicon/__fixtures__/';const model=fs.readFileSync(T+'lucide-tests.bin').toString('base64');
const lic=fs.readFileSync(T+'LICENSE-lucide','utf8').replace(/\*\//g,'');fs.mkdirSync('out',{recursive:true});
const run=(entry,out,def,ban)=>build({entryPoints:[entry],bundle:true,format:'iife',globalName:'Topo',outfile:out,define:{MODEL:JSON.stringify(model),...def},banner:ban?{js:'/*\n'+lic+'\n*/'}:{},target:'es2022',logLevel:'warning'});
const load=f=>new Function(fs.readFileSync(f,'utf8')+';return Topo')();
let g;if(fs.existsSync('graph.json')&&!process.argv.includes('--graph'))g=JSON.parse(fs.readFileSync('graph.json'));else{await run('src/pre.ts','tmp-pre.js',{});g=load('tmp-pre.js').pre()}
if(!Object.keys(g.fill).length||process.argv.includes('--fill')){g.fill={};await run('src/engine.ts','tmp-eng.js',{GRAPH:JSON.stringify(g)});const E=load('tmp-eng.js');
 for(const n of E.names)if(E.has(n,'filled')){const ref=R.raster(E.build(n,{...E.drawn,style:'filled',fillFrom:'drawn'}).ink);const cnt=(E.build(n,E.drawn).ink.match(/M/g)||[]).length;let best={mask:0,iou:0};for(let k=0;k<Math.min(256,1<<cnt);k++){let d;try{d=E.build(n,{...E.drawn,style:'filled',mask:k}).ink}catch{continue}if(!d)continue;const i=R.iou(R.raster(d),ref);if(i>best.iou+1e-6)best={mask:k,iou:i}}best.iou=+best.iou.toFixed(4);g.fill[n]=best}
}
{const D=createRequire(import.meta.url)('./duo.cjs');await run('src/engine.ts','tmp-eng.js',{GRAPH:JSON.stringify(g)});const E=load('tmp-eng.js');g.duo={};let hit=0,all=0,dif=[];for(const n of E.names){const d=D(E.faces(n));if(d)g.duo[n]=d;const b=E.setBits(n);if(b&&d){all++;JSON.stringify(b)===JSON.stringify(d.body)?hit++:dif.push(n)}}console.log('duo: body rule = Lucide on',hit,'/',all,'differs:',dif.join(' '))}
fs.writeFileSync('graph.json',JSON.stringify(g));await run('src/engine.ts','out/engine.js',{GRAPH:JSON.stringify(g)},true);
await build({entryPoints:['src/engine.ts'],bundle:true,format:'esm',outfile:'../axui/engine.js',define:{MODEL:JSON.stringify(model),GRAPH:JSON.stringify(g)},banner:{js:'/*\n'+lic+'\n*/'},target:'es2022',logLevel:'warning'});
const f=Object.entries(g.fill).sort((a,b)=>a[1].iou-b[1].iou);const v=f.map(x=>x[1].iou);console.log('graph ok',Object.values(g.ok).filter(Boolean).length,'/',Object.keys(g.ok).length,'bytes',JSON.stringify(g).length,JSON.stringify(g.caps).length);
console.log('fill morph vs drawn n',v.length,'median',v[v.length>>1],'>=.97',v.filter(x=>x>=.97).length,'>=.95',v.filter(x=>x>=.95).length,'worst',f.slice(0,16).map(x=>x[0]+' '+x[1].iou).join(', '));
