#!/usr/bin/env python3
"""Optimize a shipped v1 topological model into the v2 compact format.

Reads ONLY the existing model JSONs (topology/model/*-model.json) —
never re-runs the encoder. Writes NEW files (*-model-opt.json/.js);
the shipped models are never overwritten.

v2 format (version: 2) — the same icons, stored compactly:
  * Loops are Douglas-Peucker simplified at 0.05u (the same error
    bound as the original resample), quantized to the `quant` grid
    (default 10 = 0.1u), delta-encoded as integer sequences, and
    deduplicated into one global `loops` table; surfaces reference
    loop indices. The start point (top-center rule) is preserved.
  * Critical blocks keep their scalars; `deaths` become compact
    arrays [kind, surface, hole, size_px]. `width_u` and the
    merge-death `surfaces` list are dropped — the renderer never
    reads them (renderer.js applyOpsz uses kind/surface/hole/size_px
    only; author.html reads deaths.length only).
  * `depth` is omitted when 0 (the decoder defaults it to 0).
  * Duotone colorings are unchanged except `wash_geometry` loops,
    which become table references like any other loop.

The renderer (topology/renderer.js) decodes v2 back to the v1 shape
(`TopoRenderer.decodeModel` / `decodeIcon`, or SVGIcon with
`opts.loops`), so all render behavior is unchanged apart from the
<=0.05u simplification + <=0.071u quantization geometry shift (see
topology/validate_opt.py for the XOR re-validation vs the originals).

Usage:
  .venv/bin/python topology/optimize_model.py [--sets lucide,phosphor]
      [--quant 10|100] [--tol 0.05] [--limit N]
Output: topology/model/<set>-model-opt.json (+ .js wrapper),
        topology/size-opt.json (stats + per-icon standalone sizes)
"""
import argparse
import copy
import gzip
import json
import math
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")

GLOBAL_NAME = {"lucide": "LUCIDE_MODEL_OPT",
               "phosphor": "PHOSPHOR_MODEL_OPT",
               "heroicons": "HEROICONS_MODEL_OPT",
               "sample": "SAMPLE_MODEL_OPT"}


def gz(data):
    return len(gzip.compress(data, compresslevel=9))


