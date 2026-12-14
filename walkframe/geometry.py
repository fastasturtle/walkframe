"""Small geometry helpers. Image coordinates use pixel centers with (0,0) at top left."""

import numpy as np
from scipy.optimize import least_squares


def project(points, view):
    xyz = (np.asarray(points) - view["position"]) @ np.asarray(view["R"]).T
    center = np.array([view["w"], view["h"]]) * 0.5 - 0.5
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.c_[center + view["f"] * xyz[:, :2] / xyz[:, 2:], xyz[:, 2]]


def rays(pixels, view):
    center = np.array([view["w"], view["h"]]) * 0.5 - 0.5
    uv = (np.array(pixels) - center) / view["f"]
    return np.c_[uv, np.ones(len(uv))] @ np.asarray(view["R"])


def triangulate(observations):
    """Estimate a point from [(view, [u,v]), ...] and report residuals and parallax."""
    if len(observations) < 2:
        raise ValueError("Provide at least two observations")
    dirs = np.vstack([rays([q], v) for v, q in observations])
    dirs /= np.linalg.norm(dirs, axis=1)[:, None]
    p = np.asarray([v["position"] for v, q in observations])
    a = np.eye(3) - dirs[:, :, None] * dirs[:, None, :]
    if np.linalg.cond(a.sum(0)) > 1e7:
        raise ValueError("Insufficient parallax")
    x = np.linalg.solve(a.sum(0), np.einsum("ijk,ik->j", a, p))

    def error(point):
        return np.concatenate([project([point], v)[0, :2] - q for v, q in observations])

    result = least_squares(error, x, loss="soft_l1", f_scale=2)
    if any(project([result.x], v)[0, 2] <= 0 for v, q in observations):
        raise ValueError("Point behind a camera. Check the correspondences.")
    return {
        "point": result.x.tolist(),
        "residual_px": np.linalg.norm(result.fun.reshape(-1, 2), axis=1).tolist(),
        "parallax_degrees": float(
            np.degrees(np.arccos(np.clip((dirs @ dirs.T).min(), -1, 1)))
        ),
    }


def fit_panel(observations):
    """Fit a parallelogram to corresponding TL, TR, BL, BR corners in rectified views."""
    init = [
        triangulate([(view, pixels[i]) for view, pixels in observations])
        for i in range(4)
    ]
    a, b, c, _ = np.array([item["point"] for item in init])

    def corners(x):
        a, u, v = x.reshape(3, 3)
        return np.array([a, a + u, a + v, a + u + v])

    def loss(x):
        return np.hstack(
            [(project(corners(x), v)[:, :2] - q).ravel() for v, q in observations]
        )

    result = least_squares(loss, np.r_[a, b - a, c - a], loss="soft_l1", f_scale=2)
    return {
        "corners": corners(result.x).tolist(),
        "median_px": float(
            np.median(np.linalg.norm(result.fun.reshape(-1, 2), axis=1))
        ),
        "parallax_degrees": min(i["parallax_degrees"] for i in init),
    }


def fit_landmarks(views, marks):
    by_name = {v["name"]: v for v in views}
    out = {}
    for key, rows in marks.items():
        obs = [(by_name[name], q) for name, q in rows.items()]
        if any(v["check"] or v.get("skip") for v, _ in obs):
            raise ValueError(f"{key} uses an evaluation frame")
        out[key] = (fit_panel if np.ndim(obs[0][1]) == 2 else triangulate)(obs)
    return out


