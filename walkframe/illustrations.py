"""Small visual diagnostics for stages that would otherwise produce only numbers."""

from pathlib import Path

import cv2 as cv
import numpy as np


def matches(db_path, frames):
    """Show a sample of geometrically verified COLMAP correspondences."""
    import pycolmap as pc

    db = pc.Database.open(db_path)
    try:
        pairs, counts = db.read_two_view_geometry_num_inliers()
        if not counts:
            raise ValueError("No matching pairs yet")

        # Prefer clear overlap with some temporal separation.
        def merit(i):
            a, b = pc.pair_id_to_image_pair(pairs[i])
            return counts[i] * min(1, abs(a - b) / 6) ** 0.5

        a, b = pc.pair_id_to_image_pair(pairs[max(range(len(counts)), key=merit)])
        xy = []
        pictures = []
        for image_id in (a, b):
            pic = cv.imread(str(Path(frames) / db.read_image(image_id).name))
            scale = min(960 / pic.shape[1], 1024 / pic.shape[0])
            pictures.append(
                cv.resize(pic, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
            )
            xy.append(db.read_keypoints(image_id)[:, :2] * scale)
        pairs = db.read_two_view_geometry(a, b).inlier_matches
    finally:
        db.close()
    h = max(p.shape[0] for p in pictures)
    w = pictures[0].shape[1] + 18
    out = np.full((h, w + pictures[1].shape[1], 3), (26, 21, 19), np.uint8)
    for pic, x in zip(pictures, (0, w)):
        out[: pic.shape[0], x : x + pic.shape[1]] = pic
    overlay = out.copy()
    points = []
    for i, j in pairs[np.linspace(0, len(pairs) - 1, min(len(pairs), 36), dtype=int)]:
        start = tuple(np.rint(xy[0][i]).astype(int))
        end = tuple(np.rint(xy[1][j] + [w, 0]).astype(int))
        color = (116, 245, 197) if start[1] < h / 2 else (254, 214, 99)
        cv.line(overlay, start, end, color, 1, cv.LINE_AA)
        points.extend([(start, color), (end, color)])
    out = cv.addWeighted(overlay, 0.68, out, 0.32, 0)
    for point, color in points:
        cv.circle(out, point, 4, (24, 23, 17), -1, cv.LINE_AA)
        cv.circle(out, point, 3, color, -1, cv.LINE_AA)
    return out


def cloud(points, views):
    """Orthographic view of reconstructed points and registered camera tracks."""
    data = np.asarray(points, dtype=float)
    if not len(data):
        raise ValueError("No points available")
    basis = np.array([[0.80, 0, -0.60], [0.36, -0.80, 0.48]])
    p = data[:, :3] @ basis.T
    lo, hi = np.percentile(p, [0.45, 99.55], axis=0)
    ratio = np.min([1420, 860] / np.maximum(hi - lo, 1e-6))

    def screen(x):
        return np.rint((x - (hi + lo) / 2) * ratio + [800, 500]).astype(int)

    canvas = np.full((1000, 1600, 3), (30, 24, 20), np.uint8)
    xy = screen(p)
    colors = np.clip(data[:, 3:6][:, ::-1] * 1.12 + 9, 0, 255).astype(np.uint8)
    keep = (xy[:, 0] > 3) & (xy[:, 0] < 1597) & (xy[:, 1] > 3) & (xy[:, 1] < 997)
    xy, colors = xy[keep], colors[keep]
    for dx, dy in [(0, 0), (-1, 0), (1, 0), (0, 1), (0, -1)]:
        canvas[xy[:, 1] + dy, xy[:, 0] + dx] = colors
    palette = [(117, 251, 213), (255, 202, 99), (90, 147, 255)]
    for i, key in enumerate(sorted({v["clip"] for v in views})):
        cameras = np.array([v["position"] for v in views if v["clip"] == key])
        path = screen(cameras @ basis.T).astype(np.int32)
        color = palette[i % len(palette)]
        cv.polylines(canvas, [path], False, (23, 25, 23), 5, cv.LINE_AA)
        cv.polylines(canvas, [path], False, color, 2, cv.LINE_AA)
        for pos in path[:: max(1, len(path) // 12)]:
            cv.circle(canvas, pos, 4, color, -1, cv.LINE_AA)
    return canvas


def ownership(labels):
    """Color each visible surface by mesh ID, keeping background pixels dark."""
    table = np.random.default_rng(42).integers(
        50, 246, size=(int(labels.max()) + 1, 3), dtype=np.uint8
    )
    table[0] = (30, 24, 20)
    return table[labels]


def sweep_chart(proposal):
    canvas = np.full((550, 1040, 3), (32, 26, 21), np.uint8)
    subsets = proposal["subsets"]
    values = [v for part in subsets for v in part["scores"] if v is not None]
    if not values:
        raise ValueError("Insufficient signal for a depth plot")
    low, high = min(values), max(values)

    def x(i):
        return int(90 + 880 * i / (len(proposal["offsets"]) - 1))

    def y(v):
        return int(445 - 350 * (v - low) / max(1e-6, high - low))

    for h in range(5):
        val = low + (high - low) * h / 4
        cv.line(canvas, (85, y(val)), (970, y(val)), (63, 57, 51), 1)
        cv.putText(
            canvas,
            f"{val:.2f}",
            (12, y(val) + 6),
            0,
            0.55,
            (185, 180, 180),
            1,
            cv.LINE_AA,
        )
    for i in [0, len(proposal["offsets"]) // 2, len(proposal["offsets"]) - 1]:
        cv.putText(
            canvas,
            f"{proposal['offsets'][i]:.3f}",
            (x(i) - 32, 495),
            0,
            0.6,
            (185, 180, 180),
            1,
            cv.LINE_AA,
        )
    cv.line(canvas, (530, 80), (530, 458), (100, 94, 83), 1)
    for n, (part, color) in enumerate(zip(subsets, [(117, 251, 213), (255, 202, 99)])):
        cv.putText(
            canvas,
            "View set " + str(n + 1),
            (90 + 170 * n, 48),
            0,
            0.68,
            color,
            2,
            cv.LINE_AA,
        )
        prev = None
        for i, v in enumerate(part["scores"]):
            if v is None:
                prev = None
                continue
            pt = (x(i), y(v))
            if prev is not None:
                cv.line(canvas, prev, pt, color, 2, cv.LINE_AA)
            cv.circle(canvas, pt, 7 if part["peak"] == i else 3, color, -1, cv.LINE_AA)
            prev = pt
    return canvas
