"""Scoreboard guardrails on the default slice: run with
`python3 -m unittest discover tests` (needs requirements.txt and npm install)."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


class ScoreboardTest(unittest.TestCase):
    def test_default_slice_within_budget(self):
        out = os.path.join(ROOT, "dist", "scoreboard-test.json")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "scoreboard.py"), "--out", out],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        top = json.load(open(out))
        self.assertEqual(top["slice"]["icons"], 50)
        self.assertEqual(top["guardrails_broken"], [])
        self.assertLess(top["topoicon"]["assets"], top["baseline"]["assets"])

    def test_broken_advantage_fails_loudly(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import scoreboard
        top = {"bytes_ratio": 1.2, "topoicon": {"render_ms_per_icon": 0.5, "masters_per_glyph": 2}}
        broken = scoreboard.check_budget(top, {"max_bytes_ratio": 0.9, "max_render_ms_per_icon": 1,
                                               "max_masters_per_glyph": 2})
        self.assertEqual(len(broken), 1)
        self.assertIn("bytes ratio", broken[0])


if __name__ == "__main__":
    unittest.main()
