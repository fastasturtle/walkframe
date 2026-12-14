import test from "node:test";
import assert from "node:assert/strict";
import { advance, canStand, direction } from "../viewer/navigation.js";
const layout = {
  bounds: [-3, -3, 3, 3],
  obstacles: [[-1, -1, 1, -0.98]],
  radius: 0.15,
};
test("move relative to view and normalize diagonals", () => {
  assert.deepEqual(direction(0, 1, 0, 1), [0, -1]);
  const [x, z] = direction(Math.PI / 2, 1, 0, 1);
  assert.ok(Math.abs(x - 1) < 1e-8 && Math.abs(z) < 1e-8);
  assert.ok(Math.abs(Math.hypot(...direction(0, 1, 1, 4)) - 4) < 1e-7);
});
test("slide along a thin wall without tunneling, then around its end", () => {
  let p = { x: 0, z: 0 };
  advance(p, 0.8, -2, layout);
  assert.ok(p.x > 0.79 && p.z > -0.98 && canStand(p.x, p.z, layout));
  advance(p, 1, 0, layout);
  advance(p, 0, -1.7, layout);
  assert.ok(p.z < -2 && canStand(p.x, p.z, layout));
});
test("preserve camera clearance from room bounds", () => {
  let p = { x: 0, z: 1 };
  advance(p, 15, 12, layout);
  assert.ok(p.x <= 2.85 && p.z <= 2.85 && canStand(p.x, p.z, layout));
});
