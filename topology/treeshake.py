#!/usr/bin/env python3
"""treeshake.py — emit a subset model containing only the icons (and
variants) actually in use.

The full models are big (Lucide 16 MB) because they carry every icon in
the set. An app uses a fraction of them. This build step takes a full
model plus a manifest (or a source tree to scan for icon usage) and
emits a subset model in the same format — same envelope, same icon
shape, same renderer — so the demo and any app can load just what they
use.

Usage:
  # Manifest: icon names -> "all" or a variant list
  # (subset from the optimized v2 model; v1 models work too)
  python3 topology/treeshake.py --model topology/model/lucide-model-opt.json \\
      --manifest topology/subsets/lucide-demo.json \\
      --out topology/model/lucide-subset.json

  # Scan a source tree for <SVGIcon icon="..." ...> / model.icons.<name>
  python3 topology/treeshake.py --model topology/model/lucide-model-opt.json \\
      --scan src/ --out topology/model/app-icons.json

  # Also emit the .js wrapper (window.TOPO_MODELS.<set>) for file:// demos
  ... --js

Manifest format:
  {"set": "lucide",
   "icons": {"heart": "all", "eye": ["outline", "filled"], "lock": "all"}}
  or {"icons": ["heart", "eye"]}  (all variants for each icon)

Rules:
  - A duotone coloring needs its base master: requesting "duotone" for
    an icon also keeps the base variant (usually outline) even if it
    wasn't listed.
  - Unknown icon names are reported and skipped, never fatal.
  - The subset records its provenance in a top-level "subset" block
    (source set, full icon count, requested/included counts).
  - Format-preserving: the subset copies the input model's format,
    version, grid, and sources verbatim, and copies icon entries
    verbatim. For v2 (optimized) models it also filters the shared
    "loops" table to the entries the kept icons reference (remapping
    surface/wash indices) and copies "quant" — a v2 subset ships
    only its own loops, never the full table. Unknown top-level keys
    are copied whole with a warning.
  - Scan mode is variant-aware: it reads the `variant` prop from each
    `<SVGIcon>` usage (string, {"..."} expression, or a variable
    assigned a string literal in the scanned sources) and from
    `SVGIcon({...})` calls, plus `variant:` keys on theme objects
    spread into a usage (`<SVGIcon {...theme} ...>`). Resolution
    order per usage: explicit variant prop > theme spread > outline.
    An icon with no detected variant keeps outline only — never
    "all" by default. Anything the scanner cannot resolve statically
    (ternaries, props, provider-supplied themes, non-literal icon
    props) is reported as a warning; declare those icons + variants
    in the manifest instead.
"""

import argparse
import gzip
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "topology", "model")

# --- usage scanning -------------------------------------------------------
#
# The scanner is best-effort static analysis over source text. It finds
# which icons are rendered AND which variants they render in:
#   <SVGIcon icon="heart" variant="duotone" />
#   <SVGIcon icon="heart" variant={"duotone"} />
#   <SVGIcon icon="heart" variant={ICON_VARIANT} />  (const ICON_VARIANT = "duotone")
#   <SVGIcon {...theme} icon="heart" />               (theme object with variant:)
#   SVGIcon({ ...theme, icon: "heart", variant: "filled" })
#   model.icons.heart                                (bare reference: variant unknown)
#
# Resolution order per usage (mirrors the theming contract): an explicit
# variant prop wins over a theme spread, which wins over the renderer
# default (outline). An icon with no detected variant anywhere keeps
# outline only — the scanner never emits "all variants" by default.
# Anything the scanner cannot resolve statically is reported as a
# warning; the manifest is the escape hatch for those cases.

