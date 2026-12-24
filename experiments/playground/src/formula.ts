// A small expression language for freeform morphs. It never runs code: it only computes numbers from the names it is given.
type Fn = (v: Record<string, number>) => number;
const rad = Math.PI / 180, clamp = (x: number, a: number, b: number) => Math.min(b, Math.max(a, x));
const hash = (n: number) => {const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s)};
const noise1 = (x: number) => {const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return (hash(i) * (1 - u) + hash(i + 1) * u) * 2 - 1};
const smooth = (a: number, b: number, x: number) => {const t = clamp((x - a) / (b - a || 1e-9), 0, 1); return t * t * (3 - 2 * t)};
/** name: [number of arguments, function]. Angles are in degrees. */
export const FUNCTIONS: Record<string, [number, (...a: number[]) => number]> = {
  abs: [1, Math.abs], sqrt: [1, x => Math.sqrt(Math.max(0, x))], round: [1, Math.round], floor: [1, Math.floor], sign: [1, Math.sign],
  sin: [1, x => Math.sin(x * rad)], cos: [1, x => Math.cos(x * rad)], min: [2, Math.min], max: [2, Math.max], mod: [2, (a, b) => ((a % b) + b) % b],
  clamp: [3, clamp], mix: [3, (a, b, t) => a + (b - a) * t], smooth: [3, smooth], noise: [1, noise1], random: [1, n => hash(n)],
};
const LEVELS: Record<string, [number, (a: number, b: number) => number]> = {
  '||': [1, (a, b) => (a || b ? 1 : 0)], '&&': [2, (a, b) => (a && b ? 1 : 0)],
  '<': [3, (a, b) => +(a < b)], '>': [3, (a, b) => +(a > b)], '<=': [3, (a, b) => +(a <= b)], '>=': [3, (a, b) => +(a >= b)],
  '+': [4, (a, b) => a + b], '-': [4, (a, b) => a - b], '*': [5, (a, b) => a * b], '/': [5, (a, b) => a / (b || 1e-9)],
};
/** Compiles a formula, or throws an Error whose message can be shown to the person who typed it. */
export function compile(source: string, names: readonly string[]): Fn {
  const tokens = source.match(/\d*\.?\d+|[A-Za-z]\w*|<=|>=|&&|\|\||[-+*\/<>?:(),]|\S/g) ?? [];
  let i = 0;
  const need = (t: string) => {if (tokens[i++] !== t) throw Error(`Expected “${t}”`)};
  function atom(): Fn {
    const t = tokens[i++];
    if (t === undefined) throw Error('The formula ends too early');
    if (t === '-') {const a = atom(); return v => -a(v)}
    if (t === '(') {const a = choice(); need(')'); return a}
    if (/^[\d.]/.test(t)) {const n = Number(t); if (!Number.isFinite(n)) throw Error(`“${t}” is not a number`); return () => n}
    if (Object.hasOwn(FUNCTIONS, t)) {
      const [count, fn] = FUNCTIONS[t], args: Fn[] = [];
      need('('); do args.push(choice()); while (tokens[i] === ',' && ++i); need(')');
      if (args.length !== count) throw Error(`${t} takes ${count} value${count > 1 ? 's' : ''}`);
      return v => fn(...args.map(a => a(v)));
    }
    if (names.includes(t)) return v => v[t];
    throw Error(/^[A-Za-z]/.test(t) ? `Unknown name “${t}”` : `Unexpected “${t}”`);
  }
  function binary(level: number): Fn {
    let a = atom();
    for (let op = LEVELS[tokens[i]]; op && op[0] >= level; op = LEVELS[tokens[i]]) {i++; const b = binary(op[0] + 1), l = a, f = op[1]; a = v => f(l(v), b(v))}
    return a;
  }
  function choice(): Fn {
    const c = binary(1);
    if (tokens[i] !== '?') return c;
    i++; const a = choice(); need(':'); const b = choice();
    return v => (c(v) ? a(v) : b(v));
  }
  const out = choice();
  if (i < tokens.length) throw Error(`Unexpected “${tokens[i]}”`);
  return out;
}
