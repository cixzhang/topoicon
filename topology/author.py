#!/usr/bin/env python3
"""Icon authoring tool for the topological icon system.

Given an SVG file or a directory of SVGs, produces a topo-icon-model
JSON (schema: topology/model/sample-model.json) with the outline
master plus DRAFT variants per icon:

  outline       master, decomposed + encoded from the author's SVG
  filled        draft, generated in-memory by the fill generator
                (topology/fill_generate_cutfix.py preferred,
                topology/fill_generate.py as fallback) under the
                baseline strategy, with per-surface decisions; where
                the icon has a 2-hole surface, the 2-hole strategy
                alternates are stored as filled_alternates
                {CUT, FILL_ONE, FILL_BOTH}
  duotone       draft hole-wash coloring, largest hole only
                (k1_largest); omitted when the icon has no holes
  outline-16 / outline-12
                draft size-optimized masters (compensated-collapse
                derivation; see build_size_master)

A recombiner mode (--recombined-out) builds NEW icons by composing
surfaces taken from existing Lucide art (2-3 donor parts placed on
the 24-grid, unioned), then runs them through the same pipeline.

This file IMPORTS the pipeline — it never edits or reimplements it:
  src/convert.py       convert_svg, offset_path, pathops_to_d
  src/build_font.py    union_paths
  src/topology.py      decompose, contour_depths
  src/critical.py      critical_values, collapse helpers, remove_contours
  topology/encode_model.py  encode_master_from_union (+ fixed flatten
                       and corner-preserving resampling), XOR helpers
  topology/fill_rules.py    decompose_form
  topology/fill_generate*.py generate() (imported defensively; see
                       load_fill_module — both files are edited
                       concurrently by other agents)
  generated/weight_comp.py  compensated_delta (lazy import; falls back to
                            src/critical.py's structural prediction)
  generated/generate.py     check_profile (lazy import, recombiner only)

Critical values are computed FRESH for every master with
src/critical.py — this tool never reads dist/topology.json or
dist/critical.json (another agent re-runs those). It never writes
topology/fill-generated.json or any fill file: the fill generator
runs in-memory on the author's input only.

Usage:
  .venv/bin/python topology/author.py --names heart home lock eye \\
      --out topology/author-demo/authored-demo.json \\
      --recombined-out topology/author-demo/recombined.json
  .venv/bin/python topology/author.py --svg path/to/icon.svg [--name foo] \\
      --out out.json
  .venv/bin/python topology/author.py --dir path/to/svgs --out out.json
  .venv/bin/python topology/author.py --recombined-out recombined.json
      (recombined icons only; --out optional in that case)

Outputs: <out>.json (compact) + <out>.js (window.TOPO_MODELS.<key>,
following the write_model pattern in topology/encode_model.py).
"""
import argparse
import importlib
import json
import math
import os
import re
import sys
import time
from contextlib import contextmanager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOPO_DIR = os.path.join(ROOT, "topology")
SRC_DIR = os.path.join(ROOT, "src")
GEN_DIR = os.path.join(ROOT, "generated")
LUCIDE_DIR = os.path.join(ROOT, "node_modules", "lucide-static", "icons")

sys.path.insert(0, SRC_DIR)
sys.path.insert(0, TOPO_DIR)
sys.path.insert(0, GEN_DIR)

import pathops  # noqa: E402

from build_font import union_paths  # noqa: E402
from convert import convert_svg, offset_path, pathops_to_d  # noqa: E402
from critical import (DEATH_MARGIN_U, DELTA_TARGET, GRID, MIN_DELTA,  # noqa: E402
                      collapse_target_contours, critical_values,
                      remove_contours)
from encode_model import (encode_master_from_union,  # noqa: E402
                          flat_hole_parents, master_loops,
                          rebuild_path_from_loops, sampled_xor_area,
                          xor_area_diff)
from fill_rules import decompose_form, inter_area, path_area  # noqa: E402
from topology import contour_depths, decompose  # noqa: E402

SIZE_TARGETS = (16, 12)
XOR_SAMPLE_ARBITRATE = 5.0   # above this, distrust the boolean XOR
XOR_SAME_UNION = 0.05        # below this, two unions count as identical
SVG_ROOT_ATTRS = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" '
                  'height="24" viewBox="0 0 24 24" fill="none" '
                  'stroke="currentColor" stroke-width="2" '
                  'stroke-linecap="round" stroke-linejoin="round">')

# Filled-alternate forcing, in the order the alternates are emitted.
ALTERNATE_MODES = ("CUT", "FILL_ONE", "FILL_BOTH")


# ---------------------------------------------------------------------------
# Defensive fill-generator import
# ---------------------------------------------------------------------------

def load_fill_module():
    """Import the fill generator, defensively.

    Prefers topology/fill_generate_cutfix.py (smoothed-cut version,
    same generate() API) and falls back to topology/fill_generate.py.
    Both files are edited concurrently by other agents, so each import
    is retried once after a 2s wait if it breaks mid-edit (a half-
    written module is dropped from sys.modules before the retry so the
    second attempt re-reads the file). Returns (module, relpath, log).
    """
    log = []
    candidates = [
        ("fill_generate_cutfix", "topology/fill_generate_cutfix.py"),
        ("fill_generate", "topology/fill_generate.py"),
    ]
    for modname, relpath in candidates:
        for attempt in (1, 2):
            try:
                mod = importlib.import_module(modname)
                if not callable(getattr(mod, "generate", None)):
                    raise ImportError(
                        f"{modname} has no callable generate()")
                log.append(f"{relpath}: imported "
                           f"(attempt {attempt})")
                return mod, relpath, log
            except Exception as e:  # noqa: BLE001 - mid-edit breakage
                log.append(f"{relpath}: import attempt {attempt} "
                           f"failed ({type(e).__name__}: {e})")
                sys.modules.pop(modname, None)
                if attempt == 1:
                    time.sleep(2.0)
    raise ImportError("no fill generator importable: " + "; ".join(log))


# ---------------------------------------------------------------------------
# Critical values, fresh, in model-schema shape
# ---------------------------------------------------------------------------

