const fs=require('fs'),R='/home/user/topoicon/topology/';const V=require(R+'v3-decoder.js');
const A=l=>{let a=0;for(let i=0;i<l.length;i++){const p=l[i],q=l[(i+1)%l.length];a+=p[0]*q[1]-q[0]*p[1]}return a/2};
const per=l=>l.reduce((s,p,i)=>{const q=l[(i+1)%l.length];return s+Math.hypot(q[0]-p[0],q[1]-p[1])},0);
const cen=l=>{let a=0,x=0,y=0;for(let i=0;i<l.length;i++){const p=l[i],q=l[(i+1)%l.length],k=p[0]*q[1]-q[0]*p[1];a+=k;x+=(p[0]+q[0])*k;y+=(p[1]+q[1])*k}return[x/(3*a),y/(3*a)]};
const inn=(p,q)=>{let c=false;for(let i=0,j=q.length-1;i<q.length;j=i++)if(q[i][1]>p[1]!==q[j][1]>p[1]&&p[0]<(q[j][0]-q[i][0])*(p[1]-q[i][1])/(q[j][1]-q[i][1])+q[i][0])c=!c;return c};
const bb=l=>[Math.min(...l.map(p=>p[0])),Math.min(...l.map(p=>p[1])),Math.max(...l.map(p=>p[0])),Math.max(...l.map(p=>p[1]))];
const near=(p,l)=>{let b=99;for(let i=0;i<l.length;i++){const a=l[i],c=l[(i+1)%l.length],dx=c[0]-a[0],dy=c[1]-a[1],L=dx*dx+dy*dy||1e-9,t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/L));b=Math.min(b,Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy))}return b};
const out={};for(const set of['lucide','phosphor']){const m=V.decodeModel(V.parse(new Uint8Array(fs.readFileSync(R+'model/'+set+'-model-v3.bin'))),{lazy:true});const o=out[set]={};
 for(const n in m.icons){const v=m.icons[n].variants,d=v.duotone,s=v.outline?.surfaces;if(!s)continue;const F=[];const W=set==='lucide'?2:1.5;
  s.forEach((x,si)=>x.holes.forEach((h,hi)=>F.push({si,h,outer:x.outer})));if(!F.length){o[n]={n:0,mode:d?.mode};continue}
  const big=Math.max(...s.map(x=>Math.abs(A(x.outer)))),tot=F.reduce((a,f)=>a+Math.abs(A(f.h)),0);
  const rows=F.map((f,i)=>{const a=Math.abs(A(f.h)),c=cen(f.h),b=bb(f.h),smp=f.h.filter((_,k)=>k%Math.ceil(f.h.length/40)===0);
   const parent=F.findIndex((g,j)=>j!==i&&inn(f.outer[0],g.h));                       // this face's part sits inside another face
   const kids=s.filter((x,j)=>j!==f.si&&inn(x.outer[0],f.h));const kidHoles=kids.reduce((q,x)=>q+x.holes.length,0);
   const sib=F.filter((g,j)=>j!==i&&g.si===f.si);const wall=g=>smp.filter(p=>near(p,g.h)<W*1.35).length/smp.length;
   const edge=smp.filter(p=>near(p,f.outer)<W*1.35).length/smp.length;                 // share of the face's border that is the silhouette
   const sw=sib.length?Math.max(...sib.map(wall)):0;const ob=bb(f.outer);
   const adj=F.map((g,j)=>j!==i&&g.si===f.si&&wall(g)>.12?j:-1).filter(j=>j>=0);const eq=F.map((g,j)=>{if(j===i)return-1;const q=bb(g.h),qa=Math.abs(A(g.h));return Math.abs(qa-a)<.06*a&&Math.min(Math.abs(q[2]-q[0]-(b[2]-b[0]))+Math.abs(q[3]-q[1]-(b[3]-b[1])),Math.abs(q[2]-q[0]-(b[3]-b[1]))+Math.abs(q[3]-q[1]-(b[2]-b[0])))<.4?j:-1}).filter(j=>j>=0);return{parent,adj,eq,a,share:a/tot,rel:a/Math.max(...F.map(g=>Math.abs(A(g.h)))),nested:parent>=0?1:0,holds:kids.length,holdsRing:kidHoles,sib:sib.length,wall:sw,edge,compact:4*Math.PI*a/per(f.h)**2,width:2*a/per(f.h),main:Math.abs(A(f.outer))/big,cx:c[0]/24,cy:c[1]/24,top:(c[1]-ob[1])/(ob[3]-ob[1]||1),off:Math.hypot(c[0]-12,c[1]-12)/12,n:F.length,ns:s.length,sibrel:sib.length?a/Math.max(...sib.map(g=>Math.abs(A(g.h)))):9,w:b[2]-b[0],hh:b[3]-b[1]}});
  o[n]={n:F.length,mode:d?.mode,wash:d?.holes?.map(Number),rows,sk:0}}}
fs.writeFileSync('f.json',JSON.stringify(out));for(const k in out){const v=Object.values(out[k]);console.log(k,'icons',v.length,'with coloring',v.filter(x=>x.mode).length,'multi-face w/ hole wash',v.filter(x=>x.n>1&&x.mode==='hole-wash'&&x.wash.some(q=>q)).length)}
