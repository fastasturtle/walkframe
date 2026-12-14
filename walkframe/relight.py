"""Fit shared light gains to calibrated views. Blender is optional."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np
from scipy.optimize import lsq_linear
from scipy.sparse import coo_matrix

from .cameras import read, write
from .preview import broadcast, status


def linear(rgb):
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def delight(image, strength=1.0, mask=None):
    """Estimate illumination in log luminance. Preserve alpha and local chroma."""
    if (
        not 0 <= strength <= 1
        or image.dtype != np.uint8
        or image.ndim != 3
        or image.shape[2] not in (3, 4)
    ):
        raise ValueError("Expected 8-bit RGB(A) and delight in [0,1]")
    rgb = linear(image[:, :, :3].astype("f") / 255)
    lum = rgb @ np.float32([0.0722, 0.7152, 0.2126])
    weights = ((lum > 0.006) & (lum < 0.97)).astype("f")
    if image.shape[2] == 4:
        weights *= image[:, :, 3] / 255
    if mask is not None:
        weights *= mask > 0
    if not weights.any() or not strength:
        return image.copy()
    # Estimate only the broad field, excluding holes and deep blacks.
    h, w = lum.shape
    scale = min(1.0, 192 / max(h, w))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))

    def smooth(a):
        small = cv.resize(a, size, interpolation=cv.INTER_AREA)
        return cv.resize(
            cv.GaussianBlur(small, (0, 0), max(1, min(size) * 0.115)), (w, h)
        )

    norm = smooth(weights)
    low = smooth(np.log(np.maximum(lum, 0.002)) * weights) / np.maximum(norm, 1e-5)
    center = np.median(low[weights > 0])
    gain = np.exp(strength * np.clip(center - low, -0.8, 0.8))
    rgb *= np.where(norm > 0.08, gain, 1.0)[:, :, None]
    output = image.copy()
    srgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    output[:, :, :3] = np.rint(np.clip(srgb, 0, 1) * 255).astype("uint8")
    return output


def photo_uri(path, strength, coverage=None):
    im = cv.imread(str(path), cv.IMREAD_UNCHANGED)
    if im is None:
        raise ValueError(f"Cannot read texture {path.name}")
    mask = cv.imread(str(coverage), 0) if coverage else None
    if coverage and (mask is None or mask.shape != im.shape[:2]):
        raise ValueError("Invalid bake coverage")
    a = delight(im, strength, mask)
    ok, data = cv.imencode(".png", a)
    if not ok:
        raise ValueError("Texture conversion failed")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def signature(geometry, textures):
    h = hashlib.sha256(geometry.encode())
    for name in sorted(textures):
        h.update(name.encode())
        h.update(textures[name].encode())
    return h.hexdigest()


def solve(bases, target):
    """Robust bounded least squares in linear RGB, pulled towards neutral gain."""
    n = bases.shape[1]
    result = np.ones((n, 3))
    for k in range(3):
        a, b = bases[:, :, k].astype(float), target[:, k].astype(float)
        reg = np.eye(n) * np.sqrt(len(b) * 0.00032)
        weight = np.ones_like(b)
        for _ in range(4):
            x = lsq_linear(
                np.vstack((a * weight[:, None], reg)),
                np.r_[b * weight, reg.diagonal()],
                bounds=(0.20, 3.0),
            ).x
            weight = np.sqrt(np.minimum(1, 0.055 / np.maximum(np.abs(a @ x - b), 1e-6)))
        result[:, k] = x
    return 0.84 * result + 0.16 * result.mean(axis=1, keepdims=True)


def lights(spec):
    result = []
    for typ, items in [
        ("AREA", spec.get("lighting", {}).get("emitters", [])),
        ("POINT", spec.get("lights", [])),
    ]:
        for item in items:
            color = item.get("color", "#ffffff")
            value = int(color.lstrip("#"), 16) if isinstance(color, str) else color
            rgb = linear(np.array([(value >> b) & 255 for b in (16, 8, 0)]) / 255.0)
            watts = item.get("watts", 24 * item.get("intensity", 1))
            if not np.isfinite(watts) or watts < 0:
                raise ValueError("Expected nonnegative light power")
            if watts:
                result.append(dict(item, type=typ, watts=watts, rgb=rgb.tolist()))
    if not result:
        raise ValueError("Cycles needs lighting.emitters or point lights")
    return result


def bake_basis(folder, spec, python, samples, exporter=None):
    from .publish import ROOT

    if samples < 1:
        raise ValueError("Expected positive sample count")
    lamps = lights(spec)
    write(folder / "job.json", {"samples": samples, "lights": lamps})
    write(folder / "spec.json", spec)
    if exporter is None:
        subprocess.run(
            ["node", ROOT / "viewer/bake-geometry.mjs", folder / "spec.json", folder],
            check=True,
        )
    else:
        exporter(folder, spec)
    env = dict(os.environ, BLENDER_USER_EXTENSIONS=str(folder / "extensions"))
    subprocess.run(
        [python, ROOT / "scripts/cycles_bake.py", folder], env=env, check=True
    )
    return read_basis(folder)


def read_basis(folder):
    lamps = read(folder / "job.json")["lights"]
    ranges = read(folder / "ranges.json")
    faces = np.fromfile(folder / "faces.bin", np.uint32).reshape(-1, 3)
    n = sum(v["count"] for v in ranges)
    # Smooth within each connected face, never across disconnected surfaces.
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    move = coo_matrix((np.ones(len(edges), "f"), edges.T), shape=(n, n)).tocsr()
    move += move.T
    degree = np.maximum(move.sum(axis=1).A, 1)
    valid = np.ones(n, bool)
    for v in ranges:
        if v["unlit"]:
            valid[v["offset"] : v["offset"] + v["count"]] = False
    fields = [np.full((n, 3), 0.20, "f")]
    for j in range(len(lamps)):
        a = np.load(folder / f"light-{j}.npy")
        if a.shape != (n, 3) or not np.isfinite(a).all():
            raise ValueError("Invalid Cycles response")
        # Reserve headroom for several overlapping sources.
        a = np.clip(a * 0.30, 0, 1.5)
        for _ in range(5):
            a = 0.4 * a + 0.6 * (move @ a) / degree
        fields.append(a)
    if not any(np.any(a[valid] > 0.001) for a in fields[1:]):
        raise ValueError("No lit vertices. Check normals, lamps and bakeStep.")

    def pack(gains):
        rgb = sum(g.astype("f") * f for g, f in zip(gains, fields))
        rgb[~valid] = 1
        data = np.rint(255 * np.sqrt(np.clip(rgb, 0, 1))).astype("uint8")
        return base64.b64encode(data.tobytes()).decode("ascii")

    return len(fields), pack


def calibrate(page, run, views, count, pack, folder, local):
    from .baking import raster

    def apply(g):
        page.evaluate(
            "([key,g])=>walkframe.calibration[key](g)",
            ["baked" if pack else "set", pack(g) if pack else g.tolist()],
        )

    def capture():
        return [raster(page, v, False)[:, :, ::-1] for v in small]

    def flatten(rows):
        return np.concatenate([r.reshape(-1, 3) for r in rows])

    small = [
        dict(v, w=round(v["w"] * r), h=round(v["h"] * r), f=v["f"] * r)
        for v in views
        for r in [min(1, 320 / max(v["w"], v["h"]))]
    ]
    src = []
    for v in small:
        image = cv.imread(str(run / "rectified" / v["name"]))
        if image is None:
            raise ValueError(f"Missing rectified image: {v['name']}")
        src.append(
            cv.resize(image, (v["w"], v["h"]), interpolation=cv.INTER_AREA)[:, :, ::-1]
        )
    gains = np.ones((count, 3))
    apply(gains)
    before = capture()
    apply(gains * 0)
    fixed = linear(flatten(capture()).astype("f") / 255)
    images = []
    for j in range(count):
        g = np.zeros_like(gains)
        g[j] = 0.5
        apply(g)
        images.append((linear(flatten(capture()).astype("f") / 255) - fixed) * 2)
    a = np.stack(images, axis=-2)
    b = linear(flatten(src).astype("f") / 255) - fixed
    active = (
        (a.sum(axis=-2).mean(axis=-1) > 0.02)
        & (flatten(src).max(-1) < 248)
        & (flatten(before).max(-1) < 249)
    )
    test = np.arange(len(views)) % 4 == 1
    train = active & ~np.repeat(test, [v["h"] * v["w"] for v in small])
    if train.sum() < 64:
        raise ValueError("Insufficient non-clipped calibration pixels")
    stride = max(1, int(train.sum()) // 60000)
    candidate = solve(a[train][::stride], b[train][::stride])
    apply(candidate)
    after = capture()

    def mae(im):
        return np.array([np.abs(x.astype("f") - y).mean() for x, y in zip(im, src)])

    old, new = mae(before), mae(after)
    accept = bool(
        new[test].mean() < old[test].mean() and new[~test].mean() < old[~test].mean()
    )
    panel = np.hstack((src[1], before[1], after[1]))
    broadcast(run, panel, "Light calibration", "Lighting", "Source / initial / fitted")
    chosen = candidate if accept else gains
    result = {
        "accepted": accept,
        "candidate": candidate.tolist(),
        "views": [
            {
                "name": v["name"],
                "validation": bool(t),
                "before": float(x),
                "after": float(y),
            }
            for v, t, x, y in zip(views, test, old, new)
        ],
    }

    encoded = pack(chosen) if pack else None
    if local:
        from .bounce import correct

        apply(chosen)
        train_views = [v for i, v in enumerate(small) if not test[i]]
        adjusted = correct(folder, run, page, train_views, encoded, raster)
        page.evaluate("rgb=>walkframe.calibration.baked(rgb)", adjusted)
        local_score = mae(capture())
        current = new if accept else old
        keep = bool(
            local_score[test].mean() < current[test].mean()
            and local_score[~test].mean() < current[~test].mean()
        )
        result["local"] = {"accepted": keep, "mae": local_score.tolist()}
        if keep:
            encoded = adjusted
    return chosen, result, encoded


def relight(run, cycles_python=None, samples=16, views=12, exporter=None, local=False):
    if local and (not cycles_python or not views):
        raise ValueError("Local correction needs Cycles and fit views")
    from . import publish
    from .flight import sample

    if views < 0:
        raise ValueError("View count must be nonnegative")
    if not cycles_python and not views:
        raise ValueError("Zero fit views requires Cycles")
    run = run.resolve()
    data = publish.bundle(run, private=True, prepare=True)
    spec = data["spec"]
    selected = sample(read(run / "cameras.json"), views, "fit") if views else []
    if views and len(selected) < 4:
        raise ValueError("Need four usable fit cameras")
    # Approximate bounced light with a per-material diffuse mean. Keep
    # detailed albedo in the viewer, outside the irradiance coefficients.
    if cycles_python:
        for obj in spec["objects"]:
            uri = data["textures"].get(obj["id"])
            if uri:
                pixels = cv.imdecode(
                    np.frombuffer(publish.unpack(uri), np.uint8),
                    cv.IMREAD_REDUCED_COLOR_4,
                )
                if pixels is None:
                    raise ValueError("Invalid albedo image")
                obj["bounceColor"] = (
                    linear(pixels[:, :, ::-1].astype("f") / 255).mean((0, 1)).tolist()
                )
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        folder = Path(tmp)
        count = pack = None
        if cycles_python:
            status(run, "Baking separate light contributions")
            count, pack = bake_basis(folder, spec, cycles_python, samples, exporter)
        report = {}
        if views:
            html = folder / "lights.html"
            html.write_text(publish.pack(data), encoding="utf-8")
            with publish.browser(html) as page:
                count = count or page.evaluate("walkframe.calibration.count")
                gains, report, encoded = calibrate(
                    page, run, selected, count, pack, folder, local
                )
        else:
            gains = np.ones((count, 3))
        report.update(
            signature=data["lightSignature"],
            weights=gains.tolist(),
            cycles=bool(pack),
            samples=samples if pack else None,
        )
        print(json.dumps(report, indent=2))
        if pack:
            report["irradiance"] = encoded if views else pack(gains)
        output = folder / "relight.json"
        write(output, report)
        output.replace(run / "relight.json")
