#!/usr/bin/env python3
"""Measure delta-coded exact masters against full exact paths (GR1 experiment).

  python3 scripts/measure_delta_masters.py --masters manifest.json [--anchor 500] [--pole 700] [--out report.json]

The manifest is the one encode_v3.py --masters reads. For every icon and
style, the anchor master is stored in full; every other master is stored
as residuals against a prediction (the anchor, or anchor-pole
interpolation for weights between and beyond them). The report gives:
gzip bytes of all exact path data in full vs delta-coded, the bound with a
perfect prediction, masters that fall back to full paths (different path
counts), the residual distribution, the outliers, and an exactness check
(every decoded master equals its source).
"""
import argparse, gzip, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as E3  # noqa: E402
import exact_path as X  # noqa: E402
import delta_path as D  # noqa: E402


def values(d):
    k, s, sp = D.normalize(d)
    return [x for seg in s for x in seg], k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masters", required=True)
    ap.add_argument("--anchor", type=int, default=500)
    ap.add_argument("--pole", type=int, default=700)
    ap.add_argument("--out")
    a = ap.parse_args()
    man = json.load(open(a.masters))
    full, delta, ideal = E3.Writer(), E3.Writer(), E3.Writer()
    fallback, residuals, per_master, exact_ok, exact_bad = [], [], [], 0, 0
    plan = []
    for name, entries in man["icons"].items():
        by_style = {}
        for e in entries:
            by_style.setdefault(e["style"], {})[e["weight"]] = E3.source_paths(e["file"])
        for style, by_w in by_style.items():
            anchor = [D.normalize(p["d"]) for p in by_w[a.anchor]]
            pole = [D.normalize(p["d"]) for p in by_w[a.pole]] if a.pole in by_w else None
            for w in sorted(by_w):
                paths = by_w[w]
                for p in paths:
                    X.encode_path(full, p["d"])
                if w == a.anchor:
                    for p in paths:
                        X.encode_path(delta, p["d"]); X.encode_path(ideal, p["d"])
                    continue
                masters = [D.normalize(p["d"]) for p in paths]
                use_pole = pole is not None and w != a.pole and len(pole) == len(anchor)
                if len(masters) != len(anchor):
                    fallback.append(f"{name}/{style}@{w}: {len(masters)} paths vs {len(anchor)}")
                    delta.u8(255); ideal.u8(255)
                    for p in paths:
                        X.encode_path(delta, p["d"]); X.encode_path(ideal, p["d"])
                    plan.append(None)
                    continue
                delta.u8(1); ideal.u8(1)
                preds, worst = [], 0
                for i, m in enumerate(masters):
                    pred = D.predict(anchor[i], pole[i] if use_pole else None,
                                     w - a.anchor, a.pole - a.anchor)
                    preds.append(pred)
                    res = D.encode(delta, anchor[i], pred, m)
                    residuals.extend(res)
                    worst = max([worst] + [abs(x) for x in res])
                    # bound: a perfect prediction on aligned segments
                    match = D.alignment(anchor[i][0], m[0])
                    ideal.uvarint(len(m[2]))
                    for letter in m[2]:
                        ideal.u8(D.LETTERS.index(letter))
                    cx = cy = 0
                    for j, (kind, letter) in enumerate(zip(m[0], m[2])):
                        if kind == "Z":
                            continue
                        for x in D._spelled(letter, m[1][j], cx, cy):
                            ideal.svarint(0 if j in match else x)
                        cx, cy = m[1][j][-2], m[1][j][-1]
                plan.append(preds)
                per_master.append((worst / 1000, f"{name}/{style}@{w}"))
    # exactness: decode the delta stream in the same order
    r, k = E3.Reader(delta.bytes()), 0
    for name, entries in man["icons"].items():
        by_style = {}
        for e in entries:
            by_style.setdefault(e["style"], {})[e["weight"]] = E3.source_paths(e["file"])
        for style, by_w in by_style.items():
            for w in sorted(by_w):
                src = by_w[w]
                if w == a.anchor:
                    got = [X.decode_path(r) for _ in src]
                else:
                    flag, preds = r.u8(), plan[k]; k += 1
                    got = ([X.decode_path(r) for _ in src] if flag == 255
                           else [D.to_path(*D.decode(r, p)) for p in preds])
                for g, s in zip(got, src):
                    if values(g) == values(s["d"]):
                        exact_ok += 1
                    else:
                        exact_bad += 1
    absr = sorted(abs(x) for x in residuals)
    q = lambda p: absr[int(p * (len(absr) - 1))] / 1000 if absr else 0
    per_master.sort(reverse=True)
    report = {
        "bytes_gz_full": len(gzip.compress(full.bytes(), 9)),
        "bytes_gz_delta": len(gzip.compress(delta.bytes(), 9)),
        "bytes_gz_perfect_prediction_bound": len(gzip.compress(ideal.bytes(), 9)),
        "masters_fallback_full": len(fallback), "fallback": fallback,
        "residual_u": {"p50": q(.5), "p90": q(.9), "p99": q(.99),
                       "zero_share": round(sum(1 for x in residuals if x == 0) / max(1, len(residuals)), 3)},
        "masters_delta": len(per_master),
        "masters_max_residual_over_0.5u": sum(1 for m in per_master if m[0] > 0.5),
        "outliers": [{"master": n, "max_residual_u": v} for v, n in per_master[:10]],
        "exact_paths": exact_ok, "exact_mismatches": exact_bad,
    }
    text = json.dumps(report, indent=1)
    if a.out:
        open(a.out, "w").write(text + "\n")
    print(text)
    sys.exit(1 if exact_bad else 0)


if __name__ == "__main__":
    main()
