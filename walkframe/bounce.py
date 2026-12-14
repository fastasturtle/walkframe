"""Optional smooth per-surface residual correction after a multi-light fit."""

import base64

import cv2 as cv
import numpy as np
from scipy.sparse import coo_matrix

from .geometry import project


def smooth_field(folder, total, weight):
    # The normalized filter never mixes disconnected surfaces. Each channel
    # stores a weighted log ratio; the fourth is observation confidence.
    faces = np.fromfile(folder / "faces.bin", np.uint32).reshape(-1, 3)
    n = len(total)
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    a = coo_matrix((np.ones(len(edges), "f"), edges.T), shape=(n, n)).tocsr()
    a += a.T
    norm = np.maximum(a.sum(axis=1).A, 1)
    field = np.column_stack([total, weight])
    for _ in range(22):
        field = 0.4 * field + 0.6 * (a @ field) / norm
    return field[:, :3] / (field[:, 3:] + 0.40)


def correct(folder, run, page, views, encoded, render):
    """Use only non-check training views and interior, front-facing texels."""
    import json

    from .baking import raster

    xyz = np.fromfile(folder / "positions.bin", "f").reshape(-1, 3)
    labels = np.zeros(len(xyz), dtype="i")
    for i, r in enumerate(json.loads((folder / "ranges.json").read_text()), 1):
        if not r["unlit"]:
            labels[r["offset"] : r["offset"] + r["count"]] = i
    normal = np.fromfile(folder / "normals.bin", "f").reshape(-1, 3)
    total = np.zeros_like(xyz)
    counts = np.zeros(len(xyz), "f")
    for v in views:
        if v["check"] or v.get("skip"):
            raise ValueError("Cannot correct lighting with check or excluded frames")
        pixels = project(xyz, v)
        x, y, z = pixels.T
        ok = (
            (labels > 0)
            & (x > 5)
            & (x < v["w"] - 6)
            & (y > 5)
            & (y < v["h"] - 6)
            & (z > 0.08)
        )
        d = np.float32(v["position"]) - xyz
        ok &= (d * normal).sum(1) > 0.34 * np.linalg.norm(d, axis=1)
        ix = np.flatnonzero(ok)
        if not len(ix):
            continue
        u, w = pixels[ix, :2].round().astype(int).T
        mask = raster(page, v, True)
        kernel = np.ones((9, 9), "uint8")
        valid = (cv.erode(mask, kernel)[w, u] == labels[ix]) & (
            cv.dilate(mask, kernel)[w, u] == labels[ix]
        )
        src = cv.imread(str(run / "rectified" / v["name"]))
        src = cv.resize(src, (v["w"], v["h"]), interpolation=cv.INTER_AREA)
        a, b = [
            cv.GaussianBlur(im, (9, 9), 2)[w, u, ::-1].astype("f")
            for im in (src, render(page, v, False))
        ]
        diff = np.log((10 + a) / (10 + b))
        valid &= (a.max(1) < 249) & (a.mean(1) > 22) & (np.abs(diff).max(1) < 0.47)
        ids = ix[valid]
        total[ids] += np.clip(diff[valid], -0.28, 0.28)
        counts[ids] += 1
    gain = smooth_field(folder, total, counts)
    light = np.frombuffer(base64.b64decode(encoded), np.uint8).reshape(-1, 3)
    corrected = light * np.exp(0.82 * gain)
    return base64.b64encode(
        np.clip(np.rint(corrected), 0, 255).astype("uint8").tobytes()
    ).decode("ascii")
