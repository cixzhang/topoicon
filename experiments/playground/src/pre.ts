import {parse as decode} from '/home/user/astryx/packages/lab/src/topoicon/format/decoder';
import {graph} from './graph';
declare const MODEL: string;
const m: any = decode(Uint8Array.from(atob(MODEL), c => c.charCodeAt(0)));
const r = (v: number) => +v.toFixed(2);
export function pre(){const caps: any = {}, lines: any = {}, ok: any = {};
for (const n in m.icons) for (const v of ['outline', 'filled']) {const x = m.icons[n].variants[v]; if (!x?.surfaces) continue; const loops = x.surfaces.flatMap((s: any) => [s.outer, ...s.holes]).map((i: number) => m.loops[i]);
  const c: any[][] = loops.map(() => []); let g: any; try {g = graph(loops)} catch {} caps[n + '/' + v] = c; if (!g || g.bad) {ok[n + '/' + v] = false; continue}
  ok[n + '/' + v] = true;
  for (const N of g.nodes) if (N.degree === 1) {const {from, to} = N.sect[0]; if (from.l === to.l) c[from.l].push([r(from.all.at(-1).s), r(to.all[0].s)])}
  if (v === 'outline') {const mid = (x: any) => [x.q[0] - x.t[1] * x.h.w / 2, x.q[1] + x.t[0] * x.h.w / 2].map(r); const seen = new Set(), L: string[] = [];
    for (const u of g.runs) {if (seen.has(u.mate)) continue; seen.add(u); const p = u.all.filter((_: any, i: number) => i % 3 === 0 || i === u.all.length - 1).map(mid); L.push('M' + p.map((q: any) => q.join(' ')).join('L') + (u.ring ? 'Z' : ''))}
    const N = g.nodes.map((k: any) => {let a = 0, b = 0, c = 0; for (const s of k.sect) for (const x of [s.from.all.at(-1), s.to.all[0]]) {const q = mid(x); a += q[0]; b += q[1]; c++} return [r(a / c), r(b / c), k.degree]});
    for (const l of g.disc) {const p = g.polys[l], xs = p.map((q: any) => q[0]), ys = p.map((q: any) => q[1]); N.push([r((Math.min(...xs) + Math.max(...xs)) / 2), r((Math.min(...ys) + Math.max(...ys)) / 2), 0])}
    lines[n] = {d: L.join(''), nodes: N}}}
return {caps, lines, ok, fill: {}}}
