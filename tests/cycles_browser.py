"""Optional end-to-end bake. Pass a Python interpreter with Blender's bpy."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walkframe.cameras import read, write
from walkframe.publish import ROOT, build
from walkframe.relight import relight


def exercise(run, python):
    spec = read(ROOT / "examples/gallery.json")
    for o in spec["objects"]:
        if o["kind"] == "box":
            o["bakeStep"] = 0.09
        if o["id"] == "floor":
            o["surface"] = {"kind": "wood", "repeat": [4, 5]}
    spec["lighting"] = {
        "emitters": [
            {
                "position": [0, 2.4, 0],
                "target": [0, 0, 0],
                "width": 0.8,
                "height": 0.3,
                "watts": 12,
            }
        ]
    }
    write(run / "scene.json", spec)
    relight(run, cycles_python=python, samples=4, views=0)
    build(run)
    glb = (run / "delivery/tour.glb").read_bytes()
    info = json.loads(glb[20 : 20 + int.from_bytes(glb[12:16], "little")])
    primitives = [p for m in info["meshes"] for p in m["primitives"]]
    assert all("COLOR_0" in p["attributes"] for p in primitives)
    assert any(
        "metallicRoughnessTexture" in m["pbrMetallicRoughness"]
        for m in info["materials"]
    )
    print("Baked gallery export OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), sys.argv[1])
