import re, os
from picosvg.svg import SVG
OUT = 'experiments/picosvg-render'
for name in ('heart', 'star', 'home'):
    src = f'node_modules/lucide-static/icons/{name}.svg'
    pico = SVG.fromstring(open(src).read()).topicosvg()
    # picosvg output is a full svg; write it with a black fill for visibility
    text = pico.tostring()
    text = text.replace('currentColor', '#000')
    open(f'{OUT}/{name}-converted.svg', 'w').write(text)
    # also width variants of heart
for w in ('1.5', '3'):
    text = open('node_modules/lucide-static/icons/heart.svg').read()
    text = re.sub(r'stroke-width="[^"]*"', f'stroke-width="{w}"', text)
    pico = SVG.fromstring(text).topicosvg()
    t = pico.tostring().replace('currentColor', '#000')
    open(f'{OUT}/heart-w{w}.svg', 'w').write(t)
# miter variant
text = open('node_modules/lucide-static/icons/heart.svg').read()
text = re.sub(r'stroke-linejoin="[^"]*"', 'stroke-linejoin="miter"', text)
text = re.sub(r'stroke-linecap="[^"]*"', 'stroke-linecap="butt"', text)
pico = SVG.fromstring(text).topicosvg()
open(f'{OUT}/heart-miter.svg', 'w').write(pico.tostring().replace('currentColor', '#000'))
print('wrote converted svgs')
