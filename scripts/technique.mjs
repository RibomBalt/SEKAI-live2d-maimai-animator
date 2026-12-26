// Replay the actual character at the contact times measured by maimai verify.
// A previous export may optionally be shown beside exactly the same low hit.
import fs from "node:fs";
import { slowMotion } from "./slow-motion.mjs";
import path from "node:path";
import { createHash } from "node:crypto";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const suffix = process.argv.includes("--legacy") ? "" : "-v2";
const refIndex = process.argv.indexOf("--reference");
const reference = refIndex >= 0 ? process.argv[refIndex + 1] : null;
if (refIndex >= 0 && !reference)
  throw Error("Expected the previous project directory after --reference");
const read = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const digest = (file) =>
  createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const evidence = (song) => "artifacts/evidence/" + song + "/";
function verified(song, base = ".") {
  const report = read(path.join(base, evidence(song), "report.json"));
  for (const [key, ext] of [
    ["motion_sha256", "motion3"],
    ["chart_sha256", "chart"],
  ]) {
    if (
      report[key] !==
      digest(path.join(base, "artifacts", song + "." + ext + ".json"))
    )
      throw Error("Stale report for " + song);
  }
  return report;
}

// Shared drawing code runs inside the same browser as the preview. Only
// crop and annotate the original WebGL output. R and L are the player's.
function sheet({ report, type, previous }) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const inks = ["#64e7db", "#ff8299"],
    ink = "#f6f7fc",
    muted = "#b9c8df",
    base = "#151e32";
  const fixed = (t) => t.toFixed(4) + " s";
  const model = document.getElementById("model");
  const {
    radius,
    center: [cx, cy],
  } = demo.data.config;
  const run = report.jacks.find((j) => j.strikes.length === 17);
  let rect = [428, 44, 1064, 1036],
    width = 416,
    columns = 3,
    frames = [],
    title,
    legend;
  if (type === "jacks") {
    rect = [735, 88, 630, 525];
    width = 416;
    title =
      "系ぎて   /   1 键高速纵连     ·     " +
      (((run.end - run.start) * 1000) / 16).toFixed(2) +
      " ms / 击";
    legend =
      "右手 R 打内屏 A1     ·     左手 L 打外键 1     ·     圆环标出本拍掌心";
    frames = run.strikes.slice(3, 9).map((s, k) => ({
      t: s.at,
      active: "RL".indexOf(s.hand),
      label:
        k +
        4 +
        " / 17    " +
        s.hand +
        (s.pad === "1" ? "   外键 1" : "   内屏 A1"),
      detail: "另一手离面 " + s.lift_px.toFixed(1) + " px",
    }));
  } else if (type === "low-keys") {
    columns = 2;
    width = 550;
    title = "ウミユリ海底譚   /   4、5 键同押     ·     7.2500 s";
    legend =
      "大臂与竖直向下的夹角    ·    小臂在屏幕上的长度    ·    左右按画面顺序";
    frames = [
      { t: 7.25, source: previous, label: previous ? "调整前" : "掌心落点" },
      { t: 7.25, label: previous ? "调整后" : "肩、肘、腕", axes: true },
    ];
  } else if (type === "crossing") {
    const arc = report.touch_slides.find(
      (r) => r.slide_ms < 100 && r.token.startsWith("7<4"),
    );
    const first = Math.ceil(arc.start * 60);
    const active = "RL".indexOf(arc.hand);
    title = "系ぎて   /   7 → 4 跨身下划     ·     60 FPS 连续六帧";
    legend =
      "青色为角色右手 R     ·     粉色为角色左手 L     ·     细线连接肩、肘、腕与掌心";
    frames = Array.from({ length: 6 }, (_, i) => ({
      t: (first + i) / 60,
      active,
      axes: true,
      label: arc.hand + "    第 " + (first + i) + " 帧",
    }));
  } else {
    const long = type === "handoff";
    const q = report.touch_slides.find((m) =>
      long ? m.hand !== m.end_hand : m.start > 120.7 && m.start < 120.8,
    );
    const { start: t, stroke_start: a, end: b } = q;
    const stamp = report.slide_timing.strokes.find(
      (m) => m.handoff_s != null,
    )?.handoff_s;
    title =
      "系ぎて   /   " +
      (long ? "双弧在顶点换手" : "触摸接双星") +
      "     ·     实划 " +
      q.stroke_ms.toFixed(2) +
      " ms";
    legend =
      "青色为角色右手 R     ·     粉色为角色左手 L     ·     细线为两掌实测轨迹";
    const stops = long
      ? [
          [t, "触摸"],
          [a, "起划"],
          [(a + stamp) / 2, "上滑"],
          [stamp, "交点换手"],
          [(stamp + b) / 2, "原侧下滑"],
          [b, "到达终点"],
        ]
      : [
          [t, "触摸"],
          [a, "起划"],
          [a + (b - a) / 4, "沿弧下滑"],
          [(a + b) / 2, "沿弧下滑"],
          [a + (3 * (b - a)) / 4, "沿弧下滑"],
          [b, "到达终点"],
        ];
    frames = stops.map(([time, label]) => ({ t: time, label, trace: t }));
  }
  const [x, y, w, h] = rect,
    scale = width / w,
    height = Math.round(h * scale);
  const margin = 20,
    gap = 12,
    head = 96,
    foot = 64;
  canvas.width = 2 * margin + columns * width + (columns - 1) * gap;
  canvas.height =
    head +
    margin +
    (height + foot + gap) * Math.ceil(frames.length / columns) -
    gap;
  function text(
    str,
    x,
    y,
    size = 16,
    color = ink,
    weight = 500,
    align = "left",
  ) {
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.font = weight + " " + size + "px 'Noto Sans CJK SC', sans-serif";
    ctx.fillText(str, x, y);
  }
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  text(title, margin + 4, 40, 25, ink, 700);
  text(legend, margin + 4, 72, 17, muted);
  text(
    report.model.replace(".moc3", ""),
    canvas.width - margin,
    40,
    16,
    muted,
    500,
    "right",
  );
  function dot([px, py], r, c, fill) {
    ctx.beginPath();
    ctx.arc(px, py, r / scale, 0, 2 * Math.PI);
    if (fill) {
      ctx.fillStyle = c;
      ctx.fill();
    } else {
      ctx.strokeStyle = c;
      ctx.lineWidth = 3 / scale;
      ctx.stroke();
    }
  }
  function line(points, c, width, dash = false) {
    ctx.beginPath();
    for (const p of points) ctx.lineTo(...p);
    ctx.setLineDash(dash ? [10, 7] : []);
    ctx.lineWidth = width / scale;
    ctx.strokeStyle = c;
    ctx.stroke();
    ctx.setLineDash([]);
  }
  frames.forEach(({ t, label, active, trace, detail, axes, source }, i) => {
    ctx.save();
    ctx.translate(
      margin + (i % columns) * (width + gap),
      head + Math.floor(i / columns) * (height + foot + gap),
    );
    ctx.fillStyle = "#202d45";
    ctx.fillRect(0, 0, width, height + foot);
    const trail = [];
    if (trace != null && trace < t) {
      const n = Math.max(2, Math.ceil((t - trace) * 240));
      for (let j = 0; j <= n; j++)
        trail.push(demo.pose(trace + ((t - trace) * j) / n));
    }
    const palms = source?.palms ?? demo.draw(t),
      joints = source?.joints ?? demo.rig.joints;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, width, height);
    ctx.clip();
    ctx.scale(scale, scale);
    ctx.translate(-x, -y);
    ctx.fillStyle = "#2a3954";
    ctx.fillRect(x, y, w, h);
    ctx.drawImage(source?.image ?? model, 0, 0);
    if (trace != null) dot([cx, cy], radius * scale, "#c8daff55", false);
    palms.forEach((p, k) => {
      const { shoulder, elbow, wrist } = joints[k];
      if (axes) {
        line([shoulder, elbow, wrist, p], base, 5);
        line([shoulder, elbow, wrist, p], inks[k], 2);
        for (const pt of [shoulder, elbow, wrist]) dot(pt, 4, inks[k], true);
      }
      if (trail.length) {
        line(
          trail.map((a) => a[k]),
          base + "99",
          4,
        );
        line(
          trail.map((a) => a[k]),
          inks[k],
          2,
        );
      }
      if (active === k) {
        dot(p, 18, base, false);
        dot(p, 15, inks[k], false);
      }
      dot(p, 7, base, true);
      dot(p, 5, inks[k], true);
    });
    ctx.restore();
    if (type === "crossing") {
      const {
        shoulder: [a, b],
        elbow: [x, y],
        length,
      } = joints[active];
      const angle = (Math.abs(Math.atan2(x - a, y - b)) * 180) / Math.PI;
      detail =
        "大臂偏角 " +
        angle.toFixed(1) +
        "°       小臂投影 " +
        length.toFixed(1) +
        " px";
    }
    if (type === "low-keys") {
      detail = joints
        .map(
          ({ shoulder: [x, y], elbow: [u, v], wrist: [a, b] }, k) =>
            "RL"[k] +
            "   " +
            ((Math.abs(Math.atan2(u - x, v - y)) * 180) / Math.PI).toFixed(1) +
            "°    " +
            Math.hypot(a - u, b - v).toFixed(1) +
            " px",
        )
        .join("         /         ");
    }
    text(label, 14, height + 26, 18, inks[active] ?? ink, 700);
    text(fixed(t), width - 14, height + 26, 16, muted, 500, "right");
    text(
      detail ?? "距触摸   +" + ((t - trace) * 1000).toFixed(2) + " ms",
      14,
      height + 50,
      16,
      muted,
    );
    ctx.restore();
  });
  return canvas.toDataURL("image/jpeg", 0.95);
}

