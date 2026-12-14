"""Align relative inverse depth with triangulated observations and audit a mesh fit."""

import cv2 as cv
import numpy as np
from scipy.optimize import least_squares


def depth_samples(view, tracks, relative, masks, margin=4):
    """Match rectified sparse tracks to smooth, non-boundary prediction pixels."""
    if margin < 1:
        raise ValueError("Positive edge exclusion margin required")
    if relative.shape != (view["h"], view["w"]):
        raise ValueError("Prediction and camera dimensions differ")
    if tracks.ndim != 2 or tracks.shape[1] != 6:
        raise ValueError("Expected track id, world XYZ and measured pixel xy")
    if any(m.shape != relative.shape for m in masks):
        raise ValueError("Mask and prediction dimensions differ")
    q = (tracks[:, 1:4] - view["position"]) @ np.asarray(view["R"]).T
    center = (np.array([view["w"], view["h"]]) - 1) / 2
    measured = tracks[:, 4:6]
    with np.errstate(divide="ignore", invalid="ignore"):
        residual = np.linalg.norm(
            q[:, :2] * view["f"] / q[:, 2:] + center - measured, axis=1
        )
    valid = (
        (q[:, 2] > 0)
        & (residual < 1.6)
        & ((measured >= margin) & (measured < 2 * center - margin)).all(axis=1)
    )
    x, y = np.rint(measured[valid]).astype(int).T
    response = relative[y, x]
    spread = (
        cv.dilate(relative, None, iterations=margin)[y, x]
        - cv.erode(relative, None, iterations=margin)[y, x]
    )
    stable = np.isfinite(response) & (spread < 0.09 * response)
    for mask in masks:
        edge = cv.morphologyEx(
            mask.astype(np.uint8), cv.MORPH_GRADIENT, None, iterations=margin
        )
        stable &= edge[y, x] == 0
    return np.column_stack((tracks[valid, 0], response, q[valid, 2]))[stable]


def calibrate(samples):
    """Fit 1/Z = scale * prediction + offset. Reserve every fifth track by ID."""
    ids, values, z = samples.T
    held = ids % 5 == 0
    if (
        (~held).sum() < 16
        or held.sum() < 3
        or not np.isfinite(samples).all()
        or np.any(z <= 0)
    ):
        raise ValueError("Insufficient valid calibration or control tracks")
    response, depth = values[~held], z[~held]
    if np.ptp(response) < 1e-6 or np.ptp(depth) < 1e-6:
        raise ValueError("Insufficient depth variation")
    init = np.polyfit(response, 1 / depth, 1)
    fit = least_squares(
        lambda p: (p[0] * response + p[1]) * depth - 1,
        init,
        loss="soft_l1",
        f_scale=0.025,
    )
    a, b = fit.x
    if not fit.success or a <= 0:
        raise ValueError("No positive inverse-depth calibration")
    inv = a * values[held] + b
    if np.any(inv <= 0):
        raise ValueError("Invalid prediction at control tracks")
    return {
        "scale": float(a),
        "offset": float(b),
        "count": int((~held).sum()),
        "control": int(held.sum()),
        "median_rel": float(np.median(np.abs(1 / inv / z[held] - 1))),
    }


def aligned_depth(relative, calibration):
    """Return camera Z in reconstruction units, with unsupported values marked NaN."""
    inv = calibration["scale"] * relative + calibration["offset"]
    return np.divide(
        1.0,
        inv,
        out=np.full_like(inv, np.nan, dtype=float),
        where=np.isfinite(inv) & (inv > 0),
    )


def silhouette_distance(mask):
    """Signed mask distance in pixels, negative inside. Do not mask image borders."""
    m = (np.asarray(mask) != 0).astype(np.uint8)
    if m.ndim != 2 or not (m.any() and (1 - m).any()):
        raise ValueError("A nonempty, partial silhouette is required")
    outside = cv.distanceTransform(1 - m, cv.DIST_L2, 5)
    inside = cv.distanceTransform(m, cv.DIST_L2, 5)
    return outside - inside + m - 0.5


