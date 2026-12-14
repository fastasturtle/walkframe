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
- `stops` gives label, position, yaw, pitch and optional vertical `fov` in degrees. Prefer a single, easily understood path at constant height. Let the viewer turn to inspect lateral details. Put original shooting positions in Compare rather than making users zigzag.
- `lights` takes point lights with position, color, intensity and falloff distance. `ambient`, `key`, `pointSize` and camera `near` are optional.
- `compare` is an optional list of registered image names. Include diagnostic fit views as well as checks. If absent, up to 12 check views appear. Review evaluates all check views plus the named comparisons.

| Kind | Geometry |
| --- | --- |
| box | `size: [width,height,depth]` and optional rounding radius |
| sphere | radius, then optional nonuniform scale |
| cylinder | top radius, optional bottom radius, height, Y axis |
| tube | path of 3D points plus radius |
| panel | four world corners in the same order as marks |

Each object accepts `position`, `rotation` (X,Y,Z values applied in YXZ order), `scale`, `color`, `metalness`, `roughness`, `texture` (relative path inside the run), `unlit`, `shadow` and `roof`. Roof parts disappear in orbit and do not cast the directional shadow. A textured panel defaults to unlit. Leave its tint white unless deliberate. Keep baked panels in world coordinates without extra transforms.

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

## Modeling beyond boxes

Extend `viewer/scene.js` or generate geometry in a run-specific local module. For a molded chair, sweep a thin shell along a side profile, bend the back across its width, round its corners and add independent slim leg tubes. Give each copy its own pose. For a bowl, lathe the actual profile and include an inner wall. For a sink, cut a real opening and add the basin below. For a coffee machine, separate the screen housing, recessed dispenser, tray and hopper. Check attachment and support with world-space bounds after transforms.

Keep the IDs used for masks stable. If you add child hierarchies, update traversal, inventory, picking, mask rendering and GLB export together. The default mesh builder assumes one direct child per object.
