#!/usr/bin/env python3
"""Show what the package ships: drawn master | generated | delta, per variant.

  python3 scripts/package-diff-view.py --masters manifest.json --package dist/package --out dist/package/diff.html

Reads the build manifest written by scripts/package-glyphs.py, renders each
non-anchor variant with the runtime's generator, and draws the delta
against the drawn master: red is ink only in the drawn master, blue is ink
only in the generated variant, grey is both. Cells are sorted worst first
and labelled with the manifest's decision (ships generated / ships drawn).
"""
import argparse, html, json, os, re, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masters", required=True)
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=0, help="cells per section (0 = all)")
    a = ap.parse_args()
    man = json.load(open(a.masters))
    files = {(n, m["style"], m["weight"], m["size"]): (m.get("svg") or m["file"]) for n, L in man["icons"].items() for m in L}
    records = [r for r in json.load(open(os.path.join(a.package, "manifest.json"))) if r["source"] != "anchor"]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump([{k: r[k] for k in ("icon", "style", "weight", "size")} for r in records], f)
        rp = f.name
    rendered = json.loads(subprocess.run(["node", os.path.join(ROOT, "scripts", "render-variants.js"),
                                          os.path.join(a.package, "anchors.bin"), rp],
                                         capture_output=True, text=True, check=True, cwd=ROOT).stdout)
    os.unlink(rp)
    d_of = lambda svg: " ".join(re.findall(r'\sd="([^"]+)"', svg))
    sections = {}
    for i, r in enumerate(sorted(records, key=lambda r: r["score"])):
        gen = rendered.get("|".join(str(r[k]) for k in ("icon", "style", "weight", "size")), "")
        src = files[(r["icon"], r["style"], r["weight"], r["size"])]
        md, gd = d_of(open(os.path.join(ROOT, src) if not os.path.isabs(src) else src).read()), d_of(gen)
        box = lambda body: f'<svg viewBox="0 0 24 24" width="84" height="84" class="b">{body}</svg>'
        delta = (f'<defs><mask id="g{i}"><rect width="24" height="24" fill="#fff"/><path d="{gd}" fill="#000"/></mask>'
                 f'<mask id="m{i}"><rect width="24" height="24" fill="#fff"/><path d="{md}" fill="#000"/></mask>'
                 f'<clipPath id="c{i}"><path d="{gd}"/></clipPath></defs>'
                 f'<path d="{md}" fill="#e41e3f" mask="url(#g{i})"/><path d="{gd}" fill="#0064e0" mask="url(#m{i})"/>'
                 f'<path d="{md}" fill="#bcc0c4" clip-path="url(#c{i})"/>')
        marks = ""
        for kind, items in (r.get("structure") or {}).items():
            for feat, (x, y) in items:
                marks += (f'<circle cx="{x}" cy="{y}" r="2.2" fill="none" stroke="#1c1e21" stroke-width="0.35" stroke-dasharray="0.8 0.6"/>')
        delta += marks
        lost = "; ".join(f"{feat} {kind}" for kind, items in (r.get("structure") or {}).items() for feat, _ in items)
        ships = {"generated": "ships generated", "delta": "ships generated + delta"}.get(r["source"], "ships drawn")
        if lost:
            ships += f" · {lost}"
        cell = (f'<figure><div class="t">{box(f"<path d=\'{md}\'/>")}{box(f"<path d=\'{gd}\'/>")}{box(delta)}</div>'
                f'<figcaption><b>{html.escape(r["icon"])}</b> {r["style"]} {r["weight"]} · {r["score"]:.3f} · '
                f'<span class="{r["source"]}">{ships}</span></figcaption></figure>')
        sections.setdefault(f'{r["style"]} {r["weight"]}', []).append(cell)
    body = ""
    for sec in sorted(sections):
        cells = sections[sec]
        gen = sum(1 for c in cells if "ships generated<" in c or "ships generated ·" in c)
        shown = cells if not a.limit else cells[:a.limit]
        body += f"<h2>{sec}: {gen} of {len(cells)} ship generated</h2>" + "".join(shown)
    open(a.out, "w").write(f"""<!doctype html><meta charset="utf-8"><title>Package: drawn vs generated</title><style>
body{{font:12px system-ui,sans-serif;margin:12px;background:#fff;color:#1c1e21}} figure{{display:inline-block;margin:6px}}
.t{{display:flex;gap:4px}} .b{{background:#fff;border:1px solid #e4e6eb}} .generated{{color:#0a7c3e;font-weight:600}}
.drawn{{color:#b35900;font-weight:600}} h2{{font-size:14px}}</style>
<p>Drawn master | generated | delta (red: only in the drawn master; blue: only generated; grey: both), worst first. A dashed circle marks a feature that does not match (for example "hole missing": a counter or knockout closed in the generated variant).</p>{body}""")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