def fit_step(
    view,
    raster_z,
    visible_faces,
    face_derivatives,
    sdf,
    depth,
    depth_weight=0.25,
    stride=9,
    contour_width=4.0,
):
    """Return one normalized Gauss-Newton system for a visible, unoccluded mesh.

    face_derivatives[f, xyz, p] is the local world displacement per unit of
    parameter p. Pixel centers have integer coordinates. Rasterized face IDs
    must use -1 for background. Depth is camera Z. All images share resolution.
    """
    if (
        depth.shape != sdf.shape
        or depth.shape != raster_z.shape
        or depth.shape != visible_faces.shape
    ):
        raise ValueError("Mismatched raster dimensions")
    if depth.shape != (view["h"], view["w"]):
        raise ValueError("Raster and camera dimensions differ")
    if view.get("check") or view.get("skip"):
        raise ValueError("A check or skipped view cannot enter the fit")
    if stride < 1 or contour_width <= 0 or depth_weight < 0:
        raise ValueError("Invalid sampling or fitting weights")
    h, w = depth.shape
    f = view["f"]
    foreground = visible_faces >= 0
    if not np.issubdtype(visible_faces.dtype, np.signedinteger) or np.any(
        visible_faces >= len(face_derivatives)
    ):
        raise ValueError("Invalid raster face IDs")
    if not np.isfinite(raster_z[foreground]).all() or np.any(raster_z[foreground] <= 0):
        raise ValueError("Expected positive, finite rendered depth")
    if not foreground.any() or foreground.all():
        raise ValueError("No visible silhouette")

    def derivatives(x, y):
        z = raster_z[y, x]
        deriv = np.asarray(view["R"]) @ face_derivatives[visible_faces[y, x]]
        dx, dy, dz = deriv.transpose(1, 0, 2)
        du = (f * dx - (x[:, None] - (w - 1) / 2) * dz) / z[:, None]
        dv = (f * dy - (y[:, None] - (h - 1) / 2) * dz) / z[:, None]
        return du, dv, dz

    # Locate half-pixel edges between visible and background pixels. Ignore
    # the artificial edge where a cropped silhouette meets the image border.
    y0, x0 = np.where(foreground[:, :-1] != foreground[:, 1:])
    y1, x1 = np.where(foreground[:-1, :] != foreground[1:, :])
    x = np.r_[x0 + ~foreground[y0, x0], x1]
    y = np.r_[y0, y1 + ~foreground[y1, x1]]
    residual = np.r_[sdf[y0, x0] + sdf[y0, x0 + 1], sdf[y1, x1] + sdf[y1 + 1, x1]] * 0.5
    m = cv.GaussianBlur(foreground.astype(np.float32), (9, 9), 1.6)
    nx = -cv.Sobel(m, cv.CV_32F, 1, 0)[y, x]
    ny = -cv.Sobel(m, cv.CV_32F, 0, 1)[y, x]
    du, dv, _ = derivatives(x, y)
    jacobian = (nx[:, None] * du + ny[:, None] * dv) / np.hypot(nx, ny).clip(0.1)[
        :, None
    ]

    def system(jac, err, width):
        # Cauchy loss reduces the influence of missed legs and unrelated holes.
        jt = jac.T / (width**2 + err**2) / len(err)
        return jt @ jac, -(jt @ err)

    matrix, rhs = system(jacobian, residual, contour_width)
    if not depth_weight:
        return matrix, rhs

    # Do not back-project model or observed depth seams.
    y, x = np.where(foreground[2:-2:stride, 2:-2:stride])
    y, x = y * stride + 2, x * stride + 2
    z = raster_z[y, x]
    target = depth[y, x]
    ok = (
        (sdf[y, x] < -5)
        & (target > 0)
        & np.isfinite(target)
        & (np.abs(target - z) < 0.18 * z)
    )
    for dx, dy in ((0, 2), (0, -2), (2, 0), (-2, 0)):
        offset_y, offset_x = y[ok] + dy, x[ok] + dx
        ok[ok] = (
            np.abs(depth[offset_y, offset_x] - target[ok]) < 0.035 * target[ok]
        ) & (np.abs(raster_z[offset_y, offset_x] - z[ok]) < 0.035 * z[ok])
    if not np.any(ok):
        return matrix, rhs
    x, y, z, target = x[ok], y[ok], z[ok], target[ok]
    du, dv, dz = derivatives(x, y)
    gx = (depth[y, x + 2] - depth[y, x - 2]) / 4
    gy = (depth[y + 2, x] - depth[y - 2, x]) / 4
    gradient = dz - gx[:, None] * du - gy[:, None] * dv
    a, b = system(gradient / target[:, None], z / target - 1, 0.04)
    return matrix + depth_weight * a, rhs + depth_weight * b


