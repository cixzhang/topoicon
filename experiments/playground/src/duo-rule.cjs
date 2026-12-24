// Which enclosed areas (faces) take the second colour, from the structure of the outline alone.
const A=l=>{let a=0;for(let i=0;i<l.length;i++){const p=l[i],q=l[(i+1)%l.length];a+=p[0]*q[1]-q[0]*p[1]}return Math.abs(a/2)};
const inn=(p,q)=>{let c=false;for(let i=0,j=q.length-1;i<q.length;j=i++)if(q[i][1]>p[1]!==q[j][1]>p[1]&&p[0]<(q[j][0]-q[i][0])*(p[1]-q[i][1])/(q[j][1]-q[i][1])+q[i][0])c=!c;return c};
const bb=l=>[Math.min(...l.map(p=>p[0])),Math.min(...l.map(p=>p[1])),Math.max(...l.map(p=>p[0])),Math.max(...l.map(p=>p[1]))];
const near=(p,l)=>{let b=99;for(let i=0;i<l.length;i++){const a=l[i],c=l[(i+1)%l.length],dx=c[0]-a[0],dy=c[1]-a[1],L=dx*dx+dy*dy||1e-9,t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/L));b=Math.min(b,Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy))}return b};
const dense=l=>l.flatMap((a,i)=>{const b=l[(i+1)%l.length],n=Math.max(1,Math.ceil(Math.hypot(b[0]-a[0],b[1]-a[1])/.4));return Array.from({length:n},(_,k)=>[a[0]+(b[0]-a[0])*k/n,a[1]+(b[1]-a[1])*k/n])});
module.exports=(surf,W=2)=>{const F=surf.flatMap((x,si)=>x.holes.map(h=>({si,h,o:x.outer,a:A(h),b:bb(h),d:dense(h)})));const n=F.length;if(!n)return null;
 const nested=F.map((f,i)=>F.some((g,j)=>j!==i&&g.si!==f.si&&inn(f.o[0],g.h)));
 const wall=(i,j)=>F[i].si===F[j].si&&F[i].d.filter(p=>near(p,F[j].h)<W*1.35).length/F[i].d.length>.12;
 const adj=F.map((_,i)=>F.map((_,j)=>j).filter(j=>j!==i&&(wall(i,j)||wall(j,i))));
 const dim=b=>[b[2]-b[0],b[3]-b[1]].sort((x,y)=>x-y);const same=(i,j)=>Math.abs(F[i].a-F[j].a)<.06*Math.max(F[i].a,F[j].a)&&dim(F[i].b).every((x,k)=>Math.abs(x-dim(F[j].b)[k])<.4);
 const out={body:Array(n).fill(false),detail:Array(n).fill(false),alternate:Array(n).fill(false)};const seen=new Set();
 for(let i=0;i<n;i++){if(seen.has(i))continue;const obj=[];const st=[i];while(st.length){const k=st.pop();if(seen.has(k))continue;seen.add(k);obj.push(k);st.push(...adj[k])}
  if(nested[obj[0]])continue;                                  // a mark drawn on another part stays plain
  const G=[];for(const k of obj){const g=G.find(g=>same(g[0],k));g?g.push(k):G.push([k])}const ar=g=>g.reduce((s,k)=>s+F[k].a,0);G.sort((x,y)=>ar(y)-ar(x));   // matching areas are decided together
  for(const k of G[0])out.body[k]=true;for(const k of G.at(-1))out.detail[k]=true;
  const on=[];for(const g of G)if(!g.some(k=>adj[k].some(j=>on.includes(j))))on.push(...g);for(const k of on)out.alternate[k]=true}
 return out};
