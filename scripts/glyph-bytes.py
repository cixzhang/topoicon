#!/usr/bin/env python3
"""Per-glyph shipped bytes: every variant of a glyph vs its one default SVG.

  python3 scripts/glyph-bytes.py --masters manifest.json --package DIR [--out dist/glyph-bytes.json]

Cindy's target: shipping every variant of an icon should cost about what
shipping its one default SVG costs today. For each glyph this reports
gzip -9 bytes of:

  svg_default    the default SVG file (outline, anchor weight, 24 px)
  svg_all        every drawn SVG of the glyph in one chunk (today's set)
  package        the glyph's slice of the package (scripts/package-glyphs.py):
                 the entries in its package-manifest.json when present (GR17:
                 anchors without topology, morph records, deltas, drawn
                 masters); else anchors (topology + exact path) + every
                 variant that ships drawn; generated variants ship nothing
  anchors        the anchors alone, topology + exact (every variant generated)
  anchors_exact  the anchors' exact paths alone, no topology (what a runtime
                 that generates from the exact path needs)
  base           the default anchor's exact path alone (one base per glyph)

and each one divided by svg_default. A slice is the glyph encoded alone
with topology/encode_v3.py, so it carries one model header (a few bytes).
Shared code (renderer, decoder, cache) is reported once, as `code`.

`set` gives full-gamut bytes for the whole set (every variant): SVG files
(sum of per-file gzip), one SVG bundle, an SVG sprite, an icon font
(WOFF2, needs fontTools), the topoicon package (model.bin), and the
anchors with and without topology; `with_code` adds the shared code.
`--masters` is the manifest package-glyphs read; `--package` is its output
directory (manifest.json says which variants are generated).
"""
import argparse, contextlib, gzip, io, json, os, sys, tempfile
from argparse import Namespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as E3  # noqa: E402

# Runtime code, in the chunks a page loads: first load (show stored paths),
# then on demand for a theme switch (weight morphs), then topology transforms.
CODE_CHUNKS = {"first_load": ["topology/core.js", "topology/icon-cache.js"],
               "morphs": ["topology/modulate.js", "topology/variant-build.js", "topology/point-delta.js", "topology/fill-morph.js"],
               "topology": ["topology/v3-decoder.js", "topology/renderer.js"]}
CODE = [p for chunk in CODE_CHUNKS.values() for p in chunk]


