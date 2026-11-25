# FINDINGS — Lucide font-icon compiler prototype

## TL;DR

All four axes are buildable, but only two of them vary smoothly:

| Axis | Mechanism | Verdict |
|---|---|---|
| **Fill / outline** | Two fonts, shared codepoints; swap = `font-family` change | ✅ Works fully (2,410 outline + 1,810 filled) |
| **Weight** | Variable `wght` axis (stroke-width masters 1.5/2/3) | ⚠️ Works for **52.7%** of glyphs; rest frozen at default |
| **Radius** | Join/cap style at expansion time (round vs miter/butt) | ❌ Not variable (4.2% compatible) — ship as separate static fonts |
| **Duo-tone** | COLRv1 + `font-palette` (nanoemoji) | ✅ Works (10-icon prototype verified in Chromium) |
| **Optical size** | Variable `opsz` axis 16–48; small master = outline with sub-1.5u details collapsed toward centroids | ✅ Works (9/9 demo icons, 24/24 Lucide sample, 0 frozen) — but Lucide is already 98.7% intact at 16px; the fixable share is small |

The single most important finding: **naive stroke-width masters are almost
never point-compatible** (2.4% in the first attempt). Three separate
mechanisms break compatibility, and fixing two of them took the variable
weight axis from 2.4% to 52.7%. The third needs a topology-stable stroke
expander — that is the recommended next step, not more tuning of this
pipeline.

## 1. The hard problem: strokes → filled outlines

Font builders need filled outlines; Lucide SVGs are strokes. Three
routes were tried, in order:

1. **fantasticon directly on raw Lucide SVGs: FAILS.** It ignores
   `fill="none"` + stroke attributes and fills the paths, producing
   solid silhouettes (verified by rendering: home's door merged into a
   blob). fantasticon is a font *assembler*, not a stroke converter.
2. **Inkscape CLI: not installed, not pursued** — route 3 worked first.
3. **picosvg + skia-pathops: WORKS.** picosvg's `topicosvg()` expands
   strokes to filled outlines (and resolves evenodd → nonzero winding,
   verified on `activity-square-filled`). Converted heart/star/home are
   visually indistinguishable from the originals at icon size.

### Classification (measured, not assumed)

The compiler classifies every shape before converting:

| Set | All-stroke | Mixed | All-fill |
|---|---|---|---|
| Lucide outline (2,410) | 2,396 (99.4%) | 14 (0.6%) | 0 |
| lucide-extended filled (1,810) | 0 | 0 | 1,810 (100%) |
| lucide-extended duotone (1,602) | 0 | 1,602 (100%) | 0 |

Mixed outline icons (14) have a filled shape plus strokes — e.g. the
dot in `tag.svg` (a filled circle with a stroke). ~40% of filled paths
use `fill-rule: evenodd` (1,041 of 2,572) — holes matter and picosvg
handles them. The classifier (`src/classify.py`) runs as part of the
pipeline; per-shape routing sends stroke shapes through expansion and
fill shapes through normalization + optional offsetting.

### pathops serialization pitfalls (all hit, all fixed)

- `PathPen` stores quadratics as CONIC verbs; boolean ops need QUAD —
  call `convertConicsToQuads()` after parsing and after `stroke()`.
- `Path.stroke()` mutates in place and returns `None` — stroke a copy.
- `path.segments` groups consecutive same-verb segments into one tuple
  (with a trailing `None` sentinel) and omits `moveTo` for closed
  curve-only contours — it cannot be serialized directly. The pipeline
  serializes via `RecordingPen` → `SegmentToPointPen` (for SVG d) and
  via raw pen ops (exact, for the multiprocessing boundary).

## 2. Fill / outline: two fonts, one codepoint map ✅

