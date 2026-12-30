import { camera } from "./camera.js";

// With both elbows out, the neckline must overlap the shoulder insert.
// Only a reach across the chest carries that piece above the bodice.
// Use the same continuous blend going in and out, including when seeking.
export function sleeveFront({ shoulder, elbow }, hand, upperLength) {
  const reach = ((elbow[0] - shoulder[0]) * (hand ? -1 : 1)) / upperLength;
  const t = Math.min(1, Math.max(0, (reach - 0.1) / 0.24));
  return t * t * (3 - 2 * t);
}

// Cubism 3 mesh renderer for the supplied model. Premultiplied texture alpha,
// per-drawable blend flags, dynamic render order and stencil clipping.
export async function renderer(canvas, rig, textures, config) {
  const gl = canvas.getContext("webgl2", {
    alpha: true,
    antialias: true,
    stencil: true,
    preserveDrawingBuffer: true,
  });
  if (!gl) throw Error("WebGL 2 unavailable");
  const d = rig.model.drawables;
  const program = gl.createProgram();
  function shader(type, source) {
    const s = gl.createShader(type);
    gl.shaderSource(s, "#version 300 es\n" + source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
      throw Error(gl.getShaderInfoLog(s));
    gl.attachShader(program, s);
  }
  shader(
    gl.VERTEX_SHADER,
    `
    layout(location=0) in vec2 pos;
    layout(location=1) in vec2 uv;
    uniform vec3 camera;
    out vec2 tex;
    void main(){
      gl_Position=vec4((pos*camera.z+camera.xy)/vec2(960.,540.),0.,1.);
      tex=vec2(uv.x,1.-uv.y);
    }`,
  );
  shader(
    gl.FRAGMENT_SHADER,
    `
    precision highp float;
    uniform sampler2D atlas;
    uniform float opacity;
    uniform bool masking;
    in vec2 tex;
    out vec4 color;
    void main(){
      vec4 pixel=texture(atlas,tex);
      if(masking && pixel.a<.4)discard;
      color=pixel*opacity;
    }`,
  );
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS))
    throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.uniform3f(
    gl.getUniformLocation(program, "camera"),
    0,
    540 - (config.cabinet?.body_origin_y ?? config.origin_y),
    config.cabinet?.body_scale ?? config.scale,
  );
  const opacity = gl.getUniformLocation(program, "opacity"),
    masking = gl.getUniformLocation(program, "masking");
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  const atlases = await Promise.all(
    textures.map(async (url) => {
      const image = new Image();
      image.src = url;
      await image.decode();
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(
        gl.TEXTURE_2D,
        0,
        gl.RGBA,
        gl.RGBA,
        gl.UNSIGNED_BYTE,
        image,
      );
      gl.generateMipmap(gl.TEXTURE_2D);
      return texture;
    }),
  );
  const meshes = d.ids.map((_, i) => {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const pos = gl.createBuffer();
    for (const slot of [0, 1]) {
      gl.bindBuffer(gl.ARRAY_BUFFER, slot ? gl.createBuffer() : pos);
      gl.bufferData(
        gl.ARRAY_BUFFER,
        slot ? d.vertexUvs[i] : d.vertexPositions[i],
        slot ? gl.STATIC_DRAW : gl.DYNAMIC_DRAW,
      );
      gl.vertexAttribPointer(slot, 2, gl.FLOAT, false, 0, 0);
      gl.enableVertexAttribArray(slot);
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, d.indices[i], gl.STATIC_DRAW);
    return { pos, vao };
  });
  gl.enable(gl.BLEND);
  function draw(i, mask, weight = 1) {
    const { pos, vao } = meshes[i];
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, pos);
    gl.bufferSubData(
      gl.ARRAY_BUFFER,
      0,
      (rig.projected ?? d.vertexPositions)[i],
    );
    gl.bindTexture(gl.TEXTURE_2D, atlases[d.textureIndices[i]]);
    const flags = d.constantFlags[i];
    gl.blendFuncSeparate(
      flags & 2 ? gl.DST_COLOR : gl.ONE,
      flags & 1 ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA,
      gl.ONE,
      gl.ONE_MINUS_SRC_ALPHA,
    );
    gl.uniform1f(opacity, weight * d.opacities[i]);
    gl.uniform1i(masking, mask);
    gl.drawElements(gl.TRIANGLES, d.indices[i].length, gl.UNSIGNED_SHORT, 0);
  }
  function layer(i, weight = 1) {
    if (d.maskCounts[i]) {
      gl.enable(gl.STENCIL_TEST);
      gl.clear(gl.STENCIL_BUFFER_BIT);
      gl.stencilFunc(gl.ALWAYS, 1, 255);
      gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
      gl.colorMask(false, false, false, false);
      for (const m of d.masks[i]) draw(m, true);
      gl.colorMask(true, true, true, true);
      gl.stencilFunc(d.constantFlags[i] & 8 ? gl.NOTEQUAL : gl.EQUAL, 1, 255);
      gl.stencilOp(gl.KEEP, gl.KEEP, gl.KEEP);
    }
    draw(i, false, weight);
    if (d.maskCounts[i]) gl.disable(gl.STENCIL_TEST);
  }
  const inserts = new Map();
  const order = meshes.map((_, i) => i);
  const levels = new Float32Array(d.count);
  return () => {
    gl.clear(gl.COLOR_BUFFER_BIT);
    levels.set(d.renderOrders);
    inserts.clear();
    // Raise a bare upper arm or the connector of a layered sleeve.
    // Keep the bell, shadows and lining in their original order.
    // Inactive trim can have render order 0 and must never set the depth.
    const visible = (i) => d.dynamicFlags[i] & 1 && d.opacities[i] >= 0.001;
    for (const [hand, arm] of (rig.armLayers ?? []).entries()) {
      const { groups, upper, covered, caps } = arm;
      if (covered && visible(upper) && caps.length) {
        // Preserve the original shoulder behind the collar. Fade in only
        // the connection to the lifted sleeve, beneath its front panel.
        const weight = sleeveFront(
          rig.joints[hand],
          hand,
          config.cabinet.upper_length,
        );
        if (weight > 0) {
          const meshes = caps
            .filter(visible)
            .sort((a, b) => levels[a] - levels[b]);
          inserts.set(upper, { meshes, weight });
        }
      } else if (!covered) {
        const z = Math.min(
          ...groups[1].filter(visible).map((i) => d.renderOrders[i]),
          ...groups[0]
            .filter(
              (i) => visible(i) && d.renderOrders[i] > d.renderOrders[upper],
            )
            .map((i) => d.renderOrders[i]),
        );
        if (Number.isFinite(z)) levels[upper] = z - 0.5;
      }
      for (const i of groups[2]) levels[i] += d.count;
    }
    order.sort((a, b) => levels[a] - levels[b]);
    for (const i of order) {
      if (!visible(i)) continue;
      const cap = inserts.get(i);
      if (cap) for (const k of cap.meshes) layer(k, cap.weight);
      layer(i);
    }
    const error = gl.getError();
    if (error) throw Error("WebGL error " + error);
  };
}

