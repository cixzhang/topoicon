"""Generate-or-draw packaging (GR1 refined). Run: python3 -m unittest discover tests"""
import json, os, re, subprocess, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "topology"))
import encode_v3 as E3  # noqa: E402
import exact_path as X  # noqa: E402
import delta_path  # noqa: E402
import glyph_score  # noqa: E402

FIX = os.path.join(ROOT, "test", "fixtures", "delta")


def package(threshold, generator="modulate", tolerance=None):
    out = tempfile.mkdtemp()
    extra = ["--delta-tolerance", str(tolerance)] if tolerance is not None else []
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package-glyphs.py"), "--masters",
                        os.path.join(FIX, "manifest.json"), "--out", out, "--threshold", str(threshold),
                        "--generator", generator, "--workers", "2"] + extra,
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
        files = {(n, m["style"], m["weight"], m["size"]): os.path.join(ROOT, m["file"]) for n, L in man["icons"].items() for m in L}
        deltas, fills = [], []
        for r in records:
            variants = model["icons"][r["icon"]]["variants"]
            key = E3.master_key(r["style"], r["weight"], r["size"], 500)
            if r["source"] == "generated":
                self.assertGreaterEqual(r["score"], glyph_score.GENERATE_THRESHOLD, r)
                self.assertFalse(r.get("structure"), "a generated variant keeps the master's features")
                self.assertFalse((variants.get(key) or {}).get("exact"), "a generated variant ships no path")
            elif r.get("stored") == "fill":
                self.assertFalse(variants[key].get("exact"), "a filled anchor built by the fill morph ships no path")
                self.assertGreaterEqual(r["score"], glyph_score.GENERATE_THRESHOLD, r)
                fills.append(r)
            elif r["source"] == "delta" or r.get("stored") == "delta":
                self.assertFalse(variants[key].get("exact"), "a delta variant ships no path")
                self.assertLess(r["delta_bytes"], 0.8 * r["full_bytes"], r)
                deltas.append(r)
            else:
                src = E3.source_paths(files[(r["icon"], r["style"], r["weight"], r["size"])])
                self.assertEqual([values(p["d"]) for p in variants[key]["exact"]], [values(p["d"]) for p in src], r)
        self.assertEqual(summary["variants"], len(records))
        self.assertEqual(sorted((r["icon"], r["fill"]) for r in fills), [("flower-filled", "set default"), ("flower-moved", "set default"), ("ring-filled", "set default")],
                         "the outline ring with its hole filled is the filled ring; a filled anchor equal to the outline needs no fill")
        # near-exact by default: every decoded number within the declared tolerance, and a lossy delta passes the gate
        self.assertTrue(deltas, "the fixture has delta variants")
        self.assertEqual(summary["delta_tolerance_u"], 0.02)
        self.check_deltas(out, deltas, files, 0.02)

    def test_tolerance_zero_keeps_deltas_exact(self):
        out, records, summary = package(glyph_score.GENERATE_THRESHOLD, tolerance=0)
        man = json.load(open(os.path.join(FIX, "manifest.json")))
        files = {(n, m["style"], m["weight"], m["size"]): os.path.join(ROOT, m["file"]) for n, L in man["icons"].items() for m in L}
        deltas = [r for r in records if r["source"] == "delta" or r.get("stored") == "delta"]
        self.assertTrue(deltas)
        self.assertEqual(summary["deltas_near_exact"], 0)
        self.check_deltas(out, deltas, files, 0)

    def check_deltas(self, out, deltas, files, tolerance):
        req = os.path.join(out, "req-delta.json")
        json.dump([{k: r[k] for k in ("icon", "style", "weight", "size")} for r in deltas], open(req, "w"))
        built = json.loads(subprocess.run(["node", os.path.join(ROOT, "scripts", "materialize.js"),
                                           os.path.join(out, "model.bin"), req],
                                          capture_output=True, text=True, check=True, cwd=ROOT).stdout)
        for r in deltas:
            b = built["|".join(str(r[k]) for k in ("icon", "style", "weight", "size"))]
            got = re.findall(r'\sd="([^"]+)"', b["svg"])
            src = E3.source_paths(files[(r["icon"], r["style"], r["weight"], r["size"])])
            self.assertEqual(len(got), len(src), r)
            worst = 0
            for g, p in zip(got, src):
                kg, sg, lg = delta_path.normalize(g)
                kp, sp, lp = delta_path.normalize(p["d"])
                self.assertEqual(lg, lp, "same commands")
                for a, b2, letter in zip(sg, sp, lp):
                    for i, (x, y) in enumerate(zip(a, b2)):
                        if letter in "Aa" and i in (3, 4):
                            self.assertEqual(x, y, "arc flags are exact")
                        else:
                            worst = max(worst, abs(x - y))
            self.assertLessEqual(worst, tolerance * 1000 + 1e-6, r)
            # the record gives the outline's largest move, which bounds every number's move
            self.assertLessEqual(worst / 1000, r["delta_max_error_u"] + 1e-4, r)
            self.assertLessEqual(r["delta_max_error_u"], tolerance + 1e-4, r)
            if worst:
                master = open(files[(r["icon"], r["style"], r["weight"], r["size"])]).read()
                self.assertGreaterEqual(glyph_score.iou(b["svg"], master), glyph_score.GENERATE_THRESHOLD, r)

    def test_generated_variants_rebuild_from_the_model_and_pass_the_gate(self):
        """GR17: the runtime builds each generated variant from model.bin alone
        (set-default morph or the stored per-variant parameter), and that
        build is what passed the gate."""
        out, records, summary = package(glyph_score.GENERATE_THRESHOLD)
        self.assertEqual(summary["generator"], "modulate")
        gen = [r for r in records if r["source"] == "generated"]
        self.assertTrue(gen, "the fixture has generated variants")
        req = os.path.join(out, "req.json")
        json.dump([{k: r[k] for k in ("icon", "style", "weight", "size")} for r in gen], open(req, "w"))
        built = json.loads(subprocess.run(["node", os.path.join(ROOT, "scripts", "materialize.js"),
                                           os.path.join(out, "model.bin"), req],
                                          capture_output=True, text=True, check=True, cwd=ROOT).stdout)
        man = json.load(open(os.path.join(FIX, "manifest.json")))
        files = {(n, m["style"], m["weight"], m["size"]): os.path.join(ROOT, m["file"]) for n, L in man["icons"].items() for m in L}
        for r in gen:
            b = built["|".join(str(r[k]) for k in ("icon", "style", "weight", "size"))]
            self.assertNotIn("error", b)
            master = open(files[(r["icon"], r["style"], r["weight"], r["size"])]).read()
            self.assertGreaterEqual(glyph_score.iou(b["svg"], master), glyph_score.GENERATE_THRESHOLD, r)
            k = r["size"] / 24
            self.assertTrue(glyph_score.structure_matches(glyph_score.compare_features(master, b["svg"], stroke=2 * k, min_area=0.3 * k * k)), r)
        model = E3.parse_model(open(os.path.join(out, "model.bin"), "rb").read())
        for name, icon in model["icons"].items():
            for key, v in icon["variants"].items():
                self.assertFalse(v["surfaces"], "modulation needs no topology in the package")

    def test_a_size_master_is_scored_in_its_own_grid(self):
        """GR9: a 20px master that is the 24px drawing scaled ships generated
        (both generators), scored against a render in its own 20px grid."""
        for gen in ("modulate", "offset"):
            _, records, _ = package(glyph_score.GENERATE_THRESHOLD, gen)
            r = next(x for x in records if x["icon"] == "ring" and x["size"] == 20)
            self.assertGreaterEqual(r["score"], 0.99, (gen, r))
            self.assertEqual(r["source"], "generated", (gen, r))

    def test_offset_generator_still_packages(self):
        _, records, summary = package(glyph_score.GENERATE_THRESHOLD, "offset")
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
