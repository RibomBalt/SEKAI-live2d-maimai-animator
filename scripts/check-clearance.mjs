// Inspect a crossover with the actual runtime joints. Depth comes from
// the projected bone length, not a measurement of the player's clothing.
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const [song, start, end, rate = "120"] = process.argv.slice(2);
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
  throw Error("Usage: node scripts/check-clearance.mjs SONG START END [HZ]");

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
  const ticks = new Set([lo, hi]);
  for (let i = Math.ceil(lo * hz); i / hz < hi; i++) ticks.add(i / hz);
  for (const time of [...ticks].sort((a, b) => a - b)) {
    pose(time);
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
    const [r, l] = bones.map((arm) => arm.map((p) => p.slice(0, 2)));
    const projection = nearest(r, l);
    if (projection < 1e-6) stats.projected_crossings++;
    stats.samples++;
    minimum("projected", projection, time);
    // A forearm can pass in front of the far shoulder. Check the two
    // forearms separately and record when an elbow rises above its shoulder.
    minimum("projected_forearms", gap(r[1], r[2], l[1], l[2]), time);
    for (const [s, e] of bones) {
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
const server = await serve();
try {
  const browser = await launch();
  try {
    const base = "http://127.0.0.1:" + server.address().port;
    const songs = await (await fetch(base + "/songs")).json();
    if (!songs.some((q) => q.id === song)) throw Error("Unknown song " + song);
    const page = await browser.newPage();
    await page.goto(base + "/?song=" + encodeURIComponent(song));
    await page.waitForFunction(() => window.demo || window.failure);
    console.log(
      JSON.stringify(
        await page.evaluate(replay, { song, lo, hi, hz }),
        null,
        2,
      ),
    );
  } finally {
    await browser.close();
  }
} finally {
  server.close();
}
