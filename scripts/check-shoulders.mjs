// Rasterize the shoulder cap and upper sleeve independently, so hair,
// the background and the arm in front cannot hide a gap between them.
import { createHash } from "node:crypto";
import fs from "node:fs";
import { serve } from "../live2d_maimai/frontend/server.mjs";
import { launch } from "../live2d_maimai/frontend/chrome.mjs";

// Independent landmarks on the two supplied atlases. The camera itself
// discovers the moving layers by probing the model, without this list.
const parts = {
  v2_15nene_unit: [
    [
      [20, 343],
      [367, 369, 371],
    ],
    [
      [32, 344],
      [338, 340, 346],
    ],
  ],
  "15nene_unit": [
    [[253], [251]],
    [[57], [229]],
  ],
};

async function check({ song, texture, names }) {
  if (window.failure) throw Error(window.failure);
  const { data, rig } = demo,
    { model } = rig,
    d = model.drawables,
    cam = data.config.cabinet;

  // Batch both shoulders of 64 poses into one readback. Each tile
  // covers 240x240 screen pixels at half resolution about the joint.
  const size = 120,
    cols = 16,
    rows = 8,
    frames = (cols * rows) / 2;
  const c = document.createElement("canvas");
  c.width = size * cols;
  c.height = size * rows;
  const gl = c.getContext("webgl2", {
    antialias: false,
    alpha: false,
    preserveDrawingBuffer: true,
  });
  if (!gl) throw Error("WebGL 2 is required for shoulder checks");
  const program = gl.createProgram();
  function shader(kind, src) {
    const sh = gl.createShader(kind);
    gl.shaderSource(sh, "#version 300 es\n" + src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS))
      throw Error(gl.getShaderInfoLog(sh));
    gl.attachShader(program, sh);
  }
  shader(
    gl.VERTEX_SHADER,
    `
  layout(location=0) in vec2 point;
  layout(location=1) in vec2 uv;
  uniform vec3 camera;
  out vec2 tex;
  void main() {
    gl_Position=vec4((point*camera.z+camera.xy)/120.,0.,1.);
    tex=vec2(uv.x,1.-uv.y);
  }`,
  );
  shader(
    gl.FRAGMENT_SHADER,
    `
  precision highp float;
  uniform sampler2D atlas;
  uniform vec2 channel;
  in vec2 tex;
  out vec4 color;
  void main(){color=vec4(channel*texture(atlas,tex).a,0.,1.);}
  `,
  );
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS))
    throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const camLoc = gl.getUniformLocation(program, "camera"),
    channel = gl.getUniformLocation(program, "channel");
  const layers = names.map((groups) =>
    groups.map((ids) =>
      ids.map((name) => {
        const id = "ArtMesh" + name;
        const i = d.ids.indexOf(id);
        if (i < 0 || d.maskCounts[i] || d.textureIndices[i] !== 0)
          throw Error("Invalid seam mesh " + id);
        const vao = gl.createVertexArray();
        gl.bindVertexArray(vao);
        const buffer = gl.createBuffer();
        for (const slot of [0, 1]) {
          gl.bindBuffer(gl.ARRAY_BUFFER, slot ? gl.createBuffer() : buffer);
          gl.bufferData(
            gl.ARRAY_BUFFER,
            slot ? d.vertexUvs[i] : d.vertexPositions[i],
            gl.DYNAMIC_DRAW,
          );
          gl.enableVertexAttribArray(slot);
          gl.vertexAttribPointer(slot, 2, gl.FLOAT, false, 0, 0);
        }
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, d.indices[i], gl.STATIC_DRAW);
        return { i, vao, buffer };
      }),
    ),
  );
  const img = new Image();
  img.src = "/data/" + song + "/" + texture;
  await img.decode();
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.enable(gl.BLEND);
  gl.blendEquation(gl.MAX);
  const output = [],
    buf = new Uint8Array(4 * c.width * c.height),
    n = Math.ceil(60 * data.duration - 1e-8);
  for (let base = 0; base < n; base += frames) {
    gl.clear(gl.COLOR_BUFFER_BIT);
    for (let j = 0; j < Math.min(n - base, frames); j++) {
      demo.pose((base + j) / 60);
      for (let h = 0; h < 2; h++) {
        const cell = 2 * j + h,
          [x, y] = rig.joints[h].shoulder;
        gl.viewport(
          (cell % cols) * size,
          Math.floor(cell / cols) * size,
          size,
          size,
        );
        gl.uniform3f(camLoc, 960 - x, y - cam.body_origin_y, cam.body_scale);
        for (let k = 0; k < 2; k++) {
          gl.uniform2f(channel, +(k === 0), +(k === 1));
          for (const { i, buffer, vao } of layers[h][k]) {
            if (!(d.dynamicFlags[i] & 1) || d.opacities[i] < 0.999)
              throw Error("Hidden " + d.ids[i]);
            gl.bindVertexArray(vao);
            gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
            gl.bufferSubData(gl.ARRAY_BUFFER, 0, rig.projected[i]);
            gl.drawElements(
              gl.TRIANGLES,
              d.indices[i].length,
              gl.UNSIGNED_SHORT,
              0,
            );
          }
        }
      }
    }
    gl.readPixels(0, 0, c.width, c.height, gl.RGBA, gl.UNSIGNED_BYTE, buf);
    if (gl.getError()) throw Error("Seam readback failed");
    for (let j = 0; j < Math.min(n - base, frames); j++) {
      const row = [];
      for (let h = 0; h < 2; h++) {
        const cell = 2 * j + h,
          from =
            (cell % cols) * size + Math.floor(cell / cols) * size * c.width;
        let shared = 0;
        for (let k = 0; k < size; k++) {
          const p = (from + k * c.width) * 4;
          for (let i = p; i < p + size * 4; i += 4)
            if (buf[i] >= 128 && buf[i + 1] >= 128) shared++;
        }
        row.push(shared);
      }
      output.push(row);
    }
  }
  return output;
}

