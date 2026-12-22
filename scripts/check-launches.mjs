// Audit the actual Canvas draw calls, including the star rotation while waiting.
// The reference comes from the exported timed path, without the rendering clock.
import { createHash } from "node:crypto";
import fs from "node:fs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";

async function check(song) {
  const { board } = await import("/chart.js");
  const data = await (await fetch("/data/" + song + "/chart.json")).json();
  const { radius, center } = data.config;
  const canvas = document.createElement("canvas");
  canvas.width = 1920;
  canvas.height = 1080;
  const c = canvas.getContext("2d");
  const draw = await board(canvas, data);
  const rails = data.notes.filter((n) => n.slide);
  const heads = data.notes.filter((n) => n.kind === "star");

  let star, first, pending, sprites;
  const image = c.drawImage.bind(c);
  c.drawImage = (icon, ...rect) => {
    // Only the approaching tap and this particular guide are on the
    // isolated board. Count all tap variants including BREAK and EX.
    sprites++;
    if (icon.src.endsWith("/slide-head.svg") && rect[2] === 52) {
      if (star || !icon.naturalWidth || !c.globalAlpha)
        throw Error("Invalid guide");
      const pose = c.getTransform();
      const [x, y, w, h] = rect;
      const p = pose.transformPoint({ x: x + w / 2, y: y + h / 2 });
      star = [p.x, p.y, Math.atan2(pose.b, pose.a)];
    }
    image(icon, ...rect);
  };
  const move = c.moveTo.bind(c),
    stroke = c.stroke.bind(c);
  c.moveTo = (x, y) => {
    const point = c.getTransform().transformPoint({ x, y });
    first = [point.x, point.y];
    move(x, y);
  };
  c.stroke = (...args) => {
    // The wide underlay follows the remaining track, before its chevrons.
    if (c.lineWidth === 15) pending = first;
    stroke(...args);
  };

  function projected(path, time, overlay) {
    const [cx, cy] = overlay ? center : [960, 540];
    const scale = overlay ? radius : (radius * 490) / (radius + 62);
    let i = 0;
    while (i + 1 < path.length && path[i + 1][0] <= time) i++;
    const [a, x, y] = path[i],
      [b, u, v] = path[i + 1] ?? path[i];
    const f = time > a && b > a ? (time - a) / (b - a) : 0;
    return [
      cx + scale * ((1 - f) * x + f * u),
      cy + scale * ((1 - f) * y + f * v),
    ];
  }

  const summary = {
    lanes: rails.length,
    groups: rails.filter((n) => !n.lane).length,
    delayed_lanes: 0,
    before_head_samples: 0,
    waiting_samples: 0,
    samples: 0,
    maximum_star_error_px: 0,
    maximum_track_error_px: 0,
    maximum_wait_rotation_rad: 0,
  };
  for (const note of rails) {
    // Keep just this lane in the initialized board so that even overlapping
    // WiFi stars and branches are measured separately.
    const tap = heads.find(
      (n) => n.token === note.token && n.head === note.head,
    );
    data.notes.splice(0, data.notes.length, ...(tap ? [tap, note] : [note]));
    const { head, start, end, path, sweep, wait_time, slide_time } = note;
    if (!(
      Math.abs(head + wait_time - start) < 2e-7 &&
      Math.abs(start + slide_time - end) < 2e-7
    ))
      throw Error("Inconsistent timing for " + note.token);
    const late = sweep[0][0];
    if (late > start + 1e-6) summary.delayed_lanes++;
    const times = new Set([
      head,
      start,
      start + slide_time / 4,
      start + slide_time / 2,
      end,
    ]);
    if (start > head + 1e-6) {
      times.add((head + start) / 2);
      times.add(start - Math.min(0.001, wait_time / 4));
    }
    if (late > start + 1e-6) {
      times.add((start + late) / 2);
      times.add(late);
    }
    for (const overlay of [false, true]) {
      let angle;
      for (const t of Array.from(times).sort((a, b) => a - b)) {
        star = pending = first = null;
        sprites = 0;
        draw(t, [], overlay, false, true);
        if (!star || !pending || sprites !== 1)
          throw Error(
            "Missing or duplicated guide for " + note.token + " at " + t,
          );
        const [x, y] = projected(path, t, overlay);
        const [u, v] = projected(overlay ? sweep : path, t, overlay);
        const markerError = Math.hypot(star[0] - x, star[1] - y);
        const trackError = Math.hypot(pending[0] - u, pending[1] - v);
        angle ??= star[2];
        const delta = star[2] - angle;
        const spin =
          t <= start
            ? Math.abs(Math.atan2(Math.sin(delta), Math.cos(delta)))
            : 0;
        summary.samples++;
        if (t < start) summary.waiting_samples++;
        summary.maximum_star_error_px = Math.max(
          summary.maximum_star_error_px,
          markerError,
        );
        summary.maximum_track_error_px = Math.max(
          summary.maximum_track_error_px,
          trackError,
        );
        summary.maximum_wait_rotation_rad = Math.max(
          summary.maximum_wait_rotation_rad,
          spin,
        );
        if (!(markerError < 0.01 && trackError < 0.01 && spin < 1e-6))
          throw Error(
            JSON.stringify({
              song,
              token: note.token,
              t,
              head,
              start,
              late,
              overlay,
              markerError,
              trackError,
              spin,
            }),
          );
      }
      // Seek back across the handoff. Only the approaching TAP should
      // remain, or no sprite at all on a headless branch. This also
      // resets the board cursor before replacing the isolated notes.
      sprites = 0;
      star = null;
      draw(head - 0.001, [], overlay, false, true);
      if (star || sprites !== Number(!!tap))
        throw Error("Invalid tap before " + note.token);
      summary.before_head_samples++;
    }
  }
  return summary;
}

