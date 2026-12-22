// Draw each version using its own Cubism rig and generated arm compensation.
// The reference is either the neutral body or a performance on the original slide clock.
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const [folder, song] = process.argv.slice(2);
const read = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const contacts = read("tmp/" + song + ".contacts.json");
const mode = song.startsWith("7-wonders-") ? "clock" : "posture";
const taps =
  mode === "clock"
    ? []
    : [110.413, 134.991, 140.988].map((stamp) => {
        const tap = contacts.find(
          (c) => c.kind === "tap" && Math.abs(c.at - stamp) < 0.0006,
        );
        if (!tap) throw Error("Missing pose sample at " + stamp);
        return tap;
      });

async function setup({ song, motion, config }) {
  if (window.failure) throw Error(window.failure);
  const { loadModel } = await import("/core.js");
  const { player, renderer } = await import("/renderer.js");
  const url = "/data/" + song + "/";
  const { textures } = (await (await fetch("/songs")).json()).find(
    (row) => row.id === song,
  );
  const rig = loadModel(
    await (await fetch(url + "model.moc3")).arrayBuffer(),
    config.arms,
  );
  const off = player(rig, motion, config);
  const neutral = document.createElement("canvas");
  neutral.width = 1920;
  neutral.height = 1080;
  const render = await renderer(
    neutral,
    rig,
    textures.map((x) => url + x),
    config,
  );

  window.reference = { off, render, rig, neutral, config };
}

