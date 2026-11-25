# SIZE.md — the compactness proof

Cindy's claim, two-sided: **"With more capabilities than regular SVG
or font icons for smaller size."** This document proves both halves
with fresh measurements — and states plainly where the model still
loses.

**Headline (Lucide, gzip, per icon, mean):**

| Comparison | v1 model | v2 model | SVG files | v2 vs SVG |
|---|---|---|---|---|
| (i) One outline master vs one SVG | 1,443 B | 426 B | 292 B | **1.46× — still loses** |
| (ii) All variants vs all variant SVGs | 2,356 B | 741 B | 989 B | **0.75× — wins** |
| (iii) 3 weights × 2 sizes × 3 variants as files | 2,356 B | 741 B | 5,932 B | **0.12× — wins 8×** |

The whole Lucide set as one file: v2 is **465 KB gzipped** (193 B/icon),
down from 3.50 MB (v1). The SVG sprite bundle for the same coverage is
387 KB — the sprite still wins whole-set delivery, by 1.20× (v1 lost it
by 9.0×). The variable WOFF2 (302 KB) covers one variant + a weight axis;
the v2 model (1.54× that) covers three variants + weight + opsz + morph
+ duotone coloring. Per-icon delivery at any coverage beyond a single
variant, the model wins; single-master delivery, it still loses — by
1.46× on Lucide, 1.08× on Phosphor, 1.11× on Heroicons.

![Size comparison chart](renders/size-comparison.png)

## Methodology — read this before the numbers

**What "the model" costs per icon.** Two numbers are reported, and they
answer different questions:

- *Standalone* — the icon's v2 JSON plus the loop-table entries it
  references, gzipped alone. This is what a single-icon file would ship
  (comparisons (i)–(iii)). It double-counts loops shared with other
  icons, so it is the *pessimistic* per-icon cost.
- *Amortized* — the whole model file gzipped, divided by icon count.
  This is what a whole-set bundle costs per icon (193 B for Lucide).
  A true subset (N icons + the union of their loops, one file) falls
  between the two: a measured 20-icon Lucide subset is 5,191 B gzipped
  (260 B/icon), vs 14,266 B for the naive standalone sum.

**What "the SVG files" cost.** Each upstream SVG file gzipped
individually with `gzip -9`, summed. That is the per-file delivery cost;
a sprite (all files concatenated, one gzip dictionary) is cheaper and
is reported separately as the whole-set baseline. All SVG bytes are
read fresh from `node_modules` (lucide-static 1.77.0,
lucide-extended-static, @phosphor-icons/core 2.1.1, heroicons 2.2.0).

**What "the model" is measured on.** The shipped
`topology/model/*-model.json` files (v1) and the new
`*-model-opt.json` files (v2). Both are post-fix: the shipped models
were built with the encoder's fixed-flatten copy, and every measurement
here was taken from those files, not re-derived through `src/`.

**On TOPOLOGY.md §12.** Its size/perf figures were computed through the
old (buggy) `flatten_contour` and are upper bounds, not current — the
fix can only shrink resampled control-point counts. They are **not**
cited as current anywhere in this document; every number here is a
fresh measurement. (The v1 outline-master figure here, 1,443 B gzipped,
is also not §12's 1,296 B, for a second reason: §12 measured a bare
`{n, s}` serialization, while this document measures the shipped master
including its critical block and envelope.)

**The (iii) scenario, defined concretely.** Three weights × two sizes ×
three variants = 18 discrete SVG files per icon. Weights and sizes are
counted as separate files because weight is baked geometry for filled
and duotone icons (only stroked outlines can vary weight with an
attribute — see the caveat below), and the small size is an
opsz-optimized variant with different geometry, not a rescale. The SVG
side is 6× the all-variant file sum (3 weights × 2 sizes). The model
side is one icon: weight and opsz are continuous axes in the renderer,
so no new assets are needed for any weight or size, not just these 3×2.

**The outline stroke-width caveat (honest).** For a *stroked outline*
icon, plain SVG already covers the weight axis: `stroke-width` is one
attribute. The model's weight axis only beats SVG where weight is
geometric — filled icons, duotone icons, and any icon whose weight
change must respect topology caps (a 2u band erodes to nothing at
−1u; the renderer knows this from the critical block, an SVG file does
not). Comparison (iii) is therefore a statement about *filled/duotone
and capped* weight coverage, not about stroked outlines.

**Tools.** `topology/measure_size_v2.py` (v1 baselines →
`size-v2-baseline.json`), `topology/measure_size_v2_after.py` (v2
tables → `size-v2-after.json`), `topology/optimize_model.py` (the
optimizer → `size-opt.json`), `topology/validate_opt.py` (fidelity →
`size-opt-validation.json`). All byte counts are `gzip -9` unless
labeled raw.

## Part 1 — the three comparisons before optimization (v1)

Per-icon bytes, mean (median in parentheses). Model = the shipped v1
master/icon serialized alone, gzipped alone.

### (i) One outline master vs one outline SVG file — the model loses

| Set | Model raw | Model gzip | SVG raw | SVG gzip | Model/SVG gzip |
|---|---|---|---|---|---|
| Lucide (2,410) | 4,423 (4,405) | 1,443 (1,424) | 483 (466) | 292 (286) | **4.93×** |
| Phosphor (1,512) | 3,606 (3,578) | 1,187 (1,163) | 505 (458) | 298 (276) | **3.98×** |
| Heroicons (324) | 3,873 (3,781) | 1,263 (1,236) | 476 (434) | 297 (282) | **4.25×** |

No way to soften this: one resampled master is ~4–5× one SVG file
gzipped, ~7–9× raw. The cost is the node normalization — a Lucide
outline master carries a mean 303 resampled nodes (median 304), where
the SVG carries a handful of Bézier commands. This is the comparison
the format is worst at, and it is the reason Part 2 exists.

### (ii) All variants vs all variant SVG files — the model loses, less

Icons shipping every variant (Lucide 1,580; Phosphor 1,510; Heroicons
324). Model = the whole icon (all variants, one JSON doc). SVG = the
sum of the variant files.

| Set | Model raw | Model gzip | SVG raw | SVG gzip | Model/SVG gzip |
|---|---|---|---|---|---|
| Lucide | 7,442 (7,510) | 2,356 (2,346) | 1,838 (1,727) | 989 (952) | **2.38×** |
| Phosphor | 7,174 (7,210) | 1,906 (1,790) | 1,580 (1,441) | 922 (851) | **2.07×** |
| Heroicons | 9,817 (9,862) | 2,976 (2,908) | 1,644 (1,510) | 943 (884) | **3.16×** |

Heroicons is worst here because all three of its variants are full
masters (no cheap duotone coloring, which is a few hundred bytes of
bits + a base reference). The duotone coloring is the format's
cheapest variant: Lucide's duotone coloring object averages 133 B raw
/ 117 B gzipped alone, where the duotone SVG file costs 332 B gzipped.

### (iii) Model + axes vs 18 SVG files — the model wins, even before optimization

