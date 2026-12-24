# TopoIcon axes playground

A page with sliders for size, weight, corners, line ends and pixel grid, over about 100 icons each from Lucide, Heroicons and
Phosphor. It is built with Astryx components. This folder also holds the prototypes behind it.

| Path | What it is |
|---|---|
| `src/roundness.ts` | Corner and line-end morph on outline loops |
| `src/graph.ts` | Stroke graph (centrelines, ends, bends, junctions) worked out from an outline |
| `src/freeform.ts`, `src/formula.ts`, `src/presets.ts` | Freeform morphs: formulas over the stroke graph, with ten presets |
| `src/duo-rule.cjs` | Rule that picks which enclosed areas take the second colour |
| `src/engine.ts` | Puts the axes together. Weight, size, fill, colour roles and pixels come from Astryx lab |
| `src/pre.ts`, `build.mjs` | Work out the graph and per-icon data once, then bundle |
| `page.tsx` | The page |
| `data/` | Heroicons and Phosphor models cut from `topology/model/`, and the script that cuts them |
| `checks/` | Stress, concentric corners, and a picture of every library |
| `duotone-study/` | Measurements of which areas designers shade |

## Run it

```
cd experiments/playground && npm install
export ASTRYX=/path/to/astryx     # a checkout of meta/astryx; the default is a sibling of this repo
npm run graph                     # about 35 s; `npm run build` reuses the result
npm run check                     # about a minute
```

To get the page as one HTML file, run this in a project with `@astryxdesign/core`, `cli`, `theme-neutral` and `@stylexjs/stylex`
installed, with `page.tsx` and `dist/` copied in and `engine.d.ts` copied to `dist/engine.d.ts`:

```
npx astryx experimental export page.tsx --out page.html --title "TopoIcon axes playground"
```

## Rules in the corner morph

- One centreline radius per stroke corner sets both edges.
- Softening keeps corners concentric: corners that share a centre all change by the same amount, and stop together when one runs
  out of room.
- Corners that turn 100 degrees or less can go fully sharp. Narrower points grow at most 1 unit. Nothing leaves the 24 unit frame.
- An icon that would lose a part or a hole stops at its sharpest safe setting.

## Freeform morphs

Every outline point belongs to the nearest point of the centreline. Four formulas say what happens there: stroke width, a clear line
inside the stroke, and movement across and down. For example, Stencil is `width = branch < half + min(3 * amount, len / 4) ? 0 : 1`.
Formulas are parsed, never run as code. `VARIABLES` in `src/freeform.ts` lists the names they can use.
`node checks/morphs.mjs out.png` draws every preset and builds each one on every icon.

## Results

| | Lucide | Heroicons | Phosphor |
|---|---|---|---|
| Icons | 81 | 103 | 102 |
| Clean stroke graph (outline) | 81 | 102 | 101 |
| Corner groups off centre when softened | 0 of 233 | 0 of 359 | 0 of 345 |
| Filled by morph, overlap 0.97 or better | 48 of 67 | 59 of 103 | 64 of 102 |
| Icons whose sharpness is limited | 0 | 5 | 2 |
| Duotone rule equals the drawn choice | 52 of 62 | no artwork | 69 of 88 |

Known gaps:

- At weights 100 and 900 some icons gain or lose a gap, most often in Heroicons.
- Corners that match as drawn can soften by different amounts when one side has less room.
- `square-3-stack-3d` (Heroicons) and `gear` (Phosphor) have no clean graph.
- The fill can close a gap between two line ends, as in `user-plus`. It cannot leave clear space around a badge, so `house-plus` and
  `mail-check` still need the drawn fill.
- Stencil, Dashes and Draw on can leave small specks where many lines meet, as in `globe`.

## Duotone: what the study found

Measured on icons with two or more enclosed areas: 811 in Lucide and 666 in Phosphor.

- No simple rule matches the artwork. "Largest area" is exact on 39% (Lucide) and 37% (Phosphor).
- `duo-rule.cjs` reaches 46% and 49%. It decides equal areas together, picks one per object, and leaves marks drawn on top plain.
- A random forest on 20 shape measurements, tested on icon families it had not seen, reaches 54% and 43%.
- For 101 icons with the same name and number of areas in both sets, the two sets shade the same areas on 61.

So the shaded area is mostly a style choice. Use one rule for the whole set, and let a designer override single icons.
