#!/usr/bin/env python3
"""Spot-check the fixed opsz probe on generated + Lucide icons."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from themeability import evaluate_icon

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "generated" / "icons"
LUCIDE = ROOT / "node_modules" / "lucide-static" / "icons"

NAMES = sys.argv[1:] or ["kite", "lantern", "windmill", "mushroom", "ufo"]

for name in NAMES:
    p = GEN / f"{name}.svg"
    if not p.exists():
        p = LUCIDE / f"{name}.svg"
    rep = evaluate_icon(name, p.read_text())
    o = rep["axes"]["opsz"]
    print(f"{name}: verdict={o['verdict']}")
    for size, d in sorted(o["sizes"].items()):
        print(f"  {size}px: lost={d['details_lost']} (merged={d['merged_contours']} "
              f"holes={d['holes_at_risk']} gaps={d['gaps_at_risk']} "
              f"islands={d['islands_at_risk']}) collapsible={d['collapsible']}")
    for r in o["reasons"]:
        print(f"  - {r}")
