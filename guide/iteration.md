# The agent runs the experiments

Given a video, move from general reconstruction to specific hypotheses about this place. The user should not need to ask for a second pass, identify a misplaced object or propose an algorithm. Choose experiments for their expected visual impact. The examples below illustrate the reasoning. Invent others when the scene calls for them.

## Run one cycle

1. Build the baseline and run `review`. Open the paired images and inspect close crops. Watch a short sweep through the viewer. Identify the largest errors visible at human eye height.
2. Write a brief entry in the local ledger. Include the affected object, the source views, a hypothesis, an alternative explanation and how to tell them apart. Pick views where the competing shapes predict different images. Keep a separate check set.
3. Run a focused experiment. Change a parameterization, write a run-local program, add geometry or test a generated material. If input coverage is weak, estimate the range of plausible solutions. Preserve the baseline so that a bad change is cheap to reject.
4. Rebuild dependent artifacts. Run `bake` whenever masks, baked maps or scene definitions have changed. Rebuild the HTML and GLB, then run `review`. Inspect the comparison strips yourself. A change to a source file alone has no effect on a previously built tour.
5. Check scale, silhouettes, motion, materials and contacts. Inspect unaffected regions for regressions. Restore the best revision when a candidate fails. Choose the next defect or a different hypothesis and repeat within the same request.

## When the shape is wrong

Run [construction review](construction.md) on the first geometry pass and after each meaningful revision. Use the ranked object sheets to find failures inside a plausible outer silhouette. Fit parameters, then replace the builder if the shape family is wrong. Compare saved passes with `compete`. Record the reasons for keeping or rejecting each construction.

## Example decisions

| Observation | Experiment to run | What would support the change |
| --- | --- | --- |
| Props align from the front but drift sideways during the walk | Track a few corners across a wide baseline. Fit an independent local pose using the tabletop as a support constraint. | Less lateral drift without floating or sinking |
| A smooth object has almost no trackable features | Intersect its silhouettes from several views and carve out rays known to reach the background. | The silhouette improves and genuine gaps remain open |
| A line on a cabinet keeps doubling | Compare a painted line, a recessed door and a raised strip. Remove stale shadows when removing geometry. | The same edge stays single across views and after lighting changes |
| Several examples of one chair reveal different sides | Fit a shared curved profile and a separate pose per instance. Test one instance outside the fit. | Better novel silhouettes with the correct count and placements |
| Wall colors match but the surface looks flat in close-up | Test a generated material tile against a real crop and a procedural alternative. Preserve original markings. | More convincing close-ups without stains, crawling grain or seams |
| A new method improves overall color but adds spots | Compare broad and fine residuals separately. Inspect a slow turn. Disable the effect on uncertain regions. | Stable movement and clearer edges, even if a global score is worse |

## What review saves

Each completed review writes `passes/0001/`, `passes/0002/` and so on. The folder contains the scene specification, rendered PNGs at comparison resolution and per-view metrics. From the second pass, open `compare-*.png` for **previous / source / current**. A negative metric delta means the error fell. Matching requires the same camera record, check flag and decoded source pixels at review resolution. A missing delta means that frame could not be paired.

Snapshots do not include external maps, custom code, weights or earlier exported files. Save those separately under the run for any candidate you might restore. The immediately preceding pass may have been worse than the best one. Also inspect the best version before choosing what to ship.

If tools cannot inspect images, record that limitation. Metrics can guide fallback work. Never claim a visual inspection you did not perform.
