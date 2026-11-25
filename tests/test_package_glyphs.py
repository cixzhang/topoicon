"""Generate-or-draw packaging (GR1 refined). Run: python3 -m unittest discover tests"""
import json, os, subprocess, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as E3  # noqa: E402
import exact_path as X  # noqa: E402
import glyph_score  # noqa: E402

FIX = os.path.join(ROOT, "test", "fixtures", "delta")


def package(threshold):
    out = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package-glyphs.py"), "--masters",
                        os.path.join(FIX, "manifest.json"), "--out", out, "--threshold", str(threshold)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    return out, json.load(open(os.path.join(out, "manifest.json"))), json.load(open(os.path.join(out, "summary.json")))


def values(d):
    return [(c, [m / 10 ** k for m, k in n]) for c, n in X.tokenize(d)]


class PackageTest(unittest.TestCase):
    def test_every_shipped_variant_is_drawn_exactly_or_scores_the_threshold(self):
        out, records, summary = package(glyph_score.GENERATE_THRESHOLD)
        model = E3.parse_model(open(os.path.join(out, "model.bin"), "rb").read())
        man = json.load(open(os.path.join(FIX, "manifest.json")))
        files = {(n, m["style"], m["weight"]): os.path.join(ROOT, m["file"]) for n, L in man["icons"].items() for m in L}
        for r in records:
            variants = model["icons"][r["icon"]]["variants"]
            key = r["style"] if r["weight"] == 500 else f'{r["style"]}@{r["weight"]}'
            if r["source"] == "generated":
                self.assertGreaterEqual(r["score"], glyph_score.GENERATE_THRESHOLD, r)
                self.assertFalse(r.get("structure"), "a generated variant keeps the master's features")
                self.assertNotIn(key, variants, "a generated variant ships no path")
            else:
                src = E3.source_paths(files[(r["icon"], r["style"], r["weight"])])
                self.assertEqual([values(p["d"]) for p in variants[key]["exact"]], [values(p["d"]) for p in src], r)
        self.assertEqual(summary["variants"], len(records))

    def test_threshold_is_a_parameter(self):
        _, records, summary = package(1.01)
        self.assertEqual(summary["generated"], 0)
        _, records, summary = package(0.0)
        self.assertEqual(summary["drawn"], 0)
        self.assertLessEqual(summary["gz_package"], summary["gz_all_masters_exact"])

    def test_a_closed_hole_is_a_structure_mismatch(self):
        ring = '<svg><path d="M2 2H22V22H2Z M6 6V18H18V6Z"/></svg>'
        slab = '<svg><path d="M2 2H22V22H2Z M11 11V13H13V11Z"/></svg>'
        disc = '<svg><path d="M2 2H22V22H2Z"/></svg>'
        self.assertTrue(glyph_score.structure_matches(glyph_score.compare_features(ring, ring)))
        lost = glyph_score.compare_features(ring, disc)
        self.assertEqual([k for k, _ in lost["missing"]], ["hole"])
        # a hole that shrinks a lot but stays open is still the same structure
        self.assertTrue(glyph_score.structure_matches(glyph_score.compare_features(ring, slab)))

    def test_identical_drawings_score_one(self):
        svg = open(os.path.join(FIX, "ring-500.svg")).read()
        self.assertAlmostEqual(glyph_score.iou(svg, svg), 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
