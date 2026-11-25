#!/usr/bin/env python3
"""Render the size-comparison chart for topology/SIZE.md.

Grouped bar chart, three panels (one per comparison), each panel with
one group per icon set (Lucide / Phosphor / Heroicons) and three bars
per group: v1 model, v2 optimized model, SVG files. Gzip bytes per
icon (mean). Each panel has its own y-scale (labeled); value labels
on every bar.

Usage: .venv/bin/python topology/render_size_chart.py
Output: topology/renders/size-comparison.html (+ .png screenshot via
        headless Chromium)
"""
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

SETS = [("lucide", "Lucide"), ("phosphor", "Phosphor"),
        ("heroicons", "Heroicons")]
COLORS = {"v1": "#94a3b8", "v2": "#2563eb", "svg": "#d97706"}
LABELS = {"v1": "v1 model", "v2": "v2 model", "svg": "SVG files"}

# Panel geometry (SVG units).
W, H = 1240, 760
PANEL_W = 384
PANEL_H = 480
PANEL_TOP = 150
PANEL_GAP = 24
LEFT = 28
BAR_GROUP_W = 108
BAR_W = 30
CHART_BOTTOM = PANEL_TOP + PANEL_H


def nice_max(v):
    for step in (200, 400, 500, 800, 1000, 1600, 2000, 3200, 6400, 8000):
        if v <= step:
            return step
    return ((int(v) // 1000) + 1) * 1000


def fmt(n):
    return f"{int(round(n)):,}"


def panel_svg(x, title, subtitle, data, ymax):
    """data: list of (set_label, {v1, v2, svg}) in group order."""
    parts = []
    # Panel frame + title.
    parts.append(f'<rect x="{x}" y="{PANEL_TOP - 46}" width="{PANEL_W}" '
                 f'height="{PANEL_H + 86}" rx="8" fill="#ffffff" '
                 f'stroke="#e2e8f0"/>')
    parts.append(f'<text x="{x + PANEL_W / 2}" y="{PANEL_TOP - 26}" '
                 f'text-anchor="middle" font-size="15" font-weight="600" '
                 f'fill="#0f172a">{title}</text>')
    parts.append(f'<text x="{x + PANEL_W / 2}" y="{PANEL_TOP - 8}" '
                 f'text-anchor="middle" font-size="11" fill="#64748b">'
                 f'{subtitle}</text>')
    # Gridlines + y labels (4 steps).
    for i in range(5):
        v = ymax * i / 4
        y = CHART_BOTTOM - PANEL_H * i / 4
        parts.append(f'<line x1="{x + 44}" y1="{y}" x2="{x + PANEL_W - 12}" '
                     f'y2="{y}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{x + 38}" y="{y + 4}" text-anchor="end" '
                     f'font-size="11" fill="#64748b">{fmt(v)}</text>')
    # Bars.
    group0 = x + 56
    for gi, (set_label, vals) in enumerate(data):
        gx = group0 + gi * BAR_GROUP_W
        for bi, key in enumerate(("v1", "v2", "svg")):
            v = vals[key]
            h = max(1, PANEL_H * v / ymax)
            bx = gx + bi * (BAR_W + 2)
            by = CHART_BOTTOM - h
            parts.append(f'<rect x="{bx}" y="{by}" width="{BAR_W}" '
                         f'height="{h}" fill="{COLORS[key]}" rx="2"/>')
            parts.append(f'<text x="{bx + BAR_W / 2}" y="{by - 5}" '
                         f'text-anchor="middle" font-size="11" '
                         f'font-weight="600" fill="#0f172a">{fmt(v)}</text>')
        parts.append(f'<text x="{gx + BAR_GROUP_W / 2 - 6}" '
                     f'y="{CHART_BOTTOM + 18}" text-anchor="middle" '
                     f'font-size="12" fill="#334155">{set_label}</text>')
    # Baseline.
    parts.append(f'<line x1="{x + 44}" y1="{CHART_BOTTOM}" '
                 f'x2="{x + PANEL_W - 12}" y2="{CHART_BOTTOM}" '
                 f'stroke="#94a3b8" stroke-width="1"/>')
    return "\n".join(parts)


def main():
    after = json.load(open(os.path.join(
        ROOT, "topology", "size-v2-after.json")))
    panels = []
    # (i) one outline master vs one outline SVG.
    data_i, data_ii, data_iii = [], [], []
    for key, label in SETS:
        r = after["sets"][key]
        data_i.append((label, {
            "v1": r["outline_master_before"]["gzip"]["mean"],
            "v2": r["standalone_outline"]["gzip"]["mean"],
            "svg": r["svg_outline"]["gzip"]["mean"]}))
        data_ii.append((label, {
            "v1": r["model_all_variants_before"]["gzip"]["mean"],
            "v2": r["standalone_all_variants"]["gzip"]["mean"],
            "svg": r["svg_all_variants"]["gzip"]["mean"]}))
        data_iii.append((label, {
            "v1": r["model_all_variants_before"]["gzip"]["mean"],
            "v2": r["standalone_all_variants"]["gzip"]["mean"],
            "svg": r["scenario_18_files_svg"]["gzip"]["mean"]}))
    panels = [
        ("(i) One outline master", "vs one outline SVG file", data_i),
        ("(ii) All variants", "vs all variant SVG files", data_ii),
        ("(iii) 18-file scenario", "3 weights × 2 sizes × 3 variants", data_iii),
    ]
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" '
           f'height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="-apple-system, system-ui, sans-serif">',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
           f'<text x="{W / 2}" y="40" text-anchor="middle" font-size="22" '
           f'font-weight="700" fill="#0f172a">Model vs SVG files: '
           f'gzip bytes per icon (mean)</text>',
           f'<text x="{W / 2}" y="66" text-anchor="middle" font-size="13" '
           f'fill="#64748b">Before (v1 resampled model) and after (v2: '
           f'Douglas-Peucker 0.05u + 0.1u quantization + delta encoding + '
           f'loop dedup)</text>']
    # Legend.
    lx = W / 2 - 180
    for i, key in enumerate(("v1", "v2", "svg")):
        x = lx + i * 130
        svg.append(f'<rect x="{x}" y="88" width="14" height="14" '
                   f'fill="{COLORS[key]}" rx="2"/>')
        svg.append(f'<text x="{x + 20}" y="100" font-size="13" '
                   f'fill="#334155">{LABELS[key]}</text>')
    svg.append(f'<text x="14" y="{PANEL_TOP + PANEL_H / 2}" font-size="12" '
               f'fill="#64748b" transform="rotate(-90 14 '
               f'{PANEL_TOP + PANEL_H / 2})" text-anchor="middle">'
               f'gzip bytes / icon</text>')
    for i, (title, subtitle, data) in enumerate(panels):
        ymax = nice_max(max(v for _, vals in data for v in vals.values()))
        svg.append(panel_svg(LEFT + i * (PANEL_W + PANEL_GAP), title,
                             subtitle, data, ymax))
    svg.append(
        f'<text x="{W / 2}" y="{H - 34}" text-anchor="middle" font-size="12" '
        f'fill="#64748b">Per-icon standalone cost: the model icon plus the '
        f'loop-table entries it references; SVG is the sum of the '
        f'individually gzipped files. (iii) counts the discrete files a '
        f'plain-SVG set would need for 3 weights × 2 sizes × 3 variants.'
        f'</text>')
    svg.append(
        f'<text x="{W / 2}" y="{H - 14}" text-anchor="middle" font-size="12" '
        f'fill="#64748b">Each panel has its own y-scale — read the value '
        f'labels, not bar heights across panels.</text>')
    svg.append('</svg>')
    html = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
            'html,body{margin:0;padding:0;background:#fff}'
            '</style></head><body>' + "\n".join(svg) + '</body></html>')
    html_path = os.path.join(ROOT, "topology", "renders",
                             "size-comparison.html")
    png_path = os.path.join(ROOT, "topology", "renders",
                            "size-comparison.png")
    with open(html_path, "w") as f:
        f.write(html)
    subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-sandbox",
                    "--hide-scrollbars", f"--screenshot={png_path}",
                    f"--window-size={W},{H}", "file://" + html_path],
                   check=True, capture_output=True)
    print(f"wrote {png_path}")


if __name__ == "__main__":
    main()
