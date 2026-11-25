#!/usr/bin/env python3
"""Adjudication renders: outline vs filled for every miss / edge class,
so the verdicts can be checked by eye (redraw difference vs rule gap).

Usage: .venv/bin/python topology/adjudicate.py
Output: topology/renders/adjudicate.png (+ adjudicate.html)
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
RENDER_DIR = os.path.join(ROOT, "topology", "renders")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

# (name, tag) — curated miss / edge cases from fill-rules-data.json
CASES = [
    # P1 misses (island did not become a hole)
    ("bus-front", "P1 VANISHED"), ("drama", "P1 VANISHED"),
    ("fish", "P1 VANISHED"), ("ham", "P1 VANISHED"),
    ("mailbox", "P1 VANISHED"), ("shrimp", "P1 VANISHED"),
    ("tractor", "P1 VANISHED"), ("beer-off", "P1 INK"),
    ("file-clock", "P1 INK"), ("groceries", "P1 INK"),
    ("beef", "P1 PARTIAL"), ("bolt", "P1 PARTIAL"),
    ("contact", "P1 PARTIAL"),
    # P2 SPLIT_OTHER (split, gap not on the bridge)
    ("brain", "P2 SPLIT_OTHER"), ("building", "P2 SPLIT_OTHER"),
    ("columns", "P2 SPLIT_OTHER"), ("flashlight", "P2 SPLIT_OTHER"),
    ("gavel", "P2 SPLIT_OTHER"), ("graduation-cap", "P2 SPLIT_OTHER"),
    ("newspaper", "P2 SPLIT_OTHER"), ("notebook", "P2 SPLIT_OTHER"),
    # P2 KEEP_BOTH
    ("baggage-claim", "P2 KEEP_BOTH"), ("brick-wall-fire", "P2 KEEP_BOTH"),
    ("globe-ban", "P2 KEEP_BOTH"), ("mouse-pointer-ban", "P2 KEEP_BOTH"),
    ("package-pen", "P2 KEEP_BOTH"),
    # P3 VOID (hole region is neither ink nor hole in filled form)
    ("image", "P3 VOID"), ("toggle-left", "P3 VOID"),
    ("contrast", "P3 VOID"), ("avocado", "P3 VOID"),
    ("circle-play", "P3 VOID"), ("user-circle", "P3 VOID"),
    # P3 KEPT (1-hole surface kept its hole)
    ("book-key", "P3 KEPT"), ("folder-cog", "P3 KEPT"),
    ("circle-gauge", "P3 KEPT"), ("calendar-cog", "P3 KEPT"),
    ("book-lock", "P3 KEPT"), ("gauge-circle", "P3 KEPT"),
    # Multi-hole modes
    ("grid-3x3", "MULTI INVERSION"), ("aperture", "MULTI INVERSION"),
    ("film", "MULTI SINGLE"), ("network", "MULTI SINGLE"),
    ("gift", "MULTI SPLIT"),
]


def svg_inner(svg_text, size=96):
    m = re.search(r"<svg[^>]*>(.*)</svg>\s*$", svg_text, re.DOTALL)
    inner = m.group(1).strip()
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' "
            f"height='{size}' viewBox='0 0 24 24' fill='none' "
            f"stroke='black' stroke-width='2' stroke-linecap='round' "
            f"stroke-linejoin='round'>{inner}</svg>")


def main():
    data = json.load(open(os.path.join(ROOT, "topology",
                                       "fill-rules-data.json")))
    recs = data["records"]
    # P4 lost-smaller cases (the smaller hole filled): pick 6.
    p4_small = []
    for n, r in recs.items():
        for t in r["two_hole"]:
            if t["outcome"] != "FILL_ONE":
                continue
            lost = [p for p in t["per_hole"]
                    if p["verdict"] == "FILLED"][0]
            kept = [p for p in t["per_hole"]
                    if p["verdict"] == "KEPT"][0]
            if (lost["hole"]["area"] < kept["hole"]["area"]
                    and not lost["hole"]["has_island"]):
                p4_small.append(n)
                break
        if len(p4_small) >= 6:
            break
    cases = CASES + [(n, "P4 SMALL-FILLS") for n in p4_small]
    print("P4 small-fills sample:", p4_small)
    cells = []
    for name, tag in cases:
        r = recs[name]
        o_svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
        f_svg = open(os.path.join(EXTENDED_DIR, name + "-filled.svg")).read()
        o_sig = (f"{r['outline']['surface_count']}s/"
                 f"{r['outline']['total_holes']}h")
        f_sig = (f"{r['filled']['surface_count']}s/"
                 f"{r['filled']['total_holes']}h")
        o_detail = " ".join(
            f"[{s['holes']}h{'/isl' if s['depth'] > 0 else ''}]"
            for s in r["outline"]["surfaces"])
        f_detail = " ".join(
            f"[{s['holes']}h{'/isl' if s['depth'] > 0 else ''}]"
            for s in r["filled"]["surfaces"])
        cells.append(
            f"<div class='cell'><div class='name'>{name}</div>"
            f"<div class='tag'>{tag}</div>"
            f"<div class='row'><div>{svg_inner(o_svg)}"
            f"<div class='lab'>outline {o_sig}<br>{o_detail}</div></div>"
            f"<div>{svg_inner(f_svg)}"
            f"<div class='lab'>filled {f_sig}<br>{f_detail}</div></div>"
            f"</div></div>")
    html = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:sans-serif;background:#fff;margin:8px}"
            ".grid{display:flex;flex-wrap:wrap;gap:12px}"
            ".cell{border:1px solid #ccc;padding:6px;width:230px}"
            ".name{font-weight:bold;font-size:13px}"
            ".tag{font-size:11px;color:#b00;margin-bottom:4px}"
            ".row{display:flex;gap:8px}"
            ".lab{font-size:11px;color:#444;text-align:center}"
            "svg{display:block}</style></head><body><div class='grid'>"
            + "".join(cells) + "</div></body></html>")
    out_html = os.path.join(RENDER_DIR, "adjudicate.html")
    out_png = os.path.join(RENDER_DIR, "adjudicate.png")
    with open(out_html, "w") as f:
        f.write(html)
    n = len(cells)
    cols = 5
    rows = (n + cols - 1) // cols
    w, h = cols * 250, rows * 185
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_png}",
         f"--window-size={w},{h}", "file://" + out_html],
        check=True, capture_output=True)
    print(f"wrote {out_png} ({w}x{h}), {n} cases")


if __name__ == "__main__":
    main()
