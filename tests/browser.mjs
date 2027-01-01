// Run after maimai batch and verify. The UI must work with an audio clock,
// chart, model and editing modes, precise seeking and the real local HTTP server.
import assert from "node:assert/strict";
import "./glove.mjs";
import {
  stateAt,
  brushEvents,
  sweepPauses,
  visibleFrom,
} from "../live2d_maimai/frontend/track.js";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { previewOptions, serve } from "../live2d_maimai/frontend/server.mjs";

import { armPose, sleeveAxis } from "../live2d_maimai/frontend/camera.js";
import { sleeveFront } from "../live2d_maimai/frontend/renderer.js";
import {
  approach,
  railTime,
  timecode,
} from "../live2d_maimai/frontend/chart.js";

// An arm making an outer sweep must keep both bone lengths and a small
// relative bend, even if a low reach forces the bearing to turn early.
const cam = { upper_length: 396, forearm_length: 350 };
for (const [a, b, depth, heading] of [
  [-184, 150, 370, -1.3],
  [261, -200, 318, -1.18],
  [150, 392, 370, -1.5],
  [14, 395, 370, -1],
]) {
  const length = 50,
    bend = -0.1;
  const { x, y, handAngle, forearmDepth } = armPose(
    a,
    b,
    depth,
    cam,
    length,
    heading,
    bend,
  );
  const u = a - length * Math.cos(handAngle),
    v = b - length * Math.sin(handAngle);
  const dx = u - x,
    dy = v - y;
  assert.ok(
    Math.abs(Math.hypot(x, y, depth - forearmDepth) - cam.upper_length) < 1e-5,
  );
  assert.ok(
    Math.abs(Math.hypot(dx, dy, forearmDepth) - cam.forearm_length) < 1e-5,
  );
  const end = Math.sqrt(cam.forearm_length ** 2 - dx ** 2 - dy ** 2);
  assert.ok(
    Math.min(
      ...[end, -end].map((z) =>
        Math.abs(Math.hypot(x, y, depth - z) - cam.upper_length),
      ),
    ) < 1e-5,
  );
  assert.ok(Math.abs(Math.atan2(dy, dx) + bend - handAngle) < 1e-6);
  assert.ok(Math.hypot(dx, dy) >= 0.04 * cam.forearm_length);
}
assert.throws(() => armPose(1100, 0, 370, cam, 50, 0, 0), /cannot reach/);
// Exact pulses are independent of the nearest video exposure.
const active = [
  [0, 1, "off"],
  [1, 1, "tap"],
  [1, 2, "off"],
  [2, 2.6, "touch", 1.5, "2-6"],
  [2.6, 4, "off"],
];
assert.equal(stateAt(active, 1), "tap");
assert.equal(stateAt(active, 1.004), "off");
assert.equal(stateAt(active, 1.004, true), "tap");
assert.equal(stateAt(active, 2.4), "touch");
assert.equal(stateAt(active, 2.61), "off");
const lane = {
  start: 2,
  end: 3,
  token: "2-7",
  head: 1.5,
  sweep: [
    [2, 0, 0],
    [3, 1, 0],
  ],
};
const overlaps = brushEvents(
  lane,
  { R: active, L: [[1, 2.5, "tap"]] },
  60,
  (t, h, [, x]) => {
    assert.equal(h, "R");
    assert.ok(t >= 2);
    return x <= 0.3 || x > 0.9;
  },
);
assert.deepEqual(overlaps, [[2, 2.3, "R"]]);
lane.brushes = overlaps;
assert.equal(visibleFrom(lane, 2.4), 2.4);
assert.equal(visibleFrom(lane, 2.001), 2.3);
assert.equal(visibleFrom(lane, 1.9), 1.9);
assert.equal(railTime(lane, 2.001), 2.001);
assert.equal(visibleFrom(lane, 2.001), 2.3);
// The second hand starts at the same point after an airborne handoff.
// A seek into the gap must not erase more rail or rewind an earlier brush.
const relay = {
  ...lane,
  sweep: [
    [2, 0, 0],
    [2.3, 0.4, 0],
    [2.5, 0.4, 0],
    [2.6, 0.4, 0],
    [3, 1, 0],
  ],
  brushes: [],
};
relay.pauses = sweepPauses(relay.sweep);
assert.deepEqual(relay.pauses, [[2.3, 2.6]]);
for (const t of [2.45, 2.58, 2.3, 2.4]) {
  assert.equal(visibleFrom(relay, t), 2.3);
  assert.equal(visibleFrom(relay, t, false), 2.3);
  assert.equal(railTime(relay, t), t);
}
assert.equal(visibleFrom(relay, 2.7), 2.7);
assert.deepEqual(
  brushEvents(relay, { R: [[2.4, 2.55, "touch"]] }, 60, () => true),
  [],
);
relay.brushes = [[2.1, 2.72, "L"]];
assert.equal(visibleFrom(relay, 2.47), 2.72);
assert.equal(visibleFrom(relay, 2.47, false), 2.3);
assert.deepEqual(
  brushEvents({ ...lane, token: "2-6" }, { R: active }, 60, () => true),
  [],
);
assert.deepEqual(
  brushEvents(
    lane,
    {
      L: [
        [1, 2.8, "tap"],
        [2.8, 3, "off"],
      ],
    },
    60,
    () => true,
  ),
  [],
);
// One arm may be the owner of several rails, even with different heads.
assert.deepEqual(
  brushEvents(
    lane,
    { R: [[1, 3, "touch", 0.5, "8-4", [[1.5, "2-7"]]]] },
    60,
    () => true,
  ),
  [],
);
// A pair may converge only on its final leg. A different hand can
// legitimately brush the approach before the shared interval begins.
const common = { R: [[2, 3, "touch", 1.5, "8-7", [[1.5, "2-7", 2.5]]]] };
assert.deepEqual(
  brushEvents(lane, common, 60, (t, h, [, x]) => t < 2.1 && x <= 0.3),
  [[2, 2.3, "R"]],
);
assert.deepEqual(
  brushEvents(lane, common, 60, (t) => t >= 2.5),
  [],
);
// Expose a complete brush to the verifier instead of hiding the last pixel.
assert.deepEqual(
  brushEvents(lane, { R: [[1.1, 2.1, "touch"]] }, 60, () => true),
  [[2, 3, "R"]],
);

