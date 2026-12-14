import tempfile
import unittest
from pathlib import Path

import numpy as np

from walkframe.cameras import write
from walkframe.flight import sample
from walkframe.geometry import project
from walkframe.publish import geometry_digest
from walkframe.tracking import panel_report


class FlightTests(unittest.TestCase):
    def test_splits(self):
        rows = [
            {"t": t, "clip": clip, "check": t % 2 == 1, "skip": t == 0}
            for clip in [0, 1]
            for t in range(10)
        ]
        self.assertEqual([v["t"] for v in sample(rows, 2, "fit")], [2, 8, 2, 8])
        self.assertTrue(all(v["check"] for v in sample(rows, 6, "check")))
        with self.assertRaises(ValueError):
            sample([], 3, "check")

    def test_recessed_panel(self):
        # Both views see the same tracks at z=3. Moving the modeled panel
        # forward leaves a detectable parallax error on an otherwise flat face.
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / "masks").mkdir()
            points = np.array(
                [[x, y, 3.0] for x in [-0.5, 0, 0.5] for y in [-0.5, 0, 0.5]]
            )
            views = []
            tracks = {}
            for i, x in enumerate([-0.4, 0.4]):
                name = f"{i}.jpg"
                v = {
                    "name": name,
                    "clip": 0,
                    "w": 360,
                    "h": 300,
                    "R": np.eye(3).tolist(),
                    "position": [x, 0, 0],
                    "check": False,
                    "f": 300,
                }
                tracks[name] = np.c_[
                    np.arange(len(points)), points, project(points, v)[:, :2]
                ]
                views.append(v)
                np.save(run / "masks" / (name + ".npy"), np.ones((300, 360), np.uint16))
            np.savez(run / "tracks.npz", **tracks)
            write(run / "cameras.json", views)
            for z, err in [(2.0, 40.0), (3.0, 0.0)]:
                part = {
                    "kind": "panel",
                    "id": "cupboard",
                    "corners": [[-1, -1, z], [1, -1, z], [-1, 1, z], [1, 1, z]],
                }
                write(run / "scene.json", {"objects": [part]})
                write(run / "baked/index.json", {"geometry": geometry_digest(run)})
                result = panel_report(run)
                self.assertEqual(result[0]["tracks"], 9)
                self.assertAlmostEqual(result[0]["median_px"], err)
