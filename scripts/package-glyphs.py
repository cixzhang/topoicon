#!/usr/bin/env python3
"""Package a glyph set under the generate-or-draw rule (GR1 refined).

  python3 scripts/package-glyphs.py --masters manifest.json --out dist/package
      [--threshold 0.97] [--generator modulate|offset] [--workers N]

For every master that is not an anchor, the runtime's own generator renders
the variant, and topology/glyph_score.iou scores it against the drawn master.
Generators:
  modulate (default, GR17)  the weight modulation on the anchor's exact path
      (below 24px, the GR9 size morph: the 24px anchor scaled, modulated by
      the size boost plus the weight, scored in the master's own grid)
      (topology/modulate.js). The set default (delta from the declared stroke
      rate) is tried first; when it misses the gate, the per-side delta is
      fitted for that variant and stored as the variant's morph parameter
      (a few bytes). Anchors ship without topology.
  offset  the topology offset of the anchor (topology/renderer.js,
      scripts/render-variants.js); anchors ship with topology. A variant that scores >= threshold ships as parameters only
(generated); the rest ship their drawn path exactly. Writes:

  model.bin        anchors (topology + exact) + drawn masters (exact)
  manifest.json    per variant: source (anchor | generated | delta | drawn),
                   overlap score, feature structure differences, reason

A variant ships generated only when the overlap is >= threshold AND its
feature structure matches the drawn master (no missing, extra, merged or
split bodies, holes or dots). Otherwise, in order of preference: a delta on
the generated output (when the structures align and it is < 80% of the full
path's bytes), else the drawn master. Delta variants are stored as drawn
masters in model.bin until the decoder reads deltas.
  summary.json     gzip bytes: every master exact vs the package
  package-manifest.json  the entries model.bin holds (exact files, morph
                   parameters, deltas), in the --masters manifest shape
"""
import argparse, gzip, json, os, subprocess, sys, tempfile
from multiprocessing import Pool
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import glyph_score  # noqa: E402
import delta_path  # noqa: E402
import exact_path  # noqa: E402
import encode_v3 as E3  # noqa: E402


def d_of(svg):
    import re
    return " ".join(re.findall(r'\sd="([^"]+)"', svg))


def delta_bytes(generated_svg, master_file):
    """Bytes of the master as a delta on the generated output (same codec as
    the master-deltas experiment), or None when the structures do not align."""
    try:
        gen = delta_path.normalize(d_of(generated_svg))
        total = full = 0
        for p in E3.source_paths(master_file):
            m = delta_path.normalize(p["d"])
            if not delta_path.alignment(gen[0], m[0]):
                return None, None
            w = E3.Writer(); delta_path.encode(w, gen, gen[1], m); total += len(w.bytes())
            w2 = E3.Writer(); exact_path.encode_path(w2, p["d"]); full += len(w2.bytes())
        return total, full
    except Exception:  # noqa: BLE001  (unsupported commands: no delta)
        return None, None


def encode(manifest, out_path):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(manifest, f)
        mp = f.name
    r = subprocess.run([sys.executable, os.path.join(ROOT, "topology", "encode_v3.py"), "--masters", mp, "--out", out_path],
                       capture_output=True, text=True, cwd=ROOT)
    os.unlink(mp)
    if r.returncode:
        raise SystemExit(r.stderr[-2000:])
    return os.path.getsize(out_path)


def gz(path):
    return len(gzip.compress(open(path, "rb").read(), 9))


COARSE = [round(-1 + 0.05 * i, 3) for i in range(41)]


_SIZE = {}   # variant key -> target px for GR9 size cells


def _render_modulated(jobs, params=None):
    for j in jobs:
        if _SIZE.get(j["key"], 24) != 24:
            j["size"] = _SIZE[j["key"]]
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "render-modulated.js")],
                       input=json.dumps({"params": params or {}, "jobs": jobs}),
                       capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(r.stdout)


def _score(args):
    svg, master_svg = args
    try:
        return glyph_score.iou(svg, master_svg)
    except Exception:  # noqa: BLE001  (an unreadable render scores 0)
        return 0.0


def _bounds(svg):
    try:
        return glyph_score.path_of(svg).bounds
    except Exception:  # noqa: BLE001
        return None


