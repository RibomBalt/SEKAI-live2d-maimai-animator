// Compare rendered pixels outside paired note heads on the real chart canvas.
// Requires a generated catalog, but no specific chart or Live2D model.
import fs from "node:fs";
import assert from "node:assert/strict";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const server = await serve();
const browser = await launch();
try {
  const page = await browser.newPage();
  await page.goto("http://127.0.0.1:" + server.address().port + "/songs");
  const { counts, image, checks } = await page.evaluate(async () => {
    const { board, approach } = await import("/chart.js");
    const canvas = document.createElement("canvas");
    canvas.width = 1920;
    canvas.height = 1080;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const thumb = document.createElement("canvas");
    thumb.width = 1060;
    thumb.height = 530;
    const c = thumb.getContext("2d");
    c.fillStyle = "#162138";
    c.fillRect(0, 0, thumb.width, thumb.height);
    c.fillStyle = "#e7f4ff";
    c.textAlign = "center";
    c.font = "bold 18px sans-serif";
    ["Normal", "EX", "Each", "Each EX", "Break", "Break EX"].forEach(
      (label, i) => c.fillText(label, 160 + i * 160, 37),
    );
    const config = { center: [960, 540], radius: 340 };
    const counts = [],
      checks = [];
    for (const [row, kind] of ["tap", "hold", "star"].entries()) {
      let reference;
      c.fillStyle = "#c5d8e6";
      c.font = "bold 16px sans-serif";
      c.fillText(kind.toUpperCase(), 44, 148 + row * 150);
      for (const [col, flags] of ["", "x", "e", "ex", "b", "bx"].entries()) {
        const n = {
          kind,
          head: 1,
          token: "1" + flags,
          path: [[1, 0, -1]],
          flags,
        };
        if (kind === "hold") n.path.push([1.18, 0, -1]);
        const draw = await board(canvas, { config, notes: [n] });
        const dt = 0.113;
        draw(1 - dt, [], true, false, true);
        const x = 960 - 76,
          y = Math.round(540 - 340 * approach(dt, 2.4).radius) - 76;
        const pixels = context.getImageData(x, y, 152, 152).data;
        c.drawImage(
          canvas,
          x,
          y,
          152,
          152,
          84 + col * 160,
          62 + row * 150,
          152,
          152,
        );
        if (n.ex) {
          // No unprotected SVG reaches outside half its nominal diameter.
          let illuminated = 0;
          for (let k = 0; k < 152 * 152; k++) {
            const r = Math.hypot((k % 152) - 76, Math.floor(k / 152) - 76);
            if (
              r > 49 &&
              r < 68 &&
              pixels[4 * k + 3] > reference[4 * k + 3] + 12
            )
              illuminated++;
          }
          counts.push(illuminated);
          checks.push(
            !flags.includes("e") || n.image.src.endsWith("-each.svg"),
          );
        } else reference = pixels;
      }
    }
    const notes = [
      {
        kind: "star",
        head: 1,
        flags: "x",
        token: "1x-5b[4:1]",
        path: [[1, 0, -1]],
      },
      {
        kind: "slide",
        head: 1,
        flags: "b",
        token: "1x-5b[4:1]",
        path: [
          [1.5, 0, -1],
          [2, 0, 1],
        ],
      },
    ];
    await board(canvas, { config, notes });
    checks.push(
      notes[0].ex,
      !notes[1].ex,
      notes[0].color === notes[1].color,
      notes[1].break,
      !notes[0].break,
    );
    return {
      counts,
      image: thumb.toDataURL("image/png").split(",")[1],
      checks,
    };
  });
  fs.mkdirSync("artifacts/evidence", { recursive: true });
  fs.writeFileSync("artifacts/evidence/ex.png", Buffer.from(image, "base64"));
  console.log("EX glow, changed pixels outside icon", counts);
  assert.equal(counts.length, 9);
  assert.ok(counts.every((n) => n > 100));
  assert.ok(checks.every(Boolean));
} finally {
  await browser.close();
  server.close();
}