def model_critical(union):
    """critical_values(union) mapped into the model-schema dict.

    The mapping mirrors encode_model._lucide_critical; delta_predicted_u
    replicates the analyze_critical formula (min of the 0.5u target,
    the 16px visibility cap, the fuse cap, and delta_max on the
    collapse-adjusted union, MIN_DELTA floor). Returns
    (model_dict_or_None, raw_critical_dict, error_or_None).
    """
    raw = critical_values(union)
    if "error" in raw:
        return None, raw, raw["error"]
    contours = list(union.contours)
    depths = contour_depths(union)[1]
    drop = collapse_target_contours(contours, depths, abs(union.area))
    if drop:
        adjusted = remove_contours(union, drop)
        if adjusted is not None and adjusted.bounds is not None:
            adj = critical_values(adjusted)
            delta_surv = adj.get("delta_max_topo_u")
        else:
            delta_surv = None
    else:
        delta_surv = raw["delta_max_topo_u"]
    caps = [DELTA_TARGET]
    if raw.get("delta_vis_topo_u") is not None:
        caps.append(raw["delta_vis_topo_u"])
    if raw.get("delta_fuse_topo_u") is not None:
        caps.append(raw["delta_fuse_topo_u"])
    if delta_surv is not None:
        caps.append(delta_surv)
    pred = max(0.0, round(min(caps), 2))
    if pred < MIN_DELTA:
        pred = 0.0
    model = {
        "delta_max_u": raw.get("delta_max_topo_u"),
        "delta_binding": raw.get("delta_max_binding"),
        "delta_vis_u": raw.get("delta_vis_topo_u"),
        "delta_predicted_u": pred,
        "deaths": raw.get("opsz_schedule"),
    }
    return model, raw, None


def encode_with_critical(union):
    """encode_master_from_union + fresh critical values.

    Returns (master_or_None, stats, raw_critical_or_None, error).
    A critical-values failure is non-fatal: the master is kept with
    critical=None and the error is returned for the notes.
    """
    master, stats, err = encode_master_from_union(union)
    if err:
        return None, stats, None, err
    mc, raw, cerr = model_critical(union)
    master["critical"] = mc
    return master, stats, raw, cerr


# ---------------------------------------------------------------------------
# Verification helpers (same arbitration as encode_model validation)
# ---------------------------------------------------------------------------

def union_xor(a, b):
    """XOR area between two unions; sampled arbitration above 5u^2."""
    if a is None or b is None:
        return None
    x = xor_area_diff(a, b)
    if x > XOR_SAMPLE_ARBITRATE:
        return sampled_xor_area(a, b)
    return x


def verify_master(master, union):
    """Rebuild a stored master from its loops; XOR vs the union.

    Returns (xor_area_or_None, note_or_None). Above 5u^2 the boolean
    XOR is distrusted (encode_model.py: DIFFERENCE can return the area
    sum for near-coincident shapes) and the sampled estimate is used.
    """
    rebuilt = rebuild_path_from_loops(master_loops(master))
    if rebuilt is None:
        return None, "rebuild from stored loops is empty"
    x = xor_area_diff(union, rebuilt)
    if x > XOR_SAMPLE_ARBITRATE:
        s = sampled_xor_area(union, rebuilt)
        return s, (f"boolean XOR {x:.2f}u^2 distrusted; "
                   f"sampled XOR {s:.2f}u^2")
    return x, None


def _loop_area(loop):
    """Shoelace area of a stored [[x, y], ...] loop."""
    a = 0.0
    n = len(loop)
    for i in range(n):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def svg_to_union(svg_text):
    """convert.convert_svg -> build_font.union_paths. (union, error)."""
    try:
        conv = convert_svg(svg_text)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a note
        return None, f"conversion failed: {e}"
    paths = conv["paths"]
    if not paths or all(p.bounds is None or p.area == 0 for p in paths):
        return None, "conversion produced empty outlines"
    try:
        union, _dropped = union_paths(paths)
    except Exception as e:  # noqa: BLE001 - per-icon failure is a note
        return None, f"union failed: {e}"
    if union is None or union.bounds is None or union.area == 0:
        return None, "union produced empty outlines"
    return union, None


# ---------------------------------------------------------------------------
# Filled variant (+ 2-hole alternates)
# ---------------------------------------------------------------------------

@contextmanager
def _patched(obj, attr, value):
    old = getattr(obj, attr)
    setattr(obj, attr, value)
    try:
        yield
    finally:
        setattr(obj, attr, old)


def _two_hole_surfaces(form):
    """Indices of top-level surfaces with exactly 2 holes."""
    return [i for i, s in enumerate(form["surfaces"])
            if s["depth"] == 0 and len(s["holes"]) == 2]


def _generate_forced_local(fill_mod, outline, forced):
    """Local mirror of the fill generate() with the 2-hole rule forced.

    ONLY used if the fill module has no BRIDGE_WIDE to patch (the
    normal path reuses generate() itself via the patch — see
    generate_forced). The top-level and island handling mirror
    generate() exactly; only the 2-hole branch differs, and the
    FILL_BOTH arm is the wide-bridge branch (union the outer path).
    """
    op_paths = fill_mod.op_paths
    union = None
    decisions = []
    top_level = [s for s in outline["surfaces"] if s["depth"] == 0]
    islands = sorted(
        (s for s in outline["surfaces"] if s["depth"] >= 2),
        key=lambda s: s["depth"])
    surf_index = {id(s): i for i, s in enumerate(outline["surfaces"])}
    for s in top_level:
        si = surf_index[id(s)]
        n = len(s["holes"])
        if n == 0:
            union = op_paths(union, s["ink_path"], pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": 0,
                              "depth": 0, "rule": "KEEP"})
        elif n == 1:
            union = op_paths(union, s["outer_path"], pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": 1,
                              "depth": 0, "rule": "FILL"})
        elif n == 2:
            h1, h2 = s["holes"]
            bw = fill_mod._bridge_width(h1, h2)
            if forced == "FILL_BOTH":
                union = op_paths(union, s["outer_path"],
                                 pathops.PathOp.UNION)
                decisions.append({"surface": si, "n_holes": 2,
                                  "depth": 0, "rule": "FILL_BOTH",
                                  "bridge_width": round(bw, 2),
                                  "forced": True})
            elif forced == "FILL_ONE":
                fi, basis = fill_mod._fill_one_choice(
                    h1, h2, "fill-one-largest")
                kept = h2 if fi == 0 else h1
                filled = h1 if fi == 0 else h2
                region = op_paths(s["outer_path"], kept["path"],
                                  pathops.PathOp.DIFFERENCE)
                union = op_paths(union, region, pathops.PathOp.UNION)
                decisions.append({
                    "surface": si, "n_holes": 2, "depth": 0,
                    "rule": "FILL_ONE", "bridge_width": round(bw, 2),
                    "filled_hole": fi, "basis": basis,
                    "filled_area": round(filled["area"], 2),
                    "kept_area": round(kept["area"], 2),
                    "forced": True})
            else:  # CUT
                chan = fill_mod.cut_channel(h1["poly"], h2["poly"],
                                            s["outer_poly"])
                region = s["outer_path"]
                if chan is not None:
                    region = op_paths(region, chan,
                                      pathops.PathOp.DIFFERENCE)
                union = op_paths(union, region, pathops.PathOp.UNION)
                decisions.append({"surface": si, "n_holes": 2,
                                  "depth": 0, "rule": "CUT",
                                  "bridge_width": round(bw, 2),
                                  "cut": chan is not None,
                                  "forced": True})
        else:
            union = op_paths(union, s["outer_path"], pathops.PathOp.UNION)
            decisions.append({"surface": si, "n_holes": n,
                              "depth": 0, "rule": "MULTI_FILL"})
    for s in islands:
        si = surf_index[id(s)]
        ov = inter_area(s["outer_path"], union)
        frac = ov / max(path_area(s["outer_path"]), 1e-9)
        if frac < 0.2:
            decisions.append({"surface": si,
                              "n_holes": len(s["holes"]),
                              "depth": s["depth"],
                              "rule": "ISLAND_DROPPED",
                              "overlap": round(frac, 3)})
            continue
        union = op_paths(union, s["outer_path"],
                         pathops.PathOp.DIFFERENCE)
        n_dots = 0
        for h in s["holes"]:
            union = op_paths(union, h["path"], pathops.PathOp.UNION)
            n_dots += 1
        decisions.append({"surface": si,
                          "n_holes": len(s["holes"]),
                          "depth": s["depth"],
                          "rule": "ISLAND_HOLE", "dots": n_dots})
    return union, decisions


