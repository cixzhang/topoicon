# Icon authoring — CLI + page

The authoring tool (EXPECTATIONS.md #20) lets people bring their own SVG
art, generates the topological data model plus draft variants, and lets a
human adjust the drafts and accept the good ones as masters. Generated
variants are **drafts until a human accepts them** (#16) — never adopted
blindly as masters.

Two halves:

- **CLI** (`topology/author.py`) — generates. Python + pathops: builds the
  model from SVG art, derives filled / duotone / size variants, recombines
  existing art into new icons.
- **Page** (`topology/author.html`) — reviews and adjusts. Open it from
  `file://` (no server, no network); all renders go through the shared
  `topology/renderer.js` (`SVGIcon`), never a fork.

## How to run the CLI

```sh
# Generate a model + draft variants from your own SVG art
.venv/bin/python topology/author.py --dir icons/ --out topology/model/my-model.json

# A single SVG (name defaults to the file stem; --name overrides it)
.venv/bin/python topology/author.py --svg icon.svg --name my-icon --out my-model.json

# Lucide icons by name (from node_modules/lucide-static/icons/)
.venv/bin/python topology/author.py --names heart home lock eye --out demo.json

# Recombined demo icons only (donor parts from Lucide, verified by the
# themeability checks) — or add --recombined-out to any run above
.venv/bin/python topology/author.py --recombined-out topology/author-demo/recombined.json
```

Every run writes the model JSON plus a sibling `.js`
(`window.TOPO_MODELS.<key>`, `--js-key`, default `authored`) that
`author.html` can load directly. Size-optimized masters (`outline-16` /
`outline-12`) ship with every run — there is no separate sizes command.
Options: `--no-filled`, `--no-duotone`, `--no-sizes`, `--no-alternates`
(skip the 2-hole fill-strategy alternates), `--lucide-dir`.

Per icon the CLI generates: the outline master (decomposed + encoded from
your art, critical values computed fresh), a draft **filled** variant
(fill generator, `fill_generate_cutfix.py`, baseline strategy, per-surface
decisions recorded; `filled_alternates` with CUT / FILL_ONE / FILL_BOTH
where the icon has a 2-hole surface), a draft **duotone** variant
(hole-wash, default k1_largest — the largest hole washed), and draft
**outline-16 / outline-12** size masters (compensated-collapse opsz
derivation). Per-icon notes (omission reasons, collapse lists) print to
stdout and are stored on the icon as `notes`. The CLI is sequential
(~30–50s for 7 icons) — fine at demo scale, would want workers for a
full set.

Then load the resulting model JSON in `author.html` (file picker, or drop
it in as the demo output — see "Demo icons" below).

## What the page adjusts

All adjustments are live (re-rendered through `SVGIcon`) and land in the
model only when you **export** (Download adjusted model JSON). The export
contains masters + accepted variants + remaining drafts, with all
adjustments applied; every variant carries an explicit `draft` flag.

| Adjustment | What changes in the model |
|---|---|
| Per-hole wash toggles (duotone card) | Flips bits in the duotone variant's `holes[]`, indexed by the flat hole order of the base master (surfaces in order, holes within each surface in order — the order the renderer reads). |
| Fill strategy (filled card, CUT / FILL_ONE / FILL_BOTH) | Replaces the filled variant's `surfaces`/`critical` with the chosen alternate's geometry and records `fill_strategy`. The `filled_alternates` map is kept intact. **Per icon, not per surface** — one strategy applies to all of the icon's 2-hole surfaces at once. |
| Weight / size sliders (stage) | Preview only. Weight and size are `SVGIcon` render props, not stored. |
| Size-variant comparison (outline-16 / outline-12 cards) | No adjustment — the optimized master is shown beside the plain scaled outline at the target size so the author can judge it before accepting. |
| Accept as master (per draft variant) | Sets `draft: false` and records `accepted: true` + `accepted_at` (ISO timestamp). Accepted variants keep their `filled_alternates` data. |

The page also shows a derivation note per variant, reading whatever fields
the model carries (wash class/rule, surface/hole counts, critical caps,
size-collapse reports) and surfacing unknown fields instead of dropping
them, so new CLI fields show up without a page change.

## The draft → master flow

1. CLI generates the model. Every variant carries `draft: true/false`:
   authored outline masters are `false`; every generated variant (filled,
   duotone, size masters, recombined icons) is `true`.
2. The author loads the model in the page, reviews each draft against the
   original art (outline master, shown beside every draft), and adjusts
   wash bits / fill strategy as needed.
3. The author clicks **Accept as master** on the drafts that are good.
   Accepting is the only way a draft becomes a master.
4. Export downloads the adjusted model. Drafts that were not accepted stay
   drafts in the export — re-run the CLI or re-review them later.

Models loaded without `draft` flags (e.g. the pre-CLI sample model) are
treated as: `outline` = master, everything else = draft. Export writes
explicit flags for every variant.

## Known gaps

- **Fill strategy is per icon, not per surface.** An icon with several
  2-hole surfaces gets one strategy for all of them. Per-surface
  strategies (what #20 originally sketched) are not supported by the
  model or the page yet.
- **Generators run in the CLI only.** The page previews recombined icons
  and size variants that are already in the loaded model, and shows the
  copyable CLI commands to run the generators — it does not run them
  (they need pathops booleans, which the browser doesn't have).
- **No geometry editing.** The page cannot move points, edit loops, or
  re-run a derivation. Bad geometry goes back to the CLI (or the source
  art) for a new draft.
- **No wash-geometry editing.** `wash_geometry` (plate/closure modes)
  renders but cannot be edited here — only the per-hole wash bits.
- **Strategy swap assumes the shipped filled geometry is one of the
  alternates.** Picking a strategy replaces `filled.surfaces` with the
  chosen alternate's geometry. If the CLI ever ships filled geometry that
  matches no alternate, switching strategies loses it (the alternates
  themselves are always kept).
- **Size-master recipe limits.** `compensated_delta` is a 16px derivation;
  at 12px the CLI reuses it under a target-size visibility cap plus a
  post-check that falls back to collapse-only if the offset introduces
  deaths (that's why eye's and heart-sparkle's outline-12 are
  uncompensated copies). A size-parameterized compensation doesn't exist
  in `weight_comp.py`. Gap/notch deaths can't be removed by contour
  deletion — they're recorded as uncollapsible (or moot when their island
  collapsed). No demo icon had a hole death at 16/12, so hole-collapse is
  exercised only via islands (sun-cloud-12).
- **Recombiner limits.** It recombines only — box placements are
  hand-specified specs, and it verifies a layout (separation check +
  themeability verifier) but can't fix a bad one or search for a good
  one. The binding constraint is the 16px island floor: a sub-50% part
  survives only at scale ≥ 1.46/ink-width, so two big parts generally
  can't both fit in 24u (key-heart was dropped as infeasible).

## Demo icons

Built by:

```sh
.venv/bin/python topology/author.py --names heart home lock eye \
    --out topology/author-demo/authored-demo.json \
    --recombined-out topology/author-demo/recombined.json
```

- **Four demo icons** (`topology/author-demo/authored-demo.json`,
  `window.TOPO_MODELS.authored`). Every icon got all five variants
  (outline + filled + duotone + outline-16 + outline-12):
  - **heart** — single-hole donut: filled is a plain FILL, no alternates;
    duotone washes its only hole; both size masters take the full δ=0.5.
  - **home** — the 2-hole showcase: filled is a CUT (narrow bridge) with
    all three alternates (FILL_ONE XOR 74.8u², FILL_BOTH 48.3u² from the
    default); duotone washes the big body hole (151u² of 2).
  - **lock** — 2-hole CUT with all three alternates (FILL_ONE 87.7,
    FILL_BOTH 37.1); duotone washes the body void (143u²), keeping the
    shackle void — the §14 P4 outcome.
  - **eye** — island inversion: filled is FILL + ISLAND_HOLE (the pupil
    inverts to a dot); no alternates (two 1-hole surfaces). Duotone
    default k1_largest washes the big eye hole — the *designed* wash in
    the sample model is the pupil (smallest), so this is the icon that
    shows the default is a draft choice, not the designed one. Size
    masters are vis-bound (δ=0.24 at 16px; outline-12 uncompensated,
    varies=false).
- **Recombined icons** (`topology/author-demo/recombined.json`,
  `window.TOPO_MODELS.recombined`; merged into the page's built-ins).
  All three pass the verifier (parts separate, weight-full
  δ_max ≥ 0.5u, opsz-clean at 16px):
  - **night-star** — moon surface 0 @0.65 + sparkles surface 2 (solid
    6×6 sparkle) @1.0. δ_max 2.623u.
  - **heart-sparkle** — heart surface 0 @0.70 + sparkles surface 1
    (outline sparkle) @1.0. δ_max 0.998u.
  - **sun-cloud** — cloud surface 0 @0.66 + sun disc @0.80 + sun ray
    @0.875. δ_max 0.806u. Its outline-12 collapses both islands (sun
    disc + ray die at 12px) — the only demo of island collapse.
- The page prefers `author-demo.js` / `recombined.js` (loaded via
  `<script>` tags) whenever they load, and otherwise falls back to the
  `EMBEDDED_EXAMPLES` block in `author.html`, which carries the same
  merged demo output (7 icons). Refresh it after regenerating the demo
  with `.venv/bin/python topology/embed_demo.py` (`--check` verifies it
  is current without rewriting). The embedded copy exists because the
  sandbox filesystem intermittently reports `author-demo.js` as missing
  to the file:// loader even while the file is present — the embedded
  block is immune to that flake.

## QA

Headless-Chromium screenshots (desktop 1280px, mobile 390px) live in
`topology/renders/author-qa/`. Two passes:

- **Fixture pass** (`desktop-*.png`, `mobile-*.png`, `qa-model.json`,
  `qa-export.json`) — the page built against a synthesized fixture
  (alternates and size variants from real sample-model geometry; the
  "optimized" size masters in the fixture are copies of the outline
  master, so they exercise the UI, not a real derivation).
- **Integration pass** (`int-*.png`, `int-export.json`) — the page
  against the real demo output (7 icons, embedded): wash toggle flips
  the stage render, FILL_BOTH swaps filled geometry to 0 holes, accept
  flips the badge and export carries `accepted: true` + timestamp,
  sun-cloud-12 shows the formatted island-collapse note, mobile
  overflow 0px. The exported model round-trips through `renderer.js`:
  35/35 icon×variant renders pass at weight 0/size 24 and at weight
  0.25/size 16, 0 warnings. Re-run with the Playwright scripts at
  `/tmp/pw-qa/qa.js` (fixture) and `/tmp/pw-qa/qa-integration.js`
  (integration), or any equivalent file:// screenshot pass. The only
  console noise is the expected 404 for `author-demo.js` on this VM
  (filesystem flake — see "Demo icons"); the embedded fallback covers
  it.
