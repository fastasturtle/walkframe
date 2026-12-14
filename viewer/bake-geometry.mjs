// Export the exact indexed triangles and vertex order used by the viewer.
import * as T from "three";
import { pathToFileURL } from "node:url";
import { readFileSync, writeFileSync } from "node:fs";
import { geometry } from "./scene.js";

export function transfer(spec, folder, make = geometry) {
  const vertices = [],
    normals = [],
    faces = [],
    colors = [],
    ranges = [];
  for (const o of spec.objects) {
    const m = new T.Object3D();
    m.position.fromArray(o.position ?? [0, 0, 0]);
    m.rotation.set(...(o.rotation ?? [0, 0, 0]), "YXZ");
    m.scale.fromArray(o.scale ?? [1, 1, 1]);
    m.updateMatrix();
    if (m.matrix.determinant() <= 0)
      throw Error("Expected positive scale: " + o.id);
    const g = make(o).applyMatrix4(m.matrix);
    const attr = g.attributes.position,
      offset = vertices.length / 3;
    const color = new T.Color(o.color ?? "#ffffff");
    if (o.bounceColor) color.multiply(new T.Color().fromArray(o.bounceColor));
    const unlit = o.unlit ?? (o.kind === "panel" && !!o.texture && !o.surface);
    ranges.push({ id: o.id, offset, count: attr.count, unlit });
    for (let i = 0; i < attr.count; i++) {
      vertices.push(attr.getX(i), attr.getY(i), attr.getZ(i));
      const normal = g.attributes.normal;
      normals.push(normal.getX(i), normal.getY(i), normal.getZ(i));
      colors.push(color.r, color.g, color.b);
    }
    const n = g.index ? g.index.count : attr.count;
    for (let i = 0; i < n; i++)
      faces.push(offset + (g.index ? g.index.getX(i) : i));
  }
  writeFileSync(folder + "/positions.bin", new Float32Array(vertices));
  writeFileSync(folder + "/normals.bin", new Float32Array(normals));
  writeFileSync(folder + "/faces.bin", new Uint32Array(faces));
  writeFileSync(folder + "/colors.bin", new Float32Array(colors));
  writeFileSync(folder + "/ranges.json", JSON.stringify(ranges));
}

if (
  process.argv[1] &&
  import.meta.url === pathToFileURL(process.argv[1]).href
) {
  transfer(JSON.parse(readFileSync(process.argv[2], "utf8")), process.argv[3]);
}