const path = { start: 2, end: 5 };
assert.equal(railTime(path, 1), 2);
assert.equal(railTime(path, 3), 3);
assert.equal(railTime(path, 5), 5);
assert.equal(railTime(path, 1.7), 2);
assert.equal(timecode(59.99999999999999), "1:00.000");
for (const speed of [0.25, 2.4, 5, 12]) {
  assert.equal(approach(1.29 / speed, speed).growth, 0);
  assert.equal(approach(0.92 / speed, speed).radius, 0.24);
  assert.ok(Math.abs(approach(0.38 / speed, speed).radius - 0.62) < 1e-10);
  assert.deepEqual(approach(0, speed), { growth: 1, radius: 1 });
}
for (const args of [
  ["--note-speed", "0"],
  ["--note-size", "NaN"],
  ["--note-size", "5"],
])
  assert.throws(() => previewOptions(args));
const custom = previewOptions(["--note-size=1.9", "--note-speed", "3.75"]);
assert.deepEqual(custom, { note_speed: 3.75, note_size: 1.9 });
for (const v of [
  [0, 0],
  [0, -44],
  [120, -20],
  [-9, 18],
  [0, 420],
]) {
  assert.deepEqual(sleeveAxis(v, 420, 0), v);
  const axis = sleeveAxis(v, 420, 0.46);
  assert.ok(axis.every(Number.isFinite));
  assert.ok(Math.hypot(...axis) >= Math.max(180, Math.hypot(...v)) - 0.001);
  assert.ok(Math.hypot(...axis) <= 420.001);
}
assert.deepEqual(sleeveAxis([420, 0], 420, 0.46), [420, 0]);
for (const side of [0, 1]) {
  const at = (reach) =>
    sleeveFront(
      { shoulder: [0, 0], elbow: [side ? -reach : reach, 190] },
      side,
      420,
    );
  assert.equal(at(-100), 0);
  assert.equal(at(0), 0);
  assert.equal(at(145), 1);
  for (let i = 0; i < 145; i++) {
    assert.ok(at(i + 1) >= at(i) && at(i + 1) - at(i) < 0.016);
  }
}

