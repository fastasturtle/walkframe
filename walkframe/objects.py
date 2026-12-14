"""Per-instance visual review. The RGB edge map is evidence, not a segmentation."""

import hashlib
import math
from pathlib import Path

import cv2 as cv
import numpy as np

from .cameras import read, write
from .passes import signature


def edges(image):
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    return cv.Canny(cv.GaussianBlur(gray, (5, 5), 1.1), 22, 55) > 0


def distance(a):
    return cv.distanceTransform((~a).astype("uint8"), cv.DIST_L2, 5)


def inspect_crop(photo, render, labels, mask):
    """Measure the visible boundary (including holes) and internal seams separately."""
    m = mask.astype("uint8")
    n = int(m.sum())
    r = math.sqrt(n)
    cap = max(4.0, min(0.11 * r, 36.0))
    boundary = mask & (cv.erode(m, np.ones((3, 3), "uint8")) == 0)
    # Do not reward either contour for coinciding with the frame edge.
    boundary[:2] = boundary[-2:] = False
    boundary[:, :2] = boundary[:, -2:] = False
    inside = cv.erode(m, np.ones((7, 7), "uint8")) > 0
    seams = inside & (
        (labels != np.roll(labels, 1, 0)) | (labels != np.roll(labels, 1, 1))
    )
    seams[0, :] = seams[:, 0] = False
    model_detail = inside & (edges(render) | seams)
    obs = edges(photo)
    domain = cv.dilate(m, np.ones((7, 7), "uint8")) > 0
    near = obs & domain
    di = distance(obs)
    dm = distance(boundary | model_detail)

    def mean(a):
        if not len(a):
            return None
        return float(np.minimum(a, cap).mean())

    border = mean(di[boundary])
    internal = mean(di[model_detail])
    missing = mean(dm[near])
    parts = [(border, 0.42), (internal, 0.27), (missing, 0.31)]
    available = [(v, w) for v, w in parts if v is not None]
    error = sum(v * w for v, w in available) / max(0.001, sum(w for _, w in available))
    contours, hierarchy = cv.findContours(m, cv.RETR_CCOMP, cv.CHAIN_APPROX_SIMPLE)
    openings = (
        0
        if hierarchy is None
        else sum(
            1
            for c, h in zip(contours, hierarchy[0])
            if h[3] >= 0 and cv.contourArea(c) > max(6, 0.001 * n)
        )
    )
    diagnostic = (photo * 0.24).astype("uint8")
    diagnostic[near] = [45, 135, 255]
    diagnostic[boundary | model_detail] = [255, 202, 59]
    diagnostic[(near & (dm < 2)) | ((boundary | model_detail) & (di < 2))] = [
        220,
        255,
        225,
    ]
    return {
        "boundary_px": border,
        "internal_px": internal,
        "unexplained_px": missing,
        "visible_holes": openings,
        "error": error / cap if available else None,
    }, diagnostic


def square(a, side):
    h, w = a.shape[:2]
    s = side / max(h, w)
    result = np.full((side, side, 3), 23, np.uint8)
    image = cv.resize(
        a,
        (max(1, round(w * s)), max(1, round(h * s))),
        interpolation=cv.INTER_AREA if s < 1 else cv.INTER_LINEAR,
    )
    h, w = image.shape[:2]
    x = (side - w) // 2
    y = (side - h) // 2
    result[y : y + h, x : x + w] = image
    return result


def sheet(path, name, items):
    """One view per column, identical crop and scale within each column."""
    out = []
    for item in items:
        tiles = []
        for title, im in item:
            tile = square(im, 310)
            bar = np.full((26, 310, 3), 31, np.uint8)
            cv.putText(
                bar, title[:43], (6, 18), 0, 0.45, (239, 247, 233), 1, cv.LINE_AA
            )
            tiles.extend([bar, tile])
        out.append(np.vstack(tiles))
    pixels = np.hstack(out)
    top = np.full((36, pixels.shape[1], 3), 22, np.uint8)
    cv.putText(top, name[:85], (9, 24), 0, 0.54, (153, 249, 199), 1, cv.LINE_AA)
    if not cv.imwrite(str(path), np.vstack([top, pixels])):
        raise OSError(str(path))


def select_views(rows, n=3):
    """Prefer useful image size and angular diversity over near-duplicate frames."""
    chosen = []
    pool = sorted(rows, key=lambda a: a["name"])
    while pool and len(chosen) < n:

        def value(row):
            novelty = min(
                (
                    np.linalg.norm(np.subtract(row["bearing"], other["bearing"]))
                    for other in chosen
                ),
                default=1.0,
            )
            return (
                math.sqrt(row["area"])
                * (0.14 + min(novelty, 1))
                * (0.6 + (row["error"] or 0))
            )

        pick = max(pool, key=value)
        chosen.append(pick)
        pool.remove(pick)
    return chosen


