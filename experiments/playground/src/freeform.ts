// Freeform morphs. Every point of the outline belongs to the nearest point of the centreline. Formulas say how wide the stroke is
// there and how far that place moves, so one mechanism gives stencil gaps, tapers, contrast, dashes, draw-on, slant and more.
import {compile} from './formula';
type P = [number, number];
/** edge: points, start node, end node (-1 for a ring); node: x, y, degree (0 = dot) */
export interface Skeleton {edges: {p: P[]; a: number; b: number}[]; nodes: [number, number, number][]}
export interface Freeform {width: string; inner: string; x: string; y: string; amount: number}
export const VARIABLES = {
  amount: 'the slider, 0 to 1', half: 'half the stroke width', t: 'place along the line, 0 to 1', s: 'distance along the line', len: 'length of the line',
  end: 'distance to the nearest line end', join: 'distance to the nearest junction', branch: 'the same, only for lines that meet a longer one from the side',
  angle: 'direction, 0 flat to 90 upright', order: 'pen order, 0 first to 1 last', x: 'position across, 0 to 24', y: 'position down, 0 to 24',
} as const;
const NAMES = Object.keys(VARIABLES), FAR = 99;
const cache = new Map<string, ReturnType<typeof compile> | string>();
const compiled = (s: string) => {let f = cache.get(s); if (f === undefined) {try {f = compile(s, NAMES)} catch (e) {f = (e as Error).message} if (cache.size > 500) cache.clear(); cache.set(s, f)} return f};
/** What is wrong with a formula, or null. */
export const formulaError = (s: string): string | null => {const f = compiled(s); return typeof f === 'string' ? f : null};

interface Seg {a: P; b: P; s: number; l: number; e: number}
interface Ready {segs: Seg[]; edges: {len: number; a: number; b: number; under: [boolean, boolean]; first: number; ta: P; tb: P}[]; toEnd: number[]; toJoin: number[]; from: number[]; base: number[]; total: number; nodes: Skeleton['nodes']}
const dist = (a: ArrayLike<number>, b: ArrayLike<number>) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const ready = new WeakMap<Skeleton, Ready>();
function prepare(k: Skeleton): Ready {
  const had = ready.get(k); if (had) return had;
  const segs: Seg[] = [], N = k.nodes.length;
  const edges = k.edges.map((e, i) => {
    let s = 0; const first = segs.length;
    e.p.forEach((p, j) => {if (!j) return; const l = dist(e.p[j - 1], p); if (l > 1e-6) {segs.push({a: e.p[j - 1], b: p, s, l, e: i}); s += l}});
    const dir = (p: P, q: P): P => {const l = dist(p, q) || 1; return [(q[0] - p[0]) / l, (q[1] - p[1]) / l]}, far = (list: P[]) => list.find(q => dist(q, list[0]) > 1.2) ?? list.at(-1)!;
    const back = [...e.p].reverse();
    return {len: s, a: e.a, b: e.b, under: [false, false] as [boolean, boolean], first, ta: dir(e.p[0], far(e.p)), tb: dir(back[0], far(back))};
  });
  const spread = (seed: number[]) => {const d = seed.slice(); for (let go = true; go;) {go = false; for (const e of edges) if (e.a >= 0 && e.b >= 0) {if (d[e.a] + e.len < d[e.b] - 1e-9) {d[e.b] = d[e.a] + e.len; go = true} if (d[e.b] + e.len < d[e.a] - 1e-9) {d[e.a] = d[e.b] + e.len; go = true}}} return d};
  // at a junction the straightest pair of lines runs through; the others branch off
  k.nodes.forEach(([, , degree], n) => {
    if (degree < 3) return;
    const at = edges.flatMap((e, i) => [...(e.a === n ? [{i, side: 0, d: e.ta, l: e.len}] : []), ...(e.b === n ? [{i, side: 1, d: e.tb, l: e.len}] : [])]);
    let best: [number, number] = [0, 1], score = Infinity;
    at.forEach((p, i) => at.forEach((q, j) => {if (j <= i) return; const c = Math.round((p.d[0] * q.d[0] + p.d[1] * q.d[1]) * 10) / 10 - Math.min(p.l + q.l, 40) / 1000; if (c < score) {score = c; best = [i, j]}}));
    at.forEach((p, i) => {if (!best.includes(i)) edges[p.i].under[p.side as 0 | 1] = true});
  });
  // pen order: one connected part after the other, longest first, growing from a line end where there is one
  const part = k.nodes.map((_, i) => i), root = (i: number): number => (part[i] === i ? i : root(part[i]));
  edges.forEach(e => {if (e.a >= 0 && e.b >= 0) part[root(e.a)] = root(e.b)});
  const from = new Array(N).fill(Infinity), base = new Array(edges.length).fill(0), nodeBase = new Array(N).fill(0);
  const groups = new Map<string, {edges: number[]; nodes: number[]}>(), group = (key: string) => {let g = groups.get(key); if (!g) groups.set(key, (g = {edges: [], nodes: []})); return g};
  edges.forEach((e, i) => group(e.a >= 0 ? 'n' + root(e.a) : 'r' + i).edges.push(i)); k.nodes.forEach((_, i) => group('n' + root(i)).nodes.push(i));
  let total = 0;
  [...groups.values()].sort((p, q) => q.edges.reduce((s, i) => s + edges[i].len, 0) - p.edges.reduce((s, i) => s + edges[i].len, 0)).forEach(g => {
    const start = [...g.nodes].sort((p, q) => +(k.nodes[p][2] !== 1) - +(k.nodes[q][2] !== 1) || k.nodes[p][0] + k.nodes[p][1] - k.nodes[q][0] - k.nodes[q][1])[0];
    let span = 1;
    if (start !== undefined) {const d = spread(k.nodes.map((_, i) => (i === start ? 0 : Infinity))); g.nodes.forEach(i => {from[i] = d[i]}); g.edges.forEach(i => {const e = edges[i]; span = Math.max(span, (d[e.a] + d[e.b] + e.len) / 2)})}
    else span = edges[g.edges[0]].len;
    g.edges.forEach(i => {base[i] = total}); g.nodes.forEach(i => {nodeBase[i] = total}); total += span;
  });
  const out: Ready = {segs, edges, toEnd: spread(k.nodes.map(n => (n[2] === 1 ? 0 : FAR))), toJoin: spread(k.nodes.map(n => (n[2] > 2 ? 0 : FAR))), from: from.map((d, i) => (k.nodes[i][2] ? d : nodeBase[i])), base, total: total || 1, nodes: k.nodes};
  ready.set(k, out); return out;
}

