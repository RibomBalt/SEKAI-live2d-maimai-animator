// Exercise the real depth sort, texture, opacity, and stencil passes. A
// geometric check of the shoulder seam alone cannot see the cut edges of
// the two upper-arm textures drawn on top of a sleeve.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

async function inspect({ song, textures, native, checks }) {
  const { loadModel } = await import("/core.js");
  const { renderer, player, nativeView } = await import("/renderer.js");
  const base = "/data/" + song + "/";
  const json = async (name) => (await fetch(base + name + ".json")).json();
  const { config, duration } = await json("chart");
  const motion = await json("motion");
  const cfg = native ? nativeView(config) : config;
  const rig = loadModel(
    await (await fetch(base + "model.moc3")).arrayBuffer(),
    cfg.arms,
  );
  const d = rig.model.drawables;
  const play = player(rig, motion, cfg);

  // Independent landmarks on the V2 costume. Exclude the torso and hair
  // so they cannot cover a failure. Keep both forearms in front.
  const { arms, masks, bodice, front, limit_px: limit } = checks.cuffs;
  function mesh(n) {
    const index = d.ids.indexOf(typeof n === "number" ? "ArtMesh" + n : n);
    if (index < 0) throw Error("Missing sleeve test mesh " + n);
    return index;
  }
  for (const [h, [skin, stencil]] of masks.entries()) {
    const i = mesh(stencil);
    if (!d.masks[mesh(skin)].includes(i)) throw Error("Unexpected sleeve clip");
    if (
      !native &&
      (!rig.armLayers[h].groups[0].includes(i) ||
        rig.projected[i] === d.vertexPositions[i])
    )
      throw Error("Sleeve stencil left in the native frame");
  }
  const keep = new Set(arms.flatMap((group) => group.map(mesh)));
  const exclude = d.ids.map((_, i) => i).filter((i) => !keep.has(i));
  const canvas = document.createElement("canvas");
  // 3 screen pixels per sample, crop x=420..1500 y=354..1044.
  const w = (canvas.width = 360),
    h = (canvas.height = 230);
  const draw = await renderer(
    canvas,
    rig,
    textures.map((t) => base + t),
    cfg,
  );
  const gl = canvas.getContext("webgl2");
  gl.viewport(-140, -12, 640, 360);
  const pixels = new Uint8Array(4 * w * h);
  const row = new Uint16Array(w + 1);
  const alpha = d.opacities.slice();
  function snapshot(t) {
    play(t);
    alpha.set(d.opacities);
    for (const i of exclude) d.opacities[i] = 0;
    draw();
    d.opacities.set(alpha);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    if (gl.getError()) throw Error("Sleeve readback failed");
    // The pink shadow just under a cuff is intentional. Measure the
    // largest solid square instead of penalizing the length of this band.
    row.fill(0);
    let peak = 0;
    for (let y = 0; y < h; y++) {
      let corner = 0;
      for (let x = 1, i = 4 * y * w; x <= w; x++, i += 4) {
        const top = row[x];
        const pink =
          pixels[i] > 205 &&
          pixels[i + 1] < 206 &&
          pixels[i + 2] - pixels[i + 1] > 11 &&
          pixels[i + 3] > 231;
        row[x] = pink ? 1 + Math.min(row[x - 1], top, corner) : 0;
        corner = top;
        peak = Math.max(peak, row[x]);
      }
    }
    return peak * 3;
  }
  // The meshes may intersect behind the bodice even when the shoulder
  // looks detached. On the most inward reach in each half-second bin
  // compare actual framebuffer colours with and without the cap.
  function visibility() {
    const caps = checks.shoulders.map(([cap]) => cap.map(mesh));
    const show = caps.map(
      (c, k) =>
        new Set([
          ...bodice.map(mesh),
          ...c,
          ...front[k].map(mesh),
          rig.armLayers[k].upper,
        ]),
    );
    const frame = pixels.slice();
    function compare(t, k, whole, originalOrder = false) {
      play(t);
      alpha.set(d.opacities);
      if (!whole)
        for (let i = 0; i < d.count; i++)
          if (!show[k].has(i)) d.opacities[i] = 0;
      draw();
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, frame);
      const arm = rig.armLayers[k];
      const saved = arm.caps;
      if (originalOrder) arm.caps = [];
      else for (const i of caps[k]) d.opacities[i] = 0;
      draw();
      arm.caps = saved;
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
      d.opacities.set(alpha);
      let exposed = 0;
      for (let i = 0; i < pixels.length; i += 4)
        if (
          Math.max(
            Math.abs(pixels[i] - frame[i]),
            Math.abs(pixels[i + 1] - frame[i + 1]),
            Math.abs(pixels[i + 2] - frame[i + 2]),
          ) >= 16
        )
          exposed++;
      return exposed;
    }
    const poses = [...peaks.values()];
    for (const q of poses) {
      q.over_body = compare(q.t, q.arm, false);
      q.composite = compare(q.t, q.arm, true);
    }
    // An outward elbow must leave the collar in the model's original
    // order. Compare the actual composite with the insert disabled.
    const outward = [...open.values()].map(({ t, arm }) =>
      compare(t, arm, true, true),
    );
    return {
      samples: poses.length,
      outward_samples: outward.length,
      raised_when_open: outward.filter((px) => px > 0).length,
      hidden_by_bodice: poses.filter((q) => q.over_body === 0).length,
      occluded_in_full_frame: poses.filter((q) => q.composite === 0).length,
      poses,
    };
  }
  const frames = Math.ceil(60 * duration - 1e-8);
  const values = [];
  const peaks = new Map();
  const open = new Map();
  for (let i = 0; i < frames; i++) {
    values.push(snapshot(i / 60));
    if (!native)
      for (const [arm, j] of rig.joints.entries()) {
        const reach = (j.elbow[0] - j.shoulder[0]) * (arm ? -1 : 1);
        if (reach <= 0) {
          const bin = Math.floor(i / 180) * 2 + arm;
          if (!open.has(bin) || open.get(bin).reach < reach)
            open.set(bin, { t: i / 60, arm, reach });
        }
        if (reach < 145) continue;
        const key = Math.floor(i / 30) * 2 + arm;
        if (!peaks.has(key) || peaks.get(key).reach < reach)
          peaks.set(key, { t: i / 60, arm, reach });
      }
  }
  const sorted = values.toSorted((a, b) => a - b);
  const maximum = sorted.at(-1);
  const bad = values.filter((value) => value > limit).length;
  const at = values.indexOf(maximum) / 60;
  const snapshots =
    song === "7-wonders-d5-v2" ? [15.48, 105.983333, 115.983333, at] : [at];
  const shots = snapshots.map((t) => ({ t, px: snapshot(t) }));
  const seam = native ? null : visibility();
  return {
    frames,
    seam,
    maximum_px: maximum,
    p95_px: sorted[Math.floor(0.95 * frames)],
    peak_s: at,
    limit_px: limit,
    oversized_frames: bad,
    shots,
    passed:
      !seam?.hidden_by_bodice &&
      !seam?.raised_when_open &&
      bad === 0 &&
      shots.every((s) => s.px <= limit),
  };
}
const sha = (file) =>
  createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const server = await serve(),
  br = await launch(),
  base = "http://127.0.0.1:" + server.address().port;
