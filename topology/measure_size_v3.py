#!/usr/bin/env python3
"""measure_size_v3.py — v3 (munched binary) size measurements.

Three measurements, all from real runs:
  1. Whole-set: v3 raw / gzip -9 / brotli -11 for every set with a
     .bin, against the v2 files, the WOFF2 files in dist/, and the
     upstream SVG sprites (recomputed fresh from node_modules).
     Brotli is the fair transfer comparison against WOFF2, which is
     brotli-compressed internally.
  2. The size curve redone with v3: treeshaken subsets at
     N = 5/10/20/50/100/200 (first N Lucide icons alphabetically,
     outline + filled, duotone dropped — the same slice as
     measure_size_curve.py), against the baselines in
     topology/size-curve.json (v2 subset, SVG files, font subsets).
     Font baselines are REUSED, not re-derived (they don't depend on
     the model).
  3. Standalone comparisons (i)/(ii): one outline master vs one SVG
     file, and all variants vs all variant SVG files — per-icon v3
     files (icon + its loops, no provenance, no sources — the same
     methodology as optimize_model.standalone_sizes), SVG side
     recomputed fresh from the same files as SIZE.md.

Usage: python3 topology/measure_size_v3.py
Output: topology/size-v3.json (+ size-v3-curve.json for the chart)
"""
import gzip
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import encode_v3  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = os.path.join(ROOT, "topology")
MODEL_DIR = os.path.join(TOPO, "model")
NS = [5, 10, 20, 50, 100, 200]

try:
    import brotli

    def br(data, quality=11):
        return len(brotli.compress(data, quality=quality))
    HAVE_BROTLI = True
except ImportError:  # pragma: no cover
    HAVE_BROTLI = False

    def br(data, quality=11):
        return None


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def _summary(vals):
    return {"mean": round(statistics.mean(vals), 1),
            "median": statistics.median(vals),
            "n": len(vals), "total": sum(vals)}


def whole_set(set_name):
    """Whole-set sizes for one set (v3 vs v2 vs fonts vs sprites)."""
    bin_path = os.path.join(MODEL_DIR, f"{set_name}-model-v3.bin")
    with open(bin_path, "rb") as f:
        v3 = f.read()
    model3 = encode_v3.parse_model(v3)
    out = {"icons": len(model3["icons"]),
           "loops_unique": len(model3["loops"]),
           "v3_raw": len(v3), "v3_gz": gz(v3),
           "v3_brotli": br(v3),
           "v3_gz_per_icon": round(gz(v3) / len(model3["icons"]), 1),
           "v3_brotli_per_icon": (round(br(v3) / len(model3["icons"]), 1)
                                  if HAVE_BROTLI else None)}
    v2_path = os.path.join(MODEL_DIR, f"{set_name}-model-opt.json")
    if os.path.exists(v2_path):
        with open(v2_path, "rb") as f:
            v2 = f.read()
        out["v2_raw"] = len(v2)
        out["v2_gz"] = gz(v2)
        out["v2_brotli"] = br(v2)
        out["v3_vs_v2_gz"] = round(gz(v3) / gz(v2), 3)
        out["v3_vs_v2_brotli"] = (round(br(v3) / br(v2), 3)
                                  if HAVE_BROTLI else None)
    return out


def font_and_sprite_baselines():
    """WOFF2 files in dist/ + upstream sprites (fresh from disk)."""
    out = {}
    for fname in ("LucideOutline.woff2", "LucideFilled.woff2",
                  "LucideVariable-Variable.woff2"):
        p = os.path.join(ROOT, "dist", fname)
        if os.path.exists(p):
            out[fname] = os.path.getsize(p)
    out["outline_plus_filled"] = out.get("LucideOutline.woff2", 0) \
        + out.get("LucideFilled.woff2", 0)
    out["outline_filled_variable"] = out["outline_plus_filled"] \
        + out.get("LucideVariable-Variable.woff2", 0)
    sprites = {}
    for label, rel in (
            ("lucide-static sprite",
             "node_modules/lucide-static/sprite.svg"),
            ("lucide-extended-static sprite",
             "node_modules/lucide-extended-static/sprite.svg")):
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            sprites[label] = {"raw": len(data), "gz": gz(data),
                              "brotli": br(data)}
    out["sprites"] = sprites
    out["sprites_total_gz"] = sum(s["gz"] for s in sprites.values())
    out["sprites_total_brotli"] = sum(s["brotli"] for s in sprites.values()
                                      if s["brotli"] is not None)
    return out