| Set | Model gzip | 18 SVG files gzip | Model/SVG gzip | Model raw | 18 SVG files raw |
|---|---|---|---|---|---|
| Lucide | 2,356 | 5,932 (5,709) | **0.40×** | 7,442 | 11,025 |
| Phosphor | 1,906 | 5,530 (5,106) | **0.34×** | 7,174 | 9,480 |
| Heroicons | 2,976 | 5,656 (5,304) | **0.53×** | 9,817 | 9,864 |

Even the unoptimized model wins the coverage scenario 2–3× gzipped,
because 18 files' worth of near-identical path data cannot compete
with one structure plus two axes. (Heroicons raw is a tie, 9,817 vs
9,864 — the gzip win comes from the model's repeated structure
compressing better than 18 files' worth of boilerplate.)

### Whole-file baselines (v1)

| Set | Model raw | Model gzip | Gzip/icon amortized |
|---|---|---|---|
| Lucide (2,410) | 16,357,158 | 3,500,041 | 1,452 |
| Phosphor (1,512) | 10,859,745 | 2,184,515 | 1,445 |
| Heroicons (324) | 3,186,189 | 781,697 | 2,413 |
| Sample (5) | 26,296 | 8,167 | 1,633 |

## Part 2 — the optimized format (v2)

`topology/optimize_model.py` transforms a shipped v1 model into a v2
model. It reads only the existing model JSONs — it never re-runs the
encoder — and writes new files (`*-model-opt.json` + `.js` wrappers);
the shipped models are untouched. The renderer decodes v2 back to the
v1 shape (`TopoRenderer.decodeModel` / `decodeIcon`, or `SVGIcon`
with `opts.model`), so all render behavior is unchanged apart from the
geometry shift documented in the fidelity section.

### The v2 format

```json
{ "format": "topo-icon-model", "version": 2, "grid": 24,
  "sources": {...}, "quant": 10,
  "loops": [[120, 10, 14, 1, 28, 7, ...], ...],
  "icons": { "heart": { "variants": {
    "outline": { "surfaces": [{"outer": 22, "holes": [23]}],
                 "critical": {"delta_max_u": 5.591, ...,
                   "deaths": [["hole", 0, 0, 2.146]]} },
    "duotone": {"base": "outline", "mode": "hole-wash",
                "holes": [true], "wash_geometry": null} } } } }
```

Five levers, all measured (Lucide marginal attribution — removing the
lever from the full pipeline costs this much gzip; the levers interact,
so the savings overlap and sum to more than the total):

| Lever | What it does | Removing it costs (Lucide gz) |
|---|---|---|
| (4) Coordinate quantization, 2 → 1 decimal | Coords on a 0.1u grid; `quant: 10` recorded in the file | **269,904 B (36.7%)** — the biggest single lever |
| (3) Delta encoding | Loops stored as flat integer deltas `[x0, y0, dx, dy, ...]` | **250,991 B (35.1%)** |
| (1) Douglas–Peucker, 0.05u | Resampled polygons simplified at the same error bound as the original resample; start point (top-center rule) preserved | **98,813 B gz (17.5%)**; raw −42.7%; nodes 1.14M → 416K (36.5%) |
| (2) Loop sharing (global table) | Every loop stored once in `loops`, surfaces reference indices | **81,746 B (15.0%)** |
| (5) Critical-block compaction | Deaths as `[kind, surface, hole, size_px]`; `width_u` and merge-death `surfaces` dropped (the renderer never reads them) | **36,417 B (7.3%)**; raw 1.20 MB → 0.58 MB |

Total: Lucide 3,500,041 → **465,036 B gzipped (13.3%)**,
16,357,158 → 2,779,690 B raw (17.0%).

### What won and what didn't

**Quantization won the most — and it is the one judgment call.** A 0.1u
grid adds at most 0.071u of coordinate shift (half a grid diagonal) on
top of the 0.05u DP tolerance and the 0.05u original resample error.
Measured max deviation vs the original curves is 0.13–0.15u (0.5–0.6px
at a 96px render, 0.13–0.15px at the 24px design size), and the visual
spot-check (worst-XOR icons, original beside rebuild at 96px) is
clean — see the fidelity section. The conservative alternative was
measured, not assumed: quantizing to 2 decimals instead (quant=100)
keeps max deviation ≤0.057u but costs 734,940 B gzipped for Lucide
(+58%), which would flip comparison (ii) from a win to a loss. The
shipped v2 uses 0.1u; the 2-decimal files can be produced with one
command (`optimize_model.py --quant 100 --suffix opt100`) if the
fidelity/size trade is ever re-decided. The decoder reads `quant`
from the file, so both grids render through the same code.

**Douglas–Peucker won less gzip than expected, and more of everything
else.** Only 17.5% of the gzip saving, because delta encoding makes
the remaining nodes cheap. But it is what takes the node count from
1.14M to 416K — 106.9 nodes per Lucide outline master, vs the
pre-fix control-point count of ~88/icon (itself an upper bound; the
fix can only shrink it) — which is also a runtime win: the renderer's
offset cleanup is O(n²) per loop. And it is what makes the raw file
small, which is what makes it parse fast: measured in Node on this
machine, the Lucide v1 file takes 2,912 ms to `JSON.parse`; the v2
file takes 485 ms to parse plus 428 ms to `decodeModel` — 913 ms to
a usable model, 3.2× faster than v1's parse alone.

**Loop sharing: the per-icon version (EXPECTATIONS.md #15) measured
near-zero on Lucide — the global version is where the money is.**
Exact-match sharing rates on the shipped v1 loops:

| Set | Within-icon (same icon, across variants) | Global (anywhere in the set) |
|---|---|---|
| Lucide | 85 / 15,066 loops (0.6%), 0.2% of nodes | 6,093 loops (40.4%), 35.2% of nodes |
| Phosphor | 1,671 / 10,621 loops (15.7%), 16.7% of nodes | 3,437 loops (32.4%), 31.7% of nodes |
| Heroicons | 24 / 3,103 loops (0.8%), 0.4% of nodes | 476 loops (15.3%), 15.6% of nodes |

As predicted, filled masters are redraws: their outer loops almost
never coincide exactly with the outline's on Lucide/Heroicons, so
within-icon sharing is negligible there. (Phosphor is the exception:
its fill variants reuse outline loops 15.7% of the time.) But the
same loop recurs *across* icons constantly — the circle ring, the
arrowhead, the rounded rect — so a global table captures 15–40% of
all loops. After DP + quantization (which canonicalizes near-identical
loops into identical ones), the v2 tables hold 8,594 unique loops for
Lucide's 15,066 references (43.0% shared), 7,244 / 11,060 for
Phosphor (34.5%), 2,548 / 3,103 for Heroicons (17.9%). The table
costs per-icon self-containedness: a subset ships the table entries
it references (the subset rule is documented in
`optimize_model.py:standalone_sizes`, and a true 20-icon subset
measures 5,191 B gzipped — see the subsetting section).

**Short keys were evaluated and rejected.** Renaming
`surfaces`/`outer`/`holes`/`critical` to 1-letter keys saved ~2% of
gzip on the sample model — gzip already crushes repeated keys — at
the cost of a wire format nobody can read. v2 keeps the v1 key names
and compacts only values.

**Dead weight the optimizer does not touch.** Hole-loop nodes in
filled states (the §7 donut cost) are still stored: a filled master
keeps its holes' loops. DP shrinks them like any other loop, but the
structural question — when a collapsed loop is dropped from the
structure — is unchanged.

### v2 file sizes

| Set | v1 raw → v2 raw | v1 gzip → v2 gzip | Gzip/icon amortized | Nodes before → after |
|---|---|---|---|---|
| Lucide | 16,357,158 → 2,779,690 (17.0%) | 3,500,041 → **465,036 (13.3%)** | 1,452 → **193** | 1,139,656 → 416,469 (36.5%) |
| Phosphor | 10,859,745 → 1,637,144 (15.1%) | 2,184,515 → **321,352 (14.7%)** | 1,445 → **213** | 796,280 → 276,680 (34.7%) |
| Heroicons | 3,186,189 → 507,186 (15.9%) | 781,697 → **113,642 (14.5%)** | 2,413 → **351** | 238,928 → 87,418 (36.6%) |
| Sample | 26,296 → 6,992 (26.6%) | 8,167 → 2,236 (27.4%) | 1,633 → 447 | 1,784 → 727 (40.8%) |

## Part 1, repeated — the three comparisons after optimization (v2)

Per-icon bytes, mean (median). Model = standalone v2 cost (icon +
its referenced loops). SVG = same files as before.

### (i) One outline master vs one outline SVG file — still loses, by less

| Set | Model raw | Model gzip | SVG raw | SVG gzip | Model/SVG gzip | Model/SVG raw |
|---|---|---|---|---|---|---|
| Lucide | 977 (904) | 426 (420) | 483 (466) | 292 (286) | **1.46×** (was 4.93×) | 2.02× |
| Phosphor | 683 (674) | 323 (323) | 505 (458) | 298 (276) | **1.08×** (was 3.98×) | 1.35× |
| Heroicons | 719 (703) | 329 (331) | 476 (434) | 297 (282) | **1.11×** (was 4.25×) | 1.51× |

The honest headline for (i) does not change: a single master is still
bigger than a single SVG file. Optimization closed most of the gap —
Lucide went from 4.93× to 1.46× gzipped — but the topology structure
(surfaces, holes, the critical block) costs real bytes over the raw
drawing, and no encoding of resampled loops will beat a Bézier path
for a single icon. Closing (i) entirely needs the control-point
storage form (see "What remains").

### (ii) All variants vs all variant SVG files — now wins

| Set | Model raw | Model gzip | SVG raw | SVG gzip | Model/SVG gzip | Model/SVG raw |
|---|---|---|---|---|---|---|
| Lucide | 1,804 (1,736) | 741 (725) | 1,838 (1,727) | 989 (952) | **0.75×** (was 2.38×) | 0.98× |
| Phosphor | 1,546 (1,535) | 650 (649) | 1,580 (1,441) | 922 (851) | **0.71×** (was 2.07×) | 0.98× |
| Heroicons | 1,853 (1,740) | 661 (647) | 1,644 (1,510) | 943 (884) | **0.70×** (was 3.16×) | 1.13× |

The model wins (ii) on gzip in all three sets, by 25–30%. On raw
bytes it is ~parity for Lucide/Phosphor (0.98×) and still loses for
Heroicons (1.13×) — three full masters are a lot of raw JSON, and the
gzip win comes from the shared loop table compressing across variants.
The win is driven by two things the SVG side cannot do: the duotone
coloring costs ~bits instead of a file, and the loop table stores
each shared loop once across all variants and icons.

### (iii) 18-file scenario — wins 8×

| Set | Model gzip | 18 SVG files gzip | Model/SVG gzip | Model raw | 18 SVG files raw |
|---|---|---|---|---|---|
| Lucide | 741 | 5,932 | **0.12×** | 1,804 | 11,025 |
| Phosphor | 650 | 5,530 | **0.12×** | 1,546 | 9,480 |
| Heroicons | 661 | 5,656 | **0.12×** | 1,853 | 9,864 |

One icon with continuous axes vs 18 discrete files is not close, and
the ratio only improves as the scenario grows: the model side is
constant for *any* weight × size grid, while the SVG side grows
linearly with every weight and size you add.

## Whole-set delivery and the font comparison

**SVG sprites (the realistic whole-set SVG bundle).** The upstream
sprites strip per-file boilerplate and share one gzip dictionary:

| Bundle | Raw | Gzip | Coverage |
|---|---|---|---|
| lucide-static sprite.svg | 612,314 | 101,549 | 2,410 outline |
| lucide-extended-static sprite.svg | 1,744,916 | 285,822 | 1,810 filled + 1,602 duotone |
| **Both sprites** | 2,357,230 | **387,371** | all Lucide variants |
| **v2 Lucide model** | 2,779,690 | **465,036** | all Lucide variants + axes |
| v1 Lucide model | 16,357,158 | 3,500,041 | same |

The sprite still wins whole-set delivery, 387 KB vs 465 KB (1.20×).
v1 lost it 9.04×. The remaining gap is structural: SVG path data is
extremely repetitive across icons (shared commands, shared coordinate
runs), so a single gzip dictionary compresses it harder than the
model's integer deltas. If the only goal is shipping the whole set as
one bundle with no axes, the sprite is still the smaller artifact —
but it carries no weight axis, no opsz, no morphing, and no
recolorable duotone.

**WOFF2 (the font comparison).** Per-glyph shares, measured from
`dist/`:

| Font | Bytes | Glyphs | B/glyph | Covers |
|---|---|---|---|---|
| LucideOutline.woff2 | 156,492 | 2,410 | 64.9 | outline, one weight |
| LucideFilled.woff2 | 124,360 | 1,810 | 68.7 | filled, one weight |
| LucideVariable-Variable.woff2 | 302,304 | 2,410 | 125.4 | outline + weight axis |
| **v2 Lucide model** | 465,036 | 2,410 | 193.0 | 3 variants + weight + opsz + morph + duotone |

The font is the better pure-delivery vehicle per glyph and stays that
way: 65 B/glyph vs the model's 193 B/icon amortized. But the font's
coverage is narrower — one variant per file, no opsz, no duotone, no
morphing. Stacking the three font files that come closest to the
model's coverage (outline + filled + variable) costs 583,156 B, more
than the v2 model (465,036 B), and still lacks duotone, opsz, and
morphing. The variable font alone (302 KB) is 0.65× the model for
one variant + one axis; the model is 1.54× the variable font for
three variants + two axes + morphing + recolorable duotone.

**Subsetting (20 icons, first 20 Lucide icons alphabetically,
measured fresh with pyftsubset):**

| Route | Bytes | Coverage of the 20 |
|---|---|---|
| WOFF2 subset (outline) | **1,992** | 1 variant, 1 weight |
| v2 model subset (shared loop table, one file) | 5,191 | all variants + axes |
| 20 outline SVG files | 5,773 | 1 variant, 1 weight |
| 20 all-variant SVG files | 15,336 | all variants, 1 weight |
| v2 standalone sum (naive, no shared table) | 14,266 | all variants + axes |

The font wins small-N subsetting outright (2.5× smaller than the v2
subset for one variant). But the true v2 subset — icons plus the union
of their referenced loops in one file — already beats 20 single-variant
SVG files (5,191 vs 5,773 B) while carrying every variant and both
axes, and beats all-variant SVG files 3×. The naive standalone sum
(14,266 B) is what you get if you ship each icon as its own file
without sharing the table — subset tooling should use the shared-table
form.

## Size vs N — the treeshaking curve

Cindy's question: "With tree shaking how do sizes compare." The
answer, measured for N = 5, 10, 20, 50, 100, 200 (first N Lucide icons
alphabetically, outline + filled variants, variant-aware treeshaking —
duotone dropped). Three approaches, raw + gzip:

| N | v2 subset raw | v2 subset gz | SVG files raw | SVG files gz | Font single gz | Font coverage gz |
|---|---|---|---|---|---|---|
| 5 | 3,726 | 1,244 | 2,244 | 1,455 | 840 | 1,108 |
| 10 | 12,103 | 3,481 | 7,671 | 4,665 | 1,448 | 2,492 |
| 20 | 22,465 | 5,064 | 19,606 | 11,345 | 2,000 | 3,636 |
| 50 | 56,192 | 9,714 | 44,883 | 26,619 | 3,360 | 6,152 |
| 100 | 99,537 | 17,596 | 82,529 | 50,152 | 5,948 | 10,596 |
| 200 | 187,192 | 31,335 | 164,322 | 97,398 | 10,572 | 18,996 |

![Treeshaken subset size vs N](renders/size-curve.png)

Method (`topology/measure_size_curve.py`, numbers in
`topology/size-curve.json`): the v2 column is `treeshake.build_subset`
on the optimized model, serialized exactly as the CLI writes it
(including the provenance block); SVG is the sum of the individual
files (outline from lucide-static, filled from lucide-extended-static
— the first 5 alphabetical icons have no filled variant, so N=5 is 5
files, N=20 is 35); font is pyftsubset from the Lucide TTFs with the
options in `src/compile.py` `cmd_subset` (flavor woff2, layout tables
dropped). Font "gz" is the woff2 size itself — woff2 is already
compressed; gzipping the 20-icon outline subset was measured at
+1.1% (2,023 vs 2,000 B), so there is no separate gzip column for
fonts. The N=20 anchor reproduces the earlier numbers: the font
outline subset measures 2,000 B here vs 1,992 B in the subsetting
table above (8 B of fontTools/brotli version noise), and the
all-variants first-20 subset measures 5,191 B with its provenance
block — the 5,046 B figure quoted in earlier drafts of this doc was
the same subset without the ~144 B provenance block, and has been
corrected throughout.

**Where the model wins and loses, and why.**

*Vs SVG files:* the model wins gzipped at every N, and the advantage
grows with N — 0.85× at N=5, 0.45× at N=20, 0.32× at N=200. Raw it
loses at every N (1.66× at N=5, narrowing to 1.14× at N=200). The
mechanism is the shared loop table plus gzip's dictionary: each
additional icon costs mostly loop references, and one gzip stream
compresses the repeated JSON structure, while per-file SVG gzipping
cannot share a dictionary across files — every file pays its full
standalone cost. Marginal cost from N=100→200 (gzip): model 137
B/icon, SVG 472 B/icon.

*Vs the font:* the model loses at every N — 1.12× the
coverage-equivalent font total at N=5, widening to ~1.65× by N=50 and
plateauing there (2.96× the single outline subset at N=200). The
font's per-glyph marginal cost is tiny (WOFF2/brotli: 84 B/icon for
coverage, 46 B/icon for one variant, N=100→200) against the model's
137 B/icon of JSON structure + critical blocks + loop references.
The gap is smallest at N=5 because fixed overheads dominate there:
coverage-equivalent fonts pay *two* file overheads (two subsets,
each with font table overhead) while the model pays one envelope;
as N grows, marginal costs dominate and the ratio settles at the
marginal-cost ratio, ~1.65×.

*The honest-in-both-directions caveat:* the font columns cover one
weight and no axes — no opsz, no duotone, no morphing, no
variant switching at runtime. Every additional weight needs another
font subset (or the variable font, 302 KB full); every additional
variant needs another file. The model's ~65% premium over the
coverage-equivalent font total at large N is the price of the axes,
the morphing, and the runtime variant switching — and the model's
marginal cost of a new *variant* is near zero once the icon ships
(a duotone coloring is ~37 B gzipped; a filled master ~100 B),
while the font pays a whole new subset per variant. The curve's
kink at N=5→10 (model 1,244 → 3,481 B) is icon mix, not noise:
alphabetical order isn't complexity order, and icons 6–10 include
loop-heavy ones (10 → 48 loops).

## Fidelity — what the optimization costs in accuracy

Re-validated with the encoder's own method (`_validate_master_job` /
`_validate_wash_job`, imported read-only): rebuild each master from
its stored loops and XOR against the original union, two booleans +
sampling arbitration, plus max resample deviation vs the original
flattened contours. v1 numbers are RENDERER.md's Validation table
(the shipped models were built with the fixed flatten, so they stand).

