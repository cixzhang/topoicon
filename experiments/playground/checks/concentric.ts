import {parse as decode} from '/home/user/astryx/packages/lab/src/topoicon/format/decoder';
import * as after from './roundness';import * as before from './roundness.before';
declare const MODEL:string;declare const GRAPH:any;const m:any=decode(Uint8Array.from(atob(MODEL),c=>c.charCodeAt(0)));
export function run(){const out:any={};for(const [nm,E] of [['before',before],['after',after]] as any)for(const k of [1.25,1.5,1.75]){let groups=0,big=0,bad=0,worst=0;const who:any={};let grew=0,corners=0,uneven=0;const uw:any={};
 for(const n in m.icons)for(const v of ['outline','filled']){const x=m.icons[n].variants[v];if(!x?.surfaces)continue;const loops=x.surfaces.flatMap((s:any)=>[s.outer,...s.holes]).map((i:number)=>m.loops[i]),caps=GRAPH.caps[n+'/'+v];
  const key={};E.morph(loops,m.quant,{corners:k,joint:0,ends:1,tip:1},false,key,caps);const A=E.memoOf(key);
  for(const c of A.C)if(c.R>0){corners++;if(c.last>c.R+.02)grew++}
  {const o=A.C.filter((c:any)=>c.turn>0&&c.R>0&&Math.abs(c.turn-Math.PI/2)<.05);const by:any={};for(const c of o)(by[c.R.toFixed(0)]??=[]).push(c.last);for(const q in by)if(Math.max(...by[q])-Math.min(...by[q])>.3){uneven++;uw[n+(v==='filled'?'*':'')]=1}}
  for(const g of E.concentric(A.C,A.w)){if(g.length<2)continue;groups++;if(g.length>2)big++;const live=g.filter(([c]:any)=>c.last>1e-3);if(live.length<2)continue;const d=live.map(([c,R]:any)=>c.last-R),e=Math.max(...d)-Math.min(...d);if(e>.05){bad++;who[n+(v==='filled'?'*':'')]=1}worst=Math.max(worst,e)}}
 out[nm+' '+k]={groups,nested:big,bad,worst:+worst.toFixed(2),corners,grew,uneven,uw:Object.keys(uw).slice(0,14).join(' '),who:Object.keys(who).slice(0,3).join(' ')}}return out}
