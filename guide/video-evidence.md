# Optional multiview fitting with SAM 2 and Video Depth Anything

Use this experiment on an existing, calibrated reconstruction. Pick one short,
continuous shot with useful parallax and inspect the original footage. The
outputs are masks, scale-aligned camera depth and a bounded mesh proposal.
The standard reconstruction workflow has no dependency on either model.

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

Video Depth Anything returns `relative.npy` with shape `[frame, y, x]`.
`calib.json` gives one affine inverse-depth fit per frame. For predicted
response `d`, use `Z = 1 / (scale*d + offset)`. Scale follows the camera solve.
Nonpositive inverse depth maps to NaN. Calibration uses registered sparse
observations with small reprojection error away from depth and mask seams.
Every fifth track ID is reserved for the median relative depth check.
Inspect errors over time and by region. A small whole-frame error can hide
object-specific bias. The script refuses frames with insufficient support.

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
    (views[i], masks[i, 0], aligned_depth(relative[i], calibration[i]))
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
