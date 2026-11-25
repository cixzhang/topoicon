#!/usr/bin/env python3
"""Build the before/after comparison tables for topology/SIZE.md.

Before = topology/size-v2-baseline.json (v1 models vs SVG files).
After  = the optimized v2 models: per-icon STANDALONE cost (the icon's
v2 JSON + the loop-table entries it references — what a single-icon
file would ship) and whole-file amortized cost.

Comparisons (per set; Lucide is the headline):
  (i)   one outline master vs one outline SVG file
  (ii)  all variants for one icon vs all variant SVG files (icons
        shipping every variant only)
  (iii) one model icon vs the SVG files for equivalent coverage:
        3 weights x 2 sizes x 3 variants = 18 discrete files
        (weights/sizes as separate files because weight is baked
        geometry for filled/duotone and opsz geometry differs at
        small sizes; see SIZE.md for the outline stroke-width caveat)

Also: whole-set delivery (v2 whole-file gzip vs the upstream SVG
sprites) and the WOFF2 comparison.

Usage: .venv/bin/python topology/measure_size_v2_after.py
Output: topology/size-v2-after.json (plus printed tables)
"""
import gzip
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from optimize_model import standalone_sizes, standalone_master_sizes  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")

SETS = ("lucide", "phosphor", "heroicons")
# Variants per set (must all be present for comparison (ii)).
VARIANTS = {"lucide": ("outline", "filled", "duotone"),
            "phosphor": ("outline", "filled", "duotone"),
            "heroicons": ("outline", "filled", "solid-mini")}
SCENARIO_FILES = 18  # 3 weights x 2 sizes x 3 variants


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def stats(vals):
    vals = sorted(vals)
    return {"n": len(vals), "total": sum(vals),
            "mean": round(statistics.mean(vals), 1) if vals else None,
            "median": statistics.median(vals) if vals else None}


def main():
    baseline = json.load(open(os.path.join(
        ROOT, "topology", "size-v2-baseline.json")))
    out = {"sets": {}}
    for set_name in SETS:
        base = baseline["sets"][set_name]
        with open(os.path.join(MODEL_DIR,
                               f"{set_name}-model-opt.json")) as f:
            model2 = json.load(f)
        with open(os.path.join(MODEL_DIR,
                               f"{set_name}-model-opt.json"), "rb") as f:
            raw2 = f.read()
        sa = standalone_sizes(model2)
        sm = standalone_master_sizes(model2, "outline")
        variants = VARIANTS[set_name]
        full = [n for n, icon in model2["icons"].items()
                if all(v in icon["variants"] for v in variants)]

        # (i) one outline master vs one outline SVG.
        i_after_raw = stats([sm[n][0] for n in sm])
        i_after_gz = stats([sm[n][1] for n in sm])
        # (ii) all variants, icons shipping every variant.
        ii_after_raw = stats([sa[n][0] for n in full])
        ii_after_gz = stats([sa[n][1] for n in full])
        # (iii) scenario: 18 SVG files vs one model icon (all-variant
        # icons; the SVG side is 6x the all-variant SVG sum: 3 weights
        # x 2 sizes, each needing the full variant set as files).
        svg_all_gz = base["svg_all_variants"]["gzip"]
        svg_all_raw = base["svg_all_variants"]["raw"]
        iii_svg_gz = {"mean": round(svg_all_gz["mean"] * 6, 1),
                      "median": round(svg_all_gz["median"] * 6, 1)}
        iii_svg_raw = {"mean": round(svg_all_raw["mean"] * 6, 1),
                       "median": round(svg_all_raw["median"] * 6, 1)}
        iii_model_gz_before = base["model_all_variants"]["gzip"]
        iii_model_raw_before = base["model_all_variants"]["raw"]

        out["sets"][set_name] = {
            "whole_file_v2": {"raw": len(raw2), "gzip": gz(raw2),
                              "icons": len(model2["icons"]),
                              "gzip_per_icon_amortized": round(
                                  gz(raw2) / len(model2["icons"]), 1)},
            "standalone_outline": {"raw": i_after_raw, "gzip": i_after_gz},
            "standalone_all_variants": {"raw": ii_after_raw,
                                        "gzip": ii_after_gz,
                                        "icons": len(full)},
            "scenario_18_files_svg": {"raw": iii_svg_raw,
                                      "gzip": iii_svg_gz},
            "model_all_variants_before": {
                "raw": iii_model_raw_before, "gzip": iii_model_gz_before},
            "svg_all_variants": {"raw": svg_all_raw, "gzip": svg_all_gz},
            "outline_master_before": base["model_outline_master"],
            "svg_outline": base["svg_per_file"]["outline"],
        }

    # Whole-set SVG sprite baselines (Lucide; the realistic bundle).
    sprites = {}
    for label, p in (("lucide_outline_sprite",
                      "node_modules/lucide-static/sprite.svg"),
                     ("lucide_extended_sprite",
                      "node_modules/lucide-extended-static/sprite.svg")):
        d = open(os.path.join(ROOT, p), "rb").read()
        sprites[label] = {"raw": len(d), "gzip": gz(d)}
    out["sprites"] = sprites
    out["woff2"] = baseline["woff2"]
    out["scenario"] = baseline["scenario"]

    out_path = os.path.join(ROOT, "topology", "size-v2-after.json")
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)

    # Printed summary tables.
    for set_name in SETS:
        r = out["sets"][set_name]
        print("=" * 72)
        print(set_name.upper(), "— gzip bytes/icon (mean), before -> after")
        b = r["outline_master_before"]["gzip"]["mean"]
        a = r["standalone_outline"]["gzip"]["mean"]
        s = r["svg_outline"]["gzip"]["mean"]
        print(f"(i)   one outline master: model {b} -> {a}  vs SVG {s}  "
              f"({a / s:.2f}x)")
        b = r["model_all_variants_before"]["gzip"]["mean"]
        a = r["standalone_all_variants"]["gzip"]["mean"]
        s = r["svg_all_variants"]["gzip"]["mean"]
        print(f"(ii)  all variants:       model {b} -> {a}  vs SVG {s}  "
              f"({a / s:.2f}x)")
        b = r["model_all_variants_before"]["gzip"]["mean"]
        a = r["standalone_all_variants"]["gzip"]["mean"]
        s = r["scenario_18_files_svg"]["gzip"]["mean"]
        print(f"(iii) 18-file scenario:   model {b} -> {a}  vs SVG {s}  "
              f"({a / s:.2f}x)")
        print(f"      whole file: v2 gzip {r['whole_file_v2']['gzip']} "
              f"({r['whole_file_v2']['gzip_per_icon_amortized']} B/icon)")
    print("sprites:", json.dumps(sprites))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
