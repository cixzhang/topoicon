# Animator pairing test: is size the right key?

## Question

Cindy: morphs look odd because surfaces that should transform into each
other aren't being targeted/mapped well. Partly: should the data model be
sorted by size? This test compares pairing schemes on measured travel and
checks whether size sorting is stable enough to build on.

## Method

- **Model:** Lucide outline masters, `topology/model/lucide-model-opt.json`
  decoded with `TopoRenderer.decodeModel` (141–195 ms for 2,410 icons).
- **Sample:** 102 pairs, seed `20261124` (mulberry32), stratified by
  surface-count difference — 40 same-count, 35 ±1, 25 ±2 or more — plus the
  2 demo pairs (heart → a-arrow-down, heart → eye).
- **Score:** for each scheme, pair surfaces, then `alignLoopPair` mean travel
  on the paired outer loops: total travel = Σ meanTravel × nodes,
  mean travel = total / Σ nodes. Lower is a better-mapped pair. One pair
  (identical-geometry aliases) has total travel 0 under every scheme and is
  excluded from the % statistics.
- **Schemes** (all implemented with the shipped functions
  `_matchSurfaces`, `_alignLoopPair`, `_loopArea`, `_centroid`):
  - (a) **current** — `matchSurfaces`: sort by holes desc, then area desc,
    pair positionally (`animator.js:306`).
  - (b) **size-only** — sort both sides by surface area desc, pair
    positionally. Area = outer loop area minus hole areas. This is Cindy's
    proposal, tested at match time (equivalent to what a size-sorted model
    would give the animator).
  - (c) **centroid** — greedy nearest-centroid assignment (closest outer
    centroids first).
  - (d) **mixed** — greedy assignment by per-pair cost
    `w_area·|log(areaA/areaB)| + w_pos·(centroid distance / 24) + w_holes·|holesA − holesB|`,
    tried at (1,1,1), area-heavy (2,1,1), position-heavy (1,2,1),
    position-heavy + hole-light (1,2,0.5), and no-hole (1,2,0).
- **Reproduce:** `/tmp/pairing-test.js` (writes `/tmp/pairing-results.json`),
  analysis in `/tmp/pairing-analyze.js` + `/tmp/pairing-repick.js`.
  Nothing shipped was modified.

## Stored order (confirmation)

`decompose` in `src/topology.py:97–147` appends surfaces in contour
enumeration order and returns them unsorted — there is no sort anywhere in
the function, and `surfaces_to_path` (line 149) describes the order as
"original contour order". The animator therefore re-derives order at match
time; a build-time sort would be a real change to the model, not a no-op.

## Aggregates (n = 102 pairs)

"Better/worse" = total travel down/up by >10% vs the base scheme.

| comparison | different pairing | better | worse | mean % | median % |
|---|---|---|---|---|---|
| (b) size vs (a) current | 7 (6.9%) | 4 | 1 | −1.0 | 0.0 |
| (c) centroid vs (a) current | 90 (88%) | 66 | 13 | −15.6 | −28.8 |
| (c) centroid vs (b) size | 89 | 65 | 14 | −14.7 | −28.8 |
| (d) mix (1,1,1) vs (a) current | 84 | 61 | 2 | −26.1 | −22.1 |
| (d) mix (1,2,1) vs (a) current | 83 | 64 | 1 | −29.2 | −22.1 |
| (d) mix (1,2,1) vs (c) centroid | 72 | 23 | 24 | +1.5 | 0.0 |
| (d) mix (2,1,1) vs mix (1,1,1) | 26 | 5 | 11 | +3.8 | 0.0 |
| (d) mix (1,2,0.5) vs mix (1,2,1) | 11 | 4 | 0 | −0.5 | 0.0 |
| (d) mix (1,2,0.5) vs (a) current | 83 | 65 | 1 | −29.6 | −22.2 |
| (d) mix (1,2,0) vs mix (1,2,0.5) | 7 | 3 | 1 | −0.4 | 0.0 |

Lowest total travel per pair (tie = within 1e-9 of the minimum):

| scheme | win-or-tie | outright wins |
|---|---|---|
| (c) centroid | 68 / 102 | 38 |
| (d) mix (1,2,1) | 56 / 102 | 5 |
| (d) mix (1,1,1) | 50 / 102 | 1 |
| (d) mix (2,1,1) | 45 / 102 | 2 |
| (b) size | 23 / 102 | 1 |
| (a) current | 20 / 102 | **0** |