function sheet(taps) {
  const { off, render, rig, neutral, config } = window.reference;
  const clocks = !taps.length;
  const out = document.createElement("canvas");
  out.width = clocks ? 2000 : 1800;
  out.height = clocks ? 1150 : 1274;
  const ctx = out.getContext("2d");
  ctx.fillStyle = "#10162a";
  ctx.fillRect(0, 0, out.width, out.height);
  const write = (x, y, s, size = 22, color = "#f3f7ff") => {
    ctx.fillStyle = color;
    ctx.font = "600 " + size + 'px "Noto Sans CJK SC", sans-serif';
    ctx.fillText(s, x, y);
  };
  if (clocks) {
    const rail = demo.data.notes.find(
      (n) =>
        n.token === "5-8[8:1]" &&
        n.kind === "slide" &&
        Math.abs(n.start - 58.75) < 1e-5,
    );
    if (Math.abs(rail.sweep[0][0] - 58.79) > 1e-5)
      throw Error("Expected a 40 ms delay");
    const [cx, cy] = config.center;
    const key = ([, x, y]) => [cx + x * config.radius, cy + y * config.radius];
    const targets = [[cx, cy], key(rail.path[0]), key(rail.path.at(-1))];
    const colors = ["#82f8e2", "#ff92c7"];
    write(26, 48, demo.data.title + "   /   中心触摸与双滑起划", 32);
    write(1200, 46, "R   角色右手", 24, colors[0]);
    write(1420, 46, "L   角色左手", 24, colors[1]);
    write(1640, 46, "右掌目标半径   24 px", 24);
    const moments = [3524 / 60, 3525 / 60, 3526 / 60, rail.end];
    const labels = ["扫过中心", "1、5 键谱面时刻", "下一帧", "同一终点时刻"];
    for (const [j, label] of ["原谱起划", "错位起划"].entries()) {
      let previous;
      for (const [i, t] of moments.entries()) {
        const pair = j ? demo.draw(t) : off(t);
        if (!j) render();
        const x = i * 500 + 10,
          y = 120 + j * 495;
        if (!j) write(x + 10, 94, t.toFixed(4) + " s    /    " + labels[i], 24);
        ctx.save();
        ctx.translate(x, y);
        ctx.fillStyle = "#252d45";
        ctx.fillRect(0, 0, 480, 432);
        ctx.scale(0.4, 0.4);
        ctx.translate(-360, 0);
        ctx.drawImage(j ? document.getElementById("model") : neutral, 0, 0);
        ctx.strokeStyle = "#d8eff78a";
        ctx.lineWidth = 4;
        ctx.setLineDash([12, 9]);
        ctx.beginPath();
        ctx.arc(cx, cy, config.radius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
        for (const point of targets) {
          ctx.beginPath();
          ctx.arc(...point, 24, 0, Math.PI * 2);
          ctx.strokeStyle = "#12162a";
          ctx.lineWidth = 11;
          ctx.stroke();
          ctx.strokeStyle = "#fdf1bb";
          ctx.lineWidth = 5;
          ctx.stroke();
        }
        pair.forEach((point, h) => {
          ctx.fillStyle = colors[h];
          ctx.strokeStyle = "#12162a";
          ctx.lineWidth = 5;
          ctx.beginPath();
          ctx.arc(...point, 12, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        });
        ctx.restore();
        const [a, b] = pair[0];
        let text;
        if (!i)
          text =
            label +
            "    /    " +
            (j ? rail.sweep[0][0] : rail.start).toFixed(3) +
            " s 开始划动";
        else if (i == 3)
          text =
            "右掌尾点误差   " +
            Math.hypot(a - targets[2][0], b - targets[2][1]).toFixed(2) +
            " px";
        else
          text =
            "右掌移动   " +
            Math.hypot(a - previous[0], b - previous[1]).toFixed(1) +
            " px";
        write(x + 10, y + 469, text, 24, j ? colors[0] : "#fbdfac");
        previous = pair[0];
      }
    }
    return out.toDataURL("image/jpeg", 0.94).split(",")[1];
  }
  write(24, 47, demo.data.title + "   /   重心与掌心", 32);
  write(
    830,
    45,
    "上排关闭身体与表情    ·    下排启用联动    ·    圆环半径 24 px",
    24,
    "#9eecdf",
  );
  const center = (joints) =>
    [0, 1].map((i) => (joints[0].shoulder[i] + joints[1].shoulder[i]) / 2);
  for (const [i, c] of taps.entries()) {
    const h = "RL".indexOf(c.hand);
    const palm = off(c.at)[h];
    render();
    const [x0, y0] = center(rig.joints);
    const active = demo.draw(c.at)[h];
    const [x, y] = center(demo.rig.joints);
    const note = demo.data.notes.find(
      (n) =>
        n.token === c.token &&
        n.kind === c.kind &&
        Math.abs(n.start - c.start) < 1e-5,
    );
    const [tx, ty] = note.path[0]
      .slice(-2)
      .map((z, j) => config.center[j] + config.radius * z);
    const color = h === 0 ? "#82f8e2" : "#ff92c7";
    const gap = Math.hypot(active[0] - palm[0], active[1] - palm[1]);
    if (Math.hypot(active[0] - tx, active[1] - ty) > 2 || gap > 1)
      throw Error("Unexpected hit difference");
    const l = i * 600 + 12;
    write(
      l + 10,
      97,
      c.at.toFixed(3) + " s     " + c.hand + "  ·  " + c.token + " 键",
      23,
      color,
    );
    write(l + 344, 97, "掌心差 " + gap.toFixed(2) + " px");
    for (const [j, img, pt] of [
      [0, neutral, palm],
      [1, document.getElementById("model"), active],
    ]) {
      ctx.save();
      ctx.translate(l, 120 + j * 536);
      ctx.fillStyle = "#252d45";
      ctx.fillRect(0, 0, 576, 519);
      ctx.scale(0.48, 0.48);
      ctx.translate(-360, 0);
      ctx.drawImage(img, 0, 0);
      ctx.setLineDash([12, 10]);
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#d8eff77a";
      ctx.beginPath();
      ctx.moveTo(370, y0);
      ctx.lineTo(1550, y0);
      ctx.moveTo(x0, 8);
      ctx.lineTo(x0, 1072);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.lineWidth = 5;
      ctx.strokeStyle = "#111729";
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(j ? x : x0, j ? y : y0, 11, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(tx, ty, 24, 0, Math.PI * 2);
      ctx.lineWidth = 12;
      ctx.stroke();
      ctx.strokeStyle = color;
      ctx.lineWidth = 6;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(...pt, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    const dx = Math.round(x - x0),
      dy = Math.round(y - y0);
    write(
      l + 12,
      1229,
      "双肩中点     横移 " +
        (dx > 0 ? "+" : "") +
        dx +
        " px      下移 " +
        dy +
        " px",
      25,
    );
  }
  return out.toDataURL("image/jpeg", 0.94).split(",")[1];
}
const server = await serve();
const browser = await launch();
try {
  const page = await browser.newPage();
  await page.goto(
    "http://127.0.0.1:" + server.address().port + "/?song=" + song,
  );
  await page.waitForFunction(() => window.demo || window.failure);
  const file = folder + "/artifacts/" + song;
  await page.evaluate(setup, {
    song,
    motion: read(file + ".motion3.json"),
    config: read(file + ".chart.json").config,
  });
  const img = await page.evaluate(sheet, taps);
  fs.writeFileSync(
    "artifacts/evidence/" + song + "/" + mode + ".jpg",
    Buffer.from(img, "base64"),
  );
} finally {
  await browser.close();
  server.close();
}
