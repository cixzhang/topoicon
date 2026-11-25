#!/usr/bin/env python3
"""Fidelity re-validation for the optimized (v2) models.

Decodes each *-model-opt.json back to v1-shaped masters and runs the
EXACT validation from topology/encode_model.py (`_validate_master_job`
/ `_validate_wash_job`, imported read-only — the encoder's build is
never run): rebuild the master from its stored loops and XOR vs the
original union, with the same two-boolean + sampling arbitration, and
the same max-resample-deviation measurement vs the original flattened
contours. The v1 numbers in RENDERER.md's Validation table are the
baseline for comparison (same functions, same method).

Usage:
  .venv/bin/python topology/validate_opt.py [--sets lucide,phosphor]
      [--limit N] [--workers 4]
Output: topology/size-opt-validation.json
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import encode_model as em  # noqa: E402  (read-only import; build not run)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")

# (set -> variant -> (directory, filename pattern, scale))
SVG_MAP = {
    "lucide": {
        "outline": (em.LUCIDE_OUTLINE_DIR, "{name}.svg", 1.0),
        "filled": (em.LUCIDE_EXT_DIR, "{name}-filled.svg", 1.0),
    },
    "sample": {
        "outline": (em.LUCIDE_OUTLINE_DIR, "{name}.svg", 1.0),
        "filled": (em.LUCIDE_EXT_DIR, "{name}-filled.svg", 1.0),
    },
    "phosphor": {
        "outline": (os.path.join(em.PHOSPHOR_DIR, "regular"), "{name}.svg",
                    em.PHOSPHOR_SCALE),
        "filled": (os.path.join(em.PHOSPHOR_DIR, "fill"), "{name}-fill.svg",
                   em.PHOSPHOR_SCALE),
    },
    "heroicons": {
        "outline": (os.path.join(em.HEROICONS_DIR, "24", "outline"),
                    "{name}.svg", 1.0),
        "filled": (os.path.join(em.HEROICONS_DIR, "24", "solid"),
                   "{name}.svg", 1.0),
        "solid-mini": (os.path.join(em.HEROICONS_DIR, "20", "solid"),
                       "{name}.svg", em.MINI_SCALE),
    },
}


def decode_loop(table, quant, idx):
    arr = table[idx]
    q = quant
    pts = [[arr[0] / q, arr[1] / q]]
    x, y = arr[0], arr[1]
    for i in range(2, len(arr), 2):
        x += arr[i]
        y += arr[i + 1]
        pts.append([x / q, y / q])
    return pts


def decode_master(master, table, quant):
    loops = []
    for s in master["surfaces"]:
        loops.append(decode_loop(table, quant, s["outer"]))
        for h in s["holes"]:
            loops.append(decode_loop(table, quant, h))
    return loops


def decode_wash_loops(coloring, table, quant):
    wg = coloring.get("wash_geometry")
    if not wg:
        return []
    loops = wg.get("loops") if isinstance(wg, dict) else wg
    if not loops:
        return []
    if isinstance(loops[0], int):
        return [decode_loop(table, quant, i) for i in loops]
    return loops  # already v1-shaped (should not happen in v2)


def _fallback_job(job):
    """Sampled-XOR fallback for a master whose curved DIFFERENCE raised
    PathOpsError (Skia's boolean failing on near-coincident shapes —
    the same flakiness RENDERER.md documents for DIFFERENCE returning
    the area sum; here it raises instead). The geometry is fine (the
    rebuilt area agrees to <1u^2 and the flat booleans succeed); only
    the curved boolean is untrustworthy, so sampling decides, exactly
    as the encoder's arbitration does for wrong booleans."""
    set_name, name, variant, svg_path, scale, loops = job
    out = {"set": set_name, "name": name, "variant": variant,
           "ok": False, "xor": None, "xor_rel": None, "area": None,
           "xor_flat": None, "xor_curved": None, "xor_sampled": None,
           "area_diff": None, "difference_artifact": True,
           "max_resample_err": None,
           "failure": None, "pathops_fallback": True}
    try:
        svg = em._read(svg_path)
        union = em.master_union_from_svg(svg, scale)
        if union is None or union.bounds is None or union.area == 0:
            out["failure"] = "original union empty"
            return out
        out["area"] = abs(union.area)
        rebuilt = em.rebuild_path_from_loops(loops)
        if rebuilt is None:
            out["failure"] = "rebuild produced empty path"
            return out
        surfaces, problems, _fb = em.decompose_with_fallback(union)
        if problems:
            out["failure"] = "validate decompose: " + "; ".join(problems)
            return out
        contours = list(union.contours)
        flat = []
        for s in surfaces:
            flat.append(contours[s["outer"]])
            flat.extend(contours[h] for h in s["holes"])
        flat_loops = [em.flatten_contour_fixed(c, em.FLATTEN_U)
                      for c in flat]
        max_err = 0.0
        for poly, stored in zip(flat_loops, loops):
            max_err = max(max_err, em._resample_error_fast(poly, stored))
        out["max_resample_err"] = max_err
        out["xor_sampled"] = em.sampled_xor_area(union, rebuilt)
        out["xor"] = out["xor_sampled"]
        # The encoder's summary rounds xor_flat/xor_curved for artifact
        # rows; the booleans are unavailable here (that is why we fell
        # back), so record the sampled value in all three slots — the
        # artifact tuple then reads equal numbers, which correctly
        # signals "sampled value used, no boolean".
        out["xor_flat"] = out["xor_sampled"]
        out["xor_curved"] = out["xor_sampled"]
        out["area_diff"] = abs(abs(rebuilt.area) - out["area"])
        out["xor_rel"] = out["xor"] / out["area"]
        out["ok"] = True
        return out
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        out["failure"] = f"{type(e).__name__}: {e}"
        return out


