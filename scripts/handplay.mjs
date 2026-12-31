// Regression clips for player technique. Only this review names the songs
// or excerpts. The generator and the contact verifier operate on geometry.
import assert from "node:assert/strict";
import { measureFlow } from "./flow.mjs";
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

async function inspect({ song, textures, pauses, glove, flow }) {
  if (window.failure) throw Error(window.failure);
  const { demo } = window;
  const { timecode } = await import("/chart.js");
  const { stateAt, visibleFrom } = await import("/track.js");
  const { contactSurfaces } = await import("/contact.js");
  const { data, pose } = demo;
  const images = {};
  const stats = { transfers: [], brushes: demo.brushes };
  const out = document.createElement("canvas");
  const ctx = out.getContext("2d");
  const model = document.querySelector("#model"),
    board = document.querySelector("#chart");
  function text(x, y, txt, size = 20, color = "#f6f8fc") {
    ctx.fillStyle = color;
    ctx.font = "600 " + size + 'px "Noto Sans CJK SC",sans-serif';
    ctx.fillText(txt, x, y);
  }
  const w = 321,
    h = 337;
  function review(name, title, info, rows) {
    out.width = 48 + 4 * w + 3 * 12;
    out.height = 104 + Math.ceil(rows.length / 4) * (h + 66) + 12;
    ctx.fillStyle = "#121d30";
    ctx.fillRect(0, 0, out.width, out.height);
    text(24, 43, title, 29);
    text(24, 81, info, 20, "#c0d1e6");
    for (const [i, [t, label]] of rows.entries()) {
      const x = 24 + (i % 4) * (w + 12),
        y = 104 + Math.floor(i / 4) * (h + 66);
      demo.drawLayers(t, "overlay");
      ctx.fillStyle = "#354962";
      ctx.fillRect(x, y, w, h);
      for (const layer of [model, board]) {
        ctx.drawImage(layer, 461, 15, 998, 1048, x, y, w, h);
      }
      text(x + 2, y + h + 34, timecode(t), 19, "#8deed9");
      text(x + 116, y + h + 34, label, 19);
    }
    images[name] = out.toDataURL("image/jpeg", 0.953).split(",")[1];
  }
  const [pause] = pauses.filter((q) => q.rest && q.rest[1] - q.rest[0] > 3.5);
  const [[begin, release], [resume, end]] = pause.passes;
  const middle = (glove.start + glove.end) / 2;
  const palms = ["R", "L"].map((h) => data.hand_states[h]);
  const route = data.notes[pause.index];
  const off = palms.every((rows) =>
    rows.some(
      ([a, b, m]) => m === "off" && a <= release + 1e-6 && b >= resume - 1e-6,
    ),
  );
  const marker = (t) => {
    const [a, x, y] =
      t <= route.start ? route.path[0] : route.path.findLast(([u]) => u < t);
    const [b, v, w] = route.path.find(([u]) => u >= t) ?? route.path.at(-1);
    return b > a
      ? [x + ((v - x) * (t - a)) / (b - a), y + ((w - y) * (t - a)) / (b - a)]
      : [v, w];
  };
  const [u, v] = marker(release),
    [x, y] = marker(resume);
  // A curved slide may almost return to its starting point during a
  // long break. Sum its path length, including both partial segments.
  let travel = 0,
    previous = [u, v];
  for (const [t, a, b] of route.path) {
    if (t <= release || t >= resume) continue;
    travel += Math.hypot(a - previous[0], b - previous[1]);
    previous = [a, b];
  }
  travel += Math.hypot(x - previous[0], y - previous[1]);
  const frozen = route.sweep.find(([time]) => Math.abs(time - release) < 1e-6);
  const restored = route.sweep.find(([time]) => Math.abs(time - resume) < 1e-6);
  stats.pause = {
    begin,
    release,
    resume,
    end,
    off,
    gesture: glove.kind,
    resting_seconds: resume - release,
    guide_travel_px: data.config.radius * travel,
    guide_displacement_px: data.config.radius * Math.hypot(x - u, y - v),
    restart_gap_px:
      data.config.radius *
      Math.hypot(frozen[1] - restored[1], frozen[2] - restored[2]),
  };
  const action = glove.kind === "wipe" ? "擦汗" : "整理手套";
  review(
    "tail",
    data.title + "    长星留尾与" + action,
    "轨道保留尾段约 " +
      (resume - release).toFixed(2) +
      " 秒。两手离屏时，移动星标继续按谱面前进。",
    [
      [begin, "开始前划"],
      [(begin + release) / 2, "前划"],
      [release, "留尾"],
      [release + 0.55, "离屏回框"],
      [middle, action],
      [glove.end, "恢复掌形"],
      [resume, "回到断点"],
      [end - 0.015, "补尾"],
    ],
  );
  for (const row of demo.brushes) {
    const n = data.notes[row.index];
    for (const [at, progress] of row.events) {
      if (!(visibleFrom(n, at) >= progress && progress < n.end))
        throw Error("Wrong brush cursor " + row.index);
    }
  }
  if (song.startsWith("7-wonders")) {
    const samples = [];
    for (const dt of [0, 5]) {
      const rails = data.notes.filter(
        (n) => n.slide && Math.abs(n.start - 86.60714 - dt) < 0.001,
      );
      const a = rails[0].head,
        b = rails[0].start,
        c = rails[0].end;
      for (let k = Math.ceil(240 * a); k <= Math.floor(240 * c); k++) {
        const t = k / 240;
        const [x, y] = pose(t)[0];
        // The same actual WebGL mask intersection test is used for
        // both the lifted exchange and the two simultaneous strokes.
        samples.push({ time: t, rails: [[0, x, y]] });
      }
      const poseFrames = (first, last) => {
        const rows = [];
        for (let k = Math.ceil(60 * first); k <= Math.floor(60 * last); k++)
          rows.push(pose(k / 60));
        return rows;
      };
      const moving = poseFrames(b, c);
      const exchange = poseFrames(a, b);
      const interval = poseFrames(88.83 + dt, 89.2858 + dt);
      const speed = interval
        .slice(1)
        .flatMap((hands, k) =>
          hands.map(([x, y], h) =>
            Math.hypot(x - interval[k][h][0], y - interval[k][h][1]),
          ),
        );
      const at = 88.92857142857 + dt;
      const ownership = palms.map(
        (rows) =>
          rows.find(
            ([t, u, m]) =>
              t < at + 0.000001 && u > at - 0.000001 && m === "touch",
          )?.[4] ?? null,
      );
      const h = dt ? 0 : 1;
      const touches = [88.2142857, 88.3928571, 88.9285714, 89.1071429].map(
        (t) => stateAt(palms[h], t + dt),
      );
      stats.transfers.push({
        head: a,
        launch: b,
        end: c,
        transfer_frames: exchange.length,
        touch_frames: moving.length,
        crossed_frames: moving.filter(([r, l]) => r[0] > l[0]).length,
        touch_hand: "RL"[h],
        touches,
        ownership,
        approach_peak_px_per_frame: Math.max(...speed),
      });
    }
    stats.separation = (
      await contactSurfaces(demo, textures, samples)
    ).separation;
    review(
      "roles",
      data.title + "    双 V 换手与 Touch 分工",
      "按机台视角标注。R 在画面左侧，L 在右侧。两手打完星头后沿内外弧换位，分别划过上、下两条轨道。",
      [
        [86.25, "按下星头"],
        [86.43, "离屏换位"],
        [86.78, "R 上轨 · L 下轨"],
        [86.93, "分开收尾"],
        [88.2142857, "L 接蓝 Touch"],
        [88.5714286, "R 击打星头"],
        [88.9285714, "L 触摸 · R 起划"],
        [89.1071429, "L 继续触摸"],
        [93.2142857, "R 接蓝 Touch"],
        [93.5714286, "L 击打星头"],
        [93.9285714, "R 触摸 · L 起划"],
        [94.1071429, "R 继续触摸"],
      ],
    );
  }
  if (flow) {
    stats.flow = flow;
    const { alternation, runs, pickups } = flow;
    const rows = [11, 12, 13, 14].map((i) => [
      alternation.start + (i * alternation.cycle_ms[0]) / 2000,
      alternation.hands[i] + " 击打 4",
    ]);
    for (const r of runs.slice(0, 2)) {
      const spare = r.hand === "R" ? "L" : "R";
      const label = r.hand + (r.direction === 1 ? " 顺时针" : " 逆时针");
      rows.push(
        [r.start, label],
        [r.start + 0.225, spare + " 收手让位"],
        [r.start + 0.6756757, spare + " 插音"],
        [r.start + 0.9, label],
      );
    }
    for (const r of runs.slice(2))
      rows.push([r.start, r.hand + " 接扫 " + r.taps + " 键"]);
    review(
      "flow",
      data.title + "    交互转纵连与连续扫键",
      "4 键保持两手交替。前两段各绕九圈，另一手负责插音。最后一行展示第三段的起手和三次换向。",
      rows,
    );
    review(
      "pickups",
      data.title + "    顺着星星接扫",
      "划星的手继续转过下一排按键。每行从左往右看起划、星尾、第一下接扫和最后一拍。",
      pickups.flatMap((p) => [
        [p.start, p.hand + " 起划"],
        [p.rail_end, p.hand + " 划到星尾"],
        [(p.start + p.end) / 2, p.hand + " 接 " + p.keys[0]],
        [p.end, p.hand + " 收在 " + p.keys.at(-1)],
      ]),
    );
  }
  return { images, stats };
}
const server = await serve(),
  browser = await launch();
