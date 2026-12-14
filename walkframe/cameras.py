"""Decode RGB, match adjacent and revisited views, recover cameras, export one component."""

import json
import math
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

from .illustrations import cloud, matches, plan
from .preview import broadcast, status


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, allow_nan=False, indent=2), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def extract(run, paths, fps, limit):
    if (run / "frames").exists():
        raise ValueError(
            "This run already contains frames. Choose a new run for a different sampling."
        )
    if not paths or fps <= 0 or limit < 1:
        raise ValueError(
            "Supply at least one clip, a positive fps and a positive per-clip limit."
        )
    frames = []
    run.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        dest = Path(tmp)
        for i, path in enumerate(paths):
            status(run, f"Sampling clip {i + 1} of {len(paths)}")
            video = cv.VideoCapture(str(path))
            rate = video.get(cv.CAP_PROP_FPS)
            if not video.isOpened() or not math.isfinite(rate) or rate <= 0:
                raise ValueError(
                    f"Cannot read clip {i}. Transcode locally to constant-rate H.264."
                )
            count = video.get(cv.CAP_PROP_FRAME_COUNT)
            step = max(rate / fps, count / limit if count > 0 else 0, 1)
            n = 0
            next_index = 0.0
            selected = 0
            while selected < limit and video.grab():
                if n >= round(next_index):
                    ok, frame = video.retrieve()
                    if not ok:
                        raise ValueError(f"Decode failure in clip {i} at frame {n}")
                    name = f"c{i:03}_{n:08}.jpg"
                    if not cv.imwrite(
                        str(dest / name), frame, [cv.IMWRITE_JPEG_QUALITY, 97]
                    ):
                        raise OSError("Cannot write " + name)
                    t = video.get(cv.CAP_PROP_POS_MSEC) / 1000
                    h, w = frame.shape[:2]
                    frames.append(
                        {
                            "name": name,
                            "clip": i,
                            "index": n,
                            "t": round(t if t > 0 else n / rate, 5),
                            "w": w,
                            "h": h,
                        }
                    )
                    if not selected:
                        broadcast(
                            run,
                            frame,
                            f"First frame of clip {i + 1}",
                            "Footage",
                            f"{w} × {h} pixels",
                        )
                    next_index += step
                    selected += 1
                n += 1
            video.release()
            if selected == 0:
                raise ValueError(f"Clip {i} has no decodable frames")
        dest.rename(run / "frames")
    write(run / "frames.json", frames)
    print(f"Extracted {len(frames)} RGB frames from {len(paths)} clip(s)")
    sheets(run, frames)


def sheets(run, frames):
    for clip in sorted({f["clip"] for f in frames}):
        rows = [f for f in frames if f["clip"] == clip]
        sheet = np.zeros((4 * 224, 5 * 230, 3), np.uint8)
        for j, index in enumerate(
            np.linspace(0, len(rows) - 1, min(len(rows), 20), dtype=int)
        ):
            item = rows[index]
            im = cv.imread(str(run / "frames" / item["name"]))
            h, w = im.shape[:2]
            s = min(226 / w, 196 / h)
            a = cv.resize(
                im,
                (max(1, round(w * s)), max(1, round(h * s))),
                interpolation=cv.INTER_AREA,
            )
            y, x = j // 5 * 224, j % 5 * 230
            sheet[y : y + a.shape[0], x : x + a.shape[1]] = a
            cv.putText(
                sheet,
                f"{item['index']}  {item['t']:.2f}s",
                (x + 4, y + 214),
                0,
                0.46,
                (220, 245, 230),
                1,
                cv.LINE_AA,
            )
        cv.imwrite(str(run / f"contact-{clip}.jpg"), sheet)
        broadcast(
            run,
            sheet,
            f"Clip {clip + 1} · Contact sheet",
            "Footage",
            f"{len(rows)} sampled frames",
        )


