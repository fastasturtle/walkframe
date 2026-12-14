import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

from walkframe.publish import bundle
from walkframe.relight import delight, lights, solve


class RelightTests(unittest.TestCase):
    def test_strip_gradient_and_keep_detail(self):
        image = np.zeros((128, 256, 4), np.uint8)
        x = np.arange(256)
        image[:, :, :3] = (85 + 0.48 * x + 15 * (x % 2))[:, None]
        image[:, :, 3] = 255
        image[:, :10, 3] = 0
        out = delight(image)
        self.assertTrue(np.array_equal(out[:, :, 3], image[:, :, 3]))
        self.assertLess(out[:, 205:225, 0].mean() - out[:, 30:50, 0].mean(), 20)
        self.assertGreater(np.abs(np.diff(out[:, 50:200, 0].astype(float))).mean(), 10)
        np.testing.assert_array_equal(delight(image, 0), image)
        np.testing.assert_array_equal(delight(image, mask=np.zeros((128, 256))), image)
        with self.assertRaises(ValueError):
            delight(image, 2)

    def test_robust_fit_with_outliers_and_unused_lamp(self):
        rng = np.random.default_rng(42)
        a = rng.uniform(0, 0.35, (4096, 3, 3))
        a[:, 2, :] = 0
        b = 0.45 * a[:, 0, :] + 1.5 * a[:, 1, :]
        b[::21] = [1, 0, 1]
        gains = solve(a, b)
        np.testing.assert_allclose(gains.mean(1), [0.45, 1.5, 1.0], atol=0.06)

    def test_invalid_emitter(self):
        with self.assertRaises(ValueError):
            lights({})
        with self.assertRaises(ValueError):
            lights({"lights": [{"watts": -1}]})

    def test_reject_stale_light_and_preserve_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            im = np.full((48, 48, 3), 120, np.uint8)
            cv.imwrite(str(root / "wall.png"), im)
            spec = {
                "objects": [
                    {
                        "kind": "panel",
                        "id": "wall",
                        "texture": "wall.png",
                        "delight": 0.8,
                    }
                ]
            }
            (root / "scene.json").write_text(json.dumps(spec))
            with patch("walkframe.publish.pack", side_effect=lambda d, h: d):
                data = bundle(root, private=True, prepare=True)
                self.assertFalse(data["spec"]["objects"][0]["unlit"])
                report = {
                    "signature": data["lightSignature"],
                    "cycles": False,
                    "weights": [[1, 1, 1]],
                }
                (root / "relight.json").write_text(json.dumps(report))
                self.assertIn("lightWeights", bundle(root, private=True)["spec"])
                np.testing.assert_array_equal(im, cv.imread(str(root / "wall.png")))
                cv.imwrite(str(root / "wall.png"), im + 1)
                self.assertNotIn("lightWeights", bundle(root, private=True)["spec"])
