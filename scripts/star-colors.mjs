// Capture an approaching star and the corresponding moving guide from
// the real chart. Use the original sprites and Canvas transforms.
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const id = "7-wonders-d5-v2";
const server = await serve(),
  browser = await launch();
try {
  const page = await browser.newPage();
  await page.goto(
    "http://127.0.0.1:" +
      server.address().port +
      "/?song=" +
      id +
      "&view=chart",
  );
  await page.waitForFunction(() => window.demo || window.failure);
  const data = await page.evaluate(async (id) => {
    const { board, timecode } = await import("/chart.js");
    const cfg = await (await fetch("/data/" + id + "/chart.json")).json();
    const canvas = document.createElement("canvas");
    canvas.width = 1920;
    canvas.height = 1080;
    const draw = await board(canvas, cfg);
    const variants = [
      ["普通", "#35b8ff"],
      ["双押", "#ffd633"],
      ["绝赞", "#ff6b3d"],
    ];
    const image = document.createElement("canvas");
    image.width = 1312;
    image.height = 990;
    const c = image.getContext("2d");
    c.fillStyle = "#11192c";
    c.fillRect(0, 0, image.width, image.height);
    c.fillStyle = "#eff5fa";
    c.font = "bold 34px Noto Sans CJK SC,sans-serif";
    c.fillText("7 Wonders    /    星头与滑轨配色", 32, 54);
    const all = [...cfg.notes];
    for (const [k, [label, color]] of variants.entries()) {
      const rail = all.find(
        (n) =>
          n.kind === "slide" &&
          n.color === color &&
          !n.token.includes("*") &&
          !n.token.includes("!") &&
          !n.token.includes("?") &&
          (k !== 1 || n.each),
      );
      const notes = all.filter(
        (n) =>
          Math.abs(n.head - rail.head) < 0.00001 &&
          ["star", "slide"].includes(n.kind),
      );
      const x = 32 + 420 * k;
      c.font = "bold 24px Noto Sans CJK SC,sans-serif";
      c.fillStyle = color;
      c.fillText(label, x, 107);
      c.font = "20px Noto Sans CJK SC,sans-serif";
      c.fillStyle = "#d9e4fa";
      c.fillText(timecode(rail.head) + "     " + rail.token, x + 74, 106);
      draw(-1, [], true, false, true);
      cfg.notes.splice(0, cfg.notes.length, ...notes);
      for (const [i, t] of [
        rail.head - 0.095,
        rail.start + 0.27 * (rail.end - rail.start),
      ].entries()) {
        const y = 132 + i * 421;
        draw(t, [], true, false, true);
        c.fillStyle = "#24334f";
        c.fillRect(x, y, 406, 406);
        const [u, v] = cfg.config.center;
        c.drawImage(canvas, u - 409, v - 409, 818, 818, x, y, 406, 406);
        c.fillStyle = "#e4edff";
        c.font = "18px Noto Sans CJK SC,sans-serif";
        c.fillText(i ? "移动中" : "接近中", x + 14, y + 29);
      }
    }
    return image.toDataURL("image/jpeg", 0.965).split(",")[1];
  }, id);
  fs.writeFileSync(
    "artifacts/evidence/" + id + "/star-colors.jpg",
    Buffer.from(data, "base64"),
  );
} finally {
  await browser.close();
  server.close();
}
