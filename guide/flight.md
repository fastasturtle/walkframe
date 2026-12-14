# Replay the capture and review the reconstruction

Use the photographer's camera for diagnosis and free roam for inspection of new viewpoints. Keep the two independent. Playback restores the free camera when the dialog closes.

## Prepare a local flight

Solve and align the capture, choose the final split, create the scene and bake visibility. Use the same clip order as extraction. Split shots and lens changes before solving. The example uses two clips. The video encoder needs FFmpeg with libx264. Install it locally when appropriate. The still-image workflow works without FFmpeg.

```sh
R=runs/room-a
python -m walkframe "$R" bake
python -m walkframe "$R" parallax
python -m walkframe "$R" flight /path/first.mov /path/second.mp4
python -m walkframe "$R" build
python -m walkframe "$R" frameset --per-clip 10 --split fit
```

Camera export saves the estimated radial coefficient and tracked observations. If an older run lacks them, preserve the current files and split before re-exporting with the same alignment. Reapply manual check, skip and shot flags. Regenerate the masks and flight after any camera edits. Scene changes only require refreshing affected bakes, the build and evaluation.

The player embeds silent, rectified H.264 footage between the first and last registered frames of each clip. Images outside the registered anchor set may appear, **including frames skipped for fitting**. The video is encoded at a constant frame rate and mapped by decoded index. Variable-rate footage can show small differences in pacing. Inspect fast pans and check that actual frames correspond. Embedded media increases file size. Never send these HTML files, images or manifests outside the user's local environment without permission. A separate `build --private` omits video, history, source comparisons and camera data. It does not erase the local files, earlier exports or mapped textures.

**Camera path** or **V** opens the player. Choose a clip, press space to play or pause and use the time slider. Step between registered anchors with the chevrons. **Wipe** lets the user drag the boundary. **Side by side** shows both views. **Save pair** downloads a PNG. The vertical field of view is computed from `2 atan(h/(2 f))` using the rectified camera. The FOV slider changes a temporary offset in degrees. **Auto** restores the solved camera. A mismatch on one object is weak evidence for changing the field of view across a whole clip.

## Where the poses come from

- Registered poses come from the camera solve. The player interpolates positions and uses spherical interpolation of orientations. It refuses to interpolate between different `shot` values or across gaps longer than 0.6 seconds.
- With `tracks.npz`, nearby intermediate frames can use observed 3D points from both neighboring anchors. Forward and backward optical flow reject inconsistent matches. Robust perspective pose estimation must improve the median pixel residual and pass displacement and inlier checks. Otherwise interpolation remains active. Run `flight --no-refine` for the simpler baseline.
- Tracked in-between poses are for display. They never enter `cameras.json`, the geometry fit or a review set. The browser uses decoded presentation time and can drop rendered frames under load. A finished tour needs no server or GPU compute service.

## Diagnose geometry separately from lighting

Run `parallax` after baking. It uses unskipped fitting views and checks a tracked feature against a world-space panel at two viewpoints. It intersects the first camera ray with the panel, projects the intersection into another view and measures the miss against the observed feature. Inspect `parallax.json` for the number of unique tracks, median error in pixels and quartiles of signed point displacement along the panel normal in scene units. A minimum of eight tracks and a change of viewing direction are required. The report covers untransformed panels with sufficient mask support. No report entry does not imply a good fit.

A graphic can line up perfectly from the front while moving too fast at an angle. The contents of a recessed shelf are one example. Compare separate hypotheses for the front rim, the objects inside and the backing. Check the original frames to distinguish a genuine depth offset from reflections, transparency or a mask covering another object. Run the [construction loop](construction.md) on promising examples. Never move a whole support based solely on a cluster of features that might sit behind it.

## Make review sets for a vision agent

The `frameset` command works on a built viewer with calibrated frames, even before video encoding. It writes a new numbered directory under `framesets/` with full-resolution PNG pairs, six-pair contact sheets, a manifest of exact camera records and vertical field of view, and actual lighting flags. Inspect the sheets and individual PNGs. For each visible defect, record frame identifiers, object, suspected cause, and how to disprove it. Keep the same split, count, field of view, lighting and poses across revisions. Use `review` for per-object overlays and deltas. Only after selecting a candidate, run `frameset --split check`. If a check informs further work, document the reuse and reserve fresh views if possible. Do not describe a shared camera solve as independent ground truth.

```sh
python -m walkframe "$R" frameset --per-clip 10 --split fit --effects
python -m walkframe "$R" frameset --per-clip 6 --split check
```

## Test lighting without changing the model

The base scene starts with both effects off. The viewer can add GTAO for contact shading on supported WebGL2 devices. For rectangular lights, author a `lighting` entry in `scene.json` with emitters near the observed windows or lamp surfaces. Adjust positions, sizes, intensity, radius and thickness for this scene. This example uses a Y-up room.

```json
{
  "lighting": {
    "radius": 0.18,
    "thickness": 0.1,
    "strength": 0.46,
    "emitters": [
      {"position": [1.2, 2.7, 1.8], "target": [1.2, 0.8, 1.8], "width": 1.3, "height": 0.45, "color": "#fff0de", "intensity": 2.4}
    ]
  }
}
```

Use the combined switch in the main view and the individual GTAO and LTC toggles in playback. Inspect shadow halos, highlights, thin objects and temporal stability. Standard and physical materials respond to the rectangular light. Unlit materials do not. Keep baseline numerical comparisons, ID masks and GLB geometry independent of the effects. The GLB does not contain browser postprocessing.
