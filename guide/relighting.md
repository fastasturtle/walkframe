# Match lighting and surface detail to the footage

Use this after the geometry and texture review. Preserve the baseline HTML, GLB and measurements first. All options here are local. A finished tour works without Python or Blender.

## Quick calibration

Run from the checkout in the activated environment. Substitute your run directory for `runs/studio`.

```sh
R=runs/studio
python -m walkframe "$R" relight --views 12
python -m walkframe "$R" build
python -m walkframe "$R" frameset --split fit
```

This fits one shared RGB multiplier per active light across the selected views. The default WebGL path uses the hemisphere, directional light and point lights in order. It retains the original scene parameters in `scene.json`. Calibrated browser lights do not travel with the GLB. Use the Cycles path below for portable diffuse shading.

Use at least four usable fit cameras. The command samples up to the requested count per clip and excludes skipped and check frames. It reserves every fourth selected image, starting with the second, for validation. It renders a fixed component and isolated contributions, fits bounded gains in linear RGB with robust residual weights, and renders again. A candidate must reduce mean absolute display error on both subsets. Inspect `relight.json` for the acceptance decision, gains and individual errors. Validation here is for model selection. Keep the final check split separate.

## Author a material

This example describes a tabletop. The same fields can be applied to an existing object.

```json
{
  "id": "desk.top",
  "kind": "box",
  "position": [0, 0.73, 0],
  "size": [1.2, 0.04, 0.7],
  "radius": 0.006,
  "color": "#cfa77e",
  "bakeStep": 0.035,
  "surface": {"kind": "wood", "repeat": [3, 2], "seed": 7, "relief": 0.0006}
}
```

Choose `wood`, `fabric`, `paint` or `metal`. Profiles generate repeatable height and roughness detail in UV space. Keep the actual colour or photograph on the object. `repeat` sets tile counts along U and V, independent of the photograph. For a known plane divide its dimensions by the desired swatch size. `relief` is the bump amplitude in metres when `metersPerUnit` is specified, otherwise in scene units. Set object-level `roughness` and `metalness` to override the base finish. Use lit materials and UVs. Inspect the result at several distances, especially fine fabrics. The GLB includes metallic/roughness maps. Bump detail depends on viewer support.

### Remove illumination from a photo

Set `"delight": 0.55` on an object with a local texture or an accepted baked map. The strength ranges from zero (unchanged) to one. The build estimates a smooth luminance field in linear colour, limits the gain and preserves local patterns, alpha and original files. Pixels outside bake coverage and transparent areas are excluded from the estimate. A textured panel with a surface profile or positive correction defaults to lit. Avoid `unlit: true` for a surface that should receive light.

Test one wall or cabinet first. Compare the same angled view with and without correction. Avoid removing intentional painted gradients, screens and genuine colour changes. Sharp shadows and reflections may remain.

## Optional Cycles bake

The offline baker runs on CPU in a separate Python environment. Tested with Python 3.13 and Blender's `bpy` 5.3.1 wheel. Use a compatible wheel for your platform. No change to the default installation is required.

```sh
python3.13 -m venv .venv-cycles
.venv-cycles/bin/python -m pip install 'bpy>=5,<6' numpy
```

1. Define real fixtures in [lighting.emitters](flight.md#test-lighting-without-changing-the-model) or `lights`. For rectangular lights set `position`, `target`, `width` and `height`. Place each source just outside the lamp mesh, facing the room. Supply a six-digit hex colour. Use `watts` for the Cycles power. Without it the initial estimate is 24 times the viewer intensity. This is a starting guess. A base fill and each lamp are calibrated independently.
2. Set `bakeStep` on large boxes and panels before baking. Try 0.03–0.08 in a metre-scale room. Smaller values add vertices, up to 256 subdivisions per axis plus rounded edges. Other primitives and custom meshes use their existing vertices. Use positive scale and check that normals face the side you want to light.
3. Rebuild any camera-projected maps with `bake` after scene changes. Then run the following commands.

```sh
python -m walkframe "$R" relight --cycles-python .venv-cycles/bin/python --samples 48 --views 24 --local
python -m walkframe "$R" build
python -m walkframe "$R" frameset --split fit
```

For a scene with no cameras, omit `--local` and use `--views 0`. This bakes the specified lights without photo fitting. The `--local` option estimates extra low-frequency RGB corrections on visible, front-facing surfaces using eroded object masks. It checks the improvement separately before keeping the correction.

Cycles computes direct and indirect diffuse contributions for each light. Bounce colour uses a material average. The final shading is stored as linear vertex colours in the GLB and compressed into the tour. A neutral hemisphere replaces the fitted browser lights to avoid lighting the surfaces twice. Realtime effects and specular reflections depend on the viewer. This is an approximation of the diffuse lighting in a fixed scene. Dark metals, transparent surfaces, small props and sparse geometry need particular care.

Each light costs an extra bake and set of renders. Start with low samples and a few lights, then increase samples to suppress noise. Compare against the original and inspect contact shadows in motion. If the bake itself is worse, move `relight.json` aside and rebuild. The acceptance check compares gains against the initial bake, not against an earlier version of your room. A change to the scene, camera records, geometry implementation or referenced texture bytes invalidates the saved result.
