import * as T from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

function subdivisions(o, length) {
  if (o.bakeStep === undefined) return 1;
  if (!Number.isFinite(o.bakeStep) || o.bakeStep <= 0)
    throw Error("Invalid bakeStep");
  return Math.min(256, Math.max(1, Math.ceil(length / o.bakeStep)));
}

// Keep broad faces sampled right up to a rounded edge. The native rounded
// primitive has a single long quad in the middle, too sparse for baked light.
function sampledBox(o) {
  const size = o.size,
    radius = Math.min(o.radius, ...size.map((x) => x / 2));
  const inside = new T.Vector3(...size).multiplyScalar(0.5).subScalar(radius);
  const lower = inside.clone().negate();
  const segments = size.map((x) => subdivisions(o, x - 2 * radius) + 6);
  const box = new T.BoxGeometry(...size, ...segments);
  const { position, normal, uv } = box.attributes;
  for (let i = 0; i < position.count; i++) {
    const p = new T.Vector3().fromBufferAttribute(position, i);
    const face = new T.Vector3().fromBufferAttribute(normal, i);
    for (let k = 0; k < 3; k++) {
      const n = segments[k],
        dim = size[k],
        u = p.getComponent(k) / dim + 0.5;
      const j = Math.round(u * n),
        r = radius / dim;
      const t =
        j < 3
          ? (r * j) / 3
          : j > n - 3
            ? 1 - (r * (n - j)) / 3
            : r + ((1 - 2 * r) * (j - 3)) / (n - 6);
      p.setComponent(k, (t - 0.5) * dim);
    }
    const center = p.clone().clamp(lower, inside);
    const dir = p.clone().sub(center).normalize();
    p.copy(center).addScaledVector(dir, radius);
    position.setXYZ(i, p.x, p.y, p.z);
    normal.setXYZ(i, dir.x, dir.y, dir.z);
    const u = face.x
      ? (-face.x * p.z) / size[2]
      : ((face.z || 1) * p.x) / size[0];
    const v = face.y ? (-face.y * p.z) / size[2] : p.y / size[1];
    uv.setXY(i, u + 0.5, v + 0.5);
  }
  return box;
}

// Add new primitive types here. Use the same geometry in the viewer, mask pass and GLB.
export function geometry(o) {
  switch (o.kind) {
    case "box":
      if (o.radius && o.bakeStep !== undefined) return sampledBox(o);
      return o.radius
        ? new RoundedBoxGeometry(...o.size, 3, o.radius)
        : new T.BoxGeometry(
            ...o.size,
            ...o.size.map((v) => subdivisions(o, v)),
          );
    case "cylinder":
      return new T.CylinderGeometry(
        o.radius,
        o.bottom ?? o.radius,
        o.height,
        40,
      );
    case "sphere":
      return new T.SphereGeometry(o.radius, 32, 24);
    case "tube":
      return new T.TubeGeometry(
        new T.CatmullRomCurve3(o.path.map((v) => new T.Vector3(...v))),
        36,
        o.radius,
        10,
        false,
      );
    case "mesh": {
      // Agent-authored indexed geometry, also used for ownership masks and export.
      const { vertices, triangles, uv, normals } = o;
      const valid = (rows, size, accepts) =>
        Array.isArray(rows) &&
        rows.length &&
        rows.every(
          (r) => Array.isArray(r) && r.length === size && r.every(accepts),
        );
      const finite = (x) =>
        Number.isFinite(x) && Number.isFinite(Math.fround(x));
      if (
        !valid(vertices, 3, finite) ||
        !valid(
          triangles,
          3,
          (i) => Number.isInteger(i) && i >= 0 && i < vertices.length,
        ) ||
        triangles.some((t) => new Set(t).size !== 3)
      ) {
        throw Error("Invalid mesh vertices or triangles for " + o.id);
      }
      const geo = new T.BufferGeometry();
      geo.setAttribute(
        "position",
        new T.Float32BufferAttribute(vertices.flat(), 3),
      );
      geo.setIndex(triangles.flat());
      for (const [name, rows, size] of [
        ["uv", uv, 2],
        ["normal", normals, 3],
      ]) {
        if (rows === undefined) continue;
        if (!valid(rows, size, finite) || rows.length !== vertices.length)
          throw Error("Invalid mesh " + name + " for " + o.id);
        geo.setAttribute(name, new T.Float32BufferAttribute(rows.flat(), size));
      }
      if (!normals) geo.computeVertexNormals();
      else geo.normalizeNormals();
      return geo;
    }
    case "panel": {
      if (o.bakeStep !== undefined) {
        const [a, b, c, d] = o.corners.map((p) => new T.Vector3(...p));
        const geo = new T.PlaneGeometry(
          1,
          1,
          subdivisions(o, a.distanceTo(b)),
          subdivisions(o, a.distanceTo(c)),
        );
        const { position, uv } = geo.attributes;
        for (let i = 0; i < position.count; i++) {
          const x = uv.getX(i),
            y = uv.getY(i);
          const p = c.clone().lerp(d, x).lerp(a.clone().lerp(b, x), y);
          position.setXYZ(i, p.x, p.y, p.z);
        }
        geo.computeVertexNormals();
        return geo;
      }
      const geo = new T.BufferGeometry();
      geo.setAttribute(
        "position",
        new T.Float32BufferAttribute(o.corners.flat(), 3),
      );
      geo.setAttribute(
        "uv",
        new T.Float32BufferAttribute([0, 1, 1, 1, 0, 0, 1, 0], 2),
      );
      geo.setIndex([0, 2, 1, 1, 2, 3]);
      geo.computeVertexNormals();
      return geo;
    }
    default:
      throw Error("Unknown geometry " + o.kind);
  }
}

