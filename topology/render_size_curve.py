#!/usr/bin/env python3
"""render_size_curve.py — log-log chart of treeshaken subset size vs N.

Reads topology/size-curve.json (written by measure_size_curve.py) and
writes topology/renders/size-curve.png: gzip bytes vs icon count for
the v2 model subset, the equivalent SVG files, the single font subset
(outline only), and the coverage-equivalent font total (outline +
filled subsets). The N=20 anchor point is labelled.
"""

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = os.path.join(ROOT, "topology")

with open(os.path.join(TOPO, "size-curve.json")) as fh:
    rows = json.load(fh)

ns = [r["n"] for r in rows]
series = [
    ("v2 model subset (outline + filled)", "model_gz", "#2563eb", "o"),
    ("SVG files (outline + filled)", "svg_gz", "#d97706", "s"),
    ("Font, coverage-equiv (outline + filled)", "font_coverage",
     "#059669", "^"),
    ("Font, single (outline only)", "font_outline", "#94a3b8", "D"),
]

fig, ax = plt.subplots(figsize=(9.2, 5.6))
# At N=5 the three upper values sit within 20% of each other; spread
# their labels so they don't collide.
n5_offsets = {"model_gz": (0, 10), "svg_gz": (-20, 12),
              "font_coverage": (14, -2), "font_outline": (0, -16)}
for label, key, color, marker in series:
    ys = [r[key] for r in rows]
    ax.plot(ns, ys, label=label, color=color, marker=marker,
            markersize=6, linewidth=2)
    for x, y in zip(ns, ys):
        off = n5_offsets[key] if x == 5 else (0, 8)
        ax.annotate(f"{y:,}", (x, y), textcoords="offset points",
                    xytext=off, ha="center", fontsize=8, color=color)
ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xticks(ns)
ax.set_xticklabels([str(n) for n in ns])
ax.set_xlabel("Icons in the subset (first N Lucide icons alphabetically)")
ax.set_ylabel("Gzip bytes (WOFF2 size for fonts — already compressed)")
ax.set_title("Treeshaken subset size vs N — gzip bytes, outline + filled")
ax.grid(True, which="major", alpha=0.3)
ax.legend(loc="upper left", fontsize=9)
ax.annotate("N=20 anchor: model 5,064 B vs SVG 11,345 B\n"
            "vs font coverage 3,636 B / single 2,000 B",
            xy=(20, 5064), xytext=(28, 2200),
            fontsize=9, color="#2563eb",
            arrowprops=dict(arrowstyle="->", color="#2563eb", alpha=0.7))
fig.tight_layout()
out = os.path.join(TOPO, "renders", "size-curve.png")
fig.savefig(out, dpi=130)
print(f"wrote {out}")
