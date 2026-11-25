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

### GR6 — Frame constraint

- **Intent / impact:** heavy weights never touch or cross the 24×24 edge,
  so icons do not clip or look off-centre in a button.
- **Inputs:** the generated outline.
- **Behavior:** if the ink bounds exceed the frame, scale the ink about
  the frame centre by the smallest factor that brings it inside.
- **Invariants:** every generated outline is inside `[0, 24]²`.
- **Flags:** a scale below 0.97 (the drawing needs room at heavy weights).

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

### GR13 — Colour roles (duotone)

- **Intent and user impact:** a theme paints the secondary parts of an icon (a badge, a check, a level, rain) in a second colour without a separate icon file. Users see the same glyph with the emphasis the theme wants.
- **Inputs:** a per-surface role (`primary` default, `secondary`) on a master, and for exact masters a per-path role. Both are authored, for example from a design tool's colour codes. `colors.secondary` defaults to `var(--icon-secondary, currentColor)`, so a theme sets it in CSS with no re-render.
- **Behavior:** the renderer groups surfaces by role and paints secondary surfaces with the secondary colour. Roles survive weight offsets, size changes and morph frames. An exact master paints each path by its own role.
- **Invariants:** a master without roles emits one ink path, exactly as before. A role never changes geometry.
- **Flags:** a morph frame where a secondary surface merges with a primary one (the role is ambiguous), and a filled variant whose secondary parts are knocked out instead of separate.
- **Format:** v4 extension bit 2 (one byte per surface); the exact path flags byte bit 1.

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