// Re-evaluate the same chart with the reference motion. Compare complete
// populations on each side, since a different strategy may reassign a tap.
async function measure({ records, slides }) {
  const ends = [];
  const notes = demo.data.notes.filter((n) => n.kind !== "wifi" || n.lane);
  if (notes.length !== records.length) throw Error("Stale contacts");
  function pace(points) {
    const steps = points
      .slice(1)
      .map(([x, y], i) => [x - points[i][0], y - points[i][1]]);
    const distances = steps.map(([x, y]) => Math.hypot(x, y));
    const speedChanges = distances
      .slice(1)
      .map((v, i) => Math.abs(v - distances[i]));
    // A sharp turn at constant speed still changes the velocity vector.
    const accelerations = steps
      .slice(1)
      .map(([x, y], i) => Math.hypot(x - steps[i][0], y - steps[i][1]));
    return {
      peak: Math.max(...distances),
      change: Math.max(...speedChanges),
      acceleration: Math.max(...accelerations),
    };
  }
  const median = (items) => {
    const sorted = items.toSorted((x, y) => x - y);
    return (
      (sorted[Math.floor((sorted.length - 1) / 2)] +
        sorted[Math.floor(sorted.length / 2)]) /
      2
    );
  };
  const own = [],
    short = [],
    long = [];
  const data = demo.data.config;
  for (const [i, n] of notes.entries()) {
    const hit = records[i];
    if (
      n.kind !== hit.kind ||
      n.token !== hit.token ||
      Math.abs(n.start - hit.start) > 1e-6
    )
      throw Error("Mismatched note at " + hit.start);
    const [, x, y] = n.path.at(-1);
    const key = x < 0 ? "5" : "4",
      hand = x < 0 ? "R" : "L";
    if (
      Math.abs(Math.abs(x) - Math.sin(Math.PI / 8)) < 1e-5 &&
      Math.abs(y - Math.cos(Math.PI / 8)) < 1e-5 &&
      (hit.end_hand ?? hit.hand) === hand
    ) {
      const t = n.slide ? hit.end : n.start === n.end ? hit.at : hit.start;
      const h = "RL".indexOf(hand);
      const [px, py] = demo.pose(t)[h];
      const u0 = data.center[0] + x * data.radius;
      const v0 = data.center[1] + y * data.radius;
      if (
        n.slide &&
        slides?.some(
          (r) =>
            r.paired &&
            r.token === hit.token &&
            r.start === hit.start &&
            r.hand === hit.hand,
        )
      ) {
        // Paired rails may end on the same key. Recheck the actual glove
        // silhouettes while measuring the arm assigned to this branch.
        ends.push({ time: t, rails: [[i, u0, v0]] });
      } else if (Math.hypot(px - u0, py - v0) > 24) {
        throw Error("Missing low contact at " + t);
      }
      const {
        shoulder: [a, b],
        elbow: [u, v],
        wrist: [c, d],
      } = demo.rig.joints[h];
      own.push({
        key,
        upper: (Math.abs(Math.atan2(u - a, v - b)) * 180) / Math.PI,
        forearm: Math.hypot(c - u, d - v),
      });
    }
    if (n.kind !== "slide" || demo.data.difficulty !== 6) continue;
    if (hit.start > 49.7 && hit.start < 49.8)
      long.push(1000 * (hit.end - hit.stroke_start));
    if (hit.start < 120.7 || hit.start > 123.5) continue;
    const h = "RL".indexOf(hit.hand);
    const step = {};
    for (const hz of [60, 120, 240]) {
      const palms = [],
        elbows = [];
      for (
        let j = Math.ceil((hit.start - 0.05) * hz);
        j <= Math.floor((hit.end + 0.05) * hz);
        j++
      ) {
        palms.push(demo.pose(j / hz)[h]);
        elbows.push(demo.rig.joints[h].elbow);
      }
      const palm = pace(palms);
      step[hz] = {
        peak_movement_px: palm.peak,
        peak_change_px: palm.change,
        peak_palm_acceleration_px_per_frame2: palm.acceleration,
        peak_elbow_acceleration_px_per_frame2: pace(elbows).acceleration,
      };
    }
    short.push({
      token: hit.token,
      hand: hit.hand,
      start: hit.start,
      stroke_ms: 1000 * (hit.end - hit.stroke_start),
      step,
    });
  }
  if (ends.length) {
    const { contactSurfaces } = await import("/contact.js");
    const id = new URL(location.href).searchParams.get("song");
    const songs = await (await fetch("/songs")).json();
    const urls = songs
      .find((s) => s.id === id)
      .textures.map((name) => "/data/" + id + "/" + name);
    const { rails, separation } = await contactSurfaces(demo, urls, ends);
    if (rails.length !== ends.length || separation.overlap) {
      throw Error("Incomplete or overlapping low endpoint replay");
    }
    for (const [i, t, gap] of rails) {
      if (!(gap <= 24 && Math.abs(gap - records[i].end_px) < 0.02))
        throw Error("Mismatched low slide contact at " + t);
    }
  }
  const reach = {};
  for (const key of ["4", "5", "both"]) {
    const subset = own.filter((r) => r.key === key || key === "both");
    reach[key] = {
      count: subset.length,
      median_upper_deg: median(subset.map((r) => r.upper)),
      median_forearm_px: median(subset.map((r) => r.forearm)),
    };
  }
  return { reach, ...(short.length ? { long_ms: long, short } : {}) };
}

