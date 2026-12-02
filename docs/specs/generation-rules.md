# Generation rules

Status: **draft for review.** Each rule has an id (GR1 …). Code, tests and
the rules report cite these ids. A rule is implemented when its tests in
`test/rules/` pass; until then its tests are marked `todo`.

## Principles

- **Author only what is not derivable.** Designers author (a) variant
  differences the rules cannot derive (a filled shape that is not the
  outline with its holes filled, a meaningful hole, a different metaphor)
  and (b) size differences that are real detail changes, not scale.
  Everything else is generated.
- **Improve a rule before adding a master.** Every extra master is a
  signal that a rule is missing or wrong. A master is added only when no
  rule can produce the result.
- **Generate when authoring, not when rendering.** Rules run in the
  authoring and build tools. A human reviews a contact sheet, and the
  approved output ships as files. Runtime only selects, colors and
  tweens.
- **Masters are exact.** Where a master exists, the output is that
  master, unchanged.

## Vocabulary

- **Master**: an authored drawing for one coordinate (style, weight,
  size). Stored exactly.
- **Coordinate**: style (`outline`, `filled`, …), weight (100–900), size
  (px).
- **Surface / hole**: as in `TOPOLOGY.md` — a connected region of ink and
  the voids inside it.
- **Role**: what a rule may do to a surface. `grow` (follows weight),
  `protected` (never changes), `knockout(n)` (a void kept at least n
  strokes wide).
- **Coordinate** also includes roundness (0–1) when a theme sets it.
- **Flag**: a rule's request for a human decision. Flags are listed in
  the rules report and in the authoring tool.

## Rules

### GR1 — Exact masters

- **Intent / impact:** a designer's drawing ships unchanged; users see
  exactly what was drawn and approved.
- **Inputs:** the masters of an icon, each with its coordinate.
- **Behavior:** a request at a master's coordinate returns that master's
  source path data, with the same commands and number values. No offset,
  resampling or quantization is applied.
- **Invariants:** rendered pixels equal the source SVG's pixels in the
  same browser (0 differing pixels).
- **Exceptions / flags:** none. A transform requested by the caller
  (mirroring) wraps the master; it does not edit it.

- **Exception (12/01):** a master stored as a point delta (GR17) is near-exact: its outline within `deltaTolerance` (0.02u) of the drawing, by Cindy's decision on card 938941522520076.

#### GR1 experiment — delta-coded exact masters (measured, not adopted)

- **Idea:** store each non-anchor master as residuals against a prediction, variable-font style, instead of as a full path. Decoding is prediction plus residual, and is exact.
- **Prediction:** segments that align with the anchor master's structure use the anchor's points, or anchor + (pole − anchor) × t between and beyond a pole master. Other segments use "no movement". It depends only on stored masters, never on the generator, so a generator change cannot invalidate stored deltas. A generator-based predictor would need a generator id and version in the file, regeneration at build time, and a CI test that every decoded master equals its source.
- **Result on a production set** (50 icons, outline + filled; `scripts/measure_delta_masters.py`, all decoded masters equal their sources):

  | Exact path data, gzip | 2 weights | 5 weights |
  |---|---|---|
  | Full paths (GR1 as shipped) | 30.8 KB | 73.8 KB |
  | Delta-coded | 33.4 KB (+8%) | 80.3 KB (+9%) |
  | Bound with a perfect prediction | 23.4 KB (−24%) | 41.1 KB (−44%) |

- **Why it loses:** the production files for each weight were exported and optimized separately. Most masters do not share the anchor's segment structure: arcs become curves, segments merge, and start points move. Only 70 of 400 non-anchor masters have the same segment kinds, and 12 of 400 have a different path count, so they fall back to full paths. Misaligned segments give large residuals (p90 0.9–1.5u, worst 31u). Full relative paths already compress well because the weights sit next to each other in the stream.
- **When to revisit:** if masters are exported point-compatible (the source family before per-weight optimization), the prediction residual for in-between weights is close to zero (median 0.02u here), and the size approaches the bound.
- **Flags:** a master that falls back to a full path, and a master whose largest residual is more than 0.5u (a structure difference worth a look).

### GR2 — Source cleanup

- **Intent / impact:** designers stop doing flatten / union / rename /
  export chores by hand; every source enters the rules in one shape.
- **Inputs:** an SVG file.
- **Behavior:** ignore non-rendered geometry (`defs`, `clipPath`, `mask`,
  `symbol`, `pattern`, `marker`); convert strokes to outlines; union all
  ink with nonzero winding; normalize the `viewBox` to the 24u grid.
- **Invariants:** converted ink equals the browser's rendering of the
  source within anti-aliasing; no clip or mask geometry becomes ink.
- **Flags:** a clip or mask that is not a no-op; a source that converts to
  nothing.

- **Round strokes:** stroke expansion runs at `STROKE_PRECISION_SCALE` (8) times the size and scales back, so stroked circles stay round (Lucide camera lens 3.1% → 0.2% out of round; Lucide circles more than 1% out of round 529 → 19 of 711). The shipped Lucide model files are not rebuilt here; a rebuild adds about 16% segments to stroke-authored sets.

### GR3 — Construction roles

- **Intent / impact:** the rules know what may grow and what must stay,
  without colour-coding by hand.
- **Inputs:** an outline master's surfaces and holes.
- **Behavior:** assign a role to every surface and hole: a dot (small,
  compact, hole-free surface in an icon that also has a body) is
  `protected`; a protected icon (logo, brand mark) is `protected` as a
  whole; a hole narrower than 2 strokes is `knockout(1)`; everything else
  is `grow`. A designer may override any role in the source.
- **Invariants:** the same input always gets the same roles.
- **Flags:** a surface whose role is ambiguous (for example a dot-sized
  bar); every override, so it is reviewed.

### GR4 — Weight from the nearest master

- **Intent / impact:** every weight exists without being drawn, and it
  looks like the drawn ones.
- **Inputs:** the nearest master in weight (same style and size), the
  requested weight, the stroke for each weight (GR5).
- **Behavior:** offset `grow` surfaces outward and their holes inward by
  half the stroke difference. `protected` surfaces do not change.
  Offsets use miter joins, as drawn masters keep sharp corners.
- **Invariants:** GR1 at the master's own weight; protected surfaces keep
  their area; holes and gaps keep the minimum in GR7; output stays in the
  frame (GR6).
- **Flags:** a requested weight that a cap clamps (GR7); an icon whose
  derived weight differs from a drawn master of that weight by more than
  a threshold (a candidate for a rule fix first, then an extra master).

### GR5 — Font-matched stroke

- **Intent / impact:** an icon beside text looks as heavy as the text at
  every weight and size.
- **Inputs:** the reference font's stem width per weight (fraction of the
  em), the text size `T`, the icon size `S`.
- **Behavior:** `stroke_px(W, T, S) = k × stem(W) × T × f(S)`, where `k`
  is set once per system and `f(S)` is a small curve that makes small
  icons relatively heavier. Defaults: `k = 0.95`; `f` = 1.19 at ≤ 16px,
  falling to 1.0 at 22px and 0.875 at ≥ 30px.
- **Invariants:** stroke is monotonic in weight at every size; at a
  master's coordinate GR1 wins.
- **Flags:** a master whose stroke differs from the font-matched stroke
  by more than 0.15u (reported, never changed).


**Filled mode (knockouts are the strokes).** Cindy: "in filled mode some content or whitespace takes the place of some strokes and it actually makes more sense for heavier weights in those cases to increase the amount of whitespace rather than reduce it." In a filled glyph, each hole has a role (glossary: knockout, counter, dot):

| Hole role | How it is found | At a heavier weight |
|---|---|---|
| **Knockout** (calendar grid, check cut into a disc, bubble text lines, a lens ring) | average width (2 × area / perimeter) ≤ `knockoutMaxWidth` (3.2u), or another part sits inside it | widens by `knockout` × delta per side, like an outline stroke (`knockout` = 1) |
| **Dot knockout** (eyes, calendar day dots) | compact, at most 4.4u | keeps its size (GR4) |
| **Counter** (a true hole) | everything else | follows the silhouette and keeps its minimum aperture (GR7) |

The outer silhouette moves by `silhouette` × delta, and `silhouette` = 1: the drawn filled masters grow it fully, and a smaller factor scored much worse (0 → 28 of 200 variants clear the gate, 1 → 60).

- **Measured** on 56 filled glyphs of a production library: 50 sampled, plus calendar, speech bubble, smile, check circle, camera and document. Weights 300, 400, 600 and 700 against the drawn masters; 224 variants.
  - Variants that clear the generate gate (overlap ≥ 0.97 with a matching structure): **62 → 79**.
  - Calendar 300: 0.913 → 0.952. Smile 700: 0.956 → 0.966.
  - Keeping knockouts at constant width (`knockout` = 0) clears 78. On the sample, the drawn masters keep most knockouts constant (7 of 9) and widen some (Article). The rule follows Cindy's direction; the two settings differ by one variant.
