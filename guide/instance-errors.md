# Measure placement, silhouette and appearance

Use this when the overall render looks right but individual objects still look wrong. A desk covering half the frame and a mouse on top each get one vote. The measurements describe **visible 2D projections**. They cannot establish absolute 3D depth or verify a hidden surface.

## Set up the references

1. Freeze the cameras and their fit/check split. Choose several viewpoints per physical instance. Keep the same definition across passes. For example, exclude a trailing cable in both the photo and the model.
2. Trace the visible object in the rectified video or use [locally tracked masks](video-evidence.md). Inspect holes, occluders, motion blur and changes of identity. Never substitute the renderer's own ID masks for video evidence.
3. Save independent single-channel 8-bit PNGs at the **full rectified frame size**. Use zero outside and 1 or 255 inside. Create `instances.json` in the run directory. Keys are stable physical identities. Each entry selects the matching scene group by default. Override with a different `group` or explicit mesh `ids` if the construction changes.

```json
{
  "objects": {
    "mouse": {
      "group": "desk-mouse",
      "exclude": ["cable"],
      "masks": {
        "frame12.jpg": "observations/mouse-12.png",
        "frame34.jpg": "observations/mouse-34.png"
      }
    },
    "display": {
      "ids": ["lcd", "glass"],
      "masks": {"frame12.jpg": "observations/screen-12.png"}
    }
  }
}
```

For a reviewed SAM shot, place its `views.json` and `masks.npz` together under the run. Use the same camera names and rectified pixels. This configuration loads the shot's named objects. The optional `skip` list omits bad observations of a specific instance.

```json
{
  "archive": "shot-a",
  "objects": {
    "mouse": {"group": "desk-mouse", "skip": ["frame16.jpg"]}
  }
}
```

All paths are relative to the run. The archive uses boolean masks ordered by frame, object, height and width. Avoid huge archives. A shot is loaded into memory for review.

## Run and compare

```sh
python -m walkframe "$R" build
python -m walkframe "$R" review
```

Open `passes/NNNN/objects/instances.html` locally. The report embeds crops of the recording. Keep it private. After editing and rebuilding, run review again. The next report places the source, previous and current renders on a common crop and shows the aligned silhouettes separately. Orange is visible only in the video, blue only in the model, pale green in both. The JSON alongside it records per-view errors, membership, alignment and coverage. The usual review works unchanged without `instances.json`. Additional annotated cameras do not alter the standard whole-frame sample.

| Lower is better | Definition | What to inspect |
|---|---|---|
| Placement | Distance between the two visible centroids divided by the video bounding box diagonal, × 100 | Check `offset_px` (model minus video, right/down positive) across views before moving a part. More than 100% is possible. |
| Size | Absolute deviation of the square root of the model/video area ratio from one, × 100 | Check scale, depth, camera and occlusion. |
| Shape | 100 × (1 − silhouette IoU) after aligning centroids, equalizing areas and fitting an in-plane rotation on a padded 192×192 grid | Inspect profile, openings and proportions. A uniform zoom or a move should have little effect. |
| Axis | Smallest undirected axis correction in degrees | Ambiguous orientations are omitted. The fitted `angle` is a registration parameter, not a physical 3D rotation. |
| Appearance | Mean absolute channel difference in 8-bit RGB on the common eroded interior after alignment | Check lighting, texture and exposure. Symmetry can make the alignment ambiguous. |

The full unaligned overlap is `raw_iou`. Shape ignores internal parts that never change the silhouette. Use [construction review](construction.md) to check those. A change to the silhouette or partial occlusion can itself move the centroid. These diagnostics are complementary, not statistically independent.

## Accept a change

* Start with **fit** views. Use other views for selection and reserve checks for validation. Record whether those checks have already influenced a decision.
* A pair requires the same logical object, camera record, split, decoded source pixels and reference mask. Inspect unmatched references and lost views. Regressions must not disappear behind a better average. A missing object, empty reference, clipped mask, fewer than 128 foreground pixels or a span below 8 pixels is flagged. Very sparse normalized silhouettes are excluded. Appearance needs at least 36 interior pixels.
* Means are computed per object first, then averaged equally over objects with usable measurements. Compare the **paired** changes in `fit` and `check` separately. Each metric has its own sample count. A single view is provisional. If coverage changes, investigate it before accepting a candidate. The reviewer never overwrites the model.
* When only changing textures or lights, save the previous GLB and run the guard below. It exits with status 1 on a difference. It compares geometry attributes, UVs, indices, node transforms and hierarchy in export order while ignoring material and vertex colour changes. Use static, uncompressed Walkframe exports. Reordering equivalent geometry may also change the fingerprint. Check camera files separately.

```sh
python -m scripts.check_geometry "$R/baseline.glb" "$R/delivery/tour.glb"
```
