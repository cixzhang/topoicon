#!/usr/bin/env python3
"""Follow-up size measurements for TOPOLOGY.md §12.

1. Full-set CONTROL-POINT serialization (Bezier control points +
   flags, same JSON encoding as the resampled form) for outline +
   filled — exact totals, to compare against the resampled form.
2. Gzipped SVG bytes for both sets (fair baseline: the topology
   JSON numbers are also reported gzipped).
3. Resampled-form dead-weight fraction on a 200-icon sample:
   hole-loop nodes / total nodes in the adaptive resampled form
   (role-tracked — the main script records only totals).
4. Resample time per loop (the "resample on demand" cost: if the
   storage form is control points, morphing resamples at load).

Usage: .venv/bin/python topology/measure_size_followup.py
Output: topology/size-perf-followup.json
"""
import gzip
import json
import os
import random
import statistics
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

from convert import convert_svg
from build_font import union_paths
from topology import (decompose, flatten_contour,
                      resample_closed_corners, resample_error)
from measure_size_perf import adaptive_nodes, NODE_CANDIDATES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTLINE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")
EXTENDED_DIR = os.path.join(
    ROOT, "node_modules", "lucide-extended-static", "icons")


def _round_pt(pt):
    return [round(pt[0], 2), round(pt[1], 2)]


def serialize_control_points(name, svg_text):
    """Control-point form: Bezier control points + a flags string
    ('1' = on-curve, '0' = off-curve) per loop. Returns byte counts."""
    conv = convert_svg(svg_text)
    union, _ = union_paths(conv["paths"])
    surfaces, problems = decompose(union)
    if problems:
        return {"name": name, "error": "; ".join(problems)}
    contours = list(union.contours)
    s_out = []
    for s in surfaces:
        loops = []
        for idx in [s["outer"]] + s["holes"]:
            c = contours[idx]
            # Points + flags from SegmentToPointPen (as in
            # convert.pathops_to_d): implied on-curve midpoints are
            # materialized as explicit points, so the stored form is
            # self-contained (a decoder need not re-derive them) —
            # the same canonicalization the font build applies.
            from fontTools.pens.recordingPen import RecordingPen
            from fontTools.pens.pointPen import SegmentToPointPen

            class _Collect:
                def __init__(self):
                    self.contours = []
                    self._cur = None

                def beginPath(self, identifier=None, **kwargs):
                    self._cur = []

                def endPath(self):
                    self.contours.append(self._cur)
                    self._cur = None

                def addPoint(self, pt, segmentType=None, smooth=False,
                             name=None, **kwargs):
                    self._cur.append((pt, segmentType))

                def addComponent(self, *a, **k):
                    raise ValueError("no components")

            rp = RecordingPen()
            c.draw(rp)
            col = _Collect()
            sp = SegmentToPointPen(col)
            for op, args in rp.value:
                getattr(sp, op)(*args)
            pts = [_round_pt(p) for p, _ in col.contours[0]]
            flags = "".join(
                "1" if t in ("move", "line", "curve", "qcurve") else "0"
                for _, t in col.contours[0])
            loops.append({"p": pts, "f": flags})
        s_out.append({"o": loops[0], "h": loops[1:], "a": 0})
    doc = {"n": name, "s": s_out}
    raw = json.dumps(doc, separators=(",", ":")).encode()
    return {"name": name, "raw_bytes": len(raw),
            "gzip_bytes": len(gzip.compress(raw, compresslevel=9))}


def _cp_job(job):
    name, path = job
    try:
        return serialize_control_points(name, open(path).read())
    except Exception as e:  # noqa: BLE001 - per-icon failure is a data point
        return {"name": name, "error": f"failed: {e}"}