`LucideOutline` (2,410 glyphs) and `LucideFilled` (1,810 glyphs) share
PUA codepoints assigned in sorted-name order from U+E000, so switching
style is a `font-family` swap driven by the `--icon-family` theme token.
All 1,810 filled names exist in the outline set (no filled-only names).
Metrics follow Lucide's own font: UPM 1000, ascent 1000, descent 0,
advance 1000. Full build: 2,410 + 1,810 converted, **0 failed**,
verified by rendering (`experiments/demo-full.png`): 12-icon showcase
plus 56-icon outline and 24-icon filled spreads all match their source
SVGs, including holes (settings gear, home door) and the tag dot.

### A true variable FILL axis is impossible from these sources

Verified on heart:

| | Outline heart (stroke expanded) | Filled heart (redraw) |
|---|---|---|
| Contours | 2 (ring: outer + hole) | 1 (solid silhouette) |
| Points | 44 | 33 |
| Area (SVG units²) | 119.0 | 298.6 |

The filled variant is a **redraw with different path data**, not the
outline path filled in — and topologically an outline is a *ring* while
a fill is a *solid*, so no interpolation can morph one into the other
(contour count changes). A variable FILL axis needs shared masters
drawn as compatible outlines from the start (e.g. both as 2-contour
shapes where the filled master has a degenerate zero-area inner
contour). That is a redraw of 1,810 icons, not a conversion. The
two-font swap is the correct architecture for these sources.

## 3. Weight: variable `wght` axis, 52.7% of glyphs ⚠️

Masters at stroke widths 1.5 / 2 / 3 → `wght` 300 / 400 / 700,
default 400, built with fontTools varLib. Incompatible glyphs are
frozen at the default master (their non-default outlines are replaced
with the default outline, so deltas are zero). Verified by rendering
(`experiments/variable-render.png`): varying glyphs interpolate cleanly
at 550 with no distortion; frozen glyphs are identical at all weights;
the default instance matches the static font pixel-for-pixel.

### Compatibility journey (measured on the full 2,410-icon set)

| Pipeline | Light ~ default | Bold ~ default | Both |
|---|---|---|---|
| Union + raw flags (first attempt) | 95 (3.9%) | 108 (4.5%) | **57 (2.4%)** |
| + implied-on-curve canonicalization (100-icon sample) | 34/100 | 39/100 | 21/100 |
| + skip boolean union, keep raw paths | 1,534 (63.6%) | 1,723 (71.5%) | **1,271 (52.7%)** |

Three independent mechanisms break point-compatibility across widths:

1. **Implied vs explicit on-curve points (fixed).** In TTF, two
   consecutive off-curve points imply an on-curve point at their
   midpoint. Skia's union/simplify emits the shared point of two quads
   sometimes explicitly and sometimes implicitly, depending on tiny
   geometric differences — same geometry, different flag patterns.
   Fix: `materialize_implied_oncurves()` in `src/build_font.py` makes
   every implied midpoint explicit before building glyphs. Rendering is
   unchanged (the implied point IS the midpoint by definition). This
   alone took heart from incompatible to compatible at all widths.
2. **Boolean union re-topologizes per width (worked around).**
   `arrow-down-za` has byte-identical raw outlines at all three widths
   (122 points, same endPts) but the union produces 102/100/98 points.
   Fix: variable masters skip the union and keep per-shape outlines;
   overlapping contours render identically under nonzero winding
   (verified: variable default == static font in the render test).
3. **Stroke expansion itself is topology-unstable (NOT fixed — the
   remaining 47.3%).** `can` produces 123/119/136 raw points at
   1.5/2/3, gaining a whole contour at width 3. Skia's stroke expansion
   subdivides round join/cap arcs with error-adaptive tolerances, so
   segment counts vary with radius. Fixing this needs a
   topology-stable stroke expander (fixed subdivision per arc, same
   segment structure at every width) — see Next steps.

### Path-based weight (filled icons): offsetting works, but never varies

