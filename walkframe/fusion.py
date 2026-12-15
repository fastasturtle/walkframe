"""Refine planar texture detail from the original rectified pixel grids."""

import cv2 as cv
import numpy as np

from .geometry import project
from .patches import gray, lowpass


def candidates(run, part, views, masks, size, limit=12):
    """Rank by visible source pixels, including views with partial coverage."""
    w, h = size
    p = np.float64(part["corners"])
    n = np.cross(p[1] - p[0], p[2] - p[0])
    n /= max(np.linalg.norm(n), 1e-12)
    dst = np.float32([[0, 0], [w-1, 0], [0, h-1], [w-1, h-1]])
    ranked = []
    for v in views:
        if v["check"] or v.get("skip") or v["name"] in part.get("exclude", []):
            continue
        name = v["name"]
        delta = np.asarray(v["position"]) - p.mean(0)
        angle = abs(n @ delta) / max(np.linalg.norm(delta), 1e-8)
        q = project(p, v)
        if angle < .23 or q[:, 2].min() <= .02:
            continue
        mask = np.load(masks / (name + ".npy"), mmap_mode="r")
        count = np.count_nonzero(mask == part["index"])
        if count < 320:
            continue
        matrix = cv.getPerspectiveTransform(np.float32(q[:, :2].copy()), dst)
        ranked.append((count * angle, name, matrix, angle))
    for _, name, matrix, angle in sorted(ranked, key=lambda a: -a[0])[:limit]:
        labels = np.load(masks / (name + ".npy"))
        valid = cv.erode(np.uint8(labels == part["index"]), np.ones((7, 7), 'uint8'))
        image = cv.imread(str(run / "rectified" / name))
        yield name, image, valid, matrix, angle


def samples(base, image, valid, matrix, angle):
    """Return original sample locations after a cycle-checked, subpixel flow."""
    h, w = base.shape
    src = gray(image)
    warped = cv.warpPerspective(src, matrix, (w, h))
    visible = cv.warpPerspective(valid, matrix, (w, h), flags=cv.INTER_NEAREST)
    warped[visible == 0] = base[visible == 0]

    def flow(a, b):
        return cv.calcOpticalFlowFarneback(a, b, None, .5, 4, 17, 4, 5, 1.1, 0)

    y, x = np.nonzero(valid)
    xy = np.float32(np.column_stack([x, y])).reshape(-1, 1, 2)
    uv = cv.perspectiveTransform(xy, matrix)[:, 0]
    # OpenCV remap has a signed-short size limit. Sample sparse points by
    # bilinear interpolation instead of building a single very long scanline.
    def at(a, points):
        u, v = points.T
        i = np.clip(np.floor(u).astype(int), 0, w-2)
        j = np.clip(np.floor(v).astype(int), 0, h-2)
        du, dv = (u-i).astype('f'), (v-j).astype('f')
        if a.ndim == 3:
            du, dv = du[:, None], dv[:, None]
        return ((1-dv)*((1-du)*a[j, i] + du*a[j, i+1])
                + dv*((1-du)*a[j+1, i] + du*a[j+1, i+1]))

    def inside(a):
        return ((a > 2) & (a < [w-3, h-3])).all(1)

    keep = inside(uv)
    uv, y, x = uv[keep], y[keep], x[keep]
    forward = at(flow(warped, base), uv)
    mapped = uv + forward
    cycle = np.linalg.norm(forward + at(flow(base, warped), mapped), axis=1)
    contrast = src - lowpass(src, 1.2)
    sharp = lowpass(abs(contrast), 3)[y, x]
    error = abs(src[y, x] - at(base, mapped))
    quality = angle * np.exp(-(cycle/.85)**2 - (error/32)**2)
    quality *= (sharp + .3)**.65
    ok = (inside(mapped) & (cycle < 1.2) & (error < 50)
          & (np.linalg.norm(forward, axis=1) < max(3, min(w,h)*.025)))
    return mapped[ok], contrast[y, x][ok], quality[ok]


def splat(points, values, weights, shape):
    """Deposit samples on a finer grid with a compact bilinear kernel."""
    h, w = shape
    x, y = points.T
    i, j = np.floor(points).astype(int).T
    mass, total = np.zeros(shape, 'f'), np.zeros(shape, 'f')
    for u in (i, i+1):
        for v in (j, j+1):
            alpha = weights*(1-abs(x-u))*(1-abs(y-v))
            np.add.at(mass, (v, u), alpha)
            np.add.at(total, (v, u), alpha*values)
    return total, mass