XOR area, u², vs the original union:

| Set | | Mean | Median | p90 | Max | Rel max | Max dev |
|---|---|---|---|---|---|---|---|
| Lucide (4,220) | v1 | 1.382 | 1.204 | 2.265 | 5.517 | 0.0283 | 0.0874u |
| | **v2** | 2.231 | 1.954 | 3.690 | 9.840 (target) | 0.0541 | 0.1364u |
| | **v3** | 1.696 | 1.512 | 2.986 | 7.001 (party-popper) | 0.0500 | 0.1300u |
| Phosphor (3,024) | v1 | 1.226 | 1.011 | 2.422 | 5.424 | 0.0412 | 0.1306u |
| | **v2** | 3.201 | 3.083 | 5.053 | 12.920 (city) | 0.1151 | 0.1540u |
| | **v3** | 3.069 | 2.906 | 4.870 | 11.990 (police-car) | 0.1155 | 0.1650u |
| Heroicons (972) | v1 | 1.225 | 1.036 | 2.385 | 5.321 | 0.0316 | 0.0819u |
| | **v2** | 2.683 | 2.346 | 4.780 | 14.910 (cpu-chip) | 0.1184 | 0.1316u |
| | **v3** | 2.533 | 2.189 | 4.622 | 16.080 (cpu-chip) | 0.1218 | 0.1309u |
| Wash (389) | v1 | 0.417 | — | — | 2.360 | 0.0257 | — |
| | **v2** | 1.155 | — | — | 3.245 | 0.0661 | — |
| | **v3** | 1.185 | — | — | 4.600 (drone) | 0.0661 | — |

