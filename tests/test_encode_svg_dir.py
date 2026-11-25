"""encode_v3 --svg-dir: run with `python3 -m unittest discover tests`."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "topology"))

import encode_v3 as E3  # noqa: E402

HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" ')
RING = HEAD + ('fill="none" stroke="black" stroke-width="2">'
               '<circle cx="12" cy="12" r="8"/></svg>')
DISC = HEAD + 'fill="black"><circle cx="12" cy="12" r="9"/></svg>'
BAR = HEAD + ('fill="none" stroke="black" stroke-width="2">'
              '<path d="M4 12H20"/></svg>')


class EncodeSvgDirTest(unittest.TestCase):
    def test_any_directory_gets_critical_values(self):
        with tempfile.TemporaryDirectory() as d:
            out_dir = os.path.join(d, "outline")
            fil_dir = os.path.join(d, "filled")
            os.makedirs(out_dir)
            os.makedirs(fil_dir)
            for name, svg in (("ring", RING), ("bar", BAR)):
                with open(os.path.join(out_dir, name + ".svg"), "w") as f:
                    f.write(svg)
            with open(os.path.join(fil_dir, "ring-fill.svg"), "w") as f:
                f.write(DISC)
            model, report = E3.build_set_v3(
                "dir", 10, 1, dirs=(out_dir, fil_dir, "-fill"))
        self.assertEqual(sorted(model["icons"]), ["bar", "ring"])
        ring = model["icons"]["ring"]["variants"]
        self.assertEqual(sorted(ring), ["filled", "outline"])
        self.assertEqual(sorted(model["icons"]["bar"]["variants"]),
                         ["outline"])
        for key in ("outline", "filled"):
            self.assertIsNotNone(ring[key]["critical"], key)
        parsed = E3.parse_model(E3.serialize_model(model))
        self.assertEqual(sorted(parsed["icons"]), ["bar", "ring"])
        self.assertIsNotNone(
            parsed["icons"]["ring"]["variants"]["filled"]["critical"])


if __name__ == "__main__":
    unittest.main()
