"""Compare geometry builders from completed passes without changing the working scene."""

import hashlib
import json

import cv2 as cv
import numpy as np

from .cameras import read, write
from .objects import select_views, sheet
from .preview import broadcast


def align(tile, rect, union):
    """Put a compact, letterboxed crop back in shared image coordinates."""
    if rect == union:
        return tile
    side = tile.shape[0]

    def transform(box):
        origin = np.array(box[:2])
        size = np.subtract(box[2:], origin)
        scaled = np.maximum(1, np.rint(size * side / max(size)))
        scale = scaled / size
        offset = (side - scaled) // 2 + (0.5 - origin) * scale - 0.5
        return scale, offset

    a, b = transform(rect)
    c, d = transform(union)
    ratio = c / a
    matrix = np.column_stack((np.diag(ratio), d - ratio * b))
    return cv.warpAffine(tile, matrix, (side, side), borderValue=(23, 23, 23))


def compare(run, group, passes, include_checks=False):
    if (
        any(n < 1 for n in passes)
        or len(set(passes)) < 2
        or len(set(passes)) != len(passes)
    ):
        raise ValueError("Supply two or more distinct pass numbers")
    root = run / "passes"
    directories = [root / f"{int(n):04d}" / "objects" for n in passes]
    candidates = []
    for d in directories:
        parts = read(d / "index.json")["objects"]
        item = next((x for x in parts if x["group"] == group), None)
        if not item:
            raise ValueError(f"{group} absent from {d}")
        candidates.append({r["signature"]: r for r in item["views"]})
    shared = set.intersection(*(set(rows) for rows in candidates))

    label = hashlib.sha256(group.encode()).hexdigest()[:12]
    dest = run / "comparisons" / ("-".join(map(str, passes)) + "-" + label)
    if include_checks:
        dest = dest.with_name(dest.name + "-checks")
    dest.mkdir(parents=True, exist_ok=True)
    summary = {"group": group, "passes": passes}
    for split in ["fit", "check"] if include_checks else ["fit"]:
        pool = [
            candidates[0][key]
            for key in sorted(shared)
            if candidates[0][key]["split"] == split
            and all(c[key]["error"] is not None for c in candidates)
        ]
        if not pool:
            if split == "fit":
                raise ValueError(
                    "No matching fit crops. Check IDs, selected views and poses."
                )
            summary["check_warning"] = "No comparable check crops across these passes."
            continue
        pool_keys = {r["signature"] for r in pool}
        selected = select_views(pool)
        columns = []
        for row in selected:
            records = [c[row["signature"]] for c in candidates]
            rects = [data["crop"] for data in records]
            union = [
                (min if j < 2 else max)(vals) for j, vals in enumerate(zip(*rects))
            ]
            items = []
            photos = []
            for n, folder, data in zip(passes, directories, records):
                tiles = cv.imread(str(folder / data["file"]))
                if tiles is None:
                    raise ValueError(f"Missing comparison image in pass {n}")
                a, b, diag = [
                    align(img, data["crop"], union) for img in np.hsplit(tiles, 3)
                ]
                x0, y0, x1, y1 = data["crop"]
                photos.append(((x1 - x0) * (y1 - y0), a))
                items.extend([(f"Pass {n}", b), (f"Pass {n} / visible contours", diag)])
            items.insert(
                0, ("Source / " + row["name"], max(photos, key=lambda x: x[0])[1])
            )
            columns.append(items)
        sheet(dest / (split + ".jpg"), group + " / " + split, columns)
        broadcast(
            run,
            dest / (split + ".jpg"),
            group,
            "Compare · " + split,
            "Passes "
            + ", ".join(map(str, passes))
            + " · "
            + str(len(pool))
            + " matched views",
        )
        summary[split] = {
            "views": [v["name"] for v in pool],
            "shown": [v["name"] for v in selected],
            "unmatched": sorted(
                {
                    r["name"]
                    for c in candidates
                    for key, r in c.items()
                    if r["split"] == split and key not in pool_keys
                }
            ),
            "scores": {
                n: float(np.mean([c[r["signature"]]["error"] for r in pool]))
                for n, c in zip(passes, candidates)
            },
        }
        detail = summary[split]["distances"] = {}
        for metric in ("boundary_px", "internal_px", "unexplained_px"):
            matched = [
                r["signature"]
                for r in pool
                if all(c[r["signature"]][metric] is not None for c in candidates)
            ]
            detail[metric] = {
                "views": len(matched),
                "means": {
                    n: float(np.mean([c[key][metric] for key in matched]))
                    if matched
                    else None
                    for n, c in zip(passes, candidates)
                },
            }
    write(dest / "summary.json", summary)
    print(dest, json.dumps(summary, indent=2))
    return summary
