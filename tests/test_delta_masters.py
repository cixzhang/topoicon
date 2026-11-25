"""GR1 experiment: delta-coded exact masters. Run: python3 -m unittest discover tests"""
import glob
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "topology"))

import delta_path as D  # noqa: E402
import encode_v3 as E3  # noqa: E402

FIX = os.path.join(ROOT, "test", "fixtures", "delta")


def d_of(name):
    return E3.source_paths(os.path.join(FIX, name))[0]["d"]


def values(d):
    return [x for seg in D.normalize(d)[1] for x in seg]


class DeltaPathTest(unittest.TestCase):
    def test_normalize_round_trip_keeps_values(self):
        paths = [p["d"] for f in glob.glob(os.path.join(ROOT, "test", "fixtures", "*", "*.svg"))
                 for p in E3.source_paths(f)]
        self.assertGreater(len(paths), 5)
        for d in paths:
            self.assertEqual(values(D.to_path(*D.normalize(d))), values(d), d)

    def test_decoded_master_equals_source(self):
        anchor, pole = D.normalize(d_of("ring-500.svg")), D.normalize(d_of("ring-700.svg"))
        for name, w in (("ring-600.svg", 600), ("ring-700.svg", 700), ("ring-600-respelled.svg", 600)):
            master = D.normalize(d_of(name))
            pred = D.predict(anchor, pole if w != 700 else None, w - 500, 200)
            out = E3.Writer()
            D.encode(out, anchor, pred, master)
            got = D.to_path(*D.decode(E3.Reader(out.bytes()), pred))
            self.assertEqual(values(got), values(d_of(name)), name)

    def test_interpolated_master_has_zero_residuals(self):
        anchor, pole = D.normalize(d_of("ring-500.svg")), D.normalize(d_of("ring-700.svg"))
        pred = D.predict(anchor, pole, 100, 200)
        residuals = D.encode(E3.Writer(), anchor, pred, D.normalize(d_of("ring-600.svg")))
        self.assertTrue(residuals)
        self.assertEqual(set(residuals), {0})

    def test_more_than_three_decimals_is_refused(self):
        with self.assertRaises(ValueError):
            D.normalize("M1.2345 0L1 1z")

    def test_measure_script_reports_exact(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "measure_delta_masters.py"),
                            "--masters", os.path.join(FIX, "manifest.json")],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        report = json.loads(r.stdout)
        self.assertEqual(report["exact_mismatches"], 0)
        self.assertEqual(report["masters_fallback_full"], 0)


if __name__ == "__main__":
    unittest.main()
