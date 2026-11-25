#!/usr/bin/env python3
"""Classify Lucide / lucide-extended icons as stroke-based, path-based, or mixed.

Per drawable element, resolve effective fill/stroke (element attrs override
root <svg> attrs; SVG defaults: fill=black, stroke=none), then classify:
  - stroke: stroke != none and fill == none
  - fill:   fill != none and stroke == none
  - both:   fill != none and stroke != none
  - none:   neither (invisible)

Per icon: all-stroke / all-fill / mixed / empty.
Also reports which SVG element tags are used (path/circle/rect/line/...),
and per-icon fill-rule usage (holes in filled outlines).
"""
import json
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter

DRAWABLES = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}


def local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_style(style):
    out = {}
    if not style:
        return out
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def effective(el, root_attrs, prop, default):
    """Resolve a presentation attribute: element attr > element style > root attr > root style > default."""
    if el.get(prop) is not None:
        return el.get(prop)
    s = parse_style(el.get("style"))
    if prop in s:
        return s[prop]
    if root_attrs.get(prop) is not None:
        return root_attrs[prop]
    rs = parse_style(root_attrs.get("style"))
    if prop in rs:
        return rs[prop]
    return default


NON_RENDERED = {"defs", "clipPath", "mask", "symbol", "pattern", "marker"}


def rendered_elements(root):
    """Yield root and its descendants, skipping non-rendered containers."""
    stack = [root]
    while stack:
        el = stack.pop()
        if local(el.tag) in NON_RENDERED:
            continue
        yield el
        stack.extend(reversed(list(el)))


def classify_file(path):
    try:
        tree = ET.parse(path)
    except ET.ParseError as e:
        return {"error": f"parse error: {e}"}
    root = tree.getroot()
    root_attrs = dict(root.attrib)
    counts = Counter()
    tags = Counter()
    fill_rules = Counter()
    for el in rendered_elements(root):
        t = local(el.tag)
        if t not in DRAWABLES:
            continue
        tags[t] += 1
        fill = effective(el, root_attrs, "fill", "black")
        stroke = effective(el, root_attrs, "stroke", "none")
        fill_rule = effective(el, root_attrs, "fill-rule", "nonzero")
        if fill.strip().lower() != "none":
            fill_rules[fill_rule] += 1
        has_fill = fill.strip().lower() != "none"
        has_stroke = stroke.strip().lower() != "none"
        if has_fill and has_stroke:
            counts["both"] += 1
        elif has_fill:
            counts["fill"] += 1
        elif has_stroke:
            counts["stroke"] += 1
        else:
            counts["none"] += 1
    total = sum(counts.values())
    if total == 0:
        kind = "empty"
    elif counts["stroke"] == total:
        kind = "all-stroke"
    elif counts["fill"] == total:
        kind = "all-fill"
    else:
        kind = "mixed"
    return {
        "kind": kind,
        "paths": dict(counts),
        "tags": dict(tags),
        "fill_rules": dict(fill_rules),
        "total": total,
    }


def classify_dir(d, suffix=".svg"):
    kinds = Counter()
    per_icon = {}
    tag_totals = Counter()
    fill_rule_totals = Counter()
    path_kind_totals = Counter()
    for name in sorted(os.listdir(d)):
        if not name.endswith(suffix):
            continue
        r = classify_file(os.path.join(d, name))
        if "error" in r:
            kinds["error"] += 1
            per_icon[name] = r
            continue
        kinds[r["kind"]] += 1
        per_icon[name] = r
        tag_totals.update(r["tags"])
        fill_rule_totals.update(r["fill_rules"])
        path_kind_totals.update(r["paths"])
    return {
        "dir": d,
        "files": sum(kinds.values()),
        "kinds": dict(kinds),
        "tags": dict(tag_totals),
        "fill_rules": dict(fill_rule_totals),
        "path_kinds": dict(path_kind_totals),
        "per_icon": per_icon,
    }


if __name__ == "__main__":
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sets = {
        "lucide-outline": os.path.join(base, "node_modules/lucide-static/icons"),
        "extended-filled": None,  # filtered below
        "extended-duotone": None,
    }
    out = {}
    out["lucide-outline"] = classify_dir(sets["lucide-outline"])
    ext = os.path.join(base, "node_modules/lucide-extended-static/icons")
    # filled / duotone subsets via filename suffix
    import tempfile
    for label, suf in (("extended-filled", "-filled.svg"), ("extended-duotone", "-duotone.svg")):
        names = [n for n in sorted(os.listdir(ext)) if n.endswith(suf)]
        kinds = Counter()
        per_icon = {}
        tag_totals = Counter()
        fill_rule_totals = Counter()
        path_kind_totals = Counter()
        for name in names:
            r = classify_file(os.path.join(ext, name))
            if "error" in r:
                kinds["error"] += 1
                per_icon[name] = r
                continue
            kinds[r["kind"]] += 1
            per_icon[name] = r
            tag_totals.update(r["tags"])
            fill_rule_totals.update(r["fill_rules"])
            path_kind_totals.update(r["paths"])
        out[label] = {
            "dir": ext,
            "files": len(names),
            "kinds": dict(kinds),
            "tags": dict(tag_totals),
            "fill_rules": dict(fill_rule_totals),
            "path_kinds": dict(path_kind_totals),
            "per_icon": per_icon,
        }
    report = {k: {kk: vv for kk, vv in v.items() if kk != "per_icon"} for k, v in out.items()}
    print(json.dumps(report, indent=2))
    with open(os.path.join(base, "classification.json"), "w") as f:
        json.dump(out, f, indent=1)
    # Show a few interesting examples: mixed + all-fill lucide outline icons
    print("\n--- Lucide outline icons that are NOT all-stroke (first 15) ---")
    n = 0
    for name, r in out["lucide-outline"]["per_icon"].items():
        if r.get("kind") in ("mixed", "all-fill") and n < 15:
            print(f"  {name}: {r['kind']} paths={r['paths']} tags={r['tags']}")
            n += 1
    print("\n--- Extended duotone icons that are NOT mixed (first 10) ---")
    n = 0
    for name, r in out["extended-duotone"]["per_icon"].items():
        if r.get("kind") != "mixed" and n < 10:
            print(f"  {name}: {r['kind']} paths={r['paths']} tags={r['tags']}")
            n += 1
