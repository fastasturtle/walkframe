import unittest

import numpy as np

from walkframe.video_evidence import (
    aligned_depth,
    calibrate,
    depth_samples,
    fit_deformation,
    fit_step,
    render_mesh,
    silhouette_distance,
)


class VideoEvidence(unittest.TestCase):
    def setUp(self):
        self.view = {
            "w": 96,
            "h": 72,
            "f": 60.0,
            "R": np.eye(3),
            "position": [0.0, 0.0, 0.0],
        }
        self.vertices = np.array(
            [[-0.6, -0.6, 2.0], [0.6, -0.6, 2.0], [0.6, 0.6, 2.0], [-0.6, 0.6, 2.0]]
        )
        self.faces = np.array([[0, 1, 2], [0, 2, 3]])

    def test_tracks_reprojection_and_edge_rejection(self):
        xy = np.array([[13, 15], [46, 12], [50, 32], [17, 45], [93, 50], [34, 21]])
        xyz = np.c_[(xy - [47.5, 35.5]) / 30, np.full(len(xy), 2.0)]
        xyz[-1, 2] = -2
        tracks = np.c_[np.arange(len(xy)), xyz, xy]
        tracks[2, 4] += 9
        pred = np.ones((72, 96), np.float32)
        pred[45, 16] = 4
        mask = np.zeros_like(pred, bool)
        mask[:, 48:] = True
        samples = depth_samples(self.view, tracks, pred, [mask])
        np.testing.assert_array_equal(samples, [[0, 1, 2]])

    def test_control_tracks_are_disjoint(self):
        x = np.arange(100)
        values = 1 + x / 30
        actual = 1 / (0.07 * values + 0.11)
        samples = np.c_[x, values, actual]
        samples[::5, 2] *= 2
        samples[3, 2] *= 1.7
        out = calibrate(samples)
        self.assertEqual((out["count"], out["control"]), (80, 20))
        self.assertAlmostEqual(out["median_rel"], 0.5, delta=0.003)
        np.testing.assert_allclose(aligned_depth(values, out), actual, rtol=0.004)
        self.assertTrue(np.isnan(aligned_depth(np.array([-10.0]), out)[0]))

    def test_degenerate_calibration(self):
        for values in (np.ones(100), -np.arange(100)):
            with self.assertRaises(ValueError):
                calibrate(
                    np.c_[np.arange(100), values, 1 / (0.4 + np.arange(100) * 0.01)]
                )
        with self.assertRaises(ValueError):
            calibrate(np.ones((8, 3)))

    def test_visibility_and_clipping(self):
        vertices = np.vstack((self.vertices, self.vertices * 1.5, self.vertices * -1))
        faces = np.vstack((self.faces + 4, self.faces, self.faces + 8))
        z, ids = render_mesh(vertices, faces, self.view)
        self.assertEqual(ids.max(), 3)
        self.assertEqual(ids[0, 0], -1)
        self.assertTrue(np.isinf(z[0, 0]))
        self.assertEqual(np.count_nonzero(ids >= 0), 36 * 36)
        np.testing.assert_array_equal(z[ids >= 0], 2)

    def test_recover_shift_and_reject_checks(self):
        basis = np.zeros((4, 3, 1))
        basis[:, 0, 0] = 0.10
        observations = []
        for x in [0, 0.2]:
            view = {**self.view, "position": [x, 0.0, 0.0]}
            z, ids = render_mesh(self.vertices + [0.2, 0, 0], self.faces, view)
            observations.append((view, ids >= 0, z))
        p = fit_deformation(self.vertices, self.faces, basis, observations)
        self.assertAlmostEqual(p[0], 2, delta=0.2)
        observations[1][0]["check"] = True
        with self.assertRaises(ValueError):
            fit_deformation(self.vertices, self.faces, basis, observations)

    def test_depth_corrects_unobserved_ray_motion(self):
        z, ids = render_mesh(self.vertices, self.faces, self.view)
        sdf = silhouette_distance(ids >= 0)
        deriv = np.zeros((2, 3, 1))
        deriv[:, 2, 0] = 0.1
        args = (self.view, z, ids, deriv, sdf, np.full_like(z, 2.1))
        _, mask_only = fit_step(*args, depth_weight=0)
        _, joint = fit_step(*args, depth_weight=0.25)
        self.assertAlmostEqual(mask_only[0], 0)
        self.assertGreater(joint[0], 0)
        with self.assertRaises(ValueError):
            silhouette_distance(np.zeros_like(z))


if __name__ == "__main__":
    unittest.main()
