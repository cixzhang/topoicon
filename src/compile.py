#!/usr/bin/env python3
"""Lucide font-icon compiler — CLI.

Subcommands:
  static    Build LucideOutline + LucideFilled static fonts (TTF + WOFF2)
            + CSS + JSON codepoint map + TS types.
  variable  Build a variable-weight font from stroke-width masters.
  subset    Build subset examples + unicode-range sliced CSS.
  demo      Generate the demo HTML page from built fonts.

All paths are relative to the project root.
"""
import argparse
import json
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_font import (PUA_START, assign_codepoints, build_font, save_woff2,
                        union_paths)
from convert import convert_svg, path_to_pen_ops, pen_ops_to_path
import emit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUCIDE_DIR = os.path.join(ROOT, "node_modules/lucide-static/icons")
EXTENDED_DIR = os.path.join(ROOT, "node_modules/lucide-extended-static/icons")
DIST = os.path.join(ROOT, "dist")


def list_icons(directory, suffix=".svg"):
    return sorted(f[: -len(suffix)] for f in os.listdir(directory)
                  if f.endswith(suffix))


def _convert_one(args):
    """Worker: convert one icon file.

    Returns (name, [pen-ops lists], warnings, dropped) — pathops.Path
    objects are not picklable, so outlines cross the process boundary as
    pen ops (exact round-trip) and are rebuilt in the parent.

    union: merge the icon's shapes into one outline via boolean union.
    The union re-topologizes differently at different stroke widths, so
    variable-font masters are built with union=False (overlapping
    contours render identically under nonzero winding, and skipping the
    union roughly doubles cross-width point-compatibility).
    """
    path, params, union = args
    name = os.path.basename(path)
    name = name[: -len(".svg")]
    for suf in ("-filled", "-duotone"):
        if name.endswith(suf):
            name = name[: -len(suf)]
    try:
        r = convert_svg(open(path).read(), **params)
        if union:
            u, dropped = union_paths(r["paths"])
            paths = [u] if u is not None else r["paths"]
        else:
            paths, dropped = r["paths"], 0
        ops = [path_to_pen_ops(p) for p in paths]
        if not ops or not all(ops):
            return (name, None, ["FAILED: empty path data after serialization"], dropped)
        return (name, ops, r["warnings"], dropped)
    except Exception as e:  # noqa: BLE001 - report per-icon failures
        return (name, None, [f"FAILED: {e}"], 0)


def convert_set(file_list, params, workers=4, union=True):
    """Convert a list of SVG paths in parallel. Returns {name: paths}."""
    glyph_paths = {}
    warnings = {}
    failed = []
    dropped_total = 0
    with Pool(workers) as pool:
        for name, ops_list, warns, dropped in pool.imap_unordered(
                _convert_one, [(p, params, union) for p in file_list],
                chunksize=16):
            dropped_total += dropped
            if ops_list is None:
                failed.append((name, warns))
                continue
            glyph_paths[name] = [pen_ops_to_path(o) for o in ops_list]
            # Validate the round-trip: re-parsed outlines must be non-empty.
            if not glyph_paths[name] or all(
                    p.bounds is None or p.area == 0 for p in glyph_paths[name]):
                failed.append((name, ["FAILED: empty outlines after round-trip"]))
                del glyph_paths[name]
                continue
            if warns:
                warnings[name] = warns
    return glyph_paths, warnings, failed, dropped_total