def compact(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


# ------------------------------------------------------------------
# Loop cleaning + Douglas-Peucker (closed loop, tolerance in grid units)
# ------------------------------------------------------------------

def clean_loop_int(pts):
    """Drop consecutive duplicates and a duplicated closing point."""
    out = []
    for p in pts:
        if not out or p != out[-1]:
            out.append(p)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _perp_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / seg_len_sq
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dp_chain(pts, tol):
    """Open chain -> kept indices. Every dropped vertex lies within tol
    of a kept segment (the DP guarantee), so the Hausdorff distance
    between the original and simplified chains is <= tol."""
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


def simplify_loop_int(loop, tol_units):
    """Simplify a closed loop of integer grid points. Split at the
    start point (index 0, the top-center rule) and its farthest point,
    so the start point survives."""
    n = len(loop)
    if n <= 4:
        return loop
    x0, y0 = loop[0]
    far = max(range(1, n),
              key=lambda i: (loop[i][0] - x0) ** 2 + (loop[i][1] - y0) ** 2)
    chain_a = loop[0:far + 1]
    chain_b = loop[far:] + [loop[0]]
    kept_a = _dp_chain(chain_a, tol_units)
    kept_b = _dp_chain(chain_b, tol_units)
    out = [chain_a[i] for i in kept_a]
    out.extend(chain_b[i] for i in kept_b[1:-1])
    return out if len(out) >= 3 else loop


def delta_encode(pts):
    """Flat delta encoding: [x0, y0, dx1, dy1, ...] (integers)."""
    out = [pts[0][0], pts[0][1]]
    for i in range(1, len(pts)):
        out.append(pts[i][0] - pts[i - 1][0])
        out.append(pts[i][1] - pts[i - 1][1])
    return out


def delta_decode(arr):
    """Inverse of delta_encode -> list of [x, y] integer points."""
    pts = [[arr[0], arr[1]]]
    x, y = arr[0], arr[1]
    for i in range(2, len(arr), 2):
        x += arr[i]
        y += arr[i + 1]
        pts.append([x, y])
    return pts


# ------------------------------------------------------------------
# Critical-block compaction
# ------------------------------------------------------------------

def compact_critical(c):
    if c is None:
        return None
    out = {k: v for k, v in c.items() if k != "deaths"}
    out["deaths"] = [[d.get("kind"), d.get("surface"), d.get("hole"),
                      d.get("size_px")]
                     for d in c.get("deaths", [])]
    return out


# ------------------------------------------------------------------
# Optimizer
# ------------------------------------------------------------------

class Optimizer:
    def __init__(self, quant, tol, no_dp=False, no_delta=False,
                 no_dedup=False, no_critical=False):
        self.quant = quant            # grid scale: 10 = 0.1u, 100 = 0.01u
        self.tol_units = tol * quant  # DP tolerance in grid units
        self.no_dp = no_dp
        self.no_delta = no_delta
        self.no_dedup = no_dedup
        self.no_critical = no_critical
        self.table = []               # delta-encoded unique loops
        self.index = {}               # key (tuple of int points) -> table idx
        self.stats = {"loops_total": 0, "loops_unique": 0,
                      "nodes_before": 0, "nodes_after": 0,
                      "nodes_after_clean": 0,
                      "dev_sample_max": 0.0, "dev_sample_n": 0}

    def quantize(self, loop):
        q = self.quant
        pts = [(int(round(p[0] * q)), int(round(p[1] * q))) for p in loop]
        return clean_loop_int(pts)

    def intern(self, loop):
        """Simplify + quantize + dedup one stored loop. Returns the
        table index. `loop` is a v1 loop ([[x, y], ...] floats)."""
        st = self.stats
        st["loops_total"] += 1
        st["nodes_before"] += len(loop)
        qpts = self.quantize(loop)
        st["nodes_after_clean"] += len(qpts)
        simp = qpts if self.no_dp else simplify_loop_int(qpts,
                                                         self.tol_units)
        st["nodes_after"] += len(simp)
        # Sampled deviation check: max distance from original vertices
        # to the simplified polygon (every 50th loop — the full check
        # is the XOR validation in validate_opt.py).
        if st["loops_total"] % 50 == 1:
            dev = self._deviation(loop, simp)
            st["dev_sample_max"] = max(st["dev_sample_max"], dev)
            st["dev_sample_n"] += 1
        key = tuple(simp)
        idx = None if self.no_dedup else self.index.get(key)
        if idx is None:
            idx = len(self.table)
            if not self.no_dedup:
                self.index[key] = idx
            if self.no_delta:
                flat = [c for p in simp for c in p]
                self.table.append(flat)
            else:
                self.table.append(delta_encode(simp))
        return idx

    def _deviation(self, orig, simp):
        """Max distance from each original vertex to the simplified
        polygon (in SVG units)."""
        q = self.quant
        sp = [(p[0] / q, p[1] / q) for p in simp]
        m = len(sp)
        worst = 0.0
        for (px, py) in orig:
            best = None
            for i in range(m):
                ax, ay = sp[i]
                bx, by = sp[(i + 1) % m]
                d = _perp_dist(px, py, ax, ay, bx, by)
                if best is None or d < best:
                    best = d
            worst = max(worst, best)
        return worst

    def decode_loop(self, idx):
        q = self.quant
        return [[x / q, y / q] for x, y in delta_decode(self.table[idx])]


def optimize_master(master, opt):
    crit = master.get("critical")
    if crit and not opt.no_critical:
        crit = compact_critical(crit)
    elif crit:
        crit = copy.deepcopy(crit)
    out = {"surfaces": [], "critical": crit}
    for s in master["surfaces"]:
        ns = {"outer": opt.intern(s["outer"]),
              "holes": [opt.intern(h) for h in s["holes"]]}
        if s.get("depth"):
            ns["depth"] = s["depth"]
        out["surfaces"].append(ns)
    # Pass through any other master fields unchanged (defensive).
    for k, v in master.items():
        if k not in ("surfaces", "critical"):
            out[k] = copy.deepcopy(v)
    return out


def optimize_coloring(coloring, opt):
    out = copy.deepcopy(coloring)
    wg = coloring.get("wash_geometry")
    if wg:
        loops = wg.get("loops") if isinstance(wg, dict) else wg
        if loops and isinstance(loops[0][0], list):
            # List of loops -> list of table refs.
            out["wash_geometry"] = {
                "loops": [opt.intern(loop) for loop in loops]}
        elif loops and isinstance(loops[0][0], (int, float)):
            # A single loop.
            out["wash_geometry"] = {"loops": [opt.intern(loops)]}
    return out


def optimize_model(model, quant, tol, limit=None, **opt_kwargs):
    opt = Optimizer(quant, tol, **opt_kwargs)
    icons = model["icons"]
    names = sorted(icons)
    if limit:
        names = names[:limit]
    out_icons = {}
    crit_before = crit_after = 0
    for name in names:
        icon = icons[name]
        variants = {}
        for variant, v in icon["variants"].items():
            if "surfaces" in v:
                if v.get("critical"):
                    crit_before += len(compact(v["critical"]))
                variants[variant] = optimize_master(v, opt)
                if variants[variant].get("critical"):
                    crit_after += len(compact(variants[variant]["critical"]))
            else:
                variants[variant] = optimize_coloring(v, opt)
        out_icons[name] = {"variants": variants}
    opt.stats["loops_unique"] = len(opt.table)
    opt.stats["critical_raw_before"] = crit_before
    opt.stats["critical_raw_after"] = crit_after
    model2 = {"format": model.get("format", "topo-icon-model"),
              "version": 2,
              "grid": model.get("grid", 24),
              "sources": model.get("sources"),
              "quant": quant,
              "loops": opt.table,
              "icons": out_icons}
    return model2, opt


def write_model_opt(set_name, model2, suffix="opt"):
    """Write the .json and the .js wrapper (generated FROM the .json,
    so the two cannot drift). Registers window.TOPO_MODELS.<set>_<suffix>
    and the bare window.<SET>_MODEL_<SUFFIX> alias."""
    global_name = GLOBAL_NAME[set_name]
    if suffix != "opt":
        global_name = global_name + "_" + suffix.upper()
    json_path = os.path.join(MODEL_DIR, f"{set_name}-model-{suffix}.json")
    js_path = os.path.join(MODEL_DIR, f"{set_name}-model-{suffix}.js")
    with open(json_path, "w") as f:
        json.dump(model2, f, separators=(",", ":"))
    with open(json_path) as f:
        json_text = f.read()
    header = (
        f"// Topological icon model (optimized v2): {set_name} — generated "
        f"wrapper\n"
        f"// around topology/model/{set_name}-model-{suffix}.json for "
        f"file:// demos.\n"
        "// Generated by topology/optimize_model.py from "
        f"{set_name}-model.json; do not hand-edit.\n"
        "// Decode with TopoRenderer.decodeModel / decodeIcon "
        "(topology/renderer.js).\n"
    )
    with open(js_path, "w") as f:
        f.write(header)
        f.write("window.TOPO_MODELS = window.TOPO_MODELS || {};\n")
        f.write(f"window.TOPO_MODELS.{set_name}_{suffix} = {json_text};\n")
        f.write(f"window.{global_name} = "
                f"window.TOPO_MODELS.{set_name}_{suffix};\n")
    return json_path, js_path


def referenced_loops(icon):
    """Set of loop-table indices an optimized icon references."""
    refs = set()

    def walk(v):
        if isinstance(v, dict):
            for key, val in v.items():
                if key in ("outer",) and isinstance(val, int):
                    refs.add(val)
                elif key in ("holes", "loops") and isinstance(val, list):
                    for item in val:
                        if isinstance(item, int):
                            refs.add(item)
                else:
                    walk(val)
        elif isinstance(v, list):
            for item in v:
                walk(item)

    walk(icon)
    return refs


def standalone_sizes(model2):
    """Per-icon standalone delivery cost: the icon's v2 JSON plus the
    loop-table entries it references (what a single-icon file would
    ship). Returns {name: (raw, gzip)}."""
    table = model2["loops"]
    out = {}
    for name, icon in model2["icons"].items():
        refs = sorted(referenced_loops(icon))
        doc = {"loops": {str(i): table[i] for i in refs}, "icon": icon}
        raw = compact(doc)
        out[name] = (len(raw), gz(raw))
    return out


def standalone_master_sizes(model2, variant):
    """Per-icon standalone cost of ONE variant's master (+ its loops)."""
    table = model2["loops"]
    out = {}
    for name, icon in model2["icons"].items():
        v = icon["variants"].get(variant)
        if not v or "surfaces" not in v:
            continue
        refs = sorted(referenced_loops(v))
        doc = {"loops": {str(i): table[i] for i in refs}, "master": v}
        raw = compact(doc)
        out[name] = (len(raw), gz(raw))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="lucide,phosphor,heroicons,sample")
    ap.add_argument("--quant", type=int, default=10,
                    choices=(10, 100),
                    help="coordinate grid: 10 = 0.1u, 100 = 0.01u")
    ap.add_argument("--tol", type=float, default=0.05,
                    help="Douglas-Peucker tolerance in SVG units")
    ap.add_argument("--limit", type=int, default=None,
                    help="only the first N icons (alphabetical) per set")
    ap.add_argument("--suffix", default="opt",
                    help="output filename suffix (default: opt)")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute stats without writing model files")
    ap.add_argument("--no-dp", action="store_true",
                    help="ablation: skip Douglas-Peucker (implies --dry-run)")
    ap.add_argument("--no-delta", action="store_true",
                    help="ablation: store absolute coords, no delta "
                    "encoding (implies --dry-run)")
    ap.add_argument("--no-dedup", action="store_true",
                    help="ablation: no loop-table dedup (implies --dry-run)")
    ap.add_argument("--no-critical", action="store_true",
                    help="ablation: keep critical blocks verbatim "
                    "(implies --dry-run)")
    args = ap.parse_args()
    # Ablations are measurement-only: never write a model file from one
    # (a --no-delta file would not decode correctly).
    if args.no_dp or args.no_delta or args.no_dedup or args.no_critical:
        args.dry_run = True
    opt_kwargs = {"no_dp": args.no_dp, "no_delta": args.no_delta,
                  "no_dedup": args.no_dedup, "no_critical": args.no_critical}

    all_stats = {"quant": args.quant, "tol": args.tol, "sets": {}}
    for set_name in args.sets.split(","):
        set_name = set_name.strip()
        print(f"optimizing {set_name} (quant={args.quant}, tol={args.tol})...",
              flush=True)
        with open(os.path.join(MODEL_DIR, f"{set_name}-model.json")) as f:
            model = json.load(f)
        model2, opt = optimize_model(model, args.quant, args.tol,
                                     args.limit, **opt_kwargs)
        if args.dry_run:
            raw2 = compact(model2)
            js_bytes = None
        else:
            json_path, js_path = write_model_opt(set_name, model2,
                                                 args.suffix)
            raw2 = open(json_path, "rb").read()
            js_bytes = os.path.getsize(js_path)
        raw1 = open(os.path.join(MODEL_DIR, f"{set_name}-model.json"),
                    "rb").read()
        sa = standalone_sizes(model2)
        sm_outline = standalone_master_sizes(model2, "outline")
        st = dict(opt.stats)
        st.update({
            "icons": len(model2["icons"]),
            "v1_raw": len(raw1), "v1_gz": gz(raw1),
            "v2_raw": len(raw2), "v2_gz": gz(raw2),
            "v2_js_bytes": js_bytes,
            "standalone_icon_raw_mean": round(
                statistics.mean(v[0] for v in sa.values()), 1),
            "standalone_icon_raw_median": statistics.median(
                v[0] for v in sa.values()),
            "standalone_icon_gz_mean": round(
                statistics.mean(v[1] for v in sa.values()), 1),
            "standalone_icon_gz_median": statistics.median(
                v[1] for v in sa.values()),
            "standalone_icon_gz_total": sum(v[1] for v in sa.values()),
            "standalone_outline_raw_mean": round(
                statistics.mean(v[0] for v in sm_outline.values()), 1)
            if sm_outline else None,
            "standalone_outline_gz_mean": round(
                statistics.mean(v[1] for v in sm_outline.values()), 1)
            if sm_outline else None,
            "standalone_outline_gz_median": statistics.median(
                v[1] for v in sm_outline.values()) if sm_outline else None,
        })
        all_stats["sets"][set_name] = st
        print(f"  {set_name}: raw {len(raw1)} -> {len(raw2)} "
              f"({len(raw2) / len(raw1):.1%}), gz {gz(raw1)} -> {gz(raw2)} "
              f"({gz(raw2) / gz(raw1):.1%}), nodes {st['nodes_before']} -> "
              f"{st['nodes_after']} ({st['nodes_after'] / st['nodes_before']:.1%}), "
              f"loops {st['loops_total']} -> {st['loops_unique']} unique, "
              f"dev-sample max {st['dev_sample_max']:.4f}u", flush=True)

    if args.dry_run:
        print(json.dumps(all_stats, indent=1, sort_keys=True))
        return
    out_path = os.path.join(ROOT, "topology", "size-opt.json")
    with open(out_path, "w") as f:
        json.dump(all_stats, f, indent=1, sort_keys=True)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
