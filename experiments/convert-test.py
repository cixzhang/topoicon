import sys
sys.path.insert(0, 'src')
from convert import convert_svg, paths_to_svg

def show(name, text, **kw):
    r = convert_svg(text, **kw)
    print(f"== {name} {kw} -> {len(r['paths'])} paths, kinds={r['kinds']}, warnings={r['warnings']}")
    for p in r['paths']:
        b = p.bounds
        print(f"   bounds=({b[0]:.2f},{b[1]:.2f})-({b[2]:.2f},{b[3]:.2f}) area={p.area:.1f} contours={len(list(p.contours))}")
    return r

heart = open('node_modules/lucide-static/icons/heart.svg').read()
show('heart', heart)
show('heart w3', heart, stroke_width=3)
tag = open('node_modules/lucide-static/icons/tag.svg').read()
r = show('tag (mixed)', tag)
open('experiments/tag-converted.svg', 'w').write(paths_to_svg(r['paths'], r['fills']))
hf = open('node_modules/lucide-extended-static/icons/heart-filled.svg').read()
show('heart-filled', hf)
show('heart-filled offset +0.5', hf, fill_offset=0.5)
show('heart-filled offset -0.5', hf, fill_offset=-0.5)
show('heart-filled offset -1.5', hf, fill_offset=-1.5)
act = open('node_modules/lucide-extended-static/icons/activity-square-filled.svg').read()
r = show('activity-square-filled (evenodd)', act)
open('experiments/activity-converted.svg', 'w').write(paths_to_svg(r['paths'], r['fills']))