def refine(base, sources, *, covered=None, render=None):
    """Reconstruct only supported high frequencies. Keep slow colour separate."""
    h, w = base.shape[:2]
    if min(w, h) < 12 or max(w, h) > 2400 or w*h > 1700000:
        raise ValueError("Base map must be 12–2400 pixels per side, up to 1.7 MP")
    shape = (2*h, 2*w)
    lum = gray(base)
    total, mass, best, chosen = [np.zeros(shape, 'f') for _ in range(4)]
    votes = np.zeros(shape, 'uint8')
    phases = np.zeros(shape, 'uint8')
    diverse = np.zeros(shape, bool)
    winner = np.zeros(shape, 'uint8')
    names, residuals = [], []
    for name, image, valid, matrix, angle in sources:
        xy, detail, weight = samples(lum, image, valid, matrix, angle)
        if len(xy) < 32:
            continue
        names.append(name)
        points = xy*2 + .5
        a, b = splat(points, detail, weight, shape)
        strength = lowpass(b, 3)
        score = strength * (b > .01)
        wins = score > best
        chosen[wins] = a[wins]/b[wins]
        best[wins] = score[wins]
        winner[wins] = len(names)
        mass += b
        total += a
        votes += b > .01
        # Track distinct half-texel sampling phases across contributing frames.
        phase = (xy*2).astype(int) % 2
        bits = np.uint8(1 << (phase[:, 0]+2*phase[:, 1]))
        u, v = points.round().astype(int).T
        grid = np.zeros(shape, 'uint8')
        np.bitwise_or.at(grid, (v,u), bits)
        ny, nx = np.nonzero(b > .01)
        current = cv.dilate(grid, np.ones((3,3), 'uint8'))[ny, nx]
        prior = phases[ny, nx]
        diverse[ny, nx] |= (prior > 0) & (current > 0) & (prior != current)
        phases[ny, nx] = current
        if render is not None:
            residuals.append(residual(image, render(name), valid, matrix, (w, h)))
    report = {"views": names, "reconstructed": 0}
    support = (votes >= 2) & diverse
    if covered is not None:
        support &= cv.resize(np.uint8(covered), (2*w,2*h), interpolation=cv.INTER_NEAREST)>0
    if not support.any():
        return base.copy(), report
    hi = cv.resize(base.astype('f'), (2*w,2*h), interpolation=cv.INTER_CUBIC)
    reconstructed = total / np.maximum(mass, .001)
    high = gray(hi)
    delta = .72*reconstructed + .28*chosen - (high-lowpass(high, 2.4))
    delta = np.clip(delta, -12, 12) * support
    hi += (.78*delta - .38*lowpass(delta, 1.2)*support)[:, :, None]
    if len(residuals) >= 3:
        gain = color_field(residuals)
        # No high-frequency modulation of the colour field at sample gaps.
        fade = lowpass(support.astype("f"), 6)
        if covered is not None:
            fade *= cv.resize(np.float32(covered > 0), (2*w, 2*h),
                              interpolation=cv.INTER_NEAREST)
        hi *= np.exp(cv.resize(gain, (2*w, 2*h))*fade[:, :, None])
        report["rgb_cells"] = int(np.any(gain != 0, axis=2).sum())
    report["reconstructed"] = int(support.sum())
    counts = np.bincount(winner[support], minlength=len(names)+1)
    report["winners"] = dict(zip(names, counts[1:].tolist()))
    return np.clip(np.rint(hi), 0, 255).astype('uint8'), report


def residual(photo, model, valid, matrix, size):
    """Measure low-frequency log RGB error inside a single visible face."""
    w, h = size
    grid = (max(4, w//20), max(4, h//20))
    m = np.diag([grid[0]/w, grid[1]/h, 1]) @ matrix
    a, b = [cv.GaussianBlur(x, (7,7), 1.4).astype('f') for x in (photo, model)]
    d = np.log((a+12)/(b+12))
    ok = (valid > 0) & (a.max(2)<250) & (b.min(2)>15) & (abs(d).max(2)<.38)
    field = cv.warpPerspective(d, m, grid)
    field[cv.warpPerspective(np.float32(ok), m, grid)<.999] = np.nan
    return field


def color_field(fields):
    data = np.ma.masked_invalid(np.stack(fields))
    med = np.ma.median(data, axis=0).filled(0)
    dev = np.ma.median(abs(data-med), axis=0).filled(1)
    confidence = (data.count(0)>=3)*np.exp(-(dev/.1)**2)
    smooth = lowpass(np.float32(med*confidence), 1.6)/(lowpass(np.float32(confidence), 1.6)+.1)
    return np.clip(.7*smooth, -.12, .12)