Contour offsetting (`offset_path`: outward = union with a stroke band,
inward = difference) produces sensible static weight variants
(heart-filled area 298.6 → 332.8 at +0.5 → 267.4 at −0.5 → 208.3 at
−1.5, monotonic). But on a 200-icon sample, offset variants are
**0/200 point-compatible** with the base at both +0.5 and −0.5:
offsetting (a boolean op) completely re-topologizes the outline. No
collapses at ±0.5 in the sample (offsetting is robust at this
magnitude; larger negative offsets will collapse thin features — the
converter keeps the original shape and warns when that happens).
Radius on filled paths is partial: outward offset rounds convex corners
only; concave corners stay sharp. Verdict: offsetting is good for
static weight variants, useless for a variable axis.

## 4. Radius: static choice, not a variable axis ❌

Round joins/caps vs miter joins/butt caps at the same weight are
**102/2,410 (4.2%) point-compatible**. Different join geometry means
different segment structure — a variable radius axis from these masters
is not feasible. Radius should be a build-time choice producing
separate static fonts (e.g. `LucideOutline` round + `LucideOutlineSharp`
miter), or it needs a join-morphing expander that preserves topology
while interpolating corner sharpness (research, not a conversion).
**Built 2026-11-21:** `LucideOutlineSharp` (2,408 glyphs, 130,876 B
woff2, `src/compile.py sharp`, `dist/lucide-sharp.css`) — same
codepoints as the round font except `signal-zero` / `wifi-zero`, which
are zero-length-line dots that vanish under butt caps. Trap caught in
the build: codepoints must be assigned from the full outline name list,
not the converted subset, or every icon after the first missing one
shifts out of alignment.

## 5. Duo-tone: COLRv1 + font-palette ✅

Duotone SVGs decompose cleanly: a fill wash (`fill=currentColor`,
`opacity=0.15`) + the stroke outline on top, with (nearly) identical
path data. nanoemoji 0.16 builds a COLRv1 font from them directly —
it uses picosvg internally, so stroke expansion comes free. The
10-icon preview (`dist/LucideDuotone-Preview.ttf`, CPAL palette
`[#000000, #FF0000]`, wash alpha 0.15 preserved in the paint) renders
correctly in Chromium, and `@font-palette-values` re-themes both tones
(verified: blue outline + amber wash override,
`experiments/duotone/render.png`). Two-glyph overlay (wash font +
outline font stacked in CSS) was considered but not needed — COLRv1 is
strictly better (one glyph, one codepoint, palette-themed). Notes:
nanoemoji needs the `ninja` binary on PATH and an **absolute**
`--output_file` (relative paths resolve inside its temp build dir and
get cleaned up); `currentColor` must be rewritten to concrete colors
beforehand (one per tone) so the palette has two entries.

## 6. File sizes (measured)

| Artifact | TTF | WOFF2 |
|---|---|---|
| LucideOutline (2,410 glyphs) | 539,072 B | 156,492 B |
| LucideFilled (1,810 glyphs) | 419,872 B | 124,360 B |
| LucideVariable wght 300–700 (2,410 glyphs) | 1,340,324 B | 302,304 B |
| LucideDuotone preview (10 glyphs) | 4,776 B | 2,620 B |
| Lucide's own font (2,132 glyphs, reference) | 1,021,596 B | 321,732 B |
| 2,410 individual outline SVGs (reference) | — | 9.5 MB total |
| Lucide sprite.svg (reference) | — | 612,314 B |

The variable font (302 KB woff2) costs ~2× the static outline font
for three masters' worth of weight variation — still well under three
separate static weights (3 × 156 KB = 470 KB), and the frozen glyphs'
zero deltas compress away.

### Progressive loading

| | Outline | Filled |
|---|---|---|
| Full font (woff2) | 156,492 B | 124,360 B |
| 20-icon subset (woff2) | **1,916 B** (1.2%) | **1,636 B** (1.3%) |
| 10 unicode-range slices of 256 (woff2 total) | 173,692 B (10,752–20,864 each) | 143,248 B (6,804–18,108 each) |

