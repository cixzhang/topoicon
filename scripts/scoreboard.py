#!/usr/bin/env python3
"""Top-line scoreboard: topoicon vs per-icon SVG modules on a product slice.

  python3 scripts/scoreboard.py --model M.bin --baseline-dir DIR [--slice slice.json]
                                [--budget scoreboard.budget.json] [--out dist/scoreboard.json]

The slice lists the icons a product uses and the coordinates it renders
(style x weight x size). The baseline is how icons are consumed today: one
static SVG module per (icon, style, weight), all sizes by scaling, color by
currentColor. The baseline directory holds one file per variant, named
<icon>_<Style>_<weight>.svg (or <icon>_<Style>.svg for one weight).

Metrics (same slice, both sides):
  bytes      gzip of what the page ships: baseline = every variant module
             the slice needs, as one bundle and as per-file chunks;
             topoicon = the slice's model subset + runtime JS.
  assets     files the page loads.
  runtime    extra main-thread ms to render every slice coordinate once
             (Node, decode + render); the baseline adds none.
  memory     heap held by the decoded model.
  authoring  masters per glyph a designer authors.
"""
import argparse, gzip, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'topology'))
sys.path.insert(0, os.path.join(ROOT, 'src'))
import encode_v3 as E3  # noqa: E402

RUNTIME = ['topology/core.js', 'topology/renderer.js', 'topology/v3-decoder.js']
# A per-icon module wraps the path data in a component. This template has
# the same parts as a generated web icon module (imports, a component
# rendering <svg fill="currentColor" width="1em">, an export).
MODULE = ("import * as React from 'react';\nexport default function {name}(props) {{\n"
          "  return (<svg viewBox=\"0 0 24 24\" fill=\"currentColor\" width=\"1em\" height=\"1em\" {{...props}}>"
          "{paths}</svg>);\n}}\n")


def gz(b):
    return len(gzip.compress(b, 9))


LUCIDE = {'Outline': ('node_modules/lucide-static/icons', ''),
          'Filled': ('node_modules/lucide-extended-static/icons', '-filled')}


def baseline_files(d, slice_):
    if d == 'lucide':
        out = []
        for icon in slice_['icons']:
            for style in slice_['styles']:
                folder, suffix = LUCIDE[style]
                p = os.path.join(ROOT, folder, icon + suffix + '.svg')
                if os.path.exists(p):
                    out.append(p)
        return out
    out = []
    for icon in slice_['icons']:
        for style in slice_['styles']:
            for w in slice_['weights']:
                for cand in (f'{icon}_{style}_{w}.svg', f'{icon}_{style}.svg',
                             f'{icon}_{style}_{w}.js', f'{icon}_{style}.js'):
                    p = os.path.join(d, cand)
                    if os.path.exists(p):
                        out.append(p)
                        break
    return sorted(set(out))


def as_module(path):
    if path.endswith('.js'):            # a real shipped module: measure as is
        return open(path, 'rb').read()
    t = re.sub(r'<defs>.*?</defs>', '', open(path).read(), flags=re.S)
    m = re.search(r'<svg([^>]*)>(.*)</svg>', t, re.S)
    attrs = ' '.join(a for a in re.findall(r'(?:stroke|fill)[\w-]*="[^"]*"', m.group(1)))
    paths = f'<g {attrs}>' + re.sub(r'\s+', ' ', m.group(2)).strip() + '</g>'
    name = re.sub(r'\W', '', os.path.basename(path)[:-4].title())
    return MODULE.format(name=name, paths=paths).encode()


