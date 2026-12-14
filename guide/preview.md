# Let the user follow reconstruction

Start the local page as soon as the run directory is chosen. It only needs standard Python on macOS or Linux. The normal image processing dependencies are needed later when adding images. Share a clickable link to the printed HTML path right away. Do not wait for the first successful solve.

```sh
R=runs/room-a
PAGE="$R/preview/index.html"
python3 -m walkframe "$R" preview --title "Room A" --out "$PAGE"
python3 -m walkframe "$R" status "Preparing the reconstruction tools"
```

The live page opens directly as a local file in Chrome. It checks a small local feed roughly once a second in a foreground tab. No HTTP server, listening port, external library, browser extension or session access is required. Leave the live page and its run directory in place until packaging. If the browser blocks local companion files, deliver the standalone replay at the end.

## Open the timeline over the model

After the first regular `build`, the live page offers **Open 3D**. Click **History** in the walkthrough or press **H**. The timeline opens on top of the current view. Keyboard movement pauses. Close it with **Escape** or **×**. Opening it again preserves the selected frame and zoom. The overlay uses the same feed as the initial preview. Reload the local walkthrough to pick up a newer 3D build. Timeline images update independently.

Run `preview --finish` before copying the final walkthrough elsewhere. This embeds a self-contained snapshot of the timeline into the current `delivery/tour.html`. The optional `--out` also writes a standalone replay. A regular build after finishing embeds the saved replay. Surveys, builds that never started a preview and `build --private` omit the overlay. When resuming a closed run, rebuild the walkthrough after restarting the feed to restore live updates.

## Post the actual work

Run the normal commands against the same directory. With a preview active they automatically add sampled frames, contact sheets, verified feature matches, a point cloud with camera tracks, survey and viewer screenshots, representative mesh masks, accepted textures, depth sweep plots, paired renders, ranked object sheets and construction comparisons. The page shows milestones as each result becomes available. Expensive solver calls can leave the same image on screen for a while.

For a new experiment, include the image you are about to inspect. When a step produces only numbers, draw a useful diagnostic from the real output. For instance, plot projected residuals on a crop or show a surface with and without a proposed change. Pick informative examples. Do not post every decoded frame or entire terminal logs. Use short captions that describe the visible result and label provisional or rejected candidates.

```sh
python -m walkframe "$R" status "Refitting the side profile"
python -m walkframe "$R" post "$R/side-by-side.jpg" "Comparing two profiles" \
  --stage "Geometry" --detail "Original frame / first fit / revised shell"
```

Python code can call the same hook directly. Use a local image path, an OpenCV BGR array or a zero-argument function returning either. A lazy callback is evaluated only while the preview is active. The optional hook reports failures and lets the main computation continue.

```python
from walkframe.preview import broadcast

broadcast(run, lambda: draw_overlay(points), "Projected landmarks", "Alignment")
```

These hooks have no access to the agent UI. A custom tool or a picture inspected outside the normal commands needs an explicit post. Use only the user's project images and intended work products. Keep unrelated inputs, account data and private instructions out of the feed. If the user opts out, skip preview startup and all manual posts.

## Make the work enjoyable to watch

Use the feed to show how the scene comes together. A visual can be worthwhile purely because it makes a surprising part of the process visible. Choose a few moments suited to this capture. Avoid a fixed sequence for every run. When the strip fills with similar tables or crops, switch scale or show the construction behind one of them.

The camera export adds a height-colored plan and sampled viewing directions. Baking alternates representative ownership masks, visible triangles, rendered depth and boundaries. Successive reviews rotate through a layered view, camera-space normals and contour alignment. These extras run only with a live preview and fitting images where applicable. Geometry illustrations use a separate render scene and preserve the original materials, IDs and camera. Preview filtering skips closely similar consecutive automatic images of one stage and limits repetitive automatic bursts. Full diagnostic files and explicit posts remain available. Live playback briefly spaces out arrivals so a burst is easier to follow. Use the filmstrip to inspect everything at your own pace.

For an extra moment between experiments, pick a fitting frame from `cameras.json`. The `plan` command works after camera export. Other modes require a current built viewer. Without `--frame` they choose a middle fitting view.

```sh
python -m walkframe "$R" illustrate plan
python -m walkframe "$R" illustrate layers --frame c000_00000028.jpg
```

| Mode | What the viewer sees |
| --- | --- |
| `plan` | A point cloud seen from above with heights, trajectories and sampled view directions |
| `wireframe` | The mesh triangles visible at that pose, with hidden edges suppressed |
| `depth` | Camera-space depth of the rendered model on a relative color scale for this view |
| `normals` | Different surface orientations encoded as color |
| `edges` | Predicted visible boundaries laid over the actual video frame |
| `layers` | Alignment, mesh, depth and final shading from one camera |

Invent other visuals from the evidence. A section through a dense scan, two sight lines meeting at a landmark, a transparent exploded assembly, a map of which frames supplied texture detail or a before-and-after silhouette can make a long calculation easy to follow. Use a disposable view for exploded geometry. Explain what the colors or lines mean in one short caption. Never present invented intermediate states as measurements. Prefer inexpensive local renders. Do not start an expensive solve solely to fill the timeline.

## Controls and replay

- Use the arrow keys, the filmstrip or a swipe to browse. Scroll over the main image or double-click to zoom. Drag to pan and press **0** to fit.
- Browsing or zooming holds the current image. **Latest** catches up and resumes live updates. **Space** plays or pauses a slideshow. **F** toggles full screen when supported.
- During the run the feed stores independent JPEG snapshots under `RUN/preview/` so rebuilding the same file preserves older versions. It limits the long edge to 4096 pixels. Concurrent writers use a local file lock. Repeating startup retains history. Choose a new run to start fresh.
- At the end, package the same page with all images embedded. Open the finished file to verify it. Archive size grows with the number of images. A completed page starts at the latest image. Click **Replay** to start from the beginning.

```sh
python -m walkframe "$R" preview --finish --out "$PAGE"
```

The normal walkthrough with History and the separate replay contain footage and intermediate artifacts. A private build omits the entire overlay. It does not erase the separate local preview or previous exports. Inspect files before distribution. Never commit images, publish the replay or send it to a third party without authorization.
