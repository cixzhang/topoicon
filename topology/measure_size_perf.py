#!/usr/bin/env python3
"""Size & perf measurements for the topological representation.

Size: serializes the representation per icon in a straightforward
JSON encoding (stated below) and reports bytes/icon (median, p90,
total) for the outline corpus (2,410) and the filled set (1,810),
against the original SVG bytes and the per-glyph share of the WOFF2
files in dist/. Quantifies the dead weight of collapsed-hole nodes
in filled states, the stored-vs-derived cost for outline, and the
subsetting story.

Encoding (JSON, compact, no whitespace):
  {"n": <name>, "s": [{"o": [[x, y], ...], "h": [[[x, y], ...]],
                        "a": 0}]}
  - "o": the surface's outer loop as resampled polygon nodes
    (arclength resampling, corner-preserving, per-loop adaptive
    node count: the smallest count in {8, 16, 24, 32, 48, 64, 96,
    128, 192, 256} holding chord/corner-cut error under 0.05u —
    the format's interpolation-ready form).
  - "h": hole loops, same form (may be empty).
  - "a": attribute payload — a palette index (int). All surfaces in
    the Lucide corpus are one color, so this is 1 int per surface;
    a multicolor icon would carry one index per structure.
  - Coordinates rounded to 2 decimals (0.01u = 0.04px at 96px
    render — far below visibility).
  Both raw JSON bytes and gzip -9 bytes are reported (gzip is what
  would ship over the wire; WOFF2 is compressed too, so the fair
  comparison is gzip vs WOFF2).

Perf (wall-clock on this machine): conversion (SVG -> topology)
for the full corpus, outline derivation from a filled structure,
one morph interpolation step, and a render of a morph frame
(vs a plain SVG render, same method).

Usage:
  .venv/bin/python topology/measure_size_perf.py [--workers N]
  [--skip-serialize] [--skip-perf]
Output: topology/size-perf.json
"""
import argparse
import gzip
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import pathops
from convert import convert_svg
from build_font import union_paths
from derive import outline_from_filled
from topology import (analyze_icon, decompose, flatten_contour,
                      resample_closed_corners, resample_error,
                      _corner_indices)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")
CHROME = os.path.expanduser(
    "~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome")

NODE_CANDIDATES = (8, 16, 24, 32, 48, 64, 96, 128, 192, 256)
ERROR_THRESHOLD = 0.05  # SVG units


def adaptive_nodes(poly):
    """Smallest node count in NODE_CANDIDATES holding resample error
    under ERROR_THRESHOLD (corner-preserving). Returns (count, error,
    resampled_points)."""
    start = poly[0]
    for n in NODE_CANDIDATES:
        pts = resample_closed_corners(poly, n, start)
        err = resample_error(poly, pts)
        if err < ERROR_THRESHOLD:
            return n, round(err, 4), pts
    pts = resample_closed_corners(poly, NODE_CANDIDATES[-1], start)
    return NODE_CANDIDATES[-1], round(resample_error(poly, pts), 4), pts


def _round_pt(pt):
    return [round(pt[0], 2), round(pt[1], 2)]


def serialize_icon(name, svg_text):
    """Serialize one icon to the JSON encoding. Returns a dict with
    byte counts and node stats (no SVG text retained)."""
    conv = convert_svg(svg_text)
    union, _dropped = union_paths(conv["paths"])
    surfaces, problems = decompose(union)
    if problems:
        return {"name": name, "error": "; ".join(problems)}
    contours = list(union.contours)
    out_surfaces = []
    total_nodes = 0
    max_err = 0.0
    over_threshold = 0
    for s in surfaces:
        loops = []
        for idx in [s["outer"]] + s["holes"]:
            poly = flatten_contour(contours[idx], segment_length=0.05)
            n, err, pts = adaptive_nodes(poly)
            loops.append([_round_pt(p) for p in pts])
            total_nodes += n
            max_err = max(max_err, err)
            if err >= ERROR_THRESHOLD:
                over_threshold += 1
        out_surfaces.append({"o": loops[0], "h": loops[1:], "a": 0})
    doc = {"n": name, "s": out_surfaces}
    raw = json.dumps(doc, separators=(",", ":")).encode()
    gz = gzip.compress(raw, compresslevel=9)
    return {"name": name, "raw_bytes": len(raw), "gzip_bytes": len(gz),
            "nodes": total_nodes, "surfaces": len(surfaces),
            "max_err": max_err, "loops_over_threshold": over_threshold}


