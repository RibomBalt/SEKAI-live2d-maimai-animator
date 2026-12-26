// A playback fixture for 系ぎて Re:MASTER. Only the review knows these
// phrases. Infer ownership by replaying both palms on the chart clock.
export function measureFlow() {
  const { pose, data } = window.demo;
  const {
    center: [cx, cy],
    radius,
  } = data.config;
  const distance = ([x, y], [u, v]) => Math.hypot(x - u, y - v);
  const check = (ok, message) => {
    if (!ok) throw Error(message);
  };
  const taps = data.notes.filter((n) =>
    ["tap", "star", "hold"].includes(n.kind),
  );
  function owner(note, point = note.path[0]) {
    const [t, x, y] = point;
    const d = pose(t).map((p) =>
      distance(p, [cx + x * radius, cy + y * radius]),
    );
    check(
      Math.min(...d) < 1 && Math.max(...d) > 24,
      "Ambiguous rim contact at " + t,
    );
    return d[0] < d[1] ? "R" : "L";
  }
  function sample(a, b) {
    const frames = [];
    for (let k = Math.ceil(60 * a); k <= Math.floor(60 * b); k++)
      frames.push(pose(k / 60));
    return frames;
  }
  const gap = (frames) => Math.min(...frames.map(([r, l]) => distance(r, l)));
  const bridge = taps.filter((n) => n.start >= 57.87 && n.start < 59.9);
  const hands = bridge.map((n) => owner(n)).join("");
  check(bridge.length === 24 && !/RR|LL/.test(hands), "Broken trill " + hands);
  const cycles = bridge
    .slice(2)
    .map((n, i) => (n.start - bridge[i].start) * 1000);
  const alternation = {
    start: bridge[0].start,
    end: bridge.at(-1).start,
    hands,
    cycle_ms: [Math.min(...cycles), Math.max(...cycles)],
    min_gap_px: gap(sample(bridge[11].start, bridge[15].start)),
  };
  check(alternation.min_gap_px > 75, "No clearance on the shared key");
  function rotation(start, end, hand, direction) {
    const frames = sample(start, end);
    const points = frames.map((row) => row[hand === "L" ? 1 : 0]);
    const steps = points.slice(1).map((p, k) => {
      const [x, y] = points[k];
      check(
        direction * ((x - cx) * (p[1] - cy) - (y - cy) * (p[0] - cx)) > 0,
        "Reversal at " + (Math.ceil(start * 60) + k),
      );
      return distance(points[k], p);
    });
    const average = steps.reduce((a, b) => a + b, 0) / steps.length;
    const low = Math.min(...steps),
      high = Math.max(...steps);
    check(
      low > 0.7 * average && high < 1.25 * average,
      "Uneven wheel at " + start + " " + [low, average, high],
    );
    return {
      start,
      end,
      hand,
      direction,
      frames: frames.length,
      speed_px_per_frame: { min: low, mean: average, max: high },
      min_gap_px: gap(frames),
      max_radial_px: Math.max(
        ...points.map((p) => Math.abs(distance(p, [cx, cy]) - radius)),
      ),
    };
  }
  // Keep the off-grid grace strokes in the counter-rhythm. At a
  // reversing chord the two end buttons also start the next passage.
  const runs = [
    [71.3931, 1, 1, 73],
    [76.7985, 8, -1, 73],
    [82.2039, 1, 1, 19],
    [83.2174, 6, -1, 25],
    [84.5687, 3, 1, 25],
    [85.9201, 6, -1, 7],
  ].map(([from, key, direction, count]) => {
    const row = taps.filter((n) => Math.abs(n.start - from) < 0.0001);
    const a = row[0].start;
    const dt = taps.find((n) => n.start > a + 0.001).start - a;
    const main = Array.from({ length: count }, (_, j) =>
      taps.find(
        (n) =>
          Math.abs(n.start - (a + j * dt)) < 1e-5 &&
          Number(n.token[0]) === ((key - 1 + direction * j + 80) % 8) + 1,
      ),
    );
    check(main.every(Boolean), "Missing rim note at " + a);
    const b = main.at(-1).start;
    const extra = taps.filter(
      (n) => n.start >= a && n.start <= b && !main.includes(n),
    );
    const hand = owner(main[0]);
    check(
      main.every((n) => owner(n) === hand) &&
        extra.every((n) => owner(n) !== hand),
      "Split wheel at " + a,
    );
    return {
      ...rotation(a, b, hand, direction),
      taps: main.length,
      inserts: extra.length,
      off_grid: extra.filter((n) => !main.some((m) => m.start === n.start))
        .length,
    };
  });
  check(
    runs[1].off_grid === 6 &&
      runs.slice(3).every((r, i) => r.hand !== runs[i + 2].hand),
    "Incorrect counter-rhythm or change of direction",
  );
  const params = window.demo.rig.model.parameters;
  const rebounds = taps
    .filter(
      (n) =>
        n.kind === "hold" && n.start > runs[1].start && n.start < runs[1].end,
    )
    .map((n) => {
      const prev = taps.findLast(
        (m) => m.start < n.start && m.token[0] === n.token[0],
      );
      const hand = owner(n);
      check(prev && owner(prev) === hand, "Split counter-beat");
      const frame = Math.round(30 * (n.start + prev.start));
      const h = hand === "L" ? 1 : 0;
      const middle = pose(frame / 60)[h];
      const depth =
        params.values[params.ids.indexOf("ParamArm" + hand + "9")] *
        0.14 *
        data.config.cabinet.reach_depth;
      const release = Math.min(
        ...[prev, n].map((m) =>
          distance(middle, pose(Math.round(60 * m.start) / 60)[h]),
        ),
      );
      check(
        depth > 40 && release > 35,
        "Hidden counter-beat at " + n.start + " " + [depth, release],
      );
      return {
        hand,
        start: prev.start,
        end: n.start,
        frame,
        lift_px: depth,
        release_px: release,
      };
    });
  check(rebounds.length === 6, "Missing repeat on the counter-beat");
  const pickups = data.notes
    .filter((n) => n.slide && n.start > 147 && n.start < 149)
    .map((rail) => {
      const a = rail.start,
        dt = (rail.end - a) / 3;
      const hand = owner(rail),
        buttons = taps.filter(
          (n) => n.start >= a - 1e-6 && n.start < a + 7.5 * dt,
        );
      const end = taps.find(
        (n) =>
          Math.abs(n.start - a - 8 * dt) < 1e-5 &&
          n.token[0] !== buttons[0].token[0],
      );
      check(
        buttons.length === 8 &&
          end &&
          owner(end) === hand &&
          rail.path.every((p) => owner(rail, p) === hand) &&
          buttons.every((n, i) =>
            i < 4 ? owner(n) !== hand : owner(n) === hand,
          ),
        "Broken rail pickup at " + a,
      );
      const direction = buttons[0].token[0] === "1" ? 1 : -1;
      return {
        ...rotation(a, end.start, hand, direction),
        rail: rail.token,
        rail_end: rail.end,
        keys:
          buttons
            .slice(4)
            .map((n) => n.token[0])
            .join("") + end.token[0],
      };
    });
  check(pickups.length === 3, "Expected three slide pickups");
  return { alternation, runs, rebounds, pickups };
}