Subsetting via pyftsubset works as expected; the 20-icon subset renders
correctly and a codepoint outside the subset renders blank
(`experiments/subset-test.png`). Slices total slightly *more* than the
full font (per-slice table overhead) — the win is that the browser
downloads only the slices containing glyphs the page uses
(`dist/subset/lucide-slices.css`).

## 7. The combinatorial argument for variable axes

Static fonts multiply: weights × radii × fill × duotone. Even a modest
grid (3 weights × 2 radii × 2 fill styles) is 12 fonts ≈ 1.7 MB of
woff2; adding duotone (2 tones × palette variants) makes it worse.
One variable-weight font (302 KB) + one filled font (124 KB) + one
COLRv1 duotone font covers the same space with per-glyph freezing where
interpolation is impossible. The variable axis is worth it even at
52.7% coverage — the alternative is 12 static fonts or no weight
variation at all.

## 8. Recommended next steps

1. **Topology-stable stroke expander (the big one).** Replace
   Skia/picosvg stroke expansion for variable masters with an expander
   that subdivides join/cap arcs into a *fixed* number of segments
   (fixed per arc angle, not error-adaptive) and never boolean-merges
   across shapes. Expected: wght compat 52.7% → 90%+. This is the only
   step that moves the variable-weight number materially.
   **Measured 2026-11-21** (`experiments/expander-diagnosis.py`, seeded
   200-icon sample): 96 compatible, 91 point-change (87.5% of the
   incompatibles), 13 contour-change, 0 flag-change — so a
   fixed-subdivision expander addresses ~87.5% of the failures and a
   ~93% compat ceiling is plausible; the 13 contour-change icons
   (e.g. `can`: 6/6/7 contours, 123/119/136 points at 1.5/2/3) need
   topology handling on top. Flag canonicalization is confirmed solved
   (0 flag-change after `materialize_implied_oncurves`).
2. **Radius as static variants.** ~~Emit `LucideOutlineSharp`
   (miter/butt) alongside the round font~~ — **done 2026-11-21**:
   `LucideOutlineSharp`, 2,408 glyphs, 130,876 B woff2, codepoint-aligned
   with LucideOutline except `signal-zero` / `wifi-zero` (dot icons that
   vanish under butt caps). Build with `src/compile.py sharp`.
3. **Full duotone font.** The 10-icon COLRv1 preview proves the
   approach; build all 1,602 duotone icons the same way (expect a
   several-minute nanoemoji build) and add the palette override to
   `lucide.css` as `--icon-tone-1` / `--icon-tone-2` theme tokens.
4. **Per-glyph capability metadata.** Ship the compat report
   (`dist/variable-report.json`) alongside the fonts so the theme
   system knows which icons vary with weight and which are frozen —
   a UI that dims the weight slider for frozen icons is better than
   one that silently does nothing.
5. **Variable FILL needs shared masters.** If a smooth outline↔fill
   morph is ever wanted, it requires redrawing icons as compatible
   masters (same contour structure in both states) — a design task,
   not a compiler task. Do not attempt it from these sources.
   **Update 2026-11-22:** the mechanism is now demonstrated — for
   NEW icons, the fill master can be *derived* from the outline glyph
   by collapsing hole contours toward their centroids (no redraw),
   and a variable `FILL` axis interpolates cleanly (see §10 and
   `GENERATION.md` §5). The "do not attempt" still holds for Lucide's
   existing redrawn variants; for generated icons, shared masters
   are a derivation, not a design task.

## 9. Design decision: per-glyph axis participation (Cindy, 2026-11-21)

Where an icon provides no master for an axis, the compiler skips
including that axis for that glyph — no variation data is emitted for
it. Styling via variable fonts (`font-variation-settings`) then
simply has no effect on that glyph. This is the intended behavior,
not a failure mode: "frozen" glyphs are by design, and the variable
font only varies the glyphs that have masters. The per-glyph
capability metadata (§8.4) is what lets a theme UI reflect this.

