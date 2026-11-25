"""author.py size masters: run with `python3 -m unittest discover tests`."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "topology"))

import author  # noqa: E402

# A plain stroked ring with a wide hole: nothing dies at 16px, so the
# 16px master should thicken.
RING = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><circle cx="12" cy="12" r="8"/></svg>')


class SizeMasterTest(unittest.TestCase):
    def test_size_master_thickens_without_weight_comp(self):
        author._weight_comp_mod = None
        icon, report = author.author_icon(
            "ring", RING, None, None, want_filled=False, want_duotone=False)
        self.assertTrue(report["ok"], report)
        m16 = icon["variants"]["outline-16"]
        self.assertTrue(m16["varies"], icon.get("notes"))
        self.assertGreater(m16["delta_applied"], 0)
        notes = " ".join(icon.get("notes", []))
        if author._weight_comp_mod is False:
            self.assertIn("structural prediction", notes)
            self.assertNotIn("No module named", notes)


if __name__ == "__main__":
    unittest.main()
