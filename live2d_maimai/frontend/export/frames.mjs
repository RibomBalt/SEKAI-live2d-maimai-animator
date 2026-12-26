// One worker per frame interval. Keep stdout binary and stderr for progress.
import { launch } from "../chrome.mjs";
import { once } from "node:events";
import { serve } from "../server.mjs";

async function prepareVideo(page) {
  await page.evaluate(async () => {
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
  });
}

async function prepareAlpha(page, layer) {
  await page.evaluate((mode) => {
    if (window.failure) throw Error(window.failure);
    const model = document.querySelector("#model"),
      chart = document.querySelector("#chart");
    const out = document.createElement("canvas");
    out.width = 1920;
    out.height = 1080;
    const c = out.getContext("2d", { alpha: true, willReadFrequently: true });
    window.frame = (t) => {
      demo.drawLayers(t, mode);
      c.clearRect(0, 0, 1920, 1080);
      if (mode !== "chart") c.drawImage(model, 0, 0);
      if (mode !== "model") c.drawImage(chart, 0, 0);
      return out.toDataURL("image/png").split(",")[1];
    };
  }, layer);
}

const [song, layer, offset, start, frames, rig] = process.argv.slice(2);
const count = Number(frames),
  first = Number(start);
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
  const error = await page.evaluate(() => window.failure);
  if (error) throw Error(error);
  if (layer === "video") await prepareVideo(page);
  else await prepareAlpha(page, layer);
  for (let i = 0; i < count; i++) {
    const t = Number(offset) + (first + i) / 60;
    const buffer = Buffer.from(
      await page.evaluate((t) => window.frame(t), t),
      "base64",
    );
    if (!process.stdout.write(buffer)) await once(process.stdout, "drain");
    if ((i + 1) % 12 === 0) console.error("frame", i + 1);
  }
} finally {
  await browser.close();
  server.close();
}
