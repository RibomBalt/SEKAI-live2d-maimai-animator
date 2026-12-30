// Least-squares intersection of the perpendicular bisectors of the rotated
// mesh vertices. This locates joints without depending on costume-specific ids.
function pivot(v, w) {
  let xx = 0,
    yy = 0,
    xy = 0,
    ux = 0,
    uy = 0;
  for (let i = 0; i < v.length; i += 2) {
    let dx = w[i] - v[i],
      dy = w[i + 1] - v[i + 1],
      d = (dx * (w[i] + v[i]) + dy * (w[i + 1] + v[i + 1])) / 2;
    xx += dx * dx;
    yy += dy * dy;
    xy += dx * dy;
    ux += d * dx;
    uy += d * dy;
  }
  const det = xx * yy - xy * xy;
  if (Math.abs(det) < 1e-12) throw Error("Cannot calibrate joint pivot");
  return [(ux * yy - uy * xy) / det, (uy * xx - ux * xy) / det];
}
// Cubism Core owns the arrays. Read the same mesh vertex after every update.
export function loadModel(buffer, arms) {
  const c = globalThis.Live2DCubismCore;
  const moc = c.Moc.fromArrayBuffer(buffer);
  if (!moc) throw Error("Cubism Core rejected moc3");
  const model = c.Model.fromMoc(moc);
  const p = model.parameters,
    d = model.drawables;
  const ids = Object.fromEntries(p.ids.map((id, i) => [id, i]));
  function set(id, value) {
    const i = ids[id];
    if (
      i === undefined ||
      !Number.isFinite(value) ||
      value < p.minimumValues[i] - 1e-5 ||
      value > p.maximumValues[i] + 1e-5
    )
      throw Error("Invalid parameter " + id + "=" + value);
    p.values[i] = value;
  }
  for (const arm of arms)
    for (const [id, value] of Object.entries(arm.fixed)) set(id, value);
  model.update();
  const hands = arms.map((arm) => {
    const matches = arm.meshes
      .map((id) => d.ids.indexOf(id))
      .filter(
        (i) =>
          i >= 0 && d.vertexCounts[i] === arm.vertices && d.opacities[i] > 0.99,
      );
    if (matches.length !== 1)
      throw Error("Expected one visible palm mesh from " + arm.meshes);
    return matches[0];
  });
  if (hands[0] === hands[1]) throw Error("Both arms use the same palm");
  const spread = ["R", "L"].map((h) => p.ids.indexOf("ParamFinger" + h));
  // ParamFinger is present in motion3 even with body motion disabled.
  // -4 and above keep a broad palm. The pad is planted by -8.
  function fingerWeight(h) {
    return Math.min(1, Math.max(0, (-p.values[spread[h]] - 4) / 4));
  }
  function reference(v, h, middle) {
    const arm = arms[h];
    const a = 2 * arm.vertex;
    const w = middle && arm.middle_vertex != null ? fingerWeight(h) : 0;
    if (!w) return [v[a], v[a + 1]];
    const b = 2 * arm.middle_vertex;
    return [v[a] + w * (v[b] - v[a]), v[a + 1] + w * (v[b + 1] - v[a + 1])];
  }
  function palms(raised = [], middle = false) {
    return hands.map((i, h) => {
      if (!raised[h] && d.opacities[i] < 0.99) throw Error("Palm mesh hidden");
      return reference(d.vertexPositions[i], h, middle);
    });
  }
  return { model, moc, set, palms, hands, pivot, reference, fingerWeight };
}
export function calibrate(buffer, arms) {
  const { model, set, palms, hands } = loadModel(buffer, arms);
  const p = model.parameters;
  const ranges = Object.fromEntries(
    p.ids.map((id, i) => [
      id,
      [p.minimumValues[i], p.defaultValues[i], p.maximumValues[i]],
    ]),
  );
  for (const arm of arms)
    for (const axis of arm.axes) {
      const limits = ranges[axis.id];
      if (!limits) throw Error("Missing joint " + axis.id);
      axis.low = Math.max(axis.low, limits[0]);
      axis.high = Math.min(axis.high, limits[2]);
      if (axis.low >= axis.high)
        throw Error("No usable joint interval for " + axis.id);
    }
  const grid = [];
  // Sample both arms independently on the same rectangular lattice.
  for (let a = 0; a <= 46; a++) {
    const row = [];
    for (let b = 0; b <= 50; b++) {
      for (const arm of arms) {
        const [x, y] = arm.axes;
        set(x.id, x.low + ((x.high - x.low) * a) / 46);
        set(y.id, y.low + ((y.high - y.low) * b) / 50);
      }
      model.update();
      row.push(palms());
    }
    grid.push(row);
  }
  return {
    ranges,
    grid,
    arms,
    meshes: hands.map((i) => model.drawables.ids[i]),
    unit: measureUnit(model, set, palms, ranges, hands, arms),
    posture: measurePosture(model, set, palms, arms, ranges),
  };
}

