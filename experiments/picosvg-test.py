"""Test picosvg stroke->outline conversion on Lucide icons at several widths/joins."""
import re
from picosvg.svg import SVG

def convert(path, width=None, linejoin=None, linecap=None):
    text = open(path).read()
    if width is not None:
        text = re.sub(r'stroke-width="[^"]*"', f'stroke-width="{width}"', text)
    if linejoin is not None:
        text = re.sub(r'stroke-linejoin="[^"]*"', f'stroke-linejoin="{linejoin}"', text)
    if linecap is not None:
        text = re.sub(r'stroke-linecap="[^"]*"', f'stroke-linecap="{linecap}"', text)
    return SVG.fromstring(text).topicosvg()

def path_stats(pico):
    out = []
    for shape in pico.shapes():
        d = shape.d
        cmds = re.findall(r'[MmLlHhVvCcSsQqTtAaZz]', d)
        nums = re.findall(r'-?\d+\.?\d*', d)
        out.append({'cmds': len(cmds), 'nums': len(nums), 'fill': str(shape.fill)})
    return out

for name in ('heart', 'star', 'home'):
    pico = convert(f'node_modules/lucide-static/icons/{name}.svg')
    print(f'== {name} @ width 2 round ==')
    for s in path_stats(pico):
        print('   ', s)
    print('    d:', pico.shapes()[0].d[:200])

print()
print('== heart width sweep (point-compat check) ==')
for w in (1.5, 2, 3):
    pico = convert('node_modules/lucide-static/icons/heart.svg', width=w)
    print(f'  width {w}: {path_stats(pico)}')
print()
print('== heart join sweep @ width 2 ==')
for j, c in (('round', 'round'), ('miter', 'butt'), ('bevel', 'square')):
    pico = convert('node_modules/lucide-static/icons/heart.svg', linejoin=j, linecap=c)
    print(f'  join={j} cap={c}: {path_stats(pico)}')
print()
print('== star width sweep ==')
for w in (1.5, 2, 3):
    pico = convert('node_modules/lucide-static/icons/star.svg', width=w)
    print(f'  width {w}: {path_stats(pico)}')
print()
print('== home width sweep ==')
for w in (1.5, 2, 3):
    pico = convert('node_modules/lucide-static/icons/home.svg', width=w)
    print(f'  width {w}: {path_stats(pico)}')
