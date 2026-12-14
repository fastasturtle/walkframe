"""Optional visual explanations of work in progress, independent of the fit."""

import cv2 as cv
import numpy as np

from .cameras import read
from .illustrations import boundaries, depth_colors, plan
from .preview import active, broadcast, post
from .publish import browser, geometry_digest, unpack

STYLES = {
    "plan": (
        "Camera paths",
        "Looking down on the reconstruction",
        "Point color shows height. Fans mark sampled camera directions.",
    ),
    "edges": (
        "Contours",
        "Lining up the visible edges",
        "Blue follows the model. Lime marks nearby edges in the footage.",
    ),
    "wireframe": (
        "Wireframe",
        "How the geometry fits together",
        "Visible triangles of the current model",
    ),
    "depth": (
        "Depth",
        "Distance from the camera",
        "Rendered depth · Light is near, dark blue is far. Colors are relative to this view.",
    ),
    "normals": (
        "Normals",
        "Which way the surfaces face",
        "Color represents surface orientation in camera space",
    ),
    "layers": (
        "Construction",
        "From outlines to a lit model",
        "Alignment / wireframe / rendered depth / shaded model",
    ),
}


def layer(page, view, kind):
    result = page.evaluate("([v,k]) => walkframe.illustrate(v,k)", [view, kind])
    image = cv.imdecode(
        np.frombuffer(unpack(result["image"]), np.uint8), cv.IMREAD_COLOR
    )
    if image is None:
        raise ValueError("Invalid illustration")
    if kind == "depth":
        return depth_colors(image, result["near"], result["far"])
    return image


def montage(frames):
    """Keep tall phones side by side and use two rows for wider shots."""
    h, w = frames[0].shape[:2]
    cols = 4 if w / h < 0.82 else 2
    scale = min(1.0, 1920 / (w * cols), 1200 / (h * (4 // cols)))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    panels = [cv.resize(image, size, interpolation=cv.INTER_AREA) for image in frames]
    return np.vstack([np.hstack(panels[i : i + cols]) for i in range(0, 4, cols)])


def picture(run, kind, page, view, labels=None, photo=None, render=None):
    if kind == "plan":
        return plan(read(run / "cloud.json"), read(run / "cameras.json"))
    if kind not in ("edges", "layers"):
        return layer(page, view, kind)
    from .baking import raster

    if labels is None:
        labels = raster(page, view, True)
    if photo is None:
        photo = cv.imread(str(run / "rectified" / view["name"]))
    overlay = boundaries(photo, labels)
    if kind == "edges":
        return overlay
    return montage(
        [
            overlay,
            layer(page, view, "wireframe"),
            layer(page, view, "depth"),
            render if render is not None else raster(page, view, False),
        ]
    )


def showcase(run, kind, page, view, **images):
    """Lazy automatic callback. Only fitting images enter the extra illustrations."""
    if view.get("check") or view.get("skip"):
        return
    stage, title, detail = STYLES[kind]
    broadcast(
        run,
        lambda: picture(run, kind, page, view, **images),
        title,
        stage,
        f"{detail} · Clip {view['clip'] + 1} · {view['t']:.2f} s",
    )


def illustrate(run, kind, name=None):
    """Request a particular explanation between custom modeling steps."""
    if not active(run):
        raise ValueError("Start a local preview first")
    stage, title, detail = STYLES[kind]
    if kind == "plan":
        image = picture(run, kind, None, None)
    else:
        views = [
            v
            for v in read(run / "cameras.json")
            if not v.get("skip") and not v["check"] and (not name or v["name"] == name)
        ]
        if not views:
            raise ValueError("Select an available fit frame")
        view = views[len(views) // 2]
        with browser(run / "delivery/tour.html") as page:
            if page.evaluate("walkframe.geometryDigest") != geometry_digest(run):
                raise ValueError("Rebuild before illustrating changed geometry")
            image = picture(run, kind, page, view)
        detail += f" · Clip {view['clip'] + 1} · {view['t']:.2f} s"
    post(run, image, title, stage, detail)
