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
