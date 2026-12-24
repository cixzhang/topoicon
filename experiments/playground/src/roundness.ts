// Clean-room prototype: roundness as a morph on topoicon OUTLINE loops.
const D=Math.PI/180,sub=(a:any,b:any)=>[a[0]-b[0],a[1]-b[1]],len=(a:any)=>Math.hypot(a[0],a[1]),un=(a:any)=>{const l=len(a)||1;return[a[0]/l,a[1]/l]};
const cross=(a:any,b:any)=>a[0]*b[1]-a[1]*b[0],dot=(a:any,b:any)=>a[0]*b[0]+a[1]*b[1],ang=(a:any,b:any)=>Math.atan2(cross(a,b),dot(a,b)),add=(p:any,d:any,k:number)=>[p[0]+d[0]*k,p[1]+d[1]*k];
const n3=(v:number)=>+v.toFixed(3),P=(p:any)=>n3(p[0])+' '+n3(p[1]);
const t0=Math.abs;
export type Par={corners:number,joint:number,ends:number,tip?:number};
// 1. loop -> alternating sides (lines, gentle curves) and bends (one run in one direction)
const FRAG=.6;
function normalise(s:any[]){for(const x of s)if(!x.side&&!x.capG&&Math.abs(x.turn)<40*D&&len(sub(x.pts.at(-1),x.pts[0]))/Math.abs(x.turn)>5&&len(sub(x.pts.at(-1),x.pts[0]))>1.5)x.side=true;
 for(let go=true;go&&s.length>3;){go=false;for(let i=0;i<s.length;i++){const N=s.length,x=s[i],p=s[(i-1+N)%N],n=s[(i+1)%N];if(!x.line)continue;const l=len(sub(x.pts[1],x.pts[0]));if(x.frag||l>FRAG)continue;
   const t0=ang(p.b,x.a),t1=ang(x.b,n.a);
   // nearly collinear with a longer line: part of that side
   const j=n.line&&Math.abs(t1)<14*D?n:p.line&&Math.abs(t0)<14*D?p:null;
   if(j&&len(sub(j.pts[1],j.pts[0]))>=l){const q=j===n?[x.pts[0],n.pts[1]]:[p.pts[0],x.pts[1]];j.pts=q;j.a=j.b=un(sub(q[1],q[0]));s.splice(i,1);go=true;break}
   // turning the same way at both ends, next to a bend: part of that corner
   if((!p.side||!n.side)&&Math.abs(t0)<45*D&&Math.abs(t1)<45*D){const want=Math.sign(!p.side?p.turn:n.turn);if(want*(t0+t1)>=-6*D&&want*t0>-12*D&&want*t1>-12*D){x.side=false;x.frag=true;x.turn=want*1e-6;go=true;break}}}}}
