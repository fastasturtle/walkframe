import test from "node:test";
import assert from "node:assert/strict";
import { createScene, geometry } from "../viewer/scene.js";
import { applyIrradiance, applySurfaces } from "../viewer/surfaces.js";
import { lightingControls } from "../viewer/calibration.js";
import * as T from "three";

test("physical detail is repeatable and shares packed maps", () => {
  const spec = {
    objects: ["a", "b"].map((id) => ({
      id,
      kind: "box",
      size: [1, 1, 1],
      surface: { kind: "wood", repeat: [4, 3] },
    })),
  };
  const root = createScene(spec, {});
  applySurfaces(spec, root);
  const [a, b] = root.children.map((o) => o.material);
  assert.equal(a.bumpMap, b.bumpMap);
  assert.equal(a.bumpMap, a.roughnessMap);
  assert.deepEqual(a.bumpMap.repeat.toArray(), [4, 3]);
  assert.ok(a.bumpMap.image.data.some((v, i) => i % 4 === 0 && v < 100));
  assert.throws(() => applyIrradiance(root, "AA=="), /Short/);
  const n = root.children.reduce(
    (sum, m) => sum + m.geometry.attributes.position.count,
    0,
  );
  applyIrradiance(root, Buffer.alloc(n * 3, 128).toString("base64"));
  assert.ok(
    Math.abs(root.children[0].geometry.attributes.color.getX(0) - 0.252) <
      0.001,
  );
});
test("sampled faces preserve extents and normals", () => {
  for (const radius of [0, 0.03]) {
    const g = geometry({
      kind: "box",
      size: [1, 0.5, 0.75],
      radius,
      bakeStep: 0.04,
    });
    g.computeBoundingBox();
    assert.ok(g.attributes.position.count > 1000);
    assert.deepEqual(g.boundingBox.max.toArray(), [0.5, 0.25, 0.375]);
    assert.ok(g.attributes.normal.array.every(Number.isFinite));
  }
  const g = geometry({
    kind: "panel",
    corners: [
      [0, 1, 0],
      [1, 1, 0],
      [0, 0, 0],
      [1, 0, 0],
    ],
    bakeStep: 0.1,
  });
  assert.equal(g.attributes.position.count, 121);
  assert.equal(g.attributes.normal.getZ(0), 1);
});
test("gains are absolute, not compounded", () => {
  const scene = new T.Scene(),
    l = new T.HemisphereLight(0xffffff, 0xffffff, 1);
  scene.add(l);
  const api = lightingControls({}, new T.Group(), scene);
  api.set([[0.4, 0.4, 0.4]]);
  api.set([[0.6, 0.6, 0.6]]);
  assert.equal(l.color.r, 0.6);
  assert.equal(l.groundColor.b, 0.6);
});