const catalog = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"));
const ids = process.argv.slice(2);
try {
  const songs = await (await fetch(base + "/songs")).json();
  if (ids.includes("--all-difficulties"))
    ids.splice(
      0,
      ids.length,
      ...songs.filter((s) => catalog[s.id].checks?.cuffs).map((s) => s.id),
    );
  if (!ids.length)
    ids.push("7-wonders-d5-v2", "tsunagite-d6-v2", "umiyuri-d5-v2");
  for (const song of ids) {
    const entry = songs.find((s) => s.id === song);
    const checks = catalog[song]?.checks;
    if (!checks?.cuffs)
      throw Error("Generate with checks.cuffs in the selected preset: " + song);
    if (!entry?.verified) throw Error("Run maimai verify first: " + song);
    const page = await br.newPage();
    await page.goto(base + "/cubism.js");
    await page.addScriptTag({ url: "/cubism.js" });
    const file = catalog[song].files;
    const result = {
      song,
      checks,
      method:
        "60 Hz WebGL replay of both sleeves and arms. Largest contiguous pink square at 1:3 scale. At inward peaks the sleeve insert must remain visible over the bodice. With elbows out the composite must match the original collar order. Full-frame visibility includes intentional hair and forearm occlusion.",
      motion_sha256: sha(file["motion.json"]),
      chart_sha256: sha(file["chart.json"]),
      moc_sha256: sha(file["model.moc3"]),
      camera_sha256: sha(
        new URL("../live2d_maimai/frontend/camera.js", import.meta.url),
      ),
      renderer_sha256: sha(
        new URL("../live2d_maimai/frontend/renderer.js", import.meta.url),
      ),
      texture_sha256: entry.textures.map((key) => sha(file[key])),
    };
    for (const native of [false, true]) {
      const mode = native ? "native" : "cabinet";
      const data = await page.evaluate(inspect, {
        song,
        checks,
        textures: entry.textures,
        native,
      });
      result[mode] = data;
      console.log(
        song,
        mode,
        data.frames,
        data.maximum_px,
        data.oversized_frames,
      );
    }
    await page.close();
    result.passed = result.cabinet.passed && result.native.passed;
    fs.writeFileSync(
      "artifacts/evidence/" + song + "/cuffs.json",
      JSON.stringify(result, null, 2) + "\n",
    );
    if (!result.passed) process.exitCode = 1;
  }
} finally {
  server.close();
  await br.close();
}