const ids = process.argv.slice(2);
const server = await serve(),
  browser = await launch();
try {
  const base = "http://127.0.0.1:" + server.address().port;
  const all = await (await fetch(base + "/songs")).json();
  if (ids.length === 1 && ids[0] === "--all-difficulties") {
    ids.length = 0;
    ids.push(
      ...all
        .filter((s) => ["v2_15nene_unit", "15nene_unit"].includes(s.model))
        .map((s) => s.id),
    );
    if (!ids.length)
      throw Error("Generate motions before checking slide timing");
  }
  if (!ids.length)
    ids.push("7-wonders-d5-v2", "tsunagite-d6-v2", "umiyuri-d5-v2");
  const page = await browser.newPage();
  await page.goto(base + "/?song=" + ids[0] + "&view=chart");
  const file = new URL("../live2d_maimai/frontend/chart.js", import.meta.url);
  const renderer_sha256 = createHash("sha256")
    .update(fs.readFileSync(file))
    .digest("hex");
  for (const song of ids) {
    if (!all.find((s) => s.id === song)?.verified)
      throw Error("Verify first: " + song);
    const folder = "artifacts/evidence/" + song + "/";
    const { motion_sha256, chart_sha256, slide_timing } = JSON.parse(
      fs.readFileSync(folder + "report.json", "utf8"),
    );
    const result = await page.evaluate(check, song);
    if (result.groups !== slide_timing.wait_ms.count)
      throw Error("Rail count mismatch for " + song);
    fs.writeFileSync(
      folder + "launches.json",
      JSON.stringify(
        {
          song,
          motion_sha256,
          chart_sha256,
          renderer_sha256,
          method:
            "Canvas transforms of each drawn star and remaining track in chart and overlay. Positions compared against independent interpolation at the head, during the wait, at launch, along the path and at the end, including delayed hand starts. A backward seek checks the approaching tap 1 ms before the head.",
          ...result,
          passed: true,
        },
        null,
        2,
      ) + "\n",
    );
    console.log(
      song,
      result.groups,
      "slides",
      result.samples,
      "draws",
      result.maximum_star_error_px.toFixed(5),
      "px",
    );
  }
} finally {
  server.close();
  await browser.close();
}