def generate_forced(fill_mod, form, forced):
    """generate() with the 2-hole decision forced to one alternate.

    Forcing is done by patching the generator's own BRIDGE_WIDE
    threshold for the duration of the call — no new machinery:
      CUT       BRIDGE_WIDE=inf  + baseline (every 2-hole surface
                takes the narrow-bridge CUT arm)
      FILL_ONE  BRIDGE_WIDE=inf  + fill-one-largest
      FILL_BOTH BRIDGE_WIDE=0    + baseline (every 2-hole surface
                takes the wide-bridge arm: union the outer path)
    Returns (union, decisions, mechanism). If the module has no
    BRIDGE_WIDE attribute, falls back to _generate_forced_local.
    """
    if hasattr(fill_mod, "BRIDGE_WIDE"):
        if forced == "CUT":
            with _patched(fill_mod, "BRIDGE_WIDE", float("inf")):
                union, decisions = fill_mod.generate(form, "baseline")
            return union, decisions, "BRIDGE_WIDE=inf + baseline"
        if forced == "FILL_ONE":
            with _patched(fill_mod, "BRIDGE_WIDE", float("inf")):
                union, decisions = fill_mod.generate(
                    form, "fill-one-largest")
            return union, decisions, "BRIDGE_WIDE=inf + fill-one-largest"
        if forced == "FILL_BOTH":
            with _patched(fill_mod, "BRIDGE_WIDE", 0.0):
                union, decisions = fill_mod.generate(form, "baseline")
            return union, decisions, "BRIDGE_WIDE=0 + baseline"
    union, decisions = _generate_forced_local(fill_mod, form, forced)
    return union, decisions, "local 2-hole mirror (no BRIDGE_WIDE)"


def build_filled(form, fill_mod, fill_relpath, want_alternates=True):
    """Draft filled variant from the outline decomposition.

    Default = the generator's current behavior (baseline strategy).
    Where the icon has any top-level 2-hole surface, the CUT /
    FILL_ONE / FILL_BOTH alternates are stored on the variant as
    filled_alternates. Returns (variant_or_None, default_union, notes,
    verify) where verify maps variant keys to XOR areas.
    """
    notes = []
    verify = {}
    try:
        union, decisions = fill_mod.generate(form, "baseline")
    except Exception as e:  # noqa: BLE001 - per-icon failure is a note
        return None, None, [f"filled omitted: generator failed: {e}"], {}
    if union is None or union.bounds is None or union.area == 0:
        return None, None, ["filled omitted: generator returned empty "
                            "outlines"], {}
    master, _stats, _raw, cerr = encode_with_critical(union)
    if master is None:
        return None, None, [f"filled omitted: encoding failed: {_stats} "
                            f"{cerr or ''}"], {}
    if cerr:
        notes.append(f"filled critical values unavailable: {cerr}")
    master["draft"] = True
    master["strategy"] = "baseline"
    master["fill_module"] = fill_relpath
    master["decisions"] = decisions
    x, xnote = verify_master(master, union)
    verify["filled"] = x
    if xnote:
        notes.append(f"filled XOR note: {xnote}")
    two_hole = _two_hole_surfaces(form)
    if want_alternates and two_hole:
        alternates = {}
        for mode in ALTERNATE_MODES:
            try:
                a_union, a_dec, mech = generate_forced(
                    fill_mod, form, mode)
            except Exception as e:  # noqa: BLE001 - per-alt failure
                notes.append(f"filled alternate {mode} failed: {e}")
                continue
            if a_union is None or a_union.bounds is None \
                    or a_union.area == 0:
                notes.append(f"filled alternate {mode}: empty union")
                continue
            a_master, _s, _r, a_cerr = encode_with_critical(a_union)
            if a_master is None:
                notes.append(f"filled alternate {mode}: encoding failed")
                continue
            # Did the forcing actually take on every 2-hole surface?
            rules = {d["surface"]: d["rule"] for d in a_dec
                     if d["surface"] in two_hole}
            expected = mode
            took = all(r == expected for r in rules.values()) \
                and len(rules) == len(two_hole)
            ax, axnote = verify_master(a_master, a_union)
            verify[f"filled_alternates.{mode}"] = ax
            same = union_xor(union, a_union)
            a_master["draft"] = True
            a_master["forced_2hole"] = mode
            a_master["forcing_mechanism"] = mech
            a_master["forcing_took"] = took
            a_master["decisions"] = a_dec
            a_master["same_as_default"] = (
                same is not None and same < XOR_SAME_UNION)
            a_master["xor_vs_default_u2"] = (
                round(same, 3) if same is not None else None)
            if a_cerr:
                notes.append(f"filled alternate {mode}: critical "
                             f"values unavailable: {a_cerr}")
            if axnote:
                notes.append(f"filled alternate {mode} XOR note: {axnote}")
            if not took:
                notes.append(
                    f"filled alternate {mode}: forcing did not take "
                    f"on all 2-hole surfaces (rules seen: {rules})")
            alternates[mode] = a_master
        if alternates:
            master["filled_alternates"] = alternates
    elif want_alternates:
        notes.append("no filled alternates: no 2-hole surface")
    return master, union, notes, verify


