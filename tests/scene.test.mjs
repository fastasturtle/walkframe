import test from "node:test";
import assert from "node:assert/strict";
import * as T from "three";
import { createScene, inventory, setView } from "../viewer/scene.js";

test("reject ambiguous ownership", () => {
  const box = { kind: "box", size: [1, 1, 1], id: "one" };
  assert.throws(
    () => createScene({ objects: [box, box] }, {}),
    /Duplicate|duplicate/,
  );
});
test("world projection matches computer vision camera convention", () => {
  const cam = new T.PerspectiveCamera();
  setView(cam, {
    position: [1, 0, 0],
    R: [
      [-1, 0, 0],
      [0, -1, 0],
      [0, 0, 1],
    ],
    w: 800,
    h: 600,
    f: 500,
  });
  const p = new T.Vector3(1.1, 0.2, 2).project(cam);
  assert.ok(Math.abs((p.x + 1) * 400 - 375) < 1e-5);
  assert.ok(Math.abs((1 - p.y) * 300 - 250) < 1e-5);
});
test("panel ownership and bounds", () => {
  const root = createScene(
    {
      objects: [
        {
          id: "door",
          kind: "panel",
          corners: [
            [0, 2, 0],
            [1, 2, 0],
            [0, 0, 0],
            [1, 0, 0],
          ],
        },
      ],
    },
    {},
  );
  assert.deepEqual(inventory(root)[0].bounds, [
    [0, 0, 0],
    [1, 2, 0],
  ]);
});

test("custom surfaces keep instance ownership and reject broken faces", () => {
  const part = {
    id: "shell",
    group: "unit-1",
    kind: "mesh",
    vertices: [
      [0, 0, 0],
      [1, 0, 0],
      [0, 2, 0],
      [1, 2, 0.4],
    ],
    triangles: [
      [0, 1, 2],
      [1, 3, 2],
    ],
  };
  const make = (extra) => createScene({ objects: [{ ...part, ...extra }] }, {});
  const result = make({ position: [1, 0, 0] });
  assert.equal(inventory(result)[0].group, "unit-1");
  assert.equal(inventory(result)[0].bounds[1][0], 2);
  assert.equal(result.children[0].geometry.attributes.normal.count, 4);
  assert.equal(
    make({
      uv: [
        [0, 0],
        [1, 0],
        [0, 1],
        [1, 1],
      ],
    }).children[0].geometry.attributes.uv.count,
    4,
  );
  for (const bad of [
    { triangles: [[0, 1, 4]] },
    { vertices: [[0, 0, Infinity]] },
    { uv: [[0, 1]] },
    { normals: [[0, 0, 1]] },
  ]) {
    assert.throws(() => make(bad), /Invalid mesh/);
  }
  assert.throws(
    () => createScene({ objects: [part] }, { shell: new T.Texture() }),
    /UVs/,
  );
});
