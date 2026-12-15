import json
import struct
import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

from scripts.check_geometry import fingerprint
from walkframe.cameras import write
from walkframe.instances import InstanceReview, measure, summarize


def mask():
    ref = np.zeros((200, 320), np.uint8)
    ref[53:122, 76:99] = 1
    ref[94:122, 99:148] = 1
    return ref


def frame():
    return np.full((200, 320, 3), 101, np.uint8)


class Errors(unittest.TestCase):
    def score(self, model, change=0):
        return measure(mask(), model, frame(), frame() + change)

    def test_move_without_reshaping(self):
        info = self.score(np.roll(mask(), 138, 1))
        self.assertEqual(info["raw_iou"], 0)
        self.assertAlmostEqual(info["shape"], 0)
        self.assertAlmostEqual(info["shift_px"], 138)
        self.assertGreater(info["placement"], 100)
        self.assertEqual(info["appearance"], 0)

    def test_colour_and_shape(self):
        info = self.score(mask(), 43)
        self.assertEqual(info["appearance"], 43)
        self.assertEqual(info["shape"], 0)
        self.assertEqual(info["placement"], 0)
        filled = mask()
        filled[53:122, 76:148] = 1
        self.assertGreater(self.score(filled)["shape"], 20)

    def test_rotate_and_scale(self):
        m = cv.getRotationMatrix2D((110, 93), 30, 1.25)
        b = cv.warpAffine(mask(), m, (320, 200), flags=cv.INTER_NEAREST)
        row = self.score(b)
        self.assertAlmostEqual(row["size"], 25, delta=1)
        self.assertAlmostEqual(row["axis"], 30, delta=2)
        self.assertLess(row["shape"], 6)
        square = mask()
        square[53:125, 76:148] = 1
        self.assertIsNone(measure(square, square, frame(), frame())["axis"])

    def test_missing_tiny_and_clipped_are_not_good_fits(self):
        a = mask() * 0
        self.assertEqual(self.score(a)["status"], "missing")
        a[30:60, 35:39] = 1
        self.assertEqual(self.score(a)["status"], "small")
        a[0, 0] = 1
        self.assertEqual(self.score(a)["status"], "clipped")

    def test_balance_and_pair(self):
        a = dict(self.score(mask()), object="a", name="1", signature="1")
        b = dict(a, object="b", placement=90)
        c = dict(a, name="2", signature="2")
        self.assertEqual(summarize([a, b, c])["mean"]["placement"], 45)
        data = summarize([a, dict(b, status="missing"), dict(c, signature="3")], [a, b, c])
        self.assertEqual(data["unmatched_previous"], [["a", "2"]])
        self.assertEqual(data["objects"]["b"]["lost"], 1)
        self.assertEqual(data["objects"]["a"]["paired"], 1)

    def test_references_and_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            view = {"name": "source.jpg", "check": False}
            inventory = [{"id": "p", "index": 300, "group": "item"}]
            conf = {"<item>": {"ids": ["p"], "masks": {"source.jpg": "source.png"}}}
            write(root / "instances.json", {"objects": conf})
            old = None
            for i in range(3):
                dest = root / str(i)
                ref = mask()
                if i == 2:
                    ref[60, 80] = 0
                cv.imwrite(str(root / "source.png"), ref * 255)
                review = InstanceReview(root, [view])
                labels = np.roll(mask(), i * 7, 1).astype("uint16") * 300
                review.add(dest, inventory, view, frame(), frame(), labels)
                info = review.finish(dest, old)["fit"]["objects"]["<item>"]
                html = (dest / "objects/instances.html").read_text()
                self.assertIn("&lt;item&gt;", html)
                self.assertNotIn("<item>", html)
                if i == 1:
                    self.assertEqual(info["paired"], 1)
                    self.assertAlmostEqual(info["changes"]["shift_px"]["delta"], 7)
                    self.assertIn("Previous aligned", html)
                if i == 2:
                    self.assertEqual(info["paired"], 0)
                old = dest

    def test_shot_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / "instances.json", {"archive": "shot"})
            views = [{"name": "one.jpg", "check": True}]
            write(root / "shot/views.json", views)
            np.savez(root / "shot/masks.npz", masks=mask()[None, None] > 0, names=["a"])
            audit = InstanceReview(root, views)
            audit.add(root, [], views[0], frame(), frame(), mask())
            self.assertEqual(audit.rows[0]["status"], "missing")
            self.assertEqual(audit.rows[0]["split"], "check")
            with self.assertRaises(ValueError):
                InstanceReview(root, [])


class GeometryLock(unittest.TestCase):
    def test_interleaved_attributes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene.glb"

            def build(x=1, color=2, offset=0):
                spec = {
                    "scenes": [{"nodes": [0]}],
                    "nodes": [{"mesh": 0, "translation": [offset, 0, 0]}],
                    "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "COLOR_0": 1}}]}],
                    "bufferViews": [{"byteLength": 48, "byteStride": 24}],
                    "accessors": [
                        {"bufferView": 0, "byteOffset": i, "count": 2, "componentType": 5126, "type": "VEC3"}
                        for i in (0, 12)
                    ],
                }
                meta = json.dumps(spec).encode()
                meta += b" " * (-len(meta) % 4)
                data = struct.pack("<12f", 0, 0, 0, color, 0, 0, x, 0, 0, 0, 0, 0)
                head = struct.pack("<4sIII4s", b"glTF", 2, 28+len(meta)+48, len(meta), b"JSON")
                path.write_bytes(head + meta + struct.pack("<I4s", 48, b"BIN\0") + data)
                return fingerprint(path)

            self.assertEqual(build(), build(color=9))
            self.assertNotEqual(build(), build(x=3))
            self.assertNotEqual(build(), build(offset=3))
