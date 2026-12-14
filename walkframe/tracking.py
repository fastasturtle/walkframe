"""Cross-frame geometry checks and optional pose refinement between solved frames."""

import json

import cv2 as cv
import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from .cameras import read, write
from .geometry import project, rays


def refine(left, right, images, tracks, K):
    """Refine only the in-between poses. Keep the anchors and original split intact."""
    if (
        len(images) < 3
        or right.get("shot") != left.get("shot")
        or right["t"] - left["t"] > 0.6
    ):
        return []
    controls = []
    for view, img in ((left, images[0]), (right, images[-1])):
        data = tracks.get(view["name"])
        if data is None or len(data) < 16:
            continue
        sample = data[np.linspace(0, len(data) - 1, min(len(data), 420), dtype=int)]
        controls.append(
            (img, sample[:, 1:4].copy(), np.ascontiguousarray(sample[:, 4:], dtype="f"))
        )
    if not controls:
        return []
    rotation = Slerp([0, 1], Rotation.from_matrix([left["R"], right["R"]]))
    poses = []
    for j, img in enumerate(images[1:-1], 1):
        alpha = j / (len(images) - 1)
        R = rotation(alpha).as_matrix()
        pos = (1 - alpha) * np.array(left["position"]) + alpha * np.array(
            right["position"]
        )
        samples = []
        for anchor, world, xy in controls:
            q = project(world, dict(left, R=R, position=pos))
            valid = (
                (q[:, 2] > 0)
                & (q[:, 0] > 3)
                & (q[:, 1] > 3)
                & (q[:, 0] < img.shape[1] - 3)
                & (q[:, 1] < img.shape[0] - 3)
            )
            if valid.sum() < 12:
                continue
            src = xy[valid]
            dst = np.ascontiguousarray(q[valid, :2], dtype="f")

            def flow(a, b, u, v):
                return cv.calcOpticalFlowPyrLK(
                    a,
                    b,
                    u,
                    v.copy(),
                    winSize=(19, 19),
                    maxLevel=2,
                    flags=cv.OPTFLOW_USE_INITIAL_FLOW,
                )

            nxt, s, e = flow(anchor, img, src, dst)
            back, t, _ = flow(img, anchor, nxt, src)
            use = (
                (s.ravel() != 0)
                & (t.ravel() != 0)
                & (e.ravel() < 19)
                & (np.linalg.norm(back - src, axis=1) < 1.25)
            )
            samples.append(np.c_[world[valid], nxt, dst, q[valid, 2]][use])
        if sum(map(len, samples)) < 16:
            continue
        data = np.vstack(samples)
        xyz = data[:, :3].copy()
        observed = data[:, 3:5].copy()
        ok, rv, tr, ids = cv.solvePnPRansac(
            xyz,
            observed,
            K,
            None,
            cv.Rodrigues(R)[0],
            (-R @ pos).reshape(3, 1),
            True,
            iterationsCount=55,
            reprojectionError=3.0,
            confidence=0.995,
            flags=cv.SOLVEPNP_ITERATIVE,
        )
        if not ok or len(ids) < max(15, len(xyz) * 0.4):
            continue
        newR = cv.Rodrigues(rv)[0]
        newpos = -newR.T @ tr[:, 0]
        if np.linalg.norm(newR - R) > 0.15 or np.linalg.norm(
            newpos - pos
        ) > 0.05 * np.median(data[:, 7]):
            continue
        baseline = np.median(np.linalg.norm(data[:, 5:7] - observed, axis=1))
        corrected = cv.projectPoints(xyz, rv, tr, K, None)[0].reshape(-1, 2)
        err = np.median(np.linalg.norm(corrected - observed, axis=1))
        if err >= baseline:
            continue
        idx = left["index"] + j
        poses.append(
            dict(
                left,
                name=f"tracked-{idx}",
                index=idx,
                source="tracked",
                position=newpos.tolist(),
                R=newR.tolist(),
                t=left["t"] + alpha * (right["t"] - left["t"]),
                check=False,
            )
        )
    return poses


def panel_report(run):
    """Test whether visible tracks move as if attached to the modeled plane."""
    from .publish import geometry_digest

    if read(run / "baked/index.json")["geometry"] != geometry_digest(run):
        raise ValueError("Rebuild masks with bake before checking parallax")
    spec = read(run / "scene.json")
    planes = {}
    for i, part in enumerate(spec["objects"], 1):
        if part["kind"] != "panel" or any(
            k in part for k in ("position", "rotation", "scale")
        ):
            continue
        a, b, c, _ = np.asarray(part["corners"])
        normal = np.cross(b - a, c - a)
        if np.linalg.norm(normal) < 1e-8:
            continue
        planes[i] = (part["id"], a, normal / np.linalg.norm(normal))
    views = [
        v for v in read(run / "cameras.json") if not v["check"] and not v.get("skip")
    ]
    # Use one vote per track. Require the panel mask to agree at both endpoints.
    groups = {}
    with np.load(run / "tracks.npz") as tracks:
        for v in views:
            rows = tracks.get(v["name"])
            if rows is None or not len(rows):
                continue
            xy = rows[:, 4:]
            x, y = np.rint(xy).astype(int).T
            valid = (x >= 2) & (x < v["w"] - 2) & (y >= 2) & (y < v["h"] - 2)
            mask = np.load(run / "masks" / (v["name"] + ".npy"), mmap_mode="r")
            for j in np.flatnonzero(valid):
                i = int(mask[y[j], x[j]])
                if (
                    i not in planes
                    or not (mask[y[j] - 2 : y[j] + 3, x[j] - 2 : x[j] + 3] == i).all()
                ):
                    continue
                key = (i, int(rows[j, 0]), v.get("shot"), v["clip"])
                groups.setdefault(key, []).append((v, rows[j, 1:4], xy[j]))
    stats = {}
    for (i, key, _, _), samples in groups.items():
        if len(samples) < 2:
            continue
        name, a, n = planes[i]
        view, point, xy = samples[0]
        ray = rays([xy], view)[0]
        if abs(n @ ray) < 0.25:
            continue
        c = np.array(view["position"])
        d = ((a - c) @ n) / (ray @ n)
        if d <= 0:
            continue

        def parallax(sample, point=point, ray=ray):
            direction = point - np.array(sample[0]["position"])
            return np.linalg.norm(np.cross(direction, ray)) / (
                np.linalg.norm(direction) * np.linalg.norm(ray) + 1e-12
            )

        other = max(samples[1:], key=parallax)
        if parallax(other) < 0.035:
            continue
        projected = project([c + ray * d], other[0])[0]
        if projected[2] <= 0:
            continue
        error = float(np.linalg.norm(projected[:2] - other[2]))
        prior = stats.setdefault(name, {}).get(key)
        if prior is None or prior[0] < parallax(other):
            stats[name][key] = (parallax(other), error, float((point - a) @ n))
    result = []
    for name, pairs in stats.items():
        if len(pairs) < 8:
            continue
        _angle, err, offset = np.asarray(list(pairs.values())).T
        result.append(
            {
                "id": name,
                "tracks": len(err),
                "median_px": float(np.median(err)),
                "offset_quantiles": np.percentile(offset, [25, 50, 75]).tolist(),
            }
        )
    result.sort(key=lambda r: -r["median_px"])
    write(run / "parallax.json", result)
    print(json.dumps(result[:10], indent=2))
    return result
