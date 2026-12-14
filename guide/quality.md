# Acceptance and iteration

## What the target means

The motivating experiment used three casual phone videos of an office coffee area. V9 dynamically projected nearby frames onto an editable room. V10 used stable, locally aligned textures, refined geometry, and baked light corrections. The operator preferred the clean V10 appearance even when a neural variant had lower pixel error. Aim for the same level of visual care on the first agent run. Do the necessary iterations inside the run. The starter contains no office frames, assets, trained weights or private dimensions.

A successful result supports a new eye-level view with plausible parallax, honest blind spots, accurate furniture silhouettes, separate props, a clean path and stable materials. Geometry is editable. Textures stay attached to their own objects. A tiny patch of high contrast that drifts during motion is a failure even if aggregate scores improve.

## Review protocol

- Freeze the crop, lens, image size, basis and comparison camera poses across candidates. A single shared rigid alignment is valid. Do not silently adjust the camera separately for each comparison to hide model errors.
- Build a broad reference set. Around ten representative views and fifteen additional checks worked well in a small room. With short clips, choose fewer diverse views and explain the limitation. Avoid counting adjacent near-identical frames as independent evidence.
- Save the first render as a baseline. Inspect source and render at identical poses. Read the worst examples as well as the average. Zoom into the corners and main silhouettes. Work from large misalignments to small ones.
- Test competing shapes at the poses where they would look most different. Watch what disappears behind each foreground object and when. If the video sees a background landmark through supposed solid geometry, investigate the foreground.
- Score the same frames again. Keep better geometry even if it requires a new material pass. Retain the old candidate for rollback. Stop when another pass brings no meaningful improvement or a real data limit prevents further verification.
- Render novel paths in both directions. Check occlusion, shadow contact, door openings, turns, missing backs, sudden lighting changes, seams, support, duplicate features and the apparent scale of small items.

## Choose the next experiment

Before delivery, inspect the strongest and weakest views of the current build. Ask which visible mismatch a person familiar with the place would point to first. Check a close view, an oblique view and a short move through each important area. Give priority to features that occupy the viewer's attention or remain wrong across the walk. Include distinctive small features and things missing altogether. Objects absent from the model cannot appear in its ID masks.

- **Layout and shape.** If several unrelated features drift together, check poses and intrinsics first. If one object drifts against its support, test its pose and depth. When local edges fit but the object still looks wrong, compare its construction and internal openings across angles.
- **Surface detail.** Audit coverage using the area visible in representative camera views. Count what the final renderer actually displays, including shared, procedural, generated and image-derived materials. Inspect large untextured regions and reused generic surfaces. Distinguish an intentionally plain finish from a fallback. Check detail density at different distances. A successful bake may still be disabled or obscured in the viewer.
- **Lighting.** Compare broad gradients, contact and cast shadows, reflections and contrast in corresponding regions before adding more fine detail. Compare lighting alternatives on the same poses with geometry and materials fixed. A bright source image can reflect camera exposure. Check multiple frames before changing surface color or light strength.
- **Motion.** Walk beyond the original path. Check clearance, reachable space, thin structures, the back of objects and the stability of shading. Inspect the exported model as well as the rendered viewer.

For each area, identify what already holds up, what needs an intervention and what lacks evidence. Put the worst actionable mismatch first. Make a change, compare the same crops, inspect a different angle and check for regressions elsewhere. Keep or revert the change before moving on. If a candidate helps one part and harms another, consider retaining only the useful portion. Preserve working versions in the run.

Use fitting views for selection. Save an unseen interval for the last review when the footage allows it. Once a check guides a change it becomes development evidence. If no fresh views remain, say so. Record the main remaining defect and why further changes would be speculative or ineffective. A pass count, a large number of textured parts or an improving aggregate score alone cannot settle the delivery decision.

## Measurements

`review` writes source on the left and render on the right, with a maximum long edge of 640 pixels. It reports mean absolute RGB error on an 8-bit scale, a symmetric average nearest-edge distance capped at 35 pixels, and a high-pass RGB residual RMSE after Gaussian blur subtraction. Lower scores are useful within one frozen comparison. They are sensitive to contrast and alignment. They cannot establish real-world dimensional accuracy. The latter metric differs from the original experiment's frequency-band analysis. Do not quote the old scores as thresholds on new scenes.

When practical, test predicted displacements of tracked features across neighboring frames. Filter inconsistent forward/backward tracks. Compare the projected shift from model depth to the observed shift. For textured edges where depth is ambiguous, evaluate multiple parallax baselines.

Review also measures object contours at native resolution. See [construction review](construction.md) for what the scores mean and when to change the builder.

## Submission checklist

- Count major objects and small props across clips. Check per-object fit and inspect proposals for rests, gaps and accidental group membership.
- Verify the spawn, sustained movement, diagonal speed, wall sliding, vertical clearance and stopping on key release. Test moving the orbit pivot, changing modes and resetting the view. Check zoom, comparisons, ruler and on-screen controls on desktop and a phone-sized viewport.
- Check every embedded frame decodes and displays correctly. One previous version replaced a version string inside JPEG base64. Keep binary data out of text substitutions. Rebuild from source and compare embedded bytes if in doubt.
- Test offline with network disabled. Inspect the exported GLB separately. Viewer effects such as live lights, reflected views and postprocessing may not transfer. Check triangle normals, bounds, materials, texture embedding and model scale.
- Keep a short report of registered frames per clip, dropped intervals, validation split, data used to choose variants, measured errors and unresolved ambiguities. Label any calibration assumption. Put the best walkthrough link first.
