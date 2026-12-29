// Focused playback review for the two supplied 7 Wonders costumes.
import assert from "node:assert/strict";
import fs from "node:fs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";

async function review({ song, stroke, textures, frames }) {
  if (window.failure) throw Error(window.failure);
  const { rig, pose, data, drawLayers } = window.demo;
  const {
    cabinet: cam,
    center: [cx, cy],
    radius,
  } = data.config;
  const d = rig.model.drawables,
    p = rig.model.parameters;
  const model = document.querySelector("#model");
  const length = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const stats = {
    frames,
    sleeve_drop: cam.sleeve_drop ?? 0,
    preview: data.config.preview,
  };
  const images = {};
  const mint = "#79ead6",
    white = "#fbfaf5",
    grey = "#bdcde3",
    pink = "#ffb995";
  const display = document.createElement("canvas");
  const ctx = display.getContext("2d");
  function text(x, y, s, size = 22, color = white, weight = 500) {
    ctx.font = weight + " " + size + 'px "Noto Sans CJK SC",sans-serif';
    ctx.fillStyle = color;
    ctx.fillText(s, x, y);
  }
  function sheet(headline, detail, columns, rows, w, h) {
    display.width = 56 + columns * (w + 12) - 12;
    display.height = 136 + rows * (h + 68);
    ctx.fillStyle = "#101a2c";
    ctx.fillRect(0, 0, display.width, display.height);
    text(28, 51, headline, 32, white, 700);
    text(29, 92, detail, 21, grey);
    return (i, label, tint = mint) => {
      const x = 28 + (i % columns) * (w + 12),
        y = 122 + Math.floor(i / columns) * (h + 68);
      ctx.fillStyle = "#2c3d57";
      ctx.fillRect(x, y, w, h);
      text(x + 5, y + h + 34, label, 20, tint, 600);
      ctx.save();
      ctx.translate(x, y);
      ctx.beginPath();
      ctx.rect(0, 0, w, h);
      ctx.clip();
    };
  }
  function save(name) {
    images[name] = display.toDataURL("image/jpeg", 0.95).split(",")[1];
  }
  function circle(x, y, r, color, width = 3) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.stroke();
  }

  // Reconstruct the physical pad centre from the measured mesh vertex.
  // Use one hand for all sensors, even when both arms cross.
  const side = "RL".indexOf(stroke.hand),
    [ox, oy] = cam.touch_sweep_offset_px ?? cam.touch_offset_px;
  const rows = new Map();
  for (const hit of stroke.hits) {
    if (!rows.has(hit.time)) rows.set(hit.time, []);
    rows.get(hit.time).push(hit);
  }
  const path = [];
  function pad(t) {
    const [x, y] = pose(t)[side];
    return [x + (side ? -ox : ox), y + oy];
  }
  for (
    let k = Math.ceil(stroke.start * 60);
    k <= Math.floor(stroke.end * 60);
    k++
  )
    path.push(pad(k / 60));
  const radii = path.map((a) => length(a, [cx, cy]));
  const steps = path.slice(1).map((a, k) => length(a, path[k]));
  const range = (values) => [Math.min(...values), Math.max(...values)];
  stats.touch = {
    hand: stroke.hand,
    start: stroke.start,
    end: stroke.end,
    sensors: stroke.hits.length,
    frames: path.length,
    radius_px: range(radii),
    step_px: range(steps),
    maximum_gap_px: Math.max(...stroke.hits.map((h) => h.gap_px)),
    maximum_frame_gap_px: Math.max(...stroke.hits.map((h) => h.frame_gap_px)),
    guide_peak_px: stroke.guide_peak_px,
  };
  const tile = sheet(
    "7 Wonders    /    01:39   掌面扫过内外两排 Touch",
    "橙色圆点标记判定位置，青色圆环经过掌面中心。画面按原谱时刻取样，同一次扫动连续覆盖 15 个位置。",
    4,
    2,
    354,
    354,
  );
  let i = 0;
  for (const [t, hits] of rows) {
    tile(
      i++,
      t.toFixed(3) + " s      " + hits.map((h) => h.token).join("  +  "),
    );
    const [x, y] = pad(t);
    drawLayers(t, "model");
    const region = 620,
      zoom = 354 / region;
    ctx.scale(zoom, zoom);
    ctx.translate(region / 2 - cx, region / 2 - cy);
    ctx.drawImage(model, 0, 0);
    circle(cx, cy, radii[0], "#65f6ec94", 3);
    circle(x, y, 10, "#071a36", 9);
    circle(x, y, 10, mint, 5);
    for (const hit of hits) {
      const note = data.notes.find(
        (n) => Math.abs(t - n.start) < 1e-6 && hit.token === n.token,
      );
      const [, u, v] = note.path[0],
        a = cx + u * radius,
        b = cy + v * radius;
      circle(a, b, 12, "#411e38", 8);
      circle(a, b, 12, "#ff945c", 6);
      circle(a, b, 2, "#42102d", 4);
    }
    ctx.restore();
  }
  save("wide-touch");
  const moments = [
    [104.9, "双扫准备"],
    [105.05, "下扫"],
    [105.13, "下蹲低点"],
    [105.76, "斜轴下扫"],
    [106.48, "反向侧倾"],
    [109.95, "正转准备"],
    [110.12, "顺时针双扫"],
    [112.45, "反转准备"],
    [112.62, "逆时针双扫"],
    [115.08, "单手上扫"],
    [115.35, "折返"],
    [142.61, "对侧交互"],
    [143.68, "交互换边"],
    [144.4, "交叉解开"],
    [144.68, "接单扫"],
  ];
  const body = sheet(
    "7 Wonders    /    双扫、折返与对侧交互",
    "从机台看向玩家。横线固定在第一帧的肩部高度，便于观察下蹲、左右侧倾和转腰。",
    5,
    3,
    310,
    326,
  );
  const shoulderY = () => rig.joints.reduce((y, j) => y + j.shoulder[1] / 2, 0);
  const value = (id) => p.values[p.ids.indexOf("Param" + id)];
  pose(moments[0][0]);
  const baseline = shoulderY();
  stats.posture = moments.map(([t, label], k) => {
    drawLayers(t, "model");
    body(k, t.toFixed(2) + " s   " + label);
    ctx.drawImage(model, 445, 0, 1030, 1080, 0, 0, 310, 326);
    ctx.fillStyle = "#a7f9fb84";
    for (const x of [0, 260]) ctx.fillRect(x, (326 * baseline) / 1080, 50, 2);
    ctx.restore();
    return {
      t,
      label,
      shoulder_y: shoulderY(),
      position_y: value("PositionY"),
      lean: value("BodyAngleZ"),
      yaw: value("BodyAngleX"),
    };
  });
  save("wheel");
  if (cam.sleeve_drop) {
    // The cap and the stencil now move together. The cut edge of the
    // upper arm must follow them inside the sleeve. Measure that blend
    // separately from the joints, forearms and hands that must stay put.
    const fabric = [
      [20, 343, 367, 369, 370, 371, 373],
      [32, 344, 338, 340, 345, 346, 372],
    ].map((ids) => ids.map((id) => d.ids.indexOf("ArtMesh" + id)));
    if (fabric.flat().includes(-1)) throw Error("Unknown V2 costume");
    const fixed = rig.armLayers.flatMap((a) => a.groups.slice(1).flat());
    const seam = rig.armLayers.flatMap(({ groups }, h) => {
      const masks = new Set(
        groups[0].flatMap((i) => Array.from(d.masks[i] ?? [])),
      );
      return groups[0].filter((i) => !fabric[h].includes(i) && !masks.has(i));
    });
    const measured = [...fixed, ...seam];
    const copies = measured.map((i) => rig.projected[i].slice());
    const fraction = cam.sleeve_drop;
    function joints(t) {
      const palms = pose(t);
      return rig.joints.flatMap((j, i) => [
        j.shoulder,
        j.elbow,
        j.wrist,
        palms[i],
      ]);
    }
    let drift = 0;
    const peaks = [0, 0];
    for (let f = 0; f < frames; f++) {
      cam.sleeve_drop = 0;
      const before = joints(f / 60);
      measured.forEach((i, k) => copies[k].set(rig.projected[i]));
      cam.sleeve_drop = fraction;
      const after = joints(f / 60);
      for (let j = 0; j < before.length; j++)
        drift = Math.max(drift, length(before[j], after[j]));
      for (const [k, id] of measured.entries()) {
        const group = k < fixed.length ? 0 : 1;
        const now = rig.projected[id],
          was = copies[k];
        for (let j = 0; j < now.length; j += 2) {
          if (now[j] !== was[j] || now[j + 1] !== was[j + 1])
            peaks[group] = Math.max(
              peaks[group],
              Math.hypot(now[j] - was[j], now[j + 1] - was[j + 1]) *
                cam.body_scale,
            );
        }
      }
    }
    stats.sleeves = {
      frames,
      max_joint_drift_px: drift,
      max_forearm_hand_drift_px: peaks[0],
      max_upper_seam_shift_px: peaks[1],
      forearm_hand_meshes: fixed.length,
      samples: [],
    };
    // Measure the visible texture area of the isolated fabric, without
    // clipping by the foreground hand. All other settings stay identical.
    const { renderer } = await import("/renderer.js");
    const mask = document.createElement("canvas");
    mask.width = 1920;
    mask.height = 1080;
    const opacity = new Float32Array(d.count);
    const drawables = Object.create(d, { opacities: { value: opacity } });
    const draw = await renderer(
      mask,
      { ...rig, model: { drawables } },
      textures,
      data.config,
    );
    const gl = mask.getContext("webgl2");
    function pixels(side) {
      opacity.fill(0);
      for (const i of fabric[side]) opacity[i] = d.opacities[i];
      draw();
      const bytes = new Uint8Array(1920 * 1080 * 4);
      gl.readPixels(0, 0, 1920, 1080, gl.RGBA, gl.UNSIGNED_BYTE, bytes);
      let count = 0;
      for (let i = 3; i < bytes.length; i += 4) if (bytes[i] >= 128) count++;
      return count;
    }
    const comparison = sheet(
      "7 Wonders    /    V2 袖子投影对照",
      "同一帧，上排随大臂一起压缩，下排保留布料垂度。两排的肩、肘、腕和掌心位置相同。",
      4,
      2,
      358,
      350,
    );
    const cases = [
      [51.65, 0],
      [110.8, 0],
      [113.95, 1],
      [116.0, 0],
    ];
    for (const [k, [t, h]] of cases.entries()) {
      const measure = { time: t, side: "RL"[h] };
      for (const j of [0, 1]) {
        cam.sleeve_drop = j ? fraction : 0;
        drawLayers(t, "model");
        const { shoulder, elbow } = rig.joints[h];
        const [x, y] = shoulder;
        measure.upper_px = length(shoulder, elbow);
        comparison(
          k + 4 * j,
          (j ? "保留垂度" : "原投影") +
            "    " +
            t.toFixed(3) +
            " s   " +
            measure.side,
          j ? mint : pink,
        );
        ctx.drawImage(model, x - 260, y - 190, 520, 508, 0, 0, 358, 350);
        ctx.restore();
        measure[j ? "after_area_px" : "before_area_px"] = pixels(h);
      }
      stats.sleeves.samples.push(measure);
    }
    save("sleeves");
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
  return { stats, images };
}

