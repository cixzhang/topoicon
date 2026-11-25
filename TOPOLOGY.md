# TOPOLOGY — the topological icon representation

Cindy's representation for themeable icons (stated 2026-11-23): an
icon is a set of **exclusive (disjoint, non-overlapping) surfaces**.
Each surface is bounded by loops and may have holes. Each surface
carries a **fixed node count** (the interpolation contract — two
states of a surface interpolate iff they share the same surface/hole
structure and the same node counts) and its own **independent
attributes** (color, fill, stroke, animation).

This document is the stress test (Phase 1), the demo (Phase 2), the
adjustment rules (Phase 3), and the size/perf measurements (Phase 4)
— plus the fill-rules test (§14), which validates the derivation
story: the filled form is derived from the outline by operation.

## TL;DR

- **The representation holds for the entire Lucide set: 2,410/2,410
  outline icons decompose into disjoint surfaces with holes, 0
  failures, reconstruction XOR 0.0 (geometrically exact).** The filled
  set is 1,810/1,810 as well.
- **The donut claim is half right.** A surface with exactly 1 hole is
  the canonical form for a closed single-loop shape (66 of 111
  one-shape icons, 59.5%), but it is not the dominant form overall:
  single-surface icons are only 26.3% of the set, and most of those
  are multi-hole (55.6%). The dominant surface is 0-hole (63.6%) —
  bands and dots, which have no outline variant by the per-glyph
  rule (FINDINGS.md §9).
- **Fill vs outline is a derivation, not a transformation.**
  Outlining turns each boundary loop of a filled shape into a donut,
  so a filled shape with n loops outlines to n donuts (component
  count 1→n); the union then fuses touching donuts. The format stores
  one canonical structure (the filled form) and derives the other.
  The 1→n rule (per ring-type surface; band-type surfaces are
  identity) predicts the outline surface count exactly for
  57.1% of icons; the rest differ by fusion, in one direction only.
  Constructively deriving the outline from the filled form
  reproduces the real outline structure in only 20–26% of a
  100-icon sample — the filled variants are independent redraws,
  so the rule is exact for authored structures, not for redraws
  (§7).
- **Node counts must come from curvature, not from the source.**
  Fixed-48 arclength resampling with corner preservation holds
  <0.05u error on 52/67 sample loops; the tail (r=1u round caps,
  near-cusp folds) needs 96–192+ nodes. Resampling to a loop's own
  control-point count is bad (max error 1.40u).
- **The two discrete topology-change events are hole death and tear
  birth.** Neither interpolates through; both parameterize
  continuously (hole radius, tear length) and jump at a threshold
  keyframe.
- **The optical calculations rebuild in topological space (§11):**
  a hole dies when the offset reaches its inradius, a gap closes
  at half its width — critical values computable in advance from
  structure, with the probe oracle demoted to verification. The
  topological δ prediction agrees with the empirical
  weight-comp δ within 0.02u on 2,333/2,410 icons (96.8%), the
  2u-gap cluster (974 icons at δ = 0.25) is exactly the
  visibility rule on 2u gaps, and the 24 divergences beyond the
  probe-noise band were each adjudicated — in nearly every case
  the rule is right and the probe misleads (split-masking,
  degenerate contours, bbox waist overestimation); user-group is
  the one case the rule loses, by 0.05u.
- **The demo proves morphing within a signature (§10):** 9 morph
  pairs across 3 signature groups render cleanly; surfaces morph
  independently; hole death and tear birth are parameterizable
  with measured thresholds (O→C jumps between tip y=3.0 and 3.5;
  tangent contact does NOT open a ring under DIFFERENCE but DOES
  merge under UNION). The catastrophic failure mode is start-point
  alignment: the naive control spins (18× node travel).
- **Size and perf (§12):** the resampled form is ~20× the WOFF2
  per-glyph share, but the control-point form is ~1.25× the
  gzipped SVG — store compact, resample on demand. Setup is
  milliseconds (conversion 81 ms/icon, derivation 24 ms/icon,
  resample ~5 ms/loop); a morph step is 24 µs; a morph frame
  renders no slower than plain SVG.
- **The constraints, visualized (§13):** `topology/constraints.html`
  draws each icon's binding limit — the hole that dies first, the
  gap that closes first, the notch that splits. Gap-bound is the
  norm (63.5%); the median icon's δ_max is exactly 1.0u (the 2u-gap
  cluster); the topological δ prediction matches the empirical
  weight-comp δ exactly on 88.3% of icons (mean |diff| 0.0026u).
- **The fill rules derive the filled form from the outline (§14):**
  Cindy's four patterns (islands→holes, bridge cut, hole loss,
  per-hole fill) test at 99.0% / 39.4% / 93.0% / 37.3% on the
  1,810 shared icons, and a generator built from them matches its
  master exactly on 520 icons (28.7%) and reproduces the structure
  on 1,179 (65.1%). The misses are dominated by three things the
  rules do not decide: the 2-hole cut-vs-fill-one choice (no
  geometric discriminator exists), the multi-hole mode (a semantic
  call), and open-band filling (225 surfaces the masters fill that
  the rules keep hollow — the single biggest refinable gap).

## 1. The representation

As Cindy stated it (2026-11-23, three messages):

> "It should represent loops, surfaces with various holes, then
> attach a set amount of nodes to enable transformation and include
> exclusive surfaces that dont overlap. An icon is perhaps a set of
> these with independent attributes."

> "I think something like a donut can represent most single shape
> icons. solid shapes without holes prevent us from adding outline
> versions but might simplify representation for things like dots."

> "I wonder if it's possible to really stress test this concept and
> express any lucide icon as a set of surfaces with varying number
> of holes"

Unpacked into a spec:

- **Surface.** A connected region of ink. Bounded by one outer loop
  plus zero or more hole loops. Surfaces are exclusive: no two
  surfaces overlap, touch, or nest — nesting is expressed through
  holes (an island inside a hole is a separate surface at a deeper
  nesting level, not part of the outer surface).
- **Loop.** A closed boundary: the outer loop of a surface, or a
  hole loop. Loops carry a fixed node count — the interpolation
  contract. Two states of the same surface interpolate iff they
  share the surface/hole structure and the node counts match loop
  by loop.
- **Hole.** A loop inside a surface that removes ink. A surface
  with exactly one hole is a **donut** (annulus/ring).
- **Attributes.** Per surface, independent: color, fill, stroke,
  animation. Multicolor falls out as per-surface color; animation
  as per-surface node transformation over time.
- **Icon.** A set of surfaces. (Plus, per the format sketch in §8:
  a second color is another structure combined with the first — an
  icon is one or more structures.)

Two claims were under test:

1. **"A donut can represent most single-shape icons"** — a 1-hole
   surface is the canonical single shape: outline = ring with a big
   hole, filled = the hole collapsed to zero, so the FILL axis IS
   the hole radius (generalizing the hole-collapse derivation in
   `generated/fill_fix.py`).
2. **"Solid shapes without holes prevent outline versions but
   simplify things like dots"** — 0-hole surfaces can't gain an
   outline without a topology change, which is fine per the
   per-glyph participation rule (FINDINGS.md §9): dots just don't
   do outline.

## 2. The stress test

### Method

`src/topology.py` (`analyze_icon` + `decompose`):

1. Convert each Lucide outline SVG to filled outlines with
   `src/convert.py` (picosvg stroke expansion + pathops), reusing
   the compiler's existing conversion.
2. Boolean-union the shapes into disjoint ink
   (`build_font.union_paths`, which simplifies with
   `fix_winding=True` and drops sub-0.1u² sliver contours).
3. Decompose the unioned path by contour nesting depth (via
   `Path.contains` on each contour's first point — exact on unioned
   paths, where contours are nested or disjoint, never tangent):
   even depth (0, 2, 4, …) = a surface's outer loop (depth 0 is
   top-level; depth 2+ is an island inside a hole — a separate
   surface, since it is a separate connected component of the ink);
   odd depth = a hole of the surface one level shallower that
   contains it.
4. Verify by rebuilding the union from the surfaces and measuring
   the XOR area against the original union — the decomposition is
   only a regrouping of contours, so this must be ~zero. A
   reconstruction XOR above 0.1% relative area counts as a failure.
   A union area more than 1% above the sum of shape areas also
   counts as a failure (boolean op producing ink).

Degenerate cases are handled explicitly: conversion failures,
empty outlines, union failures, holes without a parent surface,
contour-accounting mismatches, and zero-area unions are all
recorded as failures with reasons. Self-intersecting source shapes
(simplify changes the contour count) and dropped slivers are
recorded as warnings, not failures — the union resolves them
deterministically.

### Results — the full outline corpus (2,410 icons)

**2,410/2,410 decompose cleanly. 0 failures.** Max reconstruction
XOR relative area: **0.0** (exact, every icon). Max union-area
excess over the sum of shape areas: 0.21% (numerical noise from
simplify/fix_winding, far under the 1% bound).

| Measure | Value |
|---|---|
| Surfaces total | 6,071 (mean 2.52/icon, median 2, max 15) |
| Surfaces per icon | 1: 633 · 2: 907 · 3: 432 · 4: 222 · 5: 77 · 6: 72 · 7: 16 · 8: 12 · 9: 17 · 10: 9 · 11: 2 · 12: 3 · 13: 3 · 15: 5 |
| Holes per surface | 0: 3,864 (63.6%) · 1: 1,523 (25.1%) · 2: 406 · 3: 145 · 4: 67 · 5: 32 · 6: 17 · 7: 8 · 8: 2 · 9: 6 · 10: 1 |
| Dot-like surfaces (0-hole, area ≤3.5u², max dim ≤2.6u) | 413 |
| Island surfaces (nesting depth ≥ 2) | 1,092 (682 icons, 28.3%) |
| Deepest nesting | depth 4 (5 icons: disc-2, disc-album, speaker, target, turntable); depth 2: 677 icons; depth 0 only: 1,728 |
| Icons with ≥1 holed surface | 1,849 (76.7%) |
| Icons all 0-hole (FILL has no effect) | 561 (23.3%) |
| Outer-loop nodes | min 9 · median 21 · mean 27.6 · max 199 |
| Hole-loop nodes | min 3 · median 9 · mean 12.9 · max 125 |
| Total loops | 9,507 |

Data: `dist/topology.json` (per-icon records + summary).

Extremes, for a feel of the range:

- **Most surfaces (15):** kanban-square-dashed,
  square-dashed-kanban, square-dashed-text, text-select,
  text-selection — dashed strokes break into many disjoint bands,
  one surface per dash.
- **Most holes on one surface (10):** film (the film-strip frames);
  9: ship-wheel, grid-3x3, grid-3-x-3, grid.
- **Deepest nesting (depth 4):** target — three concentric rings,
  each an island inside the previous ring's hole (depths 0–5 over
  six contours).

### What the numbers say about the shape of the set

Most icons are multi-surface (73.7%), and most surfaces are 0-hole
(63.6%). The typical Lucide icon is not one donut — it is two or
three disjoint ink regions, most of them solid bands. The donut is
the second-most-common surface (25.1%), and the multi-hole surface
is common (1,049 surfaces with ≥2 holes, 17.3%): when strokes
touch or cross, they fuse into one connected ink region, and the
enclosed negative spaces become its holes. `home` is the textbook
case — one surface, two holes (the attic and the door voids).

The 0-hole area histogram has a clean structure: the smallest
possible 0-hole surface is π ≈ 3.14u² (a zero-length round-cap
line expands to an r=1 circle), all 413 dot-like surfaces sit at
3.15–3.17u², and there is a gap with no surfaces at all between
3.17 and 3.83u². The dot threshold (3.5u²) sits inside that gap —
it is a property of the data, not a guess. Above the gap, 0-hole
surfaces are stroke bands: [5,6)u²: 244, [7,8)u²: 319 (including
the r=1.5 filled dots like tag's, area ≈7.07 — geometrically
indistinguishable from a short band), and 1,807 surfaces at
≥20u², up to 198.28u².

One caveat the histogram exposes: the representation sees geometry,
not intent. A filled dot drawn as a circle with a stroke (tag's
dot) expands to the same geometry as a short stroke band — the
surface alone cannot tell you it was meant as a dot. Intent-level
attributes ("this surface is a dot") must come from the source
classification (`src/classify.py` knows `both`), not from the
decomposition. The representation carries attributes; it does not
infer them.

## 3. The donut claim — verdict: half right

Two readings, two verdicts:

**Reading A — "single-shape" = single-surface icon.** 633 icons
are a single surface (26.3% of the set). Of those, only 167
(26.4%) are 1-hole donuts; 114 (18.0%) are 0-hole, and 352
(55.6%) are multi-hole. Under this reading the claim is **false**:
the majority of single-surface icons are multi-hole fused shapes,
not donuts. Single-surface donuts are 167/2,410 = 6.9% of the set.

**Reading B — "single-shape" = drawn as one source shape.** Only
111 icons (4.6%) are drawn as a single SVG shape. Of those, 66
(59.5%) are single-surface 1-hole donuts, 33 (29.7%) are
single-surface 0-hole, 11 (9.9%) are single-surface multi-hole
(bitcoin, bluetooth, bold, book, clef-treble, command,
headphones, heart-handshake, infinity, letter-b, slice — single
paths that cross themselves and enclose several voids), and 1
(unlink-2) is two surfaces from one path with two disjoint
subpaths. Under this reading the claim is **true, barely**: most
one-shape icons are donuts — but one-shape icons are a small
minority of the set, and the donut share (59.5%) is not dominant.

The honest summary: the donut is the canonical form for a closed
single-loop shape — heart, circle, and 64 others are exactly that
— but it is one case among several, not the shape of the set. The
representation needs 0-hole surfaces as first-class citizens
(bands and dots, 63.6% of surfaces) and multi-hole surfaces
(17.3%), and the FILL-as-hole-radius story only applies to the
36.4% of surfaces that have holes. For the other 63.6%, FILL has
no meaning — which is exactly what the per-glyph rule (§9) is for.

There is a boundary case worth naming: a donut whose hole radius
goes to zero IS a solid 0-hole surface — the FILL axis endpoint.
So the 0-hole class contains both true dots/bands and
fully-collapsed donuts, and the decomposition cannot tell them
apart after the fact. A surface's hole-radius parameter is only
meaningful if the surface carries its history — which is what the
"independent attributes" are for: the representation is a snapshot
plus parameters, not just a snapshot.

## 4. Failure analysis — 0 failures, 3 failure-adjacent phenomena

No icon failed to decompose. Three phenomena are worth recording
because they are where a naive implementation would break:

**Sliver contours (27 icons, 119 total).** The union drops
sub-0.1u² boolean-noise contours: scatter-chart and chart-scatter
drop 20 each, palette and chart-quadrant 16 each, the tag family
(tag, tags, tag-x, tag-plus, plus vault, key-round,
circle-person-arms-spread, cheese) 4 each, and 15 icons drop 1.
Worst case is scatter-chart: 20 slivers, <2.0u² total upper bound
against an icon area of 111.3u² (<1.8%, and each sliver is
sub-pixel at any render size). The reconstruction XOR is 0.0 even
with them dropped — they are numerical dirt from the boolean op,
not lost ink. A decomposition that kept them would carry phantom
micro-surfaces; dropping them is correct, and the 0.1u² threshold
is far below the smallest real feature (π ≈ 3.14u²).

**Self-intersecting source shapes (12 icons, 12 shapes).**
file-video-2, file-video-camera, flag-triangle-left,
flag-triangle-right, hop, mouse-pointer, mouse-pointer-ban,
mouse-pointer-click, nut, send-horizonal, send-horizontal,
volume-x. The source path crosses itself (a paper-plane fold, an
arrowhead notch), so the stroke expansion self-intersects and
simplify changes the contour count. The union resolves these
deterministically (nonzero winding), and the decomposition of the
resolved shape is clean — but the resolution is a choice the
boolean op made, not a fact of the drawing. mouse-pointer-click
was already known as degenerate (themeability's inward-offset
probe fails on it). None of the 12 failed decomposition.