def minified(path):
    """Bytes of the file minified by esbuild, or None when esbuild is not installed."""
    import shutil, subprocess
    exe = shutil.which("esbuild") or (os.path.join(ROOT, "node_modules", ".bin", "esbuild")
                                      if os.path.exists(os.path.join(ROOT, "node_modules", ".bin", "esbuild")) else None)
    if not exe:
        return None
    r = subprocess.run([exe, "--minify", "--log-level=error", path], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def code_chunks():
    """gzip (and brotli, minified when esbuild is available) per runtime chunk."""
    out = {}
    for name, files in CODE_CHUNKS.items():
        paths = [os.path.join(ROOT, p) for p in files if os.path.exists(os.path.join(ROOT, p))]
        src = b"\n".join(open(p, "rb").read() for p in paths)
        mins = [minified(p) for p in paths]
        row = {"files": [os.path.relpath(p, ROOT) for p in paths], "gz": gz(src), "br": br(src)}
        if paths and all(m is not None for m in mins):
            m = b"\n".join(mins)
            row.update(min_gz=gz(m), min_br=br(m))
        out[name] = row
    return out


def gz(b):
    return len(gzip.compress(b, 9))


def br(b):
    """brotli -11 bytes, or None without the brotli module."""
    try:
        import brotli
    except ImportError:
        return None
    return len(brotli.compress(b, quality=11))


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


def without_topology(model, keep=None, raw=False):
    """gzip bytes of the model with every variant's topology dropped (and
    only the variants in keep, when given); the serialized bytes with raw."""
    icons = {}
    for name, icon in model["icons"].items():
        vs = {}
        for key, v in icon["variants"].items():
            if keep is not None and key not in keep:
                continue
            vs[key] = dict(v, surfaces=[], critical=None)
            vs[key].pop("roles", None)
        icons[name] = {"variants": vs}
    data = E3.serialize_model(dict(model, loops=[], icons=icons))
    return data if raw else gz(data)


def svg_inner(text):
    import re
    t = re.sub(r"<defs>.*?</defs>", "", text, flags=re.S)
    m = re.search(r"<svg([^>]*)>(.*)</svg>", t, re.S)
    return m.group(1), m.group(2).strip()


def sprite(files):
    """One SVG sprite: every file as a <symbol> (how a page ships a set in one asset)."""
    out = ['<svg xmlns="http://www.w3.org/2000/svg" style="display:none">']
    for f in files:
        _attrs, inner = svg_inner(open(f).read())
        out.append(f'<symbol id="{os.path.basename(f)[:-4]}" viewBox="0 0 24 24">{inner}</symbol>')
    out.append("</svg>")
    return "".join(out).encode()


def font_woff2(files):
    """WOFF2 bytes of an icon font with one glyph per file (None without fontTools)."""
    try:
        import re
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.pens.cu2quPen import Cu2QuPen
        from fontTools.pens.transformPen import TransformPen
        from fontTools.svgLib.path import parse_path
    except ImportError:
        return None
    names = [".notdef"] + [f"g{i}" for i in range(len(files))]
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    for i, f in enumerate(files):
        pen = TTGlyphPen(None)
        tp = TransformPen(Cu2QuPen(pen, 1.0, reverse_direction=True), (1000 / 24, 0, 0, -1000 / 24, 0, 800))
        for m in re.finditer(r'\sd="([^"]+)"', open(f).read()):
            parse_path(m.group(1), tp)
        glyphs[f"g{i}"] = pen.glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({0xE000 + i: n for i, n in enumerate(names[1:])})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({n: (1000, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "GlyphBytesProbe", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.font.flavor = "woff2"
    b = io.BytesIO()
    fb.font.save(b)
    return len(b.getvalue())


def set_totals(man, files, package_dir, anchors_entries):
    """Full-gamut bytes for the whole set, every variant, each way of
    shipping it: gzip, and brotli (None without the brotli module)."""
    pkg_bin = os.path.join(package_dir, "model.bin")
    anchors, model = encode(man, anchors_entries)
    bundle = b"".join(open(f, "rb").read() for f in files)
    spr = sprite(files)
    pkg = open(pkg_bin, "rb").read() if os.path.exists(pkg_bin) else None
    exact = without_topology(model, raw=True)
    out = {"svg_files": sum(gz(open(f, "rb").read()) for f in files),
           "svg_bundle": gz(bundle),
           "svg_sprite": gz(spr),
           "icon_font_woff2": font_woff2(files),
           "topoicon_package": gz(pkg) if pkg else None,
           "topoicon_anchors": anchors,
           "topoicon_anchors_exact": gz(exact)}
    out_br = {"svg_bundle": br(bundle), "svg_sprite": br(spr),
              "topoicon_package": br(pkg) if pkg else None, "topoicon_anchors_exact": br(exact)}
    return out, out_br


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
    pm = os.path.join(a.package, "package-manifest.json")
    pkg_man = json.load(open(pm)) if os.path.exists(pm) else None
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
        if pkg_man:   # GR17 packages: the entries model.bin holds (no topology, morph records, deltas)
            package, _ = encode(pkg_man, {name: pkg_man["icons"].get(name, [])})
        else:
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
    all_files = [m["file"] for _n, entries in sorted(man["icons"].items()) for m in entries]
    totals, totals_br = set_totals(man, all_files, a.package,
                        {n: [m for m in L if is_anchor(m)] for n, L in man["icons"].items()})
    one_svg = sum(g["gz"]["svg_default"] for g in glyphs)
    summary = {}
    for k in ("svg_all", "package", "anchors", "anchors_exact", "base"):
        rs = sorted(g["ratio"][k] for g in glyphs)
        summary[k] = {"median": rs[len(rs) // 2], "p90": rs[min(len(rs) - 1, int(len(rs) * 0.9))], "max": rs[-1],
                      "total_gz": sum(g["gz"][k] for g in glyphs)}
    summary["svg_default_total_gz"] = sum(g["gz"]["svg_default"] for g in glyphs)
    worst = sorted(glyphs, key=lambda g: -g["ratio"]["package"])[:10]
    code_total = sum(code.values())
    report = {"glyphs": len(glyphs), "summary": summary, "code_gz": code, "code_gz_total": code_total,
              "code_chunks": code_chunks(),
              "set": {"variants": len(all_files), "one_default_svg_per_glyph": one_svg, "bytes": totals,
                      "bytes_br": totals_br,
                      "with_code": {k: v + code_total for k, v in totals.items()
                                    if k.startswith("topoicon") and v is not None}},
              "worst_package": [{"icon": g["icon"], "ratio": g["ratio"]["package"], "shipped_drawn": g["shipped_drawn"],
                                 "reasons": g["reasons"]} for g in worst],
              "per_glyph": glyphs}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(report, open(a.out, "w"), indent=1)
    print(json.dumps({k: report[k] for k in ("glyphs", "summary", "code_gz_total", "code_chunks", "set", "worst_package")}, indent=1))


if __name__ == "__main__":
    main()
