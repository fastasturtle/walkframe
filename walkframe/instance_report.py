"""Portable, image-backed diagnostics for independent mask comparisons."""

import base64
import hashlib
from html import escape

import cv2 as cv
import numpy as np

from .objects import square
from .publish import safe


def save_crop(dest, row, ref, model, photo, render):
    x, y, w, h = cv.boundingRect(np.uint8(ref | model))
    pad = max(6, round(max(w, h) * 0.1))
    rect = [max(0, x-pad), max(0, y-pad), min(x+w+pad, ref.shape[1]), min(y+h+pad, ref.shape[0])]
    left, top, right, bottom = rect
    roi = np.s_[top:bottom, left:right]
    masks = np.zeros_like(photo[roi])
    masks[:, :, 0] = ref[roi] * 255
    masks[:, :, 1] = model[roi] * 255
    pixels = np.hstack([photo[roi], render[roi], masks])
    key = hashlib.sha256((row["signature"] + row["object"]).encode()).hexdigest()
    row.update(crop=rect, image=f"instance-{key}.png")
    folder = dest / "objects"
    folder.mkdir(parents=True, exist_ok=True)
    if not cv.imwrite(str(folder / row["image"]), pixels):
        raise OSError("Cannot save instance comparison")


def _tiles(folder, row, rect):
    from .instances import _warp

    raw = cv.imread(str(safe(folder / "objects", row["image"])))
    if raw is None:
        raise ValueError("Missing instance crop")
    photo, render, masks = np.hsplit(raw, 3)
    x, y, w, h = row["crop"]
    left, top, right, bottom = rect

    def pad(image):
        return cv.copyMakeBorder(
            image, y-top, bottom-h, x-left, right-w, cv.BORDER_CONSTANT, value=(24, 27, 31)
        )

    source, model = masks[:, :, 0], masks[:, :, 1]
    result = [square(pad(image), 260) for image in (photo, render)]
    # For shape diagnostics zoom to the reference, not the pre-alignment union.
    aligned = np.zeros_like(masks)
    if row["status"] == "ok":
        matrix = np.array(row["matrix"])
        matrix[:, 2] += matrix[:, :2] @ [x, y] - [x, y]
        a = source > 0
        b = _warp(model, matrix, source.shape[::-1])
        aligned[a], aligned[b], aligned[a & b] = (48, 150, 255), (252, 180, 53), (209, 250, 231)
        u, v, width, height = cv.boundingRect(np.uint8(a | b))
        aligned = aligned[v:v+height, u:u+width]
    return result + [square(aligned, 260)]


def _figure(dest, prior, row, old):
    rect = row["crop"]
    if old:
        rect = [(min if j < 2 else max)(x, y) for j, (x, y) in enumerate(zip(rect, old["crop"]))]
    source, now, overlap = _tiles(dest, row, rect)
    tiles = [("Video", source)]
    if old:
        _, before, earlier = _tiles(prior, old, rect)
        tiles.append(("Previous", before))
    tiles.append(("Current", now))
    if old and old["status"] == "ok":
        tiles.append(("Previous aligned", earlier))
    if row["status"] == "ok":
        tiles.append(("Current aligned", overlap))
    blocks = []
    for label, pixels in tiles:
        ok, jpg = cv.imencode(".jpg", pixels, [cv.IMWRITE_JPEG_QUALITY, 91])
        if not ok:
            raise OSError("Cannot encode diagnostic")
        url = base64.b64encode(jpg).decode()
        blocks.append(f'<figure><img alt="{label}" src="data:image/jpeg;base64,{url}"><figcaption>{label}</figcaption></figure>')
    return '<div class="strip">' + "".join(blocks) + "</div>"


HEADER = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Walkframe · Instance review</title>
<style>
body{background:#12171c;color:#f1f3f5;font:16px/1.5 system-ui;margin:3vw auto;width:min(94vw,1230px)}
p,figcaption{color:#bdc8d0}summary{cursor:pointer;padding:12px 0}
details{border-top:1px solid #41505b}strong,h2{color:#c3ef82}.strip,.scroll{overflow:auto;display:flex}
figure{margin:0 6px 12px 0;min-width:145px}img{width:100%;display:block}
table{width:100%;white-space:nowrap}th,td{text-align:right;border-bottom:1px solid #303941;padding:7px}
td:first-child,th:first-child{text-align:left}.up{color:#ffac93}.down{color:#a7e8bd}
</style><body><h1>Instance review</h1>
<p>Lower is better. Placement is the center shift as a percentage of the observed box diagonal.
Shape is 100 × (1 − IoU) after translation, uniform scale and in-plane rotation.
Size is projected linear scale error. RGB is mean absolute channel error out of 255 on aligned interiors.
Aligned masks show orange for video only, blue for model only and pale green for overlap.</p>
"""


def _number(value):
    return "—" if value is None else f"{value:.2f}"


def report(dest, prior, summary, rows, previous):
    old = {(r["object"], r["signature"]): r for r in previous or []}
    html = [HEADER]
    if previous is not None:
        html.append("<p>Arrows compare matching observations only. Check lost views before accepting any gain.</p>")
    metrics = ["placement", "shape", "size", "appearance"]
    for split, data in summary.items():
        html.append(f"<h2>{split.title()}</h2>")
        if data.get("unmatched_previous"):
            html.append(f'<p>Unmatched previous observations: {len(data["unmatched_previous"])}</p>')
        if not data["objects"]:
            html.append("<p>No references.</p>")
            continue
        html.append('<div class="scroll"><table><tr><th>Object</th><th>Usable</th><th>Paired</th><th>Lost</th><th>Placement %</th><th>Shape %</th><th>Size %</th><th>RGB</th></tr>')
        for name, info in data["objects"].items():
            html.append(f'<tr><td>{escape(name)}</td><td>{info["usable"]}/{info["views"]}</td><td>{info.get("paired","—")}</td><td>{info.get("lost","—")}</td>')
            for metric in metrics:
                change = info.get("changes", {}).get(metric)
                if change and change["n"]:
                    style = "up" if change["delta"] > 0 else "down"
                    html.append(f'<td>{_number(change["before"])} → <span class="{style}">{_number(change["after"])}</span></td>')
                else:
                    html.append(f'<td>{_number(info["mean"][metric])}</td>')
            html.append("</tr>")
        html.append("</table></div>")
        if previous is not None:
            deltas = data["paired_delta"]
            changes = " · ".join(
                f"{m} {deltas[m]:+.2f}" for m in metrics if deltas[m] is not None
            )
            html.append("<p>Equal-weight paired change · " + (changes or "No matches") + "</p>")
        else:
            means = " · ".join(f"{m} {_number(data['mean'][m])}" for m in metrics)
            html.append(f"<p>Equal-weight means · {means}</p>")
        for r in rows:
            if r["split"] != split:
                continue
            title = escape(r["object"] + " · " + r["name"])
            text = r["status"]
            if text == "ok":
                text = f'{r["shift_px"]:.1f} px offset · {r["shape"]:.1f}% shape error'
            html.append(f'<details><summary>{title} · {text}</summary>')
            if r["status"] == "ok":
                dx, dy = r["offset_px"]
                html.append(
                    f"<p>Model minus video ({dx:+.1f}, {dy:+.1f}) px · "
                    f"axis error {_number(r['axis'])}° · raw IoU {r['raw_iou']:.3f}</p>"
                )
            if "image" in r:
                html.append(_figure(dest, prior, r, old.get((r["object"], r["signature"]))))
            html.append("</details>")
    (dest / "objects/instances.html").write_text("".join(html) + "</body></html>", encoding="utf-8")
