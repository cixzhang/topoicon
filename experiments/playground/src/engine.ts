// Demo engine: the lab TopoIcon modules (decoder, weight, size, colour roles, pixel) plus the roundness prototype.
import {parse as decode} from 'topoicon/format/decoder';
import {weight, sizeBoost, deltaForWeight, parse, pointAt} from 'topoicon/generate/modulate';
import {pixelate, coverage, cellsToPath} from 'topoicon/generate/pixel';
import {assign} from 'topoicon/generate/colorRoles';
import {morph as round} from './roundness';
import {freeform, type Freeform, type Skeleton} from './freeform';
export {VARIABLES, formulaError, type Freeform} from './freeform';
export {FUNCTIONS} from './formula';
export {MORPHS} from './presets';
import {fill} from 'topoicon/generate/fillMorph';
declare const MODELS: Record<string, string>;
declare const GRAPH: any;
/** Stroke width each library is drawn with, on the 24 unit grid. */
export const STROKE: Record<string, number> = {lucide: 2, heroicons: 1.5, phosphor: 1.5};
export const libraries = Object.keys(MODELS);
const models: Record<string, any> = {};
const model = (lib: string) => (models[lib] ??= decode(Uint8Array.from(atob(MODELS[lib]), c => c.charCodeAt(0))));
/** An icon id is `library/name`. */
const find = (id: string) => {const [lib, name] = id.split('/'); return {m: model(lib), icon: model(lib).icons[name], sw: STROKE[lib]}};
export const names = (lib: string): string[] => Object.keys(model(lib).icons).sort().map(n => lib + '/' + n);
export interface Settings {style: 'outline' | 'filled' | 'duotone'; pixel: boolean; grid: number; size: number; optical: boolean; fillFrom: 'auto' | 'morph' | 'drawn'; weight: number; sharp: number; ends: number; fit: boolean; mask?: number; join?: number[] | null; free?: Freeform | null; detail?: number; duo: 'body' | 'detail' | 'set'}
export const drawn: Settings = {style: 'outline', pixel: false, grid: 16, size: 24, optical: false, fillFrom: 'auto', weight: 500, sharp: 0, ends: 0, fit: true, duo: 'body'};
const r3 = (v: number) => +v.toFixed(3);
const segPoly = (d: string, K = 10) => {const o: any[] = []; for (const s of parse(d) as any[]) {if (s.kind === 'M') o.push([s.end]); else if (s.kind !== 'Z') {const n = s.kind === 'L' ? 1 : K; for (let i = 1; i <= n; i++) o.at(-1).push(n === 1 ? s.end : pointAt(s, i / n))}} return o};
const box = (ps: any[]) => {let a = 99, b = 99, c = -99, d = -99; for (const p of ps) for (const [x, y] of p) {a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y)} return [a, b, c, d]};
const place = (d: string, k: number, dx: number, dy: number) => {const p = (q: any) => r3(q[0] * k + dx) + ' ' + r3(q[1] * k + dy); return (parse(d) as any[]).map(s => s.kind === 'Z' ? 'Z' : s.kind === 'A' ? `A${r3(s.arc.rx * k)} ${r3(s.arc.ry * k)} ${s.arc.rot} ${s.arc.large} ${s.arc.sweep} ${p(s.end)}` : s.kind === 'C' ? `C${p(s.c1)} ${p(s.c2)} ${p(s.end)}` : s.kind === 'Q' ? `Q${p(s.c1)} ${p(s.end)}` : s.kind + p(s.end)).join('')};
const contours = (d: string) => d.match(/M[^M]*/g) ?? [];
export function has(name: string, style: string) {return !!find(name).icon.variants[style]}
/** ink and accent path data in the 24 unit frame */
export function build(name: string, s: Settings) {
  const {m, icon, sw} = find(name), v = icon.variants, base = s.style === 'filled' && v.filled && s.mask === undefined && (s.fillFrom === 'drawn' || (s.fillFrom === 'auto' && (GRAPH.fill[name]?.iou ?? 0) < 0.97)) ? 'filled' : 'outline';
  const surf = v[base].surfaces, loops = surf.flatMap((x: any) => [x.outer, ...x.holes]).map((i: number) => m.loops[i]);
  const key = name + '/' + base;
  // some drawings lose a part or a hole when fully sharp: stop at the sharpest setting that keeps them all
  const sharp = Math.min(s.sharp, GRAPH.limit?.[key] ?? 1), corners = sharp <= 0 ? 1 - sharp * 0.75 : 1 - sharp;
  const morph = (par: any) => round(loops, m.quant, par, false, key, GRAPH.caps[key], sw);
  const ends = 1 - s.ends;
  let d = morph({corners, joint: 0, ends, tip: 1}), k = 1, at = {k: 1, x: 0, y: 0};
  let delta = deltaForWeight(s.weight) * sw / 2;
  if (s.fit && (s.sharp > 0 || s.ends > 0)) {
    const a = box(segPoly(morph({corners: 1, joint: 0, ends: 1}))), b = box(segPoly(d));
    const grow = Math.max(b[2] - b[0], b[3] - b[1]) / Math.max(a[2] - a[0], a[3] - a[1]);
    if (grow > 1.002) {k = 1 / grow; at = {k, x: (a[0] + a[2]) / 2 - k * (b[0] + b[2]) / 2, y: (a[1] + a[3]) / 2 - k * (b[1] + b[3]) / 2}; d = place(d, k, at.x, at.y); delta += (1 - k) * sw / 2}
  }
  if (s.optical && s.size < 24) delta += sizeBoost(Math.max(16, s.size)) * 24 / Math.max(16, s.size);
  const filling = s.style === 'filled' && base === 'outline';
  const join = s.join === undefined ? GRAPH.fill[name]?.join : s.join;
  if (filling && join) d = closeGap(d, GRAPH.skel[name], join, at);
  if (filling) {const mask = s.mask ?? GRAPH.fill[name]?.mask; if (mask) d = (fill([{d, rule: 'evenodd'}], {mask})[0].d.match(/M[^M]*/g) ?? []).filter(c => /[A-Z]/.test(c.slice(1))).join('')}
  if (Math.abs(delta) > 1e-4) d = weight([{d, rule: 'evenodd'}], delta)[0].d;
  const cs = contours(d);
  let parts: any[], next = 0;
  if (filling) {
    // a part inside a filled hole becomes a knockout, so nest the contours again (even-odd)
    const ps = cs.map(c => segPoly(c)[0]);
    const inn = (p: any, q: any[]) => {let c = false; for (let i = 0, j = q.length - 1; i < q.length; j = i++) if (q[i][1] > p[1] !== q[j][1] > p[1] && p[0] < (q[j][0] - q[i][0]) * (p[1] - q[i][1]) / (q[j][1] - q[i][1]) + q[i][0]) c = !c; return c};
    const ar = (q: any[]) => {const b = box([q]); return (b[2] - b[0]) * (b[3] - b[1])};
    const up = ps.map((p, i) => ps.map((_, j) => j).filter(j => j !== i && ar(ps[j]) > ar(p) && inn(p[0], ps[j])).sort((a, b) => ar(ps[a]) - ar(ps[b])));
    parts = cs.map((c, i) => ({outer: c, holes: cs.filter((_, j) => up[j][0] === i && up[j].length % 2 === 1)})).filter((_, i) => up[i].length % 2 === 0);
  } else parts = surf.map((x: any) => {const outer = cs[next++], holes = x.holes.map(() => cs[next++]); return {outer, holes}});
  let inner: string[] = [];
  const skel: Skeleton | undefined = GRAPH.skel[name];
  if (s.free && skel) {
    const step = s.detail ?? 0.3, half = (sw / 2 + delta) , bend = (c: string) => freeform(segPoly(c), skel, s.free!, half, step, at);
    parts = parts.map((p: any) => {const o = bend(p.outer), h = p.holes.map(bend); inner.push(o.inner.join('') + h.map((x: any) => x.inner.join('')).join('')); return {outer: o.ink[0], holes: h.map((x: any) => x.ink[0])}});
  }
  let ink: string[] = [], accent: string[] = [], wash: string[] = [];
  const all = (p: any) => p.outer + p.holes.join('');
  if (s.style === 'duotone') {
    const bits = (s.duo === 'set' ? v.duotone?.holes : GRAPH.duo?.[name]?.[s.duo]) ?? []; let h = 0;
    const op = parts.map((p: any) => segPoly(p.outer)[0]);
    const within = (p: any, q: any[]) => {let c = false; for (let i = 0, j = q.length - 1; i < q.length; j = i++) if (q[i][1] > p[1] !== q[j][1] > p[1] && p[0] < (q[j][0] - q[i][0]) * (p[1] - q[i][1]) / (q[j][1] - q[i][1]) + q[i][0]) c = !c; return c};
    // a part drawn on a shaded area is cut out of it, so an area inside that part keeps its own colour
    for (const p of parts) for (const x of p.holes) if (bits[h++]) {const q = segPoly(x)[0], on = parts.filter((o: any, i: number) => o !== p && within(op[i][0], q)); wash.push(x + on.filter((o: any) => !on.some((z: any) => z !== o && within(op[parts.indexOf(o)][0], op[parts.indexOf(z)]))).map((o: any) => o.outer).join(''))}
    const roles = wash.length ? null : assign({surfaces: parts.map((p: any) => ({outer: segPoly(p.outer)[0], holes: p.holes.map((x: string) => segPoly(x)[0])}))}).roles;
    parts.forEach((p: any, i: number) => (roles?.[i] === 'secondary' ? accent : ink).push(all(p)));
  } else ink = parts.map(all);
  if (s.pixel) {
    const poly = (p: any) => ({outer: segPoly(p.outer, 3)[0], holes: p.holes.map((x: string) => segPoly(x, 3)[0])});
    const cells = (ps: any[]) => pixelate({surfaces: ps}, {grid: s.grid, stroke: sw + 2 * delta}).cells;
    const full = cells(parts.map(poly));
    if (wash.length) {const c = coverage(wash.map(x => {const c = segPoly(x, 3); return {outer: c[0], holes: c.slice(1)}}), s.grid); const w = Uint8Array.from(c, (q, i) => q > 0.3 && !full[i] ? 1 : 0); return {ink: cellsToPath(full, s.grid), accent: '', wash: cellsToPath(w, s.grid), k, base, parts: parts.length}}
    if (accent.length) {const ac = coverage(accent.map(x => {const c = contours(x); return {outer: segPoly(c[0], 3)[0], holes: c.slice(1).map(y => segPoly(y, 3)[0])}}), s.grid), ic = coverage(ink.map(x => {const c = contours(x); return {outer: segPoly(c[0], 3)[0], holes: c.slice(1).map(y => segPoly(y, 3)[0])}}), s.grid);
      return {ink: cellsToPath(full.map((f, i) => f && ac[i] <= ic[i] ? 1 : 0), s.grid), accent: cellsToPath(full.map((f, i) => f && ac[i] > ic[i] ? 1 : 0), s.grid), wash: '', k, base, parts: parts.length}}
    return {ink: cellsToPath(full, s.grid), accent: '', wash: '', k, base, parts: parts.length};
  }
  return {ink: ink.join('') + inner.join(''), accent: accent.join(''), wash: wash.join(''), k, base, parts: parts.length};
}