def _serialize_job(job):
    name, path = job
    try:
        return serialize_icon(name, open(path).read())
    except Exception as e:  # noqa: BLE001 - per-icon failure is a data point
        return {"name": name, "error": f"serialization failed: {e}"}


def serialize_set(jobs, workers=4):
    out = {}
    with Pool(workers) as pool:
        for rec in pool.imap_unordered(_serialize_job, jobs, chunksize=8):
            out[rec["name"]] = rec
    return out


def _percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def summarize_bytes(records, svg_bytes):
    ok = {n: r for n, r in records.items() if "error" not in r}
    raw = sorted(r["raw_bytes"] for r in ok.values())
    gz = sorted(r["gzip_bytes"] for r in ok.values())
    nodes = sorted(r["nodes"] for r in ok.values())
    svg = sorted(svg_bytes[n] for n in ok if n in svg_bytes)
    return {
        "icons": len(ok),
        "errors": sorted(n for n, r in records.items() if "error" in r),
        "raw_bytes": {"total": sum(raw), "median": statistics.median(raw),
                      "p90": round(_percentile(raw, 0.9), 1),
                      "mean": round(statistics.mean(raw), 1)},
        "gzip_bytes": {"total": sum(gz), "median": statistics.median(gz),
                       "p90": round(_percentile(gz, 0.9), 1),
                       "mean": round(statistics.mean(gz), 1)},
        "nodes_per_icon": {"total": sum(nodes),
                           "median": statistics.median(nodes),
                           "p90": _percentile(nodes, 0.9),
                           "mean": round(statistics.mean(nodes), 1)},
        "svg_bytes": {"total": sum(svg), "median": statistics.median(svg),
                      "p90": round(_percentile(svg, 0.9), 1),
                      "mean": round(statistics.mean(svg), 1)},
        "loops_over_threshold": sum(r["loops_over_threshold"]
                                    for r in ok.values()),
        "max_resample_err": max((r["max_err"] for r in ok.values()),
                                default=None),
    }


def control_point_sample(names, icon_dir, n_sample=200, seed=7):
    """Serialize a random sample in CONTROL-POINT form (Bezier control
    points + flags) for comparison against the resampled form."""
    rng = random.Random(seed)
    sample = sorted(rng.sample(names, min(n_sample, len(names))))
    out = {}
    for name in sample:
        svg = open(os.path.join(icon_dir, name + ".svg")).read()
        conv = convert_svg(svg)
        union, _ = union_paths(conv["paths"])
        surfaces, problems = decompose(union)
        if problems:
            continue
        contours = list(union.contours)
        s_out = []
        for s in surfaces:
            loops = []
            for idx in [s["outer"]] + s["holes"]:
                c = contours[idx]
                pts = [[round(p[0], 2), round(p[1], 2)]
                       for p in c.points]
                loops.append(pts)
            s_out.append({"o": loops[0], "h": loops[1:], "a": 0})
        doc = {"n": name, "s": s_out}
        raw = json.dumps(doc, separators=(",", ":")).encode()
        out[name] = {"raw_bytes": len(raw),
                     "gzip_bytes": len(gzip.compress(raw, compresslevel=9))}
    return out


def screenshot_svg(svg_text, out_path, size=96):
    html = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>html,body{{margin:0;padding:0;background:#fff}}"
            f"svg{{display:block;width:{size}px;height:{size}px}}"
            f"</style></head><body>{svg_text}</body></html>")
    tmp = out_path + ".html"
    with open(tmp, "w") as f:
        f.write(html)
    t0 = time.perf_counter()
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-sandbox",
         "--hide-scrollbars", f"--screenshot={out_path}",
         f"--window-size={size},{size}", "file://" + tmp],
        check=True, capture_output=True)
    dt = time.perf_counter() - t0
    os.remove(tmp)
    return dt