def pairs(run, frames, window=7):
    """Use time and a coarse spatial color descriptor. Robust verification happens in COLMAP."""
    vectors = []
    for f in frames:
        im = cv.imread(str(run / "frames" / f["name"]), cv.IMREAD_REDUCED_COLOR_8)
        a = cv.resize(im, (12, 12), interpolation=cv.INTER_AREA).astype(float)
        a -= a.mean(axis=(0, 1))
        vectors.append(a.ravel() / max(np.linalg.norm(a), 1e-6))
    v = np.stack(vectors)
    clips = np.array([f["clip"] for f in frames])
    result = set()
    for i, f in enumerate(frames):
        for j in range(max(0, i - window), i):
            if clips[j] == clips[i]:
                result.add((j, i))
        if i % 2:
            continue
        order = np.argsort(-(v @ v[i]))
        for clip in np.unique(clips):
            chosen = []
            for j in order[clips[order] == clip]:
                if (clip == clips[i] and abs(i - j) <= window) or any(
                    abs(j - k) < 4 for k in chosen
                ):
                    continue
                chosen.append(j)
                result.add(tuple(sorted((i, int(j)))))
                if len(chosen) == 3:
                    break
    return sorted(result)


def solve(run, focal, peak, threads):
    import pycolmap as pc

    frames = read(run / "frames.json")
    db = run / "colmap.db"
    if db.exists():
        raise ValueError(
            "Use a fresh run or explicitly move the previous COLMAP database and maps."
        )
    if len(frames) < 3:
        raise ValueError("Need at least three sampled views.")
    for clip in sorted({f["clip"] for f in frames}):
        rows = [f for f in frames if f["clip"] == clip]
        w, h = rows[0]["w"], rows[0]["h"]
        if any((f["w"], f["h"]) != (w, h) for f in rows):
            raise ValueError("Split any clip with resolution changes before solving.")
        opt = pc.FeatureExtractionOptions()
        opt.num_threads = threads
        opt.sift.peak_threshold = peak
        opt.sift.edge_threshold = 14
        reader = pc.ImageReaderOptions(
            camera_model="SIMPLE_RADIAL",
            camera_params=f"{max(w, h) * focal},{w / 2},{h / 2},0",
        )
        status(run, f"Detecting features in clip {clip + 1}")
        pc.extract_features(
            db,
            run / "frames",
            image_names=[f["name"] for f in rows],
            camera_mode=pc.CameraMode.SINGLE,
            reader_options=reader,
            extraction_options=opt,
            device=pc.Device.cpu,
        )
    file = run / "pairs.txt"
    file.write_text(
        "".join(
            f"{frames[i]['name']} {frames[j]['name']}\n" for i, j in pairs(run, frames)
        )
    )
    status(run, "Matching features across frames")
    pc.match_image_pairs(
        db,
        pairing_options=pc.ImportedPairingOptions(match_list_path=str(file)),
        device=pc.Device.cpu,
    )
    broadcast(
        run,
        lambda: matches(db, run / "frames"),
        "Features shared by two frames",
        "Matching",
        "Sample of geometrically verified matches",
    )
    status(run, "Solving camera poses and triangulating points")
    out = run / "maps"
    out.mkdir(exist_ok=False)
    opt = pc.IncrementalPipelineOptions()
    opt.mapper.abs_pose_min_num_inliers = 19
    opt.mapper.abs_pose_min_inlier_ratio = 0.16
    opt.min_model_size = min(10, max(3, len(frames) // 3))
    opt.num_threads = threads
    maps = pc.incremental_mapping(db, run / "frames", out, options=opt)
    if not maps:
        raise ValueError(
            "No map registered. Try denser frames or split shots. See guide/recovery.md."
        )
    for k, m in maps.items():
        print(f"Map {k}: {m.num_reg_images()} views, {m.num_points3D()} points")
    winner = max(maps, key=lambda k: maps[k].num_reg_images())
    export(run, winner, 1.0, 0.0, None, None)


def unit(x):
    norm = np.linalg.norm(x)
    if norm < 1e-7:
        raise ValueError("Degenerate direction. Supply a valid manual up vector.")
    return x / norm


def export(run, component, scale, yaw, up, origin):
    import pycolmap as pc

    r = pc.Reconstruction(run / "maps" / str(component))
    if scale <= 0:
        raise ValueError("Scale must be positive.")
    meta = {f["name"]: f for f in read(run / "frames.json")}
    images = sorted(r.images.values(), key=lambda i: i.name)
    mats = [im.cam_from_world().matrix()[:, :3] for im in images]
    centers = np.array([im.projection_center() for im in images])
    center = np.median(centers, 0) if origin is None else np.array(origin)
    y = unit(np.array(up) if up is not None else -np.median([m[1] for m in mats], 0))
    right = np.median([m[0] for m in mats], 0)
    if np.linalg.norm(np.cross(right, y)) < 1e-5:
        right = mats[0][0]
    z = unit(np.cross(right, y))
    x = unit(np.cross(y, z))
    a = math.radians(yaw)
    basis = np.stack(
        [x * math.cos(a) + z * math.sin(a), y, z * math.cos(a) - x * math.sin(a)]
    )

    def world(p):
        return (basis @ (p - center)) * scale

    views = []
    folder = run / "rectified"
    folder.mkdir(exist_ok=True)
    for im, m in zip(images, mats):
        f, cx, cy, k = im.camera.params
        item = meta[im.name]
        w, h = item["w"], item["h"]
        if abs(cx - w / 2) > 0.01 or abs(cy - h / 2) > 0.01:
            raise ValueError("Expected centered principal point.")
        K = np.array([[f, 0, cx - 0.5], [0, f, cy - 0.5], [0, 0, 1.0]])
        source = cv.imread(str(run / "frames" / im.name))
        output = cv.undistort(source, K, np.array([k, 0, 0, 0, 0]))
        if not cv.imwrite(str(folder / im.name), output, [cv.IMWRITE_JPEG_QUALITY, 97]):
            raise OSError(im.name)
        views.append(
            dict(
                **item,
                f=float(f),
                radial=float(k),
                position=world(im.projection_center()).tolist(),
                R=(m @ basis.T).tolist(),
                check=False,
            )
        )
    for clip in {v["clip"] for v in views}:
        part = [v for v in views if v["clip"] == clip]
        for i in range(4, len(part), 9):
            part[i]["check"] = True
    observations = {im.image_id: [] for im in images}
    points = []
    for point in r.points3D.values():
        if point.error > 2.5 or len(point.track.elements) < 3:
            continue
        points.append([*np.round(world(point.xyz), 5).tolist(), *point.color.tolist()])
        for hit in point.track.elements:
            if hit.image_id in observations:
                observations[hit.image_id].append((len(points) - 1, hit.point2D_idx))
    # Preserve the measured pixel, separately from its triangulated projection.
    tracks = {}
    for im in images:
        obs = observations[im.image_id]
        if not obs:
            continue
        f, cx, cy, k = im.camera.params
        K = np.array([[f, 0, cx - 0.5], [0, f, cy - 0.5], [0, 0, 1.0]])
        xy = np.array([im.points2D[j].xy for _, j in obs]) - 0.5
        rect = cv.undistortPoints(xy, K, np.array([k, 0, 0, 0.0]), None, K).reshape(
            -1, 2
        )
        tracks[im.name] = np.c_[
            [idx for idx, _ in obs], [points[idx][:3] for idx, _ in obs], rect
        ]
    np.savez(run / "tracks.npz", **tracks)
    write(run / "cameras.json", views)
    write(
        run / "basis.json",
        {
            "component": component,
            "center": center.tolist(),
            "basis": basis.tolist(),
            "scale": scale,
        },
    )
    write(run / "cloud.json", points)
    broadcast(
        run,
        lambda: cloud(points, views),
        "Point cloud and camera tracks",
        "Geometry",
        f"{len(points):,} points · {len(views)} registered frames",
    )
    print(
        f"Registered {len(views)} of {len(meta)} frames, {len(points)} filtered points. Check the provisional axes and scale."
    )
    if points:
        broadcast(
            run,
            lambda: plan(points, views),
            "Looking down on the reconstruction",
            "Camera paths",
            "Point color shows height. Fans mark sampled camera directions.",
        )
    print("Selected component", component)
