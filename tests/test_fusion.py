import unittest

import cv2 as cv
import numpy as np

from walkframe.fusion import color_field, refine, splat


class FusionTest(unittest.TestCase):
    def test_subpixel_samples_recover_above_nyquist_pattern(self):
        y, x = np.indices((96, 128))
        truth = 125 + 8*np.cos(2*np.pi*x*.31)
        truth = np.uint8(np.rint(truth))
        base = np.full((48, 64, 3), 125, np.uint8)
        valid = np.ones(base.shape[:2], np.uint8)
        sources = []
        for j in range(2):
            for i in range(2):
                matrix = np.float64([[1, 0, .4*i-.2], [0, 1, .4*j-.2], [0, 0, 1]])
                frame = cv.cvtColor(truth[j::2, i::2], cv.COLOR_GRAY2BGR)
                sources.append((str((i,j)), frame, valid, matrix, 1.))
        out, report = refine(base, sources)
        self.assertGreater(report["reconstructed"], 0)
        self.assertEqual(sum(report["winners"].values()), report["reconstructed"])
        self.assertLess(np.mean(abs(out[:,:,0].astype(float)-truth)), np.mean(abs(truth.astype(float)-125)))

    def test_repeat_and_foreground_are_not_evidence(self):
        base = np.full((36, 36, 3), 100, np.uint8)
        for flag in (0, 1):
            valid = np.full(base.shape[:2], flag, np.uint8)
            src = ("copy", base, valid, np.eye(3), 1.)
            result, report = refine(base, [src, src, src])
            self.assertEqual(report["reconstructed"], 0)
            np.testing.assert_array_equal(result, base)

    def test_bilinear_splat_preserves_mass(self):
        total, mass = splat(np.array([[1.25, 2.5]]), np.array([3]), np.array([2]), (5, 5))
        self.assertAlmostEqual(mass.sum(), 2)
        self.assertAlmostEqual(total.sum(), 6)
        self.assertAlmostEqual(mass[2, 1], .75)

    def test_rgb_requires_agreement(self):
        a = np.full((6, 8, 3), [.15, -.3, 0], np.float32)
        np.testing.assert_array_equal(color_field([a, a]), 0)
        g = color_field([a, a, a, -a])
        self.assertTrue((g[:,:,0] > 0).all())
        self.assertTrue((g[:,:,1] < 0).all())
        self.assertLessEqual(float(abs(g).max()), .120001)
