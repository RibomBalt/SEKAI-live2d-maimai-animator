// Replay the serialized curves on a second, unmodified Cubism Core model.
// No planner data is used to compute a pose. Check visibility, draw order
// and active geometry in addition to the two palm markers.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";
import { serve } from "../live2d_maimai/frontend/server.mjs";

async function audit({ song, events, shots, textures }) {
  if (window.failure) throw Error(window.failure);
  const { rig, data } = demo;
  if (rig.projected || rig.armLayers || data.config.cabinet)
    throw Error("Native replay has a projection layer");
  const prefix = "/data/" + song + "/",
    config = (await (await fetch(prefix + "chart.json")).json()).config;
  const motion = await (await fetch(prefix + "motion.json")).json();
  const buffer = await (await fetch(prefix + "model.moc3")).arrayBuffer();
  const c = window.Live2DCubismCore,
    moc = c.Moc.fromArrayBuffer(buffer.slice(0));
  const raw = c.Model.fromMoc(moc),
    p = raw.parameters,
    d = raw.drawables;
  const ids = Object.fromEntries(p.ids.map((name, i) => [name, i]));
  const hands = config.arms.map((arm) =>
    arm.meshes
      .map((s) => d.ids.indexOf(s))
      .find((i) => i >= 0 && d.vertexCounts[i] === arm.vertices),
  );
  const scale = config.cabinet.body_scale,
    origin = config.cabinet.body_origin_y;
  const { center, radius } = data.config;
  const ratio = scale / config.scale;
  const at = (i, j) => [
    960 + d.vertexPositions[i][2 * j] * scale,
    origin - d.vertexPositions[i][2 * j + 1] * scale,
  ];
  const palms = () => hands.map((i, h) => at(i, config.arms[h].vertex));
  // Read the second Core model independently. The reference changes
  // with the actual finger spread encoded in the motion, never the chart.
  function contacts() {
    if (config.button_contact !== "middle") return palms();
    return palms().map((xy, h) => {
      const g = p.values[ids["ParamFinger" + "RL"[h]]];
      if (g >= -4) return xy;
      const pad = at(hands[h], config.arms[h].middle_vertex);
      if (g <= -8) return pad;
      return xy.map((v, i) => v + ((pad[i] - v) * (-4 - g)) / 4);
    });
  }
  const dist = ([x, y], [u, v]) => Math.hypot(x - u, y - v);
  const set = (name, v) => {
    p.values[ids[name]] = v;
  };
  function update() {
    d.resetDynamicFlags();
    raw.update();
  }
  // Turn the forearm through 180 degrees. The midpoint of two palm
  // samples is the elbow, irrespective of the length or wrist angle.
  function neutral(a, b, l, r) {
    p.values.set(p.defaultValues);
    for (const [h, arm] of config.arms.entries()) {
      for (const [k, v] of Object.entries(arm.fixed)) set(k, v);
      for (const [j, value] of [a, b, -5, l, r].entries())
        set("ParamArm" + "RL"[h] + (j + 1), value);
    }
    update();
    return palms();
  }
  function elbow(a, l) {
    const start = neutral(a, 0, l, 0),
      end = neutral(a, 45, l, 0);
    return start.map((q, i) => q.map((v, k) => (v + end[i][k]) / 2));
  }
  const extended = elbow(0, 0),
    rotated = elbow(60, 0);
  const shoulders = extended.map(([x, y], h) => {
    const [u, v] = rotated[h],
      k = ((h ? 1 : -1) * Math.sqrt(3)) / 2;
    return [(u + x) / 2 + (v - y) * k, (v + y) / 2 - (u - x) * k];
  });
  // Sample both signs. On these rigs Arm4 = -20 also shortens the arm.
  const minFold = p.minimumValues[ids.ParamArmR4];
  const maxFold = p.maximumValues[ids.ParamArmR4];
  const spans = Array.from({ length: maxFold - minFold + 1 }, (_, i) =>
    elbow(0, i + minFold).map((joint, h) => dist(joint, shoulders[h])),
  );
  const upper = shoulders.map((_, h) => {
    const lengths = spans.map((row) => row[h]);
    return [Math.min(...lengths), Math.max(...lengths)];
  });
  const masks = new Set(d.masks.flatMap((list) => Array.from(list)));
  const cabinetLengths = upper.map(() => [Infinity, 0]);
  // Fixed upper arm, wrist, body and hand pose. Test the three extra
  // channels directly, without assuming anything from their parameter IDs.
  const neutralHands = neutral(0, 0, 0, 0);
  let auxiliaryShift = 0;
  for (const name of p.ids.filter((id) => /^ParamArm[RL][789]$/.test(id))) {
    for (const edge of [p.minimumValues, p.maximumValues]) {
      set(name, edge[ids[name]]);
      update();
      palms().forEach((pt, j) => {
        auxiliaryShift = Math.max(auxiliaryShift, dist(pt, neutralHands[j]));
      });
    }
    set(name, p.defaultValues[ids[name]]);
  }
  // Recover the raw elbow on every display frame without any planner
  // geometry. Arm2 rotates the entire forearm by 180 degrees from 0 to
  // 45. Its centre is unaffected by finger position or a moving torso.
  const angles = [[], []],
    positions = [[], []];
  function recordElbows(points) {
    function turned(value) {
      set("ParamArmR2", value);
      set("ParamArmL2", value);
      update();
      return palms();
    }
    const initial = turned(0),
      opposite = turned(45);
    for (const [h, [x, y]] of points.entries()) {
      const [u, v] = initial[h].map((a, k) => (a + opposite[h][k]) / 2);
      positions[h].push([u, v]);
      angles[h].push(Math.atan2(y - v, x - u));
    }
  }
  function summarize(values) {
    const ordered = values.toSorted((a, b) => a - b);
    const maximum = ordered.at(-1);
    return {
      p95: ordered[Math.floor(0.95 * ordered.length)],
      maximum,
      peak_frame: values.indexOf(maximum) + 1,
    };
  }
  function movement(h) {
    const turn = [],
      speed = [],
      acceleration = [];
    const position = positions[h],
      theta = angles[h];
    for (let i = 1; i < position.length; i++) {
      const dt = theta[i] - theta[i - 1];
      turn.push(
        (Math.abs(Math.atan2(Math.sin(dt), Math.cos(dt))) * 180) / Math.PI,
      );
      speed.push(dist(position[i], position[i - 1]));
      if (i >= 2)
        acceleration.push(
          Math.hypot(
            ...position[i].map(
              (x, j) => x - 2 * position[i - 1][j] + position[i - 2][j],
            ),
          ),
        );
    }
    return {
      elbow_step_px: summarize(speed),
      elbow_second_difference_px: summarize(acceleration),
      elbow_to_palm_turn_deg: summarize(turn),
    };
  }
  const cursors = motion.Curves.map(({ Target, Id, Segments }) => {
    const index = ids[Id];
    if (
      Target !== "Parameter" ||
      index === undefined ||
      Segments[0] !== 0 ||
      Segments.at(-2) !== motion.Meta.Duration
    )
      throw Error("Invalid parameter curve " + Id);
    return { index, keys: Segments, j: 0 };
  });
  function direct(t) {
    p.values.set(p.defaultValues);
    for (const cursor of cursors) {
      const { keys: s, index } = cursor;
      let i = cursor.j;
      while (i + 5 < s.length && t > s[i + 3]) i += 3;
      if (s[i + 2] !== 0 || s[i + 3] <= s[i])
        throw Error("Not a forward linear segment");
      cursor.j = i;
      const u = (t - s[i]) / (s[i + 3] - s[i]);
      p.values[index] = s[i + 1] * (1 - u) + s[i + 4] * u;
    }
    update();
  }
  const { loadModel } = await import("/core.js");
  const { renderer, player } = await import("/renderer.js");
  const enhanced = loadModel(buffer, config.arms);
  const pose = player(enhanced, motion, config);
  const canvas = () => {
    const node = document.createElement("canvas");
    node.width = 1920;
    node.height = 1080;
    return node;
  };
  const compare = canvas(),
    cabinet = canvas(),
    model = document.querySelector("#model");
  const urls = textures.map((s) => prefix + s);
  const reference = await renderer(compare, { model: raw }, urls, {
    scale,
    origin_y: origin,
  });
  const draw = await renderer(cabinet, enhanced, urls, config);
  const sheet = canvas();
  sheet.width = 1512;
  sheet.height = 1106;
  const ctx = sheet.getContext("2d");
  ctx.fillStyle = "#101926";
  ctx.fillRect(0, 0, sheet.width, sheet.height);
  ctx.font = "600 26px system-ui";
  ctx.fillStyle = "#ffffff";
  ctx.fillText("同一份 motion3.json   /   " + song, 34, 45);
  const views = [
    [config.center, config.radius],
    [center, radius],
  ];
  for (const [j, label] of ["机台投影", "Cubism 原生回放"].entries()) {
    ctx.fillStyle = "#90edde";
    ctx.fillText(
      label + "    R " + views[j][1].toFixed(0) + " px",
      30,
      91 + 515 * j,
    );
  }
  function picture(j, t) {
    for (const [r, img] of [cabinet, compare].entries()) {
      const x = 28 + 488 * j,
        y = 111 + 515 * r,
        w = 477;
      ctx.save();
      ctx.translate(x, y);
      ctx.fillStyle = "#2b4056";
      ctx.fillRect(0, 0, w, 421);
      ctx.drawImage(img, 348, 0, 1224, 1080, 0, 0, w, 421);
      const [[cx, cy], radius] = views[r];
      ctx.strokeStyle = "#a9efe39a";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(
        ((cx - 348) * w) / 1224,
        (cy * 421) / 1080,
        (radius * w) / 1224,
        0,
        Math.PI * 2,
      );
      ctx.stroke();
      ctx.fillStyle = "#cedde9";
      ctx.font = "500 20px system-ui";
      ctx.fillText(t.toFixed(3) + " s", 0, 447);
      ctx.restore();
    }
  }
  const frames = Math.ceil(60 * motion.Meta.Duration - 1e-8);
  const frameTimes = new Set(Array.from({ length: frames }, (_, i) => i / 60));
  const times = new Set([
    ...frameTimes,
    ...events,
    ...shots,
    motion.Meta.Duration,
  ]);
  for (const curve of motion.Curves)
    if (/^ParamArm[RL][12]$/.test(curve.Id))
      for (let i = 0; i < curve.Segments.length; i += 3)
        times.add(curve.Segments[i]);
  let maximum = 0,
    vertexError = 0,
    alphaError = 0,
    projection = 0,
    vertices = 0,
    outside = 0,
    largest = 0,
    witness = null;
  const pixels = [];
  const now = rig.model.drawables;
  for (const t of [...times].sort((a, b) => a - b)) {
    direct(t);
    const live = demo.pose(t),
      rawPalms = contacts();
    for (let h = 0; h < 2; h++)
      maximum = Math.max(maximum, dist(rawPalms[h], live[h]));
    if (!frameTimes.has(t) && !shots.includes(t)) continue;
    for (let i = 0; i < d.count; i++) {
      if ((d.dynamicFlags[i] & 1) !== (now.dynamicFlags[i] & 1))
        throw Error("Visibility mismatch " + d.ids[i]);
      if (!(d.dynamicFlags[i] & 1) && !masks.has(i)) continue;
      if (now.renderOrders[i] !== d.renderOrders[i])
        throw Error("Draw order mismatch");
      alphaError = Math.max(
        alphaError,
        Math.abs(now.opacities[i] - d.opacities[i]),
      );
      const v = now.vertexPositions[i],
        w = d.vertexPositions[i];
      vertices += v.length / 2;
      for (let k = 0; k < v.length; k += 2)
        if (v[k] !== w[k] || v[k + 1] !== w[k + 1])
          vertexError = Math.max(
            vertexError,
            scale * Math.hypot(v[k] - w[k], v[k + 1] - w[k + 1]),
          );
    }
    const screen = pose(t);
    for (const [h, j] of enhanced.joints.entries()) {
      const [x, y] = screen[h];
      projection = Math.max(
        projection,
        dist(rawPalms[h], [
          960 + (x - 960) * ratio,
          origin + (y - config.origin_y) * ratio,
        ]),
      );
      if (!frameTimes.has(t)) continue;
      const span = dist(j.shoulder, j.elbow);
      const a = cabinetLengths[h];
      a[0] = Math.min(a[0], span);
      a[1] = Math.max(a[1], span);
      const diff = Math.max(upper[h][0] - span, span - upper[h][1]);
      if (diff > 1) outside++;
      if (diff > largest) {
        largest = diff;
        witness = {
          time: t,
          hand: "RL"[h],
          upper_px: span,
          shoulder: j.shoulder,
          elbow: j.elbow,
        };
      }
    }
    if (shots.includes(t)) {
      demo.drawLayers(t, "model");
      reference();
      draw();
      const read = (image) => {
        const gl = image.getContext("webgl2"),
          rgba = new Uint8Array(1920 * 1080 * 4);
        gl.readPixels(0, 0, 1920, 1080, gl.RGBA, gl.UNSIGNED_BYTE, rgba);
        return rgba;
      };
      const a = read(compare),
        b = read(model);
      let mismatch = 0,
        paint = 0;
      for (let i = 0; i < a.length; i += 4) {
        if (a[i + 3]) paint++;
        if (
          a[i] !== b[i] ||
          a[i + 1] !== b[i + 1] ||
          a[i + 2] !== b[i + 2] ||
          a[i + 3] !== b[i + 3]
        )
          mismatch++;
      }
      pixels.push({ t, paint, mismatch });
      picture(shots.indexOf(t), t);
    }
    if (frameTimes.has(t)) recordElbows(rawPalms);
  }
  return {
    frames,
    samples: times.size,
    vertices,
    center,
    radius,
    scale,
    origin_y: origin,
    palm_error_px: maximum,
    vertex_error_px: vertexError,
    alpha_error: alphaError,
    registered_palm_error_px: projection,
    auxiliary_palm_shift_px: auxiliaryShift,
    sampled_arm4_range: [minFold, maxFold],
    native_upper_range_px: upper,
    native_motion: { R: movement(0), L: movement(1) },
    projected_upper_range_px: cabinetLengths,
    outside_upper_range_arm_frames: outside,
    largest_upper_gap_px: largest,
    witness,
    pixels,
    image: sheet.toDataURL("image/jpeg", 0.94).split(",")[1],
  };
}

