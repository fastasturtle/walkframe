"""Preserve local visual evidence across agent iterations."""

import hashlib
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from .cameras import read

METRICS = ("rgb_mae", "edge_px", "detail_rmse")


def signature(view, image):
    """Compare only like-for-like poses, intrinsics, splits and decoded source pixels."""
    h = hashlib.sha256(json.dumps(view, sort_keys=True).encode())
    h.update(image.tobytes())
    return h.hexdigest()


def start_pass(run):
    root = run / "passes"
    root.mkdir(exist_ok=True)
    previous = sorted(
        (
            p
            for p in root.iterdir()
            if p.name.isdigit() and (p / "metrics.json").is_file()
        ),
        key=lambda p: int(p.name),
    )
    number = (
        max((int(p.name) for p in root.iterdir() if p.name.isdigit()), default=0) + 1
    )
    dest = root / f"{number:04d}"
    dest.mkdir()
    prior = previous[-1] if previous else None
    rows = read(prior / "metrics.json")["views"] if prior else []
    return dest, prior, {r["name"]: r for r in rows}


def save_view(dest, prior, old, view, source, rendered, row):
    name = view["name"]
    if Path(name).name != name:
        raise ValueError("Expected a frame basename")
    row["signature"] = signature(view, source)
    file = name + ".png"
    if not cv.imwrite(str(dest / file), rendered):
        raise OSError(file)
    if not prior or old.get(name, {}).get("signature") != row["signature"]:
        return
    before = cv.imread(str(prior / file))
    if before is None or before.shape != rendered.shape:
        return
    row["delta"] = {m: row[m] - old[name][m] for m in METRICS}
    panels = []
    for label, image in zip(
        ("Previous", "Source", "Current"), (before, source, rendered)
    ):
        header = np.full((30, image.shape[1], 3), 28, dtype=np.uint8)
        cv.putText(
            header,
            label,
            (7, 21),
            cv.FONT_HERSHEY_SIMPLEX,
            0.51,
            (235, 255, 242),
            1,
            cv.LINE_AA,
        )
        panels.append(np.vstack([header, image]))
    strip = dest / ("compare-" + file)
    if not cv.imwrite(str(strip), np.hstack(panels)):
        raise OSError(str(strip))
