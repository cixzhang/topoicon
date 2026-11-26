# Icon design glossary

This vocabulary is shared by designers, engineers and the generator. Each term comes from an established source and is mapped to the rule (GR) and parameter that controls it, and to the role that `topology/roles.js` detects. When sources disagree, the most widely used term comes first and the synonyms follow it.

Pictures come from `node scripts/build-glossary-pictures.js`, which draws the classifier's output over Lucide icons.

## Sources

- **Type design.** These are the oldest and most exact terms. Sources: the OpenType specification (`opsz`, `wght` axes; hinting) at https://learn.microsoft.com/typography/opentype/spec/; *Designing Type*, Karen Cheng (stems, counters, apertures, terminals, overshoot); the Glyphs handbook at https://glyphsapp.com/learn (ink traps, sidebearings).
- **Material Design icons.** Keyline shapes, live area and padding, stroke weight, corner radius and optical alignment: https://m3.material.io/styles/icons/designing-icons. Material Symbols axes FILL, wght, GRAD and opsz: https://developers.google.com/fonts/docs/material_symbols.
- **Apple SF Symbols.** Weights and scales matched to the system text, rendering modes, variable values, layers, and custom-symbol template margins: https://developer.apple.com/design/human-interface-guidelines/sf-symbols.
- **IBM Carbon and Microsoft Fluent.** The pixel grid and pixel-perfect sizes (16, 20, 24, 32): https://carbondesignsystem.com/elements/icons/design/ and https://fluent2.microsoft.design/iconography.
- **A production icon library's own terms.** Construction roles named by colour in its weight generator: grow, protected, knockout (GR3).

## Structure

| Term (synonyms) | What it is | Source | Rule · parameter | Detected as |
|---|---|---|---|---|
| **Stem** (stroke, bar) | A straight stroke of the drawing, measured across its thickness. | type design | GR4/GR5 weight: `stroke = k × stem(weight) × text px × f(size)` | `stems[]` (length, thickness, orientation) |
| **Terminal** (stroke end; its shape is the **cap**: round, square/butt) | Where an open stroke ends. Terminals keep their cap style at every weight. | type design; Material ("stroke terminals") | GR10 (round/sharp), GR12 cut ends | `terminals[]` (`cap`) |
| **Join** (inside corner, crotch) | Where two strokes meet, with a concave corner on the outline. | type design | GR10 corners | `corners[]` with `kind: 'concave'` |
| **Corner** (outside corner) and **corner radius** | A convex turn of the outline and how round it is. | Material | GR10 `--icon-roundness` | `corners[]` with `kind: 'convex'` |
| **Counter** (enclosed counter, hole) | Closed negative space inside a shape: the inside of an `o`, the screen of a phone. It keeps a minimum width. | type design | GR7 (gaps and counters stay open) | `counters[]` (`area`, `minWidth`) |
| **Aperture** (open counter, gap) | A near-closed opening between parts or ends: the opening of a `c`, the gap in a broken ring. | type design | GR7, GR12 knockout gap | `apertures[]` (`width`) |
| **Dot** (detail dot, tittle) | A small, compact part that keeps its size at every weight (a period, a status dot). | type design; production library "protected" | GR4 protected dots (`DOT_MAX ≈ 2.2 × stroke`, width ≥ 0.7 × diameter) | `role: 'dot'` |

| | | |
|---|---|---|
| ![stem](glossary/stem.svg) **stems** (house) | ![terminal](glossary/terminal.svg) **terminals**, red = round cap (link) | ![join](glossary/join-corner.svg) **join** (green) and corners (check) |
| ![counter](glossary/counter.svg) **counter** (mail) | ![aperture](glossary/aperture.svg) **aperture** (lock-open) | ![dot](glossary/dot.svg) **dot** (info) |

## Frame and keyline

