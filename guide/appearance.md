# Extract detail without ghosting

## Separate first

Give each visible face an owner. Render exact object IDs with the same camera and geometry as the final view. The starter uses two 8-bit channels and an unlit, non-antialiased depth-tested pass. Zero means no surface. IDs are local to the current object order. Check that thin objects and openings survive. If a prop is absent from the model, the mask cannot account for it. Add a proxy or explicitly mask the affected frames.

A tissue box, its support, notes next to it and the wall should have independent poses. In the original experiment a numeric group accidentally included trim several meters away. A shared fit hit its search bound. Two independent cues, silhouette shift and color support, found the small item. Use string IDs, inspect disconnected groups, split the resting item, then solve contact with the table. Treat inferred offsets as hypotheses.

## The static pass

1. Select source views per face by visibility, projected area, angle and local sharpness. Use native footage even when pose estimation uses smaller copies. Keep a coherent display state and exclude frames with occluders, exposure changes or motion that the mask misses.
2. Rectify the face into one UV frame. The starter erodes the mask in source pixels before the warp, pads invalid regions from the same surface for filtering and tests visibility again after optical flow.
3. Pick one sharp illumination anchor. Register each candidate locally with forward and backward optical flow. Reject unstable warps. Large systematic residuals often mean wrong depth or an object boundary.
4. Use a single winner per patch at high frequencies. Smooth only the winner boundaries. Varying the low-frequency source across the texture creates moving stains. Store visibility coverage and winner counts. Unobserved padding is a fallback and must never count as evidence.
5. Inspect `baked/<index>.jpg` beside its coverage PNG and source crops. Check for mirrored letters, duplicated handles, cropped edges and reflected people. When the best individual frame wins, keep it. A larger texture alone adds no detail.
6. Revisit geometry where alignment repeatedly tears. Run `sweep` on a smaller panel around the discontinuity. Check whether a protruding box or inset plane explains the new depth from multiple directions. Refit and rebake affected parts.

The included baker supports planar faces. For curved objects, unwrap the geometry, rasterize world position and normal in UV space, then sample each projected point only when its ID and depth agree with the source mask. Fit front and side faces separately. Compare against the simpler material before keeping a more complicated approach.

## Optional multiframe refinement

Run this on a copy of the run after checking the standard bake. Save the original tour and review measurements for comparison.

```sh
python -m walkframe "$R" bake --refine
python -m walkframe "$R" build
python -m walkframe "$R" review
```

This repeats the standard bake, then refines accepted world-space panels using the existing rectified frames. The default `bake` remains unchanged. It needs no Blender installation or model download. Keep the same geometry and cameras. Use a base `bakeSize` of 12–2400 pixels per side, up to 1.7 megapixels. The candidate output doubles both dimensions. Actual resolving power depends on the footage.

* Up to twelve fit views per panel compete by visible area and incidence angle. The pass excludes skipped, excluded and check views, erodes foreground boundaries and rejects inconsistent forward/backward flow.
* Original rectified samples land at fractional UV positions on a finer grid. Local contrast, alignment and angle weight their detail. A locally preferred frame contributes 28% of the detail estimate. The rest comes from the weighted samples. Reconstruction requires multiple views and differing sampling phases. Unsupported regions keep an interpolated base.
* With at least three observations, smooth bounded log RGB residuals between the frozen WebGL render and the footage correct colour locally. Inspect glossy surfaces and avoid changing screens. This pass assumes stable lighting. Refit any stale light calibration after changing maps.
* Check `fusion` in `baked/index.json` for source names, winner counts, reconstructed texels and fallback status. Below 5% supported area the original map stays active. Compare the refined PNG with the base JPEG and inspect the same cameras in motion. Rerun plain `bake` and rebuild to revert the refinement. Custom viewers using shared texture keys must bind their actual maps separately.

## Light and material

See [light calibration and materials](relighting.md) for the `relight` command, optional Cycles baking, texture correction and procedural detail.

Start with plausible colors, contact shadows and the major light sources. Avoid baking lighting into albedo twice. Compare render and input at the same camera. For each visible patch, estimate a robust, bounded log-color ratio between observation and render. Reject grazing angles, occlusion boundaries, clipped highlights and transient shadows. Smooth these corrections on the same surface, preserving the original fine texture. Bake them into vertex colors or a light map. Split lights-on and lights-off observations when available. Resolve inconsistent exposure before changing a material.

For a louvered cabinet, brushed steel or fabric, choose the correct feature scale. Keep readable markings, signs and displays grounded in the footage. Generated text can be inaccurate.

## Image generation inside the loop

Decide which material would benefit from synthesis during visual review. Use image generation proactively when appropriate. For example, a distant fabric swatch may show the hue and weave direction but lack enough pixels to tile a chair. Generate a flat, evenly illuminated material at the observed scale. Use local tools or a text-only description with an authorized image tool when footage must stay local. Respect the user's constraints on external services. Do not send private frames or crops without permission.

- Keep the measured source and generated candidate separate. Record the prompt, provenance, UV scale and affected surfaces under the run.
- Apply the map through the scene material or UVs. Rebuild the viewer and GLB and inspect them in motion. Check seams, stretching, duplicated handles, false highlights and inconsistent grain scale. A generated beauty shot cannot validate or replace a render.
- Evaluate the same object in multiple views. If synthesis changes identity, adds structure unsupported by parallax or obscures a real marking, reject it. Try a tighter material description, a better unwrap or an observed crop.
- If the footage already resolves the surface, preserve its real detail. If image generation is unavailable, use registered source patches or procedural materials. Never treat synthetic pixels as measurements in the next geometry fit.

## Experimental paths

If static reconstruction is already strong, test a separate variant. A view-dependent projector should check depth, occlusion, agreement and direction. Keep it switchable and off by default until it helps both stills and motion. For a learned residual, sample a world-space field of color and confidence and use a small network conditioned on base color, position, view direction and lighting. Preserve an uncorrected rendering. Compare frequency bands, discontinuities and temporal stability. A softer frame can improve average pixel error while hiding an important wrong edge.

The starter ships the static path. Dynamic projection, learned correction and splat training are optional extensions. Keep an editable mesh and GLB even if the viewer also runs a shader.