def runtime_ms(model_path, slice_):
    bench = r"""
const fs=require('fs');const R=require(process.argv[1]+'/topology/renderer.js');const V3=require(process.argv[1]+'/topology/v3-decoder.js');
const S=JSON.parse(process.argv[3]);const h0=process.memoryUsage().heapUsed;let t=process.hrtime.bigint();
const M=V3.decodeModel(V3.parse(new Uint8Array(fs.readFileSync(process.argv[2]))));const tDecode=Number(process.hrtime.bigint()-t)/1e6;
const h1=process.memoryUsage().heapUsed;let n=0;t=process.hrtime.bigint();
for(const i of S.icons){const ic=M.icons[i];if(!ic)continue;for(const st of S.styles){const v=st.toLowerCase();for(const w of S.weight_offsets_u)for(const s of S.sizes){R.SVGIcon({icon:ic,variant:v,weight:w,size:s});n++}}}
console.log(JSON.stringify({decode_ms:tDecode,render_ms:Number(process.hrtime.bigint()-t)/1e6,renders:n,heap_kb:Math.round((h1-h0)/1024)}));
"""
    r = subprocess.run(['node', '-e', bench, ROOT, model_path, json.dumps(slice_)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def score(model_path, baseline_dir, slice_):
    model = E3.parse_model(open(model_path, 'rb').read())
    wanted = [i for i in slice_['icons'] if i in model['icons']]
    styles = {st.lower() for st in slice_['styles']}
    sub, _missing, _notes = E3.build_subset_v3(
        model, {i: styles & set(model['icons'][i]['variants']) for i in wanted},
        os.path.basename(model_path))
    data = E3.serialize_subset_v3(sub)
    sub_path = os.path.join(ROOT, 'dist', 'scoreboard-subset-v3.bin')
    os.makedirs(os.path.dirname(sub_path), exist_ok=True)
    open(sub_path, 'wb').write(data)
    rt = b''.join(open(os.path.join(ROOT, p), 'rb').read() for p in RUNTIME)
    files = baseline_files(baseline_dir, slice_)
    mods = [as_module(p) for p in files]
    masters = sum(1 for ic in (model['icons'][i] for i in wanted)
                  for v in ic['variants'].values() if 'surfaces' in v and not v.get('draft'))
    bench = runtime_ms(sub_path, slice_)
    top = {
        'baseline': {'bytes_gz_bundle': gz(b''.join(mods)), 'bytes_gz_per_file': sum(gz(m) for m in mods),
                     'assets': len(mods), 'runtime_ms': 0.0,
                     'masters_per_glyph': round(len(files) / max(1, len(wanted)), 2)},
        'topoicon': {'bytes_gz_bundle': gz(data) + gz(rt), 'bytes_gz_data': gz(data), 'bytes_gz_runtime': gz(rt),
                     'assets': 1 + len(RUNTIME), 'runtime_ms': round(bench['decode_ms'] + bench['render_ms'], 1),
                     'decode_ms': round(bench['decode_ms'], 1), 'render_ms_per_icon': round(bench['render_ms'] / max(1, bench['renders']), 3),
                     'heap_kb': bench['heap_kb'],
                     'masters_per_glyph': round(masters / max(1, len(wanted)), 2)},
        'slice': {'icons': len(wanted), 'coordinates': bench['renders']},
    }
    top['bytes_ratio'] = round(top['topoicon']['bytes_gz_bundle'] / top['baseline']['bytes_gz_bundle'], 3)
    return top


def check_budget(top, budget):
    """Return the list of broken guardrails (empty when within budget).

    A slice's budget is either an advantage rule (max_bytes_ratio < 1: topoicon
    must stay smaller than the baseline) or a regression ceiling recorded
    from the current numbers (a slice where the baseline already wins).
    """
    broken = []
    if budget is None:
        return broken
    if top['bytes_ratio'] > budget['max_bytes_ratio']:
        broken.append(f"bytes ratio {top['bytes_ratio']} > {budget['max_bytes_ratio']}")
    if top['topoicon']['render_ms_per_icon'] > budget['max_render_ms_per_icon']:
        broken.append(f"render {top['topoicon']['render_ms_per_icon']} ms/icon > {budget['max_render_ms_per_icon']}")
    if top['topoicon']['masters_per_glyph'] > budget['max_masters_per_glyph']:
        broken.append(f"masters/glyph {top['topoicon']['masters_per_glyph']} > {budget['max_masters_per_glyph']}")
    return broken


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default=os.path.join(ROOT, 'topology', 'model', 'lucide-model-v3.bin'))
    ap.add_argument('--baseline-dir', default='lucide',
                    help="directory of <icon>_<Style>_<weight>.svg files, or 'lucide' "
                         "for lucide-static + lucide-extended-static")
    ap.add_argument('--slice', default=os.path.join(ROOT, 'scoreboard.slice.json'))
    ap.add_argument('--budget', default=os.path.join(ROOT, 'scoreboard.budget.json'))
    ap.add_argument('--budget-key', default=None,
                    help='budget entry to check (default: the slice file name)')
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist', 'scoreboard.json'))
    a = ap.parse_args()
    slice_ = json.load(open(a.slice))
    if not slice_['icons']:
        # Default slice: the first 50 model icons that ship a filled master.
        model = E3.parse_model(open(a.model, 'rb').read())
        slice_['icons'] = [n for n in sorted(model['icons'])
                           if 'filled' in model['icons'][n]['variants']][:50]
    top = score(a.model, a.baseline_dir, slice_)
    key = a.budget_key or os.path.splitext(os.path.basename(a.slice))[0]
    budgets = json.load(open(a.budget))
    if key not in budgets:
        print(f'no budget for slice {key!r}: guardrails not checked', file=sys.stderr)
    broken = check_budget(top, budgets.get(key))
    top['budget_key'] = key
    top['guardrails_broken'] = broken
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(top, open(a.out, 'w'), indent=1)
    print(json.dumps(top, indent=1))
    if broken:
        print('GUARDRAIL BROKEN: ' + '; '.join(broken), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
