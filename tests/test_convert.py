"""Converter tests: run with `python3 -m unittest discover tests`."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from build_font import union_paths  # noqa: E402
from classify import classify_file  # noqa: E402
from convert import convert_svg  # noqa: E402

RING = ('<path fill-rule="evenodd" d="M4 4H20V20H4Z M7 7V17H17V7Z" '
        'fill="black"/>')
PLAIN = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
         'viewBox="0 0 24 24" fill="none">' + RING + '</svg>')
# The shape of a Figma export: paths in a clipped group, clip rect in <defs>.
FIGMA = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
         'viewBox="0 0 24 24" fill="none"><g clip-path="url(#c)">' + RING +
         '</g><defs><clipPath id="c"><rect width="24" height="24" '
         'fill="white"/></clipPath></defs></svg>')


def ink_area(svg):
    conv = convert_svg(svg)
    union, _ = union_paths(conv["paths"])
    return abs(union.area), conv


class ClipDefsTest(unittest.TestCase):
    def test_clip_rect_is_not_ink(self):
        plain, _ = ink_area(PLAIN)
        figma, conv = ink_area(FIGMA)
        self.assertAlmostEqual(plain, 256 - 100, delta=0.5)
        self.assertAlmostEqual(figma, plain, delta=0.01)
        self.assertTrue(any("clip-path" in w for w in conv["warnings"]))

    def test_plain_svg_has_no_clip_warning(self):
        _, conv = ink_area(PLAIN)
        self.assertEqual(conv["warnings"], [])

    def test_classify_skips_defs(self):
        path = os.path.join(os.path.dirname(__file__), "_figma.svg")
        with open(path, "w") as f:
            f.write(FIGMA)
        try:
            rec = classify_file(path)
        finally:
            os.remove(path)
        self.assertEqual(rec["total"], 1)
        self.assertEqual(rec["tags"], {"path": 1})


if __name__ == "__main__":
    unittest.main()


class RoundStrokeTest(unittest.TestCase):
    """A stroked circle (the Lucide camera lens: r 3, stroke 2) converts to round outlines."""

    def radial_error(self, path, cx, cy):
        import math, re
        from convert import _pathops_to_d
        worst = 0.0
        for sub in re.split(r"(?=M)", _pathops_to_d(path)):
            toks = re.findall(r"[A-Za-z]|-?\d*\.?\d+(?:e-?\d+)?", sub)
            pts, cur, cmd, i = [], None, None, 0
            while i < len(toks):
                if toks[i].isalpha():
                    cmd = toks[i]; i += 1
                    if cmd in "Zz":
                        continue
                n = [float(x) for x in toks[i:i + (4 if cmd == "Q" else 2)]]
                if cmd == "Q":
                    a, end = (n[0], n[1]), (n[2], n[3])
                    for k in range(1, 9):
                        t = k / 8; u = 1 - t
                        pts.append((u * u * cur[0] + 2 * u * t * a[0] + t * t * end[0],
                                    u * u * cur[1] + 2 * u * t * a[1] + t * t * end[1]))
                    cur, i = end, i + 4
                else:
                    cur, i = (n[0], n[1]), i + 2
                    pts.append(cur)
            if len(pts) < 4:
                continue
            rs = [math.hypot(x - cx, y - cy) for x, y in pts]
            r = sum(rs) / len(rs)
            worst = max(worst, max(abs(x - r) for x in rs) / r)
        return worst

    def test_small_stroked_circle_is_round(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
               'stroke="currentColor" stroke-width="2"><circle cx="12" cy="13" r="3"/></svg>')
        conv = convert_svg(svg)
        self.assertEqual(len(conv["paths"]), 1)
        # was 3.2% (4 quadratic pieces per circle) before STROKE_PRECISION_SCALE
        self.assertLess(self.radial_error(conv["paths"][0], 12, 13), 0.005)
        for sw, (r_in, r_out) in ((1.5, (2.25, 3.75)), (2.5, (1.75, 4.25))):
            conv = convert_svg(svg, stroke_width=sw)
            b = conv["paths"][0].bounds
            self.assertAlmostEqual(b[2] - b[0], 2 * r_out, delta=0.02)
