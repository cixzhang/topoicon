#!/usr/bin/env python3
"""Part 1 measurements for the compactness proof (topology/SIZE.md).

Compares the shipped topological model JSONs (version 1) against the
upstream SVG files they were encoded from, on three coverage-equivalent
comparisons, plus the WOFF2 font comparison. All numbers are measured
from the files on disk — no estimates.

  (i)   ONE master vs ONE SVG file (outline master vs outline SVG).
  (ii)  ALL variants in the model for one icon vs ALL variant SVG
        files for that icon (outline + filled + duotone).
  (iii) Model + axes vs the SVG files needed for equivalent coverage:
        a concrete scenario of 3 weights x 2 sizes x 3 variants = 18
        discrete SVG files per icon, vs one model icon with continuous
        weight/opsz axes. (Sizes don't need separate files for plain
        scaling — but opsz-optimized small-size geometry does; the
        scenario counts the 16px-optimized variant as a second file.)

Also: whole-file gzip (shared dictionary) for both sides, per-icon
individual-gzip distributions, node counts, the critical-block share
of the Lucide model, and WOFF2 per-glyph shares.

Usage: .venv/bin/python topology/measure_size_v2.py
Output: topology/size-v2-baseline.json (plus printed tables)
"""
import gzip
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")

SETS = {
    "lucide": {
        "svg": {
            "outline": ("node_modules/lucide-static/icons", "{name}.svg"),
            "filled": ("node_modules/lucide-extended-static/icons",
                       "{name}-filled.svg"),
            "duotone": ("node_modules/lucide-extended-static/icons",
                        "{name}-duotone.svg"),
        },
    },
    "phosphor": {
        "svg": {
            "outline": ("node_modules/@phosphor-icons/core/assets/regular",
                        "{name}.svg"),
            "filled": ("node_modules/@phosphor-icons/core/assets/fill",
                       "{name}-fill.svg"),
            "duotone": ("node_modules/@phosphor-icons/core/assets/duotone",
                        "{name}-duotone.svg"),
        },
    },
    "heroicons": {
        "svg": {
            "outline": ("node_modules/heroicons/24/outline", "{name}.svg"),
            "filled": ("node_modules/heroicons/24/solid", "{name}.svg"),
            "solid-mini": ("node_modules/heroicons/20/solid", "{name}.svg"),
        },
    },
}