| Term (synonyms) | What it is | Source | Rule · parameter | Detected as |
|---|---|---|---|---|
| **Live area** (content area, trim area) and **padding** | The part of the frame the drawing may use, and the empty margin around it. | Material | GR6 containment (safe area = live area; padding = `safeMargin`); GR14 small-size live area | `liveArea.bounds`, `liveArea.padding` |
| **Keyline shapes** (circle, square, portrait, landscape) | Reference shapes that give icons of different shapes the same visual size. | Material | GR14: the keyline decides how the live area grows at small sizes | `keyline` |
| **Overshoot** | Round shapes extend a little past flat ones so that both look the same size. | type design; Material keylines | keyline rule: a circle extends about 0.4u past a square at 24px | from `keyline` and bounds |
| **Optical alignment** (optical centring) | Placing a shape by its visual weight, not its box (a play triangle shifts right). | Material | GR6 / GR14 placement | — |
| **Template margins** | The padding a custom-symbol template reserves around the drawing. | SF Symbols | exporters (SF Symbol templates) | — |

| | | |
|---|---|---|
| ![live area](glossary/live-area.svg) **live area** (smartphone) | ![keyline circle](glossary/keyline-circle.svg) **circle keyline** | ![keyline landscape](glossary/keyline-landscape.svg) **landscape keyline** (battery) |

## Weight and size

| Term (synonyms) | What it is | Source | Rule · parameter |
|---|---|---|---|
| **Stroke weight** vs **visual weight** | Stroke weight is the drawn thickness; visual weight is how dark the icon looks, which also depends on size, density and counters. | Material; type design | GR5 (`k`, size curve `f`) |
| **Weight axis** (`wght`) | A continuous range of stroke weights matched to text weights. | OpenType; Material Symbols; SF Symbols weights | GR4/GR5 |
| **Grade** (`GRAD`) | A small weight change that keeps the same width, for contrast or dark mode. | Material Symbols | GR5 `k` per theme |
| **Optical size** (`opsz`, scale) | Drawing changes for a size: heavier strokes, simpler detail, less padding at small sizes. | OpenType; Material Symbols; SF Symbols scales | GR9, GR14 |
| **Stroke contrast** | Thick-thin variation inside one drawing. Icons are usually monoline (no contrast). | type design | GR5 (one stroke per weight) |
| **Pixel grid**, **pixel snapping** (hinting, grid fitting) | Aligning edges to whole pixels at a target size so that they render crisp. | Carbon; Fluent; OpenType hinting | GR6 pixel precision (edges on the pixel grid, no slivers); GR9 grid fit; GR12 pixel clamp; GR16 pixel grid (pixel-art style) |
| **Ink trap** | A notch cut into a join so that ink does not fill it in at small sizes. | type design | not generated (flag) |

## Variants and colour

| Term (synonyms) | What it is | Source | Rule · parameter |
|---|---|---|---|
| **Fill** (`FILL`, outline vs filled) | The filled variant of a glyph. | Material Symbols | GR8 filled from outline |
| **Rendering modes**: monochrome, hierarchical, palette, multicolour (duotone) | Painting parts in one colour, in tints of one colour, in several theme colours, or in fixed colours. | SF Symbols | GR13 colour roles (`--icon-secondary`) |
| **Layers** | Parts of a symbol that take different colours or animate separately. | SF Symbols | GR13 roles; GR11 frame animation |
| **Variable value** (value axis) | A 0–1 value that fills parts progressively (signal bars, volume, battery). | SF Symbols | GR15 value axes (`--icon-level`) |
| **Knockout** (cut-out, gap) | Ink removed so that an overlay (slash, badge) reads as separate. In a filled glyph, a knockout also draws the strokes (calendar grid, the check in a disc). | production library "knockout"; SF Symbols slash | GR12 (gap = stroke); GR5 filled mode (knockouts widen with weight) |
| **Grow / protected** | Parts that gain weight vs parts that never change (logos, dots). | production library | GR3, GR4 |

## Where to look in the code

- Roles: `topology/roles.js` (`TopoRoles.classify(master)`), tests `test/rules/roles.test.js`.
- Rules: `docs/specs/generation-rules.md` (GR1–GR15 and the Iconographic roles section).