function whole(s:any[]){const L=(x:any)=>len(sub(x.pts.at(-1),x.pts[0])),strong=(x:any)=>x.side&&!x.frag&&L(x)>=1.2;
 for(let i=0;i<s.length;i++){if(!strong(s[i]))continue;const N=s.length;let j=1;while(j<N&&!strong(s[(i+j)%N]))j++;if(j<2||j>=N&&N<3)continue;const p=s[i],n=s[(i+j)%N];if(p===n)continue;const mid=Array.from({length:j-1},(_,k)=>s[(i+1+k)%N]);
  if(mid.some(x=>x.capG))continue;if(mid.length===1&&!mid[0].side&&Math.abs(ang(p.b,mid[0].a))<6*D&&Math.abs(ang(mid[0].b,n.a))<6*D)continue;
  let tot=0,prev=p.b,fold=0,fp=p.b;for(const x of [...mid,n]){if(x===n||L(x)>=.25){fold=Math.max(fold,Math.abs(ang(fp,x.a)));fp=x.b}tot+=ang(prev,x.a);if(x!==n)tot+=x.turn;prev=x.b}
  const t=Math.abs(tot);if(fold>42*D||t<12*D||t>150*D)continue;const p0=mid[0].pts[0],p1=mid.at(-1).pts.at(-1),z=cross(p.b,n.a),w=sub(p1,p0),u=cross(w,n.a)/z,q=cross(p.b,w)/z;if(!(u>.05&&q>.05)||Math.max(u,q)/Math.min(u,q)>2.2)continue;
  const R=(u+q)/2/Math.tan(t/2);if(R>5.3)continue;const sg=Math.sign(tot),v=add(p0,p.b,u),bis=un([n.a[0]-p.b[0],n.a[1]-p.b[1]]),c=add(v,bis,R/Math.cos(t/2));
  const pts=mid.flatMap(x=>x.pts.length===2?[x.pts[1]]:[qp(x.pts,.5),x.pts.at(-1)]);if(pts.some(y=>Math.abs(len(sub(y,c))-R)>.32+R*.05))continue;
  const one={pts:[p0,p1],a:p.b,b:n.a,turn:tot,line:false,side:false,whole:mid.map(x=>x.pts)};
  if(i+j<=N-1||i+j===N){s.splice(i+1,j-1,one)}else{const wrap=i+j-N;s.splice(i+1,N-i-1,one);s.splice(0,wrap);i-=wrap}}}
const qp=(p:any[],t:number)=>{let z=p;while(z.length>1)z=z.slice(1).map((y:any,j:number)=>[z[j][0]+(y[0]-z[j][0])*t,z[j][1]+(y[1]-z[j][1])*t]);return z[0]};
export function features(rec:any,q:number,caps:any[]=[],W=2){let acc=0;let c=rec.start.map((v:number)=>v/q);const s:any[]=[];
 for(const [,p] of rec.segments){const pts=[c,...p.map((x:any)=>[x[0]/q,x[1]/q])];c=pts.at(-1);if(len(sub(pts[0],c))<1e-6)continue;
  const a=un(sub(pts[1],pts[0])),b=un(sub(c,pts.at(-2)));const turn=pts.length===2?0:ang(a,b),L=len(sub(c,pts[0]));
  let ln=0,o0=pts[0];const K=pts.length===2?1:10;for(let i=1;i<=K;i++){const o1=qp(pts,i/K);ln+=len(sub(o1,o0));o0=o1}acc+=ln;s.push({pts,a,b,turn,s:acc-ln/2,ln,line:pts.length===2,side:pts.length===2||Math.abs(turn)<4*D||L/Math.abs(turn)>8})}
 const st=rec.start.map((v:number)=>v/q);if(len(sub(c,st))>1e-6){const a=un(sub(st,c)),ln=len(sub(st,c));acc+=ln;s.push({s:acc-ln/2,ln,pts:[c,st],a,b:a,turn:0,line:true,side:true})}
 for(const [s0,s1] of caps){const LT=acc,gap=((s1-s0)%LT+LT)%LT,off=(v:number)=>((v-s0+.6)%LT+LT)%LT;
  // the end is the run of curves near the graph's end node that turns half way round across one stroke width
  const N=s.length;let best:any=null;for(let i=0;i<N;i++){if(s[i].capG||off(s[i].s)>gap+1.2)continue;let t=0,pv:any=null;for(let j=0;j<Math.min(N-1,9);j++){const x=s[(i+j)%N];if(x.capG||off(x.s)>gap+1.2)break;t+=x.turn+(pv?ang(pv.b,x.a):0);pv=x;if(x.line&&x.ln>.35)break;const ch=len(sub(x.pts.at(-1),s[i].pts[0]));if(s[i].line||x.line)continue;
    const cost=Math.abs(ch-W)*2+Math.abs(t/D-180)/40;if(Math.abs(ch-W)<.35&&Math.abs(t/D-180)<35&&(!best||cost<best.cost))best={i,n:j+1,cost,ch}}}
  if(!best)continue;const rot=[...s.slice(best.i),...s.slice(0,best.i)],mid=rot.slice(0,best.n);
  s.length=0;s.push({pts:[mid[0].pts[0],mid.at(-1).pts.at(-1)],a:mid[0].a,b:mid.at(-1).b,turn:Math.PI,line:false,side:false,capG:best.ch,s:mid[0].s,ln:0,whole:mid.map((x:any)=>x.pts)},...rot.slice(best.n))}
 normalise(s);whole(s);const k=s.findIndex(x=>x.side||x.capG);if(k<0)return{round:true,s};const o=[...s.slice(k),...s.slice(0,k)];const out:any[]=[];
 for(const x of o){const l=out.at(-1);if(!x.side&&l&&!l.side&&!x.capG&&!l.capG&&Math.sign(l.turn)===Math.sign(x.turn)&&Math.abs(ang(l.b,x.a))<(x.frag||l.segs.at(-1).frag?45:18)*D){l.segs.push(x);l.turn+=x.turn+ang(l.b,x.a);l.b=x.b;l.p1=x.pts.at(-1)}
  else out.push({capG:x.capG,side:x.side,line:x.line,segs:[x],a:x.a,b:x.b,turn:x.turn,p0:x.pts[0],p1:x.pts.at(-1)})}
 return{f:out}}