# Scenario (iii): discrete files needed for equivalent coverage.
SCENARIO_WEIGHTS = 3
SCENARIO_SIZES = 2  # 24px + one opsz-optimized small size


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def compact(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def stats(vals):
    vals = sorted(vals)
    return {"n": len(vals), "total": sum(vals),
            "mean": round(statistics.mean(vals), 1) if vals else None,
            "median": statistics.median(vals) if vals else None}


def count_nodes(master):
    n = 0
    for s in master["surfaces"]:
        n += len(s["outer"])
        for h in s["holes"]:
            n += len(h)
    return n


def svg_stats_for_set(cfg, names):
    """Per-variant per-file SVG byte stats for the given icon names."""
    out = {}
    for variant, (rel_dir, pattern) in cfg["svg"].items():
        raw, gzb = [], []
        missing = []
        for name in names:
            p = os.path.join(ROOT, rel_dir, pattern.format(name=name))
            if not os.path.exists(p):
                missing.append(name)
                continue
            data = open(p, "rb").read()
            raw.append(len(data))
            gzb.append(gz(data))
        out[variant] = {"raw": stats(raw), "gzip": stats(gzb),
                        "missing": len(missing)}
    return out


def measure_set(set_name):
    cfg = SETS[set_name]
    path = os.path.join(MODEL_DIR, f"{set_name}-model.json")
    with open(path) as f:
        model = json.load(f)
    icons = model["icons"]
    names = sorted(icons)

    with open(path, "rb") as f:
        raw_file = f.read()
    whole = {"raw_bytes": len(raw_file), "gzip_bytes": gz(raw_file),
             "icons": len(names),
             "gzip_per_icon_amortized": round(gz(raw_file) / len(names), 1)}

    # Per-icon model serializations (individual gzip: the per-icon
    # delivery cost if icons ship one file each).
    icon_raw, icon_gz = [], []
    outline_raw, outline_gz = [], []
    filled_raw, filled_gz = [], []
    nodes_outline, nodes_icon = [], []
    crit_raw = []
    variants = list(cfg["svg"])
    for name in names:
        icon = icons[name]
        doc = compact(icon)
        icon_raw.append(len(doc))
        icon_gz.append(gz(doc))
        nodes_icon.append(sum(count_nodes(v) for v in icon["variants"].values()
                              if "surfaces" in v))
        if "outline" in icon["variants"]:
            m = icon["variants"]["outline"]
            doc = compact(m)
            outline_raw.append(len(doc))
            outline_gz.append(gz(doc))
            nodes_outline.append(count_nodes(m))
            if m.get("critical"):
                crit_raw.append(len(compact(m["critical"])))
        if "filled" in icon["variants"]:
            m = icon["variants"]["filled"]
            doc = compact(m)
            filled_raw.append(len(doc))
            filled_gz.append(gz(doc))

    svg = svg_stats_for_set(cfg, names)

    # (ii) All variants: icons shipping every variant in the set.
    full_names = [n for n in names
                  if all(v in icons[n]["variants"] for v in variants)]
    both_raw, both_gz, svg_both_raw, svg_both_gz = [], [], [], []
    for name in full_names:
        doc = compact(icons[name])
        both_raw.append(len(doc))
        both_gz.append(gz(doc))
        s_raw = s_gz = 0
        for variant, (rel_dir, pattern) in cfg["svg"].items():
            p = os.path.join(ROOT, rel_dir, pattern.format(name=name))
            data = open(p, "rb").read()
            s_raw += len(data)
            s_gz += gz(data)
        svg_both_raw.append(s_raw)
        svg_both_gz.append(s_gz)

    # Whole-set SVG side, concatenated then gzipped (sprite-like lower
    # bound: the SVG files share one gzip dictionary, as the model does).
    concat = {}
    for variant, (rel_dir, pattern) in cfg["svg"].items():
        blob = b""
        n = 0
        for name in names:
            p = os.path.join(ROOT, rel_dir, pattern.format(name=name))
            if os.path.exists(p):
                blob += open(p, "rb").read()
                n += 1
        concat[variant] = {"files": n, "raw_bytes": len(blob),
                           "gzip_bytes": gz(blob)}

    return {
        "set": set_name,
        "model_whole_file": whole,
        "model_icon_all_variants": {"raw": stats(icon_raw),
                                    "gzip": stats(icon_gz)},
        "model_outline_master": {"raw": stats(outline_raw),
                                 "gzip": stats(outline_gz)},
        "model_filled_master": {"raw": stats(filled_raw),
                                "gzip": stats(filled_gz)},
        "nodes_per_outline_icon": stats(nodes_outline),
        "nodes_per_icon_all_variants": stats(nodes_icon),
        "critical_block_raw_bytes": stats(crit_raw) if crit_raw else None,
        "critical_block_total_raw": sum(crit_raw),
        "svg_per_file": svg,
        "all_variants_icons": len(full_names),
        "model_all_variants": {"raw": stats(both_raw),
                               "gzip": stats(both_gz)},
        "svg_all_variants": {"raw": stats(svg_both_raw),
                             "gzip": stats(svg_both_gz)},
        "svg_concatenated_gzip": concat,
    }


def main():
    out = {"sets": {}}
    out_path = os.path.join(ROOT, "topology", "size-v2-baseline.json")
    for set_name in ("lucide", "phosphor", "heroicons"):
        print(f"measuring {set_name} ...", flush=True)
        out["sets"][set_name] = measure_set(set_name)
        # Save incrementally: a later set failing must not lose this one.
        with open(out_path, "w") as f:
            json.dump(out, f, indent=1, sort_keys=True)

    # WOFF2 per-glyph shares (Lucide fonts in dist/).
    woff2 = {}
    for fname, glyphs in (("LucideOutline.woff2", 2410),
                          ("LucideFilled.woff2", 1810),
                          ("LucideVariable-Variable.woff2", 2410)):
        p = os.path.join(ROOT, "dist", fname)
        size = os.path.getsize(p)
        woff2[fname] = {"bytes": size, "glyphs": glyphs,
                        "bytes_per_glyph": round(size / glyphs, 1)}
    out["woff2"] = woff2
    out["scenario"] = {"weights": SCENARIO_WEIGHTS,
                       "sizes": SCENARIO_SIZES,
                       "variants": 3,
                       "files_per_icon": SCENARIO_WEIGHTS * SCENARIO_SIZES * 3}

    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
