"""Find visible parts for which independent movement better explains the footage."""

import cv2 as cv
import numpy as np
from scipy.optimize import minimize

from .cameras import read, write
from .preview import status
from .publish import geometry_digest


def discrepancy(sample, delta):
    """First-order hypothesis: move the visible silhouette at the object's center depth."""
    view, depth, xy, cost = sample
    dx, dy, dz = np.asarray(view["R"]) @ delta
    if depth + dz <= 0:
        return 1.0
    center = np.array([view["w"], view["h"]]) * 0.5 - 0.5
    new = center + ((xy - center) * depth + np.array([dx, dy]) * view["f"]) / (
        depth + dz
    )
    values = cv.remap(
        cost,
        new.astype("f").reshape(-1, 1, 2),
        None,
        cv.INTER_LINEAR,
        borderMode=cv.BORDER_CONSTANT,
        borderValue=255,
    )
    return float(values.mean() / 255)


def estimate(samples, limit):
    """Return a proposal only if it transfers to a second set of camera poses."""
    if len(samples) < 6:
        return None
    fit = samples[::2]
    check = samples[1::2]

    def objective(x):
        return np.mean([discrepancy(s, x * limit) for s in fit]) + 0.025 * np.dot(x, x)

    seeds = np.vstack([np.zeros(3), np.random.default_rng(42).uniform(-1, 1, (48, 3))])
    initial = min(seeds, key=objective)
    opt = minimize(
        objective,
        initial,
        method="Powell",
        bounds=[(-1.0, 1.0)] * 3,
        options={"maxiter": 5, "xtol": 0.01},
    )
    delta = opt.x * limit
    gains = [discrepancy(s, np.zeros(3)) - discrepancy(s, delta) for s in check]
    if np.mean(gains) < 0.035 or np.mean(np.array(gains) > 0) < 0.65:
        return None
    return {
        "shift": delta.tolist(),
        "gain": float(np.mean(gains)),
        "boundary": bool(max(abs(opt.x)) > 0.945),
        "views": [s[0]["name"] for s in check],
    }


def probe(run, limit):
    status(run, "Testing small translations against visible boundaries")
    if limit <= 0:
        raise ValueError("Choose a positive displacement limit in scene units")
    if geometry_digest(run) != read(run / "baked/index.json")["geometry"]:
        raise ValueError("Geometry changed. Regenerate object masks with bake.")
    items = read(run / "inventory.json")
    views = [
        v for v in read(run / "cameras.json") if not v["check"] and not v.get("skip")
    ]
    bank = {item["id"]: [] for item in items}
    rng = np.random.default_rng(24)
    for v in views:
        labels = np.load(run / "masks" / (v["name"] + ".npy"))
        im = cv.imread(str(run / "rectified" / v["name"]), 0)
        edges = cv.Canny(cv.GaussianBlur(im, (5, 5), 0.95), 25, 65)
        distance = cv.distanceTransform(255 - edges, cv.DIST_L2, 3)
        cost = np.round(255 * (1 - np.exp(-distance / max(3, v["f"] * 0.01)))).astype(
            "uint8"
        )
        counts = np.bincount(labels.ravel(), minlength=len(items) + 1)
        for obj in items:
            idx = obj["index"]
            if counts[idx] < 120:
                continue
            center = np.mean(obj["bounds"], axis=0)
            depth = np.dot(v["R"][2], center - v["position"])
            if depth <= 0:
                continue
            seg = np.uint8(labels == idx)
            y, x = np.where(seg - cv.erode(seg, np.ones((3, 3), "uint8")))
            keep = (x > 6) & (y > 6) & (x < v["w"] - 7) & (y < v["h"] - 7)
            xy = np.column_stack([x[keep], y[keep]])
            if len(xy) < 25:
                continue
            selected = xy[rng.choice(len(xy), min(120, len(xy)), replace=False)]
            # Keep only the costs in the object's visible region plus search margin.
            margin = min(
                max(im.shape), int(2 * v["f"] * limit / max(0.01, depth - limit)) + 12
            )
            left, top = np.maximum(xy.min(0) - margin, 0)
            right, bottom = xy.max(0) + margin + 1
            sub = dict(v, w=v["w"] - 2 * int(left), h=v["h"] - 2 * int(top))
            row = (
                sub,
                depth,
                selected - [left, top],
                cost[top:bottom, left:right].copy(),
            )
            series = bank[obj["id"]]
            series.append((counts[idx], row))
            if len(series) > 18:
                series.pop(min(range(len(series)), key=lambda i: series[i][0]))
    found = []
    for name, pairs in bank.items():
        subset = sorted((v for _, v in pairs), key=lambda r: r[0]["name"])
        hint = estimate(subset, limit)
        if hint:
            found.append(dict(id=name, **hint))
    write(run / "proposals.json", sorted(found, key=lambda r: -r["gain"]))
    status(run, f"Checked {len(items)} parts · {len(found)} candidate adjustments")
    print(
        f"{len(found)} hypotheses. Inspect signs, support and occlusions before moving anything."
    )
