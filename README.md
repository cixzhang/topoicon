# Lucide font-icon compiler (prototype)

Compiles Lucide outline icons + the community fill/duotone variants
(lucide-extended) into **themeable icon fonts** with progressive loading.

Design expectations are kept as a running list in `EXPECTATIONS.md` —
what the system must do, per Cindy, with each item's status.

## What it builds

| Artifact | Description |
|---|---|
| `dist/LucideOutline.woff2` (+`.ttf`) | 2,410 outline icons, PUA codepoints |
| `dist/LucideFilled.woff2` (+`.ttf`) | 1,810 filled icons, **same codepoints** as outline |
| `dist/LucideVariable-Variable.woff2` (+`.ttf`) | Variable-weight outline font, `wght` 300–700 |
| `dist/LucideDuotone-Preview.woff2` (+`.ttf`) | COLRv1 duotone preview (10 icons, 2-tone palette) |
| `dist/lucide.css` | `@font-face` + per-icon classes + `--icon-family` / `--icon-weight` theme tokens |
| `dist/LucideOutlineSharp.woff2` (+`.ttf`) | 2,408 sharp (miter/butt) icons, **same codepoints** as outline — radius as a static font |
| `dist/lucide-sharp.css` | `@font-face` for LucideOutlineSharp (`--icon-family` swap) |
| `dist/codepoints.json` | name → PUA codepoint map (shared across fonts) |
| `dist/lucide-icons.d.ts` | `LucideIconName` union + `LUCIDE_CODEPOINTS` |
| `dist/subset/` | 20-icon subset examples + unicode-range sliced fonts + CSS |
| `dist/demo.html` | Source SVG vs font glyph comparison (rendered, see below) |
| `dist/themeability.json` + `dist/themeability-summary.md` | Per-icon, per-axis themeability report for the full Lucide set (see `GENERATION.md`) |
| `generated/icons/*.svg` | Five novel icons in Lucide style (kite, lantern, windmill, mushroom, ufo) — all weight-full |
| `generated/fonts/` | Font proof for the generated icons: static, sharp, variable wght (300–700), variable FILL (0–1) |
| `generated/renders/` | Chromium screenshots: showcase, variable weight, variable FILL |

## The themeable part

Outline and filled fonts share codepoints, so switching style is a
font-family swap driven by a CSS custom property:

```css
:root { --icon-family: 'LucideOutline'; --icon-weight: 400; }
.lucide { font-family: var(--icon-family); font-weight: var(--icon-weight); }
```

Weight is a variable `wght` axis on the outline font (300 light / 400
regular / 700 bold, interpolated in between). Duotone is a COLRv1 font
whose two tones are palette entries, re-themed with
`@font-palette-values`. See `FINDINGS.md` for what worked per axis and
the measured compatibility rates.

## Measured results (full set)

- **Fill/outline:** 2,410 outline + 1,810 filled, 0 failures, shared
  codepoints. A variable FILL axis is impossible from these sources
  (outline heart = 2-contour ring, filled heart = 1-contour solid).
- **Weight:** variable `wght` 300–700; **1,271/2,410 glyphs (52.7%)**
  interpolate, the rest are frozen at the default weight (frozen:
  876 light / 687 bold). First attempt was 57/2,410 (2.4%) — see
  FINDINGS.md §3 for the three compat-breakers and fixes.
- **Radius:** round vs miter/butt masters are 102/2,410 (4.2%)
  compatible — radius is a static build-time choice, not a variable
  axis. Built as `LucideOutlineSharp` (2,408 glyphs, 130,876 B woff2,
  `src/compile.py sharp`): same codepoints as LucideOutline, so radius
  is a font-family theme swap like fill. Two icons are absent —
  `signal-zero` and `wifi-zero` are single dots drawn as zero-length
  lines with round caps, which expand to nothing under butt caps.
  Codepoints are assigned from the full outline name list, never the
  converted subset — reassigning from the reduced set silently shifts
  every later icon's codepoint out of alignment (caught during this
  build: the first attempt misaligned everything after `signal-zero`).
- **Duo-tone:** COLRv1 + `font-palette` verified on a 10-icon preview
  (both tones re-themed via CSS).
- **Themeability (full set, `src/compile.py themeability`):** weight
  full 1,271 (52.7%) / partial 715 / none 424; radius full **0** (the
  102 point-compatible icons are all geometrically identical no-ops);
  fill full **0** (1,608 contour-change, dominantly ring-vs-solid);
  duo-tone full 1,602 (66.5%). See `GENERATION.md` §2.
- **Generated icons (kite, lantern, windmill, mushroom, ufo):** all
  five weight-full, verified by the themeability report as verifier
  in a generate → check → repair loop. A variable **FILL** axis works
  for them: the fill master is derived from the outline glyph by
  collapsing hole contours toward their centroids (shared masters,
  no redraw) — 5/5 compatible, renders cleanly at FILL 0/0.5/1. See
  `GENERATION.md` §5.
- **Optical size (`opsz`, `generated/build_opsz.py`,
  `generated/weight_comp.py`):** a fifth axis — the small master
  collapses sub-1.5u details toward their centroids (the FILL trick
  generalized) **and thickens strokes** (weight compensation: 2u → 3u
  at 16px, capped per icon so no surviving detail dies — Lucide:
  **820/2,410 (34.0%) fully compensated, 1,969 (81.7%) meaningfully**,
  0 additional 16px deaths set-wide). Lucide is **2,378/2,410 (98.7%)
  opsz-full at 16px**; 42 details die set-wide (gaps 31, holes 11,
  islands 0) — gaps die first, `-off` icons dominate (17/32 partial).
  A 2-axis **opsz × wght** font builds and verifies (bullseye-14
  varies on both; holes ≤ 1.0u freeze on wght), including a
  compensated 2-axis variant. `font-optical-sizing: auto` works in
  Chrome — no manual opsz setting needed. Gaps are not collapsible
  (the hard limit). See `GENERATION.md` §9, `FINDINGS.md` §11.