# ---------------------------------------------------------------------------
# Duotone variant (draft hole-wash, k1_largest)
# ---------------------------------------------------------------------------

def build_duotone(form, outline_master):
    """Draft duotone coloring by the DUOTONE.md rules.

    Default wash = the largest hole only (k1_largest — the dominant
    mode for multi-hole icons, 308/815). Hole areas come from the
    decomposition; bits are in the same flat-hole order
    encode_model.hole_bits_and_verify / flat_hole_parents uses
    (surface-major, decompose order), verified against the encoded
    master by parent order and per-hole area. Returns
    (coloring_or_None, note).
    """
    holes = form["holes"]
    total = sum(len(s["holes"]) for s in outline_master["surfaces"])
    if total == 0:
        return None, ("duotone omitted: outline has no holes, so "
                      "there is no washable region (DUOTONE.md §1: "
                      "the wash lives in holes)")
    if len(holes) != total:
        return None, (f"duotone omitted: hole-count mismatch between "
                      f"the decomposition ({len(holes)}) and the "
                      f"encoded outline master ({total})")
    parents = flat_hole_parents(outline_master)
    if [h["parent_surface"] for h in holes] != parents:
        return None, ("duotone omitted: flat hole parent order != "
                      "decompose order of the encoded outline master")
    master_areas = []
    for s in outline_master["surfaces"]:
        master_areas.extend(_loop_area(h) for h in s["holes"])
    for i, (h, ma) in enumerate(zip(holes, master_areas)):
        if abs(h["area"] - ma) > max(0.5, 0.05 * h["area"]):
            return None, (f"duotone omitted: hole {i} area mismatch "
                          f"(decomposition {h['area']:.2f}u^2 vs "
                          f"master {ma:.2f}u^2) — flat-hole order "
                          f"cannot be trusted")
    largest = max(range(len(holes)), key=lambda i: holes[i]["area"])
    bits = [i == largest for i in range(len(holes))]
    coloring = {
        "base": "outline",
        "mode": "hole-wash",
        "wash_class": "k1_largest",
        "best_rule": "largest_void",
        "holes": bits,
        "wash_geometry": None,
        "draft": True,
    }
    h = holes[largest]
    note = (f"duotone: k1_largest — washed hole {largest} "
            f"(surface {h['parent_surface']}, hole {h['hole_index']}, "
            f"{h['area']:.1f}u^2 of {len(holes)} holes)")
    if len(holes) == 1:
        note += " (single-hole icon: the largest hole is the only hole)"
    return coloring, note


# ---------------------------------------------------------------------------
# Size masters (compensated-collapse derivation)
# ---------------------------------------------------------------------------

_weight_comp_mod = None


def _compensated_delta(union):
    """The 16px compensation delta for a union.

    Uses generated/weight_comp.py (the empirical derivation) when it is
    importable. Otherwise uses the structural prediction from
    src/critical.py (delta_predicted_u, the same value model_critical
    stores), which TOPOLOGY.md reports within 0.02u of the empirical
    delta on 96.8% of Lucide. The binder names which method was used.
    """
    global _weight_comp_mod
    if _weight_comp_mod is None:
        try:
            import weight_comp
        except Exception:  # noqa: BLE001 - missing module or its data dirs
            # generated/weight_comp.py reads generated/icons at import
            # time; without that data it cannot load.
            weight_comp = False
        _weight_comp_mod = weight_comp
    if _weight_comp_mod:
        return _weight_comp_mod.compensated_delta(union)
    model, raw, err = model_critical(union)
    if err or model is None:
        raise RuntimeError(f"structural prediction unavailable: {err}")
    return {"delta_applied": model["delta_predicted_u"],
            "binder": "structural prediction (src/critical.py "
                      "delta_predicted_u; generated/weight_comp.py "
                      "not present)"}