const server = await serve();
const browser = await launch();
try {
  const url = "http://127.0.0.1:" + server.address().port;
  async function open(song, base) {
    const page = await browser.newPage();
    if (base) {
      for (const [url, ext] of [
        ["motion", "motion3"],
        ["chart", "chart"],
      ]) {
        await page.route("**/" + url + ".json", (r) =>
          r.fulfill({
            path: path.resolve(base, "artifacts", song + "." + ext + ".json"),
          }),
        );
      }
      await page.route("**/report.json", (r) =>
        r.fulfill({
          json: read(path.join(base, evidence(song), "report.json")),
        }),
      );
    }
    await page.goto(url + "/?song=" + song);
    await page.waitForFunction(() => window.demo || window.failure);
    const error = await page.evaluate(() => window.failure);
    if (error) throw Error(error);
    return page;
  }
  const comparisons = {};
  for (const [song, types] of [
    ["tsunagite-d6" + suffix, ["jacks", "touch-feed", "crossing", "handoff"]],
    ["umiyuri-d5" + suffix, ["low-keys"]],
    ["7-wonders-d5" + suffix, []],
  ]) {
    if (!types.length && !reference) continue;
    const report = verified(song);
    let previous;
    if (reference && !process.argv.includes("--slow")) {
      const before = verified(song, reference);
      if (before.moc_sha256 !== report.moc_sha256)
        throw Error("Cannot compare different models");
      const referenceChart = read(
        path.join(reference, "artifacts", song + ".chart.json"),
      );
      if (
        JSON.stringify(referenceChart.notes) !==
        JSON.stringify(read("artifacts/" + song + ".chart.json").notes)
      )
        throw Error("Cannot compare different charts");
      const old = await open(song, reference);
      comparisons[song] = {
        motion_sha256: report.motion_sha256,
        chart_sha256: report.chart_sha256,
        reference_motion_sha256: before.motion_sha256,
        reference_chart_sha256: before.chart_sha256,
        moc_sha256: report.moc_sha256,
        before: await old.evaluate(measure, {
          records: read(path.join(reference, "tmp", song + ".contacts.json")),
          slides: before.palm_slides,
        }),
      };
      if (types.includes("low-keys"))
        previous = await old.evaluate(() => {
          const palms = demo.draw(7.25);
          return {
            palms,
            joints: demo.rig.joints,
            src: document.getElementById("model").toDataURL(),
          };
        });
      await old.close();
    }
    const page = await open(song);
    if (process.argv.includes("--slow")) {
      await slowMotion(page, song, report);
      await page.close();
      break;
    }
    if (reference) {
      const measured = await page.evaluate(measure, {
        records: read("tmp/" + song + ".contacts.json"),
        slides: report.palm_slides,
      });
      if (
        measured.reach.both.count !==
        report.low_reaches.filter((k) => k.own_side).length
      )
        throw Error("Incomplete low-key replay");
      for (const s of measured.short ?? []) {
        const sample = report.touch_slides.find(
          (k) => k.start === s.start && k.token === s.token,
        );
        if (
          !sample ||
          Math.abs(sample.peak_speed_change_px - s.step[60].peak_change_px) >
            0.01 ||
          [
            "peak_palm_acceleration_px_per_frame2",
            "peak_elbow_acceleration_px_per_frame2",
          ].some((k) => !(Math.abs(sample[k] - s.step[60][k]) < 0.01))
        )
          throw Error("Unexpected pace at " + s.start);
      }
      comparisons[song].after = measured;
    }
    if (previous)
      await page.evaluate(async (data) => {
        const image = new Image();
        image.src = data.src;
        await image.decode();
        window.referenceHit = { ...data, image };
      }, previous);
    await page.addScriptTag({ content: sheet.toString() });
    for (const type of types) {
      const jpg = await page.evaluate(
        ({ report, type }) =>
          window.sheet({ report, type, previous: window.referenceHit }),
        { report, type },
      );
      const out = evidence(song) + type + ".jpg";
      fs.writeFileSync(out, Buffer.from(jpg.split(",")[1], "base64"));
      console.log(out);
    }
    await page.close();
  }
  if (Object.keys(comparisons).length) {
    const study = {
      method:
        "Replay the previous and current motion of each chart on the same model and camera. Include all same-side low button strikes, hold onsets and rail ends. Compare the striking palm and elbow from 50 ms before each short slide to 50 ms after the end. Each frequency uses its own frame interval. Peak change compares consecutive palm displacement magnitudes in px. Peak acceleration includes direction and measures the maximum second difference of screen coordinates in px/frame².",
      songs: comparisons,
    };
    fs.writeFileSync(
      "artifacts/evidence/technique" + suffix + ".json",
      JSON.stringify(study, null, 2) + "\n",
    );
  }
} finally {
  await browser.close();
  server.close();
}
