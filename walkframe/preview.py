"""Private, local progress feed. No listener and no access to the agent transcript."""

import base64
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import quote

TEMPLATE = Path(__file__).resolve().parents[1] / "viewer" / "preview.html"
PREFIX = "window.walkframeFeed("
SUFFIX = ");\n"


def _atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    Path(f.name).replace(path)


def _encode(obj):
    return json.dumps(
        obj, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).replace("<", r"\u003c")


def _feed(run):
    return Path(run) / "preview" / "feed.js"


def read_feed(run):
    s = _feed(run).read_text(encoding="utf-8")
    if not s.startswith(PREFIX) or not s.endswith(SUFFIX):
        raise ValueError("Invalid Walkframe preview")
    return json.loads(s[len(PREFIX) : -len(SUFFIX)])


def _change(run, update):
    # The supported macOS and Linux hosts provide process locks. Multiple local
    # scripts can append concurrently while the browser sees only complete files.
    import fcntl

    path = _feed(run)
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        feed = read_feed(run) if path.exists() else None
        if feed is None:
            feed = {
                "title": "Walkframe",
                "items": [],
                "done": False,
                "status": "Waiting for the first image",
            }
        update(feed)
        _atomic(path, (PREFIX + _encode(feed) + SUFFIX).encode())
        return feed


def _output(path):
    out = Path(path)
    if out.suffix.lower() != ".html":
        raise ValueError("Choose an HTML output for the preview")
    if out.exists():
        with out.open("rb") as f:
            if b"<!-- Walkframe local preview -->" not in f.read(2048):
                raise FileExistsError("Choose a new preview file")
    return out


def _document(config):
    html = TEMPLATE.read_text(encoding="utf-8")
    license_text = (TEMPLATE.parents[1] / "LICENSE").read_text(encoding="utf-8")
    html = html.replace("__WALKFRAME_LICENSE__", license_text)
    assert html.count("__PREVIEW_CONFIG__") == 1
    return html.replace("__PREVIEW_CONFIG__", _encode(config))


def _page(out, config):
    _atomic(out, _document(config).encode())


def start(run, title=None, out=None):
    """Create or resume a feed before decoding any footage."""
    run = Path(run)

    def begin(feed):
        if title:
            feed["title"] = title
        if feed["done"]:
            feed.update(status="Resuming reconstruction", done=False)

    page = _output(out or run / "preview" / "index.html")
    _change(run, begin)
    rel = os.path.relpath(_feed(run).parent.resolve(), page.parent.resolve())
    _page(page, {"root": quote(rel) + "/"})
    print(page.resolve())
    return page


def active(run):
    return _feed(run).is_file() and not read_feed(run)["done"]