const isJ=(a:any,b:any,_:number)=>ang(a.b,b.a)<-12*D||(!a.side&&a.turn<-12*D)||(!b.side&&b.turn<-12*D);
export const G={ok:0,fallback:0};
export function analyse(loops:any[],q:number,caps:any[][]=loops.map(()=>[]),sw=2){
 const L=loops.map((r,i)=>features(r,q,caps[i],sw));const C:any[]=[],cuts:any[]=[];
 L.forEach((l:any,li)=>{if(l.round)return;const f=l.f,N=f.length;f.forEach((x:any,i:number)=>{const p=f[(i-1+N)%N],n=f[(i+1)%N];
   if(x.capG){x.cap=x.capG;return}if(!x.side){const ch=len(sub(x.p1,x.p0));if(x.turn>150*D&&x.turn<210*D&&Math.abs(ch-sw)<.35){x.cap=ch;return}if(!p.side||!n.side)return;const t=Math.abs(x.turn);x.jp=ang(p.b,x.a);x.jn=ang(x.b,n.a);if(Math.abs(x.jp)>25*D||Math.abs(x.jn)>25*D){cuts.push({x,p,n,li});return}
    if(t>168*D&&t<192*D&&x.turn>0){x.cap=len(sub(x.p1,x.p0));return}
    if(t<8*D||t>150*D)return;const a=p.line?p.b:x.a,b=n.line?n.a:x.b,w=sub(x.p1,x.p0),z=cross(a,b);const u=cross(w,b)/z,v=cross(a,w)/z;if(!(u>0&&v>0))return;
    const R=(x.segs[0].whole?(u+v)/2:Math.min(u,v))/Math.tan(t/2);if(R>5.3)return;const sl=(y:any)=>y.segs.reduce((z:number,k:any)=>z+len(sub(k.pts.at(-1),k.pts[0])),0);if(x.turn>0&&R>2&&sl(p)<R*.6&&sl(n)<R*.6&&p.p0&&isJ(f[(i-2+N)%N],p,1)&&isJ(n,f[(i+2)%N],1))return;x.c={v:add(x.p0,a,u),a,b,u,q:v,R,turn:x.turn};C.push(x.c)}
   else if(n.side){const t=ang(x.b,n.a);if(Math.abs(t)>12*D&&Math.abs(t)<165*D){x.j={v:x.p1,a:x.b,b:n.a,R:0,turn:t};C.push(x.j)}}})});
 for(const {x,p,n} of cuts){const atEnd=Math.abs(x.jn)>25*D;if(atEnd&&Math.abs(x.jp)>25*D)continue;const s=atEnd?p:n,o=atEnd?n:p;if(!s.line||!o.line||x.turn<0)continue;const X=atEnd?x.p1:x.p0;
  // the continuation: a line on the same outline, further along the direction of travel
  const Rc=len(sub(x.p1,x.p0))/2/Math.sin(t0(x.turn)/2),B=atEnd?s.b:s.a,cc=add(atEnd?x.p0:x.p1,[-B[1],B[0]],Rc);let best:any=null,bd=3.4;for(const l of L as any[])for(const y of l.f??[]){if(!y.line||y===o)continue;const near=atEnd?y.p0:y.p1,dir=atEnd?y.a:[-y.a[0],-y.a[1]],d=sub(near,X);if(dot(d,dir)<.2)continue;if(Math.abs(cross(y.a,d))>.35)continue;if(Math.abs(cross(y.a,sub(cc,y.p0))-Rc)>.35)continue;if(len(d)<bd){bd=len(d);best=y}}
  if(!best)continue;const a=atEnd?s.b:best.a,b=atEnd?best.a:s.a,z=cross(a,b);if(z<.1)continue;
  const m=(q:any,u:any,q2:any,u2:any)=>{const k=cross(sub(q2,q),u2)/cross(u,u2);return add(q,u,k)};const S=atEnd?x.p0:x.p1,v=m(S,s.a,best.p0,best.a),cut=m(best.p0,best.a,atEnd?o.p0:o.p1,o.a);
  x.link={v,cut,atEnd,R:len(sub(v,S))/Math.tan(Math.abs(ang(a,b))/2),t:Math.abs(ang(a,b)),a,b};links.n++}
 // 2. parallel detection: the partner runs the other way, one stroke width inside the ink (right of travel)
 const W:number[]=[];for(const c of C)if(c.turn>0){let best=3.2;for(const e of C)if(e.turn<0&&dot(c.a,e.b)<-.97&&dot(c.b,e.a)<-.97){const d=sub(e.v,c.v),d1=cross(c.a,d),d2=cross(c.b,d);if(d1>.7&&d2>.7&&Math.abs(d1-d2)<.35&&(d1+d2)/2<best){best=(d1+d2)/2;c.mate=e;c.w=best}}
   if(c.mate){c.mate.mate=c;c.mate.w=c.w;W.push(c.w)}}
 L.forEach((l:any)=>l.f?.forEach((x:any)=>x.cap&&x.cap<3.2&&W.push(x.cap)));W.sort((a,b)=>a-b);
 return{L,C,w:W.length?W[W.length>>1]:sw}}
