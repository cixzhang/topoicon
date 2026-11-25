#!/usr/bin/env python3
"""Measure a variable font's vertical stem per weight (GR5 input).

  python3 scripts/measure_stems.py <font.ttf|woff2> [--weights 300,400,...] [--glyph H]

Prints JSON {weight: stem as a fraction of the em}. The stem is the width
of the glyph's first vertical stem at a quarter of its height (below an H
crossbar). Weights outside the font's wght range are clamped by the font.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
import pathops
from topology import flatten_contour


def stem(font, glyph):
    p = pathops.Path()
    font.getGlyphSet()[font.getBestCmap()[ord(glyph)]].draw(p.getPen())
    p = pathops.simplify(p, fix_winding=True)
    x0, y0, x1, y1 = p.bounds
    y = y0 + 0.25 * (y1 - y0)
    xs = []
    for c in p.contours:
        poly = flatten_contour(c)
        for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
            if (ay <= y) != (by <= y):
                xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
    xs.sort()
    return xs[1] - xs[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('font')
    ap.add_argument('--weights', default='100,200,300,400,500,600,700,800,900')
    ap.add_argument('--glyph', default='H')
    a = ap.parse_args()
    base = TTFont(a.font)
    axes = {ax.axisTag: ax for ax in base['fvar'].axes}
    upm = base['head'].unitsPerEm
    out = {}
    for w in (int(x) for x in a.weights.split(',')):
        ax = axes['wght']
        if not ax.minValue <= w <= ax.maxValue:
            continue
        loc = {t: x.defaultValue for t, x in axes.items()}
        loc['wght'] = w
        inst = instancer.instantiateVariableFont(TTFont(a.font), loc)
        out[w] = round(stem(inst, a.glyph) / upm, 5)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
