# RENDERER.md — the topological icon renderer

The model is the icon. Three icon sets (Lucide, Phosphor, Heroicons) are
encoded once into the data-model format (`topology/data-model.html`), and a
single dependency-free JS renderer turns that data into SVG. Weight and size
are data transforms in the render pipeline, not rendering parameters; an
optional affine matrix composes after them. Switching icons runs the structure
animator between masters.

```
model JSON ──► SVGIcon({variant, icon, weight, size, transform, colors})
                  │  offset (weight) → opsz deaths (size) → matrix
                  ▼
               <svg> string (+ warnings, applied delta, dead features)
```

Component shape (per Cindy's direction):

```jsx
<SVGIcon variant=(filled | outline | duotone) icon=(icon data)
         weight=(weight adjustment) size=(size) />
```

## Files

| File | Size | What it is |
|---|---|---|
| `topology/encode_model.py` | 72 KB, 1,689 lines | Encoder: SVG sets → model JSON + `.js` wrappers, with fidelity validation |
| `topology/model/lucide-model.json` / `.js` | 16.36 MB | 2,410 Lucide icons (v1 format) |
| `topology/model/phosphor-model.json` / `.js` | 10.86 MB | 1,512 Phosphor icons (v1) |
| `topology/model/heroicons-model.json` / `.js` | 3.19 MB | 324 Heroicons icons (v1) |
| `topology/model/sample-model.json` / `.js` | 26 KB | 5-icon Lucide sample (heart, eye, home, aperture, lock) (v1) |
| `topology/model/*-model-opt.json` / `.js` | 2.78 / 1.64 / 0.51 MB, 7 KB | Optimized v2 models (same icons; see the size section) |
| `topology/optimize_model.py` | 19 KB, 491 lines | Optimizer: v1 → v2 (Douglas–Peucker, quantization, delta encoding, loop dedup) |
| `topology/SIZE.md` | 33 KB | The compactness proof: measurements, methodology, capability table |
| `topology/renderer.js` | 44 KB, 1,083 lines | The single rendering path: `SVGIcon` + v2 decoder |
| `topology/SVGIcon.jsx` | 4 KB | Thin React wrapper over the vanilla renderer (no second implementation) |
| `topology/animator.js` | 25 KB, 657 lines | Structure animator: morph + keyframed events + tear treatment |
| `topology/treeshake.py` | 29 KB, 699 lines | Build step: emit a subset model with only the icons/variants in use (variant-aware scan + theme rules) |
| `topology/validate_subset.js` | 3 KB | Render-check for subsets: every variant via decodeModel + direct paths |
| `topology/measure_size_curve.py` | 6 KB | Subset size vs N (model / SVG / font), writes `size-curve.json` |
| `topology/render_size_curve.py` | 3 KB | Log-log chart of the size curve → `renders/size-curve.png` |
| `topology/size-curve.json` | 1 KB | Size-curve numbers (N = 5…200, all three approaches) |
| `topology/subsets/*.json` | — | Subset manifests (demo sets + the 20-icon app demo) |
| `topology/subsets/fixtures/` | — | Fixture app sources the scanner is tested against |
| `topology/model/*-subset.json` / `.js` | 46–74 KB each | Treeshaken v2 demo subsets (Lucide 62, Phosphor 42, Heroicons 41 icons) |
| `topology/model/lucide-app20.json` / `.js` | 20 KB | 20-icon app demo subset (outline + filled) |
| `topology/model/lucide-app20-outline.json` / `.js` | 14 KB | 20-icon app demo subset (outline only) |
| `topology/model/lucide-app20-duotone3.json` / `.js` | 15 KB | 20-icon app demo subset (outline + duotone on 3) |
| `topology/renderer-demo.html` | 35 KB | Interactive demo, works from `file://` |
| `topology/renders/renderer-qa/` | — | QA screenshots (see Validation) |

The `.js` wrappers are generated from their `.json` files (SHA-verified
identical payloads) and register on a shared registry the demo reads first:
`window.TOPO_MODELS.<set> = {...}` (v1 models and subsets) or
`window.TOPO_MODELS.<set>_opt = {...}` (v2 full models), plus a bare alias
(`window.LUCIDE_MODEL`, `window.LUCIDE_MODEL_OPT`, etc.). The demo loads
the v2 sample eagerly and each full set lazily via a `<script>` tag on
first selection — no fetch, so it works from `file://`. The full v2
Lucide file (2.78 MB) loads and decodes in ~1.4s in headless Chromium
over HTTP; the v1 file (16.36 MB) took ~18s.

## The encoded format

Top level: `{format: "topo-icon-model", version: 1, grid: 24, sources,
icons}`. Each icon is `{variants: {<variant>: <master | coloring>}}`.
Sources record the upstream version per variant (e.g. `lucide-static
1.77.0`, `@phosphor-icons/core 2.1.1`, `heroicons 2.2.0`).

A **master** is `{surfaces: [{outer: [[x,y]...], holes: [[[x,y]...]],
depth}], critical: {...} | null}`. Loops are resampled control points:
corner-preserving resample, smallest n in [16, 24, 32, 48, 64, 96, 128,
192, 256] with error < 0.05u, top-center start, coordinates rounded to 2
decimals. Surfaces/holes are in decompose order; pathops contour
order/winding is preserved. `critical` carries the full block from
`dist/topology.json` on Lucide outline masters only (`deaths` =
`opsz_schedule` verbatim); every other master has `critical: null`.

A **coloring** (duotone) is `{base, mode, wash_class, best_rule, holes:
[bool...], wash_geometry: null | {loops: [...]}, line_xor_rel?}`. `holes`
is one bit per hole of the base master, in flattened surface order. `mode`
is one of `hole-wash`, `plate`, `implied-closure`, `new-region`, `mixed`.
`wash_geometry` stores the raw wash region W (not W-minus-voids) as
resampled loops. Only Phosphor colorings carry `wash_geometry` (389);
Lucide's 6 non-hole-wash colorings (5 mixed, 1 new-region) record the mode
but no wash geometry, so the renderer washes their hole bits only.

**Variant vocabulary is per-set.** The known variants are `outline`,
`filled`, `duotone`, but the renderer does not whitelist them: any other
variant the icon ships (Heroicons' `solid-mini`) renders as a plain master,
exactly like `filled`. A variant the icon does not ship falls back to
outline with a warning — never a throw.

### The optimized format (v2)

`topology/optimize_model.py` transforms a v1 model into a v2 model
(`*-model-opt.json`); the shipped v1 models are untouched. Same envelope
keys plus two more: `quant` (the coordinate grid, 10 = 0.1u) and `loops`
(a global table of delta-encoded integer loops). Surfaces reference the
table by index — `{outer: 4338, holes: [4339]}` — instead of carrying
point arrays, and `wash_geometry` references it the same way
(`{loops: [53]}`). The five levers, with their marginal Lucide gzip
savings: quantization to 0.1u (270 KB), delta encoding (251 KB),
Douglas–Peucker simplification at 0.05u (99 KB; nodes 1.14M → 416K),
the global loop table (82 KB; 8,594 unique loops for 15,066
references), compact critical deaths as `[kind, surface, hole, size_px]`
(36 KB; `width_u` and merge-death `surfaces` dropped — the renderer
never reads them). Within-icon loop sharing (EXPECTATIONS.md #15)
measured near-zero on Lucide (0.6% — filled masters are redraws), so the
global table subsumes it. The 0.1u grid is a judgment call, measured both
ways: the 2-decimal alternative keeps max deviation ≤0.057u but costs
735 KB gzipped for Lucide (+58%) and would flip comparison (ii) to a
loss; it can be produced with `optimize_model.py --quant 100 --suffix
opt100`, and the decoder reads `quant` from the file either way. Full
methodology, lever attribution, and fidelity data are in
`topology/SIZE.md`; the headline numbers are in the size section below.

## Renderer API — `topology/renderer.js`

```js
TopoRenderer.SVGIcon({variant, icon, weight, size, transform, colors})
// → {svg, warnings[], variant, requestedVariant, size, weight,
//    delta, deltaRequested, deltaCapped, capReason, deadFeatures[],
//    surfaces, holes}
```

`icon` is one icon's data (`model.icons[name]`); a bare variants map is
also accepted. `svg` is the full `<svg>` string (viewBox `0 0 24 24`,
width/height = size). Defaults: ink `currentColor`, wash `#2563eb`,
washOpacity `0.45`. The module is dependency-free, works in the browser
(`window.TopoRenderer`) and in Node (`module.exports`).

**Optimized (v2) models.** `SVGIcon` accepts a v2 icon directly when it
can see the loop table: pass `opts.model` (the whole v2 model object) or
`opts.loops` + `opts.quant` (default 10). A v2 icon rendered without a
table throws a `TypeError` naming the fix. For whole-model use,
`TopoRenderer.decodeModel(model)` restores the v1 shape (fresh object,
version 1, no loop table); v1 input passes through unchanged, so it is
safe to call on either format. `decodeIcon(icon, loops, quant)`,
`decodeMaster`, and `decodeColoring` do the same per icon/master/coloring.
The demo decodes on load, so everything downstream works on one shape.
Detection is by shape (integer loop references + `version: 2`), not by a
flag, and v1 behavior is unchanged — verified by 444 v1-vs-v2 checks in
`topology/qa_opt.js` (see Validation).

### Pipeline order

1. **Select master / coloring.** `duotone` resolves its coloring's `base`
   master (default `outline`); a missing variant falls back to outline
   with a warning.
2. **Weight** — offset every loop (outer loops +δ, hole loops −δ) by
   `weight` plus the `delta_predicted_u` size compensation when size < 24,
   clamped hard to 0.98 × `delta_max_u` and to `delta_vis_u` when
   size ≤ 16. Negative delta is floored at −1u, with an erosion guard that
   backs off if >80% of the ink would vanish. The offsetter is a
   miter-join polygon offsetter with spur-removal cleanup and stepped
   offsetting (≤0.25u/step); on failure it halves δ toward 0 (≤6 tries)
   and reports the applied delta. Masters with `critical: null` skip
   weight/size transforms entirely, render the full master, matrix still
   applies, with a warning.
3. **opsz** — features below their death size at the requested size are
   omitted (dead holes/islands). Gap/notch deaths are *reported* in
   warnings but NOT applied: collapsing a gap needs a boolean merge the
   dependency-free renderer does not have.
4. **Matrix** — the optional affine matrix `[a, b, c, d, e, f]` applies
   after weight/size. Any invertible affine matrix is topology-preserving
   (holes stay holes, surfaces stay surfaces), so it slots in without
   changing the structure. Degenerate matrices (|det| < 1e-6) throw
   `RangeError` — rejected, not clamped.
5. **Emit** — one `<path>` per color layer, wash under ink. Ink uses
   `fill-rule="evenodd"` (correct for nested surfaces/holes). The **wash
   layer is a union, not a nesting**: washed hole voids + plate/closure
   wash geometry are combined into a single wash path with
   `fill-rule="nonzero"` and all loops normalized to the same winding.
   Under `evenodd`, an overlap between a plate and a washed hole would
   punch a gap in the wash — and 76 Phosphor icons carry both washed-hole
   bits and `wash_geometry` (e.g. `at`: the hole and plate loops wind
   opposite ways in the model data, so the normalization is load-bearing).
   Wash geometry gets the matrix only: it is designer-drawn wash, not
   ink, so weight offset does not apply to it, and opsz deaths do not
   remove it. Wash uses the transformed (offset) hole loops, so the wash
   tracks the weight.

The return value reports everything the caller needs to explain the
render: requested vs applied delta, the cap reason, opsz deaths, and all
fallbacks/clamps in `warnings`.

## Theming contract

Cindy's framing: "The outcome is we can have themeable icons where Svg
icon has clear theme targets." The component's props ARE the theme
targets: a theme is a set of values for `SVGIcon`'s props, resolved per
icon at render time. Nothing else is themeable in v1.

### The targets

| Target | Type | Range / default | What it changes |
|---|---|---|---|
| `variant` | string | `outline` \| `filled` \| `duotone` \| any shipped variant; default `outline` | Which master (or coloring) renders. Discrete — no interpolation between variants. |
| `weight` | number (u) | −1..+1; default 0 | Polygon offset of every loop (outer loops +δ, holes −δ). Clamped by the per-master critical caps; inert on `critical: null` masters (all filled masters in v1). |
| `size` | number (px) | > 0; default 24 | Drives the opsz death schedule and the sub-24 size-compensation delta; also the SVG `width`/`height` attributes. |
| `ink` | CSS color | default `currentColor` | Fill of the ink layer — every surface, one color in v1. The default follows the surrounding text color, including forced-colors mode. |
| `wash` | CSS color | default `#2563eb` | Fill of the wash layer. Visible only under `duotone`. |
| `washOpacity` | number | 0..1; default 0.45 | Opacity of the wash layer. |
| `roundness` | number | 0..1; default = the master's authored value (`axes.roundness`, 0.5 "as drawn") | GR10 theme axis, set from the `--icon-roundness` token (`TopoRenderer.roundnessFromCSS(getComputedStyle(el).getPropertyValue('--icon-roundness'))`). Sharper selects the designer's sharp anchor (`master.anchors`, `axes: {roundness: 0}`) or blends toward it; with no anchor the master renders unchanged and `roundFlag` says it needs one. Rounder fillets hard corners. Dots and parts tagged `round: false` or `role: 'protected'` never change. A no-op at the authored value. Blends need `animator.js` loaded. |
| `transform` | `[a,b,c,d,e,f]` \| null | default null (identity) | Affine matrix applied after weight/size: rotate, scale, skew, translate. Degenerate matrices (\|det\| < 1e-6) are rejected, not clamped. |

### Region-level color targets — what a theme can and cannot recolor

Regions — surfaces + holes — are the colorable units (DUOTONE.md §7).
The split between data and theme is the load-bearing line:

- **Wash selection is data, baked per icon.** Which holes wash (one bit
  per hole, or one color index per hole for N colors) and which wash
  mode applies (`hole-wash` / `plate` / `implied-closure` /
  `new-region` / `mixed`) is stored in the icon's duotone coloring. A
  theme cannot choose which holes wash, cannot turn a hole-wash icon
  into a plate icon, and cannot wash an icon whose coloring washes
  nothing. (A hole-wash selection is per-hole bits over the base
  master's holes; plate/closure modes carry their own wash geometry —
  all of it designer-authored, none of it theme-settable.)
- **Colors are theme-settable.** A theme sets the ink color (all
  surfaces, one color in v1) and the wash color (all washed regions —
  hole voids and plate/closure geometry alike — one color in v1).
- **What v1 cannot do:** color surfaces individually (the format
  sketch reserves per-surface color indices, but the encoded format
  carries no per-surface color and the renderer emits a single ink
  layer), or assign different colors to different washed holes (the
  wash is one union path, one color). N-color splits (DUOTONE.md §7)
  need a format + renderer extension — see What's next.

### Mechanism: a theme object resolved to props

A theme is a plain object with the same shape as `SVGIcon`'s options
minus `icon`:

```js
const theme = {
  variant: 'duotone', weight: 0.5, size: 24, transform: null,
  colors: { ink: '#7c2d12', wash: '#f59e0b', washOpacity: 0.6 }
};
// per render: SVGIcon({ ...theme, icon }) — per-instance props
// override the theme, the theme overrides renderer defaults.
```

In a component system the theme object lives in a context/provider (or
a design-token object with an `iconVariant` key); the component
resolves it to props at render time. Why an object, not CSS:

- **Variant is not a CSS value.** No CSS property can select a geometry
  master. A theme switches variant by setting `theme.variant` (or
  `theme.iconVariant` in a wider token object); the component resolves
  it per icon — an icon that does not ship the theme's variant falls
  back to outline, with a warning, exactly as the renderer already
  does. The theme never needs to know per-icon availability.
- **Weight and size are data transforms, not paint.** They drive the
  offsetter and the opsz schedule inside the pipeline; CSS has no
  channel for them. `transform` is likewise a pipeline input, not a
  style.
- **Only the colors are CSS-expressible.** `ink` and `wash` can flow
  from `currentColor` or `var(--icon-ink)` / `var(--icon-wash)` — a
  wrapper may read computed custom properties and pass them as the
  `colors` prop. `washOpacity` is a number the renderer bakes into
  `fill-opacity`; a theme sets it as a prop (a wrapper could read it
  from a custom property too, but the prop is canonical). The theme
  object is the single source of truth either way: CSS is a transport
  for the two colors, not a second theme system.

Resolution order, most specific wins: per-instance props → theme →
renderer defaults (`currentColor` / `#2563eb` / 0.45). A theme change is
instant — it re-renders with new props; it is not an animation (the
animator morphs icon/variant switches, not theme switches).

When would a theme use `transform`? Rarely — identity is the default.
A condensed theme could set scaleX < 1 across all icons; a playful
theme could add a small rotation. Because the matrix applies after
weight/size and is topology-preserving, a theme transform composes
with everything else. Per-instance transforms (a rotated arrow, a
mirrored icon) stay per-instance props, not theme values.

### Worked example — the demo's two themes

```js
const THEMES = {
  feather: { // light theme: thin outline, cool colors
    variant: 'outline', weight: -0.35, size: 24, transform: null,
    colors: { ink: '#475569', wash: '#3b82f6', washOpacity: 0.35 }
  },
  bold: { // heavy / high-contrast theme: duotone, heavy weight, warm colors
    variant: 'duotone', weight: 0.5, size: 24, transform: null,
    colors: { ink: '#7c2d12', wash: '#f59e0b', washOpacity: 0.6 }
  }
};
```

`bold` uses `duotone`, not `filled`, deliberately: filled masters are
`critical: null` in v1, so weight and opsz are inert on them and a
`weight: 0.5` theme value would silently do nothing (the renderer
reports it in warnings). Duotone's base is the outline master, which
carries critical data, so every target in the `bold` theme actually
applies. Once critical values exist for filled masters (see What's
next), a `filled` heavy theme becomes honest too.

The demo (`renderer-demo.html`) applies these themes through this
mechanism — `applyTheme(name)` copies the theme object's fields into
the component props and re-renders; picking a theme resets all
controls to the theme's values, and any manual control change after
that marks the theme "custom" (per-instance props overriding the
theme). `#theme=feather|bold` in the URL hash applies a theme on load.

## Animator — `topology/animator.js`

```js
TopoAnimator.prepareMorph(masterA, masterB) // → plan (cached per pair)
TopoAnimator.frameAt(plan, t)               // → interpolated master
TopoAnimator.morphFrame(masterA, masterB, t)// → interpolated master
TopoAnimator.animateSwitch(from, to, {duration=600, onFrame, onDone, easing})
                                            // → {cancel(), plan}
TopoAnimator.switchFrame(a, b, t, keyT=0.5) // → tear treatment
```

**Same signature** (same surface/hole counts): pure node interpolation.
Loop pairs are aligned by the approach from the demo morph code — winding
match (flip B if signed areas disagree), top-center start, shared node
count from curvature with corner-preserving resample (error < 0.05u),
cyclic best-shift minimizing squared travel. Surfaces are matched by a
mixed-cost greedy assignment (landed 2026-11-24; see
`topology/animator-pairing-test.md`): per-pair cost
`|log(areaA / areaB)| + 2 * (centroid distance / 24)
+ 0.5 * |holesA - holesB|`, lowest cost first, unpaired surfaces becoming
the fade events below. Position does the work; area and hole count are
tiebreakers. (Before 2026-11-24 the match was a holes-desc, area-desc
rank sort, which scrambled repeated elements — dashes, rays, dots — by
pairing them in discovery order.) Holes are matched by centroid. Endpoints are exact (t=0/t=1
deviation 0.000000). Per-frame calls are ~0.03ms after the one-time
`prepareMorph` (up to ~80ms for a complex pair, e.g. eye outline→filled).

**Even node spacing** (landed 2026-11-24): the corner-preserving resample
(`resampleClosedCorners`) now allocates nodes per corner-to-corner run by
largest remainder against the ideal interval counts
`m[j] = n * runLen[j] / total`, and refuses an extra interval when it
would push a run's gap below 0.75x the nominal step. The old rule gave
each run `1 + floor((n - k) * runLen / total)` nodes, which over-allocated
short runs by ~1 interval — a run 1.18 steps long got 2 nodes, so its gaps
were 0.59x the nominal step (album hole 0: min gap 0.18u vs 0.32u typical;
armchair hole 0: 0.26u vs 0.38u). After the fix the worst measured hole
loop is 0.83x the nominal step (amphora hole 0: 0.40u vs 0.48u; album
hole 0 now 0.36u vs 0.41u, armchair hole 0 now 0.34u vs 0.37u); outer loops were already even
(CV ≤ 0.03) and are unchanged. The only sub-0.75x gaps left anywhere in
the corpus are corner-to-corner runs shorter than 0.75x the step
themselves — geometrically forced, since a node sits exactly on each
corner. Node counts did not inflate: across the sampled morph pairs
`chooseN` totals fell 1456 → 1360 nodes (two loops up one candidate,
two down). The same allocation lives in four copies that must stay in
sync — `animator.js`, `v3-decoder.js`, `src/topology.py`, and the
encoder's `_resample_closed_corners_fast` in `encode_model.py` (all four
verified to return identical allocations on 573 real cases). The rotation
to the start point has a matching tie-break in all four: on symmetric
loops the top-center start sits exactly midway between two samples, and
the last-ulp float noise in the start arclength differs between the JS
and Python decoders, so a plain argmin flipped the rotation between them
(life-buoy outline loops 3 and 5, lock outline loop 2 — up to 1.18u of
pure-rotation crosscheck deviation, same point set). Near-ties within
1e-9u of the minimum distance now resolve to the smallest sampled index,
which is identical in both decoders; `qa_v3.js` is back to 418/418.

**Different signatures**: keyframed discrete events, never a broken
interpolation. Extra holes in A die (collapse to their centroid over
t∈[0, 0.3]); extra holes in B are born (t∈[0.7, 1]); extra surfaces scale
from their centroid and fade in (morph frames carry per-surface `opacity`,
which the renderer emits as separate paths with `fill-opacity`). Variant
switching (outline ↔ filled) uses the same events — heart outline→filled
is a single hole-death.

**Tears**: a tear is a boolean operation and this dependency-free animator
has no boolean engine, so it cannot compute a slit. The supported tear
rendering is `switchFrame` + a crossfade around the keyframe, labeled
honestly as not a computed slit. A computed slit needs a boolean engine
(see What's next).

Morph frames are masters with `critical: null`, so weight/size transforms
do not apply mid-morph; the matrix still does. Duotone morphs interpolate
the geometry and switch the wash discretely at the keyframe.

## The demo — `topology/renderer-demo.html`

Works from `file://`, no fetch. Set switcher (Sample / Lucide / Heroicons
/ Phosphor), searchable icon picker, variant switcher
(unshipped variants disabled — including `solid-mini` on non-Heroicons
sets), variant thumbnail strip (shows every variant the icon ships),
size slider 8–64px, weight slider −1..+1u, rotate/scaleX/scaleY transform
controls with matrix readout, ink/wash color + wash-opacity controls,
animate toggle + duration, full readout (signature, requested vs applied
delta, cap reason, opsz deaths, warnings), and a morph lab (A/B pickers,
variant incl. `solid-mini`, morph/switch mode, t scrubber, Play, plan +
events readout). Theme switcher (Feather / Bold — theme objects applied
as props per the theming contract above; picking a theme resets all
controls, any manual tweak after that marks the theme custom). URL-hash
state:
`#set=phosphor&icon=at&variant=duotone&weight=0.5&size=16&rot=30&theme=bold…`.

**Subset loading.** Opened as a single file (`file://`), the demo cannot
reliably load the multi-MB full models (the 2.8 MB v2 Lucide file is far
smaller than the 16 MB v1 file but still large for the viewer), so each
set button loads a small treeshaken v2 subset instead (Lucide 62 of
2,410 icons in 74 KB, Phosphor 42 of 1,512 in 46 KB, Heroicons 41 of 324
in 63 KB — see Treeshaking below); the status line says plainly that it
is a subset and that serving the folder over HTTP loads the full set.
Served over HTTP the buttons load the full v2 models (Lucide's 2,410
icons in ~1.4s). All models the demo loads are v2; each is decoded to v1
shape on load (`findModel` → `TopoRenderer.decodeModel`), and the subset
provenance block is re-attached after decoding so the status line can
read it. A load failure reports that the file could not be fetched (with
the likely cause), never "not built yet" — the files are built and on
disk.

## Treeshaking — `topology/treeshake.py`

The full models carry every icon in the set; an app uses a fraction.
`treeshake.py` is the build step that emits a subset model in the same
format (same envelope, same icon shape, same renderer) containing only
the icons — and variants — actually in use:

```
# Manifest: icon names -> "all" or a variant list
python3 topology/treeshake.py --model topology/model/lucide-model-opt.json \
    --manifest topology/subsets/lucide-demo.json \
    --out topology/model/lucide-subset.json --js

# Or scan a source tree for <SVGIcon icon="..." ...> /
# model.icons.<name> references
python3 topology/treeshake.py --model topology/model/lucide-model-opt.json \
    --scan src/ --out topology/model/app-icons.json --js
```

Subset from the optimized v2 model (v1 models work too — the loop-table
step is simply skipped). Rules: a requested duotone coloring also keeps
its base master (a duotone cannot render without it); unknown icon names
are reported and skipped, never fatal; the subset records its provenance
in a top-level `subset` block (source set, full icon count,
requested/included counts, and for v2 the loop-table counts). For v2 the
shared loop table is filtered to the entries the kept icons reference
(surfaces, holes, and `wash_geometry`), with indices remapped — a subset
ships only its own loops, never the full table. The `--js` wrapper
registers under the source set name, so a subset is a drop-in
replacement for the full model in the demo.

### Variant-aware scanning

The scanner reads the `variant` prop from each usage it finds, not just
the icon name:

| Usage form | What the scanner does |
|---|---|
| `variant="duotone"` | Literal — kept. |
| `variant={"duotone"}` | Literal inside braces — kept. |
| `variant={CARD_VARIANT}` with `const CARD_VARIANT = "filled"` | Variable traced to its string-literal assignment (across files) — kept. |
| `<SVGIcon {...theme} icon="heart" />` / `SVGIcon({...theme, icon})` | Theme spread — the theme object's `variant:` key applies to that icon. Also handles theme maps (`{...THEMES.bold}`). |
| No variant anywhere on an icon | Keeps **outline only** — never "all" by default. |
| `variant={x ? "filled" : "outline"}` / `variant={props.variant}` | Not statically resolvable — warning + outline default. |
| `variant={SOME_VAR}` where `SOME_VAR` isn't a traced literal | Warning + outline default. |
| `model.icons.heart` (bare reference) | No variant information — outline default + warning. |
| `<SVGIcon icon={name} />` (non-literal icon) | Icon itself unknowable — warning, usage skipped. |

Resolution order per usage mirrors the theming contract: an explicit
variant prop wins over a theme spread, which wins over the renderer
default (outline). If none of the requested variants ship for an icon
(e.g. asking for `filled` on an outline-only icon), the subset keeps
all its variants and says so, rather than shipping a variant-less icon
that cannot render.

**Theme rule, and its limits.** A theme object can set the variant, so
a usage with no variant prop may still render duotone via its theme.
The scanner finds theme objects (any object literal — or nested
theme-map entry — carrying a string `variant:` key) and applies the
variant to the icons whose usages spread that theme. What it cannot
see: a theme applied through a provider/context to a whole subtree
(no spread at the usage site), a theme chosen dynamically at runtime
(`theme={isDark ? dark : light}`), or a theme defined outside the
scanned sources. When a theme variant is detected but no usage spreads
that theme, the CLI warns and names the theme — the icon set it
applies to is unknowable statically, so those icons + variants must be
declared in the manifest. The manifest is the escape hatch for every
case the scanner warns about: anything warned is listed in the
subset's provenance block (`scan_warnings`, `scan_defaulted_outline`)
so the build log shows what was guessed.

**Duotone drop, verified.** Dropping an unused duotone entry also
drops its wash-geometry loops from the filtered v2 table: on Phosphor
(389 icons carry `wash_geometry`), a 3-icon subset with duotone keeps
11 loops including all 3 wash loops; the same 3 icons outline-only
keep 8 loops with 0 wash entries and 0 duotone entries. On Lucide the
duotone entries are hole-wash with `wash_geometry: null`, so dropping
one costs only the coloring record (~141 B raw / ~37 B gzip each) and
no loops.

**Fixtures.** `subsets/fixtures/app/` exercises every scanner form
(plus the warning cases) and `subsets/fixtures/app20/` renders the
20-icon demo set; scanning the latter reproduces the
`app-20-duotone3.json` manifest subset exactly (icons + loop table
identical, modulo the provenance block).

Demo numbers (v2): a realistic 20-icon app set (outline + filled,
`subsets/app-20.json`) treeshakes from 2.78 MB to 19.8 KB raw (0.7%),
5.2 KB gzipped (1.1% of the full v2 model's 465 KB gzip) — 78 of 8,594
loop-table entries. Against the equivalent SVG files for the same 20
icons × outline+filled (34 files — 6 icons have no filled SVG — 14.9 KB
raw, 9.5 KB gzip), the v2 subset wins gzipped (0.54×) and still loses
raw (1.33×): the loop table + critical blocks cost real bytes over the
raw drawings, and gzip is what closes the gap. The variant-aware
defaults move the number further: the same 20 icons outline-only
(`subsets/app-20-outline.json`) are 14.2 KB raw / 3.8 KB gzip
(51 loops), and outline + duotone on 3 of them
(`subsets/app-20-duotone3.json`) are 14.6 KB raw / 3.9 KB gzip
(51 loops) — duotone on 3 icons costs +423 B raw / +112 B gzip over
outline-only, against +1,396 B gzip for filled on 14. The demo subsets
(all variants): Lucide 62 icons 74 KB raw / 16 KB gzip (303 loops),
Phosphor 42 icons 45 KB / 11 KB (212 loops), Heroicons 41 icons
63 KB / 16 KB (304 loops). All subset renders validate: 868/868
variant renders across the four demo subsets (both the `decodeModel`
path and the direct `SVGIcon` + `opts.model` path) pass with zero
errors and zero bad loop references; the only warnings are the
expected "no critical data" notes on `critical: null` masters rendered
at nonzero weight. The new variant-aware subsets validate separately
(`node topology/validate_subset.js`): 200/200 renders across the
outline-only, duotone-3, fixture-scan, and both Phosphor subsets, 0
errors. Size vs N for all three approaches is in SIZE.md ("Size vs N —
the treeshaking curve").

## Size comparison — the compactness proof

Cindy's claim, two-sided: **"With more capabilities than regular SVG
or font icons for smaller size."** The full proof — methodology, lever
attribution, fidelity re-validation, and the evidenced capability table
— is `topology/SIZE.md`; this section carries the headline numbers.
Every number here is a fresh measurement from the shipped models (both
v1 and v2 are post-fix: the models were built with the encoder's
fixed-flatten copy). TOPOLOGY.md §12's size/perf figures were computed
through the old buggy flatten and are upper bounds, not current — they
are not cited as current anywhere here. All byte counts are `gzip -9`
(Python `gzip.compress`, level 9) unless labeled raw.

**Headline (Lucide, gzip bytes/icon, mean).** Per-icon model cost is
*standalone* — the icon plus the loop-table entries it references,
gzipped alone (the pessimistic per-icon cost; a true subset sharing one
table does better):

| Comparison | v1 model | v2 model | SVG files | v2 vs SVG |
|---|---|---|---|---|
| (i) One outline master vs one SVG | 1,443 | 426 | 292 | **1.46× — still loses** |
| (ii) All variants vs all variant SVGs | 2,356 | 741 | 989 | **0.75× — wins** |
| (iii) 3 weights × 2 sizes × 3 variants as files | 2,356 | 741 | 5,932 | **0.12× — wins 8×** |

Same pattern on Phosphor ((i) 1.08×, (ii) 0.71×, (iii) 0.12×) and
Heroicons ((i) 1.11×, (ii) 0.70×, (iii) 0.12×). Comparison (iii) counts
18 discrete SVG files because weight is baked geometry for filled and
duotone icons (only stroked outlines vary weight with an attribute —
see the caveat in SIZE.md) and the small size is an opsz-optimized
variant, not a rescale. The model side is one icon: weight and opsz are
continuous axes, so no new assets are needed for *any* weight or size.

![Size comparison chart](renders/size-comparison.png)

**Whole-set delivery.** The whole Lucide set as one file: v2 is
**465 KB gzipped** (193 B/icon), down from 3.50 MB v1. The SVG sprite
bundle for the same coverage is 387 KB — the sprite still wins
whole-set delivery, by 1.20× (v1 lost it 9.0×). The variable WOFF2
(302 KB) covers one variant + a weight axis; the v2 model (1.54× that)
covers three variants + weight + opsz + morph + duotone coloring.
Stacking the three font files closest to the model's coverage (outline
+ filled + variable, 583 KB) costs more than the v2 model and still
lacks duotone, opsz, and morphing. Small-N subsetting is still the
font's: a 20-icon WOFF2 subset is 1,992 B vs the true v2 subset's
5,046 B — though the v2 subset already beats 20 single-variant SVG
files (5,773 B) while carrying every variant and both axes.

**Capability comparison — the "more capable" half** (condensed; the
full evidenced table is in SIZE.md):

| Capability | Model (v2) | Plain SVG files | Font icons (WOFF2) |
|---|---|---|---|
| Weight axis (continuous) | ✅ Any δ, capped by the critical block | ⚠️ Stroked outlines only | ⚠️ Variable font only |
| opsz axis (size-adaptive geometry) | ✅ Death schedule per master | ❌ | ❌ |
| Variant switching | ✅ One file, all variants | ⚠️ One file per variant | ❌ One font per variant |
| Per-hole / per-region coloring | ✅ Wash bits + stored wash geometry | ⚠️ Colors baked in | ❌ Single-color glyphs |
| Affine transform | ✅ | ✅ | ✅ |
| Morphing between icons | ✅ Same-signature interpolation + keyframed events | ❌ | ❌ |
| Theme targets | ✅ Ink/wash are render parameters | ⚠️ `currentColor`, one color | ⚠️ `currentColor`, one color |
| Runtime-computed variants | ✅ Any weight × size × variant, no new assets | ❌ | ⚠️ Weight only, variable font |

**Verdict.** "Smaller size" is true at every coverage beyond one
master — variants (0.70–0.75×), weights/sizes (0.12×), shared-table
subsets — and false for one master (1.08–1.46×), the whole-set sprite
(1.20×), and per-glyph WOFF2 (193 vs 65 B). "More capabilities" is
true across the board: weight, opsz, variant switching, per-region
coloring, morphing, and runtime-computed variants are all things the
model does that neither SVG files nor font icons do.

**Fidelity cost of the optimization.** XOR roughly doubles (Lucide mean
1.38 → 2.23 u²) but max deviation stays sub-pixel (0.13–0.15u =
0.5–0.6px at 96px, 0.13–0.15px at 24px), and the worst-XOR icons are
visually identical to their originals at 96px (`renders/opt-qa.png`).
All masters re-validated with the encoder's own method: 4,220/4,220
Lucide, 3,024/3,024 Phosphor, 972/972 Heroicons, 389/389 wash. Closing
comparison (i) entirely needs true control-point storage — a re-encode
from the SVG sources, since Bézier data is not recoverable from
resampled polygons (see What's next).

## Validation

### Encoder round-trip fidelity (XOR area, u², vs the original union)

| Set | Masters | Mean | Median | p90 | Max | Rel max |
|---|---|---|---|---|---|---|
| Lucide | 4,220/4,220 | 1.382 | 1.204 | 2.265 | 5.517 (target:outline) | 0.0283 |
| Phosphor | 3,024/3,024 | 1.226 | 1.011 | 2.422 | 5.424 (spiral:outline) | 0.0412 |
| Heroicons | 972/972 | 1.225 | 1.036 | 2.385 | 5.321 (document-currency-dollar:filled) | 0.0316 |

Wash geometry: 389/389 ok, mean 0.417, max 2.360, rel max 0.0257. Max
resample deviation per loop: 0.0874u (Lucide), 0.1306u (Phosphor),
0.0819u (Heroicons) — all at the n=256 cap, all sub-pixel at 96px. Zero
encode failures, zero validation failures across 8,216 masters + 389 wash
geometries. Visual spot-check (worst 5 per set + dedicated rows, original
beside rebuild at 96px): all visually identical.

**Calibration note — judge fidelity by max deviation + visual check, not
XOR-to-zero.** XOR of a few u² is expected at 0.05u tolerance: XOR area ≈
deviation × perimeter. Even a dense rebuild with no resampling shows XOR
of several u² on curvy icons (one-sided chord error). The encoder
arbitrates suspicious measurements with point sampling (see Findings).

### Renderer offset vs pathops (Python `src/convert.py offset_path`)

Miter-join: exact (0.000u Hausdorff, 0.00% area) at normal deltas (−0.5,
0.25, 0.5) on all 5 sample icons. Round-join: ≤0.15u Hausdorff, ≤0.08%
area (join-style difference; worst case aperture at −0.5: −2.07% area,
0.64u). At topology caps after the stepping fix: worst Hausdorff 0.59u
(aperture), 0.47u (heart); area ≤0.10%. Residual concave-corner trimming
up to ~0.39u at δ=1.0, sub-pixel at 24px. Out-of-contract case: eye at
δ=1.0 (above its 0.999 cap) — pathops merges the pupil into the ring, the
JS offsetter keeps them separate (no boolean union); the renderer caps at
0.979u so this never ships.

### Morph quality

Home↔lock and heart↔lock interpolate cleanly with no spin; heart/eye
outline→filled hole deaths read correctly; aperture outline→filled is an
honest dissolve (7 hole deaths + surfaces fading in); heart→eye cross-icon
morph is clean with the pupil fading in at t=0.85. Endpoints exact.

### Integration API QA (28 checks, node, against the full models)

All pass: per-set counts; Phosphor `at`/`binary`/`check`/`circle`/`bridge`
duotone wash (single wash path, `nonzero`, uniform winding, no warnings);
the `at` overlap proof (washed-hole centroid inside the plate loop; raw
model loops wind opposite, so the normalization is load-bearing); Lucide
eye duotone (pupil only); sample eye filled (fixed flatten); heart weight
+0.5 (delta applied, not capped); Heroicons academic-cap filled /
solid-mini / outline; solid-mini and unknown variants on Lucide icons
(fall back to outline + warning, no throw); morph heart→eye and heart
outline→filled at t=0.5 (render, no NaN, hole-death event present);
rotated duotone; degenerate matrix rejected.

### Optimized-format (v2) QA (444 checks, node, `topology/qa_opt.js`)

All pass: structural equality of `decodeModel(v2)` vs v1 on every icon,
variant, surface/hole count, depth, critical scalar, death entry, and
coloring field across all four sets (8,226 masters + 3,117 colorings);
25 behavioral render cases with warnings/delta/caps/dead-features equal
between v1 and v2, emitted loop-area sums within 2%, bounding boxes
within 0.2u (cases include Phosphor wash union, rotated duotone, heart
weight ±0.5, eye weight +1 cap, size-8 opsz, Heroicons solid-mini,
unknown-variant fallbacks); 3 morphs with same signatures and keyframed
events, frames rendering with no NaN at t = 0 / 0.5 / 1. Visual QA
(`renders/opt-qa.png`, 25 rows at 96px): v1 vs v2 identical across
duotone, weight, opsz, and morph rows; worst-XOR original-vs-v2 rows
identical. Parse time (Node, this machine): Lucide v2 parses + decodes
in 913 ms vs v1's 2,912 ms parse alone.

### Visual QA (headless Chromium)

`topology/renders/renderer-qa/`:

- `full-api-qa.png` — large renders: Phosphor `at`/`check`/`binary`/
  `circle` duotone (wash union correct, no gaps, no double opacity),
  Lucide eye filled (fixed flatten, no bulge), Heroicons academic-cap
  solid-mini vs filled, morph heart→eye t=0.5, morph heart
  outline→filled t=0.5.
- `full-lucide-heart-duotone.png` — "lucide: 2410 icons loaded", heart
  duotone, morph lab heart → a-arrow-down.
- `full-phosphor-at-duotone.png` — "phosphor: 1512 icons loaded", `at`
  duotone with continuous wash, solid-mini correctly disabled.
- `full-phosphor-check-duotone.png` — plate wash behind the check.
- `full-heroicons-academic-solidmini.png` — "heroicons: 324 icons
  loaded", solid-mini selected, 4-thumb strip with duotone marked
  "(not shipped)".
- Theme QA: `theme-feather-mobile.png`, `theme-bold-mobile.png`
  (390px, stage-first), `theme-feather-desktop.png`,
  `theme-bold-desktop.png` (1280px) — heart under both themes; Feather
  is a thin cool-slate outline, Bold a heavy warm duotone with amber
  wash; theme buttons highlighted, controls reset to the theme's
  values.
- v2 demo QA: `demo-v2-subset-desktop.png` (file://, "lucide: 62 of
  2410 icons loaded (subset…)", duotone heart + variant thumbnails +
  morph lab), `demo-v2-subset-mobile.png` (390px full page, no
  overflow/clipping), `demo-v2-subset-bold.png` (Bold theme on the v2
  subset — warm ink, amber wash, weight +0.50u, no theme regression),
  `demo-v2-full-http.png` (HTTP, "lucide: 2410 icons loaded", full
  picker, loaded in 1.4s).
- Earlier sample-model QA: `qa1-variants.png`, `qa2-morph.png`,
  `qa3-offset-compare.png`, `demo-default.png`, `demo-exercised.png`,
  `demo-missing-set.png`.

## Per-set sections

### Lucide — 2,410 icons

Outline 2,410 (from `lucide-static` 1.77.0), filled 1,810 (from
`lucide-extended-static`, Lucide 1.73.0), duotone 1,602 (from
`topology/duotone-mapping.json`). Duotone modes: hole-wash 1,596, mixed
5, new-region 1. Critical merged from `dist/topology.json` on outline
masters only. Stroke width 2u, baked into the geometry. Fidelity: mean
XOR 1.382u², max 5.517u² (target:outline), rel max 0.0283. Format stretch:
none — the format was designed against Lucide. Known format loss: partial
holes (coverage 0.05–0.9 → bits false): nut (0.1644/0.662), webcam
(0.0571) — the wash bit is all-or-nothing, so a partially washed hole
renders unwashed.

### Phosphor — 1,512 icons

Outline/filled 1,512 each, duotone 1,510 (`cell-signal-none`,
`wifi-none` have no duotone variant), from `@phosphor-icons/core` 2.1.1
(regular/fill/duotone). Duotone modes: hole-wash 1,121, plate 219,
implied-closure 115, new-region 27, mixed 28. Wash geometry extracted for
all 389 new-region/mixed colorings. Fidelity: mean XOR 1.226u², max
5.424u² (spiral:outline), rel max 0.0412. Format stretches, all
accommodated: 256-grid normalized to 24-space at 0.09375×; plate/closure
wash modes needed stored wash geometry (the format's `wash_geometry`
field, which Lucide never exercises); 76 icons carry both washed-hole
bits and `wash_geometry`, which is what forced the wash-union rule in the
renderer (single path, `nonzero`, uniform winding). `line_xor_rel` > 0.01
on 99 icons (a redrawn duotone line); the renderer uses the base line for
v1 and the value is recorded on the coloring. Known format loss: partial
holes — baseball (0.334), chalkboard (0.5814), chalkboard-teacher
(0.3824). Decompose fallback (nudge/boolean) used on
graduation-cap:filled and hand-withdraw:filled (shared-vertex contours).
No critical data exists for Phosphor, so all Phosphor masters have
`critical: null` — weight/size transforms are inert on Phosphor until
critical values are computed for the set.

### Heroicons — 324 icons

Outline/filled/solid-mini 324 each, from heroicons 2.2.0 (24/outline,
24/solid, 20/solid). No duotone. Fidelity: mean XOR 1.225u², max
5.321u² (document-currency-dollar:filled), rel max 0.0316. Format
stretches: the mini solid variant is a 20×20 grid, normalized to
24-space at 1.2× and encoded as a fourth variant, `solid-mini` — which is
what forced the renderer's variant generalization (no whitelist; any
shipped variant renders as a plain master). Stroke width 1.5u, baked
into the geometry. Decompose fallback used on
square-3-stack-3d:outline, arrow-down-on-square-stack:filled (boolean),
gift:filled (nudge). All masters `critical: null`.

## Findings from the build

### 1. `flatten_contour` closing-cubic bug (fixed locally, not upstream)

`src/topology.py` `flatten_contour` hardcodes the closing segment's type
as `"qcurve"`, so any contour whose closing segment is **cubic** is
flattened as two quadratics through the controls' implied midpoint — a
wrong curve bulging outward by up to ~0.95u (Phosphor circle: flattened
points reached r=10.70 vs true r=9.75). The encoder could not edit
`src/topology.py` (task constraint), so it carries `flatten_contour_fixed`
— an otherwise identical copy with the one-line fix (closing type = the
start point's own point-pen type; `SegmentToPointPen.closePath` semantics
verified against the fontTools source). Proof: circle r_max 10.70 →
9.75, shoelace area −305.14 → −298.21 (true −298.65). All three models
were built with the fixed flatten (and shrank vs the buggy run: lucide
−59KB, phosphor −215KB, heroicons −48KB — true curves need fewer
resample points).

Consequences:

- The 5-icon **sample model was rebuilt** with the fixed flatten
  (`/tmp/regen_sample.py`, via the encoder's own `build_set`): 315
  geometry diffs vs the old sample, **zero structural** diffs, max
  coordinate change 0.93u (lock:filled outer, the bulge being removed).
  Only the 4 filled variants changed. The sample file also went from
  105KB to 26KB — that is formatting only (the original was
  pretty-printed; the encoder writes compact separators).
- The earlier **15.4u² eye-filled calibration figure was itself inflated
  by this bug** (eye-filled flat-vs-stored is 0.57u² post-fix).
- **Blast radius — flag, not fixed here.** The buggy `flatten_contour`
  is also used by `src/critical.py` (line 655, inside `critical_values`),
  `topology/build_demo_data.py` (morph demo data),
  `topology/build_constraints_data.py`, `topology/fill_rules.py`,
  `topology/analyze_phosphor.py`, `topology/demo_critical.py`, and the
  measurement/render scripts. The one-line fix should be applied to
  `src/topology.py` and the dependent datasets re-run; whether the
  published numbers that rest on them (critical values, the 96.8%
  cross-check, fill hit rates, constraints data) shift materially is an
  open question for the parent — the cross-check's agreement with the
  independent empirical probe suggests the effect on Lucide critical
  values is small, but it has not been re-measured post-fix.

  **Update (2026-11-24): the fix has now landed in `src/topology.py`
  and every dataset was re-run.** Everything published stands unchanged
  (cross-check 96.8%, constraints, gallery byte-identical), so the
  models' critical blocks — merged from the pre-fix `dist/topology.json`
  — stand as measured. One residual: TOPOLOGY.md §12's size/perf
  figures were computed through the old flatten and are upper bounds,
  not current; the size section above uses fresh measurements only.

### 2. pathops DIFFERENCE can return the area sum too

The two-DIFFERENCE workaround for the TOPOLOGY.md §14 XOR bug is not
bulletproof: DIFFERENCE returns the area sum for near-coincident shapes
as well (heroicons x-circle/backspace: flat-vs-stored 42.2u² while the
areas agree to 0.2u²; Phosphor circle: fixed flat-vs-curved DIFFERENCE
returns 427.8u² while sampling says 0.84 — the *closer* the shapes, the
likelier the failure, so both booleans can fail together and agree on the
wrong huge number). Validation now computes both booleans (flat +
curved) and arbitrates disagreements — or any XOR > 5u², or area
disagreement > 2u² — with point sampling (`sampled_xor_area`, 0.1u grid,
no booleans, unbiased). 95 icons were arbitrated (lucide 51, phosphor
20, heroicons 24; down from 657 pre-fix flags, most of which were the
flatten bug): worst boolean lies were circle-stack:filled (curved 277.61
→ sampled 3.76) and square-arrow-right-enter (curved 241.73 → sampled
~1.3); all sampled values ≤ 4.36u².

## What's next

- **Weight edge cases.** Erosion has no stored bound (−1u floor +
  80%-ink guard is heuristic). Gap/notch opsz deaths are reported, not
  applied; gap-merge under weight is unapplied — both need a boolean
  engine. A computed tear (slit) needs one too.
- **Per-surface / per-node transform sets.** The icon-level matrix is
  implemented; Cindy's earlier "attach a set of nodes to enable
  transformation" generalizes it: a transform set per surface, or per
  node, so parts of an icon can transform independently while the
  topology still composes. The matrix pipeline (weight/size → matrix →
  emit) already has the slot; the work is the data shape (which nodes a
  transform attaches to) and the UI.
- **Critical values for Phosphor and Heroicons.** Both sets are
  `critical: null`, so weight and opsz are inert on them. The
  `flatten_contour` fix has now landed upstream (2026-11-24), so
  computing their critical blocks is unblocked and unlocks the full
  pipeline for all three sets.
- **True control-point storage.** The v2 optimizer recovers most of
  control-point density from the resampled models (106.9 nodes per
  Lucide outline master vs ~88 pre-fix control points), but true
  Bézier control-point + flags storage needs a re-encode from the SVG
  sources — the control points are not recoverable from resampled
  polygons. That is the §12 "store compact, resample on demand"
  end-state, and the only remaining route to winning comparison (i)
  (one master vs one SVG file).
- **Partial-hole wash.** Coverage 0.05–0.9 currently rounds to "not
  washed" (6 known icons across Lucide/Phosphor). A coverage value per
  hole, or a partial wash region, would close the gap.
- **Redrawn duotone lines.** 99 Phosphor icons have `line_xor_rel` >
  0.01 — the duotone SVG redraws the line, and v1 renders the base line.
  Storing the redrawn line as a duotone-specific master is the fix if
  the difference ever matters visually.
- **`prepareMorph` latency.** Up to ~80ms once per pair (eye
  outline→filled). Fine for the demo's cached plans; a production UI
  morphing on hover would want it off the main thread or precomputed.
- **Demo polish.** The icon picker does not scroll to the selected icon
  on set/hash load (visible when the current icon sorts below the fold).
- **npm hygiene (flag).** `npm install heroicons` pruned the extraneous
  `@phosphor-icons/core` (restored 2.1.1 via `--no-save`). Any future
  bare `npm install` will prune it again — it should be added to
  `package.json` dependencies if the Phosphor pipeline must survive
  reinstalls.
- **Theme-driven N-color splits.** The theming contract limits a theme
  to one ink color + one wash color; DUOTONE.md §7's N-color splits
  (per-surface colors, per-hole wash color indices) need per-surface
  color attributes in the encoded format and a multi-layer emit path
  in the renderer.
- **Lucide's 6 non-hole-wash colorings** (5 mixed, 1 new-region) record
  the mode but carry no `wash_geometry`; extracting their wash regions
  (as was done for Phosphor) would complete the set.