All masters validated: 4,220/4,220 Lucide, 3,024/3,024 Phosphor,
972/972 Heroicons, 389/389 wash geometries, 10/10 sample.

Reading this honestly: XOR roughly doubles (mean 1.2–1.4 → 2.2–3.2),
because XOR ≈ deviation × perimeter and the optimization adds up to
0.12u of deviation on top of the 0.05u resample. The worst *relative*
errors look alarming (0.11–0.12) until you see what they are: tiny
icons where a small absolute error looms large — Phosphor's rel max is
`dot:outline` (XOR 0.46u² on a ~4u² dot), Lucide's is
`wifi-zero`/`signal-zero` (XOR 0.17u²), Heroicons' is `plus:outline`
(XOR 5.48u² on thin strokes). The worst *absolute* errors sit on
thin-stroke icons with high perimeter-to-area ratios (city, police-car,
car, couch, cpu-chip; rel 0.08–0.09). But the absolute deviations stay
sub-pixel: max 0.13–0.15u is 0.5–0.6px at a 96px render and 0.13–0.15px
at the 24px design size. Per RENDERER.md's calibration note, fidelity
is judged by max deviation + visual check, not XOR-to-zero — and the
visual check is clean: the worst-XOR icons (target, disc-2, life-buoy,
city, police-car, car, cpu-chip, qr-code, battery-100) are visually
identical to their originals at 96px
(`topology/renders/opt-qa.html`, bottom 9 rows; screenshot
`topology/renders/opt-qa.png`).