**Zero-length round-cap dots (signal-zero, wifi-zero).** The two
icons that vanish under butt caps in the Sharp build (FINDINGS.md
§4) decompose fine at default: the zero-length line expands to
an r=1 dot, one 0-hole surface, area 3.2u². They are the purest
dots in the set — and the proof that 0-hole surfaces are load-
bearing: without them, these icons have no representation at all.

## 5. Render proof

16 icons spanning 0-hole, 1-hole, multi-surface, dot, and
failure-adjacent cases (heart, circle, minus, x, loader-circle,
home, settings, target, circle-dot, eye, signal-zero, tag,
disc-2, kanban-square-dashed, film, file-video-2):
`topology/render_proof.py` renders each icon's original SVG, its
surface reconstruction (one filled path per surface: outer loop +
hole loops), and a color-coded surface map, and pixel-diffs
original vs reconstruction at 96px.

Visually, original and reconstruction are identical in all 16
rows (`topology/renders/proof.png`, QA'd by eye). The pixel diff
is nonzero — strong-diff pixels (>32 in any channel) range from 0
(circle) to 482 (eye), mean diff 0.016–5.948 — but an edge-band
check settles what it is: **every strong-diff pixel in all 16
icons falls within a 1px-dilated edge band; 0 fall outside.** The
amplified diff images (`*-diff.png`) show only thin 1px fringes
tracing the icon edges. Skia rasterizes a stroked path and its
expanded filled outline with slightly different edge coverage —
a rasterization artifact, not a geometry difference. The geometry
is exact (XOR 0.0); the rasterizer disagrees with itself by a
sub-pixel at boundaries.

The surface maps confirm the decomposition reads correctly:
settings shows the gear ring + inner ring in two colors; target
shows three nested rings in three colors; circle-dot shows the
ring + red dot island; kanban-square-dashed shows 15 dash
surfaces; film shows one surface with 10 holes.

## 6. Node-count normalization

The interpolation contract needs a fixed node count per loop — but
which count? Measured on 67 loops from the 16 render-proof icons
(`topology/renders/diff.json`, `resample-nscan.json`), error =
max distance from original flattened vertices to the resampled
polyline (chord/corner-cut error, SVG units; the reverse direction
is trivially zero since resampled points lie on the original
boundary — an earlier version of the test measured the wrong
direction and reported all zeros, caught and fixed).

| Resampling | Max error | Median | Mean |
|---|---|---|---|
| Plain, own control-point count | 1.4045u | 0.2089u | 0.3581u |
| Plain, fixed 48 | 0.5811u | 0.0293u | 0.0789u |
| Corner-preserving, fixed 48 (20 loops w/ corners) | 0.4624u | 0.0042u | 0.0634u |

Minimum node count for <0.05u error (corner-preserving): 32 nodes
suffice for 46/67 loops, 48 for 52/67 (77.6%), 64 for 54/67, 96
for 59/67, 128 for 62/67, 192 for 66/67; one loop (file-video-2's
outer, a near-cusp fold) still reads 0.0523u at 192 nodes.

Findings:

- **Resampling to a loop's own control-point count is bad** (max
  1.40u): control points are sparse on long curves — a cubic with
  4 control points resampled to 4 points is 4 chords. The node
  count must be chosen from the geometry, then held fixed across
  states.
- **Corner preservation fixes corners, not curvature.** It drops
  rectangular holes to 0.0u error (home hole: 1.40u → 0.0u at
  own-count; film holes: 0.12u → 0.0u at fixed-48) and saves a
  whole node tier for 10 loops — but the stubborn loops are smooth
  curves with small radii: loader-circle's outer (r=1u round caps,
  needs 192 nodes), settings' hole (192), x's outer (192), home's
  hole (192). Chord error on a radius-R curve scales as L²/8R, so
  the binding constraint is the smallest radius in the loop, and
  the node budget must follow curvature.
- **A fixed global count is the wrong normalization.** What the
  contract needs is the same count across states of one surface,
  with the count chosen per loop from its curvature (enough nodes
  that chord error stays under threshold everywhere). A fixed 48
  is a reasonable default (78% of loops), not a rule.

## 7. The filled comparison — outline is a derivation

The filled set (lucide-extended, 1,810 icons) decomposes cleanly
too: **1,810/1,810, 0 failures**, 3,792 surfaces (mean 2.10/icon
vs 2.38 for the same icons' outlines). Holes per surface: 0:
2,743 · 1: 622 · 2: 240 · 3: 129 · 4: 33 · 5: 15 · 6: 6 · 8: 1 ·
9: 3. Single-surface: 790 (327 one-hole, 168 zero-hole, 295
multi-hole).

Cindy's resolution of the fill/outline tension (2026-11-23):

> A filled icon with a cutout is a donut (one surface, one hole),
> but its outline form is like TWO donuts — outlining turns each
> boundary loop into a donut, so a filled shape with n boundary
> loops (one outer + holes) outlines to n donuts, and the component
> count changes (1 → n).

Tested against the 1,810 shared icons: the prediction "outline
surface count = Σ over filled surfaces of (holes + 1)" holds
**exactly for 1,034/1,810 (57.1%)**. The mismatches are almost
entirely one-directional — actual minus predicted: −1: 490, −2:
169, −3: 60, −4: 18, −5: 14, −6: 8, −7: 3, −8: 4, −9: 1; +1: 6,
+2: 3. The outline has FEWER surfaces than the rule predicts
because outlining produces donuts that then **fuse**: separate
filled regions' outline rings touch or overlap, and the union
merges them into one surface (aperture: 7 filled surfaces → 1
outline surface with 7 holes; app-window: predicted 4, actual 1;
ambulance: predicted 5, actual 2). The +1/+2 cases (9 icons) are
redraw differences — the filled variants are redraws, not
derivations, so the two forms sometimes disagree on structure
(home: filled 2 surfaces / 0 holes vs outline 1 surface / 2
holes; search: filled 2/1 vs outline 1/1).

So the rule, stated precisely — with a correction from the
constructive test below: **outlining turns each boundary loop of
a RING-type surface into a donut (1→n per ring-type surface),
and the union then fuses touching donuts (≤n after union).** But
not every filled surface is ring-type. The filled corpus has (at
least) three correspondence types, and the 1→n rule covers only
the first:

- **Ring-type** — the filled region corresponds to a closed
  outline loop (heart, circle, square frame): outline = stroke
  each boundary loop. 1→n.
- **Band-type** — the filled region IS the outline stroke's ink
  (bars, dashes, dots: the align bars, minus): outline = the
  region itself (identity). 1→1. Stroking its boundary would
  produce a ring around the bar — wrong.
- **Chevron-type** — the filled region is a solid whose outline
  counterpart is an open polyline tracing only part of its
  boundary (arrowheads: the filled arrow is a solid triangle; the
  outline arrow is a shaft line + a chevron). Neither
  boundary-stroking nor identity reproduces it; the derivation
  needs skeleton information the filled form does not carry.

The component count changes in the ring step and again at
fusion, which is why outline is not a node transformation of
the filled structure: node transformations preserve topology,
and this changes it twice.

**Constructive validation (100-icon sample, `src/derive.py`,
first 100 icons alphabetically).** Actually deriving the
outline from the filled form and comparing structure (surface
count AND hole count) against the real outline icon: the naive
derivation (stroke every boundary loop) reproduces the structure
in **20/100** cases; a typed derivation (band-type surfaces kept
as-is, classified by bbox min-dimension < 3.0u — the threshold
sits in a natural dip of the filled corpus's min-dim histogram:
[2,3): 486 surfaces, [3,4): 97, [4,5): 215) reproduces it in
**26/100**. The typed classifier is weak because compact bands
defeat the bbox signal: an arrowhead is a big filled triangle
(min-dim ~8u) whose outline counterpart is an open chevron, so
it is misclassified as ring-type — and the dominant mismatch
pattern is exactly that (arrow-*-square/circle, badge-*: derived
2 surfaces / 2 holes vs real 2 / 1 — one extra hole from
stroking the arrowhead). Where the structure does match, the
geometry is close but not identical (heart: derived area 130.7
vs real 118.96; circle: 138.7 vs 126.07 — the filled redraws
run ~10% larger).

The honest reading of both tests: **the 57.1% statistical match
and the 20–26% constructive match measure redraw agreement, not
derivation validity.** The filled variants are independent
redraws — they share the design but not the structure (filled
bars are drawn fatter than the outline strokes; filled regions
merge what the outline keeps separate). The 1→n rule is exact
for structures AUTHORED in the format, where each surface
carries its derivation type (ring/band) as an attribute and the
derivation is exact by construction; it cannot be validated
against independently redrawn variants. The statistical test
overstates the rule's coverage because band regions contribute
matching counts through identity, not through ring derivation.

The consequence for the format: **store one canonical structure
and derive the other, rather than storing both — with the
derivation type as a per-surface attribute.** The filled form
is the natural canonical one, because filled→outline is exact
(stroke each boundary loop with width w, keep band surfaces)
while outline→filled is lossy (recovering a loop's centerline
from its ring needs the stroke width and is approximate at
joins). The geometric classifier (bbox min-dim) is only a
fallback for legacy attribute-less sources, and a weak one.
Examples of the derivation's direction: heart 1/1 → 1/0, circle
1/1 → 1/0, target 3/3 → 3/2, eye 2/2 → 2/1, film 1/10 → 1/9
(outline surfaces/holes → filled surfaces/holes).

The alternative from the format sketch — the **donut resolution**
(base structure is the donut, filled = hole nodes moved to the
centroid, a node transformation with the topology in the data
unchanged) — survives for a different purpose: animation. A
derivation swap cannot interpolate, so a smooth FILL morph needs
the degenerate-node trick; its cost is that the filled state
carries the hole's nodes as dead weight (a compactness question,
measured in §12). Derivation is for the variant swap; degenerate
nodes are for the morph. Both mechanisms live in the format.

## 8. What the representation implies for the axes

### The format (Cindy's sketch, 2026-11-23)

- The format is a **starting topological structure with node
  transformations**. Weight, radius, and optical size are node
  transformations on the same structure: the nodes move, the
  topology in the data does not change.
- An **animation** is applying a new set of transformations —
  time-varying node transforms on the same structure.
- A **second color** is another structure we combine: each color
  gets its own structure, and an icon is one or more structures.
  (Duotone is the two-structure case: wash structure + line
  structure. Multicolor generalizes it to N structures.)
- **Fill vs outline is the tricky case** (resolved in §7): node
  transformations preserve topology, but fill↔outline changes the
  hole count and the component count, so it is not a node
  transformation. It is a derivation between two structures —
  store one, derive the other — except when a smooth morph is
  wanted, where the donut resolution (hole nodes → centroid)
  keeps the topology in the data unchanged at the cost of
  dead-weight nodes.

### The two discrete topology-change events

Every continuous axis in the system is node motion — until it
isn't. Two events change the topology itself, and neither can be
interpolated through:

- **Hole death.** A hole's radius goes to zero and the hole is
  gone: the surface loses a hole (genus decreases by one). The
  FILL axis is hole death parameterized by radius; the opsz axis
  is hole death parameterized by size (a hole dies when it drops
  below 1px); weight compensation is hole death guarded against
  (δ capped before any hole dies). The reverse event, hole birth,
  opens a hole in a solid surface.
- **Tear birth** (Cindy, 2026-11-23): the opposite of a hole
  disappearing is "an intentional tear growing from a space" — a
  slit growing from a point. A tear opens a closed shape (O → C),
  puts a gap in a ring, or splits one surface into two (a
  connectivity change). Parameterized by tear length: the geometry
  moves smoothly as the slit grows, and the topology jumps at the
  moment the slit connects two boundaries. The reverse event, tear
  healing, closes a gap — that is what happens at bold weight when
  two surfaces merge (20 icons merge at bold in the themeability
  report) and what the weight-compensation δ_fuse floor guards
  against.

Both events are scheduled as **keyframes**: the parameter moves
continuously up to the threshold, the topology jumps at the
threshold, and the parameter continues on the new structure. An
animation that crosses an event is two interpolations joined at a
keyframe, not one interpolation. The expander diagnosis
(FINDINGS.md §8.1) already measured these events without naming
them: the 13 contour-change icons in the 200-icon sample are
topology events during weight variation — a fixed-subdivision
expander cannot fix them, because the topology genuinely changes.

### Rebuilding the optical calculations in topological space

Cindy's question (2026-11-23): is this "rebuilding the optical
calculations in topological space"? Yes — and the rebuild changes
what is computed vs what is probed.

The opsz and weight-compensation work (GENERATION.md §9,
FINDINGS.md §11) currently operates on geometry with a **probe
oracle** guarding against topological side effects: δ is capped at
the largest offset with zero additional 16px deaths, found by
sampling offsets and counting deaths. The probe exists because the
geometry code cannot see the topology: the bbox δ_vis overestimates
wedge/crescent hole waists (ship-wheel's 8 wedges read 3.0u and
taper to a point), so the probe, not the formula, is authoritative.

Rebuilt in topological space, the limits are computable in
advance from the structure:

- a hole dies when the offset reaches its **inradius** (the radius
  of the largest inscribed circle) — so the hole-death offset is a
  property of the hole loop, computable before any offset is
  applied;
- a gap closes when the offset reaches **half its width** (both
  sides grow by δ) — so the gap-closure offset is a property of
  the loop pair;
- two surfaces merge when the offset reaches **half their
  separation** — the same rule, between surfaces.

The probe oracle becomes verification rather than the mechanism:
compute the critical values from structure, apply the offset, and
use the probe only to confirm no extra detail died. And opsz
becomes a **schedule of topological states keyed by size**: each
feature has a known death size (the render size at which it drops
below 1px), so the small-size form of an icon is the sequence of
events — collapse this hole, close that gap, drop this surface —
applied at their known thresholds, instead of a sampled
approximation. The payoff is exact critical values instead of
sampled probing, and one machinery serving weight, opsz, FILL, and
animation. Phase 3 derives the rules and cross-checks them against
the empirical numbers (§11).

### Per-axis summary

| Axis / variant | Operation on the representation |
|---|---|
| Weight | Node transformation (offset the loops); bounded by hole inradii + gap half-widths; topology events (merges) are keyframes |
| Optical size | Schedule of topology events keyed by size (hole deaths, gap closures, surface drops) + weight compensation within the same bounds |
| Fill / outline | Derivation between structures (stroke each boundary loop), not a transformation; or degenerate-node morph for animation |
| Radius | Node transformation at expansion time (join/cap style); static per structure, as before |
| Duo-tone / multicolor | One structure per color, combined |
| Animation | Time-varying node transforms on one structure; topology events as keyframes |

## 9. Files

- `src/topology.py` — decomposition, node resampling, flattening,
  full-set driver + summary. CLI: `.venv/bin/python src/topology.py
  [--workers N] [--out dist/topology.json] [--names ...]`.
- `dist/topology.json` — per-icon records (surfaces, holes,
  failure reasons) + summary. Per-icon critical values are added
  by Phase 3 (§11).
- `src/derive.py` — outline derivation from a filled structure:
  `outline_from_filled` (naive: stroke every boundary loop) and
  `outline_from_filled_typed` (band-type surfaces kept as-is).
- `topology/render_proof.py` — render proof + resample test.
- `topology/renders/proof.png` — 16-icon contact sheet (original
  vs reconstruction vs surface map); `*-orig.png`, `*-recon.png`,
  `*-map.png`, `*-diff.png` per icon; `diff.json` (pixel diffs +
  resample measurements); `resample-nscan.json` (node-count scan).
- `topology/demo.html` — interactive demo (§10); `demo_data.json`
  + `build_demo_data.py` (data build) + `demo_template.html`;
  `render_demo_strips.py` + `renders/demo-*.png` (15 frame
  strips); `DEMO-section.md` (the §10 text as delivered).
