"""Measure visible object projections against independent, native video masks."""

import hashlib
from collections import defaultdict
from math import sqrt

import cv2 as cv
import numpy as np

from .cameras import read, write
from .passes import signature
from .publish import safe

METRICS = ("placement", "shape", "size", "appearance", "axis", "shift_px")
SPLITS = ("fit", "check")


def _pose(mask):
    y, x = np.nonzero(mask)
    center = np.array([x.mean(), y.mean()])
    span = np.array([np.ptp(x) + 1, np.ptp(y) + 1])
    radius = np.sqrt(np.max((x - center[0]) ** 2 + (y - center[1]) ** 2)) + 1
    return center, span, len(x), radius


def _align(center, target, scale, angle):
    matrix = cv.getRotationMatrix2D(tuple(center), scale=scale, angle=angle)
    matrix[:, 2] += target - center
    return matrix


def _warp(mask, matrix, size):
    return cv.warpAffine(np.uint8(mask), matrix, size, flags=cv.INTER_NEAREST) > 0


def _iou(a, b):
    union = np.count_nonzero(a | b)
    return np.count_nonzero(a & b) / union if union else 0.0


def _register(a, b, mid):
    # A full circle permits upside-down objects. Prefer the smaller correction
    # when pixel quantization makes two rotations effectively equivalent.
    def overlap(angle):
        return _iou(a, _warp(b, _align(mid, mid, 1.0, angle), a.shape[::-1]))

    scores = {i: overlap(i) for i in range(-170, 181, 10)}
    first = max(scores, key=scores.get)
    for i in range(first - 9, first + 10):
        scores[(i + 180) % 360 - 180] = overlap(i)
    peak = max(scores.values())
    angle = min((k for k in scores if scores[k] >= peak - 0.002), key=abs)
    # The axis is undirected. A disk or a square cannot identify one reliably.
    alternatives = [
        score for k, score in scores.items() if abs((angle - k + 90) % 180 - 90) > 25
    ]
    axis = abs((angle + 90) % 180 - 90) if peak - max(alternatives) > 0.04 else None
    return angle, axis, 100 * (1 - scores[angle])


def measure(ref, model, photo, render):
    """Report separate errors. The inputs describe visible pixels, not full 3D poses."""
    ref, model = np.asarray(ref, bool), np.asarray(model, bool)
    if ref.ndim != 2 or model.shape != ref.shape or photo.shape != render.shape or (
        photo.shape != (*ref.shape, 3)
    ):
        raise ValueError("Expected two masks and two RGB images on one grid")
    if not ref.any():
        return {"status": "no_reference"}
    if not model.any():
        return {"status": "missing", "raw_iou": 0.0}
    rc, rs, ra, rr = _pose(ref)
    mc, ms, ma, mr = _pose(model)
    raw = {"raw_iou": _iou(ref, model)}
    if any(m[[0, -1]].any() or m[:, [0, -1]].any() for m in (ref, model)):
        return dict(raw, status="clipped")
    if min(ra, ma) < 128 or min(*rs, *ms) < 8:
        return dict(raw, status="small")

    scale = sqrt(ra / ma)
    mid = np.array([95.5, 95.5])
    factor = 93 / max(rr, mr * scale)
    # Normalize independently into a common padded canvas. A large translation
    # must not erase the portion of a silhouette outside the other object's box.
    a = _warp(ref, _align(rc, mid, factor, 0), (192, 192))
    b = _warp(model, _align(mc, mid, scale * factor, 0), (192, 192))
    if min(a.sum(), b.sum()) < 128:
        return dict(raw, status="sparse")
    angle, axis, shape = _register(a, b, mid)
    matrix = _align(mc, rc, scale, angle)
    size = ref.shape[::-1]
    matched = _warp(model, matrix, size)
    # Avoid sampling background even when enlarging the rendered object.
    inside = _warp(cv.erode(np.uint8(model), None), matrix, size)
    ok = inside & (cv.erode(np.uint8(matched & ref), None, iterations=2) > 0)
    rgb = None
    if ok.sum() >= 36:
        color = cv.warpAffine(render, matrix, size)
        rgb = float(np.abs(photo[ok].astype(float) - color[ok]).mean())
    shift = float(np.linalg.norm(rc - mc))
    return dict(
        raw, status="ok", shift_px=shift, placement=float(100 * shift / np.linalg.norm(rs)),
        offset_px=(mc - rc).tolist(), size=100 * abs(1 / scale - 1), shape=shape,
        angle=angle, axis=axis, appearance=rgb, interior=int(ok.sum()), matrix=matrix.tolist(),
    )


def _mean(values):
    values = [v for v in values if v is not None]
    return float(np.mean(values)) if values else None


