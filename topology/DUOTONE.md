# Duotone / Color Splits in the Topological Icon Model

Measured 2026-11-23. Data: `topology/duotone-mapping.json` (per-icon
records for all 1,602 duotone icons, produced by
`topology/analyze_duotone.py`). Renders:
`topology/renders/duotone-examples.png` (also
`topology/duotone-examples.html`).

Companion to `TOPOLOGY.md` (§§1–2 representation, §7 filled
comparison, §8 Cindy's format sketch — "a second color is another
structure we combine") and `GENERATION.md` §2 (duo-tone themeability:
full 1,602, every provided variant a clean split) and §7 (the wash
layer "needs a design decision about which regions wash"). This note
tests Cindy's hypothesis that duotone / color splits only apply when
there is more than one surface, and settles where the wash comes from.

## 1. Verdict

**The literal hypothesis is false; the refined hypothesis is true.**

- **False as stated:** 460 of the 1,602 icons with duotone variants
  (28.7%) are **single-surface** in outline form — heart, circle,
  aperture (1 surface, 7 holes). A single surface can carry a duotone
  split.
- **True in the refined form:** every duotone icon has **≥ 2 regions**,
  where regions = surfaces + holes. No duotone icon has regions == 1,
  and the 114 single-region icons in the set (a lone dot or band: 1
  surface, 0 holes) all lack duotone variants.
- **Sharper form, the one that actually binds:** every duotone icon
  has **≥ 1 hole** — zero duotone icons are hole-free. The wash lives
  in holes, so the wash needs a hole. The 561 outline icons (23.3%)
  that are all-0-hole structurally cannot have a wash at all.
- In the duotone form the hypothesis holds trivially: the wash is a
  second structure by construction, so a duotone icon always has ≥ 2
  surfaces across its two structures. The interesting statement is
  about the **outline** form, where the split is a property of the
  outline's regions, not of its surface count.

**Where the wash comes from (one sentence):** the wash is always a
union of whole hole voids — never a partial hole, never a whole
surface, never a new region. The design decision is *which holes*,
and in 92.4% of multi-hole icons the answer is a size-ordered set
(all, the k largest, or the k smallest).

**Derivability:** 89.9% of duotone icons (1,440/1,602) are reproduced
exactly (XOR < 0.05) by a fixed no-parameter structural rule; 95.4%
(1,529/1,602) by a rule plus a 2-parameter per-icon choice
(direction + k). The remaining 4.6% (73) need per-hole semantic
selection; 13 of those are version-skew artifacts, leaving 60 truly
designed cases (3.7%).

**Cross-set update (2026-11-23, PHOSPHOR.md):** the refined
hypotheses above do not generalize. On Phosphor (a designed master
set), 108 single-region icons and 298 zero-hole icons have duotone
variants: the wash can close an implied region of an open shape
(arrowhead triangles) or sit behind the mark as a background plate,
so the wash needs a washable *region*, not a hole, and the
one-bit-per-hole encoding covers only the hole-wash mode. The
hole-based claims in this note (whole voids, binary coverage,
size-ordered selection, ~94% derivable with the k-rule) hold on
Phosphor where the wash touches a hole.

## 2. Method

**Sources.** Outline SVGs: `node_modules/lucide-static/icons/`
(Lucide 1.77.0), 2,410 icons; outline topology:
`dist/topology.json`. Duotone SVGs:
`node_modules/lucide-extended-static/icons/*-duotone.svg` (Lucide
1.73.0), 1,602 files, all matched to outline records (0 unmatched).

**Version skew (important).** The duotone files derive from Lucide
1.73.0, the outline files from 1.77.0; path data differs between
versions, so d-string matches against outline SVGs fail even when
geometry matches. 110 duotone icons (6.9%) have a line-layer XOR
> 0.01 against the 1.77 outline — the icon was redrawn between
versions. All apparent new-region / mixed washes (§4) are skew
artifacts; §4 reports the skew-free subset (1,492 icons) separately.

**Definitions.** For each icon the script converts the outline SVG to
the unioned ink region I, decomposes it into exclusive surfaces with
holes (TOPOLOGY.md §§1–2), and splits the duotone SVG into wash
elements (fill + opacity < 1) and line elements (stroke). The
**visible wash** is V = W − I, where W is the wash region: wash paths
are filled copies of stroke paths and overlap the ink band invisibly,
so only W minus the ink is visible. A hole's **strict void** is the
hole interior minus the outer interiors of islands contained in it;
its **loose void** is the hole interior minus ink. The strict void is
the right comparator: the wash cutouts in ad and settings coincide
with island outer loops, not ink boundaries.

**Rules scored** (XOR fraction of rule region vs V; a rule
"reproduces" the wash at XOR < 0.05):

