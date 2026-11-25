#!/usr/bin/env python3
"""render_size_curve_v3.py — log-log chart of treeshaken subset size vs N,
with the v3 (munched binary) series added.

Reads topology/size-v3-curve.json (written by measure_size_v3.py) and
writes topology/renders/size-curve-v3.png: gzip bytes vs icon count for
the v3 model subset, the v2 model subset, the equivalent SVG files, the
single font subset (outline only), and the coverage-equivalent font
total (outline + filled subsets). The N=20 anchor point is labelled.
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = os.path.join(ROOT, "topology")

with open(os.path.join(TOPO, "size-v3-curve.json")) as fh:
    rows = json.load(fh)

ns = [r["n"] for r in rows]
series = [
    ("v3 model subset (outline + filled)", "v3_gz", "#7c3aed", "o"),
    ("v2 model subset (outline + filled)", "v2_gz", "#2563eb", "s"),
    ("SVG files (outline + filled)", "svg_gz", "#d97706", "^"),
    ("Font, coverage-equiv (outline + filled)", "font_coverage",
     "#059669", "D"),
    ("Font, single (outline only)", "font_outline", "#94a3b8", "v"),
]

fig, ax = plt.subplots(figsize=(9.2, 5.6))
# v3 and font-coverage track within ~12% of each other at every N, so
# their labels need vertical separation: v3 below its point, font
# coverage above. At N=5 all five values sit within 2x, so spread
# them horizontally as well.
default_offsets = {"v3_gz": (0, -15), "v2_gz": (0, 8), "svg_gz": (0, 8),
                   "font_coverage": (0, 8), "font_outline": (0, -15)}
n5_offsets = {"v3_gz": (-10, -16), "v2_gz": (26, 6), "svg_gz": (0, 14),
              "font_coverage": (-10, 10), "font_outline": (26, -14)}
for label, key, color, marker in series:
    ys = [r[key] for r in rows]
    ax.plot(ns, ys, label=label, color=color, marker=marker,
            markersize=6, linewidth=2)
    for x, y in zip(ns, ys):
        off = n5_offsets[key] if x == 5 else default_offsets[key]
        ax.annotate(f"{y:,}", (x, y), textcoords="offset points",
                    xytext=off, ha="center", fontsize=8, color=color)
ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xticks(ns)
ax.set_xticklabels([str(n) for n in ns])
ax.set_xlabel("Icons in the subset (first N Lucide icons alphabetically)")
ax.set_ylabel("Gzip bytes (WOFF2 size for fonts — already compressed)")
ax.set_title("Treeshaken subset size vs N — v3 vs v2 vs SVG vs font")
ax.grid(True, which="major", alpha=0.3)
ax.legend(loc="upper left", fontsize=9)
n20 = next(r for r in rows if r["n"] == 20)
ax.annotate(f"N=20 anchor: v3 {n20['v3_gz']:,} B vs v2 {n20['v2_gz']:,} B\n"
            f"vs SVG {n20['svg_gz']:,} B vs font coverage "
            f"{n20['font_coverage']:,} B / single {n20['font_outline']:,} B",
            xy=(20, n20["v3_gz"]), xytext=(28, 1500),
            fontsize=9, color="#7c3aed",
            arrowprops=dict(arrowstyle="->", color="#7c3aed", alpha=0.7))
fig.tight_layout()
out = os.path.join(TOPO, "renders", "size-curve-v3.png")
fig.savefig(out, dpi=130)
print(f"wrote {out}")
