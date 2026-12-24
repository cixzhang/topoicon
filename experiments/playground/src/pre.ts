import {parse as decode} from 'topoicon/format/decoder';
import {graph} from './graph';
const r = (v: number) => +v.toFixed(2);
export function pre(lib: string, bytes: Uint8Array, sw: number) {const m: any = decode(bytes),  caps: any = {}, skel: any = {}, ok: any = {};
for (const n in m.icons) for (const v of ['outline', 'filled']) {const x = m.icons[n].variants[v]; if (!x?.surfaces) continue; const loops = x.surfaces.flatMap((s: any) => [s.outer, ...s.holes]).map((i: number) => m.loops[i]);
  const c: any[][] = loops.map(() => []); let g: any; try {g = graph(loops, sw)} catch {} caps[lib + '/' + n + '/' + v] = c; if (!g || g.bad) {ok[lib + '/' + n + '/' + v] = false; continue}
  ok[lib + '/' + n + '/' + v] = true;
  for (const N of g.nodes) if (N.degree === 1) {const {from, to} = N.sect[0]; if (from.l === to.l) c[from.l].push([r(from.all.at(-1).s), r(to.all[0].s)])}
  if (v === 'outline') skel[lib + '/' + n] = skeleton(g)}
return {caps, skel, ok, fill: {}}}

/** centrelines joined up at their nodes */
function skeleton(g: any) {
  const mid = (x: any): number[] => [x.q[0] - x.t[1] * x.h.w / 2, x.q[1] + x.t[0] * x.h.w / 2], nodes: number[][] = [], starts = new Map(), ends = new Map();
  g.nodes.forEach((k: any, i: number) => {
    // a node sits where its lines meet, pulled a little towards the middle of the places where they stop
    let ax = 0, ay = 0, c = 0; const rows: number[][] = [];
    for (const {from, to} of k.sect) {ends.set(from, i); starts.set(to, i); for (const x of [from.all.at(-1), to.all[0]]) {const p = mid(x); ax += p[0]; ay += p[1]; c++; rows.push([-x.t[1], x.t[0], -x.t[1] * p[0] + x.t[0] * p[1]])}}
    ax /= c; ay /= c; let a = 0.05, b = 0, d = 0.05, e = 0.05 * ax, f = 0.05 * ay;
    if (k.degree > 1) for (const [p, q, z] of rows) {a += p * p; b += p * q; d += q * q; e += p * z; f += q * z}
    let x = (e * d - b * f) / (a * d - b * b), y = (a * f - b * e) / (a * d - b * b); if (Math.hypot(x - ax, y - ay) > 1.5) {x = ax; y = ay}
    nodes.push([r(x), r(y), k.degree]);
  });
  const seen = new Set(), edges: any[] = [];
  for (const u of g.runs) {
    if (seen.has(u.mate)) continue; seen.add(u);
    const p = u.all.filter((_: any, i: number) => i % 3 === 0 || i === u.all.length - 1).map((x: any) => mid(x).map(r));
    if (u.ring) {edges.push({p: [...p, p[0]], a: -1, b: -1}); continue}
    const a = starts.get(u), b = ends.get(u); edges.push({p: [nodes[a].slice(0, 2), ...p, nodes[b].slice(0, 2)], a, b});
  }
  for (const l of g.disc) {const p = g.polys[l], xs = p.map((q: any) => q[0]), ys = p.map((q: any) => q[1]); nodes.push([r((Math.min(...xs) + Math.max(...xs)) / 2), r((Math.min(...ys) + Math.max(...ys)) / 2), 0])}
  return {edges, nodes};
}
