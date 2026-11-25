import sys, os
sys.path.insert(0, 'src')
from convert import convert_svg, pathops_to_d
from build_font import union_paths

def check_dir(d, suffix='.svg'):
    bad = []
    for f in sorted(os.listdir(d)):
        if not f.endswith(suffix):
            continue
        name = f[:-len(suffix)]
        try:
            r = convert_svg(open(os.path.join(d, f)).read())
            u, _ = union_paths(r['paths'])
            if u is None:
                continue
            segs = list(u.segments)
            # every contour must start with moveTo: track contour starts
            # (a moveTo begins a contour; closePath ends one)
            in_contour = False
            for verb, pts in segs:
                if verb == 'moveTo':
                    in_contour = True
                elif verb == 'closePath':
                    in_contour = False
                elif not in_contour:
                    bad.append((name, verb, pts))
                    break
        except Exception as e:
            bad.append((name, 'EXC', str(e)))
    return bad

for label, d, suf in (('outline', 'node_modules/lucide-static/icons', '.svg'),
                      ('filled', 'node_modules/lucide-extended-static/icons', '-filled.svg')):
    bad = check_dir(d, suf)
    print(f'{label}: {len(bad)} icons with segments outside a contour')
    for b in bad[:10]:
        print('  ', b)