- **Sizes (woff2):** outline 156 KB, filled 124 KB, variable 302 KB,
  20-icon subset **1.9 KB** (1.2% of full).
- **Topological representation (`TOPOLOGY.md`, `src/topology.py`):**
  every icon as a set of exclusive surfaces with holes — **2,410/2,410
  outline icons decompose cleanly, 0 failures**, reconstruction XOR
  0.0. 6,071 surfaces (mean 2.52/icon); 0-hole 63.6%, 1-hole (donut)
  25.1%. The donut is canonical for closed single-loop shapes (66 of
  111 one-shape icons) but not the dominant form. Fill vs outline is
  a derivation (each boundary loop outlines to a donut, 1→n), not a
  transformation — the format stores one canonical structure and
  derives the other. Includes an interactive morph/transition demo
  (`topology/demo.html`), opsz/weight rules derived from structure,
  and measured size/perf. **§14 tests the fill rules** (islands→holes
  99.0%, hole loss 93.0%) and builds a generator from them: 520/1,810
  generated filled icons match their masters exactly, 1,179 match in
  structure — browse the deltas in `topology/fill-compare.html`.

## How to run

```bash
npm install          # lucide-static, lucide-extended-static, fantasticon
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python src/compile.py static    # outline + filled fonts + CSS/JSON/TS
.venv/bin/python src/compile.py variable  # variable wght font + axis compat reports
.venv/bin/python src/compile.py subset    # subset examples + unicode-range slices
.venv/bin/python src/compile.py demo      # dist/demo.html
.venv/bin/python src/compile.py themeability  # per-icon per-axis report -> dist/themeability.json + dist/themeability-summary.md
# any icon set: --outline-dir DIR [--filled-dir DIR] [--duotone-dir DIR]
#               [--filled-suffix SUF] [--duotone-suffix SUF] [--out DIR]
```

Generated icons (measured style profile → primitive composition →
themeability-verified; see `GENERATION.md`):

```bash
.venv/bin/python generated/profile_style.py  # measure style profile -> generated/style-profile.json
.venv/bin/python generated/generate.py       # build 5 icons -> generated/icons/ + verification.json
.venv/bin/python generated/build_proof.py --render  # fonts + FILL experiment + Chromium screenshots
```

Duotone preview (nanoemoji; needs `ninja` on PATH — the `ninja` pip
package ships one in `.venv/bin`):

```bash
.venv/bin/pip install nanoemoji
# rewrite currentColor -> two palette colors, name files by codepoint, then:
PATH="$PWD/.venv/bin:$PATH" .venv/bin/nanoemoji \
  --color_format=glyf_colr_1 --family=LucideDuotone \
  --upem=1000 --width=1000 --ascender=1000 --descender=0 \
  --output_file="$PWD/dist/LucideDuotone-Preview.ttf" svg/*.svg
# (see experiments/duotone/ for the exact prep used for the preview)
```

## Pipeline

```
SVG sources → classify (stroke/fill/both per shape) → picosvg stroke expansion
  → pathops outlines (+ optional contour offsetting for path weight)
  → [union for static fonts | raw paths for variable masters]
  → fontTools FontBuilder (UPM 1000, advance 1000, PUA from U+E000)
  → TTF → WOFF2 (+ varLib for the variable font, pyftsubset for subsets)
```

Key files: `src/classify.py` (stroke/fill classification),
`src/convert.py` (SVG → filled outlines, stroke expansion, offsetting),
`src/build_font.py` (outlines → TTF/WOFF2, implied-on-curve
canonicalization), `src/variable.py` (compat checks, varLib build),
`src/emit.py` (CSS/JSON/TS), `src/compile.py` (CLI).

## Tests

```bash
npm test   # Node 18+: decoder, renderer and animator contracts on the shipped models
```

## Verification

Every font in `dist/` was rendered in headless Chromium and visually
checked against the source SVGs:

- `experiments/demo-full.png` — 12-icon showcase (SVG vs font, outline
  and filled) + 56-icon outline spread + 24-icon filled spread.
- `experiments/variable-render.png` — variable font at wght 300 / 400 /
  550 (interpolated) / 700; varying glyphs interpolate cleanly, frozen
  glyphs stay at default, default instance matches the static font.
- `experiments/duotone/render.png` — COLRv1 duotone, default palette and
  a `font-palette` override.
- `experiments/subset-test.png` — 20-icon subsets render; a codepoint
  outside the subset renders blank.
- `generated/renders/generated-showcase.png` — the five generated
  icons: source SVG vs round font vs sharp font, all matching.
- `generated/renders/generated-weight.png` — generated icons at wght
  300 / 400 / 550 (interpolated) / 700; all five interpolate cleanly.
- `generated/renders/generated-fill.png` — generated icons at FILL
  0 / 0.5 / 1; the outline→filled morph works for all five.

## Licenses

- Lucide icons (`lucide-static`): **ISC** — © Lucide contributors.
- lucide-extended icons: **ISC** — © Applifted + Lucide (derived from
  Lucide 1.73.0; note the version skew vs lucide-static 1.77.0).
- fantasticon: MIT. fontTools, picosvg, nanoemoji: Apache-2.0 / MIT —
  see their packages. This compiler's own code is a local prototype,
  not published.