def cmd_static(args):
    os.makedirs(DIST, exist_ok=True)
    t0 = time.time()
    outline_names = list_icons(LUCIDE_DIR)
    if args.limit:
        outline_names = outline_names[: args.limit]
    print(f"outline icons: {len(outline_names)}")
    glyphs, warns, failed, dropped = convert_set(
        [os.path.join(LUCIDE_DIR, n + ".svg") for n in outline_names],
        {"stroke_width": 2, "linejoin": "round", "linecap": "round"},
        workers=args.workers)
    print(f"  converted {len(glyphs)} (failed {len(failed)}, "
          f"tiny contours dropped {dropped}) in {time.time() - t0:.1f}s")
    for n, w in failed[:10]:
        print(f"  FAILED {n}: {w}")
    codepoints = assign_codepoints(glyphs.keys())
    ttf = os.path.join(DIST, "LucideOutline.ttf")
    _, report = build_font("LucideOutline", glyphs, codepoints, ttf)
    save_woff2(ttf, os.path.join(DIST, "LucideOutline.woff2"))
    print(f"  LucideOutline.ttf {os.path.getsize(ttf)}B, "
          f"woff2 {os.path.getsize(os.path.join(DIST, 'LucideOutline.woff2'))}B")

    t0 = time.time()
    filled_names = list_icons(EXTENDED_DIR, "-filled.svg")
    if args.limit:
        filled_names = filled_names[: args.limit]
    print(f"filled icons: {len(filled_names)}")
    glyphs_f, warns_f, failed_f, dropped_f = convert_set(
        [os.path.join(EXTENDED_DIR, n + "-filled.svg") for n in filled_names],
        {}, workers=args.workers)
    print(f"  converted {len(glyphs_f)} (failed {len(failed_f)}, "
          f"tiny contours dropped {dropped_f}) in {time.time() - t0:.1f}s")
    for n, w in failed_f[:10]:
        print(f"  FAILED {n}: {w}")
    # Filled uses the SAME codepoints as outline where names overlap.
    codepoints_f = {n: codepoints[n] for n in glyphs_f if n in codepoints}
    missing = [n for n in glyphs_f if n not in codepoints]
    if missing:
        # Names only in the filled set get fresh PUA slots after the outline block.
        nxt = PUA_START + len(codepoints)
        for n in sorted(missing):
            codepoints_f[n] = nxt
            nxt += 1
        print(f"  {len(missing)} filled-only names assigned fresh codepoints")
    ttf_f = os.path.join(DIST, "LucideFilled.ttf")
    _, report_f = build_font("LucideFilled", glyphs_f, codepoints_f, ttf_f)
    save_woff2(ttf_f, os.path.join(DIST, "LucideFilled.woff2"))
    print(f"  LucideFilled.ttf {os.path.getsize(ttf_f)}B, "
          f"woff2 {os.path.getsize(os.path.join(DIST, 'LucideFilled.woff2'))}B")

    # Shared codepoint map: union, outline codepoints win on overlap.
    merged = dict(codepoints)
    merged.update(codepoints_f)
    with open(os.path.join(DIST, "codepoints.json"), "w") as f:
        f.write(emit.codepoint_map_json(
            merged, "Lucide",
            extra={"outline_count": len(glyphs),
                   "filled_count": len(glyphs_f)}))
    with open(os.path.join(DIST, "lucide-icons.d.ts"), "w") as f:
        f.write(emit.ts_types(merged, "Lucide"))
    with open(os.path.join(DIST, "lucide.css"), "w") as f:
        f.write(emit.static_css(
            "LucideOutline", "LucideFilled", merged,
            {"LucideOutline": "LucideOutline.woff2",
             "LucideFilled": "LucideFilled.woff2"}))
    with open(os.path.join(DIST, "build-report.json"), "w") as f:
        json.dump({"outline": report, "filled": report_f,
                   "outline_warnings": warns, "filled_warnings": warns_f,
                   "outline_failed": failed, "filled_failed": failed_f},
                  f, indent=1)
    print("wrote dist/codepoints.json, dist/lucide-icons.d.ts, dist/lucide.css")


