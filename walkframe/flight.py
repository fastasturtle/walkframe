"""Package camera-synchronized flights and export fixed-pose review sets."""

import base64
import hashlib
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

from .cameras import read, write
from .preview import broadcast, status


def _digest(run):
    return hashlib.sha256((run / "cameras.json").read_bytes()).hexdigest()


def encode(run, paths, refine_motion=True):
    """Keep clip boundaries. Map decoded frame indices onto the new silent stream."""
    if not shutil.which("ffmpeg"):
        raise ValueError("Install ffmpeg with libx264 to encode playback")
    from .tracking import refine

    tracks = {}
    if refine_motion and (run / "tracks.npz").is_file():
        with np.load(run / "tracks.npz") as archive:
            tracks = {name: archive[name] for name in archive.files}
    views = read(run / "cameras.json")
    clips = sorted({v["clip"] for v in views})
    if not clips or len(paths) <= max(clips):
        raise ValueError("Supply the original clips in extraction order")
    folder = run / "flight"
    folder.mkdir(exist_ok=True)
    records = []
    for clip in clips:
        rows = sorted(
            (v for v in views if v["clip"] == clip and not v.get("skip")),
            key=lambda v: v["index"],
        )
        if len(rows) < 2:
            continue
        status(run, f"Preparing synchronized playback for clip {clip + 1}")
        cap = cv.VideoCapture(str(paths[clip]))
        fps = cap.get(cv.CAP_PROP_FPS)
        w, h = rows[0]["w"], rows[0]["h"]
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"Cannot decode clip {clip + 1}")
        if w % 2 or h % 2:
            raise ValueError("Playback requires even rectified video dimensions")
        # A camera solve uses one lens per clip. Split lens changes before solving.
        if (
            len({(v["w"], v["h"], v["f"], v.get("radial")) for v in rows}) != 1
            or "radial" not in rows[0]
        ):
            raise ValueError(
                "Re-export cameras with one lens and radial coefficient per clip"
            )
        f = rows[0]["f"]
        K = np.array([[f, 0, (w - 1) / 2], [0, f, (h - 1) / 2], [0, 0, 1.0]])
        maps = cv.initUndistortRectifyMap(
            K, np.array([rows[0]["radial"], 0, 0, 0.0]), None, K, (w, h), cv.CV_16SC2
        )
        first, last = rows[0]["index"], rows[-1]["index"]
        anchors = {r["index"]: r for r in rows}
        dense = []
        last_anchor = None
        interval = []
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "v.mp4"
            cmd = [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "-s",
                f"{w}x{h}",
                "-r",
                str(fps),
                "-i",
                "-",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-g",
                str(max(1, round(fps / 2))),
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(path),
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            try:
                for i in range(last + 1):
                    ok, img = cap.read()
                    if not ok or img.shape[:2] != (h, w):
                        raise ValueError(
                            f"Wrong clip dimensions or missing frame at {i}"
                        )
                    if i < first:
                        continue
                    rect = cv.remap(img, *maps, cv.INTER_LINEAR)
                    if i in anchors:
                        expected = cv.imread(
                            str(run / "rectified" / anchors[i]["name"])
                        )

                        def thumb(a):
                            return cv.resize(a, (48, 48), interpolation=cv.INTER_AREA)

                        if (
                            expected is None
                            or cv.absdiff(thumb(rect), thumb(expected)).mean() > 4
                        ):
                            raise ValueError(
                                f"Source mismatch at clip {clip + 1}, frame {i}"
                            )
                    if tracks:
                        gray = cv.cvtColor(rect, cv.COLOR_BGR2GRAY)
                        if len(interval) < min(24, int(fps * 0.6) + 1):
                            interval.append(gray)
                        if i in anchors:
                            if (
                                last_anchor
                                and len(interval) == i - last_anchor["index"] + 1
                            ):
                                dense.extend(
                                    refine(last_anchor, anchors[i], interval, tracks, K)
                                )
                            interval = [gray]
                            last_anchor = anchors[i]
                    proc.stdin.write(rect.tobytes())
            finally:
                cap.release()
                proc.stdin.close()
                code = proc.wait()
            if code:
                raise ValueError("ffmpeg could not encode the flight")
            name = hashlib.sha256(path.read_bytes()).hexdigest() + ".mp4"
            path.replace(folder / name)
        records.append(
            {"clip": clip, "file": name, "fps": fps, "first": first, "refined": dense}
        )
    if not records:
        raise ValueError("Need at least two registered views in a clip")
    write(folder / "index.json", {"cameras": _digest(run), "tracks": records})
    print(f"Prepared {len(records)} clip(s). Build the walkthrough again.")


def playback(run, views):
    index = run / "flight/index.json"
    if not index.is_file():
        return []
    data = read(index)
    if data["cameras"] != _digest(run):
        raise ValueError("Camera records changed. Re-run flight before packaging.")
    tracks = []
    for record in data["tracks"]:
        clip = record["clip"]
        rows = sorted(
            (v for v in views if v["clip"] == clip and not v.get("skip")),
            key=lambda v: v["index"],
        )
        path = (index.parent / record["file"]).resolve()
        if path.parent != index.parent.resolve():
            raise ValueError("Use a local flight file")
        video = path.read_bytes()
        if hashlib.sha256(video).hexdigest() + ".mp4" != record["file"]:
            raise ValueError("Invalid playback asset")
        poses = [
            dict(v, time=v["t"], t=(v["index"] - record["first"]) / record["fps"])
            for v in sorted(rows + record.get("refined", []), key=lambda v: v["index"])
        ]
        tracks.append(
            {
                "clip": clip,
                "fps": record["fps"],
                "poses": poses,
                "video": "data:video/mp4;base64,"
                + base64.b64encode(video).decode("ascii"),
            }
        )
    return tracks


def sample(views, count, split):
    """Evenly spaced registered anchors. Preserve the split and never mix skipped poses."""
    if count < 1 or split not in ("fit", "check"):
        raise ValueError("Select a positive count and a valid split")
    selected = []
    for clip in sorted({v["clip"] for v in views}):
        rows = sorted(
            (
                v
                for v in views
                if v["clip"] == clip
                and not v.get("skip")
                and v["check"] == (split == "check")
            ),
            key=lambda v: v["t"],
        )
        n = min(len(rows), count)
        if n == 1:
            selected.append(rows[len(rows) // 2])
        elif n:
            selected.extend(
                rows[i] for i in np.linspace(0, len(rows) - 1, n, dtype=int)
            )
    if not selected:
        raise ValueError("No matching registered anchors")
    return selected


def export_pairs(folder, views, source, render, notify=None):
    """Lossless image pairs, camera manifest and small pages for multimodal review."""
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    page = []
    for i, view in enumerate(views, 1):
        a, b = source(view), render(view)
        if (
            a is None
            or b is None
            or a.shape != b.shape
            or a.shape[:2] != (view["h"], view["w"])
        ):
            raise ValueError("Review pair must match the calibrated frame dimensions")
        filename = f"{i:04d}.png"
        pair = np.hstack([a, b])
        if not cv.imwrite(
            str(folder / filename), pair, [cv.IMWRITE_PNG_COMPRESSION, 2]
        ):
            raise OSError(filename)
        fov = math.degrees(2 * math.atan(view["h"] / (2 * view["f"])))
        records.append({"file": filename, "view": view, "vertical_fov": fov})
        thumb = np.full((418, 640, 3), 23, np.uint8)
        ratio = min(640 / pair.shape[1], 386 / pair.shape[0])
        small = cv.resize(pair, None, fx=ratio, fy=ratio, interpolation=cv.INTER_AREA)
        h, w = small.shape[:2]
        y = 32 + (386 - h) // 2
        x = (640 - w) // 2
        thumb[y : y + h, x : x + w] = small
        label = f"{i:04d}   Clip {view['clip'] + 1}   {view['t']:.3f}s   {fov:.1f} deg   VIDEO / RENDER"
        cv.putText(thumb, label, (10, 22), 0, 0.54, (154, 246, 211), 1, cv.LINE_AA)
        page.append(thumb)
        if len(page) == 6 or i == len(views):
            if len(page) % 2:
                page.append(np.zeros_like(thumb))
            sheet = np.vstack(
                [np.hstack(page[j : j + 2]) for j in range(0, len(page), 2)]
            )
            path = folder / f"sheet-{(i - 1) // 6 + 1:02d}.jpg"
            if not cv.imwrite(str(path), sheet, [1, 94]):
                raise OSError(path)
            if notify:
                notify(path)
            page = []
    write(
        folder / "manifest.json",
        {"layout": ["rectified video", "3D render"], "pairs": records},
    )
    return records


def frameset(run, count, split, effects=False):
    from .baking import raster
    from .publish import browser, geometry_digest

    views = sample(read(run / "cameras.json"), count, split)
    root = run / "framesets"
    root.mkdir(exist_ok=True)
    dest = root / f"{len(list(root.iterdir())) + 1:04d}-{split}"
    with browser(run / "delivery/tour.html") as page:
        if page.evaluate("walkframe.geometryDigest") != geometry_digest(run):
            raise ValueError("Rebuild before capturing a changed scene")
        state = page.evaluate(
            "on=>{walkframe.effects.set({ao:on,area:on});return walkframe.effects.state}",
            effects,
        )
        export_pairs(
            dest,
            views,
            lambda v: cv.imread(str(run / "rectified" / v["name"])),
            lambda v: raster(page, v, False, effects),
            lambda path: broadcast(run, path, path.stem, "Flight · " + split),
        )
    write(dest / "lighting.json", state)
    print(dest, len(views), "calibrated pairs")