const browser = await launch();
const server = await serve();
try {
  const url = "http://127.0.0.1:" + server.address().port;
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  const errors = [];
  const modified = await serve(0, custom);
  try {
    await page.goto(
      "http://127.0.0.1:" + modified.address().port + "/?view=chart",
    );
    await page.waitForFunction(() => window.demo || window.failure);
    assert.deepEqual(
      await page.evaluate(() => demo.data.config.preview),
      custom,
    );
  } finally {
    modified.close();
  }
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.url());
  });
  await page.goto(url + "/?view=chart&t=22.615");
  await page.waitForFunction(() => window.demo || window.failure);
  assert.equal(await page.inputValue("#song"), "7-wonders-d5-v2");
  assert.equal(await page.inputValue("#costume"), "7-wonders-d5-v2");
  assert.equal(await page.evaluate(() => window.failure), undefined);
  assert.equal(await page.locator("#model").isVisible(), false);
  assert.equal(await page.locator("#wrists").isHidden(), true);
  // The simultaneous variant used to replace the four colours with gold.
  // Test actual canvas pixels in both camera scales, including zero holds.
  const pads = await page.evaluate(async () => {
    const { board } = await import("/chart.js");
    const cfg = await (await fetch("/data/7-wonders-d5-v2/chart.json")).json();
    const original = cfg.notes.find((n) => n.kind === "touch-hold");
    const canvas = document.createElement("canvas");
    canvas.width = 1920;
    canvas.height = 1080;
    const ctx = canvas.getContext("2d");
    const { radius, center, preview } = cfg.config;
    const checks = [];
    for (const [flags, duration] of [
      ["h", 1],
      ["he", 1],
      [original.flags, 0],
    ]) {
      const n = {
        ...original,
        flags,
        head: 1,
        path: [
          [1, 0, 0],
          [1 + duration, 0, 0],
        ],
      };
      const draw = await board(canvas, { ...cfg, notes: [n] });
      for (const overlay of [true, false]) {
        const [cx, cy] = overlay ? center : [960, 540];
        const r =
          ((64 * preview.note_size * radius) / 340) *
          0.21 *
          (overlay ? 1 : 490 / (radius + 62));
        for (const t of [0.93, 1, 1 + duration * 0.6, 1 + duration]) {
          draw(t, [], overlay, false, true);
          const pixels = [
            [0, -1],
            [1, 0],
            [-1, 0],
            [0, 1],
          ].map(([u, v]) =>
            Array.from(ctx.getImageData(cx + u * r, cy + v * r, 1, 1).data),
          );
          checks.push(pixels);
        }
      }
    }
    return checks;
  });
  for (const [red, yellow, blue, green] of pads) {
    assert.ok(red[0] > Math.max(red[1], red[2]) + 70);
    assert.ok(Math.min(yellow[0], yellow[1]) > yellow[2] + 70);
    assert.ok(blue[2] > Math.max(blue[0], blue[1]) + 35);
    assert.ok(green[1] > Math.max(green[0], green[2]) + 35);
  }
  // A WiFi is one 10-band fan that clears from the inside out, and a
  // TOUCH stays above a HOLD even when they occupy the same point.
  const fansAndTouches = await page.evaluate(async () => {
    const { board } = await import("/chart.js");
    const cfg = await (await fetch("/data/7-wonders-d5-v2/chart.json")).json();
    const canvas = document.createElement("canvas");
    canvas.width = 1920;
    canvas.height = 1080;
    const ctx = canvas.getContext("2d");
    const key = (n) => {
      const a = ((n - 0.5) * Math.PI) / 4;
      return [Math.sin(a), -Math.cos(a)];
    };
    const data = (notes) => ({
      ...cfg,
      config: {
        ...cfg.config,
        center: [960, 540],
        radius: 340,
        preview: { note_size: 1.5, note_speed: 2.4 },
      },
      notes,
    });
    const starts = [key(1), key(4), key(5), key(6)];
    const fanNotes = starts.slice(1).map((end, i) => ({
      kind: "wifi",
      token: "1w5[8:1]",
      flags: "",
      head: 0.5,
      lane: i - 1,
      path: [
        [1, ...starts[0]],
        [2, ...end],
      ],
    }));
    const fan = await board(canvas, data(structuredClone(fanNotes)));
    const blue = (x, y) => {
      const pixels = ctx.getImageData(
        Math.round(x) - 3,
        Math.round(y) - 3,
        7,
        7,
      ).data;
      for (let i = 0; i < pixels.length; i += 4)
        if (
          pixels[i + 2] > 150 &&
          pixels[i + 2] > pixels[i] + 40 &&
          pixels[i + 3] > 100
        )
          return true;
      return false;
    };
    const stops = Array.from(
      { length: 10 },
      (_, i) => 0.13 + (i * (1 - 0.13)) / 9,
    );
    const probe = (u) => {
      const A = starts[0].map((v, j) => v + u * (starts[1][j] - v));
      const B = starts[0].map((v, j) => v + u * (starts[2][j] - v));
      return [((A[0] + B[0]) / 2) * 340 + 960, ((A[1] + B[1]) / 2) * 340 + 540];
    };
    const visible = () => stops.map((u) => blue(...probe(u)));
    fan(1, [], true, false, true);
    const full = visible();
    fan(1.5, [], true, false, true);
    const half = visible();
    fan(2, [], true, false, true);
    const done = visible();
    const changed = data(structuredClone(fanNotes));
    changed.clearing_paths = {
      1: [
        [1, ...starts[0]],
        [1.5, ...starts[0].map((z, i) => 0.2 * z + 0.8 * starts[2][i])],
        [2, ...starts[2]],
      ],
    };
    const sweep = await board(canvas, changed);
    sweep(1.5, [], true, false, true);
    const retimed = visible();

    const spot = key(5).map((v) => v * 0.5);
    const hold = {
      kind: "hold",
      token: "5h",
      flags: "",
      head: 1,
      path: [
        [1, ...spot],
        [2, ...spot],
      ],
    };
    const touch = {
      kind: "touch",
      token: "A5",
      flags: "",
      head: 1,
      path: [[1, ...spot]],
    };
    const point = [
      Math.round(spot[0] * 340 + 960),
      Math.round(spot[1] * 340 + 540),
    ];
    const sample = async (notes) => {
      const draw = await board(canvas, data(structuredClone(notes)));
      draw(1.05, [], true, false, true);
      return [
        [0, 0],
        [0, -28],
        [-28, 0],
      ].map(([dx, dy]) =>
        Array.from(ctx.getImageData(point[0] + dx, point[1] + dy, 1, 1).data),
      );
    };
    // The assigned pad affects the hand cue only. Compare the actual
    // sprite drawn in the overlay with and without a jack assignment.
    const tapStyle = async (jack_pads) => {
      const chart = data([
        {
          kind: "tap",
          token: "1",
          flags: "",
          head: 1,
          path: [[1, ...starts[0]]],
        },
      ]);
      const draw = await board(canvas, { ...chart, jack_pads });
      const image = ctx.drawImage.bind(ctx);
      const styles = [];
      ctx.drawImage = (...args) => {
        styles.push([ctx.globalAlpha, args[3], args[4]]);
        return image(...args);
      };
      for (const t of [0.9, 1, 1.03]) draw(t, [], true, false, true);
      ctx.drawImage = image;
      return styles;
    };
    const measureFade = async (notes, trackPoint) => {
      const draw = await board(canvas, data(structuredClone(notes)));
      const image = ctx.drawImage.bind(ctx);
      const alphas = [];
      ctx.drawImage = (...args) => {
        if ((args[0].src || "").includes("slide-head"))
          alphas.push(ctx.globalAlpha);
        return image(...args);
      };
      const times = [0.2, 0.4, 0.5];
      const rows = [];
      for (const t of times) {
        alphas.length = 0;
        draw(t, [], true, false, true);
        rows.push([...alphas]);
      }
      ctx.drawImage = image;
      const [x, y] = trackPoint;
      draw(0.2, [], true, false, true);
      const low = Math.max(
        ...Array.from(
          ctx.getImageData(Math.round(x) - 3, Math.round(y) - 3, 7, 7).data,
        ).filter((_, i) => i % 4 === 3),
      );
      draw(0.5, [], true, false, true);
      const high = Math.max(
        ...Array.from(
          ctx.getImageData(Math.round(x) - 3, Math.round(y) - 3, 7, 7).data,
        ).filter((_, i) => i % 4 === 3),
      );
      return { rows, low, high };
    };
    const star = {
      kind: "star",
      token: "1-5[8:1]",
      flags: "",
      head: 0.5,
      lane: 0,
      path: [[0.5, ...starts[0]]],
    };
    const slide = {
      kind: "slide",
      token: "1-5[8:1]",
      flags: "",
      head: 0.5,
      lane: 0,
      path: [
        [1, ...starts[0]],
        [2, ...starts[2]],
      ],
    };
    const fanStar = { ...star, token: "1w5[8:1]" };
    return {
      full,
      retimed,
      half,
      done,
      hold: await sample([hold]),
      touch: await sample([touch]),
      both: await sample([hold, touch]),
      reverse: await sample([touch, hold]),
      tap: await tapStyle({}),
      jack: await tapStyle({ 0: { side: 0, xy: starts[0] } }),
      slideFade: await measureFade(
        [star, slide],
        starts[0]
          .map((v, j) => v + 0.25 * (starts[2][j] - v))
          .map((v, j) => v * 340 + [960, 540][j]),
      ),
      fanFade: await measureFade([fanStar, ...fanNotes], probe(stops[5])),
    };
  });
  assert.ok(fansAndTouches.full.every(Boolean));
  assert.equal(fansAndTouches.tap.length, 3);
  assert.deepEqual(fansAndTouches.jack, fansAndTouches.tap);
  assert.deepEqual(fansAndTouches.half.slice(0, 4), [
    false,
    false,
    false,
    false,
  ]);
  assert.ok(fansAndTouches.half.slice(4).every(Boolean));
  assert.equal(fansAndTouches.retimed.filter(Boolean).length, 3);
  assert.ok(fansAndTouches.done.every((v) => !v));
  assert.deepEqual(fansAndTouches.both, fansAndTouches.reverse);
  const touchWing = fansAndTouches.both[1];
  assert.ok(touchWing[2] > touchWing[0] + 30, touchWing.join(","));
  for (const fade of [fansAndTouches.slideFade, fansAndTouches.fanFade]) {
    assert.equal(fade.rows.length, 3);
    assert.ok(fade.rows.every((row) => row.length === 1));
    assert.ok(fade.rows[0][0] > 0 && fade.rows[0][0] < fade.rows[1][0]);
    assert.ok(fade.rows[1][0] < fade.rows[2][0]);
    assert.ok(Math.abs(fade.rows[2][0] - 1) < 1e-6);
    assert.ok(fade.low > 0 && fade.low < fade.high - 30);
    assert.ok(fade.high > 250);
  }
  const inspections = async (label) =>
    page
      .locator('#inspect optgroup[label^="' + label + '"] option')
      .evaluateAll((nodes) =>
        nodes.map((n) => ({ label: n.label, time: n.value })),
      );
  const trills = await inspections("快速交互");
  const arc = await inspections("掌面与触摸弧线");
  assert.equal(arc.filter((a) => +a.time > 99.28 && +a.time < 99.92).length, 8);
  assert.ok(arc.some((q) => /R\s+E8 \/ B8/.test(q.label)));
  const rim = await inspections("外圈扫键");
  assert.ok(
    rim.some(
      (q) => q.label.includes("R 8765 / L 1234") && Number(q.time) === 105,
    ),
  );
  assert.equal(trills.length, 115);
  assert.match(trills[0].label, /343.*LRL/);
  await page.selectOption("#inspect", trills[0].time);
  await page.waitForFunction(() => !document.getElementById("model").hidden);
  assert.ok(
    Math.abs(
      (await page.evaluate(() => document.querySelector("audio").currentTime)) -
        Number(trills[0].time),
    ) < 1e-5,
  );
  const sweeps = await inspections("多点扫键");
  // Four B/E groups now fit beneath the two palms on one frame each.
  assert.equal(sweeps.length, 11);
  for (const t of [85.9821, 90.9821, 95.9821, 98.4821]) {
    const touches = sweeps.filter((s) => Math.abs(Number(s.time) - t) < 0.001);
    assert.equal(touches.length, 1);
    assert.equal(touches[0].label.split(" / ").length, 4);
  }
  const seven = sweeps.filter(
    (hit) => Math.abs(+hit.time - 104.4642857) < 0.017,
  );
  assert.equal(seven.length, 4);
  assert.match(seven[0].label, /L Chf.*R E7.*-14.29 ms/);
  assert.match(seven.at(-1).label, /L E3.*R B4.*\+16.57 ms/);
  const currentTime = () =>
    page.evaluate(() => document.querySelector("#audio").currentTime);
  // Some contact times also occur in the frame-miss group. Pick by label.
  await page.selectOption("#inspect", { label: seven[0].label });
  const targets = [
    [
      ["L", "Chf[1:0]"],
      ["R", "E7"],
    ],
    [["R", "B6"]],
    [
      ["L", "B3"],
      ["R", "B5"],
    ],
    [
      ["L", "E3"],
      ["R", "B4"],
    ],
  ];
  for (const [i, hit] of seven.entries()) {
    if (i) await page.keyboard.press("BracketRight");
    assert.ok(Math.abs((await currentTime()) - Number(hit.time)) < 2e-6);
    const errorsAtHit = await page.evaluate((targets) => {
      const t = document.getElementById("audio").currentTime;
      const { center, radius, cabinet } = demo.data.config;
      const palms = demo.draw(t);
      const p = demo.rig.model.parameters;
      return targets.map(([hand, token]) => {
        const note = demo.data.notes.find(
          (n) => n.token === token && Math.abs(n.start - t) < 1 / 60,
        );
        const [, x, y] = note.path[0],
          [u, v] = palms["RL".indexOf(hand)];
        return [
          Math.hypot(center[0] + x * radius - u, center[1] + y * radius - v),
          Math.abs(p.values[p.ids.indexOf("ParamArm" + hand + "9")]) *
            cabinet.reach_depth *
            0.14,
        ];
      });
    }, targets[i]);
    for (const [xy, lift] of errorsAtHit) {
      assert.ok(xy < 2);
      assert.ok(lift < 0.001);
    }
  }
  await page.keyboard.press("BracketRight");
  assert.ok(Math.abs((await currentTime()) - Number(seven.at(-1).time)) < 2e-6);
  await page.keyboard.press("BracketLeft");
  assert.ok(Math.abs((await currentTime()) - Number(seven[2].time)) < 2e-6);
  const launches = await inspections("星星启动");
  assert.match(launches[0].label, /7bV15.*星头/);
  assert.ok(Math.abs(Number(launches[0].time) - 5) < 1e-6);
  assert.match(launches[0].label, /0:05\.000/);
  assert.match(launches[1].label, /等待中/);
  assert.match(launches[2].label, /启动 .*357.1 ms/);
  assert.match(launches[3].label, /终点/);
  const activation = await page.evaluate(() => {
    const n = demo.data.notes.find(
      (n) => n.kind === "slide" && Math.abs(n.head - 5) < 1e-6,
    );
    const [cx, cy] = demo.data.config.center;
    const r = demo.data.config.radius;
    // The reference moves from the finger to the palm while airborne.
    // Check every output frame of the hover and the interpolated midpoint.
    const mid = (n.head + n.start) / 2;
    const samples = [
      n.head,
      Math.round(mid * 60) / 60,
      n.start,
      n.start + 0.15,
      mid,
    ];
    for (let frame = Math.ceil(n.head * 60); frame < n.start * 60; frame++)
      samples.push(frame / 60);
    return samples.map((t) => {
      const [[x, y]] = demo.pose(t);
      const p = demo.rig.model.parameters;
      return [
        Math.hypot(x - cx - n.path[0][1] * r, y - cy - n.path[0][2] * r),
        p.values[p.ids.indexOf("ParamArmR9")],
      ];
    });
  });
  for (let j = 0; j < 3; j++) assert.ok(activation[j][0] < 2);
  assert.ok(activation[0][1] < 0.001 && activation[2][1] < 0.001);
  assert.ok(activation[1][1] > 0.45);
  assert.ok(activation[4][1] > 0.45 && activation[4][0] < 8);
  assert.ok(activation.slice(5).every(([distance]) => distance < 2));
  assert.ok(activation[3][0] > 60);
  await page.selectOption("#inspect", { label: launches[1].label });
  assert.match(
    await page.textContent("#metrics"),
    /等待 357\.1 ms.*滑轨 1428\.6 ms/,
  );
  const lateGuide = launches.find(
    (q) => q.label.includes("1w5") && q.label.includes("错位起划"),
  );
  assert.ok(lateGuide);
  await page.click("#solo");
  await page.selectOption("#inspect", { label: lateGuide.label });
  assert.match(await page.textContent("#metrics"), /错位 \+40\.0 ms/);
  assert.equal(await page.locator("#model").isHidden(), true);
  await page.keyboard.press("BracketLeft");
  assert.ok(Math.abs((await currentTime()) - 22.5) < 2e-6);
  assert.equal(await page.locator("#model").isHidden(), true);
  await page.click("#mix");
  const rests = await inspections("回框待机");
  assert.equal(rests[0].time, "0");
  assert.match(rests[0].label, /R 6–7.*L 2–3/);
  const swaps = await inspections("星头换手");
  assert.ok(swaps.some((item) => /R → L 7V52/.test(item.label)));
  assert.ok(swaps.some((item) => /L → R 8V61/.test(item.label)));
  const tails = await inspections("长星留尾与休息");
  assert.ok(tails.some((item) => /整理手套/.test(item.label)));
  assert.ok(tails.some((item) => /回到断点/.test(item.label)));
  const brushes = await inspections("提前消轨");
  assert.ok(
    brushes.some((item) => Math.abs(Number(item.time) - 52.32143) < 0.0001),
  );
  assert.ok((await inspections("双掌分侧接轨")).length >= 2);
  const fans = await inspections("WiFi 双手展开");
  assert.equal(fans.length, 3);
  assert.match(fans[1].label, /1w5.*展开/);
  await page.selectOption("#inspect", { label: fans[0].label });
  const distance = () =>
    page.evaluate(() => {
      const [[x, y], [a, b]] = demo.pose(
        document.getElementById("audio").currentTime,
      );
      return Math.hypot(x - a, y - b);
    });
  assert.ok(Math.abs((await currentTime()) - 22.54) < 2e-6);
  assert.ok((await distance()) < 2);
  await page.keyboard.press("BracketRight");
  const spread = await distance();
  assert.ok(spread > 180);
  await page.keyboard.press("BracketRight");
  assert.ok((await distance()) > spread + 180);
  await page.selectOption("#inspect", trills[0].time);
  const wristPixel = () =>
    page.evaluate(() => {
      const [x, y] = demo.rig.joints[0].elbow.map(Math.round);
      return Array.from(
        document
          .querySelector("#chart")
          .getContext("2d")
          .getImageData(x, y, 1, 1).data,
      );
    });
  const unmarked = await wristPixel();
  await page.check("#wrists");
  assert.deepEqual(await wristPixel(), [130, 248, 226, 255]);
  await page.uncheck("#wrists");
  assert.deepEqual(await wristPixel(), unmarked);
  await page.selectOption("#inspect", { index: 1 });
  await page.waitForFunction(
    () => document.querySelector("#audio").currentTime > 104,
  );
  const t = await page.evaluate(
    () => document.querySelector("audio").currentTime,
  );
  assert.equal(await page.locator("#model").isVisible(), true);
  await page.keyboard.press("Shift+ArrowRight");
  const adjusted = await page.evaluate(
    () => document.querySelector("audio").currentTime,
  );
  assert.ok(Math.abs(adjusted - t - 0.001) < 0.0001);
  const pose = () =>
    page.evaluate(() => demo.draw(document.querySelector("audio").currentTime));
  const before = await pose();
  await page.click("#clean");
  assert.equal(await page.locator("#chart").isHidden(), true);
  assert.equal(await page.locator("#review").isHidden(), true);
  await page.click('[data-layer="overlay"]');
  assert.equal(await page.locator("#chart").isVisible(), true);
  assert.match(
    await page.textContent("#command"),
    /7-wonders-d5-v2 --layer overlay$/,
  );
  await page.click('[data-matte="light"]');
  assert.equal(await page.locator("#matte").getAttribute("class"), "light");
  await page.setInputFiles("#file", "artifacts/media/7-wonders/bg.png");
  await page.waitForFunction(
    () => document.querySelector("#matte").className === "photo",
  );
  assert.ok(
    await page.evaluate(() =>
      document.querySelector("#matte").style.backgroundImage.includes("blob:"),
    ),
  );
  await page.click('[data-layer="chart"]');
  assert.equal(await page.locator("#model").isHidden(), true);
  await page.click("#mix");
  assert.equal(await page.locator("#matte").isHidden(), true);
  assert.equal(await page.locator("#review").isVisible(), true);
  assert.deepEqual(await pose(), before);
  assert.equal(
    await page.evaluate(() => document.querySelector("audio").currentTime),
    adjusted,
  );
  // Both views must read the same motion and keep the audio cursor.
  // The native player has no per-mesh transforms, layer overrides or
  // cabinet-only wrist guides. Only the chart's coordinate frame moves.
  for (const mode of ["native", "cabinet"]) {
    await Promise.all([
      page.waitForURL((u) => u.searchParams.get("rig") === mode),
      page.selectOption("#projection", mode),
    ]);
    await page.waitForFunction(() => window.demo || window.failure);
    assert.equal(await page.evaluate(() => window.failure), undefined);
    assert.ok(Math.abs((await currentTime()) - adjusted) < 2e-6);
    const view = await page.evaluate(() => {
      const { center, radius } = demo.data.config;
      const { projected, armLayers, joints } = demo.rig;
      return { center, radius, modified: [!!projected, !!armLayers, !!joints] };
    });
    const native = mode === "native";
    assert.deepEqual(view.modified, Array(3).fill(!native));
    assert.equal(await page.locator("#wrists").isHidden(), native);
    assert.equal(view.radius, native ? 204 : 312.8);
    assert.deepEqual(view.center, [960, native ? 831 : 598]);
    if (native) {
      assert.match(await page.textContent("#command"), / --native$/);
      for (const [i, p] of (await pose()).entries()) {
        for (let j = 0; j < 2; ++j)
          assert.ok(
            Math.abs(
              (p[j] - view.center[j]) / view.radius -
                (before[i][j] - [960, 598][j]) / 312.8,
            ) < 1e-5,
          );
      }
    } else assert.deepEqual(await pose(), before);
  }
  await page.selectOption("#rate", "0.5");
  await page.click("#play");
  await page.waitForFunction(
    (start) => document.querySelector("audio").currentTime > start + 0.1,
    t,
  );
  await page.click("#play");
  await page.click("#dots");
  await page.click("#full");
  await page.waitForFunction(() => !!document.fullscreenElement);
  await page.evaluate(() => document.exitFullscreen());
  if (await page.locator('#costume option[value="7-wonders-d5"]').count()) {
    const at = await page.evaluate(
      () => document.querySelector("audio").currentTime,
    );
    for (const id of ["7-wonders-d5", "7-wonders-d5-v2"]) {
      await Promise.all([
        page.waitForURL((u) => u.searchParams.get("song") === id),
        page.selectOption("#costume", id),
      ]);
      await page.waitForFunction(() => window.demo || window.failure);
      assert.equal(await page.inputValue("#song"), id);
      assert.ok(
        Math.abs(
          (await page.evaluate(
            () => document.querySelector("audio").currentTime,
          )) - at,
        ) < 1e-5,
      );
      assert.equal(await page.inputValue("#rate"), "0.5");
      assert.equal(await page.isChecked("#dots"), false);
      assert.equal(
        await page.evaluate(
          () => demo.data.config.cabinet.stabilize_elbows ?? false,
        ),
        true,
      );
      assert.deepEqual(
        await page.evaluate(() =>
          demo.rig.hands.map((index) => demo.rig.model.drawables.ids[index]),
        ),
        ["ArtMesh243", id.endsWith("-v2") ? "ArtMesh250" : "ArtMesh274"],
      );
      const { layers, parked, current } = await page.evaluate(() => {
        const layers = demo.rig.armLayers.map(({ groups }) =>
          groups[0].map((i) => demo.rig.model.drawables.ids[i]),
        );
        const parked = demo
          .pose(0)
          .map(([x, y]) => [Math.round(x), Math.round(y)]);
        const current = demo.pose(document.getElementById("audio").currentTime);
        return { layers, parked, current };
      });
      const caps = id.endsWith("-v2")
        ? [
            [20, 343],
            [32, 344],
          ]
        : [[253], [57]];
      for (const h of [0, 1]) {
        for (const n of caps[h]) assert.ok(layers[h].includes("ArtMesh" + n));
        assert.ok(current[h].every(Number.isFinite));
      }
      assert.deepEqual(parked, [
        [Math.round(960 - 312.8 - 18), 598],
        [Math.round(960 + 312.8 + 18), 598],
      ]);
    }
  }
  await page.selectOption("#song", "tsunagite-d6-v2");
  await page.waitForFunction(() => window.demo?.data.difficulty === 6);
  const jacks = await inspections("内外键纵连");
  assert.equal(jacks.length, 41);
  const run = jacks.filter((hit) => hit.label.includes("/17"));
  assert.equal(run.length, 17);
  assert.match(run[0].label, /1\/17.*R 内屏 A1/);
  assert.match(run[1].label, /2\/17.*L 外键 1/);
  await page.selectOption("#inspect", { label: run[0].label });
  for (const [i, hit] of run.entries()) {
    if (i) await page.keyboard.press("BracketRight");
    assert.ok(Math.abs((await currentTime()) - Number(hit.time)) < 2e-6);
    const { pad, side, index, error, otherLift } = await page.evaluate(() => {
      const t = document.getElementById("audio").currentTime;
      const { center, radius } = demo.data.config;
      const n = demo.data.notes.find(
        (n) => n.strike && Math.abs(n.start - t) < 1e-5,
      );
      const { pad, side, index, xy } = n.strike;
      const [x, y] = demo.draw(t)[side];
      const p = demo.rig.model.parameters;
      return {
        pad,
        side,
        index,
        error: Math.hypot(
          x - center[0] - radius * xy[0],
          y - center[1] - radius * xy[1],
        ),
        otherLift: p.values[p.ids.indexOf(side ? "ParamArmR9" : "ParamArmL9")],
      };
    });
    assert.equal(pad, i % 2 ? "1" : "A1");
    assert.equal(index, i + 1);
    assert.equal(side, i % 2);
    assert.ok(error < 1);
    if (i > 0 && i < 16) {
      assert.ok(otherLift > 0.8);
      assert.match(await page.textContent("#metrics"), /触点误差.*另一手抬起/);
    }
  }
  const feeds = await inspections("触摸接滑轨");
  const exchange = feeds.find((r) => r.label.includes("双弧交点 · 换手"));
  assert.ok(exchange);
  await page.selectOption("#inspect", { label: exchange.label });
  // The trajectories meet, but the two rendered palms stay apart.
  const spacing = await distance();
  // Scale the glove envelope and keep the 4 px screen-space clearance
  // on each side. The rail check also tests both rendered alpha masks.
  const halfSpan = (93.465 - 4 + 3) * (1732.5 / 1830) + 4;
  assert.ok(Math.abs(spacing - 2 * halfSpan) < 1, String(spacing));
  assert.match(await page.textContent("#metrics"), /沿原侧返回/);
  const short = feeds.filter(
    (r) => Number(r.time) > 120.71 && Number(r.time) < 120.81,
  );
  assert.equal(short.length, 6);
  assert.match(short[0].label, /触摸/);
  assert.match(short[2].label, /起划/);
  assert.match(short[5].label, /终点/);
  const span = Number(short[5].time) - Number(short[2].time);
  assert.ok(span > 0.065 && span < 0.085);
  await page.selectOption("#inspect", { label: short[2].label });
  assert.match(await page.textContent("#metrics"), /划动.*平均速度为谱面/);
  const avoid = await inspections("抬手避让");
  assert.equal(avoid.length, 3);
  assert.match(avoid[1].label, /L 2–3.*掌距 124 px/);
  await page.selectOption("#inspect", { label: avoid[0].label });
  for (let j = 0; j < avoid.length; j++) {
    if (j) await page.keyboard.press("BracketRight");
    const [x, y, z] = await page.evaluate(() => {
      const [, [x, y]] = demo.pose(
        document.getElementById("audio").currentTime,
      );
      const p = demo.rig.model.parameters;
      return [x, y, p.values[p.ids.indexOf("ParamArmL9")]];
    });
    assert.ok(Math.abs((await currentTime()) - Number(avoid[j].time)) < 2e-6);
    assert.ok(Math.abs(y - 598) < 1);
    if (j === 1) {
      assert.ok(x > 960 + 312.8 + 110 && z > 0.98);
      assert.ok(Math.abs((await distance()) - 124.44) < 1);
    } else {
      assert.ok(Math.abs(x - (960 + 312.8 + 18)) < 1 && z < 0.001);
    }
  }
  const slides = await inspections("错位起划");
  const roll = slides.find((r) => r.label.includes("8-4[1:2]"));
  assert.ok(roll);
  await page.selectOption("#inspect", roll.time);
  const clocks = await page.evaluate(() => {
    const n = demo.data.notes.find((q) => q.slide && q.token === "8-4[1:2]");
    const now = document.getElementById("audio").currentTime;
    const first = demo.pose(now),
      joints = structuredClone(demo.rig.joints);
    demo.pose(now + 0.15);
    const replay = demo.pose(now);
    return {
      head: n.head,
      wait: n.wait_time,
      nominal: n.start,
      sweep: n.sweep[0][0],
      end: n.end,
      tail: n.sweep.at(-1)[0],
      now,
      first,
      replay,
      joints,
      jumped: demo.rig.joints,
    };
  });
  assert.ok(clocks.wait > 0);
  assert.ok(Math.abs(clocks.head + clocks.wait - clocks.nominal) < 1e-7);
  assert.ok(clocks.sweep - clocks.nominal > 2);
  assert.ok(Math.abs(clocks.now - clocks.sweep) < 1e-5);
  assert.equal(clocks.end, clocks.tail);
  assert.deepEqual(clocks.first, clocks.replay);
  assert.deepEqual(clocks.joints, clocks.jumped);
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 800 });
    assert.equal(await page.locator("#wrists").isVisible(), true);
    assert.ok(
      await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    );
  }
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  await page.click("#clean");
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  const response = await fetch(url + "/data/7-wonders-d5-v2/track.mp3", {
    headers: { Range: "bytes=300-399" },
  });
  assert.equal(response.status, 206);
  assert.equal((await response.arrayBuffer()).byteLength, 100);
  assert.equal((await fetch(url + "/.env")).status, 404);
  await page.goto(url + "/?song=umiyuri-d5-v2&view=chart&wrists=1");
  await page.waitForFunction(() => window.demo || window.failure);
  const lows = await inspections("4、5 键姿势");
  assert.ok(lows.every((r, i) => !i || +r.time > +lows[i - 1].time));
  const low = lows.findIndex((r) => r.time === "7.25");
  assert.ok(low >= 0);
  assert.match(lows[low].label, /R 5 键 \/ L 4 键/);
  await page.selectOption("#inspect", { label: lows[low].label });
  await page.waitForFunction(
    () => document.getElementById("audio").currentTime === 7.25,
  );
  assert.ok(await page.isVisible("#model"));
  assert.ok(await page.isChecked("#wrists"));
  const lowCaption = await page.textContent("#metrics");
  const lowAngles = lowCaption.match(
    /大臂偏角.*小臂投影.*R ([\d.]+)°.*L ([\d.]+)°/,
  );
  assert.ok(lowAngles, lowCaption);
  // Both upper arms hang near the vertical and have comparable angles.
  assert.ok(
    lowAngles.slice(1).every((a) => +a < 15),
    lowCaption,
  );
  assert.ok(Math.abs(lowAngles[1] - lowAngles[2]) < 2, lowCaption);
  for (const [anchor, time, next, sid = "7-wonders-d5-v2"] of [
    ["low", lows[low].time, lows[low + 1].time, "umiyuri-d5-v2"],
    ["wifi", fans[0].time, fans[1].time],
    ["sweep", seven[0].time, seven[1].time],
    ["rest", rests[0].time, rests[1].time],
    ["launch", launches[1].time, launches[2].time],
    ["dodge", avoid[0].time, avoid[1].time, "tsunagite-d6-v2"],
    ["jack", run[0].time, run[1].time, "tsunagite-d6-v2"],
    [
      "feed",
      exchange.time,
      feeds[feeds.indexOf(exchange) + 1].time,
      "tsunagite-d6-v2",
    ],
  ]) {
    await page.goto(
      url + "/?song=" + sid + "&inspect=" + anchor + "&t=" + time,
    );
    await page.waitForFunction(() => window.demo || window.failure);
    assert.equal(await page.inputValue("#inspect"), time);
    await page.keyboard.press("BracketRight");
    assert.ok(Math.abs((await currentTime()) - Number(next)) < 2e-6);
  }
  // The standalone chart has no model or playback report. Navigating its
  // star clock must keep the enlarged chart, even on keyboard steps.
  const chartId = "tsunagite-d6-v2";
  const songs = await (await fetch(url + "/songs")).json();
  const chartOnly = {
    ...songs.find((s) => s.id === chartId),
    model: "仅谱面",
    textures: [],
    verified: false,
  };
  await page.route("**/songs", (route) => route.fulfill({ json: [chartOnly] }));
  await page.goto(
    url + "/?song=" + chartId + "&inspect=launch&t=10.3923720675",
  );
  await page.waitForFunction(() => window.demo || window.failure);
  assert.equal(await page.evaluate(() => window.failure), undefined);
  assert.equal(await page.locator("#mix").isDisabled(), true);
  assert.equal(await page.locator("#review").isVisible(), true);
  assert.equal(await page.locator("#report").isHidden(), true);
  assert.match(
    await page.textContent("#metrics"),
    /等待 872\.1 ms.*滑轨 168\.9 ms/,
  );
  await page.keyboard.press("BracketRight");
  assert.ok(Math.abs((await currentTime()) - 10.8284220675) < 2e-6);
  await page.keyboard.press("BracketRight");
  assert.ok(Math.abs((await currentTime()) - 11.2644720675) < 2e-6);
  assert.equal(await page.locator("#model").isHidden(), true);
  assert.equal(await page.evaluate(() => !!demo.rig), false);
  await page.selectOption("#inspect", { index: 0 });
  assert.match(await page.textContent("#metrics"), /谱面.*组滑轨/);
  await page.unroute("**/songs");
  assert.deepEqual(errors, []);
  console.log("Browser smoke test passed");
} finally {
  await browser.close();
  server.close();
}