def render_mesh(vertices, faces, view):
    """Reference z-buffer for a single object. Skip faces behind the near plane."""
    h, w = view["h"], view["w"]
    q = (vertices - view["position"]) @ np.asarray(view["R"]).T
    ids = np.flatnonzero((q[faces, 2] > 1e-5).all(axis=1))
    depth = np.full((h, w), np.inf, np.float32)
    visible = np.full((h, w), -1, np.int32)
    if not len(ids):
        return depth, visible
    with np.errstate(divide="ignore", invalid="ignore"):
        uv = q[:, :2] * view["f"] / q[:, 2:] + [(w - 1) / 2, (h - 1) / 2]
    tri = uv[faces[ids]]
    low = np.ceil(tri.min(axis=1)).clip([0, 0], [w, h]).astype(int)
    high = np.floor(tri.max(axis=1)).clip([-1, -1], [w - 1, h - 1]).astype(int)
    size = (high - low + 1).clip(min=0)
    # Bound temporary allocations even for triangles covering the entire image.
    end = np.cumsum(size[:, 0] * size[:, 1])
    for start in range(0, end[-1], 120000):
        sample = np.arange(start, min(start + 120000, end[-1]))
        local = np.searchsorted(end, sample, side="right")
        j = ids[local]
        pos = sample - np.where(local > 0, end[local - 1], 0)
        x = low[local, 0] + pos % size[local, 0]
        y = low[local, 1] + pos // size[local, 0]
        a, b, c = tri[local].transpose(1, 2, 0)
        u, v = b - a
        s, t = c - a
        det = u * t - s * v
        dx, dy = x - a[0], y - a[1]
        with np.errstate(divide="ignore", invalid="ignore"):
            p = (t * dx - s * dy) / det
            r = (u * dy - v * dx) / det
        inside = (
            (np.abs(det) > 1e-8) & (p >= -1e-6) & (r >= -1e-6) & (p + r <= 1 + 1e-6)
        )
        p, r, x, y, j = (arr[inside] for arr in (p, r, x, y, j))
        za, zb, zc = q[faces[j], 2].T
        z = (1 / ((1 - p - r) / za + p / zb + r / zc)).astype(np.float32)
        np.minimum.at(depth, (y, x), z)
        front = z == depth[y, x]
        visible[y[front], x[front]] = j[front]
    return depth, visible


def fit_deformation(
    vertices,
    faces,
    basis,
    observations,
    render=render_mesh,
    *,
    depth_weight=0.25,
    iterations=21,
    prior=0.018,
    limit=2.5,
):
    """Fit bounded mesh displacements to (view, foreground, camera Z) observations.

    basis[i, xyz, p] is the additive change to vertex i in world space for
    parameter p. Optionally supply render(world_vertices, faces, view),
    returning arrays of camera Z and visible triangle IDs for this object.
    Recompute visibility every iteration. Leave occluded views out.
    """
    if basis.ndim != 3 or basis.shape[:2] != vertices.shape or vertices.shape[1] != 3:
        raise ValueError("Expected N x 3 vertices and N x 3 x P displacement vectors")
    if (
        faces.ndim != 2
        or not np.issubdtype(faces.dtype, np.integer)
        or faces.shape[1] != 3
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
    ):
        raise ValueError("Expected valid indexed triangles")
    if prior <= 0 or iterations < 1 or limit <= 0:
        raise ValueError("Positive prior, iteration count and parameter bound required")
    data = [(v, silhouette_distance(mask), depth) for v, mask, depth in observations]
    if len(data) < 2:
        raise ValueError("Use multiple fitting views")
    if any(v.get("check") or v.get("skip") for v, _, _ in data):
        raise ValueError("Remove checks and skipped views before fitting")
    derivatives = basis[faces].mean(axis=1)
    p = np.zeros(basis.shape[-1])
    for step in range(iterations):
        world = vertices + basis @ p
        a = np.eye(len(p)) * prior
        b = -prior * p
        for view, distance, depth in data:
            z, ids = render(world, faces, view)
            matrix, rhs = fit_step(
                view,
                z,
                ids,
                derivatives,
                distance,
                depth,
                depth_weight=depth_weight,
                contour_width=max(3.0, 12 * 0.81**step),
            )
            a += matrix
            b += rhs
        p = np.clip(p + 0.85 * np.linalg.solve(a, b), -limit, limit)
    return p