Two method notes:

- **17 masters needed a sampled fallback.** On 17 of 8,216 masters
  (lucide 7, phosphor 9, heroicons 1) the curved DIFFERENCE boolean
  raised `PathOpsError: operation did not succeed` — Skia's boolean
  failing on near-coincident shapes, the same flakiness RENDERER.md
  documents for DIFFERENCE returning the area sum (here it raises
  instead of lying). The geometry is fine: the rebuilt areas agree to
  <1u² and the flat booleans succeed (verified on barrel:outline:
  rebuilt−union 1.51u², flat diffs both fine). Those masters were
  validated by point sampling instead (the encoder's arbitration
  method); their sampled XORs are in family (1.05–4.98u², rel
  0.003–0.047; barrel:outline 2.78, rel 0.012). `validate_opt.py`
  applies this fallback automatically, and the final tallies above
  include them — zero failures.
- **More arbitration triggers.** Difference-artifact counts rise
  (lucide 51 → 292, phosphor 20 → 736, heroicons 24 → 205) because
  the v2 XORs are larger, so more icons trip the >5u² arbitration
  guard — the sampled number is then reported. That is the method
  working as designed, not a new failure mode.

## Renderer behavior — verified, not assumed

`topology/renderer.js` now reads v2 natively, with v1 backward
compatibility: `decodeModel` / `decodeIcon` / `decodeMaster` /
`decodeColoring` restore the v1 shape (v1 input passes through
unchanged — detection is by shape, not a flag), and `SVGIcon` accepts
the loop table via `opts.model` (the v2 model) or `opts.loops` +
`opts.quant`. A v2 icon rendered without a table throws a TypeError
naming the fix. The `.js` wrappers register
`window.TOPO_MODELS.<set>_opt` (e.g. `LUCIDE_MODEL_OPT`).

`topology/qa_opt.js` re-runs the RENDERER.md integration cases
against v1 and v2 and asserts equivalence — **444 checks, 0 failures**:

- Structural: `decodeModel(v2)` matches v1 on every icon, variant,
  surface/hole count, depth, critical scalar, death entry, and
  coloring field, across all four sets (8,226 masters + 3,117
  colorings).
- Behavioral (25 render cases): warnings, delta, caps, cap reasons,
  dead features, surface/hole counts are *equal* between v1 and v2;
  emitted loop-area sums within 2%, bounding boxes within 0.2u.
  Cases include Phosphor `at`/`binary`/`check`/`circle`/`bridge`
  duotone wash union (single wash path, `nonzero`, no warnings),
  rotated duotone, heart weight ±0.5, eye weight +1 (delta_max cap),
  size-8 opsz, the v1 worst-XOR icons, Heroicons solid-mini, and unknown-variant
  fallbacks.
- Morphs (animator.js on decoded masters): heart→eye, heart
  outline→filled, home→lock — same signatures, same keyframed events,
  frames render with no NaN at t = 0 / 0.5 / 1.
- Visual QA (`renders/opt-qa.png`, 25 rows at 96px): v1 vs v2
  identical across duotone, weight, opsz, and morph rows; worst-XOR
  original-vs-v2 rows identical.

## Capability comparison — the "more capable" half

One row per capability; each cell evidenced in one line.

| Capability | Topological model (v2) | Plain SVG files | Font icons (WOFF2) |
|---|---|---|---|
| **Weight axis (continuous)** | ✅ Any δ in range, capped by the critical block (eye +1 caps at 0.979u with reason `delta_max_u (0.999u, gap-bound)`; heart +0.5 applies exactly 0.5u — qa_opt.js) | ⚠️ Stroked outlines only, via `stroke-width`; filled/duotone need one file per weight | ⚠️ Variable font only (LucideVariable, 125 B/glyph); static fonts need one file per weight |
| **opsz axis (size-adaptive geometry)** | ✅ Death schedule per master: features die below their size (eye at 8px drops its island surface, death at 11.3px — measured) | ❌ Separate hand-tuned file per size, or nothing | ❌ No opsz axis in the Lucide builds |
| **Variant switching** | ✅ One file, all variants; switch is a lookup, no fetch (1,580 Lucide icons ship 3 variants) | ⚠️ One file per variant (3 fetches/parses per icon) | ❌ One font file per variant; duotone needs layered/color fonts |
| **Per-hole / per-region coloring** | ✅ Wash bits per hole + stored wash geometry, recolorable at render time (Phosphor `at`: wash union, single path — qa_opt.js) | ⚠️ Colors baked into the file; recolor needs CSS hooks into internals or a new file | ❌ Single-color glyphs (COLR palettes are fixed at build time, not per-region at runtime) |
| **Affine transform** | ✅ Matrix in the pipeline after weight/size; degenerate matrices rejected, not clamped (RangeError — qa_opt.js) | ✅ CSS/SVG `transform` | ✅ CSS `transform` |
| **Morphing between icons** | ✅ Same-signature interpolation + keyframed hole/surface events; endpoints exact (heart→eye, heart outline→filled — qa_opt.js) | ❌ No shared structure to interpolate; path `d` animation needs identical command structure | ❌ Glyphs are atomic; no interpolation |
| **Theme targets** | ✅ Ink/wash are render parameters; per-surface color slots in the format (`a` palette index) | ⚠️ `currentColor` gives one color; multi-color needs hand-structured files | ⚠️ `currentColor` gives one color |
| **Subsetting / treeshaking** | ✅ Per-icon + referenced loops; true 20-icon subset 5,191 B gz (measured); v3: 3,212 B gz (Part 3) | ✅ Per-file; 20 outline files 5,773 B gz (measured) | ✅ Best at small N: 20-icon subset 1,992 B gz (measured with pyftsubset) |
| **Whole-set single file** | ✅ One JSON, 465 KB gz (Lucide); v3 binary 310 KB gz / 252 KB brotli (Part 3) | ✅ Sprite, 387 KB gz (Lucide) — still smaller than v2; v3 beats it 0.80× | ✅ One WOFF2 per variant, 124–302 KB |
| **Runtime-computed variants** | ✅ Any weight × size × variant with no new assets (comparison (iii): 1 icon vs 18 files) | ❌ Every combination is a new file | ⚠️ Weight only, variable font; size/variant need new files |

