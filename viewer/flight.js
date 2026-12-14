import FLIGHT_STYLE from "./flight.css";
import { cameraTrack } from "./trajectory.js";
import { lighting } from "./lighting.js";

export function installFlight({
  renderer,
  scene,
  tracks = [],
  options,
  enter,
  exit,
  draw,
  refresh,
  near,
  far,
  labels = {},
}) {
  const text = (x) => labels[x] ?? x;
  const fx = lighting(scene, renderer, options, refresh);
  const button = document.createElement("button");
  button.id = "flightOpen";
  button.className = "bar";
  button.title = text("Camera playback (V)");
  button.innerHTML = "<span>▶</span>" + text("Camera path");
  button.hidden = !tracks.length;
  const light = document.createElement("button");
  light.className = "bar";
  light.id = "flightLight";
  light.title = text("Toggle contact shading and area lights");
  const dialog = document.createElement("dialog");
  dialog.id = "flight";
  const style = document.createElement("style");
  style.textContent = FLIGHT_STYLE;
  document.head.append(style);
  document.body.append(button, light, dialog);
  const $ = (s) => dialog.querySelector("#fl" + s);
  const paintLight = () => {
    light.setAttribute("aria-pressed", String(fx.state.ao || fx.state.area));
    light.textContent = fx.hasArea ? "GTAO + LTC" : "GTAO";
    for (const [id, key] of [
      ["AO", "ao"],
      ["Area", "area"],
    ])
      if ($(id)) $(id).setAttribute("aria-pressed", String(fx.state[key]));
  };
  light.hidden = !fx.hasArea && !fx.supported;
  light.onclick = () => {
    const on = !(fx.state.ao || fx.state.area);
    fx.set({ ao: on, area: on });
    paintLight();
  };
  paintLight();
  if (!tracks.length) return fx;
  dialog.innerHTML = `
 <div id="flTop">
  <select id="flClip" aria-label="${text("Clip")}"></select>
  <div id="flLayout"><button id="flSide">${text("Side by side")}</button><button id="flSplit">${text("Wipe")}</button></div>
  <button id="flClose" aria-label="${text("Close")}">×</button>
 </div>
 <div id="flStage"><div id="flPair">
  <canvas id="flRender"></canvas><canvas id="flSource"></canvas>
  <div id="flLine"><b>↔</b></div>
  <span id="flReal">${text("Video")}</span><span id="flModel">3D</span>
  <p id="flGap" hidden>${text("No camera pose")}</p>
 </div></div>
 <div id="flBottom">
  <div class="flRow">
   <button id="flPlay" aria-label="${text("Play / pause")}">▶</button>
   <button id="flPrev" title="${text("Previous registered frame")}">‹</button>
   <button id="flNext" title="${text("Next registered frame")}">›</button>
   <input id="flTime" type="range" min="0" step="any" aria-label="${text("Time")}">
   <output id="flStamp"></output>
   <select id="flSpeed" aria-label="${text("Speed")}"><option value=".25">¼×</option><option value=".5">½×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option></select>
  </div>
  <div class="flRow flOptions">
   <div id="flInfo"></div>
   <label>FOV <input id="flFov" type="range" min="-12" max="12" value="0" step=".1" aria-label="FOV"><output id="flDegrees"></output></label>
   <button id="flAuto" title="${text("Reset calibration")}">${text("Auto")}</button>
   <button id="flAO" ${fx.supported ? "" : "hidden"}>GTAO</button>
   <button id="flArea" ${fx.hasArea ? "" : "hidden"}>LTC</button>
   <button id="flSave">${text("Save pair")}</button>
  </div>
 </div>`;
  const video = document.createElement("video");
  video.preload = "auto";
  video.playsInline = true;
  video.muted = true;
  const source = $("Source"),
    render = $("Render"),
    scrub = $("Time");
  const sourceCtx = source.getContext("2d", { alpha: false }),
    renderCtx = render.getContext("2d", { alpha: false });
  let index = -1,
    path,
    frameTime = 0,
    split = false,
    cut = 0.5,
    token = 0,
    generation = 0,
    stepPaint,
    loaded = false;
  const selected = () => tracks[index];
  tracks.forEach((v, i) =>
    $("Clip").add(new Option(v.label ?? text("Clip") + " " + (i + 1), i)),
  );
  function layout() {
    if (!path) return;
    const w = $("Stage").clientWidth,
      h = $("Stage").clientHeight,
      r = render.width / render.height;
    const width = Math.max(1, Math.floor(Math.min(w / (split ? 1 : 2), h * r)));
    const pair = $("Pair");
    pair.style.width = width * (split ? 1 : 2) + "px";
    pair.style.height = Math.round(width / r) + "px";
    pair.classList.toggle("wipe", split);
    pair.style.setProperty("--cut", 100 * cut + "%");
    $("Split").setAttribute("aria-pressed", split);
    $("Side").setAttribute("aria-pressed", !split);
  }
  const clock = (x) => Math.max(0, x).toFixed(2) + " " + text("s");
  function paint(t) {
    if (!dialog.open || !loaded || video.readyState < 2 || video.seeking)
      return;
    if (selected().fps) t = Math.round(t * selected().fps) / selected().fps;
    const pose = path.at(t, +$("Fov").value);
    frameTime = t;
    sourceCtx.drawImage(video, 0, 0, source.width, source.height);
    $("Gap").hidden = !!pose;
    $("Save").disabled = !pose;
    scrub.value = t;
    $("Stamp").textContent = clock(pose?.time ?? t);
    if (!pose) {
      renderCtx.clearRect(0, 0, render.width, render.height);
      $("Degrees").textContent = "—";
      $("Info").textContent = text("No camera pose");
      return;
    }
    const cam = pose.camera;
    $("Info").textContent =
      text(pose.source) + " · " + clock(selected().duration ?? +scrub.max);
    $("Degrees").textContent = cam.fov.toFixed(1) + "°";
    draw(cam, selected(), pose, fx);
    renderCtx.drawImage(renderer.domElement, 0, 0, render.width, render.height);
  }
  function tick() {
    if (!dialog.open || video.paused) return;
    const call = (now, meta) => {
      if (!dialog.open || video.paused) return;
      const t = meta?.mediaTime ?? video.currentTime;
      if (t >= +scrub.max - 1e-5) {
        pause();
        seek(+scrub.max);
        return;
      }
      paint(t);
      tick();
    };
    token = video.requestVideoFrameCallback
      ? video.requestVideoFrameCallback(call)
      : requestAnimationFrame(call);
  }
  function pause() {
    video.pause();
    if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(token);
    else cancelAnimationFrame(token);
    $("Play").textContent = "▶";
  }
  function play() {
    if (!loaded) return;
    if (!video.paused) {
      pause();
      return;
    }
    if (frameTime >= +scrub.max - 0.005) seek(+scrub.min);
    video.playbackRate = +$("Speed").value;
    video
      .play()
      .then(() => {
        if (!video.paused) {
          $("Play").textContent = "Ⅱ";
          tick();
        }
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          $("Info").textContent = text("Playback unavailable");
      });
  }
  function seek(t) {
    const fps = selected().fps;
    const picture = fps ? Math.round(t * fps) / fps : t;
    const time = Math.max(+scrub.min, Math.min(+scrub.max, picture));
    scrub.value = time;
    frameTime = time;
    $("Save").disabled = true;
    // Seek just inside the selected picture to avoid the previous frame at rounded timestamps.
    video.currentTime = Math.min(time + 0.001, video.duration || Infinity);
  }
  video.onseeked = () => {
    if (video.paused && loaded) paint(frameTime);
  };
  video.onended = pause;
  function change(i) {
    pause();
    loaded = false;
    index = i;
    $("Clip").value = String(i);
    const track = selected();
    $("Save").disabled = true;
    $("Stamp").textContent = "";
    path = cameraTrack(track, near, far);
    const a = path.rows[0],
      b = path.rows.at(-1);
    for (const c of [source, render]) {
      c.width = a.w;
      c.height = a.h;
    }
    scrub.min = a.t;
    scrub.max = b.t;
    $("Fov").value = 0;
    $("Info").textContent = text("Loading…");
    layout();
    const id = ++generation;
    video.onloadeddata = () => {
      if (id === generation && dialog.open) {
        loaded = true;
        seek(a.t);
      }
    };
    video.onerror = () => {
      $("Info").textContent = text("Playback unavailable");
    };
    video.src = track.video;
    video.load();
  }
  function open(i = 0) {
    if (dialog.open) return;
    enter();
    dialog.showModal();
    paintLight();
    change(i);
  }
  function step(d) {
    pause();
    const next =
      d > 0
        ? path.anchors.find((r) => r.t > frameTime + 0.003)
        : path.anchors.findLast((r) => r.t < frameTime - 0.003);
    if (next) seek(next.t);
  }
  function save() {
    pause();
    const out = document.createElement("canvas");
    out.width = source.width * 2;
    out.height = source.height;
    const ctx = out.getContext("2d");
    ctx.drawImage(source, 0, 0);
    ctx.drawImage(render, source.width, 0);
    out.toBlob((blob) => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download =
        "pair-" +
        (index + 1) +
        "-" +
        frameTime.toFixed(3) +
        "-" +
        $("Degrees").textContent.slice(0, -1) +
        ".png";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    });
  }
  $("Save").onclick = save;
  button.onclick = () => open();
  $("Close").onclick = () => dialog.close();
  dialog.onclose = () => {
    pause();
    generation++;
    loaded = false;
    video.removeAttribute("src");
    video.load();
    exit();
  };
  $("Play").onclick = play;
  $("Prev").onclick = () => step(-1);
  $("Next").onclick = () => step(1);
  $("Clip").onchange = () => change(+$("Clip").value);
  $("Speed").onchange = () => (video.playbackRate = +$("Speed").value);
  $("Side").onclick = () => {
    split = false;
    layout();
  };
  $("Split").onclick = () => {
    split = true;
    layout();
  };
  $("Pair").onpointerdown = (e) => {
    if (split) {
      $("Pair").setPointerCapture(e.pointerId);
      drag(e);
    }
  };
  function drag(e) {
    if (!$("Pair").hasPointerCapture(e.pointerId)) return;
    const box = $("Pair").getBoundingClientRect();
    cut = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
    layout();
  }
  $("Pair").onpointermove = drag;
  scrub.oninput = () => {
    pause();
    cancelAnimationFrame(stepPaint);
    const t = +scrub.value;
    stepPaint = requestAnimationFrame(() => {
      if (dialog.open) seek(t);
    });
  };
  $("Fov").oninput = () => paint(frameTime);
  $("Auto").onclick = () => {
    $("Fov").value = 0;
    paint(frameTime);
  };
  for (const [id, key] of [
    ["AO", "ao"],
    ["Area", "area"],
  ])
    $(id).onclick = () => {
      fx.set({ [key]: !fx.state[key] });
      paintLight();
      paint(frameTime);
    };
  window.addEventListener("resize", () => {
    if (dialog.open)
      requestAnimationFrame(() => {
        layout();
        paint(frameTime);
      });
  });
  window.addEventListener("keydown", (e) => {
    if (
      e.ctrlKey ||
      e.altKey ||
      e.metaKey ||
      e.target.matches("select,textarea")
    )
      return;
    if (!dialog.open) {
      if (e.code === "KeyV" && !document.querySelector("dialog[open]")) open();
      return;
    }
    if (e.code === "Space") {
      e.preventDefault();
      play();
    }
    if (e.key.startsWith("Arrow") && e.target !== $("Fov")) {
      e.preventDefault();
      step(e.key === "ArrowLeft" || e.key === "ArrowDown" ? -1 : 1);
    }
  });
  window.walkframeFlight = {
    open,
    seek,
    step,
    pause,
    play,
    fx,
    tracks,
    at: () => frameTime,
  };
  return fx;
}
