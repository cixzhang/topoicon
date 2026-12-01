"""Overlap score (GR1 gate) measured by scanlines. Run: python3 -m unittest discover tests"""
import os, sys, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "topology"))
import glyph_score  # noqa: E402

RING = '<svg><path d="M2 2H22V22H2Z M6 6V18H18V6Z"/></svg>'
SLAB = '<svg><path d="M2 2H22V22H2Z"/></svg>'
EVENODD_RING = '<svg><path d="M2 2H22V22H2Z M6 6H18V18H6Z" fill-rule="evenodd"/></svg>'
NONZERO_SAME_DIRECTION = '<svg><path d="M2 2H22V22H2Z M6 6H18V18H6Z"/></svg>'   # inner contour fills
DISC = '<svg><path d="M12 2a10 10 0 1 1 0 20a10 10 0 1 1 0-20z"/></svg>'
TWO_PATHS = '<svg><path d="M2 2H12V12H2Z"/><path d="M8 8H22V22H8Z" fill-rule="evenodd"/></svg>'
FRAME = ('<svg><path d="M14 5a3 3 0 0 1 4 0l5 5c.4.4.6.9.6 1.4V17c0 2.8-2.2 5-5 5H5c-2.8 0-5-2.2-5-5v-1.6c0-.5.2-1 '
         '.6-1.4l5.3-5.3a3 3 0 0 1 4.2 0l.1.1 3.8-3.8zm3 1.5c-.4-.4-1-.4-1.3 0l-4 4 3 3c.4.4.4 1.1 0 1.5-.4.4-1.1.4-1.5 '
         '0l-4-4c-.4-.4-1-.4-1.3 0L2 15.4V17c0 1.6 1.3 3 3 3h14c1.6 0 3-1.3 3-3v-6l-5-4.5z" fill-rule="evenodd"/></svg>')


def _sampled_iou(a, b, step=0.05):
    """Oracle: point sampling with each path's own fill rule (slow, independent)."""
    A, B = glyph_score._shape(a), glyph_score._shape(b)

    def inside(shape, x, y):
        for evenodd, polys in shape:
            w = 0
            for poly in polys:
                n = len(poly)
                for i in range(n):
                    (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
                    if (y0 <= y) != (y1 <= y):
                        if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                            w += 1 if y1 > y0 else -1
            if (w % 2 != 0) if evenodd else (w != 0):
                return True
        return False
    inter = union = 0
    for i in range(int(24 / step)):
        for j in range(int(24 / step)):
            x, y = (i + 0.5) * step, (j + 0.5) * step
            ia, ib = inside(A, x, y), inside(B, x, y)
            inter += ia and ib
            union += ia or ib
    return inter / union if union else 1.0


class OverlapTest(unittest.TestCase):
    def test_identical_drawings_score_one(self):
        for svg in (RING, DISC, TWO_PATHS, FRAME):
            self.assertAlmostEqual(glyph_score.iou(svg, svg), 1.0, places=6)

    def test_exact_areas(self):
        self.assertAlmostEqual(glyph_score.iou(RING, SLAB), (400 - 144) / 400, places=3)
        self.assertAlmostEqual(glyph_score.iou(EVENODD_RING, RING), 1.0, places=6)

    def test_each_path_keeps_its_own_fill_rule(self):
        # same-direction inner contour: nonzero fills it, evenodd leaves a hole
        self.assertAlmostEqual(glyph_score.iou(NONZERO_SAME_DIRECTION, SLAB), 1.0, places=6)
        self.assertAlmostEqual(glyph_score.iou(EVENODD_RING, SLAB), 256 / 400, places=3)

    def test_matches_point_sampling(self):
        pairs = [(RING, SLAB), (DISC, SLAB), (TWO_PATHS, SLAB), (FRAME, SLAB), (DISC, TWO_PATHS)]
        for a, b in pairs:
            self.assertAlmostEqual(glyph_score.iou(a, b), _sampled_iou(a, b), delta=0.01)

    def test_intersection_never_exceeds_union(self):
        for a in (RING, DISC, TWO_PATHS, FRAME):
            for b in (RING, DISC, TWO_PATHS, FRAME):
                s = glyph_score.iou(a, b)
                self.assertGreaterEqual(s, 0.0)
                self.assertLessEqual(s, 1.0)
                self.assertAlmostEqual(s, glyph_score.iou(b, a), places=9)


if __name__ == "__main__":
    unittest.main()
