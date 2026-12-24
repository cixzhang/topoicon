// Stroke graph as a combinatorial map: contours are faces, parallel runs are edge sides, vertices are derived.
const m={quant:10};
const sub=(a:any,b:any)=>[a[0]-b[0],a[1]-b[1]],cross=(a:any,b:any)=>a[0]*b[1]-a[1]*b[0],dot=(a:any,b:any)=>a[0]*b[0]+a[1]*b[1];const STEP=.1;
function flat(r:any){let c=r.start.map((v:number)=>v/m.quant);const o=[c];for(const [,p] of r.segments){const q=[c,...p.map((x:any)=>[x[0]/m.quant,x[1]/m.quant])];const K=q.length===2?1:10;for(let i=1;i<=K;i++){let z=q;while(z.length>1)z=z.slice(1).map((y:any,j:number)=>[z[j][0]+(y[0]-z[j][0])*i/K,z[j][1]+(y[1]-z[j][1])*i/K]);o.push(z[0])}c=q.at(-1)}
 const u=o.filter((p,i)=>Math.hypot(...(sub(p,o[(i-1+o.length)%o.length]) as [number,number]))>1e-6);return u}
export function graph(loops:any[],W=2){const polys=loops.map(flat);const segs:any[]=[];const LEN:number[]=[];
 polys.forEach((p,l)=>{let s=0;p.forEach((a,i)=>{const b=p[(i+1)%p.length],d=sub(b,a),L=Math.hypot(d[0],d[1]);segs.push({l,a,d:[d[0]/L,d[1]/L],L,s});s+=L});LEN[l]=s});
 const hit=(p:any,t:any,self:any)=>{const n=[-t[1],t[0]];let best:any=null,bd=W+.45;for(const g of segs){if(g===self)continue;const z=cross(n,g.d);if(Math.abs(z)<1e-9)continue;const w=sub(g.a,p),k=cross(w,g.d)/z,u=cross(w,n)/z;if(k>.05&&k<bd&&u>=-1e-6&&u<=g.L+1e-6){bd=k;best={l:g.l,s:g.s+u,w:k,t:g.d}}}return best&&best.w>W-.45&&dot(best.t,t)<-.86?best:null};
 let dots=0,rings=0;const runs:any[]=[],faces:any[][]=[],disc:number[]=[];
 // sample every contour; a hit is the parallel edge across the ink
 const SM=polys.map((p,l)=>{const S:any[]=[];for(const g of segs)if(g.l===l){const n=Math.max(1,Math.round(g.L/STEP));for(let i=0;i<n;i++){const u=(i+.5)*g.L/n,q=[g.a[0]+g.d[0]*u,g.a[1]+g.d[1]*u];S.push({s:g.s+u,q,t:g.d,h:hit(q,g.d,g)})}}return S});
 const box=(p:any[])=>{const x=p.map(q=>q[0]),y=p.map(q=>q[1]);return Math.max(Math.max(...x)-Math.min(...x),Math.max(...y)-Math.min(...y))};
 const cyc=(a:number,b:number,L:number)=>{const d=Math.abs(a-b)%L;return Math.min(d,L-d)};
 const own=polys.map((p,l)=>{if(orient(p)>0&&(box(p)<W*1.3||!SM[l].some(x=>x.h))){disc.push(l);dots++;return null}return SM[l].filter(x=>x.h)});
 const brk=(a:any,b:any,l:number)=>!a.h||!b.h||a.h.l!==b.h.l||cyc(a.h.s,b.h.s,LEN[b.h.l])>cyc(a.s,b.s,LEN[l])*3+.7||cyc(a.s,b.s,LEN[l])>.45;
 const cutsOf=own.map((M,l)=>M?M.map((x,i)=>i).filter(i=>brk(M[(i-1+M.length)%M.length],M[i],l)):[]);
 // a stroke's two sides split together: carry each break over to the partner side
 const first=cutsOf.map(c=>c.slice());let carried=0;
 const TOL=1.6;
 first.forEach((cs,l)=>{const M=own[l]!;for(const i of cs){const A=M[(i-1+M.length)%M.length].h,B=M[i].h;
   const has=(c:number,at:number,r:number)=>{const O=own[c];if(!O)return true;return cutsOf[c].some(k=>{const u=O[(k-1+O.length)%O.length].s,v=O[k].s,g=cyc(u,v,LEN[c]);return cyc(u,at,LEN[c])<r||cyc(v,at,LEN[c])<r||cyc(u,at,LEN[c])+cyc(v,at,LEN[c])<g+.2})};
   const cut=(c:number,at:number)=>{const O=own[c]!;let k=0,bd=9;O.forEach((o,j)=>{const d=cyc(o.s,at,LEN[c]);if(d<bd){bd=d;k=j}});cutsOf[c].push(k);carried++};
   if(A.l===B.l){const L0=LEN[A.l],d=cyc(A.s,B.s,L0);const mid=Math.abs(A.s-B.s)<=L0/2?(A.s+B.s)/2:((A.s+B.s+L0)/2)%L0;if(!has(A.l,A.s,TOL)&&!has(A.l,B.s,TOL)&&!has(A.l,mid,TOL)){if(d<2.5)cut(A.l,mid);else{cut(A.l,A.s);cut(A.l,B.s)}}}
   else for(const h of [A,B])if(!has(h.l,h.s,TOL))cut(h.l,h.s)}});
 own.forEach((M,l)=>{const f:any[]=[];faces.push(f);if(!M)return;const cs=cutsOf[l].sort((a,b)=>a-b);if(!cs.length){const r={l,all:M,ring:true};runs.push(r);f.push(r);return}
  cs.forEach((c,i)=>{const e=cs[(i+1)%cs.length];const x:any[]=[];for(let k=c;;k=(k+1)%M.length){x.push(M[k]);if((k+1)%M.length===e)break}if(x.length*STEP>=.25){const r={l,all:x,ring:false};runs.push(r);f.push(r)}})});
 const near=(r:any,h:any)=>r.l===h.l&&r.all.some((x:any)=>cyc(x.s,h.s,LEN[h.l])<.12);
 const pair=()=>{for(const r of runs){const c=new Map();for(const x of r.all){const o=runs.find(o=>near(o,x.h));if(o)c.set(o,(c.get(o)||0)+1)}r.mate=[...c].sort((a,b)=>b[1]-a[1])[0]?.[0]}};
 pair();const isBad=(r:any)=>!r.mate||r.mate.mate!==r||r.mate===r;
 // leftovers shorter than one stroke width are part of a corner, not a stroke
 let pruned=0;for(let k=0;k<4;k++){const x=runs.filter(r=>isBad(r)&&!r.ring&&r.all.length*STEP<W).sort((a,b)=>a.all.length-b.all.length)[0];if(!x)break;runs.splice(runs.indexOf(x),1);const f=faces[x.l];f.splice(f.indexOf(x),1);pruned++;pair()}
 const bad=runs.filter(isBad).length;
 const nx=new Map();for(const f of faces)f.forEach((r,i)=>nx.set(r,f[(i+1)%f.length]));
 const live=runs.filter(r=>!r.ring);let V=0;const deg:any={},nodes:any[]=[];const seen=new Set();for(const r of live){if(seen.has(r))continue;let x=r;const sect:any[]=[];while(x&&!seen.has(x)){seen.add(x);const n=nx.get(x);sect.push({from:x,to:n});x=n?.mate}V++;const k=sect.length;deg[k]=(deg[k]||0)+1;nodes.push({degree:k,sect})}
 rings=runs.filter(r=>r.ring).length/2;const w=runs.flatMap(r=>r.all.map((x:any)=>x.h.w)).sort((a,b)=>a-b);
 return{E:live.length/2,V:V+dots,dots,rings,ends:deg[1]||0,bends:deg[2]||0,junctions:Object.entries(deg).filter(([k])=>+k>2).reduce((a,[,v])=>a+(v as number),0),bad,carried,pruned,width:w[w.length>>1],nodes,runs,disc,polys}}
const orient=(p:any[])=>p.reduce((a,x,i)=>a+cross(x,p[(i+1)%p.length]),0);