- `topology/measure_size_perf.py` + `topology/size-perf.json` —
  resampled serialization + perf (§12);
  `topology/measure_size_followup.py` +
  `topology/size-perf-followup.json` — control-point
  serialization, gzipped-SVG baseline, resampled dead weight,
  resample timing.
- `topology/constraints.html` — constraints visualization (§13);
  `constraints_data.json` + `build_constraints_data.py` (data
  build) + `constraints_template.html`; QA screenshots in
  `topology/renders/constraints-qa/`.
- `src/critical.py` — critical values + rules + cross-check
  (§11). CLI: `.venv/bin/python src/critical.py [--workers N]
  [--merge] [--crosscheck] [--verify]`.
- `dist/critical.json` — standalone per-icon critical records
  (2,410 icons; restored by the Phase 3 re-run after a
  mid-task overwrite with a 12-record sample — see §13;
  re-run again after the 2026-11-24 flatten fix with
  0/2,410 records changed).
- `topology/RULES-section.md` — the §11 text as delivered;
  `topology/renders/crosscheck.json` — fresh cross-check
  numbers; `topology/renders/inradius-verification.json` —
  64-hole inradius verification data.
- `topology/demo_critical.py` — rules demo driver (§11);
  `topology/renders/critical-demo.png` — 4-icon contact sheet
  (16px orig/comp at 8×, 48px orig/comp at 2× with binding
  feature in red) + `critical-demo.json` + per-icon PNGs.
- `topology/probe.py` — early probe script (superseded by
  `src/topology.py`; kept for reference).
- `FINDINGS.md` §13 — pointer section. `README.md` — pointer line.

## 10. DEMO — morphs and topology-change transitions

Phase 2 tests the representation dynamically: if an icon is a set of
exclusive surfaces with fixed node counts, then icons of the same
signature should morph into each other by node interpolation, and the
two topology-change events (hole death, tear birth) should be
parameterizable up to a measurable threshold. Both claims hold, with
the limits below.

Interactive page: `topology/demo.html` (self-contained, works from
`file://`, no CDN). Data: `topology/demo_data.json`, built by
`topology/build_demo_data.py` from the Phase 1 pipeline
(`src/topology.py` + `src/convert.py` + skia-pathops). Frame strips:
`topology/renders/demo-*.png`, built by
`topology/render_demo_strips.py` (same interpolation math as the page,
screenshotted with headless Chromium, visually QA'd — all 15 strips
by the demo author, and 7 independently re-QA'd by the Phase 1
author: both circle↔square strips, x↔plus, hole-collapse, both tear
strips, dots-merge, circle-dot↔badge-check; all matched the claims
in this section).

### Morphing within a signature

Nine morph pairs across three signature groups, all rendered at
t = 0, 0.25, 0.5, 0.75, 1 with no visible self-intersection artifacts:

| Pair | Signature | Nodes per loop | Max resample err | Mean node travel |
| --- | --- | --- | --- | --- |
| circle ↔ square | 1 surf, [1 hole] | 96 + 128 | 0.040u | 1.003u |
| circle ↔ heart | 1 surf, [1 hole] | 96 + 128 | 0.031u | 1.909u |
| square ↔ triangle | 1 surf, [1 hole] | 96 + 128 | 0.040u | 2.800u |
| hexagon ↔ octagon | 1 surf, [1 hole] | 96 + 96 | 0.042u | 0.868u |
| x ↔ plus | 1 surf, [0 holes] | 192 | 0.030u | 3.832u |
| check ↔ chevron-down | 1 surf, [0 holes] | 128 | 0.040u | 2.710u |
| minus ↔ check | 1 surf, [0 holes] | 128 | 0.040u | 2.796u |
| circle-dot ↔ arrow-down-circle | 2 surf, [1, 0] holes | ring 48+32, island 96 | 0.047u | 0.649u |
| circle-dot ↔ badge-check | 2 surf, [1, 0] holes | ring 64+96, island 64 | 0.0495u | 0.938u |

Method, per loop pair: flatten both loops at 0.05u, pick the shared
node count as the smallest n in [16, 24, 32, 48, 64, 96, 128, 192,
256] whose corner-preserving resample is within 0.05u on **both** loops
(Phase 1 finding: the count comes from curvature, then is held fixed
across states), match winding by signed area, align start points to
each loop's top-center point, then search all cyclic shifts for the
one minimizing total squared node distance. Surfaces within an icon
are matched by (holes desc, area desc); holes by centroid.

What the numbers say:

- **Node counts are driven by small-radius curves**, not by shape
  complexity. x ↔ plus needs 192 nodes because of the r=1 round caps
  at the arm tips; donut holes need 128 (tight inner curves). The
  largest count in a pair is the shared count — the format's
  interpolation contract is per-loop-pair, not per-icon.
- **Surfaces morph independently.** In circle-dot ↔
  arrow-down-circle the two rings are geometrically identical, so the
  ring sits perfectly still (0 travel) while the island morphs dot →
  arrow. In circle-dot ↔ badge-check the ring morphs circle →
  scalloped badge while the dot morphs dot → check. Each surface
  carries its own node count and its own transform — exactly the
  format's claim.
- **Corner-count mismatch does not break these morphs.** This was the
  expected failure and it did not materialize — for a structural
  reason: Lucide strokes have round joins, so the ink outlines are
  corner-free except at concave inner corners (30° test). square ↔
  triangle has 0 corners on both sides; the square's top corners
  converge into the triangle's apex and the mid-morph reads as a
  house/pentagon shape. The genuine mismatches (circle ↔ heart outer
  0 vs 1 corner; circle-dot ↔ badge-check outer 0 vs 8 scallop
  corners) morph cleanly — corners grow out of / dissolve into edges.
  A set with true polygonal corners (mitre joins) would be a sterner
  test; this set does not provide one.
- **Start-point alignment is the step that matters.** The naive
  control (circle ↔ square, raw contour starts, no shift search)
  measures 18.042u mean node travel vs 1.003u aligned — 18× — and
  the strip shows it: the morph spins, shrinking to a rotated diamond
  at t=0.5 instead of reshaping. The shift search's largest
  correction was x ↔ plus (shift 184/192, i.e. −8 nodes): the X's
  top-center point lands in the notch between its upper arms while
  plus's lands on the arm tip, so the top-center rule alone
  misaligns by 8 nodes and the search fixes it. Most other pairs
  needed shift 0 or −1/−2.
- **Rotation morphs bend.** x ↔ plus reads as a 45° rotation, but
  linear node interpolation moves nodes along chords, not arcs, so
  the arms bend slightly mid-morph (visible at t=0.5). A rigid
  rotation needs a rotation-aware interpolation, not plain lerp.
- **Two minor visual defects, both mid-morph only.** check ↔
  chevron-down shows a small kink at the V vertex at t=0.5–0.75 where
  the two different vertex angles meet. circle-dot ↔ badge-check
  grows its scallops slightly unevenly at t=0.25. Endpoints are exact
  (resample error ≤ 0.05u by construction).

### Hole death: donut → disc

The circle donut's hole loop (r = 9.02u, area 255.3u², 64 nodes) is
scaled toward its centroid. The geometry moves smoothly all the way
to radius 0: hole area falls as scale² (255.3 → 143.6 → 63.8 → 16.0 →
2.6 → 0.0u² at scales 1, 0.75, 0.5, 0.25, 0.1, 0). At scale 0 the
topology jumps — the hole is gone — but the hole's 64 nodes still
exist in the data, all sitting on the centroid: a degenerate loop
carried as dead weight until the structure is rewritten without it.
This is the fill axis made literal: outline is the donut, filled is
the collapsed hole, and the interpolation between them is a node
transform on one loop.

### Tear birth: O → C and one surface splitting into two

A tear is a dagger-shaped slit (1.5u wide shaft, pointed tip)
subtracted with a pathops DIFFERENCE each frame, parameterized by tip
position. The topology of every frame was measured with
`decompose()`, not assumed:

- **O → C** (ring: outer r=11, hole r=9; tear tip travels y=−1 →
  12): 1 hole for tip y ≤ 3.0, 0 holes for tip y ≥ 3.5. The measured
  threshold bracket is (3.0, 3.5]. Notably, at tip y=3.0 — the tip
  exactly tangent to the hole boundary — the topology is still a
  donut: point contact does not open the ring.
- **Split** (solid disc r=11; tear tip travels y=−1 → 25): 1 surface
  for tip y ≤ 23.0, 2 surfaces for tip y ≥ 23.5. Measured threshold
  bracket (23.0, 23.5]. Again, exact tangency at y=23.0 does not
  split the disc.

The tear is a boolean operation, not a node transform: it cannot be
interpolated through, only scheduled as a keyframe at the measured
threshold. The demo page renders tears as precomputed frame sequences
(10 frames each; each frame's loops resampled from the same
curvature scan as the morphs — up to 192 nodes for the C frame just
past the jump, 256 for the split frame with the tear tip at the disc
center, where the error is non-monotonic in n: 0.067u at 96, 0.077u
at 128, 0.051u at 192, 0.024u at 256; max frame error across all
three precomputed sequences 0.049u); node correspondence does not
exist across the event, because the loop set itself changes.

### Surfaces appearing and disappearing

- **Dot scales in from zero** (`circle-dot`): the island dot
  (r = 2.07u, 64 nodes) scales from its centroid while the ring stays
  fixed. At scale 0 the surface is invisible but still present in the
  structure. Appearing/disappearing needs no topology change — only a
  node transform on that surface's own nodes.
- **Two dots merge into one** (synthetic r=2 discs, center distance d
  from 8 → 0, pathops union per frame): 2 surfaces for d ≥ 4.2,
  1 surface for d ≤ 4.0. Unlike the tear, tangent contact **does**
  merge here: at exactly d=4.0 the union is already one surface.
  The asymmetry is real and worth recording — DIFFERENCE at tangency
  leaves the topology unchanged, UNION at tangency changes it — so a
  format scheduling these events must not assume a single tangency
  rule. Past the threshold there is one loop where there were two
  (peanut/vesica outline, collapsing to a single disc at d=0), so
  node correspondence across a merge does not exist either.

### Limits

- Morphing requires identical signatures. Nothing here interpolates
  across a signature change — that is what the keyframed events are
  for, and the events are boolean operations with measured thresholds,
  not interpolations.
- Alignment is a search, not a given. Top-center start + best cyclic
  shift worked for all 9 pairs, but the naive control shows the
  failure mode is catastrophic (spin, 18× travel), not gradual. A
  format shipping morphs needs the alignment step specified, not
  assumed.
- Linear node interpolation cannot rotate rigidly (x ↔ plus arms
  bend) and has no notion of feature correspondence beyond arclength
  position. Corner-count mismatch turned out not to matter for this
  stroke set, but a mitre-join set might behave differently.
- The tear/merge frames are precomputed booleans. A runtime format
  would need either the boolean engine at playback time or the frames
  baked in; the demo does the latter.
- Hole collapse leaves degenerate dead-weight nodes at scale 0. The
  format needs a rule for when a collapsed loop is dropped from the
  structure (a keyframe event, like the tear).

## 11. RULES — opsz and weight adjustment in topological space

Phase 1 showed every Lucide icon decomposes into exclusive surfaces
bounded by loops. This section rebuilds the optical calculations —
weight compensation and optical size — in that topological space.
The empirical build (`generated/weight_comp.py`,
`generated/opsz-comp-lucide.json` v3) operates on geometry with a
probe oracle guarding against topological side effects (extra 16px
deaths). Rebuilt here, the limits are computable in advance from the
structure: a hole dies when the offset reaches its inradius, a gap
closes at half its width. The probe oracle becomes verification,
not the mechanism — and opsz becomes a schedule of topological
states keyed by size, each feature carrying a known death size.

Code: `src/critical.py` (pure Python + pathops/fontTools, reusing
`src/topology.py`; no existing source file was modified). Data: a
`"critical"` key on every record in `dist/topology.json`
(2,410/2,410 icons, full-set run 646.8s on 4 workers), plus the
standalone `dist/critical.json`. Cross-check:
`topology/renders/crosscheck.json`. Demo:
`topology/demo_critical.py` → `topology/renders/critical-demo.png`.

All units are SVG units on the 24u grid unless noted. S is the
render size in px; at 16px, 1px = 1.5u.

### The rules

**R1 — hole death under offset.** A hole of inradius r (largest
inscribed circle radius) closes when the outward offset reaches r.
δ_hole = r. The inradius is computed geometrically from the
structure (coarse-to-fine grid search over the hole, distance to
the nearest flattened boundary segment), not by probing the
offset. The incenter — the stored `incenter_u` — is the FILL
collapse point: the last point of the hole to vanish.

**R2 — gap closure / surface merge.** Two ink regions separated by
a background gap of width w merge when the outward offset reaches
w/2 (each side grows by δ). δ_gap = w/2. A "gap" and a "merge" are
the same event seen from different loop pairs: every background
loop pair is a gap between two surfaces, so events are
deduplicated per unordered surface pair (the minimum over its
loop pairs). Gap widths are exact min segment-segment distances
on flattened polygons (0.02u); a midpoint `union.contains` test
separates gaps (midpoint in background) from walls (midpoint in
ink). Caveat: w/2 is exact for smooth head-on approach. When the
closest points sit on corners, the offset's corner arcs bulge
and the gap closes faster than 2δ — user-group is the measured
instance (probe death at δ ≈ 0.12 vs w/2 prediction 0.174, a
0.05u optimism; see the adjudication below). Computing the exact
corner-corrected closing rate from the corner angles at the
closest points is left as a refinement; the rule as stated is
accurate to ~0.05u on corner-involved gaps and exact otherwise.

**R3 — notch closure (split).** A notch — a background pocket in a
single contour — with mouth width w and pocket inradius exceeding
w/2 encloses a NEW HOLE when the offset reaches w/2: the contour
count rises (the empirical probe's "split"). A V-notch or a corner
never encloses a hole (its pocket vanishes before its mouth
closes: r_pocket ≤ w/2), so only pocket-verified notches count
(margin 0.02u: r_pocket > w/2 + 0.02). On a hole contour the same
geometry is a waist: both sides' pockets must exceed w/2.
δ_notch = w/2.

**R4 — topology-preserving weight offset.**
δ_max_topo = min(hole inradii, gap half-widths, notch
half-widths). Any offset below this preserves the surface/hole
structure exactly. `delta_max_topo_surviving_u` is the same
computation on the collapse-adjusted union (sub-1.5u holes/islands
with ink share ≤ 0.25 removed, mirroring
`generated/build_opsz.py`): the fair comparison for the empirical
δ_topo, which was measured on that adjusted union.

**R5 — visibility (a SIZE rule, not a topology rule).** A feature
of width w stays ≥ 1px at render size S iff (w − 2δ)·S/24 ≥ 1,
i.e. δ ≤ (w − 24/S)/2. At 16px: δ_vis = min over surviving
features of (w − 1.5)/2, with w = 2r for holes (inradius diameter
— the honest waist, unlike the bbox min-dim the empirical build
used) and w = gap width for gaps. A feature counts as surviving
iff w ≥ 1.46u — the probe's grow-test threshold (2 × 0.73u;
`evaluate_opsz` grows by t/2 − 0.02), so a feature at 1.47–1.49u
is alive by the verification convention and binds δ_vis to ~0.
Notch mouths do NOT participate: narrowing a mouth doesn't kill
the notch (the pocket survives); only closing it matters, and
that's topology (R3).

**R6 — opsz as a schedule.** Each feature has a known death size,
the render size at which it drops below 1px:

| feature | death size |
|---|---|
| hole | S_death = 24 / (2r) |
| gap | S_death = 24 / w |
| notch | S_death = 24 / (2 · r_pocket) — the POCKET dies; a sub-pixel mouth only makes the notch read as a hole |
| island | S_death = 24 / (2r_island) (island ink width) |

