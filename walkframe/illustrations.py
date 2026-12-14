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


def plan(points, views):
    """Top-down XZ projection. Color records height, fans use the camera heading."""
    xyz = np.asarray(points, dtype=float)[:, :3]
    xz = xyz[:, [0, 2]]
    lo, hi = np.percentile(xz, [1, 99], axis=0)
    # Use the long dimension along the horizontal axis without stretching the room.
    turn = (hi - lo)[1] > (hi - lo)[0]
    if turn:
        xz = xz[:, ::-1] * [1, -1]
        lo, hi = np.percentile(xz, [1, 99], axis=0)
    scale = min(np.array([1420, 830]) / np.maximum(hi - lo, 1e-6))

    def screen(p):
        return np.rint((p - (hi + lo) / 2) * scale + [800, 475]).astype(np.int32)

    out = np.full((990, 1600, 3), (29, 22, 16), np.uint8)
    for i in range(0, 1600, 44):
        cv.line(out, (i, 0), (i, 989), (39, 30, 23))
        if i < 990:
            cv.line(out, (0, i), (1599, i), (39, 30, 23))
    xy = screen(xz)
    low, high = np.percentile(xyz[:, 1], [1, 99])
    t = np.clip((xyz[:, 1] - low) / max(high - low, 1e-6), 0, 1)
    color = np.array([[184, 102, 57], [228, 206, 74], [138, 248, 203], [113, 193, 253]])
    rgb = np.stack([np.interp(t, np.linspace(0, 1, 4), c) for c in color.T], axis=1)
    keep = (xy[:, 0] > 3) & (xy[:, 0] < 1597) & (xy[:, 1] > 3) & (xy[:, 1] < 987)
    xx, yy = xy[keep].T
    for dx, dy in [(0, 1), (1, 0), (-1, 0), (0, -1), (0, 0)]:
        out[yy + dy, xx + dx] = rgb[keep]
    paths = {}
    for v in views:
        if not v.get("skip"):
            paths.setdefault((v["clip"], v.get("shot")), []).append(v)
    for i, rows in enumerate(paths.values()):
        rows.sort(key=lambda v: v.get("t", 0))
        c = [(94, 255, 209), (241, 196, 93), (125, 113, 255)][i % 3]
        pos = np.asarray([v["position"] for v in rows])[:, [0, 2]]
        if turn:
            pos = pos[:, ::-1] * [1, -1]
        path = screen(pos)
        overlay = out.copy()
        for j in np.linspace(0, len(path) - 1, min(len(path), 8), dtype=int):
            v = rows[j]
            if "R" not in v:
                continue
            R = np.asarray(v["R"]).reshape(3, 3)
            # Project the two mid-height boundary rays onto the horizontal plane.
            ratio = v["w"] / (2 * v["f"])
            d = (R[2] + np.array([[-ratio], [ratio]]) * R[0])[:, [0, 2]]
            if turn:
                d = d[:, ::-1] * [1, -1]
            triangle = np.int32([path[j], *(path[j] + d * 99)])
            cv.fillConvexPoly(overlay, triangle, c, cv.LINE_AA)
            cv.polylines(out, [triangle], True, c, 1, cv.LINE_AA)
        out = cv.addWeighted(out, 0.82, overlay, 0.18, 0)
        for j in range(1, len(path)):
            if rows[j].get("t", 0) - rows[j - 1].get("t", 0) > 0.6:
                continue
            cv.line(out, path[j - 1], path[j], (24, 18, 14), 6, cv.LINE_AA)
            cv.line(out, path[j - 1], path[j], c, 2, cv.LINE_AA)
        cv.circle(out, path[0], 8, c, -1, cv.LINE_AA)
    return out


def boundaries(photo, labels):
    """Visible model outlines over the same source pose."""
    if labels.shape != photo.shape[:2]:
        raise ValueError("Mismatched source and labels")
    edges = np.zeros(labels.shape, np.uint8)
    edges[1:] |= labels[1:] != labels[:-1]
    edges[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    radius = max(1, round(max(labels.shape) / 1000))
    ink = cv.dilate(edges, None, iterations=radius)
    edge = cv.GaussianBlur(cv.Canny(photo, 45, 95), (7, 7), 1.6)
    out = cv.convertScaleAbs(photo, alpha=0.54)
    out[ink > 0] = [247, 203, 74]
    out[(ink > 0) & (edge > 15)] = [140, 255, 212]
    return out


def depth_colors(packed, near, far):
    """Decode log camera depth and stretch colors to the central 96% of the view."""
    valid = packed[:, :, 0] == 255
    if not valid.any():
        raise ValueError("No visible mesh depth")
    log_depth = (packed[:, :, 2].astype(float) * 256 + packed[:, :, 1]) / 65535
    z = near * (far / near) ** log_depth
    lo, hi = np.percentile(z[valid], [2, 98])
    u = np.clip((np.log(z) - np.log(lo)) / max(0.0001, np.log(hi / lo)), 0, 1)
    lut = np.array(
        [
            [170, 244, 255],
            [94, 157, 255],
            [125, 71, 235],
            [176, 60, 158],
            [158, 55, 72],
            [71, 33, 21],
        ]
    )
    table = np.array(
        [
            np.interp(np.linspace(0, 1, 256), np.linspace(0, 1, len(lut)), channel)
            for channel in lut.T
        ]
    ).T.astype("uint8")
    out = table[np.uint8(u * 255)]
    out[~valid] = (24, 18, 14)
    return out
