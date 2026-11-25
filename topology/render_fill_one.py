#!/usr/bin/env python3
"""Render the FILL_ONE strategy comparison: outline vs baseline (CUT)
vs FILL_ONE vs master, on two-hole icons where the strategies differ.

Usage: .venv/bin/python topology/render_fill_one.py
Output: topology/renders/fill-one.html + fill-one.png (via headless
Chromium screenshot).
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")

# Which FILL_ONE variant to show. The two variants produce identical
# output on Lucide (the island hole is always the larger one), so the
# simpler one — largest — is shown.
STRATEGY = "largest"
STRATEGY_FILE = {
    "largest": "fill-generated-strategy-fill-one-largest.json",
    "island": "fill-generated-strategy-fill-one-island.json",
}

# (name, note) — test-tubes (master FILL_ONEs) and tablets (master
# CUTs) anchor both directions; archive/book are gains, pencil a
# loss, pyramid the wrong-hole coin flip.
ICONS = [
    ("test-tubes",
     "Master fills the SMALL hole (11.2u²) and keeps the tube interior "
     "(36u²) — against the size signal, in both tubes. FILL_ONE picks "
     "the big one: wrong hole twice. Structure fixed, XOR barely moves."),
    ("tablets",
     "Master CUTs both pills. FILL_ONE is the wrong strategy here — "
     "the one case where the CUT was already nearly exact."),
    ("archive",
     "Gain: master fills the big island hole (153.7u²), keeps the small "
     "lid void. FILL_ONE agrees — an exact match."),
    ("book",
     "Gain, representative of the 13-icon book family — the largest "
     "single contributor to the net match gain."),
    ("pencil",
     "Loss: a CUT master the capsule fix made exact. FILL_ONE breaks it."),
    ("pyramid",
     "Wrong hole by 0.1u²: the holes are equal (64.6 vs 64.5). Master "
     "fills hole 1, largest fills hole 0 — a coin flip no signal can "
     "decide. FILL_ONE is worse than CUT here."),
]

CELL = 140
SCALE = CELL / 24.0


def outline_inner(name):
    svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
    m = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)
    return m.group(1)


def panel_svg(inner, size=CELL):
    return (f'<svg width="{size}" height="{size}" '
            f'viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
            f"{inner}</svg>")


def master_outcome(name, p1):
    outs = [t["outcome"] for t in p1.get(name, {}).get("two_hole", [])]
    return ", ".join(outs) if outs else "—"


def main():
    base = json.load(open(os.path.join(
        ROOT, "topology",
        "fill-generated-strategy-baseline.json")))["records"]
    strat = json.load(open(os.path.join(
        ROOT, "topology", STRATEGY_FILE[STRATEGY])))["records"]
    p1 = json.load(open(os.path.join(
        ROOT, "topology", "fill-rules-data.json")))["records"]
    rows = []
    for name, note in ICONS:
        b, s = base[name], strat[name]
        out_svg = panel_svg(
            f'<g fill="none" stroke="#111" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">'
            f"{outline_inner(name)}</g>")
        base_svg = panel_svg(
            f'<path d="{b["gen_path"]}" fill="#111"/>')
        fo_svg = panel_svg(
            f'<path d="{s["gen_path"]}" fill="#111"/>')
        mst_svg = panel_svg(
            f'<path d="{b["master_path"]}" fill="#111"/>')
        rows.append(f"""
    <div class="row">
      <div class="cell"><div class="name">{name}</div>
        <div class="note">{note}</div>
        <div class="counts">master 2-hole: <b>{master_outcome(name, p1)}</b><br>
          XOR — CUT <b>{b['xor_area']}</b> · FILL_ONE <b>{s['xor_area']}</b><br>
          verdict — CUT {b['category']} · FILL_ONE {s['category']}</div></div>
      <div class="cell">{out_svg}<div class="cap">outline</div></div>
      <div class="cell">{base_svg}<div class="cap">generated (CUT)</div></div>
      <div class="cell">{fo_svg}<div class="cap">generated (FILL_ONE)</div></div>
      <div class="cell">{mst_svg}<div class="cap">master</div></div>
    </div>""")
    strat_label = ("FILL_ONE island-aware" if STRATEGY == "island"
                   else "FILL_ONE largest")
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
body {{ font-family: system-ui, sans-serif; margin: 24px; color: #111; }}
h1 {{ font-size: 20px; margin: 0 0 4px; }}
.sub {{ color: #555; font-size: 13px; margin-bottom: 16px; }}
.row {{ display: flex; gap: 16px; align-items: flex-start;
        border-top: 1px solid #ddd; padding: 14px 0; }}
.row .cell:first-child {{ width: 280px; flex: none; }}
.name {{ font-weight: 700; font-size: 15px; }}
.note {{ font-size: 12px; color: #444; margin-top: 4px; line-height: 1.4; }}
.counts {{ font-size: 12px; margin-top: 6px; line-height: 1.5; }}
.cap {{ font-size: 11px; color: #555; text-align: center; margin-top: 2px; }}
</style></head><body>
<h1>FILL_ONE strategy — CUT vs FILL_ONE vs master</h1>
<div class="sub">Two-hole icons where the strategies differ. FILL_ONE
shown: {strat_label}. XOR is the geometric diff vs the master
(lower is closer; &lt; 2u² counts as a match).</div>
{''.join(rows)}
</body></html>"""
    out_html = os.path.join(ROOT, "topology", "renders", "fill-one.html")
    out_png = os.path.join(ROOT, "topology", "renders", "fill-one.png")
    with open(out_html, "w") as f:
        f.write(html)
    chrome = os.path.expanduser(
        "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")
    subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox",
                    "--hide-scrollbars", f"--screenshot={out_png}",
                    "--window-size=1180,1300",
                    f"file://{out_html}"],
                   check=True, capture_output=True)
    print(f"wrote {out_html} and {out_png}")


if __name__ == "__main__":
    main()
