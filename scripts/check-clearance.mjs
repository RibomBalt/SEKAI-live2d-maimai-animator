// Inspect a crossover with the actual runtime joints. Depth comes from
// the projected bone length, not a measurement of the player's clothing.
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const args = process.argv.slice(2);
const [song, start, end, rate = "120"] = args.filter((s) => s !== "--layers");
const lo = Number(start),
  hi = Number(end),
  hz = Number(rate);
if (
  !song ||
  !(lo >= 0 && Number.isFinite(hi) && hi > lo) ||
  !Number.isSafeInteger(hz) ||
  hz < 1 ||
  hz > 2000
)
  throw Error(
    "Usage: node scripts/check-clearance.mjs SONG START END [HZ] [--layers]",
  );

function replay({ song, lo, hi, hz }) {
  if (window.failure) throw Error(window.failure);
  const { data, rig, pose } = demo;
  const depth = data.config.cabinet?.reach_depth;
  if (!depth || !data.config.cabinet?.native || hi > data.duration)
    throw Error("Use a valid interval and a unit model in cabinet view");
  const params = rig.model.parameters;
  // Closest points of two closed segments. The unconstrained minimum
  // can be outside either segment, so test all four boundaries as well.
  const dot = (a, b) => a.reduce((v, x, i) => v + x * b[i], 0);
  const sub = (a, b) => a.map((x, i) => x - b[i]);
  const clip = (x) => Math.max(0, Math.min(1, x));
  function gap(a, b, c, d) {
    const u = sub(b, a),
      v = sub(d, c),
      w = sub(a, c);
    const A = dot(u, u),
      B = dot(u, v),
      C = dot(v, v),
      D = dot(u, w),
      E = dot(v, w);
    const diff = (x, y) =>
      Math.hypot(...w.map((t, i) => t + x * u[i] - y * v[i]));
    const det = A * C - B * B;
    const s = (B * E - C * D) / det,
      t = (A * E - B * D) / det;
    if (det > 1e-6 && s >= 0 && s <= 1 && t >= 0 && t <= 1) return diff(s, t);
    return Math.min(
      diff(0, C ? clip(E / C) : 0),
      diff(1, C ? clip((E + B) / C) : 0),
      diff(A ? clip(-D / A) : 0, 0),
      diff(A ? clip((B - D) / A) : 0, 1),
    );
  }
  function nearest([a, b, c], [d, e, f]) {
    return Math.min(
      gap(a, b, d, e),
      gap(a, b, e, f),
      gap(b, c, d, e),
      gap(b, c, e, f),
    );
  }
  const stats = { song, lo, hi, hz, samples: 0, projected_crossings: 0 };
  // Use the face mesh, not the hair tips, so secondary motion and
  // blinks do not count as a vertical excursion. Screen Y grows down.
  const face = rig.model.drawables.ids.indexOf("face");
  const stance = [];
  const waist = ["ParamBodyAngleX", "ParamBodyAngleZ", "ParamPositionY"]
    .map((name) => [name, params.ids.indexOf(name)])
    .filter(([, index]) => index >= 0);
  stats.waist = {};
  function minimum(name, value, time) {
    if (!Number.isFinite(value)) throw Error("Invalid joint at " + time);
    if (!stats[name] || value < stats[name].px)
      stats[name] = { px: value, time };
  }
  const lift = ["R", "L"].map((h) => params.ids.indexOf("ParamArm" + h + 9));
  const ticks = new Set([lo, hi]);
  for (let i = Math.ceil(lo * hz); i / hz < hi; i++) ticks.add(i / hz);
  for (const time of [...ticks].sort((a, b) => a - b)) {
    const markers = pose(time);
    for (const [name, index] of waist) {
      const v = params.values[index];
      const range = (stats.waist[name] ??= [v, v]);
      range[0] = Math.min(range[0], v);
      range[1] = Math.max(range[1], v);
    }
    const bones = rig.joints.map(
      ({ shoulder, elbow, wrist, elbowClearance, wristClearance }) => [
        [...shoulder, depth],
        [...elbow, elbowClearance],
        [...wrist, wristClearance],
      ],
    );
    // At a press the marker is on the glass. During a lift the wrist
    // and the glove retreat together. A wrist-to-marker segment is a
    // centreline estimate and does not model individual finger shapes.
    const tips = markers.map(([x, y], h) => [
      x,
      y,
      lift[h] < 0 ? 0 : 0.14 * depth * params.values[lift[h]],
    ]);
    const [r, l] = bones.map((arm) => arm.map((p) => p.slice(0, 2)));
    const projection = nearest(r, l);
    if (projection < 1e-6) stats.projected_crossings++;
    stats.samples++;
    minimum("projected", projection, time);
    // A forearm can pass in front of the far shoulder. Check the two
    // forearms separately and record when an elbow rises above its shoulder.
    minimum("projected_forearms", gap(r[1], r[2], l[1], l[2]), time);
    minimum("hands_3d", gap(bones[0][2], tips[0], bones[1][2], tips[1]), time);
    for (const [h, [s, e, w]] of bones.entries()) {
      minimum(
        "hand_to_forearm_3d",
        gap(w, tips[h], bones[1 - h][1], bones[1 - h][2]),
        time,
      );
      minimum("elbow_" + "RL"[h] + "_below_shoulder", e[1] - s[1], time);
      minimum("elbow_below_shoulder", e[1] - s[1], time);
      minimum("upper_projection", Math.hypot(e[0] - s[0], e[1] - s[1]), time);
    }
    if (face >= 0 && waist[0]?.[0] === "ParamBodyAngleX") {
      const vertices = rig.projected[face];
      let y = 0;
      for (let k = 1; k < vertices.length; k += 2) y += vertices[k];
      const cam = data.config.cabinet;
      stance.push({
        time,
        yaw: params.values[waist[0][1]],
        face_y_px:
          cam.body_origin_y - (cam.body_scale * y * 2) / vertices.length,
        shoulders_y_px: (r[0][1] + l[0][1]) / 2,
      });
    }
    // A single shoulder plane is a useful reference, but becomes
    // inaccurate in a twist. Also infer depth from the projected upper
    // arm length, choosing the shoulder behind the elbow. The forearm
    // estimate needs neither shoulder assumption. Keep all three.
    minimum("estimated_3d", nearest(...bones), time);
    minimum(
      "forearms_3d",
      gap(...bones[0].slice(1), ...bones[1].slice(1)),
      time,
    );
    const upper = data.config.cabinet.upper_length;
    const turned = bones.map(([[x, y], e, w]) => {
      const dz = Math.sqrt(
        Math.max(0, upper ** 2 - (x - e[0]) ** 2 - (y - e[1]) ** 2),
      );
      return [[x, y, e[2] + dz], e, w];
    });
    minimum("turned_3d", nearest(...turned), time);
    minimum("elbows_3d", Math.hypot(...sub(bones[0][1], bones[1][1])), time);
  }
  if (stance.length) {
    const left = stance.reduce((a, b) => (a.yaw <= b.yaw ? a : b));
    const right = stance.reduce((a, b) => (a.yaw >= b.yaw ? a : b));
    if (left.yaw < -1 && right.yaw > 1) {
      const [first, last] = [left, right].sort((a, b) => a.time - b.time);
      const center = stance
        .filter((p) => p.time >= first.time && p.time <= last.time)
        .reduce((a, b) => (Math.abs(a.yaw) <= Math.abs(b.yaw) ? a : b));
      stats.turn = {
        first,
        center,
        last,
        face_drop_px: [first, last].map((p) => p.face_y_px - center.face_y_px),
      };
    }
  }
  return stats;
}
// Render the six articulated parts separately. Centreline clearance does
// not imply that a fingertip cannot cover fabric in a frontal projection.
async function layers({ song, lo, hi, textures }) {
  const { rig, data, pose } = demo;
  const { renderer } = await import("/renderer.js");
  const canvas = document.createElement("canvas");
  const w = (canvas.width = 960),
    h = (canvas.height = 540);
  const draw = await renderer(
    canvas,
    rig,
    textures.map((t) => "/data/" + song + "/" + t),
    data.config,
  );
  const gl = canvas.getContext("webgl2");
  const alpha = rig.model.drawables.opacities;
  const saved = alpha.slice();
  const groups = rig.armLayers.flatMap((arm) => arm.groups);
  const parts = ["upper", "forearm", "hand"];
  const pixels = new Uint8Array(4 * w * h);
  const mask = new Uint8Array(w * h);
  const result = { hz: 60, samples: 0, pixel_scale: 2, pairs: {} };
  for (const a of parts)
    for (const b of parts)
      result.pairs[a + "_" + b] = { frames: 0, peak_px2: 0 };
  for (let j = Math.ceil(lo * 60); j / 60 <= hi; j++) {
    const time = j / 60;
    pose(time);
    result.samples++;
    saved.set(alpha);
    mask.fill(0);
    for (const [k, group] of groups.entries()) {
      alpha.fill(0);
      for (const i of group) alpha[i] = saved[i];
      draw();
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
      alpha.set(saved);
      if (gl.getError()) throw Error("Arm readback failed at " + time);
      const area = [0, 0, 0];
      for (let i = 0; i < mask.length; i++) {
        if (pixels[i * 4 + 3] < 128) continue;
        if (k < 3) mask[i] |= 1 << k;
        else if (mask[i]) {
          for (let a = 0; a < 3; a++) if (mask[i] & (1 << a)) area[a] += 4;
        }
      }
      for (const [a, count] of area.entries()) {
        if (!count) continue;
        const pair = result.pairs[parts[a] + "_" + parts[k - 3]];
        pair.frames++;
        if (count > pair.peak_px2)
          Object.assign(pair, { peak_px2: count, time });
      }
    }
  }
  return result;
}

const server = await serve();
try {
  const browser = await launch();
  try {
    const base = "http://127.0.0.1:" + server.address().port;
    const songs = await (await fetch(base + "/songs")).json();
    const entry = songs.find((q) => q.id === song);
    if (!entry) throw Error("Unknown song " + song);
    const page = await browser.newPage();
    await page.goto(base + "/?song=" + encodeURIComponent(song));
    await page.waitForFunction(() => window.demo || window.failure);
    const stats = await page.evaluate(replay, { song, lo, hi, hz });
    if (args.includes("--layers"))
      stats.layers = await page.evaluate(layers, {
        song,
        lo,
        hi,
        textures: entry.textures,
      });
    console.log(JSON.stringify(stats, null, 2));
  } finally {
    await browser.close();
  }
} finally {
  server.close();
}
