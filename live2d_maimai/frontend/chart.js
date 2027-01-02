import { stateAt, sweepPauses, visibleFrom } from "./track.js";
const tau = 2 * Math.PI;
const mint = "#82f8e2",
  coral = "#ff94b1",
  gold = "#ffe475",
  white = "#f7f8ff";
export function timecode(t) {
  // Round once to avoid displaying e.g. a beat at 4.999999999999996 as 4.999.
  const ms = Math.round(t * 1000);
  return (
    Math.floor(ms / 60000) +
    ":" +
    String(Math.floor(ms / 1000) % 60).padStart(2, "0") +
    "." +
    String(ms % 1000).padStart(3, "0")
  );
}
function at(path, t) {
  let i = path.findIndex((p) => p[0] >= t);
  if (i < 0) return path.at(-1).slice(1);
  if (!i) return path[0].slice(1);
  const [a, x, y] = path[i - 1],
    [b, u, v] = path[i];
  return [x + ((u - x) * (t - a)) / (b - a), y + ((v - y) * (t - a)) / (b - a)];
}
// The timed path starts after the wait already parsed from simai. A
// deliberate late hand sweep may change clearing, never the moving star.
export function railTime(n, t) {
  return Math.max(n.start, Math.min(n.end, t));
}
// The head first grows in place, then moves outwards at constant speed.
// This phase never changes the chart time of a hit or a moving guide.
export function approach(remaining, speed) {
  const travel = remaining * speed;
  return {
    radius: Math.min(1, Math.max(0.24, 1 - travel)),
    growth: Math.min(1, Math.max(0, (1.28 - travel) / 0.52)),
  };
}
// Bake the luminous EX rim once per sprite. Padding keeps the blur outside
// the SVG viewport, including when the star spins or the hold changes size.
// The centre and nominal diameter stay identical to the unprotected note.
const padding = 0.3;
function protectedSprite(image) {
  const tile = document.createElement("canvas");
  const edge = 200,
    margin = edge * padding;
  tile.width = tile.height = edge + 2 * margin;
  const ctx = tile.getContext("2d");
  ctx.save();
  ctx.shadowOffsetX = tile.width;
  for (const [tint, blur] of [
    ["#ffb000", 43],
    ["#ffd83c", 25],
    ["#ffed7b", 13],
    ["#fffde1", 6],
  ]) {
    ctx.shadowColor = tint;
    ctx.shadowBlur = blur;
    ctx.drawImage(image, margin - tile.width, margin, edge, edge);
  }
  ctx.restore();
  ctx.drawImage(image, margin, margin, edge, edge);
  return tile;
}
export async function board(canvas, data, cover) {
  const c = canvas.getContext("2d");
  const {
    center: [cx, cy],
    radius: r,
  } = data.config;
  const speed = data.config.preview?.note_speed ?? 2.4;
  const scale = ((data.config.preview?.note_size ?? 1.5) * r) / 340;
  const lead = 1.28 / speed;
  const notes = data.notes;
  let cursor = 0;
  const icons = {};
  function icon(name) {
    if (!icons[name]) {
      const image = new Image();
      image.src = "/icons/" + name + ".svg";
      icons[name] = image;
    }
    return icons[name];
  }
  // Group the approaching star with its own branches. An EACH may be
  // declared on the head or arise at launch. BREAK takes precedence.
  // This is display metadata only. Keep all per-note flags unchanged.
  const paint = new Map();
  const identity = (n) => n.head + "/" + n.token;
  for (const n of notes) {
    if (!["slide", "wifi", "star"].includes(n.kind)) continue;
    const id = identity(n);
    const rank = n.flags.includes("b") ? 2 : n.flags.includes("e") ? 1 : 0;
    paint.set(id, Math.max(paint.get(id) ?? 0, rank));
  }
  const styles = [
    ["", "#35b8ff"],
    ["-each", "#ffd633"],
    ["-break", "#ff6b3d"],
  ];
  for (const [index, n] of notes.entries()) {
    n.start = n.path[0][0];
    n.end = n.path.at(-1)[0];
    n.strike = data.jack_pads?.[index];
    n.lapPad = data.lap_pads?.[index];
    n.slide = ["slide", "wifi"].includes(n.kind);
    if (n.slide) {
      n.sweep = data.clearing_paths?.[index] ?? n.path;
      n.pauses = sweepPauses(n.sweep);
      if (n.sweep[0][0] < n.start - 1e-6 || n.start < n.head - 1e-6)
        throw Error("Invalid slide launch for " + n.token);
    }
    n.touch = n.kind.startsWith("touch");
    n.each = n.flags.includes("e");
    n.break = n.flags.includes("b");
    const ex = !n.slide && !n.touch && n.flags.includes("x");
    n.ex = ex;
    if (n.slide || n.kind === "star") {
      const [suffix, color] = styles[paint.get(identity(n))];
      n.color = color;
      n.image = icon(
        "slide-head" + suffix + (ex && suffix !== "-each" ? "-ex" : ""),
      );
    } else {
      n.color = n.break ? "#ff9353" : n.each ? gold : coral;
      const suffix = n.break
        ? "-break" + (ex ? "-ex" : "")
        : n.each
          ? "-each"
          : ex
            ? "-ex"
            : "";
      // All TOUCH HOLD faces use the four-colour sprite. The ring still
      // signals EACH, and the progress arc still shows the remaining time.
      n.image = icon(n.kind === "touch-hold" ? n.kind : n.kind + suffix);
    }
  }
  // A WiFi is three lanes that share one launch and separate only for the
  // final fan. Draw it as a single chevron fan instead of three tracks and
  // three moving heads. Unusual lane sets keep the original per-lane view.
  const fanById = new Map();
  for (const n of notes) {
    if (n.kind !== "wifi") continue;
    const id = n.head + "/" + n.start + "/" + n.token;
    if (!fanById.has(id)) fanById.set(id, []);
    fanById.get(id).push(n);
  }
  for (const lanes of fanById.values()) {
    if (lanes.length !== 3) continue;
    lanes.sort((a, b) => a.lane - b.lane);
    if (lanes.some((n, i) => n.lane !== i - 1)) continue;
    const [left, mid, right] = lanes;
    if (
      !mid.path.length ||
      left.path.length !== mid.path.length ||
      right.path.length !== mid.path.length
    )
      continue;
    let shared = 0;
    while (shared < mid.path.length) {
      const [, x, y] = mid.path[shared],
        l = left.path[shared],
        r = right.path[shared];
      if (!l || !r) break;
      if (
        Math.abs(l[1] - x) > 1e-6 ||
        Math.abs(l[2] - y) > 1e-6 ||
        Math.abs(r[1] - x) > 1e-6 ||
        Math.abs(r[2] - y) > 1e-6
      )
        break;
      shared++;
    }
    if (!shared || shared >= mid.path.length) continue;
    const fan = {
      mid,
      shared,
      ends: [left.path.at(-1), mid.path.at(-1), right.path.at(-1)],
      apex: [mid.path[shared - 1][1], mid.path[shared - 1][2]],
      color: mid.color,
      image: mid.image,
    };
    for (const n of lanes) n.fan = fan;
  }
  for (const key of ["tap", "hold", "slide-head", "touch"]) icon(key);
  await Promise.all(Object.values(icons).map((img) => img.decode()));
  const glows = new Map();
  for (const n of notes) {
    if (!n.ex) continue;
    if (!glows.has(n.image)) glows.set(n.image, protectedSprite(n.image));
    n.glow = glows.get(n.image);
  }
  function circle(x, y, r, color, line = 0) {
    c.beginPath();
    c.arc(x, y, r, 0, tau);
    if (line) {
      c.strokeStyle = color;
      c.lineWidth = line;
      c.stroke();
    } else {
      c.fillStyle = color;
      c.fill();
    }
  }
  function line(x, y, u, v, width, color) {
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(u, v);
    c.lineWidth = width;
    c.strokeStyle = color;
    c.stroke();
  }
  function text(
    s,
    x,
    y,
    size,
    color = white,
    bold = 600,
    align = "left",
    width = 460,
  ) {
    c.fillStyle = color;
    c.textAlign = align;
    c.font = bold + " " + size + 'px "Noto Sans CJK SC",sans-serif';
    c.fillText(s, x, y, width);
  }
  function info(t, visible, palms, joints) {
    c.save();
    if (cover) {
      c.beginPath();
      c.roundRect(108, 286, 294, 294, 20);
      c.clip();
      c.drawImage(cover, 108, 286, 294, 294);
    }
    c.restore();
    text(
      "TRACK   /   " +
        (data.difficulty === 6
          ? "Re:MASTER"
          : data.difficulty === 5
            ? "MASTER"
            : "LEVEL " + data.difficulty),
      108,
      242,
      22,
      mint,
    );
    text(data.title.replace(/^\[\w+\] /, ""), 106, 652, 47);
    text(data.artist, 108, 706, 27, "#d5d8e8", 400);
    line(108, 752, 402, 752, 2, "#ffffff45");
    text("LV. " + data.level, 108, 798, 23, white);
    text(
      (data.tempo.filter((a) => a[0] <= t).at(-1)?.[1] || "—") + " BPM",
      402,
      798,
      23,
      white,
      600,
      "right",
    );
    const x = 1500;
    text("PLAYBACK     /     60 FPS", x, 242, 22, mint);
    text(timecode(t), x - 3, 338, 52);
    line(x, 376, x + 302, 376, 5, "#ffffff36");
    line(x, 376, x + (302 * t) / data.duration, 376, 5, mint);
    text(visible ? "掌心位置   /   px" : "谱面预览", x, 468, 24, "#d5d8e8");
    if (visible) {
      if (joints) text("腕角", 1802, 468, 24, "#d5d8e8", 600, "right");
      palms.forEach(([px, py], i) => {
        if (joints) {
          const j = joints[i],
            delta = j.angle - j.forearm;
          const bend =
            (Math.abs(Math.atan2(Math.sin(delta), Math.cos(delta))) * 180) /
            Math.PI;
          text(
            bend.toFixed(1) + "°",
            1802,
            536 + i * 60,
            27,
            i ? coral : mint,
            600,
            "right",
          );
        }
        if (data.hand_states && !joints) {
          const mode = stateAt(data.hand_states["RL"[i]], t, true);
          const label = { tap: "敲击", touch: "触屏", off: "离屏" }[mode];
          text(
            label,
            1802,
            536 + i * 60,
            22,
            mode === "off" ? "#b4bfd2" : i ? coral : mint,
            700,
            "right",
          );
        }
        circle(x + 10, 526 + i * 60, 9, i ? coral : mint);
        text(
          (i ? "L" : "R") + "     " + Math.round(px) + " , " + Math.round(py),
          x + 42,
          536 + i * 60,
          27,
        );
      });
    }
    const legend = [
      ["tap", "TAP"],
      ["hold", "HOLD"],
      ["slide-head", "SLIDE"],
      ["touch", "TOUCH"],
    ];
    legend.forEach(([id, label], i) => {
      const u = x + (i % 2) * 168,
        v = 703 + Math.floor(i / 2) * 62;
      if (icon(id).complete) c.drawImage(icon(id), u - 6, v - 30, 44, 44);
      text(label, u + 48, v, 21, "#e6e9f5");
    });
  }
  function ring() {
    circle(0, 0, r + 29, "#14193344");
    circle(0, 0, r, "#ffffffb0", 2);
    for (let k = 0; k < 8; k++) {
      const a = ((k + 0.5) * tau) / 8;
      c.beginPath();
      c.arc(0, 0, r + 18, a - 0.325, a + 0.325);
      c.lineWidth = 9;
      c.strokeStyle = "#ffffff62";
      c.stroke();
      const x = Math.sin(a),
        y = -Math.cos(a);
      circle(x * r, y * r, 6, "#ffffff99");
      circle(x * (r + 46), y * (r + 46), 17, "#16253cbb");
      text(
        String(k + 1),
        x * (r + 46),
        y * (r + 46) + 8,
        21,
        white,
        700,
        "center",
      );
      line(x * 42, y * 42, x * r, y * r, 1.5, "#ffffff38");
    }
    circle(0, 0, 7, "#ffffff80", 2);
  }
  // Ten chevron bands per fan. Each band has a segment parallel to the
  // left half chord and one parallel to the right half chord of the fan.
  const fanStops = Array.from(
    { length: 10 },
    (_, i) => 0.13 + (i * (1 - 0.13)) / 9,
  );
  function fanProgress(fan, route, pending) {
    // A delayed or uneven stroke keeps every chart point, but the
    // number and timing of intermediate samples can change. Project
    // the played position onto the original centre spoke.
    const [x, y] = fan.apex;
    const [, a, b] = fan.ends[1];
    if (fan.shared > 1 && pending < route[fan.shared - 1][0]) return 0;
    const [u, v] = at(route, pending);
    const dx = a - x,
      dy = b - y;
    const fraction = ((u - x) * dx + (v - y) * dy) / (dx * dx + dy * dy);
    return Math.max(0, Math.min(1, fraction));
  }
  function drawFan(fan, t, overlay) {
    const { mid, shared, apex, ends } = fan;
    const route = mid.sweep;
    const pending = visibleFrom(mid, t, overlay);
    const appear = Math.max(0, Math.min(1, (t - mid.head + lead) / lead));
    const alpha = Math.min((mid.end - t + 0.135) * 7.4, appear);
    if (alpha <= 0) return;
    c.save();
    c.globalAlpha = alpha;
    // A chained fan shares the stem before its final w segment.
    if (shared > 1) {
      const stop = route[Math.min(shared - 1, route.length - 1)][0];
      const marker = Math.min(pending, stop);
      if (marker < stop) {
        const [sx, sy] = at(route, marker);
        c.beginPath();
        c.moveTo(sx * r, sy * r);
        for (let i = 0; i < shared; i++)
          if (route[i][0] > marker) c.lineTo(route[i][1] * r, route[i][2] * r);
        c.lineWidth = 15;
        c.strokeStyle = "#14233490";
        c.stroke();
        c.lineWidth = 4;
        c.strokeStyle = fan.color;
        c.stroke();
      }
    }
    const progress = fanProgress(fan, route, pending);
    c.lineCap = "butt";
    c.lineJoin = "round";
    c.beginPath();
    for (const u of fanStops) {
      if (u <= progress) continue;
      const points = ends.map((end) => [
        (apex[0] + u * (end[1] - apex[0])) * r,
        (apex[1] + u * (end[2] - apex[1])) * r,
      ]);
      c.moveTo(points[0][0], points[0][1]);
      c.lineTo(points[1][0], points[1][1]);
      c.lineTo(points[2][0], points[2][1]);
    }
    c.lineWidth = 25;
    c.strokeStyle = "#08111f";
    c.stroke();
    c.lineWidth = 15;
    c.strokeStyle = fan.color;
    c.stroke();
    c.globalAlpha = alpha * 0.8;
    c.lineWidth = 2.5;
    c.strokeStyle = "#d6f7ff";
    c.stroke();
    c.globalAlpha = alpha;
    if (t >= mid.head) {
      const marker = railTime(mid, t);
      const [sx, sy] = at(mid.path, marker);
      c.translate(sx * r, sy * r);
      c.rotate(mid.head * 4 + (marker - mid.start) * 6);
      const half = 26 * scale;
      c.drawImage(fan.image, -half, -half, 2 * half, 2 * half);
    }
    c.restore();
    if (t >= mid.end && t < mid.end + 0.13) {
      const f = (t - mid.end) / 0.13;
      c.globalAlpha = 1 - f;
      for (const end of ends) {
        const x = end[1] * r,
          y = end[2] * r;
        circle(x, y, scale * 25 + 32 * f, fan.color, 5);
        if (mid.flags.includes("f"))
          for (let i = 0; i < 12; i++)
            circle(
              x + 74 * f * Math.cos((i * tau) / 12),
              y + 74 * f * Math.sin((i * tau) / 12),
              4,
              gold,
            );
      }
      c.globalAlpha = 1;
    }
  }
  function drawNote(n, t, overlay) {
    // At impact the tracing star takes over at the same point. Avoid
    // drawing the struck TAP for another 130 ms over the stationary star.
    if (n.kind === "star" && n.token.includes("[") && t >= n.head) return;
    const marker = n.slide ? railTime(n, t) : t;
    // Hiding the actor changes the framing, not the planned handoffs.
    // A chart without a motion already uses the authored path as sweep.
    const pending = n.slide ? visibleFrom(n, t, overlay) : t;
    const route = n.slide ? n.sweep : n.path;
    const [x, y] = at(route, pending);
    const remain = n.start - t;
    const { radius, growth } = approach(n.head - t, speed);
    c.save();
    const appear = Math.max(0, Math.min(1, (t - n.head + lead) / lead));
    c.globalAlpha =
      n.slide || n.kind === "star"
        ? Math.min((n.end - t + 0.135) * 7.4, appear)
        : Math.min(0.93, (n.end - t + 0.135) * 7.4, 2 * growth);
    if (n.slide) {
      c.beginPath();
      c.moveTo(x * r, y * r);
      for (const [s, u, v] of route) if (s > pending) c.lineTo(u * r, v * r);
      c.lineWidth = 15;
      c.strokeStyle = "#14233490";
      c.stroke();
      c.lineWidth = 4;
      c.strokeStyle = n.color;
      c.stroke();
      let carry = 0,
        ax = x * r,
        ay = y * r;
      c.beginPath();
      for (const [stamp, u, v] of route) {
        if (stamp <= pending) continue;
        const dx = u * r - ax,
          dy = v * r - ay,
          dist = Math.hypot(dx, dy);
        if (dist < 1e-4) continue;
        const ex = dx / dist,
          ey = dy / dist;
        for (; carry < dist; carry += 22) {
          const px = ax + ex * carry,
            py = ay + ey * carry;
          c.moveTo(px - 6 * ex - 8 * ey, py - 6 * ey + 8 * ex);
          c.lineTo(px + 2 * ex, py + 2 * ey);
          c.lineTo(px - 6 * ex + 8 * ey, py - 6 * ey - 8 * ex);
        }
        carry -= dist;
        ax = u * r;
        ay = v * r;
      }
      c.stroke();
      if (t >= n.head) {
        const [sx, sy] = at(n.path, marker);
        c.translate(sx * r, sy * r);
        c.rotate(n.head * 4 + (marker - n.start) * 6);
        const half = 26 * scale;
        c.drawImage(n.image, -half, -half, 2 * half, 2 * half);
      }
    } else {
      const d = n.touch ? 1 : radius,
        u = x * r * d,
        v = y * r * d;
      if (n.end > n.start && !n.touch) {
        const b = approach(n.end - t, speed).radius;
        if (n.ex) {
          for (const [width, tint] of [
            [43, "#ffb41542"],
            [37, "#ffdf6090"],
            [32, "#fff8ba"],
          ])
            line(u, v, x * r * b, y * r * b, width * scale * growth, tint);
        }
        line(u, v, x * r * b, y * r * b, 28 * scale * growth, "#ffffffdd");
        line(u, v, x * r * b, y * r * b, 21 * scale * growth, n.color);
      }
      if (n.touch) {
        circle(
          u,
          v,
          scale * (24 + 18 * Math.max(0, remain / lead)),
          n.color,
          3,
        );
      }
      if (n.end > n.start && remain <= 0 && t < n.end) {
        c.beginPath();
        c.arc(
          u,
          v,
          31 * scale,
          -Math.PI / 2,
          (tau * (n.end - t)) / (n.end - n.start) - Math.PI / 2,
        );
        c.strokeStyle = white;
        c.lineWidth = 5;
        c.stroke();
      }
      const size = 64 * scale * growth;
      c.translate(u, v);
      if (n.kind === "star") c.rotate(t * 4);
      if (n.kind === "hold") c.rotate(Math.atan2(y, x) + Math.PI / 2);
      const edge = n.ex ? size * (1 + 2 * padding) : size;
      c.drawImage(n.ex ? n.glow : n.image, -edge / 2, -edge / 2, edge, edge);
    }
    c.restore();
    if (t >= n.end && t < n.end + 0.13) {
      const f = (t - n.end) / 0.13;
      c.globalAlpha = 1 - f;
      circle(x * r, y * r, scale * 25 + 32 * f, n.color, 5);
      if (n.flags.includes("f"))
        for (let i = 0; i < 12; i++)
          circle(
            x * r + 74 * f * Math.cos((i * tau) / 12),
            y * r + 74 * f * Math.sin((i * tau) / 12),
            4,
            gold,
          );
      c.globalAlpha = 1;
    }
  }
  function press(n, palms, t) {
    const {
      side,
      xy: [x, y],
    } = n.strike;
    const palm = palms[side];
    if (!palm || Math.abs(t - n.start) > 1 / 120) return;
    const distance = Math.hypot(palm[0] - cx - r * x, palm[1] - cy - r * y);
    if (distance > 24) return;
    const color = side ? coral : mint;
    const force = 1 - distance / 24;
    c.save();
    c.globalAlpha = 0.45 + force * 0.48;
    circle(r * x, r * y, 29 - 6 * force, "#141933aa", 8);
    circle(r * x, r * y, 29 - 6 * force, color, 5);
    c.restore();
  }
  function wristAxes(j, palm, color) {
    c.save();
    c.setLineDash([10, 7]);
    line(...j.shoulder, ...j.elbow, 8, "#111b32c9");
    line(...j.shoulder, ...j.elbow, 3, color);
    c.restore();
    const tip = [
      palm[0] + 52 * Math.cos(j.angle),
      palm[1] + 52 * Math.sin(j.angle),
    ];
    for (const [width, stroke] of [
      [9, "#111b32c9"],
      [4, color],
    ]) {
      line(...j.elbow, ...j.wrist, width, stroke);
      line(...j.wrist, ...tip, width, stroke);
    }
    for (const p of [j.shoulder, j.elbow, j.wrist]) {
      circle(...p, 9, "#111b32");
      circle(...p, 6, color);
    }
  }
  return (t, palms, visible, dots, clean = false, joints = null) => {
    c.clearRect(0, 0, 1920, 1080);
    c.lineCap = "round";
    c.lineJoin = "round";
    if (!clean) info(t, visible, palms, joints);
    while (cursor > 0 && notes[cursor].start > t) cursor--;
    while (cursor + 1 < notes.length && notes[cursor + 1].start <= t) cursor++;
    if (!clean && notes[cursor].start <= t && t < notes.at(-1).end + 0.5) {
      // Select the same strike as the nearest 60 Hz palm pulse.
      const next = notes[cursor + 1];
      const n =
        visible && next?.strike && next.start - t <= 1 / 120
          ? next
          : notes[cursor];
      const hit = visible && n.strike && t - n.start < 0.08 ? n.strike : null;
      const label = hit
        ? "TAP  ·  " + hit.index + " / " + hit.count
        : n.kind.toUpperCase();
      const token = hit
        ? "RL"[hit.side] +
          (hit.pad.startsWith("A") ? "    内屏 " : "    外键 ") +
          hit.pad
        : visible && n.lapPad
          ? "内屏 " + n.lapPad.pad
          : n.token;
      text("NOTE     /     " + label, 1500, 875, 21, mint);
      text(token, 1500, 928, 29, white, 500, "left", 314);
    }
    c.save();
    if (!visible) {
      c.translate(960, 540);
      const zoom = 490 / (r + 62);
      c.scale(zoom, zoom);
    } else c.translate(cx, cy);
    ring();
    const active = notes.filter((n) => n.head - lead < t && n.end + 0.13 > t);
    for (const n of active) if (n.slide && !n.fan) drawNote(n, t, visible);
    for (const n of active) if (n.fan?.mid === n) drawFan(n.fan, t, visible);
    const settled = active.filter((n) => !n.slide);
    // Holds stay below touches when their bars overlap.
    for (const n of [...settled].reverse())
      if (!n.touch) drawNote(n, t, visible);
    for (const n of [...settled].reverse())
      if (n.touch) drawNote(n, t, visible);
    if (visible) for (const n of active) if (n.strike) press(n, palms, t);
    c.restore();
    if (visible && !clean && joints)
      joints.forEach((j, h) => wristAxes(j, palms[h], h ? coral : mint));
    if (visible && dots)
      palms.forEach(([x, y], h) => {
        circle(x, y, 11, "#121b30", 6);
        circle(x, y, 10, h ? coral : mint, 4);
        circle(x, y, 4, white);
      });
  };
}
