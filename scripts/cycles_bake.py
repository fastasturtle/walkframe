"""Run in a separate Python environment with Blender 5's bpy and numpy."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def attribute(mesh, name, data):
    attr = mesh.color_attributes.new(name=name, type="FLOAT_COLOR", domain="POINT")
    attr.data.foreach_set("color", data.ravel())
    return attr


def run(folder):
    spec = json.loads((folder / "job.json").read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.cycles.samples = spec["samples"]
    s.cycles.max_bounces = 3
    s.cycles.diffuse_bounces = 3
    s.cycles.use_adaptive_sampling = False
    s.cycles.sample_clamp_indirect = 4
    s.render.bake.target = "VERTEX_COLORS"
    s.render.bake.use_pass_color = False
    s.render.bake.use_pass_direct = True
    s.render.bake.use_pass_indirect = True
    m = bpy.data.meshes.new("Room")
    obj = bpy.data.objects.new("Room", m)
    s.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    pos = np.fromfile(folder / "positions.bin", np.float32)
    faces = np.fromfile(folder / "faces.bin", np.int32)
    n = len(pos) // 3
    m.vertices.add(n)
    m.vertices.foreach_set("co", pos)
    m.loops.add(len(faces))
    m.loops.foreach_set("vertex_index", faces)
    m.polygons.add(len(faces) // 3)
    m.polygons.foreach_set("loop_start", np.arange(0, len(faces), 3, dtype=np.int32))
    m.update()
    rgba = np.ones((n, 4), np.float32)
    rgba[:, :3] = np.fromfile(folder / "colors.bin", np.float32).reshape(-1, 3)
    attribute(m, "base", rgba)
    lightmap = attribute(m, "light", np.zeros_like(rgba))
    m.color_attributes.active_color = lightmap
    mat = bpy.data.materials.new("Diffuse")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    color = nodes.new("ShaderNodeVertexColor")
    color.layer_name = "base"
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    mat.node_tree.links.new(color.outputs[0], diffuse.inputs[0])
    mat.node_tree.links.new(diffuse.outputs[0], nodes["Material Output"].inputs[0])
    m.materials.append(mat)
    s.world = bpy.data.worlds.new("Black")
    s.world.color = (0, 0, 0)
    lights = []
    for item in spec["lights"]:
        data = bpy.data.lights.new("Source", item["type"])
        if data.type == "AREA":
            data.shape = "RECTANGLE"
            data.size = item["width"]
            data.size_y = item["height"]
        data.color = item["rgb"]
        lamp = bpy.data.objects.new("Lamp", data)
        s.collection.objects.link(lamp)
        lamp.location = item["position"]
        if data.type == "AREA":
            lamp.rotation_euler = (
                (Vector(item["target"]) - lamp.location)
                .to_track_quat("-Z", "Y")
                .to_euler()
            )
        lights.append(data)
    for j in range(len(lights)):
        for i, lamp in enumerate(lights):
            lamp.energy = spec["lights"][i]["watts"] if i == j else 0
        print("Baking light", j + 1, "of", len(lights), flush=True)
        bpy.context.view_layer.update()
        bpy.ops.object.bake(
            type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, target="VERTEX_COLORS"
        )
        lightmap.data.foreach_get("color", rgba.ravel())
        print(np.percentile(rgba[:, :3], [10, 50, 90, 99]), flush=True)
        np.save(folder / f"light-{j}.npy", rgba[:, :3])


if __name__ == "__main__":
    run(Path(sys.argv[-1]).resolve())