def gzip_svg_bytes(icon_dir, suffix=".svg"):
    total_raw = 0
    total_gz = 0
    n = 0
    for f in sorted(os.listdir(icon_dir)):
        if not f.endswith(suffix):
            continue
        data = open(os.path.join(icon_dir, f), "rb").read()
        total_raw += len(data)
        total_gz += len(gzip.compress(data, compresslevel=9))
        n += 1
    return {"icons": n, "raw_total": total_raw, "gzip_total": total_gz,
            "gzip_mean": round(total_gz / n, 1) if n else None}


def dead_weight_sample(names, icon_dir, n_sample=200, seed=7):
    """Resampled-form dead-weight fraction on a sample: hole-loop
    nodes / total nodes, adaptive counts, role-tracked."""
    rng = random.Random(seed)
    sample = sorted(rng.sample(names, min(n_sample, len(names))))
    hole_nodes = 0
    total_nodes = 0
    resample_times = []
    for name in sample:
        svg = open(os.path.join(icon_dir, name + ".svg")).read()
        conv = convert_svg(svg)
        union, _ = union_paths(conv["paths"])
        surfaces, _ = decompose(union)
        contours = list(union.contours)
        for s in surfaces:
            for role, idx in ([("outer", s["outer"])]
                              + [("hole", h) for h in s["holes"]]):
                poly = flatten_contour(contours[idx], segment_length=0.05)
                t0 = time.perf_counter()
                n, _err, _pts = adaptive_nodes(poly)
                resample_times.append(time.perf_counter() - t0)
                total_nodes += n
                if role == "hole":
                    hole_nodes += n
    resample_times.sort()
    return {
        "n_icons": len(sample),
        "hole_nodes": hole_nodes,
        "total_nodes": total_nodes,
        "dead_fraction": round(hole_nodes / total_nodes, 4),
        "resample_ms_per_loop": {
            "mean": round(statistics.mean(resample_times) * 1000, 3),
            "median": round(statistics.median(resample_times) * 1000, 3),
            "p90": round(resample_times[int(len(resample_times) * 0.9)]
                         * 1000, 3),
            "max": round(max(resample_times) * 1000, 3),
            "loops": len(resample_times),
        },
    }


def main():
    out = {}
    outline_names = sorted(f[:-4] for f in os.listdir(OUTLINE_DIR)
                           if f.endswith(".svg"))
    filled_names = sorted(f[:-11] for f in os.listdir(EXTENDED_DIR)
                          if f.endswith("-filled.svg"))
    for label, names, icon_dir, suffix in (
            ("outline", outline_names, OUTLINE_DIR, ".svg"),
            ("filled", filled_names, EXTENDED_DIR, "-filled.svg")):
        jobs = [(n, os.path.join(icon_dir, n + suffix)) for n in names]
        t0 = time.perf_counter()
        with Pool(4) as pool:
            recs = {r["name"]: r for r in pool.imap_unordered(
                _cp_job, jobs, chunksize=8)}
        dt = time.perf_counter() - t0
        ok = {n: r for n, r in recs.items() if "error" not in r}
        raw = sorted(r["raw_bytes"] for r in ok.values())
        gz = sorted(r["gzip_bytes"] for r in ok.values())
        out[f"control_point_{label}"] = {
            "icons": len(ok),
            "errors": sorted(n for n, r in recs.items() if "error" in r),
            "raw_bytes": {"total": sum(raw),
                          "median": statistics.median(raw),
                          "mean": round(statistics.mean(raw), 1)},
            "gzip_bytes": {"total": sum(gz),
                           "median": statistics.median(gz),
                           "mean": round(statistics.mean(gz), 1)},
            "wall_seconds": round(dt, 1),
        }
    out["gzip_svg"] = {
        "outline": gzip_svg_bytes(OUTLINE_DIR),
        "filled": gzip_svg_bytes(EXTENDED_DIR, suffix="-filled.svg"),
    }
    out["dead_weight_resampled"] = dead_weight_sample(
        outline_names, OUTLINE_DIR)
    with open(os.path.join(ROOT, "topology",
                           "size-perf-followup.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
