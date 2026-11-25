#!/usr/bin/env python3
"""Package a glyph set under the generate-or-draw rule (GR1 refined).

  python3 scripts/package-glyphs.py --masters manifest.json --out dist/package [--threshold 0.97]

For every master that is not an anchor, the runtime's own generator (the
anchor of its style plus the weight transform, scripts/render-variants.js)
renders the variant, and topology/glyph_score.iou scores it against the
drawn master. A variant that scores >= threshold ships as parameters only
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
"""
import argparse, gzip, json, os, subprocess, sys, tempfile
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masters", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threshold", type=float, default=glyph_score.GENERATE_THRESHOLD)
    a = ap.parse_args()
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
    os.unlink(rp)
    records, keep = [], {}
    for n, L in man["icons"].items():
        keep[n] = []
        for m in L:
            rec = {"icon": n, "style": m["style"], "weight": m["weight"], "size": m["size"]}
            if is_anchor(m):
                rec.update(source="anchor", score=1.0); keep[n].append(m)
            else:
                svg = rendered.get("|".join(str(x) for x in (n, m["style"], m["weight"], m["size"])))
                master_svg = open(m["file"]).read()
                score = glyph_score.iou(svg, master_svg) if svg else 0.0
                cmp = glyph_score.compare_features(master_svg, svg) if svg else {"missing": [("body", [12, 12])], "extra": [], "merged": [], "split": []}
                structure = glyph_score.structure_matches(cmp)
                rec.update(score=round(score, 4), structure={k: v for k, v in cmp.items() if v})
                contain = rendered.get("_flags", {}).get("|".join(str(x) for x in (n, m["style"], m["weight"], m["size"])))
                if contain:
                    rec["containment"] = contain
                if score >= a.threshold and structure and not contain:
                    rec["source"] = "generated"
                else:
                    # refine the transform first; else a small delta on the generated output; else the drawn master
                    db, full = delta_bytes(svg, m["file"]) if svg else (None, None)
                    if db is not None and db < 0.8 * full:
                        rec.update(source="delta", delta_bytes=db, full_bytes=full)
                    else:
                        rec["source"] = "drawn"
                    rec["reason"] = "overlap" if score < a.threshold else ("structure" if not structure else "containment")
                    keep[n].append(m)
            records.append(rec)
    package = dict(man, icons=keep)
    pkg_bin = os.path.join(a.out, "model.bin")
    encode(package, pkg_bin)
    full_bin = os.path.join(a.out, "all-masters.bin")
    encode(man, full_bin)
    summary = {"threshold": a.threshold, "variants": len(records),
               "generated": sum(1 for r in records if r["source"] == "generated"),
               "drawn": sum(1 for r in records if r["source"] == "drawn"),
               "delta": sum(1 for r in records if r["source"] == "delta"),
               "dropped_by_structure_only": sum(1 for r in records if r.get("reason") == "structure"),
               "anchors": sum(1 for r in records if r["source"] == "anchor"),
               "gz_all_masters_exact": gz(full_bin), "gz_package": gz(pkg_bin)}
    json.dump(records, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    os.unlink(full_bin)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