def _grid(svg):
    """The variant's grid size, from its viewBox (24 unless a GR9 size render)."""
    import re
    m = re.search(r'viewBox="0 0 ([\d.]+) ', svg or "")
    return float(m.group(1)) if m else 24.0


def compare(master_svg, svg):
    """Feature structure at the variant's own grid (stroke and minimum area scale with it)."""
    k = _grid(svg) / 24.0
    return glyph_score.compare_features(master_svg, svg, stroke=2.0 * k, min_area=0.3 * k * k)


def contained(svg, master_svg, grid=None, tol=0.05):
    """GR6: the generated variant stays inside the grid, or inside the drawn
    master's own bounds when the master itself leaves the grid."""
    grid = grid or _grid(svg)
    b, mb = _bounds(svg), _bounds(master_svg)
    if not b:
        return False
    lo = min(0.0, mb[0] if mb else 0.0, mb[1] if mb else 0.0) - tol
    hi = max(grid, mb[2] if mb else grid, mb[3] if mb else grid) + tol
    return b[0] >= lo and b[1] >= lo and b[2] <= hi and b[3] <= hi


# Where a closed stroke grows, tried when the centred modulation misses:
# inward only (the silhouette stays) and outward only (GR17 outerFactor/holeFactor).
PLACEMENTS = [{}, {"outerFactor": 0, "holeFactor": 2}, {"outerFactor": 2, "holeFactor": 0}]


def _fit_one_placement(cells, pool, params, extra):
    out = {}
    jobs = [{"key": k, "paths": p, "deltas": COARSE + [nom]} for k, p, m, nom in cells]
    R = _render_modulated(jobs, dict(params or {}, **extra))
    fine_jobs = {}
    for k, p, m, nom in cells:
        svgs = R[k]
        if isinstance(svgs, dict):
            out[k] = {"nominal": (0.0, None), "best": (nom, 0.0, None), "error": svgs["error"]}
            continue
        sc = pool.map(_score, [(svg, m) for svg in svgs])
        i = max(range(len(COARSE)), key=lambda j: sc[j])
        out[k] = {"nominal": (sc[-1], svgs[-1])}
        fine_jobs[k] = [round(COARSE[i] + 0.005 * j, 3) for j in range(-10, 11)]
    R = _render_modulated([{"key": k, "paths": p, "deltas": fine_jobs[k]} for k, p, m, nom in cells if k in fine_jobs],
                          dict(params or {}, **extra))
    for k, p, m, nom in cells:
        if k not in fine_jobs:
            continue
        sc = pool.map(_score, [(svg, m) for svg in R[k]])
        i = max(range(len(sc)), key=lambda j: sc[j])
        out[k]["best"] = (fine_jobs[k][i], sc[i], R[k][i], extra)
    return out


def fit_modulated(cells, pool, threshold, params=None, passes=None):
    """cells: [(key, anchor_paths, master_svg, nominal_delta)].
    Returns {key: {"nominal": (score, svg), "best": (delta, score, svg, placement)}}:
    the set default, and the best per-variant delta (coarse grid, then fine),
    first with the stroke centred, then, for variants that still miss the
    threshold, with the stroke growing inward or outward only. `passes`
    (svg, master_svg) -> bool is the full gate."""
    out = _fit_one_placement(cells, pool, params, PLACEMENTS[0]) if cells else {}
    ok = passes or (lambda svg, master: True)
    for extra in PLACEMENTS[1:]:
        todo = [c for c in cells if c[0] in out and "best" in out[c[0]]
                and not (out[c[0]]["best"][1] >= threshold and ok(out[c[0]]["best"][2], c[2]))]
        if not todo:
            break
        alt = _fit_one_placement(todo, pool, params, extra)
        for c in todo:
            a, b = alt.get(c[0]), out[c[0]]
            if a and "best" in a and a["best"][1] >= threshold and ok(a["best"][2], c[2]) and \
                    not (b["best"][1] >= threshold and ok(b["best"][2], c[2])):
                b["best"] = a["best"]
    return out


