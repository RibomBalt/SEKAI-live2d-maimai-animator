// State intervals live on the audio clock. A zero-duration press is an
// exact event. Only its label may be shown on the nearest video frame.
export function stateAt(track, t, display = false) {
  if (!track?.length) return "off";
  let lo = 0,
    hi = track.length;
  const near = display ? 1 / 120 : 1e-7;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (track[m][1] < t - near) lo = m + 1;
    else hi = m;
  }
  let state = "off",
    best = Infinity;
  for (let k = lo; k < track.length && track[k][0] <= t + near; k++) {
    const [a, b, mode] = track[k];
    if (mode === "off") continue;
    const offset =
      a === b ? Math.abs(a - t) : a - 1e-7 <= t && t <= b + 1e-7 ? 0 : Infinity;
    if (
      offset <= near &&
      (offset < best || (offset === best && mode === "tap"))
    ) {
      best = offset;
      state = mode;
    }
  }
  return state;
}

// The last point before a lift is repeated at the start of the next
// pass. Keep this interval on the clearing clock, never on the star.
export function sweepPauses(path) {
  const pauses = [];
  for (let i = 1; i < path.length; i++) {
    const [a, x, y] = path[i - 1];
    const [b, u, v] = path[i];
    if (b <= a || u !== x || v !== y) continue;
    if (pauses.at(-1)?.[1] === a) pauses.at(-1)[1] = b;
    else pauses.push([a, b]);
  }
  return pauses;
}

function clearingTime(n, t) {
  for (const [a, b] of n.pauses ?? []) {
    if (t <= a) break;
    if (t < b) return a;
  }
  return t;
}

// A seek must not depend on the previous rendered frame. Keep an earlier
// genuine brush visible even while both hands are away from this rail.
export function visibleFrom(n, t, includeBrushes = true) {
  t = clearingTime(n, t);
  const events = n.brushes;
  if (!includeBrushes || !events?.length || t < n.start) return t;
  let lo = 0,
    hi = events.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (events[mid][0] <= t) lo = mid + 1;
    else hi = mid;
  }
  return lo ? Math.max(t, events[lo - 1][1]) : t;
}

function marks(route, radius) {
  // The next uncovered point must be physically touched. Preserve every
  // corner, and subdivide straight spans at most six reference pixels.
  const result = [route[0]];
  for (let k = 1; k < route.length; k++) {
    const [t, x, y] = route[k - 1],
      [s, u, v] = route[k];
    const n = Math.max(1, Math.ceil((Math.hypot(u - x, v - y) * radius) / 6));
    for (let j = 1; j < n; j++)
      result.push([
        t + ((s - t) * j) / n,
        x + ((u - x) * j) / n,
        y + ((v - y) * j) / n,
      ]);
    result.push(route[k]);
  }
  return result;
}

// Find occasions when another active stroke or TOUCH can brush this lane.
// The state already contains every tap, release and return to the glass.
// 'covered' is injectable so the clock and prefix rules can be tested.
export function brushEvents(n, states, radius, covered) {
  const touches = [];
  for (const [hand, rows] of Object.entries(states)) {
    for (const [a, b, mode, head, token, owners] of rows) {
      if (a >= n.end) break;
      if (
        b < n.start - 1e-7 ||
        mode !== "touch" ||
        (head === n.head && token === n.token)
      )
        continue;
      // A shared tail belongs to both strokes only after convergence.
      // Keep checking independent brushes on their different approaches.
      const owner = owners?.find(([h, tag]) => h === n.head && tag === n.token);
      const joined = owner ? (owner[2] ?? a) : Infinity;
      const x = Math.max(a, n.start),
        y = Math.min(b, n.end, joined);
      if (y < x - 1e-7 || x >= joined) continue;
      touches.push([x, hand]);
      for (let k = Math.floor(x * 120) + 1; k / 120 < y; k++)
        touches.push([k / 120, hand]);
      if (y > x + 1e-7 && y < joined) touches.push([y, hand]);
    }
  }
  if (!touches.length) return [];
  const path = marks(n.sweep, radius),
    events = [];
  let cursor = 0;
  for (const [t, h] of touches.sort((a, b) => a[0] - b[0])) {
    if (t >= n.end || clearingTime(n, t) < t) continue;
    while (cursor < path.length && path[cursor][0] <= t + 1e-8) cursor++;
    const first = cursor;
    while (cursor < path.length && covered(t, h, path[cursor])) cursor++;
    if (cursor > first) events.push([t, path[cursor - 1][0], h]);
  }
  return events;
}

// Locate the same clips directly in the interactive player.
export function reviewStops(data, result, timecode) {
  const tails = [],
    swaps = [],
    palms = [],
    seen = new Set();
  for (const stroke of result.palm_slides ?? []) {
    if (stroke.rest && !seen.has(stroke.start)) {
      seen.add(stroke.start);
      const [stop, resume] = stroke.rest;
      const info =
        "留尾 " + (resume - stop).toFixed(2) + " s，星标按谱面时间移动";
      tails.push(
        [stroke.start, "起划", info],
        [stop, "留尾离屏", info],
        [resume, "回到断点", info],
        [stroke.end, "划到终点", info],
      );
    }
    for (const t of stroke.handoffs ?? []) {
      if (!palms.some(([s]) => s === t))
        palms.push([t, "两掌分侧接轨", "在交汇处交换左右轨道，双掌保持分离"]);
    }
  }
  for (const event of data.rest_gestures ?? []) {
    tails.push([
      0.5 * (event.start + event.end),
      event.kind === "glove" ? "整理手套" : "擦汗",
      "双手离屏，回到判定区之前恢复手型",
    ]);
  }
  const contacts = (result.brushes ?? []).map(({ token, events }) => {
    const [t, u, side] = events[0];
    return [
      t,
      side + " " + token,
      "接触已启动的另一条滑轨，提前消轨至 " + timecode(u),
    ];
  });
  for (const r of result.slide_timing?.strokes ?? []) {
    if (r.tap_hand && r.tap_hand !== r.stroke_hand) {
      swaps.push([
        r.stroke_start_s,
        r.tap_hand + " → " + r.stroke_hand + " " + r.token,
        r.tap_hand +
          " 击打星头　" +
          r.stroke_hand +
          " 接轨　启动等待 " +
          r.wait_ms.toFixed(1) +
          " ms",
      ]);
    }
  }
  for (const rows of [tails, swaps, palms, contacts])
    rows.sort(([a], [b]) => a - b);
  return { tails, swaps, palms, contacts };
}
