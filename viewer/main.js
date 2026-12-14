import { applySurfaces } from "./surfaces.js";
import { lightingControls } from "./calibration.js";
import { illustrate } from "./illustrate.js";
import { installFlight } from "./flight.js";
import { advance, canStand, direction, motionInput } from "./navigation.js";
import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { createScene, inventory, setView } from "./scene.js";

const $ = (id) => document.getElementById(id);
const { spec, textures, cloud, poses, refs, geometryDigest, tracks } =
  JSON.parse($("data").textContent);
const renderer = new T.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(2, devicePixelRatio));
renderer.setSize(innerWidth, innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFSoftShadowMap;
document.body.prepend(renderer.domElement);
const canvas = renderer.domElement;
const scene = new T.Scene(),
  camera = new T.PerspectiveCamera(68, innerWidth / innerHeight, 0.015, 500);
scene.background = new T.Color("#142026");
const controls = new OrbitControls(camera, canvas);
controls.enabled = false;
const loader = new T.TextureLoader();
const maps = {};
const decoded = Object.entries(textures).map(async ([id, url]) => {
  const t = await loader.loadAsync(url);
  t.colorSpace = T.SRGBColorSpace;
  t.anisotropy = 8;
  t.name = id;
  maps[id] = t;
});
let root,
  points,
  mode = "walk",
  walkFov = 68,
  yaw = 0,
  pitch = 0,
  grab,
  measure = false,
  a,
  b,
  ref = 0,
  version = 0;
let bounds, center, radius, pointCenter, pointRadius;
const aim = new T.Vector3(),
  caster = new T.Raycaster(),
  marks = new T.Group();
const spawn = spec.roam ?? spec.stops?.[0];
const input = motionInput($("controls"));
const viewpoints = new Map();
let layout;

scene.add(marks);
function line(vertices, color, parent) {
  const obj = new T.Line(
    new T.BufferGeometry().setFromPoints(vertices),
    new T.LineBasicMaterial({ color }),
  );
  parent.add(obj);
  return obj;
}
function makeCloud() {
  const g = new T.BufferGeometry(),
    pos = [],
    col = [];
  for (const [x, y, z, r, g, b] of cloud) {
    pos.push(x, y, z);
    col.push(
      ...new T.Color()
        .setRGB(r / 255, g / 255, b / 255, T.SRGBColorSpace)
        .toArray(),
    );
  }
  g.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new T.Float32BufferAttribute(col, 3));
  points = new T.Group();
  scene.add(points);
  points.add(
    new T.Points(
      g,
      new T.PointsMaterial({
        vertexColors: true,
        size: spec.pointSize ?? 0.022,
      }),
    ),
  );
  const clips = new Set(poses.map((p) => p.clip));
  for (const clip of clips) {
    line(
      poses
        .filter((p) => p.clip === clip)
        .map((p) => new T.Vector3(...p.position)),
      [0xcffa75, 0x66ccff, 0xffac66][clip % 3],
      points,
    );
  }
  const vs = cloud
    .map((p) => p.slice(0, 3))
    .concat(poses.map((p) => p.position));
  if (vs.length) {
    const axes = [0, 1, 2].map((j) =>
      vs.map((p) => p[j]).sort((a, b) => a - b),
    );
    const box = new T.Box3(
      ...[0.015, 0.985].map(
        (t) => new T.Vector3(...axes.map((a) => a[Math.floor(t * a.length)])),
      ),
    );
    pointCenter = box.getCenter(new T.Vector3());
    pointRadius = Math.max(0.5, box.getSize(new T.Vector3()).length());
  }
}
function illuminate() {
  const hemi = new T.HemisphereLight("#fff8e9", "#d5dbe4", spec.ambient ?? 1.8);
  scene.add(hemi);
  const sun = new T.DirectionalLight("#fff6de", spec.key ?? 1);
  sun.position
    .copy(center)
    .add(new T.Vector3(0.2, 0.8, 0.42).multiplyScalar(radius));
  sun.target.position.copy(center);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1536, 1536);
  Object.assign(sun.shadow.camera, {
    left: -radius,
    right: radius,
    bottom: -radius,
    top: radius,
    near: 0.01,
    far: radius * 3,
  });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.normalBias = 0.001 * radius;
  scene.add(sun, sun.target);
  for (const l of spec.lights || []) {
    const o = new T.PointLight(
      l.color ?? "#ffeed7",
      l.intensity ?? 3,
      l.distance ?? 5,
      1.8,
    );
    o.position.fromArray(l.position);
    scene.add(o);
  }
}
function clear() {
  a = b = null;
  for (const node of [...marks.children]) {
    node.geometry.dispose();
    node.material.dispose();
    marks.remove(node);
  }
  $("tip").hidden = !measure;
  $("tip").textContent = "Select two surfaces";
}
function toggleMeasure(on = !measure) {
  measure = on;
  clear();
  $("measure").setAttribute("aria-pressed", String(on));
}
function plan() {
  const svg = $("map").firstElementChild;
  svg.replaceChildren();
  $("map").hidden = mode !== "walk" || !layout.bounds;
  if ($("map").hidden) return;
  const [x0, z0, x1, z1] = layout.bounds,
    scale = 112 / Math.max(x1 - x0, z1 - z0);
  const X = (x) => 64 + (x - (x0 + x1) / 2) * scale,
    Z = (z) => 64 + (z - (z0 + z1) / 2) * scale;
  function add(tag, attrs) {
    const el = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
    return el;
  }
  function rect([x, z, u, v], fill) {
    add("rect", {
      x: X(x),
      y: Z(z),
      width: (u - x) * scale,
      height: (v - z) * scale,
      rx: 1,
      fill,
    });
  }
  rect(layout.bounds, "#3b474f");
  for (const obstacle of layout.obstacles) rect(obstacle, "#859399");
  const here = add("g", {});
  const cone = add("path", {
    d: "M0 0 L-11 -18 Q0 -23 11 -18 Z",
    fill: "#cffa7570",
  });
  here.append(cone, add("circle", { r: 4.7, fill: "#cffa75" }));
  mark = () =>
    here.setAttribute(
      "transform",
      "translate(" +
        X(aim.x) +
        " " +
        Z(aim.z) +
        ") rotate(" +
        (yaw * 180) / Math.PI +
        ")",
    );
  mark();
}
let mark = () => {};
function resetWalk() {
  aim.fromArray(spawn.position);
  yaw = spawn.yaw ?? 0;
  pitch = spawn.pitch ?? -0.1;
  walkFov = spawn.fov ?? 68;
}
function select(m, reset = false) {
  if ($(m).disabled) return;
  input.release();
  grab = null;
  if (controls.enabled && !reset)
    viewpoints.set(mode, {
      pos: camera.position.clone(),
      target: controls.target.clone(),
    });
  mode = m;
  version++;
  toggleMeasure(false);
  points.visible = m === "cloud";
  root.visible = !points.visible;
  for (const o of root.children) o.visible = m === "walk" || !o.userData.roof;
  for (const k of ["walk", "orbit", "cloud"])
    $(k).setAttribute("aria-pressed", String(k === m));
  $("measure").disabled = points.visible;
  controls.enabled = m !== "walk";
  if (m === "walk") {
    if (reset) resetWalk();
    camera.position.copy(aim);
    camera.fov = walkFov;
    $("caption").textContent = "Move · Height";
  } else {
    const c = points.visible ? pointCenter : center,
      r = points.visible ? pointRadius : radius;
    const saved = !reset && viewpoints.get(m);
    controls.target.copy(saved ? saved.target : c);
    camera.fov = 48;
    if (saved) camera.position.copy(saved.pos);
    else
      camera.position
        .copy(c)
        .add(
          new T.Vector3(0.64, 0.86, 1)
            .normalize()
            .multiplyScalar((r * 1.35) / Math.min(1, camera.aspect)),
        );
    controls.minDistance = r * 0.01;
    controls.maxDistance = r * 6;
    controls.update();
    $("caption").textContent = "Move pivot · Height";
  }
  camera.updateProjectionMatrix();
  plan();
}
function move(dt) {
  const { forward, right, turn, lift, fast } = input.read();
  const pan = mode !== "walk";
  $("focusMark").classList.toggle(
    "active",
    pan && !measure && !!(grab || forward || right || lift),
  );
  if (!forward && !right && !turn && !lift) return;
  const distance =
    dt *
    (fast ? 2 : 1) *
    (pan ? camera.position.distanceTo(controls.target) * 0.38 : layout.speed);
  if (!pan) {
    yaw += turn * dt * 1.72;
    const [dx, dz] = direction(yaw, forward, right, distance);
    advance(aim, dx, dz, layout);
    aim.y = T.MathUtils.clamp(aim.y + lift * distance * 0.6, ...layout.height);
    return;
  }
  const offset = camera.position.clone().sub(controls.target);
  offset.applyAxisAngle(new T.Vector3(0, 1, 0), -turn * dt * 1.72);
  const [dx, dz] = direction(
    Math.atan2(-offset.x, offset.z),
    forward,
    right,
    distance,
  );
  controls.target.add(new T.Vector3(dx, lift * distance * 0.6, dz));
  camera.position.copy(controls.target).add(offset);
  controls.update();
}
function click(e) {
  caster.setFromCamera(
    {
      x: (e.clientX / innerWidth) * 2 - 1,
      y: 1 - (e.clientY / innerHeight) * 2,
    },
    camera,
  );
  const point = caster
    .intersectObjects(root.children, false)
    .find((hit) => hit.object.visible)?.point;
  if (!point) return;
  if (b) clear();
  if (!a) {
    a = point;
    $("tip").textContent = "Select the endpoint";
  } else {
    b = point;
    line([a, b], 0xcffa75, marks);
    const d = a.distanceTo(b);
    $("tip").textContent = spec.metersPerUnit
      ? "≈ " + (d * spec.metersPerUnit).toFixed(2) + " m"
      : d.toFixed(3) + " scene units";
  }
  const dot = new T.Mesh(
    new T.SphereGeometry(radius * 0.0026),
    new T.MeshBasicMaterial({ color: 0xcffa75 }),
  );
  dot.position.copy(point);
  marks.add(dot);
}
canvas.onpointerdown = (e) => {
  grab = { id: e.pointerId, x: e.clientX, y: e.clientY, dy: pitch, dx: yaw };
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove = (e) => {
  if (!grab || e.pointerId !== grab.id || mode !== "walk") return;
  yaw = grab.dx - (e.clientX - grab.x) * 0.0045;
  pitch = T.MathUtils.clamp(
    grab.dy + (e.clientY - grab.y) * 0.0045,
    -1.49,
    1.49,
  );
};
canvas.onpointerup = (e) => {
  if (grab && measure && Math.hypot(e.clientX - grab.x, e.clientY - grab.y) < 5)
    click(e);
  grab = null;
};
canvas.onpointercancel = () => (grab = null);
canvas.addEventListener("wheel", (e) => {
  if (mode === "walk") {
    walkFov = camera.fov = T.MathUtils.clamp(
      camera.fov + e.deltaY * 0.06,
      30,
      102,
    );
    camera.updateProjectionMatrix();
  }
});
function slide() {
  $("source").style.clipPath = "inset(0 " + (100 - $("slide").value) + "% 0 0)";
  $("divider").style.left = $("slide").value + "%";
}
let effects;
function imageFromView(view, mask = false, appearance = false) {
  const cam = new T.PerspectiveCamera(60, 1, camera.near, camera.far);
  setView(cam, view);
  const out = new T.WebGLRenderTarget(view.w, view.h, {
    samples: mask ? 0 : 4,
  });
  const old = renderer.getRenderTarget(),
    bg = scene.background,
    was = root.visible;
  const states = root.children.map((m) => [m.visible, m.material]);
  const flags = [points.visible, marks.visible];
  const prevShadow = renderer.shadowMap.enabled;
  try {
    root.visible = true;
    points.visible = marks.visible = false;
    for (const m of root.children) {
      m.visible = true;
      if (mask) {
        m.material = new T.ShaderMaterial({
          side: T.DoubleSide,
          vertexShader:
            "void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
          fragmentShader:
            "uniform vec3 code; void main(){gl_FragColor=vec4(code,1.);}",
          uniforms: {
            code: {
              value: new T.Vector3(
                (m.userData.index & 255) / 255,
                (m.userData.index >> 8) / 255,
                0,
              ),
            },
          },
        });
      }
    }
    if (mask) {
      renderer.shadowMap.enabled = false;
      scene.background = new T.Color(0);
    } else out.texture.colorSpace = T.SRGBColorSpace;
    renderer.setRenderTarget(out);
    const prev = { ...effects.state };
    if (!appearance && prev.area) effects.set({ area: false });
    try {
      renderer.render(scene, cam);
      if (!mask && appearance) effects.shade(cam);
    } finally {
      if (!appearance && prev.area) effects.set(prev);
    }
    const pixels = new Uint8Array(view.w * view.h * 4);
    renderer.readRenderTargetPixels(out, 0, 0, view.w, view.h, pixels);
    const c = document.createElement("canvas");
    c.width = view.w;
    c.height = view.h;
    const ctx = c.getContext("2d"),
      img = ctx.createImageData(c.width, c.height);
    for (let i = 0; i < view.h; i++) {
      const j = (view.h - i - 1) * view.w * 4;
      img.data.set(pixels.subarray(j, j + 4 * view.w), i * 4 * view.w);
    }
    ctx.putImageData(img, 0, 0);
    return c.toDataURL(mask ? "image/png" : "image/jpeg", 0.97);
  } finally {
    renderer.setRenderTarget(old);
    out.dispose();
    renderer.shadowMap.enabled = prevShadow;
    scene.background = bg;
    root.visible = was;
    root.children.forEach((m, i) => {
      if (mask) m.material.dispose();
      [m.visible, m.material] = states[i];
    });
    [points.visible, marks.visible] = flags;
  }
}
function compare(i) {
  if (!refs.length) return;
  input.release();
  ref = (i + refs.length) % refs.length;
  const v = refs[ref],
    w = Math.min(innerWidth * 0.87, (innerHeight * 0.71 * v.w) / v.h, 850);
  $("pair").style.width = w + "px";
  $("pair").style.aspectRatio = v.w + "/" + v.h;
  $("render").src = imageFromView(v, false, true);
  $("source").src = v.photo;
  $("ref").textContent =
    "Clip " +
    (v.clip + 1) +
    " · " +
    v.t.toFixed(2) +
    " s · " +
    (v.check ? "Check" : "Fit");
  slide();
  if (!$("dialog").open) $("dialog").showModal();
}
async function glb() {
  const clone = root.clone(true);
  for (const m of clone.children) m.visible = true;
  clone.scale.setScalar(spec.metersPerUnit ?? 1);
  const binary = await new GLTFExporter().parseAsync(clone, { binary: true });
  return new Promise((ok) => {
    const r = new FileReader();
    r.onload = () => ok(r.result);
    r.readAsDataURL(new Blob([binary]));
  });
}
function main() {
  root = createScene(spec, maps);
  applySurfaces(spec, root);
  scene.add(root);
  bounds = new T.Box3().setFromObject(root);
  center = bounds.getCenter(new T.Vector3());
  radius = Math.max(1, bounds.getSize(new T.Vector3()).length());
  makeCloud();
  illuminate();
  const calibration = lightingControls(spec, root, scene);
  camera.near = spec.near ?? Math.min(0.01, radius * 0.0008);
  camera.far = Math.max(100, 50 * radius, (pointRadius || 0) * 100);
  $("title").textContent = document.title = spec.title || "Walkframe";
  const unit = spec.metersPerUnit ? 1 / spec.metersPerUnit : radius / 8;
  if (spawn) {
    layout = {
      bounds: spawn.bounds,
      obstacles: spawn.obstacles ?? [],
      radius: spawn.radius ?? 0.16 * unit,
      height: spawn.height ?? [
        spawn.position[1] - 0.65 * unit,
        spawn.position[1] + 0.45 * unit,
      ],
      speed: spawn.speed ?? 1.4 * unit,
    };
    resetWalk();
    if (
      !canStand(aim.x, aim.z, layout) ||
      layout.radius <= 0 ||
      layout.speed <= 0 ||
      aim.y < layout.height[0] ||
      aim.y > layout.height[1]
    )
      throw Error("Check roam spawn, bounds, height, speed and radius");
  }
  $("walk").disabled = !spawn || !root.children.length;
  $("orbit").disabled = !root.children.length;
  $("cloud").disabled = !pointCenter;
  $("compare").disabled = !refs.length || !root.children.length;
  for (const k of ["walk", "orbit", "cloud"]) $(k).onclick = () => select(k);
  $("measure").onclick = () => toggleMeasure();
  $("resetView").onclick = () => select(mode, true);
  $("slide").oninput = slide;
  $("exit").onclick = () => $("dialog").close();
  $("after").onclick = () => compare(ref + 1);
  $("before").onclick = () => compare(ref - 1);
  $("compare").onclick = () => compare(ref);
  window.onresize = () => {
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(innerWidth, innerHeight);
    version++;
    if ($("dialog").open) compare(ref);
  };
  window.onkeydown = (e) => {
    if (document.querySelector("dialog[open]") || e.target.type === "range")
      return;

    if (e.key === "m" && mode !== "cloud") toggleMeasure();
    if (e.key === "Escape") toggleMeasure(false);
  };
  select(
    !$("walk").disabled ? "walk" : root.children.length ? "orbit" : "cloud",
  );
  let saved;
  effects = installFlight({
    renderer,
    scene,
    tracks,
    options: spec.lighting,
    near: camera.near,
    far: camera.far,
    refresh: () => version++,
    enter() {
      input.release();
      saved = [
        root.visible,
        points.visible,
        marks.visible,
        root.children.map((o) => o.visible),
      ];
      root.visible = true;
      points.visible = marks.visible = false;
      root.children.forEach((o) => (o.visible = true));
    },
    draw(cam, track, pose, fx) {
      const { w, h } = pose.near;
      if (
        canvas.width !== w ||
        canvas.height !== h ||
        renderer.getPixelRatio() !== 1
      ) {
        renderer.setPixelRatio(1);
        renderer.setSize(w, h, false);
      }
      renderer.render(scene, cam);
      fx.shade(cam);
    },
    exit() {
      [root.visible, points.visible, marks.visible] = saved;
      root.children.forEach((o, i) => (o.visible = saved[3][i]));
      renderer.setPixelRatio(Math.min(2, devicePixelRatio));
      renderer.setSize(innerWidth, innerHeight);
      input.release();
      version++;
    },
  });
  let last = 0,
    state = "";
  function draw(t) {
    requestAnimationFrame(draw);
    const dt = Math.min(0.1, (t - last) * 0.001);
    last = t;
    if (document.querySelector("dialog[open]")) {
      input.release();
      return;
    }
    move(dt);
    if (mode === "walk") {
      camera.position.copy(aim);
      mark();
      camera.rotation.set(pitch, -yaw, 0, "YXZ");
    }
    camera.updateMatrixWorld();
    const key = [
      version,
      ...camera.matrixWorld.elements,
      camera.fov,
      measure,
      a?.x,
      b?.x,
    ].join(",");
    if (key !== state || measure) {
      renderer.render(scene, camera);
      if (mode !== "cloud") effects.shade(camera);
      state = key;
    }
  }
  window.walkframe = {
    calibration,
    geometryDigest,
    effects,
    inventory: () => inventory(root),
    imageFromView,
    illustrate: (view, kind) => illustrate(renderer, root, camera, view, kind),
    glb,
    compare,
    select,
    view: () => ({
      mode,
      eye: camera.position.toArray(),
      target: mode === "walk" ? null : controls.target.toArray(),
    }),
  };
  draw(0);
}
window.ready = Promise.all(decoded).then(main);
