// Inspect a crossover with the actual runtime joints. Depth comes from
// the projected bone length, not a measurement of the player's clothing.
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const [song, start, end] = process.argv.slice(2);
const lo = Number(start),
  hi = Number(end);
if (!song || !(lo >= 0 && Number.isFinite(hi) && hi > lo))
  throw Error("Usage: node scripts/check-clearance.mjs SONG START END");

function replay({ song, lo, hi }) {
  if (window.failure) throw Error(window.failure);
  const { data, rig, pose } = demo;
  const depth = data.config.cabinet?.reach_depth;
  if (!depth || !data.config.cabinet?.native || hi > data.duration)
    throw Error("Use a valid interval and a unit model in cabinet view");
  const params = rig.model.parameters;
  const lift = Array.from("RL", (h) =>
    params.ids.indexOf("ParamArm" + h + "9"),
  );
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
  const stats = { song, lo, hi, samples: 0, projected_crossings: 0 };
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
  for (let i = Math.ceil(lo * 120); i / 120 < hi; i++) ticks.add(i / 120);
  for (const time of [...ticks].sort((a, b) => a - b)) {
    pose(time);
    for (const [name, index] of waist) {
      const v = params.values[index];
      const range = (stats.waist[name] ??= [v, v]);
      range[0] = Math.min(range[0], v);
      range[1] = Math.max(range[1], v);
    }
    const bones = rig.joints.map(
      ({ shoulder, elbow, wrist, elbowClearance }, h) => [
        [...shoulder, depth],
        [...elbow, elbowClearance],
        [...wrist, 0.14 * depth * params.values[lift[h]]],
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
    for (const [s, e] of bones)
      minimum("elbow_below_shoulder", e[1] - s[1], time);
    minimum("estimated_3d", nearest(...bones), time);
    minimum("elbows_3d", Math.hypot(...sub(bones[0][1], bones[1][1])), time);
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
      JSON.stringify(await page.evaluate(replay, { song, lo, hi }), null, 2),
    );
  } finally {
    await browser.close();
  }
} finally {
  server.close();
}
