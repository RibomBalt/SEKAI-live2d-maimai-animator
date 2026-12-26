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
  function palms(raised = []) {
    return hands.map((i, h) => {
      if (!raised[h] && d.opacities[i] < 0.99) throw Error("Palm mesh hidden");
      const offset = 2 * arms[h].vertex;
      return Array.from(d.vertexPositions[i].subarray(offset, offset + 2));
    });
  }
  return { model, moc, set, palms, hands };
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
    posture: measurePosture(model, set, palms, arms, ranges),
  };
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
  const stamps = (yaw) =>
    Array.from({ length: 15 }, (_, i) => pose(i - 7, 0, yaw));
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
    const turns = table.map((row) => row.map(affine));
    return {
      angles: turns[turn ? 5 : 0],
      turns: turn ? turns : null,
      vertical: base[0][h].map((s, k) => (s - shifted[0][h][k]) / 5),
    };
  });
}
