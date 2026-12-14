import * as T from "three";
import { setView } from "./scene.js";

export function cameraTrack(track, near = 0.02, far = 100) {
  const camera = new T.PerspectiveCamera(60, 1, near, far);
  const rows = track.poses.map((v) => {
    setView(camera, v);
    return { ...v, p: camera.position.clone(), q: camera.quaternion.clone() };
  });
  if (
    !rows.length ||
    rows.some(
      (r, i) =>
        !Number.isFinite(r.t) || r.f <= 0 || (i && rows[i - 1].t >= r.t),
    )
  )
    throw Error("Invalid camera timeline");
  const anchors = rows.filter((r) => !r.source || r.source === "registered");
  function at(t, offset = 0) {
    let lo = 0,
      hi = rows.length - 1;
    while (lo + 1 < hi) {
      const mid = (lo + hi) >> 1;
      if (rows[mid].t <= t) lo = mid;
      else hi = mid;
    }
    const a = rows[lo],
      b = rows[hi],
      u = b.t === a.t ? 0 : T.MathUtils.clamp((t - a.t) / (b.t - a.t), 0, 1);
    const r = u < 0.5 ? a : b;
    const missing = a.shot !== b.shot || b.t - a.t > (track.maxGap ?? 0.6);
    // Never invent a pan across a cut or a long gap.
    if (missing && Math.abs(r.t - t) > 1e-4) return null;
    const s = missing ? (r === a ? 0 : 1) : u;
    camera.position.lerpVectors(a.p, b.p, s);
    camera.quaternion.slerpQuaternions(a.q, b.q, s);
    const lerp = (x, y) => T.MathUtils.lerp(x, y, s);
    const f = lerp(a.f, b.f);
    camera.aspect = r.w / r.h;
    camera.fov = T.MathUtils.clamp(
      T.MathUtils.radToDeg(2 * Math.atan(r.h / (2 * f))) + offset,
      5,
      165,
    );
    camera.updateProjectionMatrix();
    camera.projectionMatrix.elements[8] =
      1 - (2 * lerp(a.cx ?? r.w / 2, b.cx ?? r.w / 2)) / r.w;
    camera.projectionMatrix.elements[9] =
      (2 * lerp(a.cy ?? r.h / 2, b.cy ?? r.h / 2)) / r.h - 1;
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
    camera.updateMatrixWorld(true);
    return {
      camera,
      near: r,
      time: lerp(a.time ?? a.t, b.time ?? b.t),
      source:
        Math.abs(r.t - t) < 1e-4 ? (r.source ?? "registered") : "interpolated",
    };
  }
  return { at, rows, anchors };
}