Related observation (same day): at icon size, the round vs sharp
render shows no visible difference — the radius axis is subtle at
small sizes, and its value is mostly at larger sizes or for
specific shapes.

## 10. Themeability framework + agentic generation (2026-11-21/22)

Full write-up: `GENERATION.md`. Summary:

### Themeability report (`src/themeability.py`, `compile.py themeability`)

A general evaluator (accepts any icon set) scoring each icon per axis
— full / partial / none plus specific failure reasons — on weight
(topology stability across 1.5/2/3 masters), radius (round vs sharp
masters + a visible-effect XOR check), fill/outline (shared contour
structure or not), duo-tone (clean two-layer split), and geometric
floors (collapse threshold via inward-offset probes, merges at bold,
open vs closed paths). Outputs `dist/themeability.json` +
`dist/themeability-summary.md`.

### Lucide, measured at full scale

| Axis | Full | Partial | None | Dominant failure |
|---|---|---|---|---|
| Weight | 1,271 (52.7%) | 715 (29.7%) | 424 (17.6%) | point-change (light 816, bold 564) |
| Radius | **0 (0.0%)** | 0 | 2,410 | point-change 2,284 — and the 102 "compatible" icons are all geometrically identical no-ops (XOR≈0), so a variable radius axis would vary nothing |
| Fill | **0** | 0 | 2,410 | contour-change 1,608, dominantly outline-with-one-more-contour (ring vs solid: 3v2 458, 4v3 344, 5v4 201, 2v1 125) |
| Duo-tone | 1,602 (66.5%) | 0 | 808 | all 808 are "no variant provided"; every provided variant is a clean split |
| Filled weight (offsetting) | 0 | 2 | 1,808 (99.9%) | point-change — offsetting re-topologizes; confirms the 200-icon 0/200 at full scale |
| Optical size | 2,378 (98.7%) | 32 (1.3%) | 0 | gaps die first (31 of 42 details lost at 16px); `-off` icons are 17 of the 32 partial — the slash creates 1u gaps. Only 7 icons have collapsible (hole) detail; islands 0 at 16px (stroke floor) |

Geometry: 2,388 icons collapse at −1.0u (thinnest wall = the 2u
stroke); 4 collapse at −0.25 (banana, origami, pentagon, zap-off);
20 merge at bold (mostly `-off` icons); ~2,272 have ≥1 open path.

The weight number (52.7%) exactly reproduces §3 — same machinery.
The radius result *explains* the 4.2% figure: radius is not a
variable axis for any icon, because the icons where it is visible are
never compatible and the icons that are compatible have no visible
radius.

### Five novel icons, generated and verified

Subjects not in Lucide 1.77: **kite, lantern, windmill, mushroom,
ufo** (`generated/icons/`). Built from primitives on the 24-grid
constrained by a *measured* style profile (`generated/style-profile.json`:
stroke 2, round caps/joins, median 3 shapes/icon, 91.9% integer
coordinates, median ~2u padding, median ink 156.8u²) and verified in
a generate → check → repair loop against the themeability report.
All five are **weight-full** (compatible at light and bold, 0 frozen
in the variable font). Radius is none-as-variable for all five, as
for Lucide — radius is a static swap, and both static fonts are built
and rendered. Generator rules learned: dots must be r<0.75 or r>1.5
(r=1 is the dead zone); arc bands need inner radius >0 at bold;
enclosed holes need >1u clearance at default; straight lines are
weight-stable, C-curves and small arcs subdivide unstably.

### Variable FILL works — via derived shared masters

