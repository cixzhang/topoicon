#!/usr/bin/env python3
"""measure_size_curve.py — treeshaken subset size vs N, three ways.

For N in {5, 10, 20, 50, 100, 200} (first N Lucide icons
alphabetically, outline + filled variants), measure:

  (a) v2 model subset — treeshake.build_subset on lucide-model-opt.json
      (variant-aware: duotone dropped, only outline + filled kept).
  (b) equivalent individual SVG files — outline from lucide-static,
      filled from lucide-extended-static (<name>-filled.svg). Raw is
      the sum of file sizes; gzip is the sum of the individually
      gzipped files (same methodology as SIZE.md's comparisons).
  (c) font subsets — pyftsubset (fontTools) from the Lucide TTFs with
      the options in src/compile.py cmd_subset (flavor woff2, layout
      tables dropped). One subset covers one variant at one weight,
      so two columns: single (outline subset) and coverage-equivalent
      (outline + filled subsets). WOFF2 is already compressed: the
      "gzip" figure for fonts is the woff2 size itself (gzipping a
      woff2 was measured once and adds ~0.3% — see the report).

Output: prints the table, writes topology/size-curve.json (the raw
numbers) and topology/renders/size-curve.png (log-log chart).

Usage: python3 topology/measure_size_curve.py
"""

import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import treeshake  # noqa: E402  (build_subset + gz_size)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = os.path.join(ROOT, "topology")
NS = [5, 10, 20, 50, 100, 200]


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def font_subset(ttf_path, codepoints, out_path):
    """Replicates src/compile.py cmd_subset's do_subset exactly."""
    from fontTools import subset as _subset
    options = _subset.Options()
    options.flavor = "woff2"
    options.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "JSTF",
                            "MATH", "cvt ", "fpgm", "prep"]
    options.name_IDs = ["*"]
    options.notdef_outline = True
    options.recalc_bounds = True
    font = _subset.load_font(ttf_path, options)
    ss = _subset.Subsetter(options)
    ss.populate(text="".join(chr(c) for c in sorted(codepoints)))
    ss.subset(font)
    _subset.save_font(font, out_path, options)
    return os.path.getsize(out_path)


def main():
    with open(os.path.join(TOPO, "model", "lucide-model-opt.json")) as fh:
        model = json.load(fh)
    with open(os.path.join(ROOT, "dist", "codepoints.json")) as fh:
        codepoints = {n: int(c, 16)
                      for n, c in json.load(fh)["codepoints"].items()}
    names = sorted(model["icons"].keys())
    svg_outline_dir = os.path.join(
        ROOT, "node_modules", "lucide-static", "icons")
    svg_filled_dir = os.path.join(
        ROOT, "node_modules", "lucide-extended-static", "icons")
    tmp = "/tmp/size-curve"
    os.makedirs(tmp, exist_ok=True)

    rows = []
    for n in NS:
        icons = names[:n]
        wanted = {name: {"outline", "filled"} for name in icons}
        subset, _missing, _notes = treeshake.build_subset(
            model, wanted, "lucide-model-opt.json")
        subset_bytes = json.dumps(
            subset, separators=(",", ":"), ensure_ascii=False).encode()
        # (b) SVG files.
        svg_raw = svg_gz = svg_files = 0
        svg_filled_missing = 0
        for name in icons:
            for path in (os.path.join(svg_outline_dir, f"{name}.svg"),
                         os.path.join(svg_filled_dir, f"{name}-filled.svg")):
                if os.path.exists(path):
                    with open(path, "rb") as fh:
                        data = fh.read()
                    svg_raw += len(data)
                    svg_gz += gz(data)
                    svg_files += 1
                elif path.endswith("-filled.svg"):
                    svg_filled_missing += 1
        # (c) font subsets.
        cps = [codepoints[name] for name in icons if name in codepoints]
        out_size = font_subset(
            os.path.join(ROOT, "dist", "LucideOutline.ttf"), cps,
            os.path.join(tmp, f"outline-{n}.woff2"))
        fill_size = font_subset(
            os.path.join(ROOT, "dist", "LucideFilled.ttf"), cps,
            os.path.join(tmp, f"filled-{n}.woff2"))
        rows.append({
            "n": n,
            "icons_with_filled": n - svg_filled_missing,
            "svg_files": svg_files,
            "model_raw": len(subset_bytes),
            "model_gz": gz(subset_bytes),
            "model_loops": subset["subset"]["loops_included"],
            "svg_raw": svg_raw,
            "svg_gz": svg_gz,
            "font_outline": out_size,
            "font_filled": fill_size,
            "font_coverage": out_size + fill_size,
        })
        r = rows[-1]
        print(f"N={n:3d}  model {r['model_raw']:>7,} raw / "
              f"{r['model_gz']:>6,} gz ({r['model_loops']} loops) | "
              f"SVG {svg_raw:>7,} raw / {svg_gz:>6,} gz "
              f"({svg_files} files) | font outline {out_size:>6,} / "
              f"coverage {out_size + fill_size:>6,}")
    # Footnote check: gzipping a woff2 gains nothing.
    with open(os.path.join(tmp, "outline-20.woff2"), "rb") as fh:
        woff2 = fh.read()
    print(f"note: gzip(20-icon outline woff2) = {gz(woff2):,} B vs "
          f"woff2 {len(woff2):,} B "
          f"({100.0 * (gz(woff2) - len(woff2)) / len(woff2):+.1f}%)")
    with open(os.path.join(TOPO, "size-curve.json"), "w") as fh:
        json.dump(rows, fh, indent=1)
    print(f"wrote {os.path.join(TOPO, 'size-curve.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
