// Right-handed Y-up. Looking down -Z at yaw zero, +X at yaw pi/2.
export function direction(yaw, forward, right, distance) {
  const scale = distance / Math.max(1, Math.hypot(forward, right));
  const sin = Math.sin(yaw),
    cos = Math.cos(yaw);
  return [
    (sin * forward + cos * right) * scale,
    (sin * right - cos * forward) * scale,
  ];
}

export function canStand(x, z, { bounds, obstacles = [], radius = 0 }) {
  if (
    bounds &&
    (x < bounds[0] + radius ||
      x > bounds[2] - radius ||
      z < bounds[1] + radius ||
      z > bounds[3] - radius)
  )
    return false;
  return !obstacles.some(([x0, z0, x1, z1]) => {
    const dx = Math.max(0, x0 - x, x - x1),
      dz = Math.max(0, z0 - z, z - z1);
    return dx * dx + dz * dz <= radius * radius;
  });
}

// Split motion into small X/Z moves to slide along walls, even at low frame rates.
export function advance(pos, dx, dz, layout) {
  const step = Math.max(0.001, layout.radius * 0.45);
  const count = Math.max(1, Math.ceil(Math.hypot(dx, dz) / step));
  for (let i = 0; i < count; i++) {
    if (canStand(pos.x + dx / count, pos.z, layout)) pos.x += dx / count;
    if (canStand(pos.x, pos.z + dz / count, layout)) pos.z += dz / count;
  }
}

export function motionInput(pad) {
  const down = new Set(),
    touch = new Map();
  const buttons = [...pad.querySelectorAll("[data-move]")];
  const held = (code) => down.has(code) || [...touch.values()].includes(code);
  const paint = () =>
    buttons.forEach((b) => b.classList.toggle("held", held(b.dataset.move)));
  function release() {
    down.clear();
    touch.clear();
    paint();
  }
  const keys = new Set([
    "KeyW",
    "KeyS",
    "KeyA",
    "KeyD",
    "KeyE",
    "KeyQ",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "ShiftLeft",
    "ShiftRight",
  ]);
  window.addEventListener("keydown", (e) => {
    if (
      !keys.has(e.code) ||
      e.metaKey ||
      e.ctrlKey ||
      e.altKey ||
      document.querySelector("dialog[open]")
    )
      return;
    if (
      e.target.isContentEditable ||
      e.target.matches("textarea,select,input:not([type=range])")
    )
      return;
    if (e.target.type === "range" && e.code.startsWith("Arrow")) return;
    if (e.code.startsWith("Arrow")) e.preventDefault();
    down.add(e.code);
    paint();
  });
  window.addEventListener("keyup", (e) => {
    down.delete(e.code);
    paint();
  });
  window.addEventListener("blur", release);
  document.addEventListener("visibilitychange", release);
  document.addEventListener("focusin", (e) => {
    if (e.target.closest("dialog")) release();
  });
  for (const b of buttons) {
    b.onpointerdown = (e) => {
      e.preventDefault();
      b.setPointerCapture(e.pointerId);
      touch.set(e.pointerId, b.dataset.move);
      paint();
    };
    b.onlostpointercapture =
      b.onpointerup =
      b.onpointercancel =
        (e) => {
          touch.delete(e.pointerId);
          paint();
        };
    b.oncontextmenu = (e) => e.preventDefault();
  }
  return {
    release,
    read() {
      if (document.querySelector("dialog[open]")) release();
      return {
        forward:
          Number(held("KeyW") || held("ArrowUp")) -
          Number(held("KeyS") || held("ArrowDown")),
        right: Number(held("KeyD")) - Number(held("KeyA")),
        turn: Number(held("ArrowRight")) - Number(held("ArrowLeft")),
        lift: Number(held("KeyE")) - Number(held("KeyQ")),
        fast: held("ShiftLeft") || held("ShiftRight"),
      };
    },
  };
}
