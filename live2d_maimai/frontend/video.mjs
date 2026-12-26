import { createHash } from "node:crypto";
import { spawn, execFileSync } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs";
import path from "node:path";

function complete(file, frames) {
  if (!fs.existsSync(file)) return false;
  try {
    const count = execFileSync("ffprobe", [
      "-v",
      "error",
      "-select_streams",
      "v:0",
      "-count_packets",
      "-show_entries",
      "stream=nb_read_packets",
      "-of",
      "json",
      file,
    ]);
    return Number(JSON.parse(count).streams[0].nb_read_packets) === frames;
  } catch {
    return false;
  }
}

export async function exportVideo(
  page,
  sid,
  dest,
  start = 0,
  seconds = Infinity,
) {
  const files = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"))[sid]
    .files;
  const length = await page.evaluate(async () => {
    // Cache the static backdrop. Composite both original canvases at native resolution.
    const out = document.createElement("canvas");
    out.width = 1920;
    out.height = 1080;
    const ctx = out.getContext("2d", {
      alpha: false,
      willReadFrequently: true,
    });
    const gradient = ctx.createRadialGradient(960, 540, 0, 960, 540, 850);
    gradient.addColorStop(0, "#43455e");
    gradient.addColorStop(1, "#181a2c");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 1920, 1080);
    const url = document.querySelector("#back").style.backgroundImage;
    if (url) {
      const bg = new Image();
      bg.src = url.slice(5, -2);
      await bg.decode();
      ctx.save();
      ctx.globalAlpha = 0.34;
      ctx.filter = "blur(52px)";
      ctx.drawImage(bg, -288, -708, 2496, 2496);
      ctx.restore();
    }
    const base = await createImageBitmap(out);
    window.frame = (t) => {
      demo.draw(t);
      ctx.drawImage(base, 0, 0);
      ctx.drawImage(document.querySelector("#model"), 0, 0);
      ctx.drawImage(document.querySelector("#chart"), 0, 0);
      return out.toDataURL("image/jpeg", 0.95).split(",")[1];
    };
    return demo.data.duration;
  });
  const duration = Math.min(length - start, seconds);
  if (!(start >= 0 && duration > 0)) throw Error("Invalid time range");
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  // Only finalized chunks are reusable. Include all inputs that can affect a frame.
  const rig = new URL(page.url()).searchParams.get("rig") ?? "cabinet";
  const hash = createHash("sha256").update(
    JSON.stringify([start, duration, rig]),
  );
  for (const file of [
    ...Object.values(files),
    "public/live2dcubismcore.min.js",
    ...fs.globSync("maimai-assets/assets/*.svg"),
    ...fs.globSync("live2d_maimai/frontend/*.{js,mjs,html,css}"),
  ].sort()) {
    hash.update(fs.readFileSync(file));
  }
  const key = hash.digest("hex").slice(0, 24);
  const folder = path.join("artifacts/tmp", key);
  fs.mkdirSync(folder, { recursive: true });
  const frames = Math.max(1, Math.ceil(duration * 60 - 1e-8));
  const chunkSize = 900;
  const chunks = [];
  for (let from = 0; from < frames; from += chunkSize) {
    const last = Math.min(frames, from + chunkSize);
    const name = from + ".mp4";
    chunks.push("file '" + name + "'");
    const chunk = path.join(folder, name);
    if (complete(chunk, last - from)) {
      console.log(sid, "reuse", from, last);
      continue;
    }
    const temp = chunk + ".part.mp4";
    const proc = spawn(
      "ffmpeg",
      [
        "-loglevel",
        "error",
        "-y",
        "-f",
        "image2pipe",
        "-framerate",
        "60",
        "-vcodec",
        "mjpeg",
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        "-video_track_timescale",
        "60000",
        temp,
      ],
      { stdio: ["pipe", "ignore", "inherit"] },
    );
    const done = once(proc, "close");
    try {
      for (let i = from; i < last; i++) {
        const data = await page.evaluate(
          (t) => window.frame(t),
          start + i / 60,
        );
        if (proc.exitCode !== null) throw Error("ffmpeg stopped");
        if (!proc.stdin.write(Buffer.from(data, "base64")))
          await once(proc.stdin, "drain");
        if ((i + 1) % 300 === 0) console.log(sid, i + 1, "/", frames);
      }
    } finally {
      proc.stdin.end();
    }
    const [code] = await done;
    if (code !== 0) throw Error("ffmpeg exited " + code);
    if (!complete(temp, last - from)) throw Error("Incomplete chunk");
    fs.renameSync(temp, chunk);
    console.log(sid, "saved", from, last);
  }
  const list = path.join(folder, "chunks.txt");
  fs.writeFileSync(list, chunks.join("\n") + "\n");
  // Join exact 15-second boundaries and encode one continuous audio track.
  execFileSync(
    "ffmpeg",
    [
      "-loglevel",
      "error",
      "-y",
      "-f",
      "concat",
      "-i",
      list,
      "-ss",
      String(start),
      "-t",
      String(duration),
      "-i",
      files["track.mp3"],
      "-map",
      "0:v",
      "-map",
      "1:a",
      "-c:v",
      "copy",
      "-c:a",
      "aac",
      "-b:a",
      "192k",
      "-movflags",
      "+faststart",
      dest,
    ],
    { stdio: "inherit" },
  );
  // Python validates the final streams before reclaiming these files.
  fs.writeFileSync(dest + ".cache", key);
}
