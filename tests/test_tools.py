import tempfile
import unittest
from pathlib import Path

import numpy as np

from walkframe.baking import score
from walkframe.geometry import audit, fit_landmarks, project, rays, triangulate
from walkframe.patches import merge
from walkframe.publish import safe


class Tools(unittest.TestCase):
    def test_compare_requires_same_view_and_pixels(self):
        from walkframe.passes import signature

        view = {"f": 320, "check": True}
        image = np.zeros((4, 4, 3), np.uint8)
        original = signature(view, image)
        self.assertNotEqual(original, signature(dict(view, f=300), image))
        self.assertNotEqual(original, signature(dict(view, check=False), image))
        self.assertNotEqual(original, signature(view, image + 1))

    def setUp(self):
        self.views = [
            {
                "name": str(i),
                "w": 640,
                "h": 480,
                "f": 410,
                "position": [i * 0.2, 0, 0],
                "R": np.eye(3).tolist(),
                "check": False,
            }
            for i in range(4)
        ]

    def test_roundtrip(self):
        panel = np.array(
            [[-0.25, 0.25, 3], [0.25, 0.25, 3], [-0.25, -0.25, 3], [0.25, -0.25, 3]]
        )
        marks = {
            "p": {v["name"]: project(panel, v)[:, :2].tolist() for v in self.views}
        }
        recovered = fit_landmarks(self.views, marks)["p"]
        np.testing.assert_allclose(panel, recovered["corners"], atol=1e-6)
        np.testing.assert_allclose(rays(marks["p"]["0"], self.views[0]) * 3, panel)
        self.views[-1]["check"] = True
        with self.assertRaises(ValueError):
            fit_landmarks(self.views, marks)

    def test_pure_rotation_rejected(self):
        with self.assertRaises(ValueError):
            triangulate([(self.views[0], [310, 210])] * 3)

    def test_support(self):
        parts = [
            {"id": "top", "group": "g", "bounds": [[0, 0, 0], [2, 0.04, 2]]},
            {"id": "box", "group": "g", "bounds": [[0, 0.04, 0], [0.2, 0.3, 0.2]]},
            {"id": "other", "group": "g", "bounds": [[7, 1, 1], [9, 1, 2]]},
        ]
        reasons = {v["reason"] for v in audit(parts)}
        self.assertEqual(reasons, {"disconnected", "check independent placement"})

    def test_mask(self):
        im = np.full((64, 64, 3), 120, np.uint8)
        bad = np.full_like(im, 230)
        yes = np.ones(im.shape[:2], np.uint8)
        result, used, valid = merge([("a", im, yes), ("b", bad, 1 - yes)])
        self.assertTrue(valid.all())
        self.assertEqual(used["b"], 0)
        self.assertLess(float(np.abs(result.astype(float) - 120).max()), 2)
        self.assertEqual(score(im, im)["rgb_mae"], 0)

    def test_no_outside_paths(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            safe(Path(d), "../unrelated.jpg")