def _scale_svg(svg, k):
    """SVG text with every path scaled by k (viewBox k x 24)."""
    import re
    from fontTools.svgLib.path import parse_path
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    out = []
    for m in re.finditer(r'<path\b[^>]*\sd="([^"]+)"[^>]*>', svg):
        pen = SVGPathPen(None, ntos=lambda v: ("%.3f" % v).rstrip("0").rstrip("."))
        parse_path(m.group(1), TransformPen(pen, (k, 0, 0, k, 0, 0)))
        out.append(f'<path d="{pen.getCommands()}"' + (' fill-rule="evenodd"' if "evenodd" in m.group(0) else "") + "/>")
    size = 24 * k
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size:g} {size:g}">' + "".join(out) + "</svg>"


def paths_of(svg):
    """SVG text -> [{rule, d}] (what the runtime would build, as path data)."""
    import re
    return [{"rule": "evenodd" if "evenodd" in m.group(0) else "nonzero", "d": m.group(1)}
            for m in re.finditer(r'<path\b[^>]*\sd="([^"]+)"[^>]*>', svg)]


def morph_of(m, params):
    """The variant's morph: weight at 24px, GR9 size below it."""
    return ["size", dict(params, px=m["size"])] if m["size"] != 24 else ["weight", params]


def _glyph_gz(man, entries, name):
    """gzip bytes of one glyph's entries encoded alone (no topology)."""
    import contextlib, io
    from argparse import Namespace
    with tempfile.TemporaryDirectory() as d:
        json.dump(dict(man, topology="none", icons={name: entries}), open(d + "/m.json", "w"))
        with contextlib.redirect_stdout(io.StringIO()):
            E3.encode_masters(Namespace(masters=d + "/m.json", quant=10, out=d + "/o.bin"))
        return gz(d + "/o.bin")


def fill_anchors(man, keep, records, is_anchor, a, params, pool, base_style="outline"):
    """GR8 fill morph with a per-glyph strategy: a style anchor (filled) is
    built from the base anchor by filling holes. The set's default rule is
    tried first (ships no strategy); else every subset of the holes (ships
    its mask); a strategy that passes the gate replaces the drawn anchor.
    Returns ({anchor key: [fill morph]} for the anchors that still ship a
    path (the best strategy, which the delta tier then predicts from),
    {(icon, style): paths the runtime builds} for the anchors the morph builds)."""
    jobs, meta = [], {}
    for n, L in man["icons"].items():
        by = {m["style"]: m for m in L if is_anchor(m)}
        if base_style not in by:
            continue
        for style, m in by.items():
            if style == base_style:
                continue
            k = "|".join(str(x) for x in (n, style, m["weight"], m["size"]))
            jobs.append({"key": k, "paths": E3.source_paths(by[base_style]["file"])})
            meta[k] = (n, m)
    if not jobs:
        return {}, {}
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "fill-candidates.js")],
                       input=json.dumps({"params": params, "jobs": jobs}), capture_output=True, text=True, check=True, cwd=ROOT)
    res = json.loads(r.stdout)
    out, runtime = {}, {}
    for k, (n, m) in meta.items():
        c = res.get(k) or {}
        if "cands" not in c:
            continue
        master_svg = open(m["file"]).read()
        scores = pool.map(_score, [(x["svg"], master_svg) for x in c["cands"]])
        rec = next(x for x in records if x["icon"] == n and x["style"] == m["style"] and x["source"] == "anchor" and x["size"] == m["size"])
        passing = [(s, x) for s, x in zip(scores, c["cands"]) if s >= a.threshold
                   and glyph_score.structure_matches(compare(master_svg, x["svg"])) and contained(x["svg"], master_svg)]
        best = max(zip(scores, c["cands"]), key=lambda t: t[0])
        if passing:
            s, x = next(((s, x) for s, x in passing if x["mask"] == c["defaultMask"]), passing[0])
            morph = ["fill", {}] if x["mask"] == c["defaultMask"] else ["fill", {"mask": x["mask"]}]
            rec.update(stored="fill", score=round(s, 4), fill="set default" if not morph[1] else {"mask": x["mask"]})
            keep[n] = [{"style": m["style"], "weight": m["weight"], "size": m["size"], "morphs": [morph]} if e is m else e for e in keep[n]]
            runtime[(n, m["style"])] = paths_of(x["svg"])
        else:
            rec.update(fill_best=round(best[0], 4))
            out[k] = [["fill", {"mask": best[1]["mask"]}]]
    return out, runtime


