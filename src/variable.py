#!/usr/bin/env python3
"""Variable-font support: master compatibility checks + varLib build.

A variable axis is only possible where the masters are point-compatible:
same number of contours, same number of points per contour, same
on/off-curve flags. Incompatible glyphs are frozen at the default master
(their non-default outlines are replaced with the default outline, so
their variation deltas are zero).
"""
import os

from fontTools.designspaceLib import (AxisDescriptor, DesignSpaceDocument,
                                      SourceDescriptor)


def glyphs_compatible(g1, g2):
    """True if two TTGlyphs can interpolate (same structure)."""
    if g1.numberOfContours != g2.numberOfContours:
        return False
    if list(g1.endPtsOfContours) != list(g2.endPtsOfContours):
        return False
    if list(g1.flags) != list(g2.flags):
        return False
    return True


def compat_report(default_glyphs, other_glyphs):
    """Per-glyph compat of other_glyphs vs default_glyphs.

    Returns (compatible_names, incompatible_names).
    """
    compatible, incompatible = [], []
    for name, g in default_glyphs.items():
        other = other_glyphs.get(name)
        if other is None:
            incompatible.append(name)
        elif glyphs_compatible(g, other):
            compatible.append(name)
        else:
            incompatible.append(name)
    return compatible, incompatible


def build_variable_font(family_name, masters, codepoints, out_dir,
                        axis_tag="wght", axis_name="Weight",
                        axis_min=300, axis_max=700, axis_default=400):
    """Build a variable TTF from masters.

    masters: list of (location_value, style_name, {glyph_name: TTGlyph})
    with the default master included. Incompatible glyphs are frozen at
    the default master's outline in the non-default masters.

    Returns (varfont_path, stats dict).
    """
    from build_font import build_font_from_glyphs, save_woff2

    default = None
    for loc, _style, glyphs in masters:
        if loc == axis_default:
            default = glyphs
            break
    if default is None:
        raise ValueError("masters must include the default location")

    os.makedirs(out_dir, exist_ok=True)
    ds = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.tag = axis_tag
    axis.name = axis_name
    axis.minimum = axis_min
    axis.maximum = axis_max
    axis.default = axis_default
    ds.addAxis(axis)

    frozen = {}
    master_paths = []
    for loc, style, glyphs in masters:
        frozen_here = []
        if loc != axis_default:
            frozen_glyphs = {}
            for name, g in glyphs.items():
                if name in default and not glyphs_compatible(default[name], g):
                    frozen_glyphs[name] = default[name]
                    frozen_here.append(name)
                else:
                    frozen_glyphs[name] = g
            glyphs = frozen_glyphs
            frozen[style] = frozen_here
        path = os.path.join(out_dir, f"{family_name}-{style}.ttf")
        build_font_from_glyphs(family_name, glyphs, codepoints, path, style)
        master_paths.append(path)
        src = SourceDescriptor()
        src.name = style
        src.path = path
        src.familyName = family_name
        src.styleName = style
        src.location = {axis_name: loc}
        if loc == axis_default:
            src.copyFeatures = True
        ds.addSource(src)

    ds_path = os.path.join(out_dir, f"{family_name}.designspace")
    ds.write(ds_path)

    from fontTools import varLib
    var_path = os.path.join(out_dir, f"{family_name}-Variable.ttf")
    # varLib.build RETURNS (variable font, model, master paths); it does
    # not take an output path.
    varfont = varLib.build(ds)[0]
    varfont.save(var_path)
    save_woff2(var_path, os.path.join(out_dir, f"{family_name}-Variable.woff2"))
    stats = {
        "glyphs": len(default),
        "frozen": {k: len(v) for k, v in frozen.items()},
        "frozen_names": frozen,
        "masters": master_paths,
        "designspace": ds_path,
        "var_ttf": var_path,
    }
    return var_path, stats