def _validate_master_job_safe(job):
    """The encoder's job, with a sampled-XOR fallback when the curved
    boolean raises PathOpsError."""
    res = em._validate_master_job(job)
    if not res.get("ok") and res.get("failure", "").startswith("PathOpsError"):
        return _fallback_job(job)
    return res


def _validate_wash_job_safe(job):
    res = em._validate_wash_job(job)
    if not res.get("ok") and res.get("failure", "").startswith("PathOpsError"):
        # Wash fallback: same idea, sampled XOR vs the wash union.
        name, duo_path, loops = job
        out = dict(res)
        try:
            from analyze_phosphor import (region_from_els_scaled,
                                          split_duotone_phosphor)
            svg = em._read(duo_path)
            wash_els, _l, _i, root_attrs = split_duotone_phosphor(svg)
            wash = region_from_els_scaled(wash_els, root_attrs)
            rebuilt = em.rebuild_path_from_loops(loops)
            out["xor_sampled"] = em.sampled_xor_area(wash, rebuilt)
            out["xor"] = out["xor_sampled"]
            out["xor_flat"] = out["xor_sampled"]
            out["xor_curved"] = out["xor_sampled"]
            out["area"] = abs(wash.area)
            out["xor_rel"] = out["xor"] / out["area"]
            out["difference_artifact"] = True
            out["pathops_fallback"] = True
            out["failure"] = None
            out["ok"] = True
        except Exception as e:  # noqa: BLE001 - report item
            out["failure"] = f"{type(e).__name__}: {e}"
        return out
    return res