def cmd_sharp(args):
    """Build LucideOutlineSharp (miter joins / butt caps) — the radius axis
    as a static font, since round vs sharp masters are only 4.2%
    point-compatible as a variable axis (see FINDINGS.md §4)."""
    os.makedirs(DIST, exist_ok=True)
    t0 = time.time()
    outline_names = list_icons(LUCIDE_DIR)
    if args.limit:
        outline_names = outline_names[: args.limit]
    print(f"sharp outline icons: {len(outline_names)}")
    glyphs, warns, failed, dropped = convert_set(
        [os.path.join(LUCIDE_DIR, n + ".svg") for n in outline_names],
        {"stroke_width": 2, "linejoin": "miter", "linecap": "butt"},
        workers=args.workers)
    print(f"  converted {len(glyphs)} (failed {len(failed)}, "
          f"tiny contours dropped {dropped}) in {time.time() - t0:.1f}s")
    for n, w in failed[:10]:
        print(f"  FAILED {n}: {w}")
    # Codepoints MUST come from the full outline name list, not the
    # converted subset: two dot icons (signal-zero, wifi-zero) vanish
    # under butt caps, and reassigning from the reduced set would shift
    # every later icon's codepoint out of alignment with LucideOutline.
    codepoints = assign_codepoints(outline_names)
    codepoints = {n: codepoints[n] for n in glyphs}
    ttf = os.path.join(DIST, "LucideOutlineSharp.ttf")
    _, report = build_font("LucideOutlineSharp", glyphs, codepoints, ttf)
    save_woff2(ttf, os.path.join(DIST, "LucideOutlineSharp.woff2"))
    print(f"  LucideOutlineSharp.ttf {os.path.getsize(ttf)}B, "
          f"woff2 {os.path.getsize(os.path.join(DIST, 'LucideOutlineSharp.woff2'))}B")
    with open(os.path.join(DIST, "lucide-sharp.css"), "w") as f:
        f.write(
            "/* LucideOutlineSharp — radius axis as a static font. */\n"
            "/* Same codepoints as LucideOutline; switching round<->sharp */\n"
            "/* is a font-family swap: --icon-family: 'LucideOutlineSharp'. */\n\n"
            "@font-face {\n"
            "  font-family: 'LucideOutlineSharp';\n"
            "  src: url('LucideOutlineSharp.woff2') format('woff2');\n"
            "  font-display: block;\n"
            "}\n")
    with open(os.path.join(DIST, "sharp-report.json"), "w") as f:
        json.dump({"glyphs": len(glyphs), "failed": failed,
                   "warnings": warns, "report": report}, f, indent=1)
    print("wrote dist/LucideOutlineSharp.woff2 + dist/lucide-sharp.css")


