import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import '@astryxdesign/theme-neutral/theme.css';
import '@astryxdesign/theme-neutral/fonts.css';
import {memo, useDeferredValue, useEffect, useMemo, useRef, useState} from 'react';
import * as stylex from '@stylexjs/stylex';
import {Theme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral/built';
import {colorVars, radiusVars, spacingVars} from '@astryxdesign/core/theme/tokens.stylex';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Slider} from '@astryxdesign/core/Slider';
import {Switch} from '@astryxdesign/core/Switch';
import {Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {ToggleButton} from '@astryxdesign/core/ToggleButton';
import {VStack} from '@astryxdesign/core/VStack';
import {FUNCTIONS, MORPHS, STROKE, VARIABLES, build, drawn, fillMatch, formulaError, has, libraries, lines, names, sharpLimit, type Settings} from './dist/engine.js';

const WIDE = '@media (min-width: 900px)';
const styles = stylex.create({
  page: {backgroundColor: colorVars['--color-background-body'], color: colorVars['--color-text-primary'], minHeight: '100dvh'},
  stage: {position: 'sticky', top: 0, zIndex: 2, backgroundColor: colorVars['--color-background-surface'], borderBottomWidth: 1, borderBottomStyle: 'solid', borderBottomColor: colorVars['--color-border']},
  inner: {maxWidth: 1200, marginInline: 'auto', paddingInline: spacingVars['--spacing-4']},
  stageRow: {display: 'grid', gridTemplateColumns: 'auto minmax(0, 1fr)', alignItems: 'center', columnGap: {default: spacingVars['--spacing-4'], [WIDE]: spacingVars['--spacing-10']}, paddingBlock: spacingVars['--spacing-3']},
  hero: {width: {default: 'min(38vw, 180px)', [WIDE]: 'clamp(150px, 26vh, 240px)'}, aspectRatio: '1', display: 'block', padding: spacingVars['--spacing-3'], borderRadius: radiusVars['--radius-container'], backgroundColor: colorVars['--color-background-muted'], overflow: 'visible'},
  actual: {width: 56, height: 56, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: radiusVars['--radius-element'], borderWidth: 1, borderStyle: 'dashed', borderColor: colorVars['--color-border-emphasized']},
  title: {display: {default: 'none', [WIDE]: 'block'}},
  small: {display: {default: 'block', [WIDE]: 'none'}},
  presets: {display: 'flex', gap: spacingVars['--spacing-2'], overflowX: 'auto', scrollbarWidth: 'none', paddingBlock: spacingVars['--spacing-4'], flexWrap: {default: 'nowrap', [WIDE]: 'wrap'}},
  still: {flexShrink: 0},
  body: {display: 'grid', gap: {default: spacingVars['--spacing-6'], [WIDE]: spacingVars['--spacing-10']}, gridTemplateColumns: {default: 'minmax(0, 1fr)', [WIDE]: '320px minmax(0, 1fr)'}, paddingBottom: spacingVars['--spacing-10'], alignItems: 'start'},
  grid: {display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(60px, 1fr))', gap: spacingVars['--spacing-1']},
  cell: {width: '100%', height: 60, paddingInline: 0, justifyContent: 'center'},
  use: {display: 'grid', gridTemplateColumns: {default: 'minmax(0, 1fr)', [WIDE]: 'repeat(2, minmax(0, 1fr))'}, gap: spacingVars['--spacing-4'], alignItems: 'end'},
  chips: {display: 'flex', flexWrap: 'wrap', gap: spacingVars['--spacing-2']},
  names: {display: 'grid', gridTemplateColumns: 'auto minmax(0, 1fr)', columnGap: spacingVars['--spacing-3'], rowGap: spacingVars['--spacing-1'], marginBlock: 0},
  meaning: {marginInlineStart: 0},
  glyph: {display: 'block', flexShrink: 0, overflow: 'visible'},
});
const DUO = 'var(--color-data-categorical-blue)';

const DUO_HELP: Record<Settings['duo'], string> = {
  body: 'The largest area of each object. Marks drawn on top stay plain.',
  detail: 'The smallest area of each object, such as a header or a lens.',
  set: 'The areas the library’s own duotone artwork shades.',
};

const LIBRARY: Record<string, string> = {lucide: 'Lucide', heroicons: 'Heroicons', phosphor: 'Phosphor'};
/** The same idea under each library's own name. Used by the samples, and to stay on one icon when the library changes. */
const SAME: Record<string, string>[] = [
  ['mail', 'envelope', 'envelope'], ['search', 'magnifying-glass', 'magnifying-glass'], ['house', 'home', 'house'], ['settings', 'cog-6-tooth', 'gear'],
  ['lock', 'lock-closed', 'lock'], ['message-circle', 'chat-bubble-oval-left', 'chat-circle'], ['smartphone', 'device-phone-mobile', 'device-mobile'],
  ['box', 'cube', 'cube'], ['circle-check', 'check-circle', 'check-circle'], ['info', 'information-circle', 'info'], ['mic', 'microphone', 'microphone'],
  ['video', 'video-camera', 'video-camera'], ['menu', 'bars-3', 'list'], ['sparkle', 'sparkles', 'sparkle'], ['ellipsis', 'ellipsis-horizontal', 'dots-three'],
].map(([lucide, heroicons, phosphor]) => ({lucide, heroicons, phosphor}));
const inLibrary = (id: string, library: string): string => {
  const [from, name] = id.split('/'), to = `${library}/${SAME.find(s => s[from] === name)?.[library] ?? name}`;
  return names(library).includes(to) ? to : `${library}/calendar`;
};
const short = (id: string) => id.split('/')[1];

type View = {library: string; style: Settings['style']; fillFrom: Settings['fillFrom']; pixel: boolean; grid: number; size: number; weight: number; sharp: number; ends: number; link: boolean; optical: boolean; fit: boolean; duo: Settings['duo']; lines: boolean; ghost: boolean; icon: string; morph: string; amount: number; width: string; inner: string; moveX: string; moveY: string};
const NO_MORPH = {morph: 'None', amount: 0, width: '1', inner: '0', moveX: '0', moveY: '0'};
const FIELDS = [['width', 'Stroke width', '1 is as drawn, 0 hides the line'], ['inner', 'Clear line inside', 'Share of the stroke, 0 for none'], ['moveX', 'Move across', 'Grid units, right is positive'], ['moveY', 'Move down', 'Grid units, down is positive']] as const;
const BASE: View = {library: 'lucide', style: 'outline', fillFrom: 'auto', pixel: false, grid: 16, size: 32, weight: 500, sharp: 0, ends: 0, link: true, optical: true, fit: true, duo: 'body', lines: false, ghost: false, icon: 'lucide/calendar', ...NO_MORPH};
const PRESETS: Record<string, Partial<View>> = {
  'As drawn': {},
  Soft: {sharp: -80, weight: 420},
  Crisp: {sharp: 65, link: false},
  Sharp: {sharp: 100, ends: 100},
  'Bold sharp': {sharp: 100, ends: 100, weight: 780},
  'Soft duotone': {style: 'duotone', sharp: -50},
  'Solid sharp': {style: 'filled', sharp: 100, ends: 100},
  Pixel: {pixel: true, sharp: 100, ends: 100},
  'Pixel duotone': {pixel: true, grid: 20, style: 'duotone'},
};
const settings = (v: View, size = v.size): Settings => ({style: v.style, fillFrom: v.fillFrom, pixel: v.pixel, grid: v.grid, size, optical: v.optical, weight: v.weight, sharp: v.sharp / 100, ends: v.ends / 100, fit: v.fit, duo: v.duo, free: v.morph === 'None' ? null : {width: v.width, inner: v.inner, x: v.moveX, y: v.moveY, amount: v.amount / 100}});

/** One TopoIcon drawing. `config` must be a stable object, so an unchanged icon is not rebuilt. */
const Glyph = memo(function Glyph({name, config, size}: {name: string; config: Settings; size: number}) {
  const r = build(name, config);
  return (
    <svg {...stylex.props(styles.glyph)} width={size} height={size} viewBox="0 0 24 24" fillRule="evenodd" shapeRendering={config.pixel ? 'crispEdges' : undefined} aria-hidden="true">
      {r.wash && <path d={r.wash} fill={DUO} stroke={config.pixel ? undefined : DUO} strokeWidth={0.3} />}
      {r.ink && <path d={r.ink} fill="currentColor" />}
      {r.accent && <path d={r.accent} fill={DUO} />}
    </svg>
  );
});

const Cell = memo(function Cell({name, config, size, isOn, pick}: {name: string; config: Settings; size: number; isOn: boolean; pick: (n: string) => void}) {
  return <ToggleButton label={short(name)} isIconOnly size="lg" isPressed={isOn} onPressedChange={() => pick(name)} xstyle={styles.cell} icon={<Glyph name={name} config={config} size={size} />} />;
});

function describe(v: View, k: number, base: string): string {
  if (v.style === 'filled') {
    const m = fillMatch(v.icon);
    return m === null ? 'No drawn filled version' : `${base === 'filled' ? 'Drawn fill' : 'Filled by morph'}, morph match ${Math.round(m * 100)}%`;
  }
  const limit = sharpLimit(v.icon);
  if (v.sharp / 100 > limit) return `Corners stop at ${Math.round(limit * 100)}% sharper, to keep every part`;
  const l = v.lines ? lines(v.icon) : undefined;
  if (l) {
    const n = (f: (d: number) => boolean, w: string) => {const c = l.nodes.filter(q => f(q[2])).length; return c ? `${c} ${w}${c > 1 ? 's' : ''}` : ''};
    return [n(d => d === 1, 'end'), n(d => d === 2, 'bend'), n(d => d > 2, 'junction'), n(d => d === 0, 'dot')].filter(Boolean).join(', ') || 'Closed loop, no ends';
  }
  return k < 1 ? `Scaled to ${(k * 100).toFixed(1)}% to keep its size` : v.pixel ? `${v.grid} × ${v.grid} cells` : `${LIBRARY[v.library]} icon on a 24 unit grid`;
}

function Hero({v}: {v: View}) {
  const r = build(v.icon, {...settings(v), detail: 0.08});
  const g = v.ghost ? build(v.icon, {...drawn, style: v.style, fillFrom: v.fillFrom}) : null;
  const l = v.lines ? lines(v.icon) : undefined;
  return (
    <svg {...stylex.props(styles.hero)} viewBox="0 0 24 24" fillRule="evenodd" shapeRendering={v.pixel ? 'crispEdges' : undefined} role="img" aria-label={short(v.icon)}>
      {r.wash && <path d={r.wash} fill={DUO} stroke={v.pixel ? undefined : DUO} strokeWidth={0.3} />}
      {r.ink && <path d={r.ink} fill="currentColor" />}
      {r.accent && <path d={r.accent} fill={DUO} />}
      {g && <path d={g.ink + g.accent} fill="none" stroke="var(--color-data-categorical-orange)" strokeWidth={0.25} strokeDasharray=".6 .4" />}
      {l && <path d={l.d} fill="none" stroke="var(--color-data-categorical-orange)" strokeWidth={0.3} />}
      {l?.nodes.map(([x, y, d]) => <circle key={`${x},${y}`} cx={x} cy={y} r={0.55} fill={d > 2 ? 'var(--color-data-categorical-pink)' : 'var(--color-data-categorical-orange)'} />)}
    </svg>
  );
}

function clean(o: unknown): View {
  const r = {...BASE} as Record<string, unknown>;
  if (o && typeof o === 'object') for (const k in BASE) {const x = (o as Record<string, unknown>)[k]; if (typeof x === typeof r[k]) r[k] = x}
  if (!libraries.includes(r.library as string)) r.library = BASE.library;
  if (!names(r.library as string).includes(r.icon as string)) r.icon = `${r.library}/calendar`;
  return r as View;
}

export default function Page() {
  const [v, setV] = useState<View>(BASE);
  const [who, setWho] = useState("");
  const [copied, setCopied] = useState('Copy SVG');
  const set = (p: Partial<View>) => setV(o => ({...o, ...p}));
  const latest = useRef(v);
  latest.current = v;
  // keep the settings when the artifact viewer swaps in a new version
  useEffect(() => {
    const hot = (window as unknown as {claude?: {hot?: {data?: unknown; snapshot?: (f: () => unknown) => void; ready?: (f: (d: unknown) => void) => void}}}).claude?.hot;
    hot?.snapshot?.(() => latest.current);
    hot?.ready?.(d => {if (d && (d as View).icon) setV(clean(d))});
  }, []);
  const {style, fillFrom, pixel, grid, size, optical, weight, sharp, ends, fit, duo, morph, amount, width, inner, moveX, moveY} = v;
  const extra = [morph, amount, width, inner, moveX, moveY];
  const now = useMemo(() => settings(v), [style, fillFrom, pixel, grid, size, optical, weight, sharp, ends, fit, duo, ...extra]);
  const small = useMemo(() => settings(v, 16), [style, fillFrom, pixel, grid, optical, weight, sharp, ends, fit, duo, ...extra]);
  // the big icon follows the slider at once; the 81 small ones catch up between frames
  const later = useDeferredValue(now), laterSmall = useDeferredValue(small), laterSize = later.size;
  const pick = useMemo(() => (icon: string) => setV(o => ({...o, icon})), []);
  const r = build(v.icon, now);
  const onSharp = (n: number) => setV(o => {
    const s = Math.abs(n) < 4 && Math.abs(n) < Math.abs(o.sharp) ? 0 : n;
    return {...o, sharp: s, ends: o.link ? Math.max(0, s) : o.ends};
  });
  const copy = async () => {
    const p = (d: string, x: string) => (d ? `<path fill="currentColor"${x} fill-rule="evenodd" d="${d}"/>` : '');
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${v.size}" height="${v.size}" viewBox="0 0 24 24"${v.pixel ? ' shape-rendering="crispEdges"' : ''}>${p(r.wash, ' opacity=".3"')}${p(r.ink, '')}${p(r.accent, ' opacity=".5"')}</svg>`;
    try {await navigator.clipboard.writeText(svg); setCopied('Copied')} catch {setCopied('Copy blocked')}
    setTimeout(() => setCopied('Copy SVG'), 1500);
  };
  const canDraw = names(v.library).some(n => has(n, 'duotone'));
  const shown = names(useDeferredValue(v.library));
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    let id = 0, start: number | null = null;
    const tick = (now: number) => {
      start ??= now;
      // there and back in five seconds, resting at each end
      const p = ((now - start) / 5000) % 1, w = Math.min(1, Math.max(0, p < 0.5 ? p * 2.6 - 0.15 : (1 - p) * 2.6 - 0.15));
      setV(o => (o.morph === 'None' ? o : {...o, amount: Math.round(w * 100)}));
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing]);
  const pickMorph = (k: string) => {
    if (k === 'None') {setPlaying(false); set(NO_MORPH); return}
    const m = MORPHS[k]; set({morph: k, amount: Math.round(m.amount * 100), width: m.width, inner: m.inner, moveX: m.x, moveY: m.y});
  };
  const icon = (n: string) => <Glyph name={inLibrary(`lucide/${n}`, v.library)} config={laterSmall} size={16} />;
  return (
    <Theme theme={neutralTheme}>
      <meta name="claude:search" content="An interactive icon playground built with Astryx components. Sliders set size, stroke weight, corner softness or sharpness and line ends; switches pick outline, filled, duotone and pixel styles. Freeform morphs such as stencil, draw-on, contrast and slant are formulas people can edit. One large icon sits above about 100 icons from Lucide, Heroicons or Phosphor that change together, with samples inside buttons and a text field. Also called an icon style engine or variable icon demo." />
      <div {...stylex.props(styles.page)}>
        <header {...stylex.props(styles.stage)}>
          <div {...stylex.props(styles.inner, styles.stageRow)}>
            <Hero v={v} />
            <VStack gap={2}>
              <Heading level={1} xstyle={styles.title}>TopoIcon axes playground</Heading>
              <div {...stylex.props(styles.small)}><Text type="supporting" color="secondary">TopoIcon axes playground</Text></div>
              <HStack gap={3} vAlign="center">
                <div {...stylex.props(styles.actual)} role="img" aria-label={`${short(v.icon)} at its actual size, ${v.size}px`}><Glyph name={v.icon} config={now} size={v.size} /></div>
                <VStack gap={0.5}>
                  <Text type="large" weight="semibold">{short(v.icon)}</Text>
                  <Text type="supporting" color="secondary">{`Actual size, ${v.size}px`}</Text>
                </VStack>
              </HStack>
              <Text type="supporting" color="secondary">{describe(v, r.k, r.base)}</Text>
              <HStack gap={2} wrap="wrap">
                <Button label={copied} variant="primary" onClick={copy} />
                <Button label="Reset" onClick={() => {setPlaying(false); setV({...BASE, library: v.library, icon: v.icon})}} />
              </HStack>
            </VStack>
          </div>
        </header>
        <main {...stylex.props(styles.inner)}>
          <div {...stylex.props(styles.presets)} role="group" aria-label="Presets">
            {Object.keys(PRESETS).map(k => <Button key={k} label={k} xstyle={styles.still} onClick={() => setV(o => ({...BASE, library: o.library, size: o.size, lines: o.lines, ghost: o.ghost, icon: o.icon, morph: o.morph, amount: o.amount, width: o.width, inner: o.inner, moveX: o.moveX, moveY: o.moveY, ...PRESETS[k]}))} />)}
          </div>
          <div {...stylex.props(styles.body)}>
            <VStack gap={5}>
              <VStack gap={2}>
                <Text type="label">Library</Text>
                <SegmentedControl label="Library" layout="fill" value={v.library} onChange={x => setV(o => ({...o, library: x, icon: inLibrary(o.icon, x), duo: names(x).some(n => has(n, 'duotone')) ? o.duo : o.duo === 'set' ? 'body' : o.duo}))}>
                  {libraries.map(l => <SegmentedControlItem key={l} value={l} label={LIBRARY[l]} />)}
                </SegmentedControl>
              </VStack>
              <VStack gap={2}>
                <Text type="label">Style</Text>
                <SegmentedControl label="Style" layout="fill" value={v.style} onChange={x => set({style: x as View['style']})}>
                  <SegmentedControlItem value="outline" label="Outline" />
                  <SegmentedControlItem value="filled" label="Filled" />
                  <SegmentedControlItem value="duotone" label="Duotone" />
                </SegmentedControl>
              </VStack>
              {v.style === 'duotone' && (
                <VStack gap={2}>
                  <Text type="label">Second colour goes to</Text>
                  <SegmentedControl label="Second colour goes to" layout="fill" value={v.duo} onChange={x => set({duo: x as View['duo']})}>
                    <SegmentedControlItem value="body" label="Body" />
                    <SegmentedControlItem value="detail" label="Detail" />
                    {canDraw && <SegmentedControlItem value="set" label="As drawn" />}
                  </SegmentedControl>
                  <Text type="supporting" color="secondary">{DUO_HELP[v.duo]}</Text>
                </VStack>
              )}
              {v.style === 'filled' && (
                <VStack gap={2}>
                  <Text type="label">Filled comes from</Text>
                  <SegmentedControl label="Filled comes from" layout="fill" value={v.fillFrom} onChange={x => set({fillFrom: x as View['fillFrom']})}>
                    <SegmentedControlItem value="auto" label="Best" />
                    <SegmentedControlItem value="morph" label="Morph" />
                    <SegmentedControlItem value="drawn" label="Drawn" />
                  </SegmentedControl>
                </VStack>
              )}
              <VStack gap={2}>
                <Text type="label">Edges</Text>
                <SegmentedControl label="Edges" layout="fill" value={v.pixel ? 'pixel' : 'smooth'} onChange={x => set({pixel: x === 'pixel'})}>
                  <SegmentedControlItem value="smooth" label="Smooth" />
                  <SegmentedControlItem value="pixel" label="Pixel" />
                </SegmentedControl>
              </VStack>
              {v.pixel && <Slider label="Pixel grid" value={v.grid} min={12} max={24} valueDisplay="text" formatValue={n => `${n} × ${n}`} onChange={(n: number) => set({grid: n})} />}
              <Slider label="Size" value={v.size} min={12} max={48} valueDisplay="text" formatValue={n => `${n}px`} onChange={(n: number) => set({size: n})} />
              <Slider label="Weight" value={v.weight} min={100} max={900} step={10} valueDisplay="text" formatValue={n => `${n}`} description={`Stroke ${((1 + (v.weight - 500) / 800) * STROKE[v.library]).toFixed(2)} on the 24 grid`} onChange={(n: number) => set({weight: n})} />
              <Slider label="Corners" value={v.sharp} min={-100} max={100} valueDisplay="text" formatValue={n => (n ? `${Math.abs(n)}% ${n < 0 ? 'rounder' : 'sharper'}` : 'As drawn')} onChange={onSharp} />
              <Slider label="Line ends" value={v.ends} min={0} max={100} valueDisplay="text" formatValue={n => (n ? `${n}% square` : 'Round')} onChange={(n: number) => set({ends: n, link: false})} />
              <VStack gap={3}>
                <Switch label="Line ends follow corners" labelPosition="start" labelSpacing="spread" width="100%" value={v.link} onChange={on => setV(o => ({...o, link: on, ends: on ? Math.max(0, o.sharp) : o.ends}))} />
                <Switch label="Thicken strokes below 24px" labelPosition="start" labelSpacing="spread" width="100%" value={v.optical} onChange={on => set({optical: on})} />
                <Switch label="Keep sharp icons the original size" labelPosition="start" labelSpacing="spread" width="100%" value={v.fit} onChange={on => set({fit: on})} />
                <Switch label="Show stored centrelines" labelPosition="start" labelSpacing="spread" width="100%" value={v.lines} onChange={on => set({lines: on})} />
                <Switch label="Show the original drawing" labelPosition="start" labelSpacing="spread" width="100%" value={v.ghost} onChange={on => set({ghost: on})} />
              </VStack>
            </VStack>
            <VStack gap={6}>
              <VStack gap={3}>
                <Heading level={2}>Freeform morphs</Heading>
                <Text type="supporting" color="secondary" as="p" display="block">Not part of the default set. Each one is a few formulas over the stroke graph, and works with every style and slider.</Text>
                <div {...stylex.props(styles.chips)} role="group" aria-label="Freeform morphs">
                  {['None', ...Object.keys(MORPHS)].map(k => <ToggleButton key={k} label={k} isPressed={v.morph === k} onPressedChange={() => pickMorph(k)} />)}
                </div>
                {v.morph !== 'None' && (
                  <Card>
                    <VStack gap={4}>
                      <Text type="body">{v.morph === 'Your own' ? 'Your own formulas.' : MORPHS[v.morph]?.about}{lines(v.icon) ? '' : ' This icon has no clean stroke graph, so it stays as drawn.'}</Text>
                      <HStack gap={4} vAlign="end">
                        <Slider label="Amount" value={v.amount} min={0} max={100} valueDisplay="text" formatValue={n => `${n}%`} onChange={(n: number) => {setPlaying(false); set({amount: n})}} />
                        <Button label={playing ? 'Pause' : 'Play'} onClick={() => setPlaying(p => !p)} />
                      </HStack>
                      <Collapsible trigger="Edit the formulas" defaultIsOpen={false}>
                        <VStack gap={4}>
                          <div {...stylex.props(styles.use)}>
                            {FIELDS.map(([key, label, hint]) => {
                              const wrong = formulaError(v[key]);
                              return <TextInput key={key} label={label} description={hint} value={v[key]} width="100%" status={wrong ? {type: 'error', message: wrong} : undefined} onChange={x => set({[key]: x, morph: 'Your own'})} />;
                            })}
                          </div>
                          <Text type="label">Names you can use</Text>
                          <dl {...stylex.props(styles.names)}>
                            {Object.entries(VARIABLES).map(([k, about]) => [<dt key={k}><Text type="code">{k}</Text></dt>, <dd key={k + '-'} {...stylex.props(styles.meaning)}><Text type="supporting" color="secondary">{about}</Text></dd>])}
                          </dl>
                          <Text type="supporting" color="secondary" as="p" display="block">{`Lengths are in units of the 24 grid. Functions: ${Object.keys(FUNCTIONS).join(', ')}. Conditions work too, such as end < 2 ? 1.5 : 1.`}</Text>
                        </VStack>
                      </Collapsible>
                    </VStack>
                  </Card>
                )}
              </VStack>
              <VStack gap={3}>
                <Heading level={2}>In Astryx components, at 16px</Heading>
                <Card>
                  <div {...stylex.props(styles.use)}>
                    <HStack gap={2} wrap="wrap">
                      <Button label="Send" variant="primary" icon={icon('mail')} />
                      <Button label="New folder" icon={icon('folder-plus')} />
                      <Button label="Favourite" variant="ghost" icon={icon('heart')} />
                    </HStack>
                    <TextInput label="Find a person" placeholder="Name or email" startIcon={icon("search")} value={who} onChange={setWho} width="100%" />
                  </div>
                </Card>
              </VStack>
              <VStack gap={3}>
                <Heading level={2}>{`${shown.length} icons at ${v.size}px`}</Heading>
                <div {...stylex.props(styles.grid)}>
                  {shown.map(n => <Cell key={n} name={n} config={later} size={laterSize} isOn={n === v.icon} pick={pick} />)}
                </div>
              </VStack>
              <Text type="supporting" color="secondary" as="p" display="block">Weight, small sizes, fill, duotone roles and pixels run the TopoIcon code in Astryx lab. Corners, line ends and freeform morphs are prototypes. At extreme weights a few badge icons, such as user-plus, can close a gap. Icons are from Lucide with lucide-extended (ISC), Heroicons (MIT) and Phosphor (MIT); their licences are in the page source.</Text>
            </VStack>
          </div>
        </main>
      </div>
    </Theme>
  );
}
