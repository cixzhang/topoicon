#!/usr/bin/env python3
"""Embed the author-demo output into topology/author.html.

The authoring page loads topology/author-demo/author-demo.js +
recombined.js via <script> tags when they load, and falls back to the
EMBEDDED_EXAMPLES block in author.html. This script refreshes that
block with the real CLI output (authored demo icons + recombined icons,
merged) so the page carries the true demo data even when the external
.js files fail to load (observed 2026-11-24: the sandbox filesystem
intermittently reports author-demo.js as missing to both Chromium's
file:// loader and the shell's stat, while readdir still lists it —
a filesystem-level flake, not a page bug; the embedded copy is immune
to it).

Usage:
  .venv/bin/python topology/embed_demo.py [--check]
  --check: verify the embedded block matches the current demo output
  without rewriting.

Regenerate the demo output first with:
  .venv/bin/python topology/author.py --names heart home lock eye \
      --out topology/author-demo/authored-demo.json \
      --recombined-out topology/author-demo/recombined.json
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "topology", "author-demo")
PAGE = os.path.join(ROOT, "topology", "author.html")
MARKER = "window.TOPO_MODELS.__embedded_examples = "


def merged_model():
    with open(os.path.join(DEMO_DIR, "authored-demo.json")) as f:
        authored = json.load(f)
    with open(os.path.join(DEMO_DIR, "recombined.json")) as f:
        recomb = json.load(f)
    merged = dict(authored)
    merged["icons"] = dict(authored["icons"])
    n = 0
    for name, icon in recomb["icons"].items():
        if name not in merged["icons"]:
            merged["icons"][name] = icon
            n += 1
    merged["sources"] = dict(authored.get("sources", {}))
    merged["sources"]["recombined"] = (
        "recombined from lucide-static 1.77.0 donor surfaces")
    return merged, n


def read_embedded(page_text):
    start = page_text.index(MARKER) + len(MARKER)
    end = page_text.index("\n</script>", start)
    stmt = page_text[start:end]
    assert stmt.endswith(";"), "embedded statement has no trailing ';'"
    return json.loads(stmt[:-1]), start, end


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="verify the embedded block matches; do not write")
    args = ap.parse_args()
    merged, n_recomb = merged_model()
    with open(PAGE) as f:
        text = f.read()
    embedded, start, end = read_embedded(text)
    new_json = json.dumps(merged, separators=(",", ":"))
    if embedded == merged:
        print(f"embedded block already current "
              f"({len(merged['icons'])} icons incl. {n_recomb} recombined)")
        return 0
    if args.check:
        print("embedded block is STALE:",
              f"{len(embedded['icons'])} icons embedded vs "
              f"{len(merged['icons'])} in the demo output")
        return 1
    new_text = text[:start] + new_json + ";" + text[end:]
    with open(PAGE, "w") as f:
        f.write(new_text)
    print(f"embedded {len(merged['icons'])} icons "
          f"({n_recomb} recombined) into {PAGE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
