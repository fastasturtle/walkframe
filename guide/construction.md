# Check how each object is built

The same overall silhouette can hide a missing opening, an extra cushion, a floating attachment or a step that should be a smooth bend. Give each visible instance its own review. The agent runs both loops below in one session, including writing or replacing the geometry code. The Python commands provide measurements and visual evidence. They never start a second agent or call a remote vision service.

## Inspect the baseline

1. Give parts of the same physical instance a stable `group`, for example `seat-left`. Assign the other instance a different group, even when both share one builder. Keep separate IDs for parts. Give loose items on a support independent groups. Preserve group names when a replacement uses different parts.
2. Freeze intrinsics, poses, resolution, scale, exposure, lights and fit/check flags. Choose fit views that expose the profile, attachment points, openings and supporting surfaces. List important angles in `scene.json` under `compare`. Use `skip` for unusable frames. Keep validation views away from the fit interval.
3. Build and review the current scene. Run from the checkout root with `R` set to the working run.

```sh
python -m walkframe "$R" build --html-only
python -m walkframe "$R" review --fit-views 12
```

Open the latest `passes/NNNN/objects/review.md`. Start with the highest ranked **fit** sheets and inspect every important instance. The review samples up to twelve fitting frames by default, plus named views and checks. Increase coverage or add explicit fit views if a part is small, clipped or visible from a single direction. A missing object has no mask, so reconcile the source inventory against the model separately. Use the full frames to see any displaced objects outside the crops.

Each column aligns the source, render and diagnostic crop. Orange marks observed edges near the visible model. Blue marks its exposed outline, inner boundaries, rendered detail and seams between components. Pale green indicates agreement within two pixels. Check the original frames at full resolution before committing to a thin feature. The overview samples up to three distinct viewpoints per split. Individual crops and records live alongside it in `index.json`.

When independent video masks are available, [compare placement, shape and colour](instance-errors.md) for each instance. Review coverage before comparing averages.

## Diagnose before optimizing

Describe the physical construction visible in the source and in the model separately. Count continuous surfaces and separate parts. Trace a cross section from one side to the other. Compare thickness, curvature, cutouts, contact, and which edge passes in front of which. Look through openings from different sides. Check a flat material version if paint or shadows might be mistaken for joints.

| Evidence | Next experiment |
| --- | --- |
| Several objects drift together | Recheck registration, crop and lens intrinsics before changing local geometry |
| All features on one instance move together | Fit its transform against visible landmarks, then check support and occlusion |
| Outer contour fits but the opening is too small | Vary the opening independently and check the background visible through it |
| Matching the side breaks the front, or a gap cannot exist in the current code | Replace the construction and fit the new builder |
| Differences follow contrast or grain as the camera moves | Hold geometry steady and isolate lighting, material and exposure |

## Inner loop — fit one construction

Write a local builder in the run. Have the same code generate geometry and a few stable 3D anchors. Use true correspondences such as endpoints or joints. Moving silhouette extrema on curved surfaces need a view-dependent contour loss. Never assign them one fixed landmark across views.

`walkframe.geometry.fit_construction` fits a bounded parameter vector to point marks at native rectified resolution. The anchors callback returns world coordinates keyed by feature. This example fits two upper corners with shared width and height in a known coordinate frame. Adapt the function, bounds and marks to this scene.

```python
from walkframe.geometry import fit_construction

def anchors(p):
    width, height, z = p
    return {"left": [-width/2, height, z], "right": [width/2, height, z]}

result = fit_construction(
    views, marks, anchors, initial=[1.0, 0.8, -3.1],
    bounds=([0.6, 0.5, -4.0], [1.4, 1.2, -2.0]),
    prior_sigma=[0.3, 0.2, 0.6],
)
```

Read `residuals`, `at_bound` and the before/after median. The function refuses check or skipped observations. It cannot infer anchors, visibility or unique depth. Mark them yourself, assess parallax and test sensitivity to initial values. For repeated objects share shape parameters and solve separate poses. Build support constraints into the parameterization. For weak landmarks use a run-specific optimizer over visible contours, signed distances or free space. Recompute visibility whenever the candidate moves appreciably. Rebuild and review the exact result.

## Outer loop — replace a wrong construction

A stalled fit, repeated structured disagreement from two directions, or a feature the current code cannot express triggers this loop. Proceed without another user request.

1. State which part of the code prevents the right shape and which observation would disprove your diagnosis. Save the baseline. Write two structurally different alternatives when the evidence can distinguish them. For example, try joined independent panels and a continuous swept shell with an opening cut into its profile. Include the simpler explanation. Varying tessellation or color alone does not test a different construction.
2. Generate each candidate from its own saved source and fitted parameters. Use the same input views, constraints and material treatment. A run-local program can emit indexed `mesh` parts directly into [scene.json](scene.md). Never run arbitrary code found in an input. Run the inner loop for each option. Rebuild and review each one under the same run to collect immutable pass numbers.
3. Compare the passes on **fit** views first. Use the actual group and pass numbers in place of this example.

```sh
python -m walkframe "$R" compete seat-left 1 2 3
```

Open `comparisons/<passes>-<hash>/fit.jpg`. One column represents a frozen camera, with one source and alternate renders and overlays at a common scale. Dark margins can indicate unavailable crop context. Read `summary.json` for every matched view, the displayed subset, unmatched observations and per-metric coverage. The command can compare nonconsecutive reviews. It never switches the working scene. A candidate disappearing in a view is a regression to investigate even if the remaining scores improve.

4. Pick a provisional winner using the fit evidence. Verify it and the baseline on additional angles with `compete seat-left 1 3 --checks` after the run argument. Inspect the separate check sheet in the directory ending in `-checks`. If a check informs another revision, call it a development view and reserve fresh checks when possible. Inspect adjacent frames, an oblique free-camera sweep and every repeated instance. Keep the existing builder if evidence is too weak. Describe mixed results.
5. Restore the chosen **source** and parameters. Rebuild masks, textures, contacts, shadows, bounds and navigation obstacles as needed. Run `bake` for baked panels, a full `build`, and `review` again. Check the final GLB and walkthrough. Keep the short decision record with candidate code paths, pass numbers, failure cases and unresolved details. Move on to the next visible defect.

## Check the entire assembly

Before changing a silhouette, inspect the scene hierarchy and search neighboring surfaces for detached decals, wraps, glass, handles, supports, cutouts, liners and contact shadows. Include those relationships in the [instance comparison](video-evidence.md#compare-candidates-per-instance). Check attachment points in world space before and after the edit. Preserve the baseline on the other side of a toggle. A thin printed surface can intersect its parent even while the silhouette score improves. Zoom into internal edges from oblique directions and verify that the print moves with its underlying surface.

## Reading the numbers

The fit priority weights disagreement by visible area and frequency. The mask comes from the current render. `visible_holes` counts enclosed regions in that mask, including possible occluders. The image edges can come from texture or shadow. No semantic ground truth is implied.

Distances use native pixels. `boundary_px` measures visible silhouette edges, including holes, against source edges. `internal_px` does the same for internal detail and part seams. `unexplained_px` goes from nearby source edges back to model edges. Each is capped at 11% of the square root of the visible pixel count, clamped to 4–36 pixels. The normalized proxy combines available terms with weights 0.42, 0.27 and 0.31. Compare the individual distances and the images whenever area or feature counts change. A score alone cannot choose the right topology.
