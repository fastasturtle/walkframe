import test from "node:test";
import assert from "node:assert/strict";
import * as T from "three";
import { cameraTrack } from "../viewer/trajectory.js";
const a = {
  t: 0,
  position: [0, 0, 0],
  R: [
    [1, 0, 0],
    [0, -1, 0],
    [0, 0, -1],
  ],
  f: 500,
  w: 800,
  h: 600,
};
const b = {
  ...a,
  t: 0.4,
  position: [1, 0, 0],
  R: [
    [0, 0, 1],
    [0, -1, 0],
    [1, 0, 0],
  ],
};
test("frame interpolation preserves calibrated pose and focal length", () => {
  const path = cameraTrack({ poses: [a, b] });
  const mid = path.at(0.2);
  assert.equal(mid.source, "interpolated");
  assert.equal(mid.camera.position.x, 0.5);
  const d = mid.camera.getWorldDirection(new T.Vector3());
  assert.ok(Math.abs(d.x - Math.SQRT1_2) < 0.00001);
  assert.ok(Math.abs(mid.camera.fov - 61.927513) < 0.0001);
  assert.equal(path.at(0.4).source, "registered");
  assert.equal(path.at(0.4).camera.position.x, 1);
});
test("no path across a cut or registration hole", () => {
  for (const end of [
    { ...b, t: 2 },
    { ...b, shot: 2 },
  ]) {
    const path = cameraTrack({ poses: [a, end] });
    assert.equal(path.at(0.15), null);
    assert.equal(path.at(end.t).source, "registered");
  }
});
test("tracked poses are for playback and do not become review anchors", () => {
  const path = cameraTrack({
    poses: [a, { ...a, t: 0.2, source: "tracked" }, b],
  });
  assert.equal(path.anchors.length, 2);
  assert.equal(path.at(0.2).source, "tracked");
  assert.throws(() => cameraTrack({ poses: [a, a] }), /timeline/);
});