def audit(parts):
    """Audit named components. Report suspicious assemblies, never move them silently."""
    warnings = []
    names = set()
    for part in parts:
        name = part["id"]
        if name in names:
            raise ValueError(f"Duplicate ID {name}")
        names.add(name)
    for group in sorted({p.get("group", p["id"]) for p in parts}):
        body = [p for p in parts if p.get("group", p["id"]) == group]
        if len(body) < 2:
            continue
        ranges = np.asarray([p["bounds"] for p in body])
        lo, hi = ranges[:, 0], ranges[:, 1]
        dims = hi - lo
        sep = np.maximum(0, lo[:, None] - hi[None, :])
        gaps = np.linalg.norm(sep + sep.transpose(1, 0, 2), axis=2)
        tol = max(1e-6, float(0.07 * np.median(dims.max(axis=1))))
        reach = gaps <= tol
        for i in range(len(body)):
            reach |= reach[:, i, None] & reach[None, i, :]
        if not reach.all():
            warnings.append(
                {
                    "group": group,
                    "reason": "disconnected",
                    "members": [p["id"] for p in body],
                }
            )
        for i, (dx, dy, dz) in enumerate(dims):
            if dy > 0.4 * min(dx, dz):
                continue
            for j, obj in enumerate(body):
                center = (hi[j] + lo[j]) / 2
                if (
                    i != j
                    and abs(lo[j, 1] - hi[i, 1]) < tol
                    and dims[j, 0] * dims[j, 2] < 0.4 * dx * dz
                    and lo[i, 0] <= center[0] <= hi[i, 0]
                    and lo[i, 2] <= center[2] <= hi[i, 2]
                ):
                    warnings.append(
                        {
                            "group": group,
                            "reason": "check independent placement",
                            "object": obj["id"],
                            "support": body[i]["id"],
                        }
                    )
    return warnings


def fit_construction(
    views, marks, anchors, initial, bounds, *, prior_sigma=None, pixel_scale=2.0
):
    """Fit a run-local builder's shared parameters to named, visible 3D anchors.

    anchors(x) returns a dict of {feature: world_xyz}. marks uses the point format
    from marks.json. The builder owns physical constraints such as shared supports.
    """
    cameras = {v["name"]: v for v in views}
    observations = []
    for key, samples in marks.items():
        for name, xy in samples.items():
            cam = cameras[name]
            if cam.get("check") or cam.get("skip"):
                raise ValueError(f"{name} cannot be used for fitting")
            if np.shape(xy) != (2,) or not np.isfinite(xy).all():
                raise ValueError(f"Expected a visible point for {key} in {name}")
            observations.append((key, cam, xy))
    if len({v["name"] for _, v, _ in observations}) < 2:
        raise ValueError("Choose at least two fit views")
    initial = np.asarray(initial, dtype=float)
    if prior_sigma is not None:
        prior_sigma = np.asarray(prior_sigma, dtype=float)
        if prior_sigma.shape != initial.shape or not np.all(
            np.isfinite(prior_sigma) & (prior_sigma > 0)
        ):
            raise ValueError("Use a positive prior width per parameter")

    def errors(x):
        pts = anchors(x)
        xyz = np.asarray([pts[k] for k, _, _ in observations])
        if xyz.shape != (len(observations), 3) or not np.isfinite(xyz).all():
            raise ValueError("Builder must return finite 3D anchors")
        results = []
        for point, (key, view, xy) in zip(xyz, observations):
            u, v, z = project([point], view)[0]
            if z <= 0:
                raise ValueError(f"Anchor {key} behind camera. Narrow the bounds.")
            results.append([u - xy[0], v - xy[1]])
        return np.asarray(results)

    def loss(x):
        delta = errors(x).ravel()
        if prior_sigma is None:
            return delta
        return np.r_[delta, pixel_scale * (x - initial) / prior_sigma]

    result = least_squares(
        loss, initial, bounds=bounds, loss="soft_l1", f_scale=pixel_scale, x_scale="jac"
    )
    if not result.success:
        raise ValueError(result.message)
    before = np.linalg.norm(errors(initial), axis=1)
    after = np.linalg.norm(errors(result.x), axis=1)
    return {
        "parameters": result.x.tolist(),
        "at_bound": np.flatnonzero(result.active_mask).tolist(),
        "initial_median_px": float(np.median(before)),
        "median_px": float(np.median(after)),
        "residuals": [
            {"feature": key, "view": v["name"], "px": float(err)}
            for (key, v, _), err in zip(observations, after)
        ],
    }