| Rule | Meaning |
|---|---|
| all_strict_voids | union of all strict voids |
| all_loose_voids | union of all loose voids |
| largest_void | the single largest strict void |
| voids_of_largest_surface | all voids of the largest-area surface |
| voids_of_most_holed_surface | all voids of the surface with most holes |
| depth0_voids | voids of depth-0 surfaces only |
| largest_void_per_surface | the largest void of each surface |
| island_voids | voids of holes belonging to island (depth > 0) surfaces |
| smallest_void | the single smallest strict void |
| k2–k6_largest / k2–k6_smallest | the k largest / smallest strict voids (k is a per-icon parameter) |

**Tolerances.** A hole counts as washed at coverage ≥ 0.90. Coverage
is so binary (§4) that the threshold choice does not matter.

## 3. Hypothesis test

Outline surface counts of the 1,602 icons with duotone variants:

| surfaces | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| icons | 460 | 646 | 268 | 135 | 43 | 28 | 5 | 5 | 6 | 4 | 1 | 1 |

460 single-surface counterexamples (28.7%) — the literal hypothesis
fails. But all 460 have ≥ 1 hole:

| holes (single-surface duotone icons) | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| icons | 133 | 149 | 78 | 45 | 25 | 14 | 8 | 2 | 5 | 1 |

Zero single-surface 0-hole icons have duotone variants. The
**refined hypothesis** — duotone needs ≥ 2 regions (surfaces +
holes) — holds for all 1,602 (min regions = 2). It is necessary, not
sufficient: most of the 808 icons without variants also have ≥ 2
regions. The 808 split into 561 structurally wash-less (0 holes) and
247 hole-bearing icons whose variant simply wasn't authored (§6).

The binding constraint is the hole, not the surface count: a
multi-surface 0-hole icon (e.g. three disjoint bands) has regions
≥ 2 but no washable region, while a single-surface multi-hole icon
(aperture) washes fine.

## 4. Where the wash comes from

**The wash is a union of whole hole voids.** Per-hole coverage is
essentially binary: washed holes have mean coverage 0.9999 (min
0.901); unwashed holes in prefix/suffix cases have mean coverage
0.000 (max 0.057). The wash never covers part of a hole — it takes
whole voids or none. Wash classes over the full set:

| class | count | share | meaning |
|---|---|---|---|
| all-voids | 974 | 60.8% | V ⊆ strict voids, every hole washed |
| some-voids | 622 | 38.8% | V ⊆ strict voids, a proper subset washed |
| mixed | 5 | 0.3% | part of V outside hole interiors |
| new-region | 1 | 0.1% | V entirely outside hole interiors |

**The mixed and new-region cases are all version skew.** Among the
1,492 unskewed icons (line XOR ≤ 0.01), the maximum wash-new fraction
is 0.0004 and the classes are only all-voids (918) and some-voids
(574) — zero new-region, zero mixed. The six apparent exceptions
(route, calendar-clock, clipboard-clock, file-clock, folder-clock,
mail-clock — all with line XOR 0.46–1.07) have washes
designed against the 1.73 outline; route's wash is the two endpoint
dots, which are the two holes of the 1.73 outline, displaced in 1.77.
(A seventh skewed icon, nut, is classed some-voids: its wash sits
inside hole interiors but, displaced by the redraw, covers no hole
≥ 90%.)

**The wash is never a whole surface.** Best wash-vs-surface IoU over
the set is 0.745 (command); zero icons above 0.95. The wash is a
hole-granularity phenomenon, not a surface-granularity one.

**Wash construction.** 647/1,717 wash paths (37.7%) are exact filled
copies of a line path's d string (heart, circle, eye). 75 icons use
`fill-rule` evenodd compounds (settings: gear minus pupil; ad: rect
minus letters). Only 98/1,717 wash paths match the 1.77 outline d
(version skew). The line layer equals the outline for 93.1% of icons
(XOR ≤ 0.01).

**The wash as a second structure.** The washed voids are disjoint
regions, so the wash structure (Cindy's §8 sketch: a second color is
another structure we combine) has one surface per washed hole. A void
that contains islands is a holed surface in the wash structure: ad's
wash structure is 1 surface with 2 holes (the A and D island
cutouts). Eye's wash structure is 1 surface, 0 holes (the pupil
disc). Aperture's is 6 surfaces, 0 holes each. The wash structure's
topology mirrors the outline's hole structure, restricted to the
washed subset.

## 5. Which holes wash

For the 815 multi-hole icons, the washed set is almost always
size-ordered:

| washed set | count | share |
|---|---|---|
| all holes | 173 | 21.2% |
| k largest (k=1: 308, k=2: 23, k=3: 6, k=4: 5) | 342 | 42.0% |
| k smallest (k=1: 161, k=2: 52, k=3: 12, k=4: 8, k=5: 1, k=6: 2) | 236 | 29.0% |
| other subset | 62 | 7.6% |
| none washed | 2 | 0.2% (both skewed: route, nut) |

