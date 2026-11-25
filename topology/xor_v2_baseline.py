#!/usr/bin/env python3
"""xor_v2_baseline.py — one-off: run the same XOR validation the v3
validation runs, but on the v2 model's decoded loops, so SIZE.md can
quote v2-vs-union XOR numbers next to v3's. Not part of the v3
pipeline; the v3 record lives in validate_v3.py.

Usage: python3 topology/xor_v2_baseline.py --sets lucide [--workers 4]
Output: topology/size-v2-xor-baseline.json
"""
import argparse
import json
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from encode_model import (_summarize_validation, _validate_master_job,  # noqa: E402
                          master_loops)
from validate_v3 import _svg_job, decode_v2_model  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO = os.path.join(ROOT, "topology")
MODEL_DIR = os.path.join(TOPO, "model")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="lucide")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    out = {}
    for set_name in [s.strip() for s in args.sets.split(",")]:
        with open(os.path.join(MODEL_DIR,
                               f"{set_name}-model-opt.json")) as f:
            v2 = decode_v2_model(json.load(f))
        jobs = []
        for name, icon in v2["icons"].items():
            for vkey, variant in icon["variants"].items():
                if "surfaces" not in variant:
                    continue
                jobs.append(_svg_job(set_name, name, vkey,
                                     master_loops(variant)))
        print(f"[{set_name}] XOR-validating {len(jobs)} v2 masters ...",
              flush=True)
        results = []
        with Pool(args.workers) as pool:
            for res in pool.imap_unordered(_validate_master_job, jobs,
                                           chunksize=8):
                results.append(res)
        summary = _summarize_validation(results)
        out[set_name] = summary
        print(f"  v2 XOR: {summary['ok']}/{summary['n']} ok, mean "
              f"{summary['xor_mean']:.3f} median {summary['xor_median']:.3f} "
              f"p90 {summary['xor_p90']:.3f} max {summary['xor_max']:.3f} "
              f"rel_max {summary['xor_rel_max']:.4f}, max resample dev "
              f"{summary['max_resample_err']:.4f}u, artifacts "
              f"{summary['difference_artifacts']}", flush=True)
    path = os.path.join(TOPO, "size-v2-xor-baseline.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