export const links={n:0};
export const stat={corners:0,paired:0,joints:0,jointsPaired:0,round:0,caps:0};
const memo=new Map<any,any>();
export function morph(loops:any[],q:number,par:Par,tally=false,key:any=null,caps?:any[][],sw=2){let A=key&&memo.get(key);if(!A){A=analyse(loops,q,caps,sw);if(key)memo.set(key,A)}const {L,C,w:W}=A;for(const c of C)c.max=undefined;
 if(tally){for(const c of C)if(c.R){stat.corners++;if(c.mate)stat.paired++}else{stat.joints++;if(c.mate)stat.jointsPaired++}for(const l of L as any[]){if(l.round)stat.round++;l.f?.forEach((x:any)=>x.cap&&Math.abs(x.cap-W)<.3&&stat.caps++)}}
 // 3. one centreline radius per stroke corner gives both edges
 for(const c of C){const h=(c.w??W)/2,out=c.turn>0?c:c.mate;const known=c.R>0||c.mate;if(!known){c.Rn=0;continue}
  const rc=out&&out.R>0?Math.max(0,out.R-h):c.turn<0&&c.R>0?c.R+h:0;
  // a corner with no radius and a partner is a plain miter joint
  if(!c.R&&!(c.mate?.R)){const j=par.joint;c.Rn=j?(c.turn>0?j+h:Math.max(0,j-h)):0;continue}
  const r=rc>0.05?rc*par.corners:par.joint;c.Rn=c.turn>0?r+h*Math.min(1,par.corners):Math.max(0,r-h);if(par.tip!==undefined&&c.R>c.Rn&&c.turn>0){const e=1/Math.cos(Math.abs(c.turn)/2)-1,o=un([c.a[0]-c.b[0],c.a[1]-c.b[1]]),A=add(c.v,o,-c.R*e);let room=Math.abs(c.turn)<=100*D?99:par.tip;for(const i of [0,1])if(Math.abs(o[i])>1e-6)room=Math.min(room,Math.max(0,((o[i]>0?24:0)-A[i])/o[i]));c.Rn=Math.max(c.Rn,c.R-room/e)}if(par.corners===1&&!par.joint)c.Rn=c.R}
 const cor=(x:any)=>x.c??x.j;
 for(const l of L as any[]){if(l.round)continue;const f=l.f,N=f.length;
  // room: two corners share a straight side
  f.forEach((x:any,i:number)=>{if(!x.side)return;const p=f[(i-1+N)%N],a=p.side?p.j:p.c,n=f[(i+1)%N],b=x.j??(n.side?null:n.c);const A=a?a.v:x.p0,B=b?b.v:x.p1;const avail=x.line?len(sub(B,A)):null;
   for(const [c,o,cur] of [[a,b,a&&(a.q??0)],[b,a,b&&(b.u??0)]] as any){if(!c)continue;const max=avail===null?cur:o&&(o.R||o.Rn||o.mate?.R)?avail/2:avail;c.max=Math.min(c.max??99,Math.max(max,Math.min(cur,99)))}});
 }
 if(par.corners>1){
  // Softening: corners that share a centre are one group and every radius in it moves by the same amount, so they stay concentric.
  // A sharp inner edge keeps its virtual radius (outer radius - stroke width) and only rounds once that passes zero.
  for(const g of (A.groups??=concentric(C,W))){let lo=Infinity,hi=-Infinity,lim=Infinity;for(const [c,R] of g){lo=Math.min(lo,R);hi=Math.max(hi,R);lim=Math.min(lim,(c.max??0)/Math.tan(Math.abs(c.turn)/2)-R)}
   const rc=g.length>1?(lo+hi)/2:g[0][0].turn>0?Math.max(0,lo-W/2):lo+W/2,d=Math.max(0,Math.min(lim,rc*(par.corners-1)));for(const [c,R] of g)c.Rn=d<1e-6?c.R:Math.max(0,R+d)}}
 else for(const c of C)if(c.max!==undefined&&c.Rn*Math.tan(Math.abs(c.turn)/2)>c.max+1e-6)c.Rn=c.max/Math.tan(Math.abs(c.turn)/2);
 let out='';for(const l of L as any[]){if(l.round){const xs=l.s.map((x:any)=>x.pts[0]);const x0=Math.min(...xs.map((p:any)=>p[0])),x1=Math.max(...xs.map((p:any)=>p[0])),y0=Math.min(...xs.map((p:any)=>p[1])),y1=Math.max(...xs.map((p:any)=>p[1]));
   const cw=l.s[0].turn>0;if(cw&&x1-x0<W*1.3&&Math.abs(x1-x0-(y1-y0))<.2&&par.ends<.01){out+=`M${P([x0,y0])}H${n3(x1)}V${n3(y1)}H${n3(x0)}Z`;continue}
   out+='M'+P(l.s[0].pts[0])+l.s.map((x:any)=>seg(x.pts)).join('')+'Z';continue}
  const f=l.f,N=f.length;
  const corner=(x:any)=>x.c??x.j;const tl=(c:any)=>c.Rn*Math.tan(Math.abs(c.turn)/2);
  let cur:any=null,d='';const to=(p:any)=>{if(!cur){d+='M'+P(p)}else if(len(sub(cur,p))>1e-3)d+='L'+P(p);cur=p};
  const arc=(c:any)=>{const t=tl(c),s=add(c.v,c.a,-t),e=add(c.v,c.b,t);to(s);if(c.Rn>1e-3){d+=`A${n3(c.Rn)} ${n3(c.Rn)} 0 0 ${c.turn>0?1:0} ${P(e)}`;cur=e}};
  f.forEach((x:any)=>{if(x.side){if(!x.line){to(x.p0);d+=seg(x.segs[0].pts);cur=x.p1}else if(!cur&&!x.j&&!f[N-1].c&&!f[N-1].j&&!(f[N-1].link&&par.corners<.75))to(x.p0);if(x.j)arc(x.j)}
   else if(x.c){if(Math.abs(x.c.Rn-x.c.R)<1e-6&&x.segs.length){to(x.p0);d+=x.segs.map((s:any)=>s.whole?s.whole.map(seg).join(''):seg(s.pts)).join('');cur=x.p1}else arc(x.c)}
   else if(x.link&&par.corners<.75){const k=x.link,t=k.R*Math.tan(k.t/2)*par.corners,s=add(k.v,k.a,-t),e=add(k.v,k.b,t),rr=n3(k.R*par.corners);const A=t>1e-3?`A${rr} ${rr} 0 0 1 ${P(e)}`:'';if(k.atEnd){to(s);d+=A;if(A)cur=e;to(k.cut)}else{to(k.cut);to(s);d+=A;if(A)cur=e}}
   else if(x.cap&&Math.abs(x.cap-W)<.3&&par.ends<1){const h=x.cap/2,r=h*par.ends,n=un(sub(x.p1,x.p0)),t=[n[1],-n[0]];to(x.p0);const v1=add(x.p0,t,h),v2=add(x.p1,t,h);to(add(v1,t,-r));if(r>1e-3)d+=`A${n3(r)} ${n3(r)} 0 0 1 ${P(add(v1,n,r))}`;cur=add(v1,n,r);to(add(v2,n,-r));if(r>1e-3)d+=`A${n3(r)} ${n3(r)} 0 0 1 ${P(add(v2,t,-r))}`;cur=add(v2,t,-r);to(x.p1)}
   else{to(x.p0);d+=x.segs.map((s:any)=>s.whole?s.whole.map(seg).join(''):seg(s.pts)).join('');cur=x.p1}});
  out+=d+'Z'}
 for(const c of C)c.last=c.Rn;return out}