def add_deltas(man, keep, records, pending, is_anchor, a, params, base_style="outline", anchor_morphs=None,
               phase="cells", sources=None):
    """GR1 tier 2 (GR17): a variant that misses the gate ships as a point
    delta on its morph output when that is < 80% of the drawn path's bytes;
    a style anchor other than the base style (filled) ships as a delta on
    the base anchor under the same rule. A glyph keeps its deltas only when
    together they shrink its gzip slice. The runtime decodes it near-exactly:
    every number within the tolerance (0.02u by default; 0 = exact); a delta
    that leaves any error must pass the gate like a generated variant.
    phase "anchors" decides the style anchors first and returns the paths the
    runtime builds for them; phase "cells" codes each cell against its
    style's runtime anchor (sources), so the decoder predicts from exactly
    what it has."""
    jobs, where = [], {}
    tol = a.delta_tolerance if a.delta_tolerance is not None else params.get("deltaTolerance")
    anchors = {n: {m["style"]: m for m in L if is_anchor(m)} for n, L in man["icons"].items()}
    src_of = lambda n, style: (sources or {}).get((n, style)) or E3.source_paths(anchors[n][style]["file"])
    if phase == "cells":
        for n, m, rec, morphs in pending:
            if m["style"] not in anchors[n]:
                continue
            k = "|".join(str(x) for x in (n, m["style"], m["weight"], m["size"]))
            jobs.append({"key": k, "master": E3.source_paths(m["file"]), "source": src_of(n, m["style"]),
                         "morphs": morphs, "tolerance": tol})
            where[k] = (n, m, rec, morphs)
    else:
        for n, by in anchors.items():
            if base_style in by:
                for style, m in by.items():
                    if style == base_style or not any(e is m for e in keep[n]):
                        continue   # the base anchor, or an anchor the fill morph already generates
                    k = "|".join(str(x) for x in (n, style, m["weight"], m["size"]))
                    am = (anchor_morphs or {}).get(k, [])
                    jobs.append({"key": k, "master": E3.source_paths(m["file"]), "source": E3.source_paths(by[base_style]["file"]),
                                 "morphs": am, "tolerance": tol})
                    where[k] = (n, m, next(r for r in records if r["icon"] == n and r["style"] == style and r["source"] == "anchor"), am)
    runtime = {}
    if not jobs:
        return runtime
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "encode-deltas.js")],
                       input=json.dumps({"params": params, "jobs": jobs}), capture_output=True, text=True, check=True, cwd=ROOT)
    res = json.loads(r.stdout)
    a.effective_tolerance = next((v["toleranceU"] for v in res.values() if "toleranceU" in v), a.effective_tolerance)
    accepted = {}
    for k, (n, m, rec, morphs) in where.items():
        d = res.get(k) or {}
        if "hex" not in d or d["bytes"] >= 0.8 * d["fullBytes"]:
            continue
        if d.get("maxErrorU"):   # near-exact: the decoded variant must pass the gate like a generated one
            master_svg = open(m["file"]).read()
            if glyph_score.iou(d["svg"], master_svg) < a.threshold or \
                    not glyph_score.structure_matches(compare(master_svg, d["svg"])) or not contained(d["svg"], master_svg):
                continue
        entry = {"style": m["style"], "weight": m["weight"], "size": m["size"], "delta": d["hex"]}
        if morphs:
            entry["morphs"] = morphs
        accepted.setdefault(n, []).append((m, entry, rec, morphs, d))
    # Keep a glyph's deltas only when together they shrink its gzip slice:
    # gzip already shares repeated numbers between a glyph's drawings, so
    # deltas under 80% of the raw bytes can still cost more after compression.
    for n, items in accepted.items():
        trial = list(keep[n])
        for m, entry, rec, morphs, d in items:
            trial = [entry if e is m else e for e in trial]
        if _glyph_gz(man, trial, n) >= _glyph_gz(man, keep[n], n):
            continue
        keep[n] = trial
        for m, entry, rec, morphs, d in items:
            info = dict(delta_bytes=d["bytes"], full_bytes=d["fullBytes"], delta_max_error_u=round(d.get("maxErrorU", 0), 4))
            if rec["source"] == "anchor":
                rec.update(stored="delta", **info)
                runtime[(n, m["style"])] = paths_of(d["svg"])
            else:
                rec.update(source="delta", **info)
    return runtime


