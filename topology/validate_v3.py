#!/usr/bin/env python3
"""Validate a v3 binary model: fidelity vs v2 + vs the original unions.

Three checks, all from real runs:
  1. Structure: v3-decoded icons match the v2 model on every icon,
     variant, surface/hole count, depth, critical scalar (within the
     quantization grid: 0.001u deltas, 0.01px death sizes), death
     entry, and coloring field.
  2. Geometry: per-loop max deviation of v3-decoded loops vs the
     v2-decoded loops (symmetric Hausdorff via the encoder's
     resample-error), plus node-count equality vs the v1 model (the
     stored n must reproduce the v1 resample counts exactly).
  3. XOR: rebuild each v3-decoded master from its loops and XOR
     against the original union, using encode_model's own
     _validate_master_job (two booleans + sampling arbitration) —
     the same method as the v1/v2 fidelity tables in SIZE.md.

Also writes topology/v3-js-crosscheck.json: decoded loops for a
sample of icons, which topology/qa_v3.js loads to prove the JS
decoder agrees with this Python decoder.

Usage:
  .venv/bin/python topology/validate_v3.py [--sets lucide]
      [--workers N] [--no-xor] [--limit N]
Output: topology/size-v3-validation.json
"""
import argparse
import json
import math
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from encode_model import (  # noqa: E402
    FLATTEN_U, HEROICONS_DIR, LUCIDE_EXT_DIR, LUCIDE_OUTLINE_DIR,
    MINI_SCALE, PHOSPHOR_DIR, PHOSPHOR_SCALE, _read,
    _summarize_validation, _validate_master_job, _validate_wash_job,
    _resample_error_fast, decompose_with_fallback,
    flatten_contour_fixed, master_loops, master_union_from_svg,
    rebuild_path_from_loops, sampled_xor_area)
from encode_v3 import decode_model_points, parse_model  # noqa: E402
from optimize_model import delta_decode  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(ROOT, "topology")
MODEL_DIR = os.path.join(TOPO_DIR, "model")

# Icons whose decoded loops are exported for the JS cross-check.
CROSSCHECK_NAMES = ["heart", "eye", "home", "aperture", "lock", "circle",
                    "activity", "x", "plus", "search", "user", "settings",
                    "wifi-zero", "signal-zero", "target", "disc-2",
                    "life-buoy", "qr-code", "battery-100", "ship-wheel"]


def decode_v2_model(model2):
    """v2 model JSON -> v1-shape model (loops as point lists)."""
    quant = model2.get("quant", 10)
    table = model2["loops"]
    cache = {}

    def dec_loop(idx):
        if idx not in cache:
            cache[idx] = [[x / quant, y / quant]
                          for x, y in delta_decode(table[idx])]
        return cache[idx]

    def dec_master(master):
        crit = master.get("critical")
        deaths = None
        if crit and isinstance(crit.get("deaths"), list) \
                and crit["deaths"] \
                and isinstance(crit["deaths"][0], list):
            deaths = []
            for d in crit["deaths"]:
                e = {"kind": d[0], "size_px": d[3]}
                if d[1] is not None:
                    e["surface"] = d[1]
                if d[2] is not None:
                    e["hole"] = d[2]
                deaths.append(e)
        out_crit = None
        if crit:
            out_crit = {k: v for k, v in crit.items() if k != "deaths"}
            out_crit["deaths"] = deaths if deaths is not None \
                else crit.get("deaths")
        return {
            "surfaces": [{
                "outer": dec_loop(s["outer"]),
                "holes": [dec_loop(h) for h in s["holes"]],
                "depth": s.get("depth", 0),
            } for s in master["surfaces"]],
            "critical": out_crit,
        }

    def dec_coloring(coloring):
        out = dict(coloring)
        wg = coloring.get("wash_geometry")
        if wg and wg.get("loops"):
            out["wash_geometry"] = {
                "loops": [dec_loop(i) for i in wg["loops"]]}
        return out

    icons = {}
    for name, icon in model2["icons"].items():
        variants = {}
        for vname, v in icon["variants"].items():
            variants[vname] = dec_master(v) if "surfaces" in v \
                else dec_coloring(v)
        icons[name] = {"variants": variants}
    return {"icons": icons}


def _max_dev(a, b):
    return max(_resample_error_fast(a, b), _resample_error_fast(b, a))


