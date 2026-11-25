#!/usr/bin/env python3
"""Validate the cut-channel straightening prototype
(topology/fill_generate_cutfix.py).

Part A — deviation: for every CUT surface, recompute the extended
midline with straightening applied and compare its deviation from
the chord against the baseline in cut-curve-data.json. Reports the
trigger rate and the deviation reduction.

Part B — compare two generation runs (run the copy's main twice
first, once with --no-straighten and once with straightening on):
compares MATCH / same-structure / XOR aggregates and per-icon
flips between the two output files.

Usage:
  .venv/bin/python topology/validate_cutfix.py [--compare BASE FIXED]
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from fill_generate_cutfix import (_extend_to_boundary, straighten_chain,
                                  _bridge_width, BRIDGE_WIDE)
from fill_rules import decompose_form, OUTLINE_DIR
from measure_cut_curve import midline_stages, signed_devs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def part_a():
    base = json.load(open(os.path.join(
        ROOT, "topology", "cut-curve-data.json")))
    base_by_key = {(r["name"], r["surface"]): r
                   for r in base["records"]}
    cut_names = sorted({r["name"] for r in base["records"]})
    rows = []
    triggered = 0
    for i, name in enumerate(cut_names):
        if i % 50 == 0:
            print(f"  {i}/{len(cut_names)} ...", flush=True)
        o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                             name + ".svg")).read())
        if not o["ok"]:
            continue
        for si, s in enumerate(o["surfaces"]):
            if s["depth"] != 0 or len(s["holes"]) != 2:
                continue
            if _bridge_width(s["holes"][0], s["holes"][1]) >= BRIDGE_WIDE:
                continue
            key = (name, si)
            b = base_by_key.get(key)
            if b is None or not b.get("chained"):
                continue
            st = midline_stages(s["holes"][0]["poly"],
                                s["holes"][1]["poly"], s["outer_poly"])
            if st["chain"] is None:
                continue
            sm = st["smoothed"]
            new_chain, trig, max_res = straighten_chain(sm)
            ext = _extend_to_boundary(new_chain, s["outer_poly"])
            extended = (list(reversed(ext[0])) + new_chain + ext[1])
            devs = signed_devs(extended, extended[0], extended[-1])
            new_dev = max(abs(d) for d in devs)
            if trig:
                triggered += 1
            rows.append({
                "name": name, "surface": si,
                "triggered": trig, "max_residual": round(max_res, 3),
                "base_dev": b["max_dev_ext"],
                "new_dev": round(new_dev, 3),
                "delta": round(new_dev - b["max_dev_ext"], 3),
                "base_bow": b["max_dev_smooth"],
            })
    trig_rows = [r for r in rows if r["triggered"]]
    base_devs = sorted(r["base_dev"] for r in trig_rows)
    new_devs = sorted(r["new_dev"] for r in trig_rows)
    n = len(trig_rows)
    print(f"surfaces measured: {len(rows)}; straightening triggered: "
          f"{triggered} ({100.0 * triggered / max(1, len(rows)):.0f}%)")
    if n:
        print(f"triggered subset, channel dev from chord:")
        print(f"  baseline: median {base_devs[n//2]:.3f}u, "
              f"p90 {base_devs[int(0.9*n)]:.3f}u, "
              f"max {base_devs[-1]:.3f}u")
        print(f"  fixed:    median {new_devs[n//2]:.3f}u, "
              f"p90 {new_devs[int(0.9*n)]:.3f}u, "
              f"max {new_devs[-1]:.3f}u")
        print(f"  mean delta: "
              f"{sum(r['delta'] for r in trig_rows)/n:+.3f}u")
        print(f"  worsened (>+0.05u): "
              f"{sum(1 for r in trig_rows if r['delta'] > 0.05)}; "
              f"improved (<-0.05u): "
              f"{sum(1 for r in trig_rows if r['delta'] < -0.05)}")
        print("  worst baseline devs, before -> after:")
        for r in sorted(trig_rows, key=lambda r: -r["base_dev"])[:10]:
            print(f"    {r['name']:22s} {r['base_dev']:.3f} -> "
                  f"{r['new_dev']:.3f} (residual {r['max_residual']:.3f})")
    # Non-triggered: confirm the fix leaves curved bridges alone.
    nontrig = [r for r in rows if not r["triggered"]]
    print(f"non-triggered: {len(nontrig)} (dev unchanged by "
          f"construction; max residual range "
          f"{min(r['max_residual'] for r in nontrig):.3f}-"
          f"{max(r['max_residual'] for r in nontrig):.3f}u)")
    with open(os.path.join(ROOT, "topology",
                           "cut-curve-fix-data.json"), "w") as f:
        json.dump({"triggered": triggered, "rows": rows}, f, indent=1)


def part_b(base_path, fixed_path):
    base = json.load(open(base_path))
    fixed = json.load(open(fixed_path))
    ba, fa = base["aggregate"], fixed["aggregate"]
    print("aggregate (312 CUT icons only):")
    for k in ("match", "match_rate", "struct_match",
              "struct_match_rate", "xor_median", "xor_mean",
              "xor_p90", "xor_max"):
        print(f"  {k}: {ba.get(k)} -> {fa.get(k)}")
    print(f"  categories baseline: {ba.get('categories')}")
    print(f"  categories fixed:    {fa.get('categories')}")
    brec, frec = base["records"], fixed["records"]
    flips_gain, flips_loss, xor_deltas = [], [], []
    for name in brec:
        if name not in frec:
            continue
        b, f = brec[name], frec[name]
        xor_deltas.append(f["xor_area"] - b["xor_area"])
        bmatch = b["category"] == "MATCH"
        fmatch = f["category"] == "MATCH"
        if fmatch and not bmatch:
            flips_gain.append(name)
        elif bmatch and not fmatch:
            flips_loss.append(name)
        if f["struct_match"] != b["struct_match"]:
            print(f"  STRUCT FLIP {name}: {b['struct_match']} -> "
                  f"{f['struct_match']} (gen {b['gen_surfaces']}s/"
                  f"{b['gen_holes']}h -> {f['gen_surfaces']}s/"
                  f"{f['gen_holes']}h)")
    xd = sorted(xor_deltas)
    n = len(xd)
    print(f"per-icon XOR delta: median {xd[n//2]:+.2f}, "
          f"mean {sum(xd)/n:+.2f}, improved "
          f"{sum(1 for d in xd if d < -0.5)}, worsened "
          f"{sum(1 for d in xd if d > 0.5)}")
    print(f"MATCH flips: gained {len(flips_gain)} {flips_gain}; "
          f"lost {len(flips_loss)} {flips_loss}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", nargs=2, metavar=("BASE", "FIXED"))
    args = ap.parse_args()
    if args.compare:
        part_b(args.compare[0], args.compare[1])
    else:
        part_a()