- **Detail preservation:** a feature drawn in the 24px master survives at 24px and above (a death estimate never removes it there). Every part and hole of every Lucide variant survives at −0.25u and +0.5u (`test/rules/gr5-filled-weight.test.js`). A feature that cannot survive at a weight fails the packager's structure gate, so the drawn master ships.
- **Code:** `FILLED_RULE` and `holeRole` in `topology/renderer.js`, applied by default to filled variants. `opts.filledRule` overrides the rule; `null` gives the outline behaviour.

### GR6 — Containment and pixel precision (last geometric stage)

- **Intent / impact:** no generated icon is cut at the frame or ends in a faint half-pixel edge, at any weight, size or modifier. Users never see a clipped heavy icon in a button, or a blurry edge at 12 or 16px.
- **Terms** (glossary): the **safe area** is the **live area**, the frame minus the **padding** (`safeMargin`, default 0u, the margin the drawn masters use). The **pixel grid** is the target size's pixels, `24 / size` units each.
- **Behavior:** containment is always the last geometric transform in `SVGIcon`, after weight, size, roundness and the matrix (stage 6 of the glyph model).
  1. **Fit.** If the ink is larger than the safe area, scale it uniformly about its centre by the smallest factor that fits. Then move it inward until it is inside.
  2. **Pixel precision** (below 24px, or with `pixelSnap: true`). Move the ink so the outer edge nearer the frame lands on a whole pixel: at most half a pixel, never out of the safe area. Then trim or grow the far edge by at most a quarter pixel, so it does not end in a sliver (an edge pixel under 25% coverage).
  3. **Flag.** A fit below `CONTAIN_MIN_SCALE` (0.92) warns `containment: … ship the drawn master`. The packager then ships the drawn master instead of a shrunken or clipped one.
- **Invariants and tests:** `test/rules/gr6-containment.test.js` checks:
  - no generated Lucide variant leaves the safe area (every icon, two weights, three sizes);
  - the safe margin is kept;
  - an outer edge on each axis is on the pixel grid below 24px;
  - overflowing ink is moved or scaled and flagged;
  - containment can be turned off for tooling.
- **Real-browser scan:** `scripts/containment-scan-page.js` builds a page that renders every variant at 1× and 2× in Chrome. It compares the ink in the frame with the ink in a view four pixels larger, which catches clipping, and it counts edge slivers. On a production library (50 glyphs; outline and filled; weights 300 and 700; 12, 16 and 24px; plain, slash, badge and plus; 4,800 renders):
  - clipped renders: **363 → 0**;
  - renders with an edge sliver at 12/16px: **773 → 318**. Most of the rest are the faint extreme pixel of round caps, dots and modifier marks, which drawn masters have too.
- **Flags:** `containment: shrunk to k` when k < 0.92.

### GR7 — Gaps and counters stay open

- **Intent / impact:** a heavy weight never closes a counter or merges two
  parts.
- **Inputs:** the master's critical values (`delta_max_u`, gap and hole
  widths).
- **Behavior:** limit the offset so every gap and `knockout` hole stays at
  least one stroke wide; a feature that cannot stay open at that weight
  is reported, not closed silently.
- **Invariants:** the output has the master's surface and hole counts.
- **Flags:** any clamp.

### GR8 — Filled from outline

- **Intent / impact:** most filled icons are generated; designers draw
  only the ones where a fill changes meaning.
- **Inputs:** the outline master.
- **Behavior:** fill the main hole of each ring surface; keep `knockout`
  holes and interior details as cut-outs; keep an icon single-style when
  its filled form equals the outline.
- **Invariants:** no hole marked `knockout` is lost.
- **Flags:** a hole that disappears; a filled master that differs from
  the generated fill (the rule may be missing a case).

#### GR8 fill morph with a per-glyph strategy (GR17 packages)

Cindy (11/30): derive the fill rules from real icons; the fill transform takes a per-glyph strategy; derived rules supply the default and a glyph can override it.

- **Morph:** `fill` (`topology/fill-morph.js`) builds the filled anchor from the outline anchor. Strategy `{mask}`: bit *i* = the hole with contour id *i* is filled (its contour is removed; only its move stays). A part inside a filled hole becomes a knockout cut out of the new solid (the path is written even-odd). Kept contours keep their commands and numbers, so a filled master that misses the gate is coded as a point delta against the fill output.
- **Default rule** (parameters `fillMinWidth` 1.6u, `fillMinArea` 0): fill holes whose average width (2 × area ÷ perimeter) is at least 1.6u; thinner holes are knockout lines and stay open.
- **Derived from the production set** (50 outline/filled pairs): 22 filled masters equal their outline. In the 28 that differ, the drawings fill 17 of the 39 outline holes solid, fill 6 and turn the part inside into a knockout, keep 16 (11 unchanged, 5 resized), and add 24 knockouts the outline does not have (detail drawn as a cut). The default rule decides 24 of the 39 holes as the drawings do.
- **Packager:** for each filled anchor, the default strategy is tried first (ships no strategy), then every subset of the first 6 holes (ships its mask); a strategy that passes the gate replaces the drawn anchor. Else the best strategy's output is the prediction for a point delta, else the drawing ships.
- **Measured** (production set): 29 of 50 filled anchors are built by the fill morph (21 by the default rule; 8 need the per-glyph override "fill nothing", all glyphs whose filled master equals the outline), 15 ship as point deltas, 6 as drawings. The 21 that miss add knockouts or redraw details; no per-glyph hole subset reaches 0.97 for them.

### GR9 — Size by scale and fitting

- **Intent / impact:** small sizes come from the 24px drawing; designers
  draw a size master only for real detail changes.
- **Inputs:** the 24px result, the target size.
- **Behavior:** scale to the target, apply GR5's size curve, then fit
  stems to the pixel grid at the target size.
- **Invariants:** structure (surfaces and holes) is kept, or the change is
  flagged.
- **Flags:** a feature under 1px at the target size; a structure change; a
  drawn size master that differs from the generated one by more than a
  threshold.