def build_size_master(union24, raw24, target):
    """Draft size-optimized master for render size `target` (16/12).

    Thin path-level recipe, from the 24px master union:
      1. Collapse details that die at the target size (death width
         below 24/S - 0.04u, the probe's margin convention): dead
         hole contours and dead island surfaces are removed with
         src/critical.py remove_contours. Gap/notch deaths cannot be
         removed by contour deletion — they are recorded, not
         collapsed (a gap closes by compensation instead).
      2. compensated_delta (generated/weight_comp.py) gives the safe
         outward offset delta; offset_path (src/convert.py) thickens
         the collapsed union by it.
      3. A target-size visibility cap (R5 generalized to size S:
         delta <= (w - (24/S - 0.04))/2 over surviving holes/gaps)
         trims the 16px-derived delta, because compensated_delta is
         a 16px derivation and reusing it raw at 12px can kill
         features that survive at 12px uncompensated.
      4. Post-check: if the offset union has MORE deaths at the
         target size than the collapsed union, fall back to the
         uncompensated collapse-only master.

    Returns (variant_or_None, note, verify_xor). The variant carries
    target_size_px, delta_applied, collapsed, varies (False when
    neither collapse nor offset changed anything — the master is then
    geometrically identical to the outline master).
    """
    deaths_key = f"deaths_at_{target}px"
    threshold = GRID / target - DEATH_MARGIN_U
    collapsed = []
    uncollapsed = []
    drop = set()
    surfaces, problems = decompose(union24)
    if problems:
        note0 = (f"outline-{target}: decomposition problems "
                 f"({'; '.join(problems)}); no collapse attempted")
        surfaces = None
    else:
        note0 = None
        dying = [ev for ev in raw24.get("opsz_schedule") or []
                 if ev["width_u"] < threshold]
        collapsed_surfaces = set()
        for ev in dying:
            if ev["kind"] == "hole":
                ci = surfaces[ev["surface"]]["holes"][ev["hole"]]
                if ci not in drop:
                    drop.add(ci)
                    collapsed.append({
                        "kind": "hole", "surface": ev["surface"],
                        "hole": ev["hole"], "width_u": ev["width_u"],
                        "death_size_px": ev["size_px"],
                        "action": "removed hole contour"})
            elif ev["kind"] == "island":
                s = surfaces[ev["surface"]]
                drop.add(s["outer"])
                drop.update(s["holes"])
                collapsed_surfaces.add(ev["surface"])
                collapsed.append({
                    "kind": "island", "surface": ev["surface"],
                    "width_u": ev["width_u"],
                    "death_size_px": ev["size_px"],
                    "action": "removed island outer + its holes"})
        for ev in dying:
            if ev["kind"] in ("hole", "island"):
                continue
            involved = ev.get("surfaces") or (
                [ev["surface"]] if "surface" in ev else [])
            moot = any(s in collapsed_surfaces for s in involved)
            uncollapsed.append({
                "kind": ev["kind"],
                "surfaces": ev.get("surfaces"),
                "surface": ev.get("surface"),
                "width_u": ev["width_u"],
                "death_size_px": ev["size_px"],
                "moot": moot,
                "action": ("moot: involves a collapsed island, so the "
                           "gap is gone with it" if moot else
                           "not-collapsible-by-contour-removal "
                           "(gap/notch deaths close by "
                           "compensation, not deletion)")})
    collapsed_union = union24
    if drop:
        cand = remove_contours(union24, drop)
        if cand is not None and cand.bounds is not None \
                and cand.area != 0:
            collapsed_union = cand
        else:
            collapsed = []
            drop = set()
            note0 = (note0 or "") + (f"outline-{target}: collapse "
                                     f"would empty the icon; kept all "
                                     f"details. ")
    # Critical values of the collapsed union (target-size cap input).
    if drop:
        craw = critical_values(collapsed_union)
        if "error" in craw:
            craw = raw24
    else:
        craw = raw24
    try:
        comp = _compensated_delta(collapsed_union)
        delta16 = comp["delta_applied"]
        binder = comp["binder"]
    except Exception as e:  # noqa: BLE001 - compensation is optional
        delta16, binder = 0.0, f"compensated_delta failed: {e}"
    # Target-size visibility cap (R5 at size S).
    vis_caps = []
    for h in craw.get("holes") or []:
        if h["width_u"] >= threshold:
            vis_caps.append((h["width_u"] - threshold) / 2)
    for g in craw.get("gaps") or []:
        if g["width_u"] >= threshold:
            vis_caps.append((g["width_u"] - threshold) / 2)
    cap_s = min(vis_caps) if vis_caps else None
    delta = delta16
    cap_note = None
    if cap_s is not None and cap_s < delta:
        delta = max(0.0, round(cap_s, 2))
        cap_note = (f"target-size vis cap {cap_s:.3f}u applied "
                    f"(16px delta was {delta16})")
    if delta < MIN_DELTA:
        delta = 0.0
    method = "compensated-collapse"
    sized = collapsed_union
    if delta > 0:
        try:
            off = offset_path(collapsed_union, delta)
        except Exception:  # noqa: BLE001 - offset failure is a fallback
            off = None
        if off is None or off.bounds is None or off.area == 0:
            method = "collapse-only (offset failed)"
            delta = 0.0
            sized = collapsed_union
        else:
            sized = off
    master, _stats, sraw, cerr = encode_with_critical(sized)
    if master is None:
        if delta > 0:
            # Retry uncompensated before giving up.
            master, _stats, sraw, cerr = encode_with_critical(
                collapsed_union)
            method = "collapse-only (compensated encode failed)"
            delta = 0.0
            sized = collapsed_union
        if master is None:
            return None, (f"outline-{target} omitted: encoding "
                          f"failed"), None
    # Post-check: the offset must not introduce deaths at the target.
    if sraw is not None and deaths_key in sraw \
            and deaths_key in craw and delta > 0:
        base_n = sum(craw[deaths_key].values())
        sized_n = sum(sraw[deaths_key].values())
        if sized_n > base_n:
            master2, _s2, sraw2, cerr2 = encode_with_critical(
                collapsed_union)
            if master2 is not None:
                master, sraw, cerr = master2, sraw2, cerr2
                method = ("collapse-only (offset introduced "
                          f"{sized_n - base_n} extra death(s) at "
                          f"{target}px)")
                delta = 0.0
                sized = collapsed_union
    master["draft"] = True
    master["target_size_px"] = target
    master["delta_applied"] = delta
    master["delta_16px"] = delta16
    master["delta_binder"] = binder
    master["collapsed"] = collapsed
    master["uncollapsed_deaths"] = uncollapsed
    master["varies"] = bool(drop) or delta > 0
    master["derivation"] = method
    master["delta_basis_note"] = (
        "compensated_delta is the 16px derivation; reused at 12px "
        "with a target-size visibility cap (R5 at S). No "
        "size-parameterized compensation exists in weight_comp.py.")
    if cerr:
        master["critical_error"] = cerr
    x, xnote = verify_master(master, sized)
    parts = [f"outline-{target}: {method}, delta={delta} "
             f"(16px delta {delta16}, binder {binder})"]
    if cap_note:
        parts.append(cap_note)
    if collapsed:
        parts.append(f"collapsed {len(collapsed)} detail(s): " +
                     ", ".join(f"{c['kind']} s{c.get('surface')}"
                               + (f"h{c['hole']}" if "hole" in c
                                  else "")
                               for c in collapsed))
    if uncollapsed:
        live = [u for u in uncollapsed if not u.get("moot")]
        moot = [u for u in uncollapsed if u.get("moot")]
        if live:
            parts.append(f"{len(live)} death(s) not collapsible "
                         f"by contour removal: " +
                         ", ".join(u["kind"] for u in live))
        if moot:
            parts.append(f"{len(moot)} death(s) moot (involved a "
                         f"collapsed island): " +
                         ", ".join(u["kind"] for u in moot))
    if not master["varies"]:
        parts.append("varies=false: no collapse and delta=0, "
                     "geometrically identical to the outline master")
    if note0:
        parts.append(note0)
    if xnote:
        parts.append(f"XOR note: {xnote}")
    return master, "; ".join(parts), x


# ---------------------------------------------------------------------------
# Per-icon authoring
# ---------------------------------------------------------------------------

