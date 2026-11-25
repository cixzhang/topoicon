import sys, os, random
sys.path.insert(0, 'src')
from convert import convert_svg
from build_font import union_paths, paths_to_glyph
from variable import glyphs_compatible, compat_report

LUCIDE_DIR = 'node_modules/lucide-static/icons'

def glyphs_for(names, params, canonicalize):
    out = {}
    for n in names:
        r = convert_svg(open(os.path.join(LUCIDE_DIR, n + '.svg')).read(), **params)
        u, _ = union_paths(r['paths'])
        paths = [u] if u is not None else r['paths']
        out[n] = paths_to_glyph(paths, canonicalize=canonicalize)
    return out

# heart
for canon in (False, True):
    gs = {w: glyphs_for(['heart'], {'stroke_width': w, 'linejoin': 'round', 'linecap': 'round'}, canon)['heart'] for w in (1.5, 2, 3)}
    print(f"heart canonicalize={canon}: 1.5~2 {glyphs_compatible(gs[1.5], gs[2])}, 3~2 {glyphs_compatible(gs[3], gs[2])}, npts={[len(g.coordinates) for g in gs.values()]}")

random.seed(42)
names = sorted(f[:-4] for f in os.listdir(LUCIDE_DIR) if f.endswith('.svg'))
sample = random.sample(names, 100)
for canon in (False, True):
    g15 = glyphs_for(sample, {'stroke_width': 1.5, 'linejoin': 'round', 'linecap': 'round'}, canon)
    g2 = glyphs_for(sample, {'stroke_width': 2, 'linejoin': 'round', 'linecap': 'round'}, canon)
    g3 = glyphs_for(sample, {'stroke_width': 3, 'linejoin': 'round', 'linecap': 'round'}, canon)
    c15, i15 = compat_report(g2, g15)
    c3, i3 = compat_report(g2, g3)
    both = set(c15) & set(c3)
    print(f"sample100 canonicalize={canon}: light {len(c15)}/100, bold {len(c3)}/100, both {len(both)}/100")
    if canon:
        print("  still incompatible (light):", sorted(i15)[:15])
