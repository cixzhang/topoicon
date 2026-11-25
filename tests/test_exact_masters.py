"""GR1 exact masters: run with `python3 -m unittest discover tests`."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "topology"))

import encode_v3 as E3  # noqa: E402
import exact_path as X  # noqa: E402

FIX = os.path.join(ROOT, "test", "fixtures", "exact")


def numbers(d):
    return [(cmd, [m / 10 ** k for m, k in nums]) for cmd, nums in X.tokenize(d)]


class ExactPathTest(unittest.TestCase):
    def test_round_trip_keeps_commands_and_values(self):
        for d in ("M6 12c3.31 0 6 2.69 6 6s-2.69 6-6 6zm2.62 3.38a.881.881 0 0 0-1.24 0",
                  "M0 0h24v24H0z", "M1.5-.25L-3,4.125z"):
            back = X.detokenize(X.tokenize(d))
            self.assertEqual(numbers(back), numbers(d), d)

    def test_unseparated_arc_flags(self):
        toks = X.tokenize("M2 2a2 2 0 011.2 3z")
        self.assertEqual([n for n in toks[1][1]][3:5], [(0, 0), (1, 0)])
        self.assertEqual(X.detokenize(toks), "M2 2a2 2 0 0 1 1.2 3z")

    def test_exponent_falls_back_to_raw_text(self):
        w = E3.Writer()
        self.assertEqual(X.encode_path(w, "M1e-5 0L1 1z"), "raw")
        self.assertEqual(X.decode_path(E3.Reader(w.bytes())), "M1e-5 0L1 1z")


class ExactModelTest(unittest.TestCase):
    def test_fixture_masters_store_their_source_paths(self):
        model = E3.parse_model(open(os.path.join(FIX, "exact-v4.bin"), "rb").read())
        self.assertEqual(model["file_version"], 4)
        for name in ("heart", "bell", "house"):
            src = E3.source_paths(os.path.join(FIX, f"{name}-filled.svg"))
            got = model["icons"][name]["variants"]["filled"]["exact"]
            self.assertEqual([p["rule"] for p in got], [p["rule"] for p in src])
            for a, b in zip(got, src):
                self.assertEqual(numbers(a["d"]), numbers(b["d"]))
        house = model["icons"]["house"]["variants"]
        self.assertEqual(house["filled@700"]["axes"], {"weight": 700, "size": 24})
        self.assertEqual(house["filled@700"]["surfaces"], [])     # exact only
        self.assertTrue(house["filled"]["surfaces"])              # the anchor has topology

    def test_v3_models_still_parse(self):
        model = E3.parse_model(open(os.path.join(ROOT, "topology", "model", "heroicons-model-v3.bin"), "rb").read())
        self.assertEqual(model["file_version"], 3)
        self.assertNotIn("exact", next(iter(model["icons"].values()))["variants"]["outline"])


if __name__ == "__main__":
    unittest.main()
