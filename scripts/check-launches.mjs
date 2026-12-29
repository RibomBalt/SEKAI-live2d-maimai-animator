// Audit the actual Canvas draw calls, including the star rotation while waiting.
// The reference comes from the exported timed path, without the rendering clock.
import { createHash } from "node:crypto";
import fs from "node:fs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";

async function check({ song, brushes }) {
  const { board } = await import("/chart.js");
  const data = await (await fetch("/data/" + song + "/chart.json")).json();
  for (const { index, events } of brushes) data.notes[index].brushes = events;
  const { radius, center } = data.config;
  const canvas = document.createElement("canvas");
  canvas.width = 1920;
  canvas.height = 1080;
  const c = canvas.getContext("2d");
  const draw = await board(canvas, data);
  const rails = data.notes.filter((n) => n.slide);
  const heads = data.notes.filter((n) => n.kind === "star");
  const padded = new Map(
    data.notes.filter((n) => n.ex).map((n) => [n.glow, n.image]),
  );

  let star, first, pending, sprites, drawn, spriteName, trackColor;
  const image = c.drawImage.bind(c);
  c.drawImage = (icon, ...rect) => {
    // Only the approaching tap and this particular guide are on the
    // isolated board. Count all tap variants including BREAK and EX.
    sprites++;
    const source = padded.get(icon) ?? icon;
    spriteName = source.src.split("/").at(-1);
    if (drawn) {
      const [x, y, w, h] = rect;
      const transform = c.getTransform();
      const p = transform.transformPoint({ x: x + w / 2, y: y + h / 2 });
      // The cached EX sprite has 30% transparent padding on each side.
      // Measure the base icon at the same scale as an ordinary tap.
      const width = padded.has(icon) ? w / 1.6 : w;
      drawn.push([p.x, p.y, width * Math.hypot(transform.a, transform.b)]);
    }
    const diameter =
      (52 * radius * (data.config.preview?.note_size ?? 1.5)) / 340;
    if (
      /\/slide-head(?:-break|-each)?(?:-ex)?\.svg$/.test(source.src) &&
      !drawn &&
      Math.abs(rect[2] - diameter) < 1e-6
    ) {
      if (star || !icon.naturalWidth || !c.globalAlpha)
        throw Error("Invalid guide");
      const pose = c.getTransform();
      const [x, y, w, h] = rect;
      const p = pose.transformPoint({ x: x + w / 2, y: y + h / 2 });
      star = [p.x, p.y, Math.atan2(pose.b, pose.a)];
    }
    image(icon, ...rect);
  };
  let segments = [],
    bands;
  const begin = c.beginPath.bind(c),
    line = c.lineTo.bind(c);
  c.beginPath = () => {
    segments = [];
    begin();
  };
  c.lineTo = (x, y) => {
    if (segments.length) {
      const p = c.getTransform().transformPoint({ x, y });
      segments.at(-1).push([p.x, p.y]);
    }
    line(x, y);
  };
  const move = c.moveTo.bind(c),
    stroke = c.stroke.bind(c);
  c.moveTo = (x, y) => {
    const point = c.getTransform().transformPoint({ x, y });
    first = [point.x, point.y];
    segments.push([first]);
    move(x, y);
  };
  c.stroke = (...args) => {
    // The wide underlay follows the remaining track, before its chevrons.
    if (c.lineWidth === 15) {
      if (!["#35b8ff", "#ffd633", "#ff6b3d"].includes(c.strokeStyle))
        pending = first;
      else {
        trackColor = c.strokeStyle;
        bands = segments;
      }
    }
    if (c.lineWidth === 4) trackColor = c.strokeStyle;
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

  // Each WiFi band has three visible vertices, but there is just
  // one moving guide on the middle spoke. Audit each vertex against
  // the original lane, including an empty fan at the endpoint.
  function bandError(note, progress, overlay) {
    const { fan, lane } = note;
    const mid = fan.mid;
    const route = mid.sweep;
    const [x, y] = projected(route, progress, overlay);
    const [ax, ay] = projected(mid.path, mid.path[fan.shared - 1][0], overlay);
    const [ex, ey] = projected(mid.path, mid.end, overlay);
    const [u, v] = projected(note.path, note.end, overlay);
    const current =
      progress < route[fan.shared - 1][0]
        ? 0
        : Math.hypot(x - ax, y - ay) / Math.hypot(ex - ax, ey - ay);
    const expected = [];
    for (let k = 0; k < 10; k++) {
      const f = 0.13 + (k * 0.87) / 9;
      if (f > current + 1e-8)
        expected.push([ax + (u - ax) * f, ay + (v - ay) * f]);
    }
    if (
      !bands ||
      bands.length !== expected.length ||
      bands.some((row) => row.length !== 3)
    )
      throw Error(
        "Bad WiFi bands for " +
          note.token +
          " at " +
          progress +
          " (" +
          bands?.length +
          " vs " +
          expected.length +
          ")",
      );
    return Math.max(
      0,
      ...expected.map(([u, v], i) => {
        const [p, q] = bands[i][lane + 1];
        return Math.hypot(p - u, q - v);
      }),
    );
  }

  const summary = {
    lanes: rails.length,
    groups: rails.filter((n) => !n.lane).length,
    delayed_lanes: 0,
    clearing_pauses: 0,
    before_head_samples: 0,
    palettes: { normal: 0, each: 0, break: 0 },
    brush_samples: 0,
    waiting_samples: 0,
    samples: 0,
    maximum_star_error_px: 0,
    maximum_track_error_px: 0,
    maximum_wait_rotation_rad: 0,
  };
  // Trace the actual icon before impact, including the initial growth
  // at the inner ring. Playback speed and chart timestamps stay untouched.
  const { note_speed, note_size } = data.config.preview ?? {
    note_speed: 2.4,
    note_size: 1.5,
  };
  summary.approach = {
    note_speed,
    note_size,
    lead_seconds: 1.28 / note_speed,
    travel_seconds: 0.76 / note_speed,
    diameter_px: (64 * note_size * radius) / 340,
    samples: 0,
    maximum_error_px: 0,
  };
  const approach = summary.approach;
  const examples = ["tap", "star"]
    .map((kind) => data.notes.find((n) => n.kind === kind && !n.strike))
    .filter(Boolean);
  for (const n of examples) {
    data.notes.splice(0, data.notes.length, n);
    for (const overlay of [true, false]) {
      const [cx, cy] = overlay ? center : [960, 540];
      const zoom = overlay ? 1 : 490 / (radius + 62);
      const [, x, y] = n.path[0];
      for (const [remaining, fraction, growth] of [
        [1.281, 0, 0],
        [1.02, 0.24, 0.5],
        [0.76, 0.24, 1],
        [0.38, 0.62, 1],
        [0.001, 0.999, 1],
      ]) {
        drawn = [];
        draw(n.head - remaining / note_speed, [], overlay, false, true);
        if (drawn.length !== Number(growth > 0))
          throw Error("Unexpected approach visibility for " + n.token);
        if (drawn.length) {
          const [px, py, width] = drawn[0];
          const offset = radius * zoom * fraction;
          const error = Math.max(
            Math.hypot(px - cx - x * offset, py - cy - y * offset),
            Math.abs(width - approach.diameter_px * zoom * growth),
          );
          if (!(error < 0.01))
            throw Error(
              "Unexpected approach geometry for " + n.token + ": " + error,
            );
          approach.maximum_error_px = Math.max(
            approach.maximum_error_px,
            error,
          );
        }
        approach.samples++;
      }
    }
  }
  drawn = null;
  for (const note of rails) {
    // Keep just this lane in the initialized board so that even overlapping
    // WiFi stars and branches are measured separately.
    const tap = heads.find(
      (n) => n.token === note.token && n.head === note.head,
    );
    const guide = note.fan?.mid ?? note;
    data.notes.splice(0, data.notes.length, ...(tap ? [tap, guide] : [guide]));
    const { head, start, end, path, sweep, wait_time, slide_time } = guide;
    const flags = [...rails, ...heads]
      .filter((r) => r.head === head && r.token === note.token)
      .map((n) => n.flags)
      .join("");
    const tone = flags.includes("b")
      ? "break"
      : flags.includes("e")
        ? "each"
        : "normal";
    const expected = { normal: "#35b8ff", each: "#ffd633", break: "#ff6b3d" }[
      tone
    ];
    const imageName = (n) =>
      "slide-head" +
      (tone === "normal" ? "" : "-" + tone) +
      (tone !== "each" && n.flags.includes("x") ? "-ex" : "") +
      ".svg";
    summary.palettes[tone]++;
    if (!(
      Math.abs(head + wait_time - start) < 2e-7 &&
      Math.abs(start + slide_time - end) < 2e-7
    ))
      throw Error("Inconsistent timing for " + note.token);
    const late = sweep[0][0];
    if (late > start + 1e-6) summary.delayed_lanes++;
    const times = new Set([
      ...(note.brushes ?? []).flatMap(([at, until]) => [at, (at + until) / 2]),
      head,
      start,
      start + slide_time / 4,
      start + slide_time / 2,
      end,
    ]);
    // Inspect the interior of every real pause as well as both sides
    // of a handoff. Read it directly from the exported path.
    for (let i = 1; i < sweep.length; i++) {
      const [a, x, y] = sweep[i - 1];
      const [b, u, v] = sweep[i];
      if (x !== u || y !== v || b - a < 1 / 60) continue;
      summary.clearing_pauses++;
      for (const t of [a, (2 * a + b) / 3, (a + 2 * b) / 3, b]) times.add(t);
    }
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
        bands = star = pending = first = trackColor = spriteName = null;
        sprites = 0;
        draw(t, [], overlay, false, true);
        if (!star || !(note.fan ? bands : pending) || sprites !== 1)
          throw Error(
            "Missing or duplicated guide for " + note.token + " at " + t,
          );
        const [x, y] = projected(path, t, overlay);
        if (spriteName !== imageName(note) || trackColor !== expected)
          throw Error(
            "Bad guide/track palette for " +
              note.token +
              " " +
              spriteName +
              " " +
              trackColor,
          );
        let progress = t;
        if (overlay)
          for (const [at, until] of guide.brushes ?? [])
            if (at <= t) progress = Math.max(progress, until);
        if (progress > t) summary.brush_samples++;
        const [u, v] = projected(sweep, progress, overlay);
        const markerError = Math.hypot(star[0] - x, star[1] - y);
        const trackError = note.fan
          ? bandError(note, progress, overlay)
          : Math.hypot(pending[0] - u, pending[1] - v);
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
      if (tap && spriteName !== imageName(tap))
        throw Error("Bad star head palette for " + note.token);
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
    ids.push(...all.filter((s) => s.profile).map((s) => s.id));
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
    const {
      motion_sha256,
      chart_sha256,
      slide_timing,
      brushes = [],
    } = JSON.parse(fs.readFileSync(folder + "report.json", "utf8"));
    const result = await page.evaluate(check, { song, brushes });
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
