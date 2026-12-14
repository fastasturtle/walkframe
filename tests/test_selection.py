import unittest

import numpy as np

from walkframe.selection import (
    choose_candidate,
    fit_candidates,
    validate_assembly,
    visible_mesh,
)
from walkframe.video_evidence import render_mesh


def rows(iou=0.8, edge=3.0, depth=0.04):
    return {
        f"view-{i}": {"iou": iou, "edge_px": edge, "depth": depth} for i in range(5)
    }


class SelectionTests(unittest.TestCase):
    def test_selects_independently(self):
        for key in ["sam", "joint"]:
            scores = {"base": rows(), "sam": rows(0.8, 3.8), "joint": rows(0.76, 2.0)}
            scores[key] = rows(0.84, 2.0)
            self.assertEqual(choose_candidate(scores)["choice"], key)

    def test_safety_and_gaps(self):
        scores = {
            "base": rows(),
            "noisy": rows(0.801),
            "unsupported": rows(0.89, 2.0, 0.09),
            "missing": rows(0.94),
        }
        del scores["missing"]["view-2"]
        result = choose_candidate(scores)
        self.assertEqual(result["choice"], "base")
        self.assertEqual(result["candidates"]["missing"]["reason"], "mismatched views")
        self.assertEqual(choose_candidate({"base": {}})["choice"], "base")

    def test_assembly(self):
        graph = {"body": ["decal", "handle"], "insert": ["opening"]}
        with self.assertRaisesRegex(ValueError, "decal"):
            validate_assembly(["body", "handle"], graph)
        with self.assertRaisesRegex(ValueError, "insert"):
            validate_assembly(["opening"], graph)
        validate_assembly(["body", "handle", "decal"], graph)

    def test_partial_depth_calibration(self):
        import json
        import tempfile
        from pathlib import Path

        from scripts.video_evidence import align

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "views.json").write_text(json.dumps([{"name": "untracked"}]))
            np.savez(root / "tracks.npz")
            np.savez(root / "masks.npz", masks=np.zeros((1, 1, 16, 16), bool))
            np.save(root / "relative.npy", np.ones((1, 16, 16)))
            align(root)
            self.assertEqual(json.loads((root / "calib.json").read_text()), [None])

    def test_occlusion(self):
        z = np.array([[1.0, 2.0, 3.0, 1.0]])
        ids = np.zeros_like(z, dtype=np.int32)
        other = np.array([[2.0, 1.0, 0.0, np.inf]])
        masked, index = visible_mesh(z, ids, other)
        self.assertTrue(np.isinf(masked[0, 1]))
        np.testing.assert_array_equal(index, [[0, -1, 0, 0]])
        self.assertTrue(np.isfinite(z).all())

    def test_end_to_end_and_split(self):
        vert = np.array(
            [[-0.6, -0.6, 2], [0.6, -0.6, 2], [0.6, 0.6, 2], [-0.6, 0.6, 2]]
        )
        tris = np.array([[0, 1, 2], [0, 2, 3]])
        basis = np.zeros((4, 3, 1))
        basis[:, 0] = 0.12
        obs = []
        for i in range(6):
            v = {
                "w": 100,
                "h": 84,
                "f": 80.0,
                "R": np.eye(3),
                "position": [0.06 * i, 0, 0],
                "name": str(i),
            }
            z, _ = render_mesh(vert + [0.12, 0, 0], tris, v)
            m = np.isfinite(z)
            obs.append(
                {
                    "view": v,
                    "mask": m,
                    "depth": z,
                    "rgb": np.repeat(m[:, :, None], 3, axis=2).astype("uint8") * 200,
                }
            )

        def run():
            return fit_candidates(vert, tris, basis, obs[:3], obs[3:], iterations=8)

        out, report = run()
        self.assertEqual(set(out), {"base", "sam", "joint"})
        self.assertNotEqual(report["choice"], "base")
        self.assertGreater(report["candidates"]["sam"]["iou"], 0.95)
        for r in obs:
            r.pop("depth")
        self.assertNotIn("joint", run()[0])
        obs[-1]["view"]["check"] = True
        with self.assertRaises(ValueError):
            run()
        with self.assertRaises(ValueError):
            fit_candidates(vert, tris, basis, obs[:3], obs[1:4])