At each size threshold the corresponding event fires: collapse the
hole, close the gap (merge the surfaces), drop the island. Sorting
the death sizes gives the icon's opsz schedule
(`opsz_schedule`, largest size first). Death COUNTS at a size S
use the probe's 0.04u margin (a feature counts as dying iff
w < 24/S − 0.04, matching the probe's grow convention); the death
sizes themselves are exact.

### Measurement precision (stated honestly)

- Inradii: coarse-to-fine grid (adaptive L1 step ≤ 0.25u, L2
  0.05u, L3 0.01u), flattening tolerance 0.02u. Claimed precision
  ±0.03u — verified below.
- Gap widths: exact min segment-segment distance on polygons
  flattened at 0.02u. Converges under refinement: re-measuring
  the worst disagreements at 0.005u moves values by ≤ 0.01u.
- Notch search cap: mouths below 2.0u only (only these can bind
  δ ≤ 1.0u or die above 12px).

### Verification: the probe as oracle, not mechanism

**Inradius vs erosion probe.** For a sample of 64 holes across 19
icons, the offset at which the hole actually dies (erosion probe:
`hole_death_offset`, scanning upward for the first empty erosion
then bisecting — binary search is invalid because pathops regrows
an artifact loop when a region is eroded past zero, so emptiness
is not monotonic in δ) was compared with the geometrically
computed inradius. Mean absolute error 0.0024u, max 0.027u
(globe-off s0h1), 0 above 0.03u. Worst cases: globe-off 0.027,
donut 0.015, heart 0.010 (computed 5.591 vs probe 5.601).
Data: `topology/renders/inradius-verification.json`. One later
spot-check exceeded the ±0.03u claim: snail's spiral hole
(computed 1.089, erosion 1.055, error 0.034) — the spiral's
tight curvature strains the grid; the binding hole in the same
icon erred by 0.003. The ±0.03u precision holds for 64 of 65
holes checked; spiral/crescent holes are the known hard case.

**Merge rule (R2).** On clean two-surface pairs (no notches, no
hole death in range), the probed merge offset matches w/2:
a-arrow-down 1.150 vs 1.153 predicted (err 0.003), a-large-small
0.992 vs 0.999 (0.007), align-horizontal-distribute-center 0.998
vs 1.000 (0.002), circle-dot 3.495 vs 3.438 (0.057 — the residual
is pathops' point-contact behavior: contours join only on
overlap, not at exact tangency). Three further cases confirm the
rule indirectly by exposing the contour-count probe's confounds:
a-arrow-up's probed "merge" at 1.165 is exactly its hole death
(inradius 1.165, predicted merge 1.345); airplay's at 1.34 is its
hole death (inradius 1.338, predicted merge 1.051); and
activity-square shows no count drop at all because the activity
line bridges the square's hole as it merges (the hole splits as
the surfaces join — net contour count unchanged). Contour
counting cannot distinguish a merge from a hole death or a
bridging merge; the per-feature rule can.

**Split rule (R3).** All four empirically topo-bound icons are
split-bound and match: palmtree / tree-palm notch 0.706u → δ
0.353 vs empirical δ_topo 0.35; mouse-pointer-2-off hole waist
0.209u → 0.104 vs 0.1; globe-off notch 0.5u → 0.25 vs 0.24 (the
0.01 is the empirical bisection's low bias). Five further
split-bound icons match within 0.01 (plane 0.411 vs 0.41, grape
0.578 vs 0.57, zap-off 0.516 vs 0.51, umbrella-off 0.414 vs 0.41,
pocket-knife 0.449 vs 0.44).

### Cross-check vs the empirical v3 results

The topological prediction is δ_predicted = min(0.5 target,
δ_vis_topo, δ_fuse_topo, δ_max_topo_surviving), floored at 0.05
→ 0 (mirroring the empirical MIN_DELTA). Compared against
`generated/opsz-comp-lucide.json` (2,410 icons):

- δ_topo agreement (≤ 0.02u): 2,407/2,410. The empirical values
  are `round(lo, 2)` from bisection, biased low ~0.01–0.015.
- Topology allows the applied delta: 2,410/2,410 (on the
  collapse-adjusted union). On the raw union: 2,407/2,410 — the
  3 exceptions (carton-off, globe-off, save-off) are icons where
  the applied offset kills an already-dying sub-1.5u hole
  (inradii 0.212 / 0.163 / 0.170u); the collapse-adjusted union
  drops that hole (1 target each) and the surviving topo limit
  (1.0 / 0.25 / 1.121u) is well above the applied delta. These
  are the same three icons GENERATION.md §9 names as the flat
  derivation's inter-shape-hole gap.
- δ_predicted agreement (≤ 0.02u): 2,333/2,410 (96.8%). Of the
  77 divergences, 53 are within ±0.03u (see the noise band
  below) and 24 are beyond it — every one of the 24 was
  adjudicated by direct offset + probe (next section).
- δ_vis_topo agreement (≤ 0.03u): bbox-bound 1,172/1,187,
  probe-bound 1,206/1,223. (The empirical δ_vis is inherently
  ≤ 0.5 — the probe caps at the target — so the topological value
  is capped at 0.5 before comparing; icons with no constraining
  feature have δ_vis_topo = null, treated as 0.5.)
- min_gap agreement (≤ 0.05u): 1,736/1,777 icons with gaps.
- Probe-bound icons (binder == probe, n = 184): δ_vis_topo
  reproduces the probe cap within 0.05u for 166.
- Deaths at 16px (topological): holes 24, gaps 19, notches 5,
  islands 0 — total 48 (probe: holes 11, gaps 31, islands 0;
  total 42). Deaths at 12px (topological): holes 67, gaps 390,
  notches 53, islands 0 — total 510 (probe: holes 25, gaps 306,
  islands 1; total 331 as reported). See the death-count
  accounting below.

**The 2u-gap cluster, explained.** All 974 icons at empirical
δ = 0.25 have δ_vis_topo = 0.25 exactly, from a 2.0u gap (cluster
min_gap median 2.0, p10 1.999, p90 2.0; 839 in [1.95, 2.05]).
The cluster is the visibility rule on 2u gaps —
δ_vis = (2.0 − 1.5)/2 = 0.25 — not the 0.5u fuse floor (which
would give 0.75). The rule reproduces the cluster exactly.

**min_gap divergences (41 icons > 0.05u).** The topological
values are right: the empirical flattener samples 4 points per
quad, so on curved gaps it overestimates by up to 0.15u
(map-pin-search 1.715 vs true 1.554; equal-approximately 3.425
vs 3.288; book-search 2.086 vs 2.000). Re-measuring at 0.005u
flattening confirms the topological values within 0.01u. One
case goes the other way (shield-x: topological 3.158 vs
empirical 3.047) — a midpoint-test borderline on the X/shield
pair; the gap binds nothing in either reading.

**Death-count accounting.** At 16px the totals nearly agree
(48 vs 42) but the attribution differs: the topological count
moves 13 wedge/crescent holes from the probe's "gaps" column
into "holes" (24 vs 11 holes, 19 vs 31 gaps) — the probe's gap
count is a residual (`merged − holes − merged_islands`), so a
wedge hole dying under the grow lands in "gaps" whenever the
bbox inventory misses it. The remaining +6 is 5 notch-pocket
deaths (a category the probe has no concept of) plus 1
threshold-edge feature. At 12px the gap is wider (510 vs 331)
and decomposes exactly: +42 wedge holes (67 vs 25, same
reclassification), +84 gaps (390 vs 306), +53 notch pockets,
−1 island (the probe's single 12px island sits at the threshold
edge). The +84 gaps are split-masking: GENERATION.md §9 states
the 12px gap total (306) "is a lower bound" because growing can
split a contour as well as merge them, and 326 notches have
mouths below 1.96u, so they split during the 0.98u 12px grow —
each split masks one gap death in the probe's residual (at 16px
only 40 notches split during the grow, which is why the 16px
gap total is "less affected"). Using the documented components
(25 + 306 + 1 = 332): 332 + 42 + 84 + 53 − 1 = 510, exactly
the topological total.

### Divergences, adjudicated

Where the topological computation disagrees with the probe
oracle, each case was verified by direct offset + render. In
nearly every case the topological rule is right and the probe
(or the empirical bbox rule) is wrong — for a specific,
mechanical reason. The two exceptions are stated as such below
(dices / land-plot: convention-boundary, no clean adjudication;
user-group: the topological rule loses by 0.05u).

**The ±0.03u noise band (53 of the 77 δ_predicted
divergences).** These differ by 0.02–0.03u, the combined width
of the probe's 0.02u grow-epsilon (its effective visibility
threshold is 1.46u, not the exact 1.5u, so probe-bound values
read ~0.01u high — 37 of the 53 have the topological value
lower) and the probe's grid + bisection bias (0.1u steps, 3
rounds; conservative first-violation stopping — the other 16
have the topological value higher). They are measurement
conventions disagreeing at the second decimal, not rule
disagreements; hiking-stick (0.36 vs 0.39) sits exactly on the
band edge.

**Soup and can — hairpin slivers (δ_topo).** The empirical probe
reports splits at δ_topo 0.42 (soup) and 0.54 (can); the
topological rule finds no notch (δ_max_topo 0.6, the cap). The
empirical "splits" enclose microscopic sliver holes of area
0.0001–0.0004 u² — hairpin pockets in the wavy steam contours
(verified: offsetting the soup wisps alone takes the contour
count 3 → 6). The pocket test correctly rejects them (r_pocket
≈ 0.045 ≪ w/2 ≈ 0.45); the empirical probe counts them via its
1e-4 area filter. Neither icon's δ_applied is affected (both are
vis-bound below the split δ: soup 0.25, can 0.22).

**Globe-off — split-masking (δ_vis).** Topological δ_vis = 0.10
(hole inradius 0.85u, width 1.7u) vs empirical δ_applied 0.24.
Verified directly: at δ = 0.24 the hole's inradius is 0.607
(width 1.22u < 1.5u, sub-pixel at 16px) and it DOES die under
the 0.73u grow — but globe-off's 0.5u notch splits during the
same grow, adding a hole, so the net contour count is unchanged
and the probe's lost count stays 0. The inradius rule catches a
death the probe misses.

**Languages — merge + split at the same δ (δ_topo).**
Topological δ_max_topo = 0.5 (a 1.0u gap merges two surfaces)
vs empirical δ_topo = 0.6 (no change found). Verified: surfaces
drop 3 → 2 at δ = 0.5 — the merge happens — but the contour
count stays 4 because a 1.0u notch splits at the same δ, adding
a contour. The empirical contour-count scan is blind to the
offsetting pair; the per-feature rules see both events.

**Calendar-fold, file-symlink, broom, mound-shovel, snail,
flower-2 — split-masked probe (δ_vis).** The topological rule
caps these from wedge-hole waists (inradii 1.045 / 1.045 / 1.119
/ 1.181 / 0.995 / 0.895u) at 0.29 / 0.29 / 0.37 / 0.43 / 0.25 /
0.14; the probe allows 0.5 / 0.5 / 0.5 / 0.5 / 0.32 / 0.19.
Verified for calendar-fold: the hole's erosion death is 1.050u
(computed inradius 1.045), so at δ = 0.5 its inradius is 0.545u
< 0.73u and it dies under the grow — but a split during the
grow raises the grown contour count (4 → 5), clamping the
probe's `merged = max(0, n − surviving)` to 0, and the hole
inventory is bbox-based (bbox 2.586u ≥ 1.5u after offset), so
the death is never counted. File-symlink carries the identical
fold-triangle hole (inradius 1.045, bbox 3.586). Snail is the
same mechanism measured directly: the grown contour count is 5
at δ = 0.25 (two splits during the grow) and 3 at δ = 0.32
(the hole death masked by one split), while the hole's width
at δ = 0.32 is 1.356u — sub-pixel. Flower-2: lost = 0 at
δ = 0.19 (masked), 1 at δ = 0.20 (visible) — the probe's 0.19
is the bisection landing just below the unmasking point; the
hole's erosion death (0.895u) confirms the computed inradius.
Same masking class as globe-off.

**Chocolate-bar — split-masked probe (δ_vis).** Topological
0.21 from a 0.961u-inradius hole; the probe allows 0.45. Same
class: at δ = 0.45 the hole's inradius is 0.511u < 0.73u, so it
dies under the grow, but the death is masked in the probe's
count.

**Ghost and citrus — degenerate contours (δ_probe).** The probe
caps ghost at 0.39 and citrus at 0.15; the topological rule
allows 0.5 and 0.35. Verified: at ghost δ = 0.4 and citrus
δ = 0.2 the offset path gains a ZERO-AREA contour (a single
point, area 0.0) — a pathops artifact at a self-touching point,
not a real split. The probe counts it in `n` (it doesn't filter
degenerate input contours) and its disappearance under the grow
registers as a death. Ghost's probe count is non-monotonic
(lost = 1 at δ = 0.4, 0 at 0.45 and 0.5) — the artifact window.
The topological rule is unaffected.

**Headphone-off, nigerian-naira, beer-off, fish — bbox
conservatism (δ_vis).** In each, the empirical δ_applied comes
from the bbox δ_vis of a hole that is already dead by the
waist: headphone-off's hole (bbox 1.586u, inradius 0.379u,
width 0.758u) binds the bbox rule at 0.043 while the probe
allows 0.5 and the topological rule gives 0.25 (from a 2.0u
gap); nigerian-naira's two holes (bbox 1.671u, inradius 0.567u)
bind the bbox rule at 0.086 while the probe allows 0.25 and
the topological rule gives 0.25 (from 2.0u holes); beer-off's
hole (bbox 1.602u, inradius 0.257u) binds the bbox rule at
0.051 while the probe allows 0.5 and the topological rule
gives 0.20 (from a 1.906u gap); fish's hole (bbox 1.525u,
inradius 0.675u) binds the bbox rule at 0.012 while the probe
allows 0.06 and the topological rule gives 0.05 (from a
1.593u gap). Verified for headphone-off: offsetting by 0.25
adds no 16px death; the gap dies at 0.27, just above the
topological cap. The bbox rule doesn't know the hole is
already dead; the waist rule does.

**Blinds, circle-person-arms-spread, and the *-clock icons —
the 1.46u boundary.** These matched only after the aliveness
threshold was set to 1.46u (the probe's grow-test threshold)
instead of 1.5u: each has a feature at 1.47–1.50u (blinds' slat
gap 1.476u, circle-person's 1.499u gap) that is alive by the
verification convention and binds δ_vis to ~0. With the 1.5u
threshold the rule wrongly excluded them as already-dying and
predicted 0.24–0.25; with 1.46u it predicts 0.0, matching the
empirical values.

**Shield-question / shield-question-mark, database-search,
shield-cog, cast, creative-commons — gap-measurement accuracy
(δ_vis).** In each, the topological gap measurement (0.02u
flattening, verified at 0.005u) disagrees with the empirical's
4-samples-per-quad value, and the topological value is the
accurate one: shield-question's gap is 1.573u (fine: 1.572),
not the empirical 1.674 — δ_vis 0.036 (floors to δ = 0) vs
0.087; database-search's gap is 1.764u, not 1.843 — δ 0.13 vs
0.17; shield-cog's gap is 2.214u (fine: 2.220), not 2.144 —
δ 0.36 vs 0.32; cast's gap is 1.771u (fine: 1.772), not 1.73 —
δ 0.14 vs 0.11; creative-commons' gap is 1.552u, not 1.59 —
δ_vis 0.026 (floors to 0) vs 0.045 (rounds to 0.05). The
shield-cog and cast cases go the opposite direction from the
usual sampling story (the empirical UNDERestimates these two)
— coarse sampling can err either way on curves; the fine
re-measurement settles each.

**Dices and land-plot — the convention boundary, no clean
adjudication.** Each has a gap in [1.46, 1.5): dices' 1.461u
gap (fine-confirmed) and land-plot's 1.473u gap (fine: 1.471).
The topological rule follows the probe's convention (alive at
≥ 1.46u → binds δ_vis to ~0); the empirical bbox rule follows
the exact threshold (dead below 1.5u → ignored, δ 0.21 / 0.11
from the next feature). The probe itself cannot break the tie:
dices' lost count is non-monotonic across the window (1 at
δ = 0.01, 0 at 0.1–0.21 as a split masks the death, 2 at 0.28),
and land-plot's gap closes at exactly 2δ (measured: 1.473 →
1.253 at δ = 0.11) yet the grown contour count doesn't drop at
δ = 0.11 — the closure is contour-neutral (the merger
encloses a hole), so the probe never sees it. These two are
the cost of the 1.46u choice, which fixes nine icons (blinds,
circle-person-arms-spread, the six *-clock icons, bean-off)
against two convention-boundary disagreements; the choice
stands because it aligns the rule with the verification
oracle's own convention.

