# Glyph model experiment

Tests the model "a glyph is a base topology, then a series of transformations and deltas" against the current pipeline, before any spec or refactor.

- `model.py`: transforms as pure functions `apply(path, params, ctx) -> path`, built on skia-pathops booleans:
  - core: weight (true offset; dots protected), fill (GR8: fill every hole; parts inside a hole become cut-outs), slash and badge (GR12), round (morphology), scale, frame (GR6);
  - plugins: wobble, inline, pixel, condensed. Each is a single function with no core change.
- `run.py --assets <dir> --sample sample.json --out <dir>`: the scoreboard, as `report.json`. It measures:
  - overlap (intersection over union of the outlines) against shipped variants, without deltas;
  - order sensitivity;
  - invariants (frame; gaps that do not close under one stroke);
  - bytes, keeping every master exactly vs keeping exact deltas only where the chain misses;
  - authoring load, build time, and plugin size in lines.
- `stills.py`: one row per glyph, one column per chain.

## Result on a production library (50 glyphs, 58 slash pairs, 35 badge pairs)

| | Current | Model (no deltas) |
|---|---|---|
| Outline weights 300–700 | 0.975 | 0.975 |
| Filled weights | 0.976 | 0.914 |
| Slash, outline / filled at 500 | exact (drawn) | 0.960 / 0.892 |
| Order: weight/slash · fill/weight · slash/fill | — | 0.958 · 0.970 · 0.703 |
| Frame invariant on slash chains | — | 59% → 100% with the frame transform last |
| Bytes, 2 / 5 weights | 57.3 / 125.3 KB | 54.1 / 102.3 KB (only if generated variants at ≥ 0.97 replace drawn masters) |
| Plugins | — | wobble 16 lines, inline 5, pixel 13, condensed 14 |

**Verdict: adopt with changes.** Adopt it as the build architecture. Fix the stage order (fill before modifiers), make the frame transform last, give each transform a gap contract, make roundness role-aware, and run a badge conventions study. Deltas replace drawn masters only if generated variants may ship instead of exact drawings.

![Lucide stills](https://github.com/cixzhang/topoicon/blob/evidence/glyph-model-lucide.png?raw=true)
