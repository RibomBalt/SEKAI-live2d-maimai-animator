// Rasterize the moving hand meshes with their actual texture alpha. Do not
// accept fingers of the idle hand, the forearm, chart sprites or a UI dot.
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

// Distance to the nearest occupied pixel cell, capped one pixel beyond
// the 24 px tolerance. A sensor inside the palm silhouette has zero gap.
function gap(mask) {
  let nearest = 25;
  mask((_, dx, dy, alpha) => {
    if (alpha >= 0.5)
      nearest = Math.min(
        nearest,
        Math.hypot(
          Math.max(0, Math.abs(dx) - 0.5),
          Math.max(0, Math.abs(dy) - 0.5),
        ),
      );
  });
  return nearest;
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
  function bounds(ids) {
    let x0 = 1920,
      y0 = 1080,
      x1 = 0,
      y1 = 0;
    const cam = data.config.cabinet;
    for (const i of ids) {
      if (!(d.dynamicFlags[i] & 1) || d.opacities[i] < 0.001) continue;
      const v = rig.projected[i];
      for (let j = 0; j < v.length; j += 2) {
        const x = 960 + cam.body_scale * v[j],
          y = cam.body_origin_y - cam.body_scale * v[j + 1];
        x0 = Math.min(x, x0);
        x1 = Math.max(x, x1);
        y0 = Math.min(y, y0);
        y1 = Math.max(y, y1);
      }
    }
    return [Math.floor(x0), Math.floor(y0), Math.ceil(x1), Math.ceil(y1)];
  }
  return { gl, hands, d, layer, bounds };
}

export async function contactSurfaces(world, textures, requests) {
  const { pose } = world;
  const { gl, hands, d, layer, bounds } = await handMasks(world, textures);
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
    if (targets?.length) {
      const rows = targets.map(([index]) => [index, time]);
      for (const ids of hands) {
        layer(ids);
        targets.forEach(([, x, y], i) => rows[i].push(gap(sample(gl, [x, y]))));
      }
      touches.push(...rows);
    }
    if (checks?.length) {
      // Intersect bounding boxes first, then actual textured silhouettes.
      // A virtual guide dot or a raised glove cannot supply a contact.
      const [[x, y], [a, b]] = palms;
      const distance = Math.hypot(x - a, y - b);
      if (separation.closest_px == null || distance < separation.closest_px)
        separation.closest_px = distance;
      const [[l, t, r, u], [l2, t2, r2, u2]] = hands.map(bounds);
      const left = Math.max(l, l2),
        top = Math.max(t, t2),
        w = Math.min(r, r2) - left,
        h = Math.min(u, u2) - top;
      let first = null,
        area = 0;
      const errors = checks.map(() => 25);
      for (const ids of hands) {
        layer(ids);
        for (const [k, [, px, py]] of checks.entries())
          errors[k] = Math.min(errors[k], gap(sample(gl, [px, py])));
        if (w > 0 && h > 0) {
          const bytes = new Uint8Array(4 * w * h);
          gl.readPixels(
            left,
            1080 - top - h,
            w,
            h,
            gl.RGBA,
            gl.UNSIGNED_BYTE,
            bytes,
          );
          if (first) {
            for (let i = 3; i < bytes.length; i += 4)
              if (first[i] >= 128 && bytes[i] >= 128) area++;
          } else first = bytes;
        }
      }
      separation.samples++;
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
  const { gl, hands, layer } = await handMasks(world, textures);
  const {
    center: [cx, cy],
    radius,
  } = data.config;
  const p = rig.model.parameters;
  const depth = ["R", "L"].map((h) => p.ids.indexOf("ParamArm" + h + "9"));
  const measure = [];
  let time = null,
    palms,
    painted = -1;
  function covered(t, side, [, x, y]) {
    const h = side === "R" ? 0 : 1;
    if (t !== time) {
      palms = pose(t);
      time = t;
      painted = -1;
    }
    if (depth[h] >= 0 && p.values[depth[h]] > 0.002) return false;
    const u = cx + x * radius,
      v = cy + y * radius;
    if (Math.hypot(palms[h][0] - u, palms[h][1] - v) > 180) return false;
    if (painted !== h) {
      layer(hands[h]);
      painted = h;
    }
    const rgba = new Uint8Array(4);
    gl.readPixels(
      Math.floor(u),
      1079 - Math.floor(v),
      1,
      1,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      rgba,
    );
    return rgba[3] >= 128;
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