// Apply a single, uniform model-to-canvas transform. Move the score to
// the circle described by the motion, leaving every Core drawable alone.
export function nativeView(cfg) {
  const cam = cfg.cabinet;
  if (!cam) return cfg;
  const ratio = cam.body_scale / cfg.scale;
  return {
    ...cfg,
    cabinet: null,
    scale: cam.body_scale,
    origin_y: cam.body_origin_y,
    center: [
      960 + (cfg.center[0] - 960) * ratio,
      cam.body_origin_y + (cfg.center[1] - cfg.origin_y) * ratio,
    ],
    radius: cfg.radius * ratio,
  };
}

export function player(rig, motion, cfg) {
  const armIds = new Set(
    cfg.arms.flatMap((arm) => [
      ...arm.axes.map((a) => a.id),
      ...Object.keys(arm.fixed),
    ]),
  );
  if (!cfg.cabinet || cfg.cabinet.posture) {
    armIds.add("ParamBodyAngleX");
    armIds.add("ParamBodyAngleZ");
    armIds.add("ParamPositionY");
  }
  if (!cfg.cabinet || cfg.cabinet.native)
    for (const id of [
      "ParamArmR4",
      "ParamArmR5",
      "ParamArmR7",
      "ParamArmR8",
      "ParamArmR9",
      "ParamArmL4",
      "ParamArmL5",
      "ParamArmL7",
      "ParamArmL8",
      "ParamArmL9",
      "ParamBreath",
      "ParamPositionX",
      "ParamShoulderR",
      "ParamShoulderL",
      "ParamFingerR",
      "ParamFingerL",
    ])
      armIds.add(id);
  const forms = motion.Curves.map((c) => c.Id).filter((id) =>
    /^ParamHand[RL][FGJ]$/.test(id),
  );
  // The open reference mesh may be hidden only when the hand is
  // safely lifted. Keep that depth active in the arms-only replay.
  for (const id of forms) {
    armIds.add(id);
    armIds.add("ParamArm" + id.at(-2) + "9");
  }
  const project = cfg.cabinet ? camera(rig, cfg, forms) : null;
  const lifted = "RL"
    .split("")
    .map((h) => rig.model.parameters.ids.indexOf("ParamArm" + h + "9"));
  const { Curves, Version, Meta } = motion;
  if (
    Version !== 3 ||
    Meta.CurveCount !== Curves.length ||
    Meta.Fps !== 60 ||
    Meta.Loop
  )
    throw Error("Unsupported motion");
  let count = 0;
  for (const { Target, Id, Segments: s } of Curves) {
    if (
      Target !== "Parameter" ||
      s.length % 3 !== 2 ||
      s[0] !== 0 ||
      s.at(-2) !== Meta.Duration
    )
      throw Error("Invalid curve " + Id);
    rig.set(Id, s[1]);
    for (let i = 2; i < s.length; i += 3) {
      if (s[i] !== 0 || s[i + 1] <= s[i - 2])
        throw Error("Expected increasing linear keys " + Id);
      rig.set(Id, s[i + 2]);
      count++;
    }
  }
  if (
    count !== Meta.TotalSegmentCount ||
    count + Curves.length !== Meta.TotalPointCount
  )
    throw Error("Bad segment count");
  function value(s, t) {
    let a = 0,
      b = (s.length - 2) / 3;
    while (b - a > 1) {
      const mid = (a + b) >> 1;
      if (s[3 * mid] <= t) a = mid;
      else b = mid;
    }
    a *= 3;
    b *= 3;
    return s[a + 1] + ((s[b + 1] - s[a + 1]) * (t - s[a])) / (s[b] - s[a]);
  }
  return (t, armsOnly = false) => {
    const p = rig.model.parameters;
    p.values.set(p.defaultValues);
    for (const c of Curves) {
      if (!armsOnly || armIds.has(c.Id))
        rig.set(
          c.Id,
          value(c.Segments, Math.max(0, Math.min(t, Meta.Duration))),
        );
    }
    rig.model.drawables.resetDynamicFlags();
    rig.model.update();
    if (project) return project();
    return rig
      .palms(
        lifted.map((i) => i >= 0 && p.values[i] > 0.57),
        cfg.button_contact === "middle",
      )
      .map(([x, y]) => [960 + x * cfg.scale, cfg.origin_y - y * cfg.scale]);
  };
}
