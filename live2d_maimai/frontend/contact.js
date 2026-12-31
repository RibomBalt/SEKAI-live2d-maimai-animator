// Rasterize the moving hand meshes with their actual texture alpha. Do not
// accept fingers of the idle hand, the forearm, chart sprites or a UI dot.
import { envelope, contactGap, onGlass, intersectionArea } from "./glove.js";
import { renderer } from "./renderer.js";

const half = 25,
  width = 2 * half + 1;

function sample(gl, [x, y]) {
  const left = Math.floor(x) - half,
    top = Math.floor(y) - half;
  const rgba = new Uint8Array(4 * width * width);
  gl.readPixels(
    left,
    1080 - top - width,
    width,
    width,
    gl.RGBA,
    gl.UNSIGNED_BYTE,
    rgba,
  );
  return (visit) => {
    for (let i = 0; i < width * width; i++) {
      const dx = left + (i % width) + 0.5 - x;
      const dy = top + width - 0.5 - Math.floor(i / width) - y;
      visit(i, dx, dy, rgba[4 * i + 3] / 255);
    }
  };
}

async function handMasks({ rig, data }, textures) {
  const d = rig.model.drawables;
  const isolated = new Float32Array(d.count);
  const drawables = Object.create(d, { opacities: { value: isolated } });
  const canvas = document.createElement("canvas");
  canvas.width = 1920;
  canvas.height = 1080;
  const draw = await renderer(
    canvas,
    { ...rig, model: { drawables } },
    textures,
    data.config,
  );
  const gl = canvas.getContext("webgl2");
  const hands =
    rig.armLayers?.map((a) => a.groups[2]) ?? rig.hands.map((i) => [i]);

  function layer(ids) {
    isolated.fill(0);
    for (const id of ids) isolated[id] = d.opacities[id];
    draw();
  }
  const { cabinet: cam, origin_y, scale } = data.config;
  const zoom = cam?.body_scale ?? scale,
    origin = cam?.body_origin_y ?? origin_y;
  const p = rig.model.parameters;
  const depth = ["R", "L"].map((h) => p.ids.indexOf("ParamArm" + h + "9"));
  const down = (h) => depth[h] < 0 || Math.abs(p.values[depth[h]]) <= 0.002;

  function bounds(ids) {
    let x0 = 1920,
      y0 = 1080,
      x1 = 0,
      y1 = 0;
    for (const i of ids) {
      if (!(d.dynamicFlags[i] & 1) || d.opacities[i] < 0.001) continue;
      const v = rig.projected?.[i] ?? d.vertexPositions[i];
      for (let j = 0; j < v.length; j += 2) {
        const x = 960 + zoom * v[j],
          y = origin - zoom * v[j + 1];
        x0 = Math.min(x, x0);
        x1 = Math.max(x, x1);
        y0 = Math.min(y, y0);
        y1 = Math.max(y, y1);
      }
    }
    return [
      Math.max(0, Math.floor(x0)),
      Math.max(0, Math.floor(y0)),
      Math.min(1920, Math.ceil(x1)),
      Math.min(1080, Math.ceil(y1)),
    ];
  }
  function surface(ids) {
    layer(ids);
    const [x, y, r, b] = bounds(ids);
    const width = r - x,
      height = b - y;
    if (width <= 0 || height <= 0) return { hull: [] };
    const pixels = new Uint8Array(width * height * 4);
    gl.readPixels(
      x,
      1080 - b,
      width,
      height,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      pixels,
    );
    return {
      hull: envelope(pixels, x, b, width, height),
      pixels,
      x,
      b,
      width,
      height,
    };
  }
  return { gl, hands, d, layer, surface, down };
}

