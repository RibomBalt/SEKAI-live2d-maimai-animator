// Geometry of the cabinet camera. This module has no access to notes, targets
// or playback time. The contact plane is defined by a fixed projection of
// the Cubism palm vertex. Shoulder, elbow and wrist are bound at load time.
const plus = ([x, y], [u, v]) => [x + u, y + v],
  sub = ([x, y], [u, v]) => [x - u, y - v],
  mul = ([x, y], k) => [x * k, y * k],
  norm = ([x, y]) => Math.hypot(x, y);
function unit(a) {
  return mul(a, 1 / Math.max(norm(a), 1e-8));
}
function rotate([x, y], a) {
  let c = Math.cos(a),
    s = Math.sin(a);
  return [x * c - y * s, x * s + y * c];
}
function angle([x, y]) {
  return Math.atan2(y, x);
}
function at(v, i) {
  return [v[i * 2], v[i * 2 + 1]];
}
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
// The palm is fixed. For a forearm bearing f, its wrist C is a hand length
// back along f + bend. The elbow must lie both on the upper-arm sphere
// and on the circle swept out by the forearm at this screen bearing.
// Solve in the plane spanned by f and the camera depth axis.
export function armPose(a, b, depth, cam, handLength, bearing, bend) {
  const upper = cam.upper_length,
    lower = cam.forearm_length;
  function solve(f) {
    const handAngle = f + bend;
    const u = a - handLength * Math.cos(handAngle),
      v = b - handLength * Math.sin(handAngle);
    const x = Math.cos(f),
      y = Math.sin(f);
    const q = u * x + v * y,
      r = q * q + depth * depth;
    const k =
      (u * u + v * v + depth * depth + lower * lower - upper * upper) / 2;
    const det = lower * lower * r - k * k;
    if (det < 0) return null;
    // Of the two intersections take the one with the longer projected
    // forearm. Its direction stays defined even at a lateral strike.
    const s = (q * k + depth * Math.sqrt(det)) / r;
    if (s < 0.04 * lower) return null;
    return {
      x: u - s * x,
      y: v - s * y,
      handAngle,
      forearmDepth: (k - q * s) / depth,
    };
  }
  const pose = solve(bearing);
  if (pose) return pose;
  // Near full extension, turn the pair together toward the reach vector.
  // The bend remains unchanged. This is independent of playback order.
  const delta = Math.atan2(b, a) - bearing;
  let lo = bearing,
    hi = bearing + Math.atan2(Math.sin(delta), Math.cos(delta));
  let best = solve(hi);
  if (!best) throw Error("Arm cannot reach the contact plane");
  for (let i = 0; i < 20; i++) {
    const mid = (lo + hi) / 2,
      trial = solve(mid);
    if (trial) {
      hi = mid;
      best = trial;
    } else lo = mid;
  }
  return best;
}
// Preserve the cross-section of each limb and its round end caps.
function bone(A, B, C, D, scale) {
  const V = sub(B, A),
    W = sub(D, C),
    L = norm(V),
    l = norm(W),
    a = unit(V),
    b = unit(W);
  return ([x, y]) => {
    x -= A[0];
    y -= A[1];
    const along = x * a[0] + y * a[1],
      orth = (y * a[0] - x * a[1]) * scale;
    const k =
      along < 0
        ? along * Math.abs(scale)
        : along > L
          ? l + (along - L) * Math.abs(scale)
          : (along / L) * l;
    return [C[0] + b[0] * k - b[1] * orth, C[1] + b[1] * k + b[0] * orth];
  };
}
// A sleeve has depth even when viewed straight into its opening. Project
// that depth below the shoulder and let the free hem hang under gravity.
// The cloth has its own axis. The actual elbow, skin and wrist stay put.
export function sleeveAxis([x, y], upper, fraction) {
  const length = Math.hypot(x, y);
  const depth = fraction * upper * Math.max(0, 1 - (length / upper) ** 2);
  if (!depth) return [x, y];
  // When an arm points upwards, taper the pull to zero at the pole.
  // Otherwise a straight raised arm could cancel the pull and flip.
  const gravity = depth * Math.max(0, 1 - length / upper);
  const axis = [x, y + gravity * (y < 0 ? 1 + y / length : 1)];
  return mul(unit(axis), Math.hypot(length, depth));
}
// Fit the current rigid transform of the upper arm, including waist motion.
function follow(base, now, point) {
  let sx = 0,
    sy = 0,
    tx = 0,
    ty = 0;
  const n = base.length / 2;
  for (let i = 0; i < base.length; i += 2) {
    sx += base[i] / n;
    sy += base[i + 1] / n;
    tx += now[i] / n;
    ty += now[i + 1] / n;
  }
  let a = 0,
    b = 0,
    c = 0;
  for (let i = 0; i < base.length; i += 2) {
    const x = base[i] - sx,
      y = base[i + 1] - sy,
      u = now[i] - tx,
      v = now[i + 1] - ty;
    a += x * u + y * v;
    b += x * v - y * u;
    c += x * x + y * y;
  }
  const x = point[0] - sx,
    y = point[1] - sy;
  return [tx + (a * x - b * y) / c, ty + (b * x + a * y) / c];
}

