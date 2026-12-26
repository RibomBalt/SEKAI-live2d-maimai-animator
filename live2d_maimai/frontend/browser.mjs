import { exportVideo } from "./video.mjs";
import { launch } from "./chrome.mjs";
import { serve } from "./server.mjs";
import fs from "node:fs";

const [mode, source, dest] = process.argv.slice(2);
const browser = await launch();
try {
  const page = await browser.newPage({
    viewport: { width: 1920, height: 1080 },
  });
  page.on("pageerror", (e) => console.error(e));
  if (mode === "probe" || mode === "reach") {
    await page.addScriptTag({ path: "public/live2dcubismcore.min.js" });
    const core = fs.readFileSync(new URL("core.js", import.meta.url), "utf8");
    const result = await page.evaluate(
      async ([core, bytes, arms, poses, cameraSource, cfg]) => {
        const { calibrate, loadModel } = await import(
          URL.createObjectURL(new Blob([core], { type: "text/javascript" }))
        );
        const buffer = Uint8Array.fromBase64(bytes).buffer;
        if (!poses) return calibrate(buffer, arms);
        const rig = loadModel(buffer, arms);
        const { model, set, palms } = rig;
        const { camera } = await import(
          URL.createObjectURL(
            new Blob([cameraSource], { type: "text/javascript" }),
          )
        );
        const screen = cfg.cabinet
          ? camera(rig, cfg)
          : () =>
              palms().map(([x, y]) => [
                960 + cfg.scale * x,
                cfg.origin_y - cfg.scale * y,
              ]);
        return poses.map((pair) => {
          pair.forEach((values, h) =>
            values.forEach((v, i) => set(arms[h].axes[i].id, v)),
          );
          model.update();
          return screen();
        });
      },
      [
        core,
        fs.readFileSync(source, "base64"),
        JSON.parse(process.argv[5]),
        mode === "reach" ? JSON.parse(fs.readFileSync(dest, "utf8")) : null,
        fs.readFileSync(new URL("camera.js", import.meta.url), "utf8"),
        mode === "reach" ? JSON.parse(process.argv[6]) : null,
      ],
    );
    fs.writeFileSync(dest, JSON.stringify(result));
  }
  if (["check", "shot", "video"].includes(mode)) {
    const server = await serve();
    try {
      await page.goto(
        "http://127.0.0.1:" +
          server.address().port +
          "/?song=" +
          encodeURIComponent(source),
      );
      await page.waitForFunction(() => window.demo || window.failure, null, {
        timeout: 60000,
      });
      const err = await page.evaluate(() => window.failure);
      if (err) throw Error(err);
      if (mode === "video")
        await exportVideo(
          page,
          source,
          dest,
          Number(process.argv[5] ?? 0),
          Number(process.argv[6] ?? Infinity),
        );
      if (mode === "check") {
        const request = JSON.parse(fs.readFileSync(dest, "utf8"));
        await page.addStyleTag({
          content:
            "main{width:1920px!important;min-width:1920px}header,footer,aside{display:none!important}",
        });
        await page.evaluate(() => document.querySelector("audio").play());
        await page.waitForFunction(
          () => document.querySelector("audio").currentTime > 0.12,
          null,
          { timeout: 8000 },
        );
        const duration = await page.evaluate(() => {
          const audio = document.querySelector("audio");
          audio.pause();
          return audio.duration;
        });
        for (const [name, t] of Object.entries(request.shots)) {
          await page.evaluate((t) => demo.draw(t), t);
          await page.locator("#stage").screenshot({ path: name, quality: 91 });
        }
        await page.evaluate(async (t) => {
          await demo.change(false);
          demo.draw(t);
        }, Object.values(request.shots)[0]);
        await page
          .locator("#stage")
          .screenshot({ path: request.solo, quality: 90 });
        await page.evaluate(() => demo.change(true));
        const surfaces = request.surfaces?.length
          ? await page.evaluate(
              async ({ id, requests }) => {
                const { contactSurfaces } = await import("/contact.js");
                const songs = await (await fetch("/songs")).json();
                const urls = songs
                  .find((s) => s.id === id)
                  .textures.map((name) => "/data/" + id + "/" + name);
                return contactSurfaces(demo, urls, requests);
              },
              { id: source, requests: request.surfaces },
            )
          : null;
        const result = await page.evaluate(
          ({ times, low }) => {
            const { pose, motion, rig } = demo,
              p = rig.model.parameters;
            const lower = [],
              marks = new Set(low);
            const deltas = {},
              samples = [];
            const params = motion.Curves.map((c) => p.ids.indexOf(c.Id));
            const degrees = (r) =>
              (Math.abs(Math.atan2(Math.sin(r), Math.cos(r))) * 180) / Math.PI;
            // Compare the actual projected bone directions. Never read the wrist
            // control value as a substitute for the angle in the rendered pose.
            const bends = [],
              changes = [],
              fastChanges = [],
              turningChanges = [],
              elbowSteps = [];
            let minimumLength = Infinity,
              minimumClearance = Infinity,
              maximumBend = 0;
            function stats(rows) {
              if (!rows.length)
                return { count: 0, mean: 0, p95: 0, maximum: 0 };
              rows.sort((a, b) => a - b);
              return {
                count: rows.length,
                mean: rows.reduce((a, b) => a + b, 0) / rows.length,
                p95: rows[Math.floor(rows.length * 0.95)],
                maximum: rows.at(-1),
              };
            }
            let elbowStep = 0,
              wristTurn = 0,
              drift = 0,
              last = null,
              step = 0,
              stepTime = 0;
            for (const t of times) {
              const palms = pose(t).flat();
              samples.push(palms);
              if (rig.joints && marks.has(t))
                lower.push([
                  t,
                  rig.joints.map(({ shoulder, elbow, wrist }) => [
                    ...shoulder,
                    ...elbow,
                    ...wrist,
                  ]),
                ]);
              if (rig.joints)
                for (const j of rig.joints) {
                  minimumLength = Math.min(minimumLength, j.length);
                  minimumClearance = Math.min(
                    minimumClearance,
                    j.elbowClearance,
                  );
                  maximumBend = Math.max(
                    maximumBend,
                    degrees(j.angle - j.forearm),
                  );
                }
              if (t !== Math.round(t * 60) / 60) continue;
              if (rig.joints)
                for (const j of rig.joints)
                  bends.push(degrees(j.angle - j.forearm));
              if (last) {
                if (rig.joints)
                  for (const [h, now] of rig.joints.entries()) {
                    const prev = last.joints[h];
                    const change = degrees(
                      now.angle - now.forearm - (prev.angle - prev.forearm),
                    );
                    changes.push(change);
                    if (
                      Math.hypot(
                        palms[2 * h] - last.palms[2 * h],
                        palms[2 * h + 1] - last.palms[2 * h + 1],
                      ) > 40
                    )
                      fastChanges.push(change);
                    if (degrees(now.forearm - prev.forearm) > 8)
                      turningChanges.push(change);
                    const distance = Math.hypot(
                      now.elbow[0] - prev.elbow[0],
                      now.elbow[1] - prev.elbow[1],
                    );
                    elbowSteps.push(distance);
                    elbowStep = Math.max(elbowStep, distance);
                    wristTurn = Math.max(
                      wristTurn,
                      (Math.acos(Math.cos(now.angle - prev.angle)) * 180) /
                        Math.PI,
                    );
                  }
                for (const i of params) {
                  const d = Math.abs(p.values[i] - last.params[i]);
                  const id = p.ids[i];
                  if (!deltas[id] || d > deltas[id].value)
                    deltas[id] = {
                      value: d,
                      normalized: d / (p.maximumValues[i] - p.minimumValues[i]),
                      time: t,
                    };
                }
                for (const k of [0, 2]) {
                  const dist = Math.hypot(
                    palms[k] - last.palms[k],
                    palms[k + 1] - last.palms[k + 1],
                  );
                  if (dist > step) {
                    step = dist;
                    stepTime = t;
                  }
                }
              }
              last = {
                palms,
                params: p.values.slice(),
                joints: rig.joints?.slice(),
              };
              const bare = pose(t, true).flat();
              drift = Math.max(
                drift,
                ...bare.map((x, i) => Math.abs(x - palms[i])),
              );
            }
            return {
              samples,
              brushes: demo.brushes,
              lower,
              drift,
              step,
              stepTime,
              deltas,
              projection_error_px: rig.projectionError ?? 0,
              elbow_step_px: elbowStep,
              wrist_turn_deg: wristTurn,
              wrist: rig.joints
                ? {
                    bend_deg: stats(bends),
                    bend_step_deg: stats(changes),
                    fast_bend_step_deg: stats(fastChanges),
                    max_sampled_bend_deg: maximumBend,
                    min_sampled_forearm_px: minimumLength,
                    min_elbow_clearance_px: minimumClearance,
                    elbow_step_px: stats(elbowSteps),
                    turning_bend_step_deg: stats(turningChanges),
                  }
                : null,
            };
          },
          { times: request.times, low: request.low },
        );
        fs.writeFileSync(
          dest,
          JSON.stringify({ ...result, duration, surfaces }),
        );
      }
      if (mode === "shot") {
        await page.evaluate((t) => demo.draw(t), +process.argv[5]);
        await page.locator("#stage").screenshot({ path: dest });
      }
    } finally {
      server.close();
    }
  }
} finally {
  await browser.close();
}