const seg=(p:any[])=>p.length===2?'L'+P(p[1]):(p.length===3?'Q':'C')+p.slice(1).map(P).join(' ');

const centre=(c:any,R:number)=>add(c.v,un(sub(c.b,c.a)),R/Math.cos(Math.abs(c.turn)/2));
/** groups of [corner, radius] whose arcs share a centre: the two edges of a stroke, and nested outlines */
export function concentric(C:any[],W:number){const M:any[]=[];for(const c of C){const o=c.turn>0?c:c.mate;let R=c.R;if(!R&&c.turn<0&&o?.R>0)R=o.R-(c.w??W);if(R||c.R)M.push([c,R])}
 const G:any[][]=[];for(const m of M){const q=centre(m[0],m[1]),b=un(sub(m[0].b,m[0].a));const hit=G.filter(g=>g.some(n=>n[0].mate===m[0]||(len(sub(centre(n[0],n[1]),q))<.3&&dot(un(sub(n[0].b,n[0].a)),b)>.97&&Math.abs(Math.abs(n[0].turn)-Math.abs(m[0].turn))<8*D)));const one=[...hit.flat(),m];for(const h of hit)G.splice(G.indexOf(h),1);G.push(one)}
 return G}
export const memoOf=(k:any)=>memo.get(k);
