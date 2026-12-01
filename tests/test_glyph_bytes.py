"""Per-glyph shipped bytes (scripts/glyph-bytes.py). Run: python3 -m unittest discover tests"""
import json, os, subprocess, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
FIX = os.path.join("test", "fixtures", "delta", "manifest.json")


def run(*args):
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr[-2000:]
    return r


class GlyphBytesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pkg = tempfile.mkdtemp()
        run(os.path.join("scripts", "package-glyphs.py"), "--masters", FIX, "--out", pkg)
        out = os.path.join(pkg, "glyph-bytes.json")
        run(os.path.join("scripts", "glyph-bytes.py"), "--masters", FIX, "--package", pkg, "--out", out)
        cls.report = json.load(open(out))
        cls.pkg = json.load(open(os.path.join(pkg, "manifest.json")))

    def test_every_glyph_with_a_default_svg_is_measured(self):
        self.assertEqual([g["icon"] for g in self.report["per_glyph"]], ["flower-filled", "flower-moved", "ring", "ring-filled", "ring-respelled"])

    def test_ratios_are_bytes_over_the_default_svg(self):
        for g in self.report["per_glyph"]:
            for k, r in g["ratio"].items():
                self.assertAlmostEqual(r, g["gz"][k] / g["gz"]["svg_default"], places=3)

    def test_dropping_parts_never_adds_bytes(self):
        for g in self.report["per_glyph"]:
            b = g["gz"]
            self.assertLessEqual(b["base"], b["anchors_exact"])
            self.assertLessEqual(b["anchors_exact"], b["anchors"])
            # GR17 packages ship no topology, so the package can be smaller than
            # the anchors with topology, never smaller than the base
            self.assertLessEqual(b["base"], b["package"])

    def test_the_package_slice_counts_only_variants_that_ship(self):
        drawn = {}
        for r in self.pkg:
            if r["source"] not in ("anchor", "generated"):
                drawn[r["icon"]] = drawn.get(r["icon"], 0) + 1
        for g in self.report["per_glyph"]:
            self.assertEqual(g["shipped_drawn"], drawn.get(g["icon"], 0))

    def test_shared_code_is_reported_once(self):
        self.assertGreater(self.report["code_gz_total"], 0)
        self.assertNotIn("code", self.report["per_glyph"][0]["gz"])


if __name__ == "__main__":
    unittest.main()


class SetBytesTest(GlyphBytesTest):
    def test_the_set_is_measured_every_way_it_can_ship(self):
        s = self.report["set"]
        self.assertEqual(s["variants"], 15)
        for k in ("svg_files", "svg_bundle", "svg_sprite", "topoicon_package", "topoicon_anchors", "topoicon_anchors_exact"):
            self.assertGreater(s["bytes"][k], 0, k)
        self.assertLessEqual(s["bytes"]["topoicon_anchors_exact"], s["bytes"]["topoicon_anchors"])
        self.assertEqual(s["with_code"]["topoicon_anchors"], s["bytes"]["topoicon_anchors"] + self.report["code_gz_total"])


class CodeChunksTest(GlyphBytesTest):
    def test_code_is_reported_per_chunk_a_page_loads(self):
        chunks = self.report["code_chunks"]
        self.assertEqual(list(chunks), ["first_load", "morphs", "topology"])
        for name, row in chunks.items():
            self.assertGreater(row["gz"], 0, name)

    def test_brotli_is_reported_beside_gzip_when_available(self):
        try:
            import brotli  # noqa: F401
        except ImportError:
            self.skipTest("no brotli module")
        b = self.report["set"]["bytes_br"]
        self.assertLess(b["topoicon_anchors_exact"], self.report["set"]["bytes"]["topoicon_anchors_exact"] * 1.2)