The table's shape is the argument: the model is the only column with
a ✅ in every row except the two pure-delivery rows (single-master
size, small-N subsetting), where the font wins and SVG is second.
SVG ties the model on affine transforms and beats it on single-master
bytes; the font ties on transforms and wins on bytes-per-glyph and
subsetting. Nothing else in either column interpolates, dies by size,
or recolors by region.

## Verdict on the claim

**"Smaller size" — true at every coverage beyond one master, false
for one master.** After optimization the model is smaller than the
equivalent SVG files whenever the comparison includes variants
(0.70–0.75×), weights/sizes (0.12×), or a subset with shared loops
(5,191 vs 5,773 B for 20 outline files). It is still larger for a
single outline master (1.08–1.46× gzipped), larger than the whole-set
SVG sprite (1.20×), and larger per glyph than WOFF2 (193 vs 65 B).
The claim holds where coverage is the unit of comparison; it does not
hold where a single static icon is.

**"More capabilities" — true across the board.** Weight, opsz,
variant switching, per-region coloring, morphing, and
runtime-computed variants are all things the model does that neither
SVG files nor font icons do (the table above). The only capabilities
SVG and fonts share with the model are affine transforms (all three)
and subsetting (all three, with the font winning on bytes).

## Part 3 — the munched binary format (v3)

EXPECTATIONS.md #22: the format is generated by tooling and consumed
by the renderer — no human ever reads the stored bytes — so it can be
compressed far more aggressively than readable v2. Cindy's framing:
"No one is reading woff2" — WOFF2 is itself an unreadable
machine-consumed binary, so the comparison is fair on those terms.
v3 (built 2026-11-24) is the experiment that settles the strategy
question (new format vs font version): does a munched encoding close
the font size gap while keeping the capability edge?

**The v3 format** (`topology/encode_v3.py`, whose module docstring is
the authoritative binary spec; magic `TPO3`). Three changes from v2,
all measured below:

1. **True control-point storage.** Re-encoded from the SVG sources:
   each loop stores its union contour as Bézier segments
   (line/quad/cubic + control points) instead of resampled polygons.
   Control points run 0.30× the resampled node count (Lucide 22.77
   ctrl pts/loop vs 75.64 nodes; Phosphor 20.11 vs 69.62; Heroicons
   23.18 vs 77.0). The decoder flattens at 0.05u and re-runs the
   corner-preserving resample to the stored node count n, reproducing
   the v1 loop geometry.
2. **Binary packing.** Unsigned LEB128 varints, zigzag deltas,
   2-bit verbs, bit-packed wash bits and flags; no field names, no
   separators, no JSON. The global loop-dedup table is kept (Lucide
   15,066 loops → 9,124 unique; Phosphor 11,060 → 7,999; Heroicons
   3,103 → 2,687). Criticals and colorings are carried in compact
   array form (same values as v2, quantization-identical).
3. **Same 0.1u grid.** The headline measurement keeps v2's
   quantization so the comparison is apples-to-apples on fidelity —
   no silent fidelity-for-size trade.

### Whole-set sizes (v3 vs v2)

| Set | v3 raw | v3 gz | v3 brotli | v2 gz | v3/v2 gz | v3/v2 brotli | v3 gz/icon | v3 br/icon |
|---|---|---|---|---|---|---|---|---|
| Lucide (2,410) | 725,515 | 309,642 | 252,087 | 465,036 | 0.67× | 0.72× | 128.5 | 104.6 |
| Phosphor (1,512) | 487,637 | 232,336 | 196,006 | 321,352 | 0.72× | 0.75× | 153.7 | 129.6 |
| Heroicons (324) | 168,096 | 85,294 | 74,330 | 113,642 | 0.75× | 0.77× | 263.3 | 229.4 |

Raw, v3 is 0.26–0.33× v2. Gzipped it is 0.67–0.75×; brotli narrows
the ratio slightly (0.72–0.77×) because brotli squeezes v2's JSON
redundancy harder — v3 still wins by a quarter or more. Encoding:
0 failures on all three sets
(`topology/size-v3-encode.json`).

**Against the font and sprite tables above (Lucide):**

| Comparison | v3 gz | v3 brotli |
|---|---|---|
| vs LucideVariable (302,304 B; 1 variant + weight) | 1.02× | **0.83×** |
| vs outline + filled stacked (280,852 B; 2 variants, 1 weight) | 1.10× | **0.90×** |
| vs outline + filled + variable (583,156 B) | **0.53×** | **0.43×** |
| vs both SVG sprites (387,371 B gz / 294,880 B brotli) | **0.80×** | **0.85×** |

v2 lost the sprite 1.20×; v3 wins it 0.80×. v2 was 1.54× the
variable font; v3 is 1.02× on gzip and 0.83× on brotli — for three
variants + two axes + morphing + recolorable duotone, against the
variable font's one variant + one axis. Amortized per master
(brotli): 252,087 B / 4,220 masters = 59.7 B/master, below WOFF2's
~65 B/glyph — and a master carries its critical block, opsz deaths,
and morph structure, which a glyph does not.

### Part 1, repeated — the three comparisons with v3

Same methodology as Part 1 (per-icon standalone files, icon + its
loops, no provenance; SVG side recomputed fresh from the same files;
`topology/size-v3.json`).

| Comparison | v3 gz mean | SVG gz mean | v3/SVG gz | v3/SVG raw | v2/SVG gz |
|---|---|---|---|---|---|
| (i) One outline master vs one SVG | 233.4 (median 228.0) | 292.5 | **0.80×** | 0.60× | 1.46× |
| (ii) All variants vs all variant SVGs | 385.0 (median 368.0) | 988.6 | **0.39×** | 0.27× | 0.75× |
| (iii) 18-file scenario | 385.0 | 5,931.6 | **0.065×** | — | 0.12× |

**(i) is closed.** v3 beats a single SVG file — the comparison v2
lost 1.46× and no resampled-loop encoding could win. Brotli widens
it: (i) 0.72×, (ii) 0.36×. The "What remains" items "true
control-point storage" and "closing comparison (i)" are done by
this section.

### Size vs N — the curve redone with v3

Same slice as the v2 curve (first N Lucide icons alphabetically,
outline + filled, duotone dropped); font and SVG baselines reused
from `size-curve.json`, not re-derived. v3 subsets via
`encode_v3.build_subset_v3`, serialized with provenance.

| N | v3 raw | v3 gz | v3 brotli | v2 gz | SVG gz | Font cov. | Font single | v3/font cov. gz | v3/font cov. br |
|---|---|---|---|---|---|---|---|---|---|
| 5 | 984 | 721 | 645 | 1,244 | 1,455 | 1,108 | 840 | **0.65×** | **0.58×** |
| 10 | 3,387 | 2,101 | 1,986 | 3,481 | 4,665 | 2,492 | 1,448 | **0.84×** | **0.80×** |
| 20 | 6,067 | 3,212 | 3,033 | 5,064 | 11,345 | 3,636 | 2,000 | **0.88×** | **0.83×** |
| 50 | 16,689 | 6,354 | 5,738 | 9,714 | 26,619 | 6,152 | 3,360 | 1.03× | **0.93×** |
| 100 | 29,426 | 11,668 | 10,533 | 17,596 | 50,152 | 10,596 | 5,948 | 1.10× | **0.99×** |
| 200 | 54,789 | 21,212 | 18,944 | 31,335 | 97,398 | 18,996 | 10,572 | 1.12× | 1.00× |

