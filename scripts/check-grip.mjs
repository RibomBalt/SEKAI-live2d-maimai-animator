import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import fs from "node:fs";
// Draw the actual palm-facing layers at regular key and open-hand contacts.
// No chart sprites, texture replacement or mirroring of the hand image.
const song = process.argv[2] || "7-wonders-d5-v2";
const server = await serve(),
  browser = await launch();
try {
  const p = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  p.on("pageerror", console.error);
  await p.goto("http://127.0.0.1:" + server.address().port + "/cubism.js");
  await p.addScriptTag({ url: "/cubism.js" });
  const data = await p.evaluate(async (song) => {
    const { loadModel } = await import("/core.js"),
      { renderer, player } = await import("/renderer.js");
    const base = "/data/" + song + "/",
      entry = (await (await fetch("/songs")).json()).find((r) => r.id === song);
    const data = await (await fetch(base + "chart.json")).json(),
      { config } = data;
    const motion = await (await fetch(base + "motion.json")).json(),
      buf = await (await fetch(base + "model.moc3")).arrayBuffer();
    const rig = loadModel(buf, config.arms);
    const textures = entry.textures.map((k) => base + k);
    const pose = player(rig, motion, config),
      d = rig.model.drawables,
      p = rig.model.parameters;
    if (
      !rig.armLayers ||
      !config.arms.every((arm) => arm.middle_vertex != null)
    )
      throw Error("This preset has no reference for the finger pad");
    const opacity = new Float32Array(d.count);
    const mask = Object.create(d, { opacities: { value: opacity } });
    const canvas = document.createElement("canvas");
    canvas.width = 1920;
    canvas.height = 1080;
    const draw = await renderer(
      canvas,
      { ...rig, model: { drawables: mask } },
      textures,
      config,
    );
    const card = document.createElement("canvas");
    card.width = 1016;
    card.height = 693;
    const c = card.getContext("2d");
    c.fillStyle = "#142039";
    c.fillRect(0, 0, 1016, 693);
    const { body_scale: s, body_origin_y: cy } = config.cabinet;
    const point = (h, k) => {
      const v = rig.projected[rig.hands[h]];
      return [960 + s * v[2 * k], cy - s * v[2 * k + 1]];
    };
    const rows = [];
    for (const [col, h] of [0, 1].entries()) {
      const side = "RL"[h];
      for (const [row, mode] of ["tap", "touch"].entries()) {
        let best = null;
        const arm = config.arms[h],
          useMiddle = config.button_contact === "middle" && mode === "tap";
        const times = data.hand_states[side]
          .filter((r) => r[2] === mode && r.length === 3)
          .map(([a, b]) => (mode === "tap" ? a : (a + b) * 0.5));
        if (!times.length)
          throw Error(
            "Choose a chart with individual buttons and TOUCH on each side",
          );
        const g = p.ids.indexOf("ParamFinger" + side);
        for (const t of times) {
          const q = pose(t)[h],
            a = point(h, arm.vertex),
            b = point(h, arm.middle_vertex),
            d0 = Math.hypot(...q.map((x, j) => x - config.center[j]));
          const target = useMiddle ? b : a;
          if (Math.hypot(target[0] - q[0], target[1] - q[1]) > 0.001) continue;
          const score =
            Math.abs(a[0] - b[0]) +
            Math.abs(a[1] - b[1] - 91) * 0.18 +
            Math.max(0, b[1] - a[1]) +
            Math.abs(d0 - config.radius) * 0.05 +
            (row ? 4 * (10 - p.values[g]) : 0);
          if (!best || score < best.score) best = { t, score };
        }
        if (!best) throw Error("No visible pose with the expected marker");
        const t = best.t,
          hit = pose(t)[h],
          [x, y] = point(h, arm.vertex),
          finger = point(h, arm.middle_vertex);
        const crop = [Math.round(x) - 134, Math.round(y) - 159, 268, 234];
        const parts = rig.armLayers[h].groups[2];
        opacity.fill(0);
        for (const i of parts) opacity[i] = d.opacities[i];
        draw();
        const left = 16 + col * 500,
          top = 54 + row * 314;
        c.fillStyle = row ? "#1b3050" : "#233e54";
        c.beginPath();
        c.roundRect(left, top, 484, 301, 11);
        c.fill();
        c.drawImage(canvas, ...crop, left + 3, top + 5, 330, 288);
        const px = left + 3 + ((hit[0] - crop[0]) * 330) / 268,
          py = top + 5 + ((hit[1] - crop[1]) * 288) / 234;
        c.lineWidth = 2;
        c.strokeStyle = "#07887c";
        c.beginPath();
        c.arc(px, py, 7, 0, Math.PI * 2);
        c.stroke();
        c.fillStyle = "#f6fcff";
        c.font = "bold 23px sans-serif";
        c.fillText(mode === "tap" ? "BUTTON" : "TOUCH", left + 311, top + 106);
        c.fillStyle = "#aaefe1";
        c.font = "17px sans-serif";
        c.fillText(useMiddle ? "Middle finger" : "Palm", left + 311, top + 134);
        c.fillStyle = "#c7d9eb";
        c.font = "15px monospace";
        c.fillText(t.toFixed(4) + " s", left + 311, top + 173);
        c.fillText("Finger " + p.values[g].toFixed(1), left + 311, top + 198);
        if (!row) {
          c.fillStyle = "#f3f5fc";
          c.font = "bold 19px sans-serif";
          c.fillText(
            "Player " + (col ? "left  /  L" : "right  /  R"),
            left + 10,
            34,
          );
        }
        rows.push({
          side,
          t,
          mode,
          marker: useMiddle ? arm.middle_vertex : arm.vertex,
          hit,
          palm: [x, y],
          finger,
          active: p.values[p.ids.indexOf("ParamHand" + side + "I")],
          fingerSpread: p.values[g],
          mesh: d.ids[rig.hands[h]],
        });
      }
    }
    if (rows.some((q) => q.active < 0.99))
      throw Error("Unexpected hand pose during contact");
    return { rows, image: card.toDataURL().split(",")[1] };
  }, song);
  const dir = "artifacts/evidence/" + song;
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(dir + "/grip.png", Buffer.from(data.image, "base64"));
  fs.writeFileSync(
    dir + "/grip.json",
    JSON.stringify(data.rows, null, 2) + "\n",
  );
  console.log(dir + "/grip.png");
} finally {
  await browser.close();
  server.close();
}
