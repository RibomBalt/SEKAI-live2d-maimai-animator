// Inspect the densest instantaneous group at its true motion times, including subframes.
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import fs from "node:fs";
const browser = await launch();
const suffix = process.argv.includes("--legacy") ? "" : "-v2";
const server = await serve();
try {
  const url = "http://127.0.0.1:" + server.address().port;
  const songs = await (await fetch(url + "/songs")).json();
  for (const sid of ["7-wonders-d5" + suffix, "tsunagite-d6" + suffix]) {
    const song = songs.find((entry) => entry.id === sid);
    if (!song?.verified) throw Error("Verify the motion first: " + sid);
    const contacts = JSON.parse(
      fs.readFileSync("tmp/" + sid + ".contacts.json", "utf8"),
    );
    const groups = Object.groupBy(
      contacts.filter((c) => c.start === c.end),
      (c) => c.start,
    );
    const group = Object.values(groups)
      .sort((a, b) => b.length - a.length)[0]
      .sort((a, b) => a.at - b.at);
    const page = await browser.newPage();
    await page.goto(url + "/?song=" + sid);
    await page.waitForFunction(() => window.demo || window.failure);
    const frame = {
      hits: group,
      urls: song.textures.map((name) => "/data/" + sid + "/" + name),
    };
    const image = await page.evaluate(async ({ hits, urls }) => {
      if (window.failure) throw Error(window.failure);
      const {
        center: [cx, cy],
        radius,
      } = demo.data.config;
      const strikes = hits.map((m, index) => {
        const note = demo.data.notes.find(
          (n) => n.token === m.token && Math.abs(n.start - m.start) < 1e-6,
        );
        const [, u, v] = note.path[0];
        return {
          ...m,
          index,
          h: m.hand === "R" ? 0 : 1,
          x: cx + u * radius,
          y: cy + v * radius,
        };
      });
      const groups = Map.groupBy(strikes, (m) => m.at);
      const requests = [];
      let lines = 1;
      for (const [time, group] of groups) {
        const targets = group
          .filter((m) => m.palm_gap_px != null)
          .map((m) => [m.index, m.x, m.y]);
        if (targets.length) requests.push({ time, targets });
        for (const hand of ["L", "R"]) {
          lines = Math.max(lines, group.filter((m) => m.hand === hand).length);
        }
      }
      // Re-measure the assigned glove in isolation. A single palm may
      // cover several sensors at different distances from its centre.
      const masks = new Map();
      if (requests.length) {
        const { contactSurfaces } = await import("/contact.js");
        const { touches } = await contactSurfaces(demo, urls, requests);
        for (const [index, , ...gaps] of touches) masks.set(index, gaps);
      }
      const sheet = document.createElement("canvas");
      const cols = groups.size === 4 ? 2 : Math.min(3, groups.size);
      const header = 112;
      const height = 635 + (lines - 1) * 30;
      sheet.width = 560 * cols;
      sheet.height = header + Math.ceil(groups.size / cols) * height;
      const c = sheet.getContext("2d");
      c.fillStyle = "#111628";
      c.fillRect(0, 0, sheet.width, sheet.height);
      function text(s, x, y, size = 24, color = "#f0f5fb") {
        c.fillStyle = color;
        c.font = "600 " + size + 'px "Noto Sans CJK SC",sans-serif';
        c.fillText(s, x, y);
      }
      text(demo.data.title + "   /   " + hits.length + " 点同押", 34, 50, 30);
      text(
        hits[0].start.toFixed(6) + " s     ·     Cubism Core",
        sheet.width - 450,
        50,
        22,
        "#9cede0",
      );
      text(
        requests.length
          ? "实线圈为掌心判定，虚线圈为掌面覆盖的感应区。下方列出各自的实测距离。"
          : "圆圈标出掌心判定位置，下方列出到目标的距离。",
        34,
        91,
        19,
        "#b8c8df",
      );
      text("R   角色右手", sheet.width - 376, 91, 20, "#82f8e2");
      text("L   角色左手", sheet.width - 194, 91, 20, "#ff94b1");
      for (const [i, [t, group]] of [...groups].entries()) {
        const palms = demo.draw(t);
        c.save();
        c.translate((i % cols) * 560, header + Math.floor(i / cols) * height);
        c.fillStyle = "#262d44";
        c.fillRect(12, 0, 536, height - 21);
        const delta = (t - hits[0].start) * 1000;
        text(
          i + 1 + "     " + (delta > 0 ? "+" : "") + delta.toFixed(3) + " ms",
          32,
          37,
          24,
        );
        const extent = radius + 58,
          scale = 262 / extent,
          x1 = cx - extent,
          y1 = cy - extent;
        for (const id of ["model", "chart"]) {
          c.drawImage(
            document.querySelector("#" + id),
            x1,
            y1,
            extent * 2,
            extent * 2,
            18,
            46,
            524,
            524,
          );
        }
        const offsets = [0, 0];
        for (const m of group) {
          const { h, x, y } = m;
          const [px, py] = palms[h];
          const center = Math.hypot(px - x, py - y);
          const surface = m.palm_gap_px != null;
          const error = surface ? masks.get(m.index)?.[h] : center;
          if (
            !Number.isFinite(error) ||
            Math.abs(error - m.px) > 0.01 ||
            Math.abs(center - (m.palm_center_px ?? m.px)) > 0.01
          ) {
            throw Error("Mismatch at " + t + " on " + m.hand + " " + m.token);
          }
          const color = h ? "#ff94b1" : "#82f8e2";
          c.strokeStyle = "#142542";
          c.lineWidth = 7;
          c.setLineDash(surface ? [7, 3] : []);
          c.beginPath();
          c.arc(
            18 + ((surface ? x : px) - x1) * scale,
            46 + ((surface ? y : py) - y1) * scale,
            24 * scale,
            0,
            2 * Math.PI,
          );
          c.stroke();
          c.strokeStyle = color;
          c.lineWidth = 4;
          c.stroke();
          text(
            m.hand + "   " + m.token + "   " + error.toFixed(2) + " px",
            30 + 260 * h,
            598 + offsets[h]++ * 30,
            20,
            color,
          );
        }
        c.restore();
      }
      return sheet.toDataURL("image/jpeg", 0.94).split(",")[1];
    }, frame);
    fs.writeFileSync(
      "artifacts/evidence/" + sid + "/contacts.jpg",
      Buffer.from(image, "base64"),
    );
    console.log(sid, group.length);
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
