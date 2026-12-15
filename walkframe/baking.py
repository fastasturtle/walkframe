"""Occlusion-aware projection onto semantically separate surfaces."""

import json

import cv2 as cv
import numpy as np

from .cameras import read, write
from .geometry import audit, project
from .illustrations import ownership
from .objects import ObjectReview
from .passes import save_view, start_pass
from .patches import gray, lowpass, merge
from .preview import broadcast, status
from .publish import browser, bundle, geometry_digest, unpack
from .visuals import showcase


def raster(page, v, mask, appearance=False):
    data = page.evaluate(
        "([v,m,a])=>walkframe.imageFromView(v,m,a)", [v, mask, appearance]
    )
    image = cv.imdecode(np.frombuffer(unpack(data), np.uint8), cv.IMREAD_COLOR)
    if image is None or image.shape[:2] != (v["h"], v["w"]):
        raise ValueError("Bad capture")
    if mask:
        return image[:, :, 2].astype(np.uint16) + 256 * image[:, :, 1].astype(np.uint16)
    return image


def panel_stack(run, part, views, folder, max_views=10):
    p = np.asarray(part["corners"])
    n = np.cross(p[1] - p[0], p[2] - p[0])
    if np.linalg.norm(n) < 1e-8:
        raise ValueError("Degenerate panel")
    n = n / np.linalg.norm(n)
    w, h = part.get("bakeSize", [512, 512])
    dst = np.float32([[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1]])
    rank = []
    for v in views:
        if v["check"] or v.get("skip") or v["name"] in part.get("exclude", []):
            continue
        pos = np.asarray(v["position"]) - p.mean(0)
        cos = float(n @ pos) / max(np.linalg.norm(pos), 1e-9)
        q = project(p, v)
        if (q[:, 2] <= 0.01).any() or abs(cos) < 0.26:
            continue
        m = cv.getPerspectiveTransform(dst, np.float32(q[:, :2].copy()))
        labels = np.load(folder / (v["name"] + ".npy"), mmap_mode="r")
        visible = (labels == part["index"]).astype(np.uint8)
        valid = cv.warpPerspective(
            visible, m, (w, h), flags=cv.WARP_INVERSE_MAP | cv.INTER_NEAREST
        )
        coverage = valid.mean()
        if coverage < 0.22:
            continue
        size = cv.contourArea(np.float32(q[[0, 1, 3, 2], :2]))
        rank.append((coverage**1.8 * abs(cos) ** 0.5 * size**0.4, v["name"], m))
    candidates = []
    for merit, name, m in sorted(rank, key=lambda row: -row[0])[:max_views]:
        labels = np.load(folder / (name + ".npy"), mmap_mode="r")
        visible = cv.erode(
            (labels == part["index"]).astype(np.uint8), np.ones((3, 3), np.uint8)
        )
        valid = cv.warpPerspective(
            visible, m, (w, h), flags=cv.WARP_INVERSE_MAP | cv.INTER_NEAREST
        )
        img = cv.imread(str(run / "rectified" / name))
        uv = cv.warpPerspective(
            img, m, (w, h), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP
        )
        inside = cv.erode(valid, np.ones((9, 9), np.uint8)) > 0
        if not inside.any():
            continue
        y = gray(uv)
        sharpness = np.mean(np.abs(y - lowpass(y, 1.4))[inside])
        candidates.append((merit * (0.75 + sharpness) ** 0.44, (name, uv, valid)))
    return [c[1] for c in sorted(candidates, key=lambda row: -row[0])]


