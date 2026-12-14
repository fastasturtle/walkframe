import * as T from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

// Add new primitive types here. Use the same geometry in the viewer, mask pass and GLB.
export function geometry(o) {
  switch (o.kind) {
    case "box":
      return o.radius
        ? new RoundedBoxGeometry(...o.size, 3, o.radius)
        : new T.BoxGeometry(...o.size);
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
      (o.unlit ?? (o.kind === "panel" && !!map))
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