def size_curve_v3(model3):
    """v3 treeshaken subsets at N = 5..200, merged with the v2 curve
    baselines from size-curve.json (SVG + font columns reused)."""
    with open(os.path.join(TOPO, "size-curve.json")) as f:
        baseline = {r["n"]: r for r in json.load(f)}
    names = sorted(model3["icons"].keys())
    rows = []
    for n in NS:
        icons = names[:n]
        wanted = {name: {"outline", "filled"} for name in icons}
        subset, _missing, _notes = encode_v3.build_subset_v3(
            model3, wanted, "lucide-model-v3.bin")
        data = encode_v3.serialize_subset_v3(subset)
        b = baseline[n]
        rows.append({
            "n": n,
            "v3_raw": len(data),
            "v3_gz": gz(data),
            "v3_brotli": br(data),
            "v3_loops": subset["subset"]["loops_included"],
            "v2_gz": b["model_gz"],
            "svg_gz": b["svg_gz"],
            "font_outline": b["font_outline"],
            "font_coverage": b["font_coverage"],
            "v3_vs_v2_gz": round(gz(data) / b["model_gz"], 3),
            "v3_vs_svg_gz": round(gz(data) / b["svg_gz"], 3),
            "v3_vs_font_coverage": round(gz(data) / b["font_coverage"], 3),
            "v3_vs_font_single": round(gz(data) / b["font_outline"], 3),
            "v3_brotli_vs_font_coverage": (
                round(br(data) / b["font_coverage"], 3)
                if HAVE_BROTLI else None),
            "v3_brotli_vs_font_single": (
                round(br(data) / b["font_outline"], 3)
                if HAVE_BROTLI else None),
        })
        r = rows[-1]
        print(f"N={n:3d}  v3 {r['v3_raw']:>7,} raw / {r['v3_gz']:>6,} gz / "
              f"{r['v3_brotli']:>6,} br ({r['v3_loops']} loops) | "
              f"v2 {r['v2_gz']:>6,} gz | SVG {r['svg_gz']:>6,} gz | "
              f"font cov {r['font_coverage']:>6,} / single "
              f"{r['font_outline']:>6,} | v3/font-cov "
              f"{r['v3_vs_font_coverage']:.2f}x "
              f"(br {r['v3_brotli_vs_font_coverage']:.2f}x)", flush=True)
    return rows


def standalone_v3(model3, set_name):
    """Per-icon standalone v3 files: (i) one outline master, (ii) all
    variants. SVG side recomputed fresh. Returns the comparison table
    (v2 numbers come from size-v2-after.json, read by the caller)."""
    import copy
    svg_outline_dir = os.path.join(
        ROOT, "node_modules", "lucide-static", "icons")
    svg_filled_dir = os.path.join(
        ROOT, "node_modules", "lucide-extended-static", "icons")
    if set_name == "phosphor":
        svg_outline_dir = os.path.join(
            ROOT, "node_modules", "@phosphor-icons", "core", "assets",
            "regular")
        svg_filled_dir = os.path.join(
            ROOT, "node_modules", "@phosphor-icons", "core", "assets",
            "fill")
    out_i_raw, out_i_gz, out_i_br = [], [], []
    out_ii_raw, out_ii_gz, out_ii_br = [], [], []
    svg_i_raw, svg_i_gz = [], []
    svg_ii_raw, svg_ii_gz = [], []
    for name in sorted(model3["icons"]):
        icon = model3["icons"][name]
        # (i) outline master only.
        sub, _, _ = encode_v3.build_subset_v3(
            model3, {name: {"outline"}}, "lucide-model-v3.bin")
        mini = {k: v for k, v in sub.items() if k != "subset"}
        mini["sources"] = {}
        data = encode_v3.serialize_model(mini)
        out_i_raw.append(len(data))
        out_i_gz.append(gz(data))
        out_i_br.append(br(data))
        # (ii) all variants (only icons shipping every variant, as in
        # SIZE.md: Lucide 1,580 ship outline+filled+duotone).
        n_variants = len(icon["variants"])
        full = {"lucide": 3, "phosphor": 3, "heroicons": 3}[set_name]
        if n_variants == full:
            sub, _, _ = encode_v3.build_subset_v3(
                model3, {name: None}, "lucide-model-v3.bin")
            mini = {k: v for k, v in sub.items() if k != "subset"}
            mini["sources"] = {}
            data = encode_v3.serialize_model(mini)
            out_ii_raw.append(len(data))
            out_ii_gz.append(gz(data))
            out_ii_br.append(br(data))
        # SVG side.
        if set_name == "lucide":
            o_path = os.path.join(svg_outline_dir, f"{name}.svg")
            f_path = os.path.join(svg_filled_dir, f"{name}-filled.svg")
            d_path = os.path.join(svg_filled_dir, f"{name}-duotone.svg")
        elif set_name == "phosphor":
            o_path = os.path.join(svg_outline_dir, f"{name}.svg")
            f_path = os.path.join(svg_filled_dir, f"{name}-fill.svg")
            d_path = os.path.join(
                ROOT, "node_modules", "@phosphor-icons", "core",
                "assets", "duotone", f"{name}-duotone.svg")
        else:
            o_path = os.path.join(
                ROOT, "node_modules", "heroicons", "24", "outline",
                f"{name}.svg")
            f_path = os.path.join(
                ROOT, "node_modules", "heroicons", "24", "solid",
                f"{name}.svg")
            d_path = os.path.join(
                ROOT, "node_modules", "heroicons", "20", "solid",
                f"{name}.svg")
        o_data = open(o_path, "rb").read() if os.path.exists(o_path) else b""
        svg_i_raw.append(len(o_data))
        svg_i_gz.append(gz(o_data))
        if n_variants == full:
            ii_raw = len(o_data)
            ii_gz = gz(o_data)
            for p in (f_path, d_path):
                if os.path.exists(p):
                    d = open(p, "rb").read()
                    ii_raw += len(d)
                    ii_gz += gz(d)
            svg_ii_raw.append(ii_raw)
            svg_ii_gz.append(ii_gz)
    return {
        "i_outline": {
            "v3_raw": _summary(out_i_raw), "v3_gz": _summary(out_i_gz),
            "v3_brotli": _summary(out_i_br),
            "svg_raw": _summary(svg_i_raw), "svg_gz": _summary(svg_i_gz),
            "v3_vs_svg_gz": round(statistics.mean(out_i_gz)
                                  / statistics.mean(svg_i_gz), 3),
            "v3_vs_svg_raw": round(statistics.mean(out_i_raw)
                                   / statistics.mean(svg_i_raw), 3),
            "v3_brotli_vs_svg_gz": round(statistics.mean(out_i_br)
                                         / statistics.mean(svg_i_gz), 3),
        },
        "ii_all_variants": {
            "v3_raw": _summary(out_ii_raw), "v3_gz": _summary(out_ii_gz),
            "v3_brotli": _summary(out_ii_br),
            "svg_raw": _summary(svg_ii_raw), "svg_gz": _summary(svg_ii_gz),
            "v3_vs_svg_gz": round(statistics.mean(out_ii_gz)
                                  / statistics.mean(svg_ii_gz), 3),
            "v3_vs_svg_raw": round(statistics.mean(out_ii_raw)
                                   / statistics.mean(svg_ii_raw), 3),
            "v3_brotli_vs_svg_gz": round(statistics.mean(out_ii_br)
                                         / statistics.mean(svg_ii_gz), 3),
        },
    }