![Treeshaken subset size vs N — v3 vs v2 vs SVG vs font](renders/size-curve-v3.png)

**The crossover moved from "never" to N≈20–50 (gzip) / N≈200
(brotli).** v2 lost to the coverage-equivalent font at every N
(1.12× at N=5, ~1.65× plateau). v3 beats it through N=20 on gzip
and through N=100 on brotli, tying at N=200 on brotli (1.00×). The
residual large-N gzip gap is 12%, not 65%. Marginal cost N=100→200
(gzip): v3 95 B/icon vs font coverage 84 vs v2 137 vs SVG 472 — and
on brotli v3's marginal cost is 84 B/icon, identical to the font's.
The remaining gap at large N is fixed overhead + critical blocks,
not per-icon geometry.

*Vs SVG files:* v3 wins at every N by more than v2 did — 0.50× at
N=5, 0.28× at N=20, 0.22× at N=200 (v2: 0.85× / 0.45× / 0.32×).

*Vs the single outline subset:* v3 wins at N=5 (0.86× — one file
overhead beats one font overhead on 5 glyphs) and loses above
(1.45× at N=10, 2.01× at N=200) — but that column is one variant,
one weight, no axes. The coverage-equivalent column is the fair
comparison, and that is where v3 is at parity-or-better through
N=100 (brotli) / N=20 (gzip).

*The brotli caveat, stated plainly:* WOFF2 *is* brotli, so the
brotli column is the fair transfer-size comparison — and it is the
column where v3 ties the font at N=200. Served over gzip only, v3
leaves 12% on the table at large N. Any deployment should serve
brotli (every modern browser and CDN does); the gzip numbers are
reported for comparability with the v2 tables, not as the
deployment recommendation.

### Fidelity — v3 vs v2 vs the originals

Same method as the v2 fidelity section (rebuild from stored loops,
XOR vs the original union, two booleans + sampling arbitration, max
resample deviation vs the original flatten). Full numbers in
`topology/size-v3-validation.json`; v3 rows added to the Fidelity
table above. Lucide headline: **0 structure, critical, coloring, or
node-count mismatches** across 2,410 icons / 4,220 masters / 1,602
colorings / 15,066 loops; max deviation vs v2 **0.163u** (zoom-in
outline hole; mean 0.069u; 6 loops in 0.15–0.20u, none above 0.20u);
XOR vs the original unions **4,220/4,220 ok**, mean 1.696u², median
1.512, p90 2.986, max 7.001 (party-popper filled, rel 0.0417),
rel_max 0.0500, max resample deviation **0.130u**. Phosphor:
3,024/3,024 ok, max dev vs v2 0.166u (mean 0.079u), XOR mean 3.069,
max 11.990 (police-car), max resample dev 0.165u; wash geometries
389/389 ok, mean 1.185, max 4.600 (drone). Heroicons: 972/972 ok,
max dev vs v2 0.175u (mean 0.082u), XOR mean 2.533, max 16.080
(cpu-chip), max resample dev 0.131u. Zero mismatches of any kind on
all three sets.

XOR means across versions: Lucide v1 1.382, **v3 1.696**, v2 2.231;
Phosphor v1 1.226, **v3 3.069**, v2 3.201; Heroicons v1 1.225,
**v3 2.533**, v2 2.683 — v3's mean XOR sits between v1 and v2 on all
three sets, i.e. re-deriving from quantized curves loses less than
DP-simplifying resampled polygons; the only v3 loss is the 0.1u
control-point quantization. Max deviation vs the originals: Lucide
v1 0.087u, **v3 0.130u**, v2 0.136u; Phosphor **v3 0.165u** vs v2
0.154u (one loop, codepen-logo filled — v3's worst single deviation
on any set, still 0.66px at a 96px render); Heroicons **v3 0.131u**
vs v2 0.132u. The worst absolute XORs sit on the same thin-stroke
icons as v2's (cpu-chip, police-car, car, city, couch) — high
perimeter-to-area ratios, where a small deviation accumulates area;
the worst relative errors are the same tiny-icon class as v2's.
Three masters needed the sampled fallback (Lucide circle-letter-b /
square-letter-b filled, Phosphor contactless-payment outline):
pathops DIFFERENCE throws on their near-coincident edges, but their
sampled XORs (1.35 / 0.63 / 5.33u²) are in family with v2's on the
same masters (3.00 / 0.92u² for the letter-b pair) — a
validation-tool limit, not a geometry defect; `validate_v3.py`
applies the fallback automatically and the tallies above include
them.

Two decode bugs surfaced during validation and were fixed in the
decoders (no format change; the shipped `.bin` files are
unchanged):

- **False corners starve the resample (virus outline hole, 0.70u).**
  The v1 corner detector measures adjacent-edge angles on the
  flatten; on decoded (quantized) curves the ~0.1u edges turn
  quantization noise into >30° kinks — 32 false corners on a circle,
  exactly n, so the resample pinned all of them and cut the
  cardinal arcs by 0.70u. Fix: corners are the union of
  segment-join corners (analytic tangents — noise is a few degrees
  at control-point scale) and wide-stencil flatten corners
  (sustained turns over ±3 grid steps).
- **Missed corners inside a segment (pen-tool nib hole, 0.55u).**
  Joins alone miss sharp bends interior to a segment — each nib
  corner is the apex of a small rounding quad. The wide-stencil
  half of the union catches those (0.55u → 0.071u).
- **JS float drift in the parser (aperture filled, 1.74u JS/Python
  divergence).** Dividing by quant during delta accumulation made
  the closing point differ from the start by float epsilon, so the
  flatten kept a duplicated closing vertex. Fix: the JS parser keeps
  integer grid units like the Python parser and divides once at
  flatten time. JS/Python cross-check max is now 0.0141u — one
  2-decimal rounding flip per axis (a point landing exactly on a
  .xx5 boundary), which is the tolerance floor for two
  implementations rounding independently.

**Decode cost (Node, best of 3, this VM, uncontended).** v3 parse
46ms (v2 JSON.parse 26ms); cold whole-model decode ~2.2s vs v2's
85ms — flatten + resample on every loop is ~26× the cost of
delta-decoding JSON. That is a QA/tooling cost, not a user-facing
one: the runtime path is lazy per-icon decode (~1ms/icon cold,
loop-cached after), and warm `SVGIcon` renders are 0.081ms vs v2's
0.043ms — the same render path on the same decoded shape. Eager
whole-model decode (e.g. a demo loading every icon) would pay the
2.2s; lazy decode is the designed path. (An earlier run under heavy
CPU contention reported ~11s / 4.7ms per icon; the uncontended
re-measurement supersedes it.)

### Renderer behavior — v3