function stats(pixels, [cap, sleeve]) {
  const sorted = pixels.toSorted((a, b) => a - b);
  const missing = pixels.indexOf(0);
  return {
    cap,
    sleeve,
    minimum_shared_pixels: sorted[0],
    first_minimum_frame: pixels.indexOf(sorted[0]),
    p05_shared_pixels: sorted[Math.floor(0.05 * sorted.length)],
    disconnected_frames: pixels.filter((x) => x === 0).length,
    first_disconnected_frame: missing < 0 ? null : missing,
  };
}

const digest = (file) =>
  createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const catalog = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"));
const server = await serve(),
  br = await launch();
const base = "http://127.0.0.1:" + server.address().port;
const ids = process.argv.slice(2);
try {
  const songs = await (await fetch(base + "/songs")).json();
  if (ids.length === 1 && ids[0] === "--all-difficulties") {
    ids.length = 0;
    for (const { id, model } of songs)
      if (Object.hasOwn(parts, model)) ids.push(id);
    if (!ids.length)
      throw Error("Generate unit motions before checking the shoulders");
  } else if (!ids.length) {
    ids.push("7-wonders-d5-v2", "tsunagite-d6-v2", "umiyuri-d5-v2");
  }
  for (const song of ids) {
    const entry = songs.find((s) => s.id === song);
    if (!entry?.verified || !Object.hasOwn(parts, entry.model))
      throw Error("Run maimai verify on a supported unit model first: " + song);
    const folder = "artifacts/evidence/" + song;
    const report = JSON.parse(fs.readFileSync(folder + "/report.json", "utf8"));
    const texture = entry.textures[0],
      names = parts[entry.model];
    const page = await br.newPage();
    await page.goto(base + "/?song=" + song);
    await page.waitForFunction(() => window.demo || window.failure);
    const pixels = await page.evaluate(check, { song, texture, names });
    await page.close();
    const R = stats(
      pixels.map((q) => q[0]),
      names[0],
    );
    const L = stats(
      pixels.map((q) => q[1]),
      names[1],
    );
    const passed = R.disconnected_frames === 0 && L.disconnected_frames === 0;
    const result = {
      song,
      method:
        "60 Hz Cubism replay. Count overlapping ArtMesh alpha samples (both >=128/255) in a 120x120 tile covering 240x240 screen pixels at each shoulder. R is screen left, L screen right.",
      motion_sha256: report.motion_sha256,
      chart_sha256: report.chart_sha256,
      moc_sha256: report.moc_sha256,
      atlas_sha256: digest(catalog[song].files[texture]),
      camera_sha256: digest(
        new URL("../live2d_maimai/frontend/camera.js", import.meta.url),
      ),
      frames: pixels.length,
      R,
      L,
      passed,
    };
    fs.writeFileSync(
      folder + "/shoulders.json",
      JSON.stringify(result, null, 2) + "\n",
    );
    console.log(
      song,
      pixels.length,
      "separated R/L",
      R.disconnected_frames,
      L.disconnected_frames,
      "min",
      R.minimum_shared_pixels,
      L.minimum_shared_pixels,
    );
    if (!passed) process.exitCode = 1;
  }
} finally {
  server.close();
  await br.close();
}