// During a key press read the configured vertex directly from the buffers
// uploaded to WebGL. Never re-use the mixed reference returned by player().
export function buttonAudit({ data, rig }) {
  const { config, hand_states: tracks } = data;
  const middle = config.button_contact === "middle";
  const { body_scale: scale, body_origin_y: origin } = config.cabinet ?? {
    body_scale: config.scale,
    body_origin_y: config.origin_y,
  };
  const positions = rig.projected ?? rig.model.drawables.vertexPositions;
  const hands = rig.hands.map((id, h) => {
    const binding = config.arms[h];
    const taps = (tracks?.["RL"[h]] ?? []).filter((q) => q[2] === "tap");
    const marker = middle ? binding.middle_vertex : binding.vertex;
    const neutral = rig.armLayers?.[h].padSpan;
    const pad =
      middle && neutral != null
        ? {
            neutral_px: neutral,
            minimum_px: null,
            maximum_px: null,
            samples: 0,
          }
        : null;
    return { id, taps, marker, cursor: 0, seen: new Set(), samples: 0, pad };
  });
  let maximum = 0,
    hidden = 0,
    worst = null;
  function measure(t, points) {
    for (const [h, r] of hands.entries()) {
      while (r.cursor < r.taps.length && r.taps[r.cursor][1] < t - 1e-6)
        r.cursor++;
      const press = r.cursor < r.taps.length && r.taps[r.cursor][0] <= t + 1e-6;
      const xy = positions[r.id],
        k = 2 * r.marker;
      // Read the final vertex buffer, including on rails. A compressed
      // glove may put the marker exactly on the button and still be wrong.
      if (r.pad && (press || onGlass(tracks?.["RL"[h]], t))) {
        const palm = 2 * config.arms[h].vertex;
        const span =
          scale * Math.hypot(xy[k] - xy[palm], xy[k + 1] - xy[palm + 1]);
        const pad = r.pad;
        pad.samples++;
        pad.minimum_px = Math.min(pad.minimum_px ?? span, span);
        pad.maximum_px = Math.max(pad.maximum_px ?? span, span);
      }
      if (!press) continue;
      r.seen.add(r.cursor);
      r.samples++;
      const dist = Math.hypot(
        960 + scale * xy[k] - points[2 * h],
        origin - scale * xy[k + 1] - points[2 * h + 1],
      );
      if (!Number.isFinite(dist)) throw Error("Missing button vertex");
      if (dist > maximum) {
        maximum = dist;
        worst = { hand: "RL"[h], time: t };
      }
      if (rig.model.drawables.opacities[r.id] < 0.99) hidden++;
    }
  }
  function report() {
    return {
      mode: middle ? "middle" : "palm",
      maximum_px: maximum,
      hidden,
      worst,
      hands: hands.map((r) => ({
        vertex: r.marker,
        presses: r.taps.length,
        checked: r.seen.size,
        samples: r.samples,
        ...(r.pad && { palm_to_finger: r.pad }),
      })),
      passed:
        !hidden &&
        maximum <= 0.001 &&
        hands.every(
          ({ taps, seen, pad }) =>
            taps.length === seen.size &&
            (!pad?.samples ||
              (pad.minimum_px >= 0.96 * pad.neutral_px &&
                pad.maximum_px <= 1.04 * pad.neutral_px)),
        ),
    };
  }
  return { measure, report };
}