export function createScene(spec, textures) {
  const root = new T.Group();
  root.name = spec.title || "Walkframe";
  const names = new Set();
  for (const [index, o] of spec.objects.entries()) {
    if (!o.id || names.has(o.id))
      throw Error("Missing or duplicate object ID " + o.id);
    names.add(o.id);
    const map = textures[o.id] || null;
    if (map && o.kind === "mesh" && !o.uv)
      throw Error("Textured mesh needs UVs for " + o.id);
    const opt = { color: o.color ?? "#ffffff", map, side: T.DoubleSide };
    const material =
      (o.unlit ?? (o.kind === "panel" && !!map && !o.surface && !o.delight))
        ? new T.MeshBasicMaterial(opt)
        : new T.MeshStandardMaterial({
            ...opt,
            roughness: o.roughness ?? 0.76,
            metalness: o.metalness ?? 0,
          });
    const mesh = new T.Mesh(geometry(o), material);
    mesh.name = o.id;
    mesh.position.fromArray(o.position ?? [0, 0, 0]);
    mesh.rotation.set(...(o.rotation ?? [0, 0, 0]), "YXZ");
    mesh.scale.fromArray(o.scale ?? [1, 1, 1]);
    mesh.userData = {
      index: index + 1,
      group: o.group ?? o.id,
      roof: !!o.roof,
    };
    mesh.castShadow = o.shadow !== false && !o.roof;
    mesh.receiveShadow = true;
    root.add(mesh);
  }
  root.updateMatrixWorld(true);
  return root;
}

export function inventory(root) {
  return root.children.map((m) => {
    const b = new T.Box3().setFromObject(m, true);
    return {
      id: m.name,
      index: m.userData.index,
      group: m.userData.group,
      bounds: [b.min.toArray(), b.max.toArray()],
    };
  });
}

export function setView(camera, v) {
  const m = v.R.flat();
  camera.position.fromArray(v.position);
  camera.rotation.setFromRotationMatrix(
    new T.Matrix4().set(
      m[0],
      -m[3],
      -m[6],
      0,
      m[1],
      -m[4],
      -m[7],
      0,
      m[2],
      -m[5],
      -m[8],
      0,
      0,
      0,
      0,
      1,
    ),
  );
  camera.fov = (2 * Math.atan(v.h / (2 * v.f)) * 180) / Math.PI;
  camera.aspect = v.w / v.h;
  camera.updateProjectionMatrix();
  camera.updateMatrixWorld();
}