def author_icon(name, svg_text, fill_mod, fill_relpath,
                want_filled=True, want_duotone=True, want_sizes=True,
                want_alternates=True):
    """Author one icon: outline master + draft variants.

    Returns (icon_dict_or_None, report) where report carries the
    per-variant XOR verification, notes, and failure reason.
    """
    report = {"name": name, "ok": False, "failure": None,
              "variants": [], "xor": {}, "notes": []}
    union, err = svg_to_union(svg_text)
    if err:
        report["failure"] = f"outline: {err}"
        return None, report
    form = decompose_form(svg_text)
    if not form["ok"]:
        report["notes"].append(
            f"filled/duotone unavailable: decomposition failed: "
            f"{form['failure']}")
        form = None
    master, _stats, raw, cerr = encode_with_critical(union)
    if master is None:
        report["failure"] = f"outline: encoding failed"
        return None, report
    if cerr:
        report["notes"].append(
            f"outline critical values unavailable: {cerr}")
    variants = {"outline": master}
    report["variants"].append("outline")
    x, xnote = verify_master(master, union)
    report["xor"]["outline"] = x
    if xnote:
        report["notes"].append(f"outline XOR note: {xnote}")
    if want_filled and form is not None:
        filled, _fu, fnotes, fverify = build_filled(
            form, fill_mod, fill_relpath, want_alternates)
        report["notes"].extend(fnotes)
        report["xor"].update(fverify)
        if filled is not None:
            variants["filled"] = filled
            report["variants"].append("filled")
            if "filled_alternates" in filled:
                report["variants"].append(
                    "filled_alternates:" +
                    ",".join(sorted(filled["filled_alternates"])))
    if want_duotone and form is not None:
        coloring, dnote = build_duotone(form, master)
        report["notes"].append(dnote)
        if coloring is not None:
            variants["duotone"] = coloring
            report["variants"].append("duotone")
    if want_sizes and raw is not None:
        for target in SIZE_TARGETS:
            sm, snote, sx = build_size_master(union, raw, target)
            report["notes"].append(snote)
            if sm is not None:
                variants[f"outline-{target}"] = sm
                report["variants"].append(f"outline-{target}")
                report["xor"][f"outline-{target}"] = sx
    elif want_sizes:
        report["notes"].append(
            "size masters omitted: no outline critical values")
    icon = {"variants": variants}
    if report["notes"]:
        icon["notes"] = list(report["notes"])
    report["ok"] = True
    return icon, report


# ---------------------------------------------------------------------------
# Recombiner: new icons from existing art
# ---------------------------------------------------------------------------

def donor_surface(donor, surface_index):
    """One donor surface as a pathops path (+ its bbox).

    The part is the surface's INK path (outer loop + hole loops),
    taken from the donor's outline decomposition — i.e. a filled
    outline of the donor's stroked art, not the donor's strokes.
    """
    path = os.path.join(LUCIDE_DIR, donor + ".svg")
    with open(path) as f:
        form = decompose_form(f.read())
    if not form["ok"]:
        raise ValueError(f"donor {donor}: {form['failure']}")
    s = form["surfaces"][surface_index]
    return s["ink_path"], s["bbox"]


def fit_part(ink_path, bbox, target_box):
    """Uniform-scale a donor part into a target box, centered.

    Returns (transformed_path, scale, translate). The scale is
    uniform (no distortion); the part is centered in the box.
    """
    bw = bbox[2] - bbox[0]
    bh = bbox[3] - bbox[1]
    tw = target_box[2] - target_box[0]
    th = target_box[3] - target_box[1]
    s = min(tw / bw, th / bh)
    nw, nh = bw * s, bh * s
    tx = target_box[0] + (tw - nw) / 2 - bbox[0] * s
    ty = target_box[1] + (th - nh) / 2 - bbox[1] * s
    return ink_path.transform(s, 0, 0, s, tx, ty), s, (tx, ty)


def compose_svg(part_paths):
    """Filled-path SVG for a list of composed part paths.

    The root carries the standard Lucide stroke attributes (so the
    style-profile check applies); the parts are fill shapes, which
    convert_svg routes through the fill path — the composed union
    round-trips through convert + union. Each part path carries an
    explicit stroke="none": without it the part inherits the root
    stroke, convert_svg classifies it as a "both" shape and expands
    a 2u stroke around every contour — fattening the parts, merging
    neighbours, and filling small holes.
    """
    els = []
    for p in part_paths:
        els.append(f'  <path d="{pathops_to_d(p)}" '
                   f'fill="currentColor" stroke="none" />')
    return SVG_ROOT_ATTRS + "\n" + "\n".join(els) + "\n</svg>"


# Donor-part compositions. Boxes are placement targets on the 24-grid;
# each part is uniformly scaled to fit its box, centered. Layouts were
# tuned so the parts stay separate surfaces with >= ~1.5u clearance
# and pass the verifier (weight-full + opsz-clean at 16px); every
# layout is re-verified per icon at build time (see build_recombined).
# The binding constraint is the 16px island floor: a part smaller than
# 50% of the ink survives 16px only if its ink width stays >= 1.46u,
# i.e. scale >= 1.46 / ink_width (star 0.565, moon 0.562, heart 0.668,
# key 0.586 ink / 0.652 small-hole, sun disc/ray 0.73, cloud 0.664).
# Small parts are therefore taken from donors that are ALREADY small
# (sparkles' 6x6 sparkles at scale 1.0 keep their full 2u band).
# Boxes sit 1.2u inside the grid edge: 1.0u-exact padding trips the
# profile padding check through float error in the round-trip.
# Dropped: "key-heart" — key (small-hole floor 0.652) + heart (ink
# floor 0.668) cannot both clear their floors inside 24u with >= 1.5u
# clearance; the best diagonal attempt measured min_gap 0.067u.
RECOMBINED_SPECS = [
    {"name": "night-star",
     "parts": [
         {"donor": "moon", "surface": 0,
          "box": [1.2, 5.5, 14.2, 18.5]},
         {"donor": "sparkles", "surface": 2,
          "box": [16.0, 2.0, 22.0, 8.0]},
     ]},
    {"name": "heart-sparkle",
     "parts": [
         {"donor": "heart", "surface": 0,
          "box": [4.3, 1.2, 19.7, 14.6]},
         {"donor": "sparkles", "surface": 1,
          "box": [16.0, 16.2, 22.0, 22.2]},
     ]},
    {"name": "sun-cloud",
     "parts": [
         {"donor": "cloud", "surface": 0,
          "box": [1.0, 11.0, 23.0, 21.5]},
         {"donor": "sun", "surface": 0,
          "box": [2.0, 1.0, 10.0, 9.0]},
         {"donor": "sun", "surface": 1,
          "box": [11.5, 2.5, 15.0, 5.0]},
     ]},
]