export async function contactSurfaces(world, textures, requests) {
  const { pose } = world;
  const { gl, hands, d, layer, surface, down } = await handMasks(
    world,
    textures,
  );
  const touches = [],
    visibility = [],
    rails = [];
  const separation = {
    samples: 0,
    overlap: 0,
    peak_pixels: 0,
    closest_px: null,
  };
  for (const { time, targets, strike, rails: checks } of requests) {
    const palms = pose(time);
    const handsOnGlass = checks?.length
      ? hands.map(
          (_, h) => down(h) && onGlass(world.data.hand_states?.["RL"[h]], time),
        )
      : [];
    const masks = hands.map((ids, h) =>
      targets?.length || handsOnGlass[h] ? surface(ids) : { hull: [] },
    );
    if (targets?.length) {
      const rows = targets.map(([index]) => [index, time]);
      for (const { hull } of masks) {
        targets.forEach(([, x, y], i) =>
          rows[i].push(contactGap(hull, [x, y])),
        );
      }
      touches.push(...rows);
    }
    if (checks?.length) {
      // Intersect bounding boxes first, then actual textured silhouettes.
      // A virtual guide dot or a raised glove cannot supply a contact.
      const [[x, y], [a, b]] = palms;
      const distance = Math.hypot(x - a, y - b);
      const bothDown = handsOnGlass.every(Boolean);
      if (
        bothDown &&
        (separation.closest_px == null || distance < separation.closest_px)
      )
        separation.closest_px = distance;
      const area = bothDown ? intersectionArea(...masks) : 0;
      const errors = checks.map(([, px, py]) =>
        Math.min(
          ...masks.map(({ hull }, h) =>
            handsOnGlass[h] ? contactGap(hull, [px, py]) : 25,
          ),
        ),
      );
      if (bothDown) separation.samples++;
      if (area > 0) {
        separation.overlap++;
        if (area > separation.peak_pixels) {
          separation.peak_pixels = area;
          separation.peak_s = time;
        }
      }
      for (const [i, [index]] of checks.entries())
        rails.push([index, time, errors[i]]);
    }
    if (strike != null) {
      // The renderer puts all hand layers above either forearm. Accumulate
      // the fraction attributable to the striking hand, front to back.
      const order = hands
        .flatMap((ids, h) => ids.map((id) => ({ h, id })))
        .filter(({ id }) => d.opacities[id] >= 0.001 && d.dynamicFlags[id] & 1)
        .sort(
          (a, b) => d.renderOrders[b.id] - d.renderOrders[a.id] || b.id - a.id,
        );
      const clear = new Float32Array(width * width).fill(1);
      const area = new Float32Array(width * width);
      const totals = [0, 0],
        covered = [0, 0];
      for (const { id, h } of order) {
        layer([id]);
        sample(
          gl,
          palms[strike],
        )((i, dx, dy, a) => {
          if (h === strike) area[i] += clear[i] * a;
          clear[i] *= 1 - a;
        });
      }
      sample(
        gl,
        palms[strike],
      )((i, dx, dy) => {
        for (const [m, r] of [12, 24].entries())
          if (dx * dx + dy * dy <= r * r) {
            totals[m]++;
            covered[m] += area[i];
          }
      });
      visibility.push([time, strike, ...covered.map((n, i) => n / totals[i])]);
    }
  }
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return { touches, visibility, rails, separation };
}

// Compute once at load time. The resulting immutable list supports exact
// seeks and out-of-order segment exports without any playback history.
export async function measureBrushes(world, textures) {
  const { data, pose, rig } = world;
  if (!data.hand_states || !rig.armLayers) return [];
  const { brushEvents } = await import("./track.js");
  const { gl, hands, surface, down } = await handMasks(world, textures);
  const {
    center: [cx, cy],
    radius,
  } = data.config;
  const measure = [];
  let time = null,
    palms,
    hull,
    painted = -1;
  function covered(t, side, [, x, y]) {
    const h = side === "R" ? 0 : 1;
    if (t !== time) {
      palms = pose(t);
      time = t;
      painted = -1;
    }
    if (!down(h)) return false;
    const u = cx + x * radius,
      v = cy + y * radius;
    if (Math.hypot(palms[h][0] - u, palms[h][1] - v) > 180) return false;
    if (painted !== h) {
      hull = surface(hands[h]).hull;
      painted = h;
    }
    return contactGap(hull, [u, v]) === 0;
  }
  for (const [index, n] of data.notes.entries()) {
    if (!n.slide) continue;
    const events = brushEvents(n, data.hand_states, radius, covered);
    if (events.length) {
      n.brushes = events;
      measure.push({
        index,
        token: n.token,
        start: n.start,
        end: n.end,
        events,
      });
    }
  }
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return measure;
}
