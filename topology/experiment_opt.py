#!/usr/bin/env python3
"""Experiments for the optimized model format (v2): measure each lever
on the sample model + a Lucide subset before committing to the format.

Levers:
  (1) Douglas-Peucker simplification of resampled loops at 0.05u.
  (2) Loop sharing: exact-match rate within an icon (across variants)
      and across the whole set, keyed by a loop hash.
  (3) Delta encoding of point sequences (integer hundredths).
  (4) Coordinate quantization (2 decimals vs 1).
  (5) Critical-block compaction (drop width_u, deaths as arrays).
  (6) Short keys / dropping always-default fields.

Usage: .venv/bin/python topology/experiment_opt.py [--limit N]
"""
import gzip
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def compact(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


# ------------------------------------------------------------------
# Douglas-Peucker on a closed loop, tolerance tol.
# Split at the start point and its farthest point; DP each open chain.
# Guarantees every dropped vertex lies within tol of the kept polyline
# (Hausdorff distance between the two closed polygons <= tol).
# ------------------------------------------------------------------

def _perp_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / seg_len_sq
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dp_chain(pts, tol):
    """pts: open chain (list of [x, y]). Returns kept indices."""
    n = len(pts)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        worst_d, worst_i = 0.0, -1
        for i in range(a + 1, b):
            d = _perp_dist(pts[i][0], pts[i][1], ax, ay, bx, by)
            if d > worst_d:
                worst_d, worst_i = d, i
        if worst_i >= 0 and worst_d > tol:
            keep[worst_i] = True
            stack.append((a, worst_i))
            stack.append((worst_i, b))
    return [i for i, k in enumerate(keep) if k]


def simplify_loop(loop, tol=0.05):
    """Simplify a closed loop (no duplicated closing point). Keeps the
    start point (index 0) and the farthest point as chain endpoints,
    so the top-center start rule survives."""
    n = len(loop)
    if n <= 4:
        return loop
    # Farthest point from the start point (split anchor).
    x0, y0 = loop[0]
    far = max(range(1, n),
              key=lambda i: (loop[i][0] - x0) ** 2 + (loop[i][1] - y0) ** 2)
    chain_a = loop[0:far + 1]
    chain_b = loop[far:] + [loop[0]]
    kept_a = _dp_chain(chain_a, tol)
    kept_b = _dp_chain(chain_b, tol)
    out = [chain_a[i] for i in kept_a]
    # chain_b[0] == loop[far] == chain_a[-1]; skip the duplicate, and
    # skip chain_b's last point (== loop[0], the loop start).
    out.extend(chain_b[i] for i in kept_b[1:-1])
    return out if len(out) >= 3 else loop


def max_deviation(orig, simp):
    """Max distance from each original vertex to the simplified polygon
    (one-sided Hausdorff; the reverse is 0 since simp verts are a
    subset of orig verts)."""
    worst = 0.0
    m = len(simp)
    for (px, py) in orig:
        best = None
        for i in range(m):
            ax, ay = simp[i]
            bx, by = simp[(i + 1) % m]
            d = _perp_dist(px, py, ax, ay, bx, by)
            if best is None or d < best:
                best = d
        worst = max(worst, best)
    return worst


def iter_masters(model):
    for name, icon in model["icons"].items():
        for variant, v in icon["variants"].items():
            if "surfaces" in v:
                yield name, variant, v


def iter_loops(master):
    for s in master["surfaces"]:
        yield s["outer"]
        for h in s["holes"]:
            yield h


def loop_key(loop):
    return tuple((p[0], p[1]) for p in loop)


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) \
        if "--limit" in sys.argv else None

    sample = json.load(open(os.path.join(MODEL_DIR, "sample-model.json")))
    lucide = json.load(open(os.path.join(MODEL_DIR, "lucide-model.json")))
    if limit:
        names = sorted(lucide["icons"])[:limit]
        lucide["icons"] = {n: lucide["icons"][n] for n in names}
    print(f"lucide subset: {len(lucide['icons'])} icons", flush=True)

    # --- (1) DP simplification ------------------------------------
    for label, model in (("sample", sample), ("lucide", lucide)):
        for tol in (0.05, 0.025):
            nodes_before = nodes_after = 0
            worst_dev = 0.0
            loops = 0
            for _n, _v, m in iter_masters(model):
                for loop in iter_loops(m):
                    simp = simplify_loop(loop, tol)
                    nodes_before += len(loop)
                    nodes_after += len(simp)
                    loops += 1
                    if loops % 500 == 0:
                        worst_dev = max(worst_dev,
                                        max_deviation(loop, simp))
            print(f"[{label}] DP tol={tol}: loops={loops} "
                  f"nodes {nodes_before} -> {nodes_after} "
                  f"({nodes_after / nodes_before:.1%}) "
                  f"sampled max dev {worst_dev:.4f}u", flush=True)

    # --- (2) Loop sharing ------------------------------------------
    for label, model in (("sample", sample), ("lucide", lucide)):
        # Within-icon sharing: same loop hash in 2+ variants of one icon.
        shared_within = 0
        total_loops = 0
        per_icon_shared = []
        for name, icon in model["icons"].items():
            seen = {}
            icon_total = 0
            icon_shared = 0
            for variant, v in icon["variants"].items():
                if "surfaces" not in v:
                    continue
                for loop in iter_loops(v):
                    icon_total += 1
                    k = loop_key(loop)
                    if k in seen:
                        icon_shared += 1
                    else:
                        seen[k] = True
            total_loops += icon_total
            shared_within += icon_shared
            per_icon_shared.append(icon_shared)
        # Global sharing: same loop hash anywhere in the set.
        seen_global = set()
        global_dup = 0
        for _n, _v, m in iter_masters(model):
            for loop in iter_loops(m):
                k = loop_key(loop)
                if k in seen_global:
                    global_dup += 1
                else:
                    seen_global.add(k)
        print(f"[{label}] loops={total_loops} within-icon exact dups="
              f"{shared_within} ({shared_within / total_loops:.1%}), "
              f"global exact dups={global_dup} "
              f"({global_dup / total_loops:.1%}), unique loops="
              f"{len(seen_global)}", flush=True)

    # --- field survey: depth values, critical shapes ---------------
    depths = {}
    crit_keys = {}
    death_kinds = {}
    for _n, _v, m in iter_masters(lucide):
        for s in m["surfaces"]:
            depths[s.get("depth")] = depths.get(s.get("depth"), 0) + 1
        if m.get("critical"):
            for k in m["critical"]:
                crit_keys[k] = crit_keys.get(k, 0) + 1
            for d in m["critical"].get("deaths", []):
                death_kinds[d.get("kind")] = death_kinds.get(d.get("kind"), 0) + 1
                for k in d:
                    crit_keys["death." + k] = crit_keys.get("death." + k, 0) + 1
    print("depth values:", depths)
    print("critical keys:", crit_keys)
    print("death kinds:", death_kinds)

    # --- (3)/(4)/(5)/(6) encoding levers on the sample model -------
    # Baseline: whole-file gzip of the sample model.
    raw = compact(sample)
    print(f"[sample] baseline raw={len(raw)} gz={gz(raw)}")

    # (5) critical compaction only: drop width_u, deaths as arrays.
    def compact_critical(c):
        if c is None:
            return None
        out = {k: v for k, v in c.items() if k != "deaths"}
        out["deaths"] = [[d.get("kind"), d.get("surface"), d.get("hole"),
                          d.get("size_px")]
                         for d in c.get("deaths", [])]
        return out

    import copy
    m5 = copy.deepcopy(sample)
    for _n, _v, m in iter_masters(m5):
        if m.get("critical"):
            m["critical"] = compact_critical(m["critical"])
    raw5 = compact(m5)
    print(f"[sample] critical-compact raw={len(raw5)} gz={gz(raw5)}")

    # (1) DP only.
    m1 = copy.deepcopy(sample)
    for _n, _v, m in iter_masters(m1):
        for s in m["surfaces"]:
            s["outer"] = simplify_loop(s["outer"], 0.05)
            s["holes"] = [simplify_loop(h, 0.05) for h in s["holes"]]
    raw1 = compact(m1)
    print(f"[sample] DP-0.05 only raw={len(raw1)} gz={gz(raw1)}")

    # (1)+(5).
    m15 = copy.deepcopy(m1)
    for _n, _v, m in iter_masters(m15):
        if m.get("critical"):
            m["critical"] = compact_critical(m["critical"])
    raw15 = compact(m15)
    print(f"[sample] DP+critical raw={len(raw15)} gz={gz(raw15)}")

    # (3) delta encoding (integer hundredths) on top of DP+critical.
    def delta_loop(loop):
        pts = [[int(round(p[0] * 100)), int(round(p[1] * 100))]
               for p in loop]
        out = [pts[0][0], pts[0][1]]
        for i in range(1, len(pts)):
            out.append(pts[i][0] - pts[i - 1][0])
            out.append(pts[i][1] - pts[i - 1][1])
        return out

    m3 = copy.deepcopy(m15)
    for _n, _v, m in iter_masters(m3):
        for s in m["surfaces"]:
            s["outer"] = delta_loop(s["outer"])
            s["holes"] = [delta_loop(h) for h in s["holes"]]
    raw3 = compact(m3)
    print(f"[sample] DP+critical+delta raw={len(raw3)} gz={gz(raw3)}")

    # (4) 1-decimal quantization instead of 2 (on DP+critical, no delta).
    def quant_loop(loop, places):
        return [[round(p[0], places), round(p[1], places)] for p in loop]

    m4 = copy.deepcopy(m15)
    for _n, _v, m in iter_masters(m4):
        for s in m["surfaces"]:
            s["outer"] = quant_loop(s["outer"], 1)
            s["holes"] = [quant_loop(h, 1) for h in s["holes"]]
    raw4 = compact(m4)
    print(f"[sample] DP+critical+1dec raw={len(raw4)} gz={gz(raw4)}")

    # (4b) 1-decimal + delta (delta in tenths).
    def delta_loop_tenths(loop):
        pts = [[int(round(p[0] * 10)), int(round(p[1] * 10))]
               for p in loop]
        out = [pts[0][0], pts[0][1]]
        for i in range(1, len(pts)):
            out.append(pts[i][0] - pts[i - 1][0])
            out.append(pts[i][1] - pts[i - 1][1])
        return out

    m4b = copy.deepcopy(m15)
    for _n, _v, m in iter_masters(m4b):
        for s in m["surfaces"]:
            s["outer"] = delta_loop_tenths(s["outer"])
            s["holes"] = [delta_loop_tenths(h) for h in s["holes"]]
    raw4b = compact(m4b)
    print(f"[sample] DP+critical+1dec+delta raw={len(raw4b)} gz={gz(raw4b)}")

    # (6) short keys on top of DP+critical+delta.
    def short_keys(model):
        out = {"f": model["format"], "v": 2, "g": model["grid"],
               "s": model.get("sources"), "i": {}}
        for name, icon in model["icons"].items():
            vs = {}
            for variant, v in icon["variants"].items():
                if "surfaces" in v:
                    vs[variant] = {
                        "s": [{"o": s["outer"], "h": s["holes"]}
                              for s in v["surfaces"]],
                        "c": v.get("critical")}
                else:
                    vs[variant] = v
            out["i"][name] = {"v": vs}
        return out

    m6 = short_keys(m3)
    raw6 = compact(m6)
    print(f"[sample] DP+critical+delta+shortkeys raw={len(raw6)} "
          f"gz={gz(raw6)}")


if __name__ == "__main__":
    main()
