"""Bundle locally. Never load a remote URL or upload the user's scene."""

import base64
import hashlib
import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .cameras import read, write
from .flight import playback
from .geometry import audit
from .preview import broadcast, status, timeline, tour_available

ROOT = Path(__file__).resolve().parents[1]


def uri(path):
    if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise ValueError(f"Unsupported texture {path.name}")
    mime = {".png": "png", ".webp": "webp"}.get(path.suffix.lower(), "jpeg")
    return (
        "data:image/" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode()
    )


def unpack(data):
    return base64.b64decode(data.split(",", 1)[1], validate=True)


def safe(run, name):
    f = (run / name).resolve()
    if not f.is_relative_to(run.resolve()):
        raise ValueError("Keep scene asset paths inside the run directory")
    return f


def bundle(run, survey=False, private=False, *, prepare=False):
    from .relight import photo_uri, signature

    views = read(run / "cameras.json") if (run / "cameras.json").exists() else []
    cloud = read(run / "cloud.json") if (run / "cloud.json").exists() else []
    spec = (
        {"title": "Camera survey", "objects": []}
        if survey
        else read(run / "scene.json")
    )
    if len(spec["objects"]) > 65534:
        raise ValueError("Mask pass uses 16-bit object IDs")
    if survey and not views:
        raise ValueError("Solve camera poses first")
    if not survey and not spec["objects"]:
        raise ValueError("Author scene.json or run survey")
    textures = {}
    digest = geometry_digest(run)
    report = (
        read(run / "baked" / "index.json")
        if (run / "baked" / "index.json").exists()
        else {}
    )
    if report and not survey and report["geometry"] != digest:
        print("Geometry changed. Ignoring stale maps until you run bake again.")
        report = {}
    for index, o in enumerate(spec["objects"], 1):
        if (
            not o.get("id")
            or not isinstance(o["id"], str)
            or o["id"] in ("__proto__", "constructor", "prototype")
        ):
            raise ValueError("Use nonempty, safe string IDs")
        if "group" in o and (not isinstance(o["group"], str) or not o["group"].strip()):
            raise ValueError("Use nonempty string group IDs")
        texture = o.pop("texture", None)
        coverage = None
        if o["id"] in report.get("maps", {}) and o.get("useBake", True):
            texture = report["maps"][o["id"]]["file"]
            coverage = run / "baked" / f"{index}-coverage.png"
        if texture:
            path = safe(run, texture)
            strength = o.get("delight", 0)
            textures[o["id"]] = (
                photo_uri(path, strength, coverage) if strength else uri(path)
            )
            if o["kind"] == "panel":
                o.setdefault("unlit", not (strength or o.get("surface")))
    stamp = signature(digest, textures)
    if not prepare and not survey and (run / "relight.json").exists():
        fit = read(run / "relight.json")
        if fit["signature"] == stamp:
            if fit["cycles"]:
                spec["irradiance"] = fit["irradiance"]
            else:
                spec["lightWeights"] = fit["weights"]
        else:
            print("Ignoring stale illumination. Run relight again.")
    refs = []
    if not survey and not private:
        choices = spec.pop("compare", None)
        by_name = {v["name"]: v for v in views}
        if choices is None:
            choices = [v["name"] for v in views if v["check"]][:12]
        for name in choices:
            refs.append(
                dict(**by_name[name], photo=uri(safe(run, "rectified/" + name)))
            )
    if private:
        spec.pop("compare", None)
    data = {
        "spec": spec,
        "tracks": [] if survey or private else playback(run, views),
        "geometryDigest": digest,
        "textures": textures,
        "refs": refs,
        "cloud": [] if private else cloud,
        "poses": [] if private else views,
    }
    if prepare:
        return dict(data, lightSignature=stamp)
    return pack(data, "" if survey or private else timeline(run))


def geometry_digest(run):
    h = hashlib.sha256()
    for p in (run / "scene.json", run / "cameras.json", ROOT / "viewer" / "scene.js"):
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()


def pack(data, history=""):
    template = (ROOT / "viewer/index.html").read_text(encoding="utf-8")
    bundle = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """import {build} from 'esbuild';
const out=await build({entryPoints:['viewer/main.js'],loader:{'.css':'text'},bundle:true,format:'iife',write:false,minify:true,legalComments:'inline'});
process.stdout.write(out.outputFiles[0].contents);""",
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout.decode()
    # The offline viewer redistributes code and LTC tables even in private builds.
    notices = [
        ("Walkframe", ROOT / "LICENSE"),
        ("Three.js", ROOT / "node_modules/three/LICENSE"),
        ("LTC lookup tables", ROOT / "viewer/LTC-LICENSE.txt"),
    ]
    bundle = (
        "".join(
            f"/*! {label}\n{path.read_text(encoding='utf-8')}*/\n"
            for label, path in notices
        )
        + bundle
    )
    # Replace placeholders before inserting any binary payload. Do not edit the final HTML.
    prefix, rest = template.split("__DATA__")
    middle, end = rest.split("__SCRIPT__")
    payload = json.dumps(
        data, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    ).replace("<", r"\u003c")
    assert json.loads(payload) == data
    for url in list(data["textures"].values()) + [r["photo"] for r in data["refs"]]:
        if not unpack(url):
            raise ValueError("Empty asset")
    end = end.replace("</body>", history + "</body>")
    return prefix + payload + middle + bundle + end


@contextmanager
def browser(path, *, preview=False):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        channel = os.getenv("WALKFRAME_CHANNEL") or (
            "chrome"
            if shutil.which("google-chrome")
            or Path("/Applications/Google Chrome.app").exists()
            else None
        )
        opts = {"channel": channel} if channel and channel != "chromium" else {}
        b = pw.chromium.launch(
            headless=True, args=["--enable-unsafe-swiftshader"], **opts
        )
        try:
            page = b.new_page(viewport={"width": 1280, "height": 800})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda e: errors.append(e.text[:600]) if e.type == "error" else None,
            )
            page.route("https://**/*", lambda route: route.abort())
            page.route("http://**/*", lambda route: route.abort())
            page.goto(path.resolve().as_uri())
            page.evaluate("async()=>{await window.ready}")
            api = "walkframeFeed" if preview else "walkframe"
            if not page.evaluate("key=>!!window[key]", api):
                raise RuntimeError(f"Viewer failed: {errors}")
            yield page
            if errors:
                raise RuntimeError(errors)
        finally:
            b.close()


def build(run, survey=False, private=False, html_only=False):
    status(run, "Rendering the camera survey" if survey else "Building the 3D viewer")
    dest = run / ("survey.html" if survey else "delivery/tour.html")
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(bundle(run, survey, private), encoding="utf-8")
    if not survey:
        tour_available(run, not private)
    print(dest, flush=True)
    if html_only:
        return
    with browser(dest) as page:
        page.wait_for_timeout(450)
        page.screenshot(path=str(dest.with_suffix(".jpg")), quality=91)
        broadcast(
            run,
            dest.with_suffix(".jpg"),
            "Recovered cameras" if survey else "Walkthrough preview",
            "Survey" if survey else "Build",
        )
        if survey:
            return
        inv = page.evaluate("walkframe.inventory()")
        write(run / "inventory.json", inv)
        write(run / "audit.json", audit(inv))
        payload = unpack(page.evaluate("walkframe.glb()"))
        if payload[:4] != b"glTF" or int.from_bytes(payload[8:12], "little") != len(
            payload
        ):
            raise ValueError("Broken GLB")
        dest.with_suffix(".glb").write_bytes(payload)
        print(dest.with_suffix(".glb"))