def verify(pkg_bin, man, keep, records, is_anchor, a, tol_u):
    """Build every stored variant from model.bin the way the runtime does
    (scripts/materialize.js) and check it against its drawing: a morph or a
    near-exact delta must pass the gate; a delta must also keep every number
    within the tolerance. A cell that fails ships its drawing (reason
    "verify"); an anchor that fails is a packager bug. Returns the failures."""
    import delta_path
    files = {(n, m["style"], m["weight"], m["size"]): m for n, L in man["icons"].items() for m in L}
    todo = [r for r in records if r["source"] in ("generated", "delta") or r.get("stored") in ("fill", "delta")]
    if not todo:
        return []
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump([{k: r[k] for k in ("icon", "style", "weight", "size")} for r in todo], f)
        rp = f.name
    built = json.loads(subprocess.run(["node", os.path.join(ROOT, "scripts", "materialize.js"), pkg_bin, rp],
                                      capture_output=True, text=True, check=True, cwd=ROOT).stdout)
    os.unlink(rp)
    bad = []
    for r in todo:
        m = files[(r["icon"], r["style"], r["weight"], r["size"])]
        b = built.get("|".join(str(r[k]) for k in ("icon", "style", "weight", "size"))) or {}
        master_svg = open(m["file"]).read()
        ok = "svg" in b
        if ok and (r["source"] == "delta" or r.get("stored") == "delta"):
            got, src = paths_of(b["svg"]), E3.source_paths(m["file"])
            ok = len(got) == len(src)
            for g, p in zip(got, src):
                if not ok:
                    break
                kg, sg, lg = delta_path.normalize(g["d"])
                kp, sp, lp = delta_path.normalize(p["d"])
                ok = lg == lp and all(abs(x - y) <= tol_u * 1000 + 1e-6 for sa, sb in zip(sg, sp) for x, y in zip(sa, sb))
            ok = ok and (r.get("delta_max_error_u", 0) == 0 or glyph_score.iou(b["svg"], master_svg) >= a.threshold)
        elif ok:
            ok = (glyph_score.iou(b["svg"], master_svg) >= a.threshold and glyph_score.structure_matches(compare(master_svg, b["svg"]))
                  and contained(b["svg"], master_svg))
        if ok:
            continue
        bad.append(r)
        if r["source"] == "anchor":
            raise SystemExit(f"packager bug: anchor {r['icon']} {r['style']} does not rebuild from model.bin")
        n = r["icon"]
        keep[n] = [m if (e.get("style"), e.get("weight"), e.get("size")) == (m["style"], m["weight"], m["size"]) else e for e in keep[n]]
        for k in ("params", "delta_bytes", "full_bytes", "delta_max_error_u"):
            r.pop(k, None)
        r.update(source="drawn", reason="verify")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masters", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threshold", type=float, default=glyph_score.GENERATE_THRESHOLD)
    ap.add_argument("--generator", choices=("modulate", "offset"), default="modulate")
    ap.add_argument("--deltas", choices=("on", "off"), default="on",
                    help="GR1 tier 2: store a variant that misses the gate as a point delta when it is < 80%% of the drawn path's bytes")
    ap.add_argument("--fill", choices=("on", "off"), default="on",
                    help="GR8: build the filled anchor from the outline anchor (fill morph, per-glyph strategy) when it passes the gate")
    ap.add_argument("--delta-tolerance", type=float, default=None,
                    help="largest error a stored point delta may leave, SVG units (default: the manifest's params.deltaTolerance, "
                         "else point-delta-encode.js PARAMS.deltaTolerance, 0.02; 0 = exact)")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("TOPO_WORKERS", min(4, os.cpu_count() or 1))))
    a = ap.parse_args()
    a.effective_tolerance = a.delta_tolerance
    man = json.load(open(a.masters))
    base_dir = os.path.dirname(os.path.abspath(a.masters))
    for entries in man["icons"].values():
        for m in entries:
            for k in ("file", "svg"):
                if m.get(k) and not os.path.isabs(m[k]) and not os.path.exists(m[k]):
                    m[k] = os.path.join(base_dir, m[k]) if os.path.exists(os.path.join(base_dir, m[k])) else m[k]
    anchor_w = man.get("anchor_weight", 500)
    os.makedirs(a.out, exist_ok=True)
    is_anchor = lambda m: m["weight"] == anchor_w and m["size"] == 24
    vkey = lambda n, m: "|".join(str(x) for x in (n, m["style"], m["weight"], m["size"]))
    modulate = a.generator == "modulate"
    params = man.get("params") or {}       # set-level morph parameters (GR17)
    rendered, fitted = {}, {}
    records, keep, pending = [], {}, []
    for n, L in man["icons"].items():
        keep[n] = [m for m in L if is_anchor(m)]
        for m in keep[n]:
            records.append({"icon": n, "style": m["style"], "weight": m["weight"], "size": m["size"], "source": "anchor", "score": 1.0})
    # style anchors first (fill morph, then point deltas): every other cell of a
    # style is fitted and coded against the anchor the runtime builds
    runtime, anchor_morphs = {}, {}
    if modulate and a.fill == "on":
        with Pool(max(1, a.workers)) as pool:
            anchor_morphs, runtime = fill_anchors(man, keep, records, is_anchor, a, params, pool)
    if modulate and a.deltas == "on":
        runtime.update(add_deltas(man, keep, records, [], is_anchor, a, params, anchor_morphs=anchor_morphs, phase="anchors"))
    if modulate:
        stroke = params.get("strokePer100", 0.25) * params.get("weightScale", 1)
        cells = []
        boost8 = params.get("sizeBoostPer8px", 0.25)
        for n, L in man["icons"].items():
            anchors = {m["style"]: m for m in L if is_anchor(m)}
            for m in L:
                if is_anchor(m) or m["style"] not in anchors:
                    continue
                k = m["size"] / 24.0
                nominal = round((m["weight"] - anchor_w) / 100 * stroke / 2 * k + (24 - m["size"]) / 8 * boost8, 3)
                if m["size"] != 24:
                    _SIZE[vkey(n, m)] = m["size"]
                src = runtime.get((n, m["style"])) or E3.source_paths(anchors[m["style"]]["file"])
                cells.append((vkey(n, m), src, open(m["file"]).read(), nominal))
        def passes(svg, master_svg):
            return glyph_score.structure_matches(compare(master_svg, svg)) and contained(svg, master_svg)
        with Pool(max(1, a.workers)) as pool:
            fitted = fit_modulated(cells, pool, a.threshold, params, passes)
    else:
        anchors = {"anchor_weight": anchor_w, "topology": "anchors",
                   "icons": {n: [m for m in L if is_anchor(m)] for n, L in man["icons"].items()}}
        anchors_bin = os.path.join(a.out, "anchors.bin")
        encode(anchors, anchors_bin)
        requests = [{"icon": n, "style": m["style"], "weight": m["weight"], "size": m["size"]}
                    for n, L in man["icons"].items() for m in L if not is_anchor(m)]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(requests, f)
            rp = f.name
        rendered = json.loads(subprocess.run(["node", os.path.join(ROOT, "scripts", "render-variants.js"), anchors_bin, rp],
                                             capture_output=True, text=True, check=True, cwd=ROOT).stdout)
        # the renderer draws every size in the 24u grid; a size master is drawn in its own grid
        for q in requests:
            k = "|".join(str(x) for x in (q["icon"], q["style"], q["weight"], q["size"]))
            if q["size"] != 24 and rendered.get(k):
                rendered[k] = _scale_svg(rendered[k], q["size"] / 24.0)
        os.unlink(rp)
    for n, L in man["icons"].items():
        for m in L:
            rec = {"icon": n, "style": m["style"], "weight": m["weight"], "size": m["size"]}
            if is_anchor(m):
                continue
            master_svg = open(m["file"]).read()
            k = vkey(n, m)
            morphs = None
            if modulate:
                fit = fitted.get(k)
                nom_score, nom_svg = fit["nominal"] if fit else (0.0, None)
                best_d, best_score, best_svg, placement = fit.get("best", (None, 0.0, None, {})) if fit else (None, 0.0, None, {})

                def gate(score, svg):
                    if not svg or score < a.threshold:
                        return False, None
                    cmp = compare(master_svg, svg)
                    return glyph_score.structure_matches(cmp) and contained(svg, master_svg), cmp
                ok, cmp = gate(nom_score, nom_svg)
                if ok:
                    score, svg = nom_score, nom_svg
                    rec["params"] = "set default"
                else:
                    ok, cmp = gate(best_score, best_svg)
                    score, svg = best_score, best_svg
                    if ok:
                        morphs = [morph_of(m, dict(placement, delta=best_d))]
                        rec["params"] = dict(placement, delta=best_d)
                rec["set_default_score"] = round(nom_score, 4)
                if best_d is not None:
                    rec["fit"] = dict(placement, delta=best_d, score=round(best_score, 4))
                cmp = cmp if cmp is not None else (compare(master_svg, svg) if svg else
                                                   {"missing": [("body", [12, 12])], "extra": [], "merged": [], "split": []})
                structure = glyph_score.structure_matches(cmp)
                contain = None if not svg or contained(svg, master_svg) else ["containment: outside the grid"]
            else:
                svg = rendered.get(k)
                score = glyph_score.iou(svg, master_svg) if svg else 0.0
                cmp = compare(master_svg, svg) if svg else {"missing": [("body", [12, 12])], "extra": [], "merged": [], "split": []}
                structure = glyph_score.structure_matches(cmp)
                contain = rendered.get("_flags", {}).get(k)
            rec.update(score=round(score, 4), structure={kk: v for kk, v in cmp.items() if v})
            if contain:
                rec["containment"] = contain
            if score >= a.threshold and structure and not contain:
                rec["source"] = "generated"
                if morphs:   # a per-variant parameter override ships; the set default ships nothing
                    keep[n].append({"style": m["style"], "weight": m["weight"], "size": m["size"], "morphs": morphs})
            else:
                # refine the transform first; else a small delta on the generated output; else the drawn master
                db, full = (delta_bytes(svg, m["file"]) if svg and not modulate else (None, None))
                if db is not None and db < 0.8 * full:
                    rec.update(source="delta", delta_bytes=db, full_bytes=full)
                else:
                    rec["source"] = "drawn"
                rec["reason"] = "overlap" if score < a.threshold else ("structure" if not structure else "containment")
                keep[n].append(m)
                if modulate and best_d is not None:
                    pending.append((n, m, rec, [morph_of(m, dict(placement, delta=best_d))]))
            records.append(rec)
    if modulate and a.deltas == "on":
        add_deltas(man, keep, records, pending, is_anchor, a, params, phase="cells", sources=runtime)
    package = dict(man, icons=keep)
    if modulate:
        package["topology"] = "none"
    pkg_bin = os.path.join(a.out, "model.bin")
    encode(package, pkg_bin)
    if modulate:
        tol_u = a.effective_tolerance if a.effective_tolerance is not None else 0.0
        if verify(pkg_bin, man, keep, records, is_anchor, a, tol_u):
            package = dict(package, icons=keep)
            encode(package, pkg_bin)
    # what model.bin holds, per glyph (for per-glyph bytes: encode one glyph's entries alone)
    json.dump(package, open(os.path.join(a.out, "package-manifest.json"), "w"), indent=1)
    full_bin = os.path.join(a.out, "all-masters.bin")
    encode(man, full_bin)
    bare_bin = os.path.join(a.out, "all-masters-no-topology.bin")
    encode(dict(man, topology="none"), bare_bin)
    summary = {"threshold": a.threshold, "generator": a.generator, "variants": len(records),
               "generated": sum(1 for r in records if r["source"] == "generated"),
               "generated_set_default": sum(1 for r in records if r.get("params") == "set default"),
               "drawn": sum(1 for r in records if r["source"] == "drawn"),
               "delta": sum(1 for r in records if r["source"] == "delta"),
               "anchors_as_delta": sum(1 for r in records if r.get("stored") == "delta"),
               "anchors_as_fill": sum(1 for r in records if r.get("stored") == "fill"),
               "anchors_as_fill_set_default": sum(1 for r in records if r.get("fill") == "set default"),
               "delta_tolerance_u": a.effective_tolerance,
               "deltas_near_exact": sum(1 for r in records if r.get("delta_max_error_u")),
               "dropped_by_structure_only": sum(1 for r in records if r.get("reason") == "structure"),
               "dropped_by_verify": sum(1 for r in records if r.get("reason") == "verify"),
               "anchors": sum(1 for r in records if r["source"] == "anchor"),
               "gz_all_masters_exact": gz(full_bin), "gz_all_masters_exact_no_topology": gz(bare_bin),
               "gz_package": gz(pkg_bin)}
    json.dump(records, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    os.unlink(full_bin)
    os.unlink(bare_bin)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
