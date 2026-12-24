import type {Freeform} from './freeform';
/** Ready-made formulas. Each one is only a starting point: every field can be edited. */
export const MORPHS: Record<string, Freeform & {about: string}> = {
  Stencil: {width: 'branch < half + min(3 * amount, len / 4) ? 0 : 1', inner: '0', x: '0', y: '0', amount: 0.4, about: 'Side lines stop short of the line they meet.'},
  'Draw on': {width: 'order <= amount ? 1 : 0', inner: '0', x: '0', y: '0', amount: 0.6, about: 'The icon draws itself along its centrelines. Press Play.'},
  Contrast: {width: 'mix(1, 0.3 + sin(angle), amount)', inner: '0', x: '0', y: '0', amount: 0.8, about: 'Upright strokes get thick and flat ones thin, like a serif typeface.'},
  Taper: {width: 'mix(1, clamp(end / 7, 0.2, 1), amount)', inner: '0', x: '0', y: '0', amount: 1, about: 'Lines get thinner towards their ends.'},
  Flare: {width: '1 + 1.2 * amount * (1 - smooth(0, 3, end))', inner: '0', x: '0', y: '0', amount: 0.6, about: 'Lines open up at their ends.'},
  Dashes: {width: 'cos(360 * max(1, round(len / 4)) * t) > 1.6 * amount - 1 ? 1 : 0', inner: '0', x: '0', y: '0', amount: 0.4, about: 'Dashes that always land on the corners and ends.'},
  Inline: {width: '1 + 0.4 * amount', inner: '0.5 * amount', x: '0', y: '0', amount: 0.7, about: 'A clear line runs inside every stroke. Best at large sizes.'},
  Slant: {width: '1', inner: '0', x: '(12 - y) * 0.4 * amount', y: '0', amount: 0.6, about: 'Leans the icon and keeps the stroke width.'},
  Condensed: {width: '1', inner: '0', x: '(12 - x) * 0.5 * amount', y: '0', amount: 0.6, about: 'Narrows the icon and keeps the stroke width.'},
  'Hand drawn': {width: '1 + 0.35 * amount * noise(x * 0.2 + y * 0.3)', inner: '0', x: 'amount * noise(y * 0.25 + 5)', y: 'amount * noise(x * 0.25 + 40)', amount: 0.7, about: 'Wobbles the lines and their width.'},
};
