import * as T from "three";
import { GTAOPass } from "three/addons/postprocessing/GTAOPass.js";
import { RectAreaLightUniformsLib } from "three/addons/lights/RectAreaLightUniformsLib.js";

// Keep both effects out of the model, exported materials, depth and ID passes.
export function lighting(scene, renderer, options = {}, invalidate = () => {}) {
  const rects = (options.emitters || []).map((spec) => {
    const l = new T.RectAreaLight(
      spec.color ?? 0xfff4e3,
      spec.intensity ?? 1,
      spec.width,
      spec.height,
    );
    l.position.fromArray(spec.position);
    l.lookAt(...spec.target);
    l.visible = false;
    scene.add(l);
    return l;
  });
  let init = false,
    pass,
    sink;
  const state = { ao: false, area: false };
  const supported =
    renderer.capabilities.isWebGL2 &&
    !!renderer.extensions.get("EXT_color_buffer_float");
  const targetSize = new T.Vector2();
  const set = (settings = {}) => {
    if (settings.ao !== undefined) state.ao = !!settings.ao && supported;
    if (settings.area !== undefined)
      state.area = !!settings.area && rects.length > 0;
    if (state.area && !init) {
      RectAreaLightUniformsLib.init();
      init = true;
    }
    for (const l of rects) l.visible = state.area;
    invalidate();
  };
  function shade(camera) {
    if (!state.ao) return;
    const target = renderer.getRenderTarget();
    if (target) targetSize.set(target.width, target.height);
    else renderer.getDrawingBufferSize(targetSize);
    const ratio = Math.min(
      1,
      (options.longEdge ?? 960) / Math.max(targetSize.x, targetSize.y),
    );
    const w = Math.max(1, Math.round(targetSize.x * ratio)),
      h = Math.max(1, Math.round(targetSize.y * ratio));
    if (!pass) {
      pass = new GTAOPass(
        scene,
        camera,
        w,
        h,
        undefined,
        {
          radius: options.radius ?? 0.19,
          thickness: options.thickness ?? 0.12,
          scale: 1.05,
          samples: 12,
        },
        { radius: 4, samples: 8 },
      );
      pass.output = GTAOPass.OUTPUT.Denoise;
      pass.normalMaterial.side = T.DoubleSide;
      sink = new T.WebGLRenderTarget(1, 1, { depthBuffer: false });
    }
    pass.camera = camera;
    if (pass.width !== w || pass.height !== h) pass.setSize(w, h);
    const hidden = [];
    const shadows = renderer.shadowMap.enabled,
      bg = scene.background,
      override = scene.overrideMaterial;
    try {
      renderer.shadowMap.enabled = false;
      scene.background = null;
      scene.traverseVisible((o) => {
        if (
          o.isMesh &&
          (o.isReflector ||
            o.material?.transparent ||
            o.material?.alphaTest > 0)
        ) {
          hidden.push(o);
          o.visible = false;
        }
      });
      // The denoised texture can be blended into either the default framebuffer
      // or a capture target without copying the scene through a second color transform.
      pass.render(renderer, sink);
      pass.blendMaterial.uniforms.intensity.value = options.strength ?? 0.48;
      pass.blendMaterial.uniforms.tDiffuse.value = pass.pdRenderTarget.texture;
      pass.renderPass(renderer, pass.blendMaterial, target);
    } finally {
      scene.overrideMaterial = override;
      scene.background = bg;
      renderer.shadowMap.enabled = shadows;
      for (const o of hidden) o.visible = true;
      renderer.setRenderTarget(target);
    }
  }
  return { state, set, shade, hasArea: !!rects.length, supported };
}
