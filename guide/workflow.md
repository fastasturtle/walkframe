# From clips to a finished space

The following is a worked order of operations. Adapt it to the capture. The agent runs these commands and authors the missing scene without handing the work back to the user.

## 1. Inventory, decode and solve

Work from the checkout root. Activate the environment. Use a new run name for every sampling or lens hypothesis.

```sh
R=runs/room-a
python3 -m walkframe "$R" preview --title "Room A"
source .venv/bin/activate
python -m walkframe "$R" extract --fps 8 --limit 360
python -m walkframe "$R" solve --focal 0.65 --threads 6
python -m walkframe "$R" survey
```

Give the user the [preview link](preview.md) immediately after starting the feed. Keep the same run path in every command. Without explicit paths, extraction reads `input/`. Alternatively use `python -m walkframe "$R" extract /path/a.mov /path/b.mp4 --fps 10`. Sampling is approximate for variable frame rates. Each clip has a separate limit. Decode locally at native resolution. Preserve original timestamps and frame numbers. Keep audio and location metadata out of the viewer.

Open the contact sheets. Record a terse **object ledger** with stable ID, count, support, visibility intervals, likely material, motion and certainty. Note objects in front of other objects, whether a screen changed, and what is missing. Do a second inventory from the opposite direction. A foreground item can obscure an entire shelf in one view.

The solver uses CPU SIFT, sequential pairs and appearance-based revisit candidates, geometric verification and incremental bundle adjustment. One SIMPLE_RADIAL camera is fitted per clip. The focal argument is an initial guess in units of the long image side. Try 0.45–0.55 on wide phone footage. Inspect focal estimates, orientation, interval coverage, repeated paths and discontinuities. The largest map is selected provisionally. A map with many frames can still be wrong.

## 2. Establish the world frame

Inspect `survey.html`, `basis.json`, `cloud.json` and the rectified images. The first frame alignment is provisional. Median camera up can tilt a floor if a phone consistently points down. Fit broad floor and wall planes with robust outlier rejection. Check perpendicularity against observed vanishing lines and door jambs. Estimate a common basis and transform cameras and geometry together.

```sh
python -m walkframe "$R" align --component 0 --up 0 -1 0 --yaw 0 --scale 1
```

This example shows the syntax only. Use the actual component and up direction expressed in raw COLMAP coordinates. The export maps raw point p to `scale * basis @ (p - center)`. Optional `--origin X Y Z` is also in raw coordinates. Realign before modeling. It rewrites camera metadata and default check flags. Preserve custom splits separately. Do not count scale twice.

Pick a representative check set before editing. The starter marks every ninth registered frame starting with the fifth in each clip. Prefer contiguous held-out intervals and remove adjacent near-duplicates from fitting with `skip: true`. Keep an additional clip entirely unseen when feasible. For strict independence, estimate its poses against a frozen training map. State whether pose estimation used the full footage.

## 3. Author and refine

Place matching landmark observations in `marks.json`, run `fit`, inspect residuals, then write `scene.json`. See [scene](scene.md). Use frame files as evidence. Large rooms benefit from a plan view, fixed room axes and procedural assemblies. Use a clean hierarchy of independent objects. A useful order is shell, openings, built-ins, seating, small props, cables and trim.

```sh
python -m walkframe "$R" fit
python -m walkframe "$R" build
python -m walkframe "$R" review
python -m walkframe "$R" bake
python -m walkframe "$R" probe --limit 0.15
python -m walkframe "$R" sweep sign --span 0.08
```

`fit` needs marks. `sweep` needs a panel named in the current scene. Search distances are scene units. The limit is a search bound, not an instruction to accept the result. Inspect the paired images and review the worst crops first. `probe` tests individual silhouette translations on one subset and validates on a second subset, both from the fitting set. It approximates depth by the part center. It does not rerender every hypothesis. Check its suggestions by rerendering, including in adjacent views. A boundary hit means the optimum may be outside the search or the model may be wrong. Inspect `audit.json` even if `proposals.json` is empty.

`sweep` tests 31 positions along a panel normal. It scores normalized patch agreement on two distinct sets of cameras. A suggestion must improve over the initial position on both sets. Treat a null candidate as inconclusive. To accept a suggestion, add its vector to all four panel corners and adjust the backing object too. Check supports and collisions.

Use the [scene-wide evidence loop](video-evidence.md#scene-wide-loop) on the registered footage. Save decisions per instance before applying lighting and texture changes.

## 4. Finish the job

Review the [per-instance crops and construction alternatives](construction.md) before final texturing. Compare named groups across passes with `python -m walkframe "$R" compete GROUP 1 2 3`.

Rebuild after every geometry change. Archive earlier candidate scenes and metrics under the run. Each review saves a numbered snapshot under `passes/` and refreshes `review/`. See [the iteration playbook](iteration.md).

```sh
python -m walkframe "$R" bake
python -m walkframe "$R" build
python -m walkframe "$R" review
```

Use the [camera playback workflow](flight.md) for paired evaluations, motion checks and optional display effects. Prepare the final flight before the final build and freeze the preview after all review sets are complete.

Open the HTML and freely explore from the spawn to every accessible area. Turn toward the original camera, then look back. Check the GLB in a separate viewer when available. Run [quality checks](quality.md) before delivering. If a browser cannot be installed, `build --html-only` can still emit the viewer. Explain what you could not verify.

Once the final visual checks are complete, run `python -m walkframe "$R" preview --finish --out "$R/preview/index.html"` to preserve the original link as a standalone replay. If you chose a custom preview path, use that same path here. Finishing also embeds the replay in the current regular walkthrough. Copy the completed HTML after finishing the preview. Test the History button in the copied file.

## Run files

| Path | Meaning |
| --- | --- |
| `frames/`, `frames.json`, `contact-*.jpg` | RGB observations and sampled timeline |
| `colmap.db`, `pairs.txt`, `maps/` | Local feature database and reconstruction components |
| `basis.json`, `rectified/`, `cameras.json`, `cloud.json` | One consistent world frame, fitted cameras, undistorted images and sparse geometry |
| `marks.json`, `landmarks.json`, `scene.json` | Agent observations, triangulation results and editable scene |
| `inventory.json`, `audit.json`, `proposals.json`, `sweeps/` | Part bounds, structural warnings and alignment hypotheses |
| `masks/`, `baked/` | Visible surface IDs, texture candidates and coverage |
| `passes/`, `review/`, `comparisons/`, `delivery/` | Saved iterations, latest diagnostics, comparisons across builders and distributable artifacts |