def bake(run, *, refine=False):
    views = read(run / "cameras.json")
    spec = read(run / "scene.json")
    folder = run / "masks"
    out = run / "baked"
    folder.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    temp = run / "mask-pass.html"
    temp.write_text(bundle(run, private=True))
    with browser(temp) as page:
        inv = page.evaluate("walkframe.inventory()")
        write(run / "inventory.json", inv)
        write(run / "audit.json", audit(inv))
        eligible = [v for v in views if not v["check"] and not v.get("skip")]
        checkpoints = dict(
            zip(
                np.linspace(0, len(eligible) - 1, min(len(eligible), 4), dtype=int),
                ("masks", "wireframe", "depth", "edges"),
            )
        )
        for j, v in enumerate(eligible):
            labels = raster(page, v, True)
            np.save(folder / (v["name"] + ".npy"), labels)
            if j in checkpoints and checkpoints[j] != "masks":
                showcase(run, checkpoints[j], page, v, labels=labels)
            elif j in checkpoints:
                broadcast(
                    run,
                    lambda labels=labels: ownership(labels),
                    f"Visible surfaces · {j + 1} of {len(eligible)}",
                    "Masks",
                    "Each color identifies a separate mesh",
                )
    status(run, "Aligning textures from visible source frames")
    report = {"geometry": geometry_digest(run), "maps": {}, "skipped": []}
    for i, part in enumerate(spec["objects"], 1):
        if not part.get("bake"):
            continue
        if part["kind"] != "panel" or any(
            a in part for a in ("position", "rotation", "scale")
        ):
            raise ValueError("Bake world-space panels using corners only")
        stack = panel_stack(run, dict(**part, index=i), views, folder)
        if len(stack) < 2:
            report["skipped"].append([part["id"], "insufficient views"])
            continue
        rgb, usage, valid = merge(stack)
        cv.imwrite(str(out / f"{i}-coverage.png"), valid.astype(np.uint8) * 255)
        cv.imwrite(str(out / f"{i}.jpg"), rgb, [cv.IMWRITE_JPEG_QUALITY, 96])
        if valid.mean() < part.get("minCoverage", 0.90):
            report["skipped"].append([part["id"], "holes", float(valid.mean())])
            continue
        broadcast(
            run,
            rgb,
            part["id"],
            "Texture",
            f"{len(stack)} source views · {valid.mean():.0%} coverage",
        )
        report["maps"][part["id"]] = {
            "file": f"baked/{i}.jpg",
            "coverage": float(valid.mean()),
            "winners": usage,
        }
    write(out / "index.json", report)
    if refine and report["maps"]:
        refine_maps(run, spec, report, views, temp)
        write(out / "index.json", report)
    print(json.dumps(report, indent=2))


def refine_maps(run, spec, report, views, temp):
    from .fusion import candidates, refine

    # Render one frozen baseline for all panels. Never change the scene or
    # feed an earlier refined panel back into a later panel's residuals.
    temp.write_text(bundle(run, private=True))
    cameras = {v["name"]: v for v in views}
    out = run / "baked"
    with browser(temp) as page:
        def render(name):
            return raster(page, cameras[name], False)

        for i, part in enumerate(spec["objects"], 1):
            entry = report["maps"].get(part["id"])
            if not entry or not part.get("useBake", True):
                continue
            image = cv.imread(str(run / entry["file"]))
            h, w = image.shape[:2]
            mask = cv.imread(str(out / f"{i}-coverage.png"), 0)
            sources = candidates(run, dict(part, index=i), views, run / "masks", (w, h))
            result, stats = refine(image, sources, covered=mask, render=render)
            entry["fusion"] = stats
            if stats["reconstructed"] < .05 * 4 * w * h:
                stats["fallback"] = "less than 5% supported"
                continue
            filename = f"baked/{i}-refined.png"
            if not cv.imwrite(str(run / filename), result):
                raise OSError(f"Cannot save {filename}")
            larger = cv.resize(mask, (2*w, 2*h), interpolation=cv.INTER_NEAREST)
            if not cv.imwrite(str(out / f"{i}-coverage.png"), larger):
                raise OSError("Cannot save refined coverage")
            entry["file"] = filename


def score(real, model):
    def edges(img):
        g = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
        e = cv.Canny(cv.GaussianBlur(g, (7, 7), 1.6), 22, 48)
        return e > 0, cv.distanceTransform(255 - e, cv.DIST_L2, 5)

    a, b = edges(real)
    d, e = edges(model)

    def distance(values):
        return float(np.mean(np.minimum(35, values))) if values.size else 35.0

    x = real.astype("f") - model
    return {
        "rgb_mae": float(np.mean(abs(x))),
        "edge_px": (distance(b[d]) + distance(e[a])) / 2 if a.any() or d.any() else 0.0,
        "detail_rmse": float(np.sqrt(np.mean((x - lowpass(x, 1.2)) ** 2))),
    }