def main():
    out = {"brotli_available": HAVE_BROTLI, "sets": {}}
    sets = ["lucide", "phosphor", "heroicons"]
    have = [s for s in sets
            if os.path.exists(os.path.join(MODEL_DIR,
                                           f"{s}-model-v3.bin"))]
    print(f"sets with v3 binaries: {have}")
    for set_name in have:
        print(f"--- {set_name} whole-set ---")
        out["sets"][set_name] = {"whole": whole_set(set_name)}
        w = out["sets"][set_name]["whole"]
        print(f"  v3 raw {w['v3_raw']:,} / gz {w['v3_gz']:,} "
              f"({w['v3_gz_per_icon']} B/icon) / brotli "
              f"{w['v3_brotli']:,} ({w['v3_brotli_per_icon']} B/icon); "
              f"v2 gz {w.get('v2_gz'):,}, ratio {w.get('v3_vs_v2_gz')}x")
    out["font_sprite_baselines"] = font_and_sprite_baselines()
    b = out["font_sprite_baselines"]
    print(f"font baselines: outline {b['LucideOutline.woff2']:,} / filled "
          f"{b['LucideFilled.woff2']:,} / variable "
          f"{b['LucideVariable-Variable.woff2']:,} / o+f "
          f"{b['outline_plus_filled']:,} / o+f+v "
          f"{b['outline_filled_variable']:,} / sprites gz "
          f"{b['sprites_total_gz']:,}")
    if "lucide" in have:
        with open(os.path.join(MODEL_DIR, "lucide-model-v3.bin"),
                  "rb") as f:
            model3 = encode_v3.parse_model(f.read())
        print("--- lucide size curve (v3) ---")
        rows = size_curve_v3(model3)
        out["size_curve_v3"] = rows
        with open(os.path.join(TOPO, "size-v3-curve.json"), "w") as f:
            json.dump(rows, f, indent=1)
        print(f"wrote {os.path.join(TOPO, 'size-v3-curve.json')}")
        print("--- lucide standalone (i)/(ii) ---")
        sa = standalone_v3(model3, "lucide")
        out["sets"]["lucide"]["standalone"] = sa
        i, ii = sa["i_outline"], sa["ii_all_variants"]
        print(f"  (i) outline: v3 gz mean {i['v3_gz']['mean']} vs SVG "
              f"{i['svg_gz']['mean']} = {i['v3_vs_svg_gz']}x "
              f"(brotli {i['v3_brotli_vs_svg_gz']}x); raw "
              f"{i['v3_vs_svg_raw']}x")
        print(f"  (ii) all variants: v3 gz mean {ii['v3_gz']['mean']} vs "
              f"SVG {ii['svg_gz']['mean']} = {ii['v3_vs_svg_gz']}x "
              f"(brotli {ii['v3_brotli_vs_svg_gz']}x); raw "
              f"{ii['v3_vs_svg_raw']}x")
    out_path = os.path.join(TOPO, "size-v3.json")
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
