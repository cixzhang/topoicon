import sys, os, random
sys.path.insert(0, 'src')
from convert import convert_svg
from build_font import union_paths, paths_to_glyph
from variable import glyphs_compatible, compat_report

LUCIDE_DIR = 'node_modules/lucide-static/icons'

def glyphs_for(names, params, use_union):
    out = {}
    for n in names:
        r = convert_svg(open(os.path.join(LUCIDE_DIR, n + '.svg')).read(), **params)
        if use_union:
            u, _ = union_paths(r['paths'])
            paths = [u] if u is not None else r['paths']
        else:
            paths = r['paths']
        out[n] = paths_to_glyph(paths)
    return out

def struct(g):
    return (g.numberOfContours, list(g.endPtsOfContours), list(g.flags))

# 1. heart deep-dive
for use_union in (True, False):
    gs = {}
    for w in (1.5, 2, 3):
        gs[w] = glyphs_for(['heart'], {'stroke_width': w, 'linejoin': 'round', 'linecap': 'round'}, use_union)['heart']
    print(f"heart union={use_union}:")
    for w, g in gs.items():
        print(f"  w{w}: contours={g.numberOfContours} endPts={list(g.endPtsOfContours)} npts={len(g.coordinates)}")
    print(f"  1.5~2 compat: {glyphs_compatible(gs[1.5], gs[2])}, 3~2 compat: {glyphs_compatible(gs[3], gs[2])}")

# 2. 100-icon sample, with vs without union
random.seed(42)
names = sorted(f[:-4] for f in os.listdir(LUCIDE_DIR) if f.endswith('.svg'))
sample = random.sample(names, 100)
for use_union in (True, False):
    g15 = glyphs_for(sample, {'stroke_width': 1.5, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    g2 = glyphs_for(sample, {'stroke_width': 2, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    g3 = glyphs_for(sample, {'stroke_width': 3, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    c15, _ = compat_report(g2, g15)
    c3, _ = compat_report(g2, g3)
    both = set(c15) & set(c3)
    print(f"sample100 union={use_union}: light {len(c15)}/100, bold {len(c3)}/100, both {len(both)}/100")