export function camera(rig, cfg, forms = []) {
  const { model: m } = rig,
    d = m.drawables,
    p = m.parameters;
  const original = p.values.slice();
  p.values.set(p.defaultValues);
  for (const arm of cfg.arms)
    for (const [k, v] of Object.entries(arm.fixed)) rig.set(k, v);
  function snapshot() {
    m.update();
    return d.vertexPositions.map((v) => v.slice());
  }
  const rest = snapshot(),
    cam = cfg.cabinet,
    bodyScale = cam.body_scale,
    bodyY = cam.body_origin_y;
  const body = ([x, y]) => [960 + x * bodyScale, bodyY - y * bodyScale],
    front = ([x, y]) => [960 + x * cfg.scale, cfg.origin_y - y * cfg.scale];
  const pos = d.vertexPositions.slice();
  rig.armLayers = [];
  const raised = [false, false];
  rig.joints = [];
  const arms = cfg.arms.map((arm, h) => {
    const keys = [...arm.axes.map((a) => a.id), "ParamArm" + "RL"[h] + 3];
    function turned(k, value) {
      const i = p.ids.indexOf(k),
        old = p.values[i];
      rig.set(
        k,
        Math.max(p.minimumValues[i], Math.min(p.maximumValues[i], value)),
      );
      const next = snapshot();
      rig.set(k, old);
      return next;
    }
    const delta = keys.map((k, j) => turned(k, j === 2 ? -30 : 20));
    // A shoulder cap can move only slightly in the positive direction.
    // Probe the reverse rotation as well to distinguish it from the torso.
    const reverse = turned(keys[0], -25);
    const palm = rig.hands[h],
      base = rest[palm];
    const [S, E, W] = delta.map((row) => pivot(base, row[palm]));
    const P = at(base, arm.vertex);
    // Discover only the additional closed-hand meshes used in this motion.
    // They share the hand transform of the open contact mesh.
    const alternatives = new Set(),
      open = d.opacities.slice();
    for (const k of forms.filter((id) =>
      id.startsWith("ParamHand" + "RL"[h]),
    )) {
      const j = p.ids.indexOf(k),
        old = p.values[j];
      rig.set(k, 1);
      m.update();
      for (let i = 0; i < d.count; i++)
        if (open[i] < 0.01 && d.opacities[i] > 0.01) alternatives.add(i);
      rig.set(k, old);
      m.update();
    }
    const groups = [[], [], []];
    for (let i = 0; i < d.count; i++) {
      if (d.opacities[i] < 0.01 && !alternatives.has(i)) continue;
      const [a, b, c, back] = [...delta, reverse].map((t) =>
        Math.max(...rest[i].map((x, j) => Math.abs(x - t[i][j]))),
      );
      const idx = alternatives.has(i)
        ? 2
        : c > 0.003
          ? 2
          : b > 0.003
            ? 1
            : Math.max(a, back) > 0.022
              ? 0
              : -1;
      if (idx < 0) continue;
      groups[idx].push(i);
      pos[i] = new Float32Array(rest[i].length);
    }
    if (!groups[2].includes(palm) || !groups[0].length || !groups[1].length)
      throw Error("Missing arm mesh for the cabinet camera");

    // Find a drawable reaching from the shoulder to the elbow.
    const distance = (i, p) =>
      Math.min(
        ...Array.from({ length: rest[i].length / 2 }, (_, k) =>
          norm(sub(at(rest[i], k), p)),
        ),
      );
    const score = (i) => distance(i, S) + distance(i, E);
    const upper = groups[0].slice().sort((a, b) => score(a) - score(b))[0];
    // The cap and bell stop short of the elbow. The skin and elbow trim
    // extend to the joint. Classify on the neutral mesh, once per costume.
    const cloth = new Set();
    if (cam.sleeve_drop) {
      const axis = sub(E, S);
      for (const i of groups[0]) {
        let far = -Infinity;
        for (let k = 0; k < rest[i].length / 2; k++) {
          const [x, y] = sub(at(rest[i], k), S);
          far = Math.max(far, x * axis[0] + y * axis[1]);
        }
        if (far < 0.9 * norm(axis) ** 2) cloth.add(i);
      }
    }
    rig.armLayers.push({ groups, upper });
    const [bendIndex, bearingIndex, depthIndex] = [7, 8, 9].map((j) =>
      p.ids.indexOf("ParamArm" + "RL"[h] + j),
    );
    if (cam.articulation && Math.min(bendIndex, bearingIndex) < 0)
      throw Error("Missing arm articulation channels");
    return () => {
      const raw = d.vertexPositions[palm],
        Q = at(raw, arm.vertex),
        D = front(Q),
        shoulder = follow(rest[upper], d.vertexPositions[upper], S),
        A = body(shoulder);
      let dot = 0,
        cross = 0;
      for (let j = 0; j < raw.length; j += 2) {
        let x = raw[j] - Q[0],
          y = raw[j + 1] - Q[1],
          u = base[j] - P[0],
          v = base[j + 1] - P[1];
        dot += x * u + y * v;
        cross += u * y - v * x;
      }
      const r = Math.atan2(cross, dot);
      const elbow = plus(Q, rotate(sub(E, P), r)),
        wrist = plus(Q, rotate(sub(W, P), r));
      const side = h ? -1 : 1;
      // Aim in mirrored coordinates so both hands share the same convention.
      const a = side * (D[0] - A[0]),
        b = D[1] - A[1];
      const original = angle([side * (Q[0] - wrist[0]), wrist[1] - Q[1]]);
      const bend = cam.articulation
        ? (p.values[bendIndex] * Math.PI) / 180
        : -0.08;
      const bearing = cam.articulation
        ? (((100 / p.maximumValues[bearingIndex]) * p.values[bearingIndex] -
            45) *
            Math.PI) /
          180
        : Math.atan2(
            b - 0.86 * cfg.radius,
            Math.max(0.03 * cfg.radius, a + 0.85 * cfg.radius),
          );
      const lift =
        cam.articulation && depthIndex >= 0
          ? 0.14 * cam.reach_depth * p.values[depthIndex]
          : 0;
      raised[h] =
        lift > 0.08 * cam.reach_depth &&
        [...alternatives].some((i) => d.opacities[i] > 0.001);
      const size = cam.hand_scale / (1 + lift / 1150);
      const solution = armPose(
        a,
        b,
        cam.reach_depth - lift,
        cam,
        norm(sub(wrist, Q)) * size,
        bearing,
        bend,
      );
      const B = [A[0] + side * solution.x, A[1] + solution.y];
      const rot = (solution.handAngle - original) * side;
      const hand = (q) =>
        plus(D, rotate(mul([q[0] - Q[0], Q[1] - q[1]], size), rot));
      const C = hand(wrist);
      rig.joints[h] = {
        shoulder: A,
        elbow: B,
        wrist: C,
        angle: angle(sub(D, C)),
        forearm: angle(sub(C, B)),
        length: norm(sub(C, B)),
        elbowClearance: lift + solution.forearmDepth,
      };
      const maps = [
        bone(shoulder, elbow, A, B, -bodyScale),
        bone(elbow, wrist, B, C, -0.5 * (size + bodyScale)),
        hand,
      ];
      const sleeve = cloth.size
        ? bone(
            shoulder,
            elbow,
            A,
            plus(A, sleeveAxis(sub(B, A), cam.upper_length, cam.sleeve_drop)),
            -bodyScale,
          )
        : null;
      for (let k = 0; k < 3; k++)
        for (const i of groups[k]) {
          const project = cloth.has(i) ? sleeve : maps[k];
          const vs = d.vertexPositions[i],
            buf = pos[i];
          for (let j = 0; j < vs.length; j += 2) {
            let [x, y] = project([vs[j], vs[j + 1]]);
            buf[j] = (x - 960) / bodyScale;
            buf[j + 1] = (bodyY - y) / bodyScale;
          }
        }
    };
  });
  p.values.set(original);
  m.update();
  rig.projected = pos;
  rig.projectionError = 0;
  return () => {
    for (const arm of arms) arm();
    // Read the exact buffers that will be uploaded by the WebGL renderer.
    const raw = rig.palms(raised);
    return rig.hands.map((id, i) => {
      const screen = body(at(pos[id], cfg.arms[i].vertex));
      // The camera may articulate the arm, never correct a missed note.
      const deviation = norm(sub(screen, front(raw[i])));
      if (!(deviation < 0.001)) throw Error("Cabinet moved the palm reference");
      rig.projectionError = Math.max(rig.projectionError, deviation);
      return screen;
    });
  };
}