interface Place {c: P; v: Record<string, number>; e: number; node: number}
const on = (k: Ready, e: Ready['edges'][number], s: number): P => {let i = e.first; while (k.segs[i + 1]?.e === k.segs[i].e && k.segs[i].s + k.segs[i].l < s) i++; const g = k.segs[i], u = Math.max(0, Math.min(1, (s - g.s) / g.l)); return [g.a[0] + (g.b[0] - g.a[0]) * u, g.a[1] + (g.b[1] - g.a[1]) * u]};
/** The centreline point nearest to p, with everything a formula can ask about it. */
function describe(k: Ready, p: ArrayLike<number>): Place {
  let best = Infinity, at: Seg | null = null, u = 0, dot = -1;
  for (const g of k.segs) {
    const dx = g.b[0] - g.a[0], dy = g.b[1] - g.a[1], w = Math.max(0, Math.min(1, ((p[0] - g.a[0]) * dx + (p[1] - g.a[1]) * dy) / (g.l * g.l)));
    const d = (p[0] - g.a[0] - dx * w) ** 2 + (p[1] - g.a[1] - dy * w) ** 2;
    if (d < best) {best = d; at = g; u = w}
  }
  k.nodes.forEach((n, i) => {if (!n[2]) {const d = (p[0] - n[0]) ** 2 + (p[1] - n[1]) ** 2; if (d < best) {best = d; dot = i}}});
  if (dot >= 0 || !at) {const n = k.nodes[Math.max(0, dot)] ?? [12, 12, 0]; return {e: -1, node: -1, c: [n[0], n[1]], v: {t: 0, s: 0, len: 0, end: FAR, join: FAR, branch: FAR, angle: 0, order: (k.from[dot] ?? 0) / k.total, x: n[0], y: n[1]}}}
  const e = k.edges[at.e], s = at.s + at.l * u, rest = e.len - s, ring = e.a < 0, c: P = [at.a[0] + (at.b[0] - at.a[0]) * u, at.a[1] + (at.b[1] - at.a[1]) * u];
  // the direction turns gradually around a bend, so a width that depends on it has no step
  const f0 = on(k, e, Math.max(0, s - 0.9)), f1 = on(k, e, Math.min(e.len, s + 0.9)), L = dist(f0, f1) || 1, ax = (f1[0] - f0[0]) / L, ay = (f1[1] - f0[1]) / L;
  let cx = ax * ax - ay * ay, cy = 2 * ax * ay;
  for (const [n, d] of ring ? [] : [[e.a, s], [e.b, rest]] as const) if (d < 1 && k.nodes[n][2] === 2) for (const o of k.edges) for (const [m, q] of [[o.a, o.ta], [o.b, o.tb]] as const) if (m === n) {const w = (1 - d) / 2; cx += (q[0] * q[0] - q[1] * q[1]) * w; cy += 2 * q[0] * q[1] * w}
  return {c, e: at.e, node: ring ? -1 : s < rest ? e.a : e.b, v: {
    t: e.len ? s / e.len : 0, s, len: e.len, x: c[0], y: c[1], angle: Math.abs(Math.atan2(cy, cx) * 90 / Math.PI),
    end: ring ? FAR : Math.min(s + k.toEnd[e.a], rest + k.toEnd[e.b]), join: ring ? FAR : Math.min(s + k.toJoin[e.a], rest + k.toJoin[e.b]),
    branch: Math.min(e.under[0] ? s : FAR, e.under[1] ? rest : FAR), order: (k.base[at.e] + (ring ? s : Math.min(s + k.from[e.a], rest + k.from[e.b]))) / k.total,
  }};
}