def build_recombined(fill_mod, fill_relpath, specs=RECOMBINED_SPECS,
                     want_sizes=True):
    """Build the recombined demo icons. Returns (icons, reports).

    Each icon is verified with the themeability checks as verifier:
      * style-profile check (generated/generate.py check_profile)
      * weight-full: outline critical delta_max_u >= 0.5u (the
        full-compensation headroom — the icon tolerates the full
        0.5u weight-compensation offset without a topology change)
      * opsz-clean: no deaths at 16px per critical_values
        (deaths_at_16px all zero)
    Verification results are stored on the icon as "verification".
    """
    from generate import check_padding, check_profile
    profile = json.load(open(os.path.join(GEN_DIR, "style-profile.json")))
    icons = {}
    reports = []
    for spec in specs:
        name = spec["name"]
        rep = {"name": name, "ok": False, "failure": None,
               "variants": [], "xor": {}, "notes": [],
               "verification": {}}
        part_paths = []
        part_notes = []
        try:
            for part in spec["parts"]:
                ink, bbox = donor_surface(part["donor"],
                                          part["surface"])
                tp, scale, (tx, ty) = fit_part(ink, bbox, part["box"])
                part_paths.append(tp)
                part_notes.append(
                    f"{part['donor']} surface {part['surface']} "
                    f"-> box {part['box']} (scale {scale:.3f})")
        except Exception as e:  # noqa: BLE001 - per-icon failure
            rep["failure"] = f"composition failed: {e}"
            reports.append(rep)
            continue
        svg_text = compose_svg(part_paths)
        # Separation check on the composed union: the parts must stay
        # separate surfaces (a merge means the layout collides).
        union, uerr = svg_to_union(svg_text)
        if uerr:
            rep["failure"] = f"composed union failed: {uerr}"
            reports.append(rep)
            continue
        surfaces, problems = decompose(union)
        rep["verification"]["parts_placed"] = len(part_paths)
        rep["verification"]["surfaces_in_union"] = (
            len(surfaces) if not problems else None)
        rep["verification"]["parts_separate"] = (
            not problems and len(surfaces) == len(part_paths))
        if problems:
            rep["notes"].append(
                "composed union decomposition problems: " +
                "; ".join(problems))
        elif len(surfaces) != len(part_paths):
            rep["notes"].append(
                f"WARNING: {len(part_paths)} parts composed into "
                f"{len(surfaces)} surfaces — parts merged or split; "
                f"the layout collides")
        icon, arep = author_icon(
            name, svg_text, fill_mod, fill_relpath,
            want_sizes=want_sizes)
        rep["variants"] = arep["variants"]
        rep["xor"] = arep["xor"]
        rep["notes"].extend(arep["notes"])
        if icon is None:
            rep["failure"] = arep["failure"]
            reports.append(rep)
            continue
        # Themeability checks as verifier.
        violations = check_profile(svg_text, profile)
        pads, bad_pads = check_padding(svg_text)
        crit = icon["variants"]["outline"].get("critical") or {}
        dmax = crit.get("delta_max_u")
        # deaths at 16px need the raw critical dict: recompute the
        # counts from the stored death schedule (width < 24/16-0.04).
        deaths16 = 0
        for ev in crit.get("deaths") or []:
            if ev["width_u"] < GRID / 16 - DEATH_MARGIN_U:
                deaths16 += 1
        ver = rep["verification"]
        ver["profile_violations"] = violations
        ver["padding"] = {k: round(v, 2) for k, v in pads.items()}
        ver["padding_failures"] = bad_pads
        ver["weight_full_definition"] = (
            "outline critical delta_max_u >= 0.5u (the icon tolerates "
            "the full 0.5u weight-compensation offset without a "
            "topology change)")
        ver["delta_max_u"] = dmax
        ver["weight_full"] = dmax is not None and dmax >= 0.5
        ver["opsz_clean_definition"] = (
            "no deaths at 16px per critical_values (every feature "
            "width >= 24/16 - 0.04u)")
        ver["deaths_at_16px"] = deaths16
        ver["opsz_clean_16px"] = deaths16 == 0
        ver["parts"] = part_notes
        icon["verification"] = ver
        icon["notes"] = (icon.get("notes", []) +
                         [f"recombined from: {'; '.join(part_notes)}"])
        icons[name] = icon
        rep["ok"] = True
        reports.append(rep)
    return icons, reports


# ---------------------------------------------------------------------------
# Model writing (write_model pattern from topology/encode_model.py)
# ---------------------------------------------------------------------------

def write_model_json_js(json_path, js_key, model):
    """Write the compact .json and the .js wrapper (generated FROM the
    .json file, so the two cannot drift). The .js registers on the
    shared registry (window.TOPO_MODELS.<key>) plus the bare
    window.<KEY>_MODEL alias. Returns (json_path, js_path).
    """
    if not re.match(r"^[A-Za-z_$][A-Za-z0-9_$]*$", js_key):
        raise ValueError(f"js key {js_key!r} is not a valid JS identifier")
    parent = os.path.dirname(os.path.abspath(json_path))
    os.makedirs(parent, exist_ok=True)
    with open(json_path, "w") as f:
        json.dump(model, f, separators=(",", ":"))
    with open(json_path) as f:
        json_text = f.read()
    js_path = (json_path[:-5] + ".js" if json_path.endswith(".json")
               else json_path + ".js")
    header = (
        f"// Topological icon model: {js_key} — generated wrapper\n"
        f"// around {os.path.basename(json_path)} for file:// demos.\n"
        "// Generated by topology/author.py; do not hand-edit.\n"
    )
    with open(js_path, "w") as f:
        f.write(header)
        f.write("window.TOPO_MODELS = window.TOPO_MODELS || {};\n")
        f.write(f"window.TOPO_MODELS.{js_key} = {json_text};\n")
        f.write(f"window.{js_key.upper()}_MODEL = "
                f"window.TOPO_MODELS.{js_key};\n")
    return json_path, js_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _collect_inputs(args):
    """(name, svg_text, source) triples from --svg/--dir/--names."""
    inputs = []
    seen = set()
    for path in args.svg or []:
        name = args.name or os.path.splitext(
            os.path.basename(path))[0]
        if len(args.svg or []) > 1 and args.name:
            raise ValueError("--name only applies with a single --svg")
        with open(path) as f:
            inputs.append((name, f.read(), path))
        seen.add(name)
    if args.dir:
        for fn in sorted(os.listdir(args.dir)):
            if not fn.endswith(".svg"):
                continue
            name = fn[:-4]
            if name in seen:
                continue
            with open(os.path.join(args.dir, fn)) as f:
                inputs.append((name, f.read(),
                               os.path.join(args.dir, fn)))
            seen.add(name)
    for name in args.names or []:
        if name in seen:
            continue
        path = os.path.join(args.lucide_dir, name + ".svg")
        with open(path) as f:
            inputs.append((name, f.read(), path))
        seen.add(name)
    return inputs


