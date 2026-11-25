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
  feature narrower than two strokes, for example a dot);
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

## Where each transform runs

A transform runs at render time only if it is cheap on a mid-range phone
and must react to theme tokens without shipping every combination.
Everything else is generated when authoring and ships as files.
`render-cost.budget.json` assigns each transform a stage, and
`node scripts/render-cost.js` measures it in Chrome at 4× CPU throttle.
A transform marked `runtime` must stay at or below 0.1 ms p95 per icon,
and one marked `animation` at or below 0.5 ms p95 per frame; the script
fails when either is broken.

| Transform | p95 per icon, desktop | p95 at 4× throttle | Stage |
|---|---|---|---|
| Emit an exact or pre-built path (GR1) | 0.01 ms | 0.01 ms | runtime |
| Colour (`currentColor`, CSS) | free | free | runtime |
| Render from topology (no change) | 0.06 ms | 0.26 ms | build |
| Weight (GR4/GR5) | 1.46 ms | 6.06 ms | build |
| Small size (GR9) | 1.74 ms | 7.25 ms | build |
| One morph frame (GR11) | 0.06 ms | 0.27 ms | animation |
| Prepare a morph pair | 25.7 ms | 104 ms | build |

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
- CI uploads the report, the scoreboard and the render cost for every pull request.
