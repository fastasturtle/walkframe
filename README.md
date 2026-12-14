# Walkframe

An agent starter kit for turning ordinary RGB videos into an editable, textured 3D space and an offline, free-roaming first-person viewer. One request triggers repeated visual review, scene-specific coding, material experiments and rerendering by the agent.

## Give the agent a video

1. Open this checkout in a coding agent that reads [AGENTS.md](AGENTS.md).
2. Attach a clip, give its local path, or put clips in `input/`.
3. Start the session. If the client requires a message, **“Go”** is enough.

An agent that does not read repository instructions automatically can be pointed to `AGENTS.md`. The user does not need to specify a reconstruction technique, camera position, floor plan or dimensions. Files on disk alone do not start an agent.

The agent authors the actual scene, inspects source frames and makes corrections. This repository provides tools for camera solving, geometry estimation, masked texturing, tests and packaging. It does not contain a pretrained video-to-room model. The intended quality is an ambitious target, and results depend on coverage, camera motion and agent capabilities.

## What you get

- A [live preview](guide/preview.md) at the start of the run. Follow camera paths, wireframes, depth maps and comparisons. Pause to zoom in or browse the history. Replay the process offline after the run ends.
- A standalone HTML file with free movement, a live floor plan, an orbit view with a movable pivot, an optional point cloud, measurement and a source/render comparison slider.
- A calibrated video and render comparison with playback, a draggable wipe and downloadable frame pairs when original footage and FFmpeg are available. Use **V** to open it.
- An editable GLB with embedded textures and named parts.
- A local working scene, calibration data, coverage masks, comparison images and a record of what was estimated.

The default location is `runs/<name>/delivery/`. Raw footage, reconstructions and outputs stay local. The comparison viewer embeds selected frames. Click **History** or press **H** in the walkthrough to open the live timeline. A completed walkthrough includes its offline replay when a preview was started. Use `build --private` to omit embedded video, history, comparison images, camera tracks and the point cloud. Review the textures and geometry before sharing any output.

## Try the viewer without footage

Use Python 3.11–3.14 with wheels available for PyCOLMAP, Node 20+ and a WebGL2-capable Chrome or Chromium. On macOS or Linux:

```sh
bash scripts/setup.sh
source .venv/bin/activate
mkdir -p runs/demo
cp examples/gallery.json runs/demo/scene.json
python -m walkframe runs/demo build
```

Open `runs/demo/delivery/tour.html`. The synthetic gallery demonstrates the scene API. Source comparisons and points become available with real cameras and images. Hold **WASD** to move relative to your view, **Q/E** to lower or raise it and **Shift** to move faster. Drag to turn, scroll to zoom and use **←/→** to turn without a mouse. The on-screen keys also work by touch. In **Model** and **Points**, WASD moves the orbit center along with the camera. Each mode remembers its view. Use **↺** to reset the active mode. Press **M** and select two surfaces to measure. Measurements are in scene units unless you supply a scale.

For manual setup, install `requirements.txt` in a virtual environment, run `npm ci`, and install a browser with `python -m playwright install chromium`. Set `WALKFRAME_CHANNEL=chromium` for Playwright's browser or `WALKFRAME_CHANNEL=chrome` for local Chrome. Once dependencies are installed, reconstruction and viewing run locally.

## Field manual

| Guide | Purpose |
| --- | --- |
| [Live preview](guide/preview.md) | Local progress images, custom callbacks and replay controls |
| [First pass](guide/first-pass.md) | How an agent handles a bare video attachment |
| [Iteration playbook](guide/iteration.md) | How the agent invents and verifies scene-specific improvements |
| [Construction review](guide/construction.md) | Per-instance crops, structural changes, fitting and comparison across saved passes |
| [SAM 2 and video depth](guide/video-evidence.md) | Scene-wide local mask tracking, depth alignment, attachment checks and per-instance selection |
| [Workflow](guide/workflow.md) | Commands and the agent's scene-building loop |
| [Scene format](guide/scene.md) | Coordinate frames, independent parts and custom geometry |
| [Appearance](guide/appearance.md) | Visibility masks, local registration, material detail and lighting |
| [Camera playback](guide/flight.md) | Video and render comparison, calibrated evaluation pairs, parallax checks and optional lighting |
| [Research directions](guide/experiments.md) | Nine experiments with original sources, costs and validation criteria |
| [Quality](guide/quality.md) | Acceptance checks, comparison metrics and lessons from a real room |
| [Recovery](guide/recovery.md) | Remedies for weak registration, drift, broken textures and browser problems |

## Development

```sh
python -m unittest discover -s tests
npm test
python tests/smoke.py
python tests/preview_browser.py
python tests/flight_browser.py  # needs FFmpeg with libx264 and H.264 playback
```

The smoke test creates a temporary synthetic scene and checks foreground occlusion, texture isolation, stale geometry detection, per-instance comparisons across different builders, mobile navigation, a private build and GLB export. See `python -m walkframe RUN --help` for the CLI.

You can replace any part of the starter. Keep a comparable baseline and show that the result improves on the actual footage.