/** sharpest setting, 0 to 1, that keeps every part and hole of the drawing */
export const sharpLimit = (name: string, base = 'outline'): number => GRAPH.limit?.[name + '/' + base] ?? 1;

/** the stored stroke graph of the outline: centrelines and nodes [x, y, degree] */
export const lines = (name: string) => {const k: Skeleton | undefined = GRAPH.skel[name]; return k && {d: k.edges.map(e => 'M' + e.p.map(p => p.join(' ')).join('L')).join(''), nodes: k.nodes}};
/** pairs of line ends that a fill could join: [node, node] */
export const loose = (name: string): number[][] => {const n = (GRAPH.skel[name]?.nodes ?? []).flatMap((x: any, i: number) => (x[2] === 1 ? [i] : [])); return n.flatMap((a: number, i: number) => n.slice(i + 1).map((b: number) => [a, b]))};

/** Closes an open shape for the fill: cuts its contour at two line ends, keeps the outside, and joins the ends with a straight line. */
function closeGap(d: string, k: Skeleton, [a, b]: number[], at: {k: number; x: number; y: number}): string {
  const tip = (n: number) => {const e = k.edges.find(e => e.a === n || e.b === n)!, p = e.a === n ? e.p : [...e.p].reverse(), q = p.find(z => Math.hypot(z[0] - p[0][0], z[1] - p[0][1]) > 0.5) ?? p.at(-1)!, l = Math.hypot(p[0][0] - q[0], p[0][1] - q[1]) || 1; return [(p[0][0] + (p[0][0] - q[0]) / l) * at.k + at.x, (p[0][1] + (p[0][1] - q[1]) / l) * at.k + at.y]};
  const A = tip(a), B = tip(b), area = (p: any[]) => Math.abs(p.reduce((s, q, i) => {const z = p[(i + 1) % p.length]; return s + q[0] * z[1] - z[0] * q[1]}, 0) / 2);
  return contours(d).map(c => {
    const s = (parse(c) as any[]).filter(x => x.kind !== 'Z'), pts = s.map(x => x.end), near = (p: number[]) => {let i = 0, v = 9; pts.forEach((q, j) => {const z = Math.hypot(q[0] - p[0], q[1] - p[1]); if (z < v) {v = z; i = j}}); return v < 1.7 ? i : -1};
    let i = near(A), j = near(B); if (i < 0 || j < 0 || i === j) return c; if (i > j) [i, j] = [j, i];
    // s[0] is the move to the start; the closing line back to it is implicit
    const one = [{kind: 'M', end: pts[i]}, ...s.slice(i + 1, j + 1)], two = [{kind: 'M', end: pts[j]}, ...s.slice(j + 1), {kind: 'L', end: pts[0]}, ...s.slice(1, i + 1)];
    const text = (o: any[]) => o.map(x => x.kind === 'A' ? `A${r3(x.arc.rx)} ${r3(x.arc.ry)} ${x.arc.rot} ${x.arc.large} ${x.arc.sweep} ${r3(x.end[0])} ${r3(x.end[1])}` : x.kind + (x.kind === 'C' ? [x.c1, x.c2, x.end] : x.kind === 'Q' ? [x.c1, x.end] : [x.end]).map((q: any) => r3(q[0]) + ' ' + r3(q[1])).join(' ')).join('') + 'Z';
    const [p, q] = [text(one), text(two)]; return area(segPoly(p)[0]) > area(segPoly(q)[0]) ? p : q;
  }).join('');
}
export const fillMatch = (name: string) => GRAPH.fill[name]?.iou ?? null;

/** outline contours of the drawing as polygons, per part: input for the colour rule */
export const faces = (name: string) => {const {m, icon} = find(name); return icon.variants.outline.surfaces.map((x: any) => ({outer: flat(m.loops[x.outer], m), holes: x.holes.map((h: number) => flat(m.loops[h], m))}))};
function flat(r: any, m: any) {let c = r.start.map((v: number) => v / m.quant); const o = [c]; for (const [, p] of r.segments) {const q = [c, ...p.map((x: any) => [x[0] / m.quant, x[1] / m.quant])], K = q.length === 2 ? 1 : 6; for (let i = 1; i <= K; i++) {let z = q; while (z.length > 1) z = z.slice(1).map((y: any, j: number) => [z[j][0] + (y[0] - z[j][0]) * i / K, z[j][1] + (y[1] - z[j][1]) * i / K]); o.push(z[0])} c = q.at(-1)} return o}
export const setBits = (name: string) => find(name).icon.variants.duotone?.holes ?? null;