Further counts: **current is strictly lowest in 0 pairs**; mix (1,2,1) is
strictly lowest in 5 and beats *both* centroid and current by >10% in 12;
centroid is (tied-)worst in 27 pairs. Mix (1,2,1) differs from all three
pure schemes in 63 pairs — it is genuinely a different pairing, not a
compromise average.

By stratum, mix (1,2,1) vs current (better / worse): same-count 20 / 0,
±1 26 / 0, ±2+ 18 / 1. Centroid vs current: same 23 / 5, ±1 24 / 5,
±2+ 19 / 2, demo pair 0 / 1. The mix's advantage holds across strata;
centroid's 13 worse-cases are spread across all of them.

## What the numbers say, scheme by scheme

- **Size is a non-event.** It changes the pairing in only 7 of 102 pairs
  (6.9%) and nets 4 better vs 1 worse, mean −1%. Holes-first and area-desc
  almost always agree — the biggest surface usually also has the most
  holes, and most icons have few surfaces. Sorting the model by size would
  barely move the morphs.
- **Position is the signal.** Centroid beats current by >10% in 66 pairs,
  median travel −28.8%, and outright-wins 38. Where surfaces repeat (dashes,
  rays, dots), position is the only thing that tells them apart — rank
  order is arbitrary there.
- **The mix is as good as position on average and much safer.** Mix (1,2,1)
  vs centroid is a wash (23 better / 24 worse, median 0%), but vs current
  it is 64 better / 1 worse, against centroid's 66 / 13. The area and hole
  terms act as tiebreakers that stop centroid's bad cases — centroid is
  (tied-)worst in 27 pairs, the mix almost never is.
- **Weights: position up, area down, holes light.** Area-heavy (2,1,1) is
  worse than equal weights (5 better / 11 worse). Position-heavy (1,2,1)
  is better (16 / 1). Halving the hole term to 0.5 gains a little more
  (4 / 0) and dropping it entirely is within noise of that (3 / 1).
  The hole term at weight 1.0 is the one that demonstrably misfires (see
  E3); at 0.5 it stops doing so.

## Concrete examples

Areas in u², holes as counts. "Total" is summed node travel; "holeMean" is
mean travel over hole loops paired in centroid reading order (where any
holes exist on both sides).

### Demo pair: heart → a-arrow-down (nA=1, nB=2)

A: #0 118.5u²/1h (heart band). B: #0 55.2u²/1h (the letter-A counter),
#1 41.2u²/0h (the down arrow).

| scheme | pairing | total | mean |
|---|---|---|---|
| current / size / all mixes | A#0 → B#0 | 717.3 | 7.47 |
| centroid | A#0 → B#1 | 1087.7 | 8.50 (+51.6%) |

The one demo pair is the case where pure position fails: it pairs the
heart with the arrow (closer centroid) instead of the letterform (bigger,
holed). Holes + size + the mix all pick the letterform. (heart → eye is a
tie under every scheme, total 141.1.)

### E1: mix beats both pure schemes — message-square-dashed → squares-intersect

10 vs 11 surfaces, mostly repeated 7.1–11.7u² dashes.

| scheme | total | mean | max |
|---|---|---|---|
| current / size | 5358.9 | 14.25 | 24.8 |
| centroid | 1556.3 | 3.81 | 17.8 |
| mix (1,2,1) | **996.3** | 2.71 | 6.1 |

The mix pairs the small dashes by position *and* keeps the big holed frame
surface matched by size — centroid matches a small dash to the big centered
frame (position-only mistake, max travel 17.8). A typical mix-differs case
(flip-vertical → keyboard, median of the 63): mix 1971.2 vs current 2550.7
(−22.7%), vs centroid 1921.3 (+2.6%) — mix ≈ centroid, both far better
than current.

### E2: near-tie decided by position — box-select → square-dashed-x

12 vs 13 surfaces: four ~9.6–9.7u² dashes and eight 4.9u² dashes, all
0-hole, plus B's 36.3u² frame square.

| scheme | total | mean |
|---|---|---|
| current / size | 5163.4 | 14.03 |
| centroid / all mixes | **0.0** | 0.00 |

Rank sort pairs a 9.7u² dash with the 36.3u² frame square — that is the
"odd" morph in its purest form: a dash flying across the icon to become
the frame. Position matches every dash to the identical dash in place
(travel exactly 0). 79 sample pairs are size-vs-mix disagreements on a
near-tie like this.

