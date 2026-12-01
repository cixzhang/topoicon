#!/usr/bin/env python3
"""Per-glyph shipped bytes: every variant of a glyph vs its one default SVG.

  python3 scripts/glyph-bytes.py --masters manifest.json --package DIR [--out dist/glyph-bytes.json]

Cindy's target: shipping every variant of an icon should cost about what
shipping its one default SVG costs today. For each glyph this reports
gzip -9 bytes of:

  svg_default    the default SVG file (outline, anchor weight, 24 px)
  svg_all        every drawn SVG of the glyph in one chunk (today's set)
  package        the glyph's slice of the package (scripts/package-glyphs.py):
                 anchors (topology + exact path) + every variant that ships
                 drawn or as a delta; generated variants ship nothing
  anchors        the anchors alone, topology + exact (every variant generated)
  anchors_exact  the anchors' exact paths alone, no topology (what a runtime
                 that generates from the exact path needs)
  base           the default anchor's exact path alone (one base per glyph)

and each one divided by svg_default. A slice is the glyph encoded alone
with topology/encode_v3.py, so it carries one model header (a few bytes).
Shared code (renderer, decoder, cache) is reported once, as `code`.
`--masters` is the manifest package-glyphs read; `--package` is its output
directory (manifest.json says which variants are generated).
"""
import argparse, contextlib, gzip, io, json, os, statistics, sys, tempfile
from argparse import Namespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as E3  # noqa: E402

CODE = ["topology/renderer.js", "topology/v3-decoder.js", "topology/icon-cache.js"]


def gz(b):
    return len(gzip.compress(b, 9))


def encode(man, entries_by_icon):
    """gzip bytes of the glyph slice encoded alone, plus the model dict."""
    sub = dict(man, icons=entries_by_icon)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(sub, f)
        path = f.name
    out = path + ".bin"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            model = E3.encode_masters(Namespace(masters=path, quant=10, out=out))
        return gz(open(out, "rb").read()), model
    finally:
        os.unlink(path)
        if os.path.exists(out):
            os.unlink(out)


def without_topology(model, keep=None):
    """Bytes of the model with every variant's topology dropped (and only
    the variants in keep, when given)."""
    icons = {}
    for name, icon in model["icons"].items():
        vs = {}
        for key, v in icon["variants"].items():
            if keep is not None and key not in keep:
                continue
            vs[key] = dict(v, surfaces=[], critical=None)
            vs[key].pop("roles", None)
        icons[name] = {"variants": vs}
    return gz(E3.serialize_model(dict(model, loops=[], icons=icons)))


def ratio(x, d):
    return round(x / d, 3) if d else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masters", required=True)
    ap.add_argument("--package", required=True)
    ap.add_argument("--default-style", default="outline")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "glyph-bytes.json"))
    a = ap.parse_args()
    man = json.load(open(a.masters))
    anchor_w = man.get("anchor_weight", 500)
    records = json.load(open(os.path.join(a.package, "manifest.json")))
    source = {(r["icon"], r["style"], r["weight"], r["size"]): r for r in records}
    is_anchor = lambda m: m["weight"] == anchor_w and m["size"] == 24
    glyphs = []
    for name, entries in sorted(man["icons"].items()):
        default = [m for m in entries if is_anchor(m) and m["style"] == a.default_style]
        if not default:
            continue
        svg_default = gz(open(default[0]["file"], "rb").read())
        svg_all = gz(b"".join(open(m["file"], "rb").read() for m in entries))
        shipped = [m for m in entries if is_anchor(m)
                   or source.get((name, m["style"], m["weight"], m["size"]), {}).get("source") != "generated"]
        package, _ = encode(man, {name: shipped})
        anchors, model = encode(man, {name: [m for m in entries if is_anchor(m)]})
        default_key = E3.master_key(a.default_style, anchor_w, 24, anchor_w)
        row = {"icon": name, "variants": len(entries),
               "shipped_drawn": len(shipped) - sum(1 for m in entries if is_anchor(m)),
               "reasons": sorted({source[(name, m["style"], m["weight"], m["size"])].get("reason", "?")
                                  for m in shipped if not is_anchor(m) and (name, m["style"], m["weight"], m["size"]) in source}),
               "gz": {"svg_default": svg_default, "svg_all": svg_all, "package": package, "anchors": anchors,
                      "anchors_exact": without_topology(model), "base": without_topology(model, {default_key})}}
        row["ratio"] = {k: ratio(v, svg_default) for k, v in row["gz"].items() if k != "svg_default"}
        glyphs.append(row)
    code = {p: gz(open(os.path.join(ROOT, p), "rb").read()) for p in CODE if os.path.exists(os.path.join(ROOT, p))}
    summary = {}
    for k in ("svg_all", "package", "anchors", "anchors_exact", "base"):
        rs = sorted(g["ratio"][k] for g in glyphs)
        summary[k] = {"median": rs[len(rs) // 2], "p90": rs[min(len(rs) - 1, int(len(rs) * 0.9))], "max": rs[-1],
                      "total_gz": sum(g["gz"][k] for g in glyphs)}
    summary["svg_default_total_gz"] = sum(g["gz"]["svg_default"] for g in glyphs)
    worst = sorted(glyphs, key=lambda g: -g["ratio"]["package"])[:10]
    report = {"glyphs": len(glyphs), "summary": summary, "code_gz": code, "code_gz_total": sum(code.values()),
              "worst_package": [{"icon": g["icon"], "ratio": g["ratio"]["package"], "shipped_drawn": g["shipped_drawn"],
                                 "reasons": g["reasons"]} for g in worst],
              "per_glyph": glyphs}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(report, open(a.out, "w"), indent=1)
    print(json.dumps({k: report[k] for k in ("glyphs", "summary", "code_gz_total", "worst_package")}, indent=1))


if __name__ == "__main__":
    main()