const browser = await launch(),
  server = await serve();
const catalog = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"));
const args = process.argv.slice(2);
const digest = (f) =>
  createHash("sha256").update(fs.readFileSync(f)).digest("hex");
try {
  const all = Object.keys(catalog).filter((id) => catalog[id].native);
  const songs =
    args[0] === "--all-difficulties"
      ? all
      : args.length
        ? args
        : all.filter((id) =>
            /^(7-wonders-d5|tsunagite-d6|umiyuri-d5)(-|$)/.test(id),
          );
  if (!songs.length) throw Error("Generate and verify a native motion first");
  for (const song of songs) {
    const { files } = catalog[song];
    const path = "artifacts/evidence/" + song + "/",
      r = JSON.parse(fs.readFileSync(path + "report.json", "utf8"));
    if (
      !r.passed ||
      r.motion_sha256 !== digest(files["motion.json"]) ||
      r.chart_sha256 !== digest(files["chart.json"]) ||
      r.moc_sha256 !== digest(files["model.moc3"])
    )
      throw Error("Verify " + song + " first");
    const hits = JSON.parse(
      fs.readFileSync("tmp/" + song + ".contacts.json", "utf8"),
    );
    const events = hits.flatMap((h) => [
      h.start,
      h.end,
      h.at,
      h.stroke_start ?? h.start,
    ]);
    const shots = song.startsWith("7-wonders-d5")
      ? [7.1, 104.9, 144.1]
      : [0.24, 0.55, 0.8].map((f) => Math.round(r.frames * f) / 60);
    const page = await browser.newPage({
      viewport: { width: 1920, height: 1080 },
    });
    await page.goto(
      "http://127.0.0.1:" +
        server.address().port +
        "/?song=" +
        song +
        "&rig=native",
    );
    await page.waitForFunction(() => window.demo || window.failure, null, {
      timeout: 60000,
    });
    const result = await page.evaluate(audit, {
      song,
      events,
      shots,
      textures: Object.keys(files).filter((k) => k.startsWith("atlas")),
    });
    await page.close();
    const { image, ...stats } = result;
    const passed =
      stats.palm_error_px < 0.01 &&
      stats.vertex_error_px < 0.01 &&
      stats.alpha_error < 0.0001 &&
      stats.registered_palm_error_px < 0.01 &&
      stats.auxiliary_palm_shift_px < 0.01 &&
      stats.pixels.length === 3 &&
      stats.pixels.every((q) => q.paint > 10000 && q.mismatch < 100);
    const report = {
      song,
      passed,
      method:
        "Independent forward segment cursor on a second bare Cubism Core model. Compare native mode including clipping sources on all display frames, palms also on arm keys and contact times. Pixel comparisons use the same WebGL shader with a uniform view. No external viewer, physics or automatic blink.",
      motion_sha256: r.motion_sha256,
      chart_sha256: r.chart_sha256,
      moc_sha256: r.moc_sha256,
      renderer_sha256: digest(
        new URL("../live2d_maimai/frontend/renderer.js", import.meta.url),
      ),
      camera_sha256: digest(
        new URL("../live2d_maimai/frontend/camera.js", import.meta.url),
      ),
      ...stats,
    };
    fs.writeFileSync(path + "native.jpg", Buffer.from(image, "base64"));
    fs.writeFileSync(
      path + "native.json",
      JSON.stringify(report, null, 2) + "\n",
    );
    console.log(
      song,
      passed,
      stats.frames,
      stats.samples,
      stats.vertex_error_px,
      "px",
      stats.pixels.map((s) => s.mismatch),
    );
    if (!passed) process.exitCode = 1;
  }
} finally {
  server.close();
  await browser.close();
}