def _asset(folder, image, limit, quality):
    import cv2 as cv

    h, w = image.shape[:2]
    if max(h, w) > limit:
        ratio = limit / max(h, w)
        image = cv.resize(
            image,
            (max(1, round(w * ratio)), max(1, round(h * ratio))),
            interpolation=cv.INTER_AREA,
        )
    ok, encoded = cv.imencode(".jpg", image, [cv.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("Cannot encode preview image")
    data = encoded.tobytes()
    name = hashlib.sha256(data).hexdigest()[:32] + ".jpg"
    path = folder / name
    if not path.exists():
        _atomic(path, data)
    return name


def post(run, image, caption, stage="Review", detail=""):
    """Publish a snapshot from a local path or an OpenCV BGR image."""
    import cv2 as cv
    import numpy as np

    if not active(run):
        raise ValueError("Start a live preview for this run first")
    if isinstance(image, (str, Path)):
        image = cv.imread(str(image), cv.IMREAD_COLOR)
    if not isinstance(image, np.ndarray) or image.size == 0:
        raise ValueError("Unreadable preview image")
    folder = _feed(run).parent
    item = {
        "caption": str(caption),
        "stage": str(stage),
        "detail": str(detail),
        "src": _asset(folder, image, 4096, 95),
        "thumb": _asset(folder, image, 200, 83),
    }

    def append(feed):
        if feed["done"]:
            raise ValueError("Preview closed")
        if not feed["items"] or feed["items"][-1] != item:
            feed["items"].append(item)
        feed["status"] = item["caption"]

    return _change(run, append)


def _family(stage):
    return stage.partition(" · ")[0]


def _repeat(run, stage, image, items):
    """Limit automatic bursts. Explicit agent posts and saved evidence stay intact."""
    import cv2 as cv
    import numpy as np

    if not items:
        return False
    if len(items) >= 3 and all(
        _family(i["stage"]) == _family(stage) for i in items[-3:]
    ):
        return True
    if items[-1]["stage"] != stage:
        return False
    previous = items[-1]["thumb"]
    if not re.fullmatch(r"[a-f0-9]{32}\.jpg", previous):
        return False
    thumb = cv.imread(str(_feed(run).parent / previous))
    if thumb is None:
        return False

    def small(a):
        return cv.resize(a, (32, 32), interpolation=cv.INTER_AREA)

    return float(np.mean(cv.absdiff(small(thumb), small(image)))) < 3.0


def broadcast(run, image, caption, stage="Review", detail=""):
    """Optional pipeline hook. A preview failure must not stop reconstruction."""
    try:
        if not _feed(run).is_file():
            return
        data = read_feed(run)
        if data["done"]:
            return
        image = image() if callable(image) else image
        if isinstance(image, (str, Path)):
            import cv2 as cv

            image = cv.imread(str(image), cv.IMREAD_COLOR)
        if not _repeat(run, stage, image, data["items"]):
            post(run, image, caption, stage, detail)
    except Exception as error:  # noqa: BLE001 - optional callback failures are isolated
        print("Preview skipped:", error)


def status(run, text):
    try:
        if active(run):

            def change(feed):
                if feed and not feed["done"]:
                    feed["status"] = str(text)

            _change(run, change)
    except Exception as error:  # noqa: BLE001 - optional callback failures are isolated
        print("Preview status skipped:", error)


def finish(run, out=None):
    """Stop following and optionally package a portable, offline replay."""
    if not _feed(run).exists():
        raise ValueError("No preview for this run")

    def close(feed):
        feed.update(done=True, status="Review complete")

    if out:
        out = _output(out)
    feed = _change(run, close)
    if out:
        _page(Path(out), _portable(run, feed))
        print(Path(out).resolve())
    # Freeze the live overlay in the most recent non-private walkthrough. Leave
    # the 3D payload, render settings, and files without this slot untouched.
    tour = Path(run) / "delivery" / "tour.html"
    if feed.get("tour") and tour.is_file() and not tour.is_symlink():
        original = tour.read_text(encoding="utf-8")
        prefix, marker, rest = original.partition(BEGIN)
        if marker and END in rest:
            suffix = rest.split(END, 1)[1]
            _atomic(tour, (prefix + timeline(run) + suffix).encode())
    return feed


def _portable(run, feed):
    assets = {}
    for item in feed["items"]:
        for key in ("src", "thumb"):
            name = item[key]
            if name not in assets:
                if not re.fullmatch(r"[a-f0-9]{32}\.jpg", name):
                    raise ValueError("Invalid preview asset")
                asset = _feed(run).parent / name
                if asset.is_symlink():
                    raise ValueError("Expected an ordinary preview file")
                data = asset.read_bytes()
                if hashlib.sha256(data).hexdigest()[:32] != name[:-4]:
                    raise ValueError("Preview asset has changed")
                assets[name] = "data:image/jpeg;base64," + base64.b64encode(
                    data
                ).decode("ascii")
    return {"feed": feed, "assets": assets}


BEGIN = "<!-- walkframe-history:start -->"
END = "<!-- walkframe-history:end -->"


def timeline(run):
    """Lazy overlay for a local walkthrough in RUN/delivery/."""
    if not _feed(run).exists():
        return ""
    feed = read_feed(run)
    config = _portable(run, feed) if feed["done"] else {"root": "../preview/"}
    template = TEMPLATE.with_name("timeline.html").read_text(encoding="utf-8")
    page = _document(dict(config, overlay=True))
    return BEGIN + template.replace("__TIMELINE_DOCUMENT__", _encode(page)) + END


def tour_available(run, enabled):
    if _feed(run).is_file():
        _change(run, lambda data: data.update(tour=enabled))
