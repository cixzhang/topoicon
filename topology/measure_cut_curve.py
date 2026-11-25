#!/usr/bin/env python3
"""Measure CUT-channel curvature: does the midline bow even when the
bridge between the two holes is straight?

Cindy: "the cutout strategy seems still a bit jank. It curves
towards a certain direction even though the line was straight."

For every CUT surface in the 1,810-icon set, replicate cut_channel
stage by stage (sampling -> chaining -> smoothing -> extension) and
measure the midline's deviation from the straight chord between its
own endpoints, at each stage. Also measure whether the two holes'
facing edges are themselves straight (a straight bridge with a
bowed midline is the defect; a curved bridge legitimately needs a
curved channel), and which hole the bulge points toward.

Usage: .venv/bin/python topology/measure_cut_curve.py
Output: topology/cut-curve-data.json
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from fill_generate_cutfix import (_subsample, _midline_chain,
                                  smooth_polyline, _extend_to_boundary,
                                  BRIDGE_WIDE, _bridge_width)
from fill_rules import decompose_form, OUTLINE_DIR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def signed_devs(pts, a, b):
    """Signed perpendicular offset of each point from the chord a->b
    (positive = left of the a->b direction)."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(vx, vy)
    if n < 1e-9:
        return [0.0] * len(pts)
    return [((p[0] - a[0]) * vy - (p[1] - a[1]) * vx) / n for p in pts]


def tls_line_max_dev(pts):
    """Max deviation of points from their total-least-squares line.
    Returns (max_dev, line_angle)."""
    n = len(pts)
    if n < 3:
        return 0.0, 0.0
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    # The TLS direction is the principal axis; the perpendicular
    # deviation uses the minor axis.
    c, s = math.cos(theta), math.sin(theta)
    devs = [abs((p[0] - mx) * (-s) + (p[1] - my) * c) for p in pts]
    return max(devs), theta


def poly_area(poly):
    a = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def midline_stages(h1_poly, h2_poly, outer_poly):
    """Replicate cut_channel, returning every intermediate stage."""
    a = _subsample(h1_poly)
    b = _subsample(h2_poly)
    pairs = []
    min_d2 = float("inf")
    for p in a:
        best, best_d = None, float("inf")
        for q in b:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = q, d
        pairs.append((p, best, best_d))
        min_d2 = min(min_d2, best_d)
    for q in b:
        best, best_d = None, float("inf")
        for p in a:
            d = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
            if d < best_d:
                best, best_d = p, d
        pairs.append((q, best, best_d))
        min_d2 = min(min_d2, best_d)
    thresh = (math.sqrt(min_d2) + 1.0) ** 2
    kept = [(p, q) for p, q, d2 in pairs if d2 <= thresh]
    samples = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in kept]

    def _dedup(grid):
        seen = set()
        out = []
        for x, y in samples:
            key = (round(x / grid), round(y / grid))
            if key not in seen:
                seen.add(key)
                out.append((x, y))
        return out

    fine = _dedup(0.4)
    coarse = _dedup(1.0)
    chain = _midline_chain(fine)
    grid = "fine"
    if chain is None:
        chain = _midline_chain(coarse)
        grid = "coarse"
    if chain is None:
        return {"samples": samples, "kept": kept, "chain": None,
                "grid": grid, "min_dist": math.sqrt(min_d2)}
    smoothed = smooth_polyline(chain, passes=2)
    ext = _extend_to_boundary(smoothed, outer_poly)
    extended = list(reversed(ext[0])) + smoothed + ext[1]
    return {"samples": samples, "kept": kept, "chain": chain,
            "smoothed": smoothed, "extended": extended,
            "ext": ext, "grid": grid, "min_dist": math.sqrt(min_d2)}


def axis_spread(angles):
    """Circular spread (degrees) of undirected axes (angles modulo
    180 deg): double the angles, take the circular range."""
    if not angles:
        return 0.0
    doubled = sorted((2 * a) % 360.0 for a in angles)
    # Largest gap between consecutive doubled angles; spread is the
    # complement.
    gaps = [(doubled[(i + 1) % len(doubled)] - doubled[i]) % 360.0
            for i in range(len(doubled))]
    return (360.0 - max(gaps)) / 2 if gaps else 0.0


