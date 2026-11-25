# Icon expectations — running list

Cindy's expectations for themeable icons, as stated while building the
Lucide font-icon compiler. Chronological, newest at the bottom. Each
entry carries its status: ✅ met · ⚠️ partial · ⏳ open · ❌ dropped.

## The list

### 1. Stylesheet-targetable + tree-shakeable (2026-11-21 12:33)
Font icons' CSS targeting with SVG's tree-shaking: pull only the icons
needed, load progressively for large apps.
Status: ✅ met — variable font + subsetting; 20-icon subset 1,916 B
outline / 1,636 B filled (~1.2% of full); unicode-range slices verified.
(FINDINGS.md §6)

### 2. Artist flexibility preserved (2026-11-21 12:33)
The system must not constrain the artist's shapes; format automation
should not narrow what an icon can be.
Status: ongoing — the themeability report measures per-icon compatibility
rather than forcing a style; generation composes from primitives on a
measured style profile. (GENERATION.md §1–§4)

### 3. All four axes (2026-11-21 12:35–12:36)
Weight, radius, fill/outline, duo-tone — all included.
Status: ⚠️ partial — weight variable for 52.7%; radius static fonts only;
fill two fonts (variable dropped, see #11); duo-tone COLRv1 prototype.
(FINDINGS.md §2–§5)

### 4. Stroke vs path classification (2026-11-21 12:37)
"Not all outline icons are stroke based. Often times they are paths."
Classify per icon/path: strokes → expansion params; path-outlines →
contour offsetting for weight, corner rounding for radius; mixed icons
need both. Measure the real split.
Status: ✅ met — outline set 99.4% all-stroke, 0.6% mixed (14 icons),
0% all-fill; filled 100% all-fill; duotone 100% mixed.
(FINDINGS.md §1, `src/classify.py`)

### 5. Per-glyph axis participation (2026-11-21 17:20)
"Where the icon [has] no master we can skip including those axes and
styling them via variable fonts will have no effect." No master for an
axis → no variation data for that glyph; variable styling simply has no
effect on it — by design, not a failure.
Status: ✅ adopted — FINDINGS.md §9.

### 6. Round vs sharp: no visible difference at icon size (2026-11-21 17:20)
Cindy's observation on the sharp build.
Status: noted — radius full 0 in the themeability report: where radius
is visible it's never compatible, where compatible it's a no-op.
(GENERATION.md §2)

### 7. Themeability report (2026-11-21 17:24)
A per-icon per-axis evaluation of an icon asset's compatibility with
theming — the verifier for both existing sets and generated icons.
Status: ✅ built — `src/themeability.py`; `dist/themeability.json`
(2,410 icons, 5 axes). (GENERATION.md §1–§2)

### 8. Generate novel Lucide-style icons that work across the axes (2026-11-21 17:25)
Agentically generate icons from samples in the same style, in a
compatible format; test Lucide first, then generate.
Status: ✅ met — five novel icons (kite, lantern, windmill, mushroom,
ufo), all weight-full, via generate → check → repair loop.
(GENERATION.md §3–§4)

### 9. Optical size axis (2026-11-21 19:31)
"One axis we need is font size" — icons lose detail as they get smaller.
Status: ✅ built — probe + 1-axis and 2-axis fonts + renders; Lucide
98.7% intact at 16px; gaps die first and collapse can't fix them.
(GENERATION.md §9, FINDINGS.md §11)

### 10. Filled icons must not lose detail (2026-11-21 19:32)
"Generated filled icons lost a lot of detail." The FILL derivation must
preserve internal detail at FILL 1.
Status: ✅ fixed — knockout slots (`generated/fill_fix.py`): each hole
contour morphs into a thin negative-space slot; FILL compat 5/5.
(GENERATION.md §5)

### 11. Variable fill doesn't make sense (2026-11-21 20:02)
Fill is a binary choice — outline or filled. A continuous 0→1 axis
serves no real design use.
Status: ✅ recorded — variable FILL dropped as an axis; knockout
derivation kept as the filled-master generator (discrete outline/filled
static pair). (FINDINGS.md §10, GENERATION.md §5)

### 12. Weight stays consistent as size decreases (2026-11-21 20:08)
"As size decreases the visual thickness and weight of icons remain
consistent, so I would expect lines to become thicker when size
reduces." The small master should thicken strokes in relative terms so
perceived weight doesn't drop with size.
Status: ✅ DONE (2026-11-21) — weight-compensated opsz prototype built
and measured (`generated/weight_comp.py`; GENERATION.md §9,
"Weight compensation"; FINDINGS.md §11). Full compensation (2u → 3u
strokes at 16px, matching the 24px 2px weight) for **820/2,410 Lucide
icons (34.0%)**; meaningful compensation (δ ≥ 0.25u) for **1,969
(81.7%)**; no headroom for 39 (1.6%). The typical icon sits at
δ = 0.25u (974 icons, 40.4% — the 2u-gap cluster), reaching 83% of
target weight (2.5u → 1.67px). Compensation kills **zero** additional
16px detail set-wide (probe-validated: 0 extra deaths across all 2,371
compensated icons). The same-magnification render
(`generated/renders/opsz-comp-samesize.png`) shows the compensated
16px stroke matching the 24px stroke pixel-for-pixel. Honest limit:
bold masters have less headroom (23.9% full, 68.4% meaningful) because
bold gaps are 1u tighter — but bold at 16px already renders at 2px
without compensation, so it needs less.

### 13. Variants vs axes (2026-11-21 20:10)
"Fill, outline and duotone are all variants so can only exist
independently. Include size as another axis." Fill, outline, and
duotone are discrete, mutually exclusive variants of an icon — one
font each, never combined. Weight and optical size are the continuous
axes, varying within whichever variant is picked.
Status: ✅ adopted — font architecture follows: per-variant fonts, each
carrying wght × opsz. (Duotone currently a 10-icon COLRv1 preview with
no axes; axes for it are future work.)

### 14. Interpolation not necessary (2026-11-23 19:23)
"Yeah interpolation not necessary." Variations are derived from the
canonical topological structure by operation (offset for weight,
stroke-each-loop for outline, collapse for fill, widen for opsz
gaps) — not interpolated between masters. Morphing between
same-signature icons remains available for animation, but it is not
required for theming variations.
Status: ✅ adopted — reframes the model: topology is the
representation + rules engine; derivation is the variation
mechanism. The interpolation-linked limitations (alignment search,
rigid-rotation bending, identical-signature requirement) stop being
blockers. The fill-rules test is the key validation of the
derivation story. (TOPOLOGY.md §§8, 11, 14)

### 15. All variation versions as masters (2026-11-23 20:10)
"I think fill derivation seems tricky. Perhaps the format should
just include all variation versions as masters." Each variant
(outline, filled, duotone, ...) is stored as its own authored
topological structure — not derived from a single canonical form.
The fill test is the evidence: 29% exact match, the 2-hole choice
not geometrically determined, multi-hole mode a semantic call,
open-band filling needing a new rule. Derivation rules survive as
generation tools (first-draft variants from an outline) and
fallbacks for unauthored variants, and weight/opsz remain derived
within each variant.
Status: ✅ adopted — reframes the format: topology is the
per-variant structure language + the within-variant derivation
engine, not a single-master derivation system. Size cost is N× the
per-variant structure (~366 B/icon gzipped each); loop-sharing
between corresponding masters (e.g. the filled disc reusing the
outline ring's outer loop) is a later optimization. (TOPOLOGY.md
§§8, 14; DUOTONE.md §7)

### 16. Generated variants are drafts, never blind masters (2026-11-23 20:12)
"The ones that match exactly are good strategy's. Even the close
ones seem not great because of the cutout algorithm which could be
refined to be improved but wouldn't use them blindly as masters
without human intervention." Exact matches validate the rules as
good strategies; close matches are bounded by the cutout
algorithm's quality (refinement in progress). A generated variant
is a draft: a human reviews and refines it before it is stored as
a master — never adopted blindly.
Status: ✅ adopted — process rule for the generation pipeline.
(TOPOLOGY.md §14)

### 17. Component API + transforms as data (2026-11-23 20:19)
`<SVGIcon variant=(filled | outline | duotone) icon=(icon data)
weight=(weight adjustment) size=(size) />`. Weight and size are
data transforms in the render pipeline, not rendering parameters —
so arbitrary transforms are supported the same way, defined as a
matrix (an optional `transform` prop). An invertible affine matrix
is topology-preserving, so it composes cleanly after weight/size;
only degenerate matrices can collapse topology.
Status: ✅ adopted — the renderer's public shape. (RENDERER.md)

### 18. SVG path + the three pieces (2026-11-24 05:09)
"Okay maybe Svg it is then" — the variable-font path is dropped for
duotone (COLRv1 bakes the wash selection, can't morph between
icons); the system is SVG. The pieces: (1) a data model encoding
the axes (weight, size/opsz, variant, transform) — with a proof
that it is smaller and more compact than the equivalent SVGs
(coverage-equivalent comparison, not one-master-vs-one-SVG); (2) a
single SVG icon component rendering the model with the axes as
props plus optional transform; (3) a generator producing the data
model from the icons actually in use, so it is tree-shaken.
Status: ✅ done (2026-11-24) — v2 format + compactness proof
(SIZE.md: wins (ii) all-variants 0.75× and (iii) 18-file 0.12×,
still loses (i) one-master 1.46×), SVGIcon + React wrapper,
treeshake CLI, theming contract. (RENDERER.md, SIZE.md)

### 21. Treeshaking is variant-aware (2026-11-24 08:48)
"For icons in a real usage we would be treeshaking so only
include duotone if it's used and only include the icons actually
rendered." The generator drops unused variants per icon — duotone
coloring (and its wash-geometry loops) ships only when duotone is
actually rendered for that icon — and unused icons entirely. The
scanner reads variant props from usage; theme-provided variants
count as usage (with a manifest escape hatch for what the scanner
can't see).
Status: ✅ done (2026-11-24) — scanner reads variant props
(literal, braced, variable-traced, theme spreads, call form);
no-variant usage keeps outline only. Duotone drop verified
end-to-end (Phosphor wash loops: 3 kept with duotone, 0 without).
Duotone on 3 of 20 icons costs +112 B gzip. Size curve measured
N=5–200 (SIZE.md): model beats SVG files gzipped at every N
(0.85× → 0.32×), loses to the coverage-equivalent font at every
N (1.12× → ~1.65× plateau). Scanner can't see provider/context
themes, ternaries, or prop-drilled variants — warns + manifest
escape hatch. (RENDERER.md, SIZE.md)

### 19. The outcome: themeable icons with clear theme targets (2026-11-24 05:09)
"The outcome is we can have themeable icons where Svg icon has
clear theme targets." The three pieces serve this: the SVGIcon
props ARE the theme targets (variant, weight, size, ink, wash,
washOpacity, plus region-level colors over surfaces + holes), and
a theme sets them through a defined mechanism — documented as the
theming contract, demoed with a theme switcher. "With more
capabilities than regular Svg or font icons for smaller size" —
the claim to prove is two-sided: more capable (axes, dynamic
coloring, transform, morphing) AND smaller than the equivalent
SVGs.
Status: ✅ done (2026-11-24) — 8 theme targets documented in
the theming contract (RENDERER.md); wash selection is data,
colors are theme-settable; theme switcher demoed in the demo
page (Feather/Bold). (RENDERER.md)

### 20. Icon authoring tool (2026-11-24 05:11)
"We can also include an icon authoring tool that lets people
include their icon art to generate the data model and generate
variants they can adjust." People bring their own SVG art; the
tool generates the data model + draft variants (filled, duotone
wash, weight/opsz), and the author adjusts them in a page
(per-hole wash toggles, fill strategy per 2-hole surface, weight
and size previews) and accepts drafts as masters. Ties to #16:
generated variants are drafts until a human accepts them.
Extension (same morning): "Maybe even generate new icons based
on existing art, and generate new sizes" — the tool also
recombines elements from existing art into new icons (themeability
checks as verifier) and generates size-optimized masters via the
opsz derivation.
Status: ✅ done (2026-11-24) — CLI generator + authoring page +
recombiner + size masters, demoed end to end on heart/home/lock/eye
+ 3 recombined icons; export round-trips through the renderer 35/35
with 0 warnings. Known limits: fill strategy is per icon, not per
surface; generators run in the CLI, the page previews. See
topology/AUTHORING.md §Known gaps. (topology/AUTHORING.md)

### 22. Machine-only format: compress hard, readability not required (2026-11-24 12:33)
"We can munch it more greatly than its current readable form
especially if it's only machine generated and consumed." The format
is generated by tooling and consumed by the renderer — no human ever
needs to read the stored bytes. So the stored form can be compressed
far more aggressively than the current readable v2 (0.1u
quantization, delta encoding, loop-dedup table): true control-point
storage (Bézier control points, not resampled points), binary
packing (varint deltas, bit-packed flags), and dropping anything
kept for human inspection. This is the lever for closing the size
gap against fonts. Strategy framing from the same turn: build the
new format + data model, or build the font icon version if there's
no difference — the difference is capabilities (morphing, runtime
wash selection, region theming, transforms as data), not size at
current compression.
Status: ✅ done (2026-11-24) — the munched v3 encoding is built and
measured against WOFF2 (topology/SIZE.md Part 3). Headline numbers
(Lucide, whole set, 0.1u grid): v3 raw 725,515 B / gzip 309,642 B
(128.5 B/icon) / brotli 252,087 B (104.6 B/icon) vs v2's 465,036 B gz
(0.67×); beats a single SVG 0.80× gz (comparison (i) closed — v2 lost
it 1.46×); beats the whole-set sprite 0.80×; beats the
coverage-equivalent font through N≈20 on gzip and ties it at N=200 on
brotli (1.00×; v2 lost at every N, 1.65× plateau); beats the variable
font on brotli (0.83×). Fidelity: max deviation vs v2 0.163u, vs the
original unions 0.130u; XOR mean 1.696u² (between v1's 1.382 and v2's
2.231). Renderer reads v3 natively (topology/v3-decoder.js);
qa_v3.js 418 checks across all three sets, 0 failures. The size gap is closed for practical
purposes; the recommendation from the measurement is to build the new
format + data model (see Open decisions).

## Open decisions
- Expander vs full duotone vs both (asked 2026-11-21 15:26): build the
  fixed-subdivision stroke expander first (~93% weight compat ceiling),
  the full 1,602-icon duotone font first, or both in that order.
  Awaiting Cindy's pick.
- New format vs font version (raised 2026-11-24 12:33): build the new
  icon format + data model, or build the font icon version if there's
  no difference. The difference is capabilities, not size at current
  compression; the munched encoding (#22) is the experiment that
  settles the size half. Measurement complete 2026-11-24 (SIZE.md
  Part 3): v3 closes the size gap for practical purposes (beats
  single SVGs 0.80×, beats/ties the coverage-equivalent font through
  N≈200 on brotli, beats the variable font 0.83× on brotli) at equal
  or better fidelity than v2, with the capability edge unchanged.
  Recommendation from the measurement: build the new format + data
  model. **Decided 2026-11-24 16:44 PT: build the new format.** The
  font is a compiled output, not the source of truth.
