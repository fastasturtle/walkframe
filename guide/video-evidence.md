# Scene-wide fitting with SAM 2 and Video Depth Anything

After a calibrated baseline exists, cover the whole place in short, overlapping shots. These models supply independent masks and relative depth from local RGB images. The agent links them to mesh instances, supplies scene-specific constraints and tests proposals. No pretrained geometry weights or extra runtime requirements are bundled with the viewer.

## Scene-wide loop

1. **Freeze the baseline.** Save the exact viewer, model, textures, camera records, lighting states and relevant generator code. Define camera subsets for fitting, candidate selection and a final check. Prefer another clip or disjoint intervals for final checks. Save which frames were used for prompting. Models can share temporal context. Disclose it when reporting results.
2. **Make a coverage list.** Include structural planes, repeated furniture, smaller props, attached details and high-impact areas without a proxy. Group parts by physical instance and by their support relationships. Mark every group as selected, retained or unsupported and give a reason. Keep the count of frames with usable evidence separate from the count of objects improved.
3. **Run both models across the coverage list.** Process one continuous shot at a time. Choose informative RGB views and mark each instance yourself. Restart the tracker after occlusions or identity swaps. Include negative clicks through openings. Estimate and calibrate depth per frame. Inspect validation residuals, discard unreliable depth and continue using masks where possible. Publish example masks, depth and rejected fits to the local preview. Label predicted quantities.
4. **Fit separately and test the assembly.** Use the three candidates below. Constrain support heights and contacts, and share a shape across repeated instances where warranted. Score visible regions at exactly the same poses. If the original and observed silhouettes have little overlap, a small local fit may be trapped. Check the identity, lens and camera first. Triangulate a few independent points for a new initialization. If this contradicts an enclosing plane, verify that plane from other angles before moving the object.
5. **Accept cautiously.** Retain the baseline for insufficient evidence. Use the best supported construction in each region. Evaluate any single surface shared by multiple objects as one physical constraint. Inspect attached labels, opening boundaries, supports and shadows in a close view, an oblique view and a short camera sweep. A lower global error can conceal one broken feature.
6. **Rebuild and compare.** Recalculate normals, depth and ID buffers, newly occluded surfaces, affected textures, lighting, shadows, bounds and navigation. Check the geometry separately at fixed lighting before any appearance correction. Then compare the complete versions. Preserve camera and lighting controls across the version toggle or paired views. Check the exported GLB separately. Keep measurements and source variants under the run.

## Local setup