def cmd_variable(args):
    """Build LucideVariable (wght 300-700) + compat reports for all axes."""
    import random

    import variable as varmod
    from build_font import paths_to_glyph

    outline_names = list_icons(LUCIDE_DIR)
    if args.limit:
        outline_names = outline_names[: args.limit]
    codepoints = assign_codepoints(outline_names)

    def convert_outline(params, label):
        t0 = time.time()
        print(f"{label}...")
        glyphs, _w, failed, dropped = convert_set(
            [os.path.join(LUCIDE_DIR, n + ".svg") for n in outline_names],
            params, workers=args.workers, union=False)
        print(f"  {len(glyphs)} converted ({len(failed)} failed, "
              f"{dropped} tiny dropped) in {time.time() - t0:.1f}s")
        return glyphs

    # Weight masters: stroke width 1.5 / 2 / 3 -> wght 300 / 400 / 700.
    m_light = convert_outline(
        {"stroke_width": 1.5, "linejoin": "round", "linecap": "round"},
        "weight master wght=300 (stroke 1.5)")
    m_default = convert_outline(
        {"stroke_width": 2, "linejoin": "round", "linecap": "round"},
        "weight master wght=400 (stroke 2, default)")
    m_bold = convert_outline(
        {"stroke_width": 3, "linejoin": "round", "linecap": "round"},
        "weight master wght=700 (stroke 3)")

    # All masters must share the exact glyph set for varLib.
    common = sorted(set(m_light) & set(m_default) & set(m_bold))
    dropped_names = sorted(set(outline_names) - set(common))
    if dropped_names:
        print(f"  {len(dropped_names)} icons missing from a master, "
              f"excluded from the variable font: {dropped_names[:10]}")
        m_light = {n: m_light[n] for n in common}
        m_default = {n: m_default[n] for n in common}
        m_bold = {n: m_bold[n] for n in common}
        # Keep the ORIGINAL codepoints (subset, don't reassign) so the
        # variable font stays codepoint-compatible with the static fonts.
        codepoints = {n: codepoints[n] for n in common}

    def to_glyphs(glyph_paths):
        # canonicalize=True materializes implied on-curve points so
        # masters get identical flag patterns for identical geometry.
        return {n: paths_to_glyph(ps, canonicalize=True)
                for n, ps in glyph_paths.items()}

    g_light, g_default, g_bold = (to_glyphs(m_light), to_glyphs(m_default),
                                  to_glyphs(m_bold))
    comp_light, incompat_light = varmod.compat_report(g_default, g_light)
    comp_bold, incompat_bold = varmod.compat_report(g_default, g_bold)
    both = sorted(set(comp_light) & set(comp_bold))
    print(f"wght compat vs default: light {len(comp_light)}/{len(g_default)}, "
          f"bold {len(comp_bold)}/{len(g_default)}, "
          f"both {len(both)}/{len(g_default)}")

    t0 = time.time()
    print("building variable font with varLib...")
    var_path, stats = varmod.build_variable_font(
        "LucideVariable",
        [(300, "Light", g_light), (400, "Regular", g_default),
         (700, "Bold", g_bold)],
        codepoints, DIST)
    print(f"  built in {time.time() - t0:.1f}s; frozen: {stats['frozen']}")
    print(f"  LucideVariable-Variable.ttf "
          f"{os.path.getsize(var_path)}B, woff2 "
          f"{os.path.getsize(os.path.join(DIST, 'LucideVariable-Variable.woff2'))}B")

    # Radius axis test: miter joins / butt caps at the default weight.
    m_sharp = convert_outline(
        {"stroke_width": 2, "linejoin": "miter", "linecap": "butt"},
        "radius master (miter joins, butt caps)")
    g_sharp = to_glyphs(m_sharp)
    comp_sharp, incompat_sharp = varmod.compat_report(g_default, g_sharp)
    print(f"radius compat (round vs miter/butt): "
          f"{len(comp_sharp)}/{len(g_default)}")

    # Filled weight-via-offset test on a 200-icon sample.
    filled_names = list_icons(EXTENDED_DIR, "-filled.svg")
    sample = sorted(random.Random(42).sample(filled_names, 200))

    def convert_filled(params, label):
        t0 = time.time()
        print(f"{label}...")
        glyphs, warns, failed, dropped = convert_set(
            [os.path.join(EXTENDED_DIR, n + "-filled.svg") for n in sample],
            params, workers=args.workers, union=False)
        print(f"  {len(glyphs)} converted ({len(failed)} failed) "
              f"in {time.time() - t0:.1f}s")
        return glyphs, warns, failed, dropped

    f_base, _wb, _fb, _db = convert_filled({}, "filled base (offset 0, sample)")
    f_plus, warns_plus, failed_plus, _dp = convert_filled(
        {"fill_offset": 0.5}, "filled offset +0.5 (sample)")
    f_minus, warns_minus, failed_minus, _dm = convert_filled(
        {"fill_offset": -0.5}, "filled offset -0.5 (sample)")
    gf_base = to_glyphs(f_base)
    comp_plus, _ = varmod.compat_report(gf_base, to_glyphs(f_plus))
    comp_minus, _ = varmod.compat_report(gf_base, to_glyphs(f_minus))
    collapsed_plus = sorted(n for n, w in warns_plus.items()
                            if any("collapsed" in x for x in w))
    collapsed_minus = sorted(n for n, w in warns_minus.items()
                             if any("collapsed" in x for x in w))
    print(f"filled offset compat (sample of 200): +0.5 "
          f"{len(comp_plus)}/{len(gf_base)}, -0.5 "
          f"{len(comp_minus)}/{len(gf_base)}; "
          f"collapsed shapes kept original: +0.5: {len(collapsed_plus)}, "
          f"-0.5: {len(collapsed_minus)}")

    report = {
        "wght": {"light_compatible": len(comp_light),
                 "bold_compatible": len(comp_bold),
                 "both_compatible": len(both),
                 "total": len(g_default),
                 "light_incompatible_sample": sorted(incompat_light)[:20],
                 "bold_incompatible_sample": sorted(incompat_bold)[:20],
                 "frozen": stats["frozen"]},
        "radius": {"compatible": len(comp_sharp), "total": len(g_default),
                   "incompatible_sample": sorted(incompat_sharp)[:20]},
        "filled_offset_sample": {
            "sample_size": len(sample),
            "plus_compatible": len(comp_plus),
            "minus_compatible": len(comp_minus),
            "plus_collapsed": collapsed_plus,
            "minus_collapsed": collapsed_minus},
        "sizes": {
            "var_ttf": os.path.getsize(var_path),
            "var_woff2": os.path.getsize(
                os.path.join(DIST, "LucideVariable-Variable.woff2"))},
    }
    with open(os.path.join(DIST, "variable-report.json"), "w") as f:
        json.dump(report, f, indent=1)
    print("wrote dist/variable-report.json")


