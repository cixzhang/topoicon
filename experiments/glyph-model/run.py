"""Run the glyph-model experiment and write a scoreboard (JSON) plus stills (HTML).

  python3 experiments/glyph-model/run.py --assets <dir> --sample sample.json --out dir [--threshold 0.97]

`sample.json`: {"weights": [names], "slash": [base names], "badge": [[base, variant, mark], ...]}.
"""
import argparse, gzip, inspect, json, os, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "topology"))
import model as G  # noqa: E402
import exact_path  # noqa: E402
import encode_v3 as E3  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", required=True)
    ap.add_argument("--sample", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threshold", type=float, default=0.97)
    a = ap.parse_args()
    S = json.load(open(a.sample))
    os.makedirs(a.out, exist_ok=True)
    cache = {}

    def L(n, st, w):
        k = (n, st, w)
        if k not in cache:
            f = os.path.join(a.assets, f"{n}_{st}_24_WGHT{w}_light.svg")
            cache[k] = G.from_svg(f) if os.path.exists(f) else None
        return cache[k]

    def src(n, st, w):
        return os.path.join(a.assets, f"{n}_{st}_24_WGHT{w}_light.svg")

    rows = {}           # metric -> list of (current, model)
    timing = {}
    inv = {}

    def add(metric, cur, mod):
        rows.setdefault(metric, []).append((cur, mod))

    failures = {}

    def timed(name, fn):
        t = time.perf_counter(); out = fn(); timing.setdefault(name, []).append((time.perf_counter() - t) * 1000)
        return out

    def guard(name, fn):
        try:
            return fn()
        except Exception as e:  # a boolean op Skia cannot do: counted, not fatal
            failures[name] = failures.get(name, 0) + 1
            return None

    def check(name, p, ctx):
        r = G.invariants(p, ctx)
        s = inv.setdefault(name, {"n": 0, "frame": 0, "gaps": 0})
        s["n"] += 1; s["frame"] += r.get("frame", False); s["gaps"] += r.get("gaps", False)

    # ---- fidelity: weights and filled (current = nearest master per style + offset; model = one base)
    needs_delta, glyph_masters = {}, {}
    for n in S["weights"]:
      def one_weight(n=n):
        base = L(n, "Outline", 500)
        fbase = L(n, "Filled", 500)
        for st in ("Outline", "Filled"):
            for w in (300, 400, 500, 600, 700):
                ship = L(n, st, w)
                if ship is None:
                    continue
                glyph_masters.setdefault(n, []).append((st, w))
                near = base if st == "Outline" else fbase
                cur = 1.0 if w == 500 else G.iou(G.run(near, [("weight", {"weight": w})])[0], ship)
                chain = [("weight", {"weight": w})] + ([("fill", {})] if st == "Filled" else [])
                p, ctx = timed("weight+fill" if st == "Filled" else "weight", lambda: G.run(base, chain))
                mod = G.iou(p, ship) if not (st == "Outline" and w == 500) else 1.0
                add(f"{st.lower()} weights 300-700 (no deltas)", cur, mod)
                if mod < a.threshold:
                    needs_delta.setdefault(n, []).append((st, w, round(mod, 3)))
        # order: fill after weight vs weight after fill
        p1 = G.run(base, [("weight", {"weight": 700}), ("fill", {})])[0]
        p2 = G.run(base, [("fill", {}), ("weight", {"weight": 700})])[0]
        add("order: fill∘weight vs weight∘fill (IoU between)", None, G.iou(p1, p2))
      guard("weights", one_weight)

    # ---- slash: current = the shipped slash glyph (a drawn master per variant) and GR12 for missing ones
    for n in S["slash"]:
      def one_slash(n=n):
        base = L(n, "Outline", 500)
        for st, w in (("Outline", 500), ("Filled", 500), ("Filled", 700), ("Outline", 700)):
            ship = L(n + "Slash", st, w)
            if ship is None or base is None:
                continue
            chain = ([("weight", {"weight": w})] if w != 500 else []) + ([("fill", {})] if st == "Filled" else []) + [("slash", {})]
            p, ctx = timed("slash chain", lambda: G.run(base, chain))
            pf, ctxf = G.run(base, chain + [("frame", {})])
            check("slash chains + frame", pf, ctxf)
            add(f"slash {st.lower()} {w} (no deltas)", 1.0, G.iou(p, ship))
            check("slash chains", p, ctx)
        p1 = G.run(base, [("fill", {}), ("slash", {})])[0]
        p2 = G.run(base, [("slash", {}), ("fill", {})])[0]
        add("order: slash∘fill vs fill∘slash (IoU between)", None, G.iou(p1, p2))
        p3 = G.run(base, [("weight", {"weight": 700}), ("slash", {})])[0]
        p4 = G.run(base, [("slash", {}), ("weight", {"weight": 700})])[0]
        add("order: slash∘weight vs weight∘slash (IoU between)", None, G.iou(p3, p4))
      guard("slash", one_slash)

    # ---- badges
    for base_name, variant, mark in S["badge"]:
      def one_badge(base_name=base_name, variant=variant, mark=mark):
        base = L(base_name, "Outline", 500)
        for st in ("Outline", "Filled"):
            ship = L(variant, st, 500)
            if ship is None or base is None:
                continue
            chain = ([("fill", {})] if st == "Filled" else []) + [("badge", {"mark": mark})]
            p, ctx = timed("badge chain", lambda: G.run(base, chain))
            add(f"badge {mark} {st.lower()} 500 (no deltas)", 1.0, G.iou(p, ship))
            check("badge chains", p, ctx)
      guard("badge", one_badge)

    # ---- plugins composed with the existing transforms
    plugin_chains = {
        "wobble": [("weight", {"weight": 700}), ("wobble", {"seed": 3})],
        "inline": [("weight", {"weight": 700}), ("inline", {})],
        "pixel": [("pixel", {})],
        "condensed": [("condensed", {"k": 0.8})],
        "wobble+slash+fill": [("fill", {}), ("slash", {}), ("wobble", {"seed": 5})],
        "inline+round+slash": [("weight", {"weight": 700}), ("round", {"r": 0.8}), ("slash", {}), ("inline", {})],
        "condensed+weight+slash": [("condensed", {"k": 0.8}), ("weight", {"weight": 600}), ("slash", {})],
        "pixel+fill": [("fill", {}), ("pixel", {})],
    }
    for n in S["weights"][:16]:
        base = L(n, "Outline", 500)
        for name, chain in plugin_chains.items():
            def one(chain=chain, name=name):
                p, ctx = timed("plugin: " + name, lambda: G.run(base, chain + [("frame", {})]))
                check("plugin: " + name, p, ctx)
            guard("plugin: " + name, one)

    # ---- size: current ships every master exactly; the model ships the base,
    # the chain parameters, and an exact delta only where the chain misses.
    def gz_paths(files):
        w = E3.Writer()
        for f in files:
            for p in E3.source_paths(f):
                exact_path.encode_path(w, p["d"])
        return len(gzip.compress(w.bytes(), 9))

    size = {}
    for label, weights in (("2 weights", (500, 700)), ("5 weights", (300, 400, 500, 600, 700))):
        cur_files = [src(n, st, w) for n in S["weights"] for st in ("Outline", "Filled") for w in weights if os.path.exists(src(n, st, w))]
        mod_files = [src(n, "Outline", 500) for n in S["weights"]]
        mod_files += [src(n, st, w) for n, lst in needs_delta.items() for st, w, _ in lst if w in weights]
        n_deltas = sum(1 for n, lst in needs_delta.items() for st, w, _ in lst if w in weights)
        size[label] = {"current_gz": gz_paths(cur_files), "model_gz": gz_paths(sorted(set(mod_files))),
                       "masters_current": len(cur_files), "masters_model": len(set(mod_files)), "deltas": n_deltas,
                       "chain_params_bytes": 2 * len(S["weights"]) * len(weights) * 2}

    # ---- extensibility: lines of code per plugin (the whole function)
    loc = {name: len(inspect.getsource(fn).strip().splitlines())
           for name, fn in (("wobble", G.p_wobble), ("inline", G.p_inline), ("pixel", G.p_pixel), ("condensed", G.p_condensed))}

    def summ(vals):
        v = [x for x in vals if x is not None]
        if not v:
            return None
        v.sort()
        return {"mean": round(statistics.mean(v), 3), "p10": round(v[int(0.1 * (len(v) - 1))], 3), "min": round(v[0], 3),
                "share_ge_0.9": round(sum(1 for x in v if x >= 0.9) / len(v), 3), "n": len(v)}

    report = {"threshold": a.threshold, "op_failures": failures,
              "fidelity": {m: {"current": summ([c for c, _ in r]), "model": summ([x for _, x in r])} for m, r in rows.items()},
              "size": size, "invariants": inv,
              "build_ms": {k: {"p50": round(statistics.median(v), 2), "p95": round(sorted(v)[int(0.95 * (len(v) - 1))], 2)} for k, v in timing.items()},
              "plugin_loc": loc,
              "authoring": {"glyphs": len(S["weights"]), "masters_per_glyph_current": round(statistics.mean(len(v) for v in glyph_masters.values()), 2),
                            "deltas_per_glyph_model": round(sum(len(v) for v in needs_delta.values()) / len(S["weights"]), 2),
                            "glyphs_with_no_delta": len(S["weights"]) - len(needs_delta)}}
    json.dump(report, open(os.path.join(a.out, "report.json"), "w"), indent=1)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
