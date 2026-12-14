# What to do when the user sends only a video

Treat this as a checklist for your own work. Do not send it to the user as a questionnaire.

## Inspect

- Find the input, decode the first and last frame and read contact sheets. Count recurring furniture. Check whether a glass reflection, a person or a display could be mistaken for another object.
- Write a run-local `ledger.md`. Make a row per instance with columns for ID, evidence frames, parent, support surface, construction, silhouette, finish, uncertainty and next test.
- Check every contiguous time interval against the registered cameras. If a distinct area is missing, try to recover it before modeling. Mark any genuinely disjoint capture.

## Layout

- Find at least two independent directions and a horizontal reference if available. Use a side wall, floor transition, counter edge, jamb or ceiling rail. Use the same axis rotation for every camera. Cross-check dimensions against more than one familiar object. Keep units arbitrary when the evidence is weak.
- For repeatable features, mark corresponding corners at native resolution in several views. Use `fit`, inspect residuals, and constrain shared coordinates with robust least squares. For example, the bottom of a seated prop shares height with the top of its support. Keep the two horizontal position parameters free.
- Choose a clear starting position at eye height. Define the walkable area and solid footprints, including furniture and walls. Test free movement both ways through narrow passages. Check that the orbit pivot moves independently of the first-person position.
- Save the evolving geometry as an editable run-specific scene. Use loops for repeated parts, curved profiles for chairs, and real depth for recessed screens and shelves. For unusual architecture, extend the scene builder. A successful first pass already supports walking, turning around and looking at a scale-consistent shell.

## Fit appearance and detail

- Review matching rendered and real poses before texturing. Find systematic rotation or scale errors first. Look for large silhouette disagreement on each connected part. Do a second pass on small props cropped from the full frames.
- Open each major instance’s fit sheet in the [construction review](construction.md). Trace its internal openings, seams and profile. Fit and compare competing builders for unresolved structural errors.
- Pick a representative state for moving objects and displays. Inspect both sides of any opening. Model a handle in geometry only when a second view supports its depth. Never keep a duplicate handle in a photo underneath it.
- Run the mask pass. Examine coverage, contact sheets of candidate textures and oblique views. Treat systematic drift as evidence against the current geometry. Where several depth planes fit, let them compete using disjoint views and run `sweep` on individual panels.
- Adjust direct and ambient lighting with the raw observations. Work on one light state at a time. Compare dark corners, contact shadows, bright ceiling fixtures, exposure and specular highlights. Keep object-level lighting stable under a camera move.
- Compare each promising revision on the same checks. Keep a log with version, changes, gains, regressions and accepted decisions. The default recommendation is the clean static version. Put experiments behind a toggle or in a separate build.

## Ship

Save the source, standalone viewer, GLB and preview. Include the number of registered frames, scale basis, meaningful differences from the footage and uncertainties. If available, link the local viewer and the model. A user should be able to open the result without a development server. Do not make a public deployment as part of this job.
