"""Feed history, local privacy and independent progress writers."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2 as cv
import numpy as np

from walkframe.cameras import sheets
from walkframe.illustrations import cloud, ownership, sweep_chart
from walkframe.preview import active, broadcast, finish, post, read_feed, start, status


class PreviewTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.run_dir = Path(root.name) / "two clips"
        self.img = np.full((64, 80, 3), [177, 124, 83], np.uint8)

    def test_feed_and_portable_replay(self):
        run = self.run_dir
        broadcast(run, lambda: self.fail("Inactive callback ran"), "unused")
        self.assertFalse(run.exists())
        page = start(run, "</script><img src=x>", out=run.parent / "demo.html")
        self.assertIn("two%20clips/preview/", page.read_text())
        folder = run / "frames"
        folder.mkdir()
        original = folder / "frame.png"
        cv.imwrite(str(original), self.img)
        sheets(run, [{"name": original.name, "clip": 0, "index": 4, "t": 0.15}])
        self.assertEqual(read_feed(run)["items"][0]["stage"], "Footage")
        post(run, original, "First")
        post(run, original, "First")
        cv.imwrite(str(original), 255 - self.img)
        post(run, original, "Second")
        status(run, "Calculating")
        data = read_feed(run)
        self.assertEqual(data["status"], "Calculating")
        self.assertEqual(len(data["items"]), 3)
        self.assertNotEqual(data["items"][1]["src"], data["items"][2]["src"])
        archive = run / "history.html"
        finish(run, archive)
        self.assertFalse(active(run))
        content = archive.read_text()
        self.assertIn("data:image/jpeg;base64,", content)
        self.assertNotIn("</script><img", content)
        self.assertNotIn(str(run), content)
        self.assertNotIn("frame.png", content)
        with self.assertRaises(ValueError):
            post(run, original, "Too late")
        start(run)
        self.assertEqual(len(read_feed(run)["items"]), 3)

    def test_parallel_writers(self):
        run = self.run_dir
        start(run)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: post(run, self.img, str(i)), range(12)))
        self.assertEqual(
            sorted(int(item["caption"]) for item in read_feed(run)["items"]),
            list(range(12)),
        )

    def test_output_protection(self):
        out = self.run_dir.parent / "viewer.html"
        out.write_text("Other project")
        with self.assertRaises(FileExistsError):
            start(self.run_dir, out=out)
        self.assertEqual(out.read_text(), "Other project")

    def test_illustrations(self):
        self.assertEqual(ownership(np.array([[0, 65534]], np.uint16)).shape, (1, 2, 3))
        self.assertEqual(cloud([[0, 1, 1, 25, 26, 27]], []).shape, (1000, 1600, 3))
        series = {"scores": [0.1, 0.5, None], "peak": 1}
        self.assertTrue(
            sweep_chart({"offsets": [-1, 0, 1], "subsets": [series, series]}).any()
        )