# <SVGIcon icon="heart" variant="duotone" ...> (string form)
RE_SVGICON_TAG = re.compile(r"<SVGIcon\b[^>]*>", re.S)
RE_ATTR = re.compile(r"""(\w+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# variant={...} — JSX expression form; the brace content is parsed by
# _parse_variant_expr (string literal / bare variable / compound expr)
RE_VARIANT_EXPR = re.compile(r"variant\s*=\s*\{([^}]*)\}")
# {...theme} / {...THEMES.bold} spreads
RE_SPREAD = re.compile(r"\{\s*\.\.\.\s*([A-Za-z_$][\w$.]*)\s*\}")
# SVGIcon({...}) call form (also matches TopoRenderer.SVGIcon({...}))
RE_SVGICON_CALL = re.compile(r"SVGIcon\s*\(\s*\{")
# model.icons.heart / icons.heart / TOPO_MODELS.lucide.icons.heart
RE_ICON_PROP = re.compile(r"(?:\.icons\.|\bicons\.)([A-Za-z0-9][A-Za-z0-9_-]*)")
# const NAME = "literal" — for tracing variant variables
RE_STRING_VAR = re.compile(
    r"""(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# const NAME = { ... } — candidate theme objects
RE_OBJ_ASSIGN = re.compile(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*\{")
RE_KEY = re.compile(r"""^\s*(?:"([^"]+)"|'([^']+)'|([A-Za-z_$][\w$]*))\s*:""")
RE_STR = re.compile(r"""^\s*(?:"([^"]*)"|'([^']*)')\s*$""")
SCAN_EXTS = {".js", ".jsx", ".ts", ".tsx", ".html", ".vue", ".svelte"}


def _matching_brace(text, open_idx):
    """Index of the `}` matching the `{` at open_idx, skipping over
    string literals and comments. -1 if unbalanced."""
    depth = 0
    i = open_idx
    n = len(text)
    quote = None
    while i < n:
        ch = text[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl < 0 else nl
            continue
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _split_object_body(body):
    """Split an object body (no outer braces) on top-level commas."""
    segs = []
    depth = 0
    quote = None
    start = 0
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        elif ch == "," and depth == 0:
            segs.append(body[start:i])
            start = i + 1
        i += 1
    segs.append(body[start:])
    return [s for s in segs if s.strip()]


def _collect_theme_entries(prefix, body, themes, warnings, where):
    """Record variant-carrying objects: `prefix` itself, plus nested
    theme-map entries as `prefix.key`. themes maps name -> variant."""
    for seg in _split_object_body(body):
        km = RE_KEY.match(seg)
        if not km:
            continue
        key = km.group(1) or km.group(2) or km.group(3)
        value = seg[km.end():].strip()
        if key == "variant":
            sm = RE_STR.match(value)
            if sm:
                variant = sm.group(1) if sm.group(1) is not None \
                    else sm.group(2)
                if prefix in themes and themes[prefix] != variant:
                    warnings.append(
                        f"theme {prefix!r} has conflicting variant "
                        f"definitions ({themes[prefix]!r} vs {variant!r}); "
                        "not applied anywhere")
                    del themes[prefix]
                else:
                    themes[prefix] = variant
        elif value.startswith("{"):
            close = _matching_brace(value, 0)
            if close > 0:
                _collect_theme_entries(f"{prefix}.{key}", value[1:close],
                                       themes, warnings, where)


def _collect_themes(text, warnings, where):
    """Find theme objects across one file: {name: variant} for objects
    (and nested theme-map entries) carrying a string `variant` key."""
    themes = {}
    for m in RE_OBJ_ASSIGN.finditer(text):
        name = m.group(1)
        open_idx = m.end() - 1  # the '{'
        close_idx = _matching_brace(text, open_idx)
        if close_idx < 0:
            continue
        _collect_theme_entries(name, text[open_idx + 1:close_idx],
                               themes, warnings, where)
    return themes


def _parse_variant_expr(content):
    """Classify a variant={...} brace body: ("lit", value) for a quoted
    string, ("var", name) for a bare identifier, ("compound", text)
    for anything else (ternary, member access, call)."""
    body = content.strip()
    sm = RE_STR.match(body)
    if sm:
        return ("lit", sm.group(1) if sm.group(1) is not None
                else sm.group(2))
    if re.fullmatch(r"[A-Za-z_$][\w$]*", body):
        return ("var", body)
    return ("compound", body)


def _resolve_usage(icon, variant_prop, variant_expr, spreads,
                   string_vars, themes, warnings, where):
    """Resolve one icon usage to a variant (or None = default outline).
    variant_prop: string-literal variant prop or None. variant_expr:
    (literal, varname) from variant={...} or None. spreads: list of
    spread names in order. Returns (variant, used_theme_or_None)."""
    if variant_prop is not None:
        return variant_prop, None
    if variant_expr is not None:
        literal, varname = variant_expr
        if literal is not None:
            return literal, None
        if varname in string_vars and string_vars[varname] is not None:
            return string_vars[varname], None
        warnings.append(
            f"{where}: icon {icon!r} has variant={{{varname}}} which "
            "could not be resolved statically; defaulted to outline — "
            "declare it in the manifest if it renders another variant")
        return None, None
    # No explicit variant prop: theme spreads, last one wins (JS spread
    # semantics: later props override earlier ones).
    for name in reversed(spreads):
        if name in themes:
            return themes[name], name
    for name in spreads:
        warnings.append(
            f"{where}: icon {icon!r} spreads {{...{name}}} which is not "
            "a theme object in the scanned sources; variant unknown — "
            "declare it in the manifest if it sets a variant")
    return None, None


def scan_sources(paths):
    """Scan source files for icon usage.
    Returns (found, warnings): found is {name: set(variants)} where an
    empty set means 'no variant detected anywhere' (the caller defaults
    it to outline only); warnings lists everything the scanner could
    not resolve statically."""
    found = {}
    warnings = []
    files = []
    for p in paths:
        if os.path.isfile(p):
            files.append(p)
        else:
            for dirpath, _dirs, names in os.walk(p):
                for n in names:
                    if os.path.splitext(n)[1].lower() in SCAN_EXTS:
                        files.append(os.path.join(dirpath, n))
    texts = {}
    for f in files:
        try:
            with open(f, "r", encoding="utf-8", errors="ignore") as fh:
                texts[f] = fh.read()
        except OSError:
            continue
    # Pass 1: string vars + themes, collected across all files (a theme
    # or constant may live in a different file than its usages).
    string_vars = {}
    themes = {}
    for f, text in texts.items():
        where = os.path.basename(f)
        for name, dval, sval in RE_STRING_VAR.findall(text):
            value = dval if dval != "" else sval
            if name in string_vars and string_vars[name] != value:
                string_vars[name] = None  # conflicting definitions
            else:
                string_vars[name] = value
        for tname, variant in _collect_themes(text, warnings,
                                              where).items():
            if tname in themes and themes[tname] != variant:
                warnings.append(
                    f"theme {tname!r} has conflicting variant "
                    f"definitions across files; not applied anywhere")
                del themes[tname]
            else:
                themes[tname] = variant
    # Pass 2: usages.
    used_themes = set()
    bare_refs = set()
    unresolved_icons = 0
    for f, text in texts.items():
        where = os.path.basename(f)
        for tag in RE_SVGICON_TAG.findall(text):
            attrs = dict((k, v or w) for k, v, w in RE_ATTR.findall(tag))
            name = attrs.get("icon")
            if not name or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
                if "icon" in tag:
                    unresolved_icons += 1
                continue
            variant_prop = attrs.get("variant")
            variant_expr = None
            if variant_prop is None:
                em = RE_VARIANT_EXPR.search(tag)
                if em:
                    kind, value = _parse_variant_expr(em.group(1))
                    if kind == "lit":
                        variant_expr = (value, None)
                    elif kind == "var":
                        variant_expr = (None, value)
                    else:
                        warnings.append(
                            f"{where}: icon {name!r} has variant="
                            f"{{{value[:60]}}} which is not statically "
                            "resolvable; defaulted to outline — declare "
                            "it in the manifest if it renders another "
                            "variant")
                elif "variant" in tag:
                    warnings.append(
                        f"{where}: icon {name!r} has a variant "
                        "expression that is not statically resolvable "
                        "(ternary / prop / call); defaulted to outline — "
                        "declare it in the manifest if it renders "
                        "another variant")
            spreads = RE_SPREAD.findall(tag)
            variant, used = _resolve_usage(
                name, variant_prop, variant_expr, spreads,
                string_vars, themes, warnings, where)
            if used:
                used_themes.add(used)
            variants = found.setdefault(name, set())
            if variant:
                variants.add(variant)
        for cm in RE_SVGICON_CALL.finditer(text):
            open_idx = cm.end() - 1
            close_idx = _matching_brace(text, open_idx)
            if close_idx < 0:
                continue
            body = text[open_idx + 1:close_idx]
            icon = variant_prop = None
            variant_expr = None
            spreads = []
            for seg in _split_object_body(body):
                seg = seg.strip()
                if seg.startswith("..."):
                    spreads.append(seg[3:].strip())
                    continue
                km = RE_KEY.match(seg)
                if not km:
                    continue
                key = km.group(1) or km.group(2) or km.group(3)
                value = seg[km.end():].strip()
                if key == "icon":
                    sm = RE_STR.match(value)
                    if sm:
                        icon = sm.group(1) if sm.group(1) is not None \
                            else sm.group(2)
                elif key == "variant":
                    sm = RE_STR.match(value)
                    if sm:
                        variant_prop = sm.group(1) \
                            if sm.group(1) is not None else sm.group(2)
                    elif re.fullmatch(r"[A-Za-z_$][\w$]*", value):
                        variant_expr = (None, value)
                    else:
                        warnings.append(
                            f"{where}: SVGIcon call has a variant "
                            "expression that is not statically "
                            "resolvable; defaulted to outline")
            if not icon or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_-]*", icon):
                unresolved_icons += 1
                continue
            variant, used = _resolve_usage(
                icon, variant_prop, variant_expr, spreads,
                string_vars, themes, warnings, where)
            if used:
                used_themes.add(used)
            variants = found.setdefault(icon, set())
            if variant:
                variants.add(variant)
        for name in RE_ICON_PROP.findall(text):
            found.setdefault(name, set())
            bare_refs.add(name)
    # Themes that set a variant but were never spread into any usage:
    # their icon set is unknowable — say so, don't guess.
    for tname, variant in sorted(themes.items()):
        if tname not in used_themes:
            warnings.append(
                f"theme {tname!r} sets variant {variant!r} but no icon "
                "usage spreads it in the scanned sources; if this theme "
                "renders icons (e.g. via a provider), declare those "
                "icons + variants in the manifest")
    bare_only = sorted(n for n in bare_refs
                       if not found.get(n))
    if bare_only:
        warnings.append(
            "icons found only via bare model.icons references (variant "
            f"unknowable, defaulted to outline): {', '.join(bare_only)}")
    if unresolved_icons:
        warnings.append(
            f"{unresolved_icons} SVGIcon usage(s) with a non-literal "
            "icon prop could not be resolved; declare those icons in "
            "the manifest")
    # Dedupe warnings, preserving order.
    seen = set()
    deduped = []
    for w in warnings:
        if w not in seen:
            seen.add(w)
            deduped.append(w)
    return found, deduped


def load_manifest(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    icons = data.get("icons", {})
    if isinstance(icons, list):
        return {name: None for name in icons}
    out = {}
    for name, variants in icons.items():
        out[name] = None if variants == "all" else set(variants)
    return out


# --- subset construction --------------------------------------------------

def _collect_loop_refs(subset_icons):
    """Yield every loop-table index referenced by the kept icons (v2).
    Masters reference loops by integer in surfaces[].outer / holes[];
    duotone colorings reference them in wash_geometry.loops."""
    for icon in subset_icons.values():
        for variant in icon.get("variants", {}).values():
            if not isinstance(variant, dict):
                continue
            for surface in variant.get("surfaces", []):
                if isinstance(surface.get("outer"), int):
                    yield surface["outer"]
                for hole in surface.get("holes", []):
                    if isinstance(hole, int):
                        yield hole
            wg = variant.get("wash_geometry")
            if isinstance(wg, dict):
                refs = wg.get("loops", [])
            elif isinstance(wg, list):
                refs = wg
            else:
                refs = []
            for ref in refs:
                if isinstance(ref, int):
                    yield ref


def _remap_loop_refs(subset_icons, remap):
    """Rewrite integer loop references in place via the remap dict."""
    for icon in subset_icons.values():
        for variant in icon.get("variants", {}).values():
            if not isinstance(variant, dict):
                continue
            for surface in variant.get("surfaces", []):
                if isinstance(surface.get("outer"), int):
                    surface["outer"] = remap[surface["outer"]]
                surface["holes"] = [
                    remap[h] if isinstance(h, int) else h
                    for h in surface.get("holes", [])
                ]
            wg = variant.get("wash_geometry")
            if isinstance(wg, dict) and isinstance(wg.get("loops"), list):
                wg["loops"] = [
                    remap[r] if isinstance(r, int) else r
                    for r in wg["loops"]
                ]
            elif isinstance(wg, list):
                variant["wash_geometry"] = [
                    remap[r] if isinstance(r, int) else r for r in wg
                ]


def build_subset(model, wanted, source_label, extra_provenance=None):
    """wanted: {icon name: None (all variants) | set(variants)}.
    Returns (subset_model, missing_names, notes)."""
    icons = model.get("icons", {})
    subset_icons = {}
    missing = []
    notes = []
    for name, variants in sorted(wanted.items()):
        icon = icons.get(name)
        if icon is None:
            missing.append(name)
            continue
        entry = json.loads(json.dumps(icon))  # deep copy
        if variants is not None:
            keep = set(variants)
            have = set(entry.get("variants", {}).keys())
            # A kept duotone coloring needs its base master.
            if "duotone" in keep and "duotone" in have:
                base = entry["variants"]["duotone"].get("base", "outline")
                if base in have:
                    keep.add(base)
            entry["variants"] = {
                v: entry["variants"][v]
                for v in sorted(keep)
                if v in entry["variants"]
            }
            if not entry["variants"] and have:
                # None of the requested variants ship for this icon.
                # Shipping a variant-less icon would break rendering,
                # so keep everything (deep-copied) and say so.
                entry["variants"] = json.loads(
                    json.dumps(icon["variants"]))
                notes.append(
                    f"{name}: none of the requested variants "
                    f"{sorted(keep)} are shipped; kept all "
                    f"{sorted(have)}")
            dropped = have - set(entry["variants"].keys())
            if dropped:
                notes.append(f"{name}: dropped variants {sorted(dropped)}")
        subset_icons[name] = entry
    # v2 models: filter the shared loop table to the entries the kept
    # icons reference, and remap the indices. (Copying the table whole
    # would ship most of the full model with every subset.)
    loops_info = {}
    if model.get("version") == 2 and isinstance(model.get("loops"), list):
        table = model["loops"]
        used = sorted(set(_collect_loop_refs(subset_icons)))
        remap = {old: new for new, old in enumerate(used)}
        _remap_loop_refs(subset_icons, remap)
        loops_info = {
            "loops": [table[i] for i in used],
            "loops_included": len(used),
            "loops_full": len(table),
        }
        notes.append(
            f"loops: kept {len(used)} of {len(table)} table entries"
        )
    subset = {
        "format": model.get("format", "topo-icon-model"),
        "version": model.get("version", 1),
        "grid": model.get("grid", 24),
        "sources": model.get("sources", {}),
        "subset": {
            "source": source_label,
            "full_icons": len(icons),
            "icons_requested": len(wanted),
            "icons_included": len(subset_icons),
            "missing": missing,
        },
        "icons": subset_icons,
    }
    if extra_provenance:
        subset["subset"].update(extra_provenance)
    if loops_info:
        subset["quant"] = model.get("quant", 10)
        subset["loops"] = loops_info["loops"]
        subset["subset"]["loops_included"] = loops_info["loops_included"]
        subset["subset"]["loops_full"] = loops_info["loops_full"]
    # Unknown top-level keys: copy whole, with a warning.
    known = {"format", "version", "grid", "sources", "icons", "subset",
             "quant", "loops"}
    for key in model:
        if key not in known:
            subset[key] = model[key]
            notes.append(
                f"copied top-level key {key!r} whole (no filtering scheme)"
            )
    return subset, missing, notes


def write_js_wrapper(path, subset, register_as, source_label):
    global_name = register_as.upper().replace("-", "_") + "_MODEL"
    header = (
        f"// Topological icon model: {register_as} (subset) — generated wrapper\n"
        f"// around the subset JSON, for file:// demos.\n"
        f"// Generated by topology/treeshake.py from {source_label}; "
        "do not hand-edit.\n"
    )
    json_text = json.dumps(subset, separators=(",", ":"), ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(header)
        fh.write("window.TOPO_MODELS = window.TOPO_MODELS || {};\n")
        fh.write(f"window.TOPO_MODELS.{register_as} = {json_text};\n")
        fh.write(
            f"window.{global_name} = window.TOPO_MODELS.{register_as};\n"
        )


def gz_size(data_bytes):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9,
                      mtime=0) as gz:
        gz.write(data_bytes)
    return len(buf.getvalue())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", required=True,
                    help="full model JSON to subset")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--manifest",
                       help="JSON manifest of icons (+ variants) to keep")
    group.add_argument("--scan", nargs="+",
                       help="source file(s)/dir(s) to scan for icon usage")
    ap.add_argument("--out", required=True, help="subset model JSON to write")
    ap.add_argument("--js", action="store_true",
                    help="also write the .js wrapper next to --out")
    ap.add_argument("--register-as", default=None,
                    help="set name the .js wrapper registers under "
                         "(default: the source set name)")
    args = ap.parse_args(argv)

    with open(args.model, "r", encoding="utf-8") as fh:
        model = json.load(fh)
    source_label = os.path.basename(args.model)
    set_name = re.sub(r"-model(-opt)?\.json$", "",
                      os.path.basename(args.model))
    extra_provenance = None
    if args.manifest:
        wanted = load_manifest(args.manifest)
    else:
        found, scan_warnings = scan_sources(args.scan)
        if not found:
            print("treeshake: no icon usage found in scan paths",
                  file=sys.stderr)
            return 1
        # Variant-aware default: an icon with no detected variant keeps
        # outline only — never "all" by default.
        defaulted = sorted(n for n, v in found.items() if not v)
        wanted = {name: (set(variants) if variants else {"outline"})
                  for name, variants in found.items()}
        extra_provenance = {
            "scan_defaulted_outline": defaulted,
            "scan_warnings": scan_warnings,
        }
        for w in scan_warnings:
            print(f"  warning: {w}", file=sys.stderr)
        if defaulted:
            print(f"  note: no variant detected for "
                  f"{', '.join(defaulted)} — kept outline only",
                  file=sys.stderr)
    subset, missing, notes = build_subset(model, wanted, source_label,
                                          extra_provenance)

    out_json = json.dumps(subset, separators=(",", ":"),
                          ensure_ascii=False).encode("utf-8")
    with open(args.out, "wb") as fh:
        fh.write(out_json)
    full_bytes = os.path.getsize(args.model)
    print(f"treeshake: {len(subset['icons'])} icons "
          f"(of {len(model['icons'])} full) -> {args.out}")
    print(f"  raw:  {full_bytes:,} B full -> {len(out_json):,} B subset "
          f"({100.0 * len(out_json) / full_bytes:.1f}%)")
    with open(args.model, "rb") as fh:
        full_gz = gz_size(fh.read())
    print(f"  gzip: {full_gz:,} B full -> {gz_size(out_json):,} B subset "
          f"({100.0 * gz_size(out_json) / full_gz:.1f}%)")
    if missing:
        print(f"  missing (skipped): {', '.join(missing)}", file=sys.stderr)
    for note in notes:
        print(f"  note: {note}")
    if args.js:
        js_path = os.path.splitext(args.out)[0] + ".js"
        write_js_wrapper(js_path, subset, args.register_as or set_name,
                         source_label)
        print(f"  wrapper: {js_path} "
              f"({os.path.getsize(js_path):,} B, registers "
              f"TOPO_MODELS.{args.register_as or set_name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