def compare_models(v3dec, v2dec, v1model):
    """Structural + geometric comparison. Returns a report dict."""
    rep = {"icons": 0, "masters": 0, "colorings": 0, "loops": 0,
           "structure_mismatches": [],
           "critical_mismatches": [],
           "coloring_mismatches": [],
           "node_count_mismatches": [],
           "max_dev": 0.0, "max_dev_id": None,
           "dev_sum": 0.0, "dev_n": 0,
           "dev_hist": {"<0.05": 0, "0.05-0.10": 0, "0.10-0.15": 0,
                        "0.15-0.20": 0, ">=0.20": 0}}
    v1icons = v1model["icons"] if v1model else {}
    for name in sorted(v3dec["icons"]):
        rep["icons"] += 1
        icon3 = v3dec["icons"][name]
        icon2 = v2dec["icons"].get(name)
        if icon2 is None:
            rep["structure_mismatches"].append(f"{name}: missing in v2")
            continue
        icon1 = v1icons.get(name)
        if set(icon3["variants"]) != set(icon2["variants"]):
            rep["structure_mismatches"].append(
                f"{name}: variant sets differ")
            continue
        for vname, v3 in icon3["variants"].items():
            v2 = icon2["variants"][vname]
            v1v = icon1["variants"].get(vname) if icon1 else None
            if "surfaces" in v3:
                rep["masters"] += 1
                if len(v3["surfaces"]) != len(v2["surfaces"]):
                    rep["structure_mismatches"].append(
                        f"{name}:{vname}: surface counts differ")
                    continue
                for si, (s3, s2) in enumerate(
                        zip(v3["surfaces"], v2["surfaces"])):
                    if s3.get("depth", 0) != s2.get("depth", 0):
                        rep["structure_mismatches"].append(
                            f"{name}:{vname}:s{si} depth differs")
                    if len(s3["holes"]) != len(s2["holes"]):
                        rep["structure_mismatches"].append(
                            f"{name}:{vname}:s{si} hole counts differ")
                        continue
                    pairs = [(s3["outer"], s2["outer"])]
                    pairs += list(zip(s3["holes"], s2["holes"]))
                    v1pairs = None
                    if v1v and si < len(v1v["surfaces"]):
                        s1 = v1v["surfaces"][si]
                        v1pairs = [s1["outer"]] + s1["holes"]
                    for li, (l3, l2) in enumerate(pairs):
                        rep["loops"] += 1
                        if v1pairs is not None and li < len(v1pairs):
                            if len(l3) != len(v1pairs[li]):
                                rep["node_count_mismatches"].append(
                                    f"{name}:{vname}:s{si}:loop{li} "
                                    f"n={len(l3)} vs v1 {len(v1pairs[li])}")
                        d = _max_dev(l3, l2)
                        rep["dev_sum"] += d
                        rep["dev_n"] += 1
                        if d > rep["max_dev"]:
                            rep["max_dev"] = d
                            rep["max_dev_id"] = \
                                f"{name}:{vname}:s{si}:loop{li}"
                        if d < 0.05:
                            rep["dev_hist"]["<0.05"] += 1
                        elif d < 0.10:
                            rep["dev_hist"]["0.05-0.10"] += 1
                        elif d < 0.15:
                            rep["dev_hist"]["0.10-0.15"] += 1
                        elif d < 0.20:
                            rep["dev_hist"]["0.15-0.20"] += 1
                        else:
                            rep["dev_hist"][">=0.20"] += 1
                c3, c2 = v3.get("critical"), v2.get("critical")
                if (c3 is None) != (c2 is None):
                    rep["critical_mismatches"].append(
                        f"{name}:{vname}: critical presence differs")
                elif c3 is not None:
                    for k in ("delta_max_u", "delta_vis_u",
                              "delta_predicted_u"):
                        a, b = c3.get(k), c2.get(k)
                        if (a is None) != (b is None):
                            rep["critical_mismatches"].append(
                                f"{name}:{vname}:{k} nullness differs")
                        elif a is not None and abs(a - b) > 0.0015:
                            rep["critical_mismatches"].append(
                                f"{name}:{vname}:{k} {a} vs {b}")
                    if c3.get("delta_binding") != c2.get("delta_binding"):
                        rep["critical_mismatches"].append(
                            f"{name}:{vname}: binding differs")
                    d3, d2 = c3.get("deaths") or [], c2.get("deaths") or []
                    if len(d3) != len(d2):
                        rep["critical_mismatches"].append(
                            f"{name}:{vname}: death counts differ")
                    else:
                        for x, y in zip(d3, d2):
                            if x.get("kind") != y.get("kind") \
                                    or x.get("surface") != y.get("surface") \
                                    or x.get("hole") != y.get("hole") \
                                    or abs(x.get("size_px", 0)
                                           - y.get("size_px", 0)) > 0.015:
                                rep["critical_mismatches"].append(
                                    f"{name}:{vname}: death differs "
                                    f"{x} vs {y}")
                                break
            else:
                rep["colorings"] += 1
                for k in ("base", "mode", "wash_class", "best_rule",
                          "holes"):
                    if v3.get(k) != v2.get(k):
                        rep["coloring_mismatches"].append(
                            f"{name}:{vname}:{k} differs")
                wg3 = v3.get("wash_geometry")
                wg2 = v2.get("wash_geometry")
                if (wg3 is None) != (wg2 is None):
                    rep["coloring_mismatches"].append(
                        f"{name}:{vname}: wash_geometry presence differs")
                elif wg3 is not None:
                    if len(wg3["loops"]) != len(wg2["loops"]):
                        rep["coloring_mismatches"].append(
                            f"{name}:{vname}: wash loop counts differ")
                    else:
                        for li, (l3, l2) in enumerate(
                                zip(wg3["loops"], wg2["loops"])):
                            rep["loops"] += 1
                            d = _max_dev(l3, l2)
                            rep["dev_sum"] += d
                            rep["dev_n"] += 1
                            if d > rep["max_dev"]:
                                rep["max_dev"] = d
                                rep["max_dev_id"] = \
                                    f"{name}:{vname}:wash{li}"
                            if d < 0.05:
                                rep["dev_hist"]["<0.05"] += 1
                            elif d < 0.10:
                                rep["dev_hist"]["0.05-0.10"] += 1
                            elif d < 0.15:
                                rep["dev_hist"]["0.10-0.15"] += 1
                            elif d < 0.20:
                                rep["dev_hist"]["0.15-0.20"] += 1
                            else:
                                rep["dev_hist"][">=0.20"] += 1
                if v3.get("line_xor_rel") is not None or \
                        v2.get("line_xor_rel") is not None:
                    a, b = v3.get("line_xor_rel"), v2.get("line_xor_rel")
                    if (a is None) != (b is None) \
                            or (a is not None and abs(a - b) > 0.00015):
                        rep["coloring_mismatches"].append(
                            f"{name}:{vname}: line_xor_rel differs")
    rep["dev_mean"] = rep["dev_sum"] / rep["dev_n"] if rep["dev_n"] else None
    return rep


