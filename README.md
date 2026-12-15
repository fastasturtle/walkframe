# Walkframe

Turn a phone video of a room into **a 3D walkthrough you can open offline** and **a model you can edit**.

![Walkframe turns a phone video into an editable 3D scene and an offline walkthrough.](.github/walkframe.png)

Explore the room from angles you never filmed. Check the model against the original footage, then try a different furniture layout in a 3D editor.

**Bring a coding agent that can inspect images, edit files and run commands.** Walkframe estimates camera positions, projects textures and renders the scene. The agent builds the walls and objects, then checks them against the footage. You can [try the viewer without an agent](#try-the-viewer-without-a-video).

Tested with **GPT-6.3 Astra** at **Extra High** reasoning effort.

## Reconstruct your first room

Use macOS or Linux with Python 3.11–3.14, Node.js 20+ and npm. You need a compatible PyCOLMAP wheel and a WebGL2-capable browser.

1. **Get the project.** Clone it or download the ZIP from GitHub and unpack it.

   ```sh
   git clone https://github.com/fastasturtle/walkframe.git
   cd walkframe
   ```

2. **Open the folder in your coding agent.** Give it a local video path, or create `input/` and put one or more clips of the same room there. The agent can run the [setup script](scripts/setup.sh) for you.

3. **Start the reconstruction.** If the agent reads [AGENTS.md](AGENTS.md) automatically and your clips are in `input/`, just say **Go**. Otherwise, try this prompt.

   > Read AGENTS.md and reconstruct the room from the videos in input/. Show me the live preview, deliver an offline walkthrough and an editable GLB, and tell me what you had to estimate.

4. **Open the preview link.** Watch the agent compare renders with your video. Choose **Open 3D** once the first walkthrough is ready.

### Filming tips

Walk slowly and keep some of the same objects in view as you move. Take a few steps sideways to reveal depth. Show important objects from several angles. Fast pans, mirrors and hidden surfaces can lead to missing or misplaced details.

A floor plan is optional. For approximate measurements in metres, give the agent one known length, such as the width of a door. Otherwise the viewer uses scene units.

## Open the result

For a run named `studio`, look in `runs/studio/`.

| File | Purpose |
| --- | --- |
| `delivery/tour.html` | Open the finished walkthrough in Chrome or Chromium, offline. |
| `delivery/tour.glb` | Edit named parts and textures in a 3D editor such as Blender. |
| `scene.json` | Revise the [scene description](guide/scene.md). Keep the textures alongside it. |
| `preview/index.html` | Follow the build or replay it later. The agent can also choose a custom path. |

### Walk around and check the reconstruction

| Action | Controls |
| --- | --- |
| Move and look | **W A S D** to move, drag to look, scroll to zoom. On touchscreens, hold the on-screen buttons. |
| Change height or speed | **Q / E** to lower or raise the camera, **Shift** to move faster. |
| Inspect the layout | Choose **Model** to orbit the room or **Points** to see recovered points. **W A S D** moves the orbit center. **↺** resets the view. |
| Check a distance | Press **M**, then select two surfaces. |
| Compare with the recording | **Compare** shows matched stills. **V** opens synchronized playback when available. Choose **Wipe** and drag the divider. |
| See how the scene was built | Press **H** to open the reconstruction history when available. |

If something looks wrong, give the agent a timestamp and a specific correction.

> At 18 seconds the chair blocks the desk in the model. Check its angle from the window and the doorway, then show me both versions.

## Before sharing

**A regular tour can contain your footage.** It may embed selected frames, silent video, history, camera positions and a point cloud. Walkframe runs locally. Check what your coding agent sends to its provider before giving it sensitive material.

Ask the agent for a private build to omit those references, or run the commands below. **Save a copy of the original delivery first.** A rebuild overwrites it.

```sh
source .venv/bin/activate
python -m walkframe runs/studio build --private
```

Check textures and geometry for faces, screens and personal details before sharing either file. The separate preview and working files still contain source material.

## Try the viewer without a video

Run these commands from the project folder to build the [synthetic gallery](examples/gallery.json). Setup installs the dependencies and downloads Chromium if it cannot find Chrome.

```sh
bash scripts/setup.sh
source .venv/bin/activate
mkdir -p runs/demo
cp examples/gallery.json runs/demo/scene.json
python -m walkframe runs/demo build
```

Open **`runs/demo/delivery/tour.html`** and walk around the pedestal. This example starts from a hand-authored scene. Footage comparisons and camera points require a real capture.

- **Browser trouble?** Run `python -m playwright install chromium` and `export WALKFRAME_CHANNEL=chromium` in the activated environment. See [troubleshooting](guide/recovery.md).
- **Synchronized playback** requires FFmpeg with libx264 and a browser with H.264 playback.
- **Object accuracy** can be checked against [independent video masks](guide/instance-errors.md). See placement, shape and colour changes side by side for each item.
- **Multiframe textures** are optional. [Recover detail and correct local colour from overlapping views](guide/appearance.md#optional-multiframe-refinement) with `bake --refine`.
- **More realistic lighting** is optional. [Fit lights from video, add surface detail or bake diffuse lighting with Cycles](guide/relighting.md). The finished tour runs without Blender.
- **Optional models** can refine shapes and depth. [SAM 2 and Video Depth Anything Small](guide/video-evidence.md) require separate installation. The setup script downloads no model weights.

<details>
<summary>Developer guides and tests</summary>

Start with the [first pass](guide/first-pass.md), [command workflow](guide/workflow.md) and [scene format](guide/scene.md). Run `python -m walkframe RUN --help` for the CLI. The `build` command expects an existing scene.

- [Progress and replay](guide/preview.md) and [camera playback](guide/flight.md)
- [Iteration](guide/iteration.md), [object construction](guide/construction.md) and [video evidence](guide/video-evidence.md)
- [Materials and lighting](guide/appearance.md), [quality checks](guide/quality.md) and [experiments](guide/experiments.md)

After setup, run the tests from the project folder.

```sh
python -m unittest discover -s tests
npm test
python tests/smoke.py
python tests/preview_browser.py
python tests/relight_browser.py
python tests/flight_browser.py  # requires FFmpeg with libx264 and H.264 playback
```

</details>

## License

Walkframe is available under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for the viewer, tools and optional models. Use footage and textures you have permission to share.