- **Size morph (GR17 packages):** below 24px a variant is the 24px anchor scaled to the target size and weight-modulated by the size boost (`sizeBoostPer8px`, 0.25px per side for each 8px below 24) plus the weight, inside a frame of the target size. The packager scores it against the size master in the master's own grid (feature stroke and minimum area scale with the size) and fits the delta per variant like a weight. Earlier both generators scored a 24u render against a 20/16u drawing (a scaled copy of the 24px drawing scored 0.19); a size master now scores in its own grid.
- **What drawn small masters do** (Heroicons solid, 323 icons, 24 vs drawn 20 and 16): they are redrawn, not resized. Plain scaling overlaps them 0.74 (20px) and 0.65 (16px) at the median, and 0.78 / 0.70 after the best uniform scale-and-centre fit. Rules the drawings follow: the thinnest strokes are floored at 1.5px (scaling gives 1.32 / 1.06px); gaps are floored at about 1.3–1.5px (scaling: 1.25 / 1.0px); 54% / 60% of coordinates sit on whole or half pixels (scaled: 7% / 35%); 4–5% of icons drop a hole or part; ink area is the same. Fitted per variant, the size morph reaches 12 of 320 at 20px and 6 of 318 at 16px (plus 3 point deltas); the rest ship drawn. Pixel snapping by rounding lowers the overlap (it does not reproduce how the designers snap).
- **Small-size topology gate** (Cindy 11/30: "we should reject icons that don't match topology"): below 24px every part of the drawing is kept, also a part narrower than `minFeaturePx` (default 1px) at the target size; the result reports it in `keptParts` and a warning, so a missing feature never ships silently. Parameters of the size transform: `smallSizeTopology` (`keep`, default; `drop` = the old deletion) and `minFeaturePx`. Measured before this gate: Lucide lost parts in 475 of 2410 icons at 12px (19 at 16px, 14 at 20px; e.g. alert-circle's dot); the production set lost parts in 13 of 50 glyphs at 12px (lensBlueLight all 8 interior dots), 2 at 16px, 1 at 20px. After: none.

### GR10 — Roundness

- **Intent / impact:** a theme can make icons squarer or rounder, so
  icons match the theme's corner radii. Users see icons that look like the
  buttons and cards beside them. Sharp icons are drawn by a designer;
  generated squaring does not look right, so it is never synthesized.
- **Inputs:** the requested roundness `ρ` in 0…1 (theme token
  `--icon-roundness`; 0 = sharp, 1 = round); the as-drawn master, the
  anchor at its authored roundness `ρ0` (`axes.roundness`, default 0.5);
  optional authored anchors below it (`anchors`, each a master with
  `axes: {roundness: r}`, r < ρ0; the sharp master is `{roundness: 0}`);
  the roles (GR3); a per-surface tag `round: false` that opts a part out
  (a logo, a brand mark). A master tagged `round: false` opts out whole.
- **Behavior:** sharp = authored anchor; round = generated.
  - **`ρ` equal to an anchor's value:** that anchor renders exactly
    (GR1).
  - **Between two anchors:** blend at `t = (ρ − r_lo) / (r_hi − r_lo)`.
    Point-compatible masters (same surfaces, holes and point counts,
    loop for loop, as font masters are drawn) blend point to point.
    Masters with the same structure but different points are paired and
    aligned as the animator pairs them. Otherwise the nearer anchor
    renders unchanged (snap). A sharp shape is never synthesized.
  - **Below `ρ0` with no sharp anchor:** the as-drawn master renders
    unchanged, with the flag "needs an authored sharp master".
  - **Above `ρ0` (rounder):** runs after weight and before size and the
    matrix. A hard corner (one vertex that turns more than 25°) gets a
    fillet of radius `r = 1.6u × (ρ − ρ0) / (1 − ρ0)`. The cut-back along
    each edge is `min(r / tan(half interior angle), 0.45 × the straight
    run on the shorter side)`, and a short circular arc (5 points)
    replaces the corner. Concave corners round too. `protected`
    surfaces (dots in an icon with a body), surfaces tagged
    `round: false`, and needles (a turn near 180° left by a miter offset)
    do not change.
- **Invariants:** at `ρ = ρ0` the output is identical to the input. At an
  anchor's value the output is that anchor (GR1). A blend keeps the
  anchors' surface and hole counts. Rounding never changes surface or
  hole counts and crosses no loop; ink stays inside the frame (GR6);
  every gap and counter stays at least one stroke wide, or as wide as
  drawn when it was narrower. A fillet that would break an invariant is
  held: that corner keeps its drawn points.
- **Flags:**
  - **Needs a sharp master:** a glyph whose as-drawn master has arcs or
    rounded corners (runs of small same-direction turns) on parts that
    are not protected, and no anchor below `ρ0`. A sharp theme would
    change it, so a designer draws its sharp master. Lucide: 2,408 of
    2,410 glyphs.
  - A sharp request that snaps (anchors differ in structure).
  - A held fillet (`roundHeld` in the render result; the rules report
    lists it per glyph).
- **Theme mapping:** a theme sets `--icon-roundness` from its element
  radius. For Astryx: `--radius-element` 0px → 0, 8px (the core default)
  → 0.5, 12px → 1, linear in between.
### GR11 — Frame animation

(GR10 is reserved for the roundness axis, which is in progress.)

- **Intent / impact:** an icon can animate between its own states, for
  example a bell ringing, a check drawing on, play ↔ pause, menu ↔
  close, or a heart filling when pressed. Users see one object that
  moves. They do not see two drawings that cross-fade, and parts do not
  melt together. Engineers get the animation from CSS, without
  per-frame JavaScript.
- **Inputs:** the icon's outline master, rendered with the current theme
  (weight, roundness, ink and wash colours); the second state's master
  when the animation has two states; an optional centerline for a
  draw-on.
- **Behavior:** choose the cheapest motion that keeps every part whole:
  - **Rigid motion** (ring, swing, menu → close): a CSS transform on
    whole parts. The X of menu → close is the menu's own outer bars
    rotated ±45°, so it inherits the theme.
  - **Shape change between states** (play ↔ pause): pair each part of
    state A with exactly one part of state B. Cut a part when one part
    becomes two, for example play cut at the gap between the pause bars.
    Resample each pair to the same point count with the animator's
    alignment, and emit both states as point-compatible path data. CSS
    then interpolates `d`.
  - **Fill change** (outline → filled): each hole shrinks about its
    centroid with scale √(1 − u). The hole's area is then (1 − u), so the
    fill grows evenly over the whole tween.
  - **Reveal** (draw-on, progress): a mask over the rendered glyph. A
    draw-on uses a round-capped stroke-dashoffset mask along the glyph's
    centerline, at least the stroke + 1u wide. It starts at the short arm,
    and each arm gets its share of the time (ease-out on the long arm).
    The centerline is given by the caller, or derived from a one-stroke
    outline (raster skeleton, longest path, simplified, ends extended).
    A progress value is a CSS `@property` number that drives a conic
    mask.
  - JavaScript runs only to build path data when the theme changes. It
    never runs per frame.
- **Invariants:** no part fuses or splits mid-tween (the part count is
  constant and no two parts' loops cross); no frame has a self-crossing
  loop; the two states' path data are point-compatible; with
  `prefers-reduced-motion: reduce`, a two-state animation becomes a
  cross-fade of its two static states, and a one-state motion (ring,
  draw-on, progress) becomes a static state; a derived centerline lies
  inside the ink, and at the end of a draw-on the mask covers all ink.
- **Flags:** a pair with different structure that cannot be cut into
  one-to-one parts (it falls back to a cross-fade); a hole that crosses
  its outer while it shrinks; a draw-on glyph that is not one open stroke
  (branched or with holes: it uses a wipe).
- **Tests:** `test/rules/gr11-frame-animation.test.js`. Demo:
  `topology/animated-icons-demo.html`.


**Lottie import (compile to CSS, no player).** Cindy: "We should consume and convert lottie into a format that includes animation deltas and frames." Also: "I don't think we need a special renderer for keyframes." `topology/lottie-import.js` (`TopoLottie.compile(json, {name, morph, title})`) turns a Lottie file into static SVG at the rest frame plus native CSS `@keyframes`:

| Lottie | Compiles to |
|---|---|
| Layer and group transforms (anchor, position, scale, rotation), opacity | `transform` / `opacity` keyframes, with the same function list at every key so the browser interpolates numbers; per-key `cubic-bezier` easing and hold keys as `step-end` |
| Trim paths | `stroke-dasharray` / `stroke-dashoffset` on `pathLength="100"`; butt caps at a zero-length key, so no stray dot shows |
| Fill and stroke colours | colour roles `var(--icon-ink)` / `var(--icon-secondary)` as CSS properties (never presentation attributes) |
| Stroke width | `calc(w × var(--icon-stroke-scale))`, so it follows the weight axis |
| Path morphs (`sh` keyframes) | **topology frames, never CSS `d`** (WebKit does not animate `d`). Lottie keeps the vertex count across keys, so frames come from the vertices: precomputed frames shown by CSS (`morph: 'frames'`, a registered `--f` integer property), or vertex keys for a tiny runtime that computes each frame once and caches it (`morph: 'runtime'`, `TopoLottie.play`) |
| In/out points; one level of parenting | `visibility` keyframes; a wrapping group |
| Expressions · images · precomps · text · masks · mattes · time remap · repeaters · merge paths · round corners · skew · 3D | **reported**, each with its handling: bake in After Effects, flatten in the source, or reject |

**Evidence:** 5 MIT icon animations (useAnimations: check circle, heart, menu, play/pause, loading), compared with lottie-web in Chrome at 0/25/50/75/100% (`scripts/lottie-compare-page.js`).
- **Pixel overlap:** mean 0.869. Identical shapes score 0.89 here because of subpixel placement.
- **At that ceiling:** 18 of 25 frames are within 0.02 of it. Below it:
  - heart at 0–50% (0.83–0.85), where the outline antialiases differently;
  - check-circle at 25% (0.70), where the arc grows with butt caps for half a key;
  - loading at 25–75% (0.71–0.84), where a short dash cap remains.
- **Bytes** (gzip, per icon): Lottie JSON 446–602 B; compiled SVG+CSS 766–1,217 B. The compiled form needs no player, while lottie-web's SVG player is 62 KB gzip.
- **Morph tracks:** frames mode is 988–1,217 B; runtime mode is 714–937 B and costs 0.003 ms to compute a frame (0.0001 ms cached).
- **Main-thread JS per frame:** CSS 0; lottie-web 0.02–0.04 ms per instance. A forced seek plus style recalculation (test runners) costs 0.12–0.19 ms.

**What a production library's animations import as:** the brand logo animations are PNG frame sequences (72 image layers), so they are rejected. An illustration uses masks and merge paths, which are flagged. Neither is an icon animation.

**Runtime checklist** (what a Lottie player had to own; each item and how it is handled here):

| Concern | Handling | Test |
|---|---|---|
| Lazy-load the player | no player to load; the CSS ships with the icon | — |
| SSR placeholder, no layout shift | the static SVG is the rest frame at a fixed `width`/`height` | `compile` output |
| `prefers-reduced-motion` | `animation:none` holds the rest frame; morph frames swap back to the rest path | `test/lottie-import.test.js` |
| Viewport pause | `TopoLottie.pauseOffscreen(el)` pauses off-screen icons (IntersectionObserver) | — |
| Loop semantics | one iteration by default, as in Lottie; `--icon-anim-iterations` | test |
| Sizing | `viewBox` from the composition; `size` option; CSS sizing | — |
| Accessibility | `title` gives one labelled `role="img"` element; otherwise `aria-hidden` | test |
| Theme and dark mode | colour roles and the weight scale are CSS properties; no `darkSrc` swap | test |
| Imperative controls | `TopoLottie.controls(el)`: play, pause, seek, speed, segment, reverse, finished (Web Animations API) | — |
| Deterministic first frame | static markup is the rest frame; tests seek or set `animation:none` | — |
| CSP | no `eval`, no inline script; CSS only | — |
| Motion tokens | `--icon-anim-duration` (default: the file's own duration) | test |
| Interruptible transitions | `controls.reverse()` from the current time; `segment(from, to)` | — |
| Concurrent instances | CSS animations run no script; only `morph: 'runtime'` icons run requestAnimationFrame, and each computes a frame once | — |

### GR12 — Generated modifiers

- **Intent / impact:** "off", badge, plus/minus/check/x and level
  variants exist for every icon without being drawn. A library stops
  shipping one file per combination, and combinations it never drew
  (a slashed cube, a badged calendar) look like the drawn ones.
- **Inputs:** the base icon's rendered master at the requested
  coordinate; the modifier (`slash`, `badge`, `plus`, `minus`, `check`,
  `x`, `level`); the icon's stroke (`critical.stroke_u`, else 2u, plus
  the applied weight offset); the target size.
- **Behavior:**
  - `slash`: a stroke-wide bar from (2, 2) to (22, 22) (ends move inward
    when a heavy stroke would put the cap outside the frame), and a knockout
    band one stroke wide on each side of the bar, cut from the ink.
  - `badge`: a dot of radius r (default 3u) at the top-right corner, and
    a knockout ring one stroke wide around it.
  - `plus`, `minus`, `check`, `x`: an overlay glyph at the bottom-right
    corner, knockout one stroke wide around its strokes. Stroke width,
    centre and arm length are fitted to whole pixels at the target size
    (as GR9).
  - `level`: a fill inside the master's largest hole, inset one stroke
    from the ink (less at heavy weights, so the fill stays at least one
    stroke thick), clipped from the right by the CSS custom property
    `--icon-level` (0..1). Changing the level changes only CSS.
  - **Pixel clamp.** At the target size, the mark stroke is the weighted
    stroke rounded to whole pixels; the gap is the **base** stroke
    (unweighted) rounded **up** to whole pixels; badge radius, overlay
    centre and arm, slash ends and level fill edges are on whole pixels.
  - **Gap follows the base stroke** (decision implemented, flagged for
    Cindy): a heavy weight makes the mark heavier but not the gap, so a
    heavy slash does not eat the icon.
  - **Edge guard.** Every visible mark keeps a 1u margin inside the
    frame (the base icons' own padding). A mark that would cross it moves
    inward by whole pixels, then shrinks by whole pixels; a mark that
    still does not fit is flagged.
  - **No slivers or specks.** Ink the knockout leaves that is thinner
    than 0.5 px at the target size (one erosion at 4 × 4 samples per pixel
    removes it), or a leftover piece smaller than 0.25 px², is knocked out
    too, as whole sample cells in the mask. Larger fragments stay (see the
    slash decision rules).
  - The knockout is an SVG `<mask>` over the base paths, not an edit of
    the outlines. Generation runs in the build and authoring tools; at
    runtime only `--icon-level` changes.
- **Slash decision rules.** From a study of a production library's
  hand-finished slash glyphs (58 glyphs with a base, outline and filled:
  116 pairs), measured against a raw clip of the base:
  - *Direction:* top-left to bottom-right (110 of 116). Flip to
    top-right to bottom-left when the top-left cut removes at least 1.5×
    more ink than the other diagonal, so the slash crosses the glyph's
    main diagonal feature instead of running along it. The outline
    decides for every style, so outline and filled agree. The rule agrees
    with 114 of 116 pairs.
  - *Position and length:* on the 45° diagonal through the frame centre
    (111 of 116). Cap centres are inset `slashInset` from the frame, a
    per-library convention: 1.5u in the production library (80 of 116;
    2u in 20), 2u for Lucide. The slash's own margin is the library's
    padding (`margin`, 0.5u there).
  - *Width and caps:* width = stroke (114 of 116); round caps (113 of
    116).
  - *Gap:* one stroke on both sides of the bar (102 of 116 within
    1.75–2.5u; only 2 pairs leave one side uncut).
  - *Cut ends:* straight (93 of 116). 22 pairs trim the cut a little
    (20 of them filled). Rounding the cut to 0.5u or 1u lowered the
    match, so the rule keeps straight cuts.
  - *Fragments:* kept. Every piece of 0.25u² or more that the raw clip
    leaves is kept in the shipped glyph (72 of 72; the smallest is
    0.56u²). Only slivers (thinner than 0.5 px) and specks (smaller
    than 0.25 px²) are removed.
  - *Not derivable (needs a master):* a redrawn glyph, a different
    metaphor (a prohibition sign inside a circle), and a slash fitted to
    the glyph's own bounds instead of the frame (5 pairs).
- **Invariants:** the gap is at least the base stroke on every side of
  the mark and a whole number of pixels (except a clamped level gap,
  which is flagged); the visible mark stays inside `[1, 23]²`; no ink
  thinner than 0.5 px, and no piece smaller than 0.25 px², remains next
  to a knockout; the base
  master and its path data are unchanged under the modifier; grid-fitted
  overlay stroke edges land on whole pixels at 16, 20 and 24 px.
- **Flags:** `slash-crosses-small-detail` (the knockout band touches a
  feature at most two strokes wide, for example a dot);
  `badge-covers-feature` / `overlay-covers-feature` (at least half of a
  surface or hole is inside the knockout); `level-cavity-not-rectangular`
  (the hole is less than 80% of its bounding box); `level-gap-clamped`
  (the gap between the fill and the ink is less than the base stroke);
  `mark-moved-inward`, `mark-shrunk`, `mark-does-not-fit` (edge guard);
  `slivers-removed`, `slivers-not-removed` (more than 256 cells);
  `slash-flipped` (the slash runs top-right to bottom-left).
- **Tests:** `test/rules/gr12-modifiers.test.js`; the full invariant sweep
  (every modifier × every Lucide icon it applies to × 16/20/24 px ×
  weight −0.25/0/+0.25) is `node topology/gr12_sweep.js`.
- **Open:** sharp (square-cap) generated marks may need to be
  master-driven instead of generated.

### GR14 — Small-size live area

- **Intent / impact:** at 12, 16 and 20px, icons use the frame the way hand-drawn small masters do. The padding shrinks and the drawing grows, so small icons read larger and their interiors (a battery's level, a card's stripe) stay readable.
- **Data:** 2,600+ hand-drawn small masters of a production library, each compared with its own 24px master. The drawing grows **uniformly**: ×1.2 at 12px (padding goes to 0), ×1.143 at 16px, ×1.111 at 20px, with the median aspect change exactly 1.0 for landscape, portrait and square keylines alike. When the long axis reaches the frame, it stops there and the short axis does not keep growing. The hand-drawn batteries at 16px are 1.04× wider and 0.98× as tall as at 24px.
- **Behavior:** below 24px, `SVGIcon` grows the drawing about its centre by the size's factor (linear between the measured sizes). GR6 containment then keeps it inside the frame and on the pixel grid. Options:
  - `liveArea: 'uniform'`: the default;
  - `'short-axis'`: the short axis keeps growing to the factor once the long axis hits the frame. This is Cindy's battery idea, and an opt-in per glyph;
  - `false`: no growth.
- **Measured with the renderer** (400 wide or tall hand-drawn glyphs, overlap of the generated small variant with the hand-drawn small master):

| Size | No growth | GR14 uniform | Short axis keeps growing |
|---|---|---|---|
| 12px (207 variants) | 0.533 | **0.670** | 0.654 |
| 16px (399 variants) | 0.582 | **0.656** | 0.648 |

  - **Short-axis growth:** it helps some glyphs (a credit card at 16px: 0.69 → 0.78). It hurts the batteries (battery 10 at 16px: 0.57 → 0.48), because the hand-drawn batteries do not grow vertically, so it stays an opt-in.
  - **Remaining gap:** the hand-drawn small masters also use thinner strokes than GR9's small-size compensation. That gap is GR9's to close.
- **Interior readability:** an interior feature narrower than 1px at the target size is a GR9 death. GR14 only grows the drawing; it never shrinks an interior.
- **Tests:** `test/rules/gr14-live-area.test.js` checks the factors, the 1.2 growth with the aspect kept, a wide glyph stopping at the frame (with short-axis growing further), and every Lucide glyph inside the frame at 12 and 16px.

### GR15 — Value axes (level, progress, rating)

- **Intent and user impact:** a battery, a signal fan or a volume speaker shows any value, not only the shipped steps. Products pass a number instead of picking one of 28 icon names, and assistive technology hears the value.
- **Targets (production library):** battery (28 glyphs: 0…100 plus charging), signal fan (17), speaker/volume (~6), brightness (3), star/half star (rating), hourglass, progress/loading, gauge/speedometer, thermometer. About 75 glyphs in ~10 families become ~10 glyphs with one axis each.
- **Inputs:** glyph metadata `axes: {level: {min, max, default, anchors?, snap?, label?}}`, stored in the glyph file (the model's key-value table, `axes:<icon>`), so docs, design tools and the runtime can list each icon's axes. The geometry comes from the GR12 `level` rule: a tagged fill part clipped between its empty and full extents.
- **Behavior:**
  - The value arrives as `--icon-level` (CSS, inline style or theme) or as a typed prop: `<Icon icon={battery} level={0.6} />` sets the property.
  - Values that equal an anchor render that shipped step's exact master (GR1). Values in between are generated. `snap: "anchors"` rounds to the nearest step for teams that ship only reviewed states.
  - A changed value animates only when motion is allowed; with `prefers-reduced-motion` it snaps.
- **Types:** the glyph's type declares its axes (`IconGlyph<{level: number}>`), and `Icon` infers its props from the glyph (`types/glyph.d.ts`, tests in `types/test/axes.test.ts`).
  - `level` on a bell is a type error.
  - For a union of glyphs only the axes every member declares are allowed. `keyof` of a union keeps the common keys, and the `[G]` wrapper stops distribution, because the excess-property check on a union of prop types would accept a property from any member.
  - `withOptionalAxes` is the explicit escape hatch for dynamic sets.
  - String names keep their axis types only through a typed `IconRegistry` (module augmentation).
- **Runtime (untyped JS):** `topology/axes.js` resolves axis props to custom properties, clamps them, snaps to anchors, and ignores undeclared axes with a development warning.
- **Accessibility:** a value icon that is not decorative has `role="img"` and a label carrying the value (`label: "Battery {percent}"` gives "Battery 60%"). Or the host control sets `aria-valuenow`. The value never reaches users only as pixels.
- **Invariants:** a value at an anchor renders that anchor's master exactly; the fill part stays inside its empty/full extents; undeclared axes never change geometry.
- **Flags:** an axis without anchors (all generated), and a family whose steps do not share a fill part (needs a discrete swap instead).


### GR16 — Pixel grid (pixel-art style)

A style transform on the glyph-model contract (stage 3, shape by role). It draws the glyph on a coarse grid of square cells. The axis is `--icon-pixel-grid`, the number of cells across the 24u frame: 8, 10, 12, 16 or 24 (the "times x" of the style). Code: `topology/pixel.js` (`TopoPixel.pixelate(master, {grid, stroke})`).

- **Coverage.** A cell is ink when its sampled coverage (6×6) reaches the threshold. The threshold is 0.5, scaled down with the stroke when a stroke is thinner than a cell, so a thin stem still reaches the grid. Heavier weights therefore give heavier pixel art.
- **Thinning.** Low-coverage cells at an edge are removed, weakest first, when the removal does not change topology (a simple point). Strokes come back to one cell across.
- **Feature preservation.**
  - Every part (stem, dot) keeps at least one cell and stays connected; pieces are bridged by the part's best-covered cells.
  - Every counter or aperture of at least one cell keeps an empty cell.
  - A mirror-symmetric glyph stays symmetric.
- **Containment.** The output is cells, so it stays inside the frame and on the pixel grid by construction. Emit it with `shape-rendering="crispEdges"` for hard edges.
- **Measured** on 2,410 Lucide glyphs (`node scripts/pixel-grid-report.js`):

| Grid | Parts kept | Counters open | Symmetric kept | Cost p50 / p95 |
|---|---|---|---|---|
| 8 | 2409 / 2410 | 1614 / 1733 | 791 / 791 | 4.3 / 7.1 ms |
| 10 | 2410 / 2410 | 1771 / 1794 | 622 / 622 | 7.1 / 11.6 ms |
| 12 | 2410 / 2410 | 1796 / 1808 | 770 / 770 | 9.6 / 16.0 ms |
| 16 | 2410 / 2410 | 1847 / 1847 | 774 / 774 | 16.5 / 27.8 ms |
| 24 | 2410 / 2410 | 1847 / 1847 | 777 / 777 | 35.4 / 57.6 ms |

- **Where it runs.** At build time, or once per glyph and grid through the singleton cache: the cost is above the runtime budget of 0.1 ms per icon. At 8 cells some counters close (the frame is too coarse for the glyph). Those variants are flagged for a drawn pixel master.
- **Tests:** `test/rules/gr16-pixel-grid.test.js` checks cells inside the frame, parts kept, counters open from 10 cells up, symmetry, and a threshold that follows the stroke.

### GR17 — Weight as a topology modulation

Cindy (11/30): "the surface width between an outer edge and a hole edge is the stroke weight", so a weight change moves each existing boundary point along its normal, with no rebuilt outline. Also: "anything that's a number we tune should be a param to the topological morphs".

- **Inputs:** the anchor variant's exact path (GR1); a per-side `delta` in SVG units; the parameters in `topology/modulate.js` `PARAMS`.
- **Point rule:** for an on-curve point with incoming normal *a* and outgoing normal *b* (both away from the ink), `p' = p + delta × factor × (a + b) / (1 + a·b)`, capped at `miterCap × |delta × factor|`. A cubic handle keeps its direction and changes length as the curve's radius changes (`h' = h + dr × 4/3 tan(turn / 4)`); a quadratic control point moves like a corner; an arc keeps its flags and its radii change by `dr`. `factor` is `outerFactor` on outer contours and `holeFactor` on holes. The ink side of each contour comes from probing both sides of its edges against the whole drawing (fill rules included), so knockouts and nested parts move the right way.
- **GR6 frame lock, by construction** (Cindy 11/30: "the algorithm needs to avoid that" [clipping]): every moved point, control points included, stays inside the frame less `frameInset` (a point the drawing already places outside stays where it is). Lines and Bézier curves lie inside the hull of their points, so their ink cannot cross the frame; the implied control point of a following S/T segment is held inside too; an arc that would bulge out keeps a smaller radius, else a flatter one, else its end moves back toward the drawing. Measured on the production set (400 cells at 300–700, set default): 105 variants crossed the frame before, 0 after; Heroicons solid (1296) 0 before and after. At the fitter's extreme ±1u, 4 + 1 still cross (large arcs that start on the frame); the gate's frame check rejects those. A round part (a contour whose radius varies by at most `roundTolerance`, 2%: a disc, ring or badge) that would cross the frame moves inward as a whole, with the parts inside it, so it stays round instead of being flattened at the frame. The frame hold applies to heavier weights only: the drawn 700 masters keep 70 of 74 frame-touching sides on the frame, the 300 masters only 20 of 74, so lighter weights move frame points inward. Measured (production set, 300–700, set default): circular parts that lose roundness 48 → 0 (all 12 frame-touching circles), clipped variants stay 0.
- **Output:** the anchor's commands, letters and point count. Hence a drawn master can be coded as a small delta against it (GR1 tier 2).
- **Parameters** (named, typed, with defaults; set < glyph < theme override them; no constants in the transform): `strokePer100` (0.25), `anchorWeight` (500), `miterCap` (2), `outerFactor` (1), `holeFactor` (1), `weightScale` (1), `frameLock` (1), `frameMin` (0), `frameMax` (24), `precision` (3). `resolveParams` refuses unknown names and clamps values to the declared range.
- **Runtime:** `TopoModulate.prepare(paths, params)` once per glyph (normals, miter factors, handle rates), then `apply(prepared, delta)`: one multiply-add per number. `TopoVariant.materialize(icon, {style, weight, size})` builds any variant from the model. No topology (resampled loops) is needed, so a package built for this generator ships none.
- **Packager** (`scripts/package-glyphs.py --generator modulate`, the default): the set default (delta from `strokePer100`) is tried first and ships nothing. When it misses the gate, the per-side delta is fitted for that variant (0.05 grid, then 0.005), first with the stroke centred, then with the stroke growing inward only (`outerFactor 0, holeFactor 2`) or outward only (`2, 0`). A fitted variant ships its morph parameters (a few bytes). The gate is unchanged: overlap ≥ 0.97, the same parts, inside the frame.
- **Format v5** (`encode_v3.py`, `v3-decoder.js`): a variant record may carry a morph list `[[name, {param: value}]]` (names in the string table, values × 1000) and a point delta, instead of a path. This is the condensed form of `{base, variants: {v: {morphs, deltas, base?}}}`: the base is the base style's anchor, a style anchor derives from the base, other variants derive from their style's anchor, and the set default morphs need no record at all.
- **Measured** on the production library (50 glyphs × outline/filled × 300–700, 400 cells), scanline gate: offset generator 102 generated; modulation with the set default only 112; with per-variant parameters 168 (42%). Remaining misses are mostly drawings that move or resize parts at a weight, not only the stroke: 0.90–0.97 overlap for most.

#### GR17 slivers

A sliver is a tiny loop that returns to its start point: a run of segments inside a contour, or a whole contour, enclosing at most `sliverMaxArea` (0.1 square units) within `sliverMaxExtent` (1.5u). It is a drawing artefact, not a feature. Under even-odd it is almost invisible, but moving its points along their own normals opens it into a spike (wristband's drawn 300/400/500 masters carry one at 16.5,4, and the generated 600/700 showed it as a jagged notch). A sliver moves rigidly with the point it hangs on, and its neighbours move as if it were not there, so it keeps its drawn shape at every weight.

#### GR17 point deltas (GR1 tier 2)

A drawn master that misses the gate ships as residuals against its morph output (`topology/point-delta.js`), when that is under 80% of the full path's bytes; else the drawing ships. A style anchor other than the base style (the filled anchor) ships as a delta on the base anchor under the same rule.

- **Correspondence is geometric**, not by command letter: each on-curve point of the master is matched to the nearest on-curve point of the prediction in order (dynamic programming, gaps allowed). The production drawings switch a corner between a cubic and an arc, or add a point, between weights in 300 of 400 cells, so letter alignment (the measured-and-rejected experiment above) could not share their structure.
- **Prediction:** an endpoint comes from its matched point; control points and arc parameters come from the matched prediction segment converted to the master's command (cubic ↔ arc ↔ line); the previous endpoint's residual is added to the next prediction (neighbouring points drift together). Each path picks its best candidate: a morph-output path, an unmodulated source path (a part that does not change with weight costs one byte), or none.
- **Stream:** per path a candidate index (or a 1-byte copy flag), the fill rule, the master's decimals, a letter edit script against the prediction's letters, then per segment a header (match + a bit per non-zero residual) and the non-zero residuals on the master's own decimal grid.
- **Exact or near-exact:** decoding gives the same command tokens as the drawing, and values equal to it (tolerance 0) or within the tolerance (below). A master spelled in a way the decoder cannot rebuild (an explicit repeated letter) is refused at encode time and ships drawn. The packager decodes every delta with the runtime decoder before it ships.
- **Per glyph:** a glyph keeps its deltas only when together they shrink its gzip slice (gzip already shares repeated numbers between a glyph's drawings).
- **Anchors first:** the packager decides each style anchor (fill morph, else a delta on the base anchor, else the drawing) before any other cell of that style. Every other cell of the style is fitted and coded against the anchor the runtime builds, not against the drawn anchor: a fill-built anchor passes the gate but is not number-identical to its drawing, so a delta coded against the drawing decodes wrong at runtime.
- **Verify:** after writing `model.bin`, the packager builds every stored variant the way the runtime does (`scripts/materialize.js`) and checks it against its drawing: a morph must pass the gate; a delta must decode exactly (or, with a tolerance, pass the gate). A cell that fails ships its drawing (`reason: "verify"`); an anchor that fails stops the build.
- **Near-exact by default** (Cindy 12/01, decision card 938941522520076, option B: "allow 0.02u tolerance on fixes"): a stored point delta may move the outline up to `deltaTolerance` from the drawing (declared in `topology/point-delta-encode.js`, default 0.02u = 1/50 px at 24 px; the manifest's `params.deltaTolerance` or `--delta-tolerance` override it; 0 = exact). The tolerance is taken in whole steps of the drawing's own last decimal, and the encoder checks the outline, not only the numbers: points at the same parameter on each drawn and decoded segment stay within the tolerance. A path that would move further (an arc moves its centre further than its radius or ends move, far further close to a half circle) is coded again with a smaller step, down to exact. A delta that leaves any error must pass the gate (≥ 0.97, same parts, inside the frame) like a generated variant, and the manifest records its largest error (`delta_max_error_u`). Drawn masters that ship as their full path stay exact.

## Master lint (build time, report only)

`scripts/lint-masters.js` (rules in `topology/master-lint.js`) flags drawing defects in source masters: slivers, out-and-back spikes, near-zero-length segments, the same point twice, self-intersections, tiny holes or islands, contours that nearly touch, open contours, holes wound so the nonzero rule fills them, arc radii below half the chord, off-grid points (only when the set uses a grid), too little white space between strokes, and duplicated elements. Every threshold is a declared parameter. A stroke shorter than `dotMaxExtent` is a dot drawn by its round cap, not a defect. The report never changes a master: cleaning a master is a person's decision. Findings are sorted by visual impact (a weight per rule × the defect's size). A self-intersection under the nonzero rule counts a quarter, because it fills the same either way.

## Iconographic roles (rules in designer vocabulary)

`topology/roles.js` names the topology's features in the vocabulary of `docs/glossary.md`, so rules, flags and reviews use the words designers use. The demo overlays them ("Show roles").

| Role (glossary) | Detected from topology | Rules that use it |
|---|---|---|
| dot | small compact surface: extent ≤ 2.2 strokes, width ≥ 0.7 × diameter | GR4: dots keep their size across weights |
| stem | two antiparallel straight runs about one stroke apart | GR4/GR5: weight follows the font stem |
| terminal and cap | the outline turns back about 180° within about two strokes; round vs square by its corners | GR10: caps keep their style when roundness changes; GR12: cut ends match the glyph's terminals |
| join and corner | concave or convex turns above 34° | GR10: corner rounding; joins never round past a stroke |
| counter | enclosed hole, with its minimum width | GR7: counters keep at least one stroke open at every weight |
| aperture | a near-closed gap: two far-apart points of one outline, or a terminal close to another part | GR7, GR12: gaps stay at least one stroke wide |
| keyline | circle, square, portrait or landscape from the bodies' bounds and radial spread | GR14: the keyline decides how the live area grows at small sizes; overshoot keeps round keylines slightly larger |
| live area and padding | ink bounds and the margin to the frame | GR6 frame; GR14 |

Measured on a production library (50 glyphs, 5 weights):
- **Classifier vs hand labels** (20 glyphs: 12 used for tuning, 8 held out). Keyline 18/20, terminals 19/20, counters 20/20, dots 19/20, apertures 16/20. Held out alone: 8/8, 8/8, 8/8, 7/8, 7/8.
- **Roles across weights.** The terminal count and cap styles match the 500 master in 75 of 100 published 300/700 masters and in 79 of 100 generated ones. Counters narrower than one stroke at 700: 9 of 50 published, 6 of 50 generated. So the generator already keeps counters at least as open as the hand-finished set; the rule acts as a flag, not a geometry change.
- **Overshoot.** Glyphs on a circle keyline extend 23.33u on average, glyphs on a square keyline 22.90u. Round shapes overshoot by about 0.4u, as type design expects.
## Glyph model

Cindy: "a generalized version of any icon is a base topology, then a series of transformations and deltas." Her decision, after the head-to-head test in `experiments/glyph-model/`: the glyph model is the shipping format. A generated variant that overlaps its hand-drawn master at **`GENERATE_THRESHOLD = 0.97`** or better replaces that master in what ships. Below the threshold, the drawn master ships exactly.

### Shape

```
glyph  = base topology            parts (surfaces, holes) + iconographic roles (stems, terminals,
                                  corner and intrinsic arcs, counters, dots, keyline, live area)
       → transforms, in order     pure functions (master, parameters) → master
       → drawn masters            only for variants that generation cannot reach
output = emit(base ▷ T1 ▷ … ▷ Tn), or the drawn master when the build manifest says "drawn"
```

A **parameter vector** names the variant: style, weight, roundness, size, value axes, modifier, colour roles and animation time. A transform reads only the parameters it owns.

### The generate-or-draw rule (GR1 refined)

- **Score:** the overlap (intersection over union of the filled outlines) between the generated variant and its drawn master. `glyph_score.iou` measures it by scanlines (rows 0.02u apart, exact lengths within a row, each `<path>` filled with its own fill rule). It does not use boolean path operations: on two nearly identical outlines with coincident edges they returned an intersection larger than the union without an error, so a 0.91 variant scored 1.0 (and passed) and a 1.0 variant scored 0.77. On the 50-glyph production library this removed 6 false passes from the offset generator (108 → 102 generated).
- **Rule:** with a score ≥ `GENERATE_THRESHOLD` (0.97), the variant ships as parameters only and is generated from the base. Below that, the drawn master ships exactly (GR1: same commands and values).
- **Build manifest:** one record per variant, `{icon, style, weight, size, source: "generated" | "drawn", score}`. Reviewers use it to see which variants a designer still owns. The packager writes it on every build.
- **Structure gate:** pixel overlap hides lost detail (a closed knockout shows only as extra ink), so a variant must also keep its master's feature structure. `glyph_score.compare_features` matches bodies, holes (counters, knockouts) and dots of the same nesting depth by nearest centroid. It reports features that are missing, extra, merged or split. A variant ships generated only if overlap ≥ the threshold AND nothing is reported.
- **Tiers, in order of preference:**
  1. Refine the transform so the generated variant passes.
  2. Ship a small delta on the generated output, when the structures align and the delta is under 80% of the full path's bytes.
  3. Ship the drawn master.

  The manifest records `source: anchor | generated | delta | drawn` and the `reason` (overlap or structure). The mix per build (generated / generated + delta / drawn) is the generator's progress metric.
- **Regression test:** every shipped variant either equals its drawn master, or scores at least the threshold with a matching structure.
- **Where it pays** (production library, 50 glyphs, exact path data, measured with the experiment's transforms): 57.3 → 54.1 KB at 2 weights and 125.3 → 102.3 KB at 5 weights. The packager measures the real numbers with the transforms the runtime uses.
- **What remains drawn:** about 6 of 10 masters per glyph, mostly filled styles and the extreme weights. 4 of 50 glyphs need none.

### Axes are typed functions owned by the icon set

Cindy: "in the new format, icon set wise things like weight are functions that take a value that matches its prop type and returns transforms and deltas per icon. Then weight becomes a concern of the icon set or icon which defines the props and the behavior keeping the base icon lightweight and flexible while still enabling fully themeable icons."

- **Axis:** a typed function `apply(value: T, glyph, ctx) → {transforms, deltas}`.
  - The transforms are named steps from the stage table below: `offset`, `round`, `scale`, `pixel`, `css`.
  - The deltas are drawn masters the glyph keeps at that value (`{variant: "outline@700"}`).
  - Code: `topology/icon-set.js`. Types: `types/icon-set.d.ts`.
- **Ownership:**
  - An **icon set** declares its axes: name, value type (an enum of values, or a number range), default, and the function.
  - A **glyph** stays light (topology and roles). It may add its own axes (GR15, e.g. battery `level`) and its own deltas at given values (`glyph.deltas["weight=600"]`).
- **Typing:** `SetIcon` props are the base props, plus the set's axes, plus the glyph's own axes.
  - In the standard set, `weight` is `300 | 400 | 500 | 600 | 700`, so `weight={650}` is a type error. In the mono set it is any `number`.
  - `level` is allowed on a battery and is an error on a bell (`types/test/icon-set.test.ts`).
- **Theming:** a theme supplies axis values (tokens or CSS properties). It may also swap an axis implementation with `withAxis(set, "weight", brandWeight)`, which can change the value type. No glyph changes.
- **Two sets prove the swap.** They share the same glyphs and differ only in their weight axis:
  - **standard:** the font-matched stroke; drawn masters are deltas at their weights (GR1, GR5); filled glyphs use the filled rule.
  - **mono:** the stroke is proportional to weight (2u at 500), applied as one uniform offset on every loop, dots and knockouts included. It takes any value from 100 to 900 and uses no drawn masters.

  The same bell renders differently at weight 700, and the base glyph is unchanged (`test/icon-set.test.js`).

| Today | Becomes |
|---|---|
| Weight (GR4, GR5, filled rule; drawn masters at a weight) | set axis `weight`: an offset transform, or a delta |
| Roundness (GR10) | set axis `roundness` |
| Pixel grid (GR16) | set axis `pixelGrid` |
| Level, progress, rating (GR15) | glyph axes (battery `level`), written as CSS properties |
| Optical size, live area (GR9, GR14) | the base `size` prop for now; a set axis next |
| Slash, badge, plus/check (GR12) | a set axis `modifier` next (they still work on the emitted SVG) |
| Colour roles (GR13), animation time (GR11) | theme tokens and a time axis; no geometry |

### Stage order (fixed)

| Stage | Transform (rule) | Parameters | Notes |
|---|---|---|---|
| 1 | Style: filled from outline (GR8) | style | Changes structure, so it runs first. |
| 2 | Weight, font-matched stroke (GR4, GR5; dots protected) | weight, text size | Nearly commutes with roundness. |
| 3 | Shape by role: roundness (GR10; only corner arcs change, intrinsic arcs keep their curve) and style plugins (width, wobble, inline, pixel) | roundness, plugin parameters | Role-aware: dots, counters and protected parts keep their geometry. |
| 4 | Optical size and live area (GR9, GR14) | size | |
| 5 | Modifiers: slash, badge, plus/check, level (GR12, GR15) | modifier, level | Always after the style: slash∘fill and fill∘slash overlap only 0.70. |
| 6 | Frame (GR6) | — | Always the last geometric transform. On slash chains the frame invariant goes from 59% to 100%. |
| 7 | Grid fit, pixel clamp (GR9, GR12) | size | |
| 8 | Colour roles (GR13) and animation tracks (GR11; Lottie import) | colour tokens, time | No geometry; these run live. |

### Transform contract

- **Shape:** a transform is a pure function `apply(master, params, ctx) → master` with no side effects. It declares the parameters it reads and its invariants.
- **Gap contract:** each transform declares the minimum gap it keeps, one stroke by default (GR7). A style that draws thin lines on purpose (inline, wobble) declares its own minimum, and the invariant test uses it.
- **Roles:** a transform reads roles from the base. It leaves dots, protected parts and parts tagged `round: false` unchanged unless it says otherwise.
- **Plugins:** new transforms (width, wobble, inline, pixel) use the same contract and need no change to the core. In the experiment each took 5–16 lines.

### Implications

- **Storage:** what ships is the base, the parameters, and the drawn masters that generation cannot reach.
- **Tooling:** the authoring tool edits transform parameters or drawn masters, never the raw paths of generated variants.
- **Testability:** each transform has invariant tests keyed to its rule, and the generate-or-draw regression test covers every shipped variant.
- **Runtime:** generated variants that the runtime can compute (weight, size, colour) can come from the base on the device. Variants that need boolean geometry (fill, slash, badge) are generated at build time and ship as paths.

### Where the code stands (gaps)

1. The pipeline is fixed inside `SVGIcon`, not a list of named transforms.
2. Exact masters replace the pipeline. The build manifest, which chooses per variant, comes with the packager.
3. Modifiers work on SVG strings after emit. Topology versions exist only in `experiments/glyph-model/`.
4. Roles are computed at render time. They are not stored in the base, and a designer cannot override them.
5. Parameters and animation tracks are not one vector or one format.

## Where each transform runs

A transform runs in the browser only if its measured cost fits its stage
on a mid-range phone; everything else is generated when authoring and
ships as files. `render-cost.budget.json` assigns each transform a stage,
and `node scripts/render-cost.js` measures it in Chrome at 4× CPU
throttle and fails when a budget is broken.

| Stage | When it runs | Budget (p95 at 4×) |
|---|---|---|
| `runtime` | every render of every icon | 0.1 ms per icon |
| `animation` | every frame of an animating icon | 0.5 ms per frame |
| `lazy` | once per distinct glyph per theme, built on demand through the shared cache (`TopoIconCache`); repeats are cache hits | 8 ms per build (half a frame) |
| `build` | when authoring; ships as files | none |

**Page budget.** A typical page has 100 icon instances and 25 distinct
glyphs. On that page, at 4×:

- first render of pre-built paths: within one frame (16 ms);
- a theme switch that changes weight and size, rebuilding every distinct
  glyph through `cache.warm()` (4 ms idle slices; the page keeps the old
  icons until the new ones are ready): no main-thread task longer than
  one frame (16.7 ms), and at most 250 ms of main-thread work in total.

A per-icon budget alone cannot answer whether a page stutters: a lazy
build is paid once per distinct glyph, never per instance, and warm()
spreads the builds over idle time. So `lazy` transforms carry both a
per-build budget and the page budget.

| Transform | Stage | Why |
|---|---|---|
| Emit an exact or pre-built path (GR1), cache hit | runtime | a lookup or a copy |
| Colour (`currentColor`, CSS) | runtime | free |
| Render from topology, emit | lazy | once per glyph |
| Weight (GR4/GR5), small size (GR9), roundness (GR10), filled weight (GR5), badge (GR12) | lazy | a few ms per build; page budget holds |
| One morph frame (GR11) | animation | per-frame |
| Slash, disc badge (GR12), pixel grid (GR16), morph pair preparation | build | searches (knockout and sliver, corner, coverage) cost 8–110 ms per build |

`render-cost.js` reports the measured numbers for every transform and
for on-demand pages (100/25 and 300/60: first render, weight switch, size
switch, theme switch, sliced theme switch). First render of a page at a
non-default theme is reported, not budgeted: the default theme ships
pre-built paths, and a page shows them until the theme's icons are warm.

**GR17 path.** `node scripts/morph-cost.js --model <package>/model.bin`
measures the same pages on the morph runtime (stored paths through
TopoCore; other weights, deltas and filled anchors through TopoVariant),
including a theme switch built in 4 ms slices. It runs on a package, so
private sets run locally.

**Direction.** Weight and size reach the `lazy` budget today through
faster offsetting, decoding and emitting. The floor is per-point
arithmetic on build-time data plus emit (`point_apply`, measured as a
reference): a weight modulation along precomputed normals would make a
theme switch on the typical page a few ms in total.

## Roles vocabulary (source files)

XMDS colour-codes shapes for its weight generator. The roles map one to
one, so existing source files import without re-tagging:

| XMDS colour | Role |
|---|---|
| purple (grow as faux weight) | `grow` |
| green (protected) | `protected` |
| red (knockout 4× stroke) | `knockout(4)` |
| white (knockout 3× stroke) | `knockout(3)` |
| black (knockout 1× stroke) | `knockout(1)` |

GR3 infers roles when a source has none; an imported colour code wins
over inference.

## Exporters

Generated and approved output leaves the tools as files that existing
pipelines already consume. In order of cost:

1. **SVG families in the asset-library layout**: one file per coordinate,
   named `<name>_<Style>_<size>_WGHT<weight>_<mode>.svg`, a 24×24 viewBox,
   solid black fill. Raster, React, native and Android packaging then run
   unchanged.
2. **Design-tool round trip**: read master frames and their colour codes,
   write generated variants back into the existing size / style / weight
   components, and keep designer edits as overrides through regeneration.
3. **Font-tool sources**: point-compatible masters, size-detail masters as
   glyph swaps over a size range, axes for the icon-font route.

- **Static SVG family (implemented):** `scripts/export-svg-family.js` writes one SVG per style × weight × size with a configurable file-name pattern. Exact masters are written unchanged; every other file is generated and marked `generated` in `manifest.json` for review. This is the build-time stage for transforms too slow to run at render time.

## Scoreboard (top-line metrics)

Every rule PR reports these on a product slice, against how the product
consumes icons today (one static SVG module per icon, style and weight;
sizes by scaling; color by `currentColor`):

| Metric | What is measured |
|---|---|
| Bytes | gzip of what the page ships: baseline modules (one bundle, and per-file chunks) vs topoicon data + runtime |
| Assets | files the page loads |
| Runtime | extra main-thread ms to render every slice coordinate once; memory held by the decoded model |
| Callsite | lines to switch an icon, change its weight, theme it (documented per API shape) |
| Authoring | masters per glyph a designer authors |

`python3 scripts/scoreboard.py` computes them. `scoreboard.budget.json`
holds a budget per slice; the script exits non-zero when a guardrail
breaks. A product slice keeps `max_bytes_ratio` below 1, so topoicon
must stay smaller than today's delivery. The CI slice (Lucide) records a
regression ceiling instead, because stroke-authored SVG modules are
already very small. Private product slices run locally with
`--baseline-dir` and `--slice`.

**Per-glyph bytes.** The target is that shipping every variant of an icon
costs about what its one default SVG costs today (ratio 1.0).
`python3 scripts/glyph-bytes.py --masters <manifest> --package <dir>`
reports, per glyph, gzip bytes of the default SVG, today's full SVG set,
the glyph's package slice, its anchors (with and without topology) and
its one base path, each divided by the default SVG. Shared code is
reported once. Private sets run locally; nothing private is committed.


**Measured against a production library's drawn variants** (58 slash glyphs, 35 plus/check badge glyphs, outline 500; overlap = intersection over union of the rendered pixels):

- **Slash angle:** always 45°. The median deviation is 0.0°, and fitting the glyph's live-area diagonal instead is worse (median 3.7° off). Slash angle has no correlation with the glyph's aspect (r = −0.17). The "leans toward an X" look comes from the **direction**: 54 of 58 run top-left to bottom-right; the glyphs that flip (moon crescent, phone handset) run along the other diagonal, so the slash crosses them in an X. Circle is the ⊘ convention.
- **Direction rule:** the slash flips when the top-left cut removes `FLIP_RATIO` = **2.4×** the ink of the other cut. This was 1.5, which flipped 8 glyphs the library does not flip. The new value matches 56 of 58; the misses are circle (convention) and one measurement artefact.
- **Length:** the bar's round cap ends 0.8u from the frame (median; p10 0.7u, p90 1.3u). Our cap ends 1.0u from it; the difference is inside the half-pixel snap.
- **Badge convention (`overlayStyle: 'disc'`):**
  - **Disc:** a solid disc of radius 6u, a quarter of the frame, in the bottom-right corner and touching the frame.
  - **Mark:** the plus or check is knocked out of the disc, with an arm of 0.65 R and a stroke of 0.29 R.
  - **Base trim:** the base glyph is trimmed one base stroke (2u) around the disc, with rounded cut ends.
  - **Corner:** the disc moves only when its knockout in the bottom-right would cut at least 40% of the glyph's ink (`DISC_MOVE_SHARE`). It then goes to the corner that cuts the least, if that cuts under 25% as much (`DISC_CORNER_RATIO`). This matches 34 of 35 placements; the miss is camcorder, which the library puts bottom-left.
  - `'strokes'` stays the default for stroke sets (Lucide).
- **Overlap with the shipped variants:**

| | Before | After |
|---|---|---|
| Slash, mean (median) | 0.887 (0.980) | **0.947** (0.981) |
| Badges, mean (median) | 0.499 (0.500) | **0.876** (0.920) |

  - **Worst remaining:** badges on camcorder (the corner), smart glasses and location pin. There, the drawn variant also redraws the base around the badge.
  - **Tests:** `test/rules/gr12-disc-badge.test.js`.

### GR13 — Colour roles (duotone)

- **Intent and user impact:** a theme paints the secondary parts of an icon (a badge, a check, a level, rain) in a second colour without a separate icon file. Users see the same glyph with the emphasis the theme wants.
- **Inputs:** a per-surface role (`primary` default, `secondary`) on a master, and for exact masters a per-path role. Both are authored, for example from a design tool's colour codes. `colors.secondary` defaults to `var(--icon-secondary, currentColor)`, so a theme sets it in CSS with no re-render.
- **Behavior:** the renderer groups surfaces by role and paints secondary surfaces with the secondary colour. Roles survive weight offsets, size changes and morph frames. An exact master paints each path by its own role.
- **Invariants:** a master without roles emits one ink path, exactly as before. A role never changes geometry.
- **Flags:** a morph frame where a secondary surface merges with a primary one (the role is ambiguous), and a filled variant whose secondary parts are knocked out instead of separate.
- **Format:** v4 extension bit 2 (one byte per surface); the exact path flags byte bit 1.
- **Automatic roles** (`topology/color-roles.js`, `TopoColorRoles.assign`). The iconographic roles choose the colour roles; SF Symbols' hierarchical and palette layering is the reference. An authored role always wins.
  - **Primary:** the main body, the surface with the most ink.
  - **Secondary:**
    - interior detail inside the main body's hole (a check in a circle, text lines, level bars);
    - modifiers in the GR12 zone, the right side of the frame (a plus, a check, a badge);
    - small marks with less than half the body's ink (dots, rain).
  - **Part of the body:** a single small part next to the body on its centre line (a bell's clapper, a battery's terminal) stays primary.
  - **Ambiguous:** two parts of comparable mass and nothing smaller. The glyph stays one colour and is flagged for an authored role.
  - **Filled glyphs:** a glyph whose mark is a knockout (a check cut into a disc, a keyhole) lists it in `knockouts`, and the emitter paints that knockout in the secondary colour.
  - **Morph frames:** roles are computed per master, so they follow morph frames.
- **Measured** on Lucide:
  - the 12 former hand tags in the demo: 12 of 12 glyphs, 30 of 30 surfaces;
  - 20 glyphs it was not tuned on, judged by eye: 19 right; the miss is camera-off, where the slash is merged with the body;
  - over all 2,410 glyphs: 1,398 get a secondary part, and 301 are ambiguous and stay one colour.
  - The demo no longer has a hand-tag list.
- **Tests:** `test/rules/gr13-color-roles.test.js` checks the hand tags, the untuned glyphs, the ambiguous flag, the authored override and filled knockouts.

## Tests and observation

- `test/rules/<rule>.test.js` holds each rule's fixture assertions. Test
  names start with the rule id, for example `GR4: protected dots keep
  their area`.
- `test/rules/invariants.test.js` checks invariants over every shipped
  Lucide icon.
- `npm run rules:report` writes `dist/rules-report.html`: for each rule
  and fixture glyph, the input and output side by side, the rule's
  metrics, its flags, and the scoreboard. `--model <v3.bin>` runs it on a
  private set encoded with `encode_v3.py --svg-dir`.
- CI uploads the report and the scoreboard for every pull request.