§2's "impossible from these sources" stands for Lucide's redrawn
variants, but the escape hatch it named is now demonstrated: the
fill master is *derived* from the outline glyph, and a 2-master
variable font with a custom `FILL` axis (0 outline → 1 filled)
interpolates cleanly in Chromium for all five icons
(`generated/renders/generated-fill.png`). The first derivation
collapsed every hole contour toward its centroid (same
points/flags/endPts — point-compatible by construction), but at
FILL 1 every icon was a solid silhouette and the detail vanished.
The current derivation (**knockout slots**, `generated/fill_fix.py`)
morphs each hole contour into a thin negative-space slot that
preserves the icon's internal detail as a cut-out: the kite's cross
(4 L-slots tiling it), the lantern's candle (capsule; handle hole
stays open), the mushroom's dots (two-lobe dumbbell), the ufo's
lights (three-lobe chain), the windmill's door (tombstone). FILL
compat 5/5, nothing frozen. Limits: the dumbbell bridge is a 0.1u
hairline (invisible ≤48px, faint at 96px+); thin slots close up at
small sizes (the opsz interaction); only enclosed regions fill;
FILL and wght are separate fonts here (a 2-axis designspace is the
next step, not built). The build caught five real bugs, all fixed
and documented in `GENERATION.md` §5 — notably that
`contour_signed_areas`' docstring had the winding sign backwards
(outer contours are positive-area on `paths_to_glyph` output, holes
negative) and that arclength resampling cuts sharp corners (fixed
with corner-preserving resampling).