def _svg_job(set_name, name, vkey, loops):
    if set_name == "lucide":
        if vkey == "outline":
            path = os.path.join(LUCIDE_OUTLINE_DIR, name + ".svg")
        else:
            path = os.path.join(LUCIDE_EXT_DIR, name + "-filled.svg")
        scale = 1.0
    elif set_name == "phosphor":
        if vkey == "outline":
            path = os.path.join(PHOSPHOR_DIR, "regular", name + ".svg")
        else:
            path = os.path.join(PHOSPHOR_DIR, "fill", name + "-fill.svg")
        scale = PHOSPHOR_SCALE
    else:
        if vkey == "outline":
            path = os.path.join(HEROICONS_DIR, "24", "outline",
                                name + ".svg")
            scale = 1.0
        elif vkey == "filled":
            path = os.path.join(HEROICONS_DIR, "24", "solid",
                                name + ".svg")
            scale = 1.0
        else:
            path = os.path.join(HEROICONS_DIR, "20", "solid",
                                name + ".svg")
            scale = MINI_SCALE
    return (set_name, name, vkey, path, scale, loops)


def _sampled_xor_fallback(job):
    """Arbitrate one master by point sampling when _validate_master_job
    fails. The job's failure is usually pathops DIFFERENCE throwing on
    near-coincident edges (the letter-b filled masters); sampled XOR
    needs no boolean ops, so it decides those. The fallback recomputes
    every other step (union, decompose, rebuild, resample error), so a
    failure in any of those reproduces itself and the master stays
    failed — only a boolean-op failure can be rescued. Returns a
    _validate_master_job-shaped result (ok=True when rescued)."""
    set_name, name, variant, svg_path, scale, loops = job
    out = {"set": set_name, "name": name, "variant": variant,
           "ok": False, "xor": None, "xor_rel": None, "area": None,
           "xor_flat": None, "xor_curved": None, "xor_sampled": None,
           "area_diff": None, "difference_artifact": False,
           "max_resample_err": None, "failure": None,
           "sampled_fallback": True}
    try:
        svg = _read(svg_path)
        union = master_union_from_svg(svg, scale)
        if union is None or union.bounds is None or union.area == 0:
            out["failure"] = "original union empty"
            return out
        out["area"] = abs(union.area)
        rebuilt = rebuild_path_from_loops(loops)
        if rebuilt is None:
            out["failure"] = "rebuild produced empty path"
            return out
        surfaces, problems, _fb = decompose_with_fallback(union)
        if problems:
            out["failure"] = "validate decompose: " + "; ".join(problems)
            return out
        contours = list(union.contours)
        flat = []
        for s in surfaces:
            flat.append(contours[s["outer"]])
            flat.extend(contours[h] for h in s["holes"])
        if len(flat) != len(loops):
            out["failure"] = (f"loop count mismatch: {len(flat)} original "
                              f"contours vs {len(loops)} stored loops")
            return out
        flat_loops = [flatten_contour_fixed(c, FLATTEN_U) for c in flat]
        max_err = 0.0
        for poly, stored in zip(flat_loops, loops):
            max_err = max(max_err, _resample_error_fast(poly, stored))
        out["max_resample_err"] = max_err
        out["xor_sampled"] = sampled_xor_area(union, rebuilt)
        out["xor"] = out["xor_sampled"]
        out["xor_rel"] = out["xor"] / out["area"]
        out["area_diff"] = abs(abs(rebuilt.area) - out["area"])
        out["ok"] = True
        return out
    except Exception as e:  # noqa: BLE001 - per-icon failure is a report item
        out["failure"] = f"{type(e).__name__}: {e}"
        return out


