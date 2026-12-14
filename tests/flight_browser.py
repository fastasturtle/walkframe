"""Generate a small, synthetic capture and verify both capture modes offline."""

import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np
from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.cameras import write
from walkframe.flight import encode, frameset
from walkframe.publish import ROOT, browser, build


def exercise(run):
    (run / "rectified").mkdir()
    spec = json.loads((ROOT / "examples/gallery.json").read_text())
    spec["lighting"] = {
        "emitters": [
            {
                "position": [0, 2.4, 1],
                "target": [0, 0, 0],
                "width": 1.2,
                "height": 0.45,
                "intensity": 3,
            }
        ]
    }
    write(run / "scene.json", spec)
    clip = run / "source.avi"
    vid = cv.VideoWriter(str(clip), cv.VideoWriter_fourcc(*"MJPG"), 20, (320, 240))
    assert vid.isOpened()
    for i in range(50):
        im = np.full((240, 320, 3), [130, 50 + i * 3, 40], np.uint8)
        cv.putText(im, str(i), (35, 90), 0, 1.3, (255, 255, 255), 2)
        vid.write(im)
    vid.release()
    src = cv.VideoCapture(str(clip))
    rows = []
    for i in range(50):
        _, im = src.read()
        if i % 4:
            continue
        row = {
            "name": f"f{i}.jpg",
            "index": i,
            "t": i / 20,
            "position": [i * 0.018, 1.35, 1.82],
            "R": np.diag([1, -1, -1]).tolist(),
            "f": 221,
            "radial": 0,
            "clip": 0,
            "w": 320,
            "h": 240,
            "check": i in (8, 24, 36),
        }
        rows.append(row)
        cv.imwrite(str(run / "rectified" / row["name"]), im, [1, 97])
    src.release()
    write(run / "cameras.json", rows)
    encode(run, [clip])
    build(run, html_only=True)
    file = run / "delivery/tour.html"
    with browser(file) as p:
        view = p.evaluate("walkframe.view()")
        p.locator("#flightOpen").click()
        expect(p.locator("#flDegrees")).to_contain_text("°")
        p.locator("#flPlay").click()
        p.wait_for_timeout(760)
        p.evaluate("walkframeFlight.pause()")
        assert p.evaluate("walkframeFlight.at()") > 0.1
        p.locator("#flSplit").click()
        p.locator("#flAO").click()
        p.locator("#flArea").click()
        p.locator("#flNext").click()
        p.wait_for_timeout(450)
        with p.expect_download() as downloaded:
            p.locator("#flSave").click()
        assert cv.imread(str(downloaded.value.path())).shape[:2] == (240, 640)
        p.keyboard.press("Escape")
        expect(p.locator("#flight")).not_to_be_visible()
        assert view == p.evaluate("walkframe.view()")
    frameset(run, 2, "check", effects=True)
    report = json.loads(next((run / "framesets").glob("*/manifest.json")).read_text())
    assert len(report["pairs"]) == 2 and all(
        r["view"]["check"] for r in report["pairs"]
    )
    build(run, private=True, html_only=True)
    assert "data:video/mp4;base64," not in file.read_text()
    print("Synchronized camera, download, private build and review set passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        exercise(Path(root))
