# Recovery playbook

| Symptom | First experiment |
| --- | --- |
| No cameras register | Verify orientation and focal initialization. Inspect texture and parallax. Use a denser sample, lower the SIFT peak threshold, split cuts or try a better translational interval. |
| A small map is missing | Compare time ranges of every component. Re-sample the gap at native rate. Add manually selected overlapping pairs. A component ID alone does not identify the best map. |
| Mirrors or repeated corridors create false links | Inspect the sparse cloud for duplicated geometry. Remove mismatched pairs, mask reflections and check temporal continuity. |
| A floor slopes or ceiling heights disagree | Recover up from planes and vertical line constraints. Verify one rigid transform across all cameras. Test changing intrinsics or stabilization before bending the room. |
| Pure pan, zoom or one shot | Report the depth ambiguity. Constrain the layout with lines, perspective, object dimensions and contacts. Avoid precise metric claims. Choose a narrower partial walkthrough if appropriate. |
| People or props move | Build the static background from different times. Exclude contaminated pixels. If needed, freeze a moving object once or keep separate observed states. Do not project one person onto several walls. |
| Poster, screen or chair looks smeared | Compare isolated crops. Verify ID, view direction and UV order. Disable projection, reject cross-boundary pixels and use one sharper anchor. Separate different screen states. |
| A small object floats or slides | Split ownership, refit support height, then estimate horizontal displacement. Require multiple views and a second cue such as color or an attached face. A translation can also indicate a size error. |
| Colored bands appear in Compare | Check original bytes against the data URI, browser decode and visible screenshot. Never globally replace strings after embedding. |
| Flicker or clipping | Inspect coincident faces and depth precision. Separate decals from their physical backing. Correct near/far planes for the scene. |
| Inconclusive sweep | Try a more textured crop, wider baseline and clean visibility mask. Do not displace a plain wall to fit noise. |
| Colors improve but the view gets dirty | Inspect high-frequency error, thin edges and a slow camera move. Retain static textures where projection or correction adds ghosting. |
| Browser launch fails | Try an installed browser via WALKFRAME_CHANNEL, then Playwright Chromium with WebGL enabled. Keep the offline HTML and diagnose the actual console error. |
| Large memory or disk use | Choose fewer distributed frames, process masks in batches, reduce an analysis copy with intrinsics scaled consistently, and retain the best original pixels for texturing. |

### A useful retry

An 8.5-second portrait clip in the original experiment split into two maps at 10 fps. Decoding 255 frames at 30 fps, lowering the feature threshold and rerunning geometric verification connected the whole sweep. During the starter-kit test the largest map registered 73 of 85 sampled frames on the first attempt and 255 of 255 on retry. This is a worked example, not a universal camera preset.

```sh
R=runs/room-dense
python -m walkframe "$R" extract --fps 30 --limit 600
python -m walkframe "$R" solve --focal .48 --peak .0038
python -m walkframe "$R" survey
```

If several clips use different fields of view, solve them with separate cameras. A visible physical detail shared across views is stronger evidence than a close timestamp. Where views are disjoint, do not claim a recovered connection between spaces.