753/815 (92.4%) wash a size-ordered set. The two dominant modes are
**background wash** (the largest hole only, 308 icons: home, settings)
and **accent wash** (the smallest hole only, 161 icons: eye's pupil).
The other-subset cases are not explained by parent surface or nesting
depth (1/62 explained by depth; 40/62 are single-surface, so no
surface-based rule can select among their holes): the designer chose
which compartments wash — box, gift, gem, the grid-* family (wash the
checked cell), book-* (wash the content badge, not the shared page
hole).

Single-hole icons (787) are trivial: the wash is the hole (784/787
reproduced; the 3 exceptions are the skewed *-clock icons).

## 6. Derivability: what computes, what needs a decision

Rule hit rates (XOR < 0.05) over all 1,602 icons:

| rule | hits | share |
|---|---|---|
| largest_void | 1,117 | 69.7% |
| largest_void_per_surface | 1,101 | 68.7% |
| depth0_voids | 997 | 62.2% |
| voids_of_most_holed_surface | 976 | 60.9% |
| all_strict_voids | 973 | 60.7% |
| all_loose_voids | 973 | 60.7% |
| smallest_void | 958 | 59.8% |
| voids_of_largest_surface | 927 | 57.9% |
| island_voids | 8 | 0.5% |
| k2_largest / k2_smallest | 178 / 184 | 11.1% / 11.5% |
| k3_largest / k3_smallest | 43 / 46 | 2.7% / 2.9% |
| k4_largest / k4_smallest | 16 / 17 | 1.0% / 1.1% |

(Hit counts overlap heavily — a single-hole icon is hit by every
single-hole rule. The independent measure is the best-rule coverage
below. `largest_void` is the best single rule.)

**Best-rule coverage:**

| rule set | all 1,602 | multi-hole 815 |
|---|---|---|
| no-parameter rules | 1,440 (89.9%) | 656 (80.5%) |
| + k-rules (direction + k) | 1,529 (95.4%) | 745 (91.4%) |
| residual | 73 (4.6%) | 70 (8.6%) |

The k-rules add 89 icons — the k ≥ 2 prefix/suffix cases (§5). The
residual is 73 icons: 13 skewed, 60 truly designed (per-hole semantic
selection). On the unskewed subset the designed fraction is 60/1,492
(4.0%). The unreproduced rate is 19.1% among skewed icons vs 9.5%
among clean ones — skew roughly doubles the residual, so the clean
numbers are the honest ones.

**So the derivability split is:**

- **89.9% — no decision needed.** A fixed structural rule (usually
  "wash the largest hole" or "wash all holes") reproduces the wash
  exactly.
- **+5.5% — a 2-parameter decision.** Direction (largest / smallest)
  and k (how many). The shape is computed; only (direction, k) is
  chosen per icon.
- **4.6% — a per-hole decision.** The designer picked a subset no
  size/depth/surface rule reproduces (grid cells, box compartments,
  gem facets). These need explicit per-hole wash attributes in the
  format (§7).

**The 247 unauthored hole-bearing icons.** 1,849 outline icons have
≥ 1 hole; 1,602 have duotone variants; the other 247 were never
authored. The hole rules are computable for all of them (they skew
even more single-hole than the authored set: 59.9% vs 49.1%), so a
computed wash is available for every one, with ~90% expected
agreement with what a designer would choose, by analogy with the
measured set. This corrects the GENERATION.md §2 derivability check,
which asked whether the wash could be derived by *filling the outline
paths* (requires all-closed paths; only 12 of the 808 unauthored
icons qualify): the wash fills *holes of the unioned ink*, which exist
regardless of whether individual paths are open. The topological
derivability is 247, not 12.

## 7. The color-split model

**Regions are the colorable units.** An icon has R = surfaces + holes
colorable regions. Across all 2,410 outline icons R ranges 1–15
(mean 3.94):

| R | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| icons | 114 | 337 | 671 | 572 | 334 | 203 | 69 | 42 | 27 | 19 | 7 | 6 | 3 | 6 |

(The 15-region icons are kanban-square-dashed and friends: 15
surfaces, 0 holes. qr-code is 12 surfaces + 3 holes.)

**Two distinct split mechanisms, with different preconditions:**

1. **Wash (hole-coloring).** Needs ≥ 1 hole. The second color fills
   hole voids. 561 icons (23.3%) have no hole and can never wash.
2. **Surface-coloring.** Needs ≥ 2 surfaces. Each surface takes its
   own color. The 447 multi-surface 0-hole icons can split this way
   but never wash.

Cindy's hypothesis, correctly stated, is about the *union* of the two:
a color split needs ≥ 2 colorable regions, where a region is a
surface or a hole. 114 icons (4.7%) have R = 1 and are unsplittable
by any mechanism. Everything else can split by at least one mechanism.

**N-color splits.** Duotone is the 2-color case: line color + one
wash color over a subset of holes. N colors generalize along two
axes:

- **N hole colors:** partition the washed holes among N−1 wash
  colors (the line is color 1). The wash structure (§4) becomes N−1
  structures, one per wash color, each a union of whole voids.
- **N surface colors:** color surfaces independently (per-surface
  color attributes, already in the §8 format sketch). Combined with
  hole colors, an icon with R regions can use up to R colors (one per
  region), though in practice a palette of 2–4 is what a designer
  would use.

**Which N-color splits are derivable?** Pure functions of structure,
no per-icon decision: color by nesting depth (parity or gradient —
the island's hole gets the accent, as eye's pupil does), color by
size rank (largest hole = color 2, next = color 3…), color by
surface-vs-hole (all surfaces one color, all holes another), color by
surface index. Designed: semantic assignment (the pupil is blue, the
checked cell is green) — needs per-region color attributes, exactly
the 4% designed residual of §6 generalized to N colors.

**Format implication.** The wash needs **one bit per hole** (washed
or not) — or one color index per hole for N colors. Since the wash is
always whole voids, no per-hole geometry is needed: the hole's void
*is* the wash region. The common cases compress to 2 parameters
(direction, k); the designed cases need the explicit per-hole bits.
Per-surface color attributes (already in the format) plus per-hole
wash attributes complete the color-split model. No interpolation is
involved (EXPECTATIONS.md #14): a variant is a region-coloring of the
canonical structure, derived by operation.

## 8. Examples

Rendered in `topology/renders/duotone-examples.png`
(`topology/duotone-examples.html`, script
`topology/render_duotone_examples.py`): outline beside duotone
(wash in blue) beside the wash analysis (ink gray, washed holes
green, unwashed holes orange).

- **eye** — multi-surface split. 2 surfaces, 2 holes; the wash picks
  the pupil (the island surface's hole), the smallest void
  (island_voids / smallest_void, XOR 0.0). The big eye hole stays
  open. Accent wash.
- **heart** — hole-wash. 1 surface, 1 hole; the wash is the hole
  (all_strict_voids, XOR 0.0). The simplest duotone and a
  single-surface counterexample in one.
- **aperture** — single-surface counterexample. 1 surface, 7 holes;
  the wash covers the 6 blade voids and leaves the center open
  (k6_smallest, XOR 0.0). Duotone on a single surface, with the
  per-hole selection (all but the center) computed by a k-rule.
- **ad** — strict void. 3 surfaces, 3 holes; the wash is the largest
  void with the A and D islands cut out (largest_void, XOR 0.0).
  The letter counters stay unwashed. Shows why the strict void —
  hole interior minus island outer interiors — is the right
  comparator, not the loose void or the filled outline path.

## 9. Caveats

- **Version skew.** Duotone files are Lucide 1.73.0, outlines 1.77.0.
  110 icons (6.9%) were redrawn between versions; their wash mapping
  is approximate, and all apparent new-region/mixed washes are skew
  artifacts. Skew-free numbers are reported alongside full-set
  numbers wherever the distinction matters.
- **The variants are independent redraws.** A mismatch between a
  rule and the provided wash may be a redraw difference, not a rule
  failure. The residual (73) was not adjudicated icon-by-icon; the
  60 unskewed residual icons are the designed cases by elimination
  (no size/depth/surface rule reproduces them), and spot checks
  (grid-*, box, gem) confirm semantic per-hole selection.
- **Tolerances.** XOR < 0.05 for "reproduces", coverage ≥ 0.90 for
  "washed". Coverage is binary (0.9999 vs 0.000), so the coverage
  threshold is immaterial; the XOR threshold admits boundary noise
  from version skew and union simplification (sub-0.1u² contours
  dropped by `union_paths`).
- **Flatten-fix re-run (2026-11-24).** The `flatten_contour`
  closing-cubic fix in `src/topology.py` does not touch this
  note's numbers: `analyze_duotone.py` uses `decompose` only
  (no `flatten_contour`), and its inputs — `dist/topology.json`
  (re-run: 0/2,410 records changed) and the Lucide SVGs — are
  unchanged. `duotone-mapping.json` was not re-run; all numbers
  here stand as measured.
- **Reproducibility.** `topology/analyze_duotone.py --workers 4`
  regenerates `topology/duotone-mapping.json` in ~2 minutes (1,602
  icons, 0 failures). `topology/render_duotone_examples.py`
  regenerates the examples (headless Chromium screenshot).
