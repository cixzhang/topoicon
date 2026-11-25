# Phosphor cross-set validation

Measured 2026-11-23. The duotone rules in `DUOTONE.md` and the fill
rules in `fill-rules-data.json` (TOPOLOGY.md §14) were derived from
lucide-extended — a community fork, not a Lucide master. Cindy
flagged that we need a set with a real designed duotone master to
derive rules from. This note tests the same claims against
**Phosphor Icons**: MIT licensed, 1,512 icons, six designed weights
per icon (thin, light, regular, bold, fill, duotone); duotone is a
first-class weight (fill layer at 20% opacity + outline at 100%).

**Framing.** Per Cindy's format decision of 2026-11-23
(EXPECTATIONS.md #15), the format stores all variation versions as
masters — one authored topological structure per variant — rather
than deriving variants from a single canonical form. The derivation
rules validated here are therefore **generation tools** (first-draft
variants from an outline) and **fallbacks** for unauthored variants,
not the format's variation mechanism. Where Phosphor's authored
masters hit the same semantic walls the fill test found, that
strengthens the masters decision; where the rules hold across both
sets, those are the reliable generation rules. See §7.

Data: `topology/phosphor-topology.json` (regular-weight
decomposition, same record format as `dist/topology.json`),
`topology/phosphor-duotone-mapping.json` (same format as
`duotone-mapping.json`), `topology/phosphor-fill-rules-data.json`
(same format as `fill-rules-data.json`). Scripts:
`topology/analyze_phosphor.py` (all three phases),
`topology/render_phosphor_examples.py`. Renders:
`topology/renders/phosphor-examples.png`
(`topology/phosphor-examples.html`).

## 1. Verdict

**The hole-based rules generalize; the hole-only model does not.**
Where Phosphor washes holes, it behaves almost exactly like
lucide-extended (whole voids, binary coverage, size-ordered
selection, ~94% derivable). But a quarter of Phosphor's washes
don't touch a hole at all — the wash closes an implied region of
an open shape (the arrowhead triangle) or sits behind the mark as
a background plate (the rounded rect behind check). The refined
hypothesis from DUOTONE.md §1 — duotone needs ≥ 2 regions — is
**false** on Phosphor: 108 single-region icons have duotone
variants. The wash needs a washable *region*, and regions include
implied closures and plates, not just holes.

The fill patterns hold directionally but with different weights:
islands become holes (83.7% vs 91.1%), single holes fill (83.0%
vs 93.0%), and the bigger hole fills first (83.4% vs 75.9% — the
one rule that got *stronger*). The bridge cutout is much rarer
(13.0% vs 39.4%): Phosphor's fill keeps one surface and carves a
groove where lucide-extended splits into two. And Phosphor's fill
merges disjoint surfaces into plates, turning the voids between
them into holes — a pattern the Lucide set barely shows.

**On the masters decision.** The fill generation test
(`fill-generated.json`, TOPOLOGY.md §14) matched the provided
Lucide fill exactly for only 520/1,810 icons (28.7%), which is what
drove Cindy's decision to store all variants as masters. Phosphor
confirms the same walls on a designed master set: the 2-hole choice
splits across five outcomes and P4 holds only 83.4% (1 in 6 times
the designer fills the *smaller* hole); multi-hole mode splits
three ways with overlapping hole-area distributions; kept holes
overlap filled holes in size (kept max 225u² vs lost median
107u²), so size predicts but never determines the fate. Derivation
is a generator, not a reproduction — on both sets.

| claim (Lucide-extended) | Phosphor | verdict |
|---|---|---|
| wash = union of whole hole voids | 74.3% of washes (1,121/1,510); 23.9% new-region | **partial** — holds for hole-washes, not universally |
| per-hole coverage binary | washed mean 1.0000, unwashed mean 0.0015; 3 partial holes | **holds** (3 exceptions) |
| which holes: size-ordered | 89.7% (vs 92.4%) | **holds** |
| derivable by fixed rule / +2-param | void subset: 85.8% / 93.8% (vs 90.2% / 95.8%) | **holds, slightly weaker** |
| duotone needs ≥ 2 regions | 108 R=1 icons have variants | **false** |
| duotone needs ≥ 1 hole | 298 0-hole icons have variants | **false** |
| wash never a whole surface | max IoU 0.49, zero > 0.95 | **holds** |
| P1 islands → holes | 83.7% (vs 91.1%) | **holds, weaker** |
| P2 bridge cutout | 13.0% (vs 39.4%) | **holds, much rarer** |
| P2/P4 fill-one-hole | 59.9% (vs 37.3%) | **holds, dominant** |
| P3 single hole fills | 83.0% (vs 93.0%) | **holds, weaker** |
| P4 bigger hole fills | 83.4% (vs 75.9%) | **holds, stronger** |
| representation decomposes | 1,512/1,512, 0 failures | **holds** |

## 2. Method

**Sources.** `@phosphor-icons/core` assets (regular, duotone,
fill), 1,512 icons each, identical name sets. Regular is the
outline analog: Phosphor draws no strokes — every weight is
separately drawn filled outlines, so the regular weight's ink is
already rings-as-filled-shapes (one compound path per icon, 100%
one-shape).

**Adaptations.** (1) Phosphor draws on a 256×256 grid: coordinates
are normalized to the 24-unit working space (scale 24/256) on the
pathops paths after conversion, before any comparison with Lucide
numbers. (2) The duotone split is by opacity, not stroke: wash =
fill + opacity < 1 (the 20% layer, exactly one path per icon);
line = fill + opacity == 1. Phosphor paths inherit
`fill="currentColor"` from the SVG root, so the sub-SVG builder
preserves the source root attrs (the Lucide version's
`fill="none"` root would drop them). (3) The visible wash is
V = W − L (the duotone line layer), not W − I: the wash is drawn
under the line, so what you see is the wash minus the line. For
1,411/1,510 icons the line matches the regular weight (XOR ≤
0.01; 1,343 exactly 0.0) and the distinction is moot; for
the 99 redrawn-line icons (§4) W − L is the true visible wash.
Checked: using W − I instead reclassifies 16 icons (all from
some/all-voids to mixed).

**The winding fix (a real pipeline bug, caught by Phosphor).**
The first topology run failed on 684/1,512 icons with "union area
exceeds sum of shape areas" — e.g. approximate-equals, whose two
wavy bands have opposite windings, so raw `Path.area` (signed
contour-area sum) cancels to ~0 while the true ink is 6,540u².
Phosphor packs multiple disjoint shapes into one path element with
mixed windings; Lucide's one-shape-per-path files never exposed
it. Fix: simplify each path (`fix_winding`) before measuring its
area. The union itself was never wrong (it simplifies too) — only
the diagnostic sum. After the fix: 1,512/1,512, max area excess
4.8e-05, max reconstruction XOR 1e-06. The duotone and fill
phases were unaffected (they measure unioned/op regions only).

**No version skew.** All three weights ship in one package
version, so there is no 1.73-vs-1.77 skew to control for — but
the weights are still separate drawings (the duotone line is
redrawn for 99 icons, §4; the fill grid moves in dots-nine, §5),
so "redraw difference" remains a live alternative explanation for
residual mismatches, as in the Lucide analysis.

## 3. Topology: the representation holds on a second set

Regular-weight decomposition: **1,512/1,512 ok, 0 failures**
(same as Lucide's 2,410/2,410). The surface/hole representation
is not a Lucide artifact.

| | Phosphor regular | Lucide outline |
|---|---|---|
| icons | 1,512 | 2,410 |
| surfaces total (per icon) | 3,306 (2.19) | 6,071 (2.52) |
| single-surface icons | 613 (40.5%) | 633 (26.3%) |
| single-surface 1-hole / 0-hole / multi-hole | 147 / 110 / 356 | 167 / 114 / 352 |
| 0-hole surfaces | 1,873 (56.7%) | 3,864 (63.6%) |
| dot-like surfaces | 24 | 413 |
| island surfaces | 693 | 1,092 |
| one-shape icons | 1,512 (100%) | 111 (4.6%) |
| mean regions R (surfaces + holes) | 3.98 | 3.94 |
| R = 1 icons | 110 (7.3%) | 114 (4.7%) |
| 0-hole icons | 300 (19.8%) | 561 (23.3%) |
| max nesting depth | 4 (3 icons) | 4 (5 icons) |

Two structural differences follow from how Phosphor draws: every
icon is one compound path, so one shape routinely yields many
surfaces (899 one-shape multi-surface icons vs Lucide's 1), and
single-surface multi-hole icons are far more common (356 vs 352
on a much smaller set — Phosphor's rings carry more holes). The
mean region count is nearly identical (3.98 vs 3.94), so the
color-split capacity of the two sets is the same even though the
shapes differ. Dot-like surfaces are nearly absent in Phosphor
(24 vs 413) — its small features are drawn bigger or merged into
rings.

## 4. Duotone: the hole rules hold; the hole-only model fails

### 4.1 Wash classes

| class | Phosphor | Lucide-extended |
|---|---|---|
| all-voids | 626 (41.5%) | 974 (60.8%) |
| some-voids | 495 (32.8%) | 622 (38.8%) |
| new-region | 361 (23.9%) | 1 (0.1%, skew artifact) |
| mixed | 28 (1.9%) | 5 (0.3%, skew artifacts) |
| no-visible-wash | 0 | 0 |

The headline difference is the **new-region class: 361 icons
(23.9%)** whose visible wash sits mostly outside the regular
form's holes — real in Phosphor (no skew to blame), versus a
single skew artifact in Lucide. 298 of the 361 have **zero
holes**; the wash cannot be a hole phenomenon for them at all.

### 4.2 The refined hypothesis fails

DUOTONE.md §1 refined Cindy's hypothesis to "duotone needs ≥ 2
regions (surfaces + holes)" — true for all 1,602 Lucide duotone
icons (min regions 2). On Phosphor: **min regions 1, with 108
R=1 icons carrying duotone variants** (all arrows, carets, check,
plus, minus, x, numbers, waves — single-surface 0-hole marks).
And **298 0-hole icons (19.7% of the duotone set)** have washes,
versus zero in Lucide. The binding constraint is not the region
count: it is whether the icon has a washable region, and
Phosphor's washes create regions the topology doesn't have (§4.4).

### 4.3 What generalizes: the hole-wash mechanism

On the **void subset** (1,121 icons whose wash is all/some voids),
every Lucide finding reproduces:

- **Whole voids, binary coverage.** Washed holes: mean coverage
  1.0000, min 0.992. Unwashed: mean 0.0015. The wash takes whole
  voids or none — with exactly **3 exceptions** in the set
  (baseball 0.334, chalkboard 0.581, chalkboard-teacher 0.382):
  sub-hole washes where the wash shape covers part of a hole's
  void (chalkboard's wash is the board minus the tray area). So
  coverage is *almost* binary, not exactly — the Lucide set had
  zero partials, Phosphor has three.
- **Size-ordered selection.** Multi-hole void icons (668): all
  147 (22.0%), k-largest 263 (39.4%), k-smallest 189 (28.3%),
  other 67 (10.0%), none 2 — **89.7% size-ordered** (Lucide
  92.4%). k=1 largest 233 vs k=1 smallest 121: background wash
  still dominates ~2:1. Phosphor's eye is the instructive flip:
  Lucide's eye washes the pupil (accent, smallest hole);
  Phosphor's eye washes the big eye hole (background, largest
  hole). Same mechanism, opposite choice.
- **Derivability.** Void subset: no-parameter rules reproduce
  962/1,121 (**85.8%**, Lucide void subset 90.2%); +k-rules
  1,052/1,121 (**93.8%**, Lucide 95.8%); residual 69 (**6.2%**,
  Lucide 4.2%). Slightly weaker on both measures — Phosphor's
  designers pick non-size-ordered subsets a little more often —
  but the same shape: ~86% no-decision, ~8% a (direction, k)
  choice, ~6% per-hole design. The residual has the same
  character as Lucide's (chart-pie washes the middle slice, cube
  picks one of two equal faces, books washes a scattered subset).
  Single-hole void icons: 452/453 reproduced.
- **Never a whole surface.** Best wash-vs-surface IoU 0.4924
  (unite); zero icons above 0.95 — stronger than Lucide's 0.745
  max.
- **Best single rule.** `largest_void` reproduces 696 overall
  (46.1%; 62.1% of the void subset) vs Lucide's 69.7% — diluted
  by the new-region icons, and lower even on the void subset,
  because Phosphor picks multi-hole subsets more often
  (some-voids 44.2% of the void subset vs Lucide's 39.0%), so
  single-hole rules hit less. `all_strict_voids` is the
  best-rule winner for 599 icons (vs Lucide's 955).

Overall best-rule coverage is 1,052/1,510 (**69.7%**, Lucide
89.9%) — but that number is dominated by the 361 new-region
icons no hole rule can reproduce. The honest comparison is the
void subset above.

### 4.4 What's new: two more wash modes

The 361 new-region washes cluster by wash shape (fill-ratio
proxy — the wash area over its bounding-box area):

| wash shape | count | what it is |
|---|---|---|
| rect (fill ≥ 0.98) | 125 | background plate — a rectangle behind the mark |
| triangle (fill 0.4–0.6) | 110 | implied closure — closes an open shape with a straight edge |
| disc (fill ≈ π/4) | 40 | circular plate behind the mark |
| rounded-rect (fill 0.90–0.98) | 15 | plate with heavy corner rounding |
| sector / silhouette (0.60–0.76) | 34 | partial plates, arc sectors |
| other low-fill | 37 | assorted silhouettes |

**Mode 1 — implied closure (110+).** The wash closes an open
shape: arrow-down's wash is the arrowhead triangle (the chevron
band plus an implied straight top edge); caret-down's the same;
arrow-bend/arrow-elbow/arrow-u all wash their arrowhead
triangles. The region is *implied* by the ink — it is not a
topological hole because the band doesn't enclose it — and the
designer supplies the closing edge. This is the mechanism that
lets R=1 icons wash.

**Mode 2 — background plate (140 rects + 40 discs + 15
rounded-rects).** The wash is a plate behind the whole mark:
check and plus sit on rounded-rect plates, arrow-clockwise and
asterisk on discs, approximate-equals on a square. The plate is
a *new region* the designer adds — it exists in neither the
outline's surfaces nor its holes.

**The line is redrawn for plates.** 99 duotone icons (6.6%) have
a line layer that differs from the regular weight (line XOR >
0.01, max 1.60), concentrated in the new-region class (79/99).
check's line is a *smaller* checkmark (bounds 5.25–19.5 vs
regular 3.0–21.75) inset to sit on the plate; wifi-high's arcs
are redrawn at a larger radius. The wash and the line are
designed together for the duotone weight — the line is not
always the regular weight reused. (This is also why V is computed
against the line layer, §2.)

**Mixed washes (28)** split into two groups: 16 redrawn-line
icons (the boolean/half family — unite, exclude, intersect,
subtract, circle-half, square-half, drop-half — whose redrawn
line exposes wash over regular-ink regions) and 12 originals,
mostly **-slash icons** (chat-slash, shield-slash,
video-camera-slash, drop-slash): the slash band's wash region
isn't a hole, so a hole-wash plus a slashed region reads as
mixed.

**Wash construction.** 0/1,510 wash paths match a regular or
line path d-string (Lucide: 647/1,717 wash paths were exact
filled copies of a line path). Phosphor's wash is always a
separately drawn shape — the silhouette or plate, not a filled
copy of the outline. That is *why* the new-region modes exist:
a filled copy of the outline can only ever cover holes, while a
separately drawn wash can close implied regions and add plates.

### 4.5 The color-split model, revised

DUOTONE.md §7's model — regions (surfaces + holes) are the
colorable units; wash needs ≥ 1 hole; only R=1 icons are
unsplittable — needs a third region kind. The washable units
are:

1. **Holes** (the Lucide mode): wash = union of whole voids.
   Needs ≥ 1 hole. 1,121 Phosphor icons.
2. **Implied closures**: the wash closes an open shape with a
   designer-supplied edge. Needs an open band with an implied
   interior. 110+ icons.
3. **Plates**: the wash is a background region (rect/disc) the
   designer adds. Needs nothing — every icon can take a plate.
   180 icons.

The R ≥ 2 precondition is replaced: a color split needs a
washable region of any of the three kinds, and since plates are
always available, the precondition for duotone as such is
vacuous — what varies is *which* mode the designer picks. The
format implication from DUOTONE.md §7 (one bit per hole) covers
only mode 1: implied closures need a closing edge (derivable in
principle — the convex hull edge? the chord between the band's
endpoints? — untested), and plates need their own geometry (a
rect/disc + insets, or an explicit region). The per-hole wash
bit stays the right encoding for mode 1; modes 2–3 need a
per-icon wash-region attribute instead of (or in addition to)
hole bits.


## 5. Fill: the patterns hold, the weights change

Same method as `fill_rules.py` (regular vs designed fill weight),
same verdicts. 1,510/1,512 pairs ok; the 2 failures are
graduation-cap and hand-withdraw, where the fill union has a
contour sharing a vertex with its parent (the tassel sliver
touches the cap at exactly one point), so the first-point
containment test finds no parent — a known edge case of
`decompose()`, 0.13% of the set.

### 5.1 Pattern-by-pattern

| pattern | Phosphor | Lucide-extended | verdict |
|---|---|---|---|
| P1 islands → holes | 580/693 = 83.7% | 988/1,085 = 91.1% | holds, weaker |
| P1 INVERTED | 43 (6.2%) | 86 (7.9%) | same |
| P1 VANISHED | 47 (6.8%) | 8 (0.7%) | **10× more** |
| P1 INK | 21 (3.0%) | 3 (0.3%) | more |
| P2 CUT (bridge cutout) | 34/262 = 13.0% | 149/378 = 39.4% | **much rarer** |
| P2 FILL_ONE | 157/262 = 59.9% | 141/378 = 37.3% | **dominant** |
| P2 FILL_BOTH | 34 (13.0%) | 63 (16.7%) | same |
| P2 SPLIT_OTHER | 24 (9.2%) | 19 (5.0%) | more |
| P2 CUT_KEEP | 5 (1.9%) | 0 | new outcome |
| P2 KEEP_BOTH | 7 (2.7%) | 6 (1.6%) | same |
| P3 single hole FILLED | 711/857 = 83.0% | 1,301/1,399 = 93.0% | holds, weaker |
| P3 KEPT | 144 (16.8%) | 94 (6.7%) | **2.5× more** |
| P4 bigger hole fills (area) | 131/157 = 83.4% | 107/141 = 75.9% | **holds, stronger** |
| multi-hole SINGLE | 248/313 = 79.2% | 146/258 = 56.6% | **much more** |
| multi-hole SPLIT | 29 (9.3%) | 49 (19.0%) | rarer |
| multi-hole INVERSION | 33 (10.5%) | 63 (24.4%) | rarer |

**P1 (islands → holes) holds at 83.7%.** The gap to Lucide's
91.1% is mostly VANISHED (47 vs 8): Phosphor's fill *drops*
small islands instead of cutting them as holes — the battery
charge bars (area 10.8) vanish in the fill weight, where
lucide-extended would punch them out. Detail-drop is a real
fill behavior the Lucide set barely shows (0.7%).

**P2 (bridge cutout) is much rarer: 13.0% vs 39.4%.** The
pattern is real on Phosphor (brain's hemispheres split at a
1.5u bridge with a 1.499u gap; butterfly, coffee-bean,
currency-dollar, number-eight, prohibit), but it is not the
default two-hole fate — **FILL_ONE is (59.9%)**. The reason is
visible in the multi-hole modes: Phosphor's fill stays ONE
surface 79.2% of the time (vs 56.6%), splitting only 9.3% (vs
19.0%). Phosphor draws its fill as a single silhouette and
fills one hole; lucide-extended splits more readily. Relatedly,
Phosphor carves **grooves instead of splits**: filled holes
classified SLOT (a thin void over outline ink — the bridge cut
that doesn't separate surfaces) number 339 vs Lucide's 149,
while CUT outcomes are 34 vs 149. Same bridge, different
treatment: groove vs split.

**P3 (single hole fills) holds at 83.0%**, with Phosphor keeping
holes 2.5× as often (16.8% vs 6.7%). The size rule behind P3 is
*sharper* on Phosphor: lost holes average 115.05u² (median
107.2), kept holes 24.48u² (median 7.07) — kept holes are an
order of magnitude smaller. (Lucide: lost 117.42/77.2, kept
17.97/13.1.) Small holes survive; big holes fill — in both
sets, with a wider gap in Phosphor's. The island effect also
holds: holes containing an island fill 96.4% of the time (vs
99.8%), island-less holes 76.6% (vs 88.9%).

**P4 (bigger hole fills) holds and strengthens: 83.4% by area**
(vs 75.9%), 76.4% by inradius (vs 73.8%). When a two-hole
surface fills one hole, it is the larger hole in 5 out of 6
cases on Phosphor. This is the most portable of the four
patterns — the deciding factor Cindy's pattern 4 left open
(size) is confirmed on both sets, more strongly on the
designed master.

**Cut geometry scales with stroke weight.** Phosphor's regular
stroke is 16u on the 256 grid = 1.5u in 24-space (Lucide: 2u),
and the measurements follow: two-hole bridge width median 1.5
(vs 2.0), cut gap width median 1.5 (vs 2.0). The CUT mechanism
is the same; the dimensions are the stroke weight's.

### 5.2 Plate-merge: fill encloses inter-surface voids

Filled holes classified OTHER (matching no outline hole,
island, or ink above 0.3): **225 in 115 icons** vs Lucide's 2.
Two causes, both "the fill is a separate drawing":

- **Plate-merge (barcode).** Regular barcode is 8 separate bar
  surfaces, 0 holes. The fill is ONE plate with **7 holes** —
  the gaps between the bars, enclosed when the fill merged the
  bars into a plate. The holes sit in regions that were void
  (not holes) in the regular form. Same for circle-dashed,
  rectangle-dashed, link-break, list-bullets/dashes/checks:
  fill merges disjoint surfaces into a plate, and the voids
  between them become holes. This is the fill analog of the
  duotone plate wash (§4.4): the fill weight adds a spanning
  region the outline doesn't have.
- **Redrawn grid (dots-nine).** Regular dots-nine is 9 dots on
  a 6.375u grid; the fill is a plate with 9 dot-holes on a
  **4.875u grid** — the designer re-centered a tighter grid, so
  8 of 9 holes miss their regular dots entirely (overlap 0.0)
  and only the center hole matches (SLOT 1.0). A redraw
  displacement, not a semantic pattern — but it shows the fill
  weight is drawn, not derived, even in a same-version master.

### 5.3 The ISLAND/KEPT classifier artifact

Filled-hole classes: KEPT 1,468, SLOT 339, OTHER 225, **ISLAND
3** — vs Lucide's KEPT 1,297, SLOT 149, OTHER 2, **ISLAND
319**. The ISLAND gap looks behavioral but is not: it is a
tie-breaking artifact in `classify_filled_holes`. An
island-turned-hole sits inside its parent outline hole, so it
overlaps the parent hole ~100% *and* the island ~100% — a tie
on all classes (verified: Lucide annoyed's three filled holes
tie at 1.000 on KEPT/ISLAND/SLOT; Phosphor eye's ties at
1.000000). Which label wins is decided by sub-0.001 float noise
in the boolean ops, and the noise breaks toward KEPT on
Phosphor and mixed on Lucide. **The P1 verdicts (§5.1) are the
valid island comparison; the ISLAND/KEPT class split should not
be compared across sets.** (This also qualifies the Lucide §14
ISLAND count of 319 — it is the same tie-break noise, not 319
standalone island-holes.)

## 6. New rules Phosphor reveals

Rules the Lucide set could not show, because lucide-extended's
wash is a filled copy of the outline and its fill is
conservative:

1. **Implied-closure wash.** A wash can close an open band with
   a designer-supplied edge (arrowhead triangles, 110 icons).
   The region is implied by the ink, not enclosed by it.
2. **Plate wash.** A wash can be a background plate (rect/disc,
   ~180 icons) behind the mark, with the line redrawn — usually
   inset — to sit on it (99 redrawn lines).
3. **Sub-hole wash.** A wash can cover *part* of a hole (3
   icons). Coverage is almost binary, not exactly.
4. **Fill plate-merge.** Fill can merge disjoint surfaces into
   one plate; the voids between them become holes (barcode's 7
   gap-holes).
5. **Fill groove-over-split.** Where the bridge inverts,
   Phosphor keeps one surface and carves a groove (SLOT 339)
   where lucide-extended splits into two (CUT 149).
6. **Fill detail-drop.** Small islands vanish in fill rather
   than becoming holes (VANISHED 47, e.g. battery bars).
7. **Line redraw for duotone.** The duotone line layer is a
   separate drawing for 6.6% of icons, not the regular weight
   reused.

## 7. What this means for the format

**The format stores all variation versions as masters.** Cindy's
words, 2026-11-23: "I think fill derivation seems tricky. Perhaps
the format should just include all variation versions as masters."
(EXPECTATIONS.md #15.) Each variant -- outline, filled, duotone --
is its own authored topological structure, not derived from a
single canonical form. Weight and optical size remain derived
within each variant. The fill generation test is the evidence:
520/1,810 exact matches (28.7%), with 162 AMBIGUOUS_2HOLE, 111
AMBIGUOUS_MULTI, and 186 RULE_GAP_P3KEPT cases -- the 2-hole
choice, the multi-hole mode, and the kept-hole call are semantic,
not geometric.

**Phosphor confirms the same walls on a designed master set.**
This matters because lucide-extended is a community fork -- its
ambiguities could have been fork artifacts. They are not:

- **2-hole choice.** Phosphor's two-hole surfaces split across
  five outcomes (FILL_ONE 59.9%, CUT 13.0%, FILL_BOTH 13.0%,
  SPLIT_OTHER 9.2%, CUT_KEEP/KEEP_BOTH the rest) -- the same
  structure gets different treatments. P4 (bigger hole fills)
  holds at 83.4%, which means 1 in 6 times the designer fills
  the *smaller* hole. Size biases the choice; it does not
  determine it.
- **Multi-hole mode.** Three modes (SINGLE 79.2%, SPLIT 9.3%,
  INVERSION 10.5%) with overlapping hole-area distributions
  (CV means 0.679 / 0.576 / 0.506) -- no geometric boundary
  separates them.
- **Kept holes.** P3 KEPT 16.8%, and kept holes overlap filled
  holes in size (kept max 225u^2, lost median 107u^2, both minima
  1.768u^2). The small-hole-survives heuristic is real (kept
  median 7.07 vs lost median 107.2) but it is a tendency, not a
  rule -- the designer keeps some big holes and fills some tiny
  ones.
- **Duotone.** 69 void icons (6.2%) need per-hole design
  (chart-pie washes the middle slice; cube picks one of two
  equal faces), 3 washes are sub-hole, and the plate/closure
  mode choice is per-icon design, not structure.

Even with same-version, same-designer authored masters, the
variant is not recoverable from the outline by rule. **The
masters decision is the right call, and the cross-set evidence
strengthens it.**

**The rules' role: generation tools and fallbacks.** A first-draft
variant from an outline, and the fallback for an unauthored
variant (e.g. the 247 Lucide hole-bearing icons with no duotone
master). The rules that hold across *both* sets are the reliable
generation rules:

- *Duotone hole-wash:* wash = union of whole hole voids; per-hole
  coverage binary; which holes size-ordered (89.7% / 92.4%).
  `largest_void` / `all_strict_voids` reproduce 85.8% of
  hole-washes with no parameters, 93.8% with the k-rule.
- *P1 islands -> holes* (83.7% / 91.1%).
- *P3 single hole fills* (83.0% / 93.0%), with the
  small-holes-survive size heuristic.
- *P4 bigger hole fills* (83.4% / 75.9%) -- the most portable
  fill rule; a fill generator should default to filling the
  larger hole.
- *Duotone mode picker:* holes -> wash the largest (or all);
  no holes + open band -> close the implied region; no holes +
  closed mark -> plate. (The mode correlates with structure; the
  plate/closure geometry itself is authored per icon.)

**The fill generator needs two more operations.** Plate-merge
(union the surfaces, then re-derive holes from the enclosed
voids) and groove (cut a thin void along the bridge instead
of splitting). With those plus the four patterns, the generator
covers the Phosphor behaviors too.

**The wash encoding under masters.** Each duotone master stores
its own wash structure (line structure + wash structure), so
DUOTONE.md §7's one-bit-per-hole encoding is the *draft
generator's* representation, not the format's. The generator
still needs a per-region wash attribute: per-hole bits + an
optional wash-region list (a closure edge or a plate shape).
Open question, unchanged: is the closure edge derivable -- the
chord between the band's endpoints? -- or designed per icon?

**The duotone precondition is vacuous.** Any icon can take a
plate, so "can this icon be duotone" is always yes; the
interesting question is *which mode* the designer picks.

**The representation itself is set-independent.** 1,512/1,512
decomposition with zero failures on a set drawn in a completely
different style (single compound paths, no strokes, thicker
features) -- the surface/hole model is not a Lucide artifact, and
it serves as the per-variant structure language for masters.

## 8. Examples

Rendered in `topology/renders/phosphor-examples.png`
(`topology/phosphor-examples.html`): regular beside duotone
(wash blue) beside fill beside the wash analysis (ink gray,
washed holes green, unwashed holes orange, wash outside holes
blue).

- **heart** — hole-wash. 1 surface, 1 hole; wash = the hole
  (all_strict_voids, XOR 0.0). Fill: donut → disc (P3 FILLED).
- **eye** — background wash. 2 surfaces, 2 holes; washes the
  big eye hole, not the pupil (largest_void, XOR 0.0) — the
  opposite of Lucide's eye, same mechanism. Fill: big hole
  FILLED, pupil KEPT, pupil island → HOLE.
- **brain** — bridge-cutout fill. 3 surfaces, 2 holes; duotone
  washes both (all_strict_voids, XOR 0.0); fill CUTs at the
  1.5u bridge (gap 1.499), hemispheres split, both islands →
  holes.
- **arrow-down** — new-region wash. R=1: the wash closes the
  arrowhead triangle (line redrawn, XOR 0.35). No hole rule can
  reproduce it (best XOR 1.0).
- **check** — plate wash. R=1: rounded-rect plate behind the
  mark; the line is a shrunken check (line XOR 1.44). Fill: a
  plate with the check as a hole (1 surface, 1 hole).
- **chalkboard** — partial-hole wash. The wash covers 58% of
  the board hole (coverage 0.581, best rule XOR 0.42) — one of
  three sub-hole washes in the set. Fill: FILL_ONE.

## 9. Caveats

- **Different inventories.** Phosphor and Lucide draw
  different subjects in different styles (Phosphor: single
  compound paths, 1.5u strokes, more multi-hole rings; Lucide:
  stroke-based, 2u, more dots and islands). Rate differences
  partly reflect population differences, not just designer
  behavior; per-structure rates (e.g. P3 within one-hole
  surfaces) are the fairer comparison and are what §5 reports.
- **Both fills are redraws.** Phosphor's fill is same-version
  (no skew) but still a separate drawing — dots-nine's grid
  moves, battery bars vanish. A mismatch between a rule and the
  provided fill may be a redraw difference, not a rule failure.
- **New-region shape clustering is a proxy.** The rect/disc/
  triangle split uses wash fill-ratio over its bbox, not
  semantic labels; the sector/silhouette and other-low-fill
  buckets (71 icons) were not individually adjudicated.
- **The ISLAND/KEPT split is noise** (§5.3) — in both sets.
  Do not compare it across sets.
- **Two fill failures** (graduation-cap, hand-withdraw):
  tangent contours sharing a vertex with their parent defeat
  the first-point containment test in `decompose()`. The
  topology phase had zero failures; these two arise only in
  the fill weight's geometry.
- **V definition.** Duotone numbers use V = W − L (wash minus
  the duotone line); Lucide's used V = W − I (wash minus the
  outline). The difference moves 16 icons (some/all-voids →
  mixed); all other numbers are unaffected.
- **Flatten-fix re-run (2026-11-24).** All three phases were
  re-run after the `flatten_contour` closing-cubic fix landed
  in `src/topology.py` (closing segments no longer hardcoded as
  `"qcurve"`; Phosphor circle now flattens to r=9.75u, not
  10.70u). `phosphor-topology.json`: 0/1,512 records changed.
  `phosphor-duotone-mapping.json`: 0/1,512 changed. `phosphor-
  fill-rules-data.json`: 475/1,512 records changed in geometry
  fields only — hole centroids (max |Δ| 0.35u), inradii (max
  0.49u), gap widths (max 0.49u), bridge widths (max 0.28u).
  Zero categorical diffs: no verdict, outcome, class, or mode
  changed on any icon, so every number in §§1–8 stands. Three
  aggregate diagnostics shifted, none of them cited in this
  note: cut-gap-width mean 1.81 → 1.861 (median 1.5 unchanged),
  two-hole bridge-width min 1.223 → 1.228 (median 1.5
  unchanged), and the P4 centroid paired counts (centroid_x
  lost_larger 45 → 33, ties 34 → 57; centroid_y lost_larger
  98 → 97, ties 4 → 5 — the bulge removal makes more centroids
  exactly equal). The headline P4 numbers (area 131/157,
  inradius 120/157, has_island 49) are unchanged. A few
  `gap_mid`/`bridge_mid` coordinates jump by up to ~12.9u where
  the nearest-pair search re-selects between candidate pairs;
  those are diagnostic coordinates, not published numbers.
- **Reproducibility.**
  `.venv/bin/python topology/analyze_phosphor.py --workers 4`
  regenerates all three JSONs in ~3 minutes (topology ~1 min,
  duotone ~1 min, fill ~1 min). `topology/render_phosphor_examples.py`
  regenerates the examples (headless Chromium screenshot).