const places = new WeakMap<Skeleton, Map<string, Place[]>>();
const r2 = (v: number) => Math.round(v * 100) / 100;
/** Applies the formulas to closed polygons (one path). `place` puts the stored centreline where the drawing is now. */
export function freeform(polygons: ArrayLike<number>[][], k: Skeleton, f: Freeform, half: number, step: number, place: {k: number; x: number; y: number}): {ink: string[]; inner: string[]} {
  const [W, I, X, Y] = [f.width, f.inner, f.x, f.y].map(compiled), num = (g: typeof W, v: Record<string, number>, or: number) => {if (typeof g === 'string') return or; const n = g(v); return Number.isFinite(n) ? n : or};
  const R = prepare(k), key = `${half}|${step}|${place.k}|${place.x}|${place.y}`, ink: string[] = [], inner: string[] = [], hasInner = typeof I !== 'string' && f.inner.trim() !== '0';
  for (const poly of polygons) {
    // finding the nearest centreline is the slow part, and a new formula or amount does not change it
    const id = key + poly.length + '|' + poly[0].join() + '|' + poly[poly.length >> 1].join() + '|' + poly[poly.length >> 2].join(); let seen = places.get(k); if (!seen) places.set(k, (seen = new Map()));
    let list = seen.get(id); const fresh = !list; if (!list) {if (seen.size > 24) seen.clear(); seen.set(id, (list = []))}
    let m = 0, last: Place | null = null, lastW = 1;
    const a: string[] = [], b: string[] = [];
    poly.forEach((p, i) => {
      const q = poly[(i + 1) % poly.length], n = Math.max(1, Math.ceil(dist(p, q) / step));
      for (let j = 0; j < n; j++) {
        const px = p[0] + (q[0] - p[0]) * j / n, py = p[1] + (q[1] - p[1]) * j / n;
        if (fresh) list!.push(describe(R, [(px - place.x) / place.k, (py - place.y) / place.k]));
        const spot = list![m++], {c, v} = spot;
        v.amount = f.amount; v.half = half;
        const cx = c[0] * place.k + place.x, cy = c[1] * place.k + place.y, w = Math.max(0, Math.min(6, num(W, v, 1))), mx = num(X, v, 0), my = num(Y, v, 0);
        const put = (o: string[], z: number) => {const g = r2(cx + (px - cx) * z + mx) + ' ' + r2(cy + (py - cy) * z + my); if (o.at(-1) !== g) o.push(g)};
        // two hidden lines meet in their node, so nothing is left between them
        if (last && w < 0.01 && lastW < 0.01 && last.e !== spot.e && spot.node >= 0 && last.node === spot.node) {const n = k.nodes[spot.node]; a.push(r2(n[0] * place.k + place.x + mx) + ' ' + r2(n[1] * place.k + place.y + my))}
        last = spot; lastW = w;
        put(a, w); if (hasInner) put(b, w * Math.max(0, Math.min(0.95, num(I, v, 0))));
      }
    });
    ink.push('M' + a.join('L') + 'Z'); if (hasInner) inner.push('M' + b.join('L') + 'Z');
  }
  return {ink, inner};
}
