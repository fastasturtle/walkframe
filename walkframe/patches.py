"""Static multiview texturing. Inputs are aligned to the same surface in UV space."""

import cv2 as cv
import numpy as np


def lowpass(a, sigma):
    return cv.GaussianBlur(a, (0, 0), sigma)


def gray(a):
    return cv.cvtColor(a.astype(np.float32), cv.COLOR_BGR2GRAY)


def register(base, candidate, mask, radius=0.055):
    """Align fine texture, never granting visibility to pixels outside the source mask."""
    h, w = mask.shape
    scale = min(1.0, 420 / max(w, h))
    size = (max(28, round(w * scale)), max(28, round(h * scale)))
    a, b = [
        cv.resize(gray(img), size, interpolation=cv.INTER_AREA)
        for img in (base, candidate)
    ]
    b = np.where(cv.resize(mask, size, interpolation=cv.INTER_NEAREST) > 0, b, a)

    def flow(src, dst):
        return cv.calcOpticalFlowFarneback(src, dst, None, 0.5, 4, 21, 5, 7, 1.5, 0)

    f = flow(a, b)
    back = flow(b, a)
    y, x = np.indices(a.shape, dtype=np.float32)
    reverse = cv.remap(back, x + f[:, :, 0], y + f[:, :, 1], cv.INTER_LINEAR)
    cycle = np.linalg.norm(f + reverse, axis=2)
    confidence = cv.resize(np.exp(-((cycle / 1.6) ** 2)), (w, h))
    f = cv.resize(f, (w, h))
    u, v = f[:, :, 0] * w / size[0], f[:, :, 1] * h / size[1]
    y, x = np.indices((h, w), dtype=np.float32)
    aligned = cv.remap(candidate, x + u, y + v, cv.INTER_CUBIC)
    support = cv.remap(mask.astype("f"), x + u, y + v, cv.INTER_LINEAR)
    confidence *= (np.abs(u) < max(w * radius, 3)) & (np.abs(v) < max(h * radius, 3))
    return aligned, confidence * (support > 0.995)


def merge(stack, fallback=None):
    """Use one high-frequency source per patch. Anchor illumination to a single view."""
    _, base, valid = stack[0]
    h, w = valid.shape
    # Pad missing texels from this object before filtering so an occluder cannot bleed through.
    from scipy.ndimage import distance_transform_edt

    def pad(image, mask):
        if not mask.any():
            return np.zeros_like(image)
        at = distance_transform_edt(
            mask == 0, return_distances=False, return_indices=True
        )
        return image[tuple(at)]

    base = pad(base, valid).astype("f")
    base_gray = gray(base)
    if fallback is None:
        fallback = base.copy()
    else:
        fallback = cv.resize(fallback, (w, h)).astype("f")

    def bands(a):
        l1 = lowpass(a, 1.2)
        l2 = lowpass(a, 3.8)
        return a - l1, l1 - l2, l2

    b0, b1, _ = bands(base_gray)
    weight = []
    colors = []
    details = []
    for i, (_, img, mask) in enumerate(stack):
        if i == 0:
            src, q = base, valid.astype("f")
        else:
            src, q = register(base, pad(img, mask).astype("f"), mask)
        g = gray(src)
        hi, mid, _ = bands(g)
        agreement = np.exp(-lowpass(abs(hi - b0) + 0.57 * abs(mid - b1), 3) / 9)
        agreement *= np.exp(-lowpass(abs(g - base_gray), 4) / 91)
        # Ignore the background at depth seams, including the filter footprint.
        q = cv.erode(q, np.ones((3, 3), "uint8"))
        detail = lowpass(abs(hi) + 0.45 * abs(mid), 4)
        weight.append(
            q
            * (detail + 0.18)
            * np.where(valid > 0, agreement, 0.62)
            * (0.81 if i == 0 else 1)
        )
        colors.append(src)
        details.append(hi + 0.85 * mid)
    score = np.stack(weight)
    winner = score.argmax(0)
    support = score.max(0) > 0.015
    fill = np.array(base)
    add = np.zeros((h, w), "f")
    usage = {}
    for i, (ident, *_) in enumerate(stack):
        pick = (winner == i) & support
        usage[str(ident)] = int(pick.sum())
        fill[pick & (valid == 0)] = colors[i][pick & (valid == 0)]
        add += (
            lowpass(pick.astype("f"), 1.8)
            * np.minimum(1, score[i] * 10)
            * (details[i] - details[0])
        )
    out = (
        fill
        + np.clip(add * 0.92 + 0.48 * b0 + 0.14 * b1, -18, 18)[:, :, None]
        * (valid > 0)[:, :, None]
    )
    out[~support] = fallback[~support]
    return np.clip(out, 0, 255).astype("uint8"), usage, support