def review(run, fit_views=12):
    from .instances import InstanceReview

    views = read(run / "cameras.json")
    instances = InstanceReview(run, views)
    spec = read(run / "scene.json")
    chosen = set(spec.get("compare", []))
    eligible = [v for v in views if not v["check"] and not v.get("skip")]
    if fit_views < 0:
        raise ValueError("fit-views cannot be negative")
    if eligible:
        chosen.update(
            eligible[i]["name"]
            for i in np.linspace(
                0, len(eligible) - 1, min(len(eligible), fit_views), dtype=int
            )
        )
    selected = [
        v for v in views if not v.get("skip") and (v["check"] or v["name"] in chosen)
    ]
    if not selected and not instances.frames:
        raise ValueError("Select compare frames or set check flags before starting.")
    out = run / "review"
    out.mkdir(exist_ok=True)
    report = []
    with browser(run / "delivery/tour.html") as page:
        inventory = page.evaluate("walkframe.inventory()")
        if page.evaluate("walkframe.geometryDigest") != geometry_digest(run):
            raise ValueError("Rebuild before reviewing a different scene")
        dest, prior, old = start_pass(run)
        objects = ObjectReview(dest, inventory, prior)
        checkpoints = set(
            np.linspace(0, len(selected) - 1, min(len(selected), 6), dtype=int)
        )
        fit = [v for v in selected if not v["check"]]
        feature = fit[(len(fit) // 2 + int(dest.name) - 1) % len(fit)] if fit else None
        for j, v in enumerate(selected):
            a = cv.imread(str(run / "rectified" / v["name"]))
            b = raster(page, v, False)
            labels = raster(page, v, True)
            instances.add(dest, inventory, v, a, b, labels)
            objects.add(v, a, b, labels)
            if v is feature:
                style = ("layers", "normals", "edges")[(int(dest.name) - 1) % 3]
                showcase(run, style, page, v, labels=labels, photo=a, render=b)
            h, w = a.shape[:2]
            ratio = min(1.0, 640 / max(w, h))
            size = (round(w * ratio), round(h * ratio))
            a, b = (cv.resize(x, size, interpolation=cv.INTER_AREA) for x in [a, b])
            cv.imwrite(
                str(out / v["name"]), np.hstack([a, b]), [cv.IMWRITE_JPEG_QUALITY, 94]
            )
            report.append(dict(name=v["name"], check=v["check"], **score(a, b)))
            save_view(dest, prior, old, v, a, b, report[-1])
            if j in checkpoints or v["name"] in spec.get("compare", []):
                path = dest / ("compare-" + v["name"] + ".png")
                paired = path.is_file()
                broadcast(
                    run,
                    path if paired else out / v["name"],
                    f"Pass {int(dest.name)} · {v['name']}",
                    "Check" if v["check"] else "Fit",
                    "Previous / source / current" if paired else "Source / render",
                )
        # Annotated fit cameras must not change the standard review sample.
        sampled = {v["name"] for v in selected}
        for v in views:
            if v["name"] in instances.frames and v["name"] not in sampled:
                a = cv.imread(str(run / "rectified" / v["name"]))
                instances.add(dest, inventory, v, a, raster(page, v, False), raster(page, v, True))
        status(run, "Checking silhouettes and internal edges")
    ranked = objects.finish()
    for item in reversed(ranked[:6]):
        for key in ["check", "fit"]:
            if key + "_sheet" in item:
                broadcast(
                    run,
                    dest / "objects" / item[key + "_sheet"],
                    item["group"],
                    "Object · " + key,
                    "Source / render / edges · Orange marks video edges, blue marks model edges",
                )
    print(
        "Inspect",
        dest / "objects/review.md",
        "first:",
        [o["group"] for o in ranked[:5]],
    )
    checks = [row for row in report if row["check"]]
    means = (
        {
            k: float(np.mean([row[k] for row in checks]))
            for k in ("rgb_mae", "edge_px", "detail_rmse")
        }
        if checks
        else {}
    )
    summary = {
        "pass": dest.name,
        "previous": prior.name if prior else None,
        "views": report,
        "checks": means,
    }
    if instances.frames:
        summary["instances"] = instances.finish(dest, prior)
        with (dest / "objects/review.md").open("a", encoding="utf-8") as file:
            file.write("\n[Independent mask diagnostics](instances.html)\n")
        print("Instance review:", dest / "objects/instances.html")
    write(dest / "scene.json", spec)
    write(dest / "metrics.json", summary)
    write(out / "metrics.json", summary)
    print(
        "Visual review:", dest, "matched views:", sum("delta" in row for row in report)
    )
    print("Check views:", len(checks), means)