class ObjectReview:
    def __init__(self, dest, inventory, previous=None):
        self.dest = Path(dest) / "objects"
        self.dest.mkdir(parents=True, exist_ok=True)
        self.groups = {}
        for obj in inventory:
            group = self.groups.setdefault(obj["group"], [])
            group.append(obj)
        self.rows = {k: [] for k in self.groups}
        self.total = {"fit": 0, "check": 0}
        self.previous = {}
        if previous is not None:
            f = Path(previous) / "objects/index.json"
            if f.exists():
                for group in read(f)["objects"]:
                    for row in group["views"]:
                        self.previous[(group["group"], row["signature"])] = row

    def add(self, view, photo, render, labels):
        if photo.shape != render.shape or photo.shape[:2] != labels.shape:
            raise ValueError("Mismatched audit images")
        h, w = labels.shape
        split = "check" if view.get("check") else "fit"
        self.total[split] += 1
        sig = signature(view, photo)
        counts = np.bincount(labels.ravel())
        for group, objects in self.groups.items():
            ids = [p["index"] for p in objects]
            area = sum(int(counts[j]) for j in ids if j < len(counts))
            if area < max(100, 0.0003 * h * w):
                continue
            mask = np.isin(labels, ids)
            y, x = np.where(mask)
            pad = max(12, round(max(np.ptp(x), np.ptp(y)) * 0.23))
            rect = [
                max(0, int(x.min()) - pad),
                max(0, int(y.min()) - pad),
                min(w, int(x.max()) + pad + 1),
                min(h, int(y.max()) + pad + 1),
            ]
            old = self.previous.get((group, sig))
            if old:
                # A union preserves context when a candidate changes the silhouette.
                rect = [
                    (min if i < 2 else max)(u, v)
                    for i, (u, v) in enumerate(zip(rect, old["crop"]))
                ]
            x0, y0, x1, y1 = rect
            region = np.s_[y0:y1, x0:x1]
            info, diagnostic = inspect_crop(
                photo[region], render[region], labels[region], mask[region]
            )
            ranges = np.asarray([p["bounds"] for p in objects])
            center = (ranges[:, 0].min(0) + ranges[:, 1].max(0)) / 2
            bearing = np.asarray(view["position"], dtype=float) - center
            bearing /= max(1e-8, np.linalg.norm(bearing))
            row = dict(
                name=view["name"],
                signature=sig,
                split=split,
                crop=rect,
                area=area / (w * h),
                bearing=bearing.tolist(),
                **info,
            )
            if old and old["error"] is not None and row["error"] is not None:
                row["delta"] = row["error"] - old["error"]
            # Keep compact crops locally. File names never contain user-provided IDs.
            row["file"] = (
                hashlib.sha256((group + sig).encode()).hexdigest()[:24] + ".jpg"
            )
            tile = np.hstack(
                [
                    square(img, 310)
                    for img in (photo[region], render[region], diagnostic)
                ]
            )
            if not cv.imwrite(
                str(self.dest / row["file"]), tile, [cv.IMWRITE_JPEG_QUALITY, 96]
            ):
                raise OSError(row["file"])
            self.rows[group].append(row)

    def finish(self):
        report = []
        for group, rows in self.rows.items():
            slug = hashlib.sha256(group.encode()).hexdigest()[:12]
            summary = {
                "group": group,
                "members": [x["id"] for x in self.groups[group]],
                "views": rows,
            }
            for split in self.total:
                pool = [r for r in rows if r["split"] == split]
                selected = select_views(pool)
                if selected:
                    filename = f"{split}-{slug}.jpg"
                    columns = []
                    for row in selected:
                        a, b, c = np.hsplit(cv.imread(str(self.dest / row["file"])), 3)
                        columns.append(
                            [
                                ("Video / " + row["name"], a),
                                ("Rendered", b),
                                ("Edges / orange video, blue model", c),
                            ]
                        )
                    sheet(self.dest / filename, group + " / " + split, columns)
                    summary[split + "_sheet"] = filename
                usable = [r for r in pool if r["error"] is not None]
                summary[split + "_error"] = (
                    float(np.mean([r["error"] for r in usable])) if usable else None
                )
                if split == "fit":
                    summary["priority"] = sum(
                        math.sqrt(r["area"]) * r["error"] for r in usable
                    ) / max(1, self.total[split])
            report.append(summary)
        report.sort(key=lambda t: (-t["priority"], t["group"]))
        write(self.dest / "index.json", {"frames": self.total, "objects": report})
        todo = [
            "# Construction review",
            "",
            "Open the fit sheets first. Blue marks model edges, orange marks video edges and pale green indicates agreement within two pixels. Inspect gaps, cross sections, support and joints. Record the competing construction, changes, regression checks and decision in the run ledger.",
            "",
        ]
        for item in report:
            group = item["group"].replace("\n", " ")
            links = " / ".join(
                f"[{split}]({item[split + '_sheet']})"
                for split in self.total
                if item.get(split + "_sheet")
            )
            todo.append(
                f"- {group} ({item['priority']:.4f}) — {links or 'No usable crop. Inspect coverage.'}"
            )
        (self.dest / "review.md").write_text("\n".join(todo) + "\n", encoding="utf-8")
        return report
