// Run after maimai alpha. Decode the files and measure the reconstruction
// against fresh, uncompressed RGBA layers in the actual browser.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const [song, layer = "model", ...options] = process.argv.slice(2);
const native = options.includes("--native"),
  clip = options.includes("--clip");
const stem = `artifacts/evidence/${song}/alpha-${native ? "native-" : ""}${layer}${clip ? "-clip" : ""}`;
const report = JSON.parse(fs.readFileSync(stem + ".json", "utf8"));
const outputs = Object.entries(report.outputs);
const frames = report.frames;
for (const [key, output] of outputs) {
  const vp9 = key === "webm";
  const progress = execFileSync(
    "ffmpeg",
    [
      "-loglevel",
      "error",
      "-xerror",
      "-threads",
      "3",
      ...(vp9 ? ["-c:v", "libvpx-vp9"] : []),
      "-i",
      output.path,
      ...(vp9 ? ["-vf", "alphaextract"] : []),
      "-fps_mode",
      "passthrough",
      "-progress",
      "pipe:1",
      "-nostats",
      "-f",
      "null",
      "-",
    ],
    { encoding: "utf8" },
  );
  const count = Number([...progress.matchAll(/^frame=(\d+)/gm)].at(-1)?.[1]);
  assert.equal(count, frames, output.path);
  assert.equal(fs.statSync(output.path).size, output.bytes);
  console.log(output.path, count, "frames decoded");
}
const browser = await launch();
const server = await serve();
try {
  const page = await browser.newPage();
  await page.goto(
    "http://127.0.0.1:" +
      server.address().port +
      "/?song=" +
      encodeURIComponent(song) +
      (native ? "&rig=native" : "") +
      (layer === "chart" ? "&view=chart" : ""),
  );
  await page.waitForFunction(() => window.demo || window.failure);
  await page.evaluate(() => {
    if (window.failure) throw Error(window.failure);
    const picker = document.createElement("input");
    picker.id = "checkFiles";
    picker.type = "file";
    picker.multiple = true;
    document.body.append(picker);
  });
  await page.setInputFiles(
    "#checkFiles",
    outputs.map(([, o]) => o.path),
  );
  const result = await page.evaluate(
    async ({ layer, start, frames, keys, seam }) => {
      const width = 1920,
        height = 1080;
      const canvas = (w = width, h = height) => {
        const el = document.createElement("canvas");
        el.width = w;
        el.height = h;
        return el.getContext("2d", { willReadFrequently: true });
      };
      const files = document.querySelector("#checkFiles").files;
      const tracks = {};
      const capture = {};
      for (const [i, key] of keys.entries()) {
        const v = document.createElement("video");
        v.muted = true;
        v.preload = "auto";
        await new Promise((resolve, reject) => {
          v.onloadeddata = resolve;
          v.onerror = () => reject(Error(v.error.message));
          v.src = URL.createObjectURL(files[i]);
        });
        if (
          v.videoWidth !== width ||
          v.videoHeight !== height ||
          Math.abs(v.duration - frames / 60) > 0.002
        )
          throw Error("Unexpected dimensions or duration in " + files[i].name);
        tracks[key] = v;
        capture[key] = canvas();
      }
      const source = canvas(),
        pair = canvas();
      const candidates = {};
      if (tracks.webm) candidates.webm = capture.webm;
      if (tracks.color) candidates["mp4-pair"] = pair;
      const stats = {},
        examples = [];
      for (const key of Object.keys(candidates))
        stats[key] = {
          total: 0,
          edgeCount: 0,
          edgeError: 0,
          opacityError: 0,
          visibleCount: 0,
          compositeError: 0,
          peak: 0,
        };
      const indices = [
        ...new Set([
          0,
          Math.floor(frames * 0.3),
          Math.floor(frames * 0.5),
          Math.floor(frames * 0.8),
          frames - 1,
          ...(seam ? [seam - 1, seam, Math.min(frames - 1, seam + 1)] : []),
        ]),
      ].sort((a, b) => a - b);
      const picture = canvas(480 * (1 + Object.keys(candidates).length), 852);
      function column(ctx, column, title) {
        const c = picture,
          x = column * 480;
        c.save();
        c.translate(x, 0);
        c.fillStyle = "#141929";
        c.fillRect(0, 0, 480, 852);
        c.font = '600 23px "Noto Sans CJK SC",sans-serif';
        c.fillStyle = "#d7f8ed";
        c.fillText(title, 19, 39);
        c.beginPath();
        c.rect(8, 64, 464, 550);
        c.clip();
        for (let i = 0; i < 464; i += 28)
          for (let j = 0; j < 550; j += 28) {
            c.fillStyle = (i / 28 + j / 28) % 2 ? "#d4dbe6" : "#f9fafb";
            c.fillRect(8 + i, 64 + j, 28, 28);
          }
        c.drawImage(ctx.canvas, 504, 0, 912, 1080, 8, 64, 464, 550);
        c.restore();
        // Show the same small crop twice at 1:1 over light and dark backdrops.
        c.save();
        c.translate(x + 8, 626);
        c.fillStyle = "#ffeddb";
        c.fillRect(0, 0, 228, 212);
        c.fillStyle = "#1f3249";
        c.fillRect(236, 0, 228, 212);
        const [left, top] = layer === "chart" ? [730, 600] : [746, 210];
        for (const u of [0, 236])
          c.drawImage(ctx.canvas, left, top, 228, 212, u, 0, 228, 212);
        c.restore();
      }
      for (const frame of indices) {
        await Promise.all(
          Object.entries(tracks).map(async ([key, v]) => {
            const ctx = capture[key];
            await new Promise((resolve, reject) => {
              v.onseeked = resolve;
              v.onerror = () => reject(Error(v.error.message));
              v.currentTime = (frame + 0.25) / 60;
            });
            ctx.clearRect(0, 0, width, height);
            ctx.drawImage(v, 0, 0);
          }),
        );
        demo.drawLayers(start + frame / 60, layer);
        source.clearRect(0, 0, width, height);
        if (layer !== "chart")
          source.drawImage(document.querySelector("#model"), 0, 0);
        if (layer !== "model")
          source.drawImage(document.querySelector("#chart"), 0, 0);
        const ref = source.getImageData(0, 0, width, height).data;
        if (tracks.color) {
          const rgb = capture.color.getImageData(0, 0, width, height);
          const mask = capture.mask.getImageData(0, 0, width, height).data;
          for (let i = 0; i < mask.length; i += 4)
            rgb.data[i + 3] = Math.round(
              0.2126 * mask[i] + 0.7152 * mask[i + 1] + 0.0722 * mask[i + 2],
            );
          pair.putImageData(rgb, 0, 0);
        }
        const example = { frame };
        if (frame === Math.floor(frames * 0.3)) column(source, 0, "原始 RGBA");
        let col = 1;
        for (const [key, ctx] of Object.entries(candidates)) {
          const data = ctx.getImageData(0, 0, width, height).data;
          if (data[3] > 2 || data.at(-1) > 2)
            throw Error("Opaque corner in " + key);
          const s = stats[key];
          const before = s.opacityError;
          for (let i = 0; i < ref.length; i += 4) {
            const a = ref[i + 3],
              b = data[i + 3],
              delta = Math.abs(a - b);
            s.total++;
            s.opacityError += delta;
            s.peak = Math.max(s.peak, delta);
            if (a > 0 && a < 255) {
              s.edgeCount++;
              s.edgeError += delta;
            }
            if (a > 0) {
              s.visibleCount++;
              for (let lane = i; lane < i + 3; lane++) {
                const d = ref[lane] * a - data[lane] * b;
                s.compositeError +=
                  (Math.abs(d) + Math.abs(d + 255 * (b - a))) / 510;
              }
            }
          }
          example[key] = (s.opacityError - before) / (width * height);
          if (frame === Math.floor(frames * 0.3))
            column(
              ctx,
              col++,
              key === "webm" ? "WebM · VP9 Alpha" : "MP4 · 彩色 + 亮度蒙版",
            );
        }
        examples.push(example);
      }
      const summary = {};
      for (const [key, s] of Object.entries(stats)) {
        summary[key] = {
          alpha_mae: s.opacityError / s.total,
          partial_alpha_mae: s.edgeError / s.edgeCount,
          maximum_alpha_error: s.peak,
          visible_rgb_mae_over_black_and_white:
            s.compositeError / (3 * s.visibleCount),
        };
      }
      return {
        summary,
        examples,
        image: picture.canvas.toDataURL("image/jpeg", 0.96).split(",")[1],
      };
    },
    {
      layer,
      start: report.start,
      frames,
      seam: report.windows[1]?.[0],
      keys: outputs.map(([key]) => key),
    },
  );
  const { image, ...data } = result;
  fs.writeFileSync(stem + "-check.jpg", Buffer.from(image, "base64"));
  console.log(data.summary);
  for (const s of Object.values(data.summary)) {
    assert(
      s.alpha_mae < 1 &&
        s.partial_alpha_mae < 10 &&
        s.visible_rgb_mae_over_black_and_white < 8,
      "Reconstruction error too high",
    );
  }
  fs.writeFileSync(
    stem + "-check.json",
    JSON.stringify(
      { song, layer, native, frames, decoded: true, ...data },
      null,
      2,
    ) + "\n",
  );
} finally {
  await browser.close();
  server.close();
}