def summarize(rows, previous=None):
    """Balance instances, compare only paired evidence, and expose losses."""
    old = {(r["object"], r["signature"]): r for r in previous or []}
    by_object = defaultdict(list)
    for r in rows:
        by_object[r["object"]].append(r)
    results = {}
    for key, items in by_object.items():
        valid = [r for r in items if r["status"] == "ok"]
        info = {
            "views": len(items), "usable": len(valid),
            "mean": {m: _mean(r[m] for r in valid) for m in METRICS},
        }
        if previous is not None:
            pairs = [(old.get((key, r["signature"])), r) for r in items]
            common = [(p, r) for p, r in pairs if p and p["status"] == r["status"] == "ok"]
            info["paired"] = len(common)
            info["lost"] = sum(
                1 for p, r in pairs if p and p["status"] == "ok" and r["status"] != "ok"
            )
            info["changes"] = {}
            for m in METRICS:
                shared = [(p[m], r[m]) for p, r in common if None not in (p[m], r[m])]
                info["changes"][m] = {
                    "n": len(shared), "before": _mean(p for p, r in shared),
                    "after": _mean(r for p, r in shared),
                    "delta": _mean(r - p for p, r in shared),
                }
        results[key] = info
    result = {
        "objects": results,
        "mean": {m: _mean(x["mean"][m] for x in results.values()) for m in METRICS},
    }
    if previous is not None:
        current = {(r["object"], r["signature"]) for r in rows}
        result["unmatched_previous"] = [
            [p["object"], p["name"]] for k, p in old.items() if k not in current
        ]
        result["paired_delta"] = {
            m: _mean(x["changes"][m]["delta"] for x in results.values()) for m in METRICS
        }
    return result


def _references(run, config):
    """Read sparse PNGs or an audited shot from scripts.video_evidence."""
    if "archive" in config:
        root = safe(run, config["archive"])
        views = read(safe(root, "views.json"))
        with np.load(safe(root, "masks.npz"), allow_pickle=False) as archive:
            names = archive["names"].tolist()
            masks = archive["masks"]
        if (masks.ndim != 4 or masks.dtype != bool or len(set(names)) != len(names)
                or masks.shape[:2] != (len(views), len(names))):
            raise ValueError("Expected boolean shot masks [view, object, height, width]")
        for j, key in enumerate(names):
            spec = config.get("objects", {}).get(key, {})
            for v, mask in zip(views, masks[:, j]):
                if v["name"] not in spec.get("skip", []):
                    yield key, spec, v["name"], mask
    for key, spec in config.get("objects", {}).items():
        for name, file in spec.get("masks", {}).items():
            path = safe(run, file)
            if path.suffix.lower() != ".png":
                raise ValueError("Use lossless binary reference PNGs")
            yield key, spec, name, path


class InstanceReview:
    def __init__(self, run, views):
        self.frames = defaultdict(dict)
        self.rows = []
        path = run / "instances.json"
        if not path.is_file():
            return
        cameras = {v["name"]: v for v in views if not v.get("skip")}
        for key, spec, name, ref in _references(run, read(path)):
            if not isinstance(key, str) or not key or name not in cameras or key in self.frames[name]:
                raise ValueError(f"Unknown, skipped or duplicate observation {key}/{name}")
            if "ids" in spec and "group" in spec:
                raise ValueError("Choose a group or a list of mesh IDs")
            for field in ("ids", "exclude", "skip"):
                values = spec.get(field, [])
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    raise ValueError(f"{field} must be a list of names")
            self.frames[name][key] = (spec, ref)
        if not self.frames:
            raise ValueError("instances.json needs observed masks")

    def add(self, dest, inventory, view, photo, render, labels):
        name = view["name"]
        if name not in self.frames:
            return
        if photo is None or render is None:
            raise ValueError(f"Missing image for {name}")
        source = signature(view, photo)
        for key, (spec, ref) in self.frames[name].items():
            if not isinstance(ref, np.ndarray):
                ref = cv.imread(str(ref), cv.IMREAD_UNCHANGED)
                if ref is None or ref.dtype != np.uint8 or not np.isin(ref, [0, 1, 255]).all():
                    raise ValueError(f"Expected a binary reference PNG for {key}/{name}")
            if ref.shape != labels.shape:
                raise ValueError(f"Mask size mismatch for {key}/{name}")
            ref = ref > 0
            ids = [
                p for p in inventory
                if (p["id"] in spec["ids"] if "ids" in spec else p["group"] == spec.get("group", key))
                and p["id"] not in spec.get("exclude", [])
            ]
            model = np.isin(labels, [p["index"] for p in ids])
            digest = hashlib.sha256(source.encode() + ref.tobytes()).hexdigest()
            row = dict(
                measure(ref, model, photo, render), object=key, name=name,
                split="check" if view["check"] else "fit", signature=digest,
                members=[p["id"] for p in ids],
            )
            if ref.any():
                from .instance_report import save_crop

                save_crop(dest, row, ref, model, photo, render)
            self.rows.append(row)

    def finish(self, dest, prior):
        from .instance_report import report

        old = prior / "objects/instances.json" if prior else None
        previous = read(old)["views"] if old and old.exists() else None
        summary = {}
        for split in SPLITS:
            rows = [r for r in self.rows if r["split"] == split]
            baseline = None if previous is None else [r for r in previous if r["split"] == split]
            summary[split] = summarize(rows, baseline)
        write(dest / "objects/instances.json", dict(summary, views=self.rows))
        report(dest, prior, summary, self.rows, previous)
        return summary
