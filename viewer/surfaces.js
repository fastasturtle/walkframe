import * as T from "three";

// Small-scale relief is separate from photographed colour. Red stores
// height, green stores roughness. Both channels are linear, including in GLB.
const profiles = {
  wood: [0.55, 0.0007],
  fabric: [0.96, 0.0016],
  metal: [0.42, 0.00025],
  paint: [0.85, 0.00065],
};
function generate(kind, seed) {
  const N = 256,
    data = new Uint8Array(N * N * 4);
  let state = seed | 0;
  function noise() {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return state / 4294967296 - 0.5;
  }
  const lines = Array.from({ length: N }, noise);
  const sine = (x) => Math.sin((2 * Math.PI * x) / N);
  for (let j = 0; j < N; j++) {
    for (let i = 0; i < N; i++) {
      const n = noise();
      let v = n * 0.6;
      if (kind === "wood")
        v =
          0.21 * sine(30 * i + 58 * sine(j) + 17 * sine(3 * j + i)) +
          0.24 * lines[i] +
          0.19 * n;
      if (kind === "fabric")
        v = 0.21 * (sine(32 * i) + sine(32 * j)) + 0.14 * n;
      if (kind === "metal") v = 0.72 * lines[j] + 0.2 * n;
      const p = 4 * (j * N + i);
      data[p] = Math.round(127 + v * 246);
      data[p + 1] = Math.round(220 - v * 65);
      data[p + 2] = data[p + 3] = 255;
    }
  }
  const tex = new T.DataTexture(data, N, N, T.RGBAFormat);
  tex.wrapS = tex.wrapT = T.RepeatWrapping;
  tex.generateMipmaps = true;
  tex.minFilter = T.LinearMipmapLinearFilter;
  tex.magFilter = T.LinearFilter;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export function applySurfaces(spec, root) {
  const cache = new Map();
  for (const [i, o] of spec.objects.entries()) {
    if (!o.surface) continue;
    const mesh = root.children[i],
      mat = mesh.material;
    const { kind, repeat = [1, 1], seed = 1, relief } = o.surface;
    if (
      !Object.hasOwn(profiles, kind) ||
      !mesh.geometry.attributes.uv ||
      !mat.isMeshStandardMaterial ||
      !Array.isArray(repeat) ||
      repeat.length !== 2 ||
      !repeat.every((x) => Number.isFinite(x) && x > 0) ||
      (relief !== undefined && (!Number.isFinite(relief) || relief < 0))
    )
      throw Error("Invalid physical surface, UVs or lighting on " + o.id);
    // Keep the original albedo UVs intact. Texture transforms survive GLB export.
    const key = JSON.stringify([kind, seed, repeat]);
    if (!cache.has(key)) {
      const texture = generate(kind, seed);
      texture.repeat.fromArray(repeat);
      texture.name = kind + "-surface";
      cache.set(key, texture);
    }
    const [roughness, depth] = profiles[kind];
    mat.roughness = o.roughness ?? roughness;
    mat.metalness = o.metalness ?? (kind === "metal" ? 0.72 : 0);
    mat.bumpMap = mat.roughnessMap = mat.metalnessMap = cache.get(key);
    mat.bumpScale = (relief ?? depth) / (spec.metersPerUnit ?? 1);
  }
}

// The scene digest protects ordering. Check total length to reject truncated data.
export function applyIrradiance(root, encoded) {
  const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
  let offset = 0;
  for (const mesh of root.children) {
    const n = mesh.geometry.attributes.position.count * 3;
    if (offset + n > bytes.length) throw Error("Short light bake");
    const color = new Float32Array(n);
    for (let j = 0; j < n; j++) color[j] = (bytes[offset++] / 255) ** 2;
    mesh.geometry.setAttribute("color", new T.BufferAttribute(color, 3));
    if (!mesh.material.vertexColors) mesh.material.needsUpdate = true;
    mesh.material.vertexColors = true;
  }
  if (offset !== bytes.length) throw Error("Stale light bake");
}
