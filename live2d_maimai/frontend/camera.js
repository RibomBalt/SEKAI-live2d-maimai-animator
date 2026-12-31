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

function ease(t) {
  t = Math.max(0, Math.min(1, t));
  return t * t * (3 - 2 * t);
}
// In a foreshortened view the wide bell still hangs down. Draw its cap,
// hem and stencil on one axis, then blend the hidden end of the arm into
// this same frame. The elbow cap retains its round end and meets the
// forearm at the baked joint B, even when B projects over the shoulder.
function projectSleeve(S, E, A, B, C, cam) {
  const v = sub(B, A),
    l = norm(v);
  const axis = sleeveAxis(v, cam.upper_length, cam.sleeve_drop);
  const fold = ease(1 - l / (cam.upper_length * 0.61));
  const root = plus(A, mul(unit(axis), -0.062 * cam.upper_length * fold));
  const tip = plus(root, mul(axis, 1 - 0.215 * fold));
  const fabric = bone(S, E, root, tip, -cam.body_scale);
  const upper = sub(E, S),
    span = norm(upper);
  const [u, w] = mul(upper, 1 / (span * span));
  const tipDirection = unit(
    plus(
      mul(v, 1 - fold),
      mul(unit(sub(B, C)), fold * cam.upper_length * 0.64),
    ),
  );
  const length = l + fold * (cam.body_scale * span - l);
  const cap = bone(
    S,
    E,
    sub(B, mul(tipDirection, length)),
    B,
    -cam.body_scale * (1 - 0.07 * fold),
  );
  // On this costume the cut edge is at 39–50% of the upper arm and
  // the elbow trim begins at 93%. Let only the portion in between flex.
  function skin(q) {
    const t = (q[0] - S[0]) * u + (q[1] - S[1]) * w;
    if (t >= 0.93) return cap(q);
    const a = cap(q),
      b = fabric(q);
    const k = ease((0.93 - t) / 0.37);
    return plus(a, mul(sub(b, a), k));
  }
  return { fabric, skin };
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
  const middle = cfg.button_contact === "middle";
  const { model: m, pivot } = rig,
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
    visible = d.opacities.map((v, i) => (d.dynamicFlags[i] & 1 ? v : 0)),
    cam = cfg.cabinet,
    bodyScale = cam.body_scale,
    bodyY = cam.body_origin_y;
  const body = ([x, y]) => [960 + x * bodyScale, bodyY - y * bodyScale],
    front = ([x, y]) => [960 + x * cfg.scale, cfg.origin_y - y * cfg.scale];
  // A clipping source can have zero visible opacity. It still writes to
  // the stencil and must follow the limb whose outline it cuts out.
  const masks = new Set(d.masks.flatMap((ids) => Array.from(ids)));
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
    m.update();
    const alternatives = new Set();
    for (const k of forms.filter((id) =>
      id.startsWith("ParamHand" + "RL"[h]),
    )) {
      const j = p.ids.indexOf(k),
        old = p.values[j];
      rig.set(k, 1);
      const shape = snapshot(),
        flexed = turned(keys[2], -30);
      for (let i = 0; i < d.count; i++)
        if (
          visible[i] < 0.01 &&
          d.opacities[i] > 0.01 &&
          d.dynamicFlags[i] & 1 &&
          shape[i].some((v, j) => Math.abs(v - flexed[i][j]) > 0.003)
        )
          alternatives.add(i);
      rig.set(k, old);
      m.update();
    }
    const groups = [[], [], []];
    for (let i = 0; i < d.count; i++) {
      if (visible[i] < 0.01 && !alternatives.has(i) && !masks.has(i)) continue;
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
    const score = (i) =>
      visible[i] > 0.01 ? distance(i, S) + distance(i, E) : Infinity;
    const upper = groups[0].slice().sort((a, b) => score(a) - score(b))[0];
    // The cap and bell stop short of the elbow. The skin and elbow trim
    // extend to the joint. Classify on the neutral mesh, once per costume.
    const cloth = new Set(),
      caps = [];
    if (cam.sleeve_drop) {
      const axis = sub(E, S);
      for (const i of groups[0]) {
        let far = -Infinity;
        for (let k = 0; k < rest[i].length / 2; k++) {
          const [x, y] = sub(at(rest[i], k), S);
          far = Math.max(far, x * axis[0] + y * axis[1]);
        }
        if (far < 0.9 * norm(axis) ** 2) cloth.add(i);
        // The short white shoulder insert and its trim end near 28%.
        // The lining, stencil and bell extend past 80%.
        if (far < 0.42 * norm(axis) ** 2) caps.push(i);
      }
    }
    // Measure the relaxed palm before projection. The bind pose has
    // an extended wrist, which distorts the palm in several unit rigs.
    const relaxed = middle ? turned(keys[2], -5)[palm] : null;
    const padSpan = relaxed
      ? cam.hand_scale *
        norm(sub(at(relaxed, arm.middle_vertex), at(relaxed, arm.vertex)))
      : null;
    rig.armLayers.push({
      groups,
      upper,
      caps,
      covered: cloth.has(upper),
      padSpan,
    });
    const [wristIndex, upperIndex, lowerIndex] = [3, 4, 5].map((j) =>
      p.ids.indexOf("ParamArm" + "RL"[h] + j),
    );
    // A shortened native arm has a different bind shape. Follow its
    // shoulder cap with that shape, without stretching the torso.
    const bind = rest[upper].slice();
    let contracted,
      end,
      enlargement = 0;
    if (cam.native) {
      const atLimit = turned(p.ids[upperIndex], 40);
      contracted = atLimit[upper];
      end = plus(E, sub(at(atLimit[palm], arm.vertex), P));
      const close = turned(p.ids[lowerIndex], 20)[palm];
      // At large foreshortening the unit switches the glove trim to
      // another mesh. Hidden vertices can still describe a previous
      // pose, so identify it from opacity while this arm alone is short.
      for (let i = 0; i < d.count; i++)
        if (
          visible[i] < 0.01 &&
          d.opacities[i] > 0.01 &&
          d.dynamicFlags[i] & 1
        ) {
          groups[1].push(i);
          pos[i] = new Float32Array(rest[i].length);
        }
      const span = (v) => norm(sub(at(v, 0), at(v, 30)));
      enlargement = (span(close) / span(base) - 1) / 20;
      m.update();
    }
    const [axis7, bearingIndex, depthIndex] = [7, 8, 9].map((j) =>
      p.ids.indexOf("ParamArm" + "RL"[h] + j),
    );
    if (cam.articulation && Math.min(axis7, bearingIndex) < 0)
      throw Error("Missing arm articulation channels");
    return () => {
      const fold = cam.native ? p.values[upperIndex] / 40 : 0;
      if (cam.native)
        for (let i = 0; i < bind.length; i++)
          bind[i] = rest[upper][i] + fold * (contracted[i] - rest[upper][i]);
      const raw = d.vertexPositions[palm],
        Q = at(raw, arm.vertex),
        K = rig.reference(raw, h, middle),
        D = front(K),
        shoulder = follow(bind, d.vertexPositions[upper], S),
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
      const nativeSize = cam.native
        ? 1 + enlargement * p.values[lowerIndex]
        : 1;
      const elbow = cam.native
          ? follow(
              bind,
              d.vertexPositions[upper],
              plus(E, mul(sub(end, E), fold)),
            )
          : plus(Q, rotate(sub(E, P), r)),
        wrist = plus(Q, rotate(mul(sub(W, P), nativeSize), r));
      const side = h ? -1 : 1;
      // Aim in mirrored coordinates so both hands share the same convention.
      const a = side * (D[0] - A[0]),
        b = D[1] - A[1];
      const original = angle([side * (Q[0] - wrist[0]), wrist[1] - Q[1]]);
      const bend = cam.native
        ? ((-9 - p.values[wristIndex]) * Math.PI) / 180
        : cam.articulation
          ? (p.values[axis7] * Math.PI) / 180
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
      // New unit motions carry a baked forearm vector. Only old motion
      // files and other costumes need the legacy runtime solver.
      const solution = cam.native
        ? null
        : armPose(
            a,
            b,
            cam.reach_depth - lift,
            cam,
            norm(sub(wrist, Q)) * size,
            bearing,
            bend,
          );
      const rot = ((solution?.handAngle ?? bearing + bend) - original) * side;
      // The Core spread controls the spacing between fingers. A folded
      // forearm must never shorten the glove at a press.
      const hand = (q) => {
        const v = [q[0] - K[0], K[1] - q[1]];
        return plus(D, rotate(mul(v, size / nativeSize), rot));
      };
      const C = hand(wrist);
      const length = (cam.forearm_length * p.values[axis7]) / 10;
      const B = solution
        ? [A[0] + side * solution.x, A[1] + solution.y]
        : [
            C[0] - side * length * Math.cos(bearing),
            C[1] - length * Math.sin(bearing),
          ];
      const wristClearance =
        lift +
        (middle && cam.native
          ? 0.16 * cam.forearm_length * rig.fingerWeight(h)
          : 0);
      rig.joints[h] = {
        shoulder: A,
        elbow: B,
        wrist: C,
        angle: angle(sub(hand(Q), C)),
        forearm: angle(sub(C, B)),
        length: norm(sub(C, B)),
        wristClearance,
        elbowClearance:
          wristClearance +
          (solution?.forearmDepth ??
            Math.sqrt(Math.max(0, cam.forearm_length ** 2 - length ** 2))),
      };
      const sleeve = cloth.size
        ? projectSleeve(shoulder, elbow, A, B, C, cam)
        : null;
      const maps = [
        sleeve?.skin ?? bone(shoulder, elbow, A, B, -bodyScale),
        bone(elbow, wrist, B, C, -0.5 * (size + bodyScale)),
        hand,
      ];
      for (let k = 0; k < 3; k++)
        for (const i of groups[k]) {
          const project = cloth.has(i) ? sleeve.fabric : maps[k];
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
    const raw = rig.palms(raised, middle);
    return rig.hands.map((id, i) => {
      const screen = body(rig.reference(pos[id], i, middle));
      // The camera may articulate the arm, never correct a missed note.
      const deviation = norm(sub(screen, front(raw[i])));
      if (!(deviation < 0.001)) throw Error("Cabinet moved the palm reference");
      rig.projectionError = Math.max(rig.projectionError, deviation);
      return screen;
    });
  };
}