**User-group — the one case the topological rule loses
(δ_vis).** Topological δ 0.15 (from 1.808u gaps) vs probe 0.11.
Verified: the gaps close at ~2.1δ (measured 1.808 → 1.491 at
δ = 0.15), and under the grow at δ = 0.15 three body contours
merge into one (merged = 2) while the measured gap is still
1.491u — 0.031u above the 1.46u grow threshold. The 0.05u
discrepancy is the flattening overestimate on the curved
person outlines compounded with faster-than-2δ closing at the
corner-involved closest points (both near outline corners).
The probe's exact-geometry value is the accurate one here.
This is the known limitation of R2's w/2: it is exact for
smooth head-on approach, and optimistic by up to ~0.05u when
the closest points sit on corners (see the R2 caveat above).

**Probe failure modes, catalogued.** The cross-check turned up
five distinct ways the probe oracle misleads, all mechanical:
(1) split-masking — a split during the offset or the grow adds a
contour that cancels a death in the net count (globe-off,
calendar-fold, languages); (2) degenerate zero-area contours
counted as features (ghost, citrus); (3) non-monotonic lost
counts — a hole dying outright under the offset makes later
lost counts DROP (headphone-off: lost 2 at 0.27, 0 at 0.4),
breaking the probe's bisection assumption; (4) hole-death /
merge conflation in contour counting (a-arrow-up, airplay);
(5) bbox overestimation of wedge/crescent waists (ship-wheel,
calendar-fold, broom). The topological rules are immune to all
five because they measure each feature directly instead of
counting contours.

### Demo: weight adjustment from structure alone