const server = await serve(),
  browser = await launch();
const base = "http://127.0.0.1:" + server.address().port;
try {
  const ids = process.argv.slice(2);
  const list = await (await fetch(base + "/songs")).json();
  for (const song of ids.length ? ids : ["7-wonders-d5-v2", "7-wonders-d5"]) {
    const root = "artifacts/evidence/" + song + "/";
    const r = JSON.parse(fs.readFileSync(root + "report.json"));
    const entry = list.find((item) => item.id === song);
    assert.ok(entry.verified && r.passed, "Verify the motion first");
    const page = await browser.newPage();
    await page.goto(base + "/?song=" + song);
    await page.waitForFunction(() => window.demo || window.failure);
    const stroke = r.touch_strokes.find((s) => s.wide && s.hits.length === 15);
    const { stats, images } = await page.evaluate(review, {
      song,
      stroke,
      frames: r.frames,
      textures: entry.textures.map((n) => "/data/" + song + "/" + n),
    });
    await page.close();
    assert.ok(
      stats.touch.maximum_gap_px === 0 &&
        stats.touch.maximum_frame_gap_px === 0,
    );
    assert.ok(stats.touch.radius_px[1] - stats.touch.radius_px[0] < 2);
    if (song.endsWith("-v2")) {
      assert.equal(stats.sleeves.max_joint_drift_px, 0);
      assert.equal(stats.sleeves.max_forearm_hand_drift_px, 0);
      assert.ok(stats.sleeves.max_upper_seam_shift_px > 0);
      for (const m of stats.sleeves.samples)
        assert.ok(m.after_area_px > m.before_area_px);
    }
    const lanes = r.rim_sweeps
      .filter((q) => q.start >= 104 && q.start < 120)
      .flatMap((q) => q.lanes);
    function summarize(key) {
      const count = lanes.reduce((n, r) => n + r[key].count, 0);
      return {
        count,
        maximum: Math.max(...lanes.map((l) => l[key].maximum)),
        mean: lanes.reduce((n, r) => n + r[key].mean * r[key].count, 0) / count,
      };
    }
    stats.sweeps = {
      start: 104,
      end: 120,
      lanes: lanes.length,
      speed_change_px: summarize("speed_change_px"),
      radius_error_px: summarize("radius_error_px"),
    };
    for (const [name, bytes] of Object.entries(images))
      fs.writeFileSync(root + name + ".jpg", Buffer.from(bytes, "base64"));
    const report = {
      song,
      motion_sha256: r.motion_sha256,
      chart_sha256: r.chart_sha256,
      moc_sha256: r.moc_sha256,
      ...stats,
      passed: true,
    };
    fs.writeFileSync(
      root + "wonders.json",
      JSON.stringify(report, null, 2) + "\n",
    );
    console.log(song, stats.touch, stats.sleeves ?? "");
  }
} finally {
  await browser.close();
  server.close();
}