def cmd_themeability(args):
    """Evaluate themeability per icon per axis; write JSON + summary MD.

    General evaluator (see src/themeability.py): the outline dir is the
    icon set under test; filled/duotone dirs are optional counterparts
    matched by name + suffix. Defaults point at the Lucide sources.
    """
    import themeability as th

    outline_dir = args.outline_dir or LUCIDE_DIR
    filled_dir = args.filled_dir or EXTENDED_DIR
    duotone_dir = args.duotone_dir or EXTENDED_DIR
    names = list_icons(outline_dir)
    if args.limit:
        names = names[: args.limit]
    print(f"themeability: {len(names)} outline icons from {outline_dir}")
    jobs = []
    for n in names:
        fp = os.path.join(filled_dir, n + args.filled_suffix)
        dp = os.path.join(duotone_dir, n + args.duotone_suffix)
        jobs.append((n, os.path.join(outline_dir, n + ".svg"),
                     fp if os.path.exists(fp) else None,
                     dp if os.path.exists(dp) else None))
    n_filled = sum(1 for j in jobs if j[2])
    n_duotone = sum(1 for j in jobs if j[3])
    print(f"  with filled counterparts: {n_filled}; "
          f"with duotone counterparts: {n_duotone}")
    t0 = time.time()
    reports = th.evaluate_set(jobs, workers=args.workers)
    print(f"  evaluated {len(reports)} in {time.time() - t0:.1f}s")
    summary = th.summarize(reports)

    filled_weight = None
    if args.filled_weight:
        filled_names = list_icons(filled_dir, args.filled_suffix)
        if args.limit:
            filled_names = filled_names[: args.limit]
        print(f"  filled weight-via-offset pass: {len(filled_names)} icons")
        t0 = time.time()
        fw_reports = th.evaluate_filled_weight_set(
            [(n, os.path.join(filled_dir, n + args.filled_suffix))
             for n in filled_names], workers=args.workers)
        print(f"  evaluated {len(fw_reports)} in {time.time() - t0:.1f}s")
        filled_weight = {"summary": th.summarize_filled_weight(fw_reports),
                         "reports": fw_reports}

    out = {"summary": summary, "reports": reports,
           "filled_weight": filled_weight}
    with open(args.out, "w") as f:
        json.dump(out, f, indent=1)
    md = th.render_summary_markdown(summary)
    if filled_weight is not None:
        fw = filled_weight["summary"]
        md += ("## Filled icons — weight via offsetting\n\n"
               f"Icons evaluated: **{fw['total']}**\n\n")
        tot = sum(fw["verdicts"].values())
        for v in ("full", "partial", "none"):
            n = fw["verdicts"].get(v, 0)
            md += f"- {v}: **{n}** ({100.0 * n / tot:.1f}%)\n" if tot else ""
        md += "\nFailure modes:\n\n"
        for m, n in sorted(fw["modes"].items(), key=lambda kv: -kv[1]):
            md += f"- {m}: {n}\n"
        md += (f"\nShapes collapsed by offsetting: +0.5: "
               f"{fw['collapsed']['plus']}, -0.5: "
               f"{fw['collapsed']['minus']}\n")
    with open(args.summary_out, "w") as f:
        f.write(md)
    print(f"wrote {args.out} + {args.summary_out}")