def _print_report(rep):
    status = "OK " if rep["ok"] else "FAIL"
    print(f"  [{status}] {rep['name']}: "
          f"{', '.join(rep['variants']) or '(no variants)'}")
    if rep["failure"]:
        print(f"         failure: {rep['failure']}")
    for k, v in sorted(rep["xor"].items()):
        print(f"         XOR {k}: "
              f"{v:.3f}u^2" if v is not None else f"         XOR {k}: n/a")
    for n in rep["notes"]:
        print(f"         - {n}")
    ver = rep.get("verification") or {}
    if ver:
        print(f"         verify: parts_separate={ver.get('parts_separate')} "
              f"weight_full={ver.get('weight_full')} "
              f"(delta_max_u={ver.get('delta_max_u')}) "
              f"opsz_clean_16px={ver.get('opsz_clean_16px')} "
              f"(deaths={ver.get('deaths_at_16px')})")
        if ver.get("profile_violations"):
            print(f"         profile violations: "
                  f"{ver['profile_violations']}")
        if ver.get("padding_failures"):
            print(f"         padding failures: {ver['padding_failures']}")


def main():
    ap = argparse.ArgumentParser(
        description="Author topo-icon-model JSON from SVG input.")
    ap.add_argument("--svg", action="append", default=[],
                    help="SVG file to author (repeatable)")
    ap.add_argument("--name", default=None,
                    help="icon name for a single --svg (default: stem)")
    ap.add_argument("--dir", default=None,
                    help="directory of SVGs to author (name = stem)")
    ap.add_argument("--names", nargs="*", default=[],
                    help="Lucide icon names (from --lucide-dir)")
    ap.add_argument("--lucide-dir", default=LUCIDE_DIR,
                    help="Lucide outline SVG directory")
    ap.add_argument("--out", default=None,
                    help="output model JSON path (+ sibling .js)")
    ap.add_argument("--js-key", default="authored",
                    help="window.TOPO_MODELS key for --out (default: "
                    "authored)")
    ap.add_argument("--recombined-out", default=None,
                    help="output model JSON path for the recombined "
                    "demo icons (+ sibling .js)")
    ap.add_argument("--recombined-js-key", default="recombined",
                    help="window.TOPO_MODELS key for --recombined-out")
    ap.add_argument("--no-filled", action="store_true")
    ap.add_argument("--no-duotone", action="store_true")
    ap.add_argument("--no-sizes", action="store_true")
    ap.add_argument("--no-alternates", action="store_true")
    args = ap.parse_args()
    if not args.out and not args.recombined_out:
        ap.error("nothing to do: pass --out and/or --recombined-out")
    inputs = _collect_inputs(args)
    if args.out and not inputs:
        ap.error("--out given but no input icons "
                 "(--svg, --dir, or --names)")
    t0 = time.time()
    fill_mod, fill_relpath, fill_log = load_fill_module()
    print("fill generator: " + fill_relpath)
    for line in fill_log:
        print("  " + line)
    ok = True
    if args.out:
        icons = {}
        reports = []
        for name, svg_text, source in inputs:
            print(f"authoring {name} ({source}) ...")
            icon, rep = author_icon(
                name, svg_text, fill_mod, fill_relpath,
                want_filled=not args.no_filled,
                want_duotone=not args.no_duotone,
                want_sizes=not args.no_sizes,
                want_alternates=not args.no_alternates)
            _print_report(rep)
            reports.append(rep)
            if icon is not None:
                icons[name] = icon
        if not icons:
            print("no icons authored; not writing a model")
            ok = False
        else:
            model = {
                "format": "topo-icon-model", "version": 1, "grid": 24,
                "sources": {
                    "outline": "author input SVG (demo: "
                               "lucide-static 1.77.0)",
                    "filled": f"generated in-memory by {fill_relpath} "
                              "(baseline strategy)",
                    "duotone": "k1_largest hole-wash (author draft)",
                    "sizes": "compensated-collapse derivation "
                             "(author draft)",
                },
                "generator": "topology/author.py",
                "fill_module": fill_relpath,
                "icons": {n: icons[n] for n in sorted(icons)},
            }
            jp, sp = write_model_json_js(args.out, args.js_key, model)
            print(f"wrote {jp} ({os.path.getsize(jp)} bytes) and "
                  f"{sp} ({os.path.getsize(sp)} bytes)")
    if args.recombined_out:
        print("building recombined icons ...")
        icons, reports = build_recombined(
            fill_mod, fill_relpath, want_sizes=not args.no_sizes)
        for rep in reports:
            _print_report(rep)
        if not icons:
            print("no recombined icons built; not writing a model")
            ok = False
        else:
            model = {
                "format": "topo-icon-model", "version": 1, "grid": 24,
                "sources": {
                    "outline": "recombined from lucide-static 1.77.0 "
                               "donor surfaces",
                    "filled": f"generated in-memory by {fill_relpath} "
                              "(baseline strategy)",
                    "duotone": "k1_largest hole-wash (author draft)",
                    "sizes": "compensated-collapse derivation "
                             "(author draft)",
                },
                "generator": "topology/author.py (recombiner)",
                "fill_module": fill_relpath,
                "icons": {n: icons[n] for n in sorted(icons)},
            }
            jp, sp = write_model_json_js(args.recombined_out,
                                         args.recombined_js_key, model)
            print(f"wrote {jp} ({os.path.getsize(jp)} bytes) and "
                  f"{sp} ({os.path.getsize(sp)} bytes)")
    print(f"done in {time.time() - t0:.1f}s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
