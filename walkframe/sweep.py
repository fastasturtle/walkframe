"""Estimate a panel offset by maximizing cross-view agreement of fine structure."""

import cv2 as cv
import numpy as np

from .cameras import read, write
from .geometry import project
from .illustrations import sweep_chart
from .preview import broadcast, status
from .publish import geometry_digest


def sweep(run, name, span):
    status(run, f"Comparing 31 depth hypotheses for {name}")
    if span <= 0:
        raise ValueError("Span must be positive in scene units")
    if geometry_digest(run) != read(run / "baked/index.json")["geometry"]:
        raise ValueError("Run bake again to update visibility")
    spec = read(run / "scene.json")
    index, part = next(
        ((i, p) for i, p in enumerate(spec["objects"], 1) if p["id"] == name),
        (None, None),
    )
    if not part or part["kind"] != "panel":
        raise ValueError("Select a world-space panel ID")
    if any(a in part for a in ("position", "rotation", "scale")):
        raise ValueError("Use world-space corners")
    points = np.array(part["corners"], float)
    normal = np.cross(points[1] - points[0], points[2] - points[0])
    normal /= np.linalg.norm(normal)
    choices = []
    views = read(run / "cameras.json")
    for v in views:
        if v["check"] or v.get("skip") or v["name"] in part.get("exclude", []):
            continue
        pos = np.asarray(v["position"])
        delta = pos - points.mean(0)
        if abs(normal @ delta) < 0.28 * np.linalg.norm(delta):
            continue
        ids = np.load(run / "masks" / (v["name"] + ".npy"), mmap_mode="r")
        n = int((ids == index).sum())
        if n > 144:
            choices.append((v, pos, n))
    picked = []
    while choices and len(picked) < 12:

        def rank(candidate):
            _, pos, area = candidate
            dist = min((np.linalg.norm(pos - c) for _, c in picked), default=100.0)
            return area**0.35 * min(
                1, dist / max(1e-6, np.linalg.norm(pos - points.mean(0)) * 0.16)
            )

        i = max(range(len(choices)), key=lambda i: rank(choices[i]))
        v, c, _ = choices.pop(i)
        picked.append((v, c))
    if len(picked) < 6:
        raise ValueError("Fewer than six usable views. Keep the prior.")
    data = []
    for v, _ in picked:
        ids = np.load(run / "masks" / (v["name"] + ".npy"))
        im = cv.imread(str(run / "rectified" / v["name"]), 0)
        data.append((v, im, np.uint8(ids == index)))
    dst = np.float32([[0, 0], [191, 0], [0, 191], [191, 191]])

    def score(subset, d):
        samples = []
        masks = []
        for v, im, mask in subset:
            q = project(points + d * normal, v)
            if np.min(q[:, 2]) <= 0:
                continue
            H = cv.getPerspectiveTransform(dst, np.float32(q[:, :2].copy()))
            gray = cv.warpPerspective(
                im, H, (192, 192), flags=cv.WARP_INVERSE_MAP | cv.INTER_LINEAR
            ).astype("f")
            valid = cv.warpPerspective(
                mask, H, (192, 192), flags=cv.WARP_INVERSE_MAP | cv.INTER_NEAREST
            )
            valid = cv.erode(valid, np.ones((9, 9), np.uint8))
            blur = lambda a: cv.boxFilter(a, -1, (9, 9))
            mu = blur(gray)
            sd = np.sqrt(np.maximum(0, blur(gray * gray) - mu * mu))
            samples.append((gray - mu) / np.maximum(sd, 3))
            masks.append((sd > 3) & (valid > 0))
        if len(samples) < 3:
            return None
        a, m = np.array(samples), np.array(masks)
        count = m.sum(0)
        use = count >= max(3, len(subset) // 2)
        if use.sum() < 200:
            return None
        total = (a * m).sum(0)
        sq = (a * a * m).sum(0)
        return float(
            ((total[use] ** 2 - sq[use]) / (count[use] * (count[use] - 1))).mean()
        )

    result = []
    ds = np.linspace(-span, span, 31)
    for subset in [data[::2], data[1::2]]:
        scores = [score(subset, x) for x in ds]
        valid = [i for i, x in enumerate(scores) if x is not None]
        best = max(valid, key=scores.__getitem__) if valid else None
        result.append(
            {"views": [v["name"] for v, _, _ in subset], "scores": scores, "peak": best}
        )
    a, b = [r["peak"] for r in result]
    good = (
        all(
            i is not None
            and 0 < i < 30
            and r["scores"][15] is not None
            and r["scores"][i] - r["scores"][15] > 0.025
            for i, r in zip((a, b), result)
        )
        and abs(a - b) <= 3
    )
    shift = normal * (ds[a] + ds[b]) * 0.5 if good else None
    proposal = {
        "normal": normal.tolist(),
        "offsets": ds.tolist(),
        "subsets": result,
        "candidate": None if shift is None else shift.tolist(),
    }
    write(run / "sweeps" / f"{index}.json", proposal)
    broadcast(
        run,
        lambda: sweep_chart(proposal),
        name,
        "Depth sweep",
        "Horizontal axis · offset from current plane    /    Vertical axis · agreement between views",
    )
    print(name, "candidate:", proposal["candidate"], "(null means keep the prior)")
