#!/usr/bin/env python3
"""Test the fill-fix slot geometry: render slot polygons as SVG and
check the derived fill glyphs for point-compatibility."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_font import paths_to_glyph, union_paths
from convert import convert_svg
import build_proof as bp
import fill_fix as ff
import variable as varmod

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "fill-fix-inspect")
os.makedirs(OUT, exist_ok=True)

# 1. Slot polygons as SVG (geometry sanity check).
polys = {
    "kite-L-BL": ff.kite_l_slot([(6.72, 11.50), (10.99, 16.34),
                                 (10.99, 11.50)], 10.5, 12, ff.SLOT_HALF_W),
    "kite-L-TR": ff.kite_l_slot([(13.01, 9.50), (17.09, 9.50),
                                 (13.01, 5.42)], 10.5, 12, ff.SLOT_HALF_W),
    "lantern-capsule": ff.capsule_poly(12, 11, 15, ff.SLOT_HALF_W),
    "mushroom-dumbbell": ff.lobe_chain_poly(
        [(8.5, 9.5), (15.5, 9.5)], ff.DOT_R, ff.BRIDGE_HALF_W),
    "ufo-triple": ff.lobe_chain_poly(
        [(7.5, 14.5), (12, 15), (16.5, 14.5)], ff.DOT_R, ff.BRIDGE_HALF_W),
    "windmill-tombstone": ff.tombstone_poly(12, 17, 19.7, ff.SLOT_HALF_W),
}
for name, poly in polys.items():
    d = "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in poly) + " Z"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="480" '
           f'height="480" viewBox="0 0 24 24"><rect width="24" height="24" '
           f'fill="#fafafa"/><path d="{d}" fill="#dc2626" '
           f'fill-opacity="0.7" stroke="#7f1d1d" stroke-width="0.1"/>'
           f'<text x="1" y="2" font-size="1.5">{name} '
           f'({len(poly)} pts, area {abs(ff.signed_area(poly)):.2f})'
           f'</text></svg>')
    with open(os.path.join(OUT, f"slot-{name}.svg"), "w") as f:
        f.write(svg)
    print(f"{name}: {len(poly)} pts, area {abs(ff.signed_area(poly)):.2f}")

# 2. Derive fill glyphs + compat check.
icons = bp.load_icons()
for n, svg in icons.items():
    r = convert_svg(svg, stroke_width=2, linejoin="round", linecap="round")
    u, _ = union_paths(r["paths"])
    g = paths_to_glyph([u] if u is not None else r["paths"],
                       canonicalize=True)
    enriched, fill_g, report = ff.derive_fill_glyph(g, n)
    ok = varmod.glyphs_compatible(enriched, fill_g)
    print(f"\n{n}: compat={ok} "
          f"(outline {len(enriched.coordinates)} pts, "
          f"fill {len(fill_g.coordinates)} pts)")
    for ci, desc in sorted(report.items()):
        print(f"  c{ci}: {desc}")
