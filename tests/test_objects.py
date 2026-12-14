"""Regression cases for the two loops of construction review."""

import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import numpy as np

from walkframe.competition import align, compare
from walkframe.geometry import fit_construction, project
from walkframe.objects import ObjectReview, inspect_crop, square


def frame(hole=True):
    ids = np.zeros((140, 180), np.uint16)
    ids[16:125, 20:160] = 300
    if hole:
        ids[60:86, 50:135] = 0
    return (np.repeat((ids > 0)[:, :, None], 3, axis=2) * 200).astype("uint8"), ids


class ObjectTests(unittest.TestCase):
    def test_internal_opening_and_seams(self):
        real, labels = frame()
        flat, filled = frame(False)
        good, _ = inspect_crop(real, real, labels, labels > 0)
        bad, _ = inspect_crop(real, flat, filled, filled > 0)
        self.assertEqual(good["visible_holes"], 1)
        self.assertEqual(bad["visible_holes"], 0)
        self.assertGreater(bad["unexplained_px"], good["unexplained_px"] + 1)
        self.assertGreater(bad["error"], good["error"])
        filled[40:100, 40:90] = 301
        seam, _ = inspect_crop(flat, flat, filled, filled > 0)
        self.assertGreater(seam["internal_px"], 1)

    def test_shared_coordinates(self):
        src = np.zeros((120, 150, 3), np.uint8)
        src[50:70, 65:85] = 255
        centered = align(
            square(src[28:100, 45:105], 310), [45, 28, 105, 100], [0, 0, 150, 120]
        )
        np.testing.assert_allclose(
            np.mean(np.where(centered[:, :, 0] > 128), axis=1), [154.5, 154.5], atol=1
        )

    def test_only_match_frozen_views_and_fit_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            parts = [
                {
                    "id": "shell",
                    "group": "part/1",
                    "index": 300,
                    "bounds": [[0, 0, 0], [1, 1, 1]],
                }
            ]
            real, labels = frame()
            wrong, _ = frame(False)
            previous = None
            priorities = []
            for n in range(1, 4):
                folder = run / "passes" / f"{n:04d}"
                audit = ObjectReview(folder, parts, previous)
                audit.add(
                    {"position": [2, 2, 2 + n // 3], "name": "f"}, real, real, labels
                )
                audit.add(
                    {"position": [2, 1, 1], "name": "c", "check": True},
                    real if n == 1 else wrong,
                    real,
                    labels,
                )
                priorities.append(audit.finish()[0]["priority"])
                previous = folder
            self.assertEqual(priorities[0], priorities[1])
            with redirect_stdout(StringIO()):
                result = compare(run, "part/1", [1, 2])
                self.assertNotIn("check", result)
                self.assertEqual(result["fit"]["views"], ["f"])
                result = compare(run, "part/1", [1, 2], True)
                self.assertIn("check_warning", result)
                with self.assertRaisesRegex(ValueError, "matching fit"):
                    compare(run, "part/1", [2, 3])
            self.assertFalse((run / "part").exists())

    def test_fit_shared_parameters(self):
        views = [
            {
                "name": str(i),
                "position": [i, 0, 0],
                "R": np.eye(3).tolist(),
                "f": 360,
                "w": 640,
                "h": 480,
            }
            for i in (-1, 0, 1)
        ]

        def anchors(x):
            width, height, z = x
            return {"left": [-width, height, z], "right": [width, height, z]}

        target = [0.7, 1.3, 4.0]
        marks = {
            k: {v["name"]: project([p], v)[0, :2] for v in views}
            for k, p in anchors(target).items()
        }
        inputs = (views, marks, anchors, [0.6, 1.1, 4.2], ([0.1, 0.1, 2.0], [1, 2, 6]))
        result = fit_construction(*inputs)
        np.testing.assert_allclose(result["parameters"], target, atol=1e-5)
        views[0]["check"] = True
        with self.assertRaisesRegex(ValueError, "cannot be used"):
            fit_construction(*inputs)
