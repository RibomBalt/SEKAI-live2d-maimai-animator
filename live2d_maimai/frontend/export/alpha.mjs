// Stream straight RGBA PNGs to stdout. Never pass through the opaque MP4 canvas.
import { launch } from "../chrome.mjs";
import { once } from "node:events";
import { serve } from "../server.mjs";

const [song, layer, offset, frames, rig] = process.argv.slice(2);
const count = Number(frames);
if (!Number.isSafeInteger(count) || count < 1)
  throw Error("Invalid frame count");
const browser = await launch();
const server = await serve();
try {
  const page = await browser.newPage();
  await page.goto(
    "http://127.0.0.1:" +
      server.address().port +
      "/?song=" +
      encodeURIComponent(song) +
      (rig === "native" ? "&rig=native" : "") +
      (layer === "chart" ? "&view=chart" : ""),
  );
  await page.waitForFunction(() => window.demo || window.failure);
  await page.evaluate((mode) => {
    if (window.failure) throw Error(window.failure);
    const model = document.querySelector("#model"),
      chart = document.querySelector("#chart");
    const out = document.createElement("canvas");
    out.width = 1920;
    out.height = 1080;
    const c = out.getContext("2d", { alpha: true, willReadFrequently: true });
    window.alpha = (t) => {
      demo.drawLayers(t, mode);
      c.clearRect(0, 0, 1920, 1080);
      if (mode !== "chart") c.drawImage(model, 0, 0);
      if (mode !== "model") c.drawImage(chart, 0, 0);
      return out.toDataURL("image/png").split(",")[1];
    };
  }, layer);
  for (let i = 0; i < count; i++) {
    const t = Number(offset) + i / 60;
    const buffer = Buffer.from(
      await page.evaluate((t) => window.alpha(t), t),
      "base64",
    );
    if (!process.stdout.write(buffer)) await once(process.stdout, "drain");
    if ((i + 1) % 300 === 0) console.error(song, layer, i + 1, "/", count);
  }
} finally {
  await browser.close();
  server.close();
}