### E3: the hole term misfiring — vibrate → metronome

A: #0 85.1u²/1h, #1/#2 24.7u²/0h. B: #0 91.6u²/0h, #1 44.7u²/1h,
#2 7.6u²/0h.

| scheme | pairing | total |
|---|---|---|
| current | #0→#1, #1→#0, #2→#2 | 4271.5 |
| size / centroid | #0→#0, #1→#1, #2→#2 | 2564.4 |
| mix (1,1,1) / (1,2,1) | #0→#1, #1→#2, #2→#0 | 4025.5 |
| mix (1,2,0.5) / (1,2,0) | #0→#0, #1→#1, #2→#2 | 2564.4 |

At hole weight 1.0 the mix matches the 1-hole surfaces to each other
(85.1u² → 44.7u²) even though size and position both say #0→#0. Halving
the hole term fixes this exact case with no aggregate cost — the reason
the recommended weights use 0.5, not 1.0.

### E4: rank sort scrambling repeats — sun-dim → sun-medium

9 vs 9 surfaces: one 48.8u²/1h disc plus eight ~3u² rays.

| scheme | total | mean | max |
|---|---|---|---|
| current / size | 2078.7 | 10.83 | 15.8 |
| centroid / all mixes | 77.9 | 0.41 | 1.0 |

The eight identical rays are paired in discovery order by the current
scheme — every ray flies to a different ray's position. Position matches
each ray to itself. Size cannot help here: the rays are all ~equal area,
so size-only produces the same scramble as current.

## Stability: size sorting is fragile exactly where it would matter

**(i) Near-ties are everywhere.** Across the whole corpus, 585/2,410 icons
(24.3%) contain a surface pair within 5% area of each other — 2,498 such
pairs; 32.9% of multi-surface icons (1,777). A static size order has no
stable answer for a quarter of the icons: dashes, dots, bars, rays, and
twin panels are routinely near-equal in area.

**(ii) Weight flips the size order.** On 32 multi-surface icons (first 20
sample pairs), rendering at weight ±0.5 with the renderer's own capped
delta (`_offsetMaster`, caps from `master.critical`, halving fallback
exactly as `SVGIcon` does) flips the area order in **23/32 at +0.5 and
22/32 at −0.5** (0 offset failures, 0 icons without criticals). Forensics:
every flipped icon had its smallest area gap under 0.05% (median 0%),
while icons that kept their order had a median smallest gap of 32.6%, and
no flip occurred with a gap over 10%. The mechanism is exact: offsetting
grows a surface's area by ~perimeter × δ, so two near-equal-area surfaces
with different perimeters swap order (e.g. vibrate's twin 24.7u² bars).
This is the same fragility as (i), not a second one — but it means a
size-sorted model would *remap morph targets when the weight slider
moves*, which is worse than a merely arbitrary pairing.

## Recommendation: (iii) cost-based assignment, not a model sort

**Do not sort the model by size (i).** It barely changes pairings (7/102),
and where it would matter — repeated near-equal surfaces — the order is
unstable under weight (±0.5 flips it in ~70% of the multi-surface sample)
and under nothing at all (24.3% of icons have ≤5% near-ties). A static
sort bakes an arbitrary, weight-dependent order into the data.

**Do not keep holes-first (ii).** It never outright wins (0/102 pairs),
and it is the scheme that scrambles repeated elements (E2, E4: mean travel
10–14u where position achieves 0–0.4u).

**Move to a mixed-cost greedy assignment, weights (1, 2, 0.5):**
`cost = |log(areaA/areaB)| + 2·(centroid distance / 24) + 0.5·|holesA − holesB|`,
greedy lowest-cost first. Evidence: best mean travel vs current (−29.6%),
only 1 pair worse by >10% (vs 13 for pure centroid), fixes the demo pair
and E3, and beats both pure schemes by >10% in 12 pairs. Position does
the work; area breaks position ties (concentric surfaces, repeated
elements at the same spot); the light hole term keeps the current
scheme's one good instinct — preferring holed-to-holed — without letting
it override position.

**Cost to implement:** small. Replace the body of `matchSurfaces`
(`animator.js:306`, ~20 lines) with the greedy cost assignment; the
positional extras/fade-event handling, `prepareMorph`, and the model
format are untouched — no encoder or model change, no re-encode. Greedy
is O(n²) per icon pair with n ≤ ~13 surfaces, negligible next to one
`alignLoopPair` call. Hungarian assignment is the obvious later
refinement (optimal instead of greedy); it was not tested here, and the
greedy mix already captures the measured gain, so it is not required to
land this.

## Caveats

- Travel is a proxy for perceived morph quality, not a human rating; the
  examples above were chosen because the travel gaps line up with a
  visible mechanism (scrambled repeats, wrong-surface picks), but a visual
  side-by-side pass on the disagreeing pairs is still worth doing before
  landing.
- Greedy is not optimal; the 12 pairs where the mix beats both pure
  schemes by >10% show it works, not that it cannot be beaten.
- Lucide outline masters only. Phosphor/Heroicons use the same code path
  but were not sampled; the dash/ray failure mode may be more or less
  common there.
- Hole travel was computed only for the example pairs, not aggregated;
  the headline score is outer-loop travel. The hole term's weight was
  tuned on one failure case (E3) plus the aggregate — 0.5 and 0 are within
  noise of each other, so 0.5 is a judgment call to keep a small
  hole preference, not a measured optimum.
- The 72% weight-flip rate is sample-dependent (the first 20 pairs are
  heavy with twin-surface icons); the corpus-level statement is the 24.3%
  near-tie rate.

## Landed 2026-11-24

Cindy approved the mix ("Land the mixed pairing"). The change is one
function, `matchSurfaces` in `topology/animator.js` (~line 306): the
holes-desc/area-desc rank sort + positional pairing was replaced by the
greedy mixed-cost assignment implemented in `/tmp/pairing-test.js`,
weights (1, 2, 0.5), using the animator's existing `surfaceArea` (outer
minus holes) and `centroid` helpers. Return shape unchanged
(`{pairs: [[{s, i}, {s, i}], ...], extraA, extraB}`); `prepareMorph`,
`frameAt`, `alignLoopPair`, the model format, and the encoders are
untouched. The module header comment was updated to match.

