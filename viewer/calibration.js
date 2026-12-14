import * as T from "three";
import { applyIrradiance } from "./surfaces.js";

export function lightingControls(spec, root, scene) {
  const lights = scene.children.filter((l) => l.isLight);
  const defaults = lights.map((l) => [
    l.intensity,
    l.color.clone(),
    l.groundColor?.clone(),
  ]);
  function set(weights) {
    if (weights.length !== lights.length)
      throw Error("Lighting group mismatch");
    lights.forEach((l, i) => {
      const [power, color, ground] = defaults[i];
      const gain = new T.Color().fromArray(weights[i]);
      l.intensity = power;
      l.color.copy(color).multiply(gain);
      if (ground) l.groundColor.copy(ground).multiply(gain);
    });
  }
  function baked(data) {
    applyIrradiance(root, data);
    for (const l of lights) l.visible = false;
    const fill = lights.find((l) => l.isHemisphereLight);
    fill.color.set(0xffffff);
    fill.groundColor.set(0xffffff);
    fill.intensity = Math.PI;
    fill.visible = true;
  }
  if (spec.irradiance) baked(spec.irradiance);
  else if (spec.lightWeights) set(spec.lightWeights);
  return { count: lights.length, set, baked };
}
