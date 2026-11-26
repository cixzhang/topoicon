#!/usr/bin/env node
'use strict';
// GR11 evidence: Lottie (lottie-web) and the compiled CSS side by side at 0/25/50/75/100%.
//   node scripts/lottie-compare-page.js <lottie_svg.min.js> out.html [fixture names...]
// lottie-web is a reference only (npm pack lottie-web); it is not a dependency.
const path=require('node:path');const L=require('../topology/lottie-import.js'),fs=require('fs');
const [lottiePath,outPath,...pick]=process.argv.slice(2);const FIX=path.join(__dirname,'..','test','fixtures','lottie');
const names=pick.length?pick:['checkCircle','heart','menu','playPause','loading'];
const lottieJs=fs.readFileSync(lottiePath,'utf8');
let css='',rows='',data={};
for(const n of names){const j=JSON.parse(fs.readFileSync(path.join(FIX,n+'.json')));const o=L.compile(j,{name:n,morph:'frames'});css+=o.css+'\n';data[n]={json:j,frames:j.op-j.ip,fr:j.fr,ip:j.ip};
 let cells='';for(const q of [0,0.25,0.5,0.75,1]){const f=Math.min(j.op-1,j.ip+Math.round(q*(j.op-j.ip)));cells+='<td><div class="lot" data-n="'+n+'" data-f="'+f+'"></div></td><td class="ours" data-f="'+f+'" data-fr="'+j.fr+'" data-ip="'+j.ip+'">'+o.svg.replace('width="24" height="24"','width="96" height="96"')+'</td>';}
 rows+='<tr><th>'+n+'</th>'+cells+'</tr>';}
const head='<tr><th></th>'+[0,25,50,75,100].map(p=>'<th>Lottie '+p+'%</th><th>CSS '+p+'%</th>').join('')+'</tr>';
const page='<!doctype html><meta charset=utf-8><style>body{font:11px sans-serif;margin:6px;background:#fff;color:#1c1e21;--icon-ink:#1c1e21}td{padding:2px}.lot{width:96px;height:96px}th{font-weight:600}\n'+css+'</style><table>'+head+rows+'</table><script>'+lottieJs+'</script><script>'+fs.readFileSync(path.join(__dirname,'..','topology','lottie-import.js'),'utf8')+'</script><script>const D='+JSON.stringify(data)+';'+
`document.querySelectorAll('.lot').forEach(el=>{const n=el.dataset.n;const a=lottie.loadAnimation({container:el,renderer:'svg',loop:false,autoplay:false,animationData:JSON.parse(JSON.stringify(D[n].json))});a.addEventListener('DOMLoaded',()=>a.goToAndStop(+el.dataset.f,true));});
document.querySelectorAll('td.ours svg').forEach(svg=>{const td=svg.parentNode;const c=TopoLottie.controls(svg);c.pause();c.seek((+td.dataset.f-+td.dataset.ip)/+td.dataset.fr*1000);});</script>`;
fs.writeFileSync(outPath,page);
