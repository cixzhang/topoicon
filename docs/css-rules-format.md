# CSS-keyed transformation rules in the icon file

**Status: direction for discussion. Nothing here is a decided API.**

## Who this helps

- **Icon authors** add a new variation or axis (on/off state, level, rounded corners) by shipping a new icon file. No new renderer code, no new package.
- **Product engineers** set one CSS custom property (`--icon-state: 1`) instead of swapping icon names. The value works with themes, container queries and transitions.
- **People using the product** get one shape that moves between states instead of a pop, motion that stops under reduced motion, and correct colours in forced-colours mode.

## The idea

An icon file carries its masters **and** a list of rules. A rule maps an axis to a geometry change. An axis is a CSS custom property with a declared range: built-in axes (`--icon-weight`, `--icon-fill`, `--icon-size` for optical size) and author axes (`--icon-state`, `--icon-level`, `--icon-rounded`). The renderer is a generic evaluator: it reads the axis values, applies the rules in a fixed order, and writes path data. A new axis is new data, not new code.

```js
// Illustrative shape only.
axes:  { state: { range: [0, 1], default: 0 } }
rules: [{ axis: 'state', kind: 'interpolate',
          keyframes: { 0: 'toggle-off', 1: 'toggle-on' } }]
```

## What a rule can express (a closed list)

1. **Interpolate** between authored keyframes. The build step aligns the keyframes, so each point has a partner (topoicon's resampled loops give this).
2. **Transform** a named part or point group by an amount proportional to the axis: move, scale or rotate about an anchor.
3. **Toggle a feature**: a part or hole exists only in a range of the axis. Birth and death use the animator's keyframed events.
4. **Swap discretely** to another master at a threshold. This is the rule for tears and other topology changes that cannot interpolate.
5. **Generate a modifier** from the base geometry: slash, badge slot, plus/minus/check overlay, each with a computed knockout.

Fixed order: variant master → author-axis rules → weight offset → optical size → grid fit.

**Anchors.** An *exact master* pins a set of axis values to an authored drawing that renders verbatim. Rules only fill the space between anchors. A *size-detail master* is an anchor on the optical-size axis (for example a 16 px drawing). Between size anchors the renderer uses the nearest anchor plus scale, and never blends across a topology change. This is the minimal-authoring goal: designers draw only the variant differences that cannot be derived, and only the size differences that are not just scale.

## Candidate author axes

The counts come from a production library of about 2,000 glyphs, each shipped as 10 files (outline and filled × 5 weights).

| Axis | Rule shape | What the authoring tool needs | Icons it could replace |
|---|---|---|---|
| Slash / "off" | modifier `slash`: angle, knockout one stroke wide | slash direction; warn where the slash crosses small detail | ~58 glyphs (~580 files), and the missing combinations |
| Badge slot + plus/minus/check/x/alert | modifier `badge`: slot corner and radius, auto knockout ring, grid-fitted glyph | one slot position per base icon | ≥64 glyphs (640 files) of 209 badge glyphs |
| Level / progress (battery, wifi, volume, signal, download) | `clip` of a named fill part by `--icon-level`, or feature toggles by range for bars | tag the fill part and its empty/full extents | ~80 glyphs into ~15 families (battery alone: 28) |
| Corner rounding (sharp ↔ rounded) | interpolate to a generated rounded keyframe, or a radius on tagged corners | tag corners; preview each weight | count pending (a theme axis over every glyph) |
| Colour roles (duotone, layers) | parts map to token roles: `fill: var(--icon-wash)` | assign each part a role | count pending |
| Per-part RTL mirroring | `mirror` on named parts under `:dir(rtl)` (the arrow, not the clock) | tag mirrorable parts | 105 directional glyphs are candidates |

## Pure CSS or a small runtime

Support checked November 2026. The prototype was tested only in Chrome 158.

| Need | Pure CSS? | How | Support |
|---|---|---|---|
| Select by axis value | yes | `@container style(--icon-state: 1)`; range form `>=` | style queries for custom properties: Chrome 111+, Safari 18+, Firefox 151+. Range form: works in Chrome 158; others not verified |
| Smooth change between shapes | yes, except Safari | `transition: d` between point-compatible `path()` values | CSS `d`: Chrome, Firefox 97+. Safari parses it but does not apply it, so keep a `d` attribute fallback |
| Typed, animatable axis numbers | yes | `@property --icon-level { syntax: "<number>" }` | Chrome 85+, Safari 16.4+, Firefox 128+ |
| Level fill, colour roles, part mirroring | yes | `clip-path: inset(calc(...))`, `fill: var(--role)`, `:dir(rtl)` with `transform` | broad |
| Any value on a continuous interpolation axis | **no** | `path()` cannot take `calc()`. The build writes stops (0, .25, … 1) and values snap to the nearest stop. A paused animation scrubbed by `animation-delay` shows static values, but in Chrome 158 it does not move while the axis transitions | runtime |
| Weight offset, grid fit, generated knockouts, Safari morphs | **no** | needs offsetting and boolean geometry | runtime, or precompute at build time |

Direction: **one rule format, two evaluators.** The build compiles rules to CSS where CSS can express them. The runtime evaluates the same rules for continuous values, computed geometry and the Safari gap. Both use the same order and the same 0.01-unit grid, so they draw the same shape.

## Safety and limits

- **Declarative only.** A closed list of rule kinds. Only linear maps of the axis value, no expressions, no scripts, no URLs. An unknown rule kind is skipped with a warning and the default master renders.
- **No injection.** Axis and part names must match `^[a-z][a-z0-9-]{0,31}$`; the compiler writes all CSS from data.
- **Caps**, rejected at build time: for example 8 author axes, 64 rules, 4,096 points per keyframe, 9 stops per axis (the prototype enforces the point and stop caps).
- **Deterministic.** Fixed rule order, values clamped to the declared range, fixed-precision output.
- **Accessibility.** Motion comes only from transitions, which `prefers-reduced-motion: reduce` turns off. Forced colours map every role to `CanvasText`. Icons stay `aria-hidden` by default; the host component names the state ("On"), because an axis value is not exposed to assistive tech.

## Authoring-tool split

The authoring tool writes rules, anchors and part tags. It checks point compatibility, previews every axis × weight × size, and shows the designer where a derivation fails, which is where an exact master is needed. The runtime and the CSS compiler only evaluate. They never infer intent.

## Prior art

- **OpenType variable fonts + `font-variation-settings`**: registered axes (`wght`, `opsz`), custom axes, masters with deltas. Interpolation only; topology changes need glyph substitution (our discrete swap).
- **Material Symbols**: `FILL`, `wght`, `GRAD`, `opsz` through a variable font. CSS-driven axes work at scale, but the axis set is fixed.
- **SF Symbols**: weights × scales from interpolated masters, rendering modes (our colour roles), variable value 0–1 (our level axis). Apple platforms only; slash is a separate symbol.
- **Lottie**: timelines and expressions. Very expressive, but it needs a large runtime and code-like expressions.
- **Rive state machines**: named number and boolean inputs drive blends. This is the closest to "axes as inputs", but it needs a WASM runtime.

Takeaway: the variable-font model for continuous axes, Rive-style named inputs, with CSS custom properties as the inputs and a closed rule list.

## Prototype

`topology/css-axis.js` and `topology/css-axis-demo.html`: Lucide `toggle-left` → `toggle-right` on `--icon-state`, 152 aligned points, 5 stops, no JavaScript on the page. Learned: stops plus `transition: d` move smoothly in Chrome; scrubbing does not; at large display sizes the resampled straight segments show facets, so big sizes need more points or curve fitting.