def validate_set_v3(set_name, workers, do_xor=True, limit=None):
    bin_path = os.path.join(MODEL_DIR, f"{set_name}-model-v3.bin")
    with open(bin_path, "rb") as f:
        data = f.read()
    model3 = parse_model(data)
    v3dec = decode_model_points(model3)
    with open(os.path.join(MODEL_DIR, f"{set_name}-model-opt.json")) as f:
        v2dec = decode_v2_model(json.load(f))
    v1model = None
    v1_path = os.path.join(MODEL_DIR, f"{set_name}-model.json")
    if os.path.exists(v1_path):
        with open(v1_path) as f:
            v1model = json.load(f)
    if limit:
        names = sorted(v3dec["icons"])[:limit]
        v3dec = {"icons": {n: v3dec["icons"][n] for n in names}}
        v2dec = {"icons": {n: v2dec["icons"][n] for n in names
                           if n in v2dec["icons"]}}
        if v1model:
            v1model = {"icons": {n: v1model["icons"][n] for n in names
                                 if n in v1model["icons"]}}
    rep = compare_models(v3dec, v2dec, v1model)
    print(f"[{set_name}] compare: {rep['icons']} icons, "
          f"{rep['masters']} masters, {rep['colorings']} colorings, "
          f"{rep['loops']} loops; max dev vs v2 {rep['max_dev']:.4f}u "
          f"at {rep['max_dev_id']}; mean {rep['dev_mean']:.4f}u",
          flush=True)
    print(f"  mismatches: structure {len(rep['structure_mismatches'])}, "
          f"critical {len(rep['critical_mismatches'])}, coloring "
          f"{len(rep['coloring_mismatches'])}, node-count "
          f"{len(rep['node_count_mismatches'])}", flush=True)
    for lst in ("structure_mismatches", "critical_mismatches",
                "coloring_mismatches", "node_count_mismatches"):
        for m in rep[lst][:5]:
            print(f"    {lst}: {m}", flush=True)
    xor_summary = None
    if do_xor:
        jobs = []
        wash_jobs = []
        for name, icon in v3dec["icons"].items():
            for vkey, variant in icon["variants"].items():
                if vkey == "duotone":
                    wg = variant.get("wash_geometry")
                    if wg is not None:
                        duo_path = os.path.join(
                            PHOSPHOR_DIR, "duotone",
                            name + "-duotone.svg")
                        wash_jobs.append((name, duo_path, wg["loops"]))
                    continue
                jobs.append(_svg_job(set_name, name, vkey,
                                     master_loops(variant)))
        print(f"[{set_name}] XOR-validating {len(jobs)} masters "
              f"+ {len(wash_jobs)} wash geometries ...", flush=True)
        results = []
        with Pool(workers) as pool:
            for res in pool.imap_unordered(_validate_master_job, jobs,
                                           chunksize=8):
                results.append(res)
        # Masters where the boolean XOR threw: arbitrate by sampling
        # (no boolean ops). A failure anywhere else reproduces itself
        # in the fallback and the master stays failed.
        jobs_by_key = {(j[1], j[2]): j for j in jobs}
        rescued = []
        fixed = []
        for res in results:
            if res.get("ok"):
                fixed.append(res)
                continue
            fb = _sampled_xor_fallback(jobs_by_key[(res["name"],
                                                    res["variant"])])
            if fb.get("ok"):
                fb["boolean_failure"] = res["failure"]
                rescued.append((res["name"], res["variant"],
                                round(fb["xor"], 3)))
                fixed.append(fb)
            else:
                fixed.append(res)
        results = fixed
        xor_summary = _summarize_validation(results)
        xor_summary["sampled_fallbacks"] = rescued
        by_variant = {}
        for vkey in sorted({r["variant"] for r in results}):
            by_variant[vkey] = _summarize_validation(
                [r for r in results if r["variant"] == vkey])
        xor_summary["by_variant"] = by_variant
        if wash_jobs:
            wresults = []
            with Pool(workers) as pool:
                for res in pool.imap_unordered(_validate_wash_job,
                                               wash_jobs, chunksize=8):
                    wresults.append(res)
            xor_summary["wash_geometry"] = _summarize_validation(wresults)
        print(f"  XOR: {xor_summary['ok']}/{xor_summary['n']} ok, "
              f"mean {xor_summary['xor_mean']:.3f} median "
              f"{xor_summary['xor_median']:.3f} p90 "
              f"{xor_summary['xor_p90']:.3f} max "
              f"{xor_summary['xor_max']:.3f} rel_max "
              f"{xor_summary['xor_rel_max']:.4f}, max resample dev "
              f"{xor_summary['max_resample_err']:.4f}u, artifacts "
              f"{xor_summary['difference_artifacts']}, sampled "
              f"fallbacks {len(rescued)}", flush=True)
    # JS cross-check export (decoded loops for a fixed sample).
    cross = {}
    for name in CROSSCHECK_NAMES:
        icon = v3dec["icons"].get(name)
        if icon is None:
            continue
        cross[name] = {}
        for vkey, variant in icon["variants"].items():
            if "surfaces" in variant:
                cross[name][vkey] = master_loops(variant)
            elif variant.get("wash_geometry"):
                cross[name][vkey + ":wash"] = \
                    variant["wash_geometry"]["loops"]
    return rep, xor_summary, cross


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="lucide")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-xor", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    # Merge with the existing record: a run for one set must not wipe
    # the other sets' results (a phosphor,heroicons run once clobbered
    # the Lucide record).
    out_path = os.path.join(TOPO_DIR, "size-v3-validation.json")
    cross_path = os.path.join(TOPO_DIR, "v3-js-crosscheck.json")
    all_out = {"sets": {}}
    if os.path.exists(out_path):
        with open(out_path) as f:
            all_out = json.load(f)
    cross_all = {}
    if os.path.exists(cross_path):
        with open(cross_path) as f:
            cross_all = json.load(f)
    for set_name in args.sets.split(","):
        set_name = set_name.strip()
        rep, xor_summary, cross = validate_set_v3(
            set_name, args.workers, do_xor=not args.no_xor,
            limit=args.limit)
        all_out["sets"][set_name] = {"compare": rep, "xor": xor_summary}
        cross_all[set_name] = cross
    with open(out_path, "w") as f:
        json.dump(all_out, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")
    with open(cross_path, "w") as f:
        json.dump(cross_all, f, separators=(",", ":"))
    print(f"wrote {cross_path}")


if __name__ == "__main__":
    main()
