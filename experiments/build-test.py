import sys, os, json
sys.path.insert(0, 'src')
from convert import convert_svg
from build_font import build_font, assign_codepoints, union_paths, save_woff2

NAMES = ['heart', 'star', 'home', 'tag', 'settings', 'search', 'bell', 'calendar', 'sun', 'moon']
OUT = 'experiments/build-test'
os.makedirs(OUT, exist_ok=True)

def build_subset(names, src_dir, suffix, family, params):
    glyph_paths = {}
    for n in names:
        p = os.path.join(src_dir, f'{n}{suffix}.svg')
        if not os.path.exists(p):
            print(f'  MISSING {p}')
            continue
        r = convert_svg(open(p).read(), **params)
        u, _dropped = union_paths(r["paths"])
        glyph_paths[n] = [u] if u is not None else r['paths']
        if r['warnings']:
            print(f'  {n}: warnings {r["warnings"]}')
    cps = assign_codepoints(glyph_paths.keys())
    ttf = os.path.join(OUT, f'{family}.ttf')
    font, report = build_font(family, glyph_paths, cps, ttf)
    save_woff2(ttf, os.path.join(OUT, f'{family}.woff2'))
    print(f'{family}: {len(glyph_paths)} glyphs, TTF {os.path.getsize(ttf)}B, WOFF2 {os.path.getsize(os.path.join(OUT, family + ".woff2"))}B')
    for n, r in report.items():
        print(f'  {n}: contours={r["contours"]} points={r["points"]} areas={r["areas"]}')
    return cps

print('--- outline (w2 round) ---')
cps = build_subset(NAMES, 'node_modules/lucide-static/icons', '', 'LucideOutlineTest', {})
print('--- filled ---')
build_subset(NAMES, 'node_modules/lucide-extended-static/icons', '-filled', 'LucideFilledTest', {})
json.dump({n: hex(c) for n, c in cps.items()}, open(os.path.join(OUT, 'codepoints.json'), 'w'), indent=1)