try {
  const base = "http://127.0.0.1:" + server.address().port,
    entries = await (await fetch(base + "/songs")).json();
  const args = process.argv.slice(2);
  for (const song of args.length
    ? args
    : ["7-wonders-d5-v2", "tsunagite-d6-v2", "7-wonders-d5", "tsunagite-d6"]) {
    const root = "artifacts/evidence/" + song + "/",
      r = JSON.parse(fs.readFileSync(root + "report.json"));
    const entry = entries.find((e) => e.id === song);
    assert.ok(entry?.verified && r.passed, "Verify first " + song);
    const page = await browser.newPage();
    await page.goto(base + "/?song=" + song);
    await page.waitForFunction(() => window.demo || window.failure);
    const flow = song.startsWith("tsunagite-d6")
      ? await page.evaluate(measureFlow)
      : null;
    const { images, stats } = await page.evaluate(inspect, {
      flow,
      song,
      textures: entry.textures.map((n) => "/data/" + song + "/" + n),
      pauses: r.palm_slides,
      glove: r.hand_states.gestures.find((g) => g.start > 70),
    });
    await page.close();
    assert.deepEqual(stats.brushes, r.brushes);
    assert.ok(
      stats.pause.off &&
        stats.pause.restart_gap_px < 0.01 &&
        stats.pause.guide_travel_px > 100,
    );
    if (song.startsWith("7-wonders")) {
      assert.equal(stats.separation.overlap, 0);
      assert.deepEqual(
        stats.transfers.map((q) => q.ownership),
        [
          ["6<3[4:1]", null],
          [null, "3>6[4:1]"],
        ],
      );
      for (const q of stats.transfers) {
        assert.ok(q.touches.every((m) => m === "touch"));
        assert.ok(
          q.crossed_frames < q.touch_frames / 3 &&
            q.approach_peak_px_per_frame < 70,
        );
      }
    }
    stats.brushes = stats.brushes.length;
    const save = {
      song,
      chart_sha256: r.chart_sha256,
      motion_sha256: r.motion_sha256,
      moc_sha256: r.moc_sha256,
      ...stats,
      passed: true,
    };
    for (const [name, bytes] of Object.entries(images))
      fs.writeFileSync(root + name + ".jpg", Buffer.from(bytes, "base64"));
    fs.writeFileSync(
      root + "handplay.json",
      JSON.stringify(save, null, 2) + "\n",
    );
    console.log(
      song,
      stats.pause.resting_seconds,
      stats.separation?.overlap ?? r.rail_overlap.overlap,
      stats.brushes,
    );
  }
} finally {
  await browser.close();
  server.close();
}
