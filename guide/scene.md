# Coordinates, marks and the editable scene

## Camera contract

Each record in `cameras.json` holds a relative image name, clip and frame indices, time in seconds, rectified width and height, focal length in pixels, camera center in world space, world-to-camera rotation `R` and a check flag. For world point X and camera center C, compute `q = R @ (X - C)`. Positive camera Z is forward. Pixels are centered at integer coordinates. The projection is

```text
u = f * q.x / q.z + (w - 1) / 2
v = f * q.y / q.z + (h - 1) / 2
```

All landmarks and crops refer to `rectified/` at native size. Scale clicks back from thumbnails. The viewer converts from right/down/forward to right/up/back by using the columns of `R.T @ diag(1,-1,-1)` as the camera basis. Its vertical field of view is `2 atan(h/(2f))`. The rendering and mask passes share that camera. Verify this with a distant corner and a close prop before changing the geometry.

## Fitting marks

Create `marks.json` under the run. The following numbers illustrate the shape of the data. Use observations from the current clip.

```json
{
  "corner": {
    "c000_00000000.jpg": [325, 280],
    "c000_00000028.jpg": [255, 277]
  },
  "door_face": {
    "c000_00000000.jpg": [[145,80],[370,75],[144,540],[366,539]],
    "c000_00000028.jpg": [[60,85],[278,87],[56,535],[280,538]]
  }
}
```

For panels the order is **top left, top right, bottom left, bottom right** on the physical object. Maintain physical identity if the image is rotated. Prefer at least three well-separated views. Minimize reprojection error and inspect the worst corners. A one-pixel error with tiny parallax can still allow a huge depth range. If a box can slide in depth, fit its side faces too. A panel fit is a parallelogram. For a known rectangle, add an orthogonality constraint or fit one solid from all observations.

## Scene contract

Start from [the synthetic gallery](../examples/gallery.json) as a schema reference. Author a new scene for every run. World Y is up. At zero yaw and pitch the viewer looks along negative Z. Positive yaw looks toward positive X. Angles in the scene are radians. The alignment CLI alone takes yaw in degrees.

- `title` is display text. A positive `metersPerUnit` scales the GLB and ruler. Leave it absent when the scale is unknown. Uncalibrated GLB values then carry arbitrary scene units even though other software may interpret them as meters.
- `objects` is a list of parts with unique string IDs. Every part gets its own visible mask, material and transform. An optional `group` string is for the audit. It does not merge masks or lock transforms.
- `roam` supplies the initial first-person view and walkable area. Put original shooting positions in Compare. A legacy `stops` list supplies only its first entry as a fallback spawn. Without either field the viewer starts in Model or Points.
- `lights` takes point lights with position, color, intensity and falloff distance. `ambient`, `key`, `pointSize` and camera `near` are optional.
- `compare` is an optional list of registered image names. Include diagnostic fit views as well as checks. If absent, up to 12 check views appear. Review also samples fitting frames and excludes skipped frames.

| Kind | Geometry |
| --- | --- |
| box | `size: [width,height,depth]` and optional rounding radius |
| sphere | radius, then optional nonuniform scale |
| cylinder | top radius, optional bottom radius, height, Y axis |
| tube | path of 3D points plus radius |
| mesh | Indexed triangles with local 3D vertices, optional per-vertex normals and UVs |
| panel | four world corners in the same order as marks |

For `mesh`, supply `vertices` as XYZ triples and `triangles` as triples of zero-based vertex indices. Use consistent winding. Supply `uv` pairs for textured meshes and optional `normals` triples, one per vertex. Split vertices at UV seams or sharp creases. The viewer computes smooth normals if omitted. The same triangles drive rendering, IDs, picking and GLB export. Panel baking still requires a panel. Use a local generator for [competing constructions](construction.md) and keep its inputs under the run.

Each object accepts `position`, `rotation` (X,Y,Z values applied in YXZ order), `scale`, `color`, `metalness`, `roughness`, `texture` (relative path inside the run), `unlit`, `shadow` and `roof`. Roof parts disappear in orbit and do not cast the directional shadow. A textured panel defaults to unlit unless it uses a surface profile or a positive de-lighting strength. See [surface, delight and bakeStep](relighting.md). Leave its tint white unless deliberate. Keep baked panels in world coordinates without extra transforms.

```json
{
  "id": "cupboard.front",
  "group": "cupboard",
  "kind": "panel",
  "corners": [[0,2,0],[1,2,0],[0,0,0],[1,0,0]],
  "bake": true,
  "bakeSize": [512,1024],
  "minCoverage": 0.92,
  "exclude": []
}
```

The panel must be just in front of its physical backing, far enough to avoid coplanar depth flicker. Attach a thin side strip if necessary. A tiny label, its host appliance, an adjacent cup, and the rear wall must remain distinct. Provide `useBake: false` to reject a particular map.

## Free roam

```json
{
  "roam": {
    "position": [0, 1.52, 2.45],
    "yaw": 0,
    "pitch": -0.16,
    "fov": 68,
    "speed": 1.5,
    "height": [0.44, 2.28],
    "radius": 0.18,
    "bounds": [-2.45, -2.95, 2.45, 3],
    "obstacles": [[-1.53, -2.26, -0.67, -1.42], [1.015, -0.705, 2.165, 1.145]]
  }
}
```

Position uses XYZ, yaw and pitch use radians, vertical FOV uses degrees and speed uses scene units per second. Bounds and each obstacle are rectangles ordered `[minX, minZ, maxX, maxZ]`. The map shows these footprints, the observer and the camera heading. Bounds also constrain movement. Omitting bounds removes both the outer constraint and the map. Omitting obstacles allows walking through geometry. Check that the initial position clears every solid by at least the positive camera radius.

The starter supports a single floor with a movable eye height. Q and E move within the two Y limits. Obstacles block horizontal travel at every height. For stairs, unusual floor plans or walkable ramps, adapt `viewer/navigation.js` to the scene. The orbit pivot in Model and Points can pass through geometry for detailed inspection. Mode changes preserve the previous viewpoint, and reset applies only to the active mode.

## Modeling beyond boxes

Extend `viewer/scene.js` or generate geometry in a run-specific local module. For a molded chair, sweep a thin shell along a side profile, bend the back across its width, round its corners and add independent slim leg tubes. Give each copy its own pose. For a bowl, lathe the actual profile and include an inner wall. For a sink, cut a real opening and add the basin below. For a coffee machine, separate the screen housing, recessed dispenser, tray and hopper. Check attachment and support with world-space bounds after transforms.

Keep the IDs used for masks stable. If you add child hierarchies, update traversal, inventory, picking, mask rendering and GLB export together. The default mesh builder assumes one direct child per object.