def analyze_surface(name, si, s):
    from fill_rules import point_to_poly_distance
    h1, h2 = s["holes"]
    bw = _bridge_width(h1, h2)
    if bw >= BRIDGE_WIDE:
        return None
    st = midline_stages(h1["poly"], h2["poly"], s["outer_poly"])
    rec = {"name": name, "surface": si,
           "bridge_width": round(bw, 3),
           "min_dist": round(st["min_dist"], 3),
           "n_samples": len(st["samples"]),
           "grid": st["grid"],
           "h1_area": round(h1["area"], 2),
           "h2_area": round(h2["area"], 2)}
    # Pair-direction spread: the bridge is a straight band iff the
    # kept nearest-pair vectors all point the same way (mod 180).
    # A wrapping bridge (home's door) rotates the pair direction.
    pair_angles = [math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))
                   for p, q in st["kept"]]
    rec["pair_dir_spread"] = round(axis_spread(pair_angles), 1)
    rec["bridge_straight"] = rec["pair_dir_spread"] <= 20.0
    if st["chain"] is None:
        rec["chained"] = False
        return rec
    rec["chained"] = True
    ext = st["extended"]
    sm = st["smoothed"]
    # The visible channel spans the extended chain; the chord is its
    # endpoint-to-endpoint line.
    chord_len = math.hypot(ext[-1][0] - ext[0][0],
                           ext[-1][1] - ext[0][1])
    devs_ext = signed_devs(ext, ext[0], ext[-1])
    devs_sm = signed_devs(sm, sm[0], sm[-1])
    devs_raw = signed_devs(st["samples"], ext[0], ext[-1])
    i_max = max(range(len(devs_ext)), key=lambda i: abs(devs_ext[i]))
    rec["chord_len"] = round(chord_len, 2)
    rec["n_chain"] = len(st["chain"])
    rec["n_extended"] = len(ext)
    rec["max_dev_ext"] = round(abs(devs_ext[i_max]), 3)
    rec["max_dev_signed"] = round(devs_ext[i_max], 3)
    rec["rel_bow"] = round(abs(devs_ext[i_max]) / max(chord_len, 1e-9), 3)
    rec["max_dev_smooth"] = round(max(abs(d) for d in devs_sm), 3)
    rec["max_dev_raw"] = round(max(abs(d) for d in devs_raw), 3)
    rec["max_dev_point"] = [round(ext[i_max][0], 2),
                            round(ext[i_max][1], 2)]
    # Equidistance error along the smoothed chain: on the true
    # medial axis, dist-to-h1 == dist-to-h2 everywhere. A nonzero
    # (d1 - d2) means the midline sits off-center; a drift in it
    # along the chain means the channel curves toward one hole.
    errs = []
    for pt in sm:
        d1 = point_to_poly_distance(pt, h1["poly"])
        d2 = point_to_poly_distance(pt, h2["poly"])
        errs.append(d1 - d2)
    half = max(1, len(errs) // 2)
    first = sum(errs[:half]) / half
    second = sum(errs[half:]) / max(1, len(errs) - half)
    rec["equi_mean"] = round(sum(errs) / len(errs), 3)
    rec["equi_max_abs"] = round(max(abs(e) for e in errs), 3)
    rec["equi_drift"] = round(second - first, 3)
    # Extension angles: each end's extension direction vs the
    # smoothed chain's endpoint-chord direction. An angled extension
    # bends the visible channel at the ends.
    chord_ang = math.degrees(math.atan2(sm[-1][1] - sm[0][1],
                                        sm[-1][0] - sm[0][0]))
    ext_angs = []
    for slot in (0, 1):
        seg = st["ext"][slot]
        if len(seg) >= 2:
            a = math.degrees(math.atan2(seg[-1][1] - seg[0][1],
                                        seg[-1][0] - seg[0][0]))
        elif len(seg) == 1:
            end = sm[0] if slot == 0 else sm[-1]
            a = math.degrees(math.atan2(seg[0][1] - end[1],
                                        seg[0][0] - end[0]))
        else:
            continue
        # Undirected difference vs the chord direction.
        diff = abs((a - chord_ang + 90) % 180 - 90)
        ext_angs.append(round(diff, 1))
    rec["ext_angles"] = ext_angs
    rec["ext_angle_max"] = max(ext_angs) if ext_angs else 0.0
    # Which hole does the bulge point toward? Sign of each hole
    # centroid's offset from the chord, vs the bulge sign.
    c1 = h1["centroid"]
    c2 = h2["centroid"]
    s1 = signed_devs([c1], ext[0], ext[-1])[0]
    s2 = signed_devs([c2], ext[0], ext[-1])[0]
    bulge_sign = 1 if devs_ext[i_max] >= 0 else -1
    toward = None
    if bulge_sign * s1 > 0 and bulge_sign * s2 <= 0:
        toward = "h1"
    elif bulge_sign * s2 > 0 and bulge_sign * s1 <= 0:
        toward = "h2"
    rec["bulge_toward"] = toward
    smaller = "h1" if h1["area"] < h2["area"] else "h2"
    rec["bulge_toward_smaller"] = (toward == smaller)
    return rec


def main():
    gen = json.load(open(os.path.join(
        ROOT, "topology", "fill-generated.json")))
    cut_names = sorted(
        name for name, r in gen["records"].items()
        if any(d.get("rule") == "CUT" for d in r.get("decisions", [])))
    print(f"CUT icons: {len(cut_names)}")
    records = []
    for i, name in enumerate(cut_names):
        if i % 50 == 0:
            print(f"  {i}/{len(cut_names)} ...", flush=True)
        o = decompose_form(open(os.path.join(OUTLINE_DIR,
                                             name + ".svg")).read())
        if not o["ok"]:
            continue
        for si, s in enumerate(o["surfaces"]):
            if s["depth"] != 0 or len(s["holes"]) != 2:
                continue
            rec = analyze_surface(name, si, s)
            if rec is not None:
                records.append(rec)
    chained = [r for r in records if r.get("chained")]
    unchained = [r for r in records if not r.get("chained")]
    devs = sorted(r["max_dev_smooth"] for r in chained)
    n = len(devs)
    med = devs[n // 2] if n else 0.0
    p90 = devs[int(0.9 * n)] if n else 0.0
    straight = [r for r in chained if r.get("bridge_straight")]
    bowed = [r for r in straight if r["max_dev_smooth"] > 0.3]
    bowed05 = [r for r in straight if r["max_dev_smooth"] > 0.5]
    toward_smaller = [r for r in chained
                      if r.get("bulge_toward_smaller")]
    toward_known = [r for r in chained
                    if r.get("bulge_toward") is not None]
    equi = sorted(abs(r["equi_mean"]) for r in chained)
    drift = sorted(abs(r["equi_drift"]) for r in chained)
    exta = sorted(r["ext_angle_max"] for r in chained)
    agg = {
        "cut_surfaces": len(records),
        "chained": len(chained),
        "unchained_fallback": len(unchained),
        "smooth_dev_median": round(med, 3),
        "smooth_dev_p90": round(p90, 3),
        "smooth_dev_max": round(devs[-1], 3) if n else 0.0,
        "bridge_straight_n": len(straight),
        "straight_bridge_bowed_over_0.3": len(bowed),
        "straight_bridge_bowed_over_0.5": len(bowed05),
        "bulge_toward_known": len(toward_known),
        "bulge_toward_smaller": len(toward_smaller),
        "equi_mean_abs_median": round(equi[n // 2], 3) if n else 0.0,
        "equi_mean_abs_p90": round(equi[int(0.9 * n)], 3) if n else 0.0,
        "equi_drift_abs_median": round(drift[n // 2], 3) if n else 0.0,
        "equi_drift_abs_p90": round(drift[int(0.9 * n)], 3) if n else 0.0,
        "ext_angle_max_median": round(exta[n // 2], 1) if n else 0.0,
        "ext_angle_max_p90": round(exta[int(0.9 * n)], 1) if n else 0.0,
    }
    out = {"aggregate": agg,
           "records": sorted(records,
                             key=lambda r: -r.get("max_dev_smooth", 0))}
    with open(os.path.join(ROOT, "topology",
                           "cut-curve-data.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(agg, indent=1))
    print("\nWorst 10 STRAIGHT-bridge icons by smoothed-midline bow:")
    for r in sorted(straight, key=lambda r: -r["max_dev_smooth"])[:10]:
        print(f"  {r['name']:22s} bow {r['max_dev_smooth']:.3f}u "
              f"raw {r['max_dev_raw']:.3f} ext {r['max_dev_ext']:.3f} "
              f"spread {r['pair_dir_spread']:.0f}deg "
              f"equi mean {r['equi_mean']:+.3f} drift {r['equi_drift']:+.3f} "
              f"max {r['equi_max_abs']:.3f} extang {r['ext_angle_max']:.0f}deg "
              f"toward {r.get('bulge_toward')} smaller={r.get('bulge_toward_smaller')} "
              f"areas {r.get('h1_area')}/{r.get('h2_area')}")
    print("\nWorst 10 overall by smoothed-midline bow:")
    for r in out["records"][:10]:
        print(f"  {r['name']:22s} bow {r.get('max_dev_smooth', float('nan')):.3f}u "
              f"spread {r.get('pair_dir_spread', 0):.0f}deg "
              f"straight={r.get('bridge_straight')}")


if __name__ == "__main__":
    main()