def build_jobs(set_name, limit=None):
    path = os.path.join(MODEL_DIR, f"{set_name}-model-opt.json")
    with open(path) as f:
        model = json.load(f)
    table = model["loops"]
    quant = model["quant"]
    master_jobs = []
    wash_jobs = []
    names = sorted(model["icons"])
    if limit:
        names = names[:limit]
    for name in names:
        icon = model["icons"][name]
        for variant, v in icon["variants"].items():
            if "surfaces" in v:
                spec = SVG_MAP.get(set_name, {}).get(variant)
                if spec is None:
                    continue
                d, pattern, scale = spec
                svg_path = os.path.join(d, pattern.format(name=name))
                loops = decode_master(v, table, quant)
                master_jobs.append((set_name, name, variant, svg_path,
                                    scale, loops))
            else:
                # Duotone coloring: validate wash geometry (Phosphor).
                loops = decode_wash_loops(v, table, quant)
                if loops and set_name == "phosphor":
                    duo_path = os.path.join(
                        em.PHOSPHOR_DIR, "duotone", name + "-duotone.svg")
                    wash_jobs.append((name, duo_path, loops))
    return master_jobs, wash_jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="lucide,phosphor,heroicons,sample")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    out = {"method": "encode_model._validate_master_job / "
                     "_validate_wash_job on decoded v2 masters; "
                     "XOR vs original union, two-boolean + sampling "
                     "arbitration (same as RENDERER.md Validation)",
           "sets": {}}
    out_path = os.path.join(ROOT, "topology", "size-opt-validation.json")
    for set_name in args.sets.split(","):
        set_name = set_name.strip()
        print(f"validating {set_name} ...", flush=True)
        master_jobs, wash_jobs = build_jobs(set_name, args.limit)
        print(f"  {len(master_jobs)} master jobs, {len(wash_jobs)} wash "
              f"jobs", flush=True)
        with Pool(args.workers) as pool:
            master_results = pool.map(_validate_master_job_safe,
                                      master_jobs,
                                      chunksize=16) if master_jobs else []
            wash_results = pool.map(_validate_wash_job_safe, wash_jobs,
                                    chunksize=16) if wash_jobs else []
        summary = em._summarize_validation(master_results)
        wash_summary = (em._summarize_validation(wash_results)
                        if wash_results else None)
        # Full per-master results (for worst-relative lookups and the
        # visual QA page): name, variant, xor, xor_rel, area, max dev.
        full = [{"name": r["name"], "variant": r["variant"],
                 "xor": r.get("xor"), "xor_rel": r.get("xor_rel"),
                 "area": r.get("area"),
                 "max_dev": r.get("max_resample_err"),
                 "ok": r.get("ok"), "fallback": bool(r.get("pathops_fallback")),
                 "failure": r.get("failure")}
                for r in master_results]
        worst_rel = sorted((r for r in full if r.get("xor_rel") is not None),
                           key=lambda r: -r["xor_rel"])[:5]
        out["sets"][set_name] = {"masters": summary,
                                 "wash_geometry": wash_summary,
                                 "worst_rel": [(r["name"], r["variant"],
                                                round(r["xor"], 3),
                                                round(r["xor_rel"], 4))
                                               for r in worst_rel],
                                 "pathops_fallbacks": sum(
                                     1 for r in full if r["fallback"]),
                                 "results": full}
        print(f"  {set_name}: masters n={summary['n']} ok={summary['ok']} "
              f"xor_mean={summary['xor_mean']:.3f} "
              f"xor_max={summary['xor_max']:.3f} "
              f"rel_max={summary['xor_rel_max']:.4f} "
              f"max_dev={summary['max_resample_err']:.4f} "
              f"artifacts={summary['difference_artifacts']}", flush=True)
        if wash_summary:
            print(f"  {set_name}: wash n={wash_summary['n']} "
                  f"ok={wash_summary['ok']} "
                  f"xor_mean={wash_summary['xor_mean']:.3f} "
                  f"xor_max={wash_summary['xor_max']:.3f} "
                  f"rel_max={wash_summary['xor_rel_max']:.4f}", flush=True)
        # Save incrementally: a later set failing must not lose this one.
        with open(out_path, "w") as f:
            json.dump(out, f, indent=1, sort_keys=True)

    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