Font proof: `generated/fonts/` (static 1,148 B, sharp 944 B,
variable wght 2,724 B, variable FILL 1,744 B woff2; the old
silhouette FILL font is kept as
`GeneratedIconsFill-silhouette-Variable.woff2`, 1,412 B) +
`generated/renders/` (showcase / weight / fill / fill-fix-compare /
fill-detail screenshots, all visually QA'd).
`generated/build_proof.py` reproduces everything.

**Design decision (Cindy, 2026-11-21): variable FILL is dropped as
an axis.** Fill is a binary choice — outline or filled — and a
continuous 0→1 axis serves no real design use (nobody sets
FILL=0.4). The knockout derivation survives as the filled-master
generator: a generated icon ships an outline static font and a
detail-preserving filled static font from one source, switched by
`font-family`, not a variable axis. The variable FILL font remains
as a proof of the mechanism, not a shipping axis.

## 11. Optical size (opsz): the fifth axis (2026-11-22)

Full write-up: `GENERATION.md` §9. Summary:

### What it is

A variable `opsz` axis (16–48) whose small master is derived from
the outline by collapsing sub-1.5u details (holes/islands) toward
their bbox centroids — the FILL hole-collapse trick generalized.
The small master is point-compatible with the large master by
construction (in-place coordinate edits), so opsz interpolates.
The axis is graceful degradation, not detail preservation: the
small master removes what would die messily at 16px.

### Lucide, measured

**2,378/2,410 icons (98.7%) are opsz-full at 16px; 32 partial, 0
none.** At 16px only 42 details die set-wide — gaps 31, holes 11,
islands 0. Gaps die first, and `-off` icons dominate the partial
set (17/32 — the slash creates 1u gaps). At 12px, 331 details die
(306 gaps); the set's floor is between 12 and 16px. Only 7 icons
have collapsible detail at 16px, so the fixable share is small:
Lucide is already small-size-robust at 16px by design (2u stroke,
integer coordinates). Opsz is a cleanup for the 32 stragglers and
a safety net below 16px.

### Fonts built and verified

- `GeneratedIconsOpsz-Variable` (1,568 B woff2): 9/9 compatible,
  0 frozen — 5 generated icons + 4 purpose-built demo icons
  (bullseye, bullseye-14, square-target, bar-stripes).
- `GeneratedIconsOpszWght-Variable` (2,680 B woff2): **2-axis
  opsz × wght, built and verified** — the axes coexist in one
  font. bullseye-14 (hole 1.4u) varies on both axes; the dual-axis
  window is holes in (1.0u, 1.5u). Holes ≤ 1.0u freeze on wght
  (bullseye, square-target) — in stroke-based sets the
  opsz-varying and wght-varying sets are nearly disjoint by
  construction. Caveat: a glyph frozen on one axis loses the
  other axis's variation toward the frozen corner (bilinear
  attenuation — bullseye's hole is 0.76u, not 0.5u, at (20,550));
  varLib has no per-contour freezing.
- `LucideOpszSample-Variable` (4,324 B woff2): 24-icon Lucide
  sample, 24/24 compatible, 0 frozen. All 11 collapsible holes
  collapse on the unioned derivation. Flat derivation gap,
  measured: 3 of the 11 targets are inter-shape holes
  (carton-off, globe-off, save-off) with no matching flat contour
  — a 2-axis font cannot collapse them.
- `font-optical-sizing: auto` works in Chrome: at 16px, `auto`
  renders pixel-identical to explicit opsz 16 (0 differing
  pixels); authors need not set opsz manually.

### Limits (honest)

- **Gaps are not collapsible.** The most common small-size loss
  (31/42 at 16px) is gap closure, and collapse cannot fix it —
  gap-widening or a redraw would be needed. bar-stripes proves it.
- **The probe measures dying, not degrading.** A 1px feature
  survives by convention but renders faint; the probe scores
  geometry, not visual degradation.
- **Inter-shape holes need the unioned font.** The 2-axis font
  cannot collapse them (3/11 in the Lucide sample).
- The 1-axis font uses unioned masters; the 2-axis font needs
  flat masters (the union re-topologizes per width). Two
  representations, two fonts — the 2-axis font's wght axis and
  the 1-axis font's opsz axis are not the same masters.

### Weight compensation (2026-11-21)

Cindy's expectation (#12): weight stays consistent as size
decreases — lines get relatively thicker. The collapse-only small
master keeps the 2u stroke (1.33px at 16px); the compensated
small master thickens by outward-offsetting the unioned outline,
capped per icon by a three-way rule: δ = min(0.5u target, δ_vis,
δ_fuse, δ_topo). δ_vis keeps every ≥1px feature ≥1px; δ_fuse holds
a 0.5u gap floor (no fusion); δ_topo preserves topology. The
bbox δ_vis overestimates wedge/crescent hole waists
(ship-wheel's 8 wedges read 3.0u, taper to a point), so a probe
oracle caps δ at the largest offset with zero additional 16px
deaths, plus an exact-δ post-check.

**Lucide, measured (v3): full compensation (2u → 3u, matching the
24px 2px weight) for 820/2,410 (34.0%); meaningful (δ ≥ 0.25u)
for 1,969 (81.7%); no headroom for 39 (1.6%).** The typical icon
sits at δ = 0.25u (974, 40.4% — the 2u-gap cluster), reaching 83%
of target weight. Binders: vis 1,395, probe 184, target 820, fuse
7, topo 4. Ink ratio median 1.267. **Compensation kills zero
additional 16px detail set-wide** (probe-validated: 0 extra deaths
across all 2,371 compensated icons; v1 bbox-only had 162
violators / 224 deaths). Bold has less headroom (23.9% full,
68.4% meaningful; fuse binds 42.2%) — but bold at 16px already
renders at 2px without compensation, so it needs less.

**Fonts:** `GeneratedIconsOpszComp-Variable` (~2.6 KB, 9/9, 0
frozen); `GeneratedIconsOpszWghtComp-Variable` (~5.2 KB, 2-axis,
bullseye + square-target frozen on wght as before — verified at
corners + centre, no over-thickening at small+bold: same absolute
δ target at bold); `LucideOpszCompSample-Variable` (~8.1 KB,
24/24, 0 frozen, all bands). `font-optical-sizing: auto` picks
the compensated master (0 differing pixels vs explicit opsz 16).
**Renders:** `generated/renders/opsz-comp-proof-8x.png` (all 33
icons, 16px with/without), `opsz-comp-weight.png` (masters at
48px + interpolation), `opsz-comp-samesize.png` (same-magnification
weight proof: compensated 16px stroke matches the 24px stroke).

**Limits:** most icons get half compensation, not full (only
34.0% reach δ = 0.5); self-gaps (U-notches) unmeasured; fusion
handling not built (δ_topo caps instead); the 0.5u fuse floor is
a chosen constant; mid weights under-compensate (~73% of target
at (16, 550) in the worst case).

## 12. Variants vs axes (Cindy, 2026-11-21)

Fill, outline, and duotone are **variants**, not axes: discrete,
mutually exclusive forms of an icon — one font each, never combined.
Weight and optical size are the **axes**: continuous, varying within
whichever variant is picked. So the font architecture is per-variant
fonts, each carrying wght × opsz. (Duotone is currently a 10-icon
COLRv1 preview with no axes; axes for it are future work.)
Recorded in EXPECTATIONS.md #13.

## 13. Topological representation (2026-11-23)

Full write-up: `TOPOLOGY.md`. Summary:

Cindy's representation: an icon is a set of **exclusive
(disjoint, non-overlapping) surfaces**, each bounded by loops and
possibly holed, each carrying a fixed node count (the interpolation
contract) and independent attributes (color, fill, stroke,
animation). Stress-tested against the full set
(`src/topology.py`, `dist/topology.json`): **2,410/2,410 outline
icons decompose cleanly, 0 failures**, reconstruction XOR 0.0
(geometrically exact); the filled set is 1,810/1,810 as well.
6,071 surfaces (mean 2.52/icon, median 2, max 15); holes per
surface: 0-hole 3,864 (63.6%), 1-hole 1,523 (25.1%), up to 10
(film); 413 dot-like surfaces (all area ≈ π); 1,092 island
surfaces; deepest nesting depth 4 (target et al.).

The donut claim is half right: a 1-hole surface is canonical for a
closed single-loop shape (66 of 111 one-shape icons, 59.5%), but
single-surface icons are only 26.3% of the set and most of those
are multi-hole (55.6%) — the dominant surface is 0-hole (bands
and dots), which has no outline variant by the per-glyph rule
(§9). 1,849 icons (76.7%) have ≥1 holed surface; 561 (23.3%) are
all 0-hole, so FILL has no effect on them.

Fill vs outline is a **derivation, not a transformation**:
outlining turns each boundary loop of a filled shape into a donut,
so a filled shape with n loops outlines to n donuts (1→n), and the
union then fuses touching donuts (≤n after union). The 1→n rule
predicts the outline surface count exactly for 1,034/1,810
(57.1%) of shared icons; the mismatches are one-directional
(fusion). The format stores one canonical structure (the filled
form — filled→outline is exact, outline→filled is lossy) and
derives the other. The donut resolution (hole nodes → centroid)
survives for animated FILL morphs, at the cost of dead-weight
nodes.

Node counts must come from curvature, not the source: fixed-48
arclength resampling with corner preservation holds <0.05u error
on 52/67 sample loops; the tail (r=1u round caps, near-cusp folds)
needs 96–192+ nodes. Resampling to a loop's own control-point
count is bad (max error 1.40u).

The two discrete topology-change events are **hole death** (a hole
collapses → gone, parameterized by hole radius) and **tear birth**
(a slit growing from a point, opening O → C or splitting one
surface into two, parameterized by tear length). Neither
interpolates through; both are scheduled as keyframes. The optical
calculations rebuild in topological space: a hole dies when the
offset reaches its inradius, a gap closes at half its width —
critical values computable in advance, with the probe oracle
demoted to verification. Interactive demo (`topology/demo.html`),
rules (§11), and size/perf (§12) are in `TOPOLOGY.md`.
