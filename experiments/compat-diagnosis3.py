import sys, os, random
sys.path.insert(0, 'src')
from convert import convert_svg
from build_font import union_paths, paths_to_glyph
from variable import compat_report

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
        out[n] = paths_to_glyph(paths, canonicalize=True)
    return out

random.seed(42)
names = sorted(f[:-4] for f in os.listdir(LUCIDE_DIR) if f.endswith('.svg'))
sample = random.sample(names, 100)
for use_union in (True, False):
    g15 = glyphs_for(sample, {'stroke_width': 1.5, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    g2 = glyphs_for(sample, {'stroke_width': 2, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    g3 = glyphs_for(sample, {'stroke_width': 3, 'linejoin': 'round', 'linecap': 'round'}, use_union)
    c15, i15 = compat_report(g2, g15)
    c3, i3 = compat_report(g2, g3)
    both = set(c15) & set(c3)
    print(f"sample100 canonicalize=True union={use_union}: light {len(c15)}/100, bold {len(c3)}/100, both {len(both)}/100")

# Deep-dive one still-incompatible icon: 'can' (union=True path)
for n in ('can', 'arrow-down-za'):
    print(f"--- {n} ---")
    for w in (1.5, 2, 3):
        r = convert_svg(open(os.path.join(LUCIDE_DIR, n + '.svg')).read(), stroke_width=w, linejoin='round', linecap='round')
        raw = paths_to_glyph(r['paths'], canonicalize=True)
        u, _ = union_paths(r['paths'])
        uni = paths_to_glyph([u], canonicalize=True)
        print(f"  w{w}: raw contours={raw.numberOfContours} pts={len(raw.coordinates)} endPts={list(raw.endPtsOfContours)} | union contours={uni.numberOfContours} pts={len(uni.coordinates)} endPts={list(uni.endPtsOfContours)}")