`topology/demo_critical.py` drives weight adjustment purely from
the topological rules (no probe oracle) on four icons spanning
the cases; the opsz probe counts details before/after as
verification only. Render:
`topology/renders/critical-demo.png` (contact sheet; 16px views
magnified 8×, 48px views at 2× with the binding feature marked
in red on the original — hole incenter + inradius circle, or gap
segment; palmtree's notch has no mark because the notch location
isn't stored), numbers in `topology/renders/critical-demo.json`.
The demo's δ values match the stored `dist/topology.json`
`"critical"` records exactly for all four icons.

| icon | case | δ | binding | probe lost16 |
|---|---|---|---|---|
| ship-wheel | hole-bound | 0.47u | 8 wedge holes, inradius 1.219u (bbox reads 3.2u); topo 1.219, vis 0.468 | 0 → 0 |
| film | hole/vis-bound | 0.25u | 2u square holes, inradius 1.0u; topo 1.0, vis 0.25 | 0 → 0 |
| circle-dot | full compensation | 0.5u | dot island; topo 3.438 (gap 6.877u), vis 2.688, fuse 3.188 — all above target | 0 → 0 |
| palmtree | notch-bound | 0.35u | frond notch 0.706u splits at 0.353; vis 0.73 | 0 → 0 |

No extra detail dies in any case. Ship-wheel reproduces the
probe-oracle result (empirical δ_applied 0.47, probe-bound)
exactly from structure alone — the wedge-hole case that forced
the empirical build to use a probe is now a closed-form rule.

### Schema: the `"critical"` key in `dist/topology.json`

Added to every record in `dist/topology.json` (existing content
preserved). All `*_u` fields are SVG units, rounded to 3
decimals; `null` where a feature class is absent.

- `holes[]`: `surface`, `hole`, `inradius_u`, `incenter_u`
  ([x, y] — the FILL collapse point), `width_u` (= 2r),
  `death_size_px` (= 24 / 2r), `bbox_min_dim_u` (for comparison
  with the empirical bbox rule).
- `islands[]`: `surface`, `depth` (nesting depth of the island's
  outer loop), `width_u` (= 2 × inradius of the ink region),
  `death_size_px`. Only surfaces holding < 50% of the ink in
  multi-surface icons (the probe's island definition).
- `gaps[]`: `surfaces` (pair), `loops` (loop pair), `kind`
  (`merge` = outer–outer between surfaces, `gap` = outer–hole
  or hole–hole), `width_u`, `death_size_px` (= 24 / w),
  `delta_merge_u` (= w/2).
- `notches[]`: `surface`, `loop` (contour index), `width_u` (mouth),
  `pocket_inradius_u`, `pocket_width_u` (= 2 · r_pocket),
  `delta_split_u` (= w/2), `death_size_px` (= 24 / pocket width),
  `is_hole_waist`.
- `min_hole_inradius_u`, `min_gap_u`, `min_merge_u` (min over
  all outer–outer background pairs), `min_notch_u`.
- `delta_max_topo_u`, `delta_max_binding` (`hole` / `gap` /
  `notch` / `none`), `delta_max_topo_surviving_u`,
  `collapse_targets_dropped`.
- `delta_vis_topo_u`, `delta_fuse_topo_u`, `delta_predicted_u`
  (= min(0.5, vis, fuse, topo-surviving), floored at 0.05 → 0).
- `opsz_schedule[]`: `{size_px, kind, surface(s), width_u}`,
  sorted by decreasing size — the icon's topological states
  keyed by size.
- `deaths_at_16px` / `deaths_at_12px`: `{holes, gaps, notches,
  islands}` counts (probe-margin convention: w < 24/S − 0.04).

### Flatten-fix re-run (2026-11-24)

`src/topology.py` `flatten_contour` hardcoded every closing
segment's type as `"qcurve"`, misflattening contours whose
closing segment is cubic (bulge up to ~0.95u; Phosphor circle
r=10.70 vs true 9.75 — found by the renderer build, RENDERER.md).
The fix is one line: the closing type is now the start point's
own point-pen type (`pts[first_on][1]`, `"qcurve"` only for the
all-off-curve case), matching the encoder's `flatten_contour_fixed`
— verified identical output on 5 synthetic contours (cubic/quad/
line close, mixed, all-quad ring) and 25 real Lucide + Phosphor
contours, and the Phosphor circle now flattens to r=9.75u. All
dependent datasets were re-run against the fixed pipeline;
before-state files are in `~/workspace/tmp-before/flatten-fix/`.

Why the Lucide numbers did not move: stroke expansion emits
only quads and lines — the converted outlines of heart, eye,
circle, and aperture contain zero `curveTo` verbs — so no Lucide
outline contour has a cubic closing segment for the bug to fire
on. The bug only bites raw filled paths (lucide-extended,
Phosphor), which is also why the encoder's sample diffs were all
in filled variants. Per-dataset before/after:

- `dist/topology.json`: 0/2,410 records changed, summary
  identical (decomposition never used `flatten_contour`).
- `dist/critical.json`: 0/2,410 records changed (2,410 ok,
  merged into all 2,410 topology records, 0 merged-vs-standalone
  mismatches).
- Cross-check: every scalar identical — δ_predicted 2,333/2,410
  (96.8%), δ_topo 2,407/2,410, topo-allows-applied 2,410/2,410,
  δ_vis bbox 1,172/1,187 and probe 1,206/1,223, min_gap
  1,736/1,777, deaths 48 at 16px (24/19/5/0) and 510 at 12px
  (67/390/53/0). The divergent/rows lists are set-identical;
  only tie-ordering differs between runs (multiprocessing).
- `topology/constraints_data.json`: 0/2,410 records changed,
  aggregates identical (binding gap 1,530 / hole 680 / notch 91 /
  none 109; pred-vs-emp exact 2,128, within ±0.02u 2,333).
  `constraints.html` rebuilt and QA'd; only the meta provenance
  string changed.
- `topology/demo_data.json`: morph groups, naive control, and
  all transitions identical except `dots_merge` — the synthetic
  circles are cubic, so their resample node counts dropped
  (24→16 per dot, 48→32 merged) with errors still < 0.05u; the
  merge threshold (d = 4.0) is unchanged. `demo.html` rebuilt
  and QA'd. All §10 numbers stand.
- `topology/squareness.json`: aggregates identical (320
  gen-squarer, 169 squarer than both, 533 master-squarer,
  medians 2/2/4; top-15 unchanged). 735/1,810 records moved in
  master-side geometry fields only (raw cubic filled masters);
  one count moved: `store` master n_sharp 12→13 (a corner
  crossed the 40° threshold once the bulge was removed).
  No §14 number changes.
- `topology/gallery.html` / `gallery-data.json`: byte-identical
  after rebuild (md5-verified).
- Phosphor: see PHOSPHOR.md §9 — verdicts all stand, geometry
  only.

Not re-run here: the Lucide fill files (`fill-generated.json`,
`fill-rules-data.json`, §14) — a parallel experiment is
re-running fill generation against the fixed pipeline; its
re-measurement will land with that work. `measure_size_perf.py`
/ `measure_size_followup.py` (§12) also use `flatten_contour`
and were not re-run; the §12 numbers rest on resampled
control-point counts, which the fix can only shrink — flag as
a follow-up, not a correction. The encoder's local
`flatten_contour_fixed` copy is now redundant with the library
function and can be dropped on a future cleanup pass.

## 12. SIZE & PERF — resource size and timings

Measured, not estimated. Scripts:
`topology/measure_size_perf.py` (resampled serialization + perf)
and `topology/measure_size_followup.py` (control-point
serialization, gzipped SVG baseline, dead weight in the resampled
form, resample timing). Data: `topology/size-perf.json`,
`topology/size-perf-followup.json`. Timings are wall clock on this
machine (1.5 shared CPUs).

### Encoding (stated, as required)

Two encodings of the same representation, both straightforward
JSON, coordinates rounded to 2 decimals:

- **Resampled form** (interpolation-ready): `{"n": name, "s":
  [{"o": [[x,y],...], "h": [[[x,y],...]], "a": 0}]}` — each loop a
  resampled polygon at the per-loop adaptive node count (smallest
  n in {8, 16, 24, 32, 48, 64, 96, 128, 192, 256} holding error
  < 0.05u, corner-preserving); `"a"` is a palette index.
- **Control-point form** (archival): same envelope, each loop
  `{"p": [[x,y],...], "f": "1010..."}` — Bézier control points +
  an on/off-curve flags string (implied on-curve midpoints
  materialized, as in the font build's canonicalization).

### Size

Bytes per icon, full sets (outline 2,410 icons; filled 1,810):

| Form | Outline mean | Outline median | Outline p90 | Outline total | Filled mean | Filled total |
| --- | --- | --- | --- | --- | --- | --- |
| Resampled JSON, raw | 3,941.9 | 4,014.5 | 5,395.1 | 9,500,017 | 2,963.7 | 5,364,358 |
| Resampled JSON, gzip −9 | 1,295.7 | 1,302.0 | 1,767.0 | 3,122,590 | 1,030.9 | 1,866,009 |
| Control-point JSON, raw | 1,040.1 | 949.5 | — | 2,506,581 | 1,087.8 | 1,968,941 |
| Control-point JSON, gzip −9 | 366.3 | 330.0 | — | 882,860 | 400.4 | 724,725 |
| Original SVG, raw | 482.6 | 466.0 | 612.0 | 1,163,082 | 632.3 | 1,144,414 |
| Original SVG, gzip −9 | 292.5 | — | — | 704,838 | 366.5 | 663,305 |
| WOFF2 per-glyph share | 64.9 | — | — | 156,492 | 68.7 | 124,360 |

(WOFF2 per-glyph share = file size ÷ glyph count, including font
tables; LucideVariable-Variable.woff2 is 125.4 B/glyph.)

The honest headline: **the resampled form is ~20× the WOFF2
per-glyph share (gzip 1,296 B vs 65 B), ~2.7× the raw SVG bytes,
and ~4.4× the gzipped SVG.** The format's size cost is the node
normalization, not the topology: the resampled form carries
739,744 nodes for the outline set (mean 307/icon) vs 211,901
control points (mean 88/icon) — 3.49× the points — and the byte
ratio tracks it (resampled gzip 1,296 B vs control-point gzip
366 B, 3.54×). The **control-point form is ~1.25× the gzipped
SVG** (366 B vs 292.5 B outline; 1.09× for filled) — the
topology structure itself (surfaces, holes, flags) costs
~25% over the raw drawing.

The architecture conclusion follows: **store compact, resample
on demand.** The storage form is the control-point form
(~366 B/icon gzipped); node normalization is a per-morph setup
operation (see timings), not a storage requirement — both morph
endpoints are resampled to the shared count at morph time. The
resampled form is a transient interpolation state.

Two caveats on the resampled numbers: 117 outline loops (1.2%
of 9,507) and 28 filled loops (0.5%) still exceed the 0.05u
error bound even at the 256-node cap (max error 0.0887u outline,
0.0728u filled) — the near-cusp tail needs curvature-adaptive
allocation rather than uniform arclength, or a higher cap. And
no production encoding tricks were applied (no delta encoding,
no coordinate quantization, no shared tables) — a packed binary
form would be smaller; the numbers above are for the
straightforward JSON encoding as stated.

### Dead weight

A filled state derived via hole collapse carries the hole's
nodes as dead weight (§7). Measured two ways:

- **Control-point form** (full outline set): hole-loop control
  points 44,487 of 211,901 total = **20.99%**.
- **Resampled form** (200-icon sample, role-tracked): hole-loop
  nodes 17,312 of 62,664 total = **27.63%**.

The resampled fraction is higher because small-radius hole loops
need disproportionately many nodes (the chord-error constraint
binds on small curves — the same effect that drives donut holes
to 128 nodes in the demo). So roughly a fifth to a quarter of
the node budget is dead weight in a filled state — the cost of
the donut resolution, and the reason the format needs a rule
for when a collapsed loop is dropped from the structure (§10).

### Stored vs derived outline

Store both structures vs store the filled one and derive the
outline (derivation cost 23.6 ms/icon, one time):

| | Resampled, gzip | Control-point, gzip |
| --- | --- | --- |
| Store both (outline + filled) | 4,988,599 B | 1,607,585 B |
| Store filled only + derive | 1,866,009 B | 724,725 B |
| Saving | 3,122,590 B (62.6%) | 882,860 B (54.9%) |

Derivation is the cheaper storage strategy by a wide margin —
which is what §7's "store one canonical structure" already
concluded on structural grounds. The derivation timing (23.6
ms/icon) is paid once per icon at build or load time, not per
frame.

### Subsetting

The topology form is per-icon self-contained: no shared tables,
so cost(N) = N × mean bytes. For 20 icons: resampled gzip
≈ 25.9 KB, control-point gzip ≈ 7.3 KB. The font route's
20-icon WOFF2 subset is 1,916 B (FINDINGS.md §6) — the font
wins subsetting by ~4× over the control-point form and ~13.5×
over the resampled form. The topology form's advantage is not
size; it is interpolability and structure. The font is the
better pure-delivery vehicle; the topology form is the better
transformation vehicle.

### Perf

| Operation | Time | Method |
| --- | --- | --- |
| Conversion SVG → topology, full corpus | 64.5 s wall (4 workers); 81.0 ms/icon single-process | Phase 1 run, 2,410 icons |
| Outline derivation from filled structure | 23.6 ms/icon | 100-icon sample, `src/derive.py` |
| One morph interpolation step | 0.024 ms | Pure-Python lerp, 2 loops × 64 nodes (heart → circle), mean of 200 steps; excludes resampling and rendering |
| Resample one loop (adaptive count selection) | 5.1 ms median, 15.7 ms mean, p90 44.0 ms, max 350.9 ms | 829 loops, 200-icon sample; per-morph setup cost, not per-frame |
| Render one morph frame | 1,899.8 ms | Headless Chromium `--screenshot` per frame |
| Render one plain SVG frame | 1,961.7 ms | Same method |

The render comparison is fair only as a same-method check:
process launch dominates both numbers (~1.9 s each), and the
morph frame costs no more than a plain SVG frame to rasterize —
by render time both are filled-path SVGs, so the rasterization
cost is identical. The one-time build costs: resampled
serialization 208.6 s (outline) + 106.1 s (filled) wall with
4 workers (includes conversion + flattening + adaptive scan);
control-point serialization 89.6 s + 36.5 s.

The performance story in one line: **setup is milliseconds,
frames are microseconds.** Conversion (81 ms/icon) and
derivation (24 ms/icon) are build/load-time; resampling
(~5 ms/loop median) is morph-setup-time; the per-frame morph
step is 24 µs; rendering costs the same as plain SVG.

## 13. CONSTRAINTS — the limits as a visualization

`topology/constraints.html` is a self-contained page (works from
`file://`, no CDN) that renders the Phase 3 rules (§11) per icon
and across the corpus, so the constraints can be SEEN, not just
read as numbers. Built by `topology/build_constraints_data.py`
(data: `topology/constraints_data.json`, 2,410 icons, 0 geometry
errors); screenshots QA'd with headless Chromium
(`topology/renders/constraints-qa/`).

Note on sources: the page reads the critical values from the
merged `"critical"` keys in `dist/topology.json`. The merged
keys are from the flatten-fix re-run (Nov 24, 2026), which
re-ran the Phase 3 pipeline after the `flatten_contour`
closing-cubic fix and reproduced the Phase 3 values exactly
(0/2,410 records changed — see §11): pocket-width notch death
sizes, margin-convention death counts (width < 24/S − 0.04u),
1.46u aliveness threshold. They supersede the original
critical.json run (mouth-width notch deaths, unmargined death
counts): all 465 notch death sizes changed, δ_vis changed on 16
icons, δ_predicted on 13; δ_max and the binding type are
unchanged on all 2,410 icons. (An earlier build of this page
used the original data; the numbers below are from the re-run
data. `dist/critical.json` was overwritten mid-task with a
12-icon verification sample, but the re-run restored the full
2,410-record file — the merged keys and the standalone file
agree on all 2,410 records, verified by direct comparison.)

### Per-icon view

For a chosen icon (search by name, filter by binding type, sort
by δ_max or death size): the feasible ranges (δ_max + binding
event, δ_vis at 16px, δ_fuse, δ_max on surviving features,
δ_predicted vs the empirical δ_applied + its binder, first
death size, deaths at 16/12px), which variants exist
(outline/filled/duotone), which axes it participates in
(weight/FILL/opsz/color/morph), the icon at 24/16/12/8px with
dead-feature counts, and the full opsz schedule (click a row to
highlight that feature).

The icon renders with its **binding constraint highlighted**:

- **Hole-bound:** the inscribed circle (incenter + inradius) —
  the circle that dies when the offset reaches its radius.
- **Gap/merge-bound:** the closest-point segment between the two
  loops (exact segment–segment minimum on 0.02u-flattened
  polygons; drawn length matches the recorded width to a median
  of 0.001u across all 7,060 gaps) with endpoint dots and a halo.
- **Notch-bound:** the waist segment across the notch mouth (a
  drawing aid tied to the recorded width: drawn length within
  0.15u of the recorded width for 459/465 notches, median
  |diff| 0.003u; the other 6 fall back to the loop's global
  minimum pair where no pair sits near the recorded width).
- **Unconstrained:** no highlight — nothing limits the icon.

### Corpus view

- **Binding distribution:** gap 1,530 (63.5%), hole 680 (28.2%),
  notch 91 (3.8%), unconstrained 109 (4.5%).
- **δ_max histogram:** min 0.054u, **median exactly 1.0u**, max
  8.999u. The spike at δ = 1.0u holds **964 icons** (within
  ±0.005u of 1.0u; 750 sit at exactly 1.0u, 858 in the
  [1.0, 1.1) histogram bin) — the 2u-gap cluster IS the median
  icon: most Lucide icons are limited by a 2u gap.
- **δ_vis histogram:** the same cluster through the visibility
  lens: **983 icons at δ_vis = 0.25u**, against the empirical
  build's 974-icon cap at δ = 0.25 — the topological rule
  reproduces the empirical cluster to within 9 icons.
- **Variation support:** filled 1,810 (75.1%), duotone 1,602
  (66.5%), FILL participates 1,849 (76.7%), full weight comp
  (δ_pred ≥ 0.5) 815 (33.8%) vs empirical 820 (34.0%),
  meaningful (δ_pred ≥ 0.25) 1,973 (81.9%) vs empirical 1,969
  (81.7%), morphable 2,397 (99.5%), has an opsz schedule 2,301
  (95.5%).
- **Prediction vs empirical:** δ_predicted vs δ_applied — exact
  2,128/2,410 (88.3%), within ±0.02u 2,333 (96.8%), within
  ±0.05u 2,394 (99.3%), mean |diff| 0.0026u; predicted exceeds
  applied on 152 icons, falls short on 130. (Computed here from
  the two data files; the full cross-check interpretation is
  §11.)
- **Icons × axes heatmap:** icons sorted by δ_max, binned into
  48 columns. The weight-full row crosses 50% only at bin 32/48
  (δ_max 1.25–1.475u) — full compensation needs ~1.25u of
  topological headroom, because δ_vis and δ_fuse bind before
  δ_max does. The weight-any row starts at 76% in the tightest
  bin and is ≥50% in 47 of 48 bins (bin 1 dips to 41%): even
  the tightest icons usually take some weight. The structural
  rows (FILL, opsz, duotone, morph) stay flat, as they should.
- **Constraint landscape (δ_max vs first death size):** the
  scatter shows the inverse curve (death size ≈ 24/(2δ) for
  holes), the vertical gap-bound line at δ = 1.0, and a
  doubly-constrained corner: **21 icons** with δ_max < 0.5u AND
  a first death above 12px. Another 17 icons carry a feature
  with a death size above 24px — detail already dead at full
  render size (max death size 222.2px, a hairline sliver).
- **opsz deaths** (margin convention, width < 24/S − 0.04u):
  **48** feature deaths at 16px (holes 24, gaps 19, notches 5,
  islands 0), **510** at 12px (holes 67, gaps 390, notches 53,
  islands 0). The margin matters enormously at 12px: the 0.04u
  band [1.96, 2.0) holds hundreds of ~2.0u features, so the
  unmargined count was 2,206 — islands alone drop 571 → 0
  because the smallest island in the corpus is 1.984u wide.
  A feature at exactly the threshold survives as a faint 1px
  line, which is what the margin encodes.

## 14. FILL RULES — deriving the filled form from the outline

### Decision note (2026-11-23)

Cindy: "interpolation not necessary." Variations are derived from
the canonical topological structure by operation — not interpolated
between masters. Morphing between same-signature icons remains
available for animation, but it is not required for theming
variations. Recorded as EXPECTATIONS.md #14. What it changes: the
interpolation-linked limitations (alignment search, rigid-rotation
bending, identical-signature requirement) stop being blockers, and
the four fill patterns below become the **derivation engine for the
fill variation** — not an interpolation fallback. This section is
the key validation of that derivation story: it tests the patterns
against the real filled set (Phase 1), builds a generator from them
and compares its output against the masters (Phase 2), and states
plainly what the rules do and do not explain.

### The four patterns (Cindy's words, 2026-11-23)

1. **Islands become holes** — an island surface inside a hole in
   the outline form becomes a hole in the filled form
   (ink-inside-void becomes void-inside-ink).
2. **A surface with two holes needs a cut out between what used to
   be a bridge** — the ink bridge between the two holes inverts to
   a gap separating two filled regions (known positive: home,
   outline 1 surface/2 holes → filled 2 surfaces/0 holes).
3. **Single-hole surfaces could lose their hole** — donut → disc,
   hole fills completely.
4. **Some surfaces with two holes might only fill one hole** — the
   conversion is per-hole, not per-surface; one hole fills, the
   other stays.

### Method

Both sets are decomposed with the same pipeline (§2:
convert → union → decompose): 1,810/1,810 filled icons, 0
failures. Outline vs filled structures are compared by geometric
matching, not counts. Three measurement decisions matter (all in
`topology/fill_rules.py`):

- **Hole survival is measured against the converted form's holes
  only** — the filled surface maximizing ink overlap with the
  outline surface's outer region. Measuring against all filled
  holes lets an ancestor's big hole masquerade as a surviving hole
  (target's middle ring reads KEPT against the outer disc's hole,
  when it actually filled).
- **Shadow-corrected survival** — survival subtracts nested filled
  ink inside the surviving holes (target's center disc sits inside
  the middle disc's hole; search's lens disc sits inside the
  frame's hole). Without this, both read KEPT instead of FILLED.
- **The CUT test is a bridge-severed test** — sample 5 points along
  the bridge segment (the closest-pair segment between the two hole
  polygons, not the centroid midpoint, which falls inside the door
  hole for home); CUT if any sample is outline ink that is void in
  the filled form, the surface split, and neither hole was kept.

Standing caveat, carried through both phases: the filled variants
are independent redraws, so a mismatch may be a redraw difference,
not a rule failure. Every mismatch class below was adjudicated by
eye against renders (`topology/renders/adjudicate.png`, 49 cases).

### Phase 1 — hit rates

| Pattern | Test set | Hit rate | Misses |
|---|---|---|---|
| 1. Islands → holes | 1,085 islands, 676 icons | **99.0%** (988 HOLE + 86 INVERTED) | 8 VANISHED + 3 INK, all redraw simplifications (bus-front, drama, fish, ham, mailbox, shrimp, tractor, beef; beer-off, file-clock, groceries) |
| 2. Bridge cut | 378 two-hole surfaces, 368 icons | **39.4%** CUT (149) | FILL_ONE 141 (37.3%), FILL_BOTH 63 (16.7%), SPLIT_OTHER 19 (5.0%), KEEP_BOTH 6 (1.6%) |
| 3. One hole lost | 1,399 one-hole surfaces | **93.0%** FILLED (1,301) | KEPT 94 (6.7%, semantic), VOID 4 (0.3%, all image-*) |
| 4. Fill one of two | 141 FILL_ONE cases | — (see deciding factor) | — |

Rendered before/after examples for each pattern (outline beside
filled, island/bridge/hole marked):
`topology/renders/patterns.png` (built by
`topology/render_patterns.py`).

**Pattern 1 details.** INVERTED (86) is the recursive case: the
island's band becomes void AND its own holes become ink (target's
rings, eye's pupil: band→cutout r=4, hole→solid dot r=2). Island
own holes (131): FILLED 98 (74.8%), KEPT 33 (25.2%), VOID 0 — the
own hole usually becomes a solid dot inside the new hole.

**Pattern 2 details.** The cut gap is the stroke width: median
2.0u, mean 2.14, min 1.90, max 6.0 (n=149). Bridge widths: median
2.0u, min 1.82, max 17.7. Counting bridge-adjacent splits
(SPLIT_OTHER with the seam offset ~1–2u from the closest-pair
bridge by redraw), the strict CUT rate of 39.4% rises to 41.8%.
KEEP_BOTH (6: baggage-claim, brick-wall-fire, globe-ban,
id-card-lanyard, mouse-pointer-ban, package-pen) is semantic
(basket weave, mortar gaps, ban-sign halves, box flap seams) —
genuine rule exceptions with semantic reasons. The cut can
manifest as an interior slot rather than a separation (film: the
bridge becomes a 16u² slot between the two frame holes).

**Pattern 3 details.** Holes WITH islands fill 521/522 times
(99.8%; sole exception locate-fixed). Holes without islands fill
780/877 (88.9%). Structural survival (some hole/groove ≥1u²
remains) is 621/1,399 (44.4%) — the survival histogram is strongly
bimodal (998 at 0.0, 91 at 0.9): a hole either fills completely or
stays almost whole. The KEPT 94 are semantic detail holes — gear
centers (calendar-cog, cloud-cog, database-cog, file-cog,
folder-cog), keyholes (book-key, book-lock, folder-key), gauge
hubs (circle-gauge, gauge-circle). No size threshold separates
kept from filled: lost holes are bigger (median 77.2u²) than kept
ones (median 13.1u²), but small holes mostly fill too, and the
"always fill" baseline (92.9%) beats every size-threshold rule.

**Pattern 4 — the deciding factor.** Island presence is
deterministic: in the 141 FILL_ONE cases, the lost hole has an
island in 49 cases, and the kept hole **never** has an island (0).
Size is secondary and weak: in the 92 neither-has-island cases,
the larger hole fills in only 58/92 (63%) by area, 57/92 (62%) by
inradius. The combined rule (island first, else larger inradius)
gets 117/141 (83%) — but 11 of those are inradius ties counted as
correct, so the honest statement is island-exact + size ~62–65% +
the rest ambiguous/semantic. Lock is the canonical example: the
body void (143.3u²) fills, the shackle void (50.7u²) stays — the
smaller hole kept, against the size signal.

**Multi-hole (≥3) surfaces (258)** fall outside the four patterns:
SINGLE 146 (56.6%), INVERSION 63 (24.4%), SPLIT 49 (19.0%).
Per-hole fates (1,010 holes): FILLED 667 (66%), KEPT 336 (33%).
No geometric feature predicts the mode: hole-area CV medians
(INVERSION 0.364 vs SINGLE 0.674 vs SPLIT 0.653), ink fraction
medians (0.54 vs 0.63 vs 0.65), mean-hole-fraction, and "all holes
large" all fail with heavy overlap. The best inversion predictor
tested (CV<0.1 and n_holes≥4) has 11/16 precision but catches only
11/63 inversions. **The multi-hole mode is a semantic/artist call,
not geometrically determined.** INVERSION is the dramatic case
(aperture 1s/7h→7s/0h, grid-3x3 1s/9h→9s/0h): thin ink relative to
holes inverts the whole surface.

**Filled-hole classes (1,767 filled holes):** KEPT 1,297 (73.4%),
ISLAND 319 (18.1%), SLOT 149 (8.4%), OTHER 2 (0.1%) — the
classification covers 99.9% of filled holes. Every filled hole is
either a kept outline hole, an inverted island, or a bridge-cut
slot.

**Correction (2026-11-23) — the ISLAND/KEPT split above is not
reliable, and the counts must not be cited or compared across
sets.** In `classify_filled_holes` (`topology/fill_rules.py`), an
island-turned-hole overlaps both its parent hole and the island
at ~100%, so the ISLAND and KEPT classes tie at 1.000 and the
label is decided by sub-0.001 float noise — on Lucide `annoyed`,
three holes tie at 1.000 yet classify ISLAND, KEPT, ISLAND. The
ISLAND count of 319 (and the KEPT count of 1,297) is
tie-breaking noise: a cross-set check showed ISLAND 3 vs 319
purely from this artifact. The P1 pattern verdicts
(islands&rarr;holes 99.0%) are the valid island comparison; the
class counts survive only as a coverage statement (99.9% of
filled holes classified).

**The 2-hole discriminator — a key negative result.** Bridge width
≥4u → FILL_BOTH (42/56 = 75% in that band; FILL_BOTH median
bridge 6.36u vs CUT/FILL_ONE median 2.0u). But **CUT vs FILL_ONE
is NOT geometrically determined**: bridge width, hole areas,
inradius (CUT smaller-hole median 1.00u vs FILL_ONE 1.12u — nearly
identical), area ratio, hole-centroid distance, distance to the
outer boundary (all holes are exactly 2.0u from the boundary — the
stroke — so no hole is a "notch"), and roundness all fail to
separate them. A decision tree (bridge≥4u → FILL_BOTH;
smaller-hole inradius<2u → FILL_ONE; else CUT) gets only 50%
overall (CUT 9%). The 2-hole choice is the generator's biggest
ambiguity (~50% of 2-hole surfaces), unfixable by geometry.

**Phenomena beyond the four patterns.** (a) Multi-hole fused
surfaces invert when outline ink is thin relative to holes.
(b) The "groove" phenomenon — a hole mostly fills but a thin
groove remains around nested content (target, search, settings).
(c) Bridge cuts can manifest as interior slots (film) rather than
separations. (d) Masters add content with no outline counterpart
(search's lens disc: a solid r=5 disc inside the frame's hole,
78.6u²).

### Phase 2 — generate → compare → refine

The generator (`topology/fill_generate.py`) implements the four
patterns as operations on the decomposed outline:

- 0-hole top-level surface: keep as-is.
- 1-hole: fill the hole (outer region solid). No size exception —
  "always fill" (93%) beats every size heuristic.
- 2-hole: bridge ≥4u → FILL_BOTH; bridge <4u → CUT (default; CUT
  149 vs FILL_ONE 141 — flagged AMBIGUOUS_2HOLE).
- ≥3-hole: stay SINGLE, fill all holes (MULTI_FILL). Never invert
  (no usable predictor; flagged AMBIGUOUS_MULTI).
- Islands (depth ≥2, shallowest-first): subtract the outer region
  from the filled union (becomes a hole); each own hole becomes a
  solid dot. Islands overlapping the union <20% are dropped.

The CUT is a midline channel: the midline between the two hole
polygons (midpoints of nearest vertex pairs where the holes are
within min-distance + 1u), as a union of r=1u discs (a 2u gap =
the stroke width), extended at both ends along the chain tangent
to the outer boundary so the cut severs instead of becoming an
interior slot. Two implementation details matter: the hole
polygons must be resampled by arc length (index-subsampling
repeats corner vertices on straight runs and the midline
clusters), and the midline samples need dual-resolution dedup
(fine 0.4u grid for the channel body, coarse 1.0u grid for
chaining, which merges parallel sample rows ~0.8u apart).

**Generation fidelity (1,810/1,810, 0 failures).** Data:
`topology/fill-generated.json`. Viewer:
`topology/fill-compare.html` (original outline, generated, master,
diff in red; filter by verdict and cause, sort by diff size, search
by name; built by `topology/build_fill_compare.py` from
`topology/fill_compare_template.html`). The numbers below are the
original Phase 2 run; the cut-channel fix in the subsection after
next moved them slightly (MATCH 520&rarr;525, same structure
1,179&rarr;1,182) — `fill-generated.json` carries the fixed run.

- **MATCH 520 (28.7%)** — XOR < 2u². **CLOSE 413 (22.8%)** — XOR
  < 10u² with the same structure (the rules worked; the delta is
  redraw noise). Together: 933 icons (51.6%) effectively right.
- **Same structure 1,179 (65.1%).**
- XOR area: median 7.09u², mean 44.89, p90 146.93, max 323.42.
  The distribution is bimodal: 950 icons (52.5%) sit below XOR 10
  at 98% struct match; the tail ([40,80): 256, [80,150): 237,
  [150,400): 168) is the real deltas at ~25% struct match.

| Delta category | n | Median XOR | Struct match | Meaning |
|---|---|---|---|---|
| MATCH | 520 | 1.3 | 100% | rules reproduced the master |
| REDRAW_OTHER | 821 (45.4%) | 8.3 | 79% | no per-surface rule mismatch — redrawn boundaries, grooves, seam placement; splits into 421 close (XOR<10, 98% struct) and 262 large (XOR≥50, 49% struct) |
| RULE_GAP_P3KEPT | 186 (10.3%) | 70.9 | 1% | master kept holes the generator filled |
| AMBIGUOUS_2HOLE | 162 (9.0%) | 68.1 | 5% | generator CUT, master FILL_ONE (or KEEP_BOTH) |
| AMBIGUOUS_MULTI | 111 (6.1%) | 76.1 | 0% | generator SINGLE, master INVERSION or SPLIT |
| REDRAW | 10 (0.6%) | 120.4 | 20% | master added content / dropped islands / restructured holes |

Static delta renders (25 curated cases across categories,
generated vs master with the diff in red):
`topology/renders/deltas.png` (built by
`topology/render_deltas.py`).

**Two bugs found and fixed during Phase 2.** (1) pathops' XOR op
miscomputes when the shapes nearly coincide — it returns the sum
of the areas (diamond: 596.6 instead of 0.23). XOR is computed as
(A−B) ∪ (B−A) via DIFFERENCE ops instead. (2) The first SVG
serializer compared pathops segment verbs against the PathVerb
enum and dropped every curve (target rendered blank). The segments
API yields string verbs ('moveTo', 'lineTo', 'qCurveTo',
'curveTo', 'closePath') with consecutive same-verb segments
coalesced, and qCurveTo uses implied-midpoint ends. The fixed
serializer round-trips to <0.3u² on all tested icons.

### Refined rules — what the deltas teach

1. **NEW — fill nearly-closed 0-hole bands (R5).** The generator
   keeps 0-hole surfaces as-is, but masters fill 243 of 1,210
   converted 0-hole surfaces (20.1%, in 220 icons) to ≥1.5× their
   outline ink area. Split by convex hull: 225 are band-filling
   (the master's form ≈ the band's hull: folder-cog's folder
   103→269u², file-input's file, face-slightly-smiling-plus's face
   disc, banknote-* 97→225u², airplay 106→298u²) and 18 are
   fusion/absorption (the form includes other surfaces:
   battery-plus's "+" absorbed into the solid battery,
   stroke-line-join-*'s four strokes fused into one square).
   The filled cases have hull/ink ratios 1.7–3.3. Proposed rule:
   fill a 0-hole surface when its hull is much larger than its ink
   — but the false-positive rate on concave open shapes (chevrons,
   brackets) is unmeasured, so the rule needs a gap criterion
   (fill only when the band's opening is small) before it ships.
   This is the single biggest refinable gap: it accounts for most
   of the large REDRAW_OTHER deltas (the worst-XOR icons are
   nearly all band-fill cases).
2. **R2 refined — bridge ≥4u → FILL_BOTH (75% in band); below
   that, the choice is ambiguous.** The generator defaults to CUT;
   either default is wrong ~50% of the time on narrow bridges.
3. **R4 refined — island first, else larger inradius.** The
   island half is exact (a hole with an island always fills; a
   kept hole never has one). The size half is ~62–65% — better
   than a coin flip, not a rule.
4. **R1 refined — island own holes → dots (74.8%).** The 25%
   where the master drops the dot (circle-play's triangle: the
   master makes the triangle a hole without the inner dot) is a
   redraw simplification, not a rule failure.
5. **Fusion (18 surfaces): no rule proposed.** Masters fuse
   adjacent top-level surfaces into one solid (stroke-line-*,
   user-* badges). A fuse rule would need an enclosure detector
   ("these separate surfaces jointly enclose a region") — plausible
   but speculative, and the payoff is 18 surfaces.

### What the rules do NOT explain

- **The 2-hole CUT vs FILL_ONE choice** (~50% of 2-hole
  surfaces). No geometric discriminator exists (see the negative
  result above). The generator must pick one and be wrong half the
  time, or ask.
- **The multi-hole mode** (SINGLE vs INVERSION vs SPLIT). A
  semantic/artist call; no tested feature predicts it.
- **Semantic P3-kept holes** (94): gear centers, keyholes, gauge
  hubs. Intent calls, unfixable by rules without semantic
  knowledge of what the hole *is*.
- **Redraw additions and restructures**: added content with no
  outline counterpart (search's lens disc), restructured frames
  (image-*), fused compositions (stroke-line-*). A delta against a
  master is not automatically a rule failure — the masters are
  redraws.
- **Seam placement**: even when the generator picks the right
  outcome (CUT), the master's seam sits ~1–2u from the geometric
  bridge (redraw offset), and the cut gap's exact path differs.
  The 421 close REDRAW_OTHER icons (XOR < 10) are mostly this.

### The jagged cutout — diagnosis and fix

Cindy, on the viewer: "The cut out we're using seems really
jagged and not smooth." Diagnosis (zoomed renders at ~87px/u,
`topology/renders/cut-diagnosis.png`, built by
`topology/diagnose_cut.py`): the jaggedness was **in the
geometry of the bridge CUT channel, not the rendering** — and
**not** the hole cutouts. Circle-dot's island&rarr;hole boundary
is curve-smooth (turning angles median 5.9&deg;, p90 13.4&deg;,
comparable to the master's 5.7&deg;/16.7&deg;; the serialized path
keeps 12 Q verbs, 0 L). Home's generated cut edges, by contrast,
were visibly sawtoothed against the master's smooth straight
edges. Two compounding causes:

1. **The channel was a union of 12-gon discs (r=1u)** along the
   midline samples. Its boundary turned 30&deg; at every vertex —
   exactly the 12-gon exterior angle (median turning angle 30.0&deg;,
   p90 30&deg;, max 90&deg;; 202 flattened vertices on home's
   channel; disc sagitta 0.034u, chord 0.518u).
2. **The disc centers lay on raw nearest-pair midpoints that
   zigzag** — the chained midline's perpendicular deviation from
   the straight line was median 0.006u but p90 0.435u, max 0.51u,
   so the channel wandered as well as faceting.

**The fix** (`topology/fill_generate.py`, `cut_channel` and
helpers): (a) the midline is binomial-smoothed ([1,2,1]/4,
2 passes, endpoints fixed) before extension — 1 pass and 2 passes
measure nearly identically; (b) the channel is built by **stroking
the smoothed midline to a 2u capsule** (`Path.stroke` with round
caps/joins, `convertConicsToQuads`, `pathops.simplify`) — the same
pattern as `offset_path` in `src/convert.py` — instead of
unioning discs. The stroked boundary is true curves (home: 16 Q
verbs; turning angles at 0.01u flattening median 6.3&deg;, p90
9.2&deg;; mail median 1.3&deg;, calendar median 8.1&deg;). A
hand-rolled offset-polygon version was tried first and removed:
its inner side self-intersected at turns tighter than the
half-width (home's bridge wraps the door), leaving micro-spurs.
(c) **The chaining was fixed**: end detection at the original 1.5u
radius (points with &le;1 neighbour; ends = the two most distant
low-neighbour points), walk radius 3.0u (nearest unvisited), with
validation (the walk must visit &ge;70% of clustered points and
span &ge;80% of the end-to-end distance). The old fixed-1.5u walk
stalled on keyboard-music's long straight bridge after 3 points
and silently produced a 2u channel stub that never severed — the
old disc union had masked this by covering all samples. Two
intermediate chaining variants failed and are recorded in the code
comments (1.2u end radius invents fake interior ends; diameter-pair
ends are wrong for U-shaped clouds). Fallback: a union of smooth
48-gon discs (sagitta 0.002u) when the samples don't chain or the
ribbon fails its area sanity check. Before/after render:
`topology/renders/cut-fix.png` (+ `.html`), built by
`topology/render_cut_fix.py`; the pre-fix generator is preserved
as `topology/fill_generate_before.py` so the comparison is
reproducible (it regenerates the original aggregates exactly).

**Did the numbers move?** Slightly, in the right direction — but
this was a geometry-quality fix, not a hit-rate fix. Full re-run
(1,810 icons): MATCH 520&rarr;**525** (+5: credit-card-reader,
pencil, pencil-line, send-horizonal, send-horizontal — all XOR
3–4 &rarr; 1.1–1.9), same structure 1,179&rarr;**1,182** (+3 net:
8 gained, 5 lost), REDRAW_OTHER 821&rarr;816; all other categories
unchanged (AMBIGUOUS_2HOLE 162, AMBIGUOUS_MULTI 111, REDRAW 10,
RULE_GAP_P3KEPT 186). XOR median 7.09&rarr;7.03u&sup2;, mean
44.89&rarr;44.73, p90 146.93 and max 323.42 unchanged. Across the
312 CUT icons, net XOR improved 277.7u&sup2; (largest gains:
folder-root +28.6, train-front +20.2, album +19.8,
square-bookmark +19.8, bacon +18.9, heart-handshake +18.5;
largest regressions &le;9.1u&sup2;: feather −9.1, pocket-knife
−8.5). The 5 structure losses (brain, gavel, projector, wand-2,
wand-sparkles) are marginal cases where the precise 2u ribbon
severs differently than the fat disc union — gavel over-severs to
3 surfaces. Match rate 28.7%&rarr;29.0%, structure rate
65.1%&rarr;65.3%.

**Viewer change (same round).** The viewer now shows the
original outline as a fourth panel per card — outline &rarr;
generated &rarr; master &rarr; diff — with panels reduced 96px
&rarr; 84px so the 3-column layout still fits. The outline is the
stroke icon as drawn in lucide-static (fill none, stroke #111,
width 2, round caps/joins), embedded by
`topology/build_fill_compare.py` from
`node_modules/lucide-static`.

### The squareness — diagnosis

Cindy, on the viewer: "Seems like some generated folks got more
square compared to their outlines." Measured
(`topology/measure_squareness.py`,
`topology/squareness.json`): squareness = sharp corners on the
outer boundary — vertices with turning angle &gt; 40&deg; on
contours flattened at 0.02u. A smooth curve flattened at 0.02u
turns at most ~23&deg; per vertex even at r=1u, so &gt;40&deg; is
a genuine corner, not a facet — flattening is exonerated (the
measured corners are 85–180&deg;). Metrics split silhouette
(depth-0 outer contours) from interior (depth &ge; 2 — dots and
islands inside holes).

**It is real, and it is mostly the CUT.** 320/1,810 generated
icons have more sharp corners than their outlines (301 on the
silhouette; only 39 on interior features); 169 are squarer than
BOTH outline and master. Medians: gen 2, outline 2, master 4 —
the authored masters are usually the squarest form (533 masters
squarer than their outlines). Worst cases by new silhouette
corners: tablets, test-tubes, footprints (+8 each); globe-ban +7;
globe-lock, heart-pulse, folder-bookmark +6; tent +5. Render:
`topology/renders/squareness.png` (+ `.html`, built by
`topology/render_squareness.py`) — 8 worst cases, outline vs
generated vs master, sharp corners marked red.

**Mechanism** (traced end-to-end per icon,
`topology/trace_squareness.py`, which rebuilds the generation
step by step and classifies each new corner by proximity to the
cut channel / surface crossings / the outline boundary): where
the 2u capsule channel crosses the outer boundary, the
DIFFERENCE leaves a sharp concave corner on each side — 2 per
exit, 2 exits per cut, up to 4 new corners per CUT surface,
85–130&deg;. Every traced offender's new corners classify as
cut-exits (test-tubes 8/8, tablets 8/8, pyramid 4/4, axe 5/5).
Union-overlap crossings: zero in every trace — the contributions
are disjoint by construction (the outline surfaces are exclusive;
filling holes cannot make them overlap), so that hypothesis is
dead. The secondary mechanism is island-dot corners (39 icons):
an island's hole becomes a solid dot whose boundary is the INNER
edge of the stroke ring — sharp where the centerline has corners
(card-sim's rectangular pads, playing-cards' diamond pip,
book-a's triangular A counter). The outline rounds these via
round joins on the outer edge; the filled dot exposes the sharp
inner edge. The master does the same in most such cases
(card-sim master 12 sharp vs gen 8; book-a 3 = 3).

**Attribution — the decisive split.** When the master ALSO cut
(137 icons), the master is equally square or squarer (mean +4.4
new silhouette corners vs gen +3.8; 65 equal, 60 master-squarer,
12 gen-squarer) — the cut-exit corners are faithful; the artist
draws square gap exits too (tablets: master 8 = gen 8). The
excess squareness is the ambiguous 2-hole choice: 119 icons
where the generator CUTs and the master FILL_ONE (gen +3.3 new
corners vs master +0.4). That choice is geometrically
undecidable (best decision tree 50% — see "What the rules do NOT
explain"), so no geometry fix addresses it: the gap itself is
the difference, not its corners.

**Needle spikes.** 48 CUT icons have a &gt;150&deg; corner (max
180.0&deg;, book-lock; archive 174.8&deg;) where the channel
exits at a shallow angle to the boundary — the boundary nearly
reverses. The master lacks them (CUT-icon master max-angle p90
135&deg; vs gen p90 164.6&deg;). Real but sub-visual at icon
size: archive's 174&deg; spikes are invisible at 150px. A
targeted fillet is the fix plan, not landed (below).

**Two measurement artifacts found and fixed** (in the metric,
not the icons): (1) Skia emits duplicate consecutive lineTo
points at T-junctions where strokes merge into a body (ruler:
the same point 3&times;) — atan2 of a zero-length edge
manufactures phantom ~45&deg; corners (ruler measured 8 sharp,
all phantoms). The metric now dedups points within 0.015u
(genuine flattened edges at 0.02u tolerance are &ge; ~0.05u).
(2) The stored paths were serialized at 2 decimals, so a
contour's start/end points can straddle a rounding boundary and
land 0.01u apart (pyramid: M2.00,17.74 vs L2.00,17.75),
manufacturing a phantom closing edge and two ~60&deg; corners.
The serializer now writes 3 decimals and skips sub-0.001u
lineTo points (below).

**Fix decision: no blanket exit-filleting.** Rounding all cut
exits would diverge from the master's square exits where the
master cuts, and it cannot fix the FILL_ONE group (the gap
itself differs). The real lever is the 2-hole choice, which
needs human judgment — the viewer already supports it, and
generation is a drafting tool, not a blind master
(EXPECTATIONS.md #16) — or a non-geometric signal. Fix plan for
the spikes (not landed): fillet only concave corners with
turning angle &gt;150&deg; lying on the channel boundary
(tangent-arc wedge subtracted via pathops), or steer the channel
extension toward the nearest boundary point so it exits
perpendicular; either needs validation across the 312 CUT icons
(structure unchanged, XOR movement small) before landing.

**Serializer cleanup (landed).** `path_to_svg_d` in
`topology/fill_generate.py` now writes 3 decimals (was 2) and
skips lineTo points within 0.001u of the current point (Skia
emits nearly-coincident points too — brain: two points 0.0003u
apart that format to the same string). Full re-run (1,810
icons): numbers IDENTICAL — MATCH 525, same structure 1,182,
all categories unchanged (AMBIGUOUS_2HOLE 162, AMBIGUOUS_MULTI
111, REDRAW 10, REDRAW_OTHER 816, RULE_GAP_P3KEPT 186), XOR
median 7.03 / mean 44.73 / p90 146.93 / max 323.42 (the change
is serialization-only; the XOR is computed on pathops paths
before serialization). Stored paths now contain zero duplicate
consecutive points (was 142 icons in gen_path, and master_path
is clean too — the serializer is shared). Viewer rebuilt +
QA'd (`topology/renders/qa-viewer-rebuilt.png`: the test-tubes
card, whose caption confirms the diagnosis — "surface 0:
generated CUT, master FILL_ONE").

### The FILL_ONE strategy — measured (2026-11-24)

Cindy: "For the fill when there's two holes I guess sometimes we
use the strategy to fill one hole, perhaps the largest." The
generator never emitted FILL_ONE — narrow bridges always CUT —
even though FILL_ONE is 141/378 (37.3%) of Lucide 2-hole masters
and the dominant outcome on Phosphor (59.9%). Implemented as a
`--strategy` flag in `fill_generate.py` (the shipped default is
unchanged: baseline CUT); two variants, both replacing CUT on
narrow bridges only (wide bridges still FILL_BOTH):

- **fill-one-largest**: fill the larger hole by area.
- **fill-one-island**: if exactly one hole contains an island,
  fill that one (§14 P4: the kept hole never has an island, 0/141),
  else fill the larger.

All three runs use the post-`flatten_contour`-fix pipeline. The
baseline re-run reproduces the shipped numbers exactly (MATCH
525, same structure 1,182, XOR median 7.03, all categories
identical) — the flatten fix moved no fill aggregate.

| strategy | MATCH | same struct | XOR med / mean | AMBIGUOUS_2HOLE |
|---|---|---|---|---|
| baseline (CUT) | 525 (29.0%) | 1,182 (65.3%) | 7.03 / 44.73 | 162 |
| FILL_ONE largest | 562 (31.1%) | 1,165 (64.4%) | 7.52 / 46.48 | 214 |
| FILL_ONE island-aware | 562 (31.1%) | 1,165 (64.4%) | 7.52 / 46.48 | 214 |

**The two variants are identical on Lucide — record for record,
0 differing icons.** In all 114 island-basis decisions, the
island hole was also the larger hole, so the island signal never
changes the pick. (Whether it matters on Phosphor is untested;
the flag survives for cross-set runs.)

**The headline is a trade, not a win.** FILL_ONE gains 42 exact
matches and loses 5 (net +37): the gains are the FILL_ONE masters
where the hole choice is right (archive 97.70→1.63, axe
54.39→1.44, book 78.13→1.79); the 5 losses are exactly the 5 icons
the capsule cut-fix gained (credit-card-reader, pencil,
pencil-line, send-horizonal, send-horizontal) — CUT masters where
the CUT is now exact. But structure goes the other way (119 gains
vs 136 losses, net −17) and total XOR gets worse by 3,156.6u²
(median +0.49, mean +1.75; 145 icons improved, 166 worsened).

The asymmetry is the **wrong hole**. When the master FILL_ONEs,
largest picks the right hole 105/136 times (77.2%, matching P4's
75.9%) — and the 31 wrong picks are the worst failure mode in the
generator: both holes inverted, XOR ≈ both holes' areas. Those 31
surfaces account for essentially the whole XOR regression. Two
kinds of wrong hole, both undecidable:

- **Anti-size (test-tubes):** the master fills the SMALL hole
  (11.2u²) and keeps the tube interior (36u²), in both tubes —
  the size signal points exactly the wrong way. FILL_ONE fixes
  the structure but XOR barely moves (102.18→96.86).
- **Coin flip (pyramid):** the holes are equal (64.6 vs 64.5u²).
  Master fills hole 1, largest fills hole 0 (ties go to hole 0).
  No signal can decide it; FILL_ONE is worse than CUT here
  (129.23 vs 108.09).

Two more honest notes. The +37 net match gain is
**family-concentrated**: 13 of the 42 gains are book-*
(book, book-a, book-alert, … — one shared shape), and the 42
collapse to ~25 distinct shapes. And the AMBIGUOUS_2HOLE count
rises (162→214) because FILL_ONE now mismatches the 149 CUT
masters the same way CUT mismatched the 141 FILL_ONE masters —
the ambiguity moved, it didn't shrink.

**Recommendation.** FILL_ONE-largest as the default, with eyes
open: it maximizes exact drafts (29.0%→31.1%), which is the
generator's primary metric as a first-draft tool, and its cost is
concentrated in 31 wrong-hole surfaces — a one-bit error a human
reviewer flips in one operation. The cross-set evidence points
the same way (FILL_ONE is the majority outcome on Phosphor,
59.9%). CUT remains the safer default for average closeness
(XOR total, structure rate). **The default is unchanged pending
Cindy's decision** — run with `--strategy fill-one-largest` to
use it. Render: `topology/renders/fill-one.png` (outline vs CUT
vs FILL_ONE vs master on test-tubes, tablets, archive, book,
pencil, pyramid).

### The curving cutout — diagnosis and validated prototype (2026-11-24)

Cindy: "Also the cutout strategy seems still a bit jank. It
curves towards a certain direction even though the line was
straight."

**Measurement.** For all 319 CUT surfaces (312 icons),
`topology/measure_cut_curve.py` replicates `cut_channel` stage by
stage (sampling → chaining → smoothing → extension) and measures
the midline's deviation from the straight chord between the
channel ends. The bridge's own straightness is judged by the kept
nearest-pair directions: a straight bridge has all pair vectors
parallel (spread ≤ 20°); 65/306 chained surfaces qualify, the
rest genuinely wrap (home's door: spread 166°). On straight
bridges the smoothed midline bows at most 0.44u — but the raw
samples bow up to ~2u, and the extension leaves at up to 28° to
the chord, for up to 1.30u of visible channel deviation
(ev-charger, fuel). The midpoint-locus bias hypothesis is mostly
wrong: the midline sits close to the medial axis (equidistance
error |d1−d2| median 0.055u, p90 0.265u), and the bulge points
toward the smaller hole in only 142/218 classifiable cases
(65% — and the bulge is measured on the extended chain, so it is
confounded with the extension direction).

**Mechanism (traced end-to-end on ev-charger,
`topology/trace_cut_curve.py`).** The midline BODY is straight —
y = 7.00, d1−d2 = 0 exactly, for 6 of 10 points. The defect is
at the ENDS: corner pairs at the sampling threshold (min_d + 1u
= 3.00u) have midpoints off the bridge axis — the last chain
point sits at (13.00, 6.50), 0.5u off-axis with d1−d2 = +1.0u
(hard against the small hole). Binomial smoothing fixes the
endpoints, so the hook survives; the extension takes the end
tangent from the last two smoothed points (24.1° off the bridge
axis) and projects it ~2.4u to the boundary. So the channel runs
straight through the bridge, then bends at the end — the
generated ev-charger's top gap dives down-right while the
master's is a clean horizontal slot
(`topology/renders/cut-curve.png`: ev-charger, refrigerator,
beaker zoomed, home as the legitimate-curve contrast, and the
full-icon generated-vs-master pair).

**Prototype fix (NOT landed).** In
`topology/fill_generate_cutfix.py` (a copy of the generator; the
shipped `fill_generate.py` and `fill-generated.json` are
untouched): after smoothing, fit a total-least-squares line to
the chain interior (endpoints dropped — they are the unreliable
part); if the max interior residual is ≤ 0.35u, replace the
chain with the segment between the projections of the original
endpoints onto the line, so the extension follows the line
direction. Genuinely curved bridges never trigger (home residual
3.997u; triggered residuals max 0.341u). Severance is unaffected
— the channel still spans boundary to boundary; only the seam
moves, by at most the tolerance.

**Validation** (`topology/validate_cutfix.py`, 312 CUT icons;
both runs post-flatten-fix, so the comparison isolates the
straightening). Straightening triggered on 198/306 chained
surfaces (65%); channel deviation from the chord → 0.000u on
every triggered surface (baseline median 0.291u, p90 1.114u, max
3.097u; mean delta −0.429u; 181 improved by > 0.05u, 0
worsened). MATCH 5 → 22 (+17, zero lost — columns, columns-2,
flashlight, folder-closed, hard-drive, notebook, panel-left /
-close / -open, rows, rows-2, send, shield-half, sidebar /
-close / -open, tablets; all from REDRAW_OTHER, each one's XOR
dropping from just above the 2.0 threshold to just below it,
e.g. shield-half 4.37 → 1.41). Structure matches unchanged (139
→ 139, zero flips). XOR essentially flat overall (median 39.61
→ 40.08, mean 51.03 → 50.89; per-icon median delta +0.00, 86
improved vs 23 worsened) — the subset is dominated by the 156
AMBIGUOUS_2HOLE icons whose XOR is large regardless of seam
shape. Prototype outputs:
`topology/fill-generated-cutfix-baseline.json` (no straightening)
and `topology/fill-generated-cutfix.json` (straightening on);
per-surface data in `topology/cut-curve-fix-data.json`.

**Recommendation.** Land it: the fix is a straight-line
replacement gated on a measured residual, it makes 17 more icons
reproduce their masters exactly with zero losses and zero
structure changes, and it directly answers Cindy's "jank" read.
Landing is a copy of `straighten_chain` + the two-line call site
into `fill_generate.py`, followed by a full 1,810-icon re-run to
confirm the full-set numbers (expected effect: +17 MATCH over
whatever the post-flatten-fix baseline measures, zero lost).

### Files

- `topology/fill_rules.py` — Phase 1 measurement (hit rates,
  deciding factors, hole classification).
- `topology/fill-rules-data.json` — per-icon outline vs filled
  structures + pattern verdicts (1,810 icons).
- `topology/fill_generate.py` — Phase 2 generator + comparison
  (XOR via DIFFERENCE ops, structural diff, delta categories).
  `topology/fill_generate_before.py` — the pre-fix generator
  (12-gon disc channel, fixed-1.5u chaining), preserved so the
  cut-fix comparison is reproducible.
- `topology/fill-generated.json` — generated filled icons +
  comparison records (1,810 icons). Current file carries the
  fixed-channel run (MATCH 525, same structure 1,182),
  serialized at 3 decimals with degenerate segments removed
  (see the squareness subsection).
- `topology/fill-generated-strategy-baseline.json`,
  `-fill-one-largest.json`, `-fill-one-island.json` — the three
  FILL_ONE strategy runs (1,810 icons each; baseline is the
  post-`flatten_contour`-fix re-run, aggregates identical to the
  shipped file). `topology/analyze_fill_one.py` —
  `topology/fill-one-comparison.json` (per-strategy aggregates,
  flips vs baseline, right-hole rate).
  `topology/render_fill_one.py` —
  `topology/renders/fill-one.png` (+ `.html`), CUT vs FILL_ONE
  vs master on 6 two-hole icons.
- `topology/measure_squareness.py`,
  `topology/squareness.json` — the squareness measurement
  (outer-boundary turning angles, silhouette/interior split,
  sub-0.015u dedup) and per-icon metrics + rankings.
  `topology/trace_squareness.py` — end-to-end mechanism
  tracing per icon (step-by-step rebuild, corner
  classification). `topology/render_squareness.py` —
  `topology/renders/squareness.png` (+ `.html`), the 8 worst
  cases side by side with sharp corners marked.
- `topology/fill-compare.html` — the viewer (original outline,
  generated, master, diff in red; filter/sort/search). Built by
  `topology/build_fill_compare.py` from
  `topology/fill_compare_template.html`.
- `topology/renders/patterns.png` — before/after examples per
  pattern. `topology/renders/deltas.png` — 25 curated delta
  cases. `topology/renders/adjudicate.png` — 49 adjudication
  cases. `topology/render_patterns.py`,
  `topology/render_deltas.py`, `topology/adjudicate.py`.
- `topology/renders/cut-diagnosis.png` — zoomed diagnosis of the
  jagged cut (home bridge cut vs circle-dot hole cutout).
  `topology/renders/cut-fix.png` — before/after of the fix
  (home cut zoomed, bacon full-icon). `topology/diagnose_cut.py`,
  `topology/render_cut_fix.py`.
- `topology/measure_cut_curve.py`,
  `topology/cut-curve-data.json` — the cut-curvature measurement
  (per-stage deviation from the chord, pair-direction spread as
  the bridge-straightness test, equidistance error, extension
  angles) and per-surface metrics + rankings.
  `topology/trace_cut_curve.py` — end-to-end mechanism trace
  (ev-charger) and `topology/renders/cut-curve.png` (+ `.html`),
  the zoomed diagnosis (ev-charger, refrigerator, beaker, home
  as the legitimate-curve contrast, full-icon generated vs
  master). `topology/fill_generate_cutfix.py` — the generator
  copy carrying the straightening prototype (`straighten_chain`,
  `--no-straighten` for the baseline run);
  `topology/fill-generated-cutfix-baseline.json` and
  `topology/fill-generated-cutfix.json` — the two 312-icon
  validation runs; `topology/validate_cutfix.py`,
  `topology/cut-curve-fix-data.json` — the deviation + XOR
  comparison.
- `topology/measure_bandfill.py` — the open-band-filling
  measurement behind refined rule R5.