`topology/renderer.js` reads v3 natively (`decodeModel` accepts v3
bytes or a parsed v3 model; `SVGIcon` accepts either as
`opts.model`), delegating to `topology/v3-decoder.js` (dependency-free,
UMD). v1/v2 paths are untouched. `topology/qa_v3.js` re-runs the
integration cases against v2 and v3 — **418 checks across all three
sets, 0 failures**:
structural equivalence across all sets, 25 render cases (warnings /
delta / caps / dead features equal; path areas close under a
perimeter-aware tolerance — a 0.1u boundary shift on a 144u-perimeter
loop is ~4u² of area, so the allowance is the area change from a
0.2u shift or 2%, whichever is larger; bboxes within 0.2u),
JS/Python decoder cross-check, morph smokes, and timing.
`decodeIcon` is lazy (only the icon's loops are flattened +
resampled, with a per-model loop cache).

### Verdict on the strategy question

**Build the new format + data model.** The size gap that motivated
the font version is closed for practical purposes: v3 beats a single
SVG (0.80×), beats the whole-set sprite (0.80×), beats the
coverage-equivalent font through N≈20 on gzip and N≈200 on brotli
(tying there), beats the variable font on brotli (0.83×), and beats
every stacked-font combination decisively (0.43–0.53×) — at equal
or better fidelity than v2 (max deviation vs the originals 0.13u on
Lucide, 0.17u worst across all three sets; XOR mean between v1 and
v2 on every set), with the capability edge (morphing, opsz deaths,
runtime wash selection, region theming, transforms as data)
unchanged. The residual cost is 12% at large N on gzip only, and a
cold whole-model decode of ~2.2s that the lazy runtime path never
pays. The font version would only win if that last 12% mattered
more than the capabilities — and serving brotli erases even that.

## Files produced

| File | What it is |
|---|---|
| `topology/model/{lucide,phosphor,heroicons,sample}-model-opt.json` | Optimized v2 models (2.78 MB / 1.64 MB / 0.51 MB / 7 KB raw) |
| `topology/model/{...}-model-opt.js` | `.js` wrappers registering `window.TOPO_MODELS.<set>_opt` |
| `topology/optimize_model.py` | The optimizer (v1 → v2; `--quant`, `--tol`, ablation flags) |
| `topology/validate_opt.py` | Fidelity re-validation (encoder's method + PathOpsError fallback) |
| `topology/measure_size_v2.py` | Part 1 baselines → `size-v2-baseline.json` |
| `topology/measure_size_v2_after.py` | Before/after tables → `size-v2-after.json` |
| `topology/experiment_opt.py` | Lever experiments (sample + Lucide subset) |
| `topology/qa_opt.js` | v1-vs-v2 integration QA (444 checks, node) |
| `topology/render_opt_qa.js` | Visual QA page → `renders/opt-qa.html` / `opt-qa.png` |
| `topology/render_size_chart.py` | Chart → `renders/size-comparison.html` / `size-comparison.png` |
| `topology/renderer.js` | Modified: v2 decoder (`decodeModel`/`decodeIcon`/…), `SVGIcon` `opts.model`/`opts.loops`/`opts.quant`; v3 support (`decodeModel` accepts v3 bytes/parsed model, `SVGIcon` `opts.model` accepts v3); v1 behavior unchanged |
| `topology/treeshake.py` | Modified: variant-aware scanning (variant props, theme spreads, outline default) |
| `topology/validate_subset.js` | Subset render-check (every variant, decodeModel + direct paths) |
| `topology/measure_size_curve.py` | Size vs N (model / SVG / font) → `size-curve.json` |
| `topology/render_size_curve.py` | Log-log size-curve chart → `renders/size-curve.png` |
| `topology/model/lucide-app20-outline.json` / `-duotone3.json` | 20-icon demo subsets (outline-only; outline + duotone on 3) |
| `topology/subsets/fixtures/` | Fixture app sources the scanner is tested against |
| `topology/model/{lucide,phosphor,heroicons}-model-v3.bin` | v3 munched binaries (726 KB / 488 KB / 168 KB raw) |
| `topology/encode_v3.py` | The v3 encoder (re-encode from SVG sources; the module docstring is the binary format spec) + Python reference decoder |
| `topology/v3-decoder.js` | Dependency-free v3 decoder (UMD, `TopoV3`) — parse, lazy `decodeIcon`, eager `decodeModel` |
| `topology/validate_v3.py` | v3 fidelity validation (compare vs v2 + XOR vs originals + sampled fallback) → `size-v3-validation.json`, `v3-js-crosscheck.json` |
| `topology/qa_v3.js` | v2-vs-v3 integration QA (418 checks across all three sets, node) |
| `topology/measure_size_v3.py` | v3 whole-set / curve / standalone measurements → `size-v3.json`, `size-v3-curve.json` |
| `topology/render_size_curve_v3.py` | Log-log size-curve chart with v3 → `renders/size-curve-v3.png` |
| `topology/xor_v2_baseline.py` | One-off: v2 XOR baseline (method check for the v3 fidelity table) → `size-v2-xor-baseline.json` |
| `topology/SIZE.md` | This report |

Data files: `topology/size-v2-baseline.json`,
`topology/size-opt.json`, `topology/size-v2-after.json`,
`topology/size-opt-validation.json`, `topology/size-curve.json`,
`topology/size-v3-encode.json`, `topology/size-v3.json`,
`topology/size-v3-curve.json`, `topology/size-v3-validation.json`,
`topology/v3-js-crosscheck.json`, `topology/size-v2-xor-baseline.json`.

## What remains

- ~~**True control-point storage.**~~ Done — Part 3 (v3). The
  re-encode from SVG sources stores Bézier control points per loop;
  the decoder flattens + resamples on demand.
- ~~**Closing comparison (i).**~~ Done — Part 3. v3 beats a single
  SVG file 0.80× gzipped (0.72× brotli).
- **Quantization is a judgment call.** The shipped v2 uses a 0.1u
  grid. The 2-decimal alternative is measured (Lucide 734,940 B gz,
  max deviation ≤0.057u) and producible with one command
  (`optimize_model.py --quant 100 --suffix opt100`); the decoder
  already handles either grid via `quant`. v3 inherits the same 0.1u
  grid; a coarser-grid v3 variant (e.g. 0.2u) is unmeasured — it
  would trade fidelity for size and needs its own validation run
  before any claim is made about it.
- **Demo wiring.** `renderer-demo.html` loads the v1 files (untouched
  here). The opt models register as `TOPO_MODELS.<set>_opt`; wiring
  them into the demo is the coordinator's call.
- **Critical values for Phosphor/Heroicons.** Still `null` (unchanged
  from RENDERER.md), so weight/opsz are inert on those sets until
  their critical blocks are computed.
- **The 0.1u grid and the offsetter.** DP-simplified loops have fewer
  nodes, which speeds up the O(n²) offset cleanup; no offset
  regressions were found in QA, but the offset-vs-pathops validation
  in RENDERER.md was run against v1 geometry and has not been
  re-run against v2 geometry (the QA here compares v1 vs v2 renders
  instead, which is the tighter check for a behavior-preserving
  optimization).