Verification (all run after the change, Node on this machine):

- **Equivalence** (`/tmp/verify-landing.js`): the shipped
  `_matchSurfaces` reproduces the test script's mix (1, 2, 0.5) pairings
  on **102/102 pairs**, and the shipped travel totals are identical to
  the recorded mix (1, 2, 0.5) totals on 102/102. Aggregate vs the old
  scheme: **mean −29.6%, median −22.2%, 65 better / 1 worse by >10%** —
  exactly the write-up's mix (1, 2, 0.5) vs current row.
- **Existing QA**: `topology/qa_opt.js` **444 passed, 0 failed** (includes
  the 3 morph checks, which exercise the new matcher on heart→eye, heart
  outline→filled, home→lock). The RENDERER.md integration cases were
  also re-run v1-side (`/tmp/qa28.js`): **25 passed, 0 failed**. (The
  script counts 25 named checks covering every item in the RENDERER.md
  list; the original "28" decomposition is not recoverable from the doc.
  One check needed correcting during the run: heart→eye has no hole-death
  event — both sides have 1 hole, so they pair 1:1 and the pupil surface
  appears instead. The old matcher pairs heart→eye identically, so this
  is a doc imprecision, not a regression from the landing.)
  `topology/qa_v3.js`: **418 passed, 0 failed**.
- **Visual**: morph frame strips (t = 0, 0.25, 0.5, 0.75, 1) at
  `topology/renders/morph-mix-strips.png` (+ `.html` source) for
  sun-dim → sun-medium (rays stay in place, meanTravel 0.39),
  box-select → square-dashed-x (dashes stay in place, X appears at t=1,
  meanTravel 0.00), message-square-dashed → squares-intersect (dashes
  shift locally only, inner square appears at t=1, meanTravel 2.65), and
  heart → a-arrow-down (heart morphs into the letterform, arrow fades in
  at the end, meanTravel 7.48). No element flies across the icon in any
  strip; the demo pair still pairs the heart with the letterform.
- **Demo**: the standalone was rebuilt (`topology/build-standalone.py`)
  and saved as `topology/renderer-demo-standalone-v3.1.html` (new
  versioned name — the iOS app caches by URL). QA'd from file:// with
  headless Chromium (`topology/renders/renderer-qa/v3.1-standalone.png`).
- **Repo staging**: synced into `~/workspace/topoicon/` (animator.js,
  RENDERER.md, animator-pairing-test.md, rebuilt standalone files
  including `-v3.1.html`); staging commit amended. Not pushed —
  `cixzhang/topoicon` does not exist yet; repo creation is a separate
  blocked step.