// Unit costumes have two independently foreshortenable links. Measure in
// model space. Arm2=45 turns the lower link by half a revolution. Arm1=60
// turns both links by 60 degrees about the shoulder. Neither depends on
// the chart or the size of the cabinet.
function measureUnit(model, set, palms, ranges, hands, arms) {
  const required = [
    [-50, 60],
    [0, 50],
    [-12, 4],
    [0, 40],
    [0, 20],
  ];
  for (const h of "RL") {
    const ok = (id, a, b) => ranges[id]?.[0] <= a && ranges[id][2] >= b;
    if (
      !required.every(([a, b], i) => ok("ParamArm" + h + (i + 1), a, b)) ||
      !ok("ParamFinger" + h, -10, 10) ||
      !ok("ParamShoulder" + h, -10, 10)
    )
      return null;
  }
  const p = model.parameters,
    saved = p.values.slice();
  function pulse(a = 0, b = 0, c = -5, d = 0, e = 0, f = 0) {
    for (const h of "RL") {
      for (const [i, v] of [a, b, c, d, e].entries())
        set("ParamArm" + h + (i + 1), v);
      set("ParamFinger" + h, f);
    }
    model.update();
    return palms();
  }
  try {
    const palm = pulse(0, 0, 32);
    const open = hands.map((i) => model.drawables.vertexPositions[i].slice());
    pulse(0, 0, -30);
    const pivots = hands.map((id, h) =>
      pivot(open[h], model.drawables.vertexPositions[id]),
    );
    const hand_length = pivots.map(([x, y], h) => {
      return Math.hypot(palm[h][0] - x, palm[h][1] - y);
    });
    const q = pulse(),
      a = pulse(60),
      b = pulse(0, 45);
    const mid = (x, z) =>
      x.map(([u, v], j) => [(u + z[j][0]) / 2, (v + z[j][1]) / 2]);
    const elbow = mid(q, b),
      near = mid(pulse(0, 0, -5, 40), pulse(0, 45, -5, 40));
    const shoulder = q.map(([x, y], h) => {
      const [u, v] = a[h],
        k = (Math.sqrt(3) * (h ? -1 : 1)) / 2;
      return [(x + u) / 2 + (v - y) * k, (y + v) / 2 - (u - x) * k];
    });
    // Locate the change in the lower-link shortening rate. It occurs
    // at different Arm5 values even within this pair of costumes.
    const [s, t, u, v] = [0, 5, 17, 20].map((r) => pulse(0, 0, -5, 0, r)[0][0]);
    const slope = (v - u) / 3;
    const knot =
      Math.round((100 * (v - s - 20 * slope)) / ((t - s) / 5 - slope)) / 100;
    if (!(knot > 5 && knot < 17)) return null;
    // Sample the two markers on the same evaluated mesh. Neither a
    // guessed finger length nor the nominal texture pivot is accurate
    // when wrist flexion and finger splay change together.
    const finger = arms.every((a) => a.middle_vertex != null);
    const measurements = Array.from({ length: 17 }, (_, i) =>
      [0, knot, 20].map((r) =>
        [-10, 0, 10].map((g) => {
          const palm = pulse(0, 0, i - 12, 0, r, g);
          if (!finger) return { palm };
          const pad = hands.map((id, h) => {
            const v = model.drawables.vertexPositions[id],
              k = 2 * arms[h].middle_vertex;
            return [v[k], v[k + 1]];
          });
          return { palm, pad };
        }),
      ),
    );
    return hands.map((_, h) => {
      function relative(marker) {
        return measurements.map((t) =>
          t.map((z) =>
            z.map((row) => row[marker][h].map((x, i) => x - elbow[h][i])),
          ),
        );
      }
      // Express the displacement in the local wrist-palm frame,
      // mirrored for the left hand. Wrist = -5, forearm fully extended.
      const offsets = finger
        ? measurements[7][0].map(({ palm, pad }) => {
            const [x, y] = palm[h].map((v, i) => v - pivots[h][i]);
            const length = Math.hypot(x, y);
            const [a, b] = pad[h].map((v, i) => v - palm[h][i]);
            return [
              (x * a + y * b) / length,
              ((h ? -1 : 1) * (y * a - x * b)) / length,
            ];
          })
        : undefined;
      return {
        shoulder: shoulder[h],
        hand_length: hand_length[h],
        elbow: elbow[h],
        near: near[h],
        knot,
        wrists: relative("palm"),
        middle: finger ? relative("pad") : undefined,
        offsets,
      };
    });
  } finally {
    p.values.set(saved);
    model.update();
  }
}

