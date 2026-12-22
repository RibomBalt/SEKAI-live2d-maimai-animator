// Inspect the densest instantaneous group at its true motion times, including subframes.
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import fs from "node:fs";
const browser = await launch();
const suffix = process.argv.includes("--legacy") ? "" : "-v2";
const server = await serve();
try {
  const url = "http://127.0.0.1:" + server.address().port;
  for (const sid of ["7-wonders-d5" + suffix, "tsunagite-d6" + suffix]) {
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
    const image = await page.evaluate((hits) => {
      if (window.failure) throw Error(window.failure);
      const times = [...new Set(hits.map((m) => m.at))];
      const sheet = document.createElement("canvas");
      const cols = times.length <= 4 ? 2 : 3;
      sheet.width = 560 * cols;
      sheet.height = 94 + Math.ceil(times.length / cols) * 635;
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
      const {
        center: [cx, cy],
        radius,
      } = demo.data.config;
      for (const [i, t] of times.entries()) {
        const palms = demo.draw(t);
        c.save();
        c.translate((i % cols) * 560, 94 + Math.floor(i / cols) * 635);
        c.fillStyle = "#262d44";
        c.fillRect(12, 0, 536, 614);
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
        for (const m of hits.filter((h) => h.at === t)) {
          const h = m.hand === "R" ? 0 : 1;
          const [px, py] = palms[h];
          const note = demo.data.notes.find(
            (n) => n.token === m.token && Math.abs(n.start - m.start) < 1e-6,
          );
          const [, u, v] = note.path[0];
          const error = Math.hypot(
            px - (cx + u * radius),
            py - (cy + v * radius),
          );
          if (Math.abs(error - m.px) > 0.01) throw Error("Mismatch at " + t);
          const color = h ? "#ff94b1" : "#82f8e2";
          c.strokeStyle = color;
          c.lineWidth = 4;
          c.beginPath();
          c.arc(
            18 + (px - x1) * scale,
            46 + (py - y1) * scale,
            24 * scale,
            0,
            2 * Math.PI,
          );
          c.stroke();
          text(
            m.hand + "   " + m.token + "   " + m.px.toFixed(2) + " px",
            30 + 260 * h,
            598,
            20,
            color,
          );
        }
        c.restore();
      }
      if (times.length < 6 && cols === 3) {
        text("掌心接触时刻", 1160, 820, 28);
        text("相对同押时间的偏移量", 1160, 875, 23);
        text("R    角色右手", 1160, 963, 23, "#82f8e2");
        text("L    角色左手", 1160, 1010, 23, "#ff94b1");
      }
      return sheet.toDataURL("image/jpeg", 0.94).split(",")[1];
    }, group);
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
