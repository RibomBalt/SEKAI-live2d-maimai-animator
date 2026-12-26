// Check the content of the encoded frames against fresh WebGL renders.
// The stream audit separately measures all timestamps and the audio clock.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

async function digest(file) {
  const hash = createHash("sha256");
  for await (const chunk of fs.createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

// The TOUCH HOLD body occupies little of the full frame. A gold-only
// sprite can pass the global error metric, so inspect all four sectors.
function holdColors(chart) {
  const { center, radius, preview } = chart.config;
  const offset = ((64 * (preview?.note_size ?? 1.5) * radius) / 340) * 0.21;
  return chart.notes
    .filter((n) => n.kind === "touch-hold")
    .map((n) => {
      const [a, x, y] = n.path[0];
      const b = n.path.at(-1)[0];
      return {
        token: n.token,
        frame: Math.round(30 * (a + b)),
        x: center[0] + x * radius,
        y: center[1] + y * radius,
        offset,
      };
    });
}

function checkHold(rgb, { token, frame, x, y, offset }) {
  const pixels = Buffer.from(rgb, "base64");
  const samples = [
    [0, -1],
    [1, 0],
    [-1, 0],
    [0, 1],
  ].map(([u, v]) => {
    const i = Math.floor((x + u * offset - 384) / 2);
    const j = Math.floor((y + v * offset) / 2);
    const p = (j * 576 + i) * 3;
    return Array.from(pixels.subarray(p, p + 3));
  });
  const [red, yellow, blue, green] = samples;
  const bright = (c, k) => c[k] > Math.max(...c.filter((_, i) => i !== k)) + 25;
  const passed =
    bright(red, 0) &&
    Math.min(yellow[0], yellow[1]) > yellow[2] + 50 &&
    bright(blue, 2) &&
    bright(green, 1);
  return { frame, token, red, yellow, blue, green, passed };
}

function picks(song, audit, report, holds) {
  const frames = new Set([0, audit.frames - 1, ...holds.map((h) => h.frame)]);
  // A separately encoded chunk always begins on a keyframe. Keep the
  // original fixed stride for audits written before variable chunks.
  const seams =
    audit.keyframes ??
    Array.from({ length: Math.ceil(audit.frames / 900) }, (_, i) => i * 900);
  for (const k of seams) {
    frames.add(k - 1);
    frames.add(k);
  }
  // Check fast travel, a sweep, a late stroke, a trill and a turn.
  // Sample both a beat of waiting and an explicit 872.1 ms wait around launch.
  // The center-to-button sweep spans two frames just before a dual slide.
  if (song === "7-wonders-d5" || song === "7-wonders-d5-v2") {
    for (const k of [300, 311, 321, 322, 330, 3524, 3525, 3526, 6690, 6960])
      frames.add(k);
    for (const t of [
      51.65, 86.25, 86.43, 86.61, 86.79, 88.214, 88.57, 88.93, 89.107, 91.25,
      91.43, 91.61, 91.79, 93.214, 93.57, 93.93, 94.107, 104.9, 105, 105.12,
      105.74, 106.45, 110.15, 110.8, 112.6, 113.95, 115.04, 115.32, 143.7,
      144.4, 144.65,
    ])
      frames.add(Math.round(t * 60));
  }
  for (const stroke of report.touch_strokes ?? []) {
    if (!stroke.wide) continue;
    for (
      let k = Math.floor(stroke.start * 60);
      k <= Math.ceil(stroke.end * 60);
      k++
    )
      frames.add(k);
  }
  if (song === "tsunagite-d6" || song === "tsunagite-d6-v2") {
    for (const k of [336, 374, 420, 624, 650, 675, 676, 681]) frames.add(k);
    // Each beat of the trill. Keep the intervening releases on the shared key.
    for (let j = 0; j < 24; j++)
      frames.add(Math.round(60 * (57.87956 + (j * 15) / 177.6)));
    for (let i = 0; i < 6; i++) {
      const t = 76.7984774 + (i * 120) / 177.6;
      for (const dt of [0, 7.5 / 177.6, 15 / 177.6])
        frames.add(Math.round(60 * (t + dt)));
    }
    for (const [a, b] of [
      [58.8, 59.16],
      [147.4, 147.75],
      [148.08, 148.43],
      [148.75, 149.1],
    ])
      for (let k = Math.floor(a * 60); k <= Math.ceil(b * 60); k++)
        frames.add(k);
    for (const t of [
      71.3931, 72.0687, 74.7715, 76.7985, 76.8829, 78.91, 80.2613, 82.2039,
      83.2174, 84.5687, 85.9201, 86.258,
    ])
      for (const delta of [-1, 0, 1]) frames.add(Math.round(t * 60) + delta);
  }
  // Decode every repeated strike on its actual nearest presentation frame.
  // Keep the other hand's release visible in that very same exposure.
  for (const group of report.jacks ?? [])
    for (const m of group.strikes)
      frames.add(m.nearest_frame ?? Math.round(m.at * 60));
  // Check every frame from the approach through the recovery for short
  // touch-fed arcs, including frames where the elbow changes direction.
  for (const arc of report.touch_slides ?? []) {
    if (arc.slide_ms >= 100) continue;
    const first = Math.ceil((arc.start - 0.05) * 60);
    const last = Math.floor((arc.end + 0.05) * 60);
    for (let k = first; k <= last; k++) frames.add(k);
  }
  const moments = [
    ...(report.palm_slides ?? []).flatMap((q) => [
      ...q.handoffs,
      ...q.passes.flatMap(([a, b]) => [a, (a + b) / 2, b]),
    ]),
    ...(report.hand_states?.gestures ?? []).flatMap(({ start: a, end: b }) => [
      a,
      (a + b) / 2,
      b,
    ]),
    ...(report.brushes ?? []).map(
      ({ events }) => Math.ceil(events[0][0] * 60) / 60,
    ),
    report.slide_timing?.strokes.find((q) => q.handoff_s != null)?.handoff_s,
    report.low_reaches?.find((q) => q.own_side && q.key === "4")?.at,
    report.low_reaches?.find((q) => q.own_side && q.key === "5")?.at,
    report.stepTime,
    report.frame60_misses[0]?.at,
    report.retimed[0]?.stroke_start,
    report.trills[0]?.start,
    {
      "tsunagite-d6": 120.75,
      "7-wonders-d5": 111.5,
      "umiyuri-d5": 80.82,
    }[song.replace(/-v2$/, "")],
  ];
  for (const t of moments)
    if (Number.isFinite(t)) frames.add(Math.round(t * 60));
  return Array.from(frames)
    .filter((k) => k >= 0 && k < audit.frames)
    .sort((a, b) => a - b);
}

function framesAt(file, indices) {
  // Decode from frame zero, counting decoded pictures, without seeking.
  // FFmpeg limits expression depth. Consecutive frames in a sweep can
  // exceed that limit even with a single song's selection.
  const ranges = [];
  for (const k of indices) {
    if (ranges.length && ranges.at(-1)[1] + 1 === k) ranges.at(-1)[1] = k;
    else ranges.push([k, k]);
  }
  function selection(a, b) {
    if (b - a === 1) {
      const [first, last] = ranges[a];
      return first === last
        ? "eq(n\\," + first + ")"
        : "between(n\\," + first + "\\," + last + ")";
    }
    const middle = (a + b) >> 1;
    return "(" + selection(a, middle) + "+" + selection(middle, b) + ")";
  }
  assert.ok(ranges.length);
  const select = selection(0, ranges.length);
  const bytes = 576 * 540 * 3;
  const data = execFileSync(
    "ffmpeg",
    [
      "-v",
      "error",
      "-xerror",
      "-threads",
      "3",
      "-filter_threads",
      "1",
      "-i",
      file,
      "-an",
      "-vf",
      "select=" + select + ",crop=1152:1080:384:0,scale=576:540:flags=area",
      "-fps_mode",
      "passthrough",
      "-pix_fmt",
      "rgb24",
      "-f",
      "rawvideo",
      "pipe:1",
    ],
    { maxBuffer: bytes * (indices.length + 1) },
  );
  assert.equal(data.length, bytes * indices.length);
  return (i) => data.subarray(bytes * i, bytes * (i + 1)).toString("base64");
}

function checkPicture({ rgb, frame, total }) {
  const data = Uint8Array.fromBase64(rgb);
  const width = 576,
    height = 540;
  const ctx = new OffscreenCanvas(width, height).getContext("2d", {
    willReadFrequently: true,
  });
  function reference(k) {
    const hands = demo.draw(k / 60);
    // Keep the two elbow regions separate. A problem in one sleeve should
    // not be diluted by the other arm, or by the rest of the foreground.
    const elbows =
      k === frame
        ? (demo.rig.joints ?? []).map(({ elbow: [x, y] }) => ({
            x,
            y,
            sum: 0,
            pixels: 0,
          }))
        : [];
    ctx.clearRect(0, 0, width, height);
    for (const id of ["model", "chart"]) {
      ctx.drawImage(
        document.getElementById(id),
        384,
        0,
        1152,
        1080,
        0,
        0,
        width,
        height,
      );
    }
    const buf = ctx.getImageData(0, 0, width, height).data;
    let pixels = 0,
      sum = 0,
      palmPixels = 0,
      palmSum = 0;
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        const i = y * width + x;
        // Keep the background out of the comparison.
        if (buf[4 * i + 3] < 253) continue;
        const d =
          (Math.abs(buf[4 * i] - data[3 * i]) +
            Math.abs(buf[4 * i + 1] - data[3 * i + 1]) +
            Math.abs(buf[4 * i + 2] - data[3 * i + 2])) /
          3;
        sum += d;
        pixels++;
        if (
          hands.some(
            ([u, v]) => (2 * x + 384 - u) ** 2 + (2 * y - v) ** 2 < 112 ** 2,
          )
        ) {
          palmSum += d;
          palmPixels++;
        }
        for (const elbow of elbows) {
          if (
            (2 * x + 384 - elbow.x) ** 2 + (2 * y - elbow.y) ** 2 <
            112 ** 2
          ) {
            elbow.sum += d;
            elbow.pixels++;
          }
        }
      }
    return {
      hands,
      pixels,
      palmPixels,
      rgb_mae: sum / pixels,
      hand_rgb_mae: palmSum / palmPixels,
      elbows: elbows.map(({ pixels, sum }, i) => ({
        hand: "RL"[i],
        pixels,
        rgb_mae: pixels ? sum / pixels : null,
      })),
    };
  }
  const { hands, ...now } = reference(frame);
  const neighbors = [];
  for (const k of [frame - 1, frame + 1]) {
    if (k < 0 || k >= total) continue;
    const next = reference(k);
    const motion = Math.max(
      ...hands.map(([x, y], i) =>
        Math.hypot(x - next.hands[i][0], y - next.hands[i][1]),
      ),
    );
    neighbors.push({
      frame: k,
      step_px: motion,
      rgb_mae: next.rgb_mae,
      hand_rgb_mae: next.hand_rgb_mae,
    });
  }
  const passed =
    now.pixels > 10000 &&
    now.palmPixels > 700 &&
    now.rgb_mae < 13 &&
    now.hand_rgb_mae < 18 &&
    now.elbows.every((e) => e.pixels > 700 && e.rgb_mae < 18) &&
    neighbors.every((q) => q.step_px < 36 || q.hand_rgb_mae > now.hand_rgb_mae);
  return { frame, ...now, neighbors, passed };
}

const songs = process.argv.slice(2);
if (!songs.length)
  throw Error("Supply one or more song IDs after maimai audit");
const server = await serve();
const browser = await launch();
try {
  for (const song of songs) {
    const src = "artifacts/videos/" + song + ".mp4",
      folder = "artifacts/evidence/" + song + "/";
    const audit = JSON.parse(fs.readFileSync(folder + "video.json", "utf8"));
    const report = JSON.parse(fs.readFileSync(folder + "report.json", "utf8"));
    assert.ok(audit.passed && report.passed && audit.frames === report.frames);
    assert.equal(audit.video_sha256, await digest(src));
    assert.equal(audit.reference_motion_sha256, report.motion_sha256);
    assert.equal(audit.reference_chart_sha256, report.chart_sha256);
    const page = await browser.newPage();
    const base = "http://127.0.0.1:" + server.address().port;
    const catalog = await (await page.request.get(base + "/songs")).json();
    assert.ok(
      catalog.find((s) => s.id === song)?.verified,
      "Record needs fresh motion verification",
    );
    const files = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"))[song]
      .files;
    const holds = holdColors(
      JSON.parse(fs.readFileSync(files["chart.json"], "utf8")),
    );
    const indices = picks(song, audit, report, holds);
    const read = framesAt(src, indices);
    const colors = holds.map((h) =>
      checkHold(read(indices.indexOf(h.frame)), h),
    );
    for (const c of colors) if (!c.passed) console.warn(song, c);
    await page.goto(base + "/?song=" + encodeURIComponent(song));
    await page.waitForFunction(() => window.demo || window.failure);
    assert.equal(await page.evaluate(() => window.failure), undefined);
    const checks = [];
    for (const [i, frame] of indices.entries()) {
      const row = await page.evaluate(checkPicture, {
        rgb: read(i),
        frame,
        total: audit.frames,
      });
      checks.push(row);
      if (!row.passed) console.warn(song, row);
    }
    await page.close();
    const elbows = checks.flatMap((q) => q.elbows);
    const result = {
      song,
      video_sha256: audit.video_sha256,
      motion_sha256: report.motion_sha256,
      chart_sha256: report.chart_sha256,
      method:
        "MP4 pictures selected by decoded frame index vs new Cubism and chart renders at frame / 60. Center 1152 x 1080 at half size. Only foreground alpha >= 253. Mean absolute RGB differences in 0 to 255 for the foreground, within 112 full-size pixels of either palm, and separately around each available elbow. Neighbors with at least 36 px displacement must match worse in their own hand regions.",
      touch_hold_colors: colors,
      passed: checks.every((c) => c.passed) && colors.every((c) => c.passed),
      max_rgb_mae: Math.max(...checks.map((q) => q.rgb_mae)),
      max_hand_rgb_mae: Math.max(...checks.map((q) => q.hand_rgb_mae)),
      max_elbow_rgb_mae: elbows.length
        ? Math.max(...elbows.map((e) => e.rgb_mae))
        : null,
      moving_neighbors: checks
        .flatMap((c) => c.neighbors)
        .filter((q) => q.step_px >= 36).length,
      checks,
    };
    fs.writeFileSync(
      folder + "pictures.json",
      JSON.stringify(result, null, 2) + "\n",
    );
    console.log(
      song,
      checks.length,
      "frames, maximum foreground, hand and elbow RGB MAE",
      result.max_rgb_mae,
      result.max_hand_rgb_mae,
      result.max_elbow_rgb_mae,
      "moving neighbors",
      result.moving_neighbors,
    );
    assert.ok(result.passed);
  }
} finally {
  await browser.close();
  server.close();
}
