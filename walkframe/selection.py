"""Conservative instance selection from registered, visibility-aware evidence."""

import cv2 as cv
import numpy as np


def visible_mesh(z, face_ids, other_z, tolerance=0.0):
    """Clip a candidate against fixed geometry. Exclude its old mesh from other_z."""
    if other_z is None:
        return z, face_ids
    if not z.shape == other_z.shape == face_ids.shape or tolerance < 0:
        raise ValueError("Check the depth sizes and tolerance")
    hidden = (other_z > 0) & np.isfinite(other_z) & (other_z + tolerance < z)
    return np.where(hidden, np.inf, z), np.where(hidden, -1, face_ids)


def distances(rgb):
    gray = cv.cvtColor(rgb, cv.COLOR_BGR2GRAY)
    edges = cv.Canny(cv.GaussianBlur(gray, (5, 5), 1), 20, 50)
    return cv.distanceTransform(255 - edges, cv.DIST_L2, 5)


def evidence_score(z, mask, edge_distance, depth=None):
    """Measure agreement in the evaluation raster. Depth is optional evidence."""
    foreground = np.isfinite(z) & (z > 0)
    mask = np.asarray(mask, dtype=bool)
    if not mask.shape == foreground.shape == edge_distance.shape or not mask.any():
        raise ValueError("Expected matching arrays and a visible reference mask")
    if depth is not None and depth.shape != mask.shape:
        raise ValueError("Depth and mask dimensions must match")
    iou = np.sum(foreground & mask) / np.sum(foreground | mask)
    canvas = foreground.astype(np.uint8)
    boundary = foreground & (cv.erode(canvas, None) == 0)
    boundary[:2] = boundary[-2:] = False
    boundary[:, :2] = boundary[:, -2:] = False
    cap = max(4.0, min(16.0, 0.025 * max(z.shape)))
    edge = np.minimum(cap, edge_distance[boundary]).mean() if boundary.any() else cap
    residual = None
    if depth is not None:
        inside = cv.erode((foreground & mask).astype(np.uint8), None, iterations=3) > 0
        ok = inside & np.isfinite(depth) & (depth > 0)
        if ok.sum() >= 40:
            residual = float(np.median(np.abs(z[ok] / depth[ok] - 1)))
    return {"iou": float(iou), "edge_px": float(edge), "depth": residual}


def choose_candidate(scores, baseline="base", *, min_views=3):
    """Rank plausible candidates on paired development views, never final checks.

    Input is candidate -> view ID -> evidence_score. Reject missing views and
    meaningful regressions. Depth is an additional consistency check.
    """
    refs = scores[baseline]
    if min_views < 1:
        raise ValueError("Expected a positive minimum view count")
    result = {"choice": baseline, "views": len(refs), "candidates": {}}
    if len(refs) < min_views:
        result["reason"] = "insufficient common views"
        return result
    top = 0.0
    for name, rows in scores.items():
        if set(rows) != set(refs):
            result["candidates"][name] = {"reason": "mismatched views"}
            continue

        def values(table, metric):
            return np.array([table[k][metric] for k in refs], dtype=float)

        iou = values(rows, "iou")
        edge = values(rows, "edge_px")
        if not (
            np.isfinite(iou).all()
            and np.isfinite(edge).all()
            and np.all((0 <= iou) & (iou <= 1))
            and (edge >= 0).all()
        ):
            raise ValueError("Invalid contour evidence")
        delta = iou - values(refs, "iou")
        scale = values(refs, "edge_px")
        gain = (scale - edge) / np.maximum(scale, 1)
        both = [
            k
            for k in refs
            if refs[k].get("depth") is not None and rows[k].get("depth") is not None
        ]
        depth_change = (
            float(np.median([rows[k]["depth"] - refs[k]["depth"] for k in both]))
            if both
            else None
        )
        utility = delta + 0.20 * gain
        reason = "supported"
        if name == baseline:
            reason = "reference"
        elif delta.mean() < -0.006 or gain.mean() < -0.035 or delta.min() < -0.10:
            reason = "contour regression"
        elif len(both) >= min_views and depth_change > 0.016:
            reason = "depth disagreement"
        elif utility.mean() < 0.011 or np.mean(utility > 0) < 0.58:
            reason = "small or inconsistent gain"
        elif utility.mean() > top:
            result["choice"] = name
            top = float(utility.mean())
        result["candidates"][name] = {
            "iou": float(iou.mean()),
            "edge_px": float(edge.mean()),
            "depth_change": depth_change,
            "depth_views": len(both),
            "gain": float(utility.mean()),
            "improved": int((utility > 0).sum()),
            "reason": reason,
        }
    return result


def fit_candidates(
    vertices,
    faces,
    basis,
    fitting,
    validation,
    *,
    render=None,
    depth_weight=0.25,
    tolerance=0.0,
    **settings,
):
    """Run three competing fits of one already-associated scene instance.

    Each row contains view, mask and optional depth / other_z. Validation rows
    also carry the rectified BGR image in rgb. Exclude designated final checks.
    """
    from .video_evidence import fit_deformation, render_mesh

    draw = render or render_mesh
    rows = [*fitting, *validation]
    keys = [row["view"]["name"] for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Use distinct view names for fitting and selection")
    if any(row["view"].get("check") or row["view"].get("skip") for row in rows):
        raise ValueError(
            "Keep skipped and final check views outside candidate selection"
        )
    vertices = np.asarray(vertices, dtype=float)
    options = {"base": vertices}
    if len(fitting) < 2 or len(validation) < 3:
        return options, {
            "choice": "base",
            "reason": "insufficient fit or selection views",
        }
    other = {r["view"]["name"]: r.get("other_z") for r in rows}

    def clipped(xyz, triangles, view):
        z, ids = draw(xyz, triangles, view)
        return visible_mesh(z, ids, other[view["name"]], tolerance)

    observations = []
    calibrated = 0
    for r in fitting:
        m = r["mask"]
        d = r.get("depth")
        if d is None:
            d = np.full(m.shape, np.nan)
        elif np.count_nonzero(m & np.isfinite(d) & (d > 0)) >= 40:
            calibrated += 1
        observations.append((r["view"], m, d))
    parameters = {}
    for name, weight in (("sam", 0), ("joint", depth_weight)):
        if name == "joint" and (calibrated < 2 or depth_weight <= 0):
            continue
        p = fit_deformation(
            vertices,
            faces,
            basis,
            observations,
            clipped,
            depth_weight=weight,
            **settings,
        )
        options[name] = vertices + basis @ p
        parameters[name] = p.tolist()
    scores = {name: {} for name in options}
    for r in validation:
        v = r["view"]
        edge = distances(r["rgb"])
        for name, candidate in options.items():
            z, _ = clipped(candidate, faces, v)
            scores[name][v["name"]] = evidence_score(z, r["mask"], edge, r.get("depth"))
    result = choose_candidate(scores)
    result.update(
        scores=scores, parameters=parameters, fit=[r["view"]["name"] for r in fitting]
    )
    return options, result


def validate_assembly(changed, attachments):
    """Catch omitted labels, liners, cutouts and supports in a candidate.

    The agent supplies a bidirectional graph inferred from the current scene.
    Include physically verified fixed connections in changed with their identity
    transform. Never apply the parent's transform blindly to all nearby parts.
    """
    touched = set(changed)
    missing = set()
    for part, connected in attachments.items():
        for other in connected:
            if (part in touched) != (other in touched):
                missing.add(other if part in touched else part)
    if missing:
        raise ValueError("Check omitted attached parts: " + ", ".join(sorted(missing)))
