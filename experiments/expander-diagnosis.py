#!/usr/bin/env python3
"""Diagnose WHY weight masters are point-incompatible, to size the
topology-stable stroke expander (FINDINGS.md §3, next step 1).

For a seeded 200-icon sample, converts each icon at stroke widths
1.5 / 2 / 3 (union=False, same as the variable masters), canonicalizes
to TTGlyphs, and classifies each icon's failure mode:

  - compatible: same contour count, point count and endPts at all widths
  - contour-change: contour count differs across widths (a contour is
    gained/lost, e.g. `can` gains one at width 3) — needs topology
    handling, not just fixed subdivision
  - point-change: same contour count, different point counts — the
    arc-subdivision hypothesis: Skia subdivides round join/cap arcs
    with error-adaptive tolerances, so segment counts vary with radius.
    A fixed-subdivision expander should fix exactly this class.
  - flag-change: same contours and points, different on/off flags or
    endPts — canonicalization residue (expected ~0).

Usage: .venv/bin/python experiments/expander-diagnosis.py [--n 200]
Writes experiments/expander-diagnosis.json
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from build_font import paths_to_glyph
from compile import LUCIDE_DIR, convert_set, list_icons

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def glyph_sig(g):
    """(contour count, points per contour, flag tuple) for a TTGlyph."""
    ends = list(g.endPtsOfContours)
    counts, start = [], 0
    for end in ends:
        counts.append(end - start + 1)
        start = end + 1
    return (g.numberOfContours, tuple(counts), tuple(g.flags), tuple(ends))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    names = list_icons(LUCIDE_DIR)
    sample = sorted(random.Random(args.seed).sample(names, args.n))

    def convert(params):
        glyphs, _w, failed, _d = convert_set(
            [os.path.join(LUCIDE_DIR, n + ".svg") for n in sample],
            params, workers=4, union=False)
        return {n: paths_to_glyph(ps, canonicalize=True)
                for n, ps in glyphs.items()}

    masters = {}
    for w, label in ((1.5, "light"), (2, "default"), (3, "bold")):
        print(f"converting width {w} ({label})...")
        masters[label] = convert(
            {"stroke_width": w, "linejoin": "round", "linecap": "round"})

    common = sorted(set(masters["light"]) & set(masters["default"])
                    & set(masters["bold"]))
    print(f"{len(common)}/{len(sample)} icons in all three masters")
    classes = {"compatible": [], "contour-change": [],
               "point-change": [], "flag-change": []}
    detail = {}
    for n in common:
        sigs = {k: glyph_sig(masters[k][n]) for k in masters}
        d, l, b = sigs["default"], sigs["light"], sigs["bold"]
        if l == d == b:
            classes["compatible"].append(n)
            mode = "compatible"
        elif l[0] != d[0] or b[0] != d[0]:
            classes["contour-change"].append(n)
            mode = "contour-change"
        elif l[1] != d[1] or b[1] != d[1]:
            classes["point-change"].append(n)
            mode = "point-change"
        else:
            classes["flag-change"].append(n)
            mode = "flag-change"
        detail[n] = {"mode": mode,
                     "contours": {k: v[0] for k, v in sigs.items()},
                     "points": {k: sum(v[1]) for k, v in sigs.items()}}
    counts = {k: len(v) for k, v in classes.items()}
    print(counts)
    print("point-change share of incompatibles:",
          round(counts["point-change"] / max(1, len(common) - counts["compatible"]), 3))
    out = {"sample_size": len(common), "seed": args.seed,
           "counts": counts, "classes": classes, "detail": detail}
    path = os.path.join(ROOT, "experiments", "expander-diagnosis.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
