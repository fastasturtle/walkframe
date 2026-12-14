"""Fit known WebGL lighting from a synthetic capture without Blender."""

import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.baking import raster
from walkframe.cameras import read, write
from walkframe.publish import ROOT, browser, build
from walkframe.relight import relight


def exercise(run):
    spec = read(ROOT / "examples/gallery.json")
    spec["objects"][0].update(surface={"kind": "wood", "repeat": [3, 4]}, bakeStep=0.1)
    write(run / "scene.json", spec)
    build(run, html_only=True)
    (run / "rectified").mkdir()
    views = []
    with browser(run / "delivery/tour.html") as page:
        page.evaluate(
            "walkframe.calibration.set([[.45,.52,.57],[.65,.65,.65],[1,1,1],[1,1,1]])"
        )
        for i in range(9):
            c = dict(
                name=f"{i}.png",
                position=[(i - 4) * 0.09, 1.35, 2.1],
                R=np.diag([1, -1, -1]).tolist(),
                w=280,
                h=180,
                f=160.0,
                clip=0,
                t=i,
                check=i == 8,
                skip=i == 7,
            )
            views.append(c)
            if not (c["check"] or c["skip"]):
                assert cv.imwrite(
                    str(run / "rectified" / c["name"]), raster(page, c, False)
                )
    write(run / "cameras.json", views)
    relight(run, views=9)
    fit = read(run / "relight.json")
    assert fit["accepted"] and len(fit["views"]) == 7, fit
    build(run, private=True)
    glb = (run / "delivery/tour.glb").read_bytes()
    obj = json.loads(glb[20 : 20 + int.from_bytes(glb[12:16], "little")])
    assert any(
        "metallicRoughnessTexture" in m["pbrMetallicRoughness"]
        for m in obj["materials"]
    )
    print("Lighting calibration and surface export OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        exercise(Path(folder))
