"""Stills: each glyph through single transforms, plugins and compositions.

  python3 experiments/glyph-model/stills.py --assets <dir> --names a,b,c --out stills.html [--style Outline]
"""
import argparse, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import model as G  # noqa: E402

COLUMNS = [
    ("base", []),
    ("fill", [("fill", {})]),
    ("slash", [("slash", {})]),
    ("slash∘fill", [("fill", {}), ("slash", {})]),
    ("fill∘slash", [("slash", {}), ("fill", {})]),
    ("700 + slash", [("weight", {"weight": 700}), ("slash", {})]),
    ("round", [("round", {"r": 0.8})]),
    ("badge", [("badge", {"mark": "plus"})]),
    ("wobble", [("weight", {"weight": 700}), ("wobble", {"seed": 3})]),
    ("inline", [("weight", {"weight": 700}), ("inline", {})]),
    ("pixel", [("pixel", {})]),
    ("condensed", [("condensed", {"k": 0.8})]),
    ("fill+slash+wobble", [("fill", {}), ("slash", {}), ("wobble", {"seed": 5})]),
    ("700+round+slash+inline", [("weight", {"weight": 700}), ("round", {"r": 0.8}), ("slash", {}), ("inline", {})]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pattern", default="{name}_Outline_24_WGHT500_light.svg")
    ap.add_argument("--title", default="Glyph model: one base, composable transforms")
    a = ap.parse_args()
    rows = []
    for name in a.names.split(","):
        base = G.from_svg(os.path.join(a.assets, a.pattern.format(name=name)))
        cells = []
        for label, chain in COLUMNS:
            try:
                p, ctx = G.run(base, chain + [("frame", {})])
                inv = G.invariants(p, ctx)
                bad = [k for k in ("frame", "gaps") if not inv.get(k)]
                d = G.path_d(p)
                mark = "" if not bad else f'<div class="bad">{" ".join(bad)}</div>'
            except Exception as e:  # report, keep going
                d, mark = "", f'<div class="bad">{type(e).__name__}</div>'
            cells.append(f'<td><svg viewBox="0 0 24 24" width="56" height="56"><path d="{d}" fill="#1c1e21"/></svg>'
                         f'<svg viewBox="0 0 24 24" width="24" height="24"><path d="{d}" fill="#1c1e21"/></svg>{mark}</td>')
        rows.append(f"<tr><th>{name}</th>{''.join(cells)}</tr>")
    head = "".join(f"<th>{label}</th>" for label, _ in COLUMNS)
    open(a.out, "w").write(f"""<!doctype html><meta charset="utf-8"><style>
body{{font:12px system-ui,sans-serif;margin:10px;background:#fff;color:#1c1e21}} td,th{{padding:3px 5px;text-align:center;vertical-align:middle}}
th{{font-weight:600;font-size:11px}} .bad{{color:#d1242f;font-size:10px}}</style>
<p><b>{a.title}</b>. Each column is a chain of transforms applied to the same base (outline, 500). Every chain ends with the GR6 frame transform. Red text: an invariant failed (gaps: a gap or counter closes under one stroke; inline and wobble make thin lines on purpose).</p>
<table><tr><th></th>{head}</tr>{''.join(rows)}</table>""")


if __name__ == "__main__":
    main()
