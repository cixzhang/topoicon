# Themeability + agentic generation — Lucide font-icon compiler

Three-phase build, 2026-11-21/22. Phase 1: a general themeability
evaluator. Phase 2: Lucide measured against it. Phase 3: five novel
icons generated in Lucide style that pass the checks — including a
working variable FILL axis, derived from the outline masters rather
than redrawn. Phase 4 (§9): optical size (opsz) as a fifth axis —
a small-size master derived by collapsing sub-pixel details, plus
a 2-axis opsz × wght font.

## 1. The themeability framework (`src/themeability.py`)

`src/compile.py themeability` evaluates each icon per axis and emits
`dist/themeability.json` (machine-readable) + `dist/themeability-summary.md`
(human-readable). It is a general evaluator, not Lucide-specific: it
accepts any icon set via `--outline-dir` / `--filled-dir` /
`--duotone-dir` / `--filled-suffix` / `--duotone-suffix`.

### Axes and verdicts

Each axis gets **full / partial / none** plus specific failure reasons.

| Axis | What it measures | full | partial |
|---|---|---|---|
| **Weight** | Topology stability across stroke-width masters 1.5/2/3, reusing the variable-compat machinery (compatible / point-change / contour-change / flag-change per side) | compatible both sides | compatible one side only |
| **Radius** | Round vs miter/butt masters: compat mode + a *visible-effect* check (XOR / symmetric difference of the round/sharp unions, threshold 0.1% — net area hides differences) | compatible AND visible | — (radius has no partial: either it varies or it doesn't) |
| **Fill/outline** | Whether a provided outline + filled pair share contour count/structure (interpolable) or not | same contour count and point-compatible | same contour count, point-change |
| **Duo-tone** | Whether a provided duotone variant is a clean two-layer split (wash + line/detail), and whether a wash is derivable from the outline alone (all paths closed) | clean two-layer split | — |
| **Optical size** | Detail survival at small sizes: holes/islands below the 1px threshold (1.5u at 16px, 2u at 12px) on the unioned outline, plus a grow-probe for gaps that close. Full = nothing dies at 16px; none = 3+ die or a critical detail dies. See §9. | nothing dies at 16px | 1–2 minor details die |
| **Geometry floors** | Collapse threshold via inward-offset probes {0.25, 0.5, 0.75, 1.0} (thinnest wall ≈ 2× threshold), min feature thickness, merges at bold (union contour count default vs bold), open vs closed paths, fillability | — | — |

Model note (Cindy, 2026-11-21; EXPECTATIONS.md #13): fill/outline and
duo-tone are *variants* — discrete, mutually exclusive, one font each —
not axes. The table above measures whether a variant pair exists and
whether it interpolates, but the shipping model is variants × axes:
weight and optical size vary within whichever variant is picked.

Notes on the geometry probes:

- `min_contour_min_dim` (bbox-based) is misleading for rings — kept
  as info only. The collapse threshold is the real thin-feature metric.
- The collapse probe counts *any* contour-count change under inward
  offset as "not survive", including benign topology changes (a
  tangent contact detaching — see mushroom, §4). Treat a low threshold
  as "look closer", not "broken".

## 2. Lucide, measured (Phase 2)

Full run: 2,410 outline icons in 283.4s + 1,810 filled in 98.7s.
0 errors. `dist/themeability.json`, `dist/themeability-summary.md`.

### Weight: full 1,271 (52.7%) — exact match with §3

| | full | partial | none |
|---|---|---|---|
| Weight | 1,271 (52.7%) | 715 (29.7%) | 424 (17.6%) |

Light compatible 1,534, bold compatible 1,723, both 1,271 — identical
to the earlier variable-font measurement, as expected (same machinery).
Point-change dominates (light 816, bold 564); contour-change 56/107;
flag-change 4/16. The partial band (~263 light-only + 452 bold-only)
is new information: nearly a third of icons vary on one side only.

### Radius: full 0 (0.0%) — and the 4.2% figure is explained

| | full | none |
|---|---|---|
| Radius | 0 (0.0%) | 2,410 (100%) |

The 102 point-compatible icons (4.2%, matching the earlier figure) are
ALL geometrically identical masters (XOR ≈ 0) — no-op cases, not real
variation. A variable radius axis would vary nothing on the only icons
it is compatible with. Visible round/sharp difference: 2,089 (86.7%);
no visible effect: 317 (13.1%) — smooth-curve icons (heart 0.0004%
XOR, settings 0.003%, circle/tag 0%) where join style is a no-op
because there are no joins. 2 icons vanish under butt caps
(signal-zero, wifi-zero). Modes: point-change 2,284, contour-change
15, flag-change 7.

**This settles radius:** no icon in Lucide can vary radius, because
the icons where radius is visible are never point-compatible and the
icons that are point-compatible have no visible radius. Radius is a
static build-time choice, full stop.

### Fill: full 0 — the ring-vs-solid pattern, quantified

| | full | none |
|---|---|---|
| Fill | 0 (0.0%) | 2,410 (100%) |

600 icons have no fill variant. Of the 1,810 with one: 1,608
contour-change, 202 point-change near-misses with equal contour counts
(e.g. air-vent: 4 contours / 120 pts vs 4 contours / 144 pts). The
dominant contour-change pattern is outline having exactly one more
contour than filled — ring vs solid: 3v2: 458, 4v3: 344, 5v4: 201,
2v1: 125. The heart case from §2 is the rule, not the exception.

### Duo-tone: full 1,602 (66.5%)

| | full | none |
|---|---|---|
| Duo-tone | 1,602 (66.5%) | 808 (33.5%) |

Every duotone variant present is a clean two-layer split. The 808
"none" are all "no variant provided". A wash is derivable from the
outline alone for only 12 icons without a variant (dot, ellipsis,
ellipsis-vertical, grip, grip-horizontal, grip-vertical, infinity,
letter-d, letter-o, more-horizontal, more-vertical,
rectangle-landscape-play) — the other 796 have open paths.

### Filled weight via offsetting: full 0, partial 2, none 1,808 (99.9%)

Confirms the 200-icon sample (0/200) at full scale: offsetting
re-topologizes, so it can never drive a variable axis. 0 collapses at
±0.5 across all 1,810 — offsetting is robust, just not interpolable.

### Geometry floors

- Collapse at −1.0u for 2,388 icons (thinnest wall = the 2u stroke).
  Thin-feature icons collapsing at ≤−0.5u: banana, origami, pentagon,
  zap-off (0.25), bitcoin (0.5); 9 at −0.75; 8 survive all probes.
- 20 icons merge at bold (mostly `-off` icons where the slash joins a
  neighbour: eye-off, mic-off, bug-off, …).
- ~2,272 icons have ≥1 open path; only ~138 are all-closed. Filling
  an outline icon's contours is meaningless for most of Lucide — the
  fill axis cannot be "fill in the outline path"; it needs a derived
  or drawn fill master (§5).

## 3. Measured style profile (`generated/style-profile.json`)

Measured from all 2,410 Lucide outline SVGs by
`generated/profile_style.py` — no assumed values.

| Parameter | Measured value |
|---|---|
| Canvas | 24×24 viewBox, all 2,410 |
| Stroke width | 2, all 2,410 |
| Caps / joins | round / round, all 2,410 |
| Root fill | `none`, all 2,410 |
| Shapes per icon | median 3, mean 4.04, p95 9, max 20 |
| Shape tags | path 8,265 · circle 737 · rect 558 · line 150 · ellipse 19 · polyline 3 · polygon 2 |
| Path commands | M 8,320 · A 7,132 · H 4,307 · V 4,141 · L 2,065 · Z 615 · C 795 · S 62 · Q 21 · T 12 |
| Arc radii | median 2.0, p95 9.0, mean 2.81 |
| Coordinates | 91.9% integers, then 0.5 |
| Padding | median ~2u all sides (left 1.98, top 2.0, right 1.27, bottom 2.0); p5 ~1u |
| Ink area | median 156.8u², p5 81.5, p95 210.1 |

Style notes the generator follows: most paths are open (Z only 615
times in 8,320 paths); arcs dominate over Béziers (A 7,132 vs C 795);
coordinates sit on integers and half-integers.

## 4. Generation: method, icons, repair loop

### Method (honest statement)

`generated/generate.py` composes icons from primitives — lines, arcs,
circles, rounded rects — placed on the 24-grid and constrained by the
measured profile. It is **not a learned model**: the subject layouts
are hand-composed (five designs written as code), and the automation
is in the *verification loop*, not the creativity. The themeability
report is the verifier: generate → check → diagnose (per-shape,
via `generated/diagnose_shapes.py`) → repair → re-check.

This is the pragmatic route for the task: LLM-written raw SVG path
data is weak at precise geometry, and the hard requirement is not
"looks like a kite" but "passes weight-compat at three stroke widths",
which is a geometric constraint best met by construction from
primitives. The limit is real: the generator cannot invent a subject
layout on its own; a new icon needs a human (or a much stronger
generator) to compose its primitives, and the loop can only verify
and repair, not design.

### The five icons

Subjects verified NOT in Lucide 1.77 (lighthouse, hot-air-balloon,
telescope, binoculars, sailboat, eclipse, chess-pawn, satellite-dish,
fishing-rod DO exist — they were rejected as candidates):

| Icon | Construction | Ink area |
|---|---|---|
| **kite** | Closed diamond + H/V spars + arc tail | 136.2u² |
| **lantern** | Handle arc + 4 body lines + candle dash + stand | 119.3u² |
| **windmill** | 3 tower lines + base + hub ring (r=2) + 4 blade lines | 130.2u² |
| **mushroom** | Dome arc + underside line + stem U + 2 dot disks | 131.7u² |
| **ufo** | Saucer ellipse + dome arc + 3 light disks + 2 beam lines | 134.6u² |

All five sit inside Lucide's ink-area envelope (p5 81.5 – p95 210.1)
and padding envelope (≥1u on all sides). Sources:
`generated/icons/{kite,lantern,windmill,mushroom,ufo}.svg`.

### Repair loop (v1 → v3)

| Version | Failures found | Fixes |
|---|---|---|
| v1 | kite C-curve tail point-change; lantern partial + merges at bold; windmill hub r=1 hole vanishes at bold (contour-change), door arch r=1 point-change, tower joins bold point-change; mushroom/ufo r=1 dots have a hole at light weight that vanishes at default/bold (contour-change); ufo collapse at −0.25 | — |
| v2 | kite tail → arc; lantern body → 4 separate lines (castle-style), handle attached at y=8; windmill tower → 3 lines, hub r=2 ring, door → slit line; mushroom/ufo dots → r=0.5 filled circles (tag-style: solid disks at all widths since r < 0.75 light half-stroke) | lantern/windmill/mushroom/ufo weight FULL; kite partial (arc tail r=1.5 inner radius collapses to 0 at bold); lantern still merges at bold; mushroom collapse still 0.25 |
| v3 | kite tail r=2 (inner radius 0.5 at bold); lantern hole rule applied (enclosed holes shrink 1u default→bold, need >1u clearance at default): handle raised to y=7, stand 4u tall (bottom y=22), candle starts y=12; mushroom dome deeper (ry 7.5); lantern candle shortened to `M12 12 V14` (see below) | **all 5 weight FULL** |

The last lantern fix came from a contour-level diagnosis: the whole
icon's union went 5 contours at default → 4 at bold, but NO pair of
shapes merged — it was the candle *island* inside the body interior
touching the body's bottom line at bold (candle cap bottom y=16.5 ==
body line inner edge y=16.5, exactly tangent). Shortening the candle
by 1u leaves a 1u gap at bold.

### Generator rules learned (generalizable, not art-specific)

- **Dots must be r < 0.75 (solid at all weights, tag-style) or r > 1.5
  (hole survives at all weights). r=1 is the dead zone** — a hole at
  light weight that vanishes at default/bold.
- **Arc bands need inner radius > 0 at bold (r > 1.5).** A r=1.5 arc
  band's inner radius hits 0 at stroke 3.
- **Enclosed holes need >1u clearance at default** to survive bold
  (holes shrink 1u from default to bold).
- **Separate straight lines are weight-stable** (castle-style
  construction); C-curves subdivide unstably (kite tail v1); small
  arcs (r=1 door arch, r=1.5 tail) subdivide unstably at bold.

### Verification results (`generated/verification.json`)

| Icon | Weight | Radius | Fill (provided variant) | Duotone | Collapse | Merges at bold |
|---|---|---|---|---|---|---|
| kite | **full** | none (point-change, visible) | none (no variant) | none (no variant) | 1.0 | no |
| lantern | **full** | none (point-change, visible) | none (no variant) | none (no variant) | 1.0 | no |
| windmill | **full** | none (point-change, visible) | none (no variant) | none (no variant) | 1.0 | no |
| mushroom | **full** | none (point-change, visible) | none (no variant) | none (no variant) | 0.25* | no |
| ufo | **full** | none (point-change, visible) | none (no variant) | none (no variant) | 1.0 | no |

\* Mushroom's 0.25 collapse is a benign probe artifact, diagnosed at
contour level: every shape survives the −0.25 inward offset
individually; the union's contour count changes because the dot disks
are *tangent* to the underside line (0 gap) and detach under offset.
Nothing vanishes; the dots float 0.5u above the line at light weight
and touch it at bold — invisible at icon size. It sits inside
Lucide's own envelope (4 Lucide icons collapse at −0.25). The probe
is strict by design; this is a "look closer" result, not a defect.

**On radius:** the generated icons score radius "none" — and so would
any icon where radius has a visible effect. §2 proves the point for
Lucide (the only point-compatible cases are geometrically identical
no-ops), and the generated icons confirm it: all five have visible
round/sharp differences (XOR 1.2–8.5%) and all five are point-change.
Radius is not a variable axis for *any* icon; what the generated
icons demonstrate instead is radius as static fonts — both
`GeneratedIcons` (round) and `GeneratedIconsSharp` (miter/butt) are
built, codepoint-aligned, and rendered (§6). The task's "pass weight
+ radius" target is met as: weight varies, radius swaps.

**On fill:** the report's fill axis compares a *provided* variant, and
none was provided for the generated icons — hence "none". The FILL
experiment (§5) supersedes that: the fill master is *derived* from
the outline glyph, so no provided variant is needed.

**On duotone:** not attempted for the generated icons. The mechanism
is already proven on Lucide (§5 of FINDINGS.md); a wash layer for a
new icon is a design task (pick which closed regions wash), not a
compiler question, and the report shows a wash is not derivable from
these outlines (open paths present). Listed as future work in §7.

## 5. The variable FILL experiment — it works, with detail preserved

FINDINGS.md §2 concluded a variable FILL axis is "impossible from
these sources" because Lucide's filled variants are redraws with
different contour structure. The generated icons test the escape
hatch §2 named: **shared masters**. The fill master is derived from
the outline glyph itself, so it is point-compatible with the outline
master *by construction*. No redraw; the outline master IS the fill
master's source.

**v1 (hole-collapse) is superseded.** The first derivation collapsed
every hole contour toward its centroid. It interpolated cleanly, but
at FILL 1 every icon was a solid silhouette — the kite's cross, the
lantern's candle, the mushroom's dots, the ufo's lights and the
windmill's door all vanished. Cindy's verdict: "Generated filled
icons lost a lot of detail." **v2 (knockout slots)** fixes it: each
hole contour morphs into a thin negative-space slot that preserves
the icon's internal detail as a cut-out, the way real filled icon
sets do. The old silhouette font is kept at
`generated/fonts/GeneratedIconsFill-silhouette-Variable.woff2` for
before/after comparison.

**Design decision (Cindy, 2026-11-21): variable FILL is dropped as
an axis.** The experiment proves the mechanism works, but fill is a
binary choice — outline or filled — and a continuous 0→1 axis
serves no real design use. The knockout derivation survives as the
filled-master generator: a generated icon ships an outline static
font and a detail-preserving filled static font from one source,
switched by `font-family`. The variable FILL font remains as a
proof of the mechanism, not a shipping axis.

### Method (`generated/fill_fix.py`, delegated from `build_proof.py`)

1. Take the **unioned** default-weight glyph (unioning is required:
   on union=False masters, overlapping shapes make nesting
   meaningless — a spar crossing a ring reads as a "hole", a ring's
   hole crossed by blades reads as depth 2).
2. Identify hole contours by signed area (negative = hole on these
   glyphs — see the sign note below), cross-checked against geometric
   nesting depth. The two methods agreed on all 18 contours across
   the 5 icons.
3. For each hole contour, derive a **slot polygon** in SVG units —
   the shape the hole morphs into at FILL 1 — then point-match it to
   the outline contour by arclength resampling (same point count,
   same flags, same endPts, same winding: holes stay holes, so no
   winding flip is needed). Islands inside a slot collapse to a
   point inside it, where they are invisible.
4. Build a 2-master variable font with varLib: axis tag `FILL`,
   0 = outline, 1 = filled.

Per-icon plans (slot width 1.5u for line details, thinner than the
2u outline stroke per filled-icon convention; dot lobes r=0.9):

| Icon | Hole → slot | Other contours |
|---|---|---|
| kite | Each quadrant triangle → L-slot along its two spar edges; the 4 L-slots tile the full cross (shared edges computed from identical formulas so font-unit rounding matches) | 3-pt triangles are enriched to 12 pts first (collinear subdivision — rendering unchanged) |
| lantern | Body hole → candle capsule (x 11.25–12.75, y 11–15) | Candle island collapses to its centroid (inside the capsule); handle hole stays OPEN (handles keep holes in filled icons); stand hole collapses (solid base) |
| mushroom | Cap hole → two-lobe dumbbell (lobes r=0.9 at the dot positions, 0.1u bridge — one contour cannot become two separate dot holes) | Stem hole collapses |
| ufo | Saucer hole → three-lobe chain (lights at 7.5/12/16.5, 0.1u bridges) | Middle-light island collapses to its centroid (inside the middle lobe) |
| windmill | Tower hole → door tombstone (x 11.25–12.75, y 17–19.7, round top, flat bottom 0.3u short of the base band so it stays a hole, not a silhouette notch) | Blades are already solid in the union — the door is the only lost detail |

FILL compat: **5/5, nothing frozen.**

### Five bugs found and fixed along the way

1. **Winding-sign hole detection is wrong on union=False masters.**
   The first attempt classified holes by positive signed area and
   "found" 4–10 holes per icon — it was collapsing solid bands whose
   winding happened to be CCW. Fix: detect holes on the unioned
   glyph, where nesting is clean.
2. **TTGlyphPen redraw breaks compatibility.** The first
   `collapse_holes` redrew glyphs through TTGlyphPen; a contour
   starting with an off-curve point came back with different flags
   (kite went incompatible). Fix: modify coordinates in place on a
   glyph copy — flags/endPts are then untouched by construction.
3. **`contour_signed_areas`' docstring had the sign backwards.**
   Empirically, on glyphs from `paths_to_glyph`, outer contours are
   POSITIVE and holes NEGATIVE (pathops `fix_winding` + the y-flip in
   `paths_to_glyph` reverse the TTF-spec convention). The first FILL
   build collapsed the outer contours instead of the holes. The
   docstring is corrected in `src/build_font.py`; the depth
   cross-check in `build_proof.py` guards against a recurrence.
   (Nothing depended on the sign — `contour_signed_areas` was only
   used for reporting — so this was a latent error, not a live bug.)
4. **Arc sampling dropped the end point.** `_arc_via` returned
   points including the start but excluding the end, so bridge edges
   started mid-arc and cut diagonal chords across the lobes (the
   dumbbell's shoelace area came out 8.11 instead of ~6.1 — the
   render looked nearly right, the area check caught it). Fix: arcs
   include both endpoints, with consecutive-duplicate removal.
5. **Arclength resampling cuts sharp corners.** The resampled fill
   contours never passed through the L-slots' vertices — each
   L-slot's corner at the spar crossing was cut off by a chord,
   leaving four ink triangles that rendered as a black 4-pointed
   star at the kite's cross centre (visible at 192px). Fix:
   corner-preserving resampling (`resample_closed_corners`): vertices
   with a turn angle > 30° are always included, with the remaining
   points distributed by arclength between corners. Falls back to
   plain arclength resampling when there are no corners (smooth
   shapes like the capsule, where a cut-off vertex is a sub-pixel
   chord error) or more corners than points.

### Rendered result

- `generated/renders/generated-fill.png` — FILL 0 / 0.25 / 0.5 /
  0.75 / 1: smooth interpolation for all five icons, no
  self-intersection, flicker, or disappearing detail at any
  intermediate value. Mid-interpolation states read as natural
  intermediates (the kite passes through a 4-pointed star at 0.5).
- `generated/renders/fill-fix-compare.png` — FILL 0 vs OLD FILL 1
  (silhouette) vs NEW FILL 1 (knockout): the cross, candle, dots,
  lights, and door are all visibly preserved at FILL 1 while each
  silhouette still reads as filled.
- `generated/renders/fill-detail.png` — FILL 0.5 and 1 at 96px:
  the kite's cross meets cleanly at the centre; the mushroom's two
  dots and the ufo's three lights read as separate dots.
- `generated/renders/fill-kite-big.png` — kite FILL 1 at 192px:
  the cross-centre check that caught bug 5; clean after the fix.

### Honest limits of knockout FILL

- **The dumbbell bridge is a hairline.** One contour cannot become
  two separate dot holes, so the mushroom's dots and the ufo's
  lights are joined by a 0.1u bridge (4 font units). It is subpixel
  and invisible at 48px and below, but visible as a faint ~1px grey
  line at 96px and above. A contour-splitting FILL (one hole → two
  holes) would need a contour-count change, which breaks
  interpolation entirely — this is the price of a single variable
  axis.
- **Thin details vanish at small sizes.** The 1.5u slots are ~3px
  at 48px and ~1.5px at 24px; the 1.8u dot holes are ~2px at 24px.
  At 16px and below the knockout detail starts to close up. This is
  the interaction with the optical-size work: a small-size master
  would want *wider* slots (or fewer, bolder details), which is the
  opsz axis's job, not FILL's.
- **The plans are per-icon, hand-designed.** The slot shapes (L,
  capsule, dumbbell, chain, tombstone) are chosen per icon from the
  unioned glyph's contour structure; the code identifies contours by
  (depth, area, point count) with assertions, but a new icon needs a
  new plan. Generalizing slot derivation (e.g. medial-axis slots for
  arbitrary holes) is open work.
- The method only fills *enclosed* regions. An icon with no enclosed
  regions (no holes) has no FILL variation — correctly, per the
  per-glyph rule (§9): the fill master is identical to the outline
  master and the axis has no effect on that glyph.
- The FILL axis and the wght axis are separate fonts here. A single
  font varying both needs a 2-axis designspace (4 masters per glyph);
  the machinery supports it (varLib, multi-axis), it just wasn't
  built.

## 6. Font proof + renders

`generated/build_proof.py [--render]` builds, in `generated/fonts/`:

| Font | Contents | WOFF2 |
|---|---|---|
| `GeneratedIcons` | Static outline, unioned, 5 glyphs | 1,148 B |
| `GeneratedIconsSharp` | Static miter/butt, 5 glyphs | 944 B |
| `GeneratedIconsVariable-Variable` | Variable wght 300–700, 0 frozen | 2,724 B |
| `GeneratedIconsFill-Variable` | Variable FILL 0–1, 0 frozen | 1,744 B |
| `GeneratedIconsFill-silhouette-Variable` | Old v1 hole-collapse FILL font, kept for before/after | 1,412 B |

Renders in `generated/renders/` (headless Chromium screenshots,
visually QA'd):

- `generated-showcase.png` — source SVG vs round font vs sharp font:
  all five match their sources; they read as Lucide icons.
- `generated-weight.png` — wght 300/400/550/700: smooth interpolation,
  550 clean; at 700 the kite diamond is nearly solid and the mushroom
  dots merge into the cap, but every icon still reads. No pinholes in
  the mushroom dots at any weight.
- `generated-fill.png` — FILL 0/0.25/0.5/0.75/1: the morph works,
  detail preserved at FILL 1 (§5).
- `fill-fix-compare.png` — FILL 0 vs old silhouette FILL 1 vs new
  knockout FILL 1.
- `fill-detail.png` — FILL 0.5 and 1 at 96px.
- `fill-kite-big.png` — kite FILL 1 at 192px (cross-centre check).

## 7. What the generator could not do

- **Design a subject layout.** The five icons are hand-composed
  primitive layouts; the loop verifies and repairs, it does not
  invent. A generator that takes "kite" as text and produces a layout
  is a different (much larger) project.
- **Make radius variable.** Impossible for any icon where radius is
  visible (§2). Radius is a static swap; the generator's job is to
  make sure both static variants look right, which it does.
- **Make duotone variants.** Not attempted (see §4). The wash layer
  for a new icon needs a design decision about which regions wash;
  the themeability report's derivability check tells you when a wash
  can be computed vs designed.
- **Fix the mushroom's tangent dots "properly".** The dots are
  tangent to the underside line (0 gap), which the collapse probe
  flags. Moving them breaks either the light-weight gap or the
  bold-weight merge; the tangent placement is the best compromise
  and is invisible at icon size. Documented, not chased.
- **Vary weight on filled icons.** The offsetting route is confirmed
  non-interpolable at full scale (§2). A filled icon's weight axis
  needs the same shared-masters treatment as FILL — derived offset
  masters that preserve topology — which is the topology-stable
  expander problem in another form.

## 8. Files

| Path | What it is |
|---|---|
| `src/themeability.py` | The evaluator (axes, verdicts, geometry probes) |
| `src/compile.py` (`themeability` subcommand) | CLI: `--outline-dir` / `--filled-dir` / `--duotone-dir` / `--filled-suffix` / `--duotone-suffix` / `--out` |
| `dist/themeability.json` | Full per-icon per-axis Lucide report |
| `dist/themeability-summary.md` | Human-readable Lucide summary |
| `generated/profile_style.py` | Measures the style profile from Lucide sources |
| `generated/style-profile.json` | The measured profile |
| `generated/generate.py` | Icon designs + profile-conformance check + verify loop |
| `generated/diagnose_shapes.py` | Per-shape weight-compat diagnosis (used in repairs) |
| `generated/icons/*.svg` | The five generated icons |
| `generated/verification.json` | Per-icon themeability verdicts for the generated icons |
| `generated/build_proof.py` | Font proof + demo pages + renders (FILL delegated to `fill_fix.py`) |
| `generated/fill_fix.py` | Knockout-slot FILL derivation + variable FILL font + FILL pages/renders |
| `generated/test_fill_fix.py` | Slot-polygon + compat test for the FILL derivation |
| `generated/fill-report.json` | FILL actions per contour / compat / slot parameters |
| `generated/fonts/` | Static, sharp, variable-wght, variable-FILL fonts |
| `generated/renders/` | Demo HTML + Chromium screenshots |
| `generated/opsz-icons/*.svg` | The four opsz demo icons (§9) |
| `generated/build_opsz.py` | Opsz derivation + 1-axis/2-axis variable fonts + renders (§9) |
| `generated/opsz-report.json` | Opsz derivation per icon + compat + codepoints |
| `generated/opsz-lucide-report.json` | Lucide opsz sample: derivation + flat gap |
| `experiments/probe_opsz.py` | Spot-check the opsz probe on named icons |
| `experiments/verify_2axis.py` | Instantiate the 2-axis font at the corners, measure |

## 9. Optical size (opsz): the fifth axis

Cindy, 2026-11-21: "One axis we need is font size. Often times icons
lose detail as it gets smaller." The opsz axis is the compensation
for that loss: a small-size master in which sub-pixel details are
removed cleanly, so the icon degrades gracefully instead of rendering
as a grey smudge. It is graceful degradation, not detail
preservation — the small master removes what would die messily.

### The probe: what dies, and what kind (`evaluate_opsz`)

At render size S px on the 24u grid, 1u = S/24 px. A feature renders
below ~1px (sub-pixel: invisible, or merged with its neighbour) when
its size is below 24/S units — 1.5u at 16px, 2u at 12px. The probe
measures on the **unioned** outline (exact pathops geometry — the
union is the rendered ink) at 16px and 12px:

- **holes at risk**: hole contours (odd nesting depth) with bbox
  min-dim below threshold — they fill in.
- **islands at risk**: ink contours (even depth — including depth-2
  islands nested inside holes, e.g. ufo's middle light) with min-dim
  below threshold that hold < 50% of the ink — they vanish.
- **merged**: contours lost under an outward grow of t/2 − 0.02u —
  gaps that close, holes that fill, islands that merge into the body.
  The grow-epsilon means a gap of exactly t (exactly 1px) survives:
  a 1px gap is still a gap when rendered.
- **gaps** = merged − holes − merged islands (residual); **lost** =
  holes + gaps + isolated islands (inventory-anchored total — see
  the artifact note below).

Convention: a feature dies when it renders **strictly below 1px**.
A feature at exactly 1px survives (a faint 1px line). The probe
counts details that die (vanish or merge), not details that degrade
(blur, lose shape) — at 12px qr-code degrades badly but nothing
dies, because its gaps are exactly 2u = 1px.

Three measurement traps, found the hard way:

1. **"Both"-style dots are not small.** A tag-style dot (`<circle
   r="0.5" fill="currentColor">` with inherited stroke 2) converts
   to a 1u fill disk + a 3u stroke ring. A per-path probe counts
   the 1u disk as an at-risk island — but the rendered dot is the
   union, a solid 3u disk that survives at 16px. The probe must
   measure the union, not the paths. (First version flagged
   mushroom partial and ufo none; both are full.)
2. **Cu2Qu shrinks 2u strokes to 1.992u.** Measuring min-dims on the
   glyph (post-Cu2Qu) false-flags every 2u stroke at 12px. The
   probe measures pathops bboxes (exact), never glyph bboxes.
3. **Pathops offsets circular holes past zero.** Growing a 1.0u
   circular hole by 0.73u leaves a 0.46u reversed loop (0.18u²,
   same winding as a real hole) — contour counting cannot tell it
   from a surviving hole. The hole count therefore comes from the
   inventory (bbox-based, artifact-free) and the grow probe
   contributes only the gap residual. A circular-hole artifact can
   still mask a real gap in the same icon (gaps undercounted by 1,
   rare).

The stroke floor: stroke-based features are ≥ 2u (the stroke
width), so in outline sets islands below 1.5u are rare — small-size
loss there is almost entirely holes + gaps (negative space).
Islands matter for filled icons, whose details have no stroke
floor.

### Lucide, measured (opsz)

Full run (same run as §2, fixed probe): 2,410 icons, 0 errors.

| | full | partial | none |
|---|---|---|---|
| Optical size | 2,378 (98.7%) | 32 (1.3%) | 0 (0.0%) |

At 16px, **42** details die across the set — holes 11, gaps 31,
islands 0. At 12px, **331** die — holes 25, gaps 306, islands 1.
Details lost per icon at 16px: 0 in 2,378 icons, 1 in 22, 2 in 10.
Only 7 icons have collapsible detail at 16px (the hole cases); the
other 25 partial icons are gap-only.

What dies first is **gaps, not holes** (31 of 42 at 16px; 306 of
331 at 12px) — and `-off` icons dominate: 17 of the 32 partial
icons are `-off` variants (53% of the partial set, from 4% of all
icons). The diagonal slash passes within 1u of the icon's shapes,
and that 1u gap closes at 16px. Islands: 0 at 16px, 1 at 12px —
the stroke floor holds (see above). No icon loses 3+ details at
16px (none: 0); at 12px, 14 icons lose 3+ (worst: wand 6,
fingerprint/fingerprint-pattern 5).

The set's floor is between 12 and 16px: at 16px Lucide is 98.7%
intact, at 12px 9.7% of icons lose something. The opsz axis matters
most below 16px — and its fixable share at 16px is small (11 of
42 details are collapsible; 31 are gaps). The honest summary:
Lucide is already small-size-robust at 16px by design (2u stroke,
integer coordinates); opsz is a cleanup for the 32 stragglers and
a safety net below 16px, not a transformation of the set.

Caveat: the gap count is a net contour change under growing, and
growing can split a contour as well as merge them (lantern §9) —
3 icons (eye-off, mic-off, video-off) read as losing 1 detail at
16px but 0 at 12px, where a split masks the death. The 12px gap
total (306) is a lower bound; the 16px total (31) is less affected
(the smaller grow splits less).

The 24-icon sample font (`LucideOpszSample-Variable`, 4,324 B
woff2, 24/24 compatible, 0 frozen) covers all 7 collapsible icons
— all 11 holes collapse on the unioned derivation — plus the
worst gap-only icons, the worst 12px losers (wand, fingerprint),
and full controls. Flat derivation gap, measured: 3 of the 11
targets (carton-off, globe-off, save-off — 0.52–0.59u holes) are
inter-shape holes with no matching flat contour, so a 2-axis
opsz × wght font could not collapse them. The 8 scissors holes
are intra-shape and collapse on flat masters too.

### The derivation: collapse, generalized (`generated/build_opsz.py`)

The small master derives from the outline by collapsing
sub-threshold details toward their centroids — the FILL
hole-collapse trick (§5) generalized from "all holes" to "details
below 1.5u". Collapse is in-place coordinate edits on a glyph copy
(bbox-centre centroid — the point mean is biased by off-curve
control points), so the small master is point-compatible with the
large master by construction. Guards: never collapse a target
holding > 25% of the ink; never collapse the last remaining
contour.

Two representations, two fonts:

- **1-axis opsz font (unioned masters).** Default = unioned glyph,
  small = collapsed unioned glyph, large (48) = default again
  (pins deltas to zero above 24 — without it varLib extrapolates
  the collapse past 24). Every probe target is a contour of the
  unioned glyph, so there is no derivation gap: intra- and
  inter-shape holes alike collapse in place.
- **2-axis opsz × wght font (flat masters).** The boolean union
  re-topologizes per width (unioned wght masters are 1/5
  point-compatible on the generated icons vs 5/5 union=False), so
  the 2-axis font needs flat masters for wght. Targets are
  identified on the unioned glyph and mapped onto flat contours by
  bbox containment (flat bbox inside the target bbox ± 0.1u).
  Centroid containment does NOT work — concentric contours share a
  centroid (bullseye's rings would all match the centre hole).
  Targets with no matching flat contour — inter-shape holes,
  formed by the arrangement of several shapes — cannot collapse on
  flat masters: that is the derivation gap, measured on the Lucide
  sample (see `opsz-lucide-report.json`).

Gaps are not collapsible on either representation: closing a gap
needs gap-widening (moving shapes apart) or a redraw, not a
contour collapse. Gap-only icons get an identical small master —
opsz has no effect on them, by design (§9 per-glyph rule).

### Demo icons (`generated/opsz-icons/`)

The five generated icons have no sub-1.5u details at all (all
opsz-full) — they were designed for weight-compat, not fine
detail. Four purpose-built demo icons prove the mechanism:

| Icon | What it demonstrates |
|---|---|
| **bullseye** | Concentric rings, inner hole 1.0u → collapses at 16px. Wght-incompatible (the hole dies at bold) → frozen on wght in the 2-axis font. |
| **bullseye-14** | Same, inner hole 1.4u → collapses at 16px AND survives bold (0.4u hole at width 3) → varies on **both** axes. The dual-axis window is holes in (1.0u, 1.5u): big enough to survive bold, small enough to die at 16px. |
| **square-target** | Concentric squares, inner hole 1.0u → collapses; wght-incompatible like bullseye (straight lines don't save a 1.0u hole). |
| **bar-stripes** | Six bars with 1u gaps → 5 gaps close at 16px, nothing collapsible. The limitation, demonstrated: opsz cannot fix gaps. |

### The 2-axis font: opsz and wght coexist — with a caveat

`GeneratedIconsOpszWght-Variable` (2,680 B woff2, 9 glyphs) builds
with 0 frozen in Small and 2 frozen in Bold/SmallBold (bullseye,
square-target — the 1.0u-hole icons). Verified by instantiating
at the four corners + the centre (`experiments/verify_2axis.py`):

- bullseye-14's hole: 1.39u at (24,400) → 0 at (16,400) →
  0.38u at (24,700) → 0 at (16,700) → 0.44u at (20,550).
  Both axes move it, independently, and the centre interpolates.
- bullseye (frozen on wght): identical at (24,700) and (16,700)
  to the default — but it DOES vary on opsz at wght 400 (hole 0
  at (16,400)). At (20,550) its hole is 0.76u, not 0.5u: the
  frozen Bold/SmallBold masters attenuate the opsz effect
  bilinearly toward the frozen corner. A glyph frozen on one axis
  still varies on the other, but the variation fades toward the
  frozen corner — freezing is per-glyph-per-master in varLib,
  there is no per-contour freezing.
- mushroom at (16,700): the dots' 1u fill disks collapse (at bold
  the ring hole grows to 2u and the 1u disk inside it becomes a
  target) — per-master derivation, working as designed.

The structural finding: in stroke-based sets, the opsz-varying set
and the wght-varying set are nearly disjoint by construction — a
glyph with a collapsible small hole (≤ 1.0u) almost always freezes
on wght, because the hole dies at bold. Only holes in the (1.0u,
1.5u) window vary on both. The axes coexist in one font; per glyph,
a glyph typically varies on one axis or the other.

### `font-optical-sizing: auto` works

Chrome picks opsz from the font-size automatically: at 16px, `auto`
renders pixel-identical (0 differing pixels) to explicit
`font-variation-settings: "opsz" 16`, and `none` renders
pixel-identical to explicit `"opsz" 24` (the default). Authors
don't need to set opsz manually — the axis just works. (Measured
on bullseye-14; bullseye's 1.0u hole differs by only ~1px at 16px,
too small to distinguish settings — the test needs a ≥ 1.4u hole.)

### Renders

`generated/renders/opsz-proof-8x.png` (screenshot at device scale
factor 1, magnified 8×): side-by-side 16px, opsz 24 (no
compensation — the problem) vs opsz 16 (the fix), plus an
interpolation strip (bullseye, opsz 16→24 at 24px). Verified by
eye at 12× magnification: bullseye-14's centre goes from a grey
smudge (opsz 24 @16px) to a solid dot (opsz 16 @16px);
square-target's centre from a light hole to a solid square;
bar-stripes identical on both sides (gaps, unfixable). The strip
shows the hole opening smoothly (centre 4×4 mean 28 → 37 from
opsz 16 to 24).

### Honest limits

- **Gaps are not collapsible.** The most common small-size loss
  in dense icons (qr-code, bar-stripes) is gap closure, and
  collapse cannot fix it. A gap-widening derivation (moving
  shapes apart in the small master) is a different mechanism,
  not built here.
- **The probe measures dying, not degrading.** A 1px feature
  survives by convention but renders faint; a sub-pixel gap
  renders as a faint line, not nothing (bar-stripes' stripes are
  still distinguishable at 16px, just low-contrast). The probe's
  "dies" is a geometric statement; visual degradation is a
  gradient the probe doesn't score.
- **Inter-shape holes need the unioned font.** The 2-axis font
  cannot collapse them (derivation gap). If a set's small holes
  are mostly inter-shape, the 1-axis unioned font is the right
  carrier for opsz and wght stays a separate font.
- **Freezing attenuates the other axis.** A glyph frozen on wght
  loses opsz variation toward the bold corner (bilinear). There
  is no per-contour freezing in varLib.
- **The 1.0u-hole demo icons freeze on wght.** Only the (1.0u,
  1.5u) window varies on both axes; the window is narrow and
  most real small holes (1.0u, from integer-coordinate designs)
  sit below it.

### Weight compensation: thicker strokes at small sizes

Cindy's expectation (#12): "as size decreases the visual thickness
and weight of icons remain consistent, so I would expect lines to
become thicker when size reduces." The collapse-only small master
keeps the 2u stroke, which renders at 1.33px at 16px — visibly
thinner than the 2px stroke at 24px. The weight-compensated small
master thickens strokes by outward-offsetting the unioned outline,
combined with the existing detail collapse
(`generated/weight_comp.py`).

**The three-way delta rule.** Per icon, the applied offset is
δ = min(δ_target, δ_vis, δ_fuse, δ_topo):

- δ_target = 0.5u — full px-compensation: a 2u stroke becomes 3u
  at 16px, rendering at the same 2px as the 24px default.
- δ_vis — keeps every ≥1px feature ≥1px after thickening (Rule V:
  compensation must not kill anything that would otherwise
  survive). Gaps are measured exactly (segment–segment distance);
  holes by bbox min-dim.
- δ_fuse — no gap below a 0.5u floor. A 1u gap fusing to 0 is
  worse than a faint 1u gap (bar-stripes would become a solid
  block); a 0.5u gap still renders as a faint separation at 16px.
  The 0.5u floor is a chosen constant, documented as tunable.
- δ_topo — the largest topology-preserving offset (no hole closes,
  no gap merges, no contour splits), measured on the
  collapse-adjusted union (details that die anyway must not
  constrain compensation). Resampling needs 1:1 contour mapping,
  so topology changes cap δ.
- δ < 0.05u → no compensation (identical master; collapse still
  applies).

**The probe oracle (the fix that made Rule V hold).** The bbox
δ_vis overestimates the true waist of wedge/crescent holes:
ship-wheel's 8 wedge holes read 3.0u by bbox but taper to a point,
so the bbox-only rule allowed δ = 0.5 — killing all 8 wedges at
16px. The first full-set run (v1, bbox only) had 162 violators /
224 extra deaths. The probe IS the definition of "dies at 16px",
so δ_vis is now `min(bbox δ_vis, probe δ_vis)`, where the probe
δ_vis is the largest offset at which `evaluate_opsz` loses no
additional detail (grid scan + bisection), plus a post-check that
verifies the probe at the exact applied δ and steps down 0.01u at
a time (the probe's lost count is a step function with ±1 noise,
so a narrow violation can hide between grid points — 34 icons in
v2). v3: **0 extra deaths across all 2,371 compensated icons.**
The probe binds 184 icons (7.6%); biggest trims: cherry 0.5 →
0.06, land-plot 0.49 → 0.11, citrus 0.5 → 0.15, ship-wheel 0.5 →
0.47.

**Lucide, measured (v3, `generated/opsz-comp-lucide.json`).**

- Full compensation (δ = 0.5): **820/2,410 (34.0%)**.
- Meaningful (δ ≥ 0.25): **1,969 (81.7%)**.
- No headroom (δ = 0): 39 (1.6%) — mostly a ~1.5u gap or hole
  that barely survives at 16px; any thickening kills it.
- The distribution is bimodal: a spike at δ = 0.25 (974 icons,
  40.4% — Lucide's integer-coordinate design puts 2u gaps
  everywhere; δ_vis = (2.0 − 1.5)/2 = 0.25) and a spike at 0.5.
- Binders: vis 1,395 (57.9%), probe 184 (7.6%), target 820,
  fuse 7, topo 4. Topology is almost never the limiter (only 25
  icons change topology below δ = 0.5); the visibility rule is.
- Min gap: median 2.0u, p10 1.895u; 1,382 icons in [1.5u, 2.5u),
  512 ≥ 2.5u, only 22 below 1.5u.
- Ink ratio (compensated/default): median 1.267, mean 1.341,
  p10 1.222, p90 1.513.
- Compensation fractions: δ = 0.5 → 100% of target weight (3u =
  2px); δ = 0.25 → 83% (2.5u = 1.67px); δ = 0 → 67% (2u = 1.33px,
  uncompensated).

**The derivation.** The small master is the default glyph's
contours resampled onto the offset path's contours (arclength
resampling, corner-preserving, from `fill_fix.morph_contour`),
with collapse targets identified on the THICKENED geometry
(thickening shrinks holes, so more fall below 1.5u and collapse).
Matching is depth-aware + size-aware (bbox-centre distance +
|√bbox-area| difference, same nesting depth only) — centre-only
matching scrambles concentric contours (bullseye's 6 rings share
a centre). Unmatched small contours (< 1.5u) collapse to their
centroids; unmatched large contours or split targets fail the
resample and fall back to collapse-only. Two bugs fixed en route:
`fill_fix.resample_closed_corners` crashed for contours with
exactly one sharp corner (k == 1 starved point allocation), and
the naive segment walk dropped grouped quads in a single
qCurveTo (bullseye's circle flattened to 9 points). The flat
derivation (for the 2-axis font) tracks offset shapes' own
contour starts — offsetting closes small holes (mushroom's dot
annuli), so default-shape starts corrupt the mapping.

**Fonts built and verified.**

- `GeneratedIconsOpszComp-Variable` (~2.6 KB woff2): 1-axis opsz,
  unioned, 9/9 compatible, 0 frozen.
- `GeneratedIconsOpszWghtComp-Variable` (~5.2 KB woff2): 2-axis
  opsz × wght, flat. bullseye + square-target frozen on wght
  (the same pre-existing wght incompatibility as the
  uncompensated 2-axis font — their 1.0u holes close at bold).
  Verified with the fontTools instancer at all four corners +
  centre: ink grows monotonically with both axes (except mushroom
  at small+bold, −0.7% — 2 details correctly collapse), no
  interpolation explosion. The small-bold master uses the SAME
  absolute δ target (0.5u), not the proportional 0.75u — uniform
  absolute thickening, no over-thickening at small+bold.
- `LucideOpszCompSample-Variable` (~8.1 KB woff2): 24-icon Lucide
  sample spanning every band (full, vis, fuse, topo, probe,
  collapse, none), 24/24 compatible, 0 frozen.
- `font-optical-sizing: auto` works: at 16px, `auto` renders
  pixel-identical to explicit opsz 16 (0 differing pixels).

**Small + bold.** Bold masters have less headroom
(`generated/opsz-comp-bold.json`): full 577 (23.9%), meaningful
1,649 (68.4%), none 117 (4.9%). The fuse rule dominates at bold
(1,016 icons, 42.2% — bold strokes are 3u, so gaps are 1u
tighter and hit the 0.5u floor). Meaningful at both weights:
1,614 (67.0%). But bold NEEDS less compensation: a 3u stroke
already renders at 2px at 16px without any offset — the target
weight. The small-bold master needing δ ≈ 0 for many icons is the
correct outcome, not a failure. The mid-weight shortfall is real
but modest: at (16, 550) with δ_reg = 0.25 and δ_bold = 0, the
stroke is ~2.75u = 1.83px vs the 2.5px 24px reference (73%).

**Renders** (`generated/renders/`; headless Chromium, grayscale
anti-aliasing via `--disable-lcd-text` — subpixel rendering
fringes badly under 8–12× magnification):

- `opsz-comp-proof-8x.png`: 16px opsz 24 vs opsz 16 for all 33
  icons, rows labeled with δ + binding rule. Visually QA'd:
  bar-stripes' gaps survive (fuse rule), ship-wheel's wedges
  survive (probe cap at 0.47), ufo/bike/wand identical (δ = 0),
  no mangled glyphs.
- `opsz-comp-weight.png`: masters at 48px (opsz 24 vs 16) +
  kite interpolation strip (opsz 16→24, smooth) + auto check.
- `opsz-comp-samesize.png`: perceived-weight proof at the SAME
  8× magnification — the compensated 16px stroke (3u = 2px)
  matches the 24px stroke (2u = 2px) pixel-for-pixel; the
  uncompensated 16px stroke is visibly thinner. (Same
  magnification, not same display size: magnifying to the same
  cell size would make the 16px stroke look 1.5× thicker than
  the 24px stroke even when they are the same 2px on screen.)

**Honest limits (weight compensation).**

- **Most icons get half compensation, not full.** Only 34.0% reach
  δ = 0.5; the 2u-gap cluster (40.4%) stops at δ = 0.25 (83% of
  target weight). Full weight consistency is a minority outcome —
  the gaps Lucide draws at integer coordinates are the binding
  constraint.
- **Self-gaps (U-notches) are not measured.** The gap probe only
  sees inter-contour distances; a notch in a single contour
  (ship-wheel's spoke notches are holes, so the probe catches
  them — but a true single-contour notch would not be). Renders
  are the backstop; none showed notch fusion in the sample.
- **Fusion handling is not built.** If a gap would fuse, δ_topo
  caps δ instead of merging the contours (resampling needs 1:1
  mapping). A 2-contours → 1-target merge is a possible extension
  if sub-1u gaps turn out common (only 5 icons have min_gap < 1u).
- **The 0.5u fuse floor is a chosen constant.** It is not
  measured from perception; a lower floor would allow more
  compensation on gap-dense icons at the risk of visible fusion.
- **The probe has ±1 noise.** The post-check steps down on a +1
  reading whether it is a real death or noise — a few icons may
  be capped 0.01–0.02u below their true safe δ. Negligible
  (0.02–0.04u of stroke).
- **Mid weights are under-compensated.** The opsz axis cannot
  fully compensate at every weight because the bold master has
  little headroom; (16, 550) reaches ~73% of target weight in the
  worst case (δ_reg = 0.25, δ_bold = 0).
