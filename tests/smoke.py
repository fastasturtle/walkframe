"""Offline viewer, reprojection, foreground exclusion and GLB round trip."""

import json
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.baking import bake, raster, review
from walkframe.cameras import read, write
from walkframe.competition import compare
from walkframe.preview import read_feed, start
from walkframe.publish import ROOT, browser, build, geometry_digest
from walkframe.visuals import layer


def check_notices(file):
    html = file.read_text(encoding="utf-8")
    for path in ("LICENSE", "node_modules/three/LICENSE", "viewer/LTC-LICENSE.txt"):
        assert (ROOT / path).read_text(encoding="utf-8") in html, path


def smoke(run):
    start(run)
    (run / "rectified").mkdir()
    spec = {
        "title": "Panel </script> V7/V8 test",
        "objects": [
            {
                "id": "sign",
                "kind": "panel",
                "corners": [[-1, 0.7, -3], [1, 0.7, -3], [-1, -0.7, -3], [1, -0.7, -3]],
                "bake": True,
                "bakeSize": [256, 180],
                "unlit": True,
            },
            {
                "id": "foreground",
                "kind": "box",
                "size": [0.28, 1.3, 0.15],
                "position": [0, 0, -2],
                "color": "#fa1111",
                "unlit": True,
            },
        ],
        "roam": {
            "position": [-0.5, 0, 0],
            "speed": 1.8,
            "bounds": [-2, -2.8, 2, 2],
            "obstacles": [[-0.2, -2.1, 0.2, -1.9]],
            "radius": 0.12,
        },
    }
    write(run / "scene.json", spec)
    cams = []
    for i, x in enumerate(np.linspace(-0.9, 0.9, 11)):
        name = f"frame{i}.jpg"
        cam = {
            "clip": 0,
            "name": name,
            "w": 480,
            "h": 320,
            "f": 341,
            "t": i / 10,
            "position": [float(x), 0, 0],
            "R": np.diag([1, -1, -1]).tolist(),
            "check": i in (2, 8),
        }
        cams.append(cam)
        img = np.full((320, 480, 3), [125, 179, 67], dtype=np.uint8)
        cv.putText(
            img,
            "NORTH",
            (round(179 - 341 * x / 3), 159),
            0,
            0.8,
            (250, 250, 250),
            2,
            cv.LINE_AA,
        )
        cv.imwrite(str(run / "rectified" / name), img)
    write(run / "cameras.json", cams)
    write(run / "cloud.json", [[0, 0, -3, 25, 25, 25]])
    # Paint the occlusion into the source images as an independent red layer.
    build(run, html_only=True)
    file = run / "delivery/tour.html"
    check_notices(file)
    with browser(file) as p:
        before = raster(p, cams[5], True)
        color = raster(p, cams[5], False)
        for style in ["depth", "wireframe", "normals"]:
            image = layer(p, cams[5], style)
            assert image.shape == color.shape and image.std() > 1
        assert np.array_equal(before, raster(p, cams[5], True))
        assert np.array_equal(color, raster(p, cams[5], False))
        for i, v in enumerate(cams):
            labels = raster(p, v, True)
            assert set(np.unique(labels)) == {0, 1, 2}
            if i == 5:
                assert labels[160, 240] == 2 and labels[160, 175] == 1
            path = run / "rectified" / v["name"]
            img = cv.imread(str(path))
            img[labels == 2] = [0, 0, 255]
            cv.imwrite(str(path), img)
    bake(run)
    report = read(run / "baked/index.json")["maps"]["sign"]
    assert not {"frame2.jpg", "frame8.jpg"} & set(report["winners"])
    tex = cv.imread(str(run / report["file"]))
    assert tex[:, :, 2].mean() < 110
    assert (tex[:, :, 2].astype(float) - tex[:, :, 1]).max() < 80
    before = [(run / f).read_bytes() for f in ("scene.json", "cameras.json")]
    bake(run, refine=True)
    entry = read(run / "baked/index.json")["maps"]["sign"]
    assert entry["fusion"]["reconstructed"] > 0
    assert not {"frame2.jpg", "frame8.jpg"} & set(entry["fusion"]["views"])
    fused = cv.imread(str(run / entry["file"]))
    assert fused.shape == (360, 512, 3)
    assert (fused[:, :, 2].astype(float) - fused[:, :, 1]).max() < 80
    assert cv.imread(str(run / "baked/1-coverage.png"), 0).shape == fused.shape[:2]
    assert before == [(run / f).read_bytes() for f in ("scene.json", "cameras.json")]
    # Use independent frame pixels on a fit view outside the usual sample.
    rgb = cv.imread(str(run / "rectified/frame5.jpg"))
    observed = (rgb[:, :, 2].astype(float) - rgb[:, :, 1]) > 120
    cv.imwrite(str(run / "foreground.png"), np.uint8(observed) * 255)
    write(run / "instances.json", {
        "objects": {"foreground": {"masks": {"frame5.jpg": "foreground.png"}}}
    })
    build(run)
    review(run, fit_views=2)
    assert len(read(run / "review/metrics.json")["views"]) == 4
    objroot = run / "passes/0001/objects"
    queue = read(objroot / "index.json")
    assert queue["frames"] == {"fit": 2, "check": 2}
    assert {q["group"] for q in queue["objects"]} == {"sign", "foreground"}
    for record in queue["objects"]:
        for split in ("fit", "check"):
            assert cv.imread(str(objroot / record[split + "_sheet"])) is not None
    glb = (run / "delivery/tour.glb").read_bytes()
    info = json.loads(glb[20 : 20 + int.from_bytes(glb[12:16], "little")])
    assert len(info["meshes"]) == 2 and info["images"][0].get("bufferView") is not None
    # Change one object and keep the comparison poses fixed.
    spec["objects"][1].update(
        color="#1111fa",
        kind="mesh",
        vertices=[
            [-0.14, -0.65, 0.075],
            [0.14, -0.65, 0.075],
            [-0.14, 0.65, 0.075],
            [0.14, 0.65, 0.075],
        ],
        triangles=[[0, 1, 2], [2, 1, 3]],
    )
    write(run / "scene.json", spec)
    try:
        review(run, fit_views=2)
    except ValueError as exc:
        assert "Rebuild" in str(exc)
    else:
        raise AssertionError("Review accepted stale geometry")
    build(run)
    review(run, fit_views=2)
    passes = run / "passes"
    assert read(passes / "0001/scene.json")["objects"][1]["color"] == "#fa1111"
    assert read(passes / "0002/metrics.json")["previous"] == "0001"
    assert all("delta" in row for row in read(passes / "0002/metrics.json")["views"])
    assert len(list((passes / "0002").glob("compare-*.png"))) == 4
    metrics = read(passes / "0002/objects/instances.json")
    assert metrics["fit"]["objects"]["foreground"]["paired"] == 1
    assert (passes / "0002/objects/instances.html").is_file()
    contest = compare(run, "foreground", [1, 2], True)
    assert len(contest["fit"]["views"]) == 2 and len(contest["check"]["views"]) == 2
    assert len(list((run / "comparisons").glob("*/*.jpg"))) == 2
    with browser(file) as p:

        def move(key):
            p.keyboard.down(key)
            p.wait_for_timeout(420)
            p.keyboard.up(key)
            p.wait_for_timeout(90)

        def view():
            return p.evaluate("walkframe.view()")

        assert view()["mode"] == "walk"
        move("w")
        eye = view()["eye"]
        assert eye[2] < -0.04
        p.locator("#compare").click()
        p.evaluate(
            "async()=>{await Promise.all(Array.from(document.images, i=>i.decode()))}"
        )
        move("s")
        assert view()["eye"] == eye
        p.locator("#after").click()
        p.locator("#exit").click()
        p.locator("#orbit").click()
        initial_view = view()
        move("a")
        end = view()
        assert initial_view["target"] != end["target"]

        def offset(v):
            return np.subtract(v["eye"], v["target"])

        np.testing.assert_allclose(offset(initial_view), offset(end), atol=1e-6)
        p.locator("#cloud").click()
        p.locator("#orbit").click()
        np.testing.assert_allclose(view()["target"], end["target"])
        p.locator("#walk").click()
        p.set_viewport_size({"width": 390, "height": 780})
        assert view()["eye"] == eye
        p.locator("#resetView").click()
        assert view()["eye"] == [-0.5, 0, 0]
        btn = p.locator('[data-move="KeyD"]').bounding_box()
        p.mouse.move(btn["x"] + 9, btn["y"] + 9)
        p.mouse.down()
        p.wait_for_timeout(520)
        p.mouse.up()
        assert view()["eye"][0] > -0.48
        assert not p.evaluate("document.body.scrollWidth>innerWidth")
    glb = (run / "delivery/tour.glb").read_bytes()
    info = json.loads(glb[20 : 20 + int.from_bytes(glb[12:16], "little")])
    assert len(info["meshes"]) == 2
    assert (
        info["accessors"][info["meshes"][1]["primitives"][0]["indices"]]["count"] == 6
    )
    build(run, private=True, html_only=True)
    check_notices(file)
    with browser(file) as p:
        assert p.evaluate("walkframe.geometryDigest") == geometry_digest(run)
        assert p.locator("#compare").is_disabled()
        assert p.locator("#cloud").is_disabled()
    stages = {item["stage"] for item in read_feed(run)["items"]}
    assert {
        "Masks",
        "Wireframe",
        "Depth",
        "Contours",
        "Construction",
        "Normals",
        "Texture",
        "Fit",
        "Check",
        "Compare · fit",
        "Object · fit",
        "Build",
    } <= stages, stages
    print("Browser smoke test passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        smoke(Path(temp))