// Fit the actual chart-independent torso transform on three noncollinear
// palm poses at each degree. Work in model coordinates before projection.
function measurePosture(model, set, palms, arms, ranges) {
  if (!ranges.ParamPositionY || !ranges.ParamBodyAngleZ) return null;
  const lean = ranges.ParamBodyAngleZ,
    rise = ranges.ParamPositionY;
  if (lean[0] > -7 || lean[2] < 7 || rise[0] > -8.3) return null;
  // The two shoulders move by different amounts in a torso turn. Fit
  // each side in the joint yaw/lean space, before vertical translation.
  const range = ranges.ParamBodyAngleX;
  const turn = range && range[0] <= -10 && range[2] >= 10;
  function pose(deg, dy, yaw = 0) {
    set("ParamBodyAngleZ", deg);
    set("ParamPositionY", dy);
    if (turn) set("ParamBodyAngleX", yaw);
    return [
      [0.25, 0.4],
      [0.75, 0.4],
      [0.4, 0.8],
    ].map((u) => {
      for (const arm of arms)
        arm.axes.forEach((a, j) => set(a.id, a.low + u[j] * (a.high - a.low)));
      model.update();
      return palms();
    });
  }
  const base = pose(0, 0);
  const shifted = pose(0, -5);
  const support = [
    "ParamBreath",
    "ParamPositionX",
    "ParamShoulderR",
    "ParamShoulderL",
  ].every((id) => ranges[id]);
  const stamps = (yaw) =>
    Array.from({ length: 15 }, (_, i) => {
      const samples = pose(i - 7, 0, yaw);
      if (!support) return { samples };
      function shift(ids, amount) {
        for (const id of ids) set(id, amount);
        model.update();
        const delta = palms().map((xy, h) =>
          xy.map((x, j) => (x - samples[2][h][j]) / amount),
        );
        for (const id of ids) set(id, ranges[id][1]);
        return delta;
      }
      return {
        samples,
        breath: shift(["ParamBreath"], 1),
        shoulder: shift(["ParamShoulderR", "ParamShoulderL"], 10),
      };
    });
  const table = turn
    ? Array.from({ length: 11 }, (_, i) => stamps(2 * i - 10))
    : [stamps(0)];
  return arms.map((_, h) => {
    const [[x, y], [u, v], [a, b]] = base.map((row) => row[h]);
    const det = (u - x) * (b - y) - (v - y) * (a - x);
    if (Math.abs(det) < 1e-7) return null;
    const affine = (items) =>
      [0, 1].flatMap((k) => {
        const [p, q, r] = items.map((item) => item[h][k]);
        const i = ((q - p) * (b - y) - (r - p) * (v - y)) / det;
        const j = ((u - x) * (r - p) - (a - x) * (q - p)) / det;
        return [i, j, p - i * x - j * y];
      });
    const turns = table.map((row) => row.map(({ samples }) => affine(samples)));
    return {
      angles: turns[turn ? 5 : 0],
      turns: turn ? turns : null,
      offsets: support
        ? table.map((row) =>
            row.map(({ breath, shoulder }) => [...breath[h], ...shoulder[h]]),
          )
        : null,
      vertical: base[0][h].map((s, k) => (s - shifted[0][h][k]) / 5),
    };
  });
}