def morph_frame_svg(name_a, name_b, t):
    """One morph frame between two same-signature icons (heart->circle
    by default in the caller): resample both icons' loops to a shared
    count, interpolate node positions by t, emit an SVG."""
    from topology import resample_closed
    svgs = {}
    loops = {}
    for name in (name_a, name_b):
        svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
        conv = convert_svg(svg)
        union, _ = union_paths(conv["paths"])
        surfaces, _ = decompose(union)
        contours = list(union.contours)
        # Single-surface single-hole icons: outer + hole.
        s = surfaces[0]
        polys = []
        for i in [s["outer"]] + s["holes"]:
            poly = flatten_contour(contours[i], segment_length=0.05)
            polys.append(poly)
        loops[name] = polys
    # Shared node count: 64 per loop (covers both loops' curvature).
    n = 64
    els = []
    for li in range(len(loops[name_a])):
        pa = resample_closed(loops[name_a][li], n, loops[name_a][li][0])
        pb = resample_closed(loops[name_b][li], n, loops[name_b][li][0])
        mid = [((1 - t) * ax + t * bx, (1 - t) * ay + t * by)
               for (ax, ay), (bx, by) in zip(pa, pb)]
        d = ("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in mid) + " Z")
        els.append(f'<path d="{d}" fill="#000" />')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            + "".join(els) + "</svg>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip-serialize", action="store_true")
    ap.add_argument("--skip-perf", action="store_true")
    args = ap.parse_args()
    result = {}
    tmpdir = os.path.join(ROOT, "topology", "renders")
    os.makedirs(tmpdir, exist_ok=True)

    if not args.skip_serialize:
        outline_names = sorted(f[:-4] for f in os.listdir(OUTLINE_DIR)
                               if f.endswith(".svg"))
        filled_names = sorted(f[:-11] for f in os.listdir(EXTENDED_DIR)
                              if f.endswith("-filled.svg"))
        outline_svg_bytes = {
            n: os.path.getsize(os.path.join(OUTLINE_DIR, n + ".svg"))
            for n in outline_names}
        filled_svg_bytes = {
            n: os.path.getsize(
                os.path.join(EXTENDED_DIR, n + "-filled.svg"))
            for n in filled_names}
        t0 = time.perf_counter()
        outline_recs = serialize_set(
            [(n, os.path.join(OUTLINE_DIR, n + ".svg"))
             for n in outline_names], workers=args.workers)
        t_outline = time.perf_counter() - t0
        t0 = time.perf_counter()
        filled_recs = serialize_set(
            [(n, os.path.join(EXTENDED_DIR, n + "-filled.svg"))
             for n in filled_names], workers=args.workers)
        t_filled = time.perf_counter() - t0
        result["serialize"] = {
            "outline": summarize_bytes(outline_recs, outline_svg_bytes),
            "filled": summarize_bytes(filled_recs, filled_svg_bytes),
            "wall_seconds": {"outline": round(t_outline, 1),
                             "filled": round(t_filled, 1),
                             "workers": args.workers},
        }
        # Control-point form on a 200-icon sample, same icons both forms.
        cp = control_point_sample(outline_names, OUTLINE_DIR)
        both = [(cp[n]["raw_bytes"], outline_recs[n]["raw_bytes"],
                 cp[n]["gzip_bytes"], outline_recs[n]["gzip_bytes"])
                for n in cp if n in outline_recs
                and "error" not in outline_recs[n]]
        result["serialize"]["control_point_sample"] = {
            "n": len(both),
            "control_point_raw_mean": round(
                statistics.mean(b[0] for b in both), 1),
            "resampled_raw_mean": round(
                statistics.mean(b[1] for b in both), 1),
            "control_point_gzip_mean": round(
                statistics.mean(b[2] for b in both), 1),
            "resampled_gzip_mean": round(
                statistics.mean(b[3] for b in both), 1),
        }
        # Dead weight: hole-loop nodes in the filled state (from the
        # Phase 1 data — control-point counts, the same nodes the
        # resampled form carries per loop).
        topo = json.load(open(os.path.join(ROOT, "dist", "topology.json")))
        hole_nodes = sum(sum(s["hole_nodes"])
                         for r in topo["records"].values()
                         for s in r["surfaces"])
        total_nodes = sum(s["nodes"] + sum(s["hole_nodes"])
                          for r in topo["records"].values()
                          for s in r["surfaces"])
        result["serialize"]["dead_weight"] = {
            "hole_loop_control_points": hole_nodes,
            "total_control_points": total_nodes,
            "dead_fraction_filled_state": round(hole_nodes / total_nodes, 4),
        }
        # WOFF2 per-glyph share (total file / glyph count — an average
        # including font tables, not a marginal per-glyph cost).
        woff2 = {}
        for fname, glyphs in (("LucideOutline.woff2", 2410),
                              ("LucideFilled.woff2", 1810),
                              ("LucideVariable-Variable.woff2", 2410)):
            p = os.path.join(ROOT, "dist", fname)
            size = os.path.getsize(p)
            woff2[fname] = {"bytes": size, "glyphs": glyphs,
                            "bytes_per_glyph": round(size / glyphs, 1)}
        result["serialize"]["woff2"] = woff2

    if not args.skip_perf:
        perf = {}
        # 1. Conversion SVG -> topology: full-corpus wall time was
        # measured in the Phase 1 run (64.5s, 4 workers); re-measure
        # per-icon single-process time on a 100-icon sample.
        names = sorted(f[:-4] for f in os.listdir(OUTLINE_DIR)
                       if f.endswith(".svg"))[:100]
        t0 = time.perf_counter()
        for n in names:
            analyze_icon(n, open(os.path.join(OUTLINE_DIR,
                                              n + ".svg")).read())
        dt = time.perf_counter() - t0
        perf["conversion_single_process_ms_per_icon"] = round(
            dt / len(names) * 1000, 1)
        perf["conversion_full_corpus_wall_s_4workers"] = 64.5
        perf["conversion_full_corpus_note"] = (
            "measured in the Phase 1 run (src/topology.py, 2,410 icons, "
            "4 workers, wall clock incl. process startup)")
        # 2. Outline derivation from a filled structure (100 icons).
        filled_names = sorted(f[:-11] for f in os.listdir(EXTENDED_DIR)
                              if f.endswith("-filled.svg"))[:100]
        t0 = time.perf_counter()
        derived_counts = []
        for n in filled_names:
            svg = open(os.path.join(EXTENDED_DIR,
                                    n + "-filled.svg")).read()
            conv = convert_svg(svg)
            union, _ = union_paths(conv["paths"])
            out_union, rings = outline_from_filled(union)
            derived_counts.append(
                (n, rings, len(list(out_union.contours)) if out_union
                 else 0))
        dt = time.perf_counter() - t0
        perf["outline_derivation_ms_per_icon"] = round(
            dt / len(filled_names) * 1000, 1)
        perf["outline_derivation_sample"] = derived_counts[:8]
        # 3. One morph interpolation step (heart -> circle, 2 loops x
        # 64 nodes): pure-Python node lerp, timed over 200 steps.
        from topology import resample_closed
        loops = {}
        for name in ("heart", "circle"):
            svg = open(os.path.join(OUTLINE_DIR, name + ".svg")).read()
            conv = convert_svg(svg)
            union, _ = union_paths(conv["paths"])
            surfaces, _ = decompose(union)
            contours = list(union.contours)
            s = surfaces[0]
            resampled = []
            for i in [s["outer"]] + s["holes"]:
                poly = flatten_contour(contours[i], segment_length=0.05)
                resampled.append(resample_closed(poly, 64, poly[0]))
            loops[name] = resampled
        t0 = time.perf_counter()
        for k in range(200):
            t = (k % 101) / 100.0
            for li in range(2):
                _mid = [((1 - t) * ax + t * bx, (1 - t) * ay + t * by)
                        for (ax, ay), (bx, by)
                        in zip(loops["heart"][li], loops["circle"][li])]
        dt = time.perf_counter() - t0
        perf["morph_step_ms"] = round(dt / 200 * 1000, 3)
        perf["morph_step_note"] = (
            "pure-Python lerp of 2 loops x 64 nodes (heart -> circle), "
            "mean of 200 steps; excludes resampling (one-time setup) "
            "and rendering")
        # 4. Render of a morph frame vs plain SVG render (Chromium
        # screenshots, same method, 5 runs each).
        frame_svg = morph_frame_svg("heart", "circle", 0.5)
        orig_svg = open(os.path.join(OUTLINE_DIR, "heart.svg")).read()
        frame_times = [screenshot_svg(
            frame_svg, os.path.join(tmpdir, "perf-morph-frame.png"))
            for _ in range(5)]
        orig_times = [screenshot_svg(
            orig_svg, os.path.join(tmpdir, "perf-orig-frame.png"))
            for _ in range(5)]
        perf["render_morph_frame_ms"] = round(
            statistics.mean(frame_times) * 1000, 1)
        perf["render_plain_svg_ms"] = round(
            statistics.mean(orig_times) * 1000, 1)
        perf["render_note"] = (
            "headless Chromium --screenshot per frame (process launch "
            "dominates both numbers); the comparison is fair only as a "
            "same-method check that a morph frame costs no more than a "
            "plain SVG frame to rasterize")
        result["perf"] = perf

    out_path = os.path.join(ROOT, "topology", "size-perf.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=1, sort_keys=True)
    print(json.dumps(result, indent=1, sort_keys=True))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
