// Evidence of hand assignments from playback, not the planner's chosen hand.
import fs from "node:fs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

const suffix = process.argv.includes("--legacy") ? "" : "-v2";
const server = await serve();
const browser = await launch();
try {
  const base = "http://127.0.0.1:" + server.address().port;
  for (const [sid, type] of [
    ["7-wonders-d5" + suffix, "launch"],
    ["tsunagite-d6" + suffix, "launch"],
    ["7-wonders-d5" + suffix, "trill"],
    ["7-wonders-d5" + suffix, "fan"],
    ["tsunagite-d6" + suffix, "rest"],
    ["tsunagite-d6" + suffix, "late-slide"],
  ]) {
    if (process.argv.includes("--rest") && type !== "rest") continue;
    if (process.argv.includes("--launch") && type !== "launch") continue;
    const root = "artifacts/evidence/" + sid + "/";
    const report = JSON.parse(fs.readFileSync(root + "report.json", "utf8"));
    const records = JSON.parse(
      fs.readFileSync("tmp/" + sid + ".contacts.json", "utf8"),
    );
    const page = await browser.newPage();
    await page.goto(base + "/?song=" + sid);
    await page.waitForFunction(() => window.demo || window.failure);
    const jpg = await page.evaluate(
      ({ report, records, type }) => {
        if (window.failure) throw Error(window.failure);
        const { config, notes, title } = demo.data;
        const [cx, cy] = config.center,
          r = config.radius;
        document.getElementById("dots").checked = false;
        const taps = records.filter(
          (m) => m.kind === "tap" || m.kind === "star",
        );
        function strike(m, caption) {
          const n = notes.find(
            (n) =>
              n.kind === m.kind &&
              Math.abs(n.start - m.start) < 1e-5 &&
              n.token === m.token,
          );
          return { stamp: m.at, hand: m.hand, target: n.path[0], caption };
        }
        let frames, description;
        if (type === "launch") {
          const token = notes.some((n) => n.token === "7bV15[1:1]")
            ? "7bV15[1:1]"
            : "8<5[0.8721##0.1689]";
          const n = notes.find((n) => n.kind === "slide" && n.token === token);
          const wait = report.slide_timing.hovers.find(
            (m) => m.token === token && Math.abs(m.tap - n.head) < 1e-6,
          );
          if (!wait || Math.abs(wait.stroke_start - n.start) > 1e-6)
            throw Error("Expected a direct stroke for " + token);
          description =
            "星星启动    /    " +
            n.token +
            "    ·    等待 " +
            (n.wait_time * 1000).toFixed(1) +
            " ms    ·    划动 " +
            (n.slide_time * 1000).toFixed(1) +
            " ms";
          const mid = n.path[Math.max(1, Math.floor(n.path.length / 3))];
          // For a straight segment the two endpoints are the only path
          // vertices. Sample an interior time as well.
          const during =
            mid[0] < n.end
              ? mid
              : [
                  n.start + n.slide_time / 3,
                  ...[1, 2].map((i) => (2 * n.path[0][i] + mid[i]) / 3),
                ];
          // Use the same 60 Hz samples as slide_timing.hovers for the
          // airborne transfer from finger to palm. Keep the strike,
          // launch, moving contact and tail on their exact clocks.
          const waiting = (t) => Math.round(t * 60) / 60;
          frames = [
            [n.head, "击打"],
            [waiting((n.head + n.start) / 2), "等待"],
            [waiting(n.start - 0.02), "启动前"],
            [n.start, "启动"],
            [during[0], "划动", during],
            [n.end, "终点", n.path.at(-1)],
          ].map(([stamp, caption, target = n.path[0]]) => ({
            stamp,
            caption,
            target,
            hand: wait.hand,
          }));
        } else if (type === "rest") {
          description =
            "整圈滑条    /    空闲的左手在 2–3 键之间停靠，抬手让位后回框";
          const stop = report.rest.intervals.find(
            (q) =>
              q.hand === "L" &&
              q.start < 5.6 &&
              q.end > 7 &&
              q.between === "2–3",
          );
          if (!stop?.raised_frames)
            throw Error("No measured dodge in opening circle");
          frames = [
            [5.6, "停靠"],
            [5.95, "抬手"],
            [6.12, "让位"],
            [6.4, "扫过"],
            [6.65, "回落"],
            [7, "停稳"],
          ].map(([stamp, caption]) => ({
            stamp,
            caption,
            hand: "L",
            target: [stamp, 1 + 18 / r, 0],
          }));
        } else if (type === "trill") {
          description = "快速交互    /    连续两组三连击";
          frames = report.trills
            .slice(0, 2)
            .flatMap((q) =>
              taps
                .filter((m) => m.start >= q.start && m.start <= q.end)
                .map((m) => strike(m, "按键 " + m.token)),
            );
        } else if (type === "fan") {
          const first = records.find((m) => m.kind === "wifi");
          const rails = records.filter(
            (m) => m.kind === "wifi" && m.start === first.start,
          );
          if (rails.length !== 2 || rails[0].hand === rails[1].hand)
            throw Error("Missing paired WiFi stroke");
          const pair = rails.map((m) => {
            const route = notes.find(
              (n) =>
                n.kind === "wifi" &&
                n.lane === m.lane &&
                n.token === m.token &&
                Math.abs(n.start - m.start) < 1e-5,
            ).sweep;
            if (
              Math.abs(route[0][0] - m.stroke_start) > 1e-5 ||
              Math.abs(route.at(-1)[0] - m.end) > 1e-5
            )
              throw Error("WiFi clock mismatch");
            return { hand: m.hand, route };
          });
          description =
            "WiFi 星星    /    " + first.token + "    ·    双手向两侧展开";
          frames = Array.from({ length: 6 }, (_, i) => {
            const stamp =
              first.stroke_start + ((first.end - first.stroke_start) * i) / 5;
            const targets = pair.map(({ hand, route }) => {
              const j = route.findIndex(
                (p, k) => k > 0 && stamp <= p[0] + 1e-6,
              );
              const a = route[j - 1],
                b = route[j],
                f = (stamp - a[0]) / (b[0] - a[0]);
              return {
                hand,
                target: [
                  stamp,
                  a[1] + f * (b[1] - a[1]),
                  a[2] + f * (b[2] - a[2]),
                ],
              };
            });
            return {
              stamp,
              targets,
              caption: ["起划", "20%", "40%", "60%", "80%", "收尾"][i],
            };
          });
        } else {
          const s = report.retimed.toSorted(
            (a, b) => b.delay_ms - a.delay_ms,
          )[0];
          const n = notes.find(
            (n) =>
              n.kind === "slide" &&
              Math.abs(n.start - s.start) < 1e-5 &&
              n.token === s.token,
          );
          const head = taps.find(
            (m) => Math.abs(m.at - n.head) < 1e-5 && m.token === n.token,
          );
          const between = taps.filter(
            (m) =>
              m.start > s.start + 0.001 && m.start < s.stroke_start - 0.001,
          );
          const first = between.find((m) => m.hand !== head.hand);
          const second = between.find(
            (m) => m.hand !== first.hand && m.start > first.start,
          );
          description =
            "星星错位    /    " +
            n.token +
            "    ·    划动用时 " +
            ((s.end - s.stroke_start) * 1000).toFixed(1) +
            " ms";
          frames = [
            strike(head, "星头 " + head.token[0]),
            strike(first, "交互 " + first.token),
            strike(second, "交互 " + second.token),
          ];
          for (const [i, caption] of [
            [0, "起划"],
            [Math.floor(n.sweep.length / 2), "划动中"],
            [n.sweep.length - 1, "到达终点"],
          ]) {
            const target = n.sweep[i];
            frames.push({ stamp: target[0], hand: s.hand, target, caption });
          }
        }
        if (frames.length !== 6) throw Error("Unexpected phrase length");
        const sheet = document.createElement("canvas");
        const w = 540,
          h = 544,
          header = 100;
        sheet.width = w * 3;
        sheet.height = h * 2 + header + 8;
        const ctx = sheet.getContext("2d");
        function text(
          value,
          x,
          y,
          size = 23,
          fill = "#f6f9ff",
          align = "left",
        ) {
          ctx.fillStyle = fill;
          ctx.font = "600 " + size + 'px "Noto Sans CJK SC", sans-serif';
          ctx.textAlign = align;
          ctx.fillText(value, x, y);
        }
        ctx.fillStyle = "#12172b";
        ctx.fillRect(0, 0, sheet.width, sheet.height);
        text(title, 28, 42, 29);
        text(description, 28, 79, 22, "#b6c7e3");
        text("R   角色右手", 1150, 61, 21, "#88f8df");
        text("L   角色左手", 1310, 61, 21, "#ffabc0");
        text("圈径 48 px", 1468, 61, 21);
        frames.forEach((frame, i) => {
          const { stamp, caption } = frame;
          const palms = demo.pose(stamp);
          demo.drawLayers(stamp, "overlay");
          const marks = (frame.targets ?? [frame]).map(({ hand, target }) => {
            const right = hand === "R";
            const [x, y] = palms[right ? 0 : 1];
            const tx = cx + target[1] * r,
              ty = cy + target[2] * r;
            const err = Math.hypot(x - tx, y - ty);
            if ((type !== "rest" && err > 24) || !Number.isFinite(err))
              throw Error("Miss at " + stamp);
            return {
              x,
              y,
              tx,
              ty,
              err,
              hand,
              color: right ? "#88f8df" : "#ffabc0",
            };
          });
          ctx.save();
          ctx.translate(w * (i % 3), header + h * Math.floor(i / 3));
          ctx.fillStyle = "#262e46";
          ctx.fillRect(10, 0, w - 20, h - 16);
          for (const layer of ["model", "chart"]) {
            ctx.drawImage(
              document.getElementById(layer),
              360,
              0,
              1200,
              1080,
              10,
              0,
              w - 20,
              (w - 20) * 0.9,
            );
          }
          ctx.save();
          ctx.translate(10, 0);
          const scale = (w - 20) / 1200;
          ctx.scale(scale, scale);
          ctx.translate(-360, 0);
          for (const { tx, ty, color, x, y } of marks) {
            ctx.beginPath();
            ctx.arc(tx, ty, 24, 0, 2 * Math.PI);
            ctx.strokeStyle = "#12172b";
            ctx.lineWidth = 12;
            ctx.stroke();
            ctx.strokeStyle = color;
            ctx.lineWidth = 7;
            ctx.stroke();
            if (type === "rest") {
              ctx.beginPath();
              ctx.arc(x, y, 12, 0, 2 * Math.PI);
              ctx.lineWidth = 6;
              ctx.strokeStyle = color;
              ctx.stroke();
            }
            ctx.fillStyle = "#12172b";
            ctx.beginPath();
            ctx.arc(x, y, 8, 0, 2 * Math.PI);
            ctx.fill();
          }
          ctx.restore();
          text(stamp.toFixed(4) + " s", 32, 503, 21);
          if (type === "launch") {
            const [{ hand, color, err }] = marks;
            const p = demo.rig.model.parameters;
            const lift =
              p.values[p.ids.indexOf("ParamArm" + hand + "9")] *
              config.cabinet.reach_depth *
              0.14;
            if (
              err > 2 ||
              (i === 1 && lift < 10) ||
              ([0, 3, 5].includes(i) && Math.abs(lift) > 0.001)
            )
              throw Error(
                `Star contact mismatch at ${stamp} s, frame ${i}, ${hand} error ${err} px, lift ${lift} px`,
              );
            text(hand + "  " + caption, 193, 503, 20, color, "center");
            text(
              "离面 " + lift.toFixed(1) + " px",
              328,
              503,
              20,
              "#d6e0fa",
              "center",
            );
            text(err.toFixed(2) + " px", w - 32, 503, 20, "#d6e0fa", "right");
          } else if (type === "rest") {
            const p = demo.rig.model.parameters;
            const lift =
              p.values[p.ids.indexOf("ParamArmL9")] *
              config.cabinet.reach_depth *
              0.14;
            const [a, b] = palms;
            const gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
            text(caption, 179, 503, 21, "#ffabc0", "center");
            text(
              "离面 " + lift.toFixed(1) + " px",
              288,
              503,
              20,
              "#d6e0fa",
              "center",
            );
            text(
              "掌距 " + gap.toFixed(0) + " px",
              w - 32,
              503,
              20,
              "#d6e0fa",
              "right",
            );
          } else if (marks.length === 2) {
            text(caption, 184, 503, 21, "#ffffff");
            for (const { err, hand, color } of marks) {
              text(
                hand + " " + err.toFixed(2) + " px",
                hand === "R" ? 302 : 432,
                503,
                20,
                color,
                "center",
              );
            }
          } else {
            const [{ hand, color, err }] = marks;
            text(hand + "   " + caption, w / 2, 503, 22, color, "center");
            text(err.toFixed(2) + " px", w - 32, 503, 21, "#c5d4e9", "right");
          }
          ctx.restore();
        });
        return sheet.toDataURL("image/jpeg", 0.94).split(",")[1];
      },
      { report, records, type },
    );
    fs.writeFileSync(root + type + ".jpg", Buffer.from(jpg, "base64"));
    console.log(sid, type);
    if (type === "late-slide" || type === "launch") {
      await page.setViewportSize({ width: 1440, height: 900 });
      const query =
        type === "late-slide"
          ? "&wrists=1&t=120.76666667"
          : sid.startsWith("7-wonders")
            ? "&inspect=launch&t=22.54"
            : "&inspect=launch&view=chart&t=10.8284220675";
      await page.goto(base + "/?song=" + sid + query);
      await page.waitForFunction(() => window.demo || window.failure);
      await page.evaluate(async () => {
        if (window.failure) throw Error(window.failure);
        await document.fonts.ready;
      });
      if (
        type === "launch" &&
        !(await page.textContent("#metrics")).includes("等待")
      )
        throw Error("No launch timing on screen for " + sid);
      const name = type === "launch" ? "launch-guide" : "wrist";
      await page.screenshot({ path: root + name + ".jpg", quality: 94 });
    }
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
