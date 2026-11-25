"""Duotone roles in format v4: run with `python3 -m unittest discover tests`."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "topology"))

import encode_v3 as E3  # noqa: E402

FIX = os.path.join(ROOT, "test", "fixtures", "exact")


class RolesTest(unittest.TestCase):
    def test_secondary_surfaces_and_paths_round_trip(self):
        manifest = {"anchor_weight": 500, "topology": "anchors", "icons": {
            "duo": [{"style": "filled", "weight": 500, "size": 24,
                     "file": os.path.join(FIX, "duo-badge.svg"),
                     "secondary": [1], "secondary_paths": [1]}]}}
        with tempfile.TemporaryDirectory() as d:
            mp, out = os.path.join(d, "m.json"), os.path.join(d, "m.bin")
            json.dump(manifest, open(mp, "w"))
            subprocess.run([sys.executable, os.path.join(ROOT, "topology", "encode_v3.py"),
                            "--masters", mp, "--out", out], check=True, capture_output=True)
            model = E3.parse_model(open(out, "rb").read())
        bell = model["icons"]["duo"]["variants"]["filled"]
        self.assertEqual(len(bell["roles"]), len(bell["surfaces"]))
        self.assertEqual(bell["roles"][1], "secondary")
        self.assertEqual(bell["exact"][1].get("role"), "secondary")
        self.assertIsNone(bell["exact"][0].get("role"))


if __name__ == "__main__":
    unittest.main()
