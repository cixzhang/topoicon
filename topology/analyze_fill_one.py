#!/usr/bin/env python3
"""Compare the 2-hole fill strategies: baseline (CUT) vs FILL_ONE.

Loads the three strategy runs (topology/fill-generated-strategy-*.json)
and reports per-strategy aggregates plus the flips vs baseline —
gains vs losses matter more than the headline numbers.

Usage: .venv/bin/python topology/analyze_fill_one.py
Output: stdout report + topology/fill-one-comparison.json
"""
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {
    "baseline": "fill-generated-strategy-baseline.json",
    "largest": "fill-generated-strategy-fill-one-largest.json",
    "island": "fill-generated-strategy-fill-one-island.json",
}


def load(name):
    with open(os.path.join(ROOT, "topology", FILES[name])) as f:
        return json.load(f)


def main():
    runs = {k: load(k) for k in FILES}
    p1 = json.load(open(os.path.join(
        ROOT, "topology", "fill-rules-data.json")))["records"]
    base = runs["baseline"]["records"]

    print("== per-strategy aggregates (post-fix baseline) ==")
    for k in ("baseline", "largest", "island"):
        a = runs[k]["aggregate"]
        cats = a["categories"]
        print(f"{k:9s} MATCH {a['match']} ({a['match_rate']:.1%})  "
              f"struct {a['struct_match']} ({a['struct_match_rate']:.1%})  "
              f"XOR med {a['xor_median']} mean {a['xor_mean']}  "
              f"AMBIGUOUS_2HOLE {cats.get('AMBIGUOUS_2HOLE', 0)}")

    # How many icons does the strategy touch at all? (2-hole narrow
    # surface => a CUT decision in the baseline run.)
    touched = [n for n, r in base.items()
               if any(d["rule"] == "CUT" for d in r["decisions"])]
    print(f"\nicons with a narrow-bridge 2-hole surface: {len(touched)}")

    # Basis split for the island-aware strategy.
    basis = {}
    for n, r in runs["island"]["records"].items():
        for d in r["decisions"]:
            if d["rule"] == "FILL_ONE":
                basis[d["basis"]] = basis.get(d["basis"], 0) + 1
    print(f"island-aware FILL_ONE decisions by basis: {basis}")

    # Right-hole rate: among 2-hole surfaces where the master
    # FILL_ONEs, did the strategy fill the same hole?
    def right_hole(run):
        ok = tot = 0
        for n, r in run["records"].items():
            rec = p1.get(n, {})
            filled = {}
            for t in rec.get("two_hole", []):
                f = [i for i, ph in enumerate(t.get("per_hole", []))
                     if ph.get("verdict") == "FILLED"]
                if t.get("outcome") == "FILL_ONE" and len(f) == 1:
                    filled[t["surface"]] = f[0]
            for d in r["decisions"]:
                if d["rule"] == "FILL_ONE" and d["surface"] in filled:
                    tot += 1
                    ok += d["filled_hole"] == filled[d["surface"]]
        return ok, tot

    for k in ("largest", "island"):
        ok, tot = right_hole(runs[k])
        print(f"{k:9s} right hole on master-FILL_ONE surfaces: "
              f"{ok}/{tot} ({ok / max(tot, 1):.1%})")

    out = {"touched": len(touched), "basis": basis}
    print("\n== flips vs baseline ==")
    for k in ("largest", "island"):
        recs = runs[k]["records"]
        gains, losses = [], []
        sgain, sloss = [], []
        dxors = []
        for n, b in base.items():
            r = recs[n]
            if not (b.get("ok") and r.get("ok")):
                continue
            dxors.append(r["xor_area"] - b["xor_area"])
            if b["category"] != "MATCH" and r["category"] == "MATCH":
                gains.append(n)
            if b["category"] == "MATCH" and r["category"] != "MATCH":
                losses.append(n)
            if not b["struct_match"] and r["struct_match"]:
                sgain.append(n)
            if b["struct_match"] and not r["struct_match"]:
                sloss.append(n)
        print(f"\n{k}: MATCH gains {len(gains)}  losses {len(losses)}"
              f"  (net {len(gains) - len(losses):+d})")
        print(f"  struct gains {len(sgain)}  losses {len(sloss)}"
              f"  (net {len(sgain) - len(sloss):+d})")
        print(f"  XOR delta: total {sum(dxors):+.1f}u²  "
              f"median {statistics.median(dxors):+.2f}  "
              f"improved {sum(1 for d in dxors if d < -0.5)}  "
              f"worsened {sum(1 for d in dxors if d > 0.5)}")
        print(f"  gains: {gains}")
        print(f"  losses: {losses}")
        out[k] = {"match_gains": gains, "match_losses": losses,
                  "struct_gains": sgain, "struct_losses": sloss,
                  "xor_total_delta": round(sum(dxors), 1),
                  "xor_median_delta": round(
                      statistics.median(dxors), 2)}
    with open(os.path.join(ROOT, "topology",
                           "fill-one-comparison.json"), "w") as f:
        json.dump(out, f, indent=1)
    print("\nwrote topology/fill-one-comparison.json")


if __name__ == "__main__":
    main()
