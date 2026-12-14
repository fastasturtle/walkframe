import * as T from "three";
import { setView } from "./scene.js";

// An isolated scene shares geometry, never materials or viewer visibility state.
// This is called by the local preview only. It also works during a mask bake.
export function illustrate(renderer, root, viewerCamera, view, kind) {
  const scale = Math.min(1, 1280 / Math.max(view.w, view.h));
  const w = Math.max(1, Math.round(view.w * scale)),
    h = Math.max(1, Math.round(view.h * scale));
  const cam = new T.PerspectiveCamera(
    60,
    w / h,
    viewerCamera.near,
    viewerCamera.far,
  );
  setView(cam, view);
  const scene = new T.Scene();
  scene.background = new T.Color().setRGB(0.028, 0.055, 0.086);
  let fill, lines;
  switch (kind) {
    case "wireframe":
      fill = new T.ShaderMaterial({
        side: T.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
        vertexShader: `varying vec3 n;
          void main(){n=normalMatrix*normal; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
        fragmentShader: `varying vec3 n;
          void main(){float v=abs(dot(normalize(n),normalize(vec3(.3,.8,.55))));
            gl_FragColor=vec4(vec3(.036,.073,.12)+v*vec3(.05,.13,.18),1.);}`,
      });
      lines = new T.MeshBasicMaterial({
        wireframe: true,
        color: new T.Color().setRGB(0.45, 0.94, 0.87),
        transparent: true,
        opacity: 0.65,
        depthWrite: false,
        side: T.DoubleSide,
      });
      break;
    case "normals":
      fill = new T.MeshNormalMaterial({ side: T.DoubleSide });
      break;
    case "depth":
      // Store two bytes of log depth. Blue marks valid pixels.
      fill = new T.ShaderMaterial({
        side: T.DoubleSide,
        uniforms: { zNear: { value: cam.near }, zFar: { value: cam.far } },
        vertexShader: `varying float z;
          void main(){ vec4 p=modelViewMatrix*vec4(position,1.); z=-p.z; gl_Position=projectionMatrix*p; }`,
        fragmentShader: `varying float z; uniform float zNear,zFar;
          void main(){
            float d=clamp(log(z/zNear)/log(zFar/zNear),0.,1.);
            float v=floor(65535.*d+.5);
            gl_FragColor=vec4(floor(v/256.)/255.,mod(v,256.)/255.,1.,1.);
          }`,
      });
      break;
    default:
      throw Error("Unknown illustration");
  }
  const target = new T.WebGLRenderTarget(w, h, {
    samples: kind === "depth" ? 0 : 4,
  });
  const previous = renderer.getRenderTarget(),
    auto = renderer.autoClear;
  try {
    root.updateWorldMatrix(true, true);
    root.traverse((o) => {
      if (
        !o.isMesh ||
        o.isReflector ||
        o.material?.transparent ||
        o.material?.alphaTest > 0
      )
        return;
      const mesh = new T.Mesh(o.geometry, fill);
      mesh.matrixAutoUpdate = false;
      mesh.matrix.copy(o.matrixWorld);
      scene.add(mesh);
    });
    renderer.setRenderTarget(target);
    renderer.autoClear = true;
    renderer.render(scene, cam);
    if (lines) {
      renderer.autoClear = false;
      scene.background = null;
      scene.overrideMaterial = lines;
      renderer.render(scene, cam);
    }
    const pixels = new Uint8Array(4 * w * h);
    renderer.readRenderTargetPixels(target, 0, 0, w, h, pixels);
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d"),
      image = ctx.createImageData(w, h);
    for (let i = 0; i < h; i++) {
      const offset = (h - 1 - i) * w * 4;
      image.data.set(pixels.subarray(offset, offset + 4 * w), 4 * w * i);
    }
    ctx.putImageData(image, 0, 0);
    return {
      image: canvas.toDataURL("image/png"),
      near: cam.near,
      far: cam.far,
    };
  } finally {
    renderer.autoClear = auto;
    renderer.setRenderTarget(previous);
    target.dispose();
    fill.dispose();
    lines?.dispose();
  }
}
