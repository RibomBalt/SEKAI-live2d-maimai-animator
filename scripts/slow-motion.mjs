import { spawn, execFileSync } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs";

// A diagnostic at 1/4 speed. Evaluate the motion at four times the normal
// sampling rate so taps between presentation frames are visible, too.
export async function slowMotion(page, song, report) {
  const run = report.jacks.find((g) => g.strikes.length === 17);
  const arcs = report.touch_slides.filter(
    (q) => q.end < run.start && q.start > run.start - 4,
  );
  const start = Math.floor((arcs[0].start - 0.36) * 4) / 4;
  const count = Math.ceil((run.end + 0.28 - start) * 240);
  await page.evaluate(
    ({ run, arcs, start }) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1080;
      const c = canvas.getContext("2d", {
        alpha: false,
        willReadFrequently: true,
      });
      const {
        radius,
        center: [cx, cy],
      } = demo.data.config;
      const x = cx - 420;
      const bg = c.createRadialGradient(x, 510, 0, x, 510, 720);
      bg.addColorStop(0, "#344567");
      bg.addColorStop(1, "#131d32");
      const colors = ["#6df7da", "#ff7d9c"];
      const label = (
        str,
        x,
        y,
        color = "#f7fdff",
        size = 25,
        align = "left",
      ) => {
        c.fillStyle = color;
        c.font = "600 " + size + 'px "Noto Sans CJK SC", sans-serif';
        c.textAlign = align;
        c.fillText(str, x, y);
      };
      const circle = (x, y, r, stroke, width, fill) => {
        c.beginPath();
        c.arc(x, y, r, 0, Math.PI * 2);
        c.strokeStyle = stroke;
        c.lineWidth = width;
        c.stroke();
        if (fill) {
          c.fillStyle = fill;
          c.fill();
        }
      };
      document.getElementById("dots").checked = false;
      window.slowFrame = (frame) => {
        const t = start + frame / 240;
        const palms = demo.draw(t);
        c.fillStyle = bg;
        c.fillRect(0, 0, 1080, 1080);
        circle(x, cy, radius, "#9cb8df88", 3);
        for (let k = 0; k < 8; k++) {
          const a = ((k + 0.5) * Math.PI) / 4;
          label(
            k + 1,
            x + (radius + 28) * Math.sin(a),
            cy - (radius + 28) * Math.cos(a) + 8,
            "#b3c7da",
            21,
            "center",
          );
        }
        c.drawImage(document.getElementById("model"), -420, 0);
        const hit = run.strikes.findLastIndex((m) => t >= m.at - 1 / 480);
        const current =
          hit >= 0 && t < run.end + 0.08 ? run.strikes[hit] : null;
        const sweep = arcs.find(
          (q) => t >= q.start - 1 / 480 && t <= q.end + 0.045,
        );
        for (const [i, [px, py]] of palms.entries()) {
          const color = colors[i];
          if (current?.hand === "RL"[i] && t - current.at <= 1 / 120) {
            circle(px - 420, py, 24, "#151e32", 9);
            circle(px - 420, py, 24, color, 5);
          }
          circle(px - 420, py, 7, "#101a31", 4, color);
        }
        c.fillStyle = "#101929dd";
        c.fillRect(0, 0, 1080, 76);
        label("系ぎて   /   Re:MASTER", 34, 49);
        label("0.25×", 1046, 49, "#78e7d9", 27, "right");
        label(t.toFixed(4) + " s", 540, 49, "#ebf4fc", 25, "center");
        c.fillStyle = "#101929ed";
        c.fillRect(0, 997, 1080, 83);
        label("R   右手", 34, 1048, colors[0]);
        label("L   左手", 1046, 1048, colors[1], 25, "right");
        let desc = "星头与等待";
        if (current) {
          const surface = current.pad.startsWith("A") ? "内屏" : "外键";
          desc = `${hit + 1} / ${run.strikes.length}    ${current.hand}  ${surface} ${current.pad}`;
        } else if (sweep) {
          if (t < sweep.stroke_start) desc = "触摸";
          else desc = t < sweep.end ? "双星划动" : "到达终点";
        } else if (t > run.end) desc = "接下一拍";
        else if (t > arcs.at(-1).end) desc = "准备纵连";
        label(
          desc,
          540,
          1048,
          current ? colors["RL".indexOf(current.hand)] : "#f7fdff",
          29,
          "center",
        );
        return canvas.toDataURL("image/jpeg", 0.95).split(",")[1];
      };
    },
    { run, arcs, start },
  );
  fs.mkdirSync("artifacts/videos", { recursive: true });
  const dest =
    "artifacts/videos/technique-slow-" +
    (song.endsWith("-v2") ? "v2-unit" : "15nene-unit") +
    ".mp4";
  const temp = "tmp/slow-" + song + "-" + process.pid + ".mp4";
  const writer = spawn(
    "ffmpeg",
    [
      "-nostdin",
      "-v",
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
      "-preset",
      "veryfast",
      "-threads",
      "3",
      "-pix_fmt",
      "yuv420p",
      "-crf",
      "16",
      "-movflags",
      "+faststart",
      temp,
    ],
    { stdio: ["pipe", "ignore", "inherit"] },
  );
  const done = once(writer, "close");
  try {
    for (let k = 0; k < count; k++) {
      const data = await page.evaluate((i) => window.slowFrame(i), k);
      if (writer.exitCode !== null) throw Error("Encoding stopped at " + k);
      if (!writer.stdin.write(Buffer.from(data, "base64")))
        await once(writer.stdin, "drain");
      if ((k + 1) % 240 === 0) console.log(song, k + 1, "/", count);
    }
  } finally {
    writer.stdin.end();
  }
  const [code] = await done;
  if (code !== 0) throw Error("Slow-motion export failed");
  verifySlowMotion(temp, count);
  fs.renameSync(temp, dest);
  console.log(dest, start, count);
}

export function verifySlowMotion(temp, count) {
  const actual = execFileSync("ffprobe", [
    "-v",
    "error",
    "-count_frames",
    "-select_streams",
    "v:0",
    "-show_entries",
    "stream=nb_read_frames,width,height,r_frame_rate",
    "-of",
    "json",
    temp,
  ]);
  const [stream] = JSON.parse(actual).streams;
  if (
    !stream ||
    Number(stream.nb_read_frames) !== count ||
    stream.width !== 1080 ||
    stream.height !== 1080 ||
    stream.r_frame_rate !== "60/1"
  ) {
    throw Error("Incomplete slow-motion playback");
  }
}