Use a separate environment for inference. Point `SAM` and `VDA` at local
source checkouts of [SAM 2](https://github.com/facebookresearch/sam2) and
[Video Depth Anything](https://github.com/DepthAnything/Video-Depth-Anything).
Obtain the official [SAM 2.1 Hiera Tiny checkpoint](https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt)
and [Video Depth Anything Small relative checkpoint](https://huggingface.co/depth-anything/Video-Depth-Anything-Small/resolve/main/video_depth_anything_vits.pth)
separately. Keep models, footage, prompts and runs outside version control.
The scripts load weights from local paths. They do not download data or upload
frames. Run these commands from the checkout root.

```sh
python3.13 -m venv .venv-video
source .venv-video/bin/activate
python -m pip install torch torchvision numpy scipy pillow tqdm hydra-core iopath einops easydict opencv-python-headless
export PYTHONPATH="$SAM:$VDA"
export PYTORCH_ENABLE_MPS_FALLBACK=1
R=runs/shot-a
```

The tested path used Python 3.13, Torch 2.15, torchvision 0.29 and Metal.
Use `--device cpu` or `--device cuda` when appropriate. The predictor uses
full precision and leaves SAM's optional CUDA postprocessing disabled.

## Prepare a shot

Select consecutive registered, rectified JPEGs of the same dimensions.
Use a fresh directory per cut or tracking attempt. Keep 16–32 frames in memory
for a first trial. Images, masks, camera rows and depth must have identical
order and crop. Save camera rows in `views.json` and retain the original
observation IDs in `tracks.npz`. For example, with a solved run:

```python
import json
from pathlib import Path

source, dest = Path("runs/room-a"), Path("runs/shot-a")
views = json.loads((source / "cameras.json").read_text())
rows = sorted((v for v in views if v["clip"] == 0), key=lambda v: v["index"])[:32]
(dest / "frames").mkdir(parents=True)
for i, v in enumerate(rows):
    original = source / "rectified" / v["name"]
    (dest / "frames" / f"{i:05}.jpg").symlink_to(original.resolve(strict=True))
(dest / "views.json").write_text(json.dumps(rows))
(dest / "tracks.npz").symlink_to((source / "tracks.npz").resolve(strict=True))
```

On an RGB image, specify a box and optional clicks in **rectified pixel**
coordinates. Keep the prompts independent of the model geometry. Save
`prompts.json` with a zero-based frame number. This synthetic example uses
one instance.

```json
{
  "frame": 7,
  "objects": [
    {"name": "stool", "box": [100, 220, 280, 480], "positive": [[155, 260]], "negative": [[196, 403]]}
  ]
}
```

```sh
python -m scripts.video_evidence "$R" sam "$WEIGHTS/sam2.1_hiera_tiny.pt"
python -m scripts.video_evidence "$R" depth "$WEIGHTS/video_depth_anything_vits.pth" --size 294
python -m scripts.video_evidence "$R" align
```

Read `masks.npz` as boolean `masks[frame, object, y, x]` and `names[object]`.
SAM tracks forward and backward from the prompt. Inspect the first and last
views, occlusions, the narrowest parts and every new opening. Look for identity
swaps and changes in whether supported items are included in a mask. Reject
unusable instances or restart on a shorter shot.

Use the reviewed shot directly in [per-object error reports](instance-errors.md) to compare a candidate with its baseline.

Video Depth Anything returns `relative.npy` with shape `[frame, y, x]`.
`calib.json` gives one affine inverse-depth fit per frame. For predicted
response `d`, use `Z = 1 / (scale*d + offset)`. Scale follows the camera solve.
Nonpositive inverse depth maps to NaN. Calibration uses registered sparse
observations with small reprojection error away from depth and mask seams.
Every fifth track ID is reserved for the median relative depth check.
Inspect errors over time and by region. A small whole-frame error can hide
object-specific bias. A frame with insufficient support gets a null calibration entry. Omit its depth term and keep its mask if the mask is usable.

## Fit a candidate

Supply a world-space indexed triangle mesh and a small set of deformation
modes. Keep the frozen baseline. The example uses translations in X and Z in
units appropriate for a roughly room-scale reconstruction. Add modes for
width, height or curvature with explicit support constraints as appropriate.
Use only fit views. Freeze a separate list of check poses before tuning.

```python
import json
from pathlib import Path

import numpy as np
from walkframe.video_evidence import aligned_depth, fit_deformation

root = Path("runs/shot-a")
views = json.loads((root / "views.json").read_text())
calibration = json.loads((root / "calib.json").read_text())
relative = np.load(root / "relative.npy", mmap_mode="r")
masks = np.load(root / "masks.npz")["masks"]
mesh = np.load(root / "object.npz")
vertices, faces = mesh["vertices"], mesh["faces"]
basis = np.zeros((*vertices.shape, 2))
basis[:, 0, 0] = basis[:, 2, 1] = 0.025
fit_ids = [0, 2, 5, 7, 9]  # Replace after inspecting the masks and pose split.
observations = [
    (views[i], masks[i, 0], aligned_depth(relative[i], calibration[i]) if calibration[i] else np.full(relative[i].shape, np.nan))
    for i in fit_ids if not views[i].get("check") and not views[i].get("skip")
]
for label, weight in [("mask", 0), ("joint", 0.25)]:
    p = fit_deformation(vertices, faces, basis, observations, depth_weight=weight)
    np.savez(root / f"{label}.npz", vertices=vertices + basis @ p, faces=faces, params=p)
```

The solver rerasterizes every view on each iteration. A robust silhouette
term uses the signed distance to the observed mask. A second term uses the
aligned depth in smooth interior regions. Each view is normalized separately.
The default renderer handles a single visible mesh. Exclude severe occlusions.
For a large mesh pass a faster `render(vertices, faces, view)` callback returning
positive camera Z and signed triangle IDs, with -1 for background. Triangles
crossing the near plane are skipped. The Jacobian uses the mean deformation
per face, so subdivide coarse geometry for spatially varying modes.

Inspect all bounded parameters, joints, foot contacts and blind spots.
Rebuild normals, shadows, collision bounds and affected bakes. Compare the
baseline, masks-only fit and joint fit with unchanged cameras and lighting.
Report silhouette overlap and RGB edge agreement separately, including the
other shot. Adjacent frames share temporal context. Shared camera solves and
SAM masks are approximate evidence. A manual [construction review](construction.md)
and an offline [playback check](flight.md) are still useful.


## Compare candidates per instance

The high-level helper accepts an indexed world-space mesh, the deformation basis above and two disjoint lists of observations. Use a fresh view name per frame, even across clips. Each row has a camera `view`, a boolean `mask`, and optionally calibrated camera `depth` and `other_z`. Supply the rectified BGR `rgb` image in selection rows. Keep image sizes and pixel coordinates identical. Compute `other_z` from the rest of the scene **excluding the current assembly**. Use zero or infinity for uncovered pixels. Set a small positive tolerance in scene units only if there is measured depth noise. Strong occlusions warrant a new shot.

```python
from walkframe.selection import fit_candidates, validate_assembly

candidates, report = fit_candidates(
    vertices, faces, basis, fitting, validation, depth_weight=0.25
)
proposed = candidates[report["choice"]]
validate_assembly(changed_or_checked_ids, attachments)
```

The helper compares the base mesh with a silhouette fit and, given sufficient aligned observations, a joint fit. It uses paired changes in mask IoU and distance to RGB edges. It penalizes inconsistent gains, meaningful regressions and disagreement with depth on matched views. The default thresholds are conservative heuristics. Record exceptions and inspect the images. With fewer than two fit views or three selection views it retains the baseline. Keep final check views out of both lists. A custom renderer can return camera Z and signed face IDs. Use a compiled rasterizer for large meshes.

`attachments` is an agent-authored mapping from part IDs to the IDs of dependent parts. Include items that live under different scene parents. A curved object's print should share its UVs or follow its curvature. A cutout must follow its insert. Pass all transformed or deliberately verified fixed IDs to the helper. It flags missing relationships, but cannot prove that the surfaces still touch. Verify their actual geometry, seams, standoff and intersections. When replacing an assembly, hide every superseded mesh in the candidate only. Ensure old parts cannot be picked by the ruler or exported with the replacement.