def cmd_subset(args):
    """Subset examples + unicode-range sliced CSS (progressive loading)."""
    import json as _json

    from fontTools import subset as _subset

    with open(os.path.join(DIST, "codepoints.json")) as f:
        codepoints = {n: int(c, 16)
                      for n, c in _json.load(f)["codepoints"].items()}
    out_dir = os.path.join(DIST, "subset")
    os.makedirs(out_dir, exist_ok=True)

    def do_subset(ttf_path, cps, out_path):
        options = _subset.Options()
        options.flavor = "woff2"
        options.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "JSTF",
                                "MATH", "cvt ", "fpgm", "prep"]
        options.name_IDs = ["*"]
        options.notdef_outline = True
        options.recalc_bounds = True
        font = _subset.load_font(ttf_path, options)
        ss = _subset.Subsetter(options)
        ss.populate(text="".join(chr(c) for c in sorted(cps)))
        ss.subset(font)
        _subset.save_font(font, out_path, options)
        return os.path.getsize(out_path)

    report = {"full": {}, "example_20": {}, "slices": {}}
    for fam, ttf in (("LucideOutline", "LucideOutline.ttf"),
                     ("LucideFilled", "LucideFilled.ttf")):
        report["full"][fam] = {
            "ttf": os.path.getsize(os.path.join(DIST, ttf)),
            "woff2": os.path.getsize(
                os.path.join(DIST, ttf.replace(".ttf", ".woff2")))}

    # Example: a 20-icon app set, subset from both fonts.
    example = ["heart", "star", "home", "search", "settings", "bell",
               "calendar", "sun", "moon", "user", "menu", "x", "check",
               "plus", "minus", "chevron-down", "arrow-right", "download",
               "upload", "trash-2"]
    missing = [n for n in example if n not in codepoints]
    if missing:
        print(f"  example icons missing from map (skipped): {missing}")
    example = [n for n in example if n in codepoints]
    for fam, ttf in (("LucideOutline", "LucideOutline.ttf"),
                     ("LucideFilled", "LucideFilled.ttf")):
        size = do_subset(os.path.join(DIST, ttf),
                         [codepoints[n] for n in example],
                         os.path.join(out_dir, f"{fam}-example20.woff2"))
        report["example_20"][fam] = size
        print(f"  {fam} 20-icon subset: {size}B")

    # Unicode-range slices: split the full PUA block into chunks so the
    # browser fetches only the slices containing used glyphs.
    all_cps = sorted(codepoints.values())
    slice_size = args.slice_size
    slices = [all_cps[i:i + slice_size]
              for i in range(0, len(all_cps), slice_size)]
    slice_css = []
    for fam, ttf in (("LucideOutline", "LucideOutline.ttf"),
                     ("LucideFilled", "LucideFilled.ttf")):
        fam_sizes = []
        for i, cps in enumerate(slices):
            out = os.path.join(out_dir, f"{fam}-slice{i:02d}.woff2")
            size = do_subset(os.path.join(DIST, ttf), cps, out)
            fam_sizes.append(size)
            slice_css.append(
                f"@font-face {{\n  font-family: '{fam}';\n"
                f"  src: url('{os.path.basename(out)}') format('woff2');\n"
                f"  font-display: block;\n"
                f"  unicode-range: U+{cps[0]:04X}-{cps[-1]:04X};\n}}")
        report["slices"][fam] = fam_sizes
        print(f"  {fam}: {len(slices)} slices of {slice_size}, "
              f"sizes {min(fam_sizes)}-{max(fam_sizes)}B, "
              f"total {sum(fam_sizes)}B")

    css = ("/* Progressive loading: unicode-range slices of the full fonts.\n"
           "   The browser downloads only the slices containing glyphs the\n"
           "   page actually uses. Slices live next to this file. */\n\n"
           + "\n\n".join(slice_css) + "\n")
    with open(os.path.join(out_dir, "lucide-slices.css"), "w") as f:
        f.write(css)
    with open(os.path.join(out_dir, "subset-report.json"), "w") as f:
        _json.dump(report, f, indent=1)
    print("wrote dist/subset/lucide-slices.css + subset-report.json")


