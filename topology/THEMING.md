# THEMING — who picks an icon's style and variation

**Status: proposal, not decided.** This page states the open question in
issue #14, compares three API shapes, and recommends one. Cindy decides.

## The question

Within one theme, how does a callsite choose the style and variation of
an icon — variant (outline / filled / duotone / any named style), size,
weight — and which of those does the theme own?

Three people are involved:

- **Product engineer** (callsite): wants one obvious way to ask for "the
  filled one" or "a slightly heavier one here", and wants it to look right
  in every theme.
- **Theme author**: wants to set the defaults and the allowed range, so
  one theme looks consistent everywhere.
- **Designer / maintainer**: wants a small surface that does not grow a
  permanent API for one product's need.

## Who owns what (recommended split)

| Axis | Owner | Why |
|---|---|---|
| Variant name (`outline`, `filled`, `emphasis`, …) | Callsite picks from the theme's list | Meaning ("selected", "emphasis") belongs at the callsite; the theme decides what each name looks like. |
| Size name (`xsm`/`sm`/`md`/`lg`) | Callsite | Layout decides size. |
| Pixel size per size name | Theme | Density is a theme decision. |
| Weight | Theme (per variant name and per size) | Weight is how a theme reads; callsites setting raw weights drift apart. |
| Optical size compensation | Theme (per size) | Same reason; it must match the theme's type. |
| Ink color | Callsite context (`currentColor`) | Icons follow the text they sit in. |

## Three candidate shapes

### A. Theme-owned axes behind named variants (recommended)

The callsite passes a variant name and a size name. The theme maps each
name to a master plus continuous axes. `topology/theme-entries.js`
implements this as entry functions of `{size, variant}`.

```js
// Theme
createIconEntries({model,
  sizes: {xsm: {px: 12, weight: 0.15}, sm: {px: 16, weight: 0.1},
          md: {px: 20}, lg: {px: 24}},
  variants: {outline: {master: 'outline'}, filled: {master: 'filled'},
             emphasis: {master: 'outline', weight: 0.25}}});
// Callsite
<Icon icon="bell" size="sm" variant="emphasis" />
```

- Product engineer: one prop for style, one for size; the same code looks
  right in every theme. Cannot nudge weight by 0.05u — by design.
- Maintenance: no new public prop. In Astryx this matches the current
  `Icon` contract as written (one optional `variant`, theme-listed names,
  entries as pure functions of `{size, variant}`, unlisted variants render
  the default).
- Build: entries are pure, so a build step can enumerate every request
  and pre-render static SVG (`prerender`). Apps that never morph ship no
  renderer.
- Cost: a theme that wants a "heavier filled" must name it
  (`filled-emphasis`). Names multiply if a theme wants many combinations.

### B. A bounded `weight` prop on the callsite

The callsite may pass `weight` (for example −1..+1 steps); the theme sets
the default and clamps the range.

```js
<Icon icon="bell" size="sm" variant="filled" weight={1} />
```

- Product engineer: maximum control, and a direct match to type weight.
- Maintenance: a new permanent public axis. In Astryx it reopens the
  decision that rejected weight/appearance axes as product-specific.
  Every theme must define what `weight={1}` means.
- Risk: callsites hard-code weights that look wrong in other themes.

### C. CSS tokens and container style queries

A container sets `--icon-variant` / `--icon-weight` (or weight follows
`font-weight` by convention); `@container style(...)` picks a
pre-rendered layer (`topology/theme-container-demo.html`).

```css
.toolbar { container-type: style; --icon-weight: 1; }
@container style(--icon-weight: 1) { .ticon-w1 { display: inline } }
```

- Product engineer: zero props; icons follow their surroundings.
- Maintenance: no JS API, but every reachable combination is a DOM layer
  (bytes × number of layers), or the runtime reads computed style (not
  pure, no server rendering).
- Fit: style queries on custom properties are supported in Chromium and
  Safari; behavior elsewhere needs a fallback.

## The callsite: `<Icon icon={data} />`

Direction only, not a decided API.

```tsx
import bell from 'icons/bell.glyph';   // glyph data: masters + topology, tree-shakable
<Icon icon={bell} />                   // or icon="bell" through the IconRegistry
<Icon icon={bell} variant="filled" />  // the one callsite choice: a named variant
```

- `icon` accepts a registry name (string) or an imported glyph data object. A string goes through the IconRegistry. An object is imported directly, so bundlers drop unused glyphs.
- The theme owns the axes: `--icon-weight`, `--icon-roundness`, `--icon-fill`, `--icon-size` and `--icon-secondary` (CSS custom properties). A callsite does not pass weight or roundness; that keeps the shared API small.
- At build time, `enumerateRequests()` lists each theme's requests and the exporter pre-builds them as path strings: exact masters unchanged, generated variants reviewed. At render time the component only selects a path and sets colour (0.01 ms per icon). Morph frames run only while an icon animates.

### Typed axes on the callsite (GR15)

A glyph's type declares the continuous axes it accepts, so the props available on `Icon` come from the glyph:

```tsx
import battery from 'icons/battery.glyph';   // IconGlyph<{level: number}>
import bell from 'icons/bell.glyph';         // IconGlyph<{}>
<Icon icon={battery} level={0.6} />          // ok: sets --icon-level, labels "Battery 60%"
<Icon icon={bell} level={0.6} />             // type error: bell has no level axis
<Icon icon={charging ? battery : bell} />    // a union allows only axes both declare
```

Battery is one glyph with a `level` axis. The shipped steps are exact anchors inside it, not separate icons. String names (`icon="battery"`) keep axis typing through a typed `IconRegistry`. Plain JS ignores unknown axis props with a development warning. Types and tests: `types/glyph.d.ts`, `types/test/axes.test.ts`.

## Recommendation

**A.** It keeps the callsite to two words, gives the theme every
continuous axis, needs no new public prop in Astryx, and allows a
no-runtime build path. Add B later only if real callsites show a need
that named variants cannot express; C can be layered on top of A for
container-driven themes (the container sets the variant name).

## Calibration note

On a production set with five hand-drawn weights (300–700), one offset
per weight step fits every icon tested: 300 → −0.25u, 400 → −0.10u,
600 → +0.10…0.15u, 700 → +0.25u (pixel IoU 0.95–0.97 against the hand
masters). A theme can express a named weight scale with these values.