def cmd_demo(args):
    """Generate dist/demo.html: source SVG vs font glyph comparison + grids."""
    import json as _json

    with open(os.path.join(DIST, "codepoints.json")) as f:
        codepoints = {n: int(c, 16)
                      for n, c in _json.load(f)["codepoints"].items()}

    showcase = ["heart", "star", "home", "alert-circle", "tag", "settings",
                "search", "sun", "moon", "bell", "calendar", "activity"]
    # Spread sample: every Nth outline icon + the tricky mixed ones.
    outline_names = list_icons(LUCIDE_DIR)
    spread = [outline_names[i] for i in range(0, len(outline_names),
                                              len(outline_names) // 47)]
    tricky = ["brain-circuit", "galaxy", "palette", "vault", "key-round",
              "images", "circle-person-arms-spread", "accessibility"]
    grid_outline = sorted(set(spread + tricky))
    filled_names = list_icons(EXTENDED_DIR, "-filled.svg")
    grid_filled = sorted(set(
        [filled_names[i] for i in range(0, len(filled_names),
                                         len(filled_names) // 23)]))

    def src_svg(name, filled=False):
        if filled:
            p = os.path.join(EXTENDED_DIR, name + "-filled.svg")
        else:
            p = os.path.join(LUCIDE_DIR, name + ".svg")
        return open(p).read().replace('width="24" height="24"', "")

    def glyph(name, cls):
        return (f"<span class=\"lucide {cls} lucide-{name}\" "
                f"aria-label=\"{name}\"></span>")

    rows = []
    for n in showcase:
        filled_cell = (glyph(n, "filled") if n in filled_names
                       else "<span class=\"na\">—</span>")
        filled_src = (src_svg(n, filled=True) if n in filled_names else "—")
        rows.append(
            f"<tr><td class=\"name\">{n}</td>"
            f"<td>{src_svg(n)}</td><td>{glyph(n, 'outline')}</td>"
            f"<td>{filled_src}</td><td>{filled_cell}</td></tr>")

    def grid(names, cls):
        cells = "".join(
            f"<div class=\"cell\">{glyph(n, cls)}<span>{n}</span></div>"
            for n in names)
        return f"<div class=\"grid\">{cells}</div>"

    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>Lucide font-icon compiler — demo</title>
<link rel="stylesheet" href="lucide.css">
<style>
body {{ font-family: system-ui, sans-serif; margin: 32px; color: #111; }}
h1 {{ font-size: 20px; }} h2 {{ font-size: 16px; margin-top: 40px; }}
table {{ border-collapse: collapse; }}
td, th {{ border: 1px solid #ddd; padding: 8px 14px; text-align: center;
          vertical-align: middle; }}
td.name {{ text-align: left; font-family: monospace; font-size: 13px; }}
td svg {{ width: 48px; height: 48px; }}
.lucide {{ font-size: 48px; }}
.lucide.outline {{ font-family: 'LucideOutline'; }}
.lucide.filled {{ font-family: 'LucideFilled'; }}
.na {{ color: #bbb; }}
.grid {{ display: grid; grid-template-columns: repeat(8, 1fr); gap: 8px; }}
.cell {{ border: 1px solid #eee; padding: 10px 4px; text-align: center; }}
.cell .lucide {{ font-size: 36px; display: block; }}
.cell span {{ font-size: 10px; font-family: monospace; word-break: break-all; }}
</style></head><body>
<h1>Lucide font-icon compiler — demo</h1>
<p>Left columns: source SVG. Right columns: compiled font glyphs at 48px.</p>
<h2>Showcase: source SVG vs font glyph</h2>
<table><tr><th>icon</th><th>outline SVG</th><th>outline font</th>
<th>filled SVG</th><th>filled font</th></tr>
{''.join(rows)}</table>
<h2>Outline font — spread sample ({len(grid_outline)} icons)</h2>
{grid(grid_outline, 'outline')}
<h2>Filled font — spread sample ({len(grid_filled)} icons)</h2>
{grid(grid_filled, 'filled')}
</body></html>"""
    out = os.path.join(DIST, "demo.html")
    with open(out, "w") as f:
        f.write(html)
    print(f"wrote {out}")


def main():
    p = argparse.ArgumentParser(description="Lucide font-icon compiler")
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("static", help="build static outline+filled fonts")
    ps.add_argument("--limit", type=int, default=0, help="limit icons per set")
    ps.add_argument("--workers", type=int, default=4)
    ps.set_defaults(fn=cmd_static)
    psh = sub.add_parser("sharp", help="build sharp (miter/butt) outline font")
    psh.add_argument("--limit", type=int, default=0, help="limit icons per set")
    psh.add_argument("--workers", type=int, default=4)
    psh.set_defaults(fn=cmd_sharp)
    pv = sub.add_parser("variable", help="build variable weight font + compat reports")
    pv.add_argument("--limit", type=int, default=0, help="limit icons per set")
    pv.add_argument("--workers", type=int, default=4)
    pv.set_defaults(fn=cmd_variable)
    pb = sub.add_parser("subset", help="subset examples + unicode-range slices")
    pb.add_argument("--slice-size", type=int, default=256,
                    help="codepoints per unicode-range slice")
    pb.set_defaults(fn=cmd_subset)
    pt = sub.add_parser("themeability",
                        help="per-icon, per-axis themeability report")
    pt.add_argument("--outline-dir", default="",
                    help="icon set under test (default: lucide-static)")
    pt.add_argument("--filled-dir", default="",
                    help="filled counterparts dir (default: lucide-extended)")
    pt.add_argument("--duotone-dir", default="",
                    help="duotone counterparts dir (default: lucide-extended)")
    pt.add_argument("--filled-suffix", default="-filled.svg")
    pt.add_argument("--duotone-suffix", default="-duotone.svg")
    pt.add_argument("--out", default=os.path.join(DIST, "themeability.json"))
    pt.add_argument("--summary-out",
                    default=os.path.join(DIST, "themeability-summary.md"))
    pt.add_argument("--limit", type=int, default=0, help="limit icons")
    pt.add_argument("--workers", type=int, default=4)
    pt.add_argument("--filled-weight", action="store_true",
                    help="also evaluate weight-via-offset on the filled set")
    pt.set_defaults(fn=cmd_themeability)
    pd = sub.add_parser("demo", help="generate dist/demo.html")
    pd.set_defaults(fn=cmd_demo)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
